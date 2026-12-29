"""Frozen recommendation concentration audit. From repository root, see docs/concentration.
Use a verified regular-only replay. Evaluate KS only after writing regular diagnostics.
No policy fitting, frequency targets or changes to the operational model.
"""
import argparse
import hashlib
import json
from itertools import permutations
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from scipy.stats import t

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT / "scripts"))
from v6_policy_study import PARTS, RULES, read_verified
from v6_model import G, P, RID, CODES

SOURCE = ROOT / "data/processed/v7/strategy_01"
X2 = ROOT / "data/processed/triad/pattern"
KO = "64001"
FOCUS = "CH"
MAIN = ["raw", "G", "GE", "GEN", "GEP", "GENP"]
LABELS = dict(zip(CODES, ["직구","슬라이더","투심","체인지업","포크","커브","커터","스위퍼","너클볼"]))
COUNTS = ["actual","M3","M4",*RULES,"X2"]
ORDERS = list(permutations(range(4)))


def save(name, data):
    df = pd.DataFrame(data)
    assert not np.isinf(df.select_dtypes(include="number").to_numpy()).any()
    df.to_csv(OUT / (name+".csv"), encoding="utf-8-sig", index=False, float_format="%.10g")
    return df


def readfolds(folds, replay=None):
    """Check forecast ordering and time boundaries before joining player labels."""
    reg = replay is not None
    meta = json.loads((X2 / ("selection.json" if reg else "pattern.json")).read_text(encoding="utf8"))
    assert meta["winner"] == "x2"
    info = {r["fold"]: r for r in meta["folds"]}
    if reg:
        prev, fresh, audit = read_verified(replay)
    else:
        assert folds == ["KS"]
    dlist, clist = [], []
    offset = 0
    for f in folds:
        rec = info[f]
        assert rec["train_end"] < rec["eval_start"]
        d = pd.read_parquet(SOURCE/f"{f}_pitches.parquet", columns=[
            RID,P,G,"pitcher_name","fielding_team","game_date","valid","code","fold",
            "rv6","count_before","batter_bats","strikes","base_before","outs_before"])
        assert d.valid.all() and d.fold.eq(f).all() and d.game_date.min()==rec["eval_start"]
        columns = [RID,"code","actual","prob","n","cell_n","today_n","m5","lo","hi","score",
                   "limited","alt","raw5","top5","support","top3","top4"]
        c = pd.read_parquet(SOURCE/f"{f}_candidates.parquet", columns=columns)
        keys = "\n".join(c[RID].astype(str)+"|"+c.code.astype(str))
        assert hashlib.sha256(keys.encode()).hexdigest()==rec["key_sha256"]
        pat = pd.read_parquet(X2/f"{f}.parquet", columns=["pattern"]).pattern
        assert len(pat)==len(c) and pat.between(0,1).all()
        c["pattern"] = pat.to_numpy()
        c["parent"] = pd.Index(d[RID]).get_indexer(c[RID])
        assert c.parent.min()>=0 and c.parent.is_monotonic_increasing
        c["parent"] += offset
        offset += len(d)
        clist.append(c)
        dlist.append(d)
    d = pd.concat(dlist,ignore_index=True)
    c = pd.concat(clist,ignore_index=True)
    if reg:
        assert np.array_equal(d[RID],prev[RID])
        np.testing.assert_allclose(d.rv6,prev.rv6,atol=1e-10,rtol=0)
        for k in ["parent",RID,"code","actual","raw5","top5","limited","alt","n","cell_n","today_n"]:
            np.testing.assert_array_equal(c[k],fresh[k])
        for k in ["m5","score","lo","hi","prob"]:
            np.testing.assert_allclose(c[k],fresh[k],atol=3e-8,rtol=2e-6)
            c[k] = fresh[k]
        save("FOLDS", [{k:r[k] for k in ["fold","train_end","first","train_games","train_n","games","pitches",
                                         "candidates","top_changes","max_score_diff"]} for r in audit])
        train_sd = d.fold.map({r["fold"]:r["rv_sd"] for r in audit}).to_numpy()[c.parent]
    else:
        y = np.load(SOURCE / "stack.npz",allow_pickle=False)["y"]
        assert len(y)==213436
        train_sd = y[:,0].std()
    c["E"] = (c.hi-c.lo)/7.84
    c["N"] = train_sd/(2*np.sqrt(c.n+20))
    c["P"] = -.005*np.log(c.prob)
    np.testing.assert_allclose(c.m5+c.E+c.N+c.P,c.score,atol=1e-12,rtol=0)
    assert d[RID].is_unique and not c.duplicated(["parent","code"]).any()
    assert c.code.isin(CODES).all() and d[P].notna().all()
    return d,c


def rerank(d,c):
    i = c.parent.to_numpy()
    starts = np.r_[0,np.flatnonzero(np.diff(i))+1]
    ids = i[starts]
    rows = np.arange(len(i))
    np.testing.assert_allclose(np.add.reduceat(c.pattern.to_numpy(), starts),1,rtol=0,atol=1e-8)
    def best(x):
        val = np.minimum.reduceat(x,starts)
        is_best = x==np.repeat(val,np.diff(np.r_[starts,len(i)]))
        out = np.minimum.reduceat(np.where(is_best,rows,len(i)),starts)
        assert np.isfinite(val).all()
        return out
    m = c.m5.to_numpy()
    e,n,p = (c[k].to_numpy() for k in "ENP")
    assert np.isfinite(np.column_stack([m,e,n,p])).all()
    allowed = ((c.n.ge(15)&(c.prob.ge(.03)|c.cell_n.ge(3)|c.today_n.ge(2)))|
               (c.n.ge(5)&c.cell_n.ge(3))|c.today_n.ge(3)).to_numpy()
    np.testing.assert_array_equal(allowed,~c.limited)
    allowed |= np.bincount(i[allowed],minlength=len(d))[i]==0
    c["open"] = allowed
    idx = {}
    for mask,rule in enumerate(RULES):
        score = m+(e if mask&2 else 0)+(n if mask&4 else 0)+(p if mask&8 else 0)
        idx[rule] = best(np.where(allowed,score,np.inf) if mask&1 else score)
    np.testing.assert_array_equal(idx["raw"],np.flatnonzero(c.raw5))
    np.testing.assert_array_equal(idx["GENP"],np.flatnonzero(c.top5))
    idx.update(M3=np.flatnonzero(c.top3),M4=np.flatnonzero(c.top4),X2=best(-c.pattern.to_numpy()))
    pred = d.iloc[ids].copy()
    pred["actual"] = pred.code
    for k,j in idx.items():
        np.testing.assert_array_equal(i[j],ids)
        pred[k] = c.code.to_numpy()[j]
        if k in MAIN:
            pred["sup_"+k] = c.support.to_numpy()[j]
    matched = i[c.actual.to_numpy()]
    assert len(np.unique(matched))==len(matched)
    np.testing.assert_array_equal(c.loc[c.actual,"code"],d.code.to_numpy()[matched])
    t0 = c[c.code.eq(FOCUS)].set_index("parent")
    pred["eligible_ch"] = pred.index.isin(t0.index[t0.open])
    pred["options"] = np.add.reduceat(allowed.astype(int),starts)
    pred["alternatives"] = np.add.reduceat(c.alt.to_numpy(int),starts)
    # Relative to the best other raw candidate, not adjusted for execution costs.
    v = np.where(c.code.eq(FOCUS),np.inf,m)
    margin = np.minimum.reduceat(v,starts)-t0.m5.reindex(ids).to_numpy()
    pred["ch_edge"] = np.where(np.isfinite(margin),margin,np.nan)
    pred["ch_alt"] = pred.index.isin(t0.index[t0.alt])
    pred["ch_sup"] = pred.index.isin(t0.index[t0.support])
    pred["actual_valid"] = pred.index.isin(matched)
    return pred, pred[pred.actual_valid].copy()


def contribution(a):
    """Exact Shapley decomposition of the change in a scalar or vector of shares."""
    z = np.zeros((4,)+a[0].shape)
    for order in ORDERS:
        mask = 0
        for j in order:
            new = mask | 2**j
            z[j] += (a[new]-a[mask])/len(ORDERS)
            mask = new
    np.testing.assert_allclose(z.sum(axis=0),a[15]-a[0],atol=1e-10)
    return z


def ci(x,game):
    x = np.asarray(x,float)
    u,names = pd.factorize(game)
    n = len(names)
    mu = x.mean()
    if n<2:
        return mu,None,None
    radius = t.ppf(.975,n-1)*np.linalg.norm(np.bincount(u,weights=x-mu))*np.sqrt(n/(n-1))/len(x)
    return mu,mu-radius,mu+radius


def decompose(d,scope):
    periods = [("ALL",d)]
    if scope=="REG":
        periods.extend(d.groupby("fold"))
    results, changes, attrib, coverage, overlap, flows = [],[],[],[],[],[]
    for month,part in periods:
        ko = part[part[P].eq(KO)]
        for group,df in [("all",part),("Ko",ko)]:
            o = df.actual.eq(df.GENP)
            h = df.actual.eq(df.X2)
            same = df.GENP.eq(df.X2)
            overlap.append(dict(month=month,player=group,n=len(df),same_top=same.sum(),
                same_top_wrong=(same&~o).sum(),both=(o&h).sum(),opt_only=(o&~h).sum(),
                pattern_only=(~o&h).sum(),neither=(~o&~h).sum(),pattern_hits=h.sum()))
            assert (o&h).sum()+(same&~o).sum()==same.sum()
        if not len(ko):
            continue
        common = dict(period=month,games=ko[G].nunique(),n=len(ko))
        ch = ko[COUNTS].eq(FOCUS).astype(float)
        results.append(dict(**common,**ch.sum().astype(int).to_dict()))
        w = ko[ko.GENP.eq(FOCUS)]
        raw = ko[ko.raw.eq(FOCUS)]
        coverage.append(dict(**common,CH_eligible=ko.eligible_ch.sum(),only_one=ko.options.eq(1).sum(),
               raw_CH=len(raw),raw_CH_edge_le_01=raw.ch_edge.le(.01).sum(),
               final_CH=len(w),final_CH_with_alternatives=w.alternatives.gt(1).sum(),
               final_CH_supported=w.ch_sup.sum(),CH_and_X2=w.X2.eq(FOCUS).sum(),
               final_CH_outside_raw=(~w.raw.eq(FOCUS)).sum()))
        z = contribution(ch[RULES].to_numpy().T*100)
        for k,v in zip(PARTS,z):
            avg,lo,hi = ci(v,ko[G])
            attrib.append(dict(**common,component=k,pp=avg,lo=lo,hi=hi))
        for a,b in [("raw","G"),("G","GE"),("GE","GEN"),("GE","GEP"),("GEN","GENP"),("GEP","GENP"),("raw","GENP")]:
            v = ch[b]-ch[a]
            avg,lo,hi = ci(v*100,ko[G])
            changes.append(dict(**common,start=a,end=b,added=v.gt(0).sum(),removed=v.lt(0).sum(),
                                delta=v.sum(),pp=avg,lo=lo,hi=hi))
        for (a,b),n in ko.groupby(["raw","GENP"]).size().items():
            flows.append(dict(period=month,raw=a,final=b,count=n))
    for s,rows in zip(["KO","STEPS","SHAPLEY","SUPPORT","OVERLAP","FLOW"],
                      [results,changes,attrib,coverage,overlap,flows]):
        save(scope+"_"+s,rows)
    print(scope,"Ko",results[0],"overlap",overlap[:2],flush=True)

def counts(d):
    pid,names = pd.factorize(d[P],sort=True)
    rows = []
    for r in COUNTS:
        typ = pd.Categorical(d[r],categories=CODES).codes
        assert min(typ)>=0
        rows.append(np.bincount(pid*len(CODES)+typ,minlength=len(names)*len(CODES)))
    a = np.stack(rows).reshape(len(rows),len(names),len(CODES))
    meta = d.groupby(P,sort=True).agg(name=("pitcher_name","first"),
            team=("fielding_team",lambda x:"/".join(sorted(x.unique()))),games=(G,"nunique"),n=(G,"size"))
    assert np.array_equal(meta.index,names) and (a.sum(2)==meta.n.to_numpy()).all()
    return meta,a


def stability(d):
    # Time persistence of the same pitch type, not an independent test after selection.
    def panel(x):
        meta,a = counts(x)
        base = meta.loc[meta.index.repeat(len(CODES))].reset_index()
        base["type"] = np.tile(CODES,len(meta))
        for j,key in enumerate(COUNTS[:3]+MAIN):
            base[key] = a[COUNTS.index(key)].ravel()
        base["gap"] = (base.GENP-base.actual)*100/base.n
        return base
    a = panel(d[d.fold<"2026-09"])
    b = panel(d[d.fold>="2026-09"])
    a = a[(a.n>=300)&a.GENP.eq(a.groupby(P).GENP.transform("max"))]
    z = a.merge(b,on=[P,"type"],how="left",suffixes=("_early","_late"))
    save("PERSISTENCE",z.sort_values("gap_early",ascending=False))


def summarize(d,scope):
    meta,a = counts(d)
    n = meta.n.to_numpy()
    pct = 100*a/n[None,:,None]
    m = pct.max(axis=2)
    hhi = (pct**2).sum(axis=2)/1e4
    dist = np.abs(pct-pct[0]).sum(axis=2)/2
    shap = contribution(pct[3:19])
    assert COUNTS[3:19]==RULES
    f = meta.loc[meta.index.repeat(len(CODES))].reset_index()
    f["type"] = np.tile(CODES,len(meta))
    for j,k in enumerate(COUNTS):
        f[k] = a[j].ravel()
    for j,k in enumerate(PARTS.lower()):
        f["pp_"+k] = shap[j].ravel()
    f["gap_pp"] = 100*(f.GENP-f.actual)/f.n
    f["correction_pp"] = 100*(f.GENP-f.raw)/f.n
    f = f[f[COUNTS].max(axis=1)>0].copy()
    f["most_recommended"] = f.GENP.eq(f.groupby(P).GENP.transform("max"))
    f = f.sort_values(["n",P,"GENP"],ascending=[False,True,False])
    save(scope+"_TYPES",f)
    full = COUNTS.index("GENP")
    most = np.argmax(a[full],axis=1)
    fixed = pct[:,np.arange(len(n)),most]
    ties = (a[full]==a[full].max(axis=1)[:,None]).sum(1)>1
    wide = meta.reset_index()
    wide["top"] = ["/".join(np.array(CODES)[v==v.max()]) for v in a[full]]
    wide["tied"] = ties
    wide["top_pct"] = m[full]
    for j,k in enumerate(COUNTS):
        wide[k+"_pct"] = np.where(ties,np.nan,fixed[j])
        wide[k+"_max"] = m[j]
        wide[k+"_hhi"] = hhi[j]
    wide["gap_pp"] = wide.GENP_pct-wide.actual_pct
    wide["delta_pp"] = wide.GENP_pct-wide.raw_pct
    save(scope+"_PITCHERS",wide.sort_values("gap_pp",ascending=False))
    summary = []
    for cut in ([1,300,500,1000] if scope=="REG" else [1,50]):
        subset = n>=cut
        for j,k in enumerate(COUNTS):
            top,hh,tv = [v[j,subset] for v in (m,hhi,dist)]
            summary.append(dict(threshold=cut,rule=k,pitchers=len(top),pitches=n[subset].sum(),
                mean_max=top.mean(),median_max=np.median(top),weighted_max=np.average(top,weights=n[subset]),
                mean_hhi=hh.mean(),weighted_hhi=np.average(hh,weights=n[subset]),
                mean_tv_pp=tv.mean(),max_ge_70=(top>=70).sum(),max_ge_80=(top>=80).sum(),
                max_ge_90=(top>=90).sum(),gap_ge_20=(np.max(pct[j,subset]-pct[0,subset],axis=1)>=20).sum(),
                gap_ge_30=(np.max(pct[j,subset]-pct[0,subset],axis=1)>=30).sum(),
                hhi_over_actual=(hh>hhi[0,subset]+1e-12).sum(),
                hhi_over_raw=(hh>hhi[3,subset]+1e-12).sum()))
    save(scope+"_LEAGUE",summary)
    if scope=="REG":
        players = []
        for pid,types in f.groupby(P,sort=False):
            row = meta.loc[pid]
            player = dict(id=str(pid),name=row["name"],team=row.team,n=int(row.n),games=int(row.games),types=[])
            for obs in types.to_dict("records"):
                rec = dict(code=obs["type"],**{k:int(obs[k]) for k in ["actual",*MAIN,"X2"]})
                rec.update({k:float(round(obs["pp_"+k],7)) for k in PARTS.lower()})
                player["types"].append(rec)
            players.append(player)
        template = Path(__file__).with_name("concentration.html")
        if template.exists():
            txt = template.read_text(encoding="utf8")
            assert txt.count("__PAYLOAD__")==1
            payload = json.dumps(dict(players=players,labels=LABELS),allow_nan=False,ensure_ascii=False,
                                 separators=(",",":")).replace("<","\\u003c")
            (OUT/"index.html").write_text(txt.replace("__PAYLOAD__",payload),encoding="utf8")
        stability(d)
    print(scope,"pitchers",len(meta),"top gaps",flush=True)
    print(wide[wide.n.ge(500 if scope=="REG" else 50)].nlargest(6,"gap_pp")[
        ["name","n","top","actual_pct","raw_pct","GENP_pct","gap_pp"]].round(3).to_string(index=False))


def run(scope,folder=None):
    regular = scope=="REG"
    d,c = readfolds([f"2026-{m:02d}" for m in range(6,11)] if regular else ["KS"],folder)
    pre,x = rerank(d,c)
    assert len(x)==(138780 if regular else 1592)
    assert len(x[x[P]==KO])==(1743 if regular else 132)
    np.testing.assert_array_equal(x[COUNTS].isna().sum(),0)
    assert x[G].nunique()==(455 if regular else 5)
    if regular:
        assert len(d)==139735 and d.code.isna().sum()==1
    else:
        audit = pd.read_csv(ROOT/"docs/triad/KS_CLASSIFICATION.csv",usecols=[RID,"code","opt","pred"])
        check = audit.set_index(RID,verify_integrity=True).loc[x[RID]]
        np.testing.assert_array_equal(check.to_numpy(),x[["actual","GENP","X2"]].to_numpy())
    ref = json.loads((ROOT/"web/public/static-data/triad_home.json").read_text("utf8"))
    o = x.actual.eq(x.GENP)
    h = x.actual.eq(x.X2)
    triple = dict(O=int(o.sum()),P=int((~o&h).sum()),I=int((~o&~h).sum()))
    assert ref["scopes"]["league" if regular else "ks"]["counts"]==[triple[k] for k in "OPI"]
    totals = []
    for panel,sub in [("predictions",pre),("evaluation",x)]:
        for k in MAIN:
            totals.append(dict(panel=panel,rule=k,all_pitches=len(d),n=len(sub),games=sub[G].nunique(),
                pitchers=sub[P].nunique(),supports=sub["sup_"+k].sum(),raw_switched=sub[k].ne(sub.raw).sum(),
                Ko_n=sub[P].eq(KO).sum(),Ko_CH=(sub[P].eq(KO)&sub[k].eq(FOCUS)).sum()))
    save(scope+"_DENOMINATORS",totals)
    decompose(x,scope)
    summarize(x,scope)
    ko = x[x[P].eq(KO)].copy()
    rows = []
    for key in ["batter_bats","count_before","strikes","base_before"]:
        for label,z in ko.groupby(key):
            rows.append(dict(by=key,value=label,n=len(z),games=z[G].nunique(),
                             **z[COUNTS].eq(FOCUS).sum().to_dict()))
    save(scope+"_KO_CONTEXT",rows)
    print(scope,"verified",len(d),len(pre),len(x),triple,flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("replay",type=Path,help="Folder from scripts/v6_regular_replay.py")
    parser.add_argument("--out",type=Path,default=ROOT/"docs/concentration")
    parser.add_argument("--ks",action="store_true",help="Also explain the archived KS recommendations")
    args = parser.parse_args()
    OUT = args.out
    OUT.mkdir(parents=True,exist_ok=True)
    run("REG",args.replay)
    if args.ks:
        run("KS")
