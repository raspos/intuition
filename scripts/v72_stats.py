"""Inference on existing O, P and union matches. This module never refits pitch forecasts.

Each OLS fit uses exactly one non-match indicator or one continuous predictor.
The cluster score vectors remain aligned across fits, including across the two
different denominators for OPS. All unscaled coefficients are in original units.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from scipy.stats import t as student
from threadpoolctl import threadpool_limits


EXPERIMENTS = ("O","P","D")
PITCH = ("rv6","expected","residual","whiff","strike","ball","is_in_play")
SLOPES = (("O","rv_rank"),("O","rv_gap"),("P","pattern"),("P","pattern_rank"),
          ("P","prob_gap"),("P","surprise"))
SPECS = ("raw","context","with_type")
# Use exact observed levels, including extra innings. Today is linear in prior
# pitches, the only non-categorical adjustment. A catcher effect is shared
# across his batteries. Actual pitch type enters the final specification only.
CONTROLS = ("pitcher_id","batter_id","catcher_id","count_before","base_before",
            "outs_before","inning","score_diff_pitching_team","times_through_order")
CONTRASTS = ((1,0),(2,0),(2,1))


@dataclass
class Fit:
    unit: str
    n: int
    groups: int
    pas: int
    rank: int
    matches: np.ndarray
    coefficient: np.ndarray
    game: np.ndarray
    pa: np.ndarray
    scale: float | None
    xsd: np.ndarray


def _residualize(x,df,spec):
    """Project X and Y on the same nuisance span, retaining its numerical rank."""
    n = len(df)
    if spec=="raw":
        return x-x.mean(axis=0),1
    # Full category blocks allow dependencies such as player × hand or a
    # pitcher who faces only one opposing lineup. Solve on the column span.
    cols = []
    width = 0
    for k in CONTROLS+(("code",) if spec=="with_type" else ()):
        index,levels = pd.factorize(df[k],sort=True)
        if (index<0).any():
            raise ValueError(f"Missing level for {k}")
        cols.append(index.astype(np.int32)+width)
        width += len(levels)
    today = df.today.to_numpy(dtype=float)
    if not np.isfinite(today).all():
        raise ValueError("Missing cumulative pitch count")
    cols.append(np.full(n,width,dtype=np.int32))
    columns = np.column_stack(cols)
    values = np.ones(columns.shape)
    values[:,-1] = (today-today.mean())/max(float(today.std()),1.)
    ptr = np.arange(n+1,dtype=np.int32)*len(cols)
    z = csr_matrix((values.ravel(),columns.ravel(),ptr),shape=(n,width+1))
    gram = (z.T@z).toarray()
    eig,vec = np.linalg.eigh(gram)
    keep = eig>np.finfo(float).eps*len(eig)*eig[-1]
    basis = vec[:,keep]
    coef = basis@((basis.T@(z.T@x))/eig[keep,None])
    return x-z@coef,int(keep.sum())


def _fit(df,spec,unit,x,targets,game,pa):
    """Use Frisch–Waugh–Lovell to fit each predictor in a separate regression."""
    n,p = x.shape
    y = np.column_stack(list(targets.values())).astype(float)
    data = np.column_stack([x,y])
    if not np.isfinite(data).all():
        raise ValueError("A classified observation is missing an outcome or exposure")
    centered,rank_z = _residualize(data,df,spec)
    rank = rank_z+1
    xr,yr = centered[:,:p],centered[:,p:]
    denom = (xr*xr).sum(axis=0)
    if n<=rank or (denom<1e-12).any():
        raise ValueError(f"Contrast not identified in {unit}/{spec}")
    coefficients = (xr.T@yr)/denom[:,None]
    gx,px = (int(np.unique(g).size) for g in (game,pa))
    if min(gx,px)<=1:
        raise ValueError("Insufficient clusters")
    count = n-x[:,:3].sum(axis=0).astype(int)
    sd_x = x.std(axis=0,ddof=1)
    def scores(influence,index,g):
        # Use global cluster ids, so missing clusters have zero score for an
        # outcome with a smaller denominator. This also permits linear combinations.
        scale = np.sqrt(g/(g-1)*(n-1)/(n-rank))
        return np.column_stack([np.bincount(index,weights=w) for w in influence.T])*scale
    fits = {}
    for j,name in enumerate(targets):
        beta = coefficients[:,j]
        influence = xr*(yr[:,j,None]-xr*beta)/denom
        fits[name] = Fit(unit,n,gx,px,rank,count,beta,scores(influence,game,gx),
                         scores(influence,pa,px),float(y[:,j].std(ddof=1)),sd_x)
    return fits


def _ops(obp,slg):
    # OPS is the sum of two fitted contrasts, not a mean over arbitrary
    # per-PA ratios. The AB sample is a subset of the OBP sample.
    def add(a,b):
        padded = a.copy()
        padded[:len(b)] += b
        return padded
    return Fit("obp_den+ab",obp.n,min(obp.groups,slg.groups),min(obp.pas,slg.pas),
               None,obp.matches,obp.coefficient+slg.coefficient,
               add(obp.game,slg.game),add(obp.pa,slg.pa),None,obp.xsd)


def _targets(df):
    terminal = df.pa_end.to_numpy(bool)
    result = df.pa_outcome_category
    bases = result.map({"1B":1,"2B":2,"3B":3,"HR":4}).fillna(0).to_numpy(float)
    hit = bases>0
    ab = terminal & result.isin(["1B","2B","3B","HR","ERR","OUT","GDP","FC","SO"]).to_numpy()
    free = terminal & result.isin(["BB","IBB","HBP"]).to_numpy()
    sf = terminal & df.sf.eq(1).to_numpy()
    obp = ab|free|sf
    if int(obp.sum())!=int(ab.sum()+free.sum()+sf.sum()):
        raise ValueError("Overlapping OBP denominator categories")
    swing = df.is_swing.to_numpy(bool)
    if (df.whiff.to_numpy(float)>swing).any():
        raise ValueError("Whiff outside swing denominator")
    yield "pitch",np.ones(len(df),bool),{k:df[k].to_numpy(float) for k in PITCH}
    yield "swing",swing,{"whiff_swing":df.whiff.to_numpy(float)[swing]}
    yield "terminal_pa",terminal,{"k":df.k.to_numpy(float)[terminal],"walk":df.bb.to_numpy(float)[terminal]}
    yield "ab",ab,{"avg":hit[ab],"slg":bases[ab]}
    yield "obp_den",obp,{"obp":(hit|free)[obp]}


def _interval(estimate,score,clusters):
    se = float(np.linalg.norm(score))
    if se<1e-14:
        return se,None,None,None
    half = float(student.ppf(.975,clusters-1))*se
    p = float(2*student.sf(abs(estimate)/se,clusters-1))
    return se,estimate-half,estimate+half,p


def _records(scope,spec,fits):
    for field,fit in fits.items():
        # Each tuple is (primary indicator index, comparison indicator index,
        # experiment, test class, predictor). Slopes only use per-pitch outcomes.
        jobs = [(j,None,e,"contrast","nonmatch") for j,e in enumerate(EXPERIMENTS)]
        jobs.extend((a,b,EXPERIMENTS[a],"paired","nonmatch") for a,b in CONTRASTS)
        if fit.unit=="pitch":
            jobs.extend((j,None,e,"slope",k) for j,(e,k) in enumerate(SLOPES,3))
        for a,b,experiment,kind,predictor in jobs:
            primary = EXPERIMENTS.index(experiment)
            def effect(arr):
                return arr[...,a] if b is None else arr[...,a]-arr[...,b]
            diff = float(effect(fit.coefficient))
            se,lo,hi,p = _interval(diff,effect(fit.game),fit.groups)
            pa_se,pa_lo,pa_hi,pa_p = _interval(diff,effect(fit.pa),fit.pas)
            std = None
            if fit.scale is not None and fit.scale>0:
                factor = fit.xsd[a] if kind=="slope" else 1.
                std = float(diff*factor/fit.scale)
            row = dict(scope=scope,experiment=experiment,kind=kind,spec=spec,field=field,
                       predictor=predictor,other=None if b is None else EXPERIMENTS[b],
                       unit=fit.unit,n=fit.n,n_match=int(fit.matches[primary]),
                       n_nonmatch=int(fit.n-fit.matches[primary]),games=fit.groups,
                       pa_clusters=fit.pas,rank=fit.rank,diff=diff,effect=std,se=se,lo=lo,hi=hi,p=p,
                       pa_se=pa_se,pa_lo=pa_lo,pa_hi=pa_hi,pa_p=pa_p)
            if b is not None:
                row.update(other_n_match=int(fit.matches[b]),other_n_nonmatch=int(fit.n-fit.matches[b]),
                           cov_ab=float(fit.game[:,a]@fit.game[:,b]))
                var = fit.game[:,a]@fit.game[:,a]+fit.game[:,b]@fit.game[:,b]-2*row["cov_ab"]
                np.testing.assert_allclose(se**2,var,rtol=1e-9,atol=1e-14)
            if field=="ops":
                slg = fits["slg"]
                row.update(ab_n=slg.n,ab_match=int(slg.matches[primary]),ab_nonmatch=int(slg.n-slg.matches[primary]))
            yield row


def _holm(rows):
    # All game-clustered two-sided p-values within this cohort, including
    # continuous analyses and pairwise contrasts. No independence assumption.
    tested = sorted((r for r in rows if r["p"] is not None),key=lambda r:r["p"])
    last = 0.
    for j,row in enumerate(tested):
        last = max(last,min(1.,(len(tested)-j)*row["p"]))
        row["p_holm"] = last
    for row in rows:
        row.setdefault("p_holm",None)
        row["family_n"] = len(tested)


def analyze(df,scope):
    """Return regression records for one complete classified cohort."""
    if scope not in ("league","roster","ks"):
        raise ValueError(f"Unknown scope {scope}")
    if df.raw_record_id.duplicated().any() or df["group"].isna().any():
        raise ValueError("Provide one row per classified pitch")
    if df[["code","opt","pred","pa_id","game_id","pa_end","is_swing"]].isna().any().any():
        raise ValueError("Missing identity, group or denominator information")
    opt = df.code.eq(df.opt).to_numpy(bool)
    pred = df.code.eq(df.pred).to_numpy(bool)
    nonmatch = np.column_stack([~opt,~pred,~(opt|pred)]).astype(float)
    if scope=="ks":
        np.testing.assert_array_equal(nonmatch.sum(axis=0),[1053,836,599])
    slopes = df[[s for _,s in SLOPES]].to_numpy(float)
    np.testing.assert_allclose(df.surprise,-np.log2(df.pattern),atol=1e-10,rtol=0)
    game = pd.factorize(df.game_id,sort=True)[0]
    pa = df.groupby(["game_id","pa_id"],sort=False).ngroup().to_numpy()
    outputs = []
    with threadpool_limits(2):
        for spec in SPECS:
            fits = {}
            for unit,valid,targets in _targets(df):
                x = nonmatch[valid]
                if unit=="pitch":
                    x = np.column_stack([x,slopes])
                fits.update(_fit(df.loc[valid],spec,unit,x,targets,game[valid],pa[valid]))
            fits["ops"] = _ops(fits["obp"],fits["slg"])
            outputs.extend(_records(scope,spec,fits))
    _holm(outputs)
    return outputs
