"""V7 regular-season policy diagnostics and a short-horizon transition model.

Predictions and strategies use only pre-pitch inputs. Evaluation is the only
function which joins held-out choices or rewards. Positive RV favors hitters.
"""
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import t as student_t

from v6_model import RID, G, P, B, STATE, CODES

TIE = .01
MIN_PROPENSITY = .02
MIN_CONTEXT = 3
BASE_CAP = 10
CAPS = ("none", "5", "10", "20")
BRANCHES = ["stop8", "ball8", "strike8", "foul8", "other8"]


def _same_matchup(d):
    """Requires chronological ordering by game and actual sequence number."""
    ok = d.game_pitch_seq.shift(-1).eq(d.game_pitch_seq+1) & ~d.pa_end.astype(bool)
    for col in (G, "pa_id", P, B):
        ok &= d[col].shift(-1).eq(d[col])
    return ok.fillna(False)


def _transition_targets(t):
    # These are labels on completed TRAINING games. The second pitch is worth
    # zero when the specified pitcher-batter plate appearance does not continue.
    a = t.sort_values([G, "game_pitch_seq"]).reset_index(drop=True)
    cont = _same_matchup(a)
    nxt = a.cnt_before.shift(-1)
    ball = cont & nxt.eq(a.cnt_before+3) & a.cnt_before.lt(9)
    strike = cont & nxt.eq(a.cnt_before+1) & a.cnt_before.mod(3).lt(2)
    foul = cont & nxt.eq(a.cnt_before) & a.cnt_before.mod(3).eq(2) & a.pitch_result_raw.eq("F")
    y = a[[G, P, "cnt_before", STATE, "code"]].copy()
    y["stop8"] = ~cont
    y["ball8"], y["strike8"], y["foul8"] = ball, strike, foul
    y["other8"] = cont & ~(ball | strike | foul)
    y["base8"] = cont & a[STATE].shift(-1).ne(a[STATE])
    y["next8"] = a.rv6.shift(-1).where(cont, 0.)
    nxt_code = a.code.shift(-1).where(cont)
    for code in CODES:
        y["then_"+code] = nxt_code.eq(code)
    y["ended"] = a.pa_end.astype(bool)
    y["swung"] = a.is_swing.astype(bool)
    y["missed"] = a.is_whiff.astype(bool)
    y["next_code"] = nxt_code
    return y.loc[a.code.notna() & a.valid & y.next8.notna()].copy()


def _tree(t, q, c, parent):
    """Empirical transition backup, with partial pooling and a natural second pitch."""
    y = _transition_targets(t)
    after = ["then_"+k for k in CODES]
    fields = BRANCHES+["base8", "next8", "ended", "swung", "missed"]+after
    scale = float(y.next8.std(ddof=0))
    query = c[[P, "code", STATE]].copy()
    query["cnt_before"] = q.cnt_before.to_numpy()[parent]
    size = len(c)

    def level(keys, prior=None, prior_se=None, mass=0):
        g = y.groupby(keys, sort=False)
        ix = pd.MultiIndex.from_frame(query[keys]) if len(keys)>1 else pd.Index(query[keys[0]])
        agg = g[fields].mean()
        counts = g.size()
        # Cluster variance for cell means. A floor guards against a single
        # training game or no variation. Combine SEs by triangle inequality
        # because parent/child training observations are shared.
        cell_id = g.ngroup().to_numpy()
        scores = pd.DataFrame({"cell":cell_id, G:y[G].to_numpy(),
                               "r":y.next8.to_numpy()-agg.next8.to_numpy()[cell_id]})
        game_r = scores.groupby(["cell",G],sort=False).r.sum()
        sums = game_r.pow(2).groupby(level=0).sum().reindex(range(len(agg))).to_numpy()
        games = game_r.groupby(level=0).size().reindex(range(len(agg))).to_numpy()
        freq = counts.to_numpy()
        cluster = np.sqrt(sums*games/np.maximum(games-1,1))/freq
        cell_se = np.maximum(cluster,scale/np.sqrt(freq))
        idx = agg.index.get_indexer(ix)
        n = np.where(idx>=0,freq[idx],0)
        w = (n/(n+mass)) if mass else np.ones(size)
        if not mass and np.any(idx<0):
            raise ValueError("Historical count unavailable")
        result = agg.to_numpy(dtype=float)[idx] * w[:,None]
        se = cell_se[idx]*w
        if mass:
            result += (1-w[:,None])*prior
            se += (1-w)*prior_se
        return result,se,n

    cnt = ["cnt_before"]
    base,base_se,_ = level(cnt)
    state,state_se,_ = level(cnt+[STATE],base,base_se,100)
    typ,typ_se,_ = level(cnt+["code"],base,base_se,100)
    prior,prior_se = (state+typ)*.5, (state_se+typ_se)*.5
    local,local_se,_ = level(cnt+[STATE,"code"],prior,prior_se,120)
    fitted,se,n = level(cnt+[P,"code"],local,local_se,80)
    if not np.allclose(fitted[:,:5].sum(1),1,atol=1e-8):
        raise ValueError("Branch mass does not sum to one")
    for j,col in enumerate(fields[:10]):
        c[{"ended":"end8", "swung":"swing8", "missed":"miss8"}.get(col,col)] = fitted[:,j]
    c["pair_n8"] = n
    # The most likely observed continuation is descriptive, not a second action
    # prescription. Restrict this label to pitches seen before the current throw.
    codes = np.asarray(CODES,dtype=object)
    present = np.zeros((len(q),len(codes)),dtype=bool)
    present[parent,pd.Index(codes).get_indexer(c.code)] = True
    follow = fitted[:,10:]*present[parent]
    imax = follow.argmax(1)
    mx = follow[np.arange(size),imax]
    c["follow8"] = np.where(mx>0,codes[imax],None)
    c["follow_prob8"] = np.divide(mx,1-fitted[:,0],out=np.zeros(size),where=fitted[:,0]<1)
    keys = ["cnt_before",P,"code","next_code"]
    query["next_code"] = c.follow8
    c["follow_n8"] = y.groupby(keys,sort=False).size().reindex(
        pd.MultiIndex.from_frame(query[keys]),fill_value=0).to_numpy()
    c["m8"] = c.m6+c.next8
    # Working interval for the conditional mean, not individual pitch variation.
    c["lo8"] = c.lo6+c.next8-1.96*se
    c["hi8"] = c.hi6+c.next8+1.96*se
    return dict(history_n=int(len(y)),continuations=int((~y.stop8).sum()),
                pooled_n=[100,100,120,80],second="natural",tie=TIE)


def strategies(t,q,c):
    """All c rows for a pitch are retained. Never use actual or response fields in q."""
    assert t.dataset.eq("REG2026").all() and t.valid.all()
    assert t.game_date.max() < q.game_date.min()
    pid = c.parent.to_numpy(dtype=int)
    def total(x):
        return np.bincount(pid,weights=np.asarray(x,dtype=float),minlength=len(q))[pid]

    def normalize(x):
        a = np.asarray(x,dtype=float)
        den = total(a)
        if not (np.isfinite(a).all() and (a>=0).all() and (den>0).all()):
            raise ValueError("Policy has no positive mass")
        return a/den

    # S1 falls back to earlier pitches this game only for pitchers with no
    # pre-month history. S2 is the fitted behavior comparator, not a target.
    c["s1"] = normalize(c.use.fillna(c.today_n))
    c["s2"] = normalize(c.b8)
    c["s3"] = c.top6.astype(float)
    c["support"] = c.b8.ge(MIN_PROPENSITY) & c.cell_n.ge(MIN_CONTEXT)
    eligible = c.eligible6.astype(bool)
    eligible = eligible | ~eligible.groupby(c.parent).transform("any")
    for label,mu in [("s4",c.isolated),("s5",c.m6)]:
        best = mu.where(eligible).groupby(c.parent).transform("min")
        c[label] = normalize(eligible & (mu<=best+TIE))
    meta = _tree(t,q,c,pid)
    c["top8"] = c.m8.where(eligible).groupby(c.parent).rank("first").eq(1)
    for label in ["s1","s2","s3","s4","s5","top8"]:
        if not np.allclose(total(c[label]),1.,atol=1e-7):
            raise ValueError(f"Unknown or multiple {label} recommendations")
    return c,meta

@lru_cache(maxsize=1024)
def _critical(games):
    return float(student_t.ppf(.975,games-1))


def _interval(x, game, games):
    x = np.asarray(x,float)
    avg = float(x.mean())
    if games<2:
        return avg,None,None
    sums = np.bincount(game,weights=x-avg,minlength=games)
    half = _critical(games)*np.sqrt(games/(games-1)*np.dot(sums,sums))/len(x)
    return avg,float(avg-half),float(avg+half)


def _ess(w):
    norm = np.dot(w,w)
    return float(w.sum()**2/norm) if norm else 0.


def evaluate_policy(d,c,docs=None):
    """Forward cross-fitting only. Compare one and two throws on separate risk sets.

    All estimates target the observed-state population whose realized pitch(es)
    are in the candidate set. Trimming conditions on action coverage. It cannot
    justify an unconditional or causal interpretation for all scheduled throws.
    """
    roster = d.loc[d.dataset.eq("KS2026"),P].drop_duplicates().tolist()
    df = d.loc[d.dataset.eq("REG2026")].sort_values([G,"game_pitch_seq"]).reset_index(drop=True)
    if not len(df) or not df[RID].is_unique:
        raise ValueError("Policy evaluation requires unique, held-out regular games")
    ix = pd.Index(df[RID]).get_indexer(c[RID])
    fields = [RID,"actual","b8","m6","m8","top5","top8","s1","s2","s3","s4","s5","support",
              "cell_n","n","use","stop8","ball8","strike8","foul8","other8","base8"]
    pool = c.loc[ix>=0,fields].reset_index(drop=True)
    ix = ix[ix>=0]
    n = len(df)
    def array(k):
        return pool[k].to_numpy(dtype=float)

    def sum_state(x):
        return np.bincount(ix,weights=x,minlength=n)

    observed = pool.actual.to_numpy(dtype=bool)
    count = sum_state(observed)
    if (count>1).any():
        raise ValueError("Multiple observed actions per state")
    prop = array("b8")
    retained = count==1
    if not np.isfinite(prop).all() or np.any(prop<=0.) or not np.allclose(
            sum_state(prop)[retained],1,atol=2e-6):
        raise ValueError("Invalid behavior propensities")
    mu,mu8 = array("m6"),array("m8")
    y = df.rv6.to_numpy(dtype=float)
    usable = retained & df.valid.to_numpy(bool) & np.isfinite(y)
    cont = _same_matchup(df).to_numpy(dtype=bool)
    nxt = np.minimum(np.arange(n)+1,n-1)
    # Comparing policies on identical observed two-throw paths requires a known
    # second action on continuations. Terminal cases stay in the denominator.
    usable2 = usable & (~cont | usable[nxt])
    y2 = np.where(cont,y[nxt],0.)
    y12 = y+y2

    def logged(x):
        return sum_state(observed*x)

    q1,q12 = logged(mu),logged(mu8)
    q2 = np.where(cont,q1[nxt],0.)
    actual_prob = logged(prop)
    support = pool.support.to_numpy(bool)
    weak = prop<MIN_PROPENSITY
    use = array("use")
    val = {}
    for name,col in [("M5","top5"),("S1","s1"),("S2","s2"),("S3","s3"),
                     ("S4","s4"),("S5","s5"),("M8","top8")]:
        a = array(col)
        if np.any(a<0.) or not np.allclose(sum_state(a)[usable],1,atol=2e-6):
            raise ValueError(f"{name} invalid policy")
        val[name] = dict(
            weight=logged(a/prop),first=sum_state(a*mu),double=sum_state(a*mu8),
            support=sum_state(a*support),weak=sum_state(a*weak),prob=sum_state(a*prop),
            cell=sum_state(a*array("cell_n")),history=sum_state(a*array("n")),
            eligible_use=sum_state(a*np.isfinite(use)),rare=sum_state(a*(use<.05)),
            concentration=sum_state(a*a))

    # Each row includes both perturbation-specific CIs and paired change vs.
    # observed behavior. Multiple overlapping starts share their game cluster.
    groups = [("league","","","",np.ones(n,dtype=bool))]
    groups += [("monthly","","",str(k),df.fold.eq(k).to_numpy()) for k in sorted(df.fold.unique())]
    if roster:
        groups.append(("ks_pitchers","","","",df[P].isin(roster).to_numpy()))
    names = df.drop_duplicates(P).set_index(P).pitcher_name.to_dict()
    for pid in roster:
        if pid in names:
            groups.append(("pitcher",str(pid),str(names[pid]),"",df[P].eq(pid).to_numpy()))
    allgames = df[G].to_numpy()
    scopes = {1:[],2:[]}
    for horizon,scope in [(1,usable),(2,usable2)]:
        for group,pid,pname,fold,mask in groups:
            loc = np.flatnonzero(mask & scope)
            if not len(loc):
                continue
            gids,distinct = pd.factorize(allgames[loc])
            tags = dict(group=group,pitcher_id=pid,pitcher_name=pname,fold=fold,horizon=horizon,
                        n=int(len(loc)),total=int(mask.sum()),games=int(len(distinct)))
            scopes[horizon].append((tags,loc,gids))
    policies = [(name,name,None) for name in ("M5","S1","S2","S3","S4","S5")]
    policies += [("M8","M8","natural"),("M8_S5","M8","S5"),("S3_S3","S3","S3"),
                 ("S5_S5","S5","S5"),("M5_M5","M5","M5")]
    result = []
    for name,first,second in policies:
        horizon = 2 if second else 1
        target = y12 if second else y
        ch = val[first]
        w = ch["weight"]
        dm = ch["double" if second else "first"]
        if second and second!="natural":
            future = val[second]
            w12 = w*np.where(cont,future["weight"][nxt],1.)
            v2 = np.where(cont,future["first"][nxt],0.)
            r1,r2 = y+v2-q12,y2-q2
            second_mass = np.where(cont,future["support"][nxt],1.)
        else:
            # If second action is natural, the second DR terms cancel and
            # only a likelihood ratio for the initial action is appropriate.
            w12 = w
            r1,r2 = target-(q12 if second else q1),0.
            second_mass = np.ones(n)
        for tags,loc,gid in scopes[horizon]:
            size,games = tags["n"],tags["games"]
            wf,wt = w[loc],w12[loc]
            first_support = float(ch["support"][loc].mean())
            joint_support = float(np.average(second_mass[loc],weights=wf)) if wf.sum() else 0.
            weak_mass = float(ch["weak"][loc].mean())
            support_rate = min(first_support,joint_support)
            raw_ess = _ess(wt)
            raw_ok = (raw_ess>=100 and raw_ess>=.1*size and games>=10 and
                      support_rate>=.90 and .8<=wt.mean()<=1.2 and .8<=wf.mean()<=1.2)
            # Candidate support and the likelihood ratios before truncation are
            # not made more favorable by capping extreme observations.
            known = ch["eligible_use"][loc].sum()
            fixed = dict(**tags,strategy=name,first=first,second=second or "",
                         matches=int((wt>0).sum()),match_pct=float(100*(wt>0).mean()),
                         raw_ess=raw_ess,raw_ess_pct=100*raw_ess/size,raw_weight_mean=float(wt.mean()),
                         raw_weight_max=float(wt.max()),raw_weight_p99=float(np.quantile(wt,.99)),
                         min_logged_prob=float(actual_prob[loc].min()),
                         support_pct=100*support_rate,first_support_pct=100*first_support,
                         second_support_pct=100*joint_support if second and second!="natural" else None,
                         weak_pct=100*weak_mass,mean_propensity=float(ch["prob"][loc].mean()),
                         mean_cell_n=float(ch["cell"][loc].mean()),mean_prior_n=float(ch["history"][loc].mean()),
                         rare_pct=float(100*ch["rare"][loc].sum()/known) if known else None,
                         concentration=float(ch["concentration"][loc].mean()),
                         dm=float(dm[loc].mean()),observed=float(target[loc].mean()),
                         observed_match_rv=float(target[loc][wt>0].mean()) if (wt>0).any() else None,
                         enough=bool(raw_ok),next_n=int(cont[loc].sum()) if second else 0)
            for cap in CAPS:
                ceiling = np.inf if cap=="none" else float(cap)
                a,b = np.minimum(wf,ceiling),np.minimum(wt,ceiling)
                ipw = a*y[loc]
                dr = dm[loc]+a*r1[loc]
                if second:
                    ipw += b*y2[loc]
                    if second!="natural":
                        dr += b*r2[loc]
                eff = _ess(b)
                ip,ipl,iph = _interval(ipw,gid,games)
                est,lo,hi = _interval(dr,gid,games)
                delta,dl,dh = _interval(dr-target[loc],gid,games)
                result.append(dict(**fixed,cap=cap,ipw=ip,ipw_lo=ipl,ipw_hi=iph,
                                   dr=est,dr_lo=lo,dr_hi=hi,delta=delta,delta_lo=dl,delta_hi=dh,
                                   ess=eff,ess_pct=100*eff/size,weight_mean=float(b.mean()),
                                   clipped_pct=float(100*((wf>ceiling)|(wt>ceiling)).mean())))

    check = []
    for tags,loc,gid in scopes[2]:
        actual_y = y12[loc]
        delta,e_lo,e_hi = _interval((q12[loc]-actual_y)**2-(q1[loc]-actual_y)**2,gid,tags["games"])
        check.append(dict(**tags,rmse8=float(np.sqrt(np.mean((q12[loc]-actual_y)**2))),
                          mae8=float(np.abs(q12[loc]-actual_y).mean()),
                          rmse6_zero=float(np.sqrt(np.mean((q1[loc]-actual_y)**2))),
                          delta_mse=delta,lo=e_lo,hi=e_hi,
                          stop_brier=float(np.mean((logged(array("stop8"))[loc]-~cont[loc])**2)),
                          continued=int(cont[loc].sum())))
    if docs is not None:
        pd.DataFrame(result).round(10).to_csv(Path(docs)/"V7_POLICY_EVALUATION.csv",
                                              index=False,encoding="utf-8-sig")
        pd.DataFrame(check).round(10).to_csv(Path(docs)/"V7_TWO_PITCH.csv",index=False,encoding="utf-8-sig")
    return dict(overall=[r for r in result if r["group"]=="league"],
                pitchers=[r for r in result if r["group"]=="pitcher" and r["cap"]==str(BASE_CAP)],
                monthly=[r for r in result if r["group"]=="monthly" and r["cap"]==str(BASE_CAP)],
                ks_pitchers=[r for r in result if r["group"]=="ks_pitchers"],
                two_pitch=check,base_cap=str(BASE_CAP),notes=[
        "정규시즌 전월까지 추정한 B8과 M6 및 후속 가치만 쓴 순방향 교차 적합이다. KS는 투수 명단을 정하는 데만 참조한다.",
        "S1은 월 이전 구사율이며 이력이 없으면 당일 직전까지의 구사율이다. S2는 B8, S3는 M6 1위다. S4와 S5는 구종 단독 및 조합 반영 기대 RV가 각각 최저치에서 0.01 이내인 실행 후보의 균등 혼합이다.",
        "M8은 M6와 과거 동일 매치업의 다음 1구 RV를 더한다. 종료·교체는 후속 0이다. 후속 구종은 관측 전이의 예측 최빈값이며 지지 표본 및 근사 구간을 함께 본다.",
        "한 공과 두 공의 분모를 구분한다. 동일 타석·투수·타자에서 연속으로 관측한 최대 두 투구의 RV만 합치며 비투구 사건은 합산하지 않는다. 각 시점에 실제 구종이 후보 밖이면 해당 경로를 평가에서 제외한다.",
        "M8은 첫 공만 바꾸고 이후 자연 선택을 유지한다. 밑줄로 연결한 전략은 두 공의 조건부 확률비를 누적한다. M8의 후속 예측은 자연 선택하의 값이므로 후속 정책까지 바꾼 경우 첫 단계 작업 모형으로만 쓴다.",
        "IPW는 시점별 확률비로 실제 RV를 가중한다. DR은 정책 평균 예측에 각 시점의 잔차 보정항을 합친다. 제한 없음과 5·10·20을 비교하고 제한 시 편향 가능성이 있다. 95% 구간은 경기 군집 t 근사이며 추정 모형을 고정한다.",
        "B8 2% 이상 및 투수·구종·좌우·카운트 3구 이상을 지지로 본다. 두 단계 지지는 첫 공의 지지와 관측 경로의 첫 가중 후 후속 지지 중 낮은 값이다. 종료 경로의 후속 지지는 1이다.",
        "무제한 ESS 100 미만 또는 대상의 10% 미만, 경기 10개 미만, 지지 질량 90% 미만, 가중치 평균 0.8~1.2 밖은 판정을 보류한다. 이를 통과해도 인과적 우열을 보장하지 않는다.",
        "일관성·양의 선택확률과 모든 시점의 교란 통제가 필요하다. 숨은 부상, 사인과 목표 위치, 후보 밖 제외 및 동일 경기의 간섭을 해결할 수 없다. 혼합 및 두 공 전략은 실험 가설이다."
    ])
