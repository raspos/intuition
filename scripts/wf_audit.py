"""Sensitivity, candidate realism and sequence diagnostics. No KS tuning."""
import json
import numpy as np
import pandas as pd
from walk_forward import OUT, PROC, ROOT, FOLDS, DELTA, save_json
from wf_bootstrap import cluster_fold
from wf_support import build_support
from wf_mix import build_mix

DOCS=ROOT/"docs"

def sensitivity(d,group):
    aligned=d.v3_actual_rank.eq(1)
    gap,se=d.model_c_rv_diff,d.model_c_se_diff
    rules=[
        ("top1","단순 1순위",~aligned),
        ("half","0.5 SE",gap>=.5*se),
        ("base","1 SE · 기존",gap>=se),
        ("wide","1.5 SE",gap>=1.5*se),
        ("ci","95% 근사 구간",gap>1.96*se),
        ("practical","ΔRV ≥ 0.01",gap>=DELTA),
        ("first","1위 비율 <5%",d.games_p_top<.05),
        ("game","경기 200회 · 1 SE",gap>=d.games_se),
        ("pa","타석 100회 · 1 SE",gap>=d.pas_se),
    ]
    rows=[]
    for key,label,flag in rules:
        r=dict(group=group,key=key,label=label,n=len(d))
        for cat,mask in (("aligned",aligned),("uncertain",~aligned & ~flag),("divergent",~aligned & flag)):
            b=d[mask]
            r[cat]=len(b)
            r[cat+"_pct"]=100*len(b)/len(d)
            r[cat+"_rv"]=b.pitch_rv.mean()
            r[cat+"_expected"]=b.model_c_actual_exp_rv.mean()
            r[cat+"_whiff_pct"]=100*b.is_whiff.sum()/b.is_swing.sum() if b.is_swing.sum() else None
            r[cat+"_strike_pct"]=100*b.is_strike_gained.mean()
        if key=="base": assert np.array_equal((~aligned&flag),d.model_c_category.eq("divergent"))
        r["diff_rv"]=r["divergent_rv"]-r["aligned_rv"]
        rows.append(r)
    return rows

def methods(d,c,group):
    # Forecasts of actually observed pitch RV before the pitch. No counterfactual outcome labels.
    d=d.set_index("raw_record_id")
    score=c.rv-DELTA*np.log(c.prob.clip(lower=1e-12))
    exp_rank=score.groupby(c.raw_record_id,sort=False).rank(method="first")
    options={"A":c["rank"].eq(1),"B":c["rank"].le(2),"C":c["rank"].le(3),
             "D":(c.gap<=DELTA)&(c.gap<=c.se),"E":exp_rank.eq(1)}
    out=[]
    for key,mask in options.items():
        sub=c.loc[mask]
        agg=sub.groupby("raw_record_id",sort=False).agg(pred=("rv","mean"),hit=("actual","max"),k=("rv","size")).reindex(d.index)
        assert agg.k.notna().all()
        error=agg.pred-d.pitch_rv
        hit=d.loc[agg.hit]
        out.append(dict(group=group,key=key,n=len(d),included=len(hit),coverage_pct=100*len(hit)/len(d),
                        mean_size=agg.k.mean(),rmse=np.sqrt((error**2).mean()),mae=error.abs().mean(),
                        hit_rv=hit.pitch_rv.mean(),hit_pred=hit.model_c_actual_exp_rv.mean(),
                        hit_rmse=np.sqrt(((hit.model_c_actual_exp_rv-hit.pitch_rv)**2).mean()),
                        expected=agg.pred.mean()))
    return out

def stability(d,c,group):
    top=c[c["rank"]==1]
    other=d[d.v3_actual_rank>1]
    out=[]
    for key,m in [("games",200),("pas",100)]:
        out.append(dict(group=group,unit=key,m=m,n=len(top),top_agree_pct=100*top[key+"_top"].mean(),
                        se_corr=other.model_c_se_diff.corr(other[key+"_se"]),
                        mean_winner_share_pct=100*top[key+"_p_top"].mean(),
                        mean_actual_share_pct=100*d[key+"_p_top"].mean(),
                        optimism=top[key+"_optimism"].mean()))
    return out

def audit():
    base=json.loads((OUT/"comparison.json").read_text(encoding="utf8"))
    cand=[]
    for f in FOLDS:
        path=OUT/f/"resampled.parquet"
        if not path.exists() or path.stat().st_mtime<(OUT/f/"candidates.parquet").stat().st_mtime:
            cluster_fold(f)
        cand.append(pd.read_parquet(path))
    c=pd.concat(cand,ignore_index=True)
    del cand
    df=pd.concat([pd.read_parquet(OUT/f/"pitches.parquet") for f in FOLDS],ignore_index=True)
    assert len(c)==sum(f["candidates"] for f in base["folds"])
    actual=c.loc[c.actual,["raw_record_id","games_p_top","pas_p_top","games_se","pas_se"]]
    df=df.merge(actual,on="raw_record_id",how="left",validate="1:1")
    assert df.games_p_top.notna().equals(df.eligible)
    print("support",flush=True)
    reg=pd.read_parquet(PROC/"enriched_pitches.parquet",columns=["dataset","pitcher_id","count_before","batter_bats","pitch_type_code"])
    base["support"]=build_support(df,c,reg,DOCS)
    del reg
    print("sequences",flush=True)
    base["mix"]=build_mix(df,c,DOCS)
    print("sensitivity",flush=True)
    reg=df.eligible&df.dataset.eq("REG2026")
    ks=df.dataset.eq("KS2026")
    base.update(sensitivity=[],methods=[],stability=[],diagnostics=[])
    for key,mask in [("league",reg),("ks_pitchers",reg&df.pitcher_id.isin(df.loc[ks,"pitcher_id"])),("ks",ks)]:
        d=df[mask]
        cand=c[c.raw_record_id.isin(d.raw_record_id)]
        base["sensitivity"]+=sensitivity(d,key)
        base["methods"]+=methods(d,cand,key)
        base["stability"]+=stability(d,cand,key)
        sizes=cand.groupby("raw_record_id").size()
        multi=d[d.raw_record_id.isin(sizes[sizes>=2].index)]
        base["diagnostics"].append(dict(group=key,n=len(d),single=int(sizes.eq(1).sum()),
            divergence_multi_pct=100*multi.model_c_category.eq("divergent").mean(),
            known_pitch_rmse=np.sqrt(((d.model_c_actual_exp_rv-d.pitch_rv)**2).mean()),
            zero_rmse=np.sqrt((d.pitch_rv**2).mean()),mean_k=sizes.mean()))
    for name in ["sensitivity","methods","stability","diagnostics"]:
        pd.DataFrame(base[name]).round(7).to_csv(DOCS/f"WALK_FORWARD_{name.upper()}.csv",index=False,encoding="utf-8-sig")
    # No regular-season pitch-level fields are copied into public bundles.
    ks_c=c[c.raw_record_id.isin(df.loc[ks,"raw_record_id"])]
    base["ks_top_shares"]={rid:{r.pitch_type_code:[round(r.games_p_top*100,2),round(r.pas_p_top*100,2)]
                              for r in part.itertuples()} for rid,part in ks_c.groupby("raw_record_id",sort=False)}
    base["examples"]=df.loc[ks,["raw_record_id","pitcher_id","pitcher_name","batter_name","pa_id","pitch_type_code","pitch_type","series_game","inning","game_pitch_seq","count_before"]].sort_values(["series_game","game_pitch_seq"]).to_dict("records")
    save_json(PROC/"walk_forward_bundle.json",base)
    print("audit complete",flush=True)
