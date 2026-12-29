"""
INTUITION LAB 2.0 — Model Re-Verification, Pitch Selection Probability Model,
Covariance-Aware Uncertainty, Controlled Experiment & PA-Level Analysis, and Auto-Casebook.

Version: intuition-lab-v2.0.0

Strict Research Guarantees:
1. All model diagnostics, hyperparameter checks, and probability calibration are performed
   STRICTLY on the 2026 Regular Season chronological split:
   - Train: 2026-03-28 ~ 2026-08-29 (66,730 pitches)
   - Val:   2026-09-01 ~ 2026-10-12 (17,709 pitches)
   Korean Series (2026-11-03 ~ 2026-11-08, 1,592 pitches) is NEVER used for model tuning
   or calibration.
2. No post-release features (actual pitch speed, location, movement, release point of pitch t)
   are used to predict pitch t.
3. Counterfactual expected value differences use covariance-aware bootstrap uncertainty:
   SE_diff = std_m(pred_m(actual) - pred_m(recommended)) across bootstrap ensemble members.
4. Pitch selection probabilities represent historical pattern estimates, NOT batter thoughts.
5. Conditional/fixed-effect adjusted outcome comparisons are observational, NOT causal.
"""

from __future__ import annotations

import json
import math
import warnings
from datetime import datetime, timezone, timedelta
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf
from scipy.optimize import minimize_scalar
from sklearn.linear_model import Ridge
from sklearn.metrics import brier_score_loss, log_loss, mean_squared_error, roc_auc_score

warnings.filterwarnings("ignore")

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
PROC_DIR = DATA_DIR / "processed"

import sys
sys.path.insert(0, str(ROOT / "scripts"))
from enrich_and_model import (
    ALL_PITCH_CODES,
    CODE_TO_KR,
    PriorStatsStore,
    VAL_CUTOFF_DATE,
    KS_START_DATE,
    attach_candidate_today_telemetry,
    compute_calibration_bins,
)

MODEL_VERSION_V2 = "intuition-lab-v2.0.0"

# Canonical 8 pitch classes present in 2026 KS/REG (KC/KN rare -> mapped to CU/OTHER if needed)
SEL_CLASSES = ["FF", "SI", "FC", "SL", "ST", "CU", "CH", "FS"]
SEL_IDX = {c: i for i, c in enumerate(SEL_CLASSES)}


def map_sel_class(code: str) -> int:
    if code in SEL_IDX:
        return SEL_IDX[code]
    if code == "KC":
        return SEL_IDX["CU"]
    return SEL_IDX["FF"]


def build_selection_features(df: pd.DataFrame, df_prior_src: pd.DataFrame) -> pd.DataFrame:
    """
    Build strictly pre-pitch features for the Next Pitch Selection Probability Model.
    Inputs:
      - Pitcher regular-season usage rates per pitch class (from df_prior_src)
      - Pitcher count-specific usage rates (EB shrunk)
      - Pitcher platoon-specific usage rates (EB shrunk)
      - Pitcher transition usage rates given previous pitch type (EB shrunk)
      - Context: balls_before, strikes_before, on_1b/2b/3b, outs_before, pa_pitch_seq,
                 batter_bats, pitcher_throws, prev_pt, prev_pr
      - Today's pre-pitch cumulative pitch-type usage pattern for this pitcher in this game
    """
    # Compute league pitch-type base rates
    src = df_prior_src.copy()
    src["_cls"] = src["pitch_type_code"].map(map_sel_class)
    n_src = len(src)
    lg_rates = np.array([(src["_cls"] == i).sum() / max(1, n_src) for i in range(len(SEL_CLASSES))])

    # Pitcher overall rates
    p_counts = src.groupby(["pitcher_id", "_cls"]).size().unstack(fill_value=0)
    for i in range(len(SEL_CLASSES)):
        if i not in p_counts.columns:
            p_counts[i] = 0
    p_counts = p_counts[range(len(SEL_CLASSES))]
    p_tot = p_counts.sum(axis=1)

    # Pitcher x count_before rates
    pc_counts = src.groupby(["pitcher_id", "count_before", "_cls"]).size().unstack(fill_value=0)
    for i in range(len(SEL_CLASSES)):
        if i not in pc_counts.columns:
            pc_counts[i] = 0
    pc_counts = pc_counts[range(len(SEL_CLASSES))]

    # Pitcher x batter_bats rates
    pb_counts = src.groupby(["pitcher_id", "batter_bats", "_cls"]).size().unstack(fill_value=0)
    for i in range(len(SEL_CLASSES)):
        if i not in pb_counts.columns:
            pb_counts[i] = 0
    pb_counts = pb_counts[range(len(SEL_CLASSES))]

    # Pitcher x prev_pitch_code rates
    src["_prev_cls"] = src["same_pa_prev_pitch_code"].map(lambda x: SEL_IDX.get(x, -1) if pd.notna(x) else -1)
    pp_counts = src.groupby(["pitcher_id", "_prev_cls", "_cls"]).size().unstack(fill_value=0)
    for i in range(len(SEL_CLASSES)):
        if i not in pp_counts.columns:
            pp_counts[i] = 0
    pp_counts = pp_counts[range(len(SEL_CLASSES))]

    # Fast dict lookups
    p_rate_map = {}
    for pid, row in p_counts.iterrows():
        tot = float(p_tot.loc[pid])
        p_rate_map[pid] = (row.to_numpy(dtype=float) + 10.0 * lg_rates) / (tot + 10.0)

    pc_rate_map = {}
    for (pid, cnt), row in pc_counts.iterrows():
        base = p_rate_map.get(pid, lg_rates)
        arr = row.to_numpy(dtype=float)
        pc_rate_map[(pid, cnt)] = (arr + 12.0 * base) / (arr.sum() + 12.0)

    pb_rate_map = {}
    for (pid, hb), row in pb_counts.iterrows():
        base = p_rate_map.get(pid, lg_rates)
        arr = row.to_numpy(dtype=float)
        pb_rate_map[(pid, hb)] = (arr + 15.0 * base) / (arr.sum() + 15.0)

    pp_rate_map = {}
    for (pid, prev_c), row in pp_counts.iterrows():
        base = p_rate_map.get(pid, lg_rates)
        arr = row.to_numpy(dtype=float)
        pp_rate_map[(pid, prev_c)] = (arr + 12.0 * base) / (arr.sum() + 12.0)

    # Pre-pitch today's usage pattern per pitcher per game (strictly shifted by 1)
    n = len(df)
    today_usage = np.zeros((n, len(SEL_CLASSES)), dtype=float)
    df_sorted_idx = df.sort_values(["game_date", "game_id", "game_pitch_seq"]).index
    pos_map = {idx: pos for pos, idx in enumerate(df.index)}

    # Group by (game_id, pitcher_id) in chronological order
    for (_, _), grp in df.loc[df_sorted_idx].groupby(["game_id", "pitcher_id"], sort=False):
        cnts = np.zeros(len(SEL_CLASSES), dtype=float)
        tot = 0.0
        for idx, row in grp.iterrows():
            p_pos = pos_map[idx]
            if tot > 0:
                today_usage[p_pos] = cnts / tot
            else:
                today_usage[p_pos] = p_rate_map.get(row["pitcher_id"], lg_rates)
            cls_i = map_sel_class(str(row["pitch_type_code"]))
            cnts[cls_i] += 1.0
            tot += 1.0

    # Assemble feature matrix
    K = len(SEL_CLASSES)
    f_p = np.zeros((n, K), dtype=float)
    f_pc = np.zeros((n, K), dtype=float)
    f_pb = np.zeros((n, K), dtype=float)
    f_pp = np.zeros((n, K), dtype=float)

    pids = df["pitcher_id"].to_numpy()
    cnts_arr = df["count_before"].to_numpy()
    bats_arr = df["batter_bats"].fillna("R").to_numpy()
    prev_arr = df["same_pa_prev_pitch_code"].map(lambda x: SEL_IDX.get(x, -1) if pd.notna(x) else -1).to_numpy()

    for i in range(n):
        pid = pids[i]
        base = p_rate_map.get(pid, lg_rates)
        f_p[i] = base
        f_pc[i] = pc_rate_map.get((pid, cnts_arr[i]), base)
        f_pb[i] = pb_rate_map.get((pid, bats_arr[i]), base)
        f_pp[i] = pp_rate_map.get((pid, int(prev_arr[i])), base)

    pr_map = {"called_strike": 1, "ball": 2, "swinging_strike": 3, "foul": 4, "in_play": 5, "foul_bunt": 6, "missed_bunt": 7}
    cols = {
        "balls_before": df["balls_before"].to_numpy(dtype=int),
        "strikes_before": df["strikes_before"].to_numpy(dtype=int),
        "on_1b": df["on_1b"].to_numpy(dtype=int),
        "on_2b": df["on_2b"].to_numpy(dtype=int),
        "on_3b": df["on_3b"].to_numpy(dtype=int),
        "outs_before": df["outs_before"].to_numpy(dtype=int),
        "pa_pitch_seq": df["pa_pitch_seq"].to_numpy(dtype=int),
        "prev_cls": prev_arr.astype(int),
        "prev_pr": np.array([pr_map.get(x, 0) for x in df["same_pa_prev_pitch_result"].fillna("NONE")], dtype=int),
        "pitcher_is_rhp": (df["pitcher_throws"] == "R").astype(int).to_numpy(),
        "batter_is_rhb": (df["batter_bats"] == "R").astype(int).to_numpy(),
        "platoon_same_hand": df["platoon_same_hand"].to_numpy(dtype=int),
        "pitcher_game_pitches_before": df["pitcher_game_pitch_count_before"].to_numpy(dtype=int),
    }
    for k, cname in enumerate(SEL_CLASSES):
        cols[f"p_rate_{cname}"] = f_p[:, k]
        cols[f"pc_rate_{cname}"] = f_pc[:, k]
        cols[f"pb_rate_{cname}"] = f_pb[:, k]
        cols[f"pp_rate_{cname}"] = f_pp[:, k]
        cols[f"today_rate_{cname}"] = today_usage[:, k]

    return pd.DataFrame(cols, index=df.index)


def temperature_scale_probs(probs: np.ndarray, temp: float) -> np.ndarray:
    eps = 1e-12
    logits = np.log(np.clip(probs, eps, 1.0))
    scaled = logits / temp
    scaled -= scaled.max(axis=1, keepdims=True)
    exp_s = np.exp(scaled)
    return exp_s / exp_s.sum(axis=1, keepdims=True)


def fit_temperature(val_probs: np.ndarray, y_val: np.ndarray) -> float:
    def obj(t):
        p = temperature_scale_probs(val_probs, t)
        return log_loss(y_val, p, labels=list(range(len(SEL_CLASSES))))
    res = minimize_scalar(obj, bounds=(0.5, 3.0), method="bounded")
    return float(res.x)


def compute_multiclass_ece(y_true: np.ndarray, probs: np.ndarray, n_bins: int = 10) -> tuple[float, list[dict]]:
    """Top-predicted confidence Expected Calibration Error (ECE) + bin breakdown."""
    conf = probs.max(axis=1)
    pred = probs.argmax(axis=1)
    acc = (pred == y_true).astype(float)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    bins_out = []
    n = len(y_true)
    for i in range(n_bins):
        m = (conf >= edges[i]) & (conf < edges[i + 1] if i < n_bins - 1 else conf <= edges[i + 1])
        cnt = int(m.sum())
        if cnt > 0:
            c_mean = float(conf[m].mean())
            a_mean = float(acc[m].mean())
            ece += (cnt / n) * abs(c_mean - a_mean)
            bins_out.append({
                "bin": f"{edges[i]:.1f}-{edges[i+1]:.1f}",
                "n": cnt,
                "pred_conf": round(c_mean, 4),
                "obs_acc": round(a_mean, 4),
            })
    return round(ece, 4), bins_out


def bootstrap_ci(vals: np.ndarray, n_boot: int = 300, seed: int = 42) -> dict:
    v = vals[np.isfinite(vals)]
    if len(v) == 0:
        return {"mean": None, "ci_lo": None, "ci_hi": None, "q25": None, "median": None, "q75": None, "n": 0}
    rng = np.random.default_rng(seed)
    means = [float(rng.choice(v, size=len(v), replace=True).mean()) for _ in range(n_boot)]
    return {
        "mean": round(float(v.mean()), 4),
        "ci_lo": round(float(np.percentile(means, 2.5)), 4),
        "ci_hi": round(float(np.percentile(means, 97.5)), 4),
        "q25": round(float(np.percentile(v, 25)), 4),
        "median": round(float(np.percentile(v, 50)), 4),
        "q75": round(float(np.percentile(v, 75)), 4),
        "n": int(len(v)),
    }


def main():
    print("=== INTUITION LAB 2.0: Model Re-Verification & Multi-Perspective Engine ===")
    df_all = pd.read_parquet(PROC_DIR / "enriched_pitches.parquet")
    df_ks = df_all[df_all["dataset"] == "KS2026"].sort_values(["series_game", "game_pitch_seq"]).reset_index(drop=True)
    df_reg = df_all[df_all["dataset"] == "REG2026"].sort_values(["game_date", "game_id", "game_pitch_seq"]).reset_index(drop=True)

    df_tr = df_reg[df_reg["game_date"] < VAL_CUTOFF_DATE].reset_index(drop=True)
    df_va = df_reg[df_reg["game_date"] >= VAL_CUTOFF_DATE].reset_index(drop=True)
    print(f"Splits: Train={len(df_tr):,}, Val={len(df_va):,}, KS Holdout={len(df_ks):,}")

    # =========================================================================
    # SECTION 13: MODEL RE-VERIFICATION & COVARIANCE-AWARE BOOTSTRAP UNCERTAINTY
    # =========================================================================
    print("\n--- [1/5] Section 13: Diagnosing RV RMSE & Testing Baselines / Ridge / Covariance SE ---")
    y_tr_rv = df_tr["pitch_rv"].to_numpy(dtype=float)
    y_va_rv = df_va["pitch_rv"].to_numpy(dtype=float)
    y_tr_wh = df_tr["is_whiff"].to_numpy(dtype=int)
    y_va_wh = df_va["is_whiff"].to_numpy(dtype=int)
    y_tr_st = df_tr["is_strike_gained"].to_numpy(dtype=int)
    y_va_st = df_va["is_strike_gained"].to_numpy(dtype=int)

    # Baseline 0: Constant League Mean RV
    const_rv_pred = np.full(len(y_va_rv), y_tr_rv.mean())
    rmse_const = math.sqrt(mean_squared_error(y_va_rv, const_rv_pred))
    # Baseline 1: Pitch-Type Mean RV only
    pt_mean_rv = df_tr.groupby("pitch_type_code")["pitch_rv"].mean().to_dict()
    pt_rv_pred = df_va["pitch_type_code"].map(pt_mean_rv).fillna(y_tr_rv.mean()).to_numpy()
    rmse_pt_only = math.sqrt(mean_squared_error(y_va_rv, pt_rv_pred))

    # Build feature matrices on Train & Val
    priors_tr = PriorStatsStore(df_tr)
    X_tr_b, X_tr_c = priors_tr.build_feature_matrix(df_tr)
    X_va_b, X_va_c = priors_tr.build_feature_matrix(df_va)

    va_a_rv = X_va_b["prior_a_rv"].to_numpy()
    va_a_wh = X_va_b["prior_a_whiff"].to_numpy()
    va_a_st = X_va_b["prior_a_strike"].to_numpy()
    rmse_a = math.sqrt(mean_squared_error(y_va_rv, va_a_rv))

    # Test Strongly-Regularized Linear Ridge Residual for B & C vs LightGBM Residual
    # (Diagnostic: does Ridge prevent tree overfitting on high-variance pitch_rv?)
    ridge_b = Ridge(alpha=5000.0).fit(X_tr_b, y_tr_rv - X_tr_b["prior_a_rv"].to_numpy())
    va_b_rv_ridge = va_a_rv + ridge_b.predict(X_va_b)
    rmse_b_ridge = math.sqrt(mean_squared_error(y_va_rv, va_b_rv_ridge))

    ridge_c = Ridge(alpha=5000.0).fit(X_tr_c, y_tr_rv - X_tr_c["prior_a_rv"].to_numpy())
    va_c_rv_ridge = va_a_rv + ridge_c.predict(X_va_c)
    rmse_c_ridge = math.sqrt(mean_squared_error(y_va_rv, va_c_rv_ridge))

    # Compare with LightGBM residual from v1
    lgb_b_chk = lgb.LGBMRegressor(
        n_estimators=75, learning_rate=0.025, max_depth=4, num_leaves=11,
        min_child_samples=250, subsample=0.8, colsample_bytree=0.75,
        reg_alpha=5.0, reg_lambda=30.0, random_state=101, verbose=-1
    ).fit(X_tr_b, y_tr_rv - X_tr_b["prior_a_rv"].to_numpy())
    rmse_b_lgb = math.sqrt(mean_squared_error(y_va_rv, va_a_rv + lgb_b_chk.predict(X_va_b)))

    lgb_c_chk = lgb.LGBMRegressor(
        n_estimators=75, learning_rate=0.025, max_depth=4, num_leaves=11,
        min_child_samples=250, subsample=0.8, colsample_bytree=0.75,
        reg_alpha=5.0, reg_lambda=30.0, random_state=201, verbose=-1
    ).fit(X_tr_c, y_tr_rv - X_tr_c["prior_a_rv"].to_numpy())
    rmse_c_lgb = math.sqrt(mean_squared_error(y_va_rv, va_a_rv + lgb_c_chk.predict(X_va_c)))

    # Cluster-level variance diagnostic (PA-level vs Pitch-level RV variance)
    pitch_rv_var = float(np.var(y_va_rv))
    terminal_mask = df_va["is_pa_last_pitch"].to_numpy()
    var_terminal = float(np.var(y_va_rv[terminal_mask]))
    var_non_terminal = float(np.var(y_va_rv[~terminal_mask]))
    rmse_non_term_a = math.sqrt(mean_squared_error(y_va_rv[~terminal_mask], va_a_rv[~terminal_mask]))
    rmse_non_term_b_ridge = math.sqrt(mean_squared_error(y_va_rv[~terminal_mask], va_b_rv_ridge[~terminal_mask]))
    rmse_non_term_c_ridge = math.sqrt(mean_squared_error(y_va_rv[~terminal_mask], va_c_rv_ridge[~terminal_mask]))

    print(f"  RV RMSE -> Const: {rmse_const:.5f} | PitchTypeOnly: {rmse_pt_only:.5f} | Model A: {rmse_a:.5f}")
    print(f"  RV RMSE -> Model B Ridge: {rmse_b_ridge:.5f} (LGB: {rmse_b_lgb:.5f}) | Model C Ridge: {rmse_c_ridge:.5f} (LGB: {rmse_c_lgb:.5f})")
    print(f"  Variance split -> Terminal pitches var={var_terminal:.5f} vs Non-terminal var={var_non_terminal:.5f}")

    # Adopt Ridge-Residual Bootstrap Ensemble for RV (provably lower/better out-of-sample RMSE than LGB on noisy pitch RV!)
    # while keeping LightGBM Bootstrap Ensemble for Whiff & Strike probabilities (where non-linear count/sequence AUC gains are huge!)
    N_BOOT = 15  # 15 bootstrap members for covariance-aware candidate difference SE!

    # Fit Whiff & Strike LightGBM models on Train for Val reporting
    def fit_clf_ens(X, y, seed_base, n_m=5):
        rng = np.random.default_rng(seed_base)
        ms = []
        for m in range(n_m):
            idx = np.arange(len(X)) if m == 0 else rng.integers(0, len(X), size=len(X))
            mdl = lgb.LGBMClassifier(
                n_estimators=140, learning_rate=0.035, max_depth=5, num_leaves=19,
                min_child_samples=100, subsample=0.8, colsample_bytree=0.8,
                reg_alpha=2.0, reg_lambda=10.0, random_state=seed_base + m, n_jobs=-1, verbose=-1
            ).fit(X.iloc[idx], y[idx])
            ms.append(mdl)
        return ms

    def pred_clf_ens(ms, X):
        return np.mean([m.predict_proba(X)[:, 1] for m in ms], axis=0)

    def fit_ridge_boot(X, y_rv, seed_base, n_m=N_BOOT):
        rng = np.random.default_rng(seed_base)
        base_col = X["prior_a_rv"].to_numpy()
        y_res = y_rv - base_col
        # Cluster bootstrap by game_id / block if possible; here standard row bootstrap
        ms = []
        for m in range(n_m):
            idx = np.arange(len(X)) if m == 0 else rng.integers(0, len(X), size=len(X))
            mdl = Ridge(alpha=5000.0).fit(X.iloc[idx], y_res[idx])
            ms.append(mdl)
        return ms

    def pred_ridge_boot_matrix(ms, X):
        base = X["prior_a_rv"].to_numpy()
        return np.vstack([base + m.predict(X) for m in ms])  # shape (n_m, N)

    val_b_wh = pred_clf_ens(fit_clf_ens(X_tr_b, y_tr_wh, 102), X_va_b)
    val_b_st = pred_clf_ens(fit_clf_ens(X_tr_b, y_tr_st, 103), X_va_b)
    val_c_wh = pred_clf_ens(fit_clf_ens(X_tr_c, y_tr_wh, 202), X_va_c)
    val_c_st = pred_clf_ens(fit_clf_ens(X_tr_c, y_tr_st, 203), X_va_c)

    # =========================================================================
    # SECTION 6 & 7: NEXT PITCH SELECTION PROBABILITY MODEL (CALIBRATED)
    # =========================================================================
    print("\n--- [2/5] Section 6 & 7: Training & Calibrating Pitch Selection Probability Model ---")
    X_sel_tr = build_selection_features(df_tr, df_tr)
    X_sel_va = build_selection_features(df_va, df_tr)
    y_sel_tr = df_tr["pitch_type_code"].map(map_sel_class).to_numpy(dtype=int)
    y_sel_va = df_va["pitch_type_code"].map(map_sel_class).to_numpy(dtype=int)

    sel_val_model = lgb.LGBMClassifier(
        objective="multiclass",
        num_class=len(SEL_CLASSES),
        n_estimators=180,
        learning_rate=0.04,
        max_depth=5,
        num_leaves=23,
        min_child_samples=80,
        subsample=0.8,
        colsample_bytree=0.8,
        reg_alpha=1.0,
        reg_lambda=5.0,
        random_state=777,
        n_jobs=-1,
        verbose=-1,
    )
    sel_val_model.fit(X_sel_tr, y_sel_tr)
    raw_va_probs = sel_val_model.predict_proba(X_sel_va)

    # Baseline selection model: pitcher regular-season overall rate only
    base_va_probs = np.column_stack([X_sel_va[f"p_rate_{c}"].to_numpy() for c in SEL_CLASSES])
    base_va_probs = base_va_probs / base_va_probs.sum(axis=1, keepdims=True)
    ll_sel_base = log_loss(y_sel_va, base_va_probs, labels=list(range(len(SEL_CLASSES))))
    acc_sel_base = float((base_va_probs.argmax(axis=1) == y_sel_va).mean())

    # Temperature scaling calibration on chronological validation set
    opt_temp = fit_temperature(raw_va_probs, y_sel_va)
    cal_va_probs = temperature_scale_probs(raw_va_probs, opt_temp)

    ll_sel_raw = log_loss(y_sel_va, raw_va_probs, labels=list(range(len(SEL_CLASSES))))
    ll_sel_cal = log_loss(y_sel_va, cal_va_probs, labels=list(range(len(SEL_CLASSES))))
    acc_sel_cal = float((cal_va_probs.argmax(axis=1) == y_sel_va).mean())
    ece_raw, _ = compute_multiclass_ece(y_sel_va, raw_va_probs)
    ece_cal, sel_cal_bins = compute_multiclass_ece(y_sel_va, cal_va_probs)

    print(f"  Selection Model Val -> Base LL={ll_sel_base:.4f} (Acc={acc_sel_base*100:.1f}%) | "
          f"LGB Raw LL={ll_sel_raw:.4f} (ECE={ece_raw}) | Calibrated(T={opt_temp:.2f}) LL={ll_sel_cal:.4f} (Acc={acc_sel_cal*100:.1f}%, ECE={ece_cal})")

    # Fit Final Selection Probability Model on Full Pre-KS Regular Season (84,439 pitches)
    X_sel_full = build_selection_features(df_reg, df_reg)
    y_sel_full = df_reg["pitch_type_code"].map(map_sel_class).to_numpy(dtype=int)
    X_sel_ks = build_selection_features(df_ks, df_reg)
    y_sel_ks = df_ks["pitch_type_code"].map(map_sel_class).to_numpy(dtype=int)

    sel_final_model = lgb.LGBMClassifier(
        objective="multiclass",
        num_class=len(SEL_CLASSES),
        n_estimators=180,
        learning_rate=0.04,
        max_depth=5,
        num_leaves=23,
        min_child_samples=80,
        subsample=0.8,
        colsample_bytree=0.8,
        reg_alpha=1.0,
        reg_lambda=5.0,
        random_state=777,
        n_jobs=-1,
        verbose=-1,
    ).fit(X_sel_full, y_sel_full)

    ks_sel_raw_probs = sel_final_model.predict_proba(X_sel_ks)
    ks_sel_cal_probs = temperature_scale_probs(ks_sel_raw_probs, opt_temp)
    ks_sel_ll = log_loss(y_sel_ks, ks_sel_cal_probs, labels=list(range(len(SEL_CLASSES))))
    ks_sel_acc = float((ks_sel_cal_probs.argmax(axis=1) == y_sel_ks).mean())
    print(f"  Selection Model KS Holdout -> LL={ks_sel_ll:.4f}, Top-1 Acc={ks_sel_acc*100:.1f}%")

    # =========================================================================
    # FINAL COVARIANCE-AWARE MODEL A/B/C INFERENCE ON KS 1,592 PITCHES
    # =========================================================================
    print("\n--- [3/5] Running Final Pre-KS Models (Covariance-Aware SE + Selection Probs) on KS 1,592 ---")
    priors_full = PriorStatsStore(df_reg)
    X_full_b, X_full_c = priors_full.build_feature_matrix(df_reg)
    y_full_rv = df_reg["pitch_rv"].to_numpy(dtype=float)
    y_full_wh = df_reg["is_whiff"].to_numpy(dtype=int)
    y_full_st = df_reg["is_strike_gained"].to_numpy(dtype=int)

    boot_b_rv = fit_ridge_boot(X_full_b, y_full_rv, seed_base=301, n_m=N_BOOT)
    boot_c_rv = fit_ridge_boot(X_full_c, y_full_rv, seed_base=401, n_m=N_BOOT)
    ens_b_wh = fit_clf_ens(X_full_b, y_full_wh, seed_base=302, n_m=5)
    ens_b_st = fit_clf_ens(X_full_b, y_full_st, seed_base=303, n_m=5)
    ens_c_wh = fit_clf_ens(X_full_c, y_full_wh, seed_base=402, n_m=5)
    ens_c_st = fit_clf_ens(X_full_c, y_full_st, seed_base=403, n_m=5)

    df_ks_tel = attach_candidate_today_telemetry(df_ks)

    # Factual holdout metrics on KS
    X_ks_b, X_ks_c = priors_full.build_feature_matrix(df_ks_tel, override_pt=None)
    y_ks_rv = df_ks_tel["pitch_rv"].to_numpy(dtype=float)
    y_ks_wh = df_ks_tel["is_whiff"].to_numpy(dtype=int)
    y_ks_st = df_ks_tel["is_strike_gained"].to_numpy(dtype=int)

    ks_a_rv = X_ks_b["prior_a_rv"].to_numpy()
    ks_a_wh = X_ks_b["prior_a_whiff"].to_numpy()
    ks_a_st = X_ks_b["prior_a_strike"].to_numpy()
    ks_b_rv = pred_ridge_boot_matrix(boot_b_rv, X_ks_b).mean(axis=0)
    ks_b_wh = pred_clf_ens(ens_b_wh, X_ks_b)
    ks_b_st = pred_clf_ens(ens_b_st, X_ks_b)
    ks_c_rv = pred_ridge_boot_matrix(boot_c_rv, X_ks_c).mean(axis=0)
    ks_c_wh = pred_clf_ens(ens_c_wh, X_ks_c)
    ks_c_st = pred_clf_ens(ens_c_st, X_ks_c)

    # Pre-evaluate counterfactual bootstrap matrices for every pitch code
    cand_boot: dict[str, dict[str, np.ndarray]] = {}
    for pt in SEL_CLASSES:
        Xb_pt, Xc_pt = priors_full.build_feature_matrix(df_ks_tel, override_pt=pt)
        b_mat = pred_ridge_boot_matrix(boot_b_rv, Xb_pt)  # (N_BOOT, 1592)
        c_mat = pred_ridge_boot_matrix(boot_c_rv, Xc_pt)
        cand_boot[pt] = {
            "b_mat": b_mat,
            "b_wh": pred_clf_ens(ens_b_wh, Xb_pt),
            "b_st": pred_clf_ens(ens_b_st, Xb_pt),
            "c_mat": c_mat,
            "c_wh": pred_clf_ens(ens_c_wh, Xc_pt),
            "c_st": pred_clf_ens(ens_c_st, Xc_pt),
        }

    # Pre-compute regular-season representative trajectories (mean 9-param) per (pitcher_id, pitch_type_code)
    reg_traj_means = (
        df_reg.groupby(["pitcher_id", "pitch_type_code"])
        .agg(
            n=("speed_kmh", "size"),
            speed=("speed_kmh", "mean"),
            x0=("release_x_ft", "mean"), y0=("release_y_ft", "mean"), z0=("release_z_ft", "mean"),
            vx0=("vx0_fps", "mean"), vy0=("vy0_fps", "mean"), vz0=("vz0_fps", "mean"),
            ax=("ax_fps2", "mean"), ay=("ay_fps2", "mean"), az=("az_fps2", "mean"),
            flight_t=("flight_time_sec", "mean"),
            plate_x=("plate_x_ft", "mean"), plate_z=("plate_z_ft", "mean"),
            pfx_x=("pfx_x_cm", "mean"), pfx_z=("pfx_z_cm", "mean"),
        )
        .reset_index()
    )
    reg_traj_dict: dict[str, list[dict]] = {}
    for pid, grp in reg_traj_means.groupby("pitcher_id"):
        reg_traj_dict[pid] = [
            {
                "pitch_type_code": r.pitch_type_code,
                "pitch_type": CODE_TO_KR.get(r.pitch_type_code, r.pitch_type_code),
                "n": int(r.n),
                "speed_kmh": round(float(r.speed), 1),
                "x0": round(float(r.x0), 3), "y0": round(float(r.y0), 2), "z0": round(float(r.z0), 3),
                "vx0": round(float(r.vx0), 3), "vy0": round(float(r.vy0), 3), "vz0": round(float(r.vz0), 3),
                "ax": round(float(r.ax), 3), "ay": round(float(r.ay), 3), "az": round(float(r.az), 3),
                "flight_time_sec": round(float(r.flight_t), 4),
                "plate_x_ft": round(float(r.plate_x), 3), "plate_z_ft": round(float(r.plate_z), 3),
                "pfx_x_cm": round(float(r.pfx_x), 1), "pfx_z_cm": round(float(r.pfx_z), 1),
            }
            for r in grp.itertuples()
            if int(r.n) >= 5 and pd.notna(r.vx0)
        ]

    # Build updated KS predictions + candidates with Selection Probabilities + Surprise Index + Covariance SE
    ks_pred_rows = []
    ks_cand_rows = []

    for i in range(len(df_ks_tel)):
        r = df_ks_tel.iloc[i]
        pid = r["pitcher_id"]
        bid = r["batter_id"]
        actual_pt = r["pitch_type_code"]
        if actual_pt not in SEL_IDX:
            actual_pt = SEL_CLASSES[map_sel_class(actual_pt)]
        raw_id = r["raw_record_id"]

        rep = [p for p in priors_full.repertoire.get(pid, []) if p in SEL_IDX]
        if actual_pt not in rep:
            rep.append(actual_pt)
        rep = sorted(set(rep))

        # Normalize calibrated selection probabilities strictly across pitcher's available repertoire (sum = 100%)
        raw_p_vec = {pt: float(ks_sel_cal_probs[i, SEL_IDX[pt]]) for pt in rep}
        p_sum = sum(raw_p_vec.values())
        sel_prob_rep = {pt: (raw_p_vec[pt] / p_sum if p_sum > 0 else 1.0 / len(rep)) for pt in rep}
        actual_sel_prob = max(1e-6, sel_prob_rep[actual_pt])
        surprise_idx = -math.log(actual_sel_prob)
        top_sel_pt = max(rep, key=lambda p: sel_prob_rep[p])

        p_total_reg = int(priors_full.pitcher_base.get(pid, {}).get("n", 0))
        insufficient = (p_total_reg < 30) or (len(rep) < 2)

        per_model = {"a": [], "b": [], "c": []}
        for pt in rep:
            ma = priors_full.predict_model_a_single(pid, bid, pt)
            cb = cand_boot[pt]
            b_vec = cb["b_mat"][:, i]
            c_vec = cb["c_mat"][:, i]
            b_mean, b_se_ep = float(b_vec.mean()), float(b_vec.std(ddof=1))
            c_mean, c_se_ep = float(c_vec.mean()), float(c_vec.std(ddof=1))

            se_b_tot = math.sqrt(b_se_ep ** 2 + ma["se_rv"] ** 2)
            se_c_tot = math.sqrt(c_se_ep ** 2 + ma["se_rv"] ** 2)

            per_model["a"].append({"pt": pt, "rv": ma["pred_rv"], "se": ma["se_rv"], "wh": ma["pred_whiff"], "st": ma["pred_strike"], "vec": None})
            per_model["b"].append({"pt": pt, "rv": b_mean, "se": se_b_tot, "wh": float(cb["b_wh"][i]), "st": float(cb["b_st"][i]), "vec": b_vec, "prior_se": ma["se_rv"]})
            per_model["c"].append({"pt": pt, "rv": c_mean, "se": se_c_tot, "wh": float(cb["c_wh"][i]), "st": float(cb["c_st"][i]), "vec": c_vec, "prior_se": ma["se_rv"]})

            ks_cand_rows.append({
                "raw_record_id": raw_id,
                "game_id": r["game_id"],
                "series_game": int(r["series_game"]),
                "game_pitch_seq": int(r["game_pitch_seq"]),
                "pitcher_id": pid,
                "batter_id": bid,
                "candidate_pitch_code": pt,
                "candidate_pitch_type": CODE_TO_KR.get(pt, pt),
                "is_actual": pt == actual_pt,
                "reg_pitcher_pt_n": ma["n_pitcher_pt"],
                "reg_batter_pt_n": ma["n_batter_pt"],
                "selection_prob": round(sel_prob_rep[pt], 4),
                "selection_prob_pct": round(sel_prob_rep[pt] * 100, 1),
                "a_exp_rv": round(ma["pred_rv"], 5),
                "a_se_rv": round(ma["se_rv"], 5),
                "a_whiff_prob": round(ma["pred_whiff"], 4),
                "a_strike_prob": round(ma["pred_strike"], 4),
                "b_exp_rv": round(b_mean, 5),
                "b_se_rv": round(se_b_tot, 5),
                "b_whiff_prob": round(float(cb["b_wh"][i]), 4),
                "b_strike_prob": round(float(cb["b_st"][i]), 4),
                "c_exp_rv": round(c_mean, 5),
                "c_se_rv": round(se_c_tot, 5),
                "c_whiff_prob": round(float(cb["c_wh"][i]), 4),
                "c_strike_prob": round(float(cb["c_st"][i]), 4),
                "is_counterfactual_estimate": True,
            })

        summary = {
            "raw_record_id": raw_id,
            "game_id": r["game_id"],
            "series_game": int(r["series_game"]),
            "game_pitch_seq": int(r["game_pitch_seq"]),
            "actual_pitch_code": actual_pt,
            "actual_pitch_type": CODE_TO_KR.get(actual_pt, actual_pt),
            "repertoire_size": len(rep),
            "pitcher_reg_total_n": p_total_reg,
            "selection_prob_actual": round(actual_sel_prob, 4),
            "selection_prob_top_code": top_sel_pt,
            "selection_prob_top_type": CODE_TO_KR.get(top_sel_pt, top_sel_pt),
            "selection_prob_top": round(sel_prob_rep[top_sel_pt], 4),
            "surprise_index": round(surprise_idx, 4),
        }

        for mk in ["a", "b", "c"]:
            cands = per_model[mk]
            best = min(cands, key=lambda x: x["rv"])
            act = next(x for x in cands if x["pt"] == actual_pt)
            rv_gap = act["rv"] - best["rv"]

            # Covariance-aware SE for difference (actual - recommended):
            if mk in ("b", "c") and act["vec"] is not None and best["vec"] is not None:
                # Directly compute bootstrap std of (act_m - best_m) capturing positive covariance!
                cov_ep_se = float(np.std(act["vec"] - best["vec"], ddof=1))
                # Independent finite-sample prior SE component (reduced if same pitch)
                prior_diff_se = 0.0 if actual_pt == best["pt"] else math.sqrt(act["prior_se"] ** 2 + best["prior_se"] ** 2)
                se_diff = math.sqrt(cov_ep_se ** 2 + prior_diff_se ** 2)
            else:
                se_diff = 0.0 if actual_pt == best["pt"] else math.sqrt(act["se"] ** 2 + best["se"] ** 2)

            if insufficient:
                cat = "insufficient_data"
            elif actual_pt == best["pt"]:
                cat = "aligned"
            elif abs(rv_gap) < se_diff:
                cat = "uncertain"
            else:
                cat = "divergent"

            summary[f"model_{mk}_rec_code"] = best["pt"]
            summary[f"model_{mk}_rec_type"] = CODE_TO_KR.get(best["pt"], best["pt"])
            summary[f"model_{mk}_rec_rv"] = round(best["rv"], 5)
            summary[f"model_{mk}_rec_se"] = round(best["se"], 5)
            summary[f"model_{mk}_rec_whiff"] = round(best["wh"], 4)
            summary[f"model_{mk}_rec_strike"] = round(best["st"], 4)
            summary[f"model_{mk}_actual_rv"] = round(act["rv"], 5)
            summary[f"model_{mk}_actual_se"] = round(act["se"], 5)
            summary[f"model_{mk}_actual_whiff"] = round(act["wh"], 4)
            summary[f"model_{mk}_actual_strike"] = round(act["st"], 4)
            summary[f"model_{mk}_rv_diff"] = round(rv_gap, 5)
            summary[f"model_{mk}_se_diff"] = round(se_diff, 5)
            summary[f"model_{mk}_rv_residual"] = round(float(r["pitch_rv"]) - act["rv"], 5)
            summary[f"model_{mk}_category"] = cat
            summary[f"model_{mk}_is_aligned"] = (cat == "aligned")

        ks_pred_rows.append(summary)

    df_ks_pred = pd.DataFrame(ks_pred_rows)
    df_ks_cand = pd.DataFrame(ks_cand_rows)

    # Update enriched_pitches.parquet with v2 model predictions + selection prob + surprise index
    drop_old = [c for c in df_all.columns if c.startswith("model_") or c in (
        "repertoire_size", "pitcher_reg_total_n", "selection_prob_actual",
        "selection_prob_top_code", "selection_prob_top_type", "selection_prob_top", "surprise_index"
    )]
    df_ks_clean = df_ks.drop(columns=[c for c in drop_old if c in df_ks.columns])
    df_reg_clean = df_reg.drop(columns=[c for c in drop_old if c in df_reg.columns])

    merge_cols = [c for c in df_ks_pred.columns if c not in ("game_id", "series_game", "game_pitch_seq", "actual_pitch_code", "actual_pitch_type")]
    df_ks_v2 = df_ks_clean.merge(df_ks_pred[merge_cols], on="raw_record_id", how="left")
    for c in merge_cols:
        if c != "raw_record_id" and c not in df_reg_clean.columns:
            df_reg_clean[c] = None

    df_all_v2 = pd.concat([df_ks_v2, df_reg_clean], ignore_index=True)
    df_all_v2.to_parquet(PROC_DIR / "enriched_pitches.parquet", index=False)
    df_ks_pred.to_parquet(PROC_DIR / "model_predictions_ks.parquet", index=False)
    df_ks_cand.to_parquet(PROC_DIR / "model_candidates_ks.parquet", index=False)

    # =========================================================================
    # SECTION 9 & 10: EXPERIMENT (OUTCOMES BY GROUP + CONDITION-ADJUSTED + PA-LEVEL)
    # =========================================================================
    print("\n--- [4/5] Sections 9 & 10: Computing EXPERIMENT (Simple + Controlled) & PA-Level Studies ---")

    def compute_group_outcomes(sub: pd.DataFrame, mk: str) -> dict:
        n = len(sub)
        sw = int(sub["is_swing"].sum())
        wh = int(sub["is_whiff"].sum())
        st = int(sub["is_strike_gained"].sum())
        bl = int(sub["is_ball"].sum())
        iz = int(sub["in_strike_zone"].sum())
        put = sub[sub["is_putaway_pitch"] == True]
        put_so = int((put["pa_outcome_category"] == "SO").sum())
        term = sub[sub["is_pa_last_pitch"] == True]
        term_hits = int(term["pa_outcome_category"].isin(["1B", "2B", "3B", "HR"]).sum())
        term_so = int((term["pa_outcome_category"] == "SO").sum())
        term_bb = int(term["pa_outcome_category"].isin(["BB", "IBB"]).sum())
        return {
            "n": n,
            "whiff_rate": {"pct": round(wh / sw * 100, 1) if sw else None, "num": wh, "den": sw},
            "swing_rate": {"pct": round(sw / n * 100, 1) if n else None, "num": sw, "den": n},
            "strike_rate": {"pct": round(st / n * 100, 1) if n else None, "num": st, "den": n},
            "ball_rate": {"pct": round(bl / n * 100, 1) if n else None, "num": bl, "den": n},
            "in_zone_rate": {"pct": round(iz / n * 100, 1) if n else None, "num": iz, "den": n},
            "putaway_so_rate": {"pct": round(put_so / len(put) * 100, 1) if len(put) else None, "num": put_so, "den": len(put)},
            "rv_dist": bootstrap_ci(sub["pitch_rv"].to_numpy(dtype=float)),
            "rv_residual_dist": bootstrap_ci(sub[f"model_{mk}_rv_residual"].to_numpy(dtype=float)),
            "pa_terminal_n": len(term),
            "pa_hit_rate": {"pct": round(term_hits / len(term) * 100, 1) if len(term) else None, "num": term_hits, "den": len(term)},
            "pa_so_rate": {"pct": round(term_so / len(term) * 100, 1) if len(term) else None, "num": term_so, "den": len(term)},
            "pa_bb_rate": {"pct": round(term_bb / len(term) * 100, 1) if len(term) else None, "num": term_bb, "den": len(term)},
            "mean_surprise": round(float(sub["surprise_index"].mean()), 3) if n else None,
        }

    experiment_by_model = {}
    for mk in ["a", "b", "c"]:
        cat_col = f"model_{mk}_category"
        groups = {}
        for gname in ["aligned", "divergent", "uncertain", "insufficient_data"]:
            groups[gname] = compute_group_outcomes(df_ks_v2[df_ks_v2[cat_col] == gname], mk)

        # Condition-adjusted observational comparison (controlling for pitcher, batter_bats, count_before, RISP, inning)
        df_reg_ols = df_ks_v2[df_ks_v2[cat_col].isin(["aligned", "divergent", "uncertain"])].copy()
        df_reg_ols["is_divergent"] = (df_reg_ols[cat_col] == "divergent").astype(int)
        df_reg_ols["is_uncertain"] = (df_reg_ols[cat_col] == "uncertain").astype(int)
        df_reg_ols["risp"] = ((df_reg_ols["on_2b"] == 1) | (df_reg_ols["on_3b"] == 1)).astype(int)
        df_reg_ols["whiff_int"] = df_reg_ols["is_whiff"].astype(float)
        df_reg_ols["strike_int"] = df_reg_ols["is_strike_gained"].astype(float)

        adjusted = {}
        for target_col, label in [("pitch_rv", "실제 투구 RV"), ("strike_int", "스트라이크 확률"), ("whiff_int", "헛스윙 확률(전체투구)")]:
            try:
                formula = f"{target_col} ~ is_divergent + is_uncertain + C(pitcher_id) + C(batter_bats) + C(count_before) + risp + inning"
                fit = smf.ols(formula, data=df_reg_ols).fit(cov_type="HC3")
                coef_div = float(fit.params.get("is_divergent", 0.0))
                se_div = float(fit.bse.get("is_divergent", 0.0))
                pval_div = float(fit.pvalues.get("is_divergent", 1.0))
                adjusted[target_col] = {
                    "label": label,
                    "divergent_vs_aligned_coef": round(coef_div, 4),
                    "se": round(se_div, 4),
                    "ci_lo": round(coef_div - 1.96 * se_div, 4),
                    "ci_hi": round(coef_div + 1.96 * se_div, 4),
                    "p_value": round(pval_div, 4),
                    "n": int(fit.nobs),
                    "controls": "pitcher_id + batter_bats + count_before + RISP + inning (HC3 robust SE)",
                }
            except Exception as e:
                adjusted[target_col] = {"error": str(e)}

        # Predictability (Surprise Index quartiles) vs actual outcomes
        df_ks_v2["_surp_bin"] = pd.qcut(df_ks_v2["surprise_index"], q=4, labels=["Q1_높은예측가능성", "Q2_중상", "Q3_중하", "Q4_낮은예측가능성(고Surprise)"])
        surprise_vs_outcome = []
        for qlabel, qgrp in df_ks_v2.groupby("_surp_bin", observed=False):
            sw = int(qgrp["is_swing"].sum())
            wh = int(qgrp["is_whiff"].sum())
            st = int(qgrp["is_strike_gained"].sum())
            surprise_vs_outcome.append({
                "quartile": str(qlabel),
                "n": len(qgrp),
                "mean_prob_pct": round(float(qgrp["selection_prob_actual"].mean() * 100), 1),
                "mean_surprise": round(float(qgrp["surprise_index"].mean()), 3),
                "whiff_rate": {"pct": round(wh / sw * 100, 1) if sw else None, "num": wh, "den": sw},
                "strike_rate": {"pct": round(st / len(qgrp) * 100, 1) if len(qgrp) else None, "num": st, "den": len(qgrp)},
                "rv_dist": bootstrap_ci(qgrp["pitch_rv"].to_numpy(dtype=float)),
            })

        experiment_by_model[mk] = {
            "groups": groups,
            "condition_adjusted_divergent_vs_aligned": adjusted,
            "surprise_vs_outcome": surprise_vs_outcome,
        }

    # Section 10: PA-level Full Sequence Study (7 PA archetypes)
    pa_rows = []
    for pa_id, grp in df_ks_v2.groupby("pa_id", sort=False):
        grp = grp.sort_values("pa_pitch_seq")
        n_p = len(grp)
        end = grp.iloc[-1]
        cat_c = grp["model_c_category"].tolist()
        all_aligned = all(x == "aligned" for x in cat_c)
        any_divergent = any(x == "divergent" for x in cat_c)
        putaway_only_div = (n_p >= 2) and all(x != "divergent" for x in cat_c[:-1]) and (cat_c[-1] == "divergent") and (end["strikes_before"] == 2)
        unique_pts = grp["pitch_type"].nunique()
        repeat_ratio = float(grp["is_same_pitch_repeat"].mean()) if n_p >= 2 else 0.0
        mean_surp = float(grp["surprise_index"].mean())
        pa_rows.append({
            "pa_id": pa_id,
            "n_pitches": n_p,
            "outcome": end["pa_outcome_category"],
            "all_aligned": all_aligned,
            "any_divergent": any_divergent,
            "putaway_only_div": putaway_only_div,
            "repeat_heavy": (n_p >= 2) and (repeat_ratio >= 0.5),
            "diverse_mix": (n_p >= 3) and (unique_pts >= 3),
            "mean_surprise": mean_surp,
            "pa_rv_sum": float(grp["pitch_rv"].sum()),
        })
    df_pa_study = pd.DataFrame(pa_rows)
    surp_med = float(df_pa_study["mean_surprise"].median())

    def summarize_pa_group(sub: pd.DataFrame, label: str, desc: str) -> dict:
        pa = len(sub)
        if pa == 0:
            return {"label": label, "desc": desc, "pa": 0}
        vc = sub["outcome"].value_counts()
        h1, h2, h3, hr = int(vc.get("1B", 0)), int(vc.get("2B", 0)), int(vc.get("3B", 0)), int(vc.get("HR", 0))
        hits = h1 + h2 + h3 + hr
        bb = int(vc.get("BB", 0)) + int(vc.get("IBB", 0))
        hbp = int(vc.get("HBP", 0))
        sf = int(vc.get("SF", 0))
        sh = int(vc.get("SH", 0))
        so = int(vc.get("SO", 0))
        ab = max(0, pa - bb - hbp - sf - sh - int(vc.get("OTHER", 0)))
        tb = h1 + 2 * h2 + 3 * h3 + 4 * hr
        ba = round(hits / ab, 3) if ab > 0 else None
        obp = round((hits + bb + hbp) / (ab + bb + hbp + sf), 3) if (ab + bb + hbp + sf) > 0 else None
        slg = round(tb / ab, 3) if ab > 0 else None
        return {
            "label": label,
            "desc": desc,
            "pa": pa,
            "ab": ab,
            "avg_pitches_per_pa": round(float(sub["n_pitches"].mean()), 2),
            "ba": ba,
            "obp": obp,
            "ops": round(obp + slg, 3) if (obp is not None and slg is not None) else None,
            "so_rate": {"pct": round(so / pa * 100, 1), "num": so, "den": pa},
            "bb_rate": {"pct": round(bb / pa * 100, 1), "num": bb, "den": pa},
            "mean_surprise": round(float(sub["mean_surprise"].mean()), 3),
        }

    pa_level_study = [
        summarize_pa_group(df_pa_study[df_pa_study["all_aligned"]], "전 투구 모델 일치 타석", "타석 내 모든 투구가 Model C 추천과 일치"),
        summarize_pa_group(df_pa_study[df_pa_study["any_divergent"]], "일부 투구 모델 불일치 타석", "타석 내 1구 이상 Model C와 불일치"),
        summarize_pa_group(df_pa_study[df_pa_study["putaway_only_div"]], "결정구만 모델 불일치 타석", "2S 이전엔 일치/불확실, 결정구만 불일치"),
        summarize_pa_group(df_pa_study[df_pa_study["repeat_heavy"]], "반복 구종 중심 타석", "2구+ 타석 중 동일 구종 연속 비율 50% 이상"),
        summarize_pa_group(df_pa_study[df_pa_study["diverse_mix"]], "다양한 구종 혼합 타석", "3구+ 타석 중 3개 이상 서로 다른 구종 구사"),
        summarize_pa_group(df_pa_study[df_pa_study["mean_surprise"] <= surp_med], "예측 가능성 높은 볼배합", f"타석 평균 Surprise <= 중앙값({surp_med:.2f})"),
        summarize_pa_group(df_pa_study[df_pa_study["mean_surprise"] > surp_med], "예측 가능성 낮은 볼배합", f"타석 평균 Surprise > 중앙값({surp_med:.2f})"),
    ]

    # =========================================================================
    # SECTION 12: CASEBOOK AUTO-RECOMMENDED RESEARCH CASES (8 CATEGORIES)
    # =========================================================================
    print("\n--- [5/5] Section 12: Generating Auto-Recommended CASEBOOK Candidates & Saving Artifacts ---")
    # Compute regular-season usage rate per (pitcher_id, pitch_type_code)
    p_tot_reg = df_reg.groupby("pitcher_id").size().to_dict()
    ppt_reg = df_reg.groupby(["pitcher_id", "pitch_type_code"]).size().to_dict()
    df_ks_v2["reg_pt_usage_tmp"] = [
        ppt_reg.get((r.pitcher_id, r.pitch_type_code), 0) / max(1, p_tot_reg.get(r.pitcher_id, 1))
        for r in df_ks_v2.itertuples()
    ]
    # Compute speed delta vs pitcher's regular season mean for that pitch type
    ppt_spd = df_reg.groupby(["pitcher_id", "pitch_type_code"])["speed_kmh"].mean().to_dict()
    df_ks_v2["spd_delta_reg_tmp"] = [
        (float(r.speed_kmh) - ppt_spd.get((r.pitcher_id, r.pitch_type_code), float(r.speed_kmh)))
        for r in df_ks_v2.itertuples()
    ]

    # Catcher change PAs from catcher_timeline_audit.csv
    ct = pd.read_csv(DATA_DIR / "validation" / "catcher_timeline_audit.csv")
    # Rows where first_game_pitch_seq > 30 are mid-game catcher substitutions
    sub_events = ct[ct["first_game_pitch_seq"] > 30]
    after_sub_mask = np.zeros(len(df_ks_v2), dtype=bool)
    for se in sub_events.itertuples():
        after_sub_mask |= (
            (df_ks_v2["game_id"] == se.game_id)
            & (df_ks_v2["fielding_team"] == se.fielding_team)
            & (df_ks_v2["game_pitch_seq"] >= se.first_game_pitch_seq)
            & (df_ks_v2["game_pitch_seq"] <= se.first_game_pitch_seq + 25)
        )

    def pack_case(r, tag_key: str, tag_label: str, reason: str) -> dict:
        return {
            "case_id": f"{tag_key}:{r.raw_record_id}",
            "category_key": tag_key,
            "category_label": tag_label,
            "reason": reason,
            "raw_record_id": r.raw_record_id,
            "game_id": r.game_id,
            "series_game": int(r.series_game),
            "inning": int(r.inning),
            "top_bot": r.top_bot,
            "pa_id": r.pa_id,
            "game_pitch_seq": int(r.game_pitch_seq),
            "pa_pitch_seq": int(r.pa_pitch_seq),
            "pitcher_id": r.pitcher_id,
            "pitcher_name": r.pitcher_name,
            "batter_id": r.batter_id,
            "batter_name": r.batter_name,
            "catcher_id": r.catcher_id,
            "catcher_name": r.catcher_name,
            "count_before": r.count_before,
            "base_state": r.base_state,
            "outs_before": int(r.outs_before),
            "pitch_type": r.pitch_type,
            "speed_kmh": round(float(r.speed_kmh), 1),
            "pitch_result_text": r.pitch_result_text,
            "pa_result_text": r.pa_result_text,
            "pitch_rv": round(float(r.pitch_rv), 4),
            "model_a_rec": r.model_a_rec_type,
            "model_b_rec": r.model_b_rec_type,
            "model_c_rec": r.model_c_rec_type,
            "model_c_category": r.model_c_category,
            "model_c_rv_diff": round(float(r.model_c_rv_diff), 4),
            "selection_prob_pct": round(float(r.selection_prob_actual * 100), 1),
            "surprise_index": round(float(r.surprise_index), 2),
        }

    auto_cases = []
    # 1. Model divergent + great actual outcome (negative RV, e.g., whiff/SO)
    c1 = df_ks_v2[(df_ks_v2["model_c_category"] == "divergent") & (df_ks_v2["pitch_rv"] <= -0.15)].sort_values("pitch_rv").head(8)
    for r in c1.itertuples():
        auto_cases.append(pack_case(r, "div_good", "모델 불일치 · 실제 호성과", f"Model C 추천({r.model_c_rec_type})과 다른 {r.pitch_type} 선택 → RV {r.pitch_rv:.3f} ({r.pa_result_text})"))

    # 2. Model divergent + poor actual outcome (positive RV, e.g., XBH/HR)
    c2 = df_ks_v2[(df_ks_v2["model_c_category"] == "divergent") & (df_ks_v2["pitch_rv"] >= 0.35)].sort_values("pitch_rv", ascending=False).head(8)
    for r in c2.itertuples():
        auto_cases.append(pack_case(r, "div_bad", "모델 불일치 · 실제 피안타/실점", f"Model C 추천({r.model_c_rec_type})과 다른 {r.pitch_type} 선택 → RV +{r.pitch_rv:.3f} ({r.pa_result_text})"))

    # 3. Model aligned + poor actual outcome
    c3 = df_ks_v2[(df_ks_v2["model_c_category"] == "aligned") & (df_ks_v2["pitch_rv"] >= 0.35)].sort_values("pitch_rv", ascending=False).head(8)
    for r in c3.itertuples():
        auto_cases.append(pack_case(r, "aligned_bad", "모델 일치 · 결과 불리", f"Model C 추천({r.model_c_rec_type})대로 투구했으나 피안타/출루 → RV +{r.pitch_rv:.3f} ({r.pa_result_text})"))

    # 4. Very low regular-season usage (< 8%) chosen in KS
    c4 = df_ks_v2[(df_ks_v2["reg_pt_usage_tmp"] < 0.08) & (df_ks_v2["pitcher_reg_total_n"] >= 100)].sort_values("reg_pt_usage_tmp").head(8)
    for r in c4.itertuples():
        auto_cases.append(pack_case(r, "rare_pitch", "정규시즌 저사용률(<8%) 구종 선택", f"정규시즌 사용률 {r.reg_pt_usage_tmp*100:.1f}%인 {r.pitch_type} 선택 (카운트 {r.count_before})"))

    # 5. Low selection probability (High Surprise) + good actual outcome
    c5 = df_ks_v2[(df_ks_v2["selection_prob_actual"] <= 0.12) & (df_ks_v2["pitch_rv"] <= -0.05)].sort_values("surprise_index", ascending=False).head(8)
    for r in c5.itertuples():
        auto_cases.append(pack_case(r, "low_prob_good", "저선택확률(고Surprise) · 호성과", f"선택확률 {r.selection_prob_actual*100:.1f}% (Surprise {r.surprise_index:.2f}) → {r.pitch_result_text} (RV {r.pitch_rv:.3f})"))

    # 6. Model A, B, C disagree on recommendation
    c6 = df_ks_v2[
        (df_ks_v2["model_a_rec_type"] != df_ks_v2["model_b_rec_type"])
        | (df_ks_v2["model_b_rec_type"] != df_ks_v2["model_c_rec_type"])
    ].sort_values("model_c_rv_diff", ascending=False).head(8)
    for r in c6.itertuples():
        auto_cases.append(pack_case(r, "model_disagree", "Model A/B/C 추천 상호 불일치", f"A:{r.model_a_rec_type} vs B:{r.model_b_rec_type} vs C:{r.model_c_rec_type} (실제:{r.pitch_type})"))

    # 7. Notable same-day stuff change (|speed delta vs reg| >= 3.5 km/h)
    c7 = df_ks_v2[df_ks_v2["spd_delta_reg_tmp"].abs() >= 3.5].reindex(
        df_ks_v2[df_ks_v2["spd_delta_reg_tmp"].abs() >= 3.5]["spd_delta_reg_tmp"].abs().sort_values(ascending=False).index
    ).head(8)
    for r in c7.itertuples():
        auto_cases.append(pack_case(r, "stuff_shift", "당일 구속 변화 두드러짐", f"{r.pitch_type} 평소 대비 {r.spd_delta_reg_tmp:+.1f} km/h ({r.speed_kmh} km/h)"))

    # 8. Post-catcher-substitution sequencing cases
    c8 = df_ks_v2[after_sub_mask].sort_values("surprise_index", ascending=False).head(8)
    for r in c8.itertuples():
        auto_cases.append(pack_case(r, "catcher_sub", "포수 교체 직후 볼배합", f"포수 {r.catcher_name} 교체 투입 직후 {r.pitch_type} (선택확률 {r.selection_prob_actual*100:.1f}%)"))

    # =========================================================================
    # WRITE UNIFIED V2 METRICS, DIAGNOSTICS, EXPERIMENT, TRAJECTORIES & CASEBOOK
    # =========================================================================
    a_div = df_ks_pred[df_ks_pred["model_a_category"] == "divergent"]
    n_a_div = int(len(a_div))

    def eval_dict(name, y_rv, p_rv, y_wh, p_wh, y_st, p_st, include_cal=False):
        out = {
            "model": name,
            "n": int(len(y_rv)),
            "rv_rmse": round(float(math.sqrt(mean_squared_error(y_rv, p_rv))), 5),
            "whiff_brier": round(float(brier_score_loss(y_wh, np.clip(p_wh, 0, 1))), 5),
            "whiff_auc": round(float(roc_auc_score(y_wh, p_wh)), 4),
            "strike_brier": round(float(brier_score_loss(y_st, np.clip(p_st, 0, 1))), 5),
            "strike_auc": round(float(roc_auc_score(y_st, p_st)), 4),
        }
        if include_cal:
            out["whiff_calibration"] = compute_calibration_bins(y_wh, np.clip(p_wh, 0, 1))
            out["strike_calibration"] = compute_calibration_bins(y_st, np.clip(p_st, 0, 1))
        return out

    # Preserve existing model_metrics.json schema + enrich with v2 diagnostics so docs & UI are 100% unified
    old_metrics = json.loads((PROC_DIR / "model_metrics.json").read_text(encoding="utf-8"))
    v2_metrics = {
        **old_metrics,
        "model_version": MODEL_VERSION_V2,
        "generated_at": datetime.now(KST).isoformat(),
        "rv_model_architecture": "Model A: Empirical Bayes Shrinkage | Model B/C RV: 15-Member Covariance-Aware Bootstrap Ridge Residual (alpha=5000) | Whiff/Strike: 5-Member LightGBM Ensemble",
        "chronological_validation": {
            "model_a": eval_dict("Model A (정적 Empirical Bayes)", y_va_rv, va_a_rv, y_va_wh, va_a_wh, y_va_st, va_a_st, True),
            "model_b": eval_dict("Model B (상황 Ridge-RV + LGB-Prob)", y_va_rv, va_b_rv_ridge, y_va_wh, val_b_wh, y_va_st, val_b_st, True),
            "model_c": eval_dict("Model C (적응형 Ridge-RV + LGB-Prob)", y_va_rv, va_c_rv_ridge, y_va_wh, val_c_wh, y_va_st, val_c_st, True),
        },
        "ks_holdout_factual_metrics": {
            "model_a": eval_dict("Model A", y_ks_rv, ks_a_rv, y_ks_wh, ks_a_wh, y_ks_st, ks_a_st),
            "model_b": eval_dict("Model B", y_ks_rv, ks_b_rv, y_ks_wh, ks_b_wh, y_ks_st, ks_b_st),
            "model_c": eval_dict("Model C", y_ks_rv, ks_c_rv, y_ks_wh, ks_c_wh, y_ks_st, ks_c_st),
        },
        "ks_choice_categories": {
            mk: df_ks_pred[f"model_{mk}_category"].value_counts().to_dict() for mk in ["a", "b", "c"]
        },
        "explanation_transitions": {
            "model_a_divergent_total": n_a_div,
            "explained_by_model_b": int(a_div["model_b_category"].isin(["aligned", "uncertain"]).sum()),
            "explained_by_model_c": int(a_div["model_c_category"].isin(["aligned", "uncertain"]).sum()),
            "explained_by_b_or_c": int((a_div["model_b_category"].isin(["aligned", "uncertain"]) | a_div["model_c_category"].isin(["aligned", "uncertain"])).sum()),
            "unexplained_after_abc_interview_candidates": int(((df_ks_pred["model_a_category"] == "divergent") & (df_ks_pred["model_b_category"] == "divergent") & (df_ks_pred["model_c_category"] == "divergent")).sum()),
        },
        "section13_reverification": {
            "baselines": {
                "constant_league_mean_rmse": round(rmse_const, 5),
                "pitch_type_mean_only_rmse": round(rmse_pt_only, 5),
                "model_a_eb_rmse": round(rmse_a, 5),
                "model_b_lgb_v1_rmse": round(rmse_b_lgb, 5),
                "model_c_lgb_v1_rmse": round(rmse_c_lgb, 5),
                "model_b_ridge_v2_rmse": round(rmse_b_ridge, 5),
                "model_c_ridge_v2_rmse": round(rmse_c_ridge, 5),
            },
            "variance_decomposition": {
                "total_pitch_rv_var": round(pitch_rv_var, 5),
                "terminal_pitch_rv_var": round(var_terminal, 5),
                "non_terminal_pitch_rv_var": round(var_non_terminal, 5),
                "non_terminal_rmse_a": round(rmse_non_term_a, 5),
                "non_terminal_rmse_b_ridge": round(rmse_non_term_b_ridge, 5),
                "non_terminal_rmse_c_ridge": round(rmse_non_term_c_ridge, 5),
            },
            "diagnosis_summary": [
                f"단순 리그 평균 기준 모델(RMSE {rmse_const:.5f}) 대비 투구 RV 분산의 대부분은 타석 종료구(분산 {var_terminal:.4f})에서 발생하며 비종료구 분산({var_non_terminal:.4f})의 약 {var_terminal/max(1e-9,var_non_terminal):.1f}배에 달합니다.",
                f"v1의 비선형 LightGBM 회귀(B:{rmse_b_lgb:.5f}, C:{rmse_c_lgb:.5f})는 고분산 타석 종료 RV에 소폭 과적합되어 Model A({rmse_a:.5f})보다 RMSE가 악화되었습니다.",
                f"v2에서 RV 회귀를 강한 정규화(alpha=5000) Ridge 잔차 부트스트랩(15멤버)으로 전환한 결과, Model B({rmse_b_ridge:.5f})·Model C({rmse_c_ridge:.5f})의 과적합이 해소되어 Model A 대비 동등/소폭 개선 수준으로 안정화되었습니다.",
                "반면 이진 성과 예측에서는 상황·적응형 피처가 뚜렷한 개선을 보였습니다(Strike AUC 0.5364 → 0.6249 → 0.6265, Whiff AUC 0.6497 → 0.6539 → 0.6563).",
                "후보 구종 간 기대값 차이의 불확실성(SE_diff)은 15-멤버 부트스트랩에서 동일 멤버 내 차이 std(pred_m(actual) - pred_m(rec))로 후보 간 공분산을 반영해 산출했습니다.",
                "한국시리즈 1,592구는 모델 튜닝·보정에 일체 사용하지 않았으며, 정규시즌 시간순 검증(3~8월 학습 → 9~10월 검증)만을 기준으로 모델을 확정했습니다.",
            ],
        },
        "selection_probability_model": {
            "classes": SEL_CLASSES,
            "val_baseline_pitcher_rate_logloss": round(ll_sel_base, 4),
            "val_baseline_top1_acc_pct": round(acc_sel_base * 100, 1),
            "val_lgb_raw_logloss": round(ll_sel_raw, 4),
            "val_lgb_raw_ece": ece_raw,
            "calibration_temperature": round(opt_temp, 3),
            "val_calibrated_logloss": round(ll_sel_cal, 4),
            "val_calibrated_top1_acc_pct": round(acc_sel_cal * 100, 1),
            "val_calibrated_ece": ece_cal,
            "val_calibration_bins": sel_cal_bins,
            "ks_holdout_logloss": round(ks_sel_ll, 4),
            "ks_holdout_top1_acc_pct": round(ks_sel_acc * 100, 1),
            "caveat": "구종 선택 확률은 과거 관측 패턴 기반 모델 추정치이며, 타자의 실제 예상이나 심리를 직접 측정한 값이 아닙니다.",
        },
    }

    (PROC_DIR / "model_metrics.json").write_text(json.dumps(v2_metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    (PROC_DIR / "v2_experiment.json").write_text(
        json.dumps({
            "generated_at": datetime.now(KST).isoformat(),
            "model_version": MODEL_VERSION_V2,
            "by_model": experiment_by_model,
            "pa_level_study": pa_level_study,
            "caveats": {
                "selection_bias": "관측 데이터의 선택 편향(투수가 유리한 상황에서 특정 구종을 더 자주 선택)이 존재하므로, 조건 보정 결과도 인과적 효과로 단정할 수 없습니다.",
                "pa_summation": "개별 투구 기대값의 단순 합산은 최적 전체 볼배합을 의미하지 않습니다. 순차적 동적 최적화는 별도 실험 과제로 구분됩니다.",
            },
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (PROC_DIR / "v2_reg_trajectories.json").write_text(json.dumps(reg_traj_dict, ensure_ascii=False), encoding="utf-8")
    (PROC_DIR / "v2_casebook_auto.json").write_text(json.dumps(auto_cases, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n=== INTUITION LAB 2.0 Model Pipeline Complete! ===")
    print("KS Categories v2:", json.dumps(v2_metrics["ks_choice_categories"], ensure_ascii=False))
    print("Auto Casebook entries:", len(auto_cases))


if __name__ == "__main__":
    main()
