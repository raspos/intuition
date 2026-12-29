"""Regular-season diagnosis of Ko Young-pyo's CH–SI M5 contrast.

Run python scripts/concentration_features.py after the frozen v6 monthly replay.
Only the two diagnostic CSVs are written. No model is fitted to KS observations.
"""
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from scipy.stats import t as student
from threadpoolctl import threadpool_limits

from v6_model import G, P, RID, Y, PHY, RISK, value, features
from v6_regular_replay import regular_source, EVAL

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT/"data/processed/v6"
PITCHER = "64001"

# Zero-based half-open intervals in the original v6_model.features() order.
# All blocks use the FULL M5 coefficients, never a comparison of separately fitted levels.
CELLS = [
    ("count",0,5), ("state_count",5,10), ("pitch_type",10,15),
    ("count_type",15,20), ("state_count_type",20,25), ("pitcher_type",25,30),
    ("batter_type",30,35), ("handedness_type",35,40), ("pitcher_side_count_type",40,45),
    ("state_inputs",45,54), ("physical",54,65), ("event_risk",65,81),
    ("runner_history",81,90), ("risk_interactions",90,106), ("game_inputs",106,113),
    ("selection_prob",113,114), ("repeat_exposure",114,119), ("speed_gap",119,122),
    ("previous_response",122,127), ("today_per_type",127,132),
    ("lag1_type_count",132,137), ("lag2_lag1_type",137,142), ("pitcher_previous_type",142,147),
]
CONTROLS = ["count_before","batter_bats","base_before","outs_before","fold"]


def replay(fold,d,other):
    q = d.loc[d[P].astype(str).eq(PITCHER) & d.fold.eq(fold)].reset_index(drop=True)
    train = d.loc[d.valid & d.fold.lt(fold)].copy()
    assert q.pitcher_name.eq("고영표").all() and train.game_date.max()<q.game_date.min()
    assert not set(train[G]).intersection(q[G])
    with np.load(ARCHIVE/f"{fold}_fit.npz",allow_pickle=False) as fit:
        tables = fit["re24"],fit["re"]
        value(train,tables)
        value(q,tables)
        c,x,ends = features(train[train.code.notna()],q,other[other.valid & other.fold.lt(fold)])
        assert ends==[54,113,147] and fit["coef"].shape==(148,len(Y))
        assert Y==["rv6","whiff","strike","bb","run_event"] and len(PHY)==10 and len(RISK)==16
        beta = fit["coef"][:,0]
        z = np.clip((x-fit["center"])/fit["scale"],-8,8)
        contribution = z*beta[1:]
        predicted = beta[0]+contribution.sum(axis=1)
    # Join by pitch and action. The archived column is float32, the replay is float64.
    wanted = q[RID].tolist()
    old = pd.read_parquet(ARCHIVE/f"{fold}_candidates.parquet",filters=[(RID,"in",wanted)],
                          columns=[RID,"code","m5","actual"])
    idx = pd.MultiIndex.from_frame(c[[RID,"code"]])
    old = old.set_index([RID,"code"],verify_integrity=True)
    assert idx.is_unique and len(old)==len(c)
    old = old.loc[idx]
    np.testing.assert_array_equal(old.actual,c.actual)
    np.testing.assert_allclose(predicted,old.m5.to_numpy(float),rtol=0,atol=5e-8)
    q = q.set_index(RID,verify_integrity=True)
    actual = old.loc[old.actual].reset_index().set_index(RID,verify_integrity=True)
    q["m5"] = actual.m5.astype(float)
    sample = q.index[q.valid & q.m5.notna()]
    both = [idx.get_indexer(pd.MultiIndex.from_arrays([sample,[k]*len(sample)])) for k in ("CH","SI")]
    assert min(i.min() for i in both)>=0
    ch,si = both
    diff = contribution[ch]-contribution[si]
    saved = old.m5.to_numpy(float)
    contrast = saved[ch]-saved[si]
    np.testing.assert_allclose(diff.sum(axis=1),contrast,atol=1e-7,rtol=0)
    q = q.loc[sample,[G,"code","rv6","m5",*CONTROLS]].copy()
    q["residual"] = q.rv6-q.m5
    q["stored_contrast"] = contrast
    q["replay_contrast"] = diff.sum(axis=1)
    q["max_abs_error"] = np.max(abs(saved-predicted))
    return q,diff


def breakdown(fold,obs,delta):
    assert [j for _,a,b in CELLS for j in range(a,b)]==list(range(delta.shape[1]))
    mu = delta.mean(axis=0)
    out = []
    for key,a,b in CELLS:
        # Components apply only to historical five-outcome blocks, not to
        # morphology or risk features. These columns are subsets of contribution.
        history = (a<45 or a>=132)
        row = dict(fold=fold,pitcher_id=PITCHER,contrast="CH-SI",n=len(obs),games=obs[G].nunique(),
                   feature_group=key,first_index=a,last_index=b-1,contribution=mu[a:b].sum(),
                   rv_component=mu[a] if history else None,whiff_component=mu[a+1] if history else None,
                   strike_component=mu[a+2] if history else None,bb_component=mu[a+3] if history else None,
                   runner_component=mu[a+4] if history else None,
                   replay_m5_diff=obs.replay_contrast.mean(),stored_m5_diff=obs.stored_contrast.mean(),
                   max_abs_prediction_error=obs.max_abs_error.max())
        out.append(row)
    np.testing.assert_allclose(sum(r["contribution"] for r in out),obs.replay_contrast.mean(),atol=1e-12,rtol=0)
    return out


def residuals(records):
    """OLS point contrasts on observed actions only. Game-clustered CR1 t intervals."""
    x = records.loc[records.code.isin(["CH","SI"])].copy()
    ch = x.code.eq("CH")
    controls = pd.get_dummies(x[CONTROLS].astype(str),drop_first=True,dtype=float)
    X = np.column_stack([np.ones(len(x)),ch.to_numpy(float),controls])
    n,k = X.shape
    assert np.linalg.matrix_rank(X)==k and np.isfinite(X).all()
    ids,games = pd.factorize(x[G])
    m = len(games)
    inv = np.linalg.inv(X.T@X)
    stats = []
    for label in ("rv6","m5","residual"):
        y = x[label].to_numpy(float)
        beta = inv@X.T@y
        influence = (X@inv[:,1])*(y-X@beta)
        groups = np.bincount(ids,weights=influence)
        se = np.sqrt(m/(m-1)*(n-1)/(n-k)*(groups@groups))
        width = student.ppf(.975,m-1)*se
        ch_mean,si_mean = x.loc[ch,label].mean(),x.loc[~ch,label].mean()
        stats.append(dict(period="2026-06..10",pitcher_id=PITCHER,contrast="CH-SI",outcome=label,
                         n=n,ch_n=ch.sum(),si_n=(~ch).sum(),games=m,ch_mean=ch_mean,si_mean=si_mean,
                         raw_diff=ch_mean-si_mean,adjusted_diff=beta[1],cluster_se=se,
                         ci95_low=beta[1]-width,ci95_high=beta[1]+width,df=m-1,
                         design_rank=k,controls="|".join(CONTROLS),cluster=G,covariance="CR1"))
    np.testing.assert_allclose(stats[0]["adjusted_diff"]-stats[1]["adjusted_diff"],
                               stats[2]["adjusted_diff"],atol=1e-12,rtol=0)
    return stats


def main():
    d,other = regular_source()
    assert len(d)==221538 and d.dataset.eq("REG2026").all()
    records,matrix,rows = [],[],[]
    for f in EVAL:
        obs,a = replay(f,d,other)
        rows.extend(breakdown(f,obs,a))
        records.append(obs)
        matrix.append(a)
        print(f,len(obs),obs.replay_contrast.mean(),obs.max_abs_error.max(),flush=True)
    obs = pd.concat(records,verify_integrity=True)
    rows.extend(breakdown("ALL",obs,np.vstack(matrix)))
    stats = residuals(obs)
    assert len(obs)==1743 and obs[G].nunique()==19 and stats[0]["n"]==1422
    where = ROOT/"docs/concentration"
    where.mkdir(parents=True,exist_ok=True)
    for name,content in [("FEATURES",rows),("RESIDUALS",stats)]:
        pd.DataFrame(content).to_csv(where/f"{name}.csv",index=False,encoding="utf-8-sig",float_format="%.15g")
    print("ALL",len(obs),obs.replay_contrast.mean(),obs.max_abs_error.max())
    print(pd.DataFrame(stats)[["outcome","adjusted_diff","ci95_low","ci95_high"]].to_string(index=False))


if __name__=="__main__":
    with threadpool_limits(2):
        main()
