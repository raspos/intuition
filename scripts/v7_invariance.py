"""Pre-pitch invariance replay for the first held-out month. No data are written."""
import argparse
import gc
import json

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from intuition_v6 import PROC, OUT as V6, COLS
from v6_model import RID, PT, G, expectation, value, prepare, features
from v7_model import STAGES, describe, build
from v7_policy import strategies

MONTH = "2026-06"
PROBE = 81
COLUMNS = [*STAGES, "exp_pa", "exp_game", "prior_pa", "share5", "share10", "today_n",
           "m6", "lo6", "hi6", "top6", "eligible6", "s1", "s2", "s3", "s5", "support",
           "m8", "lo8", "hi8", "top8", "next8", "stop8", "ball8", "strike8", "foul8",
           "other8", "base8", "end8", "swing8", "miss8", "follow_prob8", "pair_n8", "follow_n8"]


def _mutate(src, event, mask):
    """Perturb inputs in memory only. These impossible records never train a model."""
    a = src.copy()
    r = event.copy()
    select = r[RID].isin(a.loc[mask,RID])
    assert mask.sum()==select.sum()>0
    a.loc[mask,PT] = np.where(a.loc[mask,PT].eq("FF"),"SL","FF")
    for col in ["speed_kmh","pfx_x_cm","pfx_z_cm","plate_x_ft","plate_z_ft","flight_time_sec"]:
        a.loc[mask,col] = np.nan
    for col in ["is_ball","is_whiff","is_swing","in_strike_zone"]:
        a.loc[mask,col] = ~a.loc[mask,col].astype(bool)
    a.loc[mask,"pitch_result_raw"] = np.where(a.loc[mask,"pitch_result_raw"].eq("B"),"S","B")
    a.loc[mask,"pitch_result_text"] = "control"
    a.loc[mask,"pa_outcome_category"] = np.where(a.loc[mask,"pa_outcome_category"].eq("HR"),"OUT","HR")
    a.loc[mask,"pa_result_text"] = "control"
    # Never change any pre-pitch identity, state, or chronological key.
    r.loc[select,"runs"] += 1
    r.loc[select,"runs_remaining"] += 1
    r.loc[select,"base_after"] = "111"
    r.loc[select,"outs_after"] = 2
    r.loc[select,"count_after"] = "3-2"
    for col in ["pa_end","inning_end"]:
        r.loc[select,col] = ~r.loc[select,col]
    return a,r


def _replay(t,obs,re,raw,events,non,fit,archive):
    hold,_ = prepare(raw,events,non)
    q = describe(value(hold,re)).reset_index(drop=True)
    assert q.fold.eq(MONTH).all() and t.game_date.max()<q.game_date.min()
    c,x4,ends = features(t,q,obs)
    x,bounds = build(t,q,c,x4[:,:ends[1]])
    del x4
    np.testing.assert_array_equal(bounds,fit["ends"])
    # Test current predictions, plus pre-pitch state on the following throw
    # as a positive control when the probe is now in the available history.
    seq = q.game_pitch_seq.to_numpy()[c.parent]
    later = c.loc[seq==PROBE+1,[RID,"code","today_n"]].set_index([RID,"code"]).today_n
    take = seq==PROBE
    c = c.loc[take].reset_index(drop=True)
    x = x[take]
    assert c[RID].nunique()==q[G].nunique()
    idx = pd.MultiIndex.from_frame(c[[RID,"code"]])
    assert idx.equals(archive.index)
    z = np.column_stack((np.ones(len(x)),np.clip((x-fit["center"])/fit["scale"],-8,8)))
    c["m6"] = z@fit["coef"][:,0]
    se = np.sqrt(np.maximum(0,((z@fit["covariance"])*z).sum(axis=1)))
    c["lo6"],c["hi6"] = c.m6-1.96*se,c.m6+1.96*se
    # Rebuild the eligibility rule from strictly prior support. The isolated
    # model is not part of this test. Its frozen value feeds only S4, excluded.
    c["isolated"] = archive.isolated.to_numpy()
    ok = ((c.n>=15)&((c.prob>=.03)|(c.cell_n>=3)|(c.today_n>=2))) | ((c.n>=5)&(c.cell_n>=3)) | (c.today_n>=3)
    c["eligible6"] = ok | ~ok.groupby(c.parent).transform("any")
    c["top6"] = c.m6.where(c.eligible6).groupby(c.parent).rank("first").eq(1)
    c,_ = strategies(t,q,c)
    return c.set_index([RID,"code"]),x,later


def _check(current,reference,identical=False):
    assert current.index.equals(reference.index)
    assert current.follow8.fillna("-").equals(reference.follow8.fillna("-"))
    a,b = [v[COLUMNS].to_numpy(dtype=float) for v in [current,reference]]
    np.testing.assert_allclose(a,b,rtol=0 if identical else 1e-6,atol=1e-7,equal_nan=True)
    return float(np.nanmax(abs(a-b)))


def run(folder):
    # Load only the regular season through the month under test. No KS reads.
    src = pd.read_parquet(PROC/"enriched_pitches.parquet",columns=COLS,
                          filters=[("dataset","==","REG2026"),("game_date","<","2026-07-01")])
    def ledger(name):
        return pd.read_parquet(V6/(name+".parquet"),filters=[(G,"in",src[G].unique().tolist())])
    games,other = ledger("events"),ledger("nonpitch")
    hold = src.game_date.str.startswith(MONTH)
    ids = src.loc[hold,G].unique()
    seen = games[G].isin(ids)
    outside = other[G].isin(ids)
    prior,prior_extra = prepare(src.loc[~hold],games.loc[~seen],other.loc[~outside])
    hist = describe(prior).loc[prior.valid].copy()
    re = expectation(hist)
    t = value(hist,re).loc[hist.code.notna()]
    obs = prior_extra.loc[prior_extra.valid]
    raw,events,non = src.loc[hold].copy(),games.loc[seen].copy(),other.loc[outside].copy()
    del src,games,other,hist,prior
    gc.collect()
    target = raw.game_pitch_seq.eq(PROBE)
    assert target.sum()==len(ids)==123
    info = json.loads((folder/(MONTH+"_info.json")).read_text(encoding="utf8"))
    assert info["train_end"]==t.game_date.max()<raw.game_date.min()==info["eval_start"]
    stored = pd.read_parquet(folder/(MONTH+"_candidates.parquet"),
                             columns=[RID,"code","follow8","isolated",*COLUMNS])
    archive = stored.loc[stored[RID].isin(raw.loc[target,RID])].set_index([RID,"code"])
    with np.load(folder/(MONTH+"_fit.npz"),allow_pickle=False) as fit:
        original,x,later = _replay(t,obs,re,raw,events,non,fit,archive)
        out = dict(fold=MONTH,probe=PROBE,games=len(ids),candidates=len(x),features=x.shape[1],
                   stored_max_abs=_check(original,archive),columns=COLUMNS+["follow8"])
        for label,mask in [("current",target),("future",raw.game_pitch_seq.gt(PROBE))]:
            modified,e = _mutate(raw,events,mask)
            candidate,matrix,next_throws = _replay(t,obs,re,modified,e,non,fit,archive)
            np.testing.assert_allclose(x,matrix,atol=1e-6,rtol=0)
            out[label] = dict(changed_inputs=int(mask.sum()),max_feature_change=float(abs(x-matrix).max()),
                              max_prediction_change=_check(candidate,original,True))
            if label=="current":
                after = pd.concat([later,next_throws],axis=1).fillna(-1)
                changed = after.iloc[:,0].ne(after.iloc[:,1])
                positive = after.index.get_level_values(0)[changed].nunique()
                assert positive>0, "Positive control had no effect after observation"
                out["positive_changed_next_states"] = positive
                assert int(original.actual.sum()+candidate.actual.sum())>0
            gc.collect()
    out["pass"] = True
    return out


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--run",default="strategy_01")
    with threadpool_limits(2):
        print(json.dumps(run(PROC/"v7"/parser.parse_args().run),allow_nan=False,ensure_ascii=False))
