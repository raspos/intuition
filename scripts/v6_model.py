"""Time-ordered run values & pre-pitch histories. No writes to v3–v5 artifacts."""
import numpy as np
import pandas as pd

RID = "raw_record_id"
PT = "pitch_type_code"
P = "pitcher_id"
H = "batter_bats"
B = "batter_id"
C = "count_before"
G = "game_id"
STATE = "state_before"
HALF = [G, "inning", "top_bot"]
Y = ["rv6", "whiff", "strike", "bb", "run_event"]
RISK = "steal success wp dp advance k bb hbp hit xbh sf gb run_event score_run multi out".split()
PHY = "speed px pz flight x z xz2 low zone ball".split()
CODES = ["FF","SL","SI","CH","FS","CU","FC","ST","KN"]


def states(e):
    for when in ["before", "after"]:
        b = e["base_"+when]
        for j in [1,2,3]:
            e[f"on_{j}b_{when}"] = b.str[j-1].eq("1").astype(int)
        bases = sum(e[f"on_{j}b_{when}"] * 2**(j-1) for j in [1,2,3])
        e["state_"+when] = bases + 8 * e["outs_"+when].clip(0,2)
        count = e["count_"+when]
        e["cnt_"+when] = count.map({f"{b}-{s}": b*3+s for b in range(4) for s in range(3)}).fillna(0).astype(int)
    e["valid"] = e.event_valid.astype(bool)
    e["remaining_runs"] = e.runs_remaining
    return e


def expectation(history):
    # Non-pitch events are valued separately. Only pre-pitch states train RE.
    x = history.loc[history.valid]
    a = x.loc[x.cnt_before.eq(0)]
    def smooth(ix, y, base, strength):
        return (np.bincount(ix, weights=y, minlength=len(base)) + base*strength) / (
            np.bincount(ix, minlength=len(base)) + strength)
    outs = smooth(a.outs_before, a.remaining_runs, np.repeat(a.remaining_runs.mean(),3),10)
    re24 = smooth(a[STATE], a.remaining_runs, np.repeat(outs,8),10)
    lift = smooth(x.cnt_before, x.remaining_runs - re24[x[STATE]], np.zeros(12),80)
    prior = (re24[:,None] + lift - lift[0]).clip(0)
    re = smooth(x[STATE]*12 + x.cnt_before, x.remaining_runs, prior.ravel(),80)
    return re24, re


def value(e, tables):
    re24,re = tables
    e["re24_before"] = re24[e[STATE]]
    e["re_before"] = re[e[STATE]*12 + e.cnt_before]
    e["re_after"] = np.where(e.inning_end, 0., re[e.state_after*12 + e.cnt_after])
    e["rv6"] = (e.runs + e.re_after - e.re_before).where(e.valid)
    return e


def prepare(src, ledger, extra):
    # Rebuild the lead from earlier events only. The opening snapshot can include a home run.
    columns = [RID,G,"inning","top_bot","seqno","runs"]
    book = pd.concat([ledger[columns],extra[columns]],ignore_index=True)
    book = book.sort_values(HALF+["seqno"],ascending=[True,True,False,True])
    sign = np.where(book.top_bot.eq("TOP"),-1,1)
    change = -sign*book.runs
    book["lead"] = (change.groupby(book[G]).cumsum()-change)*sign
    src = src.copy()
    src["score_diff_pitching_team"] = src[RID].map(book.loc[book[RID].isin(src[RID])].set_index(RID).lead)
    d = src.drop(columns=["outs_before",C,"seqno"]).merge(
        ledger.drop(columns=[G,"inning","top_bot",P,B,"text"]), on=RID, validate="1:1",how="left")
    assert d.event_valid.notna().all() and len(d)==len(ledger)
    d = states(d.sort_values([G,"game_pitch_seq"]).reset_index(drop=True))
    for j in [1,2,3]:
        d[f"on_{j}b"] = d[f"on_{j}b_before"]
    d["code"] = d[PT]
    d["fold"] = np.where(d.dataset=="KS2026","KS",d.game_date.str[:7])
    d["legacy"] = d.model_c_rec_code
    d["pitch_rv"] = np.nan  # assigned from the archived monthly fold
    d["starter"] = d.groupby([G,"fielding_team"])[P].transform("first").eq(d[P])
    d["late"] = d.inning.ge(7) & d.score_diff_pitching_team.abs().le(2)
    d["balls"] = d.cnt_before//3
    d["strikes"] = d.cnt_before%3
    # This endpoint counts called and swinging strikes, bunt strikes and count-changing fouls.
    # In-play outs are tracked as outs, unlike the broader archived proxy.
    d["is_strike_gained"] = d.pitch_result_raw.isin(["S","T","V","W"]) | (
        d.pitch_result_raw.eq("F") & d.strikes.lt(2))
    # Only terminal pitches earn PA outcomes. A separate automatic walk is not a pitch.
    end = d.pa_outcome_category.where(d.pa_end)
    for f, cats in dict(k=["SO"],bb=["BB"],hbp=["HBP"],hit=["1B"],xbh=["2B","3B","HR"],
                        dp=["GDP"],sf=["SF"]).items():
        d[f] = end.isin(cats).astype(float)
    d["gb"] = ((d.pa_end & d.pa_result_text.str.contains("땅볼",na=False)) | d.dp.eq(1)).astype(float)
    for key,v in dict(steal=d.sb_attempt,success=d.sb_success,wp=d.wild_pitch+d.passed_ball,
                      advance=d.advance,out=d.outs_after-d.outs_before,score_run=d.runs,
                      multi=d.runs-1,run_event=d.sb_attempt+d.runner_out+d.wild_pitch+d.passed_ball).items():
        d[key] = v.gt(0).astype(float)
    for name,k in dict(speed="speed_kmh",px="pfx_x_cm",pz="pfx_z_cm",flight="flight_time_sec",
                       x="plate_x_ft",z="plate_z_ft",zone="in_strike_zone",ball="is_ball",
                       whiff="is_whiff",strike="is_strike_gained").items():
        d[name] = d[k].astype(float)
    d["xz2"] = d.x**2+d.z**2
    d["low"] = (d.z < d.sz_bot_ft).astype(float).where(d.z.notna() & d.sz_bot_ft.notna())
    d["zone"] = d.zone.where(d.x.notna() & d.z.notna())
    d["code"] = d.code.where(d.code.isin(CODES))
    group = d.groupby([G,"pa_id",P,B],sort=False)
    for j in [1,2,3]:
        d["lag"+str(j)] = group.code.shift(j).fillna("-")
    d["last_speed"] = group.speed.shift()
    d["last_swing"] = group.is_swing.shift().eq(True)
    d["last_miss"] = group.whiff.shift().eq(1.)
    d["last_ball"] = group.ball.shift().eq(1.)
    d["prev"] = d.groupby([G,P],sort=False).code.shift().fillna("-")
    d["today"] = d.groupby([G,P],sort=False).cumcount()
    for j in ["is_swing","whiff"]:
        d[j+"_past"] = d.groupby([G,B],sort=False)[j].cumsum()-d[j].astype(int)
    d["seen"] = d.groupby([G,B],sort=False).cumcount()
    extra = states(extra.copy())
    extra["fold"] = extra[G].map(d.drop_duplicates(G).set_index(G).fold)
    assert extra.fold.notna().all()
    return d.copy(), extra


def expand(q, train):
    """The current code contributes only after the current prediction, even for a debut."""
    agg = train.groupby([P,"code"]).size().unstack(fill_value=0).reindex(columns=CODES,fill_value=0)
    total = agg.reindex(q[P],fill_value=0).to_numpy()
    g = q.groupby([G,P],sort=False).ngroup()
    bat = q.groupby([G,P,B],sort=False).ngroup()
    parts = []
    for j,k in enumerate(CODES):
        flag = q.code.eq(k).astype(int)
        m = pd.DataFrame({"today_n":flag, "speed_n":flag*q.speed.notna(),
                          "loc_n":flag*(q.x.notna() & q.z.notna()),"sum_speed":flag*q.speed.fillna(0),
                          "sum_x":flag*q.x.where(q.xz2.notna(),0),"sum_z":flag*q.z.where(q.xz2.notna(),0),
                          "sum_xz2":flag*q.xz2.fillna(0)})
        hist = m.groupby(g,sort=False).cumsum()-m
        hist["repeat"] = flag.groupby(bat,sort=False).cumsum()-flag
        mask = (total[:,j]>0) | hist.today_n.gt(0)
        sub = hist.loc[mask].copy()
        sub["code"] = k
        sub["n"] = total[mask,j]
        parts.append(sub)
    c = pd.concat(parts).sort_index(kind="stable").rename_axis("parent").reset_index()
    ii = c.parent.to_numpy()
    for k in [RID,P,H,B,C,STATE,"catcher_id","prev","lag1","lag2","lag3","runner1_id","runner2_id","runner3_id","pitcher_throws"]:
        c[k] = q[k].to_numpy()[ii]
    c["actual"] = c.code.eq(q.code.to_numpy()[ii])
    return c


def aligned(t,c,keys,fields=None):
    g = t.groupby(keys,sort=False)
    index = pd.MultiIndex.from_frame(c[keys]) if len(keys)>1 else pd.Index(c[keys[0]])
    if fields is None:
        return g.size().reindex(index,fill_value=0).to_numpy(dtype=float)
    v = g[fields].mean()
    n = g[fields].count()
    return (v.reindex(index).fillna(0).to_numpy(), n.reindex(index,fill_value=0).to_numpy())


def rates(t,c,keys,fields,weight,prior=None):
    mean,n = aligned(t,c,keys,fields)
    if prior is None:
        prior = t[fields].mean().fillna(0).to_numpy()
    return (mean*n + weight*prior)/(n+weight)


def usage(t,c,q):
    ii = c.parent.to_numpy()
    n = aligned(t,c,[P])
    use = (c.n / np.maximum(n,1)).to_numpy()
    c["use"] = np.where(n>0,use,np.nan)
    prior = (c.n.to_numpy()+.5)/(n+4.5)
    parts = []
    for keys,shrink in [([H],40),([C],30),([H,C],20),([STATE],40),(["catcher_id"],60),(["prev"],40)]:
        den = aligned(t,c,[P]+keys)
        num = aligned(t,c,[P]+keys+["code"])
        parts.append((num+shrink*prior)/(den+shrink))
        if keys == [H,C]:
            c["cell_n"] = num.astype(int)
            c["situ"] = num/np.where(den>0,den,np.nan)
    mix = np.average(parts,axis=0,weights=[2,2,4,1,1,1])
    p = mix + c.today_n.to_numpy()/40.
    c["prob"] = p / np.bincount(ii,weights=p,minlength=len(q))[ii]


def runner_history(t,c,non):
    on = t.loc[t.on_1b.eq(1) & t.on_2b.eq(0)]
    # Infer first-base steal hazard only from prior opportunities with second open.
    prior = on.sb1_attempt.mean()
    made = on.loc[on.sb1_attempt.gt(0)]
    success = made.sb1_success.mean() if len(made) else .5
    rr,cs = [],[]
    for key in ["runner1_id",P,"catcher_id"]:
        rr.append(rates(on,c,[key],["sb1_attempt"],60,np.array([prior]))[:,0])
        cs.append(rates(made,c,[key],["sb1_success"],12,np.array([success]))[:,0])
    den = aligned(on,c,[P])
    hold = non.loc[non.base_before.str.startswith("10") & ((non.pitcher_pickoff>0)|(non.disengagement>0))]
    pick = (aligned(hold,c,[P])+40*len(hold)/max(len(on),1))/(den+40)
    progress = []
    for key in ["runner2_id","runner3_id"]:
        a = t.loc[t[key].notna()]
        progress.append(rates(a,c,[key],["advance"],50)[:,0])
    return np.array(rr),np.array(cs),pick,progress

def features(t,q,extra):
    c = expand(q,t)
    usage(t,c,q)
    ii = c.parent.to_numpy()
    def pre(k):
        return q[k].to_numpy(dtype=float)[ii]
    blocks = []
    def add(*arrays):
        for a in arrays:
            v = np.asarray(a,dtype=np.float32).reshape(len(c),-1)
            if not np.isfinite(v).all():
                raise ValueError(f"Non-finite feature {len(blocks)}")
            blocks.append(v)
    on1,on2,on3,outs = [pre(k) for k in ["on_1b","on_2b","on_3b","outs_before"]]
    loaded = on1*on2*on3
    any_base = np.maximum.reduce([on1,on2,on3])
    b,s = pre("balls"),pre("strikes")
    base = rates(t,c,[C],Y,20)
    cell = rates(t,c,[STATE,C],Y,150,base)
    pitch = rates(t,c,["code"],Y,40)
    count_type = rates(t,c,[C,"code"],Y,140,base)
    add(base,cell,pitch,count_type,rates(t,c,[STATE,C,"code"],Y,200,cell),
        rates(t,c,[P,"code"],Y,180,pitch), rates(t,c,[B,"code"],Y,120,pitch),
        rates(t,c,[H,"pitcher_throws","code"],Y,180,pitch),
        rates(t,c,[P,H,C,"code"],Y,80,count_type),
        pre("re_before"),b,s,on1,on2,on3,outs,(b==3),(s==2))
    m3 = sum(a.shape[1] for a in blocks)
    # Physical summaries are conditional on observed coordinates only.
    phys,counts = aligned(t,c,[P,"code"],PHY)
    for i,k in enumerate(PHY):
        c[k] = np.where(counts[:,i]>0,phys[:,i],np.nan)
    c["spread"] = np.sqrt((c.xz2-c.x**2-c.z**2).clip(lower=0))
    ptype = rates(t,c,["code"],PHY,20)
    phys = rates(t,c,[P,"code"],PHY,30,ptype)
    speed,px,pz,flight,x,z,xz2,low,zone,ball = phys.T
    spread = np.sqrt(np.maximum(xz2-x*x-z*z,0))
    # Joint event history by base/out, count, pitch, then player-specific shrinkage.
    count_prior = rates(t,c,[C],RISK,40)
    state_prior = rates(t,c,[STATE,C],RISK,100,count_prior)
    risk = rates(t,c,[STATE,C,"code"],RISK,100,state_prior)
    # Apply shrunk relative tendencies to the local hazard, keeping its exposure scale.
    league = t[RISK].mean().to_numpy()
    bytype = rates(t,c,["code"],RISK,300)
    personal = rates(t,c,[P,"code"],RISK,300,bytype)
    batter = rates(t,c,[B,"code"],RISK,250,bytype)
    scale = ((.65*personal+.35*batter+.002)/(league+.002)).clip(.3,3)
    risk = pd.DataFrame((risk*scale).clip(0,1),columns=RISK)
    rr,cs,hold,progress = runner_history(t,c,extra)
    open1 = on1*(1-on2)
    attempt = (rr.mean(axis=0)*open1)
    risk["steal"] = np.where(open1,.5*risk.steal+.5*attempt,risk.steal)*any_base
    conversion = np.divide(risk.success,risk.steal,out=np.zeros(len(c)),where=risk.steal.gt(0)).clip(0,1)
    risk["success"] = risk.steal*np.where(open1,cs.mean(axis=0),conversion)
    risk["k"] *= (s==2)
    risk["bb"] *= (b==3)
    risk["sf"] *= any_base*(outs<2)
    risk["dp"] *= on1*(outs<2)
    risk["advance"] *= any_base
    risk["multi"] *= any_base
    # WP/PB can occur on a dropped third strike even with bases empty.
    risk["wp"] *= np.maximum(any_base,(s==2))
    # A batter advancing beyond first can be put out even when the bases started empty.
    risk["run_event"] = np.maximum.reduce([risk.steal,risk.wp,
                            risk.run_event]).clip(0,1)
    c[RISK] = risk
    c["success_cond"] = risk.success/risk.steal.replace(0,np.nan)
    add(phys,spread,risk,rr.T*open1[:,None],cs.T*open1[:,None],hold*open1,
        progress[0]*on2,progress[1]*on3,flight*open1,risk.gb*on1*(outs<2),
        risk.hit*on2,risk.xbh*on2,risk.advance*on2,low*on3,risk.wp*on3,
        low*risk.wp*on3,risk.sf*on3,risk.k*on3,risk.out*on2,risk.score_run*on3,
        (risk.bb+risk.hbp)*loaded,risk.k*loaded,risk.xbh*loaded,risk.multi*loaded,
        pre("inning"),pre("score_diff_pitching_team"),pre("late"),pre("starter"),
        pre("today"),pre("times_through_order"),pre("late")*risk.score_run)
    m4 = sum(a.shape[1] for a in blocks)
    c["delta_speed"] = c.sum_speed/c.speed_n.replace(0,np.nan)-c.speed
    ln = c.loc_n.where(c.loc_n>=2)
    c["delta_spread"] = np.sqrt((c.sum_xz2/ln-(c.sum_x/ln)**2-(c.sum_z/ln)**2).clip(lower=0))-c.spread
    gap = np.nan_to_num(speed-pre("last_speed"),nan=0.)
    same = [c.code.eq(c["lag"+str(j)]).astype(float) for j in [1,2,3]]
    ds = c.delta_speed.fillna(0)*c.speed_n/(c.speed_n+5)
    dl = c.delta_spread.fillna(0)*c.loc_n/(c.loc_n+10)
    add(c.prob,c["repeat"],*same,sum(same),gap,abs(gap),gap*pre("last_swing"),
        pre("last_swing"),pre("last_miss"),pre("last_ball"),pre("whiff_past")/(pre("seen")+5),
        pre("is_swing_past")/(pre("seen")+5),c.today_n,ds,dl,ds*speed,dl*ball,
        rates(t,c,["lag1","code",C],Y,140,count_type),
        rates(t,c,["lag2","lag1","code"],Y,150,pitch),
        rates(t,c,[P,"prev","code"],Y,200,pitch))
    return c,np.column_stack(blocks),[m3,m4,sum(a.shape[1] for a in blocks)]


def fit_predict(train, y, games, x, ends, c, q):
    ix = c.parent.to_numpy()
    codes,groups = pd.factorize(games)
    mu,sd = train.mean(0,dtype=float),train.std(0,dtype=float)
    sd[sd<1e-8] = 1
    def design(a):
        z = np.empty((len(a),a.shape[1]+1),dtype=np.float64)
        z[:,0] = 1
        z[:,1:] = np.clip((a-mu)/sd,-8,8)
        return z
    z = design(train)
    penalty = np.eye(z.shape[1])*len(z)*.02
    penalty[0,0] = 0
    gram = z.T@z+penalty
    target = z.T@y
    for level,width in enumerate(ends,3):
        p = width+1
        inv = np.linalg.inv(gram[:p,:p])
        beta = inv@target[:p]
        if level==5:
            residual = y[:,0]-z@beta[:,0]
            u = np.zeros((len(groups),p))
            for j in range(p):
                u[:,j] = np.bincount(codes,weights=z[:,j]*residual)
            cov = inv@u.T@u@inv * len(groups)/(len(groups)-1)
        result = []
        for start in range(0,len(c),12000):
            m = design(x[start:start+12000])[:,:p]
            pred = m@beta
            if level==5:
                se = np.sqrt(np.maximum(((m@cov)*m).sum(1),0))
                pred = np.column_stack((pred,se))
            result.append(pred)
        pred = np.vstack(result)
        c[f"m{level}"] = pred[:,0]
        for j,k in enumerate(Y[1:],1):
            v = pred[:,j].clip(0,1)
            if k=="bb":
                v *= q.balls.to_numpy()[ix]==3
            c[f"m{level}_{k}"] = v
    c["lo"] = c.m5-1.96*pred[:,-1]
    c["hi"] = c.m5+1.96*pred[:,-1]
    c["limited"] = ~(((c.n>=15)&((c.prob>=.03)|(c.cell_n>=3)|(c.today_n>=2))) |
                     ((c.n>=5)&(c.cell_n>=3)) | (c.today_n>=3))
    c["score"] = c.m5+.5*pred[:,-1]+y[:,0].std()/(2*np.sqrt(c.n+20))-.005*np.log(c.prob)
    return beta,cov,mu,sd


def rank(c):
    g = c.parent
    available = ~c.limited | c.limited.groupby(g).transform("all")
    primary = c.use.fillna(c.today_n)
    for k,v in dict(primary=-primary, common=-c.situ.fillna(primary), top1=c.m1, top2=-c.prob,
                    top3=c.m3,top4=c.m4,raw5=c.m5,top5=c.score.where(available)).items():
        c[k] = v.groupby(g).rank("first").eq(1)
    best = c[c.top5].set_index("parent")
    c["alt"] = available & (c.score<=g.map(best.score)+.01) & (c.hi>=g.map(best.lo)) & (c.lo<=g.map(best.hi))
    assert c.loc[c.top5,"alt"].all()
