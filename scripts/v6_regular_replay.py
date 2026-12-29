"""Re-fit the frozen v6 stack on regular-season data alone. No production files are updated."""
from pathlib import Path
from datetime import datetime
import gc
import hashlib
import json
import sys
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from intuition_v6 import PROC, OUT, COLS, archive, verify_ledger
from v6_model import RID, G, Y, prepare, expectation, value, features, fit_predict, rank

MONTHS = [f"2026-{m:02d}" for m in range(4,11)]
EVAL = MONTHS[2:]


def regular_source():
    src = pd.read_parquet(PROC/"enriched_pitches.parquet", columns=COLS,
                          filters=[("dataset","==","REG2026")])
    assert len(src)==221538 and src[RID].is_unique and src[G].nunique()==720
    def read(name):
        return pd.read_parquet(OUT/f"{name}.parquet",filters=[(G,"in",src[G].unique().tolist())])
    games = read("events")
    extra = read("nonpitch")
    assert set(games[RID])==set(src[RID]) and set(extra[G])<=set(src[G])
    return prepare(src,games,extra)


def fingerprint(file):
    with open(file,"rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def replay(dest):
    dest.mkdir(parents=True,exist_ok=False)
    d,other = regular_source()
    assert d.dataset.eq("REG2026").all() and d.valid.sum()==221443
    xs,ys,gs,audit = [],[],[],[]
    print("Regular only:",len(d),d[G].nunique(),dest,flush=True)
    for fold in MONTHS:
        train = d.loc[d.fold.lt(fold) & d.valid].copy()
        q = d.loc[d.fold.eq(fold)].reset_index(drop=True)
        assert train.game_date.max()<q.game_date.min() and not set(train[G]) & set(q[G])
        re = expectation(train)
        value(train,re)
        value(q,re)
        extra = value(other.loc[other.fold.eq(fold)].copy(),re)
        obs = other.loc[other.fold.lt(fold) & other.valid]
        info = dict(fold=fold,train_end=train.game_date.max(),first=q.game_date.min(),
                    train_games=train[G].nunique(),train_n=len(train),games=q[G].nunique(),
                    pitches=len(q),invalid=int((~q.valid).sum()),balance=verify_ledger(q,extra))
        c,x,ends = features(train.loc[train.code.notna()],q,obs)
        del train
        info["candidates"]=len(c)
        if fold in EVAL:
            assert archive(q,c,fold)==0
            y = np.vstack(ys)
            sd = float(y[:,0].std())
            fit_predict(np.vstack(xs),y,np.concatenate(gs),x,ends,c,q)
            rank(c)
            c["E"] = (c.hi-c.lo)/7.84
            c["N"] = sd/(2*np.sqrt(c.n+20))
            c["P"] = -.005*np.log(c.prob)
            np.testing.assert_allclose(c.score,c.m5+c.E+c.N+c.P,atol=2e-12,rtol=0)
            keys = [RID,"code","actual","use","n","cell_n","today_n","prob","m1","m5","score",
                    "raw5","top5","limited","alt","lo","hi","top1"]
            original = OUT/f"{fold}_candidates.parquet"
            old = pd.read_parquet(original,columns=keys)
            assert len(c)==len(old)
            for key in keys:
                if old[key].dtype.kind=="f":
                    np.testing.assert_allclose(c[key],old[key],rtol=2e-6,atol=1e-8,equal_nan=True)
                else:
                    assert np.array_equal(c[key],old[key]), (fold,key)
            previous = pd.read_parquet(OUT/f"{fold}_pitches.parquet",columns=[RID,"rv6"])
            assert np.array_equal(previous[RID],q[RID])
            np.testing.assert_allclose(q.rv6,previous.rv6,atol=1e-12)
            cand = dest/f"{fold}_candidates.parquet"
            pit = dest/f"{fold}_pitches.parquet"
            c[keys+["E","N","P","parent"]].to_parquet(cand,index=False,compression="zstd")
            q[[RID,G,"pa_id","pitcher_id","pitch_type_code","rv6","valid","fold"]].to_parquet(pit,index=False)
            info.update(stack_n=len(y),rv_sd=sd,top_changes=int(c.top5.ne(old.top5).sum()),
                        max_score_diff=float((c.score-old.score).abs().max()),
                        candidate_hash=fingerprint(cand),pitch_hash=fingerprint(pit))
            del old
        ix = c.actual.to_numpy() & q.valid.to_numpy()[c.parent]
        observed = q.iloc[c.parent.to_numpy()[ix]]
        if fold!=MONTHS[-1]:
            xs.append(x[ix])
            ys.append(observed[Y].to_numpy(float))
            gs.append(observed[G].to_numpy())
        audit.append(info)
        print(fold,info["pitches"],len(c),info.get("top_changes","warmup"),flush=True)
        del c,x,q,observed
        gc.collect()
    assert sum(i["pitches"] for i in audit[2:])==139735
    (dest/"verified.json").write_text(json.dumps(audit,indent=2,allow_nan=False),encoding="utf8")
    return dest


if __name__=="__main__":
    target = PROC/"v6_policy"/datetime.now().strftime("reg_%Y%m%d_%H%M%S")
    with threadpool_limits(2):
        print("VERIFIED",replay(target))
