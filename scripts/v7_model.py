"""v7.0 pre-pitch comparisons. Build each historical feature only on the preceding months."""
import numpy as np
import pandas as pd
from v6_model import G, P, B, H, C, STATE, RID, CODES, aligned, rates

EVENTS = "strike favorable whiff k bb dp xbh score_run wp run_event steal".split()
TARGET = ["rv6", *EVENTS]
STEPS = ["no_type","isolated","after1","after3","after_pa","after_game","after_share","m6"]
STAGES = [f"b{j}" for j in range(1,9)]
PID = [G,P]
PA = [G,"pa_id",P,B]


def describe(d):
    """Outcome columns are targets. For covariates use only lagged measurements."""
    d=d.copy()
    pa=d.groupby(PA,sort=False)
    d["prev_result"]=pa.pitch_result_text.shift()
    d["response"]=pa.pitch_result_raw.shift().fillna("-")
    d["seq2"]=d.lag2+"|"+d.lag1
    d["seq3"]=d.lag3+"|"+d.seq2
    d["inplay"]=d.pitch_result_raw.eq("H").astype(int)
    d["foul"]=d.pitch_result_raw.isin(["F","W"]).astype(int)
    d["called"]=d.pitch_result_raw.eq("T").astype(int)
    d["contact"]=(d.is_swing & d.whiff.eq(0)).astype(int)
    d["favorable"]=(~d.pa_end & ~d.inning_end & (d.cnt_after%3>d.cnt_after//3)
                     & (d.strikes<=d.balls)).astype(float)
    d["prev_pa_count"]=(d.groupby([G,P,B],sort=False).cumcount()-pa.cumcount()).clip(upper=8)
    d["prior_pa_seen"]=d.prev_pa_count.gt(0)
    d["workload"]=(d.today//15).clip(upper=8)
    d["phase"]=d.inning.clip(upper=9)
    d["big"]=d.score_diff_pitching_team.abs().ge(5)
    # This label is never used in the evaluation window as a predictor.
    following=d.groupby([G,"fielding_team"],sort=False)[P].shift(-1)
    d["change_label"]=following.ne(d[P]).astype(float).where(following.notna())
    g=d.groupby([G,P,"code"],sort=False)
    for k in ["speed","px","pz"]:
        prior=g[k].shift()
        shift=d[k]-prior
        d["drift_"+k]=shift.groupby([d[G],d[P]],sort=False).shift()
    d["drift_bin"]=np.select([d.drift_speed.le(-2),d.drift_speed.ge(2),d.drift_speed.isna()],[-1,1,2],0)
    movement=np.hypot(d.drift_px,d.drift_pz)
    d["move_bin"]=np.select([movement.ge(5),movement.isna()],[1,2],0)
    for j in (5,10):
        rep=pd.Series(0,index=d.index)
        for k in CODES:
            mark=d.code.eq(k).astype(int)
            cum=mark.groupby([d[G],d[P]],sort=False).cumsum()-mark
            count=cum-cum.groupby([d[G],d[P]],sort=False).shift(j,fill_value=0)
            d[f"_f{j}_{k}"]=count.astype("int8")
            rep=rep.where(d.code.ne(k),count)
        d[f"_recent{j}"]=rep.to_numpy()
    d["repeated"]=d.groupby([*PA,"code"],sort=False).cumcount().fillna(0).clip(upper=2).astype(int)
    same=d.groupby([G,P,B,"code"],sort=False).cumcount()
    d["experienced"]=(same-d.groupby([*PA,"code"],sort=False).cumcount()).fillna(0).clip(upper=3).astype(int)
    d["game_seen"]=d.groupby([G,P,"code"],sort=False).cumcount().fillna(0).clip(upper=10).astype(int)
    return d.copy()


def hook(t,q):
    keys=["starter","workload","phase"]
    target=["change_label"]
    cells=t.groupby(keys).change_label.agg(["sum","count"])
    cells["rate"]=(cells["sum"]+50*t.change_label.mean())/(cells["count"]+50)
    lookup=cells.rate
    def infer(d):
        return lookup.reindex(pd.MultiIndex.from_frame(d[keys])).fillna(t.change_label.mean()).to_numpy()
    q["hook_rate"]=infer(q)
    q["high_hook"]=q.hook_rate.ge(np.quantile(infer(t),.90))


def exposures(q,c):
    ix=c.parent.to_numpy()
    for k in ["response","seq2","seq3","prior_pa_seen","drift_bin","move_bin","late","workload","phase","big"]:
        c[k]=q[k].to_numpy()[ix]
    codes=pd.Categorical(c.code,categories=CODES).codes
    prev=np.zeros(len(c),dtype=int)
    for k in CODES:
        flag=q.code.eq(k).astype(int)
        same=flag.groupby([q[j] for j in PA],sort=False).cumsum()-flag
        pos=c.code.eq(k).to_numpy()
        prev[pos]=same.to_numpy()[ix[pos]]
    c["exp_pa"]=prev
    c["exp_game"]=c.today_n
    c["prior_pa"]=c["repeat"]-prev
    assert (c.prior_pa>=0).all()
    c["repeated"]=c.exp_pa.clip(upper=2)
    c["experienced"]=c.prior_pa.clip(upper=3)
    c["game_seen"]=c.today_n.clip(upper=10)
    for j in (5,10):
        recent=q[[f"_f{j}_{k}" for k in CODES]].to_numpy()[ix,codes]
        c[f"_recent{j}"]=recent
        c[f"share{j}"]=recent/np.maximum(1,q.today.to_numpy()[ix].clip(max=j))
        c.loc[q.today.to_numpy()[ix]==0,f"share{j}"]=np.nan


def choice_ladder(t,q,c):
    """Stage-specific empirical Bayes choice models conditional on the ex-ante repertoire."""
    ix=c.parent.to_numpy()
    def norm(a):
        a=np.asarray(a,float)
        return a/np.bincount(ix,weights=a,minlength=len(q))[ix]
    def posterior(base,keys,prior_n):
        return norm(aligned(t,c,keys+["code"])+prior_n*base)
    def update(base,keys,shrink,share):
        return norm(base*(1-share)+share*posterior(base,keys,shrink))
    c["b1"]=norm(c.n+.5)
    side=update(c.b1,[P,H],30,.55)
    count=update(side,[P,C],30,.52)
    c["b2"]=posterior(count,[P,H,C],32)
    c["b3"]=update(c.b2,[P,"catcher_id",H],70,.20)
    c["b4"]=norm(60*c.b3+c.today_n)
    seq=update(c.b4,[P,H,"lag1"],50,.35)
    c["b5"]=update(seq,[P,"lag1","response",C],50,.45)
    seen=update(c.b5,[P,B,"prior_pa_seen"],40,.32)
    c["b6"]=norm(120*seen+c.prior_pa)
    changed=update(c.b6,[P,"prev","drift_bin","move_bin"],65,.22)
    c["b7"]=changed
    situ=update(c.b7,[P,STATE,H],65,.25)
    c["b8"]=update(situ,[P,C,"late","big","workload"],55,.28)
    assert c[STAGES].gt(0).all().all()
    sums=c.groupby("parent")[STAGES].sum()
    np.testing.assert_allclose(sums.to_numpy(),1,atol=1e-8)


def build(t,q,c,x4):
    """Nested designs separate value, sequences, repetitions, usage and predictability."""
    hook(t,q)
    exposures(q,c)
    choice_ladder(t,q,c)
    ix=c.parent.to_numpy()
    def known(k):
        return q[k].to_numpy(dtype=float)[ix]
    blocks,ends=[],[]
    def add(*arrays):
        for a in arrays:
            a=np.asarray(a,dtype=np.float32).reshape(len(c),-1)
            if not np.isfinite(a).all():
                raise ValueError("Missing feature")
            blocks.append(a)
    def boundary():
        ends.append(sum(b.shape[1] for b in blocks))
    # Neither the candidate nor its characteristics enter no_type.
    context=rates(t,c,[STATE,C],TARGET,85,rates(t,c,[C],TARGET,35))
    arm=rates(t,c,[P],TARGET,100)
    add(context,arm,rates(t,c,[B],TARGET,100),rates(t,c,["pitcher_throws",H,C],TARGET,120),
        known("re_before"),known("balls"),known("strikes"),known("outs_before"),
        known("inning"),known("today"),known("times_through_order"),known("starter"),
        known("score_diff_pitching_team"),known("hook_rate"),known("late"),known("big"))
    c["situation"]=context[:,0]
    c["pitcher"]=arm[:,0]
    boundary()
    # Frozen M4 design excludes sequence/exposure fields.
    add(x4)
    for k in CODES[:-1]:
        add(c.code.eq(k))
    value_cols=["rv6","whiff","strike","out","inplay"]
    prior=rates(t,c,["code"],value_cols,100)
    personal=rates(t,c,[P,"code"],value_cols,120,prior)
    add(personal,rates(t,c,[B,H,"code"],value_cols,100,prior))
    boundary()
    def effects(keys,alpha,base=personal):
        return rates(t,c,[*keys,"code"],value_cols,alpha,base)
    pair=effects([P,"lag1"],100)
    c["pair_n"]=aligned(t,c,[P,"lag1","code"]).astype(int)
    add(pair,effects(["lag1",C],140,prior),effects([P,"prev"],140),
        c.code.eq(c.lag1),known("last_swing"),known("last_miss"),known("last_ball"),
        np.nan_to_num(c.speed.to_numpy()-known("last_speed"),nan=0))
    boundary()
    seq=effects([P,"seq2"],75,pair)
    c["seq_n"]=aligned(t,c,[P,"seq3","code"]).astype(int)
    add(seq,effects([P,"seq3"],65,seq),effects(["seq3"],120,prior),c.code.eq(c.lag2),
        c.code.eq(c.lag3))
    boundary()
    add(c.exp_pa,effects([P,"repeated"],90),effects([C,"repeated"],100,prior),
        c.exp_pa*personal[:,0],c.exp_pa*known("last_miss"))
    boundary()
    add(c.exp_game,c.prior_pa,effects([P,"experienced"],90),effects([P,"game_seen"],100),
        effects([B,"experienced"],100),c.prior_pa*personal[:,0],
        known("whiff_past")/(known("seen")+5),known("is_swing_past")/(known("seen")+5))
    boundary()
    for j in (5,10):
        share=c[f"share{j}"].fillna(0)
        add(share,effects([P,f"_recent{j}"],85),share*personal[:,0])
    # Include other pitches' usage, not just the exposure of this candidate.
    for other in CODES[:-1]:
        freq=known("_f10_"+other)/np.maximum(1,known("today").clip(max=10))
        add(freq, *(freq*c.code.eq(own) for own in CODES[:-1] if own!=other))
    add(c.today_n/(known("today")+1),c.delta_speed.fillna(0),c.delta_spread.fillna(0),
        *(np.nan_to_num(known("drift_"+k),nan=0.) for k in ["speed","px","pz"]))
    boundary()
    add(c.b8,c.b8-c.b1,c.b8-c.b4,c.b8*c.exp_pa,c.b8*c.prior_pa,c.b8*c.share10.fillna(0),
        c.b8*known("last_swing"),c.b8*known("last_miss"),c.b8*personal[:,0],
        c.b8*personal[:,1],c.b8*known("strikes"))
    boundary()
    return np.column_stack(blocks),ends

def fit(x,y,games):
    mu=x.mean(0,dtype=float)
    sd=x.std(0,dtype=float)
    sd[sd<1e-8]=1.
    def design(mat):
        buf=np.empty((len(mat),mat.shape[1]+1))
        buf[:,0]=1
        np.subtract(mat,mu,out=buf[:,1:])
        buf[:,1:]/=sd
        np.clip(buf[:,1:],-8,8,out=buf[:,1:])
        return buf
    z=design(x)
    gram=z.T@z
    penalty=np.eye(len(gram))*(.02*len(x))
    penalty[0,0]=0
    gram+=penalty
    target=z.T@y
    inv=np.linalg.inv(gram)
    beta=inv@target
    ids,groups=pd.factorize(games)
    res=y[:,0]-z@beta[:,0]
    u=np.column_stack([np.bincount(ids,weights=z[:,j]*res) for j in range(z.shape[1])])
    cov=inv@u.T@u@inv*len(groups)/(len(groups)-1)
    return design,gram,target,beta,cov,mu,sd


def predict(train,y,games,x,ends,c,q):
    design,gram,target,beta,cov,mu,sd=fit(train,y,games)
    coefs=[]
    for key,w in zip(STEPS,ends):
        w+=1
        result=beta if key=="m6" else np.linalg.solve(gram[:w,:w],target[:w])
        coefs.append(result if key in ("no_type","m6") else result[:,:1])
    scores=[]
    for i in range(0,len(x),6000):
        z=design(x[i:i+6000])
        se=np.sqrt(np.maximum(0,((z@cov)*z).sum(1)))
        scores.append(np.column_stack([*(z[:,:len(b)]@b for b in coefs),se]))
    scores=np.vstack(scores)
    parent=c.parent.to_numpy()
    balls=q.balls.to_numpy()[parent]
    strikes=q.strikes.to_numpy()[parent]
    outs=q.outs_before.to_numpy()[parent]
    bases=q.state_before.to_numpy()[parent]%8
    masks={"bb":balls==3,"k":strikes==2,"dp":(outs<2)&(bases%2==1),
           "steal":bases>0,"wp":(bases>0)|(strikes==2),
           "favorable":(balls==strikes)&(strikes<2)}
    all_cols={}
    k=0
    for key,b in zip(STEPS,coefs):
        all_cols[key]=scores[:,k]
        if b.shape[1]>1:
            for j,event in enumerate(EVENTS,1):
                all_cols[key+"_"+event]=scores[:,k+j].clip(0,1)*masks.get(event,1)
        k+=b.shape[1]
    c=pd.concat([c,pd.DataFrame(all_cols,index=c.index)],axis=1)
    c["lo6"]=c.m6-1.96*scores[:,-1]
    c["hi6"]=c.m6+1.96*scores[:,-1]
    c["eligible6"]=~c.limited | c.limited.groupby(c.parent).transform("all")
    c["top6"]=c.m6.where(c.eligible6).groupby(c.parent).rank("first").eq(1)
    assert c.groupby("parent").top6.sum().eq(1).all()
    assert (c.groupby("parent").no_type.max()-c.groupby("parent").no_type.min()).abs().max()<1e-8
    return c,dict(coef=beta,covariance=cov,center=mu,scale=sd,ends=ends)
