"""v7 sequentially held-out training and export. Never replace v1-v6 results."""
import argparse
import gc
from pathlib import Path
import json
import time
import pandas as pd
import numpy as np
from threadpoolctl import threadpool_limits

from intuition_v6 import ROOT, PROC, OUT as V6, KEEP, UI, PUBLIC, archive, save, source, verify_ledger
from v6_model import RID, G, P, value, expectation, features
from v6_regular_replay import regular_source, MONTHS, EVAL
from v7_model import TARGET, EVENTS, STAGES, STEPS, describe, build, predict
from v7_policy import strategies

OUT=PROC/"v7"
DOCS=ROOT/"docs"
KS=["KS"]
TREE="s1 s2 s3 s4 s5 support m8 top8 stop8 end8 ball8 strike8 foul8 other8 base8 swing8 miss8 pair_n8 follow8 follow_n8 follow_prob8 next8 lo8 hi8".split()
MORE=[*STAGES,*STEPS,"lo6","hi6","eligible6","top6","exp_pa","exp_game","prior_pa","share5","share10","pair_n","seq_n","situation","pitcher",*TREE]
MORE += [k+"_"+e for e in EVENTS for k in ("no_type","m6")]
EXTRA="pitcher_id batter_id pitcher_throws batter_bats today pa_end prev_result lag1 lag2 lag3 high_hook favorable inplay foul called contact".split()


def run(folder,ks=False):
    if ks:
        assert (folder/"regular_validated.json").is_file(), "Run regular validation before the KS replay"
        d,extra=source()
        saved=np.load(folder/"stack.npz",allow_pickle=False)
        xs=[saved["x"]]
        ys=[saved["y"]]
        gs=[saved["g"]]
        folds=KS
    else:
        d,extra=regular_source()
        xs,ys,gs=[],[],[]
        folds=MONTHS
    d=describe(d)
    print("Pitches",len(d),"valid",d.valid.sum(),flush=True)
    for fold in folds:
        started=time.perf_counter()
        train=d.loc[d.dataset.eq("REG2026") & d.valid & d.fold.lt(fold)].copy()
        q=d.loc[d.fold.eq(fold)].reset_index(drop=True)
        assert train.game_date.max()<q.game_date.min() and not set(train[G]).intersection(q[G])
        re=expectation(train)
        value(train,re)
        value(q,re)
        balance=verify_ledger(q,value(extra.loc[extra.fold.eq(fold)].copy(),re))
        t=train.loc[train.code.notna()]
        c,x0,ends0=features(t,q,extra[extra.valid & extra.fold.lt(fold)])
        x,ends=build(t,q,c,x0[:,:ends0[1]])
        del x0
        info=dict(fold=fold,train_end=train.game_date.max(),eval_start=q.game_date.min(),
                  train_games=train[G].nunique(),train_n=len(train),eval_n=len(q),
                  eval_games=q[G].nunique(),candidates=len(c),invalid=int((~q.valid).sum()),
                  re_residual=balance,dimensions=ends)
        if fold in EVAL+KS:
            original=pd.read_parquet(V6/f"{fold}_candidates.parquet",columns=KEEP)
            assert np.array_equal(c[RID],original[RID]) and np.array_equal(c.code,original.code)
            c=pd.concat([c,original[[k for k in KEEP if k not in c]]],axis=1).copy()
            q["pitch_rv"]=pd.read_parquet(V6/f"{fold}_pitches.parquet",columns=["pitch_rv"]).pitch_rv
            del original
            info["stack_n"]=sum(map(len,xs))
            c,fit=predict(np.vstack(xs),np.vstack(ys),np.concatenate(gs),x,ends,c,q)
            c,info["transitions"]=strategies(t,q,c)
            np.savez_compressed(folder/f"{fold}_fit.npz",**fit)
            out=c[KEEP+MORE].copy()
            if fold!="KS":
                cols=out.select_dtypes(include="float64").columns
                out[cols]=out[cols].astype("float32")
            assert out.columns.is_unique and len(q)==q[RID].nunique()
            out.to_parquet(folder/f"{fold}_candidates.parquet",index=False,compression="zstd")
            q.to_parquet(folder/f"{fold}_pitches.parquet",index=False,compression="zstd")
            del out
        if not ks:
            ix=c.actual.to_numpy() & q.valid.to_numpy()[c.parent]
            obs=q.iloc[c.parent.to_numpy()[ix]]
            xs.append(x[ix])
            ys.append(obs[TARGET].to_numpy(float))
            gs.append(obs[G].to_numpy(dtype="U24"))
        print(fold,len(q),len(c),ends,round(time.perf_counter()-started,1),flush=True)
        save(folder/f"{fold}_info.json",info)
        del train,t,c,x,q
        gc.collect()
    if not ks:
        np.savez_compressed(folder/"stack.npz",x=np.vstack(xs),y=np.vstack(ys),g=np.concatenate(gs))
        print("Regular stack saved",flush=True)


def load(folder,folds):
    def frame(s):
        return pd.concat([pd.read_parquet(folder/f"{f}_{s}.parquet") for f in folds],ignore_index=True)
    d,c=frame("pitches"),frame("candidates")
    assert d[RID].is_unique and not c.duplicated([RID,"code"]).any()
    return d,c


def validate(folder):
    from v7_validation import validate_regular
    d,c=load(folder,EVAL)
    assert d.dataset.eq("REG2026").all() and len(d)==139735
    result=validate_regular(d,c)
    save(folder/"regular_validated.json",result)


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("step",choices=["regular","validate","ks","report"])
    ap.add_argument("--run",default="strategy_01")
    args=ap.parse_args()
    work=OUT/args.run
    with threadpool_limits(2):
        if args.step=="regular":
            work.mkdir(exist_ok=False,parents=True)
            run(work)
        elif args.step=="validate":
            validate(work)
        elif args.step=="ks":
            run(work,True)
        else:
            from v7_report import report
            report(work)
