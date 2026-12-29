"""Agreement, outcome and scoring-rule diagnostics on forecasts made out of time."""
import numpy as np
import pandas as pd
from v6_model import G,P,RID
from v7_model import STEPS,EVENTS,STAGES
from v7_policy import _same_matchup, evaluate_policy
from scipy.stats import t as student_t


def interval(diff,game):
    delta=float(np.mean(diff))
    group,names=pd.factorize(game)
    n=len(names)
    if n<2:
        return delta,None,None
    scores=np.bincount(group,weights=diff-delta)
    width=float(student_t.ppf(.975,n-1)*np.sqrt(n/(n-1)*np.dot(scores,scores))/len(diff))
    return delta,delta-width,delta+width


def calibration(pred,y):
    bins=np.minimum(np.floor(pred*10).astype(int),9)
    return np.abs(np.bincount(bins,weights=pred-y)).sum()/len(y)


def context(d):
    first,second,third=(d[k].eq(1) for k in ["on_1b","on_2b","on_3b"])
    return [("empty","주자 없음",~(first|second|third)),
            ("first_only","1루 단독",first&~second&~third),
            ("first_dp","1루 점유·2사 미만",first&d.outs_before.lt(2)),
            ("second_only","2루 단독",second&~first&~third),
            ("third_only","3루 단독",third&~first&~second),
            ("risp","득점권",second|third),("loaded","만루",first&second&third),
            ("late_close","7회 이후 2점 차 이내",d.late),("big","5점 차 이상",d.big),
            ("change","교체 위험 상위",d.high_hook)]


def validation(d,c,docs=None):
    d=d.sort_values([G,"game_pitch_seq"]).reset_index(drop=True)
    ix=pd.Index(d[RID]).get_indexer(c[RID])
    assert min(ix)>=0
    act=c.actual.to_numpy(dtype=bool)
    a=np.full(len(d),-1,dtype=int)
    a[ix[act]]=np.flatnonzero(act)
    assert (a>=0).sum()==act.sum() and d[RID].is_unique
    def arr(k):
        return c[k].to_numpy(float)[a]
    y=d.rv6.to_numpy(float)
    game=d[G].to_numpy()
    cont=_same_matchup(d).to_numpy()
    pair=y+np.where(cont,np.roll(y,-1),0.)
    reg=d.dataset.eq("REG2026").to_numpy()
    ks=~reg
    measured=d.valid.to_numpy()&(a>=0)&np.isfinite(y)
    scope={"league":reg}
    if ks.any():
        scope.update(ks_pitchers=reg&d[P].isin(d.loc[ks,P]).to_numpy(),ks=ks)
    out={k:[] for k in ("rv","selection","events","situations","monthly","calibration","concentration")}
    def aggregate(weights):
        return np.bincount(ix,weights=weights,minlength=len(d))
    def rv(group,sub,rows,fold=None):
        for model in ["situation","pitcher","m1","m3","m4","m5",*STEPS,"m8"]:
            pred=arr(model)
            valid=sub&np.isfinite(pred)
            if model=="m8":
                valid &= (~cont | np.roll(d.valid.to_numpy(),-1))
            ids=np.flatnonzero(valid)
            yy=pair[ids] if model=="m8" else y[ids]
            res=pred[ids]-yy
            row=dict(group=group,model=model,n=len(ids),rmse=np.sqrt(np.mean(res**2)),
                     mae=np.mean(abs(res)),bias=res.mean(),vs_m4=None,lo=None,hi=None)
            if fold is not None:
                row["fold"]=fold
            if model!="m8":
                mu,lo,hi=interval(res**2-(arr("m4")[ids]-yy)**2,game[ids])
                p,l,h=interval(res**2-(arr("no_type")[ids]-yy)**2,game[ids])
                row.update(vs_m4=mu,lo=lo,hi=hi,vs_no_type=p,base_lo=l,base_hi=h)
            else:
                mu,lo,hi=interval(res**2-(arr("m6")[ids]-yy)**2,game[ids])
                row.update(vs_zero_next=mu,pair_lo=lo,pair_hi=hi)
            rows.append(row)
    # Multiclass scores over the ex-ante repertoire. Do not pad unseen actual choices.
    conf={}
    for stage in [*STAGES,"prob"]:
        prob=c[stage].to_numpy(dtype=float)
        np.testing.assert_allclose(aggregate(prob)[measured],1.,atol=3e-6)
        assert np.all(prob>0)
        rank=pd.Series(prob).groupby(ix).rank("first",ascending=False).to_numpy()
        ptrue=prob[a]
        top=rank[a]==1
        high=aggregate(prob*(rank==1))
        loss=-np.log(ptrue)
        for group,mask in scope.items():
            j=mask & measured
            row=dict(group=group,stage=stage,n=j.sum(),total=int(mask.sum()),outside=int((mask&~measured).sum()),
                     logloss=loss[j].mean(),brier=np.mean(1+aggregate(prob**2)[j]-2*ptrue[j]),
                     top1_pct=100*top[j].mean(),top2_pct=100*(rank[a[j]]<=2).mean(),
                     ece=calibration(high[j],top[j]),extreme_pct=100*np.mean(ptrue[j]<.02))
            if stage!="b1":
                ref=conf["b1" if stage=="prob" else "b"+str(int(stage[1:])-1)]
                row["delta"],row["lo"],row["hi"]=interval(loss[j]-ref[j],game[j])
            out["selection"].append(row)
        conf[stage]=loss
    for group,mask in scope.items():
        sub=mask&measured
        rv(group,sub,out["rv"])
        if group=="league":
            for f in sorted(d.loc[sub,"fold"].unique()):
                rv(group,sub&d.fold.eq(f).to_numpy(),out["monthly"],f)
        for event in EVENTS:
            obs=d[event].to_numpy(float)
            pred=arr("m6_"+event)
            for model in ["no_type","m4","m5","m6"]:
                key=model+"_"+event
                if key not in c:
                    continue
                u,v=arr(key)[sub],obs[sub]
                assert np.isfinite(u).all() and np.min(u)>=0 and np.max(u)<=1
                mu,lo,hi=interval((u-v)**2-(arr("no_type_"+event)[sub]-v)**2,game[sub])
                out["events"].append(dict(group=group,model=model,event=event,n=len(u),
                    brier=np.mean((u-v)**2),ece=calibration(u,v),observed_pct=100*v.mean(),
                    predicted_pct=100*u.mean(),delta_brier=mu,lo=lo,hi=hi))
                bins=np.minimum(9,(u*10).astype(int))
                for b in np.unique(bins):
                    sel=bins==b
                    out["calibration"].append(dict(group=group,model=model,event=event,bin=int(b),
                        n=sel.sum(),observed=v[sel].mean(),predicted=u[sel].mean()))
            for key,label,where in context(d):
                j=sub&where.to_numpy(bool)
                if not j.any():
                    continue
                yes=j&(obs>0)
                no=j&~yes
                out["situations"].append(dict(group=group,key=key,label=label,event=event,n=j.sum(),
                    observed_pct=100*obs[j].mean(),predicted_pct=100*pred[j].mean(),baseline_rv=y[j].mean(),
                    event_n=yes.sum(),event_rv=y[yes].mean() if yes.any() else None,
                    no_event_rv=y[no].mean() if no.any() else None,
                    mean_re=d.re_before.to_numpy()[j].mean()))
        # Distinguish rare use, concentration within one decision, and season-level mix divergence.
        for model,k in [("m1","top1"),("m4","top4"),("m5","top5"),("m6","top6"),
                        ("s1","s1"),("s2","s2"),("s3","s3"),("s4","s4"),("s5","s5"),("m8","top8")]:
            w=c[k].to_numpy(float)
            msk=sub if model!="m1" else sub&np.isfinite(arr("m1"))
            hist=msk&np.isfinite(arr("use"))
            pool=msk[ix]
            actual=c.actual.to_numpy()[pool]
            unit=pd.DataFrame(dict(p=d[P].to_numpy()[ix[pool]],code=c.code.to_numpy()[pool],
                                   actual=actual.astype(int),mass=w[pool]))
            tab=unit.groupby(["p","code"])[["actual","mass"]].sum()
            lengths=tab.groupby(level=0).actual.transform("sum")
            valid=lengths>0
            out["concentration"].append(dict(group=group,model=model,n=msk.sum(),
                mass_rare_pct=100*aggregate(w*c.use.lt(.05).to_numpy())[hist].mean(),
                n_rare=hist.sum(),actual_rare_pct=100*(arr("use")[hist]<.05).mean(),
                supported_pct=100*aggregate(w*c.support.to_numpy())[msk].mean(),
                mean_state_hhi=aggregate(w*w)[msk].mean(),
                pitcher_hhi=(tab.mass[valid]**2/lengths[valid]).sum()/msk.sum(),
                actual_hhi=(tab.actual[valid]**2/lengths[valid]).sum()/msk.sum(),
                total_variation=(tab.mass-tab.actual).abs().sum()/(2*msk.sum())))
    if docs:
        for k,v in out.items():
            pd.DataFrame(v).round(9).to_csv(docs/f"V7_CHECK_{k.upper()}.csv",index=False,encoding="utf-8-sig")
    out.pop("calibration")
    out["notes"]=["각 월 이전 자료로 만든 순방향 예측이며 실제 구종이 사전 후보에 있는 투구에서 평가했다.",
        "M1은 기존 후보까지 있는 공통 표본이다. M8은 최대 두 공 합계이며 다른 단일 투구 오차와 직접 비교할 수 없다.",
        "스트라이크는 카운트에 반영되는 스트라이크다. 유리한 카운트는 직전 동률 또는 볼 우세에서 투수 우세가 되는 비종료 투구다.",
        "교체 위험은 과거 선발 여부·누적 투구 수 구간·이닝별 다음 수비 투구의 투수 교체 빈도가 상위 10%인 상황이다.",
        "B1~B8은 구종 선택 모델의 정보 단계다. 타자가 실제로 무엇을 예상했는지는 관측하지 못한다."]
    return out


def validate_regular(d,c):
    v=validation(d,c)
    pol=evaluate_policy(d,c)
    direct=next(r for r in v["rv"] if r["model"]=="m6")
    print("Regular validation",direct,flush=True)
    return dict(validation=v,policies=pol["overall"],adopt=False)


def pitcher_checks(d,c,docs):
    """Conditional scoring on actual pitches. A mixed policy has no observed counterfactual RMSE."""
    d=d.sort_values([G,"game_pitch_seq"]).reset_index(drop=True)
    cont=_same_matchup(d)
    d["pair"]=d.rv6 + d.rv6.shift(-1).where(cont,0.)
    d.loc[cont & ~d.valid.shift(-1,fill_value=False),"pair"]=np.nan
    roster=d.loc[d.dataset.eq("KS2026"),P].unique()
    keep=d[d.valid & d[P].isin(roster)].copy()
    cols=[RID,"m1","m3","m4","m5",*STEPS,"m8","prob",*STAGES]
    obs=keep.merge(c.loc[c.actual,cols],on=RID,validate="one_to_one")
    rows=[]
    for (dataset,pid),a in obs.groupby(["dataset",P]):
        info=dict(group="ks" if dataset=="KS2026" else "ks_pitchers",
                  pitcher_id=pid,pitcher_name=a.pitcher_name.iloc[0])
        for model in ["m1","m3","m4","m5",*STEPS,"m8"]:
            target="pair" if model=="m8" else "rv6"
            base="m6" if model=="m8" else "m4"
            b=a.dropna(subset=[model,target,base])
            if b.empty:
                continue
            errors=b[model]-b[target]
            diff,lo,hi=interval((errors**2-(b[base]-b[target])**2).to_numpy(),b[G])
            rows.append(dict(**info,model=model,n=len(b),games=b[G].nunique(),
                rmse=np.sqrt((errors**2).mean()),mae=errors.abs().mean(),bias=errors.mean(),
                reference="m6_zero" if model=="m8" else base,delta=diff,lo=lo,hi=hi))
        for stage in ["prob",*STAGES]:
            ref="b1" if stage in ("b1","prob") else "b"+str(int(stage[1:])-1)
            loss=-np.log(a[stage])
            diff,lo,hi=interval((loss+np.log(a[ref])).to_numpy(),a[G])
            rows.append(dict(**info,model=stage,n=len(a),games=a[G].nunique(),
                             logloss=loss.mean(),reference=ref,delta=diff,lo=lo,hi=hi))
    pd.DataFrame(rows).round(9).to_csv(docs/"V7_CHECK_PLAYERS.csv",index=False,encoding="utf-8-sig")
    assert sum(r["n"] for r in rows if r["group"]=="ks" and r["model"]=="m6")==1592
    return rows
