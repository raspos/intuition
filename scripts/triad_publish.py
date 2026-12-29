"""Frozen v6 decisions and out-of-time PATTERN forecasts. Never train from KS."""
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import t as student
from threadpoolctl import threadpool_limits
from intuition_v6 import PROC, ROOT, UI, PUBLIC, clean, source
from intuition_v7 import EXTRA, EVAL, KS
from v6_model import RID, G, P, H, C

STACK=PROC/"v7"/"strategy_01"
OUT=PROC/"triad"
PAT=OUT/"pattern"
DOC=ROOT/"docs"/"triad"
WEB=ROOT/"web"/"public"/"static-data"
GROUPS=["O","P","I"]
CELL=[P,H,C,"code"]
PRED=["pattern","pattern_no_catcher","pattern_with_catcher"]
EXTRA_PITCH=["code","reason","group","opt","pred","expected","pattern","pattern_no_catcher",
    "pattern_with_catcher","cross","rv_rank","rv_gap","prob_gap","ess","support","adj_rank","best_gap",
    "game_date","fielding_team","catcher_id","speed_kmh","plate_x_ft","plate_z_ft","sz_bot_ft",
    "is_swing","is_whiff","pa_outcome_category","pitch_result_raw","runs","score_diff_pitching_team",
    "pa_id","pa_pitch_seq","is_strike_gained","times_through_order","re_after","pfx_x_cm","pfx_z_cm"]
V5=["v5_bat_intrinsic_rv","v5_bat_intrinsic_swing_pct","v5_bat_intrinsic_whiff_pct","v5_bat_matchup_rv"]
CAND=list(dict.fromkeys(PUBLIC+PRED+["b2","b3","exp_pa","exp_game","prior_pa","pair_n","support","rank",
                                "rv_rank","eligible","ess","pattern_rank","history_swing","history_whiff","history_n"]))
GAME=["stadium","home_team","away_team","batting_team","sz_top_ft","pitch_result","is_in_play","pitcher_game_pitch_count"]

def read(path):
    return json.loads(path.read_text(encoding="utf8"))

def csv(name,rows):
    pd.DataFrame(rows).round(9).to_csv(DOC/(name+".csv"),encoding="utf-8-sig",index=False)

def export(name,obj):
    from export_static_bundle import write_json
    write_json("triad_"+name+".json",clean(obj))

def prepare():
    d0,other=source()
    history=d0[d0.valid & d0.code.notna() & d0.dataset.eq("REG2026")]
    # Kish effective count over games in a pitcher, side, count and type history cell.
    pitches,candidates=[],[]
    for fold in EVAL+KS:
        d=pd.read_parquet(STACK/f"{fold}_pitches.parquet")
        c=pd.read_parquet(STACK/f"{fold}_candidates.parquet",
            columns=list(dict.fromkeys([RID]+PUBLIC+["exp_pa","exp_game","prior_pa","pair_n","b2","b3","support"])))
        pat=pd.read_parquet(PAT/f"{fold}.parquet")
        assert len(c)==len(pat) and np.array_equal(c.index,pat.index)
        for key in PRED:
            c[key]=pat[key].to_numpy(float)
            assert c[key].between(0,1).all()
            np.testing.assert_allclose(c.groupby(RID,sort=False)[key].sum(),1,atol=1e-8)
        past=history[history.fold.lt(fold)]
        assert past.game_date.max()<d.game_date.min()
        n=past.groupby(CELL+[G]).size()
        agg=n.groupby(level=[0,1,2,3])
        ss=n.pow(2).groupby(level=[0,1,2,3]).sum()
        ij=d.set_index(RID).loc[c[RID],[P,H,C]].reset_index(drop=True)
        ij["code"]=c.code
        mi=pd.MultiIndex.from_frame(ij)
        raw=agg.sum()
        np.testing.assert_array_equal(raw.reindex(mi,fill_value=0).to_numpy(),c.cell_n)
        c["ess"]=(raw.pow(2)/ss).reindex(mi).to_numpy()
        if fold=="KS":
            b=past.groupby(["batter_id","code"]).agg(history_n=(G,"size"),history_swing=("is_swing","mean"),
                                                    history_whiff=("whiff","mean"))
            mat=pd.MultiIndex.from_arrays([c[RID].map(d.set_index(RID).batter_id),c.code])
            c[b.columns]=b.reindex(mat).to_numpy()
        pitches.append(d)
        candidates.append(c)
    d=pd.concat(pitches,ignore_index=True)
    c=pd.concat(candidates,ignore_index=True)
    assert d[RID].is_unique and not c.duplicated([RID,"code"]).any()
    assert len(d)==141327 and len(c)==732288
    # Pre-pitch scoreboard. Opening snapshots can contain the score from the current play.
    book=pd.concat([z[z.fold.eq("KS")][[RID,G,"inning","top_bot","seqno","runs"]] for z in (d0,other)])
    book=book.sort_values([G,"inning","top_bot","seqno"],ascending=[True,True,False,True])
    ksids=d.loc[d.fold.eq("KS"),RID]
    for half,side in [("TOP","away"),("BOT","home")]:
        v=book.runs.where(book.top_bot.eq(half),0)
        book[side+"_score_before"]=v.groupby(book[G]).cumsum()-v
        d[side+"_score_before"]=d[RID].map(book.loc[book[RID].isin(ksids)].set_index(RID)[side+"_score_before"])
    ks=d[d.fold.eq("KS")]
    np.testing.assert_array_equal((ks.home_score_before-ks.away_score_before)*np.where(ks.top_bot.eq("TOP"),1,-1),
                                  ks.score_diff_pitching_team)
    return classify(d,c)

def classify(d,c):
    # Ties retain the pre-existing candidate row order, before observing the actual pitch.
    g=c[RID]
    c["eligible"]=~c.limited|c.limited.groupby(g,sort=False).transform("all")
    c["rank"]=c.score.where(c.eligible).groupby(g,sort=False).rank("first")
    c["rv_rank"]=c.m5.groupby(g,sort=False).rank("first")
    c["pattern_rank"]=c.pattern.groupby(g,sort=False).rank("first",ascending=False)
    np.testing.assert_array_equal(c["rank"].eq(1),c.top5)
    ix=d[RID]
    actual=c[c.actual].set_index(RID,verify_integrity=True)
    opt=c[c.top5].set_index(RID,verify_integrity=True)
    pred=c[c.pattern_rank.eq(1)].set_index(RID,verify_integrity=True)
    for name in PRED+["rv_rank","pattern_rank","ess","support","lo","hi","alt","cell_n","n","eligible"]:
        d[name]=ix.map(actual[name])
    d["opt"]=ix.map(opt.code)
    d["pred"]=ix.map(pred.code)
    d["expected"]=ix.map(actual.m5)
    d["adj_rank"]=ix.map(actual["rank"])
    d["prob_gap"]=ix.map(pred.pattern)-d.pattern
    d["rv_gap"]=d.expected-ix.map(opt.m5)
    d["best_gap"]=d.expected-ix.map(c.groupby(g,sort=False).m5.min())
    d["reason"]=None
    for mask,reason in [(~d.valid,"상태 전이 오류"),(d.code.isna(),"실제 구종 미기록"),
                        (~ix.isin(actual.index),"사전 후보 외 구종"),
                        (d[["opt","pred","expected","pattern","rv6"]].isna().any(axis=1),"예측 누락")]:
        d.loc[mask & d.reason.isna(),"reason"]=reason
    ok=d.reason.isna()
    hit_o=d.opt.eq(d.code)
    hit_p=d.pred.eq(d.code)
    d["group"]=pd.Series(np.select([hit_o,hit_p],["O","P"],"I")).where(ok,None)
    d["cross"]=pd.Series(np.select([hit_o&hit_p,hit_o,hit_p],["both","opt","pred"],"neither")).where(ok,None)
    d["residual"]=d.rv6-d.expected
    d["length"]=d.groupby([G,"pa_id"])[RID].transform("size")
    assert d[ok].group.isin(GROUPS).all()
    return d,c

def interval(v,g):
    v=np.asarray(v,dtype=float)
    idx,names=pd.factorize(g)
    n=len(names)
    if not len(v):
        return None,None,None
    mu=v.mean()
    if n<2:
        return mu,None,None
    s=np.bincount(idx,weights=v-mu)
    h=student.ppf(.975,n-1)*np.sqrt(n/(n-1)*np.dot(s,s))/len(v)
    return mu,mu-h,mu+h

def divide(a,b):
    return a/b if b else None

def outcomes(key,g,r):
    pa=r[r.pa_end]
    hits=pa.pa_outcome_category.map({"1B":1,"2B":2,"3B":3,"HR":4}).fillna(0)
    ab=pa.pa_outcome_category.isin(["1B","2B","3B","HR","ERR","OUT","GDP","FC","SO"]).sum()
    passes=pa.pa_outcome_category.isin(["BB","IBB","HBP"]).sum()
    avg=divide(hits.gt(0).sum(),ab)
    slg=divide(hits.sum(),ab)
    obp=divide(hits.gt(0).sum()+passes,ab+passes+pa.sf.sum())
    swing=r.is_swing.sum()
    row=dict(scope=key,group=g,n=len(r),games=r[G].nunique(),swings=swing,whiff=r.whiff.mean(),
        whiff_swing=divide(r.whiff.sum(),swing),strike=r.strike.mean(),ball=r.ball.mean(),
        pa=len(pa),ab=ab,avg=avg,ops=slg+obp if slg is not None and obp is not None else None,
        k=pa.k.mean(),walk=pa.bb.mean(),mean_length=pa.length.mean(),
        aligned_alt=r.alt.eq(True).mean(),supported=r.support.eq(True).mean())
    for name,field in [("rv","rv6"),("expected","expected"),("residual","residual")]:
        row[name],row[name+"_lo"],row[name+"_hi"]=interval(r[field],r[G])
    return row

def adjusted(scope,x):
    # Descriptive conditional contrasts, never used for ranking or class assignment.
    controls=pd.DataFrame({"state":x.state_before,"count":x.count_before,"hand":x.batter_bats,
        "side":x.pitcher_throws,"inning":x.inning.clip(upper=9),"lead":x.score_diff_pitching_team.clip(-5,5),
        "late":x.late,"starter":x.starter,"tto":x.times_through_order.clip(upper=4)})
    z=pd.get_dummies(controls.astype(str),drop_first=True,dtype=float).to_numpy()
    X=np.column_stack([np.ones(len(x)),x.group.eq("P"),x.group.eq("I"),z])
    g,ids=pd.factorize(x[G])
    N=len(ids)
    inv=np.linalg.pinv(X.T@X)
    rows=[]
    for field in ["rv6","residual","whiff","strike","ball"]:
        y=x[field].to_numpy(float)
        beta=inv@(X.T@y)
        res=y-X@beta
        meat=np.array([np.bincount(g,weights=col*res) for col in X.T])
        cov=inv@meat@meat.T@inv*(N/(N-1))*((len(x)-1)/(len(x)-np.linalg.matrix_rank(X.T@X)))
        for pair,w in [("P−O",[1,0]),("I−O",[0,1]),("I−P",[-1,1])]:
            diff=beta[1:3]@w
            h=student.ppf(.975,N-1)*np.sqrt(max(0,w@cov[1:3,1:3]@w))
            rows.append(dict(scope=scope,field=field,pair=pair,n=len(x),games=N,
                             diff=diff,lo=diff-h,hi=diff+h))
    return rows

def groups(x):
    return [int(x.group.eq(k).sum()) for k in GROUPS]

def summarize(d):
    reg=d.fold.ne("KS")
    pitchers=d.loc[~reg,P].unique()
    out={}
    sensitivity=[]
    corrected=[]
    contexts=[]
    metrics=[]
    for name,flag in [("league",reg),("roster",reg&d[P].isin(pitchers)),("ks",~reg)]:
        all_rows=d.loc[flag]
        x=all_rows[all_rows.group.notna()]
        measures=[outcomes(name,g,x[x.group.eq(g)]) for g in GROUPS]
        metrics+=measures
        cross=x.cross.value_counts().to_dict()
        n=groups(x)
        assert sum(n)==len(x)==sum(cross.values())
        assert n[0]==cross.get("opt",0)+cross.get("both",0)
        # Give each represented PA the same weight, and contrast with pitch weighting.
        w=1/x.groupby([G,"pa_id"])[RID].transform("size")
        equal=[float(w[x.group.eq(k)].sum()/w.sum()) for k in GROUPS]
        out[name]=dict(total=len(all_rows),n=len(x),games=x[G].nunique(),counts=n,
            invalid=all_rows.reason.value_counts().to_dict(),cross=cross,metrics=measures,equal_pa=equal,
            represented=x[[G,"pa_id"]].drop_duplicates().shape[0],terminal=x.pa_end.sum())
        corrected+=adjusted(name,x)
        o=x.opt.eq(x.code)
        p=x.pred.eq(x.code)
        for rule,oo,pp in [("기본 1위",o,p),("두 모형 모두 2위 이내",x.adj_rank.le(2),x.pattern_rank.le(2)),
                     ("추천 대안 포함",x.alt.eq(True),p),
                     ("예상 RV 최저와 0.01 이내 포함",o|(x.eligible.eq(True)&x.best_gap.le(.01)),p),
                     ("최대 확률과 2%p 이내",o,x.prob_gap.le(.02)),
                     ("최대 확률과 5%p 이내",o,x.prob_gap.le(.05)),
                     ("최대 확률과 10%p 이내",o,x.prob_gap.le(.10))]:
            sensitivity.append(dict(scope=name,rule=rule,n=len(x),O=oo.sum(),P=(~oo&pp).sum(),I=(~oo&~pp).sum()))
        first,second,third=[x[k].eq(1) for k in ["on_1b","on_2b","on_3b"]]
        for key,mask in [("주자 없음",~(first|second|third)),("1루 단독",first&~(second|third)),
                        ("병살 가능",first&x.outs_before.lt(2)),("득점권",second|third),("만루",first&second&third),
                        ("7회 이후 2점 차 이내",x.late),("초구",x.pa_pitch_seq.eq(1)),("2스트라이크",x.strikes.eq(2)),
                        ("1~3구 타석",x.length.le(3)),("4~6구 타석",x.length.between(4,6)),("7구 이상 타석",x.length.ge(7))]:
            y=x[mask]
            for g in GROUPS:
                row=outcomes(name,g,y[y.group.eq(g)])
                contexts.append(dict(**row,situation=key,total=len(y)))
    csv("OUTCOMES",metrics)
    csv("CONDITIONS",contexts)
    csv("SENSITIVITY",sensitivity)
    csv("ADJUSTED",corrected)
    csv("CROSS",[dict(scope=k,total=v["total"],n=v["n"],**v["cross"]) for k,v in out.items()])
    return out,corrected,sensitivity,contexts

def make_games(ks,c):
    ks=ks.sort_values(["series_game","game_pitch_seq"])
    raw={p[RID]:p for p in read(WEB/"ks_pitches.json")}
    old=read(WEB/"ks_candidates.json")
    by_pitch={}
    for rid,q in c[c[RID].isin(ks[RID])].groupby(RID,sort=False):
        archive={r["candidate_pitch_code"]:r for r in old.get(rid,[])}
        rows=q[CAND].to_dict("records")
        for r in rows:
            for k in V5:
                r[k]=archive.get(r["code"],{}).get(k)
        by_pitch[rid]=rows
    cases=[]
    games=[]
    for game,part in ks.groupby("series_game"):
        rows=part[list(dict.fromkeys(UI+EXTRA+EXTRA_PITCH+["home_score_before","away_score_before"]))].to_dict("records")
        for row in rows:
            rid=row[RID]
            row.update({k:raw[rid][k] for k in GAME})
            row["candidates"]=by_pitch[rid]
        export("game_"+str(int(game)),dict(game=int(game),pitches=rows))
        games.append(dict(game=int(game),n=len(rows),date=rows[0]["game_date"],
                          away=rows[0]["away_team"],home=rows[0]["home_team"],prefix=rows[0][G] if G in rows[0] else part.iloc[0][G]))
        picks=[r for r in rows if r["group"]=="I" and r["opt"]!=r["pred"] and r["support"]]
        if picks:
            q=picks[0]
            cases.append({k:q[k] for k in [RID,"series_game","game_pitch_seq","pitcher_name","batter_name",
                              "inning","top_bot","count_before","opt","pred","code","pitch_result_text","speed_kmh"]})
    csv("KS_CLASSIFICATION",ks[[RID,"series_game","game_pitch_seq","pa_id","pa_pitch_seq","pitcher_name",
        "catcher_name","batter_name","code","opt","pred","group","cross","reason","rv6","expected","residual",
        "rv_rank","best_gap","rv_gap","adj_rank","pattern","pattern_rank","prob_gap","n","cell_n","ess","lo","hi",
        "support","alt","eligible","pa_end","is_swing","whiff","strike","ball"]])
    return cases,games

def run():
    from triad_players import build_players
    DOC.mkdir(exist_ok=True,parents=True)
    d,c=prepare()
    print("scored",len(d),len(c),flush=True)
    scopes,adj,sens,ct=summarize(d)
    print({k:[v["n"],v["counts"],v["invalid"],v["cross"]] for k,v in scopes.items()},flush=True)
    ks=d[d.fold.eq("KS")]
    cases,games=make_games(ks,c)
    arms=[dict(id=pid,name=a.pitcher_name.iloc[0],team=a.fielding_team.mode().iloc[0],
               n=len(a),counts=groups(a)) for pid,a in ks.groupby(P)]
    export("home",dict(scopes=scopes,arms=sorted(arms,key=lambda r:-r["n"]),cases=cases,games=games))
    meta=read(PAT/"pattern.json")
    metrics=pd.read_csv(ROOT/"docs"/"V7_CHECK_RV.csv")
    support=pd.read_csv(ROOT/"docs"/"V7_CHECK_CONCENTRATION.csv")
    v=metrics.merge(support,on=["group","model","n"])
    ps=build_players(d,c)
    export("players",ps)
    export("method",dict(pattern=meta,adjusted=adj,sensitivity=sens,
        conditions=[{k:r[k] for k in ["scope","situation","group","n","total","rv","rv_lo","rv_hi"]} for r in ct],
        models=v[v.group.eq("league") & v.model.isin(["m4","m5","m6"])].to_dict("records")))
    for f in list(PAT.glob("*.csv"))+list(PAT.glob("*.md")):
        shutil.copyfile(f,DOC/f.name)
    print("Files",[(p.name,p.stat().st_size) for p in WEB.glob("triad*")])

if __name__=="__main__":
    with threadpool_limits(2):
        run()
