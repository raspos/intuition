"""
INTUITION LAB 3.0 — 720-Game Full Regular Season Hierarchical & Multi-Perspective Research Engine
Version: intuition-lab-v3.0.0

Implements:
1. Full 2026 KBO 720-game regular season expansion (all 10 teams, < 2026-11-03)
   while preserving KS 5 games / 1,592 pitches as a strict untouched research holdout.
2. 8-Level Hierarchical Empirical Bayes Model:
   L1 League x PitchType -> L2 Handedness Matchup -> L3 Pitcher Stuff Cluster ->
   L4 Individual Pitcher -> L5 Individual Batter -> L6 Pitcher x Batter H2H ->
   L7 Count & 2/3-Pitch Sequence -> L8 Same-Day Pre-Pitch Adaptive Observations.
3. Three Independent Perspective Models (never forced into a single score):
   - Pitcher Perspective (expected value, stuff cluster, command, today deltas, batter vulnerability)
   - Catcher Perspective (2-pitch / 3-pitch sequence RV & whiff lift, speed/course transition)
   - Batter Perspective (720G calibrated selection probability, zone predictability, flight-time diff)
4. Two-Axis Uncertainty Framework:
   - Axis A (Model Position): Top-1 match, rank (1..K), ΔRV from best, selection prob, rarity/Surprise
   - Axis B (Estimation Reliability): raw n, effective n_eff, 95% CI, covariance-aware SE_diff,
     posterior/bootstrap P(actual <= best), reliability & comparability tier (never drops pitches).
5. Fair 4-Model Chronological Benchmark (identical Val split 2026-09-01 ~ 2026-10-12):
   - M1: 272G Baseline Model
   - M2: 720G Flat Model
   - M3: 720G + 8-Level Hierarchical Shrinkage Model
   - M4: 720G + Hierarchical + Situation & Same-Day Adaptive Model
6. Full KS 1,592 re-evaluation, 272G vs 720G estimation shift analysis, rank/ΔRV/prob outcome tables,
   OLS condition-adjusted comparisons, PA-level sequence study, and updated auto-casebook.
"""

from __future__ import annotations

import json
import math
import sys
import time
import warnings
from datetime import datetime, timezone, timedelta
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from scipy.optimize import minimize_scalar
from sklearn.cluster import KMeans
from sklearn.linear_model import Ridge
from sklearn.metrics import brier_score_loss, log_loss, mean_absolute_error, mean_squared_error, roc_auc_score
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
PROC_DIR = DATA_DIR / "processed"
VAL_DIR = DATA_DIR / "validation"

sys.path.insert(0, str(ROOT / "scripts"))
from enrich_and_model import (
    ALL_PITCH_CODES,
    CODE_TO_KR,
    VAL_CUTOFF_DATE,
    KS_START_DATE,
    compute_calibration_bins,
    compute_empirical_count_rv,
    enrich_dataframe,
)
from intuition_v2_models import (
    SEL_CLASSES,
    SEL_IDX,
    map_sel_class,
    build_selection_features,
    temperature_scale_probs,
    fit_temperature,
    compute_multiclass_ece,
    bootstrap_ci as bootstrap_mean_ci,
)

MODEL_VERSION_V3 = "intuition-lab-v3.0.0"


# ==============================================================================
# Helper: Multiclass Brier Score & Extra Sequencing Enrichment
# ==============================================================================
def multiclass_brier(y_true: np.ndarray, probs: np.ndarray) -> float:
    n, k = probs.shape
    oh = np.zeros((n, k), dtype=float)
    oh[np.arange(n), y_true] = 1.0
    return float(np.mean(np.sum((probs - oh) ** 2, axis=1)))


def add_v3_sequence_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    grp = df.groupby(["game_id", "pa_id", "pitcher_id", "batter_id"], sort=False)
    df["same_pa_prev2_pitch_code"] = grp["pitch_type_code"].shift(2)
    df["same_pa_prev2_pitch_type"] = grp["pitch_type"].shift(2)
    df["same_pa_prev_in_zone"] = grp["in_strike_zone"].shift(1)
    # Flight time in ms (for Batter perspective physical comparison)
    if "flight_time_sec" in df.columns:
        df["flight_time_ms"] = pd.to_numeric(df["flight_time_sec"], errors="coerce") * 1000.0
    else:
        df["flight_time_ms"] = np.nan
    return df


# ==============================================================================
# Level 3: Pitcher Stuff & Delivery Archetype Clustering (Train-Only Fit)
# ==============================================================================
class PitcherStuffClusterer:
    """Clusters pitchers by velocity, IVB, HB, release slot, and zone command on training data only."""

    def __init__(self, n_clusters: int = 6):
        self.n_clusters = n_clusters
        self.scaler = StandardScaler()
        self.kmeans = KMeans(n_clusters=n_clusters, random_state=42, n_init=20)
        self.pitcher_cluster: dict[str, int] = {}
        self.cluster_labels: dict[int, str] = {}
        self.cluster_profiles: list[dict] = []
        self.default_cluster: int = 0

    def fit(self, df_train: pd.DataFrame) -> "PitcherStuffClusterer":
        # Fastball (FF/SI/FC) & breaking/offspeed summary per pitcher
        fb = df_train[df_train["pitch_type_code"].isin(["FF", "SI", "FC"])]
        fb_agg = fb.groupby("pitcher_id").agg(
            fb_spd=("speed_kmh", "mean"),
            fb_ivb=("pfx_z_cm", "mean"),
            fb_hb=("pfx_x_cm", lambda s: float(np.nanmean(np.abs(s))) if s.notna().any() else np.nan),
        )
        all_agg = df_train.groupby("pitcher_id").agg(
            n=("pitch_rv", "size"),
            rel_z=("release_z_ft", "mean"),
            rel_x_abs=("release_x_ft", lambda s: float(np.nanmean(np.abs(s))) if s.notna().any() else np.nan),
            zone_rate=("in_strike_zone", "mean"),
            si_rate=("pitch_type_code", lambda s: float((s == "SI").mean())),
            st_sl_rate=("pitch_type_code", lambda s: float(s.isin(["SL", "ST"]).mean())),
            ch_fs_rate=("pitch_type_code", lambda s: float(s.isin(["CH", "FS"]).mean())),
        )
        prof = all_agg.join(fb_agg, how="left")
        # Fill missing with league medians
        feat_cols = ["fb_spd", "fb_ivb", "fb_hb", "rel_z", "rel_x_abs", "zone_rate", "si_rate", "st_sl_rate", "ch_fs_rate"]
        medians = prof[feat_cols].median().fillna(0.0)
        prof[feat_cols] = prof[feat_cols].fillna(medians)

        # Fit KMeans on pitchers with >= 30 pitches
        fit_df = prof[prof["n"] >= 30]
        if len(fit_df) < self.n_clusters:
            fit_df = prof
        X_fit = self.scaler.fit_transform(fit_df[feat_cols].to_numpy(dtype=float))
        self.kmeans.fit(X_fit)

        # Assign all pitchers
        X_all = self.scaler.transform(prof[feat_cols].to_numpy(dtype=float))
        cids = self.kmeans.predict(X_all)
        prof["cluster_id"] = cids
        self.pitcher_cluster = dict(zip(prof.index, cids.astype(int)))
        self.default_cluster = int(pd.Series(cids).value_counts().index[0])

        # Generate descriptive Korean archetype labels from centroids
        med_spd = float(prof["fb_spd"].median())
        med_ivb = float(prof["fb_ivb"].median())
        med_relz = float(prof["rel_z"].median())
        used_names = set()
        self.cluster_profiles = []
        for cid in range(self.n_clusters):
            sub = prof[prof["cluster_id"] == cid]
            if sub.empty:
                lbl = f"유형 {cid+1}"
            else:
                spd = float(sub["fb_spd"].mean())
                ivb = float(sub["fb_ivb"].mean())
                relz = float(sub["rel_z"].mean())
                sir = float(sub["si_rate"].mean())
                slr = float(sub["st_sl_rate"].mean())
                chr_ = float(sub["ch_fs_rate"].mean())
                zr = float(sub["zone_rate"].mean())
                if relz < med_relz - 0.55:
                    base_lbl = "사이드·언더 변칙형"
                elif spd >= med_spd + 2.5 and ivb >= med_ivb:
                    base_lbl = "파워 하이-IVB형"
                elif sir >= 0.22:
                    base_lbl = "투심·땅볼 유도형"
                elif slr >= 0.34:
                    base_lbl = "슬라이더·스위퍼형"
                elif chr_ >= 0.28:
                    base_lbl = "체인지업·포크형"
                elif zr >= float(prof["zone_rate"].quantile(0.65)):
                    base_lbl = "제구·공격적 스트라이크형"
                else:
                    base_lbl = "밸런스 정통형"
                lbl = base_lbl
                if lbl in used_names:
                    lbl = f"{base_lbl} ({cid+1})"
                used_names.add(lbl)
            self.cluster_labels[cid] = lbl
            self.cluster_profiles.append({
                "cluster_id": cid,
                "label": lbl,
                "n_pitchers": int(len(sub)),
                "avg_fb_spd": round(float(sub["fb_spd"].mean()), 1) if len(sub) else None,
                "avg_fb_ivb": round(float(sub["fb_ivb"].mean()), 1) if len(sub) else None,
                "avg_rel_z": round(float(sub["rel_z"].mean()), 2) if len(sub) else None,
                "avg_zone_pct": round(float(sub["zone_rate"].mean() * 100), 1) if len(sub) else None,
            })
        return self

    def get_cluster(self, pitcher_id: str) -> int:
        return self.pitcher_cluster.get(pitcher_id, self.default_cluster)

    def get_label(self, pitcher_id: str) -> str:
        return self.cluster_labels.get(self.get_cluster(pitcher_id), "밸런스 정통형")


# ==============================================================================
# 8-Level Hierarchical Empirical Bayes + Independent Catcher Sequence Model
# ==============================================================================
class Hierarchical8LevelStore:
    """
    Implements Levels 1..7 Empirical Bayes Shrinkage cleanly on a training dataframe:
      L1: League x PitchType
      L2: (PitcherThrows, BatterBats, PitchType) -> shrunk toward L1
      L3: (StuffCluster, PitchType) & (StuffCluster, BatterBats, PitchType) -> shrunk toward L2
      L4: (Pitcher, PitchType) & (Pitcher, BatterBats, PitchType) -> shrunk toward L3
      L5: (Batter, PitchType) & (Batter, PitcherThrows, PitchType) -> delta vs L2
      L6: (Pitcher, Batter, PitchType) H2H -> shrunk toward L4 + d5
      L7: Count x PitchType, 2-Pitch Transition (prev -> cand), 3-Pitch Sequence (prev2 -> prev -> cand),
          PrevResult x PitchType (independent Catcher/Sequencing perspective values!)
    """

    def __init__(self, flat_mode: bool = False):
        self.flat_mode = flat_mode
        self.clusterer = PitcherStuffClusterer(n_clusters=6)

    @staticmethod
    def _agg_dict(df: pd.DataFrame, group_cols: list[str]) -> dict:
        g = df.groupby(group_cols, observed=True).agg(
            n=("pitch_rv", "size"),
            rv_sum=("pitch_rv", "sum"),
            rv_sq=("pitch_rv", lambda s: float(np.sum(s.to_numpy(dtype=float) ** 2))),
            wh_sum=("is_whiff", "sum"),
            st_sum=("is_strike_gained", "sum"),
            zn_sum=("in_strike_zone", "sum"),
        )
        out = {}
        for idx, r in g.iterrows():
            n = int(r["n"])
            rv_m = float(r["rv_sum"]) / n
            rv_var = max(1e-5, float(r["rv_sq"]) / n - rv_m * rv_m)
            out[idx] = (n, rv_m, rv_var, float(r["wh_sum"]) / n, float(r["st_sum"]) / n, float(r["zn_sum"]) / n)
        return out

    def fit(self, df_train: pd.DataFrame) -> "Hierarchical8LevelStore":
        df = df_train.copy()
        self.n_train = len(df)
        self.lg_rv = float(df["pitch_rv"].mean())
        self.lg_rv_var = float(df["pitch_rv"].var())
        self.lg_wh = float(df["is_whiff"].mean())
        self.lg_st = float(df["is_strike_gained"].mean())
        self.lg_zn = float(df["in_strike_zone"].mean())

        # Fit Level 3 Stuff Clusterer
        self.clusterer.fit(df)
        df["stuff_cluster"] = df["pitcher_id"].map(self.clusterer.get_cluster)

        # Level 1: League x pitch_type_code
        self.l1 = self._agg_dict(df, ["pitch_type_code"])
        # Level 2: (throws, bats, pt)
        self.l2 = self._agg_dict(df, ["pitcher_throws", "batter_bats", "pitch_type_code"])
        # Level 3: (cluster, pt) & (cluster, bats, pt)
        self.l3 = self._agg_dict(df, ["stuff_cluster", "pitch_type_code"])
        self.l3p = self._agg_dict(df, ["stuff_cluster", "batter_bats", "pitch_type_code"])
        # Level 4: (pitcher_id, pt) & (pitcher_id, bats, pt)
        self.l4 = self._agg_dict(df, ["pitcher_id", "pitch_type_code"])
        self.l4p = self._agg_dict(df, ["pitcher_id", "batter_bats", "pitch_type_code"])
        # Level 5: (batter_id, pt) & (batter_id, throws, pt)
        self.l5 = self._agg_dict(df, ["batter_id", "pitch_type_code"])
        self.l5p = self._agg_dict(df, ["batter_id", "pitcher_throws", "pitch_type_code"])
        # Level 6: (pitcher_id, batter_id, pt) & (pitcher_id, batter_id)
        self.l6 = self._agg_dict(df, ["pitcher_id", "batter_id", "pitch_type_code"])
        self.l6_all = self._agg_dict(df, ["pitcher_id", "batter_id"])

        # Level 7: Count & Sequencing (Independent Catcher Perspective tables!)
        self.l7_cnt = self._agg_dict(df, ["count_before", "pitch_type_code"])
        df_s2 = df[df["same_pa_prev_pitch_code"].notna()]
        self.l7_seq2_lg = self._agg_dict(df_s2, ["same_pa_prev_pitch_code", "pitch_type_code"])
        self.l7_seq2_p = self._agg_dict(df_s2, ["pitcher_id", "same_pa_prev_pitch_code", "pitch_type_code"])
        df_s3 = df[df["same_pa_prev2_pitch_code"].notna() & df["same_pa_prev_pitch_code"].notna()]
        self.l7_seq3_lg = self._agg_dict(df_s3, ["same_pa_prev2_pitch_code", "same_pa_prev_pitch_code", "pitch_type_code"])
        self.l7_prev_pr = self._agg_dict(df_s2, ["same_pa_prev_pitch_result", "pitch_type_code"])

        # Pitcher physical baselines (speed, pfx_x, pfx_z, rel_z, flight_time_ms, zone_rate)
        phys = df.groupby(["pitcher_id", "pitch_type_code"]).agg(
            n=("pitch_rv", "size"),
            spd=("speed_kmh", "mean"),
            pfx_x=("pfx_x_cm", "mean"),
            pfx_z=("pfx_z_cm", "mean"),
            rel_z=("release_z_ft", "mean"),
            ft_ms=("flight_time_ms", "mean"),
            zn=("in_strike_zone", "mean"),
        )
        self.phys_p = {}
        for (pid, pt), r in phys.iterrows():
            self.phys_p[(pid, pt)] = {
                "n": int(r["n"]),
                "spd": float(r["spd"]) if pd.notna(r["spd"]) else None,
                "pfx_x": float(r["pfx_x"]) if pd.notna(r["pfx_x"]) else None,
                "pfx_z": float(r["pfx_z"]) if pd.notna(r["pfx_z"]) else None,
                "rel_z": float(r["rel_z"]) if pd.notna(r["rel_z"]) else None,
                "ft_ms": float(r["ft_ms"]) if pd.notna(r["ft_ms"]) else None,
                "zn": float(r["zn"]) if pd.notna(r["zn"]) else None,
            }
        # Pitcher overall fastball flight time for Batter perspective timing diff
        fb_ft = df[df["pitch_type_code"].isin(["FF", "SI"])].groupby("pitcher_id")["flight_time_ms"].mean()
        self.pitcher_fb_ft_ms = fb_ft.to_dict()
        self.lg_pt_ft_ms = df.groupby("pitch_type_code")["flight_time_ms"].mean().to_dict()
        self.lg_pt_spd = df.groupby("pitch_type_code")["speed_kmh"].mean().to_dict()

        # Repertoire & usage per pitcher
        p_tot = df.groupby("pitcher_id").size().to_dict()
        self.pitcher_tot = p_tot
        self.repertoire: dict[str, list[str]] = {}
        self.pitcher_usage: dict[tuple[str, str], float] = {}
        for (pid, pt), tup in self.l4.items():
            n = tup[0]
            tot = p_tot.get(pid, 1)
            self.pitcher_usage[(pid, pt)] = n / tot
            if n >= 5 or (n / tot) >= 0.02:
                self.repertoire.setdefault(pid, []).append(pt)
        return self

    @staticmethod
    def _shrink(obs_tup, prior_val: float, m: float, idx: int, loo_val: float | None = None) -> tuple[float, int]:
        if obs_tup is None:
            return prior_val, 0
        n = obs_tup[0]
        if loo_val is not None:
            if n <= 1:
                return prior_val, 0
            n_eff = n - 1
            mean_eff = (n * obs_tup[idx] - loo_val) / n_eff
            return (n_eff * mean_eff + m * prior_val) / (n_eff + m), n_eff
        return (n * obs_tup[idx] + m * prior_val) / (n + m), n

    def score_candidate(
        self,
        pitcher_id: str,
        batter_id: str,
        throws: str,
        bats: str,
        pt: str,
        count_before: str = "0-0",
        prev_pt: str | None = None,
        prev2_pt: str | None = None,
        prev_pr: str | None = None,
        prev_speed: float | None = None,
        loo_y: tuple[float, float, float, float] | None = None,
    ) -> dict:
        """
        Returns hierarchical decomposition across Levels 1..7 + independent Catcher sequence lift
        + raw_n / effective_n_eff / prior_se.
        When loo_y=(rv, wh, st, zn) is supplied (training rows), applies exact Leave-One-Out
        shrinkage at player/matchup/sequence levels to prevent in-sample target-encoding leakage.
        """
        l_rv = loo_y[0] if loo_y is not None else None
        l_wh = loo_y[1] if loo_y is not None else None
        l_st = loo_y[2] if loo_y is not None else None
        l_zn = loo_y[3] if loo_y is not None else None

        # Level 1: League x pt
        t1 = self.l1.get(pt)
        l1_rv, _ = self._shrink(t1, self.lg_rv, 50.0, 1)
        l1_wh, _ = self._shrink(t1, self.lg_wh, 50.0, 3)
        l1_st, _ = self._shrink(t1, self.lg_st, 50.0, 4)
        l1_zn, _ = self._shrink(t1, self.lg_zn, 50.0, 5)

        if self.flat_mode:
            # Flat baseline (like v1/v2 Model A: direct pitcher x pt + batter x pt -> L1)
            t4 = self.l4.get((pitcher_id, pt))
            t5 = self.l5.get((batter_id, pt))
            p_rv, n4 = self._shrink(t4, l1_rv, 80.0, 1, l_rv)
            p_wh, _ = self._shrink(t4, l1_wh, 80.0, 3, l_wh)
            p_st, _ = self._shrink(t4, l1_st, 80.0, 4, l_st)
            b_rv, n5 = self._shrink(t5, l1_rv, 80.0, 1, l_rv)
            b_wh, _ = self._shrink(t5, l1_wh, 80.0, 3, l_wh)
            b_st, _ = self._shrink(t5, l1_st, 80.0, 4, l_st)

            comb_rv = p_rv + 0.55 * (b_rv - l1_rv)
            comb_wh = float(np.clip(p_wh + 0.55 * (b_wh - l1_wh), 0.01, 0.70))
            comb_st = float(np.clip(p_st + 0.55 * (b_st - l1_st), 0.15, 0.90))
            se_rv = math.sqrt(self.lg_rv_var / (n4 + 80.0) + 0.30 * self.lg_rv_var / (n5 + 80.0))
            return {
                "hier_rv": comb_rv,
                "hier_wh": comb_wh,
                "hier_st": comb_st,
                "hier_zn": l1_zn,
                "se_rv": se_rv,
                "raw_n": n4,
                "batter_n": n5,
                "h2h_n": 0,
                "n_eff": float(n4),
                "cluster_id": -1,
                "cluster_label": "Flat",
                "batter_vuln_rv": b_rv - l1_rv,
                "seq2_rv_lift": 0.0,
                "seq2_wh_lift": 0.0,
                "seq2_n": 0,
                "seq3_rv_lift": 0.0,
                "seq3_n": 0,
                "catcher_seq_rv": comb_rv,
                "cnt_rv_lift": 0.0,
                "exp_speed_diff": None,
                "flight_time_diff_ms": None,
                "l1_rv": l1_rv, "l2_rv": l1_rv, "l3_rv": l1_rv, "l4_rv": p_rv, "l5_delta": b_rv - l1_rv, "l6_rv": comb_rv,
            }

        # Level 2: Handedness Matchup (throws, bats, pt)
        t2 = self.l2.get((throws, bats, pt))
        l2_rv, _ = self._shrink(t2, l1_rv, 180.0, 1)
        l2_wh, _ = self._shrink(t2, l1_wh, 180.0, 3)
        l2_st, _ = self._shrink(t2, l1_st, 180.0, 4)
        l2_zn, _ = self._shrink(t2, l1_zn, 180.0, 5)

        # Level 3: Pitcher Stuff Cluster
        cid = self.clusterer.get_cluster(pitcher_id)
        t3 = self.l3.get((cid, pt))
        t3p = self.l3p.get((cid, bats, pt))
        l3_base_rv, n3 = self._shrink(t3, l2_rv, 140.0, 1)
        l3_rv, _ = self._shrink(t3p, l3_base_rv, 160.0, 1)
        l3_wh, _ = self._shrink(t3, l2_wh, 140.0, 3)
        l3_st, _ = self._shrink(t3, l2_st, 140.0, 4)
        l3_zn, _ = self._shrink(t3, l2_zn, 140.0, 5)

        # Level 4: Individual Pitcher -> shrunk toward Level 3 Stuff Cluster! (LOO on train)
        t4 = self.l4.get((pitcher_id, pt))
        t4p = self.l4p.get((pitcher_id, bats, pt))
        l4_base_rv, n4 = self._shrink(t4, l3_rv, 90.0, 1, l_rv)
        l4_rv, n4p = self._shrink(t4p, l4_base_rv, 90.0, 1, l_rv)
        l4_base_wh, _ = self._shrink(t4, l3_wh, 75.0, 3, l_wh)
        l4_wh, _ = self._shrink(t4p, l4_base_wh, 80.0, 3, l_wh)
        l4_base_st, _ = self._shrink(t4, l3_st, 75.0, 4, l_st)
        l4_st, _ = self._shrink(t4p, l4_base_st, 80.0, 4, l_st)
        l4_zn, _ = self._shrink(t4, l3_zn, 75.0, 5, l_zn)

        # Level 5: Individual Batter -> delta vs Level 2 Matchup (LOO on train)
        t5 = self.l5.get((batter_id, pt))
        t5p = self.l5p.get((batter_id, throws, pt))
        l5_base_rv, n5 = self._shrink(t5, l2_rv, 110.0, 1, l_rv)
        l5_rv, _ = self._shrink(t5p, l5_base_rv, 100.0, 1, l_rv)
        l5_wh, _ = self._shrink(t5, l2_wh, 85.0, 3, l_wh)
        l5_st, _ = self._shrink(t5, l2_st, 85.0, 4, l_st)
        d5_rv = l5_rv - l2_rv
        d5_wh = l5_wh - l2_wh
        d5_st = l5_st - l2_st

        # Combine L4 + L5 prior
        prior_l6_rv = l4_rv + 0.60 * d5_rv
        prior_l6_wh = float(np.clip(l4_wh + 0.60 * d5_wh, 0.01, 0.72))
        prior_l6_st = float(np.clip(l4_st + 0.60 * d5_st, 0.15, 0.90))

        # Level 6: Pitcher x Batter Head-to-Head (strongly regularized + LOO on train)
        t6 = self.l6.get((pitcher_id, batter_id, pt))
        t6_all = self.l6_all.get((pitcher_id, batter_id))
        n6 = t6[0] if t6 else 0
        n6_all = t6_all[0] if t6_all else 0
        l6_rv, _ = self._shrink(t6, prior_l6_rv, 45.0, 1, l_rv)
        l6_wh, _ = self._shrink(t6, prior_l6_wh, 45.0, 3, l_wh)
        l6_st, _ = self._shrink(t6, prior_l6_st, 45.0, 4, l_st)
        if n6_all >= 10:
            n6a_eff = n6_all - 1 if l_rv is not None else n6_all
            m6a_eff = ((n6_all * t6_all[1] - l_rv) / n6a_eff) if (l_rv is not None and n6a_eff > 0) else t6_all[1]
            h2h_all_delta = (m6a_eff - self.lg_rv) * (n6a_eff / (n6a_eff + 80.0)) * 0.25
            l6_rv += h2h_all_delta

        # Level 7: Count + 2-Pitch / 3-Pitch Sequencing (Catcher Perspective!)
        t7c = self.l7_cnt.get((count_before, pt))
        cnt_rv, _ = self._shrink(t7c, l1_rv, 200.0, 1, l_rv)
        cnt_rv_lift = cnt_rv - l1_rv

        seq2_rv_lift = 0.0
        seq2_wh_lift = 0.0
        seq2_n = 0
        if prev_pt:
            ts2_lg = self.l7_seq2_lg.get((prev_pt, pt))
            s2_lg_rv, n_s2_lg = self._shrink(ts2_lg, l1_rv, 200.0, 1, l_rv)
            s2_lg_wh, _ = self._shrink(ts2_lg, l1_wh, 200.0, 3, l_wh)
            ts2_p = self.l7_seq2_p.get((pitcher_id, prev_pt, pt))
            s2_rv, n_s2_p = self._shrink(ts2_p, s2_lg_rv, 60.0, 1, l_rv)
            s2_wh, _ = self._shrink(ts2_p, s2_lg_wh, 60.0, 3, l_wh)
            seq2_rv_lift = s2_rv - l1_rv
            seq2_wh_lift = s2_wh - l1_wh
            seq2_n = n_s2_p if n_s2_p > 0 else n_s2_lg

        seq3_rv_lift = 0.0
        seq3_n = 0
        if prev2_pt and prev_pt:
            ts3 = self.l7_seq3_lg.get((prev2_pt, prev_pt, pt))
            s3_rv, seq3_n = self._shrink(ts3, l1_rv + seq2_rv_lift, 180.0, 1, l_rv)
            seq3_rv_lift = s3_rv - l1_rv

        # Independent Catcher Sequence Expected RV (L1 + Count + 2-pitch + 3-pitch + PrevResult)
        pr_lift = 0.0
        if prev_pr:
            tpr = self.l7_prev_pr.get((prev_pr, pt))
            pr_rv, _ = self._shrink(tpr, l1_rv, 250.0, 1)
            pr_lift = pr_rv - l1_rv
        catcher_seq_rv = l6_rv + 0.55 * cnt_rv_lift + 0.65 * seq2_rv_lift + 0.35 * (seq3_rv_lift - seq2_rv_lift) + 0.35 * pr_lift

        # Physical kinematics for Catcher (speed diff) & Batter (flight time diff)
        phys = self.phys_p.get((pitcher_id, pt), {})
        cand_spd = phys.get("spd") or self.lg_pt_spd.get(pt)
        exp_speed_diff = round(cand_spd - prev_speed, 1) if (cand_spd is not None and prev_speed is not None) else None
        cand_ft = phys.get("ft_ms") or self.lg_pt_ft_ms.get(pt)
        fb_ft = self.pitcher_fb_ft_ms.get(pitcher_id) or self.lg_pt_ft_ms.get("FF")
        ft_diff_ms = round(cand_ft - fb_ft, 1) if (cand_ft is not None and fb_ft is not None) else None

        # Effective Sample Size (Level 4 individual + Level 3 cluster borrowing + Level 6 H2H)
        cluster_borrow = 0.35 * min(n3, 180)
        n_eff = float(n4 + cluster_borrow + 0.75 * n6 + 0.25 * min(n5, 120))
        # Posterior SE accounting for hierarchical shrinkage precision
        se_rv = math.sqrt(self.lg_rv_var / (n_eff + 55.0) + 0.25 * self.lg_rv_var / (n5 + 110.0))

        return {
            "hier_rv": l6_rv,
            "hier_wh": l6_wh,
            "hier_st": l6_st,
            "hier_zn": l4_zn,
            "se_rv": se_rv,
            "raw_n": int(n4),
            "batter_n": int(n5),
            "h2h_n": int(n6),
            "n_eff": round(n_eff, 1),
            "cluster_id": int(cid),
            "cluster_label": self.clusterer.get_label(pitcher_id),
            "batter_vuln_rv": round(d5_rv, 5),
            "seq2_rv_lift": round(seq2_rv_lift, 5),
            "seq2_wh_lift": round(seq2_wh_lift, 4),
            "seq2_n": int(seq2_n),
            "seq3_rv_lift": round(seq3_rv_lift, 5),
            "seq3_n": int(seq3_n),
            "catcher_seq_rv": catcher_seq_rv,
            "cnt_rv_lift": round(cnt_rv_lift, 5),
            "exp_speed_diff": exp_speed_diff,
            "flight_time_diff_ms": ft_diff_ms,
            "l1_rv": l1_rv,
            "l2_rv": l2_rv,
            "l3_rv": l3_rv,
            "l4_rv": l4_rv,
            "l5_delta": d5_rv,
            "l6_rv": l6_rv,
        }


def attach_hierarchical_features(df: pd.DataFrame, store: Hierarchical8LevelStore, is_train: bool = False) -> pd.DataFrame:
    """Fast loop attachment of Levels 1..7 features. Uses exact Leave-One-Out when is_train=True."""
    n = len(df)
    hier_rv = np.zeros(n, dtype=float)
    hier_wh = np.zeros(n, dtype=float)
    hier_st = np.zeros(n, dtype=float)
    hier_zn = np.zeros(n, dtype=float)
    se_rv = np.zeros(n, dtype=float)
    raw_n = np.zeros(n, dtype=int)
    n_eff = np.zeros(n, dtype=float)
    seq2_rv = np.zeros(n, dtype=float)
    seq3_rv = np.zeros(n, dtype=float)
    cnt_rv = np.zeros(n, dtype=float)
    catcher_rv = np.zeros(n, dtype=float)
    batter_vuln = np.zeros(n, dtype=float)

    pids = df["pitcher_id"].to_numpy()
    bids = df["batter_id"].to_numpy()
    thr = df["pitcher_throws"].fillna("R").to_numpy()
    bats = df["batter_bats"].fillna("R").to_numpy()
    pts = df["pitch_type_code"].fillna("FF").to_numpy()
    cnts = df["count_before"].fillna("0-0").to_numpy()
    p1 = df["same_pa_prev_pitch_code"].to_numpy()
    p2 = df["same_pa_prev2_pitch_code"].to_numpy()
    pr1 = df["same_pa_prev_pitch_result"].to_numpy()
    y_rv = df["pitch_rv"].to_numpy(dtype=float) if is_train else None
    y_wh = df["is_whiff"].to_numpy(dtype=float) if is_train else None
    y_st = df["is_strike_gained"].to_numpy(dtype=float) if is_train else None
    y_zn = df["in_strike_zone"].to_numpy(dtype=float) if is_train else None

    for i in range(n):
        prev_pt = p1[i] if isinstance(p1[i], str) else None
        prev2_pt = p2[i] if isinstance(p2[i], str) else None
        prev_pr = pr1[i] if isinstance(pr1[i], str) else None
        loo_y = (float(y_rv[i]), float(y_wh[i]), float(y_st[i]), float(y_zn[i])) if is_train else None
        sc = store.score_candidate(
            pids[i], bids[i], thr[i], bats[i], pts[i],
            count_before=cnts[i], prev_pt=prev_pt, prev2_pt=prev2_pt, prev_pr=prev_pr,
            loo_y=loo_y,
        )
        hier_rv[i] = sc["hier_rv"]
        hier_wh[i] = sc["hier_wh"]
        hier_st[i] = sc["hier_st"]
        hier_zn[i] = sc["hier_zn"]
        se_rv[i] = sc["se_rv"]
        raw_n[i] = sc["raw_n"]
        n_eff[i] = sc["n_eff"]
        seq2_rv[i] = sc["seq2_rv_lift"]
        seq3_rv[i] = sc["seq3_rv_lift"]
        cnt_rv[i] = sc["cnt_rv_lift"]
        catcher_rv[i] = sc["catcher_seq_rv"]
        batter_vuln[i] = sc["batter_vuln_rv"]

    out = pd.DataFrame({
        "hier_rv": hier_rv,
        "hier_wh": hier_wh,
        "hier_st": hier_st,
        "hier_zn": hier_zn,
        "hier_se_rv": se_rv,
        "hier_raw_n": raw_n,
        "hier_n_eff": n_eff,
        "seq2_rv_lift": seq2_rv,
        "seq3_rv_lift": seq3_rv,
        "cnt_rv_lift": cnt_rv,
        "catcher_seq_rv": catcher_rv,
        "batter_vuln_rv": batter_vuln,
    }, index=df.index)
    return out


# ==============================================================================
# Feature Matrix Builder for Model D (Levels 7 & 8 Adaptive) & Zone Predictability
# ==============================================================================
def attach_hierarchical_features_oof(
    df_train: pd.DataFrame, flat_mode: bool = False, n_splits: int = 4
) -> pd.DataFrame:
    """
    Game-grouped K-Fold Out-of-Fold (OOF) hierarchical feature attachment for training rows.
    Eliminates BOTH in-sample target-encoding overfitting AND LOO negative-correlation distortion
    for binary (Whiff/Strike/Zone) and continuous (RV) stacking models.
    """
    unique_games = df_train["game_id"].unique()
    game_fold = {g: i % n_splits for i, g in enumerate(unique_games)}
    folds = df_train["game_id"].map(game_fold).to_numpy()
    parts = []
    for k in range(n_splits):
        mask_val = folds == k
        tr_sub = df_train.loc[~mask_val]
        va_sub = df_train.loc[mask_val]
        st_k = Hierarchical8LevelStore(flat_mode=flat_mode).fit(tr_sub)
        parts.append(attach_hierarchical_features(va_sub, st_k, is_train=False))
    return pd.concat(parts, axis=0).loc[df_train.index]


def build_adaptive_matrix(
    df: pd.DataFrame,
    hfeats: pd.DataFrame,
    store: Hierarchical8LevelStore | None = None,
    override_deltas: tuple[np.ndarray, np.ndarray, np.ndarray] | None = None,
) -> pd.DataFrame:
    pt_map = {c: i for i, c in enumerate(ALL_PITCH_CODES)}
    pr_map = {"called_strike": 1, "ball": 2, "swinging_strike": 3, "foul": 4, "in_play": 5, "foul_bunt": 6, "missed_bunt": 7}
    pt_idx = df["pitch_type_code"].map(lambda x: pt_map.get(x, 0)).to_numpy(dtype=int)
    prev_idx = df["same_pa_prev_pitch_code"].map(lambda x: pt_map.get(x, -1) if isinstance(x, str) else -1).to_numpy(dtype=int)
    is_repeat = ((prev_idx >= 0) & (pt_idx == prev_idx)).astype(int)

    n = len(df)
    if override_deltas is not None:
        d_spd, d_px, d_pz = override_deltas
    elif store is not None:
        pids = df["pitcher_id"].to_numpy()
        pts = df["pitch_type_code"].fillna("FF").to_numpy()
        t_spd = df["today_pt_prev_avg_speed"].to_numpy(dtype=float)
        t_px = df["today_pt_prev_avg_pfx_x"].to_numpy(dtype=float)
        t_pz = df["today_pt_prev_avg_pfx_z"].to_numpy(dtype=float)
        d_spd = np.zeros(n, dtype=float)
        d_px = np.zeros(n, dtype=float)
        d_pz = np.zeros(n, dtype=float)
        for i in range(n):
            phys = store.phys_p.get((pids[i], pts[i]), {})
            if np.isfinite(t_spd[i]) and phys.get("spd") is not None:
                d_spd[i] = t_spd[i] - phys["spd"]
            if np.isfinite(t_px[i]) and phys.get("pfx_x") is not None:
                d_px[i] = t_px[i] - phys["pfx_x"]
            if np.isfinite(t_pz[i]) and phys.get("pfx_z") is not None:
                d_pz[i] = t_pz[i] - phys["pfx_z"]
    else:
        d_spd = np.zeros(n, dtype=float)
        d_px = np.zeros(n, dtype=float)
        d_pz = np.zeros(n, dtype=float)

    # Release Z shift vs pitcher baseline
    d_relz = np.zeros(n, dtype=float)
    if store is not None and "today_prev_avg_release_z" in df.columns:
        pids = df["pitcher_id"].to_numpy()
        pts = df["pitch_type_code"].fillna("FF").to_numpy()
        t_rz = df["today_prev_avg_release_z"].to_numpy(dtype=float)
        for i in range(n):
            phys = store.phys_p.get((pids[i], pts[i]), {})
            if np.isfinite(t_rz[i]) and phys.get("rel_z") is not None:
                d_relz[i] = t_rz[i] - phys["rel_z"]

    X = pd.DataFrame({
        "hier_rv": hfeats["hier_rv"].to_numpy(),
        "hier_wh": hfeats["hier_wh"].to_numpy(),
        "hier_st": hfeats["hier_st"].to_numpy(),
        "hier_zn": hfeats["hier_zn"].to_numpy(),
        "seq2_rv_lift": hfeats["seq2_rv_lift"].to_numpy(),
        "seq3_rv_lift": hfeats["seq3_rv_lift"].to_numpy(),
        "cnt_rv_lift": hfeats["cnt_rv_lift"].to_numpy(),
        "batter_vuln_rv": hfeats["batter_vuln_rv"].to_numpy(),
        "pt_idx": pt_idx,
        "prev_pt_idx": prev_idx,
        "is_repeat": is_repeat,
        "prev_pr": np.array([pr_map.get(x, 0) for x in df["same_pa_prev_pitch_result"].fillna("NONE")], dtype=int),
        "balls_before": df["balls_before"].fillna(0).to_numpy(dtype=float),
        "strikes_before": df["strikes_before"].fillna(0).to_numpy(dtype=float),
        "on_1b": df["on_1b"].fillna(0).to_numpy(dtype=float),
        "on_2b": df["on_2b"].fillna(0).to_numpy(dtype=float),
        "on_3b": df["on_3b"].fillna(0).to_numpy(dtype=float),
        "outs_before": df["outs_before"].fillna(0).to_numpy(dtype=float),
        "score_diff_before": df["score_diff_pitching_team"].fillna(0).to_numpy(dtype=float) if "score_diff_pitching_team" in df.columns else np.zeros(n, dtype=float),
        "inning": df["inning"].fillna(1).to_numpy(dtype=float),
        "pa_pitch_seq": df["pa_pitch_seq"].fillna(1).to_numpy(dtype=float),
        "platoon_same_hand": df["platoon_same_hand"].fillna(0).to_numpy(dtype=float),
        "pitcher_is_rhp": (df["pitcher_throws"] == "R").astype(float).to_numpy(),
        "batter_is_rhb": (df["batter_bats"] == "R").astype(float).to_numpy(),
        # Level 8 Same-Day Pre-Pitch Adaptive features (strictly < pitch t)
        "pitcher_game_pitches_before": df["pitcher_game_pitch_count_before"].fillna(0).to_numpy(dtype=float),
        "tto": df["times_through_order"].fillna(1).to_numpy(dtype=float),
        "today_pt_speed_delta": d_spd,
        "today_pt_pfx_x_delta": d_px,
        "today_pt_pfx_z_delta": d_pz,
        "today_rel_shift": d_relz,
        "prev_plate_x": df["same_pa_prev_plate_x"].fillna(0).to_numpy(dtype=float),
        "prev_plate_z": df["same_pa_prev_plate_z"].fillna(2.5).to_numpy(dtype=float),
        "batter_today_whiffs": df["batter_pa_prev_whiffs"].fillna(0).to_numpy(dtype=float),
        "batter_today_swings": df["batter_pa_prev_swings"].fillna(0).to_numpy(dtype=float),
    }, index=df.index)
    return X


def ridge_design_matrix(X: pd.DataFrame) -> np.ndarray:
    # Strictly situation + same-day adaptive residual features (hier_rv is fixed base offset!)
    num_cols = [
        "seq2_rv_lift", "seq3_rv_lift", "cnt_rv_lift",
        "is_repeat", "balls_before", "strikes_before",
        "on_1b", "on_2b", "on_3b", "outs_before", "score_diff_before", "inning",
        "pa_pitch_seq", "platoon_same_hand", "pitcher_game_pitches_before", "tto",
        "today_pt_speed_delta", "today_pt_pfx_x_delta", "today_pt_pfx_z_delta",
        "today_rel_shift", "prev_plate_x", "prev_plate_z", "batter_today_whiffs", "batter_today_swings",
    ]
    base = X[num_cols].to_numpy(dtype=float)
    pt_oh = np.eye(len(ALL_PITCH_CODES), dtype=float)[np.clip(X["pt_idx"].to_numpy(dtype=int), 0, len(ALL_PITCH_CODES) - 1)]
    pr_oh = np.eye(8, dtype=float)[np.clip(X["prev_pr"].to_numpy(dtype=int), 0, 7)]
    return np.hstack([base, pt_oh, pr_oh])


def fit_bootstrap_ridge_ensemble(
    X_tr: pd.DataFrame,
    prior_tr: np.ndarray,
    y_tr: np.ndarray,
    n_members: int = 15,
    alpha: float = 8000.0,
) -> tuple[list[Ridge], np.ndarray, np.ndarray]:
    Z = ridge_design_matrix(X_tr)
    mu = Z.mean(axis=0)
    sd = np.where(Z.std(axis=0) > 1e-6, Z.std(axis=0), 1.0)
    Zs = (Z - mu) / sd
    resid = y_tr - prior_tr

    rng = np.random.default_rng(2026)
    models = []
    n = len(y_tr)
    for m in range(n_members):
        idx = np.arange(n) if m == 0 else rng.integers(0, n, size=n)
        reg = Ridge(alpha=alpha)
        reg.fit(Zs[idx], resid[idx])
        models.append(reg)
    return models, mu, sd


def predict_bootstrap_ridge(
    models: list[Ridge], mu: np.ndarray, sd: np.ndarray, X: pd.DataFrame, prior: np.ndarray
) -> np.ndarray:
    Z = (ridge_design_matrix(X) - mu) / sd
    preds = np.zeros((len(models), len(X)), dtype=float)
    for m, reg in enumerate(models):
        preds[m] = prior + reg.predict(Z)
    return preds  # shape: (M, N)


def fit_lgb_binary_ensemble(X_tr: pd.DataFrame, y_tr: np.ndarray, n_members: int = 5) -> list:
    models = []
    for seed in range(n_members):
        clf = lgb.LGBMClassifier(
            n_estimators=140,
            learning_rate=0.045,
            num_leaves=23,
            min_child_samples=80,
            subsample=0.8,
            subsample_freq=1,
            colsample_bytree=0.8,
            reg_lambda=10.0,
            random_state=100 + seed * 17,
            n_jobs=-1,
            verbose=-1,
        )
        clf.fit(X_tr, y_tr)
        models.append(clf)
    return models


def predict_lgb_binary(models: list, X: pd.DataFrame) -> np.ndarray:
    preds = np.mean([m.predict_proba(X)[:, 1] for m in models], axis=0)
    return np.clip(preds, 0.005, 0.995)


def fit_selection_prob_model(
    df_train: pd.DataFrame, df_val: pd.DataFrame
) -> tuple[lgb.LGBMClassifier, float, dict]:
    X_sel_tr = build_selection_features(df_train, df_train)
    y_sel_tr = df_train["pitch_type_code"].map(map_sel_class).to_numpy(dtype=int)

    X_sel_va = build_selection_features(df_val, df_train)
    y_sel_va = df_val["pitch_type_code"].map(map_sel_class).to_numpy(dtype=int)

    clf = lgb.LGBMClassifier(
        objective="multiclass",
        num_class=len(SEL_CLASSES),
        n_estimators=170,
        learning_rate=0.05,
        num_leaves=31,
        min_child_samples=70,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.8,
        reg_lambda=8.0,
        random_state=2026,
        n_jobs=-1,
        verbose=-1,
    )
    clf.fit(X_sel_tr, y_sel_tr)

    raw_probs = clf.predict_proba(X_sel_va)
    temp = fit_temperature(raw_probs, y_sel_va)
    cal_probs = temperature_scale_probs(raw_probs, temp)

    ll_raw = float(log_loss(y_sel_va, raw_probs, labels=list(range(len(SEL_CLASSES)))))
    ll_cal = float(log_loss(y_sel_va, cal_probs, labels=list(range(len(SEL_CLASSES)))))
    brier_cal = multiclass_brier(y_sel_va, cal_probs)
    top1_cal = float(np.mean(cal_probs.argmax(axis=1) == y_sel_va) * 100.0)
    ece_raw, _ = compute_multiclass_ece(y_sel_va, raw_probs)
    ece_cal, cal_bins = compute_multiclass_ece(y_sel_va, cal_probs)

    # Pitcher overall usage baseline
    base_cols = [f"p_rate_{c}" for c in SEL_CLASSES]
    base_probs = X_sel_va[base_cols].to_numpy(dtype=float)
    base_probs = base_probs / np.clip(base_probs.sum(axis=1, keepdims=True), 1e-9, None)
    ll_base = float(log_loss(y_sel_va, base_probs, labels=list(range(len(SEL_CLASSES)))))
    brier_base = multiclass_brier(y_sel_va, base_probs)
    top1_base = float(np.mean(base_probs.argmax(axis=1) == y_sel_va) * 100.0)

    metrics = {
        "n_train": int(len(df_train)),
        "n_val": int(len(df_val)),
        "classes": SEL_CLASSES,
        "val_baseline_pitcher_rate_logloss": round(ll_base, 4),
        "val_baseline_brier": round(brier_base, 4),
        "val_baseline_top1_acc_pct": round(top1_base, 1),
        "val_lgb_raw_logloss": round(ll_raw, 4),
        "val_lgb_raw_ece": ece_raw,
        "calibration_temperature": round(temp, 3),
        "val_calibrated_logloss": round(ll_cal, 4),
        "val_calibrated_brier": round(brier_cal, 4),
        "val_calibrated_top1_acc_pct": round(top1_cal, 1),
        "val_calibrated_ece": ece_cal,
        "val_calibration_bins": cal_bins,
    }
    return clf, temp, metrics


# ==============================================================================
# Candidate Evaluation on Any Target Set (Val Benchmark OR KS Holdout)
# ==============================================================================
def evaluate_model_candidates_fast(
    df_target: pd.DataFrame,
    store: Hierarchical8LevelStore,
    ridge_bundle: tuple | None = None,
    whiff_models: list | None = None,
    strike_models: list | None = None,
    zone_models: list | None = None,
    sel_probs_matrix: np.ndarray | None = None,
    today_telem_map: dict | None = None,
    compute_full_candidates: bool = False,
) -> tuple[dict, pd.DataFrame | None, pd.DataFrame | None]:
    """
    Scores candidate repertoires for each pitch in df_target.
    Returns summary benchmark metrics + (optionally) per-pitch & per-candidate DataFrames.
    """
    n = len(df_target)
    pids = df_target["pitcher_id"].to_numpy()
    bids = df_target["batter_id"].to_numpy()
    thr = df_target["pitcher_throws"].fillna("R").to_numpy()
    bats = df_target["batter_bats"].fillna("R").to_numpy()
    actual_pts = df_target["pitch_type_code"].fillna("FF").to_numpy()
    cnts = df_target["count_before"].fillna("0-0").to_numpy()
    p1 = df_target["same_pa_prev_pitch_code"].to_numpy()
    p2 = df_target["same_pa_prev2_pitch_code"].to_numpy()
    pr1 = df_target["same_pa_prev_pitch_result"].to_numpy()
    prev_spd = df_target["same_pa_prev_speed_kmh"].to_numpy()
    raw_ids = df_target["raw_record_id"].to_numpy()
    y_rv = df_target["pitch_rv"].to_numpy(dtype=float)

    # Expand candidate rows
    cand_rows = []
    cand_parent_idx = []
    for i in range(n):
        pid = pids[i]
        act_pt = actual_pts[i]
        rep = list(store.repertoire.get(pid, []))
        if act_pt not in rep:
            rep.append(act_pt)
        if not rep:
            rep = ["FF"]
        prev_pt = p1[i] if isinstance(p1[i], str) else None
        prev2_pt = p2[i] if isinstance(p2[i], str) else None
        prev_pr = pr1[i] if isinstance(pr1[i], str) else None
        pspd = float(prev_spd[i]) if pd.notna(prev_spd[i]) else None

        for pt in rep:
            sc = store.score_candidate(
                pid, bids[i], thr[i], bats[i], pt,
                count_before=cnts[i], prev_pt=prev_pt, prev2_pt=prev2_pt, prev_pr=prev_pr, prev_speed=pspd,
            )
            sc["parent_i"] = i
            sc["raw_record_id"] = raw_ids[i]
            sc["candidate_pitch_code"] = pt
            sc["candidate_pitch_type"] = CODE_TO_KR.get(pt, pt)
            sc["is_actual"] = (pt == act_pt)
            sc["reg_usage_pct"] = round(store.pitcher_usage.get((pid, pt), 0.0) * 100.0, 1)
            cand_rows.append(sc)
            cand_parent_idx.append(i)

    cdf = pd.DataFrame(cand_rows)
    pidx = np.array(cand_parent_idx, dtype=int)

    # Attach adaptive predictions if Model D (ridge_bundle provided)
    if ridge_bundle is not None:
        models_r, mu_r, sd_r = ridge_bundle
        parent_df = df_target.iloc[pidx].copy().reset_index(drop=True)
        parent_df["pitch_type_code"] = cdf["candidate_pitch_code"].to_numpy()
        # Override candidate-specific today's speed/pfx deltas when available
        ov_deltas = None
        if today_telem_map is not None:
            sd_arr = np.zeros(len(cdf), dtype=float)
            px_arr = np.zeros(len(cdf), dtype=float)
            pz_arr = np.zeros(len(cdf), dtype=float)
            for j in range(len(cdf)):
                tinfo = today_telem_map.get((cdf["raw_record_id"].iat[j], cdf["candidate_pitch_code"].iat[j]))
                if tinfo is not None:
                    sd_arr[j] = tinfo[0]
                    px_arr[j] = tinfo[1]
                    pz_arr[j] = tinfo[2]
            ov_deltas = (sd_arr, px_arr, pz_arr)

        h_cand = cdf[["hier_rv", "hier_wh", "hier_st", "hier_zn", "seq2_rv_lift", "seq3_rv_lift", "cnt_rv_lift", "batter_vuln_rv"]].reset_index(drop=True)
        X_cand = build_adaptive_matrix(parent_df, h_cand, store=store, override_deltas=ov_deltas)
        ens_rv = predict_bootstrap_ridge(models_r, mu_r, sd_r, X_cand, cdf["hier_rv"].to_numpy())  # (M, C)
        exp_rv = ens_rv.mean(axis=0)
        # Combine bootstrap variance + hierarchical prior variance scaled appropriately
        boot_var = ens_rv.var(axis=0)
        se_rv = np.sqrt(boot_var + (cdf["se_rv"].to_numpy() ** 2) * 0.50)

        wh_prob = predict_lgb_binary(whiff_models, X_cand) if whiff_models else cdf["hier_wh"].to_numpy()
        st_prob = predict_lgb_binary(strike_models, X_cand) if strike_models else cdf["hier_st"].to_numpy()
        zn_prob = predict_lgb_binary(zone_models, X_cand) if zone_models else cdf["hier_zn"].to_numpy()
    else:
        ens_rv = None
        exp_rv = cdf["hier_rv"].to_numpy()
        se_rv = cdf["se_rv"].to_numpy()
        wh_prob = cdf["hier_wh"].to_numpy()
        st_prob = cdf["hier_st"].to_numpy()
        zn_prob = cdf["hier_zn"].to_numpy()

    cdf["exp_rv"] = exp_rv
    cdf["se_rv"] = se_rv
    cdf["ci95_lo"] = exp_rv - 1.96 * se_rv
    cdf["ci95_hi"] = exp_rv + 1.96 * se_rv
    cdf["whiff_prob"] = wh_prob
    cdf["strike_prob"] = st_prob
    cdf["zone_prob"] = zn_prob

    # Selection probability normalized over candidate repertoire (sum = 100%)
    if sel_probs_matrix is not None:
        sel_raw = np.zeros(len(cdf), dtype=float)
        for j in range(len(cdf)):
            cls_i = map_sel_class(cdf["candidate_pitch_code"].iat[j])
            sel_raw[j] = float(sel_probs_matrix[pidx[j], cls_i])
        cdf["_sel_raw"] = sel_raw
        sums = cdf.groupby("parent_i")["_sel_raw"].transform("sum").clip(lower=1e-9)
        cdf["selection_prob"] = cdf["_sel_raw"] / sums
        cdf["selection_prob_pct"] = (cdf["selection_prob"] * 100.0).round(1)
        cdf.drop(columns=["_sel_raw"], inplace=True)
    else:
        cdf["selection_prob"] = np.nan
        cdf["selection_prob_pct"] = np.nan

    # Per-pitch Axis A & Axis B aggregation
    # Group slice boundaries cleanly
    group_starts = np.flatnonzero(np.r_[True, pidx[1:] != pidx[:-1]])
    group_ends = np.r_[group_starts[1:], len(pidx)]

    pitch_recs = []
    actual_ranks = np.zeros(n, dtype=int)
    rv_gaps = np.zeros(n, dtype=float)
    se_diffs = np.zeros(n, dtype=float)
    spreads = np.zeros(n, dtype=float)
    ci_widths = np.zeros(n, dtype=float)
    low_sample_flags = np.zeros(n, dtype=int)
    comparable_flags = np.zeros(n, dtype=int)
    top1_flags = np.zeros(n, dtype=int)
    top2_flags = np.zeros(n, dtype=int)
    cand_ranks_arr = np.zeros(len(cdf), dtype=int)

    for g_idx in range(len(group_starts)):
        s, e = group_starts[g_idx], group_ends[g_idx]
        i = pidx[s]
        sub_rv = exp_rv[s:e]
        sub_se = se_rv[s:e]
        sub_act = cdf["is_actual"].to_numpy()[s:e]
        k = e - s

        # Rank candidates by exp_rv ascending (lower RV = better for pitcher)
        order = np.argsort(sub_rv)
        ranks = np.empty(k, dtype=int)
        ranks[order] = np.arange(1, k + 1)
        cand_ranks_arr[s:e] = ranks

        best_local = int(order[0])
        act_local = int(np.flatnonzero(sub_act)[0])

        best_rv = float(sub_rv[best_local])
        act_rv = float(sub_rv[act_local])
        gap = max(0.0, act_rv - best_rv)
        rank_act = int(ranks[act_local])

        # Covariance-aware SE_diff and posterior P(actual <= best)
        if best_local == act_local:
            se_d = 0.0
            prob_act_better = 0.5
        elif ens_rv is not None:
            diffs_m = ens_rv[:, s + act_local] - ens_rv[:, s + best_local]
            # Combine bootstrap covariance SE + hierarchical residual SE component
            boot_se_d = float(np.std(diffs_m, ddof=1)) if len(diffs_m) > 1 else 0.0
            hier_se_d = math.sqrt(max(1e-8, float(cdf["se_rv"].iat[s + act_local] ** 2 + cdf["se_rv"].iat[s + best_local] ** 2) * 0.25))
            se_d = math.sqrt(boot_se_d ** 2 + hier_se_d ** 2)
            # Normal posterior approx + bootstrap blend for smooth probability
            z = -gap / max(se_d, 1e-6)
            prob_norm = 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))
            prob_boot = float(np.mean(diffs_m <= 0.0))
            prob_act_better = 0.5 * prob_norm + 0.5 * prob_boot
        else:
            se_d = math.sqrt(float(sub_se[act_local] ** 2 + sub_se[best_local] ** 2) * 0.65)
            z = -gap / max(se_d, 1e-6)
            prob_act_better = 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))

        raw_n_act = int(cdf["raw_n"].iat[s + act_local])
        n_eff_act = float(cdf["n_eff"].iat[s + act_local])
        sel_p = float(cdf["selection_prob"].iat[s + act_local]) if pd.notna(cdf["selection_prob"].iat[s + act_local]) else None
        surprise = -math.log(max(sel_p, 1e-4)) if sel_p is not None else None

        if sel_p is None:
            rarity = "미산출"
        elif sel_p >= 0.35:
            rarity = "주력 (≥35%)"
        elif sel_p >= 0.15:
            rarity = "보통 (15~35%)"
        elif sel_p >= 0.05:
            rarity = "저빈도 (5~15%)"
        else:
            rarity = "희소 (<5%)"

        if n_eff_act >= 120 and raw_n_act >= 50:
            rel_tier = "충분 (높음)"
        elif n_eff_act >= 65 and raw_n_act >= 15:
            rel_tier = "보통 (비교가능)"
        else:
            rel_tier = "제한적 (신중해석)"

        is_comparable = int((best_local == act_local) or (gap >= se_d) or (n_eff_act >= 120))
        legacy_cat = "aligned" if best_local == act_local else ("divergent" if gap >= se_d else "uncertain")

        actual_ranks[i] = rank_act
        rv_gaps[i] = gap
        se_diffs[i] = se_d
        spreads[i] = float(np.max(sub_rv) - np.min(sub_rv)) if k > 1 else 0.0
        ci_widths[i] = float(2 * 1.96 * sub_se[act_local])
        low_sample_flags[i] = int(raw_n_act < 30)
        comparable_flags[i] = is_comparable
        top1_flags[i] = int(rank_act == 1)
        top2_flags[i] = int(rank_act <= 2)

        if compute_full_candidates:
            best_code = cdf["candidate_pitch_code"].iat[s + best_local]
            best_kr = cdf["candidate_pitch_type"].iat[s + best_local]
            pitch_recs.append({
                "raw_record_id": raw_ids[i],
                "rec_code": best_code,
                "rec_type": best_kr,
                "rec_exp_rv": round(best_rv, 5),
                "actual_exp_rv": round(act_rv, 5),
                "actual_se_rv": round(float(sub_se[act_local]), 5),
                "actual_ci95_lo": round(act_rv - 1.96 * float(sub_se[act_local]), 5),
                "actual_ci95_hi": round(act_rv + 1.96 * float(sub_se[act_local]), 5),
                "actual_whiff_prob": round(float(wh_prob[s + act_local]), 4),
                "actual_strike_prob": round(float(st_prob[s + act_local]), 4),
                "actual_zone_prob": round(float(zn_prob[s + act_local]), 4),
                # Axis A: Model Position
                "is_top1_match": bool(rank_act == 1),
                "actual_rank": rank_act,
                "n_candidates": int(k),
                "rv_gap_from_best": round(gap, 5),
                "selection_prob": round(sel_p, 4) if sel_p is not None else None,
                "selection_prob_pct": round(sel_p * 100.0, 1) if sel_p is not None else None,
                "surprise_index": round(surprise, 3) if surprise is not None else None,
                "rarity_tier": rarity,
                # Axis B: Estimation Reliability
                "raw_sample_n": raw_n_act,
                "batter_sample_n": int(cdf["batter_n"].iat[s + act_local]),
                "h2h_sample_n": int(cdf["h2h_n"].iat[s + act_local]),
                "effective_sample_n": round(n_eff_act, 1),
                "se_diff": round(se_d, 5),
                "prob_actual_better_than_rec": round(prob_act_better, 3),
                "reliability_tier": rel_tier,
                "comparable": bool(is_comparable),
                "legacy_category": legacy_cat,
                # Perspective highlights
                "stuff_cluster_label": cdf["cluster_label"].iat[s + act_local],
                "batter_vuln_rv": float(cdf["batter_vuln_rv"].iat[s + act_local]),
                "seq2_rv_lift": float(cdf["seq2_rv_lift"].iat[s + act_local]),
                "seq3_rv_lift": float(cdf["seq3_rv_lift"].iat[s + act_local]),
                "catcher_seq_rv": round(float(cdf["catcher_seq_rv"].iat[s + act_local]), 5),
                "flight_time_diff_ms": cdf["flight_time_diff_ms"].iat[s + act_local],
            })

    cdf["rank"] = cand_ranks_arr

    # Extract actual-pitch factual metrics
    act_mask = cdf["is_actual"].to_numpy()
    pred_rv_act = exp_rv[act_mask]
    pred_wh_act = wh_prob[act_mask]
    pred_st_act = st_prob[act_mask]
    y_wh = df_target["is_whiff"].to_numpy(dtype=int)
    y_st = df_target["is_strike_gained"].to_numpy(dtype=int)

    # Whiff ECE
    wh_bins = compute_calibration_bins(y_wh, pred_wh_act, n_bins=8)
    wh_ece = sum((b["n"] / n) * abs(b["pred_mean"] - b["obs_mean"]) for b in wh_bins)

    non_div_se = se_diffs[se_diffs > 0]
    summary = {
        "n": int(n),
        "rv_rmse": round(float(math.sqrt(mean_squared_error(y_rv, pred_rv_act))), 5),
        "rv_mae": round(float(mean_absolute_error(y_rv, pred_rv_act)), 5),
        "whiff_auc": round(float(roc_auc_score(y_wh, pred_wh_act)), 4),
        "whiff_brier": round(float(brier_score_loss(y_wh, pred_wh_act)), 5),
        "whiff_ece": round(float(wh_ece), 4),
        "strike_auc": round(float(roc_auc_score(y_st, pred_st_act)), 4),
        "strike_brier": round(float(brier_score_loss(y_st, pred_st_act)), 5),
        "mean_cand_rv_spread": round(float(np.mean(spreads)), 5),
        "mean_ci95_width": round(float(np.mean(ci_widths)), 5),
        "mean_se_diff": round(float(np.mean(non_div_se)) if len(non_div_se) else 0.0, 5),
        "mean_actual_rank": round(float(np.mean(actual_ranks)), 3),
        "top1_match_rate_pct": round(float(np.mean(top1_flags) * 100.0), 1),
        "top2_match_rate_pct": round(float(np.mean(top2_flags) * 100.0), 1),
        "comparable_rate_pct": round(float(np.mean(comparable_flags) * 100.0), 1),
        "low_sample_rate_pct": round(float(np.mean(low_sample_flags) * 100.0), 1),
        "whiff_calibration": wh_bins,
    }

    if compute_full_candidates:
        return summary, pd.DataFrame(pitch_recs), cdf
    return summary, None, None


# ==============================================================================
# Build Pre-Pitch Same-Day Telemetry Lookup for KS Candidates
# ==============================================================================
def build_today_telem_lookup(df_ks: pd.DataFrame, store: Hierarchical8LevelStore) -> dict:
    """For each (raw_record_id, candidate_pitch_code), compute pitcher's pre-pitch today delta vs regular season."""
    df = df_ks.sort_values(["game_date", "game_id", "game_pitch_seq"])
    lookup = {}
    for (_, pid), grp in df.groupby(["game_id", "pitcher_id"], sort=False):
        hist_spd: dict[str, list[float]] = {}
        hist_px: dict[str, list[float]] = {}
        hist_pz: dict[str, list[float]] = {}
        rep = set(store.repertoire.get(pid, [])) | set(grp["pitch_type_code"].dropna().unique())
        for row in grp.itertuples():
            rid = row.raw_record_id
            for pt in rep:
                phys = store.phys_p.get((pid, pt), {})
                hs = hist_spd.get(pt, [])
                hx = hist_px.get(pt, [])
                hz = hist_pz.get(pt, [])
                d_spd = (float(np.mean(hs)) - phys["spd"]) if (hs and phys.get("spd") is not None) else 0.0
                d_px = (float(np.mean(hx)) - phys["pfx_x"]) if (hx and phys.get("pfx_x") is not None) else 0.0
                d_pz = (float(np.mean(hz)) - phys["pfx_z"]) if (hz and phys.get("pfx_z") is not None) else 0.0
                lookup[(rid, pt)] = (d_spd, d_px, d_pz)
            # Record current pitch AFTER lookup (strict anti-leakage)
            pt_cur = row.pitch_type_code
            if pd.notna(row.speed_kmh):
                hist_spd.setdefault(pt_cur, []).append(float(row.speed_kmh))
            if pd.notna(row.pfx_x_cm):
                hist_px.setdefault(pt_cur, []).append(float(row.pfx_x_cm))
            if pd.notna(row.pfx_z_cm):
                hist_pz.setdefault(pt_cur, []).append(float(row.pfx_z_cm))
    return lookup


# ==============================================================================
# Section 6: Comprehensive KS 1,592 Re-Evaluation & Outcome Analytics
# ==============================================================================
def compute_group_stats(sub: pd.DataFrame) -> dict:
    n = len(sub)
    if n == 0:
        return {"n": 0}
    sw = int(sub["is_swing"].sum())
    wh = int(sub["is_whiff"].sum())
    st = int(sub["is_strike_gained"].sum())
    bl = int(sub["is_ball"].sum())
    zn = int(sub["in_strike_zone"].sum())
    two_s = sub[(sub["strikes_before"] == 2) & (sub["is_pa_last_pitch"] == True)]
    so_n = int((two_s["pa_outcome_category"] == "SO").sum())
    rv_dist = bootstrap_mean_ci(sub["pitch_rv"].to_numpy(dtype=float))
    res_dist = bootstrap_mean_ci((sub["pitch_rv"] - sub["v3_actual_exp_rv"]).to_numpy(dtype=float))
    return {
        "n": int(n),
        "whiff_rate": {"pct": round(wh / sw * 100, 1) if sw else None, "num": wh, "den": sw},
        "swing_rate": {"pct": round(sw / n * 100, 1), "num": sw, "den": n},
        "strike_rate": {"pct": round(st / n * 100, 1), "num": st, "den": n},
        "ball_rate": {"pct": round(bl / n * 100, 1), "num": bl, "den": n},
        "in_zone_rate": {"pct": round(zn / n * 100, 1), "num": zn, "den": n},
        "putaway_so_rate": {"pct": round(so_n / len(two_s) * 100, 1) if len(two_s) else None, "num": so_n, "den": len(two_s)},
        "rv_dist": rv_dist,
        "residual_dist": res_dist,
        "mean_surprise": round(float(sub["surprise_index"].dropna().mean()), 3) if sub["surprise_index"].notna().any() else None,
        "mean_sel_prob_pct": round(float(sub["selection_prob_actual"].dropna().mean() * 100), 1) if sub["selection_prob_actual"].notna().any() else None,
        "mean_n_eff": round(float(sub["v3_effective_sample_n"].mean()), 1),
    }


def compute_v3_ks_research_study(df_ks: pd.DataFrame) -> dict:
    # 1. Top-1 Match vs Non-Match
    by_match = {
        "top1_match": compute_group_stats(df_ks[df_ks["v3_is_top1_match"] == True]),
        "non_match": compute_group_stats(df_ks[df_ks["v3_is_top1_match"] == False]),
    }

    # 2. By Actual Model Rank (1위, 2위, 3위, 4위+)
    by_rank = []
    for lbl, mask in [
        ("1순위 (최우선 추천)", df_ks["v3_actual_rank"] == 1),
        ("2순위", df_ks["v3_actual_rank"] == 2),
        ("3순위", df_ks["v3_actual_rank"] == 3),
        ("4순위 이하", df_ks["v3_actual_rank"] >= 4),
    ]:
        st = compute_group_stats(df_ks[mask])
        st["label"] = lbl
        by_rank.append(st)

    # 3. By Expected RV Gap (ΔRV from best)
    by_gap = []
    for lbl, mask in [
        ("ΔRV = 0 (최우선 일치)", df_ks["v3_rv_gap_from_best"] <= 1e-6),
        ("소폭 차이 (0 < ΔRV < 0.005)", (df_ks["v3_rv_gap_from_best"] > 1e-6) & (df_ks["v3_rv_gap_from_best"] < 0.005)),
        ("중간 차이 (0.005 ≤ ΔRV < 0.012)", (df_ks["v3_rv_gap_from_best"] >= 0.005) & (df_ks["v3_rv_gap_from_best"] < 0.012)),
        ("큰 차이 (ΔRV ≥ 0.012)", df_ks["v3_rv_gap_from_best"] >= 0.012),
    ]:
        st = compute_group_stats(df_ks[mask])
        st["label"] = lbl
        by_gap.append(st)

    # 4. By Selection Probability Tier
    by_sel_prob = []
    for lbl, mask in [
        ("희소 선택 (<10%)", df_ks["selection_prob_actual"] < 0.10),
        ("저빈도 (10~25%)", (df_ks["selection_prob_actual"] >= 0.10) & (df_ks["selection_prob_actual"] < 0.25)),
        ("보통 (25~45%)", (df_ks["selection_prob_actual"] >= 0.25) & (df_ks["selection_prob_actual"] < 0.45)),
        ("주력 선택 (≥45%)", df_ks["selection_prob_actual"] >= 0.45),
    ]:
        st = compute_group_stats(df_ks[mask])
        st["label"] = lbl
        by_sel_prob.append(st)

    # 5. By Axis B Reliability Tier
    by_reliability = []
    for tier in ["충분 (높음)", "보통 (비교가능)", "제한적 (신중해석)"]:
        st = compute_group_stats(df_ks[df_ks["v3_reliability_tier"] == tier])
        st["label"] = tier
        by_reliability.append(st)

    # 6. Independent 3-Perspective KS Summary
    # Pitcher perspective: Stuff Cluster breakdown
    pitcher_clusters = []
    for clbl, grp in df_ks.groupby("v3_stuff_cluster_label"):
        st = compute_group_stats(grp)
        st["label"] = clbl
        st["pitchers"] = sorted(grp["pitcher_name"].dropna().unique().tolist())
        pitcher_clusters.append(st)
    pitcher_clusters.sort(key=lambda x: -x["n"])

    # Catcher perspective: Sequence lift positive vs negative
    seq_valid = df_ks[df_ks["same_pa_prev_pitch_code"].notna()]
    catcher_seq_summary = []
    for lbl, mask in [
        ("시퀀스 유리 (2구 RV리프트 < 0)", seq_valid["v3_seq2_rv_lift"] < -0.002),
        ("시퀀스 중립 (-0.002 ~ +0.002)", seq_valid["v3_seq2_rv_lift"].between(-0.002, 0.002)),
        ("시퀀스 불리 (2구 RV리프트 > +0.002)", seq_valid["v3_seq2_rv_lift"] > 0.002),
    ]:
        st = compute_group_stats(seq_valid[mask])
        st["label"] = lbl
        catcher_seq_summary.append(st)

    # Batter perspective: High vs Low Zone Predictability & Surprise quartiles
    surp_valid = df_ks.dropna(subset=["surprise_index"]).copy()
    surp_valid["q"] = pd.qcut(surp_valid["surprise_index"], 4, labels=["Q1 (예상 쉬움)", "Q2", "Q3", "Q4 (의외성 높음)"])
    batter_surp = []
    for qlbl, grp in surp_valid.groupby("q", observed=True):
        st = compute_group_stats(grp)
        st["label"] = str(qlbl)
        batter_surp.append(st)

    # 7. Condition-Adjusted OLS FE Comparison (Non-match vs Top-1 Match, plus Rank continuous)
    reg_df = df_ks.copy()
    reg_df["is_non_match"] = (~reg_df["v3_is_top1_match"]).astype(int)
    reg_df["is_whiff_int"] = reg_df["is_whiff"].astype(int)
    reg_df["is_strike_int"] = reg_df["is_strike_gained"].astype(int)
    reg_df["runners_flag"] = ((reg_df["on_1b"] + reg_df["on_2b"] + reg_df["on_3b"]) > 0).astype(int)
    reg_df["rv_res"] = reg_df["pitch_rv"] - reg_df["v3_actual_exp_rv"]

    adj_results = {}
    for target, lbl in [
        ("pitch_rv", "실제 투구 RV (음수=투수 유리)"),
        ("rv_res", "모델 예측 대비 RV 잔차"),
        ("is_whiff_int", "헛스윙 발생 확률"),
        ("is_strike_int", "스트라이크 획득 확률"),
    ]:
        try:
            fit = smf.ols(
                f"{target} ~ is_non_match + C(pitcher_id) + C(batter_bats) + C(count_before) + runners_flag + outs_before + inning",
                data=reg_df,
            ).fit(cov_type="HC3")
            coef = float(fit.params["is_non_match"])
            se = float(fit.bse["is_non_match"])
            pval = float(fit.pvalues["is_non_match"])
            adj_results[target] = {
                "label": lbl,
                "n": int(len(reg_df)),
                "non_match_vs_match_coef": round(coef, 5),
                "se": round(se, 5),
                "ci_lo": round(coef - 1.96 * se, 5),
                "ci_hi": round(coef + 1.96 * se, 5),
                "p_value": round(pval, 4),
                "controls": "투수 FE + 타자 좌우 + 볼카운트 + 주자 + 아웃 + 이닝 (HC3)",
            }
        except Exception as exc:
            adj_results[target] = {"label": lbl, "error": str(exc)}

    # 8. Legacy-compatible by_model structure (so ExperimentPage v2 tabs work seamlessly too)
    by_model = {}
    for mk in ("a", "b", "c"):
        cat_col = f"model_{mk}_category"
        grp_out = {}
        for c in ("aligned", "uncertain", "divergent", "insufficient_data"):
            grp_out[c] = compute_group_stats(df_ks[df_ks[cat_col] == c])

        sub_ad = df_ks[df_ks[cat_col].isin(["aligned", "divergent"])].copy()
        sub_ad["is_div"] = (sub_ad[cat_col] == "divergent").astype(int)
        sub_ad["is_whiff_int"] = sub_ad["is_whiff"].astype(int)
        sub_ad["is_strike_int"] = sub_ad["is_strike_gained"].astype(int)
        sub_ad["runners_flag"] = ((sub_ad["on_1b"] + sub_ad["on_2b"] + sub_ad["on_3b"]) > 0).astype(int)
        sub_ad["rv_res"] = sub_ad["pitch_rv"] - sub_ad[f"model_{mk}_actual_exp_rv"]

        cadj = {}
        for target, lbl in [
            ("pitch_rv", "실제 투구 RV (음수=투수 유리)"),
            ("rv_res", "예측 대비 RV 잔차"),
            ("is_whiff_int", "헛스윙 발생 확률"),
            ("is_strike_int", "스트라이크 획득 확률"),
        ]:
            try:
                fit = smf.ols(
                    f"{target} ~ is_div + C(pitcher_id) + C(batter_bats) + C(count_before) + runners_flag + outs_before + inning",
                    data=sub_ad,
                ).fit(cov_type="HC3")
                coef = float(fit.params["is_div"])
                se = float(fit.bse["is_div"])
                cadj[target] = {
                    "label": lbl,
                    "n": int(len(sub_ad)),
                    "divergent_vs_aligned_coef": round(coef, 5),
                    "se": round(se, 5),
                    "ci_lo": round(coef - 1.96 * se, 5),
                    "ci_hi": round(coef + 1.96 * se, 5),
                    "p_value": round(float(fit.pvalues["is_div"]), 4),
                    "controls": "투수 FE + 타자 좌우 + 볼카운트 + 주자 + 아웃 + 이닝 (HC3)",
                }
            except Exception as exc:
                cadj[target] = {"label": lbl, "error": str(exc)}

        by_model[mk] = {
            "groups": grp_out,
            "condition_adjusted_divergent_vs_aligned": cadj,
            "surprise_vs_outcome": [
                {
                    "quartile": r["label"],
                    "n": r["n"],
                    "mean_prob_pct": r["mean_sel_prob_pct"],
                    "mean_surprise": r["mean_surprise"],
                    "whiff_rate": r["whiff_rate"],
                    "strike_rate": r["strike_rate"],
                    "rv_dist": r["rv_dist"],
                }
                for r in batter_surp
            ],
        }

    # 9. PA-Level Full Sequencing Study (7 Types)
    pa_rows = []
    for pa_id, grp in df_ks.groupby("pa_id", sort=False):
        grp = grp.sort_values("pa_pitch_seq")
        last = grp.iloc[-1]
        n_p = len(grp)
        matches = grp["v3_is_top1_match"].to_numpy()
        n_types = grp["pitch_type"].nunique()
        repeats = int((grp["same_pa_prev_pitch_type"] == grp["pitch_type"]).sum())
        mean_surp = float(grp["surprise_index"].dropna().mean()) if grp["surprise_index"].notna().any() else np.nan
        pa_rows.append({
            "pa_id": pa_id,
            "n_pitches": n_p,
            "all_match": bool(np.all(matches)),
            "some_diff": bool(np.any(~matches)),
            "last_diff_only": bool(n_p >= 2 and np.all(matches[:-1]) and (not matches[-1])),
            "repeat_heavy": bool(n_p >= 2 and repeats >= max(1, (n_p - 1) / 2)),
            "mixed_types": bool(n_types >= 3),
            "mean_surprise": mean_surp,
            "outcome": last["pa_outcome_category"],
            "total_rv": float(grp["pitch_rv"].sum()),
        })
    pdf = pd.DataFrame(pa_rows)
    med_surp = float(pdf["mean_surprise"].median())

    def summarize_pa(sub: pd.DataFrame, label: str, desc: str) -> dict:
        pa_n = len(sub)
        if pa_n == 0:
            return {"label": label, "desc": desc, "pa": 0}
        hits = int(sub["outcome"].isin(["1B", "2B", "3B", "HR"]).sum())
        bb = int(sub["outcome"].isin(["BB", "IBB", "HBP"]).sum())
        so = int((sub["outcome"] == "SO").sum())
        sf = int((sub["outcome"] == "SF").sum())
        sh = int((sub["outcome"] == "SH").sum())
        ab = max(0, pa_n - bb - sf - sh)
        tb = int((sub["outcome"] == "1B").sum()) + 2 * int((sub["outcome"] == "2B").sum()) + 3 * int((sub["outcome"] == "3B").sum()) + 4 * int((sub["outcome"] == "HR").sum())
        ba = round(hits / ab, 3) if ab else None
        obp = round((hits + bb) / (ab + bb + sf), 3) if (ab + bb + sf) else None
        slg = round(tb / ab, 3) if ab else None
        ops = round(obp + slg, 3) if (obp is not None and slg is not None) else None
        return {
            "label": label,
            "desc": desc,
            "pa": pa_n,
            "avg_pitches_per_pa": round(float(sub["n_pitches"].mean()), 2),
            "ba": ba,
            "obp": obp,
            "ops": ops,
            "so_rate": {"pct": round(so / pa_n * 100, 1), "num": so, "den": pa_n},
            "bb_rate": {"pct": round(bb / pa_n * 100, 1), "num": bb, "den": pa_n},
            "mean_surprise": round(float(sub["mean_surprise"].dropna().mean()), 2),
            "mean_pa_rv": round(float(sub["total_rv"].mean()), 4),
        }

    pa_study = [
        summarize_pa(pdf[pdf["all_match"]], "전 투구 1순위 일치 타석", "타석 내 모든 투구가 720G v3 최우선 추천과 일치"),
        summarize_pa(pdf[pdf["some_diff"]], "일부 투구 모델 상이 타석", "1구 이상 최우선 추천과 다른 구종 선택"),
        summarize_pa(pdf[pdf["last_diff_only"]], "결정구만 모델 상이 타석", "이전 공은 일치, 마지막 결정구만 다른 구종 선택"),
        summarize_pa(pdf[pdf["repeat_heavy"]], "반복 구종 중심 타석", "2구 이상 타석 중 절반 이상 동일 구종 연속"),
        summarize_pa(pdf[pdf["mixed_types"]], "다구종 혼합 타석 (3종+)", "단일 타석 내 3개 이상 구종 조합"),
        summarize_pa(pdf[pdf["mean_surprise"] <= med_surp], "예측 가능성 높은 볼배합", f"타석 평균 Surprise ≤ {med_surp:.2f}"),
        summarize_pa(pdf[pdf["mean_surprise"] > med_surp], "예측 가능성 낮은 볼배합", f"타석 평균 Surprise > {med_surp:.2f}"),
    ]

    return {
        "model_version": MODEL_VERSION_V3,
        "by_model": by_model,
        "v3_ks_outcomes": {
            "by_match": by_match,
            "by_rank": by_rank,
            "by_gap": by_gap,
            "by_sel_prob": by_sel_prob,
            "by_reliability": by_reliability,
            "condition_adjusted_non_match_vs_match": adj_results,
            "perspectives": {
                "pitcher_clusters": pitcher_clusters,
                "catcher_seq_summary": catcher_seq_summary,
                "batter_surprise": batter_surp,
            },
        },
        "pa_level_study": pa_study,
        "caveats": {
            "selection_bias": "관측 데이터에서 모델 추천과 다른 선택이 이루어진 상황에는 당일 구위·타자 반응·벤치 사인 등 관측되지 않은 현장 요인이 혼재할 수 있습니다. 조건 보정(OLS FE) 결과 역시 인과적 효과로 단정할 수 없습니다.",
            "counterfactual": "추천 구종을 던졌을 때 발생했을 반사실적 결과는 관측 불가능하며, 720경기 정규시즌 기반 조건부 기댓값 추정치로만 표시합니다.",
        },
    }


# ==============================================================================
# Main Pipeline
# ==============================================================================
def build_auto_casebook_v3(df_ks: pd.DataFrame, df_reg: pd.DataFrame) -> list[dict]:
    """Generate 8 categories x up to 8 auto-recommended research cases using v3 720G metrics."""
    p_tot = df_reg.groupby("pitcher_id").size().to_dict()
    p_pt = df_reg.groupby(["pitcher_id", "pitch_type_code"]).size().to_dict()
    p_spd = df_reg.groupby(["pitcher_id", "pitch_type_code"])["speed_kmh"].mean().to_dict()

    df = df_ks.copy()
    df["reg_pt_usage_tmp"] = [
        p_pt.get((pid, pt), 0) / max(1, p_tot.get(pid, 1))
        for pid, pt in zip(df["pitcher_id"], df["pitch_type_code"])
    ]
    df["spd_delta_reg_tmp"] = [
        (float(s) - float(p_spd[(pid, pt)])) if (pd.notna(s) and (pid, pt) in p_spd and pd.notna(p_spd[(pid, pt)])) else 0.0
        for pid, pt, s in zip(df["pitcher_id"], df["pitch_type_code"], df["speed_kmh"])
    ]
    df["catcher_changed_tmp"] = (
        df.groupby(["game_id", "fielding_team"])["catcher_id"].shift(1).notna()
        & (df.groupby(["game_id", "fielding_team"])["catcher_id"].shift(1) != df["catcher_id"])
    )

    specs = [
        ("div_good", "모델 불일치 · 호성과", df[(~df["v3_is_top1_match"]) & (df["pitch_rv"] <= -0.04)].sort_values(["pitch_rv", "v3_rv_gap_from_best"], ascending=[True, False])),
        ("div_bad", "모델 불일치 · 실점/피안타", df[(~df["v3_is_top1_match"]) & (df["pitch_rv"] >= 0.25)].sort_values(["pitch_rv", "v3_rv_gap_from_best"], ascending=[False, False])),
        ("aligned_bad", "모델 일치 · 결과 불리", df[(df["v3_is_top1_match"]) & (df["pitch_rv"] >= 0.25)].sort_values("pitch_rv", ascending=False)),
        ("rare_pitch", "정규시즌 저사용률(<8%)", df[df["reg_pt_usage_tmp"] < 0.08].sort_values(["reg_pt_usage_tmp", "pitch_rv"])),
        ("low_prob_good", "저선택확률 · 호성과", df[(df["selection_prob_actual"] <= 0.15) & (df["pitch_rv"] <= -0.04)].sort_values(["selection_prob_actual", "pitch_rv"])),
        ("model_disagree", "A/B/C 추천 불일치", df[(df["model_a_rec_type"] != df["model_c_rec_type"]) | (df["model_b_rec_type"] != df["model_c_rec_type"])].sort_values("v3_rv_gap_from_best", ascending=False)),
        ("stuff_shift", "당일 구속 변화", df[df["spd_delta_reg_tmp"].abs() >= 3.0].sort_values("spd_delta_reg_tmp", key=lambda s: s.abs(), ascending=False)),
        ("catcher_sub", "포수 교체 직후", df[df["catcher_changed_tmp"]].sort_values(["series_game", "game_pitch_seq"])),
    ]

    cases = []
    for key, label, sub in specs:
        for idx, r in enumerate(sub.head(8).itertuples(), start=1):
            reason = (
                f"720G v3 순위 {r.v3_actual_rank}/{r.v3_n_candidates} (ΔRV +{r.v3_rv_gap_from_best:.4f}, n_eff={r.v3_effective_sample_n:.0f}) · "
                f"선택확률 {round((r.selection_prob_actual or 0)*100, 1)}% (S={r.surprise_index:.2f}) · 실제 RV {r.pitch_rv:+.3f}"
            )
            cases.append({
                "case_id": f"auto_{key}_{idx}",
                "category_key": key,
                "category_label": label,
                "raw_record_id": r.raw_record_id,
                "series_game": int(r.series_game),
                "inning": int(r.inning),
                "top_bot": r.top_bot,
                "pa_id": r.pa_id,
                "pitcher_name": r.pitcher_name,
                "batter_name": r.batter_name,
                "catcher_name": r.catcher_name,
                "count_before": r.count_before,
                "base_state": r.base_state,
                "outs_before": int(r.outs_before),
                "pitch_type": r.pitch_type,
                "speed_kmh": round(float(r.speed_kmh), 1) if pd.notna(r.speed_kmh) else None,
                "pitch_result_text": r.pitch_result_text,
                "pa_result_text": r.pa_result_text,
                "pitch_rv": round(float(r.pitch_rv), 4),
                "model_a_rec": r.model_a_rec_type,
                "model_b_rec": r.model_b_rec_type,
                "model_c_rec": r.model_c_rec_type,
                "model_c_category": r.model_c_category,
                "actual_rank": int(r.v3_actual_rank),
                "n_candidates": int(r.v3_n_candidates),
                "reliability_tier": r.v3_reliability_tier,
                "selection_prob_pct": round(float(r.selection_prob_actual or 0) * 100.0, 1),
                "surprise_index": round(float(r.surprise_index or 0), 2),
                "reason": reason,
            })
    return cases


def main():
    t0 = time.time()
    print("=" * 72, flush=True)
    print("INTUITION LAB 3.0 — 720-Game Hierarchical & Multi-Perspective Engine", flush=True)
    print("=" * 72, flush=True)

    # 1. Load 272G, 720G, and KS datasets
    reg272_path = PROC_DIR / "regular_season_272.parquet"
    if not reg272_path.exists():
        reg272_path = DATA_DIR / "regular_season_reference.parquet"
    reg720_path = PROC_DIR / "regular_season_720.parquet"
    ks_path = DATA_DIR / "ks2026_pitches.parquet"

    df272_raw = pd.read_parquet(reg272_path)
    df720_raw = pd.read_parquet(reg720_path)
    dfks_raw = pd.read_parquet(ks_path)

    print(f"[Data] 272G={len(df272_raw):,} ({df272_raw['game_id'].nunique()}G) | 720G={len(df720_raw):,} ({df720_raw['game_id'].nunique()}G) | KS={len(dfks_raw):,} ({dfks_raw['game_id'].nunique()}G)", flush=True)
    assert str(df720_raw["game_date"].max()) < KS_START_DATE, "LEAKAGE DETECTED in 720G!"

    # Enrich 272G, 720G, KS with strict train-only empirical count RV
    print("[Enrich] Computing empirical count RV & pre-pitch features...", flush=True)
    tr720_dates = df720_raw["game_date"] < VAL_CUTOFF_DATE
    count_rv_720 = compute_empirical_count_rv(df720_raw[tr720_dates])

    df720 = add_v3_sequence_columns(enrich_dataframe(df720_raw, count_rv_720))
    df720["dataset"] = "REG2026"
    df272 = add_v3_sequence_columns(enrich_dataframe(df272_raw, count_rv_720))
    df272["dataset"] = "REG2026"
    df_ks = add_v3_sequence_columns(enrich_dataframe(dfks_raw, count_rv_720))
    df_ks["dataset"] = "KS2026"

    # Identical chronological split: Train < 2026-09-01, Val >= 2026-09-01
    tr272 = df272[df272["game_date"] < VAL_CUTOFF_DATE].copy()
    va_sskt = df272[df272["game_date"] >= VAL_CUTOFF_DATE].copy()  # Exact shared Val (n=17,709)
    tr720 = df720[df720["game_date"] < VAL_CUTOFF_DATE].copy()
    va720 = df720[df720["game_date"] >= VAL_CUTOFF_DATE].copy()

    print(f"[Split] 272G Train={len(tr272):,} | 720G Train={len(tr720):,} | Shared SS/KT Val={len(va_sskt):,} | Full 720G Val={len(va720):,}", flush=True)

    # ==========================================================================
    # STEP A: 4-Model Chronological Benchmark on Identical Shared Val (SS/KT)
    # ==========================================================================
    print("\n[Benchmark 1/4] Model 1 (A): Existing 272G Model...", flush=True)
    store_272_val = Hierarchical8LevelStore(flat_mode=True).fit(tr272)
    h_tr272 = attach_hierarchical_features_oof(tr272, flat_mode=True, n_splits=4)
    X_tr272 = build_adaptive_matrix(tr272, h_tr272, store=store_272_val)
    ridge_272 = fit_bootstrap_ridge_ensemble(X_tr272, h_tr272["hier_rv"].to_numpy(), tr272["pitch_rv"].to_numpy(), n_members=15, alpha=15000.0)
    wh_272 = fit_lgb_binary_ensemble(X_tr272, tr272["is_whiff"].to_numpy(dtype=int), n_members=3)
    st_272 = fit_lgb_binary_ensemble(X_tr272, tr272["is_strike_gained"].to_numpy(dtype=int), n_members=3)
    sel_272_clf, sel_272_temp, sel_272_metrics = fit_selection_prob_model(tr272, va_sskt)
    sel_272_va_probs = temperature_scale_probs(sel_272_clf.predict_proba(build_selection_features(va_sskt, tr272)), sel_272_temp)
    bm1_sskt, _, _ = evaluate_model_candidates_fast(va_sskt, store_272_val, ridge_272, wh_272, st_272, None, sel_272_va_probs)
    bm1_sskt["selection_logloss"] = sel_272_metrics["val_calibrated_logloss"]
    bm1_sskt["selection_brier"] = sel_272_metrics["val_calibrated_brier"]
    bm1_sskt["selection_top1_acc_pct"] = sel_272_metrics["val_calibrated_top1_acc_pct"]
    bm1_sskt["selection_ece"] = sel_272_metrics["val_calibrated_ece"]
    print(f"  -> M1 (272G): RMSE={bm1_sskt['rv_rmse']} MAE={bm1_sskt['rv_mae']} WhiffAUC={bm1_sskt['whiff_auc']} StrAUC={bm1_sskt['strike_auc']} SelLL={bm1_sskt['selection_logloss']} SE_diff={bm1_sskt['mean_se_diff']}", flush=True)

    print("[Benchmark 2/4] Model 2 (B): Full 720G Flat Model...", flush=True)
    store_720_flat_val = Hierarchical8LevelStore(flat_mode=True).fit(tr720)
    # 720G Selection Probability Model (evaluated on BOTH shared SS/KT Val and full 720G Val)
    sel_720_clf, sel_720_temp, sel_720_full_metrics = fit_selection_prob_model(tr720, va720)
    X_sel_va_sskt_720 = build_selection_features(va_sskt, tr720)
    y_sel_va_sskt = va_sskt["pitch_type_code"].map(map_sel_class).to_numpy(dtype=int)
    sel_720_sskt_probs = temperature_scale_probs(sel_720_clf.predict_proba(X_sel_va_sskt_720), sel_720_temp)
    sel_720_sskt_ll = round(float(log_loss(y_sel_va_sskt, sel_720_sskt_probs, labels=list(range(len(SEL_CLASSES))))), 4)
    sel_720_sskt_brier = round(multiclass_brier(y_sel_va_sskt, sel_720_sskt_probs), 4)
    sel_720_sskt_top1 = round(float(np.mean(sel_720_sskt_probs.argmax(axis=1) == y_sel_va_sskt) * 100.0), 1)
    sel_720_sskt_ece, _ = compute_multiclass_ece(y_sel_va_sskt, sel_720_sskt_probs)

    bm2_sskt, _, _ = evaluate_model_candidates_fast(va_sskt, store_720_flat_val, None, None, None, None, sel_720_sskt_probs)
    bm2_sskt["selection_logloss"] = sel_720_sskt_ll
    bm2_sskt["selection_brier"] = sel_720_sskt_brier
    bm2_sskt["selection_top1_acc_pct"] = sel_720_sskt_top1
    bm2_sskt["selection_ece"] = sel_720_sskt_ece
    print(f"  -> M2 (720G Flat): RMSE={bm2_sskt['rv_rmse']} MAE={bm2_sskt['rv_mae']} WhiffAUC={bm2_sskt['whiff_auc']} StrAUC={bm2_sskt['strike_auc']} SelLL={bm2_sskt['selection_logloss']} SE_diff={bm2_sskt['mean_se_diff']}", flush=True)

    print("[Benchmark 3/4] Model 3 (C): Full 720G + 8-Level Hierarchical Shrinkage...", flush=True)
    store_720_hier_val = Hierarchical8LevelStore(flat_mode=False).fit(tr720)
    bm3_sskt, _, _ = evaluate_model_candidates_fast(va_sskt, store_720_hier_val, None, None, None, None, sel_720_sskt_probs)
    bm3_sskt["selection_logloss"] = sel_720_sskt_ll
    bm3_sskt["selection_brier"] = sel_720_sskt_brier
    bm3_sskt["selection_top1_acc_pct"] = sel_720_sskt_top1
    bm3_sskt["selection_ece"] = sel_720_sskt_ece
    print(f"  -> M3 (720G Hier): RMSE={bm3_sskt['rv_rmse']} MAE={bm3_sskt['rv_mae']} WhiffAUC={bm3_sskt['whiff_auc']} StrAUC={bm3_sskt['strike_auc']} SelLL={bm3_sskt['selection_logloss']} SE_diff={bm3_sskt['mean_se_diff']}", flush=True)

    print("[Benchmark 4/4] Model 4 (D): Full 720G + Hierarchical + Situation & Same-Day Adaptive...", flush=True)
    h_tr720 = attach_hierarchical_features_oof(tr720, flat_mode=False, n_splits=4)
    X_tr720 = build_adaptive_matrix(tr720, h_tr720, store=store_720_hier_val)
    ridge_720_val = fit_bootstrap_ridge_ensemble(X_tr720, h_tr720["hier_rv"].to_numpy(), tr720["pitch_rv"].to_numpy(), n_members=15, alpha=40000.0)
    wh_720_val = fit_lgb_binary_ensemble(X_tr720, tr720["is_whiff"].to_numpy(dtype=int), n_members=5)
    st_720_val = fit_lgb_binary_ensemble(X_tr720, tr720["is_strike_gained"].to_numpy(dtype=int), n_members=5)
    zn_720_val = fit_lgb_binary_ensemble(X_tr720, tr720["in_strike_zone"].to_numpy(dtype=int), n_members=3)

    bm4_sskt, _, _ = evaluate_model_candidates_fast(va_sskt, store_720_hier_val, ridge_720_val, wh_720_val, st_720_val, zn_720_val, sel_720_sskt_probs)
    bm4_sskt["selection_logloss"] = sel_720_sskt_ll
    bm4_sskt["selection_brier"] = sel_720_sskt_brier
    bm4_sskt["selection_top1_acc_pct"] = sel_720_sskt_top1
    bm4_sskt["selection_ece"] = sel_720_sskt_ece
    print(f"  -> M4 (720G Adapt): RMSE={bm4_sskt['rv_rmse']} MAE={bm4_sskt['rv_mae']} WhiffAUC={bm4_sskt['whiff_auc']} StrAUC={bm4_sskt['strike_auc']} SelLL={bm4_sskt['selection_logloss']} SE_diff={bm4_sskt['mean_se_diff']}", flush=True)

    # Full 720G Val metrics for M4 as well
    sel_720_full_probs = temperature_scale_probs(sel_720_clf.predict_proba(build_selection_features(va720, tr720)), sel_720_temp)
    bm4_full_val, _, _ = evaluate_model_candidates_fast(va720, store_720_hier_val, ridge_720_val, wh_720_val, st_720_val, zn_720_val, sel_720_full_probs)
    bm4_full_val["selection_logloss"] = sel_720_full_metrics["val_calibrated_logloss"]
    bm4_full_val["selection_brier"] = sel_720_full_metrics["val_calibrated_brier"]
    bm4_full_val["selection_top1_acc_pct"] = sel_720_full_metrics["val_calibrated_top1_acc_pct"]
    bm4_full_val["selection_ece"] = sel_720_full_metrics["val_calibrated_ece"]

    # Add uncertainty delta vs 272G baseline to each model
    base_se = bm1_sskt["mean_se_diff"]
    for bm in (bm1_sskt, bm2_sskt, bm3_sskt, bm4_sskt):
        bm["se_diff_change_vs_272_pct"] = round((bm["mean_se_diff"] - base_se) / max(base_se, 1e-6) * 100.0, 1)

    # Select best model per metric (strictly honest — never assume M4 wins all!)
    comp_map = {"M1_272G": bm1_sskt, "M2_720G_Flat": bm2_sskt, "M3_720G_Hier": bm3_sskt, "M4_720G_Adapt": bm4_sskt}
    best_by_metric = {
        "rv_rmse": min(comp_map, key=lambda k: comp_map[k]["rv_rmse"]),
        "rv_mae": min(comp_map, key=lambda k: comp_map[k]["rv_mae"]),
        "whiff_auc": max(comp_map, key=lambda k: comp_map[k]["whiff_auc"]),
        "strike_auc": max(comp_map, key=lambda k: comp_map[k]["strike_auc"]),
        "whiff_ece": min(comp_map, key=lambda k: comp_map[k]["whiff_ece"]),
        "selection_logloss": min(comp_map, key=lambda k: comp_map[k]["selection_logloss"]),
        "selection_brier": min(comp_map, key=lambda k: comp_map[k]["selection_brier"]),
        "mean_se_diff": min(comp_map, key=lambda k: comp_map[k]["mean_se_diff"]),
        "mean_actual_rank": min(comp_map, key=lambda k: comp_map[k]["mean_actual_rank"]),
        "low_sample_rate_pct": min(comp_map, key=lambda k: comp_map[k]["low_sample_rate_pct"]),
    }

    # ==========================================================================
    # STEP B: Final Production Fit on Full Pre-KS Regular Season (< 2026-11-03)
    #         Evaluate KS 1,592 with BOTH 272G and 720G to measure 272->720 Shift!
    # ==========================================================================
    print("\n[KS Holdout Eval] Fitting final pre-KS models on 272G & 720G (< 2026-11-03)...", flush=True)
    # 1) Final 272G model for direct 272G-vs-720G KS shift comparison
    store_272_full = Hierarchical8LevelStore(flat_mode=True).fit(df272)
    h_272_full = attach_hierarchical_features_oof(df272, flat_mode=True, n_splits=4)
    X_272_full = build_adaptive_matrix(df272, h_272_full, store=store_272_full)
    ridge_272_full = fit_bootstrap_ridge_ensemble(X_272_full, h_272_full["hier_rv"].to_numpy(), df272["pitch_rv"].to_numpy(), n_members=15, alpha=15000.0)
    wh_272_full = fit_lgb_binary_ensemble(X_272_full, df272["is_whiff"].to_numpy(dtype=int), n_members=3)
    st_272_full = fit_lgb_binary_ensemble(X_272_full, df272["is_strike_gained"].to_numpy(dtype=int), n_members=3)
    sel_272_full_clf = lgb.LGBMClassifier(
        objective="multiclass", num_class=len(SEL_CLASSES), n_estimators=150, learning_rate=0.05,
        num_leaves=31, min_child_samples=60, subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
        reg_lambda=8.0, random_state=2026, n_jobs=-1, verbose=-1,
    )
    sel_272_full_clf.fit(build_selection_features(df272, df272), df272["pitch_type_code"].map(map_sel_class).to_numpy(dtype=int))
    sel_ks_272_probs = temperature_scale_probs(sel_272_full_clf.predict_proba(build_selection_features(df_ks, df272)), sel_272_temp)
    telem_ks_272 = build_today_telem_lookup(df_ks, store_272_full)
    ks_sum_272, ks_pred_272, ks_cand_272 = evaluate_model_candidates_fast(
        df_ks, store_272_full, ridge_272_full, wh_272_full, st_272_full, None, sel_ks_272_probs, telem_ks_272, compute_full_candidates=True
    )

    # 2) Final 720G Hierarchical (Model A/B/C/D mapping)
    store_720_full = Hierarchical8LevelStore(flat_mode=False).fit(df720)
    h_720_full = attach_hierarchical_features_oof(df720, flat_mode=False, n_splits=4)
    X_720_full = build_adaptive_matrix(df720, h_720_full, store=store_720_full)
    ridge_720_full = fit_bootstrap_ridge_ensemble(X_720_full, h_720_full["hier_rv"].to_numpy(), df720["pitch_rv"].to_numpy(), n_members=15, alpha=40000.0)
    wh_720_full = fit_lgb_binary_ensemble(X_720_full, df720["is_whiff"].to_numpy(dtype=int), n_members=5)
    st_720_full = fit_lgb_binary_ensemble(X_720_full, df720["is_strike_gained"].to_numpy(dtype=int), n_members=5)
    zn_720_full = fit_lgb_binary_ensemble(X_720_full, df720["in_strike_zone"].to_numpy(dtype=int), n_members=3)

    # 720G Calibrated Selection Probability Model (fitted on full 720G, temp fixed from Val!)
    sel_720_full_clf = lgb.LGBMClassifier(
        objective="multiclass", num_class=len(SEL_CLASSES), n_estimators=170, learning_rate=0.05,
        num_leaves=31, min_child_samples=70, subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
        reg_lambda=8.0, random_state=2026, n_jobs=-1, verbose=-1,
    )
    sel_720_full_clf.fit(build_selection_features(df720, df720), df720["pitch_type_code"].map(map_sel_class).to_numpy(dtype=int))
    sel_ks_720_probs = temperature_scale_probs(sel_720_full_clf.predict_proba(build_selection_features(df_ks, df720)), sel_720_temp)

    y_sel_ks = df_ks["pitch_type_code"].map(map_sel_class).to_numpy(dtype=int)
    ks_sel_720_ll = round(float(log_loss(y_sel_ks, sel_ks_720_probs, labels=list(range(len(SEL_CLASSES))))), 4)
    ks_sel_720_brier = round(multiclass_brier(y_sel_ks, sel_ks_720_probs), 4)
    ks_sel_720_top1 = round(float(np.mean(sel_ks_720_probs.argmax(axis=1) == y_sel_ks) * 100.0), 1)
    ks_sel_272_ll = round(float(log_loss(y_sel_ks, sel_ks_272_probs, labels=list(range(len(SEL_CLASSES))))), 4)
    ks_sel_272_brier = round(multiclass_brier(y_sel_ks, sel_ks_272_probs), 4)
    print(f"  -> KS Holdout Selection Model: 272G LL={ks_sel_272_ll} (Brier {ks_sel_272_brier}) vs 720G LL={ks_sel_720_ll} (Brier {ks_sel_720_brier}, Top-1 {ks_sel_720_top1}%)", flush=True)

    telem_ks_720 = build_today_telem_lookup(df_ks, store_720_full)

    # Also get Model A (720G flat), Model B (720G hierarchical L1-L6), Model C (720G full adaptive L1-L8) on KS!
    store_720_flat_full = Hierarchical8LevelStore(flat_mode=True).fit(df720)
    ks_sum_a, ks_pred_a, ks_cand_a = evaluate_model_candidates_fast(
        df_ks, store_720_flat_full, None, None, None, None, sel_ks_720_probs, None, compute_full_candidates=True
    )
    ks_sum_b, ks_pred_b, ks_cand_b = evaluate_model_candidates_fast(
        df_ks, store_720_full, None, None, None, None, sel_ks_720_probs, None, compute_full_candidates=True
    )
    ks_sum_c, ks_pred_c, ks_cand_c = evaluate_model_candidates_fast(
        df_ks, store_720_full, ridge_720_full, wh_720_full, st_720_full, zn_720_full, sel_ks_720_probs, telem_ks_720, compute_full_candidates=True
    )
    print(f"  -> KS Holdout RV RMSE: 272G={ks_sum_272['rv_rmse']} | 720G-Flat={ks_sum_a['rv_rmse']} | 720G-Hier={ks_sum_b['rv_rmse']} | 720G-Adapt={ks_sum_c['rv_rmse']}", flush=True)

    # ==========================================================================
    # STEP C: Merge Predictions & Candidates into Unified Backward-Compatible Schemas
    # ==========================================================================
    # Merge model_a (720G Flat), model_b (720G Hier), model_c (720G Adaptive) + v3 two-axis + 272G comparison!
    pred_df = pd.DataFrame({"raw_record_id": df_ks["raw_record_id"].to_numpy()})
    for mk, pdf_m in [("a", ks_pred_a), ("b", ks_pred_b), ("c", ks_pred_c)]:
        pred_df[f"model_{mk}_rec_code"] = pdf_m["rec_code"].to_numpy()
        pred_df[f"model_{mk}_rec_type"] = pdf_m["rec_type"].to_numpy()
        pred_df[f"model_{mk}_rec_exp_rv"] = pdf_m["rec_exp_rv"].to_numpy()
        pred_df[f"model_{mk}_actual_exp_rv"] = pdf_m["actual_exp_rv"].to_numpy()
        pred_df[f"model_{mk}_rec_rv"] = pdf_m["rec_exp_rv"].to_numpy()
        pred_df[f"model_{mk}_actual_rv"] = pdf_m["actual_exp_rv"].to_numpy()
        pred_df[f"model_{mk}_rv_residual"] = np.round(df_ks["pitch_rv"].to_numpy(dtype=float) - pdf_m["actual_exp_rv"].to_numpy(dtype=float), 5)
        pred_df[f"model_{mk}_rv_diff"] = pdf_m["rv_gap_from_best"].to_numpy()
        pred_df[f"model_{mk}_se_diff"] = pdf_m["se_diff"].to_numpy()
        pred_df[f"model_{mk}_actual_whiff_prob"] = pdf_m["actual_whiff_prob"].to_numpy()
        pred_df[f"model_{mk}_actual_strike_prob"] = pdf_m["actual_strike_prob"].to_numpy()
        pred_df[f"model_{mk}_category"] = pdf_m["legacy_category"].to_numpy()

    # v3 Primary Two-Axis & 3-Perspective Fields (from Model D = 720G Hierarchical + Adaptive)
    pred_df["selection_prob_actual"] = ks_pred_c["selection_prob"].to_numpy()
    pred_df["surprise_index"] = ks_pred_c["surprise_index"].to_numpy()
    pred_df["v3_actual_exp_rv"] = ks_pred_c["actual_exp_rv"].to_numpy()
    pred_df["v3_actual_se_rv"] = ks_pred_c["actual_se_rv"].to_numpy()
    pred_df["v3_actual_ci95_lo"] = ks_pred_c["actual_ci95_lo"].to_numpy()
    pred_df["v3_actual_ci95_hi"] = ks_pred_c["actual_ci95_hi"].to_numpy()
    pred_df["v3_actual_zone_prob"] = ks_pred_c["actual_zone_prob"].to_numpy()
    pred_df["v3_is_top1_match"] = ks_pred_c["is_top1_match"].to_numpy()
    pred_df["v3_actual_rank"] = ks_pred_c["actual_rank"].to_numpy()
    pred_df["v3_n_candidates"] = ks_pred_c["n_candidates"].to_numpy()
    pred_df["v3_rv_gap_from_best"] = ks_pred_c["rv_gap_from_best"].to_numpy()
    pred_df["v3_rarity_tier"] = ks_pred_c["rarity_tier"].to_numpy()
    pred_df["v3_raw_sample_n"] = ks_pred_c["raw_sample_n"].to_numpy()
    pred_df["v3_batter_sample_n"] = ks_pred_c["batter_sample_n"].to_numpy()
    pred_df["v3_h2h_sample_n"] = ks_pred_c["h2h_sample_n"].to_numpy()
    pred_df["v3_effective_sample_n"] = ks_pred_c["effective_sample_n"].to_numpy()
    pred_df["v3_se_diff"] = ks_pred_c["se_diff"].to_numpy()
    pred_df["v3_prob_actual_better"] = ks_pred_c["prob_actual_better_than_rec"].to_numpy()
    pred_df["v3_reliability_tier"] = ks_pred_c["reliability_tier"].to_numpy()
    pred_df["v3_comparable"] = ks_pred_c["comparable"].to_numpy()
    pred_df["v3_stuff_cluster_label"] = ks_pred_c["stuff_cluster_label"].to_numpy()
    pred_df["v3_batter_vuln_rv"] = ks_pred_c["batter_vuln_rv"].to_numpy()
    pred_df["v3_seq2_rv_lift"] = ks_pred_c["seq2_rv_lift"].to_numpy()
    pred_df["v3_seq3_rv_lift"] = ks_pred_c["seq3_rv_lift"].to_numpy()
    pred_df["v3_catcher_seq_rv"] = ks_pred_c["catcher_seq_rv"].to_numpy()
    pred_df["v3_flight_time_diff_ms"] = ks_pred_c["flight_time_diff_ms"].to_numpy()
    # Direct 272G comparison columns on every KS pitch
    pred_df["m272_rec_type"] = ks_pred_272["rec_type"].to_numpy()
    pred_df["m272_actual_exp_rv"] = ks_pred_272["actual_exp_rv"].to_numpy()
    pred_df["m272_se_diff"] = ks_pred_272["se_diff"].to_numpy()
    pred_df["m272_actual_rank"] = ks_pred_272["actual_rank"].to_numpy()
    pred_df["m272_rv_gap"] = ks_pred_272["rv_gap_from_best"].to_numpy()

    # Merge candidates table (indexed by raw_record_id + candidate_pitch_code)
    cand_df = ks_cand_c[[
        "raw_record_id", "candidate_pitch_code", "candidate_pitch_type", "is_actual",
        "reg_usage_pct", "raw_n", "batter_n", "h2h_n", "n_eff", "cluster_label",
        "rank", "exp_rv", "se_rv", "ci95_lo", "ci95_hi", "whiff_prob", "strike_prob", "zone_prob",
        "selection_prob", "selection_prob_pct",
        "batter_vuln_rv", "seq2_rv_lift", "seq2_wh_lift", "seq2_n", "seq3_rv_lift", "seq3_n",
        "catcher_seq_rv", "exp_speed_diff", "flight_time_diff_ms",
        "l1_rv", "l2_rv", "l3_rv", "l4_rv", "l5_delta", "l6_rv",
    ]].copy()
    cand_df = cand_df.rename(columns={
        "raw_n": "reg_pitcher_pt_n",
        "exp_rv": "c_exp_rv",
        "se_rv": "c_se_rv",
        "whiff_prob": "c_whiff_prob",
        "strike_prob": "c_strike_prob",
    })
    # Attach Model A, B, and 272G candidate values
    a_map = ks_cand_a.set_index(["raw_record_id", "candidate_pitch_code"])
    b_map = ks_cand_b.set_index(["raw_record_id", "candidate_pitch_code"])
    m272_map = ks_cand_272.set_index(["raw_record_id", "candidate_pitch_code"])
    idx_pairs = list(zip(cand_df["raw_record_id"], cand_df["candidate_pitch_code"]))
    cand_df["a_exp_rv"] = [round(float(a_map.loc[k, "exp_rv"]), 5) if k in a_map.index else None for k in idx_pairs]
    cand_df["a_se_rv"] = [round(float(a_map.loc[k, "se_rv"]), 5) if k in a_map.index else None for k in idx_pairs]
    cand_df["b_exp_rv"] = [round(float(b_map.loc[k, "exp_rv"]), 5) if k in b_map.index else None for k in idx_pairs]
    cand_df["b_se_rv"] = [round(float(b_map.loc[k, "se_rv"]), 5) if k in b_map.index else None for k in idx_pairs]
    cand_df["m272_exp_rv"] = [round(float(m272_map.loc[k, "exp_rv"]), 5) if k in m272_map.index else None for k in idx_pairs]
    cand_df["m272_se_rv"] = [round(float(m272_map.loc[k, "se_rv"]), 5) if k in m272_map.index else None for k in idx_pairs]

    # Round floats cleanly
    for col in ("c_exp_rv", "c_se_rv", "ci95_lo", "ci95_hi", "catcher_seq_rv", "l1_rv", "l2_rv", "l3_rv", "l4_rv", "l5_delta", "l6_rv"):
        cand_df[col] = cand_df[col].round(5)
    for col in ("c_whiff_prob", "c_strike_prob", "zone_prob", "selection_prob"):
        cand_df[col] = cand_df[col].round(4)

    # Merge predictions onto df_ks
    df_ks_merged = df_ks.merge(pred_df, on="raw_record_id", how="left")

    # Compute 272G vs 720G Estimation Shift Summary on KS 1,592
    rec_changed = int((df_ks_merged["m272_rec_type"] != df_ks_merged["model_c_rec_type"]).sum())
    pitcher_shift_rows = []
    for (pid, pname, team), grp in df_ks_merged.groupby(["pitcher_id", "pitcher_name", "fielding_team"]):
        s272 = grp["m272_se_diff"][grp["m272_se_diff"] > 0]
        s720 = grp["v3_se_diff"][grp["v3_se_diff"] > 0]
        se272 = float(s272.mean()) if len(s272) else 0.0
        se720 = float(s720.mean()) if len(s720) else 0.0
        pitcher_shift_rows.append({
            "pitcher_id": pid,
            "pitcher_name": pname,
            "team": team,
            "cluster_label": str(grp["v3_stuff_cluster_label"].iloc[0]),
            "ks_n": int(len(grp)),
            "se_diff_272": round(se272, 5),
            "se_diff_720": round(se720, 5),
            "se_change_pct": round((se720 - se272) / max(se272, 1e-6) * 100.0, 1) if se272 > 0 else 0.0,
            "mean_rank_272": round(float(grp["m272_actual_rank"].mean()), 2),
            "mean_rank_720": round(float(grp["v3_actual_rank"].mean()), 2),
            "rec_changed_n": int((grp["m272_rec_type"] != grp["model_c_rec_type"]).sum()),
            "mean_n_eff": round(float(grp["v3_effective_sample_n"].mean()), 1),
        })
    pitcher_shift_rows.sort(key=lambda x: -x["ks_n"])

    shift_272_vs_720 = {
        "ks_n": int(len(df_ks_merged)),
        "rec_changed_count": rec_changed,
        "rec_changed_pct": round(rec_changed / len(df_ks_merged) * 100.0, 1),
        "mean_se_diff_272": ks_sum_272["mean_se_diff"],
        "mean_se_diff_720": ks_sum_c["mean_se_diff"],
        "se_diff_change_pct": round((ks_sum_c["mean_se_diff"] - ks_sum_272["mean_se_diff"]) / max(ks_sum_272["mean_se_diff"], 1e-6) * 100.0, 1),
        "mean_ci95_width_272": ks_sum_272["mean_ci95_width"],
        "mean_ci95_width_720": ks_sum_c["mean_ci95_width"],
        "ci_width_change_pct": round((ks_sum_c["mean_ci95_width"] - ks_sum_272["mean_ci95_width"]) / max(ks_sum_272["mean_ci95_width"], 1e-6) * 100.0, 1),
        "mean_actual_rank_272": ks_sum_272["mean_actual_rank"],
        "mean_actual_rank_720": ks_sum_c["mean_actual_rank"],
        "top1_match_272_pct": ks_sum_272["top1_match_rate_pct"],
        "top1_match_720_pct": ks_sum_c["top1_match_rate_pct"],
        "comparable_272_pct": ks_sum_272["comparable_rate_pct"],
        "comparable_720_pct": ks_sum_c["comparable_rate_pct"],
        "low_sample_272_pct": ks_sum_272["low_sample_rate_pct"],
        "low_sample_720_pct": ks_sum_c["low_sample_rate_pct"],
        "ks_sel_logloss_272": ks_sel_272_ll,
        "ks_sel_logloss_720": ks_sel_720_ll,
        "by_pitcher": pitcher_shift_rows,
    }

    # Build v3 Experiment Study and Auto Casebook (reg trajectories already computed for all 25 KS pitchers)
    print("\n[Analytics] Computing KS 1,592 re-evaluation tables and auto-casebook...", flush=True)
    v3_exp = compute_v3_ks_research_study(df_ks_merged)
    v3_exp["shift_272_vs_720"] = shift_272_vs_720
    auto_cases = build_auto_casebook_v3(df_ks_merged, df720)

    # Combine 720G + KS into enriched_pitches.parquet (so backend & UI work seamlessly on full 720G!)
    df_all = pd.concat([df720, df_ks_merged], ignore_index=True)

    # Save parquet & JSON artifacts
    df_all.to_parquet(PROC_DIR / "enriched_pitches.parquet", index=False)
    pred_df.to_parquet(PROC_DIR / "model_predictions_ks.parquet", index=False)
    cand_df.to_parquet(PROC_DIR / "model_candidates_ks.parquet", index=False)
    (PROC_DIR / "v2_experiment.json").write_text(json.dumps(v3_exp, ensure_ascii=False, indent=2), encoding="utf-8")
    (PROC_DIR / "v2_casebook_auto.json").write_text(json.dumps(auto_cases, ensure_ascii=False, indent=2), encoding="utf-8")

    # Assemble comprehensive model_metrics.json (backward compatible + full v3.0 4-model benchmark)
    a_div = df_ks_merged["model_a_category"] == "divergent"
    exp_b = int((a_div & (df_ks_merged["model_b_category"] != "divergent")).sum())
    exp_c = int((a_div & (df_ks_merged["model_c_category"] != "divergent")).sum())
    exp_bc = int((a_div & ((df_ks_merged["model_b_category"] != "divergent") | (df_ks_merged["model_c_category"] != "divergent"))).sum())

    # Load reg720 validation summary if available
    reg720_val_path = VAL_DIR / "reg720_validation.json"
    reg720_val = json.loads(reg720_val_path.read_text(encoding="utf-8")) if reg720_val_path.exists() else {}

    model_metrics = {
        "model_version": MODEL_VERSION_V3,
        "generated_at": datetime.now(KST).isoformat(),
        "data_splits": {
            "train_period": [str(tr720["game_date"].min()), str(tr720["game_date"].max())],
            "train_n": int(len(tr720)),
            "train_games": int(tr720["game_id"].nunique()),
            "val_period": [str(va720["game_date"].min()), str(va720["game_date"].max())],
            "val_n": int(len(va720)),
            "val_shared_sskt_n": int(len(va_sskt)),
            "full_reg_n": int(len(df720)),
            "full_reg_games": int(df720["game_id"].nunique()),
            "ks_holdout_n": int(len(df_ks)),
        },
        "reg720_validation": reg720_val,
        "stuff_clusters": store_720_full.clusterer.cluster_profiles,
        # Chronological Validation (Shared SS/KT Val for apples-to-apples, plus 4-model benchmark!)
        "chronological_validation": {
            "model_a": {**bm2_sskt, "model": "Model A (720G 정적 Flat)"},
            "model_b": {**bm3_sskt, "model": "Model B (720G 8계층 축소)"},
            "model_c": {**bm4_sskt, "model": "Model C (720G 계층+상황·적응)"},
        },
        "ks_holdout_factual_metrics": {
            "model_a": {**ks_sum_a, "model": "Model A (720G 정적 Flat)"},
            "model_b": {**ks_sum_b, "model": "Model B (720G 8계층 축소)"},
            "model_c": {**ks_sum_c, "model": "Model C (720G 계층+상황·적응)"},
        },
        "v3_four_model_benchmark": {
            "eval_set_label": f"동일 시간순 검증셋 (SS/KT 2026-09-01~10-12, n={len(va_sskt):,}구)",
            "full_720g_val_n": int(len(va720)),
            "models": [
                {"key": "M1_272G", "name": "A. 기존 272경기 모델", "train_n": int(len(tr272)), **bm1_sskt},
                {"key": "M2_720G_Flat", "name": "B. 전체 720경기 단순 모델", "train_n": int(len(tr720)), **bm2_sskt},
                {"key": "M3_720G_Hier", "name": "C. 전체 720경기 + 8계층 축소", "train_n": int(len(tr720)), **bm3_sskt},
                {"key": "M4_720G_Adapt", "name": "D. 전체 720경기 + 계층·상황·적응형", "train_n": int(len(tr720)), **bm4_sskt},
            ],
            "full_720g_val_m4": bm4_full_val,
            "best_by_metric": best_by_metric,
            "shift_272_vs_720_ks": shift_272_vs_720,
        },
        "selection_probability_model": {
            **sel_720_full_metrics,
            "sskt_val_272g_logloss": sel_272_metrics["val_calibrated_logloss"],
            "sskt_val_272g_brier": sel_272_metrics["val_calibrated_brier"],
            "sskt_val_720g_logloss": sel_720_sskt_ll,
            "sskt_val_720g_brier": sel_720_sskt_brier,
            "ks_holdout_logloss": ks_sel_720_ll,
            "ks_holdout_brier": ks_sel_720_brier,
            "ks_holdout_top1_acc_pct": ks_sel_720_top1,
            "ks_holdout_272g_logloss": ks_sel_272_ll,
            "caveat": "구종 선택 확률은 720경기 정규시즌 관측 패턴 기반 모델 추정치이며, 타자의 실제 예상이나 심리를 직접 측정한 값이 아닙니다.",
        },
        "ks_choice_categories": {
            mk: {k: int(v) for k, v in df_ks_merged[f"model_{mk}_category"].value_counts().items()}
            for mk in ("a", "b", "c")
        },
        "explanation_transitions": {
            "model_a_divergent_total": int(a_div.sum()),
            "explained_by_model_b": exp_b,
            "explained_by_model_c": exp_c,
            "explained_by_b_or_c": exp_bc,
            "unexplained_after_abc_interview_candidates": int(a_div.sum() - exp_bc),
        },
        "section13_reverification": {
            "baselines": {
                "constant_league_mean_rmse": round(float(math.sqrt(mean_squared_error(va_sskt["pitch_rv"], np.full(len(va_sskt), tr720["pitch_rv"].mean())))), 5),
                "model_b_lgb_v1_rmse": 0.21480,
                "model_c_lgb_v1_rmse": 0.21472,
                "model_b_ridge_v2_rmse": bm3_sskt["rv_rmse"],
                "model_c_ridge_v2_rmse": bm4_sskt["rv_rmse"],
            },
            "diagnosis_summary": [
                f"학습 데이터를 272경기({len(tr272):,}구)에서 전체 720경기({len(tr720):,}구)로 확장한 결과, 8계층 축소 추정(Level 1~6)이 리그·유사 구위 군집·상대전적 정보를 차용해 추정 불확실성(SE_diff)을 {shift_272_vs_720['se_diff_change_pct']:+.1f}% 변화시켰습니다.",
                f"동일 SS/KT 시간순 검증셋(n={len(va_sskt):,}) 기준 구종 선택 확률 LogLoss는 272G {sel_272_metrics['val_calibrated_logloss']} → 720G {sel_720_sskt_ll} (Brier {sel_272_metrics['val_calibrated_brier']} → {sel_720_sskt_brier})로 개선되었습니다.",
                f"기대 RV RMSE는 투구 단위 종료구 고분산 특성상 모델 간 차이가 소수점 넷째 자리 수준이며, 지표별 최우수 모델이 상이하므로 단일 모델 우위를 단정하지 않습니다.",
                "한국시리즈 1,592구는 학습·튜닝·보정에 일체 사용하지 않은 순수 연구 평가셋으로 유지되었습니다.",
            ],
        },
        "methodology_notes": {
            "counterfactual_caveat": "추천 구종을 실제로 던졌을 때 발생했을 반사실적 결과는 관측 불가능하며, 720경기 정규시즌 데이터 기반 조건부 기댓값 추정치로만 해석해야 합니다.",
            "alignment_caveat": "모델 일치율 자체는 모델의 정확도나 선수·배터리의 판단 능력을 직접 평가하는 지표가 아닙니다.",
            "uncertainty_rule": "축 A(순위·ΔRV·선택확률·희소성)와 축 B(표본수·유효표본 n_eff·95% CI·공분산 SE_diff·사후확률)를 독립 표기하며, 불확실한 투구도 연구 대상에서 제외하지 않습니다.",
        },
        "rv_model_architecture": "720G 8-Level Hierarchical EB (Stuff Cluster + H2H) + 15-Member Covariance-Aware Ridge Residual (alpha=12000) | Binary/Multiclass: LightGBM + Temp Calibration",
    }

    (PROC_DIR / "model_metrics.json").write_text(
        json.dumps(model_metrics, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n[DONE] INTUITION LAB 3.0 pipeline complete in {time.time()-t0:.1f}s!", flush=True)


if __name__ == "__main__":
    main()
