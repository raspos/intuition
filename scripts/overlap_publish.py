"""INTUITION LAB 7.1. Read frozen predictions, never fit or rerank a model."""
import argparse
from pathlib import Path
import json
import hashlib
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from triad_publish import ROOT, WEB, PROC, RID, P, G, PAT, prepare, outcomes, divide, read, clean
from export_static_bundle import write_json

DOC = ROOT/"docs/overlap"
KEYS = ("opt","both","pred","neither")
MODELS = ("O","P","I")
BASES = {"1B":1,"2B":2,"3B":3,"HR":4}


def csv(name,rows):
    frame = pd.DataFrame(rows)
    assert not np.isinf(frame.select_dtypes("number").to_numpy()).any()
    frame.to_csv(DOC/f"{name}.csv",index=False,encoding="utf-8-sig",float_format="%.15g")


def write(name,record):
    write_json(f"overlap_{name}.json",clean(record))


def masks(x):
    o,p = x.code.eq(x.opt),x.code.eq(x.pred)
    return dict(O=o,P=p,I=~o&~p,opt=o&~p,both=o&p,pred=p&~o,neither=~o&~p)


def measure(scope,k,df,n):
    row = outcomes(scope,k,df)
    end = df[df.pa_end]
    hits = end.pa_outcome_category.map(BASES).fillna(0)
    free = end.pa_outcome_category.isin(["BB","IBB","HBP"]).sum()
    row.update(share=divide(len(df),n),total=n,rv100=100*row["rv"] if len(df) else None,
        inplay=df.is_in_play.mean(),inplay_count=df.is_in_play.sum(),
        whiff_count=df.whiff.sum(),strike_count=df.strike.sum(),ball_count=df.ball.sum(),
        hits=hits.gt(0).sum(),total_bases=hits.sum(),free=free,obp_den=row["ab"]+free+end.sf.sum(),
        bb_count=end.bb.sum(),k_count=end.k.sum(),sf=end.sf.sum(),kind="model" if k in MODELS else "cross")
    return row


def load():
    d,c = prepare()
    raw = pd.read_parquet(PROC/"enriched_pitches.parquet",
                          columns=[RID,"is_in_play","is_swing","is_whiff","pitch_result_raw","is_ball"])
    raw = raw.set_index(RID,verify_integrity=True).loc[d[RID]]
    for orig,key in zip(raw.columns,["inplay","is_swing","whiff","pitch_result_raw","ball"]):
        np.testing.assert_array_equal(raw[orig],d[key])
    result = raw.pitch_result_raw.reset_index(drop=True)
    counted = result.isin(["S","T","V","W"]) | (result.eq("F") & d.strikes.lt(2))
    np.testing.assert_array_equal(counted,d.strike)
    d["is_in_play"] = raw.is_in_play.to_numpy(bool)
    assert not d[["whiff","is_in_play","strike","ball","is_swing","pa_end","rv6"]].isna().any().any()
    assert (d.whiff<=d.is_swing).all()
    meta = read(PAT/"pattern.json")
    for r in meta["folds"]:
        f=d.loc[d.fold.eq(r["fold"])]
        cf=c[c[RID].isin(f[RID])]
        keys="\n".join(cf[RID].astype(str)+"|"+cf.code.astype(str))
        assert hashlib.sha256(keys.encode()).hexdigest()==r["key_sha256"]
        assert r["train_end"]<f.game_date.min()
    return d,c


def types(scope,x,c):
    # All predictions, including misses. Probability mass is zero outside a legal candidate set.
    a = c.loc[c[RID].isin(x[RID]),[RID,"code","pattern","pattern_rank","top5","actual"]].copy()
    a[P] = a[RID].map(x.set_index(RID)[P])
    a["pred"] = a.pattern_rank.eq(1)
    a["opt_hits"] = a.top5 & a.actual
    a["pred_hits"] = a.pred & a.actual
    a["common_hits"] = a.opt_hits & a.pred_hits
    a["same_top"] = a.top5 & a.pred
    table = a.groupby([P,"code"]).agg(candidates=("actual","size"),actual=("actual","sum"),
        opt=("top5","sum"),pred=("pred","sum"),prob_sum=("pattern","sum"),
        opt_hits=("opt_hits","sum"),pred_hits=("pred_hits","sum"),
        same_top=("same_top","sum"),both=("common_hits","sum")).reset_index()
    p = x.groupby(P).agg(name=("pitcher_name","first"),n=(G,"size"),games=(G,"nunique"))
    table = table.merge(p,left_on=P,right_index=True,validate="many_to_one")
    table.insert(0,"scope",scope)
    for key in ["actual","opt","pred"]:
        table[key+"_rate"] = table[key]/table.n
    for key in ["opt","pred"]:
        table[key+"_precision"] = table[key+"_hits"]/table[key].replace(0,np.nan)
        table[key+"_recall"] = table[key+"_hits"]/table.actual.replace(0,np.nan)
    table["prob_mean"] = table.prob_sum/table.n
    table["prob_if_candidate"] = table.prob_sum/table.candidates
    for k in ["actual","opt","pred","prob_sum"]:
        np.testing.assert_allclose(table.groupby(P)[k].sum(),p.n,atol=1e-8,rtol=0)
    return table


def sensitivity(scope,x):
    o,p=x.code.eq(x.opt),x.code.eq(x.pred)
    for rule,a,b in [("기본 1위",o,p),("각 모델의 상위 2개",x.adj_rank.le(2),x.pattern_rank.le(2)),
           ("추천 대안 포함",x.alt.eq(True),p),
           ("예상 RV 최저와 0.01 이내 포함",o|(x.eligible.eq(True)&x.best_gap.le(.01)),p),
           ("최대 확률과 2%p 이내",o,x.prob_gap.le(.02)),("최대 확률과 5%p 이내",o,x.prob_gap.le(.05)),
           ("최대 확률과 10%p 이내",o,x.prob_gap.le(.10))]:
        yield dict(scope=scope,rule=rule,n=len(x),O=a.sum(),P=b.sum(),both=(a&b).sum(),I=(~a&~b).sum())


def summary(d,c,stats=True):
    home = read(WEB/"triad_home.json")
    old = read(WEB/"triad_method.json")
    ks = d.fold.eq("KS")
    roster = set(d.loc[ks,P])
    assert len(roster)==25
    cross,out,rows,contexts,sens,alltypes,boot,adj = [],{},[],[],[],[],[],[]
    for scope,sel in [("league",~ks),("roster",~ks&d[P].isin(roster)),("ks",ks)]:
        allrows=d[sel]
        x=allrows[allrows.group.notna()].copy()
        m=masks(x)
        count={k:int(v.sum()) for k,v in m.items()}
        assert sum(count[k] for k in KEYS)==len(x)
        assert count["O"]+count["P"]+count["I"]==len(x)+count["both"]
        for j in KEYS:
            assert m[j].equals(x.cross.eq(j))
        sub = {k:measure(scope,k,x[v],len(x)) for k,v in m.items()}
        rows+=list(sub.values())
        weights=1/x.groupby([G,"pa_id"])[RID].transform("size")
        freq=[(weights[m[k]].sum()/weights.sum()) for k in MODELS]
        union=len(x)-count["I"]
        exclusive={k:count[k] for k in KEYS}
        assert exclusive==home["scopes"][scope]["cross"]
        out[scope]=dict(n=len(x),total=len(allrows),games=x[G].nunique(),pitchers=x[P].nunique(),
            invalid=allrows.reason.value_counts().to_dict(),cross=exclusive,union=union,
            metrics=[sub[k] for k in MODELS],detail=[sub[k] for k in KEYS],
            counts=[count[k] for k in MODELS],equal_pa=freq,terminal=x.pa_end.sum())
        cross.append(dict(scope=scope,n=len(x),games=x[G].nunique(),pitchers=x[P].nunique(),
            total=len(allrows),**count,union=union,same_top=x.opt.eq(x.pred).sum(),
            **{k+"_rate":v/len(x) for k,v in {**count,"union":union}.items()}))
        typ=types(scope,x,c)
        assert typ.both.sum()==count["both"] and typ.pred_hits.sum()==count["P"] and typ.opt_hits.sum()==count["O"]
        alltypes.append(typ)
        sens.extend(sensitivity(scope,x))
        first,second,third=[x[k].eq(1) for k in ["on_1b","on_2b","on_3b"]]
        for key,mask in [("주자 없음",~(first|second|third)),("1루 단독",first&~(second|third)),
                ("병살 가능",first&x.outs_before.lt(2)),("득점권",second|third),("만루",first&second&third),
                ("7회 이후 2점 차 이내",x.late),("초구",x.pa_pitch_seq.eq(1)),("2스트라이크",x.strikes.eq(2)),
                ("1~3구 타석",x.length.le(3)),("4~6구 타석",x.length.between(4,6)),("7구 이상 타석",x.length.ge(7))]:
            for k in MODELS:
                y=x[mask&m[k]]
                contexts.append(dict(scope=scope,situation=key,group=k,total=mask.sum(),n=len(y),rv=y.rv6.mean()))
        print(scope,len(x),{g:(count[g],round(sub[g]["rv100"],4)) for g in m},flush=True)
        if stats:
            from overlap_stats import analyze
            b,a=analyze(x,scope)
            for row in b:
                key={"rv6":"rv","is_in_play":"inplay"}.get(row["field"],row["field"])
                np.testing.assert_allclose(row["diff"],sub[row["a"]][key]-sub[row["b"]][key],atol=1e-10)
            boot.extend(b)
            adj.extend(a)
    for item in home["arms"]:
        frame=d[ks&d[P].eq(str(item["id"]))]
        item["cross"]=[int(frame.cross.eq(k).sum()) for k in KEYS]
        assert sum(item["cross"])==item["n"]
    csv("CROSS",cross)
    csv("OUTCOMES",rows)
    csv("PITCH_TYPES",pd.concat(alltypes,ignore_index=True))
    csv("SENSITIVITY",sens)
    csv("CONDITIONS",contexts)
    p=d.loc[ks].sort_values(["series_game","game_pitch_seq"]).copy()
    p["opt_hit"]=p.opt.eq(p.code)
    p["pattern_hit"]=p.pred.eq(p.code)
    csv("KS_PITCHES",p[[RID,"series_game","game_pitch_seq","pa_id","pa_pitch_seq","pitcher_name",
        "catcher_name","batter_name","code","opt","pred","opt_hit","pattern_hit","cross","rv6","expected",
        "residual","pa_end","is_swing","whiff","strike","ball","is_in_play","pattern"]])
    write("home",dict(overlap=out,arms=home["arms"],cases=home["cases"],games=home["games"]))
    if stats:
        csv("BOOTSTRAP",boot)
        csv("ADJUSTED",adj)
        write("method",dict(pattern=old["pattern"],models=old["models"],conditions=contexts,
                             bootstrap=boot,adjusted=adj,sensitivity=sens))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--part",choices=["all","core","summary","players"],default="all")
    args=parser.parse_args()
    DOC.mkdir(exist_ok=True,parents=True)
    with threadpool_limits(2):
        d,c=load()
        if args.part!="players":
            summary(d,c,args.part!="core")
        if args.part in ("all","players"):
            from overlap_players import build_players
            write("players",build_players(d,c))
