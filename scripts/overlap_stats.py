"""INTUITION LAB 7.1. Joint game bootstrap and four-way conditional contrasts.

Every result is a difference a - b on the raw per-pitch scale. O and P share
all BOTH pitches. Four-way regressions use each pitch exactly once.
"""
import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from scipy.stats import t as student
from threadpoolctl import threadpool_limits


CROSS = ("opt","both","pred","neither")
CROSS_PAIRS = (
    ("both","opt"), ("both","pred"), ("pred","opt"),
    ("neither","opt"), ("neither","pred"), ("neither","both"),
)
PAIRS = (
    ("P","O"), ("P","pred"), ("O","opt"), ("I","O"), ("I","P"),
    ("pred","O"),  # Original v7.0: PATTERN-only minus all OPTIMIZATION matches.
    *CROSS_PAIRS,
)
LABELS = (*CROSS,"O","P","I")
# Columns are the four disjoint cells in CROSS order.
MEMBERSHIP = np.array([[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1],
                       [1,1,0,0],[0,1,1,0],[0,0,0,1]],dtype=float)
FIELDS = ("rv6","expected","residual","whiff","strike","ball","is_in_play")
SEEDS = {"league":71001,"roster":71002}
DRAWS = 10_000
CONTROLS = ("pitcher_id","batter_id","code","count_before","base_before","outs_before",
            "inning","score_diff_pitching_team","late","starter","times_through_order","batter_bats")
DESCRIPTION = ("pitcher_id|batter_id|code|count_before|base_before|outs_before|inning(9+)|"
               "score_diff_pitching_team(-5..5)|late|starter|times_through_order(4+)|batter_bats")


def _weights(scope,g):
    """One shared draw of games per replicate for every group and outcome."""
    if scope=="ks":
        if g!=5:
            raise ValueError("KS bootstrap requires the complete set of five games")
        draws = np.indices((g,)*g,dtype=np.int8).reshape(g,-1).T
        # Enumerate every ordered draw with replacement. Do not assign uniform
        # weight to distinct count vectors, which have different multiplicity.
        return np.column_stack([(draws==j).sum(axis=1) for j in range(g)]).astype(float)
    rng = np.random.default_rng(SEEDS[scope])
    # Each row gives multiplicity, not an equal per-game weighting of means.
    return rng.multinomial(g,np.full(g,1/g),size=DRAWS).astype(float)


def _bootstrap(scope,game,cross,y):
    g = int(game.max()+1)
    n,k = y.shape
    slots = 4*game+cross
    # Exact sufficient statistics by game and mutually exclusive cell.
    tally = np.bincount(slots,minlength=4*g).reshape(g,4)
    sums = np.stack([np.bincount(slots,weights=v,minlength=4*g).reshape(g,4) for v in y.T],axis=-1)
    counts = tally@MEMBERSHIP.T
    totals = (sums.transpose(0,2,1)@MEMBERSHIP.T).transpose(0,2,1)
    size = counts.sum(axis=0)
    assert np.all(size>0) and int(size[:4].sum())==n
    assert size[4]+size[5]-size[1]+size[6]==n
    means = totals.sum(axis=0)/size[:,None]
    # Every draw uses the SAME game weights for the intersecting samples.
    weights = _weights(scope,g)
    exact = scope=="ks"
    denominator = weights@counts
    numerator = (weights@totals.reshape(g,-1)).reshape(len(weights),len(LABELS),k)
    draws = np.divide(numerator,denominator[:,:,None],out=np.full_like(numerator,np.nan),
                      where=denominator[:,:,None]>0)
    rows = []
    for a,b in PAIRS:
        i,j = LABELS.index(a),LABELS.index(b)
        valid = (denominator[:,i]>0)&(denominator[:,j]>0)
        if valid.sum()<2:
            raise ValueError(f"Insufficient complete bootstrap draws for {a}-{b}")
        va,vb = draws[valid,i,:],draws[valid,j,:]
        diff = va-vb
        ddof = 0 if exact else 1
        lo,hi = np.quantile(diff,[.025,.975],axis=0,method="linear")
        cov = ((va-va.mean(axis=0))*(vb-vb.mean(axis=0))).sum(axis=0)/(len(diff)-ddof)
        se = diff.std(axis=0,ddof=ddof)
        np.testing.assert_allclose(se**2,va.var(axis=0,ddof=ddof)+vb.var(axis=0,ddof=ddof)-2*cov,
                                   atol=1e-12,rtol=1e-10)
        joint = int(tally.sum(axis=0)@(MEMBERSHIP[i]*MEMBERSHIP[j]))
        deleted = (totals.sum(axis=0)[None,:,:]-totals)/(size-counts)[:,:,None]
        loo = deleted[:,i,:]-deleted[:,j,:]
        jack_se = np.sqrt((g-1)/g*((loo-loo.mean(axis=0))**2).sum(axis=0))
        radius = student.ppf(.975,g-1)*jack_se
        for h,field in enumerate(FIELDS):
            rows.append(dict(scope=scope,field=field,a=a,b=b,n=n,games=g,
                             n_a=int(size[i]),n_b=int(size[j]),n_shared=joint,
                             mean_a=float(means[i,h]),mean_b=float(means[j,h]),
                             diff=float(means[i,h]-means[j,h]),lo=float(lo[h]),hi=float(hi[h]),
                             jack_lo=means[i,h]-means[j,h]-radius[h],jack_hi=means[i,h]-means[j,h]+radius[h],
                             omit_min=loo[:,h].min(),omit_max=loo[:,h].max(),
                             cov_ab=float(cov[h]),boot_se=float(se[h]),
                             exact=exact,draws=len(weights),valid_draws=int(valid.sum()),seed=SEEDS.get(scope)))
    return rows


def _design(df,cross):
    """Sparse treatment coding, intercept plus three independent group dummies."""
    n = len(df)
    blocks = [np.zeros(n,dtype=np.int32),np.where(cross>0,cross,-1)]
    width = 4
    for key in CONTROLS:
        values = df[key]
        if key=="inning":
            values = values.clip(upper=9)
        elif key=="score_diff_pitching_team":
            values = values.clip(-5,5)
        elif key=="times_through_order":
            values = values.clip(upper=4)
        ids,levels = pd.factorize(values,sort=True)
        if ids.min()<0:
            raise ValueError(f"Missing fixed-effect level in {key}")
        if len(levels)>1:
            blocks.append(np.where(ids>0,ids+width-1,-1).astype(np.int32))
            width += len(levels)-1
    cols = np.column_stack(blocks).ravel()
    rows = np.repeat(np.arange(n,dtype=np.int32),len(blocks))
    used = cols>=0
    return csr_matrix((np.ones(used.sum()),(rows[used],cols[used])),shape=(n,width))


def _adjusted(scope,df,game,cross,y):
    """Fit simultaneous OLS outcomes. Cluster on original games, not on rows."""
    g = int(game.max()+1)
    n = len(df)
    x = _design(df,cross)
    gram = (x.T@x).toarray()
    values,vectors = np.linalg.eigh(gram)
    keep = values>np.finfo(float).eps*len(values)*values.max()
    rank = int(keep.sum())
    if g<2 or n<=rank:
        raise ValueError("Insufficient residual or game degrees of freedom")
    # Some controls may be redundant (e.g. batter's side and identity). Check
    # estimability of every reported contrast instead of interpreting a dropped column.
    inverse = (vectors[:,keep]/values[keep])@vectors[:,keep].T
    contrast = np.zeros((len(CROSS_PAIRS),x.shape[1]))
    for r,(a,b) in enumerate(CROSS_PAIRS):
        for name,sign in [(a,1.),(b,-1.)]:
            idx = CROSS.index(name)
            if idx:
                contrast[r,idx] = sign
    np.testing.assert_allclose(contrast@inverse@gram,contrast,atol=1e-7,rtol=0)
    beta = inverse@(x.T@y)
    resid = y-x@beta
    estimate = contrast@beta
    influence = x@(inverse@contrast.T)
    count = np.bincount(cross,minlength=4)
    correction = g/(g-1)*(n-1)/(n-rank)
    critical = float(student.ppf(.975,g-1))
    rows = []
    for r,(a,b) in enumerate(CROSS_PAIRS):
        for h,field in enumerate(FIELDS):
            cluster = np.bincount(game,weights=influence[:,r]*resid[:,h],minlength=g)
            se = float(np.sqrt(correction*(cluster@cluster)))
            diff = float(estimate[r,h])
            rows.append(dict(scope=scope,field=field,a=a,b=b,n=n,games=g,
                             n_a=int(count[CROSS.index(a)]),n_b=int(count[CROSS.index(b)]),
                             diff=diff,lo=diff-critical*se,hi=diff+critical*se,
                             se=se,df=g-1,rank=rank,controls=DESCRIPTION))
    return rows


def analyze(df,scope):
    """Return (joint_bootstrap, adjusted_four_cells) on the classified sample only."""
    if scope not in ("league","roster","ks"):
        raise ValueError(f"Unknown cohort {scope}")
    if not len(df) or df["raw_record_id"].duplicated().any():
        raise ValueError("Expected one row per assessed pitch")
    if df["group"].isna().any():
        raise ValueError("Exclude unassessable rows before calling analyze()")
    game,ids = pd.factorize(df["game_id"],sort=True)
    cross = pd.Categorical(df["cross"],categories=CROSS).codes.astype(np.int32)
    if game.min()<0 or cross.min()<0 or len(np.unique(cross))!=4:
        raise ValueError("Check game and cross labels")
    y = df[list(FIELDS)].to_numpy(dtype=float)
    if not np.isfinite(y).all():
        raise ValueError("Incomplete outcomes must not be padded or silently excluded")
    np.testing.assert_allclose(y[:,0]-y[:,1],y[:,2],atol=1e-10,rtol=0)
    assert np.isin(y[:,3:],[0.,1.]).all()
    if scope=="ks":
        assert len(ids)==5 and np.array_equal(np.bincount(cross),[237,302,454,599])
    with threadpool_limits(2):
        bootstrap = _bootstrap(scope,game,cross,y)
        adjusted = _adjusted(scope,df,game,cross,y)
    return bootstrap,adjusted
