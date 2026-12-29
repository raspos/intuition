"""7.2 independent questions on the same frozen M5/X2 evaluation pitches.
Run at the repository root. No fit, parameter search or change to the published forecasts.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import t
from threadpoolctl import threadpool_limits

from overlap_publish import load, measure, masks, types, read, clean, write_json, WEB, ROOT, RID, G, P, KEYS
DOC = ROOT/"docs"
PAIRS = {"O":"NO","P":"NP","D":"I"}
FILES = {"O":"OPTIMIZATION_EXPERIMENT","P":"PATTERN_EXPERIMENT","D":"DATA_VS_INTUITION"}
VALUE = ["rv_rank","rv_gap","pattern","pattern_rank","prob_gap","surprise"]
TYPES = ["rv6","expected","residual","whiff","strike","ball","is_in_play"]


def csv(name,rows):
    frame = pd.DataFrame(rows)
    assert not np.isinf(frame.select_dtypes("number").to_numpy()).any()
    frame.to_csv(DOC/("V72_"+name+".csv"),index=False,encoding="utf-8-sig",float_format="%.15g")


def flags(x):
    s=masks(x)
    return {**s,"NO":~s["O"],"NP":~s["P"],"D":~s["I"]}


def details(x):
    """Canonical 1st ranks remain fixed. Descriptions may overlap."""
    m=flags(x)
    pred=x.pattern
    near=x.alt.eq(True)
    gap=x.rv_gap
    supported=x.eligible.eq(True)
    far=(gap.gt(.01)&~near&~x.adj_rank.le(2)&x.pattern_rank.gt(2)&pred.lt(.10)&x.prob_gap.gt(.05))
    pbelow=m["NP"]
    yield "O","adjusted_rank","2",m["NO"]&x.adj_rank.eq(2)
    yield "O","adjusted_rank","3",m["NO"]&x.adj_rank.eq(3)
    yield "O","adjusted_rank","4+",m["NO"]&x.adj_rank.ge(4)
    yield "O","adjusted_rank","limited",m["NO"]&~supported
    for desc,sel in [("1",x.rv_rank.eq(1)),("2",x.rv_rank.eq(2)),("3",x.rv_rank.eq(3)),("4+",x.rv_rank.ge(4))]:
        yield "O","raw_rank",desc,m["NO"]&sel
    for desc,sel in [("alternative",near),("delta_gt_01",gap.gt(.01)),("delta_negative",gap.lt(0)),
                     ("within_01",gap.abs().le(.01))]:
        yield "O","nonmatch",desc,m["NO"]&sel
    for a,b in [(0,5),(5,10),(10,20),(20,40),(40,60),(60,101)]:
        yield "P","probability",f"{a}-{min(100,b)}",pred.ge(a/100)&pred.lt(b/100)
    for k,sel in [("2",x.pattern_rank.eq(2)),("3",x.pattern_rank.eq(3)),("4+",x.pattern_rank.ge(4))]:
        yield "P","prob_rank",k,pbelow&sel
    for label,sel in [("second_opt",x.adj_rank.eq(2)),("second_rv",x.rv_rank.eq(2)),
                      ("alternative",near),("second_pattern",x.pattern_rank.eq(2)),
                      ("within_05",x.prob_gap.le(.05)),("close_either",near|x.prob_gap.le(.05)),
                      ("far_both",far),("not_ranked",~supported)]:
        yield "D","intuition",label,m["I"]&sel


def rules(x):
    s=flags(x)
    o,p=s["O"],s["P"]
    for k in PAIRS:
        yield k,"top1",s[k]
    alt=x.alt.eq(True)
    o2=x.adj_rank.le(2)
    p2=x.pattern_rank.le(2)
    gap=x.rv_gap
    elig=x.eligible.eq(True)
    overlap=x.hi.ge(x.opt_lo)&x.lo.le(x.opt_hi)
    yield "O","top2",o2
    yield "O","alternatives",alt
    yield "O","rv_gap_01",o|(elig&gap.le(.01))
    yield "O","ci_overlap",o|(elig&overlap)
    yield "P","top2",p2
    for minimum in [.05,.10,.20]:
        yield "P",f"prob_ge_{int(100*minimum)}",x.pattern.ge(minimum)
    for delta in [.02,.05,.10]:
        yield "P",f"gap_le_{int(100*delta)}",x.prob_gap.le(delta)
    yield "D","top2_union",o2|p2
    yield "D","alternatives_or_gap",alt|p|x.prob_gap.le(.05)
    yield "D","far_both_complement",~(s["I"]&~o2&~p2&~alt&gap.gt(.01)&x.pattern.lt(.10)&x.prob_gap.gt(.05))


def outcome(scope,k,x,n):
    row=measure(scope,k,x,n)
    row.update(kind="cross" if k in KEYS else "experiment",
               obp=(row["hits"]+row["free"])/row["obp_den"] if row["obp_den"] else None,
               slg=row["total_bases"]/row["ab"] if row["ab"] else None,
               **{v:x[v].mean() for v in VALUE})
    return row


def sensitivity(scope,x):
    game,names=pd.factorize(x[G])
    g=len(names)
    y=x.rv6.to_numpy()
    for exp,rule,selected in rules(x):
        a=selected.to_numpy(bool)
        n1,n0=a.sum(),(~a).sum()
        row=dict(scope=scope,experiment=exp,rule=rule,n=len(x),match=n1,nonmatch=n0,rate=a.mean())
        if n1 and n0:
            yes,no=y[a].mean(),y[~a].mean()
            score=np.where(a,-(y-yes)/n1,(y-no)/n0)
            h=t.ppf(.975,g-1)*np.linalg.norm(np.bincount(game,weights=score))*np.sqrt(g/(g-1))
            row.update(match_rv=yes,nonmatch_rv=no,diff=no-yes,lo=no-yes-h,hi=no-yes+h)
            for key in TYPES[1:]:
                v=x[key].to_numpy(float)
                row[key+"_diff"]=v[~a].mean()-v[a].mean()
        yield row


def grouped(scope,role,x,key):
    f=flags(x)
    table=pd.DataFrame({key:x[key].astype(str),G:x[G],"name":x[role+"_name"] if role!="context" else x[key],
        "same_top":x.opt.eq(x.pred).astype(int),"rv":x.rv6,**{k:v.astype(int) for k,v in f.items()}})
    out=table.groupby(key).agg(name=("name","first"),n=(G,"size"),games=(G,"nunique"),
         same_top=("same_top","sum"),**{k:(k,"sum") for k in f})
    out["same_top_rate"]=out.same_top/out.n
    for k,v in f.items():
        out[k+"_rv"]=table[v].groupby(key).rv.mean()
        out[k+"_rate"]=out[k]/out.n
    out["role"]=role
    out["scope"]=scope
    out["model_gap"]=out.P_rate-out.O_rate
    assert (out.O+out.NO==out.n).all() and (out.P+out.NP==out.n).all() and (out.D+out.I==out.n).all()
    return out.rename_axis("id").reset_index()


def contexts(scope,x):
    first,second,third=[x[k].eq(1) for k in ["on_1b","on_2b","on_3b"]]
    rows=[]
    for key,mask in [("주자 없음",~(first|second|third)),("1루 단독",first&~(second|third)),
            ("병살 가능",first&x.outs_before.lt(2)),("득점권",second|third),("만루",first&second&third),
            ("7회 이후 2점 차 이내",x.late),("초구",x.pa_pitch_seq.eq(1)),("2스트라이크",x.strikes.eq(2)),
            ("1~3구 타석",x.length.le(3)),("4~6구 타석",x.length.between(4,6)),("7구 이상 타석",x.length.ge(7))]:
        rows.append(grouped(scope,"context",x[mask].assign(situation=key),"situation"))
    return pd.concat(rows,ignore_index=True)


def publish(d,c,with_stats):
    old=read(WEB/"triad_home.json")
    previous=read(WEB/"triad_method.json")
    ks=d.fold.eq("KS")
    roster=set(d.loc[ks,P])
    assert len(roster)==25
    out,exp,quad,players,sens,tests,cond,pitches={},{k:[] for k in PAIRS},[],[],[],[],[],[]
    desc={}
    for scope,mask in [("league",~ks),("roster",~ks&d[P].isin(roster)),("ks",ks)]:
        sample=d[mask]
        x=sample[sample.group.notna()]
        n=len(x)
        m=flags(x)
        counts={k:int(v.sum()) for k,v in m.items()}
        assert all(counts[k]+counts[v]==n for k,v in PAIRS.items())
        assert counts["O"]+counts["P"]-counts["both"]==counts["D"]
        assert {j:counts[j] for j in KEYS}==old["scopes"][scope]["cross"]
        cur={k:outcome(scope,k,x[v],n) for k,v in m.items()}
        W=1/x.groupby([G,"pa_id"])[RID].transform("size")
        same=x.pred.eq(x.opt)
        details_list=[]
        for j in KEYS:
            assert m[j].equals(x.cross.eq(j))
            quad.append(dict(**cur[j],same_top=same.sum(),same_top_rate=same.mean(),both=counts["both"],
                             both_rate=counts["both"]/n,union=counts["D"],distinct_top=(~same).sum()))
        for k,v in PAIRS.items():
            for name in (k,v):
                exp[k].append(dict(**cur[name],section="primary",label=name))
        for k,section,label,z in details(x):
            denom={"probability":n,"intuition":counts["I"],"prob_rank":counts["NP"]}.get(section,counts["NO"])
            if not z.any():
                item=dict(scope=scope,group=label,kind="subgroup",n=0,total=denom,share=0)
            else:
                item=outcome(scope,label,x[z],denom)
                item["kind"]="subgroup"
            exp[k].append(dict(**item,section=section,label=label))
            details_list.append(dict(experiment=k,section=section,label=label,
                **{a:item.get(a) for a in ["n","total","share","rv","rv_lo","rv_hi","expected","residual","whiff"]}))
        desc[scope]=details_list
        out[scope]=dict(n=n,total=len(sample),games=x[G].nunique(),pitchers=x[P].nunique(),
            invalid=sample.reason.value_counts().to_dict(),cross={k:counts[k] for k in KEYS},
            union=counts["D"],same_top=int(same.sum()),metrics=[cur[k] for k in ("O","NO","P","NP","D","I")],
            detail=[cur[k] for k in KEYS],counts=[counts[k] for k in PAIRS],
            equal_pa=[W[m[k]].sum()/W.sum() for k in PAIRS],terminal=x.pa_end.sum())
        for role in ["pitcher","catcher","batter"]:
            players.append(grouped(scope,role,x,role+"_id"))
        cond.append(contexts(scope,x))
        pitches.append(types(scope,x,c))
        sens.extend(sensitivity(scope,x))
        print(scope,n,{k:(v["n"],round(v["rv100"],4)) for k,v in cur.items()},flush=True)
        if with_stats:
            from v72_stats import analyze
            result=analyze(x,scope)
            tests+=result
            for r in result:
                if r["kind"]=="contrast" and r["spec"]=="raw":
                    f={"rv6":"rv","is_in_play":"inplay"}.get(r["field"],r["field"])
                    k=r["experiment"]
                    np.testing.assert_allclose(r["diff"],cur[PAIRS[k]][f]-cur[k][f],atol=1e-8)
    for item in old["arms"]:
        frame=d[ks&d[P].eq(str(item["id"]))]
        item["cross"]=[int(frame.cross.eq(k).sum()) for k in KEYS]
        assert sum(item["cross"])==item["n"]
    ksd=d[ks].sort_values(["series_game","game_pitch_seq"]).copy()
    for k,flag in flags(ksd).items():
        if k in PAIRS: ksd[k]=flag
    for trial,section,label,flag in details(ksd):
        if section=="intuition":
            ksd[label]=flag
    csv("KS_PITCHES",ksd[[RID,"series_game","game_pitch_seq","pitcher_name","catcher_name","batter_name",
          "pa_id","pa_pitch_seq","count_before","code","opt","pred","O","P","D","cross",
          "adj_rank","rv_rank","rv_gap","pattern","prob_gap","pattern_rank","surprise","rv6","expected",
          "residual","pa_end","is_swing","whiff","strike","ball","is_in_play","second_opt","second_rv",
          "alternative","second_pattern","within_05","close_either","far_both","not_ranked"]])
    stories=[]
    for label in ["far_both","close_either","second_opt","second_pattern"]:
        z=ksd[ksd[label]&~ksd[RID].isin([r[RID] for r in stories])]
        if len(z):
            stories.append(dict(reason=label,**z.iloc[0][[RID,"series_game","game_pitch_seq","pitcher_name","batter_name",
                                "opt","pred","code","rv_gap","pattern","prob_gap","rv_rank","adj_rank"]].to_dict()))
    for k in PAIRS:
        csv(FILES[k],exp[k])
    ct=pd.concat(cond,ignore_index=True)
    csv("CONTEXT",ct)
    csv("SENSITIVITY",sens)
    csv("CROSS_MODEL_ANALYSIS",quad)
    csv("PLAYER_ANALYSIS",pd.concat(players,ignore_index=True))
    csv("PITCH_TYPES",pd.concat(pitches,ignore_index=True))
    write_json("v72_home.json",clean(dict(overlap=out,arms=old["arms"],cases=old["cases"],games=old["games"])))
    if with_stats:
        csv("STATISTICAL_TESTS",tests)
        keys=["scope","experiment","kind","spec","field","predictor","other","n","games","diff","lo","hi",
              "p","p_holm","effect","pa_lo","pa_hi"]
        write_json("v72_method.json",clean(dict(pattern=previous["pattern"],models=previous["models"],
            context=ct.to_dict("records"),sensitivity=sens,details=desc,examples=stories,
            tests=[{k:r.get(k) for k in keys} for r in tests])))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--part",choices=["all","core","summary","players"],default="all")
    opts=parser.parse_args()
    with threadpool_limits(2):
        d,c=load()
        d["surprise"]=-np.log2(d.pattern)
        top=c.loc[c.top5].set_index(RID,verify_integrity=True)
        d["opt_lo"]=d[RID].map(top.lo)
        d["opt_hi"]=d[RID].map(top.hi)
        assert d.loc[d.group.notna(),VALUE+["opt_lo","opt_hi"]].notna().all().all()
        if opts.part!="players":
            publish(d,c,opts.part!="core")
        if opts.part in ("all","players"):
            from v72_players import build_players
            write_json("v72_players.json",clean(build_players(d,c)))
