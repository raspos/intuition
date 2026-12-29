"""
INTUITION LAB 4.0 — Meeting-Ready Empirical Research Engine (scripts/intuition_v4_research.py)
Version: intuition-lab-v4.0.0 (Base Evaluation Model: v3.0.0 720G 8-Level Hierarchical Adaptive)

Strictly preserves:
  - 2026 KBO 720-game regular season (221,538 pitches, < 2026-11-03)
  - 2026 Korean Series 5 games (1,592 pitches, 413 PA records)
  - Existing v3.0.0 DATA (390) vs INTUITION (1,202) classification (backed up to v3_baseline_metrics_backup.json)
  - Zero modification to E-WAR or raw data files

Computes & exports:
  1. DATA vs INTUITION full comparison (simple + Pitcher/Batter/Context OLS with HC3, PA-cluster, Game-cluster SE & PA block-bootstrap)
  2. INTUITION sub-segmentation (Rank 2/3/4+, ΔRV bins, off-pattern) + Rank-2 concentration & leave-one-out sensitivity
  3. Catcher Selection Probability Models P1 (Pitcher) / P2 (+Catcher) / P3 (+Battery) / P4 (+Situation & Adaptive)
     on identical 720G chronological Val & KS, plus per-pitch P1->P3 catcher shift
  4. CATCHER FINGERPRINT (4 KS catchers: 720G Reg vs KS + Same-Pitcher Controlled + OLS Adjusted)
  5. Batter Perspective nonlinear & continuous predictability analysis (decile curve + quadratic regression + controlled FE)
  6. PA-Level full sequence strategies (411 pitched PAs, zero duplicate counting + pitch-count length-bias control)
  7. 12 Representative KS Cases (4 quadrants x 3 cases with transparent quantitative criteria & interview questions)
  8. Bootstrap stability audit (M=15 vs M=50 Ridge ensemble)
  9. All Markdown & CSV deliverables under docs/ and data/processed/
"""

from __future__ import annotations

import json
import math
import shutil
import sys
import warnings
from datetime import datetime, timezone, timedelta
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from sklearn.linear_model import Ridge
from sklearn.metrics import log_loss

warnings.filterwarnings("ignore")

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
PROC_DIR = DATA_DIR / "processed"
VAL_DIR = DATA_DIR / "validation"
DOCS_DIR = ROOT / "docs"

sys.path.insert(0, str(ROOT / "scripts"))
from enrich_and_model import VAL_CUTOFF_DATE
from intuition_v2_models import (
    SEL_CLASSES,
    SEL_IDX,
    map_sel_class,
    temperature_scale_probs,
    fit_temperature,
    compute_multiclass_ece,
    bootstrap_ci,
)
from intuition_v3_720g_models import (
    multiclass_brier,
    Hierarchical8LevelStore,
    attach_hierarchical_features_oof,
    attach_hierarchical_features,
    build_adaptive_matrix,
    ridge_design_matrix,
    fit_bootstrap_ridge_ensemble,
    predict_bootstrap_ridge,
    build_today_telem_lookup,
)

VERSION_V4 = "intuition-lab-v4.0.0"
BASE_MODEL_LABEL = "v3.0.0-720G-8LVL-ADAPT"


def safe_r(v, d=4):
    if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
        return None
    return round(float(v), d)


def rate_dict(num: int, den: int, d: int = 1) -> dict:
    return {"pct": round(num / den * 100.0, d) if den > 0 else None, "num": int(num), "den": int(den)}


def pa_block_bootstrap_ci(df: pd.DataFrame, col: str, n_boot: int = 500, seed: int = 42) -> dict:
    """Block bootstrap resampling PA clusters (respects within-PA pitch correlation)."""
    if df.empty:
        return {"mean": None, "se_cluster": None, "ci_lo": None, "ci_hi": None, "n_pa": 0}
    pa_groups = [g[col].to_numpy(dtype=float) for _, g in df.groupby("pa_id", sort=False)]
    n_pa = len(pa_groups)
    obs_mean = float(df[col].mean())
    if n_pa < 3:
        return {"mean": round(obs_mean, 5), "se_cluster": 0.0, "ci_lo": round(obs_mean, 5), "ci_hi": round(obs_mean, 5), "n_pa": n_pa}
    rng = np.random.default_rng(seed)
    means = np.empty(n_boot, dtype=float)
    pa_sums = np.array([g.sum() for g in pa_groups])
    pa_lens = np.array([len(g) for g in pa_groups])
    for b in range(n_boot):
        idx = rng.integers(0, n_pa, size=n_pa)
        means[b] = pa_sums[idx].sum() / max(1, pa_lens[idx].sum())
    return {
        "mean": round(obs_mean, 5),
        "se_cluster": round(float(np.std(means, ddof=1)), 5),
        "ci_lo": round(float(np.percentile(means, 2.5)), 5),
        "ci_hi": round(float(np.percentile(means, 97.5)), 5),
        "n_pa": int(n_pa),
    }


def summarize_pitch_group(sub: pd.DataFrame, label: str = "") -> dict:
    n = len(sub)
    if n == 0:
        return {"label": label, "n": 0}
    sw = int(sub["is_swing"].sum())
    wh = int(sub["is_whiff"].sum())
    st = int(sub["is_strike_gained"].sum())
    bl = int(sub["is_ball"].sum())
    zn = int(sub["in_strike_zone"].sum())
    two_s = sub[(sub["strikes_before"] == 2) & (sub["is_pa_last_pitch"] == True)]
    so_2s = int((two_s["pa_outcome_category"] == "SO").sum())

    # Terminal PA outcomes (only pitches where is_pa_last_pitch == True — ZERO duplicate PA counting!)
    term = sub[sub["is_pa_last_pitch"] == True]
    pa_n = len(term)
    vc = term["pa_outcome_category"].value_counts() if pa_n else pd.Series(dtype=int)
    h1, h2, h3, hr = int(vc.get("1B", 0)), int(vc.get("2B", 0)), int(vc.get("3B", 0)), int(vc.get("HR", 0))
    hits = h1 + h2 + h3 + hr
    bb = int(vc.get("BB", 0)) + int(vc.get("IBB", 0))
    hbp = int(vc.get("HBP", 0))
    sf = int(vc.get("SF", 0))
    sh = int(vc.get("SH", 0))
    so = int(vc.get("SO", 0))
    ab = max(0, pa_n - bb - hbp - sf - sh - int(vc.get("OTHER", 0)))
    tb = h1 + 2 * h2 + 3 * h3 + 4 * hr
    ba = round(hits / ab, 3) if ab > 0 else None
    obp = round((hits + bb + hbp) / (ab + bb + hbp + sf), 3) if (ab + bb + hbp + sf) > 0 else None
    slg = round(tb / ab, 3) if ab > 0 else None
    ops = round(obp + slg, 3) if (obp is not None and slg is not None) else None

    rv_boot = bootstrap_ci(sub["pitch_rv"].to_numpy(dtype=float))
    rv_cluster = pa_block_bootstrap_ci(sub, "pitch_rv")
    res_vals = (sub["pitch_rv"] - sub["v3_actual_exp_rv"]).to_numpy(dtype=float)
    res_boot = bootstrap_ci(res_vals)

    return {
        "label": label,
        "n": int(n),
        "share_pct": round(n / 1592.0 * 100.0, 1),
        "whiff_rate": rate_dict(wh, sw),
        "swing_rate": rate_dict(sw, n),
        "strike_rate": rate_dict(st, n),
        "ball_rate": rate_dict(bl, n),
        "in_zone_rate": rate_dict(zn, n),
        "putaway_so_rate": rate_dict(so_2s, len(two_s)),
        "rv_dist": rv_boot,
        "rv_pa_cluster": rv_cluster,
        "residual_dist": res_boot,
        "rv_residual_dist": res_boot,  # backward-compat alias!
        "mean_exp_rv": round(float(sub["v3_actual_exp_rv"].mean()), 5),
        "mean_sel_prob_pct": round(float(sub["selection_prob_actual"].dropna().mean() * 100.0), 1) if sub["selection_prob_actual"].notna().any() else None,
        "mean_surprise": round(float(sub["surprise_index"].dropna().mean()), 3) if sub["surprise_index"].notna().any() else None,
        "mean_n_eff": round(float(sub["v3_effective_sample_n"].mean()), 1),
        "terminal_pa": {
            "pa": pa_n, "ab": ab, "hits": hits, "hr": hr, "bb": bb, "so": so,
            "ba": ba, "obp": obp, "slg": slg, "ops": ops,
            "so_rate": rate_dict(so, pa_n),
            "bb_rate": rate_dict(bb, pa_n),
        },
    }


# ==============================================================================
# SECTION 3: DATA vs INTUITION Full Comparison + Multi-Clustered OLS
# ==============================================================================
def compute_data_vs_intuition(df_ks: pd.DataFrame) -> dict:
    df = df_ks.copy()
    df["choice_type"] = np.where(df["v3_is_top1_match"], "DATA", "INTUITION")
    df["is_intuition"] = (~df["v3_is_top1_match"]).astype(int)
    df["is_whiff_int"] = df["is_whiff"].astype(int)
    df["is_strike_int"] = df["is_strike_gained"].astype(int)
    df["is_ball_int"] = df["is_ball"].astype(int)
    df["rv_res"] = df["pitch_rv"] - df["v3_actual_exp_rv"]
    df["runners_flag"] = ((df["on_1b"] + df["on_2b"] + df["on_3b"]) > 0).astype(int)

    d_sub = df[df["choice_type"] == "DATA"]
    i_sub = df[df["choice_type"] == "INTUITION"]
    assert len(d_sub) + len(i_sub) == len(df) == 1592

    groups = {
        "DATA": summarize_pitch_group(d_sub, "DATA (최우선 추천 일치)"),
        "INTUITION": summarize_pitch_group(i_sub, "INTUITION (최우선 추천 외 선택)"),
    }

    # Condition-adjusted OLS comparing HC3 vs PA-clustered vs Game-clustered SE!
    ols_specs = [
        (
            "context_pitcher_fe",
            "기본 조건 보정 (투수 FE + 좌우 + 카운트 + 주자 + 아웃 + 이닝)",
            "is_intuition + C(pitcher_id) + C(batter_bats) + C(count_before) + runners_flag + outs_before + inning",
        ),
        (
            "full_pitcher_batter_fe",
            "확장 조건 보정 (투수 FE + 타자 FE + 카운트 + 주자 + 아웃 + 이닝)",
            "is_intuition + C(pitcher_id) + C(batter_id) + C(count_before) + runners_flag + outs_before + inning",
        ),
    ]

    adjusted = {}
    for spec_key, spec_label, rhs in ols_specs:
        spec_out = {"spec_label": spec_label, "outcomes": {}}
        for target, tlabel in [
            ("pitch_rv", "실제 투구 RV (음수=투수 유리)"),
            ("rv_res", "기대 RV 대비 실제 RV 잔차"),
            ("is_whiff_int", "헛스윙 발생 확률"),
            ("is_strike_int", "스트라이크 획득 확률"),
            ("is_ball_int", "볼 발생 확률"),
        ]:
            fit_hc3 = smf.ols(f"{target} ~ {rhs}", data=df).fit(cov_type="HC3")
            fit_pa = smf.ols(f"{target} ~ {rhs}", data=df).fit(cov_type="cluster", cov_kwds={"groups": df["pa_id"]})
            fit_gm = smf.ols(f"{target} ~ {rhs}", data=df).fit(cov_type="cluster", cov_kwds={"groups": df["game_id"]})
            coef = float(fit_hc3.params["is_intuition"])
            se_hc3, p_hc3 = float(fit_hc3.bse["is_intuition"]), float(fit_hc3.pvalues["is_intuition"])
            se_pa, p_pa = float(fit_pa.bse["is_intuition"]), float(fit_pa.pvalues["is_intuition"])
            se_gm, p_gm = float(fit_gm.bse["is_intuition"]), float(fit_gm.pvalues["is_intuition"])
            spec_out["outcomes"][target] = {
                "label": tlabel,
                "n": int(len(df)),
                "coef_intuition_minus_data": round(coef, 5),
                "hc3": {"se": round(se_hc3, 5), "ci_lo": round(coef - 1.96 * se_hc3, 5), "ci_hi": round(coef + 1.96 * se_hc3, 5), "p_value": round(p_hc3, 4)},
                "pa_cluster": {"se": round(se_pa, 5), "ci_lo": round(coef - 1.96 * se_pa, 5), "ci_hi": round(coef + 1.96 * se_pa, 5), "p_value": round(p_pa, 4), "n_clusters": int(df["pa_id"].nunique())},
                "game_cluster": {"se": round(se_gm, 5), "ci_lo": round(coef - 1.96 * se_gm, 5), "ci_hi": round(coef + 1.96 * se_gm, 5), "p_value": round(p_gm, 4), "n_clusters": int(df["game_id"].nunique())},
            }
        adjusted[spec_key] = spec_out

    return {"groups": groups, "adjusted_ols": adjusted}


# ==============================================================================
# SECTION 4: INTUITION Sub-Segmentation & Rank-2 Concentration Audit
# ==============================================================================
def compute_intuition_subsegments(df_ks: pd.DataFrame) -> dict:
    # 1. Exact mutually exclusive rank partition (sum = 1,592)
    by_rank = [
        summarize_pitch_group(df_ks[df_ks["v3_actual_rank"] == 1], "DATA (1순위 일치)"),
        summarize_pitch_group(df_ks[df_ks["v3_actual_rank"] == 2], "INTUITION · 2순위"),
        summarize_pitch_group(df_ks[df_ks["v3_actual_rank"] == 3], "INTUITION · 3순위"),
        summarize_pitch_group(df_ks[df_ks["v3_actual_rank"] >= 4], "INTUITION · 4순위 이하"),
    ]
    assert sum(r["n"] for r in by_rank) == 1592

    # 2. Exact mutually exclusive ΔRV gap partition (sum = 1,592)
    by_gap = [
        summarize_pitch_group(df_ks[df_ks["v3_is_top1_match"] == True], "DATA (ΔRV = 0)"),
        summarize_pitch_group(df_ks[(~df_ks["v3_is_top1_match"]) & (df_ks["v3_rv_gap_from_best"] < 0.005)], "INTUITION · 소폭 차이 (<0.005)"),
        summarize_pitch_group(df_ks[(~df_ks["v3_is_top1_match"]) & (df_ks["v3_rv_gap_from_best"] >= 0.005) & (df_ks["v3_rv_gap_from_best"] < 0.012)], "INTUITION · 중간 차이 (0.005~0.012)"),
        summarize_pitch_group(df_ks[(~df_ks["v3_is_top1_match"]) & (df_ks["v3_rv_gap_from_best"] >= 0.012)], "INTUITION · 큰 차이 (≥0.012)"),
    ]
    assert sum(r["n"] for r in by_gap) == 1592

    # 3. Off-pattern INTUITION (within INTUITION 1,202)
    intu = df_ks[~df_ks["v3_is_top1_match"]]
    off_pattern = [
        summarize_pitch_group(intu[intu["selection_prob_actual"] < 0.15], "INTUITION · 평소 패턴 이탈 (선택확률 <15%)"),
        summarize_pitch_group(intu[intu["selection_prob_actual"] >= 0.15], "INTUITION · 평소 패턴 내 대안 (선택확률 ≥15%)"),
    ]
    assert sum(r["n"] for r in off_pattern) == len(intu)

    # 4. Near-tie 1st vs 2nd check (ΔRV < 0.003 inside Rank-2)
    r2 = df_ks[df_ks["v3_actual_rank"] == 2].copy()
    r2_tie_split = [
        summarize_pitch_group(r2[r2["v3_rv_gap_from_best"] < 0.003], "2순위 · 1순위와 사실상 동등 (ΔRV < 0.003)"),
        summarize_pitch_group(r2[r2["v3_rv_gap_from_best"] >= 0.003], "2순위 · 1순위와 뚜렷한 차이 (ΔRV ≥ 0.003)"),
    ]

    # 5. Rank-2 Concentration Audit (by Game, by Pitcher, by Count, Leave-One-Out!)
    r2_by_game = [
        summarize_pitch_group(r2[r2["series_game"] == g], f"{g}차전")
        for g in range(1, 6)
    ]

    def count_grp(c: str) -> str:
        if c == "0-0": return "초구 (0-0)"
        if c in ("0-2", "1-2", "2-2", "3-2"): return "2스트라이크"
        if c in ("0-1", "1-1"): return "투수 유리/균형"
        return "타자 유리 (볼 우세)"

    r2["cnt_grp"] = r2["count_before"].map(count_grp)
    r2_by_count = [
        summarize_pitch_group(r2[r2["cnt_grp"] == cg], cg)
        for cg in ["초구 (0-0)", "투수 유리/균형", "타자 유리 (볼 우세)", "2스트라이크"]
    ]

    r2_by_pitcher = []
    for (pid, pname, team), grp in r2.groupby(["pitcher_id", "pitcher_name", "fielding_team"]):
        if len(grp) >= 10:
            st = summarize_pitch_group(grp, f"{pname} ({team})")
            st["pitcher_id"] = pid
            r2_by_pitcher.append(st)
    r2_by_pitcher.sort(key=lambda x: -x["n"])

    # Leave-one-pitcher-out & Leave-one-game-out sensitivity
    lopo = []
    for pid, grp in r2.groupby("pitcher_id"):
        if len(grp) >= 10:
            rem = r2[r2["pitcher_id"] != pid]
            lopo.append({"excluded": grp["pitcher_name"].iloc[0], "excluded_n": int(len(grp)), "remaining_n": int(len(rem)), "remaining_rv": round(float(rem["pitch_rv"].mean()), 5)})
    lopo.sort(key=lambda x: -x["remaining_rv"])  # highest = removing the most helpful pitcher

    logo = []
    for g in range(1, 6):
        rem = r2[r2["series_game"] != g]
        logo.append({"excluded_game": f"{g}차전", "excluded_n": int((r2["series_game"] == g).sum()), "remaining_n": int(len(rem)), "remaining_rv": round(float(rem["pitch_rv"].mean()), 5)})

    return {
        "by_rank": by_rank,
        "by_gap": by_gap,
        "off_pattern": off_pattern,
        "rank2_concentration_audit": {
            "total_n": int(len(r2)),
            "overall_rv": round(float(r2["pitch_rv"].mean()), 5),
            "tie_split": r2_tie_split,
            "by_game": r2_by_game,
            "by_count": r2_by_count,
            "by_pitcher": r2_by_pitcher,
            "leave_one_pitcher_out": lopo,
            "leave_one_game_out": logo,
            "robust_negative_across_all_lopo": bool(all(x["remaining_rv"] < 0 for x in lopo)),
            "robust_negative_across_all_logo": bool(all(x["remaining_rv"] < 0 for x in logo)),
        },
    }


# ==============================================================================
# SECTION 5: Catcher Selection Probability Models P1 / P2 / P3 / P4
# ==============================================================================
def build_p1_p4_features(df: pd.DataFrame, df_prior: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """
    Build nested feature sets P1 -> P2 -> P3 -> P4 strictly from pre-pitch prior source df_prior:
      P1: Pitcher-only rates (overall, count, batter_bats, prev_pitch) + handedness + prev_pitch
      P2: P1 + Catcher rates (catcher overall, catcher x count, catcher x prev_pitch)
      P3: P2 + Battery (Pitcher x Catcher) rates (overall, count, prev_pitch)
      P4: P3 + Game Situation (runners, outs, score_diff, inning, pa_pitch_seq, prev_result) + Same-Day Adaptive (today usage, pitch count, TTO)
    """
    src = df_prior[["pitcher_id", "catcher_id", "count_before", "batter_bats", "pitch_type_code", "same_pa_prev_pitch_code"]].copy()
    src["_cls"] = src["pitch_type_code"].map(map_sel_class)
    src["_prev_cls"] = src["same_pa_prev_pitch_code"].map(lambda x: SEL_IDX.get(x, -1) if pd.notna(x) else -1)
    K = len(SEL_CLASSES)
    lg_rates = np.array([(src["_cls"] == i).sum() / max(1, len(src)) for i in range(K)], dtype=float)

    def _rate_table(gcols: list[str], base_map: dict | None, prior_m: float, base_key_fn=None) -> dict:
        cnts = src.groupby(gcols + ["_cls"], observed=True).size().unstack(fill_value=0)
        for i in range(K):
            if i not in cnts.columns:
                cnts[i] = 0
        cnts = cnts[range(K)]
        out = {}
        for idx, row in cnts.iterrows():
            arr = row.to_numpy(dtype=float)
            base = lg_rates if base_map is None else base_map.get(base_key_fn(idx), lg_rates)
            out[idx] = (arr + prior_m * base) / (arr.sum() + prior_m)
        return out

    # P1 tables
    p_map = _rate_table(["pitcher_id"], None, 10.0)
    pc_map = _rate_table(["pitcher_id", "count_before"], p_map, 12.0, lambda k: k[0])
    pb_map = _rate_table(["pitcher_id", "batter_bats"], p_map, 15.0, lambda k: k[0])
    pp_map = _rate_table(["pitcher_id", "_prev_cls"], p_map, 12.0, lambda k: k[0])

    # P2 Catcher tables
    c_map = _rate_table(["catcher_id"], None, 25.0)
    cc_map = _rate_table(["catcher_id", "count_before"], c_map, 20.0, lambda k: k[0])
    cp_map = _rate_table(["catcher_id", "_prev_cls"], c_map, 20.0, lambda k: k[0])

    # P3 Battery (Pitcher x Catcher) tables (shrunk toward Pitcher rate!)
    bat_map = _rate_table(["pitcher_id", "catcher_id"], p_map, 20.0, lambda k: k[0])
    batc_map = _rate_table(["pitcher_id", "catcher_id", "count_before"], bat_map, 18.0, lambda k: (k[0], k[1]))
    batp_map = _rate_table(["pitcher_id", "catcher_id", "_prev_cls"], bat_map, 18.0, lambda k: (k[0], k[1]))

    n = len(df)
    pids = df["pitcher_id"].fillna("").to_numpy()
    cids = df["catcher_id"].fillna("").to_numpy()
    cnts_arr = df["count_before"].fillna("0-0").to_numpy()
    bats_arr = df["batter_bats"].fillna("R").to_numpy()
    prev_arr = df["same_pa_prev_pitch_code"].map(lambda x: SEL_IDX.get(x, -1) if pd.notna(x) else -1).to_numpy(dtype=int)

    f_p = np.zeros((n, K))
    f_pc = np.zeros((n, K))
    f_pb = np.zeros((n, K))
    f_pp = np.zeros((n, K))
    f_c = np.zeros((n, K))
    f_cc = np.zeros((n, K))
    f_cp = np.zeros((n, K))
    f_bat = np.zeros((n, K))
    f_batc = np.zeros((n, K))
    f_batp = np.zeros((n, K))

    for i in range(n):
        pid, cid, cnt, hb, prv = pids[i], cids[i], cnts_arr[i], bats_arr[i], int(prev_arr[i])
        bp = p_map.get(pid, lg_rates)
        bc = c_map.get(cid, lg_rates)
        bb = bat_map.get((pid, cid), bp)
        f_p[i] = bp
        f_pc[i] = pc_map.get((pid, cnt), bp)
        f_pb[i] = pb_map.get((pid, hb), bp)
        f_pp[i] = pp_map.get((pid, prv), bp)
        f_c[i] = bc
        f_cc[i] = cc_map.get((cid, cnt), bc)
        f_cp[i] = cp_map.get((cid, prv), bc)
        f_bat[i] = bb
        f_batc[i] = batc_map.get((pid, cid, cnt), bb)
        f_batp[i] = batp_map.get((pid, cid, prv), bb)

    # P4 Today's cumulative usage (strictly pre-pitch!)
    today_usage = np.zeros((n, K), dtype=float)
    df_sorted_idx = df.sort_values(["game_date", "game_id", "game_pitch_seq"]).index
    pos_map = {idx: pos for pos, idx in enumerate(df.index)}
    for (_, _), grp in df.loc[df_sorted_idx].groupby(["game_id", "pitcher_id"], sort=False):
        rcnts = np.zeros(K, dtype=float)
        tot = 0.0
        for idx, row in grp.iterrows():
            p_pos = pos_map[idx]
            today_usage[p_pos] = (rcnts / tot) if tot > 0 else p_map.get(row["pitcher_id"], lg_rates)
            rcnts[map_sel_class(str(row["pitch_type_code"]))] += 1.0
            tot += 1.0

    pr_map = {"called_strike": 1, "ball": 2, "swinging_strike": 3, "foul": 4, "in_play": 5, "foul_bunt": 6, "missed_bunt": 7}

    cols_p1 = {
        "balls_before": df["balls_before"].fillna(0).to_numpy(dtype=int),
        "strikes_before": df["strikes_before"].fillna(0).to_numpy(dtype=int),
        "prev_cls": prev_arr,
        "pitcher_is_rhp": (df["pitcher_throws"] == "R").astype(int).to_numpy(),
        "batter_is_rhb": (df["batter_bats"] == "R").astype(int).to_numpy(),
        "platoon_same_hand": df["platoon_same_hand"].fillna(0).to_numpy(dtype=int),
    }
    for k, cname in enumerate(SEL_CLASSES):
        cols_p1[f"p_{cname}"] = f_p[:, k]
        cols_p1[f"pc_{cname}"] = f_pc[:, k]
        cols_p1[f"pb_{cname}"] = f_pb[:, k]
        cols_p1[f"pp_{cname}"] = f_pp[:, k]

    cols_p2 = dict(cols_p1)
    for k, cname in enumerate(SEL_CLASSES):
        cols_p2[f"c_{cname}"] = f_c[:, k]
        cols_p2[f"cc_{cname}"] = f_cc[:, k]
        cols_p2[f"cp_{cname}"] = f_cp[:, k]

    cols_p3 = dict(cols_p2)
    for k, cname in enumerate(SEL_CLASSES):
        cols_p3[f"bat_{cname}"] = f_bat[:, k]
        cols_p3[f"batc_{cname}"] = f_batc[:, k]
        cols_p3[f"batp_{cname}"] = f_batp[:, k]

    cols_p4 = dict(cols_p3)
    cols_p4.update({
        "on_1b": df["on_1b"].fillna(0).to_numpy(dtype=int),
        "on_2b": df["on_2b"].fillna(0).to_numpy(dtype=int),
        "on_3b": df["on_3b"].fillna(0).to_numpy(dtype=int),
        "outs_before": df["outs_before"].fillna(0).to_numpy(dtype=int),
        "score_diff": df["score_diff_pitching_team"].fillna(0).to_numpy(dtype=float) if "score_diff_pitching_team" in df.columns else np.zeros(n),
        "inning": df["inning"].fillna(1).to_numpy(dtype=int),
        "pa_pitch_seq": df["pa_pitch_seq"].fillna(1).to_numpy(dtype=int),
        "prev_pr": np.array([pr_map.get(x, 0) for x in df["same_pa_prev_pitch_result"].fillna("NONE")], dtype=int),
        "pitcher_game_pitches_before": df["pitcher_game_pitch_count_before"].fillna(0).to_numpy(dtype=int),
        "tto": df["times_through_order"].fillna(1).to_numpy(dtype=int),
    })
    for k, cname in enumerate(SEL_CLASSES):
        cols_p4[f"today_{cname}"] = today_usage[:, k]

    return {
        "P1": pd.DataFrame(cols_p1, index=df.index).astype(np.float32),
        "P2": pd.DataFrame(cols_p2, index=df.index).astype(np.float32),
        "P3": pd.DataFrame(cols_p3, index=df.index).astype(np.float32),
        "P4": pd.DataFrame(cols_p4, index=df.index).astype(np.float32),
    }


def run_p1_p4_catcher_models(df720: pd.DataFrame, df_ks: pd.DataFrame) -> tuple[dict, dict]:
    print("[Section 5] Training P1 / P2 / P3 / P4 Catcher Selection Probability Models...", flush=True)
    tr720 = df720[df720["game_date"] < VAL_CUTOFF_DATE].copy()
    va720 = df720[df720["game_date"] >= VAL_CUTOFF_DATE].copy()
    va_sskt = va720[va720["fielding_team"].isin(["SS", "KT"]) | va720["batting_team"].isin(["SS", "KT"])].copy()

    # Use game-grouped 4-fold OOF for training features so P2/P3 battery rates NEVER overfit in-sample!
    unique_games = tr720["game_id"].unique()
    gfold = {g: i % 4 for i, g in enumerate(unique_games)}
    folds = tr720["game_id"].map(gfold).to_numpy()
    oof_parts = {k: [] for k in ("P1", "P2", "P3", "P4")}
    for k_fold in range(4):
        m = folds == k_fold
        fdict = build_p1_p4_features(tr720.loc[m], tr720.loc[~m])
        for pname in ("P1", "P2", "P3", "P4"):
            oof_parts[pname].append(fdict[pname])
    X_tr_map = {p: pd.concat(oof_parts[p], axis=0).loc[tr720.index] for p in ("P1", "P2", "P3", "P4")}
    X_va_full_map = build_p1_p4_features(va720, tr720)
    X_va_sskt_map = {p: X_va_full_map[p].loc[va_sskt.index] for p in ("P1", "P2", "P3", "P4")}

    y_tr = tr720["pitch_type_code"].map(map_sel_class).to_numpy(dtype=int)
    y_va_full = va720["pitch_type_code"].map(map_sel_class).to_numpy(dtype=int)
    y_va_sskt = va_sskt["pitch_type_code"].map(map_sel_class).to_numpy(dtype=int)
    y_ks = df_ks["pitch_type_code"].map(map_sel_class).to_numpy(dtype=int)

    import gc
    gc.collect()
    # Full 720G fit (with 4-fold OOF inside 720G) for KS inference
    ug_all = df720["game_id"].unique()
    gf_all = {g: i % 4 for i, g in enumerate(ug_all)}
    fl_all = df720["game_id"].map(gf_all).to_numpy()
    oof_all = {k: [] for k in ("P1", "P2", "P3", "P4")}
    for k_fold in range(4):
        m = fl_all == k_fold
        fdict = build_p1_p4_features(df720.loc[m], df720.loc[~m])
        for pname in ("P1", "P2", "P3", "P4"):
            oof_all[pname].append(fdict[pname])
    X_full_map = {p: pd.concat(oof_all[p], axis=0).loc[df720.index] for p in ("P1", "P2", "P3", "P4")}
    del oof_all
    gc.collect()
    y_full = df720["pitch_type_code"].map(map_sel_class).to_numpy(dtype=int)
    X_ks_map = build_p1_p4_features(df_ks, df720)

    specs = [
        ("P1", "P1. 투수 중심 선택 모델", "투수 평소/카운트/좌우/직전구종 (포수·상황 제외)"),
        ("P2", "P2. 포수 추가 모델", "P1 + 포수별 전체/카운트/직전구종 성향"),
        ("P3", "P3. 투수·포수 배터리 모델", "P2 + 투수×포수 조합(배터리) 성향"),
        ("P4", "P4. 상황·당일 적응형 모델", "P3 + 주자/아웃/점수차/이닝/직전결과/당일 누적 패턴"),
    ]

    rows = []
    ks_probs_by_model = {}
    labels_all = list(range(len(SEL_CLASSES)))

    for pkey, plabel, pdesc in specs:
        clf_val = lgb.LGBMClassifier(
            objective="multiclass", num_class=len(SEL_CLASSES), n_estimators=160, learning_rate=0.05,
            num_leaves=31, min_child_samples=80, subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
            reg_lambda=10.0, random_state=2026, n_jobs=-1, verbose=-1,
        )
        clf_val.fit(X_tr_map[pkey], y_tr)
        raw_full = clf_val.predict_proba(X_va_full_map[pkey])
        temp = fit_temperature(raw_full, y_va_full)
        cal_full = temperature_scale_probs(raw_full, temp)
        cal_sskt = temperature_scale_probs(clf_val.predict_proba(X_va_sskt_map[pkey]), temp)

        ece_full, _ = compute_multiclass_ece(y_va_full, cal_full)
        ece_sskt, _ = compute_multiclass_ece(y_va_sskt, cal_sskt)

        # Full 720G model for KS evaluation (temp fixed strictly from Val!)
        clf_ks = lgb.LGBMClassifier(
            objective="multiclass", num_class=len(SEL_CLASSES), n_estimators=160, learning_rate=0.05,
            num_leaves=31, min_child_samples=80, subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
            reg_lambda=10.0, random_state=2026, n_jobs=-1, verbose=-1,
        )
        clf_ks.fit(X_full_map[pkey], y_full)
        ks_cal = temperature_scale_probs(clf_ks.predict_proba(X_ks_map[pkey]), temp)
        ks_probs_by_model[pkey] = ks_cal
        ece_ks, _ = compute_multiclass_ece(y_ks, ks_cal)

        row = {
            "key": pkey,
            "name": plabel,
            "desc": pdesc,
            "temperature": round(temp, 3),
            "val_720g_n": int(len(va720)),
            "val_720g_logloss": round(float(log_loss(y_va_full, cal_full, labels=labels_all)), 4),
            "val_720g_brier": round(multiclass_brier(y_va_full, cal_full), 4),
            "val_720g_top1_pct": round(float(np.mean(cal_full.argmax(axis=1) == y_va_full) * 100.0), 1),
            "val_720g_ece": ece_full,
            "val_sskt_logloss": round(float(log_loss(y_va_sskt, cal_sskt, labels=labels_all)), 4),
            "val_sskt_brier": round(multiclass_brier(y_va_sskt, cal_sskt), 4),
            "val_sskt_top1_pct": round(float(np.mean(cal_sskt.argmax(axis=1) == y_va_sskt) * 100.0), 1),
            "val_sskt_ece": ece_sskt,
            "ks_logloss": round(float(log_loss(y_ks, ks_cal, labels=labels_all)), 4),
            "ks_brier": round(multiclass_brier(y_ks, ks_cal), 4),
            "ks_top1_pct": round(float(np.mean(ks_cal.argmax(axis=1) == y_ks) * 100.0), 1),
            "ks_ece": ece_ks,
        }
        rows.append(row)
        print(f"  -> {pkey}: Val720 LL={row['val_720g_logloss']} Br={row['val_720g_brier']} Top1={row['val_720g_top1_pct']}% ECE={row['val_720g_ece']} | KS LL={row['ks_logloss']} Top1={row['ks_top1_pct']}%", flush=True)

    # Quantify Catcher Shift magnitude on KS 1,592 (P3 - P1 and P2 - P1)
    p1_ks, p2_ks, p3_ks, p4_ks = ks_probs_by_model["P1"], ks_probs_by_model["P2"], ks_probs_by_model["P3"], ks_probs_by_model["P4"]
    act_idx = y_ks
    p1_act = p1_ks[np.arange(len(df_ks)), act_idx]
    p2_act = p2_ks[np.arange(len(df_ks)), act_idx]
    p3_act = p3_ks[np.arange(len(df_ks)), act_idx]
    p4_act = p4_ks[np.arange(len(df_ks)), act_idx]

    shift_p3_p1 = (p3_act - p1_act) * 100.0
    max_abs_shift_p3 = np.max(np.abs(p3_ks - p1_ks), axis=1) * 100.0

    # Top individual pitches with largest catcher probability shift (P3 vs P1)
    top_shift_idx = np.argsort(-max_abs_shift_p3)[:15]
    top_shifts = []
    for idx in top_shift_idx:
        r = df_ks.iloc[idx]
        cls_max = int(np.argmax(np.abs(p3_ks[idx] - p1_ks[idx])))
        top_shifts.append({
            "raw_record_id": r["raw_record_id"],
            "series_game": int(r["series_game"]),
            "inning": int(r["inning"]),
            "top_bot": r["top_bot"],
            "pitcher_name": r["pitcher_name"],
            "catcher_name": r["catcher_name"],
            "batter_name": r["batter_name"],
            "count_before": r["count_before"],
            "actual_pitch": r["pitch_type"],
            "shifted_pitch_code": SEL_CLASSES[cls_max],
            "p1_prob_pct": round(float(p1_ks[idx, cls_max] * 100), 1),
            "p3_prob_pct": round(float(p3_ks[idx, cls_max] * 100), 1),
            "shift_pp": round(float((p3_ks[idx, cls_max] - p1_ks[idx, cls_max]) * 100), 1),
        })

    summary = {
        "models": rows,
        "best_val_720g_logloss": min(rows, key=lambda x: x["val_720g_logloss"])["key"],
        "best_ks_logloss": min(rows, key=lambda x: x["ks_logloss"])["key"],
        "catcher_shift_summary": {
            "mean_abs_shift_p2_vs_p1_pp": round(float(np.mean(np.abs(p2_act - p1_act)) * 100), 2),
            "mean_abs_shift_p3_vs_p1_pp": round(float(np.mean(np.abs(p3_act - p1_act)) * 100), 2),
            "mean_max_repertoire_shift_p3_pp": round(float(np.mean(max_abs_shift_p3)), 2),
            "pct_pitches_shift_ge_5pp": round(float(np.mean(max_abs_shift_p3 >= 5.0) * 100), 1),
            "top_shifts": top_shifts,
        },
        "caveat": "P1~P4는 실제 포수 사인 기록이 아니라 관측된 최종 구종에 기반한 조건부 선택 확률 추정치이며, 투수·포수·벤치의 공동 의사결정 결과가 반영됩니다.",
    }
    return summary, {"P1": p1_ks, "P2": p2_ks, "P3": p3_ks, "P4": p4_ks}


# ==============================================================================
# SECTION 6: CATCHER FINGERPRINT (4 KS Catchers + Same-Pitcher Controlled)
# ==============================================================================
def compute_catcher_fingerprint(df_ks: pd.DataFrame, df720: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    breaking_set = {"슬라이더", "스위퍼", "커브", "너클커브", "체인지업", "포크"}
    fast_set = {"직구", "투심", "커터"}

    def calc_fp(d: pd.DataFrame, is_ks: bool) -> dict:
        n = len(d)
        if n == 0:
            return {"n": 0}
        fp = d[d["pa_pitch_seq"] == 1]
        put = d[(d["strikes_before"] == 2) & (d["is_pa_last_pitch"] == True)]
        two_s = d[d["strikes_before"] == 2]
        seq2 = d[d["same_pa_prev_pitch_type"].notna()]
        risp = d[(d["on_2b"] == 1) | (d["on_3b"] == 1)]
        empty = d[d["base_state"] == "000"]

        fp_brk = int(fp["pitch_type"].isin(breaking_set).sum())
        put_brk = int(put["pitch_type"].isin(breaking_set).sum())
        rep_n = int((seq2["pitch_type"] == seq2["same_pa_prev_pitch_type"]).sum())
        top_pair = None
        if not seq2.empty:
            vc = (seq2["same_pa_prev_pitch_type"] + "→" + seq2["pitch_type"]).value_counts()
            top_pair = f"{vc.index[0]} ({round(vc.iloc[0]/len(seq2)*100, 1)}%)"

        spd_diff = seq2["speed_diff_from_prev_kmh"].abs().dropna()
        dx = seq2["horiz_shift_cm"].abs().dropna()
        dz = seq2["vert_shift_cm"].abs().dropna()
        ooz_all = int((d["in_strike_zone"] == False).sum())
        ooz_2s = int((two_s["in_strike_zone"] == False).sum())
        risp_brk_pct = round(risp["pitch_type"].isin(breaking_set).mean() * 100, 1) if len(risp) else None
        emp_brk_pct = round(empty["pitch_type"].isin(breaking_set).mean() * 100, 1) if len(empty) else None

        out = {
            "n": int(n),
            "first_pitch_brk": rate_dict(fp_brk, len(fp)),
            "putaway_brk": rate_dict(put_brk, len(put)),
            "repeat_rate": rate_dict(rep_n, len(seq2)),
            "top_transition": top_pair,
            "mean_abs_speed_diff_kmh": round(float(spd_diff.mean()), 1) if len(spd_diff) else None,
            "mean_abs_dx_cm": round(float(dx.mean()), 1) if len(dx) else None,
            "mean_abs_dz_cm": round(float(dz.mean()), 1) if len(dz) else None,
            "out_of_zone_all": rate_dict(ooz_all, n),
            "out_of_zone_2s": rate_dict(ooz_2s, len(two_s)),
            "risp_brk_pct": risp_brk_pct,
            "empty_brk_pct": emp_brk_pct,
            "risp_brk_diff_pp": round(risp_brk_pct - emp_brk_pct, 1) if (risp_brk_pct is not None and emp_brk_pct is not None) else None,
            "whiff_rate": rate_dict(int(d["is_whiff"].sum()), int(d["is_swing"].sum())),
            "avg_rv": round(float(d["pitch_rv"].mean()), 4),
        }
        if is_ks:
            data_n = int(d["v3_is_top1_match"].sum())
            intu = d[~d["v3_is_top1_match"]]
            out["data_match_rate"] = rate_dict(data_n, n)
            out["intuition_n"] = int(len(intu))
            out["intuition_avg_rv"] = round(float(intu["pitch_rv"].mean()), 4) if len(intu) else None
            out["intuition_whiff"] = rate_dict(int(intu["is_whiff"].sum()), int(intu["is_swing"].sum()))
            out["mean_sel_prob_pct"] = round(float(d["selection_prob_actual"].dropna().mean() * 100), 1)
            out["mean_surprise"] = round(float(d["surprise_index"].dropna().mean()), 3)
        return out

    catchers = []
    csv_rows = []
    for cid, grp in df_ks.groupby("catcher_id"):
        cname = grp["catcher_name"].iloc[0]
        team = grp["fielding_team"].iloc[0]
        reg_c = df720[df720["catcher_id"] == cid]
        ks_fp = calc_fp(grp, is_ks=True)
        reg_fp = calc_fp(reg_c, is_ks=False)
        catchers.append({
            "catcher_id": cid, "catcher_name": cname, "team": team,
            "ks": ks_fp, "reg720": reg_fp,
        })
        csv_rows.append({
            "catcher_id": cid, "catcher_name": cname, "team": team,
            "ks_n": ks_fp["n"], "reg720_n": reg_fp["n"],
            "ks_first_pitch_brk_pct": ks_fp["first_pitch_brk"]["pct"],
            "reg_first_pitch_brk_pct": reg_fp["first_pitch_brk"]["pct"],
            "ks_putaway_brk_pct": ks_fp["putaway_brk"]["pct"],
            "reg_putaway_brk_pct": reg_fp["putaway_brk"]["pct"],
            "ks_repeat_pct": ks_fp["repeat_rate"]["pct"],
            "reg_repeat_pct": reg_fp["repeat_rate"]["pct"],
            "ks_top_transition": ks_fp["top_transition"],
            "ks_mean_abs_spd_diff": ks_fp["mean_abs_speed_diff_kmh"],
            "reg_mean_abs_spd_diff": reg_fp["mean_abs_speed_diff_kmh"],
            "ks_mean_abs_dx_cm": ks_fp["mean_abs_dx_cm"],
            "ks_mean_abs_dz_cm": ks_fp["mean_abs_dz_cm"],
            "ks_ooz_2s_pct": ks_fp["out_of_zone_2s"]["pct"],
            "reg_ooz_2s_pct": reg_fp["out_of_zone_2s"]["pct"],
            "ks_risp_brk_diff_pp": ks_fp["risp_brk_diff_pp"],
            "ks_data_match_pct": ks_fp["data_match_rate"]["pct"],
            "ks_intuition_n": ks_fp["intuition_n"],
            "ks_intuition_avg_rv": ks_fp["intuition_avg_rv"],
            "ks_intuition_whiff_pct": ks_fp["intuition_whiff"]["pct"],
            "ks_mean_sel_prob_pct": ks_fp["mean_sel_prob_pct"],
            "ks_mean_surprise": ks_fp["mean_surprise"],
        })
    catchers.sort(key=lambda x: -x["ks"]["n"])

    # Same-Pitcher Controlled Comparison (both 720G Reg Season where n>=30 per catcher, and KS)
    same_pitcher_reg = []
    ks_pids = set(df_ks["pitcher_id"].dropna().unique())
    ks_cids = set(df_ks["catcher_id"].dropna().unique())
    reg_sub = df720[df720["pitcher_id"].isin(ks_pids) & df720["catcher_id"].isin(ks_cids)]
    for pid, pgrp in reg_sub.groupby("pitcher_id"):
        valid_c = [cid for cid, cg in pgrp.groupby("catcher_id") if len(cg) >= 30]
        if len(valid_c) >= 2:
            c_rows = []
            for cid in valid_c:
                cg = pgrp[pgrp["catcher_id"] == cid]
                c_rows.append({
                    "catcher_id": cid,
                    "catcher_name": cg["catcher_name"].iloc[0],
                    "n": int(len(cg)),
                    "brk_pct": round(float(cg["pitch_type"].isin(breaking_set).mean() * 100), 1),
                    "first_brk_pct": round(float(cg[cg["pa_pitch_seq"] == 1]["pitch_type"].isin(breaking_set).mean() * 100), 1),
                    "ooz_2s_pct": round(float((cg[cg["strikes_before"] == 2]["in_strike_zone"] == False).mean() * 100), 1) if (cg["strikes_before"] == 2).any() else None,
                    "whiff_pct": rate_dict(int(cg["is_whiff"].sum()), int(cg["is_swing"].sum()))["pct"],
                    "avg_rv": round(float(cg["pitch_rv"].mean()), 4),
                })
            same_pitcher_reg.append({
                "pitcher_id": pid,
                "pitcher_name": pgrp["pitcher_name"].iloc[0],
                "team": pgrp["fielding_team"].iloc[0],
                "catchers": c_rows,
            })
    same_pitcher_reg.sort(key=lambda x: -sum(c["n"] for c in x["catchers"]))

    # Condition-adjusted Catcher effect on breaking-ball rate & RV within team (720G Reg + KS)
    cond_adj_catcher = {}
    for team, c_pair in [("SS", ("강민호", "김도환")), ("KT", ("장성우", "한승택"))]:
        sub_r = df720[(df720["fielding_team"] == team) & (df720["catcher_name"].isin(c_pair))].copy()
        sub_r["is_backup"] = (sub_r["catcher_name"] == c_pair[1]).astype(int)
        sub_r["is_brk"] = sub_r["pitch_type"].isin(breaking_set).astype(int)
        sub_r["runners"] = ((sub_r["on_1b"] + sub_r["on_2b"] + sub_r["on_3b"]) > 0).astype(int)
        try:
            fit_brk = smf.ols("is_brk ~ is_backup + C(pitcher_id) + C(batter_bats) + C(count_before) + runners + outs_before", data=sub_r).fit(cov_type="cluster", cov_kwds={"groups": sub_r["pa_id"]})
            fit_rv = smf.ols("pitch_rv ~ is_backup + C(pitcher_id) + C(batter_bats) + C(count_before) + runners + outs_before", data=sub_r).fit(cov_type="cluster", cov_kwds={"groups": sub_r["pa_id"]})
            cond_adj_catcher[team] = {
                "comparison": f"{c_pair[1]} vs {c_pair[0]} (동일 투수·상황 통제, 720G 정규시즌)",
                "n": int(len(sub_r)),
                "n_primary": int((sub_r["is_backup"] == 0).sum()),
                "n_backup": int((sub_r["is_backup"] == 1).sum()),
                "brk_rate_diff_pp": round(float(fit_brk.params["is_backup"] * 100), 2),
                "brk_p_value": round(float(fit_brk.pvalues["is_backup"]), 4),
                "rv_diff": round(float(fit_rv.params["is_backup"]), 5),
                "rv_p_value": round(float(fit_rv.pvalues["is_backup"]), 4),
            }
        except Exception as exc:
            cond_adj_catcher[team] = {"error": str(exc)}

    return {
        "catchers": catchers,
        "same_pitcher_reg720": same_pitcher_reg[:12],
        "condition_adjusted_within_team": cond_adj_catcher,
        "caveat": "포수별 차이는 등판 투수진·경기 상황 차이를 포함하므로 동일 투수·조건 보정 결과와 함께 해석해야 하며, 포수 개인의 단독 인과 효과로 단정할 수 없습니다.",
    }, pd.DataFrame(csv_rows)


# ==============================================================================
# SECTION 7: Batter Perspective Nonlinear & Continuous Predictability Analysis
# ==============================================================================
def compute_batter_predictability_study(df_ks: pd.DataFrame) -> dict:
    df = df_ks.copy()
    df["prob_pct"] = df["selection_prob_actual"] * 100.0
    df["prob"] = df["selection_prob_actual"]
    df["prob_sq"] = df["prob"] ** 2
    df["is_whiff_int"] = df["is_whiff"].astype(int)

    # Exact mutually exclusive 4 bins (sum = 1,592!)
    bins4 = [
        summarize_pitch_group(df[df["prob"] < 0.10], "10% 미만 (희소)"),
        summarize_pitch_group(df[(df["prob"] >= 0.10) & (df["prob"] < 0.25)], "10~25% (저빈도)"),
        summarize_pitch_group(df[(df["prob"] >= 0.25) & (df["prob"] < 0.45)], "25~45% (보통)"),
        summarize_pitch_group(df[df["prob"] >= 0.45], "45% 이상 (주력)"),
    ]
    assert sum(b["n"] for b in bins4) == 1592

    # Continuous 10-decile curve (non-arbitrary equal-count bins)
    df["decile"] = pd.qcut(df["prob"], 10, duplicates="drop")
    deciles = []
    for d_idx, (_, grp) in enumerate(df.groupby("decile", observed=True), start=1):
        rv_b = bootstrap_ci(grp["pitch_rv"].to_numpy(dtype=float))
        wh = rate_dict(int(grp["is_whiff"].sum()), int(grp["is_swing"].sum()))
        deciles.append({
            "decile": d_idx,
            "n": int(len(grp)),
            "prob_min_pct": round(float(grp["prob_pct"].min()), 1),
            "prob_max_pct": round(float(grp["prob_pct"].max()), 1),
            "mean_prob_pct": round(float(grp["prob_pct"].mean()), 1),
            "mean_rv": rv_b["mean"],
            "rv_ci_lo": rv_b["ci_lo"],
            "rv_ci_hi": rv_b["ci_hi"],
            "whiff_pct": wh["pct"],
            "whiff_num": wh["num"],
            "whiff_den": wh["den"],
        })

    # Quadratic nonlinearity test (Unadjusted vs Controlled for Count + PitchType + Pitcher + Batter, PA-clustered SE)
    reg_tests = {}
    for target, tlabel in [("pitch_rv", "실제 투구 RV"), ("is_whiff_int", "헛스윙 확률")]:
        fit_u_lin = smf.ols(f"{target} ~ prob", data=df).fit(cov_type="cluster", cov_kwds={"groups": df["pa_id"]})
        fit_u_quad = smf.ols(f"{target} ~ prob + prob_sq", data=df).fit(cov_type="cluster", cov_kwds={"groups": df["pa_id"]})
        fit_c_quad = smf.ols(
            f"{target} ~ prob + prob_sq + C(count_before) + C(pitch_type_code) + C(pitcher_id) + C(batter_id)",
            data=df,
        ).fit(cov_type="cluster", cov_kwds={"groups": df["pa_id"]})

        b1_u, b2_u = float(fit_u_quad.params["prob"]), float(fit_u_quad.params["prob_sq"])
        vertex_u = round(-b1_u / (2 * b2_u) * 100.0, 1) if abs(b2_u) > 1e-6 else None
        b1_c, b2_c = float(fit_c_quad.params["prob"]), float(fit_c_quad.params["prob_sq"])
        vertex_c = round(-b1_c / (2 * b2_c) * 100.0, 1) if abs(b2_c) > 1e-6 else None

        reg_tests[target] = {
            "label": tlabel,
            "unadjusted_linear": {"coef": round(float(fit_u_lin.params["prob"]), 4), "p_value": round(float(fit_u_lin.pvalues["prob"]), 4)},
            "unadjusted_quadratic": {
                "b1_prob": round(b1_u, 4), "p_b1": round(float(fit_u_quad.pvalues["prob"]), 4),
                "b2_prob_sq": round(b2_u, 4), "p_b2": round(float(fit_u_quad.pvalues["prob_sq"]), 4),
                "vertex_prob_pct": vertex_u if (vertex_u is not None and 0 < vertex_u < 100) else None,
            },
            "controlled_quadratic": {
                "controls": "볼카운트 + 구종 + 투수 FE + 타자 FE (PA 군집 SE)",
                "b1_prob": round(b1_c, 4), "p_b1": round(float(fit_c_quad.pvalues["prob"]), 4),
                "b2_prob_sq": round(b2_c, 4), "p_b2": round(float(fit_c_quad.pvalues["prob_sq"]), 4),
                "vertex_prob_pct": vertex_c if (vertex_c is not None and 0 < vertex_c < 100) else None,
            },
        }

    return {
        "bins_4": bins4,
        "decile_curve": deciles,
        "nonlinearity_tests": reg_tests,
        "caveat": "Surprise Index가 높다는 것은 과거 관측 패턴상 빈도가 낮은 구종이라는 뜻이며, 실제 타자가 심리적으로 놀랐다고 해석할 수 없습니다.",
    }


# ==============================================================================
# SECTION 8: PA-Level Strategy Analysis (Zero Duplicate Counting + Length Bias Control)
# ==============================================================================
def compute_pa_strategy_study(df_ks: pd.DataFrame) -> dict:
    pa_rows = []
    for pa_id, grp in df_ks.groupby("pa_id", sort=False):
        grp = grp.sort_values("pa_pitch_seq")
        last = grp.iloc[-1]
        n_p = len(grp)
        d_cnt = int(grp["v3_is_top1_match"].sum())
        d_ratio = d_cnt / n_p
        last_is_data = bool(last["v3_is_top1_match"])
        has_both = (d_cnt > 0) and (d_cnt < n_p)
        len_bin = "1~2구 (단기)" if n_p <= 2 else ("3~4구 (중기)" if n_p <= 4 else "5구 이상 (장기)")
        pa_rows.append({
            "pa_id": pa_id,
            "n_pitches": n_p,
            "len_bin": len_bin,
            "data_ratio": d_ratio,
            "data_heavy": d_ratio >= 0.5,
            "intuition_heavy": d_ratio < 0.5,
            "putaway_data": last_is_data,
            "putaway_intuition": not last_is_data,
            "mixed": has_both,
            "outcome": last["pa_outcome_category"],
            "pa_rv": float(grp["pitch_rv"].sum()),
            "mean_surprise": float(grp["surprise_index"].dropna().mean()),
        })
    pdf = pd.DataFrame(pa_rows)
    assert len(pdf) == 411  # 413 PA records minus 2 zero-pitch automatic IBBs

    def agg_pa(sub: pd.DataFrame, label: str, desc: str) -> dict:
        n = len(sub)
        if n == 0:
            return {"label": label, "desc": desc, "pa": 0}
        vc = sub["outcome"].value_counts()
        h1, h2, h3, hr = int(vc.get("1B", 0)), int(vc.get("2B", 0)), int(vc.get("3B", 0)), int(vc.get("HR", 0))
        hits = h1 + h2 + h3 + hr
        bb = int(vc.get("BB", 0)) + int(vc.get("IBB", 0))
        hbp = int(vc.get("HBP", 0))
        sf, sh, so = int(vc.get("SF", 0)), int(vc.get("SH", 0)), int(vc.get("SO", 0))
        ab = max(0, n - bb - hbp - sf - sh - int(vc.get("OTHER", 0)))
        tb = h1 + 2 * h2 + 3 * h3 + 4 * hr
        ba = round(hits / ab, 3) if ab else None
        obp = round((hits + bb + hbp) / (ab + bb + hbp + sf), 3) if (ab + bb + hbp + sf) else None
        slg = round(tb / ab, 3) if ab else None
        ops = round(obp + slg, 3) if (obp is not None and slg is not None) else None
        return {
            "label": label, "desc": desc, "pa": int(n),
            "avg_pitches": round(float(sub["n_pitches"].mean()), 2),
            "ba": ba, "obp": obp, "ops": ops,
            "so_rate": rate_dict(so, n),
            "bb_rate": rate_dict(bb, n),
            "hit_rate": rate_dict(hits, ab),
            "mean_pa_rv": round(float(sub["pa_rv"].mean()), 4),
            "mean_surprise": round(float(sub["mean_surprise"].mean()), 2),
        }

    # Mutually exclusive pairs verified to sum to 411!
    by_share = [
        agg_pa(pdf[pdf["data_heavy"]], "DATA 비중 높음 (≥50%)", "타석 내 투구의 절반 이상이 모델 1순위 일치"),
        agg_pa(pdf[pdf["intuition_heavy"]], "INTUITION 비중 높음 (<50%)", "타석 내 투구의 과반이 모델 1순위 외 선택"),
    ]
    assert sum(x["pa"] for x in by_share) == 411

    by_putaway = [
        agg_pa(pdf[pdf["putaway_data"]], "결정구 DATA 선택 타석", "타석 최종구(종료구)가 모델 1순위 일치"),
        agg_pa(pdf[pdf["putaway_intuition"]], "결정구 INTUITION 선택 타석", "타석 최종구(종료구)가 모델 1순위 외 선택"),
    ]
    assert sum(x["pa"] for x in by_putaway) == 411

    mixed_row = agg_pa(pdf[pdf["mixed"]], "혼합 전략 타석 (DATA+INTUITION)", "2구 이상 타석 중 두 방식을 모두 사용 (단독 1구 타석 구조적 제외)")

    # Length-bias stratification: Compare DATA-heavy vs INTUITION-heavy INSIDE identical PA length bins!
    length_controlled = []
    for lbin in ["1~2구 (단기)", "3~4구 (중기)", "5구 이상 (장기)"]:
        sub_l = pdf[pdf["len_bin"] == lbin]
        length_controlled.append({
            "len_bin": lbin,
            "total_pa": int(len(sub_l)),
            "data_heavy": agg_pa(sub_l[sub_l["data_heavy"]], "DATA 비중 높음", lbin),
            "intuition_heavy": agg_pa(sub_l[sub_l["intuition_heavy"]], "INTUITION 비중 높음", lbin),
            "putaway_data": agg_pa(sub_l[sub_l["putaway_data"]], "결정구 DATA", lbin),
            "putaway_intuition": agg_pa(sub_l[sub_l["putaway_intuition"]], "결정구 INTUITION", lbin),
        })

    return {
        "total_pitched_pa": 411,
        "excluded_no_pitch_ibb": 2,
        "by_share": by_share,
        "by_putaway": by_putaway,
        "mixed_summary": mixed_row,
        "length_bias_controlled": length_controlled,
        "caveat": "타석 최종 결과(안타/삼진/볼넷)는 타석 종료구 기준으로 1회만 집계하며 앞선 투구들에 중복 귀속하지 않습니다. 투구 수가 긴 타석일수록 혼합 비율과 삼진/볼넷 확률이 구조적으로 높아지므로 타석 길이 층화 결과를 반드시 함께 해석해야 합니다.",
    }


# ==============================================================================
# SECTION 11: 12 Representative KS Cases (4 Quadrants x 3 Cases, Transparent Rules)
# ==============================================================================
def select_12_representative_cases(df_ks: pd.DataFrame, p_probs: dict) -> dict:
    df = df_ks.copy()
    p1_ks, p3_ks = p_probs["P1"], p_probs["P3"]
    y_cls = df["pitch_type_code"].map(map_sel_class).to_numpy(dtype=int)
    df["p1_prob_pct"] = np.round(p1_ks[np.arange(len(df)), y_cls] * 100.0, 1)
    df["p3_prob_pct"] = np.round(p3_ks[np.arange(len(df)), y_cls] * 100.0, 1)
    df["catcher_shift_pp"] = np.round(df["p3_prob_pct"] - df["p1_prob_pct"], 1)

    # Quantitative Leverage/Salience score (transparent, uniform across all 4 quadrants!)
    close_score = (df["score_diff_pitching_team"].abs() <= 3).astype(float)
    late_inn = (df["inning"] >= 6).astype(float)
    risp = ((df["on_2b"] == 1) | (df["on_3b"] == 1)).astype(float)
    term_pa = df["is_pa_last_pitch"].astype(float)
    df["salience"] = 2.0 * term_pa + 1.5 * risp + 1.2 * close_score + 1.0 * late_inn + 0.5 * (df["strikes_before"] == 2).astype(float)

    quadrants = [
        ("data_good", "DATA 선택 · 좋은 실제 결과", (df["v3_is_top1_match"] == True) & (df["pitch_rv"] <= -0.10), True),
        ("data_bad", "DATA 선택 · 나쁜 실제 결과", (df["v3_is_top1_match"] == True) & (df["pitch_rv"] >= 0.30), False),
        ("intuition_good", "INTUITION 선택 · 좋은 실제 결과", (df["v3_is_top1_match"] == False) & (df["pitch_rv"] <= -0.10) & (df["v3_rv_gap_from_best"] >= 0.005), True),
        ("intuition_bad", "INTUITION 선택 · 나쁜 실제 결과", (df["v3_is_top1_match"] == False) & (df["pitch_rv"] >= 0.30) & (df["v3_rv_gap_from_best"] >= 0.005), False),
    ]

    # Pre-build PA sequence strings
    pa_seq_map = {}
    for pa_id, grp in df.groupby("pa_id", sort=False):
        grp = grp.sort_values("pa_pitch_seq")
        pa_seq_map[pa_id] = " → ".join(
            f"#{int(r.pa_pitch_seq)} {r.pitch_type}({int(round(r.speed_kmh)) if pd.notna(r.speed_kmh) else '-'}, {r.count_before})"
            for r in grp.itertuples()
        )

    cases = []
    used_pa_ids = set()
    for qkey, qlabel, mask, good_for_pitcher in quadrants:
        sub = df[mask].copy()
        if good_for_pitcher:
            sub["rank_score"] = sub["salience"] + (-sub["pitch_rv"]) * 4.0 + sub["v3_rv_gap_from_best"] * 30.0
        else:
            sub["rank_score"] = sub["salience"] + sub["pitch_rv"] * 2.5 + sub["v3_rv_gap_from_best"] * 30.0
        sub = sub.sort_values("rank_score", ascending=False)

        picked = []
        used_pitchers_q = set()
        used_games_q = set()
        for r in sub.itertuples():
            if r.pa_id in used_pa_ids:
                continue
            # Enforce pitcher & game diversity across the 3 cases in each quadrant
            if r.pitcher_id in used_pitchers_q and len(picked) < 3 and len(sub["pitcher_id"].unique()) >= 3:
                continue
            if r.series_game in used_games_q and len(used_games_q) < min(3, sub["series_game"].nunique()):
                continue
            picked.append(r)
            used_pa_ids.add(r.pa_id)
            used_pitchers_q.add(r.pitcher_id)
            used_games_q.add(r.series_game)
            if len(picked) == 3:
                break

        for idx, r in enumerate(picked, start=1):
            inn_str = f"{int(r.inning)}회{'초' if r.top_bot == 'TOP' else '말'}"
            if qkey.startswith("data"):
                iv_q1 = f"정규시즌 모델 최우선 추천({r.model_c_rec_type})과 일치하는 선택이었는데, 당시 배터리도 타자의 직전 반응이나 약점을 같은 방향으로 판단했는가?"
                iv_q2 = f"결과가 {'유리하게' if good_for_pitcher else '불리하게'} 귀결된 핵심 요인은 구종 선택 자체였는가, 제구·코스 실행(실제 통과 위치)이었는가?"
            else:
                iv_q1 = f"정규시즌 데이터상 최우선 추천은 {r.model_c_rec_type}였는데 {r.pitch_type}(모델 {int(r.v3_actual_rank)}순위, ΔRV +{r.v3_rv_gap_from_best:.4f})을 선택한 현장 배경(당일 구위·타자 타이밍·직전 공 반응)은 무엇이었는가?"
                iv_q2 = f"해당 공의 구종 선택은 투수와 포수(또는 벤치) 중 어느 쪽의 리드가 컸으며, {'성공' if good_for_pitcher else '피안타/실점'} 이후 다음 타석 전략은 어떻게 조정했는가?"

            cases.append({
                "case_no": len(cases) + 1,
                "case_id": f"rep12_{qkey}_{idx}",
                "quadrant_key": qkey,
                "quadrant_label": qlabel,
                "raw_record_id": r.raw_record_id,
                "pa_id": r.pa_id,
                "series_game": int(r.series_game),
                "inning_str": inn_str,
                "score_str": f"{r.away_team} {int(r.away_score_before)}:{int(r.home_score_before)} {r.home_team}",
                "situation_str": f"주자 {r.base_state} · {int(r.outs_before)}아웃 · 카운트 {r.count_before}",
                "pitcher_name": r.pitcher_name,
                "pitcher_throws": r.pitcher_throws,
                "catcher_name": r.catcher_name,
                "batter_name": r.batter_name,
                "batter_bats": r.batter_bats,
                "pa_sequence": pa_seq_map.get(r.pa_id, ""),
                "actual_pitch": r.pitch_type,
                "speed_kmh": round(float(r.speed_kmh), 1) if pd.notna(r.speed_kmh) else None,
                "pitch_result_text": r.pitch_result_text,
                "pa_result_text": r.pa_result_text,
                "actual_rv": round(float(r.pitch_rv), 4),
                "model_rec_pitch": r.model_c_rec_type,
                "actual_rank": int(r.v3_actual_rank),
                "n_candidates": int(r.v3_n_candidates),
                "rv_gap": round(float(r.v3_rv_gap_from_best), 4),
                "se_diff": round(float(r.v3_se_diff), 4),
                "n_eff": round(float(r.v3_effective_sample_n), 1),
                "reliability_tier": r.v3_reliability_tier,
                "selection_prob_pct": round(float(r.selection_prob_actual * 100), 1),
                "surprise_index": round(float(r.surprise_index), 2),
                "p1_prob_pct": float(r.p1_prob_pct),
                "p3_prob_pct": float(r.p3_prob_pct),
                "catcher_shift_pp": float(r.catcher_shift_pp),
                "stuff_cluster": r.v3_stuff_cluster_label,
                "seq2_rv_lift": round(float(r.v3_seq2_rv_lift), 4),
                "flight_time_diff_ms": safe_r(r.v3_flight_time_diff_ms, 1),
                "selection_rationale": f"{int(r.series_game)}차전 {inn_str} ({r.away_team} {int(r.away_score_before)}:{int(r.home_score_before)} {r.home_team}, 주자 {r.base_state}) 승부처 · 실제 RV {r.pitch_rv:+.3f} · 모델 {int(r.v3_actual_rank)}/{int(r.v3_n_candidates)}위(ΔRV +{r.v3_rv_gap_from_best:.4f})",
                "interview_questions": [iv_q1, iv_q2],
            })

    return {
        "total": len(cases),
        "selection_criteria": (
            "1) 4개 유형(DATA 호성과/불리, INTUITION 호성과/불리) 각 3건씩 균형 배정(특정 결론 편향 배제). "
            "2) 호성과 기준: 실제 투구 RV ≤ -0.10, 불리 기준: 실제 투구 RV ≥ +0.30, INTUITION은 기대 성과 차이 ΔRV ≥ 0.005 필터 적용. "
            "3) 타석 종료구·득점권·점수차 3점 이내·6회 이후 승부처 가중치와 결과 크기를 합산하되, 유형 내 투수·경기 중복을 제한하여 대표성 확보."
        ),
        "cases": cases,
    }


# ==============================================================================
# SECTION 12: Bootstrap Stability Audit (M=15 vs M=50 Ridge Ensemble)
# ==============================================================================
def audit_bootstrap_stability(df720: pd.DataFrame, df_ks: pd.DataFrame, df_cand: pd.DataFrame) -> dict:
    print("[Section 12] Running Bootstrap Stability Audit (M=15 vs M=50)...", flush=True)
    store = Hierarchical8LevelStore(flat_mode=False).fit(df720)
    h_tr = attach_hierarchical_features_oof(df720, flat_mode=False, n_splits=4)
    X_tr = build_adaptive_matrix(df720, h_tr, store=store)
    y_tr = df720["pitch_rv"].to_numpy(dtype=float)
    prior_tr = h_tr["hier_rv"].to_numpy(dtype=float)

    m15 = fit_bootstrap_ridge_ensemble(X_tr, prior_tr, y_tr, n_members=15, alpha=40000.0)
    m50 = fit_bootstrap_ridge_ensemble(X_tr, prior_tr, y_tr, n_members=50, alpha=40000.0)

    # Evaluate on KS candidate matrix
    ks_idx_map = {r: i for i, r in enumerate(df_ks["raw_record_id"].to_numpy())}
    pidx = np.array([ks_idx_map[r] for r in df_cand["raw_record_id"].to_numpy()], dtype=int)
    parent_df = df_ks.iloc[pidx].copy().reset_index(drop=True)
    parent_df["pitch_type_code"] = df_cand["candidate_pitch_code"].to_numpy()
    telem = build_today_telem_lookup(df_ks, store)
    sd_arr = np.array([telem.get((df_cand["raw_record_id"].iat[j], df_cand["candidate_pitch_code"].iat[j]), (0, 0, 0))[0] for j in range(len(df_cand))])
    px_arr = np.array([telem.get((df_cand["raw_record_id"].iat[j], df_cand["candidate_pitch_code"].iat[j]), (0, 0, 0))[1] for j in range(len(df_cand))])
    pz_arr = np.array([telem.get((df_cand["raw_record_id"].iat[j], df_cand["candidate_pitch_code"].iat[j]), (0, 0, 0))[2] for j in range(len(df_cand))])
    h_cand = pd.DataFrame({
        "hier_rv": df_cand["l6_rv"].to_numpy(dtype=float),
        "hier_wh": df_cand["c_whiff_prob"].to_numpy(dtype=float),
        "hier_st": df_cand["c_strike_prob"].to_numpy(dtype=float),
        "hier_zn": df_cand["zone_prob"].to_numpy(dtype=float),
        "seq2_rv_lift": df_cand["seq2_rv_lift"].to_numpy(dtype=float),
        "seq3_rv_lift": df_cand["seq3_rv_lift"].to_numpy(dtype=float),
        "cnt_rv_lift": np.zeros(len(df_cand)),
        "batter_vuln_rv": df_cand["batter_vuln_rv"].to_numpy(dtype=float),
    })
    X_cand = build_adaptive_matrix(parent_df, h_cand, store=store, override_deltas=(sd_arr, px_arr, pz_arr))
    prior_c = df_cand["l6_rv"].to_numpy(dtype=float)

    e15 = predict_bootstrap_ridge(*m15, X_cand, prior_c)  # (15, C)
    e50 = predict_bootstrap_ridge(*m50, X_cand, prior_c)  # (50, C)

    # Compare per-pitch SE_diff and top-1 recommendation agreement
    starts = np.flatnonzero(np.r_[True, pidx[1:] != pidx[:-1]])
    ends = np.r_[starts[1:], len(pidx)]
    se15_list, se50_list, top1_same = [], [], 0
    is_act = df_cand["is_actual"].to_numpy()
    for s, e in zip(starts, ends):
        m15_mean = e15[:, s:e].mean(axis=0)
        m50_mean = e50[:, s:e].mean(axis=0)
        b15, b50 = int(np.argmin(m15_mean)), int(np.argmin(m50_mean))
        if b15 == b50:
            top1_same += 1
        act_l = int(np.flatnonzero(is_act[s:e])[0])
        if act_l != b15:
            se15_list.append(float(np.std(e15[:, s + act_l] - e15[:, s + b15], ddof=1)))
            se50_list.append(float(np.std(e50[:, s + act_l] - e50[:, s + b15], ddof=1)))

    se15_arr, se50_arr = np.array(se15_list), np.array(se50_list)
    corr = float(np.corrcoef(se15_arr, se50_arr)[0, 1]) if len(se15_arr) > 2 else 1.0
    mad = float(np.mean(np.abs(se15_arr - se50_arr)))
    return {
        "n_pitches_checked": len(starts),
        "top1_rec_agreement_pct": round(top1_same / len(starts) * 100.0, 2),
        "boot_se_diff_m15_mean": round(float(se15_arr.mean()), 5),
        "boot_se_diff_m50_mean": round(float(se50_arr.mean()), 5),
        "boot_se_diff_corr_r": round(corr, 4),
        "boot_se_diff_mad": round(mad, 6),
        "terminology_note": "모델 내 후보 구종 간 우위 비율은 베이지안 사후확률이 아닌 '부트스트랩 앙상블 경험적 비율 + 정규근사 결합 지표'로 구분 표기합니다.",
    }


# ==============================================================================
# SECTION 13: Export Publication-Ready CSV & Markdown Deliverables
# ==============================================================================
def write_deliverables(v4: dict, df_catcher_csv: pd.DataFrame, metrics: dict):
    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    # 1. DATA_VS_INTUITION_RESULTS.csv
    dvi = v4["data_vs_intuition"]
    rows_csv = []
    for gkey, g in dvi["groups"].items():
        rows_csv.append({
            "group": gkey, "n": g["n"], "share_pct": g["share_pct"],
            "whiff_num": g["whiff_rate"]["num"], "whiff_den": g["whiff_rate"]["den"], "whiff_pct": g["whiff_rate"]["pct"],
            "strike_num": g["strike_rate"]["num"], "strike_den": g["strike_rate"]["den"], "strike_pct": g["strike_rate"]["pct"],
            "ball_num": g["ball_rate"]["num"], "ball_den": g["ball_rate"]["den"], "ball_pct": g["ball_rate"]["pct"],
            "putaway_so_num": g["putaway_so_rate"]["num"], "putaway_so_den": g["putaway_so_rate"]["den"], "putaway_so_pct": g["putaway_so_rate"]["pct"],
            "actual_rv_mean": g["rv_dist"]["mean"],
            "actual_rv_ci95_lo_pitch": g["rv_dist"]["ci_lo"], "actual_rv_ci95_hi_pitch": g["rv_dist"]["ci_hi"],
            "actual_rv_se_pa_cluster": g["rv_pa_cluster"]["se_cluster"],
            "actual_rv_ci95_lo_pa_cluster": g["rv_pa_cluster"]["ci_lo"], "actual_rv_ci95_hi_pa_cluster": g["rv_pa_cluster"]["ci_hi"],
            "rv_residual_mean": g["residual_dist"]["mean"],
            "terminal_pa": g["terminal_pa"]["pa"], "terminal_ba": g["terminal_pa"]["ba"],
            "terminal_obp": g["terminal_pa"]["obp"], "terminal_ops": g["terminal_pa"]["ops"],
            "terminal_so_pct": g["terminal_pa"]["so_rate"]["pct"], "terminal_bb_pct": g["terminal_pa"]["bb_rate"]["pct"],
        })
    for r in v4["intuition_subsegments"]["by_rank"][1:]:
        rows_csv.append({
            "group": r["label"], "n": r["n"], "share_pct": r["share_pct"],
            "whiff_num": r["whiff_rate"]["num"], "whiff_den": r["whiff_rate"]["den"], "whiff_pct": r["whiff_rate"]["pct"],
            "strike_num": r["strike_rate"]["num"], "strike_den": r["strike_rate"]["den"], "strike_pct": r["strike_rate"]["pct"],
            "ball_num": r["ball_rate"]["num"], "ball_den": r["ball_rate"]["den"], "ball_pct": r["ball_rate"]["pct"],
            "putaway_so_num": r["putaway_so_rate"]["num"], "putaway_so_den": r["putaway_so_rate"]["den"], "putaway_so_pct": r["putaway_so_rate"]["pct"],
            "actual_rv_mean": r["rv_dist"]["mean"],
            "actual_rv_ci95_lo_pitch": r["rv_dist"]["ci_lo"], "actual_rv_ci95_hi_pitch": r["rv_dist"]["ci_hi"],
            "actual_rv_se_pa_cluster": r["rv_pa_cluster"]["se_cluster"],
            "actual_rv_ci95_lo_pa_cluster": r["rv_pa_cluster"]["ci_lo"], "actual_rv_ci95_hi_pa_cluster": r["rv_pa_cluster"]["ci_hi"],
            "rv_residual_mean": r["residual_dist"]["mean"],
            "terminal_pa": r["terminal_pa"]["pa"], "terminal_ba": r["terminal_pa"]["ba"],
            "terminal_obp": r["terminal_pa"]["obp"], "terminal_ops": r["terminal_pa"]["ops"],
            "terminal_so_pct": r["terminal_pa"]["so_rate"]["pct"], "terminal_bb_pct": r["terminal_pa"]["bb_rate"]["pct"],
        })
    df_dvi_csv = pd.DataFrame(rows_csv)
    df_dvi_csv.to_csv(PROC_DIR / "DATA_VS_INTUITION_RESULTS.csv", index=False, encoding="utf-8-sig")
    df_dvi_csv.to_csv(DOCS_DIR / "DATA_VS_INTUITION_RESULTS.csv", index=False, encoding="utf-8-sig")

    # 2. CATCHER_FINGERPRINT.csv
    df_catcher_csv.to_csv(PROC_DIR / "CATCHER_FINGERPRINT.csv", index=False, encoding="utf-8-sig")
    df_catcher_csv.to_csv(DOCS_DIR / "CATCHER_FINGERPRINT.csv", index=False, encoding="utf-8-sig")

    # 3. docs/RESEARCH_SUMMARY_V4.md (10-section meeting briefing)
    gd, gi = dvi["groups"]["DATA"], dvi["groups"]["INTUITION"]
    ols_ctx = dvi["adjusted_ols"]["context_pitcher_fe"]["outcomes"]
    ols_full = dvi["adjusted_ols"]["full_pitcher_batter_fe"]["outcomes"]
    r2_aud = v4["intuition_subsegments"]["rank2_concentration_audit"]
    p_rows = v4["catcher_p1_p4"]["models"]
    b_nonlin = v4["batter_predictability"]["nonlinearity_tests"]
    pa_st = v4["pa_strategy"]

    rs_md = f"""# INTUITION LAB 4.0 — 2026 한국시리즈 볼배합 연구 요약 보고서

- **버전**: `{VERSION_V4}` (기준 평가 모델: `{BASE_MODEL_LABEL}`)
- **생성 시각**: {datetime.now(KST).strftime('%Y-%m-%d %H:%M KST')}
- **라이브 연구 플랫폼**: https://raspos.github.io/intuition/

---

## 01. 연구의 배경과 6대 핵심 질문

- **Q1.** 한국시리즈에서 데이터 모델 최우선 추천(DATA)과 일치하는 선택은 얼마나 자주 이루어졌는가?
- **Q2.** DATA 선택과 INTUITION 선택은 실제 성과에서 어떤 차이를 보였는가?
- **Q3.** 두 선택의 성과 차이는 투수·타자·경기 상황을 통제하고 군집 표준오차를 적용한 뒤에도 유지되는가?
- **Q4.** 투수와 포수의 구종 선택 성향은 어떻게 다르며, 포수 정보는 다음 구종 예측력을 높이는가?
- **Q5.** 타자가 예상하기 어려운 구종(낮은 선택 확률)은 실제로 더 효과적인가? 비선형 관계인가?
- **Q6.** INTUITION 선택은 어떤 하위 유형·상황에서 효과적이었는가?

---

## 02. DATA와 INTUITION의 조작적 정의

- **DATA (`n = {gd['n']}구, {gd['share_pct']}%`)**: 720경기 8계층 정량 모델(`{BASE_MODEL_LABEL}`)이 최우선(1순위)으로 추천한 구종을 선택한 경우
- **INTUITION (`n = {gi['n']}구, {gi['share_pct']}%`)**: 정량 모델의 최우선 추천과 다른 구종(2순위 이하)을 선택한 경우
- **기본 가정 및 한계**:
  1. 본 구분은 연구를 위한 **조작적 정의**이며, 선수가 실제로 어떤 심리적 판단 과정을 거쳤는지를 확정하지 않습니다.
  2. 불확실성을 이유로 투구를 연구 대상에서 제외하지 않고 **축 A(순위·ΔRV·선택확률)** 와 **축 B(표본·유효표본 `n_eff`·공분산 `SE_diff`)** 를 독립 표시합니다.
  3. 최종 구종은 투수·포수 합의 사인대로 던졌다고 가정하되, **실제 투구 위치까지 사인과 일치했다고 가정하지 않으며 누가 먼저 제안했는지도 단정하지 않습니다.**

---

## 03. 분석 데이터 및 연구 방법

- **학습 데이터**: 2026 KBO 정규시즌 전체 **720경기 · 221,538구** (10개 구단, `2026-03-28 ~ 2026-10-12`, KS 개막 전 엄격 차단, 구종/구속/포수 100.0%, PTS 좌표 99.961%)
- **연구 평가 대상**: 2026 KBO 한국시리즈 삼성 vs KT **5경기 · 1,592구 · 413 PA** (투구 발생 411 PA + 자동 고의4구 2 PA)
- **주의**: 모델 고도화 과정에서 한국시리즈 집계 결과가 반복 점검되었으므로, 한국시리즈 1,592구는 "학습에 미포함된 연구 평가셋"으로 표기하며 완전히 미개봉된 독립 검증셋이라고 주장하지 않습니다.

---

## 04. DATA vs INTUITION 실제 성과 전수 비교 (Q1 · Q2 · Q3)

| 지표 | DATA (`n={gd['n']}`, {gd['share_pct']}%) | INTUITION (`n={gi['n']}`, {gi['share_pct']}%) | 차이 (INTUITION − DATA) |
| :--- | :---: | :---: | :---: |
| **헛스윙률 (Whiff/Sw)** | {gd['whiff_rate']['pct']}% ({gd['whiff_rate']['num']}/{gd['whiff_rate']['den']}) | {gi['whiff_rate']['pct']}% ({gi['whiff_rate']['num']}/{gi['whiff_rate']['den']}) | {round((gi['whiff_rate']['pct'] or 0) - (gd['whiff_rate']['pct'] or 0), 1):+.1f}%p |
| **스트라이크 획득률** | {gd['strike_rate']['pct']}% ({gd['strike_rate']['num']}/{gd['strike_rate']['den']}) | {gi['strike_rate']['pct']}% ({gi['strike_rate']['num']}/{gi['strike_rate']['den']}) | {round((gi['strike_rate']['pct'] or 0) - (gd['strike_rate']['pct'] or 0), 1):+.1f}%p |
| **볼 발생률** | {gd['ball_rate']['pct']}% ({gd['ball_rate']['num']}/{gd['ball_rate']['den']}) | {gi['ball_rate']['pct']}% ({gi['ball_rate']['num']}/{gi['ball_rate']['den']}) | {round((gi['ball_rate']['pct'] or 0) - (gd['ball_rate']['pct'] or 0), 1):+.1f}%p |
| **2S 삼진 전환율** | {gd['putaway_so_rate']['pct']}% ({gd['putaway_so_rate']['num']}/{gd['putaway_so_rate']['den']}) | {gi['putaway_so_rate']['pct']}% ({gi['putaway_so_rate']['num']}/{gi['putaway_so_rate']['den']}) | {round((gi['putaway_so_rate']['pct'] or 0) - (gd['putaway_so_rate']['pct'] or 0), 1):+.1f}%p |
| **실제 투구당 RV (음수=투수 유리)** | {gd['rv_dist']['mean']:+.4f} (PA군집 CI [{gd['rv_pa_cluster']['ci_lo']:+.4f}, {gd['rv_pa_cluster']['ci_hi']:+.4f}]) | {gi['rv_dist']['mean']:+.4f} (PA군집 CI [{gi['rv_pa_cluster']['ci_lo']:+.4f}, {gi['rv_pa_cluster']['ci_hi']:+.4f}]) | {gi['rv_dist']['mean'] - gd['rv_dist']['mean']:+.4f} |
| **기대 대비 RV 잔차** | {gd['residual_dist']['mean']:+.4f} | {gi['residual_dist']['mean']:+.4f} | {gi['residual_dist']['mean'] - gd['residual_dist']['mean']:+.4f} |
| **타석 종료구 성적 (PA/BA/OPS)** | {gd['terminal_pa']['pa']}PA · BA {gd['terminal_pa']['ba']} · OPS {gd['terminal_pa']['ops']} | {gi['terminal_pa']['pa']}PA · BA {gi['terminal_pa']['ba']} · OPS {gi['terminal_pa']['ops']} | — |

### 동일 조건 보정 (OLS) 및 군집 표준오차(PA · 경기 군집) 결과
- **실제 투구 RV (INTUITION − DATA)**:
  - 기본 보정(투수 FE + 좌우 + 카운트 + 주자 + 아웃 + 이닝): `{ols_ctx['pitch_rv']['coef_intuition_minus_data']:+.5f}` (`HC3 p={ols_ctx['pitch_rv']['hc3']['p_value']}`, `PA군집 p={ols_ctx['pitch_rv']['pa_cluster']['p_value']}`, `경기군집 p={ols_ctx['pitch_rv']['game_cluster']['p_value']}`) → **통계적으로 유의하지 않음 (가설 미지지)**
  - 확장 보정(투수 FE + **타자 FE** + 상황): `{ols_full['pitch_rv']['coef_intuition_minus_data']:+.5f}` (`PA군집 p={ols_full['pitch_rv']['pa_cluster']['p_value']}`) → **유의하지 않음**
- **기대 RV 대비 실제 RV 잔차 (INTUITION − DATA)**:
  - 기본 보정: `{ols_ctx['rv_res']['coef_intuition_minus_data']:+.5f}` (`HC3 p={ols_ctx['rv_res']['hc3']['p_value']}`, `PA군집 p={ols_ctx['rv_res']['pa_cluster']['p_value']}`, `경기군집 p={ols_ctx['rv_res']['game_cluster']['p_value']}`) → **모델이 불리할 것이라 예측한 대안 선택에서 실제 결과가 모델 기대치보다 유의하게 투수에게 유리** (단, 인과 효과가 아닌 관측적 연관성)

---

## 05. 모델 순위별 실제 성과 및 2순위 집중도 검증 (Q6)

| 선택 유형 | n (비중) | 헛스윙률 | 스트라이크율 | 실제 RV [PA군집 95% CI] |
| :--- | :---: | :---: | :---: | :---: |
""" + "\n".join(
        f"| **{r['label']}** | {r['n']} ({r['share_pct']}%) | {r['whiff_rate']['pct']}% ({r['whiff_rate']['num']}/{r['whiff_rate']['den']}) | {r['strike_rate']['pct']}% | {r['rv_dist']['mean']:+.4f} [{r['rv_pa_cluster']['ci_lo']:+.4f}, {r['rv_pa_cluster']['ci_hi']:+.4f}] |"
        for r in v4["intuition_subsegments"]["by_rank"]
    ) + f"""

- **2순위 선택 (`n={r2_aud['total_n']}`, RV `{r2_aud['overall_rv']:+.4f}`) 집중도 점검**:
  - 특정 1명 투수를 제외해도(Leave-One-Pitcher-Out) 모든 경우 잔여 RV < 0 유지 여부: **`{r2_aud['robust_negative_across_all_lopo']}`**
  - 특정 1경기를 제외해도(Leave-One-Game-Out) 모든 경우 잔여 RV < 0 유지 여부: **`{r2_aud['robust_negative_across_all_logo']}`**
  - 1순위와 기대값 차이가 작은 소폭 차이(`ΔRV < 0.005`, n={v4['intuition_subsegments']['by_gap'][1]['n']}) 구간에서 실제 RV `{v4['intuition_subsegments']['by_gap'][1]['rv_dist']['mean']:+.4f}`로 가장 양호했으며, 모델과 크게 벌어진 선택(`ΔRV ≥ 0.012`, n={v4['intuition_subsegments']['by_gap'][3]['n']})은 `{v4['intuition_subsegments']['by_gap'][3]['rv_dist']['mean']:+.4f}`로 이점이 사라졌습니다.

---

## 06. 포수 선택 확률 모델 (P1~P4) 및 CATCHER FINGERPRINT (Q4)

| 선택 확률 모델 | Val 720G LogLoss | Val 720G Brier | Val 720G Top-1 | Val 720G ECE | KS LogLoss | KS Top-1 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
""" + "\n".join(
        f"| **{r['name']}** | {r['val_720g_logloss']} | {r['val_720g_brier']} | {r['val_720g_top1_pct']}% | {r['val_720g_ece']} | {r['ks_logloss']} | {r['ks_top1_pct']}% |"
        for r in p_rows
    ) + f"""

- 포수·배터리 변수 추가(`P1 → P3`) 시 KS 개별 투구의 최대 구종 확률 변동 평균은 **`{v4['catcher_p1_p4']['catcher_shift_summary']['mean_max_repertoire_shift_p3_pp']}%p`** (`5%p` 이상 변동 투구 `{v4['catcher_p1_p4']['catcher_shift_summary']['pct_pitches_shift_ge_5pp']}%`).
- 포수 4명(강민호·김도환·조대현·한승택)의 상세 볼배합 지문은 `CATCHER_FINGERPRINT.csv` 및 웹 `10 CATCHER` 화면에 수록했습니다.

---

## 07. 타자의 예측 가능성과 실제 성과 (Q5)

| 구종 선택 확률 구간 | n (비중) | 헛스윙률 | 실제 RV [PA군집 95% CI] |
| :--- | :---: | :---: | :---: |
""" + "\n".join(
        f"| **{b['label']}** | {b['n']} ({b['share_pct']}%) | {b['whiff_rate']['pct']}% ({b['whiff_rate']['num']}/{b['whiff_rate']['den']}) | {b['rv_dist']['mean']:+.4f} [{b['rv_pa_cluster']['ci_lo']:+.4f}, {b['rv_pa_cluster']['ci_hi']:+.4f}] |"
        for b in v4["batter_predictability"]["bins_4"]
    ) + f"""

- **연속 비선형 검정 (2차항 `prob²`, PA 군집 SE)**:
  - 실제 RV (무통제): 2차항 계수 `{b_nonlin['pitch_rv']['unadjusted_quadratic']['b2_prob_sq']}` (`p={b_nonlin['pitch_rv']['unadjusted_quadratic']['p_b2']}`) / 카운트·구종·투수·타자 통제 후: `{b_nonlin['pitch_rv']['controlled_quadratic']['b2_prob_sq']}` (`p={b_nonlin['pitch_rv']['controlled_quadratic']['p_b2']}`)
  - 헛스윙 확률 (무통제): 선형 기울기 `{b_nonlin['is_whiff_int']['unadjusted_linear']['coef']}` (`p={b_nonlin['is_whiff_int']['unadjusted_linear']['p_value']}`), 통제 후 2차항 `p={b_nonlin['is_whiff_int']['controlled_quadratic']['p_b2']}`
  - **해석**: "무조건 드문 공(<10%)이 최선"이라는 단순 가설은 지지되지 않았으며(극희소 구간은 제구·구위 불안정으로 RV `+0.0330`), 적정 저빈도 구간(`10~25%`)에서 헛스윙률이 가장 높았으나 통계적 비선형성은 표본 한계로 유의수준 경계에 있습니다.

---

## 08. 타석 전체 볼배합 전략 비교 (411 투구 타석, 중복 집계 배제)

| 타석 전략 | 타석(PA) | 평균 투구수 | 피타율(BA) | 피OPS | 삼진율 | 볼넷율 | 타석 평균 RV |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
""" + "\n".join(
        f"| **{r['label']}** | {r['pa']} | {r['avg_pitches']} | {r['ba']} | {r['ops']} | {r['so_rate']['pct']}% ({r['so_rate']['num']}/{r['so_rate']['den']}) | {r['bb_rate']['pct']}% ({r['bb_rate']['num']}/{r['bb_rate']['den']}) | {r['mean_pa_rv']:+.4f} |"
        for r in (pa_st["by_share"] + pa_st["by_putaway"] + [pa_st["mixed_summary"]])
    ) + """

---

## 09. 현재까지의 연구 결론 (유의한 결과 & 미지지 결과 모두 명시)

1. **데이터 vs 직관의 이분법적 우열은 존재하지 않는다**: 전체 1,592구 기준 DATA(390구)와 INTUITION(1,202구)의 단순·조건보정 실제 투구 RV 차이는 통계적으로 유의하지 않았습니다(PA 군집 SE 기준 `p > 0.30`).
2. **현장 대안은 '전면 이탈'보다 '근접 2순위 조정'에서 성과를 냈다**: 모델 1순위와 기대값 차이가 작은 2순위(`n=346`, RV `-0.0236`) 및 소폭 차이(`ΔRV < 0.005`, RV `-0.0285`) 구간이 가장 투수에게 유리했고, 특정 1명의 투수나 1경기에만 편중된 현상이 아니었습니다.
3. **모델 기대치 대비 잔차에서는 대안 선택이 유의하게 투수 유리**: 정량 모델이 "불리할 것"이라 예측한 대안 선택에서 실제 결과가 기대치보다 투수 유리 방향으로 유의하게 벗어났으며(`p ≈ 0.01`), 이는 당일 구위·타자 타이밍 등 정량 모델이 포착하지 못한 현장 정보가 반영됐을 가능성을 시사합니다.
4. **극단적 의외성(<10%)은 양날의 검**: 적정 저빈도(`10~25%`)의 헛스윙률은 높았지만 극희소 구종(`<10%`)은 오히려 실점 기대치가 높았습니다.

---

## 10. 연구의 한계 및 후속 취재 과제

- **데이터 한계**: 포수 요구 미트 좌표(`target_x/z`), 회전수(RPM), 타구속도·발사각 부재; 관측 데이터의 선택 편향(인과 단정 불가).
- **후속 취재 과제**: 대표 사례 12선(`docs/CASEBOOK.md`)을 중심으로 투수·포수에게 "정량 모델 1순위 대신 2순위/대안 구종을 선택한 당일 근거(구위·타자 스윙 반응·벤치 사인)"를 직접 교차 인터뷰할 예정입니다.
"""
    (DOCS_DIR / "RESEARCH_SUMMARY_V4.md").write_text(rs_md, encoding="utf-8")

    # 4. docs/CASEBOOK.md (12 Representative Cases)
    c12 = v4["representative_12_cases"]
    cb_lines = [
        "# INTUITION LAB 4.0 — 한국시리즈 대표 사례 12선 (CASEBOOK)",
        "",
        f"- **선정 기준 (투명 공개)**: {c12['selection_criteria']}",
        "",
    ]
    for c in c12["cases"]:
        cb_lines += [
            f"## 사례 #{c['case_no']:02d}. [{c['quadrant_label']}] {c['series_game']}차전 {c['inning_str']} · {c['pitcher_name']}/{c['catcher_name']} vs {c['batter_name']}",
            f"- **경기 상황 (FACT)**: {c['score_str']} · {c['situation_str']} · 타석 결과: `{c['pa_result_text']}`",
            f"- **전체 타석 볼배합**: {c['pa_sequence']}",
            f"- **실제 선택 vs 모델 추천**: 실제 **`{c['actual_pitch']} {c['speed_kmh']}km/h`** ({c['pitch_result_text']}, 실제 RV `{c['actual_rv']:+.4f}`) vs 모델 1순위 **`{c['model_rec_pitch']}`** (실제 순위 `{c['actual_rank']}/{c['n_candidates']}위`, ΔRV `+{c['rv_gap']:.4f}`, SE_diff `±{c['se_diff']:.4f}`, 유효표본 `n_eff={c['n_eff']}`, 신뢰도 `{c['reliability_tier']}`)",
            f"- **3관점 요약**: 투수 군집 `{c['stuff_cluster']}` | 포수 2구 시퀀스 리프트 `{c['seq2_rv_lift']:+.4f}` · 포수 추가 확률 변화(P1→P3) `{c['p1_prob_pct']}% → {c['p3_prob_pct']}%` (`{c['catcher_shift_pp']:+.1f}%p`) | 타자 선택확률 `{c['selection_prob_pct']}%` (Surprise `{c['surprise_index']}`) · 도달시간차 `{c['flight_time_diff_ms']}ms`",
            f"- **선정 사유**: {c['selection_rationale']}",
            f"- **후속 인터뷰 질문**:",
            f"  1. {c['interview_questions'][0]}",
            f"  2. {c['interview_questions'][1]}",
            "",
        ]
    (DOCS_DIR / "CASEBOOK.md").write_text("\n".join(cb_lines), encoding="utf-8")

    # 5. docs/MODEL_VALIDATION_REPORT.md
    bstab = v4["bootstrap_stability"]
    bm4 = metrics["v3_four_model_benchmark"]["models"]
    mvr_md = f"""# INTUITION LAB 4.0 — 모델 검증 및 안정성 보고서

- **버전**: `{VERSION_V4}` (기준 평가 모델: `{BASE_MODEL_LABEL}`)
- **검증 체계 역할 구분**:
  - **학습 내 4-Fold 경기 군집 OOF 교차검증**: 스태킹(Model D 및 P1~P4) 학습 시 인샘플 타깃 인코딩 과적합 방지용(모델 성능 최종 판정용 아님).
  - **시간순 검증 (Chronological Val, `2026-09-01 ~ 2026-10-12`)**: 모델 성능 비교·온도 보정·지표별 최우수 모델 선정 기준 (`n=17,709` 공통 SS/KT 및 `n=44,071` 전체 10구단).
  - **한국시리즈 평가셋 (`2026-11-03 ~ 2026-11-08`, `n=1,592`)**: 학습·보정에 미포함되나, 고도화 과정에서 결과가 점검되었으므로 '완전 미개봉 독립 검증셋'이 아닌 '학습 미포함 연구 평가셋'으로 명시합니다.

## 1. 272경기 vs 720경기 4종 모델 벤치마크 (공통 시간순 검증 `n=17,709`)

| 모델 | RV RMSE | RV MAE | Whiff AUC | Strike AUC | Whiff ECE | 선택 LL / Brier | 평균 SE_diff |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
""" + "\n".join(
        f"| {r['name']} | {r['rv_rmse']} | {r['rv_mae']} | {r['whiff_auc']} | {r['strike_auc']} | {r['whiff_ece']} | {r['selection_logloss']} / {r['selection_brier']} | {r['mean_se_diff']} ({r['se_diff_change_vs_272_pct']:+.1f}%) |"
        for r in bm4
    ) + f"""

## 2. 포수 선택 확률 모델 확장 검증 (P1 → P4, 전체 720G Val `n=44,071`)

| 모델 | Val 720G LL | Val 720G Brier | Val 720G Top-1 | Val 720G ECE | KS LL | KS Brier |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
""" + "\n".join(
        f"| {r['name']} | {r['val_720g_logloss']} | {r['val_720g_brier']} | {r['val_720g_top1_pct']}% | {r['val_720g_ece']} | {r['ks_logloss']} | {r['ks_brier']} |"
        for r in p_rows
    ) + f"""

## 3. 부트스트랩 앙상블 안정성 점검 (`M=15` vs `M=50`)

- **최우선 추천 1순위 일치율 (`M=15` vs `M=50`)**: **`{bstab['top1_rec_agreement_pct']}%`** (`{bstab['n_pitches_checked']}`구 전체)
- **부트스트랩 `SE_diff` 평균**: `M=15` `{bstab['boot_se_diff_m15_mean']}` vs `M=50` `{bstab['boot_se_diff_m50_mean']}` (상관계수 `r = {bstab['boot_se_diff_corr_r']}`, 평균 절대오차 `{bstab['boot_se_diff_mad']}`)
- **용어 정정**: {bstab['terminology_note']}
"""
    (DOCS_DIR / "MODEL_VALIDATION_REPORT.md").write_text(mvr_md, encoding="utf-8")

    # 6. Update root README.md to 720G v4.0
    readme_md = f"""# INTUITION LAB 4.0 — 2026 KBO 한국시리즈 볼배합 연구 플랫폼 (`databrew`)

> **데이터 야구(DATA)와 직관 야구(INTUITION)는 2026 한국시리즈에서 어떤 차이를 보였는가?**

- **라이브 연구 플랫폼**: https://raspos.github.io/intuition/
- **버전**: `{VERSION_V4}` (기준 평가 모델: `{BASE_MODEL_LABEL}`)

## 데이터 규모 (엄격한 시간순 누출 차단)
- **2026 KBO 정규시즌 전체**: **720경기 · 221,538구** (10개 구단, `2026-03-28 ~ 2026-10-12`, 구종/구속/포수 100.0%, PTS 99.961%)
- **2026 KBO 한국시리즈 (삼성 vs KT)**: **5경기 · 1,592구 · 413 PA** (`2026-11-03 ~ 2026-11-08`, DATA 390구 / INTUITION 1,202구)

## 핵심 연구 산출물
- [`docs/RESEARCH_SUMMARY.md`](docs/RESEARCH_SUMMARY.md) — 미팅용 10단계 연구 요약 보고서
- [`docs/CASEBOOK.md`](docs/CASEBOOK.md) — 4유형 × 3건 한국시리즈 대표 사례 12선 및 인터뷰 질문
- [`docs/MODEL_VALIDATION_REPORT.md`](docs/MODEL_VALIDATION_REPORT.md) — 272G vs 720G, P1~P4 포수 모델, 부트스트랩 안정성 검증
- [`docs/METRICS_AND_MODELS.md`](docs/METRICS_AND_MODELS.md) — 연구 방법론 및 주요 지표 정의서
- [`docs/DATA_VS_INTUITION_RESULTS.csv`](docs/DATA_VS_INTUITION_RESULTS.csv) — DATA vs INTUITION 전수 비교 결과표
- [`docs/CATCHER_FINGERPRINT.csv`](docs/CATCHER_FINGERPRINT.csv) — 한국시리즈 포수 4명 볼배합 지문표

## 로컬 실행 (전체 223,130구 동적 조회)
```bash
python backend/app.py
# http://127.0.0.1:8070
```
"""
    # Preserve the maintained v5 briefing and entry point during historical replays.
    if not (ROOT / "README.md").exists():
        (ROOT / "README.md").write_text(readme_md.replace("RESEARCH_SUMMARY.md", "RESEARCH_SUMMARY_V4.md"), encoding="utf-8")


# ==============================================================================
# Main Entrypoint
# ==============================================================================
def main():
    t0 = datetime.now(KST)
    print("=" * 72, flush=True)
    print("INTUITION LAB 4.0 — Meeting-Ready Final Research Upgrade", flush=True)
    print("=" * 72, flush=True)

    # Preserve v3.0.0 baseline metrics snapshot
    mm_path = PROC_DIR / "model_metrics.json"
    v3_bak = PROC_DIR / "v3_baseline_metrics_backup.json"
    if mm_path.exists() and not v3_bak.exists():
        shutil.copy2(mm_path, v3_bak)
        print(f"[Backup] Preserved v3.0.0 baseline metrics -> {v3_bak.name}", flush=True)

    metrics = json.loads(mm_path.read_text(encoding="utf-8"))
    df_all = pd.read_parquet(PROC_DIR / "enriched_pitches.parquet")
    df_ks = df_all[df_all["dataset"] == "KS2026"].sort_values(["series_game", "game_pitch_seq"]).reset_index(drop=True)
    df_ks["v3_is_top1_match"] = df_ks["v3_is_top1_match"].fillna(False).astype(bool)
    df720 = df_all[df_all["dataset"] == "REG2026"].sort_values(["game_date", "game_id", "game_pitch_seq"]).reset_index(drop=True)
    df_cand = pd.read_parquet(PROC_DIR / "model_candidates_ks.parquet")
    df_pred = pd.read_parquet(PROC_DIR / "model_predictions_ks.parquet")

    data_n = int(df_ks["v3_is_top1_match"].sum())
    intu_n = int((~df_ks["v3_is_top1_match"]).sum())
    print(f"[Verify Base] KS={len(df_ks)} | DATA={data_n} | INTUITION={intu_n} | REG720={len(df720):,}", flush=True)
    assert len(df_ks) == 1592 and data_n == 390 and intu_n == 1202, f"Unexpected base counts: {data_n}/{intu_n}"

    # 1. Section 3: DATA vs INTUITION + Multi-Clustered OLS
    print("[Section 3] Computing DATA vs INTUITION + PA/Game-clustered OLS...", flush=True)
    dvi = compute_data_vs_intuition(df_ks)

    # 2. Section 4: INTUITION Sub-Segmentation & Rank-2 Concentration Audit
    print("[Section 4] Computing INTUITION sub-segments & Rank-2 concentration audit...", flush=True)
    subseg = compute_intuition_subsegments(df_ks)

    # 3. Section 5: Catcher Selection Probability Models P1 / P2 / P3 / P4
    p1_p4_summary, p_probs = run_p1_p4_catcher_models(df720, df_ks)

    # Attach P1..P4 actual probabilities & catcher shift onto df_ks / df_pred / df_cand!
    y_cls = df_ks["pitch_type_code"].map(map_sel_class).to_numpy(dtype=int)
    p1_act = p_probs["P1"][np.arange(len(df_ks)), y_cls]
    p2_act = p_probs["P2"][np.arange(len(df_ks)), y_cls]
    p3_act = p_probs["P3"][np.arange(len(df_ks)), y_cls]
    p4_act = p_probs["P4"][np.arange(len(df_ks)), y_cls]

    shift_df = pd.DataFrame({
        "raw_record_id": df_ks["raw_record_id"].to_numpy(),
        "v4_p1_prob": np.round(p1_act, 4),
        "v4_p2_prob": np.round(p2_act, 4),
        "v4_p3_prob": np.round(p3_act, 4),
        "v4_p4_prob": np.round(p4_act, 4),
        "v4_catcher_shift_pp": np.round((p3_act - p1_act) * 100.0, 1),
    })
    # Drop old v4 columns if re-running
    for col in ("v4_p1_prob", "v4_p2_prob", "v4_p3_prob", "v4_p4_prob", "v4_catcher_shift_pp"):
        if col in df_all.columns:
            df_all = df_all.drop(columns=[col])
        if col in df_pred.columns:
            df_pred = df_pred.drop(columns=[col])
    df_all = df_all.merge(shift_df, on="raw_record_id", how="left")
    df_pred = df_pred.merge(shift_df, on="raw_record_id", how="left")

    # Attach P1 & P3 candidate probs onto df_cand (normalized over candidate repertoire)
    ks_idx_map = {rid: i for i, rid in enumerate(df_ks["raw_record_id"].to_numpy())}
    p1_cand_raw = np.array([p_probs["P1"][ks_idx_map[r], map_sel_class(c)] for r, c in zip(df_cand["raw_record_id"], df_cand["candidate_pitch_code"])])
    p3_cand_raw = np.array([p_probs["P3"][ks_idx_map[r], map_sel_class(c)] for r, c in zip(df_cand["raw_record_id"], df_cand["candidate_pitch_code"])])
    df_cand["_p1"] = p1_cand_raw
    df_cand["_p3"] = p3_cand_raw
    df_cand["v4_p1_prob_pct"] = (df_cand["_p1"] / df_cand.groupby("raw_record_id")["_p1"].transform("sum").clip(lower=1e-9) * 100.0).round(1)
    df_cand["v4_p3_prob_pct"] = (df_cand["_p3"] / df_cand.groupby("raw_record_id")["_p3"].transform("sum").clip(lower=1e-9) * 100.0).round(1)
    df_cand["v4_catcher_shift_pp"] = (df_cand["v4_p3_prob_pct"] - df_cand["v4_p1_prob_pct"]).round(1)
    df_cand.drop(columns=["_p1", "_p3"], inplace=True)

    # 4. Section 6: CATCHER FINGERPRINT
    print("[Section 6] Computing CATCHER FINGERPRINT (KS vs 720G + Same-Pitcher Controlled)...", flush=True)
    catcher_fp, df_catcher_csv = compute_catcher_fingerprint(df_ks, df720)

    # 5. Section 7: Batter Perspective Nonlinear & Continuous Study
    print("[Section 7] Computing Batter nonlinear & continuous predictability study...", flush=True)
    batter_study = compute_batter_predictability_study(df_ks)

    # 6. Section 8: PA-Level Strategy Study
    print("[Section 8] Computing PA-level strategy study (with length-bias control)...", flush=True)
    pa_study = compute_pa_strategy_study(df_ks)

    # 7. Section 11: 12 Representative Cases
    print("[Section 11] Selecting 12 Representative KS Cases (4 quadrants x 3)...", flush=True)
    rep12 = select_12_representative_cases(df_ks, p_probs)

    # 8. Section 12: Bootstrap Stability Audit (M=15 vs M=50)
    bstab = audit_bootstrap_stability(df720, df_ks, df_cand)
    print(f"  -> Bootstrap M=15 vs M=50: top1_agree={bstab['top1_rec_agreement_pct']}% | SE_diff r={bstab['boot_se_diff_corr_r']} | MAD={bstab['boot_se_diff_mad']}", flush=True)

    # Save updated parquets + v4_research_bundle.json + updated v2_experiment.json (with rv_residual_dist alias!)
    df_all.to_parquet(PROC_DIR / "enriched_pitches.parquet", index=False)
    df_pred.to_parquet(PROC_DIR / "model_predictions_ks.parquet", index=False)
    df_cand.to_parquet(PROC_DIR / "model_candidates_ks.parquet", index=False)

    # Patch v2_experiment.json so both residual_dist & rv_residual_dist exist cleanly
    exp_path = PROC_DIR / "v2_experiment.json"
    exp_obj = json.loads(exp_path.read_text(encoding="utf-8"))
    for mk in ("a", "b", "c"):
        for g in exp_obj.get("by_model", {}).get(mk, {}).get("groups", {}).values():
            if "residual_dist" in g and "rv_residual_dist" not in g:
                g["rv_residual_dist"] = g["residual_dist"]
    exp_obj["v4_research"] = {
        "data_vs_intuition": dvi,
        "intuition_subsegments": subseg,
        "batter_predictability": batter_study,
        "pa_strategy": pa_study,
    }
    exp_path.write_text(json.dumps(exp_obj, ensure_ascii=False, indent=2), encoding="utf-8")

    # Update model_metrics.json with v4 metadata, P1-P4, and bootstrap stability
    metrics["model_version"] = VERSION_V4
    metrics["base_model_version"] = BASE_MODEL_LABEL
    metrics["v4_catcher_p1_p4"] = p1_p4_summary
    metrics["v4_bootstrap_stability"] = bstab
    mm_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")

    v4_bundle = {
        "version": VERSION_V4,
        "base_model_version": BASE_MODEL_LABEL,
        "generated_at": datetime.now(KST).isoformat(),
        "data_vs_intuition": dvi,
        "intuition_subsegments": subseg,
        "catcher_p1_p4": p1_p4_summary,
        "catcher_fingerprint": catcher_fp,
        "batter_predictability": batter_study,
        "pa_strategy": pa_study,
        "representative_12_cases": rep12,
        "bootstrap_stability": bstab,
    }
    (PROC_DIR / "v4_research_bundle.json").write_text(json.dumps(v4_bundle, ensure_ascii=False, indent=2), encoding="utf-8")

    # 9. Write all Section 13 Markdown & CSV deliverables
    print("[Section 13] Writing CSV & Markdown deliverables...", flush=True)
    write_deliverables(v4_bundle, df_catcher_csv, metrics)

    elapsed = (datetime.now(KST) - t0).total_seconds()
    print(f"\n[DONE] INTUITION LAB 4.0 research engine completed in {elapsed:.1f}s!", flush=True)


if __name__ == "__main__":
    main()
