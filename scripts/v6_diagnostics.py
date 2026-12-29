"""Negative control and descriptive sensitivity checks. The selected rule is never refit."""
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from intuition_v6 import ROOT, PROC, OUT, FOLDS, COLS
from v6_model import RID, PT, G, RISK, prepare, expectation, value, features


def negative_control():
    # Perturb one pitch in each evaluation game, retaining the unaltered past.
    data = pd.read_parquet(PROC/"enriched_pitches.parquet",columns=COLS)
    ev = pd.read_parquet(OUT/"events.parquet")
    ext = pd.read_parquet(OUT/"nonpitch.parquet")
    base,ex = prepare(data,ev,ext)
    keep = base.fold.isin(FOLDS)
    target = base.loc[keep].groupby(G,sort=False).nth(80)[RID]
    selected = data[RID].isin(target)
    data.loc[selected,PT] = np.where(data.loc[selected,PT].eq("FF"),"SL","FF")
    for name in ["plate_x_ft","plate_z_ft","speed_kmh","pfx_x_cm","pfx_z_cm","flight_time_sec"]:
        data.loc[selected,name] = np.nan
    for name in ["is_swing","is_whiff","is_ball"]:
        data.loc[selected,name] = ~data.loc[selected,name].astype(bool)
    data.loc[selected,"pitch_result_raw"] = "B"
    data.loc[selected,"pa_outcome_category"] = "HR"
    ev.loc[ev[RID].isin(target),"runs"] += 1
    mutant,_ = prepare(data,ev,ext)
    checked = []
    for fold in FOLDS:
        train = base.loc[base.fold.lt(fold)&base.valid].copy()
        table = expectation(train)
        value(train,table)
        prev = ex.loc[ex.fold.lt(fold)&ex.valid]
        def replay(doc):
            test = doc.loc[doc.fold.eq(fold)&(doc.game_pitch_seq<=81)].reset_index(drop=True)
            value(test,table)
            cand,matrix,_ = features(train.loc[train.code.notna()],test,prev)
            take = cand[RID].isin(target)
            return cand.loc[take,[RID,"code","prob","n","cell_n"]], matrix[take]
        a,x = replay(base)
        b,y = replay(mutant)
        pd.testing.assert_frame_equal(a,b)
        np.testing.assert_allclose(x,y,rtol=0,atol=1e-6)
        checked.append(dict(fold=fold,games=base.loc[base.fold.eq(fold),G].nunique(),
                            pitches=a[RID].nunique(),candidates=len(a),features=x.shape[1],
                            max_change=np.max(np.abs(x-y))))
        print(checked[-1],flush=True)
    return checked


def diagnostics():
    hazards,policy = [],[]
    for group,folds in [("league",FOLDS[:-1]),("ks",["KS"])]:
        def load(kind):
            return pd.concat([pd.read_parquet(OUT/f"{f}_{kind}.parquet") for f in folds],ignore_index=True)
        d = load("pitches").set_index(RID)
        c = load("candidates")
        a = c.loc[c.actual].set_index(RID)
        ix = d.index[d.valid].intersection(a.index)
        for key in RISK:
            y = d.loc[ix,key].to_numpy()
            p = a.loc[ix,key].to_numpy(dtype=float)
            assert np.isfinite(p).all() and ((0<=p)&(p<=1)).all()
            bins = np.minimum(9,(p*10).astype(int))
            ece = abs(np.bincount(bins,weights=p-y)).sum()/len(y)
            hazards.append(dict(group=group,event=key,n=len(y),events=y.sum(),observed=y.mean(),
                                predicted=p.mean(),brier=np.mean((p-y)**2),ece=ece,
                                auc=roc_auc_score(y,p) if len(np.unique(y))==2 else None))
        # A common denominator avoids mistaking new-pitch coverage for a change of policy.
        common = ix[a.loc[ix,"m1"].notna() & a.loc[ix,"use"].notna()]
        c = c.loc[c[RID].isin(common)].copy()
        avail = ~c.limited | c.groupby(RID).limited.transform("all")
        for label,score in [("m1",c.m1),("raw5",c.m5),("eligible5",c.m5.where(avail)),
                            ("final5",c.score.where(avail))]:
            winner = score.groupby(c[RID]).rank("first").eq(1)
            sub = c.loc[winner].set_index(RID).reindex(common)
            assert sub.code.notna().all()
            for rare in [.02,.05,.10]:
                policy.append(dict(group=group,rule=label,n=len(common),threshold=rare,
                                   hit_pct=100*sub.actual.mean(),rec_pct=100*sub.use.lt(rare).mean(),
                                   actual_pct=100*a.loc[common,"use"].lt(rare).mean(),
                                   low_support_pct=100*sub.prob.lt(.05).mean()))
        del c,d,a
    return hazards,policy


if __name__=="__main__":
    controls = negative_control()
    hazard,support = diagnostics()
    for name,rows in [("LEAKAGE",controls),("HAZARDS",hazard),("SENSITIVITY",support)]:
        pd.DataFrame(rows).round(10).to_csv(ROOT/"docs"/f"V6_{name}.csv",encoding="utf-8-sig",index=False)
