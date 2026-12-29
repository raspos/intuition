"""
INTUITION LAB — Feature Enrichment & Quantitative Pitch-Selection Models (Model A / B / C)
Version: 1.0.0

Strictly preserves all raw and baseline normalized files under data/.
Writes enriched tables and model artifacts exclusively under data/processed/.

Anti-Leakage Guarantees:
1. Chronological validation split on 2026 Regular Season:
   - Train: 2026-03-28 ~ 2026-08-31
   - Val:   2026-09-01 ~ 2026-10-12
   - KS Holdout: 2026-11-03 ~ 2026-11-08 (never used for training or calibration)
2. Final KS inference models fit strictly on 2026 Regular Season (< 2026-11-03).
3. Actual pitch speed, location, movement, and release point of pitch t are NEVER
   used as input features to predict pitch t. Only pre-pitch observable features are used.
4. Counterfactual pitch expectations are explicitly labeled as model estimates.
"""

import json
import math
import warnings
from datetime import datetime, timezone, timedelta
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss, mean_squared_error, roc_auc_score

warnings.filterwarnings("ignore")

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
PROC_DIR = DATA_DIR / "processed"

MODEL_VERSION = "intuition-lab-v1.0.0"
VAL_CUTOFF_DATE = "2026-09-01"
KS_START_DATE = "2026-11-03"

# Standard KBO/MLB linear weights (runs above average, batter perspective; negative = good for pitcher)
EVENT_LW = {
    "OUT": -0.27,
    "SO": -0.28,
    "GDP": -0.45,
    "SH": -0.10,
    "SF": 0.15,
    "FC": -0.05,
    "ERR": 0.35,
    "BB": 0.33,
    "IBB": 0.30,
    "HBP": 0.35,
    "1B": 0.46,
    "2B": 0.77,
    "3B": 1.05,
    "HR": 1.40,
    "OTHER": 0.0,
}

# Standard count run-value baseline (empirical KBO 2026 calibration overrides this from train set)
DEFAULT_COUNT_RV = {
    "0-0": 0.000, "1-0": 0.036, "0-1": -0.041,
    "2-0": 0.095, "1-1": -0.015, "0-2": -0.103,
    "3-0": 0.195, "2-1": 0.032, "1-2": -0.082,
    "3-1": 0.145, "2-2": -0.044, "3-2": 0.062,
}

ALL_PITCH_CODES = ["FF", "SI", "FC", "SL", "ST", "CU", "KC", "CH", "FS", "KN"]
CODE_TO_KR = {
    "FF": "직구", "SI": "투심", "FC": "커터", "SL": "슬라이더", "ST": "스위퍼",
    "CU": "커브", "KC": "너클커브", "CH": "체인지업", "FS": "포크", "KN": "너클볼",
}


def classify_pa_outcome(text: str | None) -> str:
    if not isinstance(text, str) or not text:
        return "OTHER"
    b = text.split(" : ", 1)[-1]
    if "홈런" in b:
        return "HR"
    if "3루타" in b:
        return "3B"
    if "2루타" in b:
        return "2B"
    if "1루타" in b or "내야안타" in b or "번트 안타" in b or "안타" in b:
        return "1B"
    if "고의4구" in b or "고의사구" in b:
        return "IBB"
    if "볼넷" in b:
        return "BB"
    if "몸에 맞는" in b:
        return "HBP"
    if "삼진" in b or "스트라이크 낫" in b:
        return "SO"
    if "희생플라이" in b:
        return "SF"
    if "희생번트" in b:
        return "SH"
    if "병살" in b:
        return "GDP"
    if "실책" in b:
        return "ERR"
    if "야수선택" in b or "땅볼로 출루" in b:
        return "FC"
    if any(w in b for w in ("아웃", "플라이", "땅볼", "라인드라이브", "직선타", "파울플라이", "번트")):
        return "OUT"
    return "OTHER"


def assign_zone_cell(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.Series]:
    """
    Standard 17-inch strike zone: plate_x in [-0.7083, +0.7083], plate_z in [sz_bot, sz_top].
    Returns (in_strike_zone, zone_3x3_or_out, batter_relative_zone).
    Catcher view: negative X = left (3B side, inside to RHB), positive X = right (1B side, inside to LHB).
    """
    half_w = 0.7083
    px = df["plate_x_ft"].to_numpy()
    pz = df["plate_z_ft"].to_numpy()
    top = df["sz_top_ft"].to_numpy()
    bot = df["sz_bot_ft"].to_numpy()
    bats = df["batter_bats"].fillna("R").to_numpy()

    in_z = (np.abs(px) <= half_w) & (pz >= bot) & (pz <= top)
    valid = np.isfinite(px) & np.isfinite(pz) & np.isfinite(top) & np.isfinite(bot)

    cells = np.full(len(df), "UNKNOWN", dtype=object)
    rel_cells = np.full(len(df), "UNKNOWN", dtype=object)

    # 3x3 inside strike zone: row 0=top, 1=mid, 2=bot; col 0=left, 1=mid, 2=right (catcher view)
    z_height = np.where((top - bot) > 0.1, top - bot, 1.8)
    col_idx = np.clip(((px + half_w) / (2 * half_w) * 3).astype(int), 0, 2)
    row_idx = np.clip(((top - pz) / z_height * 3).astype(int), 0, 2)
    z_num = row_idx * 3 + col_idx + 1  # 1..9

    for i in range(len(df)):
        if not valid[i]:
            continue
        if in_z[i]:
            cells[i] = f"Z{z_num[i]}"
            # Batter-relative inside/middle/outside
            # Catcher view: RHB stands on left (neg X), so neg X is INSIDE for RHB; pos X is INSIDE for LHB
            rel_x = -px[i] if bats[i] == "L" else px[i]
            # Now rel_x < 0 => inside, rel_x > 0 => outside
            h_lbl = "IN" if rel_x < -half_w / 3 else ("OUT" if rel_x > half_w / 3 else "MID")
            v_lbl = "HIGH" if row_idx[i] == 0 else ("LOW" if row_idx[i] == 2 else "MID")
            rel_cells[i] = f"ZONE_{v_lbl}_{h_lbl}"
        else:
            # Outside strike zone
            if pz[i] > top[i]:
                cells[i] = "O_HIGH"
            elif pz[i] < bot[i]:
                cells[i] = "O_LOW"
            elif px[i] < -half_w:
                cells[i] = "O_LEFT"
            else:
                cells[i] = "O_RIGHT"

            rel_x = -px[i] if bats[i] == "L" else px[i]
            if pz[i] > top[i]:
                rel_cells[i] = "OUT_HIGH"
            elif pz[i] < bot[i]:
                rel_cells[i] = "OUT_LOW"
            elif rel_x < -half_w:
                rel_cells[i] = "OUT_INSIDE"
            else:
                rel_cells[i] = "OUT_OUTSIDE"

    return (
        pd.Series(in_z & valid, index=df.index),
        pd.Series(cells, index=df.index),
        pd.Series(rel_cells, index=df.index),
    )


def enrich_dataframe(df: pd.DataFrame, count_rv_map: dict[str, float]) -> pd.DataFrame:
    df = df.copy()
    # Ensure strict chronological sort within each game
    df = df.sort_values(["game_date", "game_id", "game_pitch_seq"]).reset_index(drop=True)

    df["pa_outcome_category"] = df["pa_result_text"].map(classify_pa_outcome)

    # Identify last pitch of each PA (prevents PA vs pitch metric confusion)
    max_seq_in_pa = df.groupby("pa_id")["pa_pitch_seq"].transform("max")
    df["is_pa_last_pitch"] = df["pa_pitch_seq"] == max_seq_in_pa

    # Strike gained & called strike indicators
    df["is_called_strike"] = df["pitch_result_raw"] == "T"
    df["is_foul"] = df["pitch_result_raw"].isin(["F", "W"])
    df["is_ball"] = df["pitch_result_raw"] == "B"
    df["is_strike_gained"] = (
        df["pitch_result_raw"].isin(["T", "S", "V", "W"])
        | ((df["pitch_result_raw"] == "F") & (df["strikes_before"] < 2))
        | ((df["pitch_result_raw"] == "H") & df["pa_outcome_category"].isin(["OUT", "GDP", "SH"]))
    )

    # Zone classification
    df["in_strike_zone"], df["zone_cell"], df["zone_batter_rel"] = assign_zone_cell(df)

    # Platoon / Matchup
    df["platoon_matchup"] = df["pitcher_throws"].fillna("?") + "v" + df["batter_bats"].fillna("?")
    df["platoon_same_hand"] = (df["pitcher_throws"] == df["batter_bats"]).astype(int)

    # Strict same-PA & same-pitcher & same-batter sequential features (zero cross-boundary leakage)
    same_pa_grp = df.groupby(["game_id", "pa_id", "pitcher_id", "batter_id"], sort=False)
    df["same_pa_prev_pitch_type"] = same_pa_grp["pitch_type"].shift(1)
    df["same_pa_prev_pitch_code"] = same_pa_grp["pitch_type_code"].shift(1)
    df["same_pa_prev_pitch_result"] = same_pa_grp["pitch_result"].shift(1)
    df["same_pa_prev_speed_kmh"] = same_pa_grp["speed_kmh"].shift(1)
    df["same_pa_prev_plate_x"] = same_pa_grp["plate_x_ft"].shift(1)
    df["same_pa_prev_plate_z"] = same_pa_grp["plate_z_ft"].shift(1)
    df["same_pa_prev_zone_cell"] = same_pa_grp["zone_cell"].shift(1)
    df["same_pa_prev2_pitch_type"] = same_pa_grp["pitch_type"].shift(2)
    df["same_pa_prev2_pitch_code"] = same_pa_grp["pitch_type_code"].shift(2)

    # Differences from previous pitch in same PA
    df["speed_diff_from_prev_kmh"] = (df["speed_kmh"] - df["same_pa_prev_speed_kmh"]).round(2)
    dx = (df["plate_x_ft"] - df["same_pa_prev_plate_x"]) * 30.48
    dz = (df["plate_z_ft"] - df["same_pa_prev_plate_z"]) * 30.48
    df["horiz_shift_cm"] = dx.round(2)
    df["vert_shift_cm"] = dz.round(2)
    df["loc_dist_from_prev_cm"] = np.sqrt(dx ** 2 + dz ** 2).round(2)
    df["is_same_pitch_repeat"] = (
        df["same_pa_prev_pitch_type"].notna() & (df["pitch_type"] == df["same_pa_prev_pitch_type"])
    )
    df["is_first_pitch"] = df["pa_pitch_seq"] == 1
    df["is_two_strike"] = df["strikes_before"] == 2
    df["is_putaway_pitch"] = df["is_pa_last_pitch"] & (df["strikes_before"] == 2)

    # Batter prior reactions in this PA (strictly before current pitch)
    df["batter_pa_prev_swings"] = same_pa_grp["is_swing"].cumsum().shift(1).fillna(0).astype(int)
    # Fix boundary leak from shift(1) across groups using group shift directly:
    df["batter_pa_prev_swings"] = (
        same_pa_grp["is_swing"].transform(lambda s: s.astype(int).cumsum().shift(1, fill_value=0))
    )
    df["batter_pa_prev_whiffs"] = (
        same_pa_grp["is_whiff"].transform(lambda s: s.astype(int).cumsum().shift(1, fill_value=0))
    )

    # Pitch-level empirical Run Value (batter perspective: negative = good for pitcher)
    rv_before = df["count_before"].map(count_rv_map).fillna(0.0)
    rv_after_count = df["count_after"].map(count_rv_map).fillna(0.0)
    rv_pa_end = df["pa_outcome_category"].map(EVENT_LW).fillna(0.0)
    df["pitch_rv"] = np.where(df["is_pa_last_pitch"], rv_pa_end - rv_before, rv_after_count - rv_before).round(4)

    # Pre-pitch pitcher game pitch count (strictly before current pitch)
    df["pitcher_game_pitch_count_before"] = df["pitcher_game_pitch_count"] - 1

    # Strict pre-pitch real-time game telemetry (expanding mean shifted by 1 within (game_id, pitcher_id))
    pg = df.groupby(["game_id", "pitcher_id"], sort=False)
    df["today_prev_avg_speed"] = pg["speed_kmh"].transform(
        lambda s: s.expanding().mean().shift(1)
    )
    df["today_prev_avg_release_z"] = pg["release_z_ft"].transform(
        lambda s: s.expanding().mean().shift(1)
    )
    df["today_prev_avg_release_x"] = pg["release_x_ft"].transform(
        lambda s: s.expanding().mean().shift(1)
    )

    # Per pitch-type expanding mean shifted by 1 within (game_id, pitcher_id, pitch_type_code)
    pgt = df.groupby(["game_id", "pitcher_id", "pitch_type_code"], sort=False)
    df["today_pt_prev_n"] = pgt.cumcount()
    df["today_pt_prev_avg_speed"] = pgt["speed_kmh"].transform(lambda s: s.expanding().mean().shift(1))
    df["today_pt_prev_avg_pfx_x"] = pgt["pfx_x_cm"].transform(lambda s: s.expanding().mean().shift(1))
    df["today_pt_prev_avg_pfx_z"] = pgt["pfx_z_cm"].transform(lambda s: s.expanding().mean().shift(1))

    return df


def compute_empirical_count_rv(df_train: pd.DataFrame) -> dict[str, float]:
    """Compute empirical run expectancy of each ball-strike count from training regular-season data."""
    tmp = df_train[["pa_id", "count_before", "pa_result_text"]].copy()
    tmp["cat"] = tmp["pa_result_text"].map(classify_pa_outcome)
    tmp["lw"] = tmp["cat"].map(EVENT_LW).fillna(0.0)
    pa_mean = tmp.groupby("count_before")["lw"].mean().to_dict()
    base_00 = pa_mean.get("0-0", 0.0)
    out = {}
    for k, default_v in DEFAULT_COUNT_RV.items():
        if k in pa_mean:
            out[k] = round(float(pa_mean[k] - base_00), 4)
        else:
            out[k] = default_v
    return out


class PriorStatsStore:
    """
    Empirical Bayes Hierarchical Priors computed strictly from a training dataframe.
    Provides Model A (static) predictions + uncertainty SE, and prior features for Models B & C.
    """

    def __init__(self, df_train: pd.DataFrame):
        self.league_rv = float(df_train["pitch_rv"].mean())
        self.league_whiff = float(df_train["is_whiff"].mean())
        self.league_strike = float(df_train["is_strike_gained"].mean())
        self.league_rv_std = float(df_train["pitch_rv"].std())

        # League by pitch_type_code
        g_pt = df_train.groupby("pitch_type_code").agg(
            n=("pitch_rv", "size"),
            rv=("pitch_rv", "mean"),
            whiff=("is_whiff", "mean"),
            strike=("is_strike_gained", "mean"),
            speed=("speed_kmh", "mean"),
            pfx_x=("pfx_x_cm", "mean"),
            pfx_z=("pfx_z_cm", "mean"),
        )
        self.pt_stats = g_pt.to_dict(orient="index")

        # Pitcher overall baselines (for Model C delta calculation)
        g_p = df_train.groupby("pitcher_id").agg(
            n=("pitch_rv", "size"),
            speed=("speed_kmh", "mean"),
            rel_z=("release_z_ft", "mean"),
            rel_x=("release_x_ft", "mean"),
        )
        self.pitcher_base = g_p.to_dict(orient="index")

        # Pitcher x pitch_type_code
        g_ppt = df_train.groupby(["pitcher_id", "pitch_type_code"]).agg(
            n=("pitch_rv", "size"),
            rv=("pitch_rv", "mean"),
            rv_std=("pitch_rv", "std"),
            whiff=("is_whiff", "mean"),
            strike=("is_strike_gained", "mean"),
            speed=("speed_kmh", "mean"),
            pfx_x=("pfx_x_cm", "mean"),
            pfx_z=("pfx_z_cm", "mean"),
        )
        self.ppt_stats = g_ppt.to_dict(orient="index")

        # Pitcher repertoire: pitch types with >= 5 pitches in training set
        self.repertoire: dict[str, list[str]] = {}
        for (pid, pt), row in self.ppt_stats.items():
            if row["n"] >= 5:
                self.repertoire.setdefault(pid, []).append(pt)
        # Fallback if any pitcher has pitches < 5
        for (pid, pt), row in self.ppt_stats.items():
            if pid not in self.repertoire:
                self.repertoire.setdefault(pid, []).append(pt)

        # Batter x pitch_type_code
        g_bpt = df_train.groupby(["batter_id", "pitch_type_code"]).agg(
            n=("pitch_rv", "size"),
            rv=("pitch_rv", "mean"),
            whiff=("is_whiff", "mean"),
            strike=("is_strike_gained", "mean"),
        )
        self.bpt_stats = g_bpt.to_dict(orient="index")

    def predict_model_a_single(self, pitcher_id: str, batter_id: str, pt: str) -> dict:
        """
        Model A (Static Empirical Bayes):
        Combines league pitch-type prior + pitcher-pitch shrinkage + batter-pitch shrinkage.
        """
        k_p = 45.0  # Pitcher shrinkage pseudocount
        k_b = 55.0  # Batter shrinkage pseudocount

        pt_s = self.pt_stats.get(pt, {})
        lg_rv = pt_s.get("rv", self.league_rv)
        lg_wh = pt_s.get("whiff", self.league_whiff)
        lg_st = pt_s.get("strike", self.league_strike)

        pp = self.ppt_stats.get((pitcher_id, pt))
        n_p = int(pp["n"]) if pp else 0
        w_p = n_p / (n_p + k_p)
        p_rv = w_p * (pp["rv"] if pp else lg_rv) + (1 - w_p) * lg_rv
        p_wh = w_p * (pp["whiff"] if pp else lg_wh) + (1 - w_p) * lg_wh
        p_st = w_p * (pp["strike"] if pp else lg_st) + (1 - w_p) * lg_st

        bp = self.bpt_stats.get((batter_id, pt))
        n_b = int(bp["n"]) if bp else 0
        w_b = n_b / (n_b + k_b)
        b_rv_delta = w_b * ((bp["rv"] if bp else lg_rv) - lg_rv)
        b_wh_delta = w_b * ((bp["whiff"] if bp else lg_wh) - lg_wh)
        b_st_delta = w_b * ((bp["strike"] if bp else lg_st) - lg_st)

        # Additive log-odds / linear combination
        pred_rv = p_rv + b_rv_delta
        pred_wh = float(np.clip(p_wh + b_wh_delta, 0.005, 0.95))
        pred_st = float(np.clip(p_st + b_st_delta, 0.05, 0.98))

        # Uncertainty SE reflects effective sample size of pitcher & batter for this pitch type
        sigma = float(pp["rv_std"]) if (pp and pd.notna(pp.get("rv_std")) and pp["rv_std"] > 0) else self.league_rv_std
        eff_n = max(1.0, min(n_p, n_b) * 0.5 + n_p * 0.5)
        se_rv = sigma / math.sqrt(eff_n + 15.0)

        return {
            "pred_rv": round(float(pred_rv), 5),
            "pred_whiff": round(pred_wh, 4),
            "pred_strike": round(pred_st, 4),
            "se_rv": round(float(se_rv), 5),
            "n_pitcher_pt": n_p,
            "n_batter_pt": n_b,
            "p_rv_shrunk": round(float(p_rv), 5),
            "b_rv_delta": round(float(b_rv_delta), 5),
            "p_wh_shrunk": round(float(p_wh), 4),
            "b_wh_delta": round(float(b_wh_delta), 4),
            "p_st_shrunk": round(float(p_st), 4),
            "b_st_delta": round(float(b_st_delta), 4),
        }

    def build_feature_matrix(self, df: pd.DataFrame, override_pt: str | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
        """
        Build strictly pre-pitch feature matrices for Model B (situational) and Model C (adaptive).
        If override_pt is provided, evaluates counterfactual candidate pitch type `override_pt`.
        """
        n = len(df)
        pts = np.full(n, override_pt, dtype=object) if override_pt is not None else df["pitch_type_code"].fillna("FF").to_numpy()
        pids = df["pitcher_id"].to_numpy()
        bids = df["batter_id"].to_numpy()

        # Vectorized lookup of Model A priors
        a_rv = np.empty(n, dtype=float)
        a_wh = np.empty(n, dtype=float)
        a_st = np.empty(n, dtype=float)
        p_rv_arr = np.empty(n, dtype=float)
        b_rv_arr = np.empty(n, dtype=float)
        n_p_arr = np.empty(n, dtype=float)
        n_b_arr = np.empty(n, dtype=float)
        base_speed = np.empty(n, dtype=float)
        base_rel_z = np.empty(n, dtype=float)
        base_pt_speed = np.empty(n, dtype=float)
        base_pt_pfx_x = np.empty(n, dtype=float)
        base_pt_pfx_z = np.empty(n, dtype=float)

        for i in range(n):
            pid = pids[i]
            bid = bids[i]
            pt = pts[i]
            res = self.predict_model_a_single(pid, bid, pt)
            a_rv[i] = res["pred_rv"]
            a_wh[i] = res["pred_whiff"]
            a_st[i] = res["pred_strike"]
            p_rv_arr[i] = res["p_rv_shrunk"]
            b_rv_arr[i] = res["b_rv_delta"]
            n_p_arr[i] = res["n_pitcher_pt"]
            n_b_arr[i] = res["n_batter_pt"]

            pb = self.pitcher_base.get(pid, {})
            base_speed[i] = pb.get("speed", 140.0)
            base_rel_z[i] = pb.get("rel_z", 5.8)

            pp = self.ppt_stats.get((pid, pt))
            pts_lg = self.pt_stats.get(pt, {})
            base_pt_speed[i] = pp["speed"] if (pp and pd.notna(pp.get("speed"))) else pts_lg.get("speed", 140.0)
            base_pt_pfx_x[i] = pp["pfx_x"] if (pp and pd.notna(pp.get("pfx_x"))) else pts_lg.get("pfx_x", 0.0)
            base_pt_pfx_z[i] = pp["pfx_z"] if (pp and pd.notna(pp.get("pfx_z"))) else pts_lg.get("pfx_z", 0.0)

        pt_idx_map = {c: i for i, c in enumerate(ALL_PITCH_CODES)}
        pr_idx_map = {"called_strike": 1, "ball": 2, "swinging_strike": 3, "foul": 4, "in_play": 5, "foul_bunt": 6, "missed_bunt": 7}

        pt_code_num = np.array([pt_idx_map.get(x, -1) for x in pts], dtype=int)
        prev_pt_arr = df["same_pa_prev_pitch_code"].fillna("NONE").to_numpy()
        prev_pt_num = np.array([pt_idx_map.get(x, -1) for x in prev_pt_arr], dtype=int)
        prev_pr_num = np.array([pr_idx_map.get(x, 0) for x in df["same_pa_prev_pitch_result"].fillna("NONE").to_numpy()], dtype=int)
        is_repeat = (pts == prev_pt_arr).astype(int)

        # Model B: Static Priors + Situational Context
        X_b = pd.DataFrame({
            "prior_a_rv": a_rv,
            "prior_a_whiff": a_wh,
            "prior_a_strike": a_st,
            "prior_p_rv": p_rv_arr,
            "prior_b_rv_delta": b_rv_arr,
            "log_n_p": np.log1p(n_p_arr),
            "log_n_b": np.log1p(n_b_arr),
            "pt_code": pt_code_num,
            "balls_before": df["balls_before"].to_numpy(dtype=int),
            "strikes_before": df["strikes_before"].to_numpy(dtype=int),
            "on_1b": df["on_1b"].to_numpy(dtype=int),
            "on_2b": df["on_2b"].to_numpy(dtype=int),
            "on_3b": df["on_3b"].to_numpy(dtype=int),
            "outs_before": df["outs_before"].to_numpy(dtype=int),
            "score_diff": df["score_diff_pitching_team"].to_numpy(dtype=int),
            "inning": df["inning"].to_numpy(dtype=int),
            "pa_pitch_seq": df["pa_pitch_seq"].to_numpy(dtype=int),
            "prev_pt_code": prev_pt_num,
            "prev_pr_code": prev_pr_num,
            "is_repeat_pt": is_repeat,
            "pitcher_is_rhp": (df["pitcher_throws"] == "R").astype(int).to_numpy(),
            "batter_is_rhb": (df["batter_bats"] == "R").astype(int).to_numpy(),
            "platoon_same_hand": df["platoon_same_hand"].to_numpy(dtype=int),
        }, index=df.index)

        # Model C: Model B + Strictly Pre-Pitch Real-Time Game State
        today_speed_delta = np.where(
            df["today_prev_avg_speed"].notna(),
            df["today_prev_avg_speed"].to_numpy() - base_speed,
            0.0,
        )
        today_rel_z_delta = np.where(
            df["today_prev_avg_release_z"].notna(),
            df["today_prev_avg_release_z"].to_numpy() - base_rel_z,
            0.0,
        )

        # For counterfactual candidate pt, use today's pre-pitch average of that specific candidate pitch type if available
        # (For training/actual pitch rows, override_pt is None so df['today_pt_prev_avg_*'] matches directly)
        if override_pt is None:
            t_pt_spd = df["today_pt_prev_avg_speed"].to_numpy()
            t_pt_px = df["today_pt_prev_avg_pfx_x"].to_numpy()
            t_pt_pz = df["today_pt_prev_avg_pfx_z"].to_numpy()
        else:
            t_pt_spd = df[f"_cand_spd_{override_pt}"].to_numpy() if f"_cand_spd_{override_pt}" in df.columns else np.full(n, np.nan)
            t_pt_px = df[f"_cand_px_{override_pt}"].to_numpy() if f"_cand_px_{override_pt}" in df.columns else np.full(n, np.nan)
            t_pt_pz = df[f"_cand_pz_{override_pt}"].to_numpy() if f"_cand_pz_{override_pt}" in df.columns else np.full(n, np.nan)

        today_pt_spd_delta = np.where(np.isfinite(t_pt_spd), t_pt_spd - base_pt_speed, 0.0)
        today_pt_px_delta = np.where(np.isfinite(t_pt_px), t_pt_px - base_pt_pfx_x, 0.0)
        today_pt_pz_delta = np.where(np.isfinite(t_pt_pz), t_pt_pz - base_pt_pfx_z, 0.0)

        X_c = X_b.copy()
        X_c["today_speed_delta"] = today_speed_delta
        X_c["today_rel_z_delta"] = today_rel_z_delta
        X_c["today_pt_spd_delta"] = today_pt_spd_delta
        X_c["today_pt_px_delta"] = today_pt_px_delta
        X_c["today_pt_pz_delta"] = today_pt_pz_delta
        X_c["prev_plate_x"] = df["same_pa_prev_plate_x"].fillna(0.0).to_numpy()
        X_c["prev_plate_z"] = df["same_pa_prev_plate_z"].fillna(2.5).to_numpy()
        X_c["has_prev_loc"] = df["same_pa_prev_plate_x"].notna().astype(int).to_numpy()
        X_c["batter_pa_prev_swings"] = df["batter_pa_prev_swings"].to_numpy(dtype=int)
        X_c["batter_pa_prev_whiffs"] = df["batter_pa_prev_whiffs"].to_numpy(dtype=int)
        X_c["pitcher_game_pitches_before"] = df["pitcher_game_pitch_count_before"].to_numpy(dtype=int)
        X_c["times_through_order"] = df["times_through_order"].to_numpy(dtype=int)

        return X_b, X_c


def attach_candidate_today_telemetry(df_ks: pd.DataFrame) -> pd.DataFrame:
    """
    For KS counterfactual evaluation, attach strictly pre-pitch today-averages for EVERY
    candidate pitch type (FF..FS) observed earlier in the same game for that pitcher.
    """
    df = df_ks.copy().sort_values(["game_date", "game_id", "game_pitch_seq"]).reset_index(drop=True)
    for pt in ALL_PITCH_CODES:
        df[f"_cand_spd_{pt}"] = np.nan
        df[f"_cand_px_{pt}"] = np.nan
        df[f"_cand_pz_{pt}"] = np.nan

    for (gid, pid), idxs in df.groupby(["game_id", "pitcher_id"], sort=False).groups.items():
        # Running sum & count per pitch type strictly before pitch i
        run_sum: dict[str, list[float]] = {}
        for idx in idxs:
            # Fill pre-pitch means for all pitch types already seen in this game
            for pt, vals in run_sum.items():
                cnt = vals[3]
                if cnt > 0:
                    df.at[idx, f"_cand_spd_{pt}"] = vals[0] / cnt
                    df.at[idx, f"_cand_px_{pt}"] = vals[1] / cnt
                    df.at[idx, f"_cand_pz_{pt}"] = vals[2] / cnt
            # Then update running sum with current pitch (for future pitches only!)
            cur_pt = df.at[idx, "pitch_type_code"]
            if cur_pt in ALL_PITCH_CODES:
                cur_spd = df.at[idx, "speed_kmh"]
                cur_px = df.at[idx, "pfx_x_cm"]
                cur_pz = df.at[idx, "pfx_z_cm"]
                if pd.notna(cur_spd) and pd.notna(cur_px) and pd.notna(cur_pz):
                    s = run_sum.setdefault(cur_pt, [0.0, 0.0, 0.0, 0.0])
                    s[0] += float(cur_spd)
                    s[1] += float(cur_px)
                    s[2] += float(cur_pz)
                    s[3] += 1.0
    return df


class BootstrapLGBEnsemble:
    """5-member bootstrap LightGBM ensemble for expected value + epistemic uncertainty (SE)."""

    def __init__(self, task: str = "reg", n_members: int = 5, seed: int = 42):
        self.task = task
        self.n_members = n_members
        self.seed = seed
        self.models = []

    def fit(self, X: pd.DataFrame, y: np.ndarray):
        rng = np.random.default_rng(self.seed)
        n = len(X)
        self.models = []
        for m in range(self.n_members):
            idx = rng.integers(0, n, size=n) if m > 0 else np.arange(n)
            X_s = X.iloc[idx]
            y_s = y[idx]
            if self.task == "reg":
                # Residualized strongly-regularized GBDT over Model A prior (prevents high-variance RV overfitting)
                y_target = y_s - X_s["prior_a_rv"].to_numpy()
                model = lgb.LGBMRegressor(
                    n_estimators=75,
                    learning_rate=0.025,
                    max_depth=4,
                    num_leaves=11,
                    min_child_samples=250,
                    subsample=0.8,
                    colsample_bytree=0.75,
                    reg_alpha=5.0,
                    reg_lambda=30.0,
                    random_state=self.seed + m,
                    n_jobs=-1,
                    verbose=-1,
                )
                model.fit(X_s, y_target)
            else:
                model = lgb.LGBMClassifier(
                    n_estimators=140,
                    learning_rate=0.035,
                    max_depth=5,
                    num_leaves=19,
                    min_child_samples=100,
                    subsample=0.8,
                    colsample_bytree=0.8,
                    reg_alpha=2.0,
                    reg_lambda=10.0,
                    random_state=self.seed + m,
                    n_jobs=-1,
                    verbose=-1,
                )
                model.fit(X_s, y_s)
            self.models.append(model)
        return self

    def predict_mean_std(self, X: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        preds = []
        base = X["prior_a_rv"].to_numpy() if self.task == "reg" else None
        for model in self.models:
            if self.task == "reg":
                preds.append(base + model.predict(X))
            else:
                preds.append(model.predict_proba(X)[:, 1])
        mat = np.vstack(preds)
        return mat.mean(axis=0), mat.std(axis=0, ddof=1)


def compute_calibration_bins(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 8) -> list[dict]:
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    out = []
    for i in range(n_bins):
        mask = (y_prob >= bins[i]) & (y_prob < bins[i + 1] if i < n_bins - 1 else y_prob <= bins[i + 1])
        cnt = int(mask.sum())
        if cnt > 0:
            out.append({
                "bin": f"{bins[i]:.2f}-{bins[i+1]:.2f}",
                "n": cnt,
                "pred_mean": round(float(y_prob[mask].mean()), 4),
                "obs_mean": round(float(y_true[mask].mean()), 4),
            })
    return out


def main():
    PROC_DIR.mkdir(parents=True, exist_ok=True)
    print("=== [1/5] Loading KS 2026 & Regular Season 2026 Parquet ===")
    df_ks_raw = pd.read_parquet(DATA_DIR / "ks2026_pitches.parquet")
    df_reg_raw = pd.read_parquet(DATA_DIR / "regular_season_reference.parquet")
    df_ks_raw["dataset"] = "KS2026"
    df_reg_raw["dataset"] = "REG2026"

    # Anti-leakage verification
    assert df_reg_raw["game_date"].max() < KS_START_DATE, "Regular season contains post-KS date!"

    # Compute empirical count RV strictly from Regular Season Train (< VAL_CUTOFF_DATE)
    reg_train_raw = df_reg_raw[df_reg_raw["game_date"] < VAL_CUTOFF_DATE]
    count_rv_map = compute_empirical_count_rv(reg_train_raw)
    print("Empirical count RV (train):", count_rv_map)

    print("=== [2/5] Enriching all 86,031 pitches (strict boundary-safe sequences & pre-pitch telemetry) ===")
    df_reg = enrich_dataframe(df_reg_raw, count_rv_map)
    df_ks = enrich_dataframe(df_ks_raw, count_rv_map)

    # Chronological split for validation
    train_mask = df_reg["game_date"] < VAL_CUTOFF_DATE
    val_mask = df_reg["game_date"] >= VAL_CUTOFF_DATE
    df_tr = df_reg[train_mask].reset_index(drop=True)
    df_va = df_reg[val_mask].reset_index(drop=True)
    print(f"Chronological Split -> Train: {len(df_tr):,} ({df_tr['game_date'].min()}~{df_tr['game_date'].max()}) | "
          f"Val: {len(df_va):,} ({df_va['game_date'].min()}~{df_va['game_date'].max()}) | "
          f"KS Holdout: {len(df_ks):,}")

    print("=== [3/5] Chronological Validation of Model A / B / C ===")
    priors_tr = PriorStatsStore(df_tr)
    X_tr_b, X_tr_c = priors_tr.build_feature_matrix(df_tr)
    X_va_b, X_va_c = priors_tr.build_feature_matrix(df_va)

    y_tr_rv = df_tr["pitch_rv"].to_numpy(dtype=float)
    y_tr_wh = df_tr["is_whiff"].to_numpy(dtype=int)
    y_tr_st = df_tr["is_strike_gained"].to_numpy(dtype=int)

    y_va_rv = df_va["pitch_rv"].to_numpy(dtype=float)
    y_va_wh = df_va["is_whiff"].to_numpy(dtype=int)
    y_va_st = df_va["is_strike_gained"].to_numpy(dtype=int)

    # Model A validation predictions
    va_a_rv = X_va_b["prior_a_rv"].to_numpy()
    va_a_wh = X_va_b["prior_a_whiff"].to_numpy()
    va_a_st = X_va_b["prior_a_strike"].to_numpy()

    # Model B fit & val
    m_b_rv = BootstrapLGBEnsemble("reg", n_members=5, seed=101).fit(X_tr_b, y_tr_rv)
    m_b_wh = BootstrapLGBEnsemble("clf", n_members=5, seed=102).fit(X_tr_b, y_tr_wh)
    m_b_st = BootstrapLGBEnsemble("clf", n_members=5, seed=103).fit(X_tr_b, y_tr_st)
    va_b_rv, _ = m_b_rv.predict_mean_std(X_va_b)
    va_b_wh, _ = m_b_wh.predict_mean_std(X_va_b)
    va_b_st, _ = m_b_st.predict_mean_std(X_va_b)

    # Model C fit & val
    m_c_rv = BootstrapLGBEnsemble("reg", n_members=5, seed=201).fit(X_tr_c, y_tr_rv)
    m_c_wh = BootstrapLGBEnsemble("clf", n_members=5, seed=202).fit(X_tr_c, y_tr_wh)
    m_c_st = BootstrapLGBEnsemble("clf", n_members=5, seed=203).fit(X_tr_c, y_tr_st)
    va_c_rv, _ = m_c_rv.predict_mean_std(X_va_c)
    va_c_wh, _ = m_c_wh.predict_mean_std(X_va_c)
    va_c_st, _ = m_c_st.predict_mean_std(X_va_c)

    def eval_metrics(name, p_rv, p_wh, p_st):
        return {
            "model": name,
            "val_n": int(len(y_va_rv)),
            "rv_rmse": round(float(math.sqrt(mean_squared_error(y_va_rv, p_rv))), 5),
            "whiff_brier": round(float(brier_score_loss(y_va_wh, np.clip(p_wh, 0, 1))), 5),
            "whiff_auc": round(float(roc_auc_score(y_va_wh, p_wh)), 4),
            "strike_brier": round(float(brier_score_loss(y_va_st, np.clip(p_st, 0, 1))), 5),
            "strike_auc": round(float(roc_auc_score(y_va_st, p_st)), 4),
            "whiff_calibration": compute_calibration_bins(y_va_wh, np.clip(p_wh, 0, 1)),
            "strike_calibration": compute_calibration_bins(y_va_st, np.clip(p_st, 0, 1)),
        }

    val_metrics = {
        "model_a": eval_metrics("Model A (Static Empirical Bayes)", va_a_rv, va_a_wh, va_a_st),
        "model_b": eval_metrics("Model B (Situational LightGBM Ensemble)", va_b_rv, va_b_wh, va_b_st),
        "model_c": eval_metrics("Model C (Adaptive Real-Time LightGBM Ensemble)", va_c_rv, va_c_wh, va_c_st),
    }
    print("Validation Metrics:")
    for k, v in val_metrics.items():
        print(f"  {k}: RV_RMSE={v['rv_rmse']} | Whiff_AUC={v['whiff_auc']} (Brier={v['whiff_brier']}) | "
              f"Strike_AUC={v['strike_auc']} (Brier={v['strike_brier']})")

    print("=== [4/5] Fitting Final Pre-KS Models on Full Regular Season (2026-03-28 ~ 2026-10-12) ===")
    priors_full = PriorStatsStore(df_reg)
    X_full_b, X_full_c = priors_full.build_feature_matrix(df_reg)
    y_full_rv = df_reg["pitch_rv"].to_numpy(dtype=float)
    y_full_wh = df_reg["is_whiff"].to_numpy(dtype=int)
    y_full_st = df_reg["is_strike_gained"].to_numpy(dtype=int)

    final_b_rv = BootstrapLGBEnsemble("reg", n_members=5, seed=301).fit(X_full_b, y_full_rv)
    final_b_wh = BootstrapLGBEnsemble("clf", n_members=5, seed=302).fit(X_full_b, y_full_wh)
    final_b_st = BootstrapLGBEnsemble("clf", n_members=5, seed=303).fit(X_full_b, y_full_st)

    final_c_rv = BootstrapLGBEnsemble("reg", n_members=5, seed=401).fit(X_full_c, y_full_rv)
    final_c_wh = BootstrapLGBEnsemble("clf", n_members=5, seed=402).fit(X_full_c, y_full_wh)
    final_c_st = BootstrapLGBEnsemble("clf", n_members=5, seed=403).fit(X_full_c, y_full_st)

    # Holdout evaluation on actual KS pitches (factual only, strictly out-of-sample)
    df_ks_tel = attach_candidate_today_telemetry(df_ks)
    X_ks_b, X_ks_c = priors_full.build_feature_matrix(df_ks_tel, override_pt=None)
    y_ks_rv = df_ks_tel["pitch_rv"].to_numpy(dtype=float)
    y_ks_wh = df_ks_tel["is_whiff"].to_numpy(dtype=int)
    y_ks_st = df_ks_tel["is_strike_gained"].to_numpy(dtype=int)

    ks_a_rv = X_ks_b["prior_a_rv"].to_numpy()
    ks_a_wh = X_ks_b["prior_a_whiff"].to_numpy()
    ks_a_st = X_ks_b["prior_a_strike"].to_numpy()
    ks_b_rv, _ = final_b_rv.predict_mean_std(X_ks_b)
    ks_b_wh, _ = final_b_wh.predict_mean_std(X_ks_b)
    ks_b_st, _ = final_b_st.predict_mean_std(X_ks_b)
    ks_c_rv, _ = final_c_rv.predict_mean_std(X_ks_c)
    ks_c_wh, _ = final_c_wh.predict_mean_std(X_ks_c)
    ks_c_st, _ = final_c_st.predict_mean_std(X_ks_c)

    def eval_ks(name, p_rv, p_wh, p_st):
        return {
            "model": name,
            "ks_n": int(len(y_ks_rv)),
            "rv_rmse": round(float(math.sqrt(mean_squared_error(y_ks_rv, p_rv))), 5),
            "whiff_brier": round(float(brier_score_loss(y_ks_wh, np.clip(p_wh, 0, 1))), 5),
            "whiff_auc": round(float(roc_auc_score(y_ks_wh, p_wh)), 4),
            "strike_brier": round(float(brier_score_loss(y_ks_st, np.clip(p_st, 0, 1))), 5),
            "strike_auc": round(float(roc_auc_score(y_ks_st, p_st)), 4),
        }

    ks_holdout_metrics = {
        "model_a": eval_ks("Model A", ks_a_rv, ks_a_wh, ks_a_st),
        "model_b": eval_ks("Model B", ks_b_rv, ks_b_wh, ks_b_st),
        "model_c": eval_ks("Model C", ks_c_rv, ks_c_wh, ks_c_st),
    }

    print("=== [5/5] Computing Counterfactual Candidate Expectations on KS 2026 (1,592 pitches) ===")
    # Pre-evaluate all candidate pitch types across KS rows in batch (fast vectorized inference)
    cand_evals: dict[str, dict[str, np.ndarray]] = {}
    for pt in ALL_PITCH_CODES:
        Xb_pt, Xc_pt = priors_full.build_feature_matrix(df_ks_tel, override_pt=pt)
        b_rv_m, b_rv_s = final_b_rv.predict_mean_std(Xb_pt)
        b_wh_m, _ = final_b_wh.predict_mean_std(Xb_pt)
        b_st_m, _ = final_b_st.predict_mean_std(Xb_pt)

        c_rv_m, c_rv_s = final_c_rv.predict_mean_std(Xc_pt)
        c_wh_m, _ = final_c_wh.predict_mean_std(Xc_pt)
        c_st_m, _ = final_c_st.predict_mean_std(Xc_pt)

        cand_evals[pt] = {
            "b_rv": b_rv_m, "b_se": b_rv_s, "b_wh": b_wh_m, "b_st": b_st_m,
            "c_rv": c_rv_m, "c_se": c_rv_s, "c_wh": c_wh_m, "c_st": c_st_m,
        }

    ks_pred_rows = []
    ks_cand_rows = []

    for i in range(len(df_ks_tel)):
        r = df_ks_tel.iloc[i]
        pid = r["pitcher_id"]
        bid = r["batter_id"]
        actual_pt = r["pitch_type_code"]
        raw_id = r["raw_record_id"]

        # Pitcher's regular-season repertoire (>= 5 pitches), always including actual_pt if missing
        rep = list(priors_full.repertoire.get(pid, []))
        if actual_pt not in rep:
            rep.append(actual_pt)
        rep = sorted(set(rep))

        p_total_reg = int(priors_full.pitcher_base.get(pid, {}).get("n", 0))
        insufficient = (p_total_reg < 30) or (len(rep) < 2)

        per_model_cands = {"a": [], "b": [], "c": []}
        for pt in rep:
            ma = priors_full.predict_model_a_single(pid, bid, pt)
            ev = cand_evals[pt]
            # Combine epistemic ensemble SE with full finite-sample prior SE for fair A/B/C uncertainty comparison
            se_b = math.sqrt(float(ev["b_se"][i]) ** 2 + ma["se_rv"] ** 2)
            se_c = math.sqrt(float(ev["c_se"][i]) ** 2 + ma["se_rv"] ** 2)

            entry_a = {"pt": pt, "rv": ma["pred_rv"], "se": ma["se_rv"], "wh": ma["pred_whiff"], "st": ma["pred_strike"]}
            entry_b = {"pt": pt, "rv": float(ev["b_rv"][i]), "se": se_b, "wh": float(ev["b_wh"][i]), "st": float(ev["b_st"][i])}
            entry_c = {"pt": pt, "rv": float(ev["c_rv"][i]), "se": se_c, "wh": float(ev["c_wh"][i]), "st": float(ev["c_st"][i])}

            per_model_cands["a"].append(entry_a)
            per_model_cands["b"].append(entry_b)
            per_model_cands["c"].append(entry_c)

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
                "a_exp_rv": round(entry_a["rv"], 5),
                "a_se_rv": round(entry_a["se"], 5),
                "a_whiff_prob": round(entry_a["wh"], 4),
                "a_strike_prob": round(entry_a["st"], 4),
                "b_exp_rv": round(entry_b["rv"], 5),
                "b_se_rv": round(entry_b["se"], 5),
                "b_whiff_prob": round(entry_b["wh"], 4),
                "b_strike_prob": round(entry_b["st"], 4),
                "c_exp_rv": round(entry_c["rv"], 5),
                "c_se_rv": round(entry_c["se"], 5),
                "c_whiff_prob": round(entry_c["wh"], 4),
                "c_strike_prob": round(entry_c["st"], 4),
                "is_counterfactual_estimate": True,
            })

        pred_summary = {
            "raw_record_id": raw_id,
            "game_id": r["game_id"],
            "series_game": int(r["series_game"]),
            "game_pitch_seq": int(r["game_pitch_seq"]),
            "actual_pitch_code": actual_pt,
            "actual_pitch_type": CODE_TO_KR.get(actual_pt, actual_pt),
            "repertoire_size": len(rep),
            "pitcher_reg_total_n": p_total_reg,
        }

        for mk in ["a", "b", "c"]:
            cands = per_model_cands[mk]
            # Pitcher wants MINIMUM batter expected run value (most negative RV)
            best = min(cands, key=lambda x: x["rv"])
            act = next(x for x in cands if x["pt"] == actual_pt)
            rv_gap = act["rv"] - best["rv"]  # >= 0; larger means actual expected to give up more runs than rec
            se_diff = math.sqrt(act["se"] ** 2 + best["se"] ** 2)

            if insufficient:
                cat = "insufficient_data"
            elif actual_pt == best["pt"]:
                cat = "aligned"
            elif abs(rv_gap) < se_diff:
                cat = "uncertain"
            else:
                cat = "divergent"

            pred_summary[f"model_{mk}_rec_code"] = best["pt"]
            pred_summary[f"model_{mk}_rec_type"] = CODE_TO_KR.get(best["pt"], best["pt"])
            pred_summary[f"model_{mk}_rec_rv"] = round(best["rv"], 5)
            pred_summary[f"model_{mk}_rec_se"] = round(best["se"], 5)
            pred_summary[f"model_{mk}_rec_whiff"] = round(best["wh"], 4)
            pred_summary[f"model_{mk}_rec_strike"] = round(best["st"], 4)
            pred_summary[f"model_{mk}_actual_rv"] = round(act["rv"], 5)
            pred_summary[f"model_{mk}_actual_se"] = round(act["se"], 5)
            pred_summary[f"model_{mk}_actual_whiff"] = round(act["wh"], 4)
            pred_summary[f"model_{mk}_actual_strike"] = round(act["st"], 4)
            pred_summary[f"model_{mk}_rv_diff"] = round(rv_gap, 5)
            pred_summary[f"model_{mk}_se_diff"] = round(se_diff, 5)
            pred_summary[f"model_{mk}_category"] = cat
            pred_summary[f"model_{mk}_is_aligned"] = (cat == "aligned")

        ks_pred_rows.append(pred_summary)

    df_ks_pred = pd.DataFrame(ks_pred_rows)
    df_ks_cand = pd.DataFrame(ks_cand_rows)

    # Merge Model A/B/C summary columns onto df_ks before combining with df_reg
    merge_cols = [c for c in df_ks_pred.columns if c not in ("game_id", "series_game", "game_pitch_seq", "actual_pitch_code", "actual_pitch_type")]
    df_ks_enriched = df_ks.merge(df_ks_pred[merge_cols], on="raw_record_id", how="left")
    for c in merge_cols:
        if c != "raw_record_id" and c not in df_reg.columns:
            df_reg[c] = None

    df_all = pd.concat([df_ks_enriched, df_reg], ignore_index=True)

    # Save enriched & model tables
    df_all.to_parquet(PROC_DIR / "enriched_pitches.parquet", index=False)
    df_ks_pred.to_parquet(PROC_DIR / "model_predictions_ks.parquet", index=False)
    df_ks_cand.to_parquet(PROC_DIR / "model_candidates_ks.parquet", index=False)

    # Compute A -> B -> C explanation transition stats (Research Philosophy section 11)
    a_div = df_ks_pred[df_ks_pred["model_a_category"] == "divergent"]
    n_a_div = int(len(a_div))
    explained_by_b = int((a_div["model_b_category"].isin(["aligned", "uncertain"])).sum())
    explained_by_c = int((a_div["model_c_category"].isin(["aligned", "uncertain"])).sum())
    explained_by_bc = int(
        (a_div["model_b_category"].isin(["aligned", "uncertain"]) | a_div["model_c_category"].isin(["aligned", "uncertain"])).sum()
    )
    unexplained_all = int(
        (
            (df_ks_pred["model_a_category"] == "divergent")
            & (df_ks_pred["model_b_category"] == "divergent")
            & (df_ks_pred["model_c_category"] == "divergent")
        ).sum()
    )

    category_dist = {
        mk: df_ks_pred[f"model_{mk}_category"].value_counts().to_dict()
        for mk in ["a", "b", "c"]
    }

    metrics_payload = {
        "model_version": MODEL_VERSION,
        "generated_at": datetime.now(KST).isoformat(),
        "data_splits": {
            "train_period": [str(df_tr["game_date"].min()), str(df_tr["game_date"].max())],
            "train_n": int(len(df_tr)),
            "val_period": [str(df_va["game_date"].min()), str(df_va["game_date"].max())],
            "val_n": int(len(df_va)),
            "final_fit_period": [str(df_reg["game_date"].min()), str(df_reg["game_date"].max())],
            "final_fit_n": int(len(df_reg)),
            "ks_holdout_period": [str(df_ks["game_date"].min()), str(df_ks["game_date"].max())],
            "ks_holdout_n": int(len(df_ks)),
            "strict_anti_leakage": True,
            "excluded_post_release_features": [
                "speed_kmh", "plate_x_ft", "plate_y_ft", "plate_z_ft",
                "pfx_x_cm", "pfx_z_cm", "release_x_ft", "release_y_ft", "release_z_ft",
                "vx0_fps", "vy0_fps", "vz0_fps", "ax_fps2", "ay_fps2", "az_fps2",
            ],
        },
        "empirical_count_rv": count_rv_map,
        "event_linear_weights": EVENT_LW,
        "chronological_validation": val_metrics,
        "ks_holdout_factual_metrics": ks_holdout_metrics,
        "ks_choice_categories": category_dist,
        "explanation_transitions": {
            "model_a_divergent_total": n_a_div,
            "explained_by_model_b": explained_by_b,
            "explained_by_model_c": explained_by_c,
            "explained_by_b_or_c": explained_by_bc,
            "unexplained_after_abc_interview_candidates": unexplained_all,
        },
        "methodology_notes": {
            "counterfactual_caveat": "추천 구종을 실제로 던졌을 때 발생했을 반사실적 결과는 관측 불가능하며, 정규시즌 데이터 기반 조건부 기댓값 추정치로만 해석해야 합니다.",
            "alignment_caveat": "모델 일치율은 모델의 정확도나 선수·배터리의 판단 능력을 직접 평가하는 지표가 아닙니다.",
            "uncertainty_rule": "실제 구종과 추천 구종의 기대실점 차이(|ΔRV|)가 결합 불확실성(SE_diff = sqrt(SE_actual^2 + SE_rec^2)) 미만이면 '기대 성과 차이가 불확실한 선택(uncertain)'으로 분류합니다.",
        },
    }

    (PROC_DIR / "model_metrics.json").write_text(
        json.dumps(metrics_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("=== Summary ===")
    print("KS Category Distributions:", json.dumps(category_dist, ensure_ascii=False))
    print("A->B->C Explanation Transitions:", json.dumps(metrics_payload["explanation_transitions"], ensure_ascii=False))
    print(f"Saved: enriched_pitches.parquet ({len(df_all):,} rows), model_predictions_ks.parquet ({len(df_ks_pred):,} rows), model_candidates_ks.parquet ({len(df_ks_cand):,} rows)")


if __name__ == "__main__":
    main()
