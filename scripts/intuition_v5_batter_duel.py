"""
INTUITION LAB v5.0 — 타자 관점 및 정보 대결 모델 파이프라인 (scripts/intuition_v5_batter_duel.py)

Builds on the 720-game full 2026 KBO regular season (221,538 pitches) and evaluates on
2026 Korean Series (5 games, 1,592 pitches) without modifying E-WAR or raw data.

Outputs:
  1. B_INFO: Batter Scouting Information Selection Probability Model (with H2H + PA sequence + today t-1)
     - Chronological Val (2026-09-01 ~ 2026-10-12, n=44,070 known pitch types) calibration & P1-P4 comparison
     - KS 1,592 pitch & 8,836 candidate repertoire probabilities (summing to 100%)
  2. BAT_INTRINSIC & BAT_MATCHUP: Independent Batter Expected Performance Models
     - Strictly NOT a sign-flip of pitcher RV
     - Intrinsic batter pitch-type profile (swing, whiff, in-zone, chase, exp BA/SLG, intrinsic RV, speed/mov slopes)
     - Matchup-adjusted batter expected performance (combining batter intrinsic + opposing pitcher stuff/speed/mov + H2H)
  3. Batter Prediction Rank Outcomes & Pitch-Type Difficulty Deconfounding (Progressive FE OLS with PA & Game cluster SE)
  4. Information Duel 2x2 Matrix (DATA/INTUITION x High/Low Predictability), Continuous Interaction, and H1-H4 Tests
  5. Updated enriched_pitches.parquet, model_candidates_ks.parquet, model_metrics.json, v5_duel_bundle.json,
     and docs (INFORMATION_DUEL_REPORT.md, BATTER_DUEL_RESULTS.csv, BATTER_UNEXPECTED_RESILIENCE.csv)
"""

from __future__ import annotations

import gc
import json
import math
import warnings
from datetime import datetime
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy import optimize, stats
from sklearn.linear_model import Ridge
from sklearn.metrics import brier_score_loss, log_loss, mean_absolute_error, mean_squared_error, roc_auc_score
from sklearn.model_selection import GroupKFold
import statsmodels.api as sm

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "processed"
DOCS = ROOT / "docs"
VAL_DIR = ROOT / "data" / "validation"

PT_CODES = ["FF", "SL", "CH", "CU", "SI", "FC", "FS", "ST", "KN"]
PT_CODE_TO_IDX = {c: i for i, c in enumerate(PT_CODES)}
PT_KR = {
    "FF": "직구", "SL": "슬라이더", "CH": "체인지업", "CU": "커브",
    "SI": "투심", "FC": "커터", "FS": "포크", "ST": "스위퍼", "KN": "너클볼",
}
FASTBALL_CODES = {"FF", "SI", "FC"}
AB_EXCLUDE = {"BB", "HBP", "IBB", "SH", "SF", "OTHER", None, ""}
TB_MAP = {"1B": 1, "2B": 2, "3B": 3, "HR": 4}
HIT_SET = {"1B", "2B", "3B", "HR"}


def r4(x: Any) -> float | None:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    return round(float(x), 4)


def r5(x: Any) -> float | None:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    return round(float(x), 5)


def r2(x: Any) -> float | None:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    return round(float(x), 2)


def r1(x: Any) -> float | None:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    return round(float(x), 1)


def rate_obj(num: int, den: int) -> dict:
    return {
        "pct": round(100.0 * num / den, 1) if den > 0 else None,
        "num": int(num),
        "den": int(den),
    }


def pa_block_bootstrap_ci(df_sub: pd.DataFrame, col: str = "pitch_rv", n_boot: int = 400, seed: int = 42) -> tuple[float | None, float | None, float | None]:
    if len(df_sub) < 5 or col not in df_sub.columns:
        return None, None, None
    s = df_sub[[col, "pa_id"]].dropna(subset=[col])
    if len(s) < 5:
        return None, None, None
    grp = s.groupby("pa_id")[col].agg(["sum", "count"])
    sums = grp["sum"].to_numpy(dtype=np.float64)
    cnts = grp["count"].to_numpy(dtype=np.float64)
    n_pa = len(sums)
    if n_pa < 3:
        m = float(s[col].mean())
        return round(m, 5), round(m, 5), 0.0
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n_pa, size=(n_boot, n_pa))
    means = sums[idx].sum(axis=1) / np.maximum(cnts[idx].sum(axis=1), 1.0)
    lo, hi = np.percentile(means, [2.5, 97.5])
    se = float(np.std(means, ddof=1))
    return round(float(lo), 5), round(float(hi), 5), round(se, 5)


def summarize_pitch_group(df_sub: pd.DataFrame, label: str, key: str = "") -> dict:
    n = int(len(df_sub))
    if n == 0:
        return {"key": key or label, "label": label, "n": 0}
    sw = int(df_sub["is_swing"].fillna(False).astype(bool).sum())
    wh = int(df_sub["is_whiff"].fillna(False).astype(bool).sum())
    strk = int(df_sub["is_strike_gained"].fillna(False).astype(bool).sum())
    in_z = int(df_sub["in_strike_zone"].fillna(False).astype(bool).sum())
    # Terminal AB stats on PA-ending pitches in this group
    term = df_sub[df_sub["is_pa_last_pitch"].fillna(False).astype(bool)]
    ab_df = term[~term["pa_outcome_category"].isin(AB_EXCLUDE) & term["pa_outcome_category"].notna()]
    ab = int(len(ab_df))
    hits = int(ab_df["pa_outcome_category"].isin(HIT_SET).sum())
    tb = int(ab_df["pa_outcome_category"].map(TB_MAP).fillna(0).sum())
    ba = round(hits / ab, 3) if ab > 0 else None
    slg = round(tb / ab, 3) if ab > 0 else None
    rv_mean = float(df_sub["pitch_rv"].mean())
    ci_lo, ci_hi, se_pa = pa_block_bootstrap_ci(df_sub, "pitch_rv")
    res_mean = float(df_sub["model_c_rv_residual"].mean()) if "model_c_rv_residual" in df_sub.columns and df_sub["model_c_rv_residual"].notna().any() else None
    prob_mean = float(df_sub["v5_binfo_prob"].mean()) * 100.0 if "v5_binfo_prob" in df_sub.columns and df_sub["v5_binfo_prob"].notna().any() else None
    surp_mean = float(df_sub["v5_binfo_surprise"].mean()) if "v5_binfo_surprise" in df_sub.columns and df_sub["v5_binfo_surprise"].notna().any() else None
    return {
        "key": key or label,
        "label": label,
        "n": n,
        "swing_rate": rate_obj(sw, n),
        "whiff_rate": rate_obj(wh, sw),
        "strike_rate": rate_obj(strk, n),
        "in_zone_rate": rate_obj(in_z, n),
        "ab": ab,
        "hits": hits,
        "tb": tb,
        "ba": ba,
        "slg": slg,
        "actual_rv": round(rv_mean, 5),
        "actual_rv_se_pa": se_pa,
        "actual_rv_ci95_lo": ci_lo,
        "actual_rv_ci95_hi": ci_hi,
        "rv_residual": round(res_mean, 5) if res_mean is not None else None,
        "mean_binfo_prob_pct": round(prob_mean, 1) if prob_mean is not None else None,
        "mean_surprise": round(surp_mean, 3) if surp_mean is not None else None,
    }


def compute_multiclass_ece(y_true: np.ndarray, probs: np.ndarray, n_bins: int = 10) -> float:
    conf = probs.max(axis=1)
    pred = probs.argmax(axis=1)
    acc = (pred == y_true).astype(np.float64)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = len(y_true)
    for i in range(n_bins):
        mask = (conf >= edges[i]) & (conf < edges[i + 1] if i < n_bins - 1 else conf <= edges[i + 1])
        cnt = mask.sum()
        if cnt > 0:
            ece += (cnt / n) * abs(float(acc[mask].mean()) - float(conf[mask].mean()))
    return round(float(ece), 4)


def compute_binary_ece(y_true: np.ndarray, probs: np.ndarray, n_bins: int = 10) -> float:
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = len(y_true)
    for i in range(n_bins):
        mask = (probs >= edges[i]) & (probs < edges[i + 1] if i < n_bins - 1 else probs <= edges[i + 1])
        cnt = mask.sum()
        if cnt > 0:
            ece += (cnt / n) * abs(float(y_true[mask].mean()) - float(probs[mask].mean()))
    return round(float(ece), 4)


def fit_temperature(logits: np.ndarray, y_true: np.ndarray) -> float:
    def obj(t_arr):
        t = float(t_arr[0])
        scaled = logits / t
        scaled -= scaled.max(axis=1, keepdims=True)
        e = np.exp(scaled)
        p = e / e.sum(axis=1, keepdims=True)
        p = np.clip(p, 1e-12, 1.0)
        return float(-np.mean(np.log(p[np.arange(len(y_true)), y_true])))
    res = optimize.minimize(obj, [1.0], bounds=[(0.25, 4.0)], method="L-BFGS-B")
    return float(res.x[0])


def apply_temperature(probs: np.ndarray, temp: float) -> np.ndarray:
    logits = np.log(np.clip(probs, 1e-9, 1.0))
    scaled = logits / temp
    scaled -= scaled.max(axis=1, keepdims=True)
    e = np.exp(scaled)
    return e / e.sum(axis=1, keepdims=True)


def run_clustered_ols(df_in: pd.DataFrame, y_col: str, x_cols: list[str], cat_cols: list[str], target_var: str) -> dict:
    """Fit OLS with HC3, PA-cluster, and Game-cluster robust SEs for target_var."""
    cols = list(dict.fromkeys([y_col, "pa_id", "game_id"] + x_cols + cat_cols))
    sub = df_in[cols].dropna(subset=[y_col] + x_cols).copy()
    if len(sub) < 30:
        return {"n": int(len(sub)), "coef": None, "p_hc3": None, "p_pa": None, "p_game": None}
    y = sub[y_col].astype(np.float64).to_numpy()
    parts = [sub[x_cols].astype(np.float64)]
    for c in cat_cols:
        sub[c] = sub[c].fillna("UNK").astype(str)
        dum = pd.get_dummies(sub[c], prefix=c, drop_first=True, dtype=np.float64)
        parts.append(dum)
    X = pd.concat(parts, axis=1)
    X.insert(0, "const", 1.0)
    # Drop zero-variance columns (except const and target_var)
    keep = ["const"] + [c for c in X.columns if c != "const" and (c == target_var or X[c].std() > 1e-9)]
    X = X[keep]
    try:
        model = sm.OLS(y, X)
        res_hc3 = model.fit(cov_type="HC3")
        res_pa = model.fit(cov_type="cluster", cov_kwds={"groups": sub["pa_id"].astype(str).to_numpy()})
        res_gm = model.fit(cov_type="cluster", cov_kwds={"groups": sub["game_id"].astype(str).to_numpy()})
        coef = float(res_pa.params[target_var])
        se_pa = float(res_pa.bse[target_var])
        return {
            "n": int(len(sub)),
            "n_pa": int(sub["pa_id"].nunique()),
            "coef": round(coef, 5),
            "se_hc3": round(float(res_hc3.bse[target_var]), 5),
            "p_hc3": round(float(res_hc3.pvalues[target_var]), 4),
            "se_pa": round(se_pa, 5),
            "p_pa": round(float(res_pa.pvalues[target_var]), 4),
            "ci95_lo_pa": round(coef - 1.96 * se_pa, 5),
            "ci95_hi_pa": round(coef + 1.96 * se_pa, 5),
            "se_game": round(float(res_gm.bse[target_var]), 5),
            "p_game": round(float(res_gm.pvalues[target_var]), 4),
        }
    except Exception as e:
        return {"n": int(len(sub)), "error": str(e)}


# ==============================================================================
# PART 1: BATTER INFORMATION SELECTION MODEL (B_INFO)
# ==============================================================================
def compute_today_usage_shares(df_small: pd.DataFrame) -> np.ndarray:
    """Strictly t-1 expanding today pitch usage shares within (game_id, pitcher_id)."""
    n = len(df_small)
    K = len(PT_CODES)
    out = np.zeros((n, K), dtype=np.float32)
    # Sort by game_id, pitcher_id, game_pitch_seq
    order = np.lexsort((
        df_small["game_pitch_seq"].to_numpy(),
        df_small["pitcher_id"].astype(str).to_numpy(),
        df_small["game_id"].astype(str).to_numpy(),
    ))
    inv_order = np.empty(n, dtype=np.int64)
    inv_order[order] = np.arange(n)

    g_arr = df_small["game_id"].astype(str).to_numpy()[order]
    p_arr = df_small["pitcher_id"].astype(str).to_numpy()[order]
    pt_arr = df_small["pt_idx"].to_numpy()[order]

    # Group boundaries
    change = np.empty(n, dtype=bool)
    change[0] = True
    change[1:] = (g_arr[1:] != g_arr[:-1]) | (p_arr[1:] != p_arr[:-1])
    starts = np.flatnonzero(change)
    ends = np.append(starts[1:], n)

    sorted_out = np.zeros((n, K), dtype=np.float32)
    for s, e in zip(starts, ends):
        L = e - s
        if L <= 1:
            continue
        pts = pt_arr[s:e]
        counts = np.zeros(K, dtype=np.float32)
        for j in range(L):
            if j > 0:
                sorted_out[s + j] = counts / float(j)
            c = pts[j]
            if 0 <= c < K:
                counts[c] += 1.0
    out = sorted_out[inv_order]
    return out


def compute_count_bucket(balls: pd.Series, strikes: pd.Series) -> pd.Series:
    b = balls.fillna(0).astype(int)
    s = strikes.fillna(0).astype(int)
    out = np.where((b == 0) & (s == 0), "FIRST",
          np.where(s == 2, np.where(b == 3, "FULL", "TWO_STRIKE"),
          np.where(b >= 2, "HITTER_AHEAD", "EARLY")))
    return pd.Series(out, index=balls.index)


def fit_prior_tables(train_df: pd.DataFrame) -> dict:
    """Fit hierarchical smoothed pitch-type usage priors on a training slice."""
    K = len(PT_CODES)
    # Global league prior
    lg_counts = np.bincount(train_df["pt_idx"].to_numpy(), minlength=K).astype(np.float64)
    lg_prior = (lg_counts + 1.0) / (lg_counts.sum() + K)

    def build_group_probs(col_keys: list[str], parent_probs: np.ndarray | None, m_smooth: float) -> dict:
        # Returns dict mapping key tuple/str -> (probs array K,)
        if len(col_keys) == 1:
            keys = train_df[col_keys[0]].astype(str).to_numpy()
        else:
            keys = pd.MultiIndex.from_frame(train_df[col_keys].astype(str)).to_numpy()
        pt = train_df["pt_idx"].to_numpy()
        # Use pandas crosstab / groupby fast aggregation
        tmp = pd.DataFrame({"k": keys, "pt": pt})
        ct = tmp.groupby(["k", "pt"]).size().unstack(fill_value=0)
        for c in range(K):
            if c not in ct.columns:
                ct[c] = 0
        ct = ct[list(range(K))]
        counts = ct.to_numpy(dtype=np.float64)
        totals = counts.sum(axis=1, keepdims=True)
        if parent_probs is None:
            prior = lg_prior[None, :]
        else:
            prior = parent_probs
        probs = (counts + m_smooth * prior) / (totals + m_smooth)
        return dict(zip(ct.index.tolist(), probs.astype(np.float32)))

    # 1. Pitcher prior (shrunk to league)
    p_map = build_group_probs(["pitcher_id"], None, m_smooth=10.0)
    # 2. Catcher prior (shrunk to league)
    c_map = build_group_probs(["catcher_id"], None, m_smooth=25.0)
    # 3. Pitcher x Batter-hand prior (shrunk to pitcher)
    pb_tmp = train_df[["pitcher_id", "batter_bats", "pt_idx"]].copy()
    pb_tmp["k"] = pb_tmp["pitcher_id"].astype(str) + "|" + pb_tmp["batter_bats"].astype(str)
    pb_ct = pb_tmp.groupby(["k", "pt_idx"]).size().unstack(fill_value=0)
    for c in range(K):
        if c not in pb_ct.columns:
            pb_ct[c] = 0
    pb_ct = pb_ct[list(range(K))]
    pb_parents = np.array([p_map.get(k.split("|")[0], lg_prior) for k in pb_ct.index], dtype=np.float64)
    pb_counts = pb_ct.to_numpy(dtype=np.float64)
    pb_probs = (pb_counts + 15.0 * pb_parents) / (pb_counts.sum(axis=1, keepdims=True) + 15.0)
    pb_map = dict(zip(pb_ct.index.tolist(), pb_probs.astype(np.float32)))

    # 4. Battery (Pitcher x Catcher) prior (shrunk to pitcher)
    bat_tmp = train_df[["pitcher_id", "catcher_id", "pt_idx"]].copy()
    bat_tmp["k"] = bat_tmp["pitcher_id"].astype(str) + "|" + bat_tmp["catcher_id"].astype(str)
    bat_ct = bat_tmp.groupby(["k", "pt_idx"]).size().unstack(fill_value=0)
    for c in range(K):
        if c not in bat_ct.columns:
            bat_ct[c] = 0
    bat_ct = bat_ct[list(range(K))]
    bat_parents = np.array([p_map.get(k.split("|")[0], lg_prior) for k in bat_ct.index], dtype=np.float64)
    bat_counts = bat_ct.to_numpy(dtype=np.float64)
    bat_probs = (bat_counts + 30.0 * bat_parents) / (bat_counts.sum(axis=1, keepdims=True) + 30.0)
    battery_map = dict(zip(bat_ct.index.tolist(), bat_probs.astype(np.float32)))

    # 5. Pitcher x Count-bucket prior (shrunk to pitcher)
    pc_tmp = train_df[["pitcher_id", "count_bucket", "pt_idx"]].copy()
    pc_tmp["k"] = pc_tmp["pitcher_id"].astype(str) + "|" + pc_tmp["count_bucket"].astype(str)
    pc_ct = pc_tmp.groupby(["k", "pt_idx"]).size().unstack(fill_value=0)
    for c in range(K):
        if c not in pc_ct.columns:
            pc_ct[c] = 0
    pc_ct = pc_ct[list(range(K))]
    pc_parents = np.array([p_map.get(k.split("|")[0], lg_prior) for k in pc_ct.index], dtype=np.float64)
    pc_counts = pc_ct.to_numpy(dtype=np.float64)
    pc_probs = (pc_counts + 20.0 * pc_parents) / (pc_counts.sum(axis=1, keepdims=True) + 20.0)
    pcount_map = dict(zip(pc_ct.index.tolist(), pc_probs.astype(np.float32)))

    # 6. H2H (Pitcher x Batter) usage prior (shrunk to Pitcher x Batter-hand)
    h2h_tmp = train_df[["pitcher_id", "batter_id", "batter_bats", "pt_idx"]].copy()
    h2h_tmp["k"] = h2h_tmp["pitcher_id"].astype(str) + "|" + h2h_tmp["batter_id"].astype(str)
    h2h_bats = h2h_tmp.groupby("k")["batter_bats"].first().to_dict()
    h2h_ct = h2h_tmp.groupby(["k", "pt_idx"]).size().unstack(fill_value=0)
    for c in range(K):
        if c not in h2h_ct.columns:
            h2h_ct[c] = 0
    h2h_ct = h2h_ct[list(range(K))]
    h2h_parents = np.array([
        pb_map.get(f"{k.split('|')[0]}|{h2h_bats.get(k, 'R')}", p_map.get(k.split("|")[0], lg_prior))
        for k in h2h_ct.index
    ], dtype=np.float64)
    h2h_counts = h2h_ct.to_numpy(dtype=np.float64)
    h2h_probs = (h2h_counts + 25.0 * h2h_parents) / (h2h_counts.sum(axis=1, keepdims=True) + 25.0)
    h2h_map = dict(zip(h2h_ct.index.tolist(), h2h_probs.astype(np.float32)))
    h2h_n_map = dict(zip(h2h_ct.index.tolist(), h2h_counts.sum(axis=1).astype(np.float32)))

    # 7. Pitcher x Prev-pitch transition prior (shrunk to pitcher)
    pp_tmp = train_df[["pitcher_id", "prev_pt_str", "pt_idx"]].copy()
    pp_tmp["k"] = pp_tmp["pitcher_id"].astype(str) + "|" + pp_tmp["prev_pt_str"].astype(str)
    pp_ct = pp_tmp.groupby(["k", "pt_idx"]).size().unstack(fill_value=0)
    for c in range(K):
        if c not in pp_ct.columns:
            pp_ct[c] = 0
    pp_ct = pp_ct[list(range(K))]
    pp_parents = np.array([p_map.get(k.split("|")[0], lg_prior) for k in pp_ct.index], dtype=np.float64)
    pp_counts = pp_ct.to_numpy(dtype=np.float64)
    pp_probs = (pp_counts + 20.0 * pp_parents) / (pp_counts.sum(axis=1, keepdims=True) + 20.0)
    pprev_map = dict(zip(pp_ct.index.tolist(), pp_probs.astype(np.float32)))

    return {
        "lg_prior": lg_prior.astype(np.float32),
        "p_map": p_map,
        "c_map": c_map,
        "pb_map": pb_map,
        "battery_map": battery_map,
        "pcount_map": pcount_map,
        "h2h_map": h2h_map,
        "h2h_n_map": h2h_n_map,
        "pprev_map": pprev_map,
    }


def transform_binfo_features(df_slice: pd.DataFrame, priors: dict, today_shares: np.ndarray) -> pd.DataFrame:
    """Build float32 feature matrix for B_INFO using fitted prior tables (zero leakage)."""
    K = len(PT_CODES)
    n = len(df_slice)
    lg = priors["lg_prior"]
    p_map = priors["p_map"]
    c_map = priors["c_map"]
    pb_map = priors["pb_map"]
    bat_map = priors["battery_map"]
    pc_map = priors["pcount_map"]
    h2h_map = priors["h2h_map"]
    h2h_n_map = priors["h2h_n_map"]
    pp_map = priors["pprev_map"]

    pids = df_slice["pitcher_id"].astype(str).to_numpy()
    cids = df_slice["catcher_id"].astype(str).to_numpy()
    bids = df_slice["batter_id"].astype(str).to_numpy()
    bbats = df_slice["batter_bats"].astype(str).to_numpy()
    cbuck = df_slice["count_bucket"].astype(str).to_numpy()
    prevp = df_slice["prev_pt_str"].astype(str).to_numpy()

    p_arr = np.empty((n, K), dtype=np.float32)
    c_arr = np.empty((n, K), dtype=np.float32)
    pb_arr = np.empty((n, K), dtype=np.float32)
    bat_arr = np.empty((n, K), dtype=np.float32)
    pc_arr = np.empty((n, K), dtype=np.float32)
    h2h_arr = np.empty((n, K), dtype=np.float32)
    pp_arr = np.empty((n, K), dtype=np.float32)
    h2h_n = np.empty(n, dtype=np.float32)

    for i in range(n):
        pid = pids[i]
        p_vec = p_map.get(pid, lg)
        p_arr[i] = p_vec
        c_arr[i] = c_map.get(cids[i], lg)
        pb_vec = pb_map.get(f"{pid}|{bbats[i]}", p_vec)
        pb_arr[i] = pb_vec
        bat_arr[i] = bat_map.get(f"{pid}|{cids[i]}", p_vec)
        pc_arr[i] = pc_map.get(f"{pid}|{cbuck[i]}", p_vec)
        hk = f"{pid}|{bids[i]}"
        h2h_arr[i] = h2h_map.get(hk, pb_vec)
        h2h_n[i] = h2h_n_map.get(hk, 0.0)
        pp_arr[i] = pp_map.get(f"{pid}|{prevp[i]}", p_vec)

    feats: dict[str, np.ndarray] = {}
    for k, code in enumerate(PT_CODES):
        feats[f"p_{code}"] = p_arr[:, k]
        feats[f"c_{code}"] = c_arr[:, k]
        feats[f"pb_{code}"] = pb_arr[:, k]
        feats[f"bat_{code}"] = bat_arr[:, k]
        feats[f"pc_{code}"] = pc_arr[:, k]
        feats[f"h2h_{code}"] = h2h_arr[:, k]
        feats[f"pp_{code}"] = pp_arr[:, k]
        feats[f"td_{code}"] = today_shares[:, k]

    # Context & PA sequence features
    feats["balls"] = df_slice["balls_before"].fillna(0).to_numpy(dtype=np.float32)
    feats["strikes"] = df_slice["strikes_before"].fillna(0).to_numpy(dtype=np.float32)
    feats["outs"] = df_slice["outs_before"].fillna(0).to_numpy(dtype=np.float32)
    feats["on_1b"] = df_slice["on_1b"].fillna(False).astype(np.float32).to_numpy()
    feats["on_2b"] = df_slice["on_2b"].fillna(False).astype(np.float32).to_numpy()
    feats["on_3b"] = df_slice["on_3b"].fillna(False).astype(np.float32).to_numpy()
    feats["inning"] = df_slice["inning"].fillna(1).to_numpy(dtype=np.float32)
    feats["score_diff"] = df_slice["score_diff_pitching_team"].fillna(0).to_numpy(dtype=np.float32)
    feats["pa_pitch_seq"] = df_slice["pa_pitch_seq"].fillna(1).to_numpy(dtype=np.float32)
    feats["game_pc_before"] = df_slice["pitcher_game_pitch_count_before"].fillna(0).to_numpy(dtype=np.float32)
    feats["tto"] = df_slice["times_through_order"].fillna(1).to_numpy(dtype=np.float32)
    feats["same_hand"] = df_slice["platoon_same_hand"].fillna(False).astype(np.float32).to_numpy()
    feats["batter_l"] = (df_slice["batter_bats"].astype(str) == "L").to_numpy(dtype=np.float32)
    feats["pitcher_l"] = (df_slice["pitcher_throws"].astype(str) == "L").to_numpy(dtype=np.float32)
    feats["prev_pt_idx"] = df_slice["same_pa_prev_pitch_code"].map(PT_CODE_TO_IDX).fillna(-1).to_numpy(dtype=np.float32)
    feats["prev2_pt_idx"] = df_slice["same_pa_prev2_pitch_code"].map(PT_CODE_TO_IDX).fillna(-1).to_numpy(dtype=np.float32)
    prev_res_map = {"ball": 0, "called_strike": 1, "swinging_strike": 2, "foul": 3, "foul_bunt": 3, "missed_bunt": 2}
    feats["prev_res"] = df_slice["same_pa_prev_pitch_result"].map(prev_res_map).fillna(-1).to_numpy(dtype=np.float32)
    feats["prev_in_zone"] = df_slice["same_pa_prev_in_zone"].fillna(-1).astype(np.float32).to_numpy()
    feats["pa_prev_swings"] = df_slice["batter_pa_prev_swings"].fillna(0).to_numpy(dtype=np.float32)
    feats["pa_prev_whiffs"] = df_slice["batter_pa_prev_whiffs"].fillna(0).to_numpy(dtype=np.float32)
    feats["h2h_log_n"] = np.log1p(h2h_n)
    feats["today_avg_spd"] = df_slice["today_prev_avg_speed"].fillna(141.0).to_numpy(dtype=np.float32)

    return pd.DataFrame(feats, index=df_slice.index)


def train_and_evaluate_binfo(df_reg: pd.DataFrame, df_ks: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, dict]:
    """Train B_INFO with 4-fold game-grouped OOF priors, validate on chronological Val 720G, refit on 720G for KS."""
    print("[1/5] Training Batter Information Model (B_INFO) on 720G...")
    K = len(PT_CODES)

    # Precompute strictly t-1 today usage shares
    td_reg = compute_today_usage_shares(df_reg)
    td_ks = compute_today_usage_shares(df_ks)

    train_mask = (df_reg["game_date"].astype(str) <= "2026-08-31").to_numpy()
    val_mask = ~train_mask
    tr_df = df_reg.loc[train_mask]
    va_df = df_reg.loc[val_mask]
    td_tr = td_reg[train_mask]
    td_va = td_reg[val_mask]

    # 4-fold game-grouped OOF feature construction on train_df
    gkf = GroupKFold(n_splits=4)
    oof_parts = []
    for fold, (f_tr_idx, f_va_idx) in enumerate(gkf.split(tr_df, groups=tr_df["game_id"])):
        pri = fit_prior_tables(tr_df.iloc[f_tr_idx])
        X_f = transform_binfo_features(tr_df.iloc[f_va_idx], pri, td_tr[f_va_idx])
        oof_parts.append(X_f)
    X_tr = pd.concat(oof_parts).loc[tr_df.index]
    y_tr = tr_df["pt_idx"].to_numpy(dtype=np.int32)

    pri_tr = fit_prior_tables(tr_df)
    X_va = transform_binfo_features(va_df, pri_tr, td_va)
    y_va = va_df["pt_idx"].to_numpy(dtype=np.int32)

    clf = lgb.LGBMClassifier(
        objective="multiclass",
        num_class=K,
        n_estimators=220,
        learning_rate=0.05,
        num_leaves=31,
        min_child_samples=60,
        subsample_for_bin=100000,
        subsample=0.8,
        colsample_bytree=0.75,
        reg_alpha=1.0,
        reg_lambda=3.0,
        random_state=42,
        n_jobs=4,
        verbose=-1,
    )
    clf.fit(X_tr, y_tr)
    raw_va_probs = clf.predict_proba(X_va)
    raw_ll = float(log_loss(y_va, raw_va_probs, labels=list(range(K))))
    temp = fit_temperature(np.log(np.clip(raw_va_probs, 1e-9, 1.0)), y_va)
    cal_va_probs = apply_temperature(raw_va_probs, temp)

    val_ll = float(log_loss(y_va, cal_va_probs, labels=list(range(K))))
    val_top1 = float((cal_va_probs.argmax(axis=1) == y_va).mean()) * 100.0
    y_va_oh = np.eye(K, dtype=np.float64)[y_va]
    val_brier = float(np.mean(np.sum((cal_va_probs - y_va_oh) ** 2, axis=1)))
    val_ece = compute_multiclass_ece(y_va, cal_va_probs)

    print(f"      B_INFO Val720 (n={len(va_df)}): LL={val_ll:.4f}, Brier={val_brier:.4f}, Top1={val_top1:.1f}%, ECE={val_ece:.4f}, T={temp:.3f}")

    # Refit on full 720G (using 4-fold game-grouped OOF priors on full 720G) to score KS 1,592
    del X_tr, X_va, oof_parts
    gc.collect()

    oof_full = []
    for fold, (f_tr_idx, f_va_idx) in enumerate(gkf.split(df_reg, groups=df_reg["game_id"])):
        pri = fit_prior_tables(df_reg.iloc[f_tr_idx])
        oof_full.append(transform_binfo_features(df_reg.iloc[f_va_idx], pri, td_reg[f_va_idx]))
    X_full = pd.concat(oof_full).loc[df_reg.index]
    y_full = df_reg["pt_idx"].to_numpy(dtype=np.int32)

    clf_full = lgb.LGBMClassifier(
        objective="multiclass",
        num_class=K,
        n_estimators=220,
        learning_rate=0.05,
        num_leaves=31,
        min_child_samples=60,
        subsample_for_bin=100000,
        subsample=0.8,
        colsample_bytree=0.75,
        reg_alpha=1.0,
        reg_lambda=3.0,
        random_state=42,
        n_jobs=4,
        verbose=-1,
    )
    clf_full.fit(X_full, y_full)

    pri_full = fit_prior_tables(df_reg)
    X_ks = transform_binfo_features(df_ks, pri_full, td_ks)
    raw_ks_probs = clf_full.predict_proba(X_ks)
    cal_ks_probs = apply_temperature(raw_ks_probs, temp)

    y_ks = df_ks["pt_idx"].to_numpy(dtype=np.int32)
    ks_ll = float(log_loss(y_ks, cal_ks_probs, labels=list(range(K))))
    ks_top1 = float((cal_ks_probs.argmax(axis=1) == y_ks).mean()) * 100.0
    y_ks_oh = np.eye(K, dtype=np.float64)[y_ks]
    ks_brier = float(np.mean(np.sum((cal_ks_probs - y_ks_oh) ** 2, axis=1)))
    ks_ece = compute_multiclass_ece(y_ks, cal_ks_probs)

    print(f"      B_INFO KS (n={len(df_ks)}): LL={ks_ll:.4f}, Brier={ks_brier:.4f}, Top1={ks_top1:.1f}%, ECE={ks_ece:.4f}")

    del X_full, oof_full, X_ks
    gc.collect()

    metrics = {
        "model_name": "B_INFO (타자 전력분석 정보 모형)",
        "features_summary": "상대 투수 · 포수 · 배터리 · 타자 좌우 · 볼카운트 · 직전 구종/결과 · 타석 볼배합 · 과거 상대전적(H2H) · 당일 투구 직전(t-1) 구종 비중",
        "temperature": round(temp, 4),
        "val_raw_logloss": round(raw_ll, 5),
        "calibration_note": "9월 이후 44,070구로 온도 보정과 보정 후 성능 요약을 함께 수행했다. 구종 누락 1구 제외. P1~P4와 분모 및 구종 수가 다르다. KS 전체 구종 평가와 후보 내 재정규화한 대결 분석은 구분한다.",
        "val_n": int(len(va_df)),
        "val_720g_logloss": round(val_ll, 4),
        "val_720g_brier": round(val_brier, 4),
        "val_720g_top1_pct": round(val_top1, 1),
        "val_720g_ece": round(val_ece, 4),
        "ks_n": int(len(df_ks)),
        "ks_logloss": round(ks_ll, 4),
        "ks_brier": round(ks_brier, 4),
        "ks_top1_pct": round(ks_top1, 1),
        "ks_ece": round(ks_ece, 4),
        "caveat": "타자가 전력분석팀으로부터 정규시즌 720경기 기반 상대 투수 패턴을 제공받을 수 있다는 가정 하의 모형 추정치이며, 실제 타자가 해당 정보를 전달받았거나 그대로 믿고 행동했다고 단정하지 않습니다.",
    }
    return cal_va_probs, cal_ks_probs, metrics


# ==============================================================================
# PART 2: INDEPENDENT BATTER EXPECTED PERFORMANCE (BAT_INTRINSIC vs BAT_MATCHUP)
# ==============================================================================
def fit_batter_intrinsic_tables(train_df: pd.DataFrame) -> dict:
    """
    Estimate batter's OWN intrinsic pitch-type capability from regular season data ONLY.
    Does NOT use opposing pitcher ID or negate pitcher RV.
    Sign convention: POSITIVE RV = BATTER-FAVORABLE (+pitch_rv).
    """
    d = train_df.copy()
    d["bat_rv"] = d["pitch_rv"].astype(np.float64)  # +pitch_rv is positive for batter (higher expected runs)
    d["sw"] = d["is_swing"].fillna(False).astype(np.float64)
    d["wh"] = d["is_whiff"].fillna(False).astype(np.float64)
    d["iz"] = d["in_strike_zone"].fillna(False).astype(np.float64)
    d["ooz"] = 1.0 - d["iz"]
    d["iz_sw"] = d["iz"] * d["sw"]
    d["iz_con"] = d["iz"] * d["sw"] * (1.0 - d["wh"])
    d["ooz_sw"] = d["ooz"] * d["sw"]
    d["ooz_wh"] = d["ooz"] * d["wh"]
    d["iz_rv"] = d["iz"] * d["bat_rv"]

    is_last = d["is_pa_last_pitch"].fillna(False).astype(bool)
    is_ab = is_last & (~d["pa_outcome_category"].isin(AB_EXCLUDE)) & d["pa_outcome_category"].notna()
    d["is_ab"] = is_ab.astype(np.float64)
    d["is_hit"] = (is_ab & d["pa_outcome_category"].isin(HIT_SET)).astype(np.float64)
    d["tb"] = np.where(is_ab, d["pa_outcome_category"].map(TB_MAP).fillna(0.0), 0.0)

    # League-level pitch-type averages for speed and total movement
    d["tot_mov"] = np.sqrt(d["pfx_x_cm"].fillna(0.0) ** 2 + d["pfx_z_cm"].fillna(0.0) ** 2)
    pt_phys = d.groupby("pitch_type_code").agg(
        spd_mean=("speed_kmh", "mean"),
        mov_mean=("tot_mov", "mean"),
    ).to_dict("index")

    # Helper for hierarchical shrinkage of ratio num/den
    def shrink_hierarchy(num_col: str, den_col: str | None, m2: float, m3: float, m4: float):
        # Level 1: pitch_type_code
        if den_col is None:
            l1 = d.groupby("pitch_type_code")[num_col].mean().to_dict()
            glob = float(d[num_col].mean())
        else:
            g1 = d.groupby("pitch_type_code").agg(n=(num_col, "sum"), den=(den_col, "sum"))
            glob = float(d[num_col].sum() / max(d[den_col].sum(), 1.0))
            l1 = {k: float((r["n"] + 20.0 * glob) / (r["den"] + 20.0)) for k, r in g1.iterrows()}

        # Level 2: platoon (pitcher_throws | batter_bats | pitch_type_code)
        d["_k2"] = d["pitcher_throws"].astype(str) + "|" + d["batter_bats"].astype(str) + "|" + d["pitch_type_code"].astype(str)
        if den_col is None:
            g2 = d.groupby("_k2")[num_col].agg(["sum", "count"])
        else:
            g2 = d.groupby("_k2").agg(sum=(num_col, "sum"), count=(den_col, "sum"))
        l2 = {}
        for k, r in g2.iterrows():
            pt = k.split("|")[2]
            par = l1.get(pt, glob)
            l2[k] = float((r["sum"] + m2 * par) / (r["count"] + m2))

        # Level 3: batter_id | pitch_type_code (shrunk to batter's general platoon/league)
        d["_k3"] = d["batter_id"].astype(str) + "|" + d["pitch_type_code"].astype(str)
        if den_col is None:
            g3 = d.groupby("_k3")[num_col].agg(["sum", "count"])
        else:
            g3 = d.groupby("_k3").agg(sum=(num_col, "sum"), count=(den_col, "sum"))
        l3 = {}
        l3_n = {}
        for k, r in g3.iterrows():
            pt = k.split("|")[1]
            par = l1.get(pt, glob)
            l3[k] = float((r["sum"] + m3 * par) / (r["count"] + m3))
            l3_n[k] = float(r["count"])

        # Level 4: batter_id | pitcher_throws | pitch_type_code (shrunk to L3 blended with L2)
        d["_k4"] = d["batter_id"].astype(str) + "|" + d["pitcher_throws"].astype(str) + "|" + d["pitch_type_code"].astype(str)
        bat_hand = d.groupby("batter_id")["batter_bats"].first().to_dict()
        if den_col is None:
            g4 = d.groupby("_k4")[num_col].agg(["sum", "count"])
        else:
            g4 = d.groupby("_k4").agg(sum=(num_col, "sum"), count=(den_col, "sum"))
        l4 = {}
        for k, r in g4.iterrows():
            bid, pth, pt = k.split("|")
            bh = bat_hand.get(bid, "R")
            par = 0.65 * l3.get(f"{bid}|{pt}", l1.get(pt, glob)) + 0.35 * l2.get(f"{pth}|{bh}|{pt}", l1.get(pt, glob))
            l4[k] = float((r["sum"] + m4 * par) / (r["count"] + m4))

        return {"glob": glob, "l1": l1, "l2": l2, "l3": l3, "l3_n": l3_n, "l4": l4}

    tables = {
        "bat_rv": shrink_hierarchy("bat_rv", None, m2=120.0, m3=180.0, m4=120.0),
        "swing": shrink_hierarchy("sw", None, m2=80.0, m3=90.0, m4=70.0),
        "whiff_given_sw": shrink_hierarchy("wh", "sw", m2=60.0, m3=65.0, m4=50.0),
        "iz_contact": shrink_hierarchy("iz_con", "iz_sw", m2=50.0, m3=55.0, m4=45.0),
        "iz_rv": shrink_hierarchy("iz_rv", "iz", m2=80.0, m3=120.0, m4=90.0),
        "chase": shrink_hierarchy("ooz_sw", "ooz", m2=60.0, m3=70.0, m4=55.0),
        "ooz_whiff": shrink_hierarchy("ooz_wh", "ooz_sw", m2=50.0, m3=55.0, m4=45.0),
        "exp_ba": shrink_hierarchy("is_hit", "is_ab", m2=80.0, m3=75.0, m4=60.0),
        "exp_slg": shrink_hierarchy("tb", "is_ab", m2=80.0, m3=75.0, m4=60.0),
    }

    # Speed & Movement sensitivity per batter x family (FAST vs BREAKING), shrunk to league slope
    d["fam"] = np.where(d["pitch_type_code"].isin(FASTBALL_CODES), "FAST", "BRK")
    d["z_spd"] = (d["speed_kmh"] - d["pitch_type_code"].map(lambda c: pt_phys.get(c, {}).get("spd_mean", 140.0))) / 5.0
    d["z_mov"] = (d["tot_mov"] - d["pitch_type_code"].map(lambda c: pt_phys.get(c, {}).get("mov_mean", 35.0))) / 10.0
    d["z_spd"] = d["z_spd"].fillna(0.0).clip(-4.0, 4.0)
    d["z_mov"] = d["z_mov"].fillna(0.0).clip(-4.0, 4.0)

    sens_lg = {}
    sens_bat = {}
    for fam in ("FAST", "BRK"):
        sub = d[d["fam"] == fam]
        # League baseline slopes via Ridge on (z_spd, z_mov)
        X_lg = sub[["z_spd", "z_mov"]].to_numpy(dtype=np.float64)
        reg_rv = Ridge(alpha=50.0).fit(X_lg, sub["bat_rv"].to_numpy(dtype=np.float64))
        sub_sw = sub[sub["sw"] > 0.5]
        reg_wh = Ridge(alpha=50.0).fit(sub_sw[["z_spd", "z_mov"]].to_numpy(dtype=np.float64), sub_sw["wh"].to_numpy(dtype=np.float64))
        lg_spd_rv, lg_mov_rv = float(reg_rv.coef_[0]), float(reg_rv.coef_[1])
        lg_spd_wh, lg_mov_wh = float(reg_wh.coef_[0]), float(reg_wh.coef_[1])
        sens_lg[fam] = (lg_spd_rv, lg_mov_rv, lg_spd_wh, lg_mov_wh)

        # Per-batter shrunk slope using covariance shrinkage: (sum(x*y) + m*lg_slope) / (sum(x^2) + m)
        # Center y around batter mean first
        b_rv_mean = sub.groupby("batter_id")["bat_rv"].transform("mean")
        y_rv_c = sub["bat_rv"] - b_rv_mean
        sub_tmp = pd.DataFrame({
            "batter_id": sub["batter_id"].astype(str),
            "xy_s": sub["z_spd"] * y_rv_c,
            "xx_s": sub["z_spd"] ** 2,
            "xy_m": sub["z_mov"] * y_rv_c,
            "xx_m": sub["z_mov"] ** 2,
        })
        agg_rv = sub_tmp.groupby("batter_id").sum()

        b_wh_mean = sub_sw.groupby("batter_id")["wh"].transform("mean")
        y_wh_c = sub_sw["wh"] - b_wh_mean
        sub_sw_tmp = pd.DataFrame({
            "batter_id": sub_sw["batter_id"].astype(str),
            "xy_s": sub_sw["z_spd"] * y_wh_c,
            "xx_s": sub_sw["z_spd"] ** 2,
            "xy_m": sub_sw["z_mov"] * y_wh_c,
            "xx_m": sub_sw["z_mov"] ** 2,
        })
        agg_wh = sub_sw_tmp.groupby("batter_id").sum()

        m_sl = 80.0
        for bid, r in agg_rv.iterrows():
            s_rv = float((r["xy_s"] + m_sl * lg_spd_rv) / (r["xx_s"] + m_sl))
            m_rv = float((r["xy_m"] + m_sl * lg_mov_rv) / (r["xx_m"] + m_sl))
            if bid in agg_wh.index:
                rw = agg_wh.loc[bid]
                s_wh = float((rw["xy_s"] + m_sl * lg_spd_wh) / (rw["xx_s"] + m_sl))
                m_wh = float((rw["xy_m"] + m_sl * lg_mov_wh) / (rw["xx_m"] + m_sl))
            else:
                s_wh, m_wh = lg_spd_wh, lg_mov_wh
            sens_bat[f"{bid}|{fam}"] = (s_rv, m_rv, s_wh, m_wh)

    # Also store opposing pitcher pitch-type physical & outcome priors (for BAT_MATCHUP only!)
    p_pt = d.groupby(["pitcher_id", "pitch_type_code"]).agg(
        p_n=("bat_rv", "count"),
        p_spd=("speed_kmh", "mean"),
        p_mov=("tot_mov", "mean"),
        p_pfx_x=("pfx_x_cm", "mean"),
        p_pfx_z=("pfx_z_cm", "mean"),
        p_rv_sum=("bat_rv", "sum"),
        p_wh_sum=("wh", "sum"),
        p_sw_sum=("sw", "sum"),
        p_iz_sum=("iz", "sum"),
    )
    pitcher_stuff = {}
    for (pid, pt), r in p_pt.iterrows():
        n_p = float(r["p_n"])
        pt_spd_lg = pt_phys.get(pt, {}).get("spd_mean", 140.0)
        pt_mov_lg = pt_phys.get(pt, {}).get("mov_mean", 35.0)
        lg_rv = tables["bat_rv"]["l1"].get(pt, 0.0)
        lg_wh = tables["whiff_given_sw"]["l1"].get(pt, 0.20)
        pitcher_stuff[f"{pid}|{pt}"] = {
            "n": n_p,
            "z_spd": float(((r["p_spd"] * n_p + 10.0 * pt_spd_lg) / (n_p + 10.0) - pt_spd_lg) / 5.0),
            "z_mov": float(((r["p_mov"] * n_p + 10.0 * pt_mov_lg) / (n_p + 10.0) - pt_mov_lg) / 10.0),
            "p_rv": float((r["p_rv_sum"] + 80.0 * lg_rv) / (n_p + 80.0)),
            "p_wh": float((r["p_wh_sum"] + 40.0 * lg_wh) / (float(r["p_sw_sum"]) + 40.0)),
            "p_iz": float((r["p_iz_sum"] + 30.0 * 0.45) / (n_p + 30.0)),
        }

    # H2H outcome shrinkage (pitcher x batter x pitch_type)
    h2h_g = d.groupby(["pitcher_id", "batter_id", "pitch_type_code"]).agg(
        n=("bat_rv", "count"),
        rv_sum=("bat_rv", "sum"),
        wh_sum=("wh", "sum"),
        sw_sum=("sw", "sum"),
    )
    h2h_out = {}
    for (pid, bid, pt), n, rv, wh, sw in h2h_g.itertuples(name=None):
        h2h_out[f"{pid}|{bid}|{pt}"] = (float(n), float(rv), float(wh), float(sw))

    return {
        "tables": tables,
        "pt_phys": pt_phys,
        "sens_lg": sens_lg,
        "sens_bat": sens_bat,
        "pitcher_stuff": pitcher_stuff,
        "h2h_out": h2h_out,
    }


def lookup_metric(tbl: dict, bid: str, pth: str, bh: str, pt: str) -> float:
    k4 = f"{bid}|{pth}|{pt}"
    if k4 in tbl["l4"]:
        return tbl["l4"][k4]
    k3 = f"{bid}|{pt}"
    if k3 in tbl["l3"]:
        return tbl["l3"][k3]
    k2 = f"{pth}|{bh}|{pt}"
    if k2 in tbl["l2"]:
        return tbl["l2"][k2]
    return tbl["l1"].get(pt, tbl["glob"])


def extract_batter_features(
    df_rows: pd.DataFrame,
    pt_col: str,
    btab: dict,
    binfo_prob_col: np.ndarray,
) -> pd.DataFrame:
    """
    Build feature matrix for BOTH intrinsic batter metrics and matchup-adjusted batter models.
    pt_col allows scoring actual pitches (pitch_type_code) OR counterfactual candidates (candidate_pitch_code).
    """
    n = len(df_rows)
    bids = df_rows["batter_id"].astype(str).to_numpy()
    pids = df_rows["pitcher_id"].astype(str).to_numpy()
    pths = df_rows["pitcher_throws"].astype(str).to_numpy()
    bhs = df_rows["batter_bats"].astype(str).to_numpy()
    pts = df_rows[pt_col].astype(str).to_numpy()

    tbls = btab["tables"]
    sens_lg = btab["sens_lg"]
    sens_bat = btab["sens_bat"]
    p_stuff = btab["pitcher_stuff"]
    h2h_out = btab["h2h_out"]
    pt_phys = btab["pt_phys"]

    cols = [
        "intr_rv", "intr_swing", "intr_whiff", "intr_iz_con", "intr_iz_rv",
        "intr_chase", "intr_ooz_whiff", "intr_ba", "intr_slg", "intr_n",
        "spd_rv_slope", "mov_rv_slope", "spd_wh_slope", "mov_wh_slope",
        "p_z_spd", "p_z_mov", "p_rv", "p_wh", "p_iz",
        "inter_spd_rv", "inter_mov_rv", "inter_spd_wh", "inter_mov_wh",
        "h2h_rv", "h2h_wh", "h2h_n",
    ]
    arr = np.zeros((n, len(cols)), dtype=np.float32)

    for i in range(n):
        bid, pid, pth, bh, pt = bids[i], pids[i], pths[i], bhs[i], pts[i]
        irv = lookup_metric(tbls["bat_rv"], bid, pth, bh, pt)
        isw = lookup_metric(tbls["swing"], bid, pth, bh, pt)
        iwh = lookup_metric(tbls["whiff_given_sw"], bid, pth, bh, pt)
        iizc = lookup_metric(tbls["iz_contact"], bid, pth, bh, pt)
        iizr = lookup_metric(tbls["iz_rv"], bid, pth, bh, pt)
        ich = lookup_metric(tbls["chase"], bid, pth, bh, pt)
        iow = lookup_metric(tbls["ooz_whiff"], bid, pth, bh, pt)
        iba = lookup_metric(tbls["exp_ba"], bid, pth, bh, pt)
        islg = lookup_metric(tbls["exp_slg"], bid, pth, bh, pt)
        in_raw = tbls["bat_rv"]["l3_n"].get(f"{bid}|{pt}", 0.0)

        fam = "FAST" if pt in FASTBALL_CODES else "BRK"
        s_rv, m_rv, s_wh, m_wh = sens_bat.get(f"{bid}|{fam}", sens_lg[fam])

        ps = p_stuff.get(f"{pid}|{pt}")
        if ps is not None:
            pz_spd, pz_mov, prv, pwh, piz = ps["z_spd"], ps["z_mov"], ps["p_rv"], ps["p_wh"], ps["p_iz"]
        else:
            pz_spd, pz_mov = 0.0, 0.0
            prv = tbls["bat_rv"]["l1"].get(pt, 0.0)
            pwh = tbls["whiff_given_sw"]["l1"].get(pt, 0.20)
            piz = 0.45

        h_tup = h2h_out.get(f"{pid}|{bid}|{pt}")
        if h_tup is not None:
            hn, hrv_s, hwh_s, hsw_s = h_tup
            h_rv = (hrv_s + 25.0 * irv) / (hn + 25.0)
            h_wh = (hwh_s + 15.0 * iwh) / (hsw_s + 15.0)
        else:
            hn, h_rv, h_wh = 0.0, irv, iwh

        arr[i] = [
            irv, isw, iwh, iizc, iizr,
            ich, iow, iba, islg, in_raw,
            s_rv, m_rv, s_wh, m_wh,
            pz_spd, pz_mov, prv, pwh, piz,
            s_rv * pz_spd, m_rv * pz_mov, s_wh * pz_spd, m_wh * pz_mov,
            h_rv, h_wh, hn,
        ]

    out = pd.DataFrame(arr, columns=cols, index=df_rows.index)
    out["binfo_prob"] = binfo_prob_col.astype(np.float32)
    out["balls"] = df_rows["balls_before"].fillna(0).to_numpy(dtype=np.float32)
    out["strikes"] = df_rows["strikes_before"].fillna(0).to_numpy(dtype=np.float32)
    out["outs"] = df_rows["outs_before"].fillna(0).to_numpy(dtype=np.float32)
    out["runners"] = (
        df_rows["on_1b"].fillna(False).astype(np.int32)
        + df_rows["on_2b"].fillna(False).astype(np.int32) * 2
        + df_rows["on_3b"].fillna(False).astype(np.int32) * 4
    ).to_numpy(dtype=np.float32)
    out["same_hand"] = df_rows["platoon_same_hand"].fillna(False).astype(np.float32).to_numpy()
    out["pt_idx"] = df_rows[pt_col].map(PT_CODE_TO_IDX).fillna(0).to_numpy(dtype=np.float32)
    out["tto"] = df_rows["times_through_order"].fillna(1).to_numpy(dtype=np.float32)
    out["is_repeat"] = df_rows[pt_col].eq(df_rows["same_pa_prev_pitch_code"]).fillna(False).astype(np.float32).to_numpy()
    return out


def train_and_evaluate_batter_models(
    df_reg: pd.DataFrame,
    df_ks: pd.DataFrame,
    cands_ks: pd.DataFrame,
    va_binfo_probs: np.ndarray,
    ks_binfo_probs: np.ndarray,
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Train BAT_INTRINSIC & BAT_MATCHUP models with chronological validation and score KS pitches + candidates."""
    print("[2/5] Training Independent Batter Expected Performance Models (BAT_INTRINSIC & BAT_MATCHUP)...")
    train_mask = (df_reg["game_date"].astype(str) <= "2026-08-31").to_numpy()
    val_mask = ~train_mask
    tr_df = df_reg.loc[train_mask]
    va_df = df_reg.loc[val_mask]

    # Build 4-fold OOF batter features on tr_df for leak-free matchup stacking
    gkf = GroupKFold(n_splits=4)
    tr_dummy_prob = np.full(len(tr_df), 0.25, dtype=np.float32)
    oof_bfeats = []
    for _, (f_tr, f_va) in enumerate(gkf.split(tr_df, groups=tr_df["game_id"])):
        bt = fit_batter_intrinsic_tables(tr_df.iloc[f_tr])
        oof_bfeats.append(extract_batter_features(tr_df.iloc[f_va], "pitch_type_code", bt, tr_dummy_prob[f_va]))
    X_tr = pd.concat(oof_bfeats).loc[tr_df.index]

    bt_tr = fit_batter_intrinsic_tables(tr_df)
    va_actual_prob = va_binfo_probs[np.arange(len(va_df)), va_df["pt_idx"].to_numpy()]
    X_va = extract_batter_features(va_df, "pitch_type_code", bt_tr, va_actual_prob)

    feat_cols = [c for c in X_tr.columns if c not in ("intr_n", "h2h_n", "binfo_prob")]
    # Note: Keep binfo_prob out of BAT_MATCHUP core RV/Whiff model so that BAT_MATCHUP stays cleanly
    # separated from X-axis (predictability) in the scatter plot! That avoids circularity!

    # Targets from BATTER perspective (+pitch_rv = batter favorable)
    y_tr_rv = tr_df["pitch_rv"].to_numpy(dtype=np.float64)
    y_va_rv = va_df["pitch_rv"].to_numpy(dtype=np.float64)
    y_tr_sw = tr_df["is_swing"].fillna(False).astype(np.int32).to_numpy()
    y_va_sw = va_df["is_swing"].fillna(False).astype(np.int32).to_numpy()
    sw_tr_mask = y_tr_sw == 1
    sw_va_mask = y_va_sw == 1
    y_tr_wh = tr_df.loc[sw_tr_mask, "is_whiff"].fillna(False).astype(np.int32).to_numpy()
    y_va_wh = va_df.loc[sw_va_mask, "is_whiff"].fillna(False).astype(np.int32).to_numpy()

    # Model 1: BAT_MATCHUP RV (Ridge on standardized features to avoid single-pitch RV overfitting!)
    mu_f = X_tr[feat_cols].mean()
    sd_f = X_tr[feat_cols].std().replace(0, 1.0)
    X_tr_z = ((X_tr[feat_cols] - mu_f) / sd_f).fillna(0.0).to_numpy(dtype=np.float32)
    X_va_z = ((X_va[feat_cols] - mu_f) / sd_f).fillna(0.0).to_numpy(dtype=np.float32)

    m_rv = Ridge(alpha=5000.0).fit(X_tr_z, y_tr_rv)
    va_pred_rv_matchup = m_rv.predict(X_va_z)
    va_pred_rv_intr = X_va["intr_rv"].to_numpy(dtype=np.float64)

    # Model 2: BAT_MATCHUP Swing & Whiff|Swing (LightGBM)
    m_sw = lgb.LGBMClassifier(
        n_estimators=180, learning_rate=0.04, num_leaves=23, min_child_samples=80,
        subsample=0.8, colsample_bytree=0.8, reg_lambda=5.0, random_state=42, n_jobs=4, verbose=-1
    )
    m_sw.fit(X_tr[feat_cols], y_tr_sw)
    va_pred_sw_matchup = m_sw.predict_proba(X_va[feat_cols])[:, 1]
    va_pred_sw_intr = X_va["intr_swing"].to_numpy(dtype=np.float64)

    m_wh = lgb.LGBMClassifier(
        n_estimators=180, learning_rate=0.04, num_leaves=23, min_child_samples=60,
        subsample=0.8, colsample_bytree=0.8, reg_lambda=5.0, random_state=42, n_jobs=4, verbose=-1
    )
    m_wh.fit(X_tr.loc[sw_tr_mask, feat_cols], y_tr_wh)
    va_pred_wh_matchup = m_wh.predict_proba(X_va.loc[sw_va_mask, feat_cols])[:, 1]
    va_pred_wh_intr = X_va.loc[sw_va_mask, "intr_whiff"].to_numpy(dtype=np.float64)

    val_metrics = {
        "val_n": int(len(va_df)),
        "val_swings": int(sw_va_mask.sum()),
        "bat_intrinsic": {
            "label": "타자 고유 대응 능력 (BAT_INTRINSIC · 상대 투수 미반영)",
            "rv_rmse": round(float(np.sqrt(mean_squared_error(y_va_rv, va_pred_rv_intr))), 5),
            "rv_mae": round(float(mean_absolute_error(y_va_rv, va_pred_rv_intr)), 5),
            "swing_auc": round(float(roc_auc_score(y_va_sw, va_pred_sw_intr)), 4),
            "whiff_auc": round(float(roc_auc_score(y_va_wh, va_pred_wh_intr)), 4),
            "whiff_ece": compute_binary_ece(y_va_wh, va_pred_wh_intr),
        },
        "bat_matchup": {
            "label": "상대 투수 고려 타자 기대성과 (BAT_MATCHUP · 투수 구속·무브먼트·상대전적 반영)",
            "rv_rmse": round(float(np.sqrt(mean_squared_error(y_va_rv, va_pred_rv_matchup))), 5),
            "rv_mae": round(float(mean_absolute_error(y_va_rv, va_pred_rv_matchup)), 5),
            "swing_auc": round(float(roc_auc_score(y_va_sw, va_pred_sw_matchup)), 4),
            "whiff_auc": round(float(roc_auc_score(y_va_wh, va_pred_wh_matchup)), 4),
            "whiff_ece": compute_binary_ece(y_va_wh, va_pred_wh_matchup),
        },
    }
    print(
        f"      BAT_INTRINSIC Val720: RV RMSE={val_metrics['bat_intrinsic']['rv_rmse']}, "
        f"Swing AUC={val_metrics['bat_intrinsic']['swing_auc']}, Whiff AUC={val_metrics['bat_intrinsic']['whiff_auc']}"
    )
    print(
        f"      BAT_MATCHUP   Val720: RV RMSE={val_metrics['bat_matchup']['rv_rmse']}, "
        f"Swing AUC={val_metrics['bat_matchup']['swing_auc']}, Whiff AUC={val_metrics['bat_matchup']['whiff_auc']}"
    )

    # Refit on full 720G (4-fold OOF) and score KS actual pitches + all 8,836 KS candidates!
    del X_tr, X_va, oof_bfeats
    gc.collect()

    full_dummy_prob = np.full(len(df_reg), 0.25, dtype=np.float32)
    oof_full = []
    for _, (f_tr, f_va) in enumerate(gkf.split(df_reg, groups=df_reg["game_id"])):
        bt = fit_batter_intrinsic_tables(df_reg.iloc[f_tr])
        oof_full.append(extract_batter_features(df_reg.iloc[f_va], "pitch_type_code", bt, full_dummy_prob[f_va]))
    X_full = pd.concat(oof_full).loc[df_reg.index]
    y_full_rv = df_reg["pitch_rv"].to_numpy(dtype=np.float64)
    y_full_sw = df_reg["is_swing"].fillna(False).astype(np.int32).to_numpy()
    sw_full_mask = y_full_sw == 1
    y_full_wh = df_reg.loc[sw_full_mask, "is_whiff"].fillna(False).astype(np.int32).to_numpy()

    mu_full = X_full[feat_cols].mean()
    sd_full = X_full[feat_cols].std().replace(0, 1.0)
    X_full_z = ((X_full[feat_cols] - mu_full) / sd_full).fillna(0.0).to_numpy(dtype=np.float32)

    m_rv_full = Ridge(alpha=5000.0).fit(X_full_z, y_full_rv)
    m_sw_full = lgb.LGBMClassifier(
        n_estimators=180, learning_rate=0.04, num_leaves=23, min_child_samples=80,
        subsample=0.8, colsample_bytree=0.8, reg_lambda=5.0, random_state=42, n_jobs=4, verbose=-1
    ).fit(X_full[feat_cols], y_full_sw)
    m_wh_full = lgb.LGBMClassifier(
        n_estimators=180, learning_rate=0.04, num_leaves=23, min_child_samples=60,
        subsample=0.8, colsample_bytree=0.8, reg_lambda=5.0, random_state=42, n_jobs=4, verbose=-1
    ).fit(X_full.loc[sw_full_mask, feat_cols], y_full_wh)

    bt_full = fit_batter_intrinsic_tables(df_reg)
    del X_full, oof_full
    gc.collect()

    # Score all 8,836 KS candidates!
    # Merge necessary pitch context onto cands_ks
    ctx_cols = [
        "raw_record_id", "pitcher_id", "batter_id", "pitcher_throws", "batter_bats",
        "balls_before", "strikes_before", "outs_before", "on_1b", "on_2b", "on_3b",
        "platoon_same_hand", "times_through_order", "same_pa_prev_pitch_code",
    ]
    c_merged = cands_ks.merge(df_ks[ctx_cols], on="raw_record_id", how="left")

    # Map B_INFO probabilities onto candidate repertoire and renormalize per raw_record_id to sum=100%
    rid_to_ks_idx = {rid: idx for idx, rid in enumerate(df_ks["raw_record_id"].tolist())}
    raw_c_prob = np.zeros(len(c_merged), dtype=np.float64)
    for i, (rid, code) in enumerate(zip(c_merged["raw_record_id"].tolist(), c_merged["candidate_pitch_code"].tolist())):
        ki = rid_to_ks_idx[rid]
        ci = PT_CODE_TO_IDX.get(code, 0)
        raw_c_prob[i] = float(ks_binfo_probs[ki, ci])
    c_merged["_raw_binfo"] = raw_c_prob
    grp_sum = c_merged.groupby("raw_record_id")["_raw_binfo"].transform("sum").clip(lower=1e-9)
    c_merged["v5_binfo_prob"] = (c_merged["_raw_binfo"] / grp_sum).astype(np.float64)
    c_merged["v5_binfo_prob_pct"] = (c_merged["v5_binfo_prob"] * 100.0).round(2)
    c_merged["v5_binfo_rank"] = c_merged.groupby("raw_record_id")["v5_binfo_prob"].rank(ascending=False, method="first").astype(int)

    X_c = extract_batter_features(c_merged, "candidate_pitch_code", bt_full, c_merged["v5_binfo_prob"].to_numpy())
    X_c_z = ((X_c[feat_cols] - mu_full) / sd_full).fillna(0.0).to_numpy(dtype=np.float32)

    c_merged["v5_bat_intrinsic_rv"] = np.round(X_c["intr_rv"].to_numpy(dtype=np.float64), 5)
    c_merged["v5_bat_intrinsic_swing_pct"] = np.round(X_c["intr_swing"].to_numpy(dtype=np.float64) * 100.0, 1)
    c_merged["v5_bat_intrinsic_whiff_pct"] = np.round(X_c["intr_whiff"].to_numpy(dtype=np.float64) * 100.0, 1)
    c_merged["v5_bat_iz_contact_pct"] = np.round(X_c["intr_iz_con"].to_numpy(dtype=np.float64) * 100.0, 1)
    c_merged["v5_bat_chase_pct"] = np.round(X_c["intr_chase"].to_numpy(dtype=np.float64) * 100.0, 1)
    c_merged["v5_bat_exp_ba"] = np.round(X_c["intr_ba"].to_numpy(dtype=np.float64), 3)
    c_merged["v5_bat_exp_slg"] = np.round(X_c["intr_slg"].to_numpy(dtype=np.float64), 3)
    c_merged["v5_bat_spd_rv_slope"] = np.round(X_c["spd_rv_slope"].to_numpy(dtype=np.float64), 4)
    c_merged["v5_bat_mov_rv_slope"] = np.round(X_c["mov_rv_slope"].to_numpy(dtype=np.float64), 4)

    c_merged["v5_bat_matchup_rv"] = np.round(m_rv_full.predict(X_c_z), 5)
    c_merged["v5_bat_matchup_swing_pct"] = np.round(m_sw_full.predict_proba(X_c[feat_cols])[:, 1] * 100.0, 1)
    c_merged["v5_bat_matchup_whiff_pct"] = np.round(m_wh_full.predict_proba(X_c[feat_cols])[:, 1] * 100.0, 1)

    # Non-identity audit: verify BAT_INTRINSIC & BAT_MATCHUP != -pitcher_exp_rv!
    # Note: in cands_ks, c_exp_rv is pitcher-favorable negative, so +c_exp_rv is also batter-favorable direction!
    c_rv_pitcher_sign = c_merged["c_exp_rv"].to_numpy(dtype=np.float64)
    intr_rv_arr = c_merged["v5_bat_intrinsic_rv"].to_numpy(dtype=np.float64)
    match_rv_arr = c_merged["v5_bat_matchup_rv"].to_numpy(dtype=np.float64)
    val_metrics["non_identity_audit"] = {
        "corr_intrinsic_vs_pitcher_rv": round(float(np.corrcoef(intr_rv_arr, c_rv_pitcher_sign)[0, 1]), 4),
        "corr_matchup_vs_pitcher_rv": round(float(np.corrcoef(match_rv_arr, c_rv_pitcher_sign)[0, 1]), 4),
        "corr_intrinsic_vs_matchup": round(float(np.corrcoef(intr_rv_arr, match_rv_arr)[0, 1]), 4),
        "mad_intrinsic_vs_pitcher_rv": round(float(np.mean(np.abs(intr_rv_arr - c_rv_pitcher_sign))), 5),
        "mad_matchup_vs_pitcher_rv": round(float(np.mean(np.abs(match_rv_arr - c_rv_pitcher_sign))), 5),
        "note": "두 타자 모형은 정규시즌 관측값으로 별도 학습했다. 모든 RV는 양수가 타자 유리다. 예측값의 상관만으로 독립성이 입증되지는 않는다.",
    }
    print(f"      Non-identity audit: corr(INTRINSIC, pitcher_rv)={val_metrics['non_identity_audit']['corr_intrinsic_vs_pitcher_rv']}, corr(MATCHUP, pitcher_rv)={val_metrics['non_identity_audit']['corr_matchup_vs_pitcher_rv']}")

    # Extract actual-pitch rows from c_merged back to df_ks!
    # Also compute repertoire entropy & top1 prob per raw_record_id
    ent_ser = c_merged.groupby("raw_record_id")["v5_binfo_prob"].apply(
        lambda s: float(-np.sum(np.clip(s.to_numpy(), 1e-9, 1.0) * np.log(np.clip(s.to_numpy(), 1e-9, 1.0))))
    )
    top1_df = c_merged[c_merged["v5_binfo_rank"] == 1][["raw_record_id", "candidate_pitch_code", "v5_binfo_prob"]].rename(
        columns={"candidate_pitch_code": "v5_binfo_top1_code", "v5_binfo_prob": "v5_binfo_top1_prob"}
    )
    act_c = c_merged[c_merged["is_actual"].fillna(False).astype(bool)].copy()
    act_c["v5_binfo_surprise"] = np.round(-np.log(np.clip(act_c["v5_binfo_prob"].to_numpy(), 1e-6, 1.0)), 4)
    act_c = act_c.merge(top1_df, on="raw_record_id", how="left")
    act_c["v5_binfo_entropy"] = act_c["raw_record_id"].map(ent_ser).round(4)
    act_c["v5_binfo_prob_gap"] = np.round(act_c["v5_binfo_top1_prob"] - act_c["v5_binfo_prob"], 4)

    ks_attach_cols = [
        "raw_record_id", "v5_binfo_prob", "v5_binfo_prob_pct", "v5_binfo_rank",
        "v5_binfo_surprise", "v5_binfo_top1_code", "v5_binfo_top1_prob", "v5_binfo_entropy", "v5_binfo_prob_gap",
        "v5_bat_intrinsic_rv", "v5_bat_intrinsic_swing_pct", "v5_bat_intrinsic_whiff_pct",
        "v5_bat_iz_contact_pct", "v5_bat_chase_pct", "v5_bat_exp_ba", "v5_bat_exp_slg",
        "v5_bat_spd_rv_slope", "v5_bat_mov_rv_slope",
        "v5_bat_matchup_rv", "v5_bat_matchup_swing_pct", "v5_bat_matchup_whiff_pct",
    ]
    ks_out = df_ks.drop(columns=[c for c in ks_attach_cols if c != "raw_record_id" and c in df_ks.columns], errors="ignore")
    ks_out = ks_out.merge(act_c[ks_attach_cols], on="raw_record_id", how="left")

    # Keep clean new columns for cands_ks
    cand_new_cols = [
        "v5_binfo_prob", "v5_binfo_prob_pct", "v5_binfo_rank",
        "v5_bat_intrinsic_rv", "v5_bat_intrinsic_swing_pct", "v5_bat_intrinsic_whiff_pct",
        "v5_bat_iz_contact_pct", "v5_bat_chase_pct", "v5_bat_exp_ba", "v5_bat_exp_slg",
        "v5_bat_spd_rv_slope", "v5_bat_mov_rv_slope",
        "v5_bat_matchup_rv", "v5_bat_matchup_swing_pct", "v5_bat_matchup_whiff_pct",
    ]
    cands_out = cands_ks.drop(columns=[c for c in cand_new_cols if c in cands_ks.columns], errors="ignore").copy()
    for c in cand_new_cols:
        cands_out[c] = c_merged[c].to_numpy()

    return ks_out, cands_out, val_metrics


# ==============================================================================
# PART 3: PREDICTION ACCURACY & PITCH-TYPE DIFFICULTY DECONFOUNDING (SECTION 4)
# ==============================================================================
def run_batter_prediction_analysis(ks: pd.DataFrame) -> dict:
    print("[3/5] Running Batter Prediction Rank Outcomes & Pitch-Type Difficulty Deconfounding...")
    d = ks.copy()
    d["is_unexpected"] = (d["v5_binfo_rank"] >= 2).astype(np.float64)
    d["is_rank3plus"] = (d["v5_binfo_rank"] >= 3).astype(np.float64)
    d["is_very_low"] = (d["v5_binfo_prob"] < 0.10).astype(np.float64)
    d["is_whiff_num"] = d["is_whiff"].fillna(False).astype(np.float64)
    d["is_swing_num"] = d["is_swing"].fillna(False).astype(np.float64)
    d["binfo_prob_10pp"] = d["v5_binfo_prob"] * 10.0  # per +10%p probability
    d["fam"] = np.where(d["pitch_type_code"].isin(FASTBALL_CODES), "FAST", "BRK")

    # Mutually exclusive rank partition (sums to 1,592)
    rank_groups = [
        summarize_pitch_group(d[d["v5_binfo_rank"] == 1], "예상 1순위 구종", "rank1"),
        summarize_pitch_group(d[d["v5_binfo_rank"] == 2], "예상 2순위 구종", "rank2"),
        summarize_pitch_group(d[d["v5_binfo_rank"] >= 3], "예상 3순위 이하 구종", "rank3plus"),
    ]
    assert sum(g["n"] for g in rank_groups) == 1592
    # Extreme low-prob subset (<10%, explicitly labeled as subset)
    very_low_subset = summarize_pitch_group(d[d["v5_binfo_prob"] < 0.10], "예상 확률 매우 낮음 (<10%, 부분집합)", "prob_lt10")

    # Within pitch-family stratification (Separates Fastball vs Breaking Ball!)
    by_family = {}
    for fam_key, fam_label in [("FAST", "직구 계열 (직구·투심·커터)"), ("BRK", "변화구 계열 (슬라이더·스위퍼·커브·체인지업·포크)")]:
        sub = d[d["fam"] == fam_key]
        by_family[fam_key] = {
            "label": fam_label,
            "n": int(len(sub)),
            "groups": [
                summarize_pitch_group(sub[sub["v5_binfo_rank"] == 1], "예상 1순위", "rank1"),
                summarize_pitch_group(sub[sub["v5_binfo_rank"] == 2], "예상 2순위", "rank2"),
                summarize_pitch_group(sub[sub["v5_binfo_rank"] >= 3], "예상 3순위 이하", "rank3plus"),
            ],
        }

    # Progressive FE OLS: Deconfounding Pitch-Type Difficulty vs Predictability
    sw_df = d[d["is_swing"].fillna(False).astype(bool)].copy()
    deconfounding = {}
    for out_key, out_label, frame, y_col in [
        ("whiff_given_swing", "헛스윙 확률 (스윙 기준)", sw_df, "is_whiff_num"),
        ("swing_rate", "스윙 확률 (전체 투구)", d, "is_swing_num"),
        ("actual_rv", "실제 투구 RV (음수=투수 유리)", d, "pitch_rv"),
    ]:
        # Using both binary is_unexpected (rank>=2 vs rank==1) and continuous binfo_prob_10pp (per +10%p)
        u_bin = run_clustered_ols(frame, y_col, ["is_unexpected"], [], "is_unexpected")
        pt_bin = run_clustered_ols(frame, y_col, ["is_unexpected"], ["pitch_type_code"], "is_unexpected")
        full_bin = run_clustered_ols(
            frame, y_col, ["is_unexpected", "outs_before", "inning"],
            ["pitch_type_code", "pitcher_id", "batter_id", "count_before", "base_state"], "is_unexpected"
        )
        u_cont = run_clustered_ols(frame, y_col, ["binfo_prob_10pp"], [], "binfo_prob_10pp")
        pt_cont = run_clustered_ols(frame, y_col, ["binfo_prob_10pp"], ["pitch_type_code"], "binfo_prob_10pp")
        full_cont = run_clustered_ols(
            frame, y_col, ["binfo_prob_10pp", "outs_before", "inning"],
            ["pitch_type_code", "pitcher_id", "batter_id", "count_before", "base_state"], "binfo_prob_10pp"
        )
        # Compute % attenuation from U -> PT (how much is pitch-type difficulty?)
        atten_pct = None
        if u_bin.get("coef") and abs(u_bin["coef"]) > 1e-6 and pt_bin.get("coef") is not None:
            atten_pct = round(100.0 * (1.0 - pt_bin["coef"] / u_bin["coef"]), 1)
        deconfounding[out_key] = {
            "label": out_label,
            "unexpected_vs_top1": {
                "step1_uncontrolled": u_bin,
                "step2_plus_pitch_type": pt_bin,
                "step3_full_controlled": full_bin,
                "pitch_type_attenuation_pct": atten_pct,
            },
            "continuous_per_10pp_prob": {
                "step1_uncontrolled": u_cont,
                "step2_plus_pitch_type": pt_cont,
                "step3_full_controlled": full_cont,
            },
        }

    return {
        "rank_groups": rank_groups,
        "very_low_subset": very_low_subset,
        "by_pitch_family": by_family,
        "deconfounding_ols": deconfounding,
        "interpretation_note": "무통제(Step 1) 대비 구종 고정효과(Step 2)와 투수·타자·구종·카운트 완전 통제(Step 3)의 계수 변화를 비교하여, '변화구 자체의 난이도 효과'와 '동일 구종 내 예측 가능성 효과'를 분리합니다.",
    }


# ==============================================================================
# PART 4: INFORMATION DUEL 2x2 + CONTINUOUS + H1~H4 HYPOTHESES (SECTION 5)
# ==============================================================================
def run_information_duel_analysis(ks: pd.DataFrame, va_reg: pd.DataFrame, va_binfo_probs: np.ndarray) -> dict:
    print("[4/5] Running Information Duel 2x2 Matrix, Continuous Interaction & H1-H4 Hypothesis Tests...")
    d = ks.copy()
    d["is_data"] = d["v3_is_top1_match"].fillna(False).astype(bool)
    d["is_intuition"] = (~d["is_data"]).astype(np.float64)
    d["is_high_pred"] = (d["v5_binfo_rank"] == 1)
    d["is_low_pred"] = ~d["is_high_pred"]
    d["binfo_prob_10pp"] = d["v5_binfo_prob"] * 10.0
    d["intu_x_prob"] = d["is_intuition"] * d["binfo_prob_10pp"]
    d["is_whiff_num"] = d["is_whiff"].fillna(False).astype(np.float64)
    d["is_swing_num"] = d["is_swing"].fillna(False).astype(np.float64)

    # 1. Primary 2x2 Matrix (DATA/INTUITION x Expected Top-1 / Unexpected Rank 2+)
    quads = [
        summarize_pitch_group(d[d["is_data"] & d["is_high_pred"]], "DATA × 고예측 (예상 1순위)", "DATA_HIGH"),
        summarize_pitch_group(d[d["is_data"] & d["is_low_pred"]], "DATA × 저예측 (예상 밖 2순위+)", "DATA_LOW"),
        summarize_pitch_group(d[(~d["is_data"]) & d["is_high_pred"]], "INTUITION × 고예측 (예상 1순위)", "INTU_HIGH"),
        summarize_pitch_group(d[(~d["is_data"]) & d["is_low_pred"]], "INTUITION × 저예측 (예상 밖 2순위+)", "INTU_LOW"),
    ]
    assert sum(q["n"] for q in quads) == 1592

    # Sensitivity check: Median probability split
    med_p = float(d["v5_binfo_prob"].median())
    quads_med = [
        summarize_pitch_group(d[d["is_data"] & (d["v5_binfo_prob"] >= med_p)], f"DATA × 확률 ≥ 중앙값({med_p*100:.1f}%)", "DATA_GE_MED"),
        summarize_pitch_group(d[d["is_data"] & (d["v5_binfo_prob"] < med_p)], f"DATA × 확률 < 중앙값({med_p*100:.1f}%)", "DATA_LT_MED"),
        summarize_pitch_group(d[(~d["is_data"]) & (d["v5_binfo_prob"] >= med_p)], f"INTUITION × 확률 ≥ 중앙값({med_p*100:.1f}%)", "INTU_GE_MED"),
        summarize_pitch_group(d[(~d["is_data"]) & (d["v5_binfo_prob"] < med_p)], f"INTUITION × 확률 < 중앙값({med_p*100:.1f}%)", "INTU_LT_MED"),
    ]

    # 2. Continuous binned curve: DATA vs INTUITION across probability bins
    prob_bins = [
        ("<15%", 0.0, 0.15),
        ("15~30%", 0.15, 0.30),
        ("30~45%", 0.30, 0.45),
        ("45%+", 0.45, 1.01),
    ]
    continuous_curve = []
    for blab, lo, hi in prob_bins:
        sub_b = d[(d["v5_binfo_prob"] >= lo) & (d["v5_binfo_prob"] < hi)]
        sd = summarize_pitch_group(sub_b[sub_b["is_data"]], f"DATA {blab}")
        si = summarize_pitch_group(sub_b[~sub_b["is_data"]], f"INTU {blab}")
        continuous_curve.append({
            "bin": blab,
            "data_n": sd["n"],
            "data_rv": sd.get("actual_rv"),
            "data_whiff_pct": sd.get("whiff_rate", {}).get("pct") if sd["n"] else None,
            "intu_n": si["n"],
            "intu_rv": si.get("actual_rv"),
            "intu_whiff_pct": si.get("whiff_rate", {}).get("pct") if si["n"] else None,
        })

    # Continuous interaction OLS (full controlled)
    inter_rv = run_clustered_ols(
        d, "pitch_rv", ["is_intuition", "binfo_prob_10pp", "intu_x_prob", "outs_before", "inning"],
        ["pitch_type_code", "pitcher_id", "batter_id", "count_before", "base_state"], "intu_x_prob"
    )
    sw_d = d[d["is_swing"].fillna(False).astype(bool)].copy()
    inter_wh = run_clustered_ols(
        sw_d, "is_whiff_num", ["is_intuition", "binfo_prob_10pp", "intu_x_prob", "outs_before", "inning"],
        ["pitch_type_code", "pitcher_id", "batter_id", "count_before", "base_state"], "intu_x_prob"
    )

    # ---- HYPOTHESIS H1: Within DATA pitches, does higher predictability hurt performance? ----
    d_data = d[d["is_data"]].copy()
    d_data["is_high_num"] = d_data["is_high_pred"].astype(np.float64)
    h1_rv_raw = run_clustered_ols(d_data, "pitch_rv", ["binfo_prob_10pp"], [], "binfo_prob_10pp")
    h1_rv_ctrl = run_clustered_ols(
        d_data, "pitch_rv", ["binfo_prob_10pp", "outs_before", "inning"],
        ["pitch_type_code", "pitcher_id", "count_before"], "binfo_prob_10pp"
    )
    d_data_sw = d_data[d_data["is_swing"].fillna(False).astype(bool)].copy()
    h1_wh_raw = run_clustered_ols(d_data_sw, "is_whiff_num", ["binfo_prob_10pp"], [], "binfo_prob_10pp")
    h1_wh_ctrl = run_clustered_ols(
        d_data_sw, "is_whiff_num", ["binfo_prob_10pp", "outs_before", "inning"],
        ["pitch_type_code", "pitcher_id", "count_before"], "binfo_prob_10pp"
    )
    q_dh, q_dl = quads[0], quads[1]
    h1_verdict = "지지됨" if (h1_rv_ctrl.get("p_pa") is not None and h1_rv_ctrl["p_pa"] < 0.05 and h1_rv_ctrl["coef"] > 0) else (
        "방향성 일치 · 통계적 유의성 부족 (미확정)" if (q_dh["actual_rv"] > q_dl["actual_rv"]) else "가설 미지지"
    )

    # ---- HYPOTHESIS H2: Is INTUITION's advantage related to low batter predictability? ----
    d_intu = d[~d["is_data"]].copy()
    h2_rv_raw = run_clustered_ols(d_intu, "pitch_rv", ["binfo_prob_10pp"], [], "binfo_prob_10pp")
    h2_rv_ctrl = run_clustered_ols(
        d_intu, "pitch_rv", ["binfo_prob_10pp", "outs_before", "inning"],
        ["pitch_type_code", "pitcher_id", "count_before"], "binfo_prob_10pp"
    )
    # Mediation check: INTUITION RV residual coefficient BEFORE vs AFTER controlling for binfo_prob
    med_before = run_clustered_ols(
        d, "model_c_rv_residual", ["is_intuition", "outs_before", "inning"],
        ["pitcher_id", "count_before", "base_state"], "is_intuition"
    )
    med_after = run_clustered_ols(
        d, "model_c_rv_residual", ["is_intuition", "binfo_prob_10pp", "outs_before", "inning"],
        ["pitcher_id", "count_before", "base_state"], "is_intuition"
    )
    # Also Rank-2 breakdown by predictability
    r2_df = d[d["v3_actual_rank"] == 2]
    r2_high = summarize_pitch_group(r2_df[r2_df["is_high_pred"]], "2순위 × 고예측 (예상 1순위)")
    r2_low = summarize_pitch_group(r2_df[r2_df["is_low_pred"]], "2순위 × 저예측 (예상 밖)")

    q_ih, q_il = quads[2], quads[3]
    h2_verdict = "지지됨" if (h2_rv_ctrl.get("p_pa") is not None and h2_rv_ctrl["p_pa"] < 0.05 and h2_rv_ctrl["coef"] > 0) else (
        "부분적 방향성 · 통계적 유의성 부족 (매개 효과 제한적)" if (q_il["actual_rv"] < q_ih["actual_rv"]) else "가설 미지지 (낮은 예측성 단독으로 설명되지 않음)"
    )

    # ---- HYPOTHESIS H3: Do specific catchers create less predictable sequences? ----
    # Attach B_INFO probs to Val 720G for large-sample catcher comparison!
    va = va_reg.copy()
    va_idx = va["pt_idx"].to_numpy()
    va["v5_binfo_prob"] = va_binfo_probs[np.arange(len(va)), va_idx]
    va["v5_binfo_top1_hit"] = (va_binfo_probs.argmax(axis=1) == va_idx).astype(np.float64)
    va["v5_binfo_surprise"] = -np.log(np.clip(va["v5_binfo_prob"].to_numpy(), 1e-6, 1.0))
    va["v5_binfo_entropy"] = -np.sum(np.clip(va_binfo_probs, 1e-9, 1.0) * np.log(np.clip(va_binfo_probs, 1e-9, 1.0)), axis=1)

    ks_cids = d["catcher_id"].astype(str).unique().tolist()
    catcher_unpred_rows = []
    for cid in ks_cids:
        sub_ks = d[d["catcher_id"].astype(str) == cid]
        sub_va = va[va["catcher_id"].astype(str) == cid]
        catcher_unpred_rows.append({
            "catcher_id": cid,
            "catcher_name": str(sub_ks["catcher_name"].iloc[0]),
            "team": str(sub_ks["fielding_team"].iloc[0]),
            "ks_n": int(len(sub_ks)),
            "ks_mean_prob_pct": round(float(sub_ks["v5_binfo_prob"].mean()) * 100.0, 1),
            "ks_top1_hit_pct": round(float((sub_ks["v5_binfo_rank"] == 1).mean()) * 100.0, 1),
            "ks_mean_surprise": round(float(sub_ks["v5_binfo_surprise"].mean()), 3),
            "ks_mean_entropy": round(float(sub_ks["v5_binfo_entropy"].mean()), 3),
            "val720_n": int(len(sub_va)),
            "val720_mean_prob_pct": round(float(sub_va["v5_binfo_prob"].mean()) * 100.0, 1) if len(sub_va) else None,
            "val720_top1_hit_pct": round(float(sub_va["v5_binfo_top1_hit"].mean()) * 100.0, 1) if len(sub_va) else None,
            "val720_mean_surprise": round(float(sub_va["v5_binfo_surprise"].mean()), 3) if len(sub_va) else None,
        })
    catcher_unpred_rows.sort(key=lambda r: r["ks_mean_surprise"], reverse=True)

    # Same-pitcher + count controlled within-team OLS on KS & Val720 for Surprise
    h3_within = {}
    for tm, c_primary, c_backup, label_ks in [
        ("SS", "74540", "69442", "강민호 vs 김도환 (삼성, 동일 투수·카운트 통제)"),
        ("KT", "63722", "68089", "한승택 vs 조대현 (KT, 동일 투수·카운트 통제)"),
    ]:
        sub_k = d[(d["fielding_team"] == tm) & (d["catcher_id"].astype(str).isin([c_primary, c_backup]))].copy()
        sub_k["is_primary"] = (sub_k["catcher_id"].astype(str) == c_primary).astype(np.float64)
        ols_k = run_clustered_ols(sub_k, "v5_binfo_surprise", ["is_primary"], ["pitcher_id", "count_before"], "is_primary")

        sub_v = va[(va["fielding_team"] == tm) & (va["catcher_id"].astype(str).isin([c_primary, c_backup]))].copy()
        sub_v["is_primary"] = (sub_v["catcher_id"].astype(str) == c_primary).astype(np.float64)
        ols_v = run_clustered_ols(sub_v, "v5_binfo_surprise", ["is_primary"], ["pitcher_id", "count_before"], "is_primary") if len(sub_v) >= 40 and sub_v["is_primary"].nunique() == 2 else {"n": int(len(sub_v)), "coef": None, "p_pa": None}
        h3_within[tm] = {"label": label_ks, "ks_ols": ols_k, "val720_ols": ols_v}

    h3_sig = any(
        (v["ks_ols"].get("p_pa") is not None and v["ks_ols"]["p_pa"] < 0.05)
        or (v["val720_ols"].get("p_pa") is not None and v["val720_ols"]["p_pa"] < 0.05)
        for v in h3_within.values()
    )
    h3_verdict = "부분 지지 (동일 투수 통제 후 일부 유의)" if h3_sig else "단순 차이는 존재하나 동일 투수 통제 시 유의성 부족 (투수 레퍼토리 교란 비중 큼)"

    # ---- HYPOTHESIS H4: Batter-level differences in handling unexpected pitches ----
    # Evaluate KS batters (min 10 unexpected pitches) + Val 720G large-sample resilience!
    va["is_unexpected"] = (va["v5_binfo_top1_hit"] < 0.5)
    va_bat_unexp = va[va["is_unexpected"]].groupby("batter_id").agg(
        val_unexp_n=("pitch_rv", "count"),
        val_unexp_rv=("pitch_rv", "mean"),
        val_unexp_wh=("is_whiff", "sum"),
        val_unexp_sw=("is_swing", "sum"),
    )
    va_bat_exp = va[~va["is_unexpected"]].groupby("batter_id").agg(
        val_exp_n=("pitch_rv", "count"),
        val_exp_rv=("pitch_rv", "mean"),
        val_exp_wh=("is_whiff", "sum"),
        val_exp_sw=("is_swing", "sum"),
    )

    # League baseline unexpected RV in Val720 for shrinkage
    lg_unexp_rv = float(va.loc[va["is_unexpected"], "pitch_rv"].mean())
    lg_exp_rv = float(va.loc[~va["is_unexpected"], "pitch_rv"].mean())

    batter_rows = []
    for bid, grp in d.groupby("batter_id"):
        bid_s = str(bid)
        unexp = grp[grp["v5_binfo_rank"] >= 2]
        exp = grp[grp["v5_binfo_rank"] == 1]
        if len(unexp) < 10:
            continue
        g_u = summarize_pitch_group(unexp, "unexpected")
        g_e = summarize_pitch_group(exp, "expected")
        # Val720 reference
        vn_u = int(va_bat_unexp.loc[bid, "val_unexp_n"]) if bid in va_bat_unexp.index else 0
        vrv_u = float(va_bat_unexp.loc[bid, "val_unexp_rv"]) if bid in va_bat_unexp.index else None
        vwh_u = round(100.0 * float(va_bat_unexp.loc[bid, "val_unexp_wh"]) / max(float(va_bat_unexp.loc[bid, "val_unexp_sw"]), 1.0), 1) if bid in va_bat_unexp.index and va_bat_unexp.loc[bid, "val_unexp_sw"] > 0 else None
        vrv_e = float(va_bat_exp.loc[bid, "val_exp_rv"]) if bid in va_bat_exp.index else None
        # Empirical Bayes shrunk unexpected resilience (Batter perspective: +RV is batter-favorable!)
        shrunk_val_unexp_rv = round((vn_u * vrv_u + 80.0 * lg_unexp_rv) / (vn_u + 80.0), 4) if vrv_u is not None else round(lg_unexp_rv, 4)
        batter_rows.append({
            "batter_id": bid_s,
            "batter_name": str(grp["batter_name"].iloc[0]),
            "team": str(grp["batting_team"].iloc[0]),
            "batter_bats": str(grp["batter_bats"].iloc[0]),
            "ks_total_n": int(len(grp)),
            "ks_exp_n": g_e["n"],
            "ks_exp_whiff_pct": g_e["whiff_rate"]["pct"],
            "ks_exp_rv": g_e["actual_rv"],
            "ks_unexp_n": g_u["n"],
            "ks_unexp_swing_pct": g_u["swing_rate"]["pct"],
            "ks_unexp_whiff_pct": g_u["whiff_rate"]["pct"],
            "ks_unexp_whiff_num": g_u["whiff_rate"]["num"],
            "ks_unexp_whiff_den": g_u["whiff_rate"]["den"],
            "ks_unexp_ba": g_u["ba"],
            "ks_unexp_slg": g_u["slg"],
            "ks_unexp_ab": g_u["ab"],
            "ks_unexp_rv": g_u["actual_rv"],
            "ks_unexp_rv_se": g_u["actual_rv_se_pa"],
            "ks_unexp_minus_exp_rv": round(g_u["actual_rv"] - g_e["actual_rv"], 4) if g_e["n"] > 0 else None,
            "val720_unexp_n": vn_u,
            "val720_unexp_whiff_pct": vwh_u,
            "val720_unexp_rv": round(vrv_u, 4) if vrv_u is not None else None,
            "val720_exp_rv": round(vrv_e, 4) if vrv_e is not None else None,
            "val720_shrunk_unexp_rv": shrunk_val_unexp_rv,
        })
    batter_rows.sort(key=lambda r: r["ks_unexp_rv"], reverse=True)  # Higher = better for batter

    # Heterogeneity F-test / Kruskal-Wallis across batters on unexpected pitches (KS & Val720)
    ks_unexp_bat_groups = [g["pitch_rv"].to_numpy() for _, g in d[d["v5_binfo_rank"] >= 2].groupby("batter_id") if len(g) >= 15]
    ks_kw_p = round(float(stats.kruskal(*ks_unexp_bat_groups).pvalue), 4) if len(ks_unexp_bat_groups) >= 3 else None
    ks_unexp_wh_ct = d[(d["v5_binfo_rank"] >= 2) & (d["is_swing"].fillna(False).astype(bool))]
    top_bids = [b for b, cnt in ks_unexp_wh_ct["batter_id"].value_counts().items() if cnt >= 10]
    ks_wh_chi_p = None
    if len(top_bids) >= 3:
        ct_tab = pd.crosstab(ks_unexp_wh_ct[ks_unexp_wh_ct["batter_id"].isin(top_bids)]["batter_id"], ks_unexp_wh_ct[ks_unexp_wh_ct["batter_id"].isin(top_bids)]["is_whiff"])
        ks_wh_chi_p = round(float(stats.chi2_contingency(ct_tab)[1]), 4)

    # Large-sample Val720 heterogeneity on whiff rate for unexpected pitches
    va_u_sw = va[va["is_unexpected"] & (va["is_swing"].fillna(False).astype(bool))]
    va_top_bids = [b for b, cnt in va_u_sw["batter_id"].value_counts().items() if cnt >= 40]
    val_wh_chi_p = None
    if len(va_top_bids) >= 10:
        ct_v = pd.crosstab(va_u_sw[va_u_sw["batter_id"].isin(va_top_bids)]["batter_id"], va_u_sw[va_u_sw["batter_id"].isin(va_top_bids)]["is_whiff"])
        val_wh_chi_p = round(float(stats.chi2_contingency(ct_v)[1]), 4)

    h4_verdict = (
        "정규시즌 대규모 표본에서는 타자별 예상 밖 구종 헛스윙률 차이가 통계적으로 뚜렷하나, 한국시리즈에서는 개인 표본이 적어 차이를 단정하기 어려움"
        if (val_wh_chi_p is not None and val_wh_chi_p < 0.05) else "통계적 이질성 미확정"
    )

    return {
        "matrix_2x2": quads,
        "matrix_2x2_median_sensitivity": {
            "median_prob_pct": round(med_p * 100.0, 1),
            "quads": quads_med,
        },
        "continuous_curve": continuous_curve,
        "continuous_interaction_ols": {
            "actual_rv": inter_rv,
            "whiff_given_swing": inter_wh,
        },
        "hypotheses": {
            "H1": {
                "question": "가장 효과적인 공(DATA 1순위)이라도 예측 가능성이 높으면 실제 성과가 떨어지는가?",
                "verdict": h1_verdict,
                "data_high_pred": q_dh,
                "data_low_pred": q_dl,
                "slope_rv_per_10pp_raw": h1_rv_raw,
                "slope_rv_per_10pp_ctrl": h1_rv_ctrl,
                "slope_whiff_per_10pp_raw": h1_wh_raw,
                "slope_whiff_per_10pp_ctrl": h1_wh_ctrl,
            },
            "H2": {
                "question": "모델 추천과 다른 공(INTUITION)의 성과가 좋아지는 상황은 타자 관점의 낮은 예측 가능성과 관련 있는가?",
                "verdict": h2_verdict,
                "intu_high_pred": q_ih,
                "intu_low_pred": q_il,
                "rank2_high_pred": r2_high,
                "rank2_low_pred": r2_low,
                "slope_rv_per_10pp_raw": h2_rv_raw,
                "slope_rv_per_10pp_ctrl": h2_rv_ctrl,
                "mediation_residual_before_prob": med_before,
                "mediation_residual_after_prob": med_after,
            },
            "H3": {
                "question": "특정 포수는 타자가 예측하기 어려운 볼배합을 만드는 경향이 있는가?",
                "verdict": h3_verdict,
                "catchers": catcher_unpred_rows,
                "within_team_controlled": h3_within,
            },
            "H4": {
                "question": "타자마다 예상 밖 구종에 대한 대응력 차이가 있는가?",
                "verdict": h4_verdict,
                "ks_kruskal_rv_p": ks_kw_p,
                "ks_chi2_whiff_p": ks_wh_chi_p,
                "val720_chi2_whiff_p": val_wh_chi_p,
                "val720_n_batters_tested": len(va_top_bids),
                "ks_batters": batter_rows,
            },
        },
        "epistemological_framework": {
            "FACT": "실제 관측된 헛스윙·스윙·타격 결과·실제 RV·구종 분포",
            "MODEL": "720G 기반 타자 전력분석 정보 모형(B_INFO) 확률, 타자 고유 대응력(BAT_INTRINSIC), 투수 반영 기대가치(BAT_MATCHUP)",
            "HYPOTHESIS": "예측 가능성 × 모델 일치 교차 2×2 및 통제 회귀로 검정한 H1~H4 통계적 연관성",
            "INTERVIEW": "실제 타자가 전력분석 자료를 참조했는지, 특정 구종을 노렸는지, 직관적으로 반응했는지 여부(데이터만으로 확정 불가)",
        },
    }


# ==============================================================================
# PART 5: SAVE ARTIFACTS, CSVs & REPORTS
# ==============================================================================
def write_deliverables(bundle: dict, duel: dict, pred_res: dict, binfo_m: dict, bat_m: dict):
    print("[5/5] Writing v5_duel_bundle.json, CSVs, and INFORMATION_DUEL_REPORT.md...")

    # 1. JSON bundle
    from walk_forward import save_json
    save_json(PROC / "v5_duel_bundle.json", bundle)

    # 2. CSV 1: BATTER_DUEL_RESULTS.csv (Rank groups + 2x2 Matrix)
    rows_csv = []
    for g in pred_res["rank_groups"] + [pred_res["very_low_subset"]]:
        rows_csv.append({
            "section": "BATTER_PRED_RANK",
            "group": g["label"],
            "n": g["n"],
            "share_pct": round(100.0 * g["n"] / 1592.0, 1),
            "swing_pct": g["swing_rate"]["pct"],
            "swing_num": g["swing_rate"]["num"],
            "swing_den": g["swing_rate"]["den"],
            "whiff_pct": g["whiff_rate"]["pct"],
            "whiff_num": g["whiff_rate"]["num"],
            "whiff_den": g["whiff_rate"]["den"],
            "ab": g["ab"],
            "ba": g["ba"],
            "slg": g["slg"],
            "actual_rv": g["actual_rv"],
            "actual_rv_ci95_lo": g["actual_rv_ci95_lo"],
            "actual_rv_ci95_hi": g["actual_rv_ci95_hi"],
            "rv_residual": g["rv_residual"],
            "mean_binfo_prob_pct": g["mean_binfo_prob_pct"],
            "mean_surprise": g["mean_surprise"],
        })
    for g in duel["matrix_2x2"]:
        rows_csv.append({
            "section": "DUEL_2X2",
            "group": g["label"],
            "n": g["n"],
            "share_pct": round(100.0 * g["n"] / 1592.0, 1),
            "swing_pct": g["swing_rate"]["pct"],
            "swing_num": g["swing_rate"]["num"],
            "swing_den": g["swing_rate"]["den"],
            "whiff_pct": g["whiff_rate"]["pct"],
            "whiff_num": g["whiff_rate"]["num"],
            "whiff_den": g["whiff_rate"]["den"],
            "ab": g["ab"],
            "ba": g["ba"],
            "slg": g["slg"],
            "actual_rv": g["actual_rv"],
            "actual_rv_ci95_lo": g["actual_rv_ci95_lo"],
            "actual_rv_ci95_hi": g["actual_rv_ci95_hi"],
            "rv_residual": g["rv_residual"],
            "mean_binfo_prob_pct": g["mean_binfo_prob_pct"],
            "mean_surprise": g["mean_surprise"],
        })
    df_csv1 = pd.DataFrame(rows_csv)
    df_csv1.to_csv(DOCS / "BATTER_DUEL_RESULTS.csv", index=False, encoding="utf-8-sig")
    df_csv1.to_csv(PROC / "BATTER_DUEL_RESULTS.csv", index=False, encoding="utf-8-sig")

    # 3. CSV 2: BATTER_UNEXPECTED_RESILIENCE.csv
    df_csv2 = pd.DataFrame(duel["hypotheses"]["H4"]["ks_batters"])
    df_csv2.to_csv(DOCS / "BATTER_UNEXPECTED_RESILIENCE.csv", index=False, encoding="utf-8-sig")
    df_csv2.to_csv(PROC / "BATTER_UNEXPECTED_RESILIENCE.csv", index=False, encoding="utf-8-sig")

    # 4. Markdown Report: docs/INFORMATION_DUEL_REPORT.md
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M KST")
    h1 = duel["hypotheses"]["H1"]
    h2 = duel["hypotheses"]["H2"]
    h3 = duel["hypotheses"]["H3"]
    h4 = duel["hypotheses"]["H4"]
    dw = pred_res["deconfounding_ols"]["whiff_given_swing"]["unexpected_vs_top1"]
    dr = pred_res["deconfounding_ols"]["actual_rv"]["unexpected_vs_top1"]
    nia = bat_m["non_identity_audit"]

    lines = [
        "# INTUITION LAB 5.0 — 타자 관점 및 정보 대결 실증 연구 보고서",
        "",
        f"- **생성 시각**: {now_str}",
        "- **버전**: `intuition-lab-v5.0.0` (학습 데이터: 2026 KBO 정규시즌 전체 720경기 `221,538구` 중 구종 미기록 1구를 제외한 221,537구, 평가: 한국시리즈 5경기 `1,592구`)",
        "- **핵심 원칙**: 실제 헛스윙만으로 타자가 특정 구종을 노렸는지, 전력분석 데이터를 맹신했는지, 직관적으로 대응했는지 확정하지 않습니다.",
        "",
        "---",
        "",
        "## 1. 타자 정보 모형 (`B_INFO`) 검증 결과",
        "",
        "- **입력 정보**: 상대 투수 · 포수 · 배터리 · 타자 좌우 · 볼카운트 · 직전 구종/결과 · 타석 볼배합 · 과거 상대전적(H2H) · 당일 투구 직전(`t-1`) 투수 구종 비중",
        f"- **시간순 검증 (Val 720G, `n={binfo_m['val_n']:,}`)**: LogLoss **`{binfo_m['val_720g_logloss']}`** · Brier **`{binfo_m['val_720g_brier']}`** · Top-1 **`{binfo_m['val_720g_top1_pct']}%`** · ECE **`{binfo_m['val_720g_ece']}`** (온도 보정 `T={binfo_m['temperature']}`)",
        f"- **한국시리즈 (`n={binfo_m['ks_n']:,}`)**: LogLoss **`{binfo_m['ks_logloss']}`** · Brier **`{binfo_m['ks_brier']}`** · Top-1 **`{binfo_m['ks_top1_pct']}%`** · ECE **`{binfo_m['ks_ece']}`**",
        f"- 보정 전 시간순 로그손실 {binfo_m['val_raw_logloss']}. {binfo_m['calibration_note']}",
        f"- **해석 유의**: {binfo_m['caveat']}",
        "",
        "---",
        "",
        "## 2. 독립 타자 기대 성과 모델 (`BAT_INTRINSIC` vs `BAT_MATCHUP`)",
        "",
        "| 모델 (타자 관점: 양수=타자 유리) | Val 720G RV RMSE | RV MAE | Swing AUC | Whiff AUC | Whiff ECE |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
        f"| **타자 고유 대응 능력 (`BAT_INTRINSIC`, 투수 미반영)** | {bat_m['bat_intrinsic']['rv_rmse']} | {bat_m['bat_intrinsic']['rv_mae']} | {bat_m['bat_intrinsic']['swing_auc']} | {bat_m['bat_intrinsic']['whiff_auc']} | {bat_m['bat_intrinsic']['whiff_ece']} |",
        f"| **투수 반영 타자 기대성과 (`BAT_MATCHUP`, 구속·무브먼트·H2H 반영)** | {bat_m['bat_matchup']['rv_rmse']} | {bat_m['bat_matchup']['rv_mae']} | {bat_m['bat_matchup']['swing_auc']} | {bat_m['bat_matchup']['whiff_auc']} | {bat_m['bat_matchup']['whiff_ece']} |",
        "",
        f"- **투수 RV 부호 반전과의 비동일성 감사**: `corr(BAT_INTRINSIC, 투수기대RV) = {nia['corr_intrinsic_vs_pitcher_rv']}` (MAD `{nia['mad_intrinsic_vs_pitcher_rv']}`), `corr(BAT_MATCHUP, 투수기대RV) = {nia['corr_matchup_vs_pitcher_rv']}` (MAD `{nia['mad_matchup_vs_pitcher_rv']}`). 모두 양수가 타자에게 유리한 척도다. 예측값의 차이만으로 독립적인 능력을 입증할 수 없다.",
        "",
        "---",
        "",
        "## 3. 타자 예상 적중 여부별 실제 성과 및 구종 난이도 분리 (1,592구)",
        "",
        "| 타자 예상 구종 분류 | 투구 수 (비중) | 스윙률 | 헛스윙률 | 안타율(BA) | 장타율(SLG) | 실제 RV [PA군집 95% CI] |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for g in pred_res["rank_groups"] + [pred_res["very_low_subset"]]:
        sh = round(100.0 * g["n"] / 1592.0, 1)
        lines.append(
            f"| **{g['label']}** | {g['n']} ({sh}%) | {g['swing_rate']['pct']}% ({g['swing_rate']['num']}/{g['swing_rate']['den']}) | "
            f"{g['whiff_rate']['pct']}% ({g['whiff_rate']['num']}/{g['whiff_rate']['den']}) | "
            f"{g['ba'] if g['ba'] is not None else '—'} | {g['slg'] if g['slg'] is not None else '—'} | "
            f"{g['actual_rv']:+.4f} [{g['actual_rv_ci95_lo']:+.4f}, {g['actual_rv_ci95_hi']:+.4f}] |"
        )
    lines += [
        "",
        "### 구종을 보정한 예측 가능성과 성과의 연관성 (예상 밖 2순위+ vs 예상 1순위, PA군집 SE)",
        f"- **헛스윙 확률 (스윙 기준)**:",
        f"  - Step 1 (무통제): `{dw['step1_uncontrolled'].get('coef'):+.4f}` (`PA p={dw['step1_uncontrolled'].get('p_pa')}`)",
        f"  - Step 2 (+ 구종 FE 통제): `{dw['step2_plus_pitch_type'].get('coef'):+.4f}` (`PA p={dw['step2_plus_pitch_type'].get('p_pa')}`, 구종 보정 후 계수 감소율 `{dw['pitch_type_attenuation_pct']}%`)",
        f"  - Step 3 (+ 구종·투수·타자·카운트·상황 보정): `{dw['step3_full_controlled'].get('coef'):+.4f}` (`PA p={dw['step3_full_controlled'].get('p_pa')}`, `경기군집 p={dw['step3_full_controlled'].get('p_game')}`)",
        f"- **실제 투구 RV (음수=투수 유리)**:",
        f"  - Step 1 (무통제): `{dr['step1_uncontrolled'].get('coef'):+.5f}` (`PA p={dr['step1_uncontrolled'].get('p_pa')}`)",
        f"  - Step 2 (+ 구종 FE 통제): `{dr['step2_plus_pitch_type'].get('coef'):+.5f}` (`PA p={dr['step2_plus_pitch_type'].get('p_pa')}`)",
        f"  - Step 3 (추가 보정): `{dr['step3_full_controlled'].get('coef'):+.5f}` (`PA p={dr['step3_full_controlled'].get('p_pa')}`, `경기군집 p={dr['step3_full_controlled'].get('p_game')}`)",
        "",
        "---",
        "",
        "## 4. 정보 대결 2×2 매트릭스 (축 A: DATA/INTUITION × 축 B: 타자 예측 가능성)",
        "",
        "| 정보 대결 집단 | 투구 수 (비중) | 스윙률 | 헛스윙률 | BA / SLG | 실제 RV [PA군집 95% CI] | 기대대비 RV 잔차 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for q in duel["matrix_2x2"]:
        sh = round(100.0 * q["n"] / 1592.0, 1)
        lines.append(
            f"| **{q['label']}** | {q['n']} ({sh}%) | {q['swing_rate']['pct']}% | "
            f"{q['whiff_rate']['pct']}% ({q['whiff_rate']['num']}/{q['whiff_rate']['den']}) | "
            f"{q['ba']} / {q['slg']} | {q['actual_rv']:+.4f} [{q['actual_rv_ci95_lo']:+.4f}, {q['actual_rv_ci95_hi']:+.4f}] | "
            f"{q['rv_residual']:+.4f} |"
        )
    lines += [
        "",
        "### 4대 핵심 가설 검정 결과 (유의·미지지 결과 모두 보고)",
        f"1. **H1 ({h1['question']})** → **{h1['verdict']}**",
        f"   - DATA×고예측 RV `{h1['data_high_pred']['actual_rv']:+.4f}` (`n={h1['data_high_pred']['n']}`) vs DATA×저예측 RV `{h1['data_low_pred']['actual_rv']:+.4f}` (`n={h1['data_low_pred']['n']}`)",
        f"   - DATA 내부 연속 기울기(예측확률 +10%p당 RV): 무통제 `{h1['slope_rv_per_10pp_raw'].get('coef'):+.5f}` (`PA p={h1['slope_rv_per_10pp_raw'].get('p_pa')}`), 통제 `{h1['slope_rv_per_10pp_ctrl'].get('coef'):+.5f}` (`PA p={h1['slope_rv_per_10pp_ctrl'].get('p_pa')}`)",
        f"2. **H2 ({h2['question']})** → **{h2['verdict']}**",
        f"   - INTUITION×고예측 RV `{h2['intu_high_pred']['actual_rv']:+.4f}` (`n={h2['intu_high_pred']['n']}`) vs INTUITION×저예측 RV `{h2['intu_low_pred']['actual_rv']:+.4f}` (`n={h2['intu_low_pred']['n']}`)",
        f"   - 2순위 INTUITION 내부: 고예측 `{h2['rank2_high_pred']['actual_rv']:+.4f}` (`n={h2['rank2_high_pred']['n']}`) vs 저예측 `{h2['rank2_low_pred']['actual_rv']:+.4f}` (`n={h2['rank2_low_pred']['n']}`)",
        f"   - 잔차 계수 변화: INTUITION RV 잔차 계수 통제 전 `{h2['mediation_residual_before_prob'].get('coef'):+.5f}` (`p={h2['mediation_residual_before_prob'].get('p_pa')}`) → 예측확률 추가 후 `{h2['mediation_residual_after_prob'].get('coef'):+.5f}` (`p={h2['mediation_residual_after_prob'].get('p_pa')}`)",
        f"3. **H3 ({h3['question']})** → **{h3['verdict']}**",
        f"   - 삼성 동일 투수 통제(강민호 vs 김도환 Surprise 차): KS `{h3['within_team_controlled']['SS']['ks_ols'].get('coef')}` (`p={h3['within_team_controlled']['SS']['ks_ols'].get('p_pa')}`), Val720 `{h3['within_team_controlled']['SS']['val720_ols'].get('coef')}` (`p={h3['within_team_controlled']['SS']['val720_ols'].get('p_pa')}`)",
        f"   - KT 동일 투수 통제(한승택 vs 조대현 Surprise 차): KS `{h3['within_team_controlled']['KT']['ks_ols'].get('coef')}` (`p={h3['within_team_controlled']['KT']['ks_ols'].get('p_pa')}`), Val720 `{h3['within_team_controlled']['KT']['val720_ols'].get('coef')}` (`p={h3['within_team_controlled']['KT']['val720_ols'].get('p_pa')}`)",
        f"4. **H4 ({h4['question']})** → **{h4['verdict']}**",
        f"   - KS 타자별 예상 밖 구종 이질성: RV Kruskal-Wallis `p={h4['ks_kruskal_rv_p']}`, 헛스윙률 카이제곱 `p={h4['ks_chi2_whiff_p']}`",
        f"   - 정규시즌 시간순 평가(`{h4['val720_n_batters_tested']}명` 타자): 예상 밖 구종 헛스윙률 이질성 카이제곱 **`p={h4['val720_chi2_whiff_p']}`**",
        "",
        "---",
        "",
        "## 5. 인식론적 구분 원칙 (FACT / MODEL / HYPOTHESIS / INTERVIEW)",
        "- **FACT (관측 사실)**: 실제 투구 구종, 스윙·헛스윙, 타석 결과(BA/SLG), 실제 RV",
        "- **MODEL (통계 추정)**: 720G 기반 `B_INFO` 예측 확률, `BAT_INTRINSIC` 고유 대응력, `BAT_MATCHUP` 투수 반영 기대성과",
        "- **HYPOTHESIS (가설 검증)**: 2×2 매트릭스 및 통제 회귀로 검증한 H1~H4 통계적 연관성(인과 단정 불가)",
        "- **INTERVIEW (후속 취재 영역)**: 실제 타자가 전력분석 자료를 참조했는지, 노림수 구종이 무엇이었는지, 직관적 대응이었는지 여부",
    ]
    lines = [line.replace("`p=0.0`","`p<0.0001`") for line in lines]
    (DOCS / "INFORMATION_DUEL_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    t0 = datetime.now()
    print("=== INTUITION LAB v5.0: Batter Information & Information Duel Pipeline ===")

    # Load only columns needed for v5 modeling to keep memory fast and clean
    need_cols = [
        "raw_record_id", "dataset", "game_id", "game_date", "series_game", "inning",
        "fielding_team", "batting_team", "outs_before", "on_1b", "on_2b", "on_3b", "base_state",
        "score_diff_pitching_team", "pitcher_id", "pitcher_name", "pitcher_throws",
        "batter_id", "batter_name", "batter_bats", "catcher_id", "catcher_name",
        "game_pitch_seq", "pa_id", "pa_pitch_seq", "pitcher_game_pitch_count_before",
        "times_through_order", "balls_before", "strikes_before", "count_before",
        "pitch_type_code", "pitch_type", "speed_kmh", "pfx_x_cm", "pfx_z_cm",
        "is_swing", "is_whiff", "is_strike_gained", "in_strike_zone", "is_pa_last_pitch",
        "pa_outcome_category", "platoon_same_hand",
        "same_pa_prev_pitch_code", "same_pa_prev_pitch_result", "same_pa_prev_in_zone",
        "same_pa_prev2_pitch_code", "is_same_pitch_repeat",
        "batter_pa_prev_swings", "batter_pa_prev_whiffs", "today_prev_avg_speed",
        "pitch_rv", "model_c_rv_residual", "v3_is_top1_match", "v3_actual_rank", "v3_rv_gap_from_best",
    ]
    df_all = pd.read_parquet(PROC / "enriched_pitches.parquet", columns=need_cols)
    # One unidentified regular-season pitch cannot be a labeled example.
    assert len(df_all) == 223130 and df_all.pitch_type_code.isna().sum() == 1
    df_all = df_all.loc[df_all.pitch_type_code.notna()].copy()
    df_all["pt_idx"] = df_all["pitch_type_code"].map(PT_CODE_TO_IDX).astype(np.int32)
    df_all["count_bucket"] = compute_count_bucket(df_all["balls_before"], df_all["strikes_before"])
    df_all["prev_pt_str"] = df_all["same_pa_prev_pitch_code"].fillna("FIRST").astype(str)

    df_reg = df_all[df_all["dataset"] == "REG2026"].copy().reset_index(drop=True)
    df_ks = df_all[df_all["dataset"] == "KS2026"].copy().reset_index(drop=True)
    assert len(df_reg) == 221537 and len(df_ks) == 1592, f"Unexpected counts: reg={len(df_reg)}, ks={len(df_ks)}"

    cands_ks = pd.read_parquet(PROC / "model_candidates_ks.parquet")

    del df_all
    gc.collect()
    # 1. B_INFO
    va_binfo_probs, ks_binfo_probs, binfo_metrics = train_and_evaluate_binfo(df_reg, df_ks)

    np.savez(PROC / "v5_binfo.npz",val=va_binfo_probs,ks=ks_binfo_probs,metrics=json.dumps(binfo_metrics))
    # 2. BAT_INTRINSIC & BAT_MATCHUP
    ks_enriched, cands_enriched, bat_metrics = train_and_evaluate_batter_models(
        df_reg, df_ks, cands_ks, va_binfo_probs, ks_binfo_probs
    )

    # Preserve scored estimates locally to allow report-only reruns without model refits.
    np.save(PROC / "v5_validation_prob.npy", va_binfo_probs)
    ks_enriched.to_parquet(PROC / "v5_scored_ks.parquet", index=False)
    cands_enriched.to_parquet(PROC / "v5_scored_candidates.parquet", index=False)
    (PROC / "v5_scored_metrics.json").write_text(json.dumps([binfo_metrics,bat_metrics],ensure_ascii=False),encoding="utf8")
    # 3. Prediction accuracy & pitch-type deconfounding
    pred_analysis = run_batter_prediction_analysis(ks_enriched)

    # 4. Information Duel 2x2 + continuous + H1-H4
    va_reg = df_reg[df_reg["game_date"].astype(str) > "2026-08-31"].copy().reset_index(drop=True)
    duel_analysis = run_information_duel_analysis(ks_enriched, va_reg, va_binfo_probs)

    assert len(cands_enriched)==8836 and len(ks_enriched)==1592
    assert np.allclose(cands_enriched.groupby("raw_record_id").v5_binfo_prob.sum(),1)
    assert ks_enriched.filter(regex="^v5_").notna().all().all()
    # 5. Merge new v5 columns back into full enriched_pitches.parquet & model_candidates_ks.parquet & model_metrics.json
    print("      Updating enriched_pitches.parquet, model_candidates_ks.parquet & model_metrics.json...")
    v5_ks_cols = [c for c in ks_enriched.columns if c.startswith("v5_")]
    full_df = pd.read_parquet(PROC / "enriched_pitches.parquet")
    full_df = full_df.drop(columns=[c for c in v5_ks_cols if c in full_df.columns], errors="ignore")
    full_df = full_df.merge(ks_enriched[["raw_record_id"] + v5_ks_cols], on="raw_record_id", how="left")
    assert len(full_df) == 223130 and full_df.raw_record_id.is_unique
    tmp = PROC / "enriched_pitches.v5.tmp"
    full_df.to_parquet(tmp, index=False)
    tmp.replace(PROC / "enriched_pitches.parquet")
    del full_df
    gc.collect()

    tmp = PROC / "model_candidates_ks.v5.tmp"
    cands_enriched.to_parquet(tmp, index=False)
    tmp.replace(PROC / "model_candidates_ks.parquet")

    # Update model_metrics.json
    mm_path = PROC / "model_metrics.json"
    mm = json.loads(mm_path.read_text(encoding="utf-8"))
    mm["version"] = "intuition-lab-v5.0.0"
    mm["v5_batter_info_model"] = binfo_metrics
    mm["v5_batter_performance_models"] = bat_metrics
    from walk_forward import save_json
    save_json(mm_path,mm)

    # Build v5_duel_bundle.json
    # Also attach P1-P4 summary from v4_research_bundle.json for direct comparison with B_INFO!
    v4_path = PROC / "v4_research_bundle.json"
    p1_p4_models = []
    if v4_path.exists():
        v4b = json.loads(v4_path.read_text(encoding="utf-8"))
        p1_p4_models = v4b.get("catcher_p1_p4", {}).get("models", [])

    bundle = {
        "version": "intuition-lab-v5.0.0",
        "base_model_version": "v3.0.0-720G-8LVL-ADAPT",
        "generated_at": datetime.now().isoformat(),
        "binfo_model": binfo_metrics,
        "p1_p4_plus_binfo_comparison": p1_p4_models + [{
            "key": "B_INFO",
            "label": "B_INFO. 타자 정보 모형 (+H2H · 타석 볼배합 · 당일 t-1)",
            "val_720g_logloss": binfo_metrics["val_720g_logloss"],
            "val_720g_brier": binfo_metrics["val_720g_brier"],
            "val_720g_top1_pct": binfo_metrics["val_720g_top1_pct"],
            "val_720g_ece": binfo_metrics["val_720g_ece"],
            "ks_logloss": binfo_metrics["ks_logloss"],
            "ks_brier": binfo_metrics["ks_brier"],
            "ks_top1_pct": binfo_metrics["ks_top1_pct"],
        }],
        "batter_performance_models": bat_metrics,
        "prediction_rank_analysis": pred_analysis,
        "information_duel": duel_analysis,
    }
    write_deliverables(bundle, duel_analysis, pred_analysis, binfo_metrics, bat_metrics)

    elapsed = (datetime.now() - t0).total_seconds()
    print(f"=== INTUITION LAB v5.0 pipeline complete in {elapsed:.1f}s ===")


if __name__ == "__main__":
    main()
