"""Chronological Model C replay. All raw input is read-only. Outputs stay in processed/wf/.
Run from repository root: python scripts/walk_forward.py [--fit] [--compare] [--audit]
"""
import argparse
import gc
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from threadpoolctl import threadpool_limits

import intuition_v3_720g_models as v
from enrich_and_model import EVENT_LW

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data/processed"
OUT = PROC / "wf"
FOLDS = [f"2026-{m:02d}" for m in range(6, 11)] + ["KS"]
VERSION = "Model C · v3.0.0-720G-8LVL-ADAPT / WF1"
# Fixed before scoring. Only the historic KS replay admits two out-of-set pitches.
ALPHA = 40000.
M = 15
DELTA = .01
RARE = .05

class FastStore(v.Hierarchical8LevelStore):
    @staticmethod
    def _agg_dict(df, group_cols):
        # Same six moments as v3, including its population variance floor.
        g = df.assign(_sq=df.pitch_rv**2).groupby(group_cols, observed=True).agg(
            n=("pitch_rv", "size"), rv=("pitch_rv","mean"), sq=("_sq","mean"),
            wh=("is_whiff","mean"), st=("is_strike_gained","mean"), zn=("in_strike_zone","mean"))
        return {k:(n,rv,max(1e-5,sq-rv*rv),w,s,z) for k,n,rv,sq,w,s,z in g.itertuples(name=None)}

def load():
    path = PROC / "enriched_pitches.parquet"
    names = pq.ParquetFile(path).schema_arrow.names
    fields = names[:names.index("dataset")+1]
    d = pd.read_parquet(path, columns=fields)
    assert d.raw_record_id.is_unique and d.dataset.value_counts().to_dict() == {"REG2026":221538,"KS2026":1592}
    return d

def historical_rv(df, rv_map):
    before = df.count_before.map(rv_map).fillna(0.)
    after = np.where(df.is_pa_last_pitch, df.pa_outcome_category.map(EVENT_LW).fillna(0.),
                     df.count_after.map(rv_map).fillna(0.))
    df["pitch_rv"] = (after - before).round(4)

def train_model(tr):
    store = FastStore().fit(tr)
    folds = tr.game_id.map({g:i%4 for i,g in enumerate(tr.game_id.unique())})
    parts = []
    for k in range(4):
        st = FastStore().fit(tr[folds!=k])
        parts.append(v.attach_hierarchical_features(tr[folds==k], st))
        del st
    h = pd.concat(parts).loc[tr.index]
    x = v.build_adaptive_matrix(tr,h,store=store)
    prior = h.hier_rv.to_numpy()
    y = tr.pitch_rv.to_numpy()
    models,mu,sd = v.fit_bootstrap_ridge_ensemble(x,prior,y,n_members=M,alpha=ALPHA)
    z = (v.ridge_design_matrix(x)-mu)/sd
    beta = np.array([np.r_[r.intercept_,r.coef_] for r in models])
    return store,z,y-prior,beta,mu,sd

def selection_stats(tr, c, store):
    # Ex-ante, common to both periods. Smoothed usage, independent of the RV rank.
    # P(pitch | pitcher, hand, count) shrinks toward mean of 2 marginals (12 pseudo-pitches).
    p = c.pitcher_id
    pt = c.pitch_type_code
    c["use"] = [store.pitcher_usage.get((a,b),0.) for a,b in zip(p,pt)]
    c["n"] = [store.l4.get((a,b),(0,))[0] for a,b in zip(p,pt)]
    for name,keys in [("side",["pitcher_id","batter_bats"]),("count",["pitcher_id","count_before"]),
                      ("cell",["pitcher_id","batter_bats","count_before"])]:
        def counts(cols):
            return tr.groupby(cols,dropna=False).size().reindex(pd.MultiIndex.from_frame(c[cols]),fill_value=0).to_numpy()
        n = counts(keys+["pitch_type_code"])
        total = counts(keys)
        c[name+"_n"] = n
        c[name+"_total"] = total
        c[name+"_use"] = n/np.where(total>0,total,np.nan)
        if name!="cell":
            c[name+"_smooth"] = (n+12*c.use)/(total+12)
    prob = (c.cell_n + 6*(c.side_smooth+c.count_smooth))/(c.cell_total+12)
    c["prob"] = prob/prob.groupby(c.raw_record_id,sort=False).transform("sum")
    assert np.allclose(c.groupby("raw_record_id",sort=False).prob.sum(),1)
    return c.drop(columns=["side_smooth","count_smooth"])

def score(tr,ev,store,beta,mu,sd,ks):
    # No evaluation outcomes or current pitch enter an ex-ante candidate list.
    choices = ev.pitcher_id.map(lambda p: store.repertoire.get(p,[]))
    ok = np.array([a in r for a,r in zip(ev.pitch_type_code,choices)])
    ev["eligible"] = ok | ks
    ev["in_support"] = ok
    ev["exclusion"] = np.select([ev.pitch_type_code.isna(),choices.str.len()==0,~ok],
                                ["unknown_pitch","new_pitcher","outside_repertoire"],default="")
    if ks:
        assert (~ok).sum()==2
        choices = pd.Series([r if a in r else r+[a] for a,r in zip(ev.pitch_type_code,choices)])
    expanded = choices.explode().dropna()
    parent = expanded.index.to_numpy()
    # Use every previous pitch, including ones that are out of the repertoire.
    lookup = v.build_today_telem_lookup(ev,store)
    pieces, designs = [], []
    for start in range(0,len(parent),24000):
        take = slice(start,start+24000)
        q = ev.iloc[parent[take]].reset_index(drop=True)
        q["pitch_type_code"] = expanded.iloc[take].to_numpy()
        h = v.attach_hierarchical_features(q,store)
        deltas = np.array([lookup.get(k,(0.,0.,0.)) for k in zip(q.raw_record_id,q.pitch_type_code)])
        x = v.build_adaptive_matrix(q,h,store,tuple(deltas.T))
        z = (v.ridge_design_matrix(x)-mu)/sd
        designs.append(z)
        cand = q[["raw_record_id","pitcher_id","pitch_type_code","count_before","batter_bats"]].copy()
        cand["prior"] = h.hier_rv
        cand["prior_se"] = h.hier_se_rv
        cand["eff"] = h.hier_n_eff
        pieces.append(cand)
    del lookup
    c = selection_stats(tr,pd.concat(pieces,ignore_index=True),store)
    z = np.vstack(designs)
    del designs,pieces
    c["parent"] = parent
    c["actual"] = ev.pitch_type_code.to_numpy()[parent]==c.pitch_type_code.to_numpy()
    draws = c.prior.to_numpy()[:,None]+z@beta[:,1:].T+beta[:,0]
    c["rv"] = draws.mean(axis=1)
    c["rank"] = c.groupby("parent",sort=False).rv.rank(method="first").astype(int)
    winner = c["rank"].eq(1)
    winners = c[winner].index.to_numpy()
    best = pd.Series(winners,index=parent[winners]).reindex(parent).to_numpy()
    se = np.sqrt(draws.var(axis=1)+0.5*c.prior_se.to_numpy()**2)
    c["gap"] = c.rv.to_numpy()-c.rv.to_numpy()[best]
    c["se"] = np.where(winner,0.,np.sqrt((draws-draws[best]).var(axis=1,ddof=1)
                                     +np.maximum(1e-8,.25*(se**2+se[best]**2))))
    c["category"] = np.where(winner,"aligned",np.where(c.gap>=c.se,"divergent","uncertain"))
    for ix,mapping in [(winner,{"pitch_type_code":"model_c_rec_code","rv":"model_c_rec_exp_rv",
                                "use":"rec_use","prob":"rec_prob","n":"rec_n","eff":"rec_eff"}),
                       (c.actual,{"rv":"model_c_actual_exp_rv","rank":"v3_actual_rank","category":"model_c_category",
                                  "gap":"model_c_rv_diff","se":"model_c_se_diff","prob":"selection_prob_actual"})]:
        ev = ev.join(c[ix].set_index("parent")[list(mapping)].rename(columns=mapping))
    assert (ev.model_c_category.notna()==ev.eligible).all()
    ev["v3_is_top1_match"] = ev.v3_actual_rank.eq(1).fillna(False).astype(bool)
    return ev,c,z

def run_fold(data,fold):
    t = time.perf_counter()
    ks = fold=="KS"
    reg = data.dataset.eq("REG2026")
    tr = data[reg & (data.game_date.lt(fold+"-01") if not ks else True)].copy().reset_index(drop=True)
    ev = data[~reg if ks else reg & data.game_date.str.startswith(fold)].copy().reset_index(drop=True)
    assert tr.game_date.max()<ev.game_date.min() and not set(tr.game_id)&set(ev.game_id)
    counts = v.compute_empirical_count_rv(tr[tr.game_date<v.VAL_CUTOFF_DATE])
    historical_rv(tr,counts)
    historical_rv(ev,counts)
    print(f"{fold} fit {len(tr)} evaluate {len(ev)}",flush=True)
    store,z,resid,beta,mu,sd = train_model(tr)
    print(f"{fold} trained {time.perf_counter()-t:.1f}s",flush=True)
    ev["fold"] = fold
    ev,c,cand_z = score(tr,ev,store,beta,mu,sd,ks)
    if ks:
        ref = pd.read_parquet(PROC/"enriched_pitches.parquet",columns=["raw_record_id","model_c_category",
            "v3_actual_rank","model_c_rv_diff","model_c_se_diff","pitch_rv"]).set_index("raw_record_id").loc[ev.raw_record_id]
        for col in ref:
            if col=="model_c_category":
                assert (ref[col].to_numpy()==ev[col].to_numpy()).all(), "KS category drift"
            else:
                err = np.max(np.abs(ref[col].to_numpy(dtype=float)-ev[col].to_numpy(dtype=float)))
                assert err<=.0000051,(col,err)
    path = OUT/fold
    path.mkdir(exist_ok=True,parents=True)
    # Local sufficient design matrices allow additional cluster checks without re-training v3.
    np.savez(path/"ridge.npz",z=z,y=resid,beta=beta,cz=cand_z,
             games=pd.factorize(tr.game_id)[0],pas=pd.factorize(pd.MultiIndex.from_frame(tr[["game_id","pa_id"]]))[0])
    c.to_parquet(path/"candidates.parquet",index=False)
    ev.to_parquet(path/"pitches.parquet",index=False)
    meta = dict(fold=fold,train=len(tr),train_games=tr.game_id.nunique(),through=tr.game_date.max(),
                start=ev.game_date.min(),end=ev.game_date.max(),games=ev.game_id.nunique(),
                total=len(ev),eligible=int(ev.eligible.sum()),candidates=len(c),counts=counts)
    (path/"meta.json").write_text(json.dumps(meta,ensure_ascii=False,allow_nan=False),encoding="utf8")
    print(f"{fold} {meta} elapsed {time.perf_counter()-t:.1f}s",flush=True)

def clean(obj):
    if isinstance(obj,dict): return {str(k):clean(v) for k,v in obj.items()}
    if isinstance(obj,(list,tuple,np.ndarray)): return [clean(i) for i in obj]
    if isinstance(obj,np.generic): return clean(obj.item())
    if isinstance(obj,float) and not np.isfinite(obj): return None
    return obj

def save_json(path,obj):
    path.write_text(json.dumps(clean(obj),ensure_ascii=False,allow_nan=False,separators=(",",":")),encoding="utf8")

def compare():
    from wf_comparisons import build_comparisons
    df = pd.concat([pd.read_parquet(OUT/f/"pitches.parquet") for f in FOLDS],ignore_index=True)
    assert df.raw_record_id.is_unique and len(df)==141327
    results = build_comparisons(df,ROOT/"docs")
    results["version"] = VERSION
    results["folds"] = [json.loads((OUT/f/"meta.json").read_text(encoding="utf8")) for f in FOLDS]
    strict = df[(df.fold=="KS")&df.in_support]
    results["strict_ks"] = dict(n=len(strict),**strict.model_c_category.value_counts().to_dict())
    save_json(OUT/"comparison.json",results)

if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fit",nargs="*",choices=FOLDS)
    parser.add_argument("--compare",action="store_true")
    parser.add_argument("--audit",action="store_true")
    args = parser.parse_args()
    with threadpool_limits(limits=2):
        if args.fit is not None:
            data = load()
            for fold in args.fit or FOLDS:
                run_fold(data,fold)
                gc.collect()
            del data
        if args.compare: compare()
        if args.audit:
            from wf_audit import audit
            audit()
