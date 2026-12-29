"""PATTERN. Fit on prior months only. Save only the two probability vectors, never v7 rows."""
import argparse
import gc
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import t as student
from threadpoolctl import threadpool_limits

P, B, H, K, G, R = "pitcher_id", "batter_id", "batter_bats", "catcher_id", "game_id", "raw_record_id"
C, A = "count_before", "code"
LADDER = [f"b{i}" for i in range(1,9)]
BASE = [*LADDER,"prob"]
MONTHS = [f"2026-{m:02}" for m in range(4,11)]
FIELDS = [R,A,"n","today_n","exp_pa","prior_pa","share5","share10",*BASE]
RULE = ("기존 M2와 B1~B8 중 정규시즌 LogLoss 최저 모형이 기준이다. 확장 모형은 기준 대비 "
        "경기 군집 95% 차이 구간의 상한이 0 미만이고 Brier도 낮아야 채택한다. "
        "둘 다 통과하면 LogLoss가 낮은 쪽을 쓰고 동률이면 포수 제외를 우선한다. "
        "후보 동률은 기존 v7 순서로 정한다.")
REG = "REG2026"


def read(f):
    return json.loads(f.read_text(encoding="utf-8"))


def save(f,o):
    f.write_text(json.dumps(o,ensure_ascii=False,allow_nan=False,indent=1),encoding="utf-8")


def group(v,ix):
    return np.bincount(ix,weights=np.asarray(v,float))[ix]


def norm(v,ix):
    v = np.asarray(v,float)
    return v/group(v,ix)


def history(t):
    """Conditioning cells are defined before fitting. Recent starts use last 3 outings."""
    p = t.drop_duplicates([P,G],keep="last").sort_values(["game_date",G])
    recent = p.groupby(P,sort=False).tail(3)
    t["recent"] = pd.MultiIndex.from_frame(t[[P,G]]).isin(pd.MultiIndex.from_frame(recent[[P,G]]))


def context(z):
    z = z.copy()
    z["dp_state"] = z.on_1b.eq(1) & z.outs_before.lt(2)
    z["risp"] = z.on_2b.eq(1) | z.on_3b.eq(1)
    z["margin"] = z.score_diff_pitching_team.clip(-3,3)
    z["turn"] = z.times_through_order.clip(upper=3)
    z["baserunners"] = z.on_1b+2*z.on_2b+4*z.on_3b
    return z


def design(t,q,c,ix):
    """No response / actual flag enters these features. Same-day fields have a one-pitch lag."""
    from v6_model import CODES
    q,t = context(q),context(t)
    history(t)
    nt = len(t)
    cats = {}

    def encode(k):
        if k not in cats:
            a,b = (t[k],q[k]) if k!=A else (t[A],c[A])
            z,values = pd.factorize(pd.concat([a,b],ignore_index=True),sort=False)
            cats[k] = z[:nt]+1,z[nt:]+1,len(values)+1
        return cats[k]
    action,act,nact = encode(A)
    def cell(keys,weight=None):
        # Encode composite keys without hashing or knowledge of a future response.
        h = np.zeros(nt,dtype=np.int64)
        v = np.zeros(len(q),dtype=np.int64)
        radix = 1
        for k in keys:
            ah,av,r = encode(k)
            h = h*r+ah
            v = v*r+av
            radix *= r
        assert radix*nact < 2**63
        h = h*nact+action
        v = v[ix]*nact+act
        g,unique = pd.factorize(h,sort=False)
        counts = np.bincount(g,weights=weight)
        return np.r_[counts,0][pd.Index(unique).get_indexer(v)]

    b1 = norm(c.b1,ix)
    b2 = norm(c.b2,ix)
    today_n = c.today_n.to_numpy(float)
    b4nc = norm(60*b2+today_n,ix)
    X = {}
    def relative(label,keys,prior,smooth=30,w=None):
        amount = cell(keys,w)
        X[label] = np.log((amount+smooth*prior)/(group(amount,ix)+smooth)/prior)
    X["base"] = np.log(b4nc)
    X["overall"] = np.log(b1/b2)
    X["today"] = np.log(b4nc/b2)
    X["experience"] = np.log1p(c.n.to_numpy(float))/5.
    relative("side",[P,H],b1)
    relative("count",[P,C],b1)
    relative("recent",[P],b1,w=t.recent.to_numpy(float))
    relative("recent_side",[P,H],b2,w=t.recent.to_numpy(float))
    for name,keys in [
        ("outs",["outs_before"]),("runners",["baserunners"]),("state",["state_before",H]),
        ("dp",["dp_state"]),("risp",["risp"]),("margin",["margin"]),("late",["late"]),
        ("role",["starter"]),("workload",["workload",H]),("inning",["phase"]),("turn",["turn",H]),
        ("previous",["prev",H]),("lag1",["lag1",H]),("lag2",["seq2"]),("lag3",["seq3"]),
        ("response",["lag1","response",C]),("matchup",[B]),("repeat_match",[B,"prior_pa_seen"])
    ]:
        relative(name,[P,*keys],b2)
    # Plate appearances for that batter ending with a hit, and swing outcomes,
    # are estimated from previous months, never the current encounter.
    nb = cell([B])
    swings = cell([B],t.is_swing.to_numpy(float))
    for key,signal,den in [
        ("swing",t.is_swing,nb),("miss",t.whiff,swings),("contact",t.contact,nb),
        ("hit_end",t.hit+t.xbh,nb)
    ]:
        num = cell([B],signal.to_numpy(float))
        X[key] = (num+30*signal.sum()/(t.is_swing.sum() if key=="miss" else len(t)))/(den+30)
    X["repeat_pa"] = np.log1p(c.exp_pa.to_numpy(float))
    X["prior_pa"] = np.log1p(c.prior_pa.to_numpy(float))
    X["game"] = np.log1p(today_n)
    for j in (5,10):
        share = c[f"share{j}"].to_numpy(float)
        X[f"share{j}"] = np.where(np.isfinite(share),share-b4nc,0.)
    for k in ("lag1","lag2","lag3","prev"):
        X["same_"+k] = (q[k].to_numpy()[ix]==c.code.to_numpy()).astype(float)
    # Shift once within each game-pitcher-type. Never attach the realized
    # measurement for the pitch being predicted. Missing cells contribute no shift.
    phys = ["speed","px","pz","x","z"]
    previous = t.groupby([P,A],sort=False)[phys].mean().reindex(
        pd.MultiIndex.from_arrays([q[P].to_numpy()[ix],c.code])).to_numpy()
    changes = np.zeros_like(previous)
    observed = np.zeros_like(previous)
    grp = q.groupby([G,P],sort=False).ngroup()
    for code in CODES:
        mask = c.code.eq(code).to_numpy()
        if not mask.any():
            continue
        values = q[phys].where(q.code.eq(code))
        past = values.fillna(0.).groupby(grp,sort=False).cumsum().groupby(grp,sort=False).shift()
        n = values.notna().astype(float).groupby(grp,sort=False).cumsum().groupby(grp,sort=False).shift()
        pos = ix[mask]
        diff = (past.to_numpy()[pos]-n.to_numpy()[pos]*previous[mask])/(n.to_numpy()[pos]+3.)
        changes[mask] = np.nan_to_num(diff)
        observed[mask] = np.isfinite(diff) & (n.to_numpy()[pos]>0)
    for j,k in enumerate(phys):
        delta = changes[:,j]/[3,5,5,1,1][j]
        X["delta_"+k] = delta
        X["abs_"+k] = abs(delta)
        if k in ("speed","px","x"):
            X["obs_"+k] = observed[:,j]
    width = len(X)
    # Only these final terms use catcher identities. X1 is separately fitted.
    league = np.bincount(action,minlength=nact)[act].astype(float)+1.
    league = norm(league,ix)
    for name,keys in [("catcher",[K]),("catcher_count",[K,C]),("catcher_prev",[K,"prev"])]:
        relative(name,keys,league,80)
    for name,keys in [("battery",[P,K]),("battery_side",[P,K,H]),("battery_count",[P,K,C]),
                      ("battery_prev",[P,K,"prev"]),("battery_state",[P,K,"state_before"])]:
        relative(name,keys,b2,60)
    X["battery_adaptive"] = np.log(norm(c.b4,ix)/b4nc)
    x = np.column_stack(list(X.values()))
    assert np.isfinite(x).all()
    return x,list(X),width,b4nc


def score(x,ix,beta):
    eta = x[:,:len(beta)]@beta
    peak = np.full(ix.max()+1,-np.inf)
    np.maximum.at(peak,ix,eta)
    return norm(np.exp(eta-peak[ix]),ix)


def train(stack,nc):
    x = np.vstack([a[0] for a in stack])
    counts = np.concatenate([a[1] for a in stack])
    y = np.concatenate([a[2] for a in stack]).astype(float)
    ix = np.repeat(np.arange(len(counts)),counts)
    assert np.array_equal(np.bincount(ix,weights=y),np.ones(len(counts)))
    # Penalize deviations from the no-catcher adaptive base; sum-scale L2.
    x = np.ascontiguousarray(x)
    out = {}
    for label,width in [("x1",nc),("x2",x.shape[1])]:
        sub = np.ascontiguousarray(x[:,:width])
        prior = np.zeros(width)
        prior[0] = 1.
        scaling = np.linalg.inv(np.linalg.cholesky(sub.T@sub/6+100*np.eye(width))).T
        def objective(z):
            b = prior+scaling@z
            p = score(sub,ix,b)
            penalty = b-prior
            loss = -np.log(p[y>0]).sum()+50*(penalty@penalty)
            return loss,scaling.T@(sub.T@(p-y)+100*penalty)
        fit = minimize(objective,np.zeros(width),method="L-BFGS-B",jac=True,
                       options={"maxiter":130,"ftol":1e-10,"maxcor":18})
        assert fit.success,fit.message
        out[label] = (prior+scaling@fit.x).tolist()
    return out


def reproduce(t,q):
    from v6_model import expand,usage
    from v7_model import exposures,choice_ladder
    c = expand(q,t)
    usage(t,c,q)
    exposures(q,c)
    choice_ladder(t,q,c)
    return c[FIELDS+["actual"]].copy()


def index(q,c):
    ix = pd.Index(q[R]).get_indexer(c[R])
    assert ix.min()>=0 and not c.duplicated([R,A]).any() and (np.diff(ix)>=0).all()
    assert np.array_equal(c.actual.to_numpy(),c.code.to_numpy()==q.code.to_numpy()[ix])
    return ix


def fingerprint(c):
    keys = c[R].astype(str)+"|"+c.code.astype(str)
    return hashlib.sha256("\n".join(keys).encode()).hexdigest()


def check_future(t,q,coef,names):
    from v7_model import describe
    # Use the complete June histories. Current/future post-pitch observations
    # change, but earlier pitches and pre-pitch covariates are left intact.
    mask = q.game_pitch_seq.ge(81)
    probe = q.game_pitch_seq.eq(81)
    def predict(d):
        d = d.copy()
        pa = d.groupby([G,"pa_id",P,B],sort=False)
        for j in (1,2,3):
            d[f"lag{j}"] = pa.code.shift(j).fillna("-")
        d["prev"] = d.groupby([G,P],sort=False).code.shift().fillna("-")
        d = describe(d)
        c = reproduce(t,d)
        ix = index(d,c)
        target = probe.to_numpy()[ix]
        x,k,_,_ = design(t,d,c,ix)
        assert names==k
        return c.loc[target,[R,A]].reset_index(drop=True),x[target],{
            key:score(x,ix,b)[target] for key,b in coef.items()}
    ref,x,orig = predict(q)
    perturbed = q.copy()
    perturbed.loc[mask,A] = np.where(q.loc[mask,A].eq("FF"),"CU","FF")
    perturbed.loc[mask,"pitch_type_code"] = perturbed.loc[mask,A]
    for col in ("speed","px","pz","x","z","speed_kmh","plate_x_ft","plate_z_ft","pfx_x_cm","pfx_z_cm"):
        perturbed.loc[mask,col] = 1000.
    perturbed.loc[mask,["pitch_result_raw","pitch_result_text"]] = "S"
    perturbed.loc[mask,"is_swing"] = ~q.loc[mask,"is_swing"].astype(bool)
    compare,xt,future = predict(perturbed)
    assert ref.equals(compare)
    diff = max(abs(future[k]-orig[k]).max() for k in coef)
    xdiff = abs(xt-x).max()
    catcher = q.copy()
    catcher[K] = "__MASK__"
    compare,_,dropped = predict(catcher)
    assert ref.equals(compare)
    c_diff = abs(dropped["x1"]-orig["x1"]).max()
    c_full = abs(dropped["x2"]-orig["x2"]).max()
    assert max(diff,xdiff,c_diff)<1e-12 and c_full>0
    return dict(games=int(probe.sum()),pitches=int(ref[R].nunique()),candidates=len(ref),
                altered_rows=int(mask.sum()),max_feature_change=float(xdiff),max_change=float(diff),
                masked_catcher_x1=float(c_diff),masked_catcher_x2=float(c_full))


def fold_data(folder,f):
    q = pd.read_parquet(folder/f"{f}_pitches.parquet")
    c = pd.read_parquet(folder/f"{f}_candidates.parquet",columns=FIELDS+["actual"])
    assert q.fold.eq(f).all() and q.dataset.eq("KS2026" if f=="KS" else REG).all()
    assert c.index.equals(pd.RangeIndex(len(c)))
    return q,c


def estimate(folder,out):
    from v6_regular_replay import regular_source
    from v7_model import describe
    d = describe(regular_source()[0])
    assert len(d)==221538 and d.dataset.eq(REG).all()
    stack = []
    manifest = {"rule":RULE,"folds":[]}
    for f in MONTHS:
        now = time.perf_counter()
        t = d.loc[d.valid & d.fold.lt(f) & d.code.notna()].copy()
        if f in MONTHS[:2]:
            q = d.loc[d.fold.eq(f)].reset_index(drop=True)
            c = reproduce(t,q)
        else:
            q,c = fold_data(folder,f)
            assert np.array_equal(q[R],d.loc[d.fold.eq(f),R])
        assert t.game_date.max()<q.game_date.min() and not set(t[G]).intersection(q[G])
        ix = index(q,c)
        x,names,nc,_ = design(t,q,c,ix)
        if not stack:
            manifest.update(features=names,nc=nc)
        assert names==manifest["features"]
        actual = c.actual.to_numpy()
        known = q.valid.to_numpy() & (np.bincount(ix,weights=actual,minlength=len(q))>0)
        meta = dict(fold=f,train_end=t.game_date.max(),eval_start=q.game_date.min(),
                    candidates=len(c),key_sha256=fingerprint(c),n=int(known.sum()),
                    train_n=sum(len(a[1]) for a in stack))
        if f in MONTHS[2:]:
            assert meta["train_n"]==read(folder/f"{f}_info.json")["stack_n"]
            meta["coef"] = train(stack,nc)
            for name,beta in meta["coef"].items():
                beta = np.asarray(beta)
                print(f,name,"normalization",float(abs(group(score(x,ix,beta),ix)-1.).max()),flush=True)
            if f==MONTHS[2]:
                manifest["leakage"] = check_future(t,q,meta["coef"],names)
                print(manifest["leakage"],flush=True)
        manifest["folds"].append(meta)
        stack.append((x[known[ix]],np.bincount(ix,minlength=len(q))[known],actual[known[ix]]))
        save(out/"fit.partial.json",manifest)
        del x,q,c,t
        gc.collect()
        print(f,meta["n"],"trained",meta["train_n"],round(time.perf_counter()-now,1),"s",flush=True)
    manifest["final"] = train(stack,nc)
    save(out/"fit.json",manifest)
    (out/"fit.partial.json").unlink()
    print("Regular-only coefficients frozen.",flush=True)


def options():
    ap = argparse.ArgumentParser()
    ap.add_argument("step",choices=["fit","validate","regular","ks"])
    ap.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    ap.add_argument("--out",type=Path)
    args = ap.parse_args()
    sys.path.insert(0,str(args.root/"scripts"))
    folder = args.root/"data/processed/v7/strategy_01"
    out = args.out or args.root/"data/processed/triad/pattern"
    out.mkdir(exist_ok=True,parents=True)
    return args.step,folder,out




def pack(q,c,ix,key,prob,known):
    """Return one row per measured decision, using existing candidate order to break ties."""
    y = c.actual.to_numpy()
    ranks = pd.Series(prob).groupby(ix).rank("first",ascending=False).to_numpy()
    selected = y & known[ix]
    high = (ranks==1) & known[ix]
    assert np.array_equal(ix[selected],np.flatnonzero(known))
    assert np.array_equal(ix[high],ix[selected])
    return pd.DataFrame({
        "logloss":-np.log(prob[selected]),
        "brier":1.+group(prob*prob,ix)[selected]-2.*prob[selected],
        "top1":ranks[selected]==1,
        "top2":ranks[selected]<=2,
        "high":prob[high],
        "pred":c.code.to_numpy()[high],
        "actual_p":prob[selected]
    })


def summary(frame):
    correct = frame.top1.to_numpy(float)
    high = frame.high.to_numpy(float)
    bins = np.minimum((high*10).astype(int),9)
    ece = abs(np.bincount(bins,weights=high-correct)).sum()/len(high)
    return dict(n=len(high),logloss=float(frame.logloss.mean()),brier=float(frame.brier.mean()),
                top1_pct=float(100*correct.mean()),top2_pct=float(100*frame.top2.mean()),ece=float(ece))


def cluster(diff,games):
    ids,distinct = pd.factorize(games)
    n = len(distinct)
    mu = float(np.mean(diff))
    if n<2:
        return mu,None,None
    parts = np.bincount(ids,weights=diff-mu)
    width = float(student.ppf(.975,n-1)*np.sqrt(n/(n-1)*np.dot(parts,parts))/len(diff))
    return mu,mu-width,mu+width


def select(rows,meta,ref):
    main = []
    baseline = rows[ref]
    for key,frame in rows.items():
        delta,lo,hi = cluster((frame.logloss-baseline.logloss).to_numpy(),meta[G])
        main.append(dict(stage=key,**summary(frame),delta=delta,lo=lo,hi=hi))
    return main


def detailed(meta,rows,prob_by_type,stages):
    from v6_model import CODES
    by_pitcher,by_type,bins_out = [],[],[]
    for key in stages:
        scorecard = rows[key]
        for pid,sub in meta.groupby(P):
            values = scorecard.loc[sub.index]
            by_pitcher.append(dict(stage=key,pitcher_id=pid,pitcher_name=sub.pitcher_name.iloc[0],
                                   games=sub[G].nunique(),**summary(values)))
        for j,code in enumerate(CODES):
            p = np.concatenate([v[key][:,j] for v in prob_by_type])
            actual = meta.code.eq(code).to_numpy()
            predicted = scorecard.pred.eq(code).to_numpy()
            tp = (predicted & actual).sum()
            # A structural zero outside that pitcher's repertoire counts as
            # zero mass, not a missing estimate in this conditional evaluation.
            prob_observed = np.where(actual,p,1.-p)
            assert prob_observed.min()>0
            buckets = np.minimum((p*10).astype(int),9)
            ece = abs(np.bincount(buckets,weights=p-actual)).sum()/len(p)
            by_type.append(dict(stage=key,code=code,n=len(meta),actual_n=actual.sum(),top1_n=predicted.sum(),
                observed_pct=100*actual.mean(),expected_pct=100*p.mean(),
                top1_precision_pct=100*tp/predicted.sum() if predicted.any() else None,
                top1_recall_pct=100*tp/actual.sum() if actual.any() else None,
                one_vs_rest_brier=np.mean((actual-p)**2),one_vs_rest_logloss=-np.log(prob_observed).mean(),
                one_vs_rest_ece=ece))
        ids = np.minimum((scorecard.high.to_numpy()*10).astype(int),9)
        for k in range(10):
            sub = scorecard.loc[ids==k]
            bins_out.append(dict(stage=key,bin=k,low=k/10,high=(k+1)/10,n=len(sub),
                                 forecast=sub.high.mean(),observed=sub.top1.mean()))
    return by_pitcher,by_type,bins_out


def report(folder,out,ks):
    from v6_regular_replay import regular_source
    from v7_model import describe
    from v6_model import CODES
    fitted = read(out/"fit.json")
    stages = [*BASE,"x1","x2"]
    if ks:
        # Disallow applying any new coefficients or threshold to a prior selection.
        frozen = read(out/"selection.json")
        assert frozen["fit_sha256"]==hashlib.sha256((out/"fit.json").read_bytes()).hexdigest()
        assert frozen["rule"]==RULE
        ref,winner = frozen["reference"],frozen["winner"]
        folds = ["KS"]
    else:
        folds = MONTHS[2:]
    d = describe(regular_source()[0])
    summaries,grouped,prob_by_type,frames,info = [],{key:[] for key in stages},[],[],[]
    saved = {}
    for f in folds:
        q,c = fold_data(folder,f)
        ix = index(q,c)
        t = d.loc[d.valid & d.fold.lt(f) & d.code.notna()].copy()
        assert t.game_date.max()<q.game_date.min()
        if not ks:
            m = next(o for o in fitted["folds"] if o["fold"]==f)
            assert m["key_sha256"]==fingerprint(c) and m["candidates"]==len(c)
        coefficients = fitted["final"] if ks else m["coef"]
        x,names,nc,_ = design(t,q,c,ix)
        assert names==fitted["features"] and nc==fitted["nc"]
        probs = {k:norm(c[k],ix) for k in BASE}
        probs.update({k:score(x,ix,b) for k,b in coefficients.items()})
        train_end = t.game_date.max()
        del x,t
        n = np.bincount(ix,minlength=len(q))
        seen = np.bincount(ix,weights=c.actual,minlength=len(q))>0
        valid = q.valid.to_numpy()
        known = valid & seen
        frame = q.loc[known,[R,G,P,"pitcher_name",A,"fold"]].reset_index(drop=True)
        frames.append(frame)
        candidates = {}
        code_num = pd.Categorical(c.code,categories=CODES).codes
        assert code_num.min()>=0
        for key,a in probs.items():
            assert np.isfinite(a).all() and a.min()>0 and abs(group(a,ix)-1).max()<1e-12
            result = pack(q,c,ix,key,a,known)
            grouped[key].append(result)
            summaries.append(dict(fold=f,stage=key,**summary(result)))
            mat = np.zeros((len(q),len(CODES)))
            mat[ix,code_num] = a
            candidates[key] = mat[known]
        prob_by_type.append(candidates)
        info.append(dict(fold=f,n=int(known.sum()),total=len(q),games=q[G].nunique(),candidates=len(c),
                         train_end=train_end,eval_start=q.game_date.min(),key_sha256=fingerprint(c),
                         invalid=int((~valid).sum()),empty=int((valid & (n==0)).sum()),
                         outside=int((valid & (n>0) & ~seen).sum())))
        saved[f] = probs
        print(f,"rows",len(q),"measured",int(known.sum()),"x2",summaries[-1]["logloss"],flush=True)
    meta = pd.concat(frames,ignore_index=True)
    rows = {k:pd.concat(vec,ignore_index=True) for k,vec in grouped.items()}
    assert meta[R].is_unique
    if not ks:
        assert len(meta)==138780 and meta[G].nunique()==455
        ref = min(BASE,key=lambda k:rows[k].logloss.mean())
    result = select(rows,meta,ref)
    if not ks:
        archive = read(folder/"regular_validated.json")["validation"]["selection"]
        for previous in archive:
            new = next(row for row in result if row["stage"]==previous["stage"])
            assert abs(new["logloss"]-previous["logloss"])<1e-7
            assert abs(new["brier"]-previous["brier"])<1e-7
        qualified = [row for row in result if row["stage"] in ("x1","x2") and row["hi"]<0
                     and row["brier"]<rows[ref].brier.mean()]
        winner = min(qualified,key=lambda row:row["logloss"])["stage"] if qualified else ref
        frozen = dict(reference=ref,winner=winner,rule=RULE,regular=result,folds=info,
                      leakage=fitted["leakage"],fit_sha256=hashlib.sha256((out/"fit.json").read_bytes()).hexdigest())
        save(out/"selection.json",frozen)
    else:
        assert len(meta)==1592 and meta[G].nunique()==5
        frozen.update(ks=result,folds=frozen["folds"]+info)
    print("Selected",winner,"reference",ref,"sample",len(meta),flush=True)
    for row in result:
        print(row["stage"],*(f"{row[k]:.7f}" for k in ("logloss","brier","top1_pct","top2_pct","ece","delta","lo","hi")),flush=True)
    for f,prob in saved.items():
        final = pd.DataFrame(dict(pattern=prob[winner],pattern_with_catcher=prob["x2"],
                                  pattern_no_catcher=prob["x1"]),dtype=np.float64)
        path = out/f"{f}.parquet"
        final.to_parquet(path,index=False,compression="zstd",use_dictionary=False)
        assert pd.read_parquet(path).equals(final)
    by_pitcher,by_type,bins = detailed(meta,rows,prob_by_type,stages)
    for name,table in [("SCORES",result),("MONTH",summaries),("PITCHER",by_pitcher),("TYPE",by_type),("CALIBRATION",bins)]:
        suffix = "KS" if ks else "REG"
        pd.DataFrame(table).to_csv(out/f"PATTERN_{suffix}_{name}.csv",index=False,encoding="utf-8-sig",float_format="%.10g")
    save(out/"pattern.json",frozen)

if __name__=="__main__":
    step,folder,out = options()
    with threadpool_limits(2):
        if step in ("fit","regular"):
            estimate(folder,out)
        if step in ("validate","regular","ks"):
            report(folder,out,step=="ks")
