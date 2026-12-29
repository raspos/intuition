"""
INTUITION LAB — Core Data Engine & Analytics Aggregator (backend/analytics.py)
In-memory Parquet/Pandas engine powering millisecond-speed multi-dimensional filtering,
cross-menu synchronized aggregations, and reproducible CSV exports.
"""

from __future__ import annotations

import io
import json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
PROC_DIR = DATA_DIR / "processed"
VAL_DIR = DATA_DIR / "validation"
DOCS_DIR = ROOT / "docs"

PITCH_TYPE_ORDER = ["직구", "투심", "체인지업", "슬라이더", "커터", "포크", "커브", "스위퍼", "너클커브", "너클볼"]
COUNT_ORDER = ["0-0", "0-1", "0-2", "1-0", "1-1", "1-2", "2-0", "2-1", "2-2", "3-0", "3-1", "3-2"]
ZONE_CELLS_3X3 = ["Z1", "Z2", "Z3", "Z4", "Z5", "Z6", "Z7", "Z8", "Z9"]


@dataclass
class FilterParams:
    dataset: str = "KS2026"  # KS2026 | REG2026 | ALL
    series_games: list[int] = field(default_factory=list)
    innings: list[int] = field(default_factory=list)
    top_bot: str | None = None
    pitcher_id: str | None = None
    batter_id: str | None = None
    catcher_id: str | None = None
    pitcher_throws: str | None = None
    batter_bats: str | None = None
    pitch_types: list[str] = field(default_factory=list)
    speed_min: float | None = None
    speed_max: float | None = None
    zone_filter: str | None = None  # IN_ZONE | OUT_ZONE | Z1..Z9 | O_HIGH | O_LOW | O_LEFT | O_RIGHT
    counts: list[str] = field(default_factory=list)
    base_state_filter: str | None = None  # BASES_EMPTY | ON_BASE | RISP | 000..111
    outs: list[int] = field(default_factory=list)
    score_diff_filter: str | None = None  # LEADING | TIED | TRAILING | CLOSE
    prev_pitch_types: list[str] = field(default_factory=list)
    pitch_seq_filter: str | None = None  # FIRST | TWO_STRIKE | PUTAWAY | 1 | 2 | 3 | 4+
    pitch_results: list[str] = field(default_factory=list)
    pa_outcomes: list[str] = field(default_factory=list)
    model_key: str = "c"  # a | b | c
    model_category: str | None = None  # aligned | divergent | uncertain | insufficient_data
    search: str | None = None

    def to_clean_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return {k: v for k, v in d.items() if v not in (None, "", [])}


def _safe_float(v: Any, digits: int = 3) -> float | None:
    if v is None or (isinstance(v, float) and (np.isnan(v) or np.isinf(v))):
        return None
    try:
        fv = float(v)
        if np.isnan(fv) or np.isinf(fv):
            return None
        return round(fv, digits)
    except (TypeError, ValueError):
        return None


def _rate_metric(num: int, den: int, digits: int = 1) -> dict[str, Any]:
    return {
        "pct": round(num / den * 100, digits) if den > 0 else None,
        "num": int(num),
        "den": int(den),
    }


def _research_bundle(filename: str) -> dict[str, Any]:
    """Read an optional aggregate only on request, keeping older datasets usable."""
    path = PROC_DIR / filename
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=lambda _: None)


def _pa_stats_from_pitches(df: pd.DataFrame) -> dict[str, Any]:
    """Compute PA-level stats strictly on terminal pitches (is_pa_last_pitch=True) to prevent pitch/PA confusion."""
    if df.empty:
        return {"pa": 0, "ab": 0, "hits": 0, "hr": 0, "bb": 0, "so": 0, "ba": None, "obp": None, "slg": None, "ops": None}
    term = df[df["is_pa_last_pitch"] == True]
    pa = len(term)
    if pa == 0:
        return {"pa": 0, "ab": 0, "hits": 0, "hr": 0, "bb": 0, "so": 0, "ba": None, "obp": None, "slg": None, "ops": None}
    vc = term["pa_outcome_category"].value_counts()
    h1 = int(vc.get("1B", 0))
    h2 = int(vc.get("2B", 0))
    h3 = int(vc.get("3B", 0))
    hr = int(vc.get("HR", 0))
    hits = h1 + h2 + h3 + hr
    bb = int(vc.get("BB", 0)) + int(vc.get("IBB", 0))
    hbp = int(vc.get("HBP", 0))
    sf = int(vc.get("SF", 0))
    sh = int(vc.get("SH", 0))
    so = int(vc.get("SO", 0))
    ab = max(0, pa - bb - hbp - sf - sh - int(vc.get("OTHER", 0)))
    tb = h1 + 2 * h2 + 3 * h3 + 4 * hr
    ba = round(hits / ab, 3) if ab > 0 else None
    obp_den = ab + bb + hbp + sf
    obp = round((hits + bb + hbp) / obp_den, 3) if obp_den > 0 else None
    slg = round(tb / ab, 3) if ab > 0 else None
    ops = round(obp + slg, 3) if (obp is not None and slg is not None) else None
    return {
        "pa": pa, "ab": ab, "hits": hits, "hr": hr, "bb": bb, "so": so,
        "ba": ba, "obp": obp, "slg": slg, "ops": ops,
    }


class IntuitionDataEngine:
    def __init__(self):
        self.df_all = pd.read_parquet(PROC_DIR / "enriched_pitches.parquet")
        self.df_ks = self.df_all[self.df_all["dataset"] == "KS2026"].reset_index(drop=True)
        self.df_reg = self.df_all[self.df_all["dataset"] == "REG2026"].reset_index(drop=True)
        self.df_pa = pd.read_csv(DATA_DIR / "ks2026_plate_appearances.csv", dtype=str)
        self.df_meta = pd.read_csv(DATA_DIR / "ks2026_game_metadata.csv")
        self.df_players = pd.read_csv(DATA_DIR / "player_mapping.csv", dtype=str)
        self.df_model_pred = pd.read_parquet(PROC_DIR / "model_predictions_ks.parquet")
        self.df_model_cand = pd.read_parquet(PROC_DIR / "model_candidates_ks.parquet")
        self.model_metrics = json.loads((PROC_DIR / "model_metrics.json").read_text(encoding="utf-8"))
        self.val_summary = json.loads((VAL_DIR / "validation_summary.json").read_text(encoding="utf-8"))
        self.data_dict = json.loads((DATA_DIR / "data_dictionary.json").read_text(encoding="utf-8"))

        # Pre-index candidates by raw_record_id for O(1) GAME inspector lookup (strictly JSON-safe null for NaN)
        self.cand_by_raw_id: dict[str, list[dict]] = {}
        cand_clean = json.loads(self.df_model_cand.to_json(orient="records", force_ascii=False))
        for rec in cand_clean:
            self.cand_by_raw_id.setdefault(rec["raw_record_id"], []).append(rec)

        # Pre-load pitcher/catcher boxscore reconciliations & catcher timeline
        self.catcher_timeline = pd.read_csv(VAL_DIR / "catcher_timeline_audit.csv").to_dict(orient="records")
        self.pitcher_reconciliation = pd.read_csv(VAL_DIR / "pitcher_boxscore_reconciliation.csv").to_dict(orient="records")

        # V2 multi-perspective artifacts (loaded if generated)
        v2_exp_p = PROC_DIR / "v2_experiment.json"
        v2_traj_p = PROC_DIR / "v2_reg_trajectories.json"
        v2_cb_p = PROC_DIR / "v2_casebook_auto.json"
        v4_res_p = PROC_DIR / "v4_research_bundle.json"
        self.v2_experiment = json.loads(v2_exp_p.read_text(encoding="utf-8")) if v2_exp_p.exists() else {}
        self.v2_reg_trajectories = json.loads(v2_traj_p.read_text(encoding="utf-8")) if v2_traj_p.exists() else {}
        self.v2_casebook_auto = json.loads(v2_cb_p.read_text(encoding="utf-8")) if v2_cb_p.exists() else []
        self.v4_research = json.loads(v4_res_p.read_text(encoding="utf-8")) if v4_res_p.exists() else {}

        # Filter option catalogs
        self.filter_options = self._build_filter_options()

    def _build_filter_options(self) -> dict[str, Any]:
        ks_pitchers = (
            self.df_ks.groupby(["pitcher_id", "pitcher_name", "fielding_team", "pitcher_throws"])
            .size().reset_index(name="ks_pitches")
            .sort_values("ks_pitches", ascending=False)
            .to_dict(orient="records")
        )
        ks_batters = (
            self.df_ks.groupby(["batter_id", "batter_name", "batting_team", "batter_bats"])
            .size().reset_index(name="ks_pitches")
            .sort_values("ks_pitches", ascending=False)
            .to_dict(orient="records")
        )
        ks_catchers = (
            self.df_ks.groupby(["catcher_id", "catcher_name", "fielding_team"])
            .size().reset_index(name="ks_pitches")
            .sort_values("ks_pitches", ascending=False)
            .to_dict(orient="records")
        )
        return {
            "games": self.df_meta.to_dict(orient="records"),
            "pitchers": ks_pitchers,
            "batters": ks_batters,
            "catchers": ks_catchers,
            "pitch_types": [p for p in PITCH_TYPE_ORDER if p in set(self.df_all["pitch_type"].dropna())],
            "counts": COUNT_ORDER,
            "pitch_results": sorted(self.df_ks["pitch_result"].dropna().unique().tolist()),
            "pa_outcomes": sorted(self.df_ks["pa_outcome_category"].dropna().unique().tolist()),
            "innings": list(range(1, 13)),
        }

    def apply_filters(self, fp: FilterParams, override_dataset: str | None = None) -> pd.DataFrame:
        ds = override_dataset or fp.dataset
        if ds == "KS2026":
            df = self.df_ks
        elif ds == "REG2026":
            df = self.df_reg
        else:
            df = self.df_all

        mask = np.ones(len(df), dtype=bool)
        if fp.series_games and ds != "REG2026":
            mask &= df["series_game"].isin(fp.series_games).to_numpy()
        if fp.innings:
            mask &= df["inning"].isin(fp.innings).to_numpy()
        if fp.top_bot:
            mask &= (df["top_bot"] == fp.top_bot).to_numpy()
        if fp.pitcher_id:
            mask &= (df["pitcher_id"] == fp.pitcher_id).to_numpy()
        if fp.batter_id:
            mask &= (df["batter_id"] == fp.batter_id).to_numpy()
        if fp.catcher_id:
            mask &= (df["catcher_id"] == fp.catcher_id).to_numpy()
        if fp.pitcher_throws:
            mask &= (df["pitcher_throws"] == fp.pitcher_throws).to_numpy()
        if fp.batter_bats:
            mask &= (df["batter_bats"] == fp.batter_bats).to_numpy()
        if fp.pitch_types:
            mask &= df["pitch_type"].isin(fp.pitch_types).to_numpy()
        if fp.speed_min is not None:
            mask &= (df["speed_kmh"] >= fp.speed_min).to_numpy()
        if fp.speed_max is not None:
            mask &= (df["speed_kmh"] <= fp.speed_max).to_numpy()
        if fp.zone_filter:
            zf = fp.zone_filter
            if zf == "IN_ZONE":
                mask &= (df["in_strike_zone"] == True).to_numpy()
            elif zf == "OUT_ZONE":
                mask &= (df["in_strike_zone"] == False).to_numpy()
            else:
                mask &= ((df["zone_cell"] == zf) | (df["zone_batter_rel"] == zf)).to_numpy()
        if fp.counts:
            mask &= df["count_before"].isin(fp.counts).to_numpy()
        if fp.base_state_filter:
            bs = fp.base_state_filter
            if bs == "BASES_EMPTY":
                mask &= (df["base_state"] == "000").to_numpy()
            elif bs == "ON_BASE":
                mask &= (df["base_state"] != "000").to_numpy()
            elif bs == "RISP":
                mask &= ((df["on_2b"] == 1) | (df["on_3b"] == 1)).to_numpy()
            else:
                mask &= (df["base_state"] == bs).to_numpy()
        if fp.outs:
            mask &= df["outs_before"].isin(fp.outs).to_numpy()
        if fp.score_diff_filter:
            sd = fp.score_diff_filter
            col = df["score_diff_pitching_team"]
            if sd == "LEADING":
                mask &= (col > 0).to_numpy()
            elif sd == "TIED":
                mask &= (col == 0).to_numpy()
            elif sd == "TRAILING":
                mask &= (col < 0).to_numpy()
            elif sd == "CLOSE":
                mask &= (col.abs() <= 2).to_numpy()
        if fp.prev_pitch_types:
            mask &= df["same_pa_prev_pitch_type"].isin(fp.prev_pitch_types).to_numpy()
        if fp.pitch_seq_filter:
            psf = fp.pitch_seq_filter
            if psf == "FIRST":
                mask &= (df["pa_pitch_seq"] == 1).to_numpy()
            elif psf == "TWO_STRIKE":
                mask &= (df["strikes_before"] == 2).to_numpy()
            elif psf == "PUTAWAY":
                mask &= (df["is_putaway_pitch"] == True).to_numpy()
            elif psf == "4+":
                mask &= (df["pa_pitch_seq"] >= 4).to_numpy()
            elif psf.isdigit():
                mask &= (df["pa_pitch_seq"] == int(psf)).to_numpy()
        if fp.pitch_results:
            mask &= df["pitch_result"].isin(fp.pitch_results).to_numpy()
        if fp.pa_outcomes:
            mask &= df["pa_outcome_category"].isin(fp.pa_outcomes).to_numpy()
        if fp.model_category and ds != "REG2026":
            mcol = f"model_{fp.model_key}_category"
            if mcol in df.columns:
                mask &= (df[mcol] == fp.model_category).to_numpy()
        if fp.search:
            q = fp.search.strip().lower()
            if q:
                s_mask = (
                    df["pitcher_name"].fillna("").str.lower().str.contains(q, regex=False)
                    | df["batter_name"].fillna("").str.lower().str.contains(q, regex=False)
                    | df["catcher_name"].fillna("").str.lower().str.contains(q, regex=False)
                    | df["pitch_type"].fillna("").str.lower().str.contains(q, regex=False)
                    | df["pa_result_text"].fillna("").str.lower().str.contains(q, regex=False)
                )
                mask &= s_mask.to_numpy()

        return df.loc[mask]

    # ==========================================================
    # 01. OVERVIEW
    # ==========================================================
    def get_overview(self, fp: FilterParams) -> dict[str, Any]:
        df = self.apply_filters(fp)
        df_reg = self.apply_filters(fp, override_dataset="REG2026")
        n = len(df)
        n_reg = len(df_reg)

        # By game pitch counts
        by_game = []
        if not df.empty and "series_game" in df.columns:
            for g in range(1, 6):
                sub = df[df["series_game"] == g]
                meta_row = self.df_meta[self.df_meta["series_game"] == g].iloc[0]
                by_game.append({
                    "series_game": g,
                    "game_id": str(meta_row["game_id"]),
                    "date": str(meta_row["game_date"]),
                    "matchup": f"{meta_row['away_team']}@{meta_row['home_team']}",
                    "score": f"{int(meta_row['away_score'])}-{int(meta_row['home_score'])}",
                    "filtered_pitches": int(len(sub)),
                    "total_pitches": int(meta_row["relay_pitches"]),
                })

        # Pitch type mix (KS vs REG comparison in %p)
        pt_mix = []
        all_pts = [p for p in PITCH_TYPE_ORDER if (p in set(df["pitch_type"].dropna())) or (p in set(df_reg["pitch_type"].dropna()))]
        for pt in all_pts:
            sub = df[df["pitch_type"] == pt]
            sub_r = df_reg[df_reg["pitch_type"] == pt]
            cnt = len(sub)
            cnt_r = len(sub_r)
            if cnt == 0 and cnt_r == 0:
                continue
            usage = round(cnt / n * 100, 2) if n > 0 else 0.0
            usage_r = round(cnt_r / n_reg * 100, 2) if n_reg > 0 else 0.0
            swings = int(sub["is_swing"].sum())
            whiffs = int(sub["is_whiff"].sum())
            strikes = int(sub["is_strike_gained"].sum())
            pt_mix.append({
                "pitch_type": pt,
                "n": cnt,
                "usage_pct": usage,
                "reg_n": cnt_r,
                "reg_usage_pct": usage_r,
                "usage_diff_pp": round(usage - usage_r, 2),
                "avg_speed": _safe_float(sub["speed_kmh"].mean(), 1),
                "min_speed": _safe_float(sub["speed_kmh"].min(), 1),
                "max_speed": _safe_float(sub["speed_kmh"].max(), 1),
                "p25_speed": _safe_float(sub["speed_kmh"].quantile(0.25), 1) if cnt > 0 else None,
                "p75_speed": _safe_float(sub["speed_kmh"].quantile(0.75), 1) if cnt > 0 else None,
                "reg_avg_speed": _safe_float(sub_r["speed_kmh"].mean(), 1),
                "whiff_per_swing": _rate_metric(whiffs, swings),
                "whiff_per_pitch": _rate_metric(whiffs, cnt),
                "strike_rate": _rate_metric(strikes, cnt),
                "avg_rv": _safe_float(sub["pitch_rv"].mean(), 4),
            })

        # Count x Pitch Type breakdown
        count_mix = []
        for cnt_str in COUNT_ORDER:
            sub = df[df["count_before"] == cnt_str]
            cn = len(sub)
            if cn == 0:
                continue
            row: dict[str, Any] = {"count": cnt_str, "n": cn}
            vc = sub["pitch_type"].value_counts()
            for pt in PITCH_TYPE_ORDER[:8]:
                row[pt] = round(int(vc.get(pt, 0)) / cn * 100, 1)
            count_mix.append(row)

        # Location 2D heatmap grid (catcher view: X in [-2.0, 2.0] 16 bins, Z in [0.5, 4.5] 16 bins)
        heatmap = self._build_location_heatmap(df)

        # Battery (Pitcher-Catcher) combinations
        battery = []
        if not df.empty:
            bg = df.groupby(["pitcher_id", "pitcher_name", "catcher_id", "catcher_name", "fielding_team"]).agg(
                n=("pitch_rv", "size"),
                whiffs=("is_whiff", "sum"),
                swings=("is_swing", "sum"),
                strikes=("is_strike_gained", "sum"),
                avg_rv=("pitch_rv", "mean"),
            ).reset_index().sort_values("n", ascending=False).head(20)
            for r in bg.itertuples():
                battery.append({
                    "pitcher_id": r.pitcher_id,
                    "pitcher_name": r.pitcher_name,
                    "catcher_id": r.catcher_id,
                    "catcher_name": r.catcher_name,
                    "team": r.fielding_team,
                    "n": int(r.n),
                    "whiff_rate": _rate_metric(int(r.whiffs), int(r.swings)),
                    "strike_rate": _rate_metric(int(r.strikes), int(r.n)),
                    "avg_rv": _safe_float(r.avg_rv, 4),
                })

        return {
            "summary": {
                "filtered_pitches": n,
                "filtered_games": int(df["game_id"].nunique()) if n > 0 else 0,
                "filtered_pas": int(df["pa_id"].nunique()) if n > 0 else 0,
                "ks_total_games": 5,
                "ks_total_pitches": len(self.df_ks),
                "ks_total_pa_records": len(self.df_pa),
                "reg_matched_pitches": n_reg,
                "reg_total_games": 272,
                "reg_total_pitches": len(self.df_reg),
                "whiff_per_swing": _rate_metric(int(df["is_whiff"].sum()), int(df["is_swing"].sum())) if n > 0 else _rate_metric(0, 0),
                "strike_rate": _rate_metric(int(df["is_strike_gained"].sum()), n) if n > 0 else _rate_metric(0, 0),
                "in_zone_rate": _rate_metric(int(df["in_strike_zone"].sum()), n) if n > 0 else _rate_metric(0, 0),
                "avg_speed": _safe_float(df["speed_kmh"].mean(), 1),
            },
            "by_game": by_game,
            "pitch_type_mix": pt_mix,
            "count_mix": count_mix,
            "location_heatmap": heatmap,
            "battery_combos": battery,
            "validation_status": self.val_summary,
        }

    def _build_location_heatmap(self, df: pd.DataFrame) -> dict[str, Any]:
        # 5x5 coarse zone grid covering [-1.77, 1.77] ft in X and [0.8, 4.2] ft in Z, plus 3x3 exact strike zone cells
        cells_3x3 = []
        total = len(df)
        for zc in ZONE_CELLS_3X3 + ["O_HIGH", "O_LOW", "O_LEFT", "O_RIGHT"]:
            sub = df[df["zone_cell"] == zc]
            cnt = len(sub)
            swings = int(sub["is_swing"].sum())
            whiffs = int(sub["is_whiff"].sum())
            cells_3x3.append({
                "cell": zc,
                "n": cnt,
                "pct": round(cnt / total * 100, 1) if total > 0 else 0.0,
                "whiff_rate": _rate_metric(whiffs, swings),
                "swing_rate": _rate_metric(swings, cnt),
                "strike_rate": _rate_metric(int(sub["is_strike_gained"].sum()), cnt),
                "avg_rv": _safe_float(sub["pitch_rv"].mean(), 4),
            })

        # Smooth 12x12 density bins for visual heatmap overlay
        valid = df.dropna(subset=["plate_x_ft", "plate_z_ft"])
        x_edges = np.linspace(-1.8, 1.8, 13)
        z_edges = np.linspace(0.7, 4.3, 13)
        if not valid.empty:
            H, _, _ = np.histogram2d(valid["plate_x_ft"], valid["plate_z_ft"], bins=[x_edges, z_edges])
            bins = []
            max_v = float(H.max()) if H.max() > 0 else 1.0
            for ix in range(12):
                for iz in range(12):
                    c = int(H[ix, iz])
                    if c > 0:
                        bins.append({
                            "x0": round(float(x_edges[ix]), 3),
                            "x1": round(float(x_edges[ix + 1]), 3),
                            "z0": round(float(z_edges[iz]), 3),
                            "z1": round(float(z_edges[iz + 1]), 3),
                            "n": c,
                            "intensity": round(c / max_v, 3),
                        })
        else:
            bins = []
        return {"zone_cells": cells_3x3, "density_bins": bins, "total": total}

    # ==========================================================
    # 02. GAME EXPLORER
    # ==========================================================
    def get_game_data(self, series_game: int, fp: FilterParams) -> dict[str, Any]:
        meta_row = self.df_meta[self.df_meta["series_game"] == series_game].iloc[0].to_dict()
        gid = str(meta_row["game_id"])

        # All pitches of this game (applying optional sub-filters like inning/pitcher/batter/catcher)
        fp_game = FilterParams(**asdict(fp))
        fp_game.dataset = "KS2026"
        fp_game.series_games = [series_game]
        df_g = self.apply_filters(fp_game).sort_values("game_pitch_seq")

        # Full game PAs (including 0-pitch automatic IBBs!)
        pas_raw = self.df_pa[self.df_pa["game_id"] == gid].copy()
        pitches_full_g = self.df_ks[self.df_ks["game_id"] == gid].sort_values("game_pitch_seq")

        # Detect pitcher & catcher change flags per PA
        prev_pitcher_by_team: dict[str, str | None] = {}
        prev_catcher_by_team: dict[str, str | None] = {}
        pa_pitch_map = {pid: grp for pid, grp in pitches_full_g.groupby("pa_id", sort=False)}
        filtered_pa_ids = set(df_g["pa_id"].unique())

        pa_list = []
        for r in pas_raw.itertuples():
            pa_id = r.pa_id
            grp = pa_pitch_map.get(pa_id)
            fteam = r.fielding_team
            pid_p = r.pitcher_id
            cid_c = r.catcher_id

            pitcher_changed = (fteam in prev_pitcher_by_team) and (prev_pitcher_by_team[fteam] != pid_p)
            catcher_changed = (fteam in prev_catcher_by_team) and (prev_catcher_by_team[fteam] != cid_c)
            prev_pitcher_by_team[fteam] = pid_p
            prev_catcher_by_team[fteam] = cid_c

            first_p = grp.iloc[0] if (grp is not None and not grp.empty) else None
            pa_list.append({
                "pa_id": pa_id,
                "inning": int(r.inning),
                "top_bot": r.top_bot,
                "batting_team": r.batting_team,
                "fielding_team": fteam,
                "atbat_title": r.atbat_title,
                "pitcher_id": pid_p,
                "pitcher_name": r.pitcher_name,
                "batter_id": r.batter_id,
                "batter_name": r.batter_name,
                "catcher_id": cid_c,
                "catcher_name": r.catcher_name,
                "pitch_count": int(r.pitch_count),
                "is_no_pitch_event": str(r.is_no_pitch_event) == "True",
                "no_pitch_event_type": None if pd.isna(r.no_pitch_event_type) else r.no_pitch_event_type,
                "pa_result_text": r.pa_result_text,
                "outs_before": int(first_p["outs_before"]) if first_p is not None else None,
                "base_state": str(first_p["base_state"]) if first_p is not None else "000",
                "home_score_before": int(first_p["home_score_before"]) if first_p is not None else None,
                "away_score_before": int(first_p["away_score_before"]) if first_p is not None else None,
                "pitcher_changed": pitcher_changed,
                "catcher_changed": catcher_changed,
                "matches_filter": (pa_id in filtered_pa_ids) or (str(r.is_no_pitch_event) == "True"),
            })

        # Serialize filtered pitches (compact JSON-safe dicts)
        pitches_records = self._serialize_pitches(df_g)

        return {
            "game_meta": {k: (None if pd.isna(v) else (int(v) if isinstance(v, np.integer) else (float(v) if isinstance(v, np.floating) else v))) for k, v in meta_row.items()},
            "plate_appearances": pa_list,
            "pitches": pitches_records,
            "catcher_timeline": [c for c in self.catcher_timeline if c["game_id"] == gid],
        }

    def get_pitch_detail(self, raw_record_id: str) -> dict[str, Any]:
        """Rich right-panel researcher inspector for any selected KS pitch."""
        sub = self.df_ks[self.df_ks["raw_record_id"] == raw_record_id]
        if sub.empty:
            sub = self.df_all[self.df_all["raw_record_id"] == raw_record_id]
        if sub.empty:
            return {"error": "pitch_not_found"}

        row = sub.iloc[0]
        pid = row["pitcher_id"]
        bid = row["batter_id"]
        pt = row["pitch_type"]
        cnt = row["count_before"]
        gid = row["game_id"]
        seq = int(row["game_pitch_seq"])

        # Pitcher regular-season profile for this pitch type & this count
        p_reg = self.df_reg[self.df_reg["pitcher_id"] == pid]
        p_reg_pt = p_reg[p_reg["pitch_type"] == pt]
        p_reg_cnt = p_reg[p_reg["count_before"] == cnt]

        count_usage = []
        if not p_reg_cnt.empty:
            vc = p_reg_cnt["pitch_type"].value_counts()
            cn = len(p_reg_cnt)
            for k, v in vc.items():
                count_usage.append({"pitch_type": k, "n": int(v), "den": cn, "pct": round(int(v) / cn * 100, 1)})

        # Batter regular-season performance against this pitch type
        b_reg = self.df_reg[self.df_reg["batter_id"] == bid]
        b_reg_pt = b_reg[b_reg["pitch_type"] == pt]

        # Same-game prior pitches of same pitcher & same pitch type (velocity & movement trend before current pitch)
        prior_same_game = self.df_ks[
            (self.df_ks["game_id"] == gid)
            & (self.df_ks["pitcher_id"] == pid)
            & (self.df_ks["game_pitch_seq"] < seq)
        ].sort_values("game_pitch_seq")

        prior_same_pt = prior_same_game[prior_same_game["pitch_type"] == pt]
        prior_trend = [
            {
                "game_pitch_seq": int(r.game_pitch_seq),
                "pitcher_pitch_num": int(r.pitcher_game_pitch_count),
                "pitch_type": r.pitch_type,
                "speed_kmh": _safe_float(r.speed_kmh, 1),
                "pfx_x_cm": _safe_float(r.pfx_x_cm, 1),
                "pfx_z_cm": _safe_float(r.pfx_z_cm, 1),
                "release_z_ft": _safe_float(r.release_z_ft, 2),
            }
            for r in prior_same_pt.tail(12).itertuples()
        ]

        # Model A/B/C counterfactual candidate breakdown
        cands = self.cand_by_raw_id.get(raw_record_id, [])

        return {
            "pitch": self._serialize_pitches(sub)[0],
            "pitcher_reg_summary": {
                "total_n": len(p_reg),
                "pt_n": len(p_reg_pt),
                "pt_usage_pct": round(len(p_reg_pt) / len(p_reg) * 100, 1) if len(p_reg) > 0 else None,
                "pt_avg_speed": _safe_float(p_reg_pt["speed_kmh"].mean(), 1),
                "pt_avg_pfx_x": _safe_float(p_reg_pt["pfx_x_cm"].mean(), 1),
                "pt_avg_pfx_z": _safe_float(p_reg_pt["pfx_z_cm"].mean(), 1),
                "pt_whiff_rate": _rate_metric(int(p_reg_pt["is_whiff"].sum()), int(p_reg_pt["is_swing"].sum())),
                "pt_strike_rate": _rate_metric(int(p_reg_pt["is_strike_gained"].sum()), len(p_reg_pt)),
                "pt_avg_rv": _safe_float(p_reg_pt["pitch_rv"].mean(), 4),
                "count_before": cnt,
                "count_usage": count_usage,
            },
            "batter_reg_summary": {
                "total_n": len(b_reg),
                "pt_n": len(b_reg_pt),
                "pt_swing_rate": _rate_metric(int(b_reg_pt["is_swing"].sum()), len(b_reg_pt)),
                "pt_whiff_rate": _rate_metric(int(b_reg_pt["is_whiff"].sum()), int(b_reg_pt["is_swing"].sum())),
                "pt_avg_rv": _safe_float(b_reg_pt["pitch_rv"].mean(), 4),
                "pt_pa_stats": _pa_stats_from_pitches(b_reg_pt),
            },
            "same_game_prior_trend": prior_trend,
            "model_candidates": cands,
        }

    # ==========================================================
    # 03. SEQUENCE (Strict Same-PA & Same-Pitcher Boundary Integrity)
    # ==========================================================
    def get_sequence_analysis(self, fp: FilterParams) -> dict[str, Any]:
        df = self.apply_filters(fp)
        df_reg = self.apply_filters(fp, override_dataset="REG2026")

        def build_seq_stats(d: pd.DataFrame) -> dict[str, Any]:
            # Only pitches with valid same-PA previous pitch (zero cross-PA/cross-pitcher leaks!)
            seq2 = d[d["same_pa_prev_pitch_type"].notna()]
            n_seq2 = len(seq2)

            # Transition matrix A -> B
            pts_present = [p for p in PITCH_TYPE_ORDER if p in set(d["pitch_type"].dropna())]
            matrix = []
            for p_from in pts_present:
                sub_f = seq2[seq2["same_pa_prev_pitch_type"] == p_from]
                denom = len(sub_f)
                if denom == 0:
                    continue
                cells = []
                for p_to in pts_present:
                    sub_ft = sub_f[sub_f["pitch_type"] == p_to]
                    cnt = len(sub_ft)
                    cells.append({
                        "from": p_from,
                        "to": p_to,
                        "n": cnt,
                        "den": denom,
                        "pct": round(cnt / denom * 100, 1),
                        "whiff_rate": _rate_metric(int(sub_ft["is_whiff"].sum()), int(sub_ft["is_swing"].sum())),
                        "avg_rv": _safe_float(sub_ft["pitch_rv"].mean(), 4),
                    })
                matrix.append({"from": p_from, "total": denom, "cells": cells})

            # Top 2-pitch combos
            combos2 = []
            if n_seq2 > 0:
                g2 = seq2.groupby(["same_pa_prev_pitch_type", "pitch_type"]).agg(
                    n=("pitch_rv", "size"),
                    whiffs=("is_whiff", "sum"),
                    swings=("is_swing", "sum"),
                    strikes=("is_strike_gained", "sum"),
                    avg_rv=("pitch_rv", "mean"),
                    avg_spd_diff=("speed_diff_from_prev_kmh", "mean"),
                    avg_loc_dist=("loc_dist_from_prev_cm", "mean"),
                    avg_vert_shift=("vert_shift_cm", "mean"),
                    avg_horiz_shift=("horiz_shift_cm", "mean"),
                ).reset_index().sort_values("n", ascending=False).head(20)
                for r in g2.itertuples():
                    combos2.append({
                        "pair": f"{r.same_pa_prev_pitch_type} → {r.pitch_type}",
                        "from": r.same_pa_prev_pitch_type,
                        "to": r.pitch_type,
                        "n": int(r.n),
                        "pct": round(int(r.n) / n_seq2 * 100, 1),
                        "whiff_rate": _rate_metric(int(r.whiffs), int(r.swings)),
                        "strike_rate": _rate_metric(int(r.strikes), int(r.n)),
                        "avg_rv": _safe_float(r.avg_rv, 4),
                        "avg_speed_diff_kmh": _safe_float(r.avg_spd_diff, 1),
                        "avg_loc_dist_cm": _safe_float(r.avg_loc_dist, 1),
                        "avg_vert_shift_cm": _safe_float(r.avg_vert_shift, 1),
                        "avg_horiz_shift_cm": _safe_float(r.avg_horiz_shift, 1),
                    })

            # Top 3-pitch combos (strictly same PA, same pitcher, same batter)
            seq3 = d[d["same_pa_prev2_pitch_type"].notna() & d["same_pa_prev_pitch_type"].notna()]
            n_seq3 = len(seq3)
            combos3 = []
            if n_seq3 > 0:
                g3 = seq3.groupby(["same_pa_prev2_pitch_type", "same_pa_prev_pitch_type", "pitch_type"]).agg(
                    n=("pitch_rv", "size"),
                    whiffs=("is_whiff", "sum"),
                    swings=("is_swing", "sum"),
                    avg_rv=("pitch_rv", "mean"),
                ).reset_index().sort_values("n", ascending=False).head(15)
                for r in g3.itertuples():
                    combos3.append({
                        "triple": f"{r.same_pa_prev2_pitch_type} → {r.same_pa_prev_pitch_type} → {r.pitch_type}",
                        "n": int(r.n),
                        "pct": round(int(r.n) / n_seq3 * 100, 1),
                        "whiff_rate": _rate_metric(int(r.whiffs), int(r.swings)),
                        "avg_rv": _safe_float(r.avg_rv, 4),
                    })

            # Full PA pitch-type sequence patterns
            pa_patterns = []
            if not d.empty:
                pa_seqs = d.sort_values(["pa_id", "pa_pitch_seq"]).groupby("pa_id").agg(
                    pattern=("pitch_type", lambda s: " → ".join(s.fillna("미상").astype(str).tolist())),
                    pitches=("pa_pitch_seq", "size"),
                    outcome=("pa_outcome_category", "last"),
                ).reset_index()
                gp = pa_seqs.groupby("pattern").agg(
                    n=("pa_id", "size"),
                    so=("outcome", lambda s: int((s == "SO").sum())),
                    hits=("outcome", lambda s: int(s.isin(["1B", "2B", "3B", "HR"]).sum())),
                    outs=("outcome", lambda s: int(s.isin(["OUT", "GDP", "SO", "SH"]).sum())),
                ).reset_index().sort_values("n", ascending=False).head(15)
                for r in gp.itertuples():
                    pa_patterns.append({
                        "pattern": r.pattern,
                        "n": int(r.n),
                        "so_rate": _rate_metric(int(r.so), int(r.n)),
                        "hit_rate": _rate_metric(int(r.hits), int(r.n)),
                        "out_rate": _rate_metric(int(r.outs), int(r.n)),
                    })

            # First pitch type vs PA outcome
            first_p = d[d["is_first_pitch"] == True]
            first_pitch_stats = []
            for pt in pts_present:
                sub = first_p[first_p["pitch_type"] == pt]
                if sub.empty:
                    continue
                cnt = len(sub)
                # Map PA final outcome of those PAs
                pa_ids = set(sub["pa_id"].unique())
                pa_end = d[d["pa_id"].isin(pa_ids) & (d["is_pa_last_pitch"] == True)]
                first_pitch_stats.append({
                    "pitch_type": pt,
                    "n": cnt,
                    "usage_pct": round(cnt / len(first_p) * 100, 1) if len(first_p) > 0 else 0.0,
                    "first_strike_rate": _rate_metric(int(sub["is_strike_gained"].sum()), cnt),
                    "pa_stats": _pa_stats_from_pitches(pa_end),
                })

            # Putaway pitch (2-strike final pitch) by pitch type & zone
            putaway = d[d["is_putaway_pitch"] == True]
            putaway_stats = []
            for pt in pts_present:
                sub = putaway[putaway["pitch_type"] == pt]
                if sub.empty:
                    continue
                cnt = len(sub)
                so_n = int((sub["pa_outcome_category"] == "SO").sum())
                putaway_stats.append({
                    "pitch_type": pt,
                    "n": cnt,
                    "usage_pct": round(cnt / len(putaway) * 100, 1) if len(putaway) > 0 else 0.0,
                    "so_rate": _rate_metric(so_n, cnt),
                    "whiff_rate": _rate_metric(int(sub["is_whiff"].sum()), int(sub["is_swing"].sum())),
                    "in_zone_rate": _rate_metric(int(sub["in_strike_zone"].sum()), cnt),
                    "avg_plate_x": _safe_float(sub["plate_x_ft"].mean(), 2),
                    "avg_plate_z": _safe_float(sub["plate_z_ft"].mean(), 2),
                    "avg_rv": _safe_float(sub["pitch_rv"].mean(), 4),
                })

            # Next pitch selection by previous pitch result
            by_prev_result = []
            for pr in ["called_strike", "ball", "swinging_strike", "foul"]:
                sub = seq2[seq2["same_pa_prev_pitch_result"] == pr]
                if sub.empty:
                    continue
                cn = len(sub)
                vc = sub["pitch_type"].value_counts()
                row: dict[str, Any] = {
                    "prev_result": pr,
                    "n": cn,
                    "repeat_rate": _rate_metric(int(sub["is_same_pitch_repeat"].sum()), cn),
                }
                for pt in PITCH_TYPE_ORDER[:8]:
                    row[pt] = round(int(vc.get(pt, 0)) / cn * 100, 1)
                by_prev_result.append(row)

            # Repeat vs Switch & Tunnel/Location Shift metrics
            rep_sub = seq2[seq2["is_same_pitch_repeat"] == True]
            sw_sub = seq2[seq2["is_same_pitch_repeat"] == False]
            diff_speed = sw_sub["speed_diff_from_prev_kmh"].abs()

            return {
                "n_seq2": n_seq2,
                "n_seq3": n_seq3,
                "pitch_types": pts_present,
                "transition_matrix": matrix,
                "combos_2": combos2,
                "combos_3": combos3,
                "pa_patterns": pa_patterns,
                "first_pitch": first_pitch_stats,
                "putaway": putaway_stats,
                "by_prev_result": by_prev_result,
                "repeat_vs_switch": {
                    "repeat_n": len(rep_sub),
                    "repeat_pct": round(len(rep_sub) / n_seq2 * 100, 1) if n_seq2 > 0 else None,
                    "repeat_whiff": _rate_metric(int(rep_sub["is_whiff"].sum()), int(rep_sub["is_swing"].sum())),
                    "repeat_avg_rv": _safe_float(rep_sub["pitch_rv"].mean(), 4),
                    "switch_n": len(sw_sub),
                    "switch_whiff": _rate_metric(int(sw_sub["is_whiff"].sum()), int(sw_sub["is_swing"].sum())),
                    "switch_avg_rv": _safe_float(sw_sub["pitch_rv"].mean(), 4),
                    "avg_abs_speed_diff_switch_kmh": _safe_float(diff_speed.mean(), 1),
                    "avg_loc_dist_cm": _safe_float(seq2["loc_dist_from_prev_cm"].mean(), 1),
                    "avg_abs_vert_shift_cm": _safe_float(seq2["vert_shift_cm"].abs().mean(), 1),
                    "avg_abs_horiz_shift_cm": _safe_float(seq2["horiz_shift_cm"].abs().mean(), 1),
                },
            }

        return {
            "primary": build_seq_stats(df),
            "regular_season_comparison": build_seq_stats(df_reg),
        }

    # ==========================================================
    # 04. PITCHER ANALYSIS
    # ==========================================================
    def get_pitcher_analysis(self, pitcher_id: str, fp: FilterParams) -> dict[str, Any]:
        fp_p = FilterParams(**asdict(fp))
        fp_p.pitcher_id = pitcher_id
        df_ks = self.apply_filters(fp_p, override_dataset="KS2026")
        df_reg = self.apply_filters(fp_p, override_dataset="REG2026")

        p_meta = self.df_players[self.df_players["player_id"] == pitcher_id]
        meta = p_meta.iloc[0].to_dict() if not p_meta.empty else {"player_id": pitcher_id}

        n_ks = len(df_ks)
        n_reg = len(df_reg)
        pts = [p for p in PITCH_TYPE_ORDER if (p in set(df_ks["pitch_type"])) or (p in set(df_reg["pitch_type"]))]

        repertoire = []
        for pt in pts:
            sk = df_ks[df_ks["pitch_type"] == pt]
            sr = df_reg[df_reg["pitch_type"] == pt]
            ck, cr = len(sk), len(sr)
            uk = round(ck / n_ks * 100, 1) if n_ks > 0 else 0.0
            ur = round(cr / n_reg * 100, 1) if n_reg > 0 else 0.0
            repertoire.append({
                "pitch_type": pt,
                "ks_n": ck, "ks_den": n_ks, "ks_usage_pct": uk,
                "reg_n": cr, "reg_den": n_reg, "reg_usage_pct": ur,
                "usage_diff_pp": round(uk - ur, 1),
                "ks_speed": _safe_float(sk["speed_kmh"].mean(), 1),
                "reg_speed": _safe_float(sr["speed_kmh"].mean(), 1),
                "speed_diff": _safe_float((sk["speed_kmh"].mean() - sr["speed_kmh"].mean()) if (ck > 0 and cr > 0) else None, 1),
                "ks_pfx_x": _safe_float(sk["pfx_x_cm"].mean(), 1),
                "ks_pfx_z": _safe_float(sk["pfx_z_cm"].mean(), 1),
                "reg_pfx_x": _safe_float(sr["pfx_x_cm"].mean(), 1),
                "reg_pfx_z": _safe_float(sr["pfx_z_cm"].mean(), 1),
                "ks_rel_x": _safe_float(sk["release_x_ft"].mean(), 2),
                "ks_rel_z": _safe_float(sk["release_z_ft"].mean(), 2),
                "reg_rel_x": _safe_float(sr["release_x_ft"].mean(), 2),
                "reg_rel_z": _safe_float(sr["release_z_ft"].mean(), 2),
                "ks_whiff": _rate_metric(int(sk["is_whiff"].sum()), int(sk["is_swing"].sum())),
                "reg_whiff": _rate_metric(int(sr["is_whiff"].sum()), int(sr["is_swing"].sum())),
                "ks_strike": _rate_metric(int(sk["is_strike_gained"].sum()), ck),
                "reg_strike": _rate_metric(int(sr["is_strike_gained"].sum()), cr),
                "ks_avg_rv": _safe_float(sk["pitch_rv"].mean(), 4),
                "reg_avg_rv": _safe_float(sr["pitch_rv"].mean(), 4),
            })

        # Platoon splits (vs LHB / vs RHB)
        platoon = {}
        for hand in ["L", "R"]:
            sk = df_ks[df_ks["batter_bats"] == hand]
            sr = df_reg[df_reg["batter_bats"] == hand]
            platoon[hand] = {
                "ks_n": len(sk),
                "ks_whiff": _rate_metric(int(sk["is_whiff"].sum()), int(sk["is_swing"].sum())),
                "ks_strike": _rate_metric(int(sk["is_strike_gained"].sum()), len(sk)),
                "ks_pa": _pa_stats_from_pitches(sk),
                "reg_n": len(sr),
                "reg_whiff": _rate_metric(int(sr["is_whiff"].sum()), int(sr["is_swing"].sum())),
                "reg_strike": _rate_metric(int(sr["is_strike_gained"].sum()), len(sr)),
                "reg_pa": _pa_stats_from_pitches(sr),
            }

        # Times Through Order (TTO 1, 2, 3+)
        tto_rows = []
        for tto_v, lbl in [(1, "1회전"), (2, "2회전"), (3, "3회전+")]:
            sk = df_ks[df_ks["times_through_order"] == tto_v] if tto_v < 3 else df_ks[df_ks["times_through_order"] >= 3]
            sr = df_reg[df_reg["times_through_order"] == tto_v] if tto_v < 3 else df_reg[df_reg["times_through_order"] >= 3]
            tto_rows.append({
                "tto": lbl,
                "ks_n": len(sk), "ks_speed": _safe_float(sk["speed_kmh"].mean(), 1),
                "ks_whiff": _rate_metric(int(sk["is_whiff"].sum()), int(sk["is_swing"].sum())),
                "ks_rv": _safe_float(sk["pitch_rv"].mean(), 4),
                "reg_n": len(sr), "reg_speed": _safe_float(sr["speed_kmh"].mean(), 1),
                "reg_whiff": _rate_metric(int(sr["is_whiff"].sum()), int(sr["is_swing"].sum())),
                "reg_rv": _safe_float(sr["pitch_rv"].mean(), 4),
            })

        # Cumulative pitch count bins in game (1-25, 26-50, 51-75, 76+)
        pc_bins = []
        for lo, hi, lbl in [(1, 25, "1-25구"), (26, 50, "26-50구"), (51, 75, "51-75구"), (76, 999, "76구+")]:
            sk = df_ks[(df_ks["pitcher_game_pitch_count"] >= lo) & (df_ks["pitcher_game_pitch_count"] <= hi)]
            sr = df_reg[(df_reg["pitcher_game_pitch_count"] >= lo) & (df_reg["pitcher_game_pitch_count"] <= hi)]
            pc_bins.append({
                "bin": lbl,
                "ks_n": len(sk), "ks_speed": _safe_float(sk["speed_kmh"].mean(), 1),
                "ks_whiff": _rate_metric(int(sk["is_whiff"].sum()), int(sk["is_swing"].sum())),
                "reg_n": len(sr), "reg_speed": _safe_float(sr["speed_kmh"].mean(), 1),
                "reg_whiff": _rate_metric(int(sr["is_whiff"].sum()), int(sr["is_swing"].sum())),
            })

        # By Catcher breakdown
        by_catcher = []
        for cid, grp in df_ks.groupby("catcher_id"):
            cname = grp["catcher_name"].iloc[0]
            vc = grp["pitch_type"].value_counts()
            cn = len(grp)
            mix = {pt: round(int(vc.get(pt, 0)) / cn * 100, 1) for pt in pts}
            by_catcher.append({
                "catcher_id": cid, "catcher_name": cname, "ks_n": cn,
                "mix": mix,
                "whiff": _rate_metric(int(grp["is_whiff"].sum()), int(grp["is_swing"].sum())),
                "avg_rv": _safe_float(grp["pitch_rv"].mean(), 4),
            })

        # By Count mix (KS vs REG)
        by_count = []
        for c_str in COUNT_ORDER:
            sk = df_ks[df_ks["count_before"] == c_str]
            sr = df_reg[df_reg["count_before"] == c_str]
            if sk.empty and sr.empty:
                continue
            row = {"count": c_str, "ks_n": len(sk), "reg_n": len(sr)}
            vc_k = sk["pitch_type"].value_counts()
            for pt in pts:
                row[pt] = round(int(vc_k.get(pt, 0)) / len(sk) * 100, 1) if len(sk) > 0 else 0.0
            by_count.append(row)

        # Scatter points for Movement & Release plots (sample up to 400 reg + all KS)
        scatter_ks = [
            {
                "pitch_type": r.pitch_type, "speed": _safe_float(r.speed_kmh, 1),
                "pfx_x": _safe_float(r.pfx_x_cm, 1), "pfx_z": _safe_float(r.pfx_z_cm, 1),
                "rel_x": _safe_float(r.release_x_ft, 2), "rel_z": _safe_float(r.release_z_ft, 2),
                "plate_x": _safe_float(r.plate_x_ft, 2), "plate_z": _safe_float(r.plate_z_ft, 2),
                "result": r.pitch_result, "raw_record_id": r.raw_record_id,
            }
            for r in df_ks.itertuples()
        ]

        return {
            "player": meta,
            "ks_n": n_ks,
            "reg_n": n_reg,
            "repertoire": repertoire,
            "platoon": platoon,
            "tto": tto_rows,
            "pitch_count_bins": pc_bins,
            "by_catcher": by_catcher,
            "by_count": by_count,
            "scatter_ks": scatter_ks,
            "location_heatmap_ks": self._build_location_heatmap(df_ks),
            "location_heatmap_reg": self._build_location_heatmap(df_reg),
        }

    # ==========================================================
    # 05. BATTER ANALYSIS
    # ==========================================================
    def get_batter_analysis(self, batter_id: str, fp: FilterParams) -> dict[str, Any]:
        fp_b = FilterParams(**asdict(fp))
        fp_b.batter_id = batter_id
        df_ks = self.apply_filters(fp_b, override_dataset="KS2026")
        df_reg = self.apply_filters(fp_b, override_dataset="REG2026")

        b_meta = self.df_players[self.df_players["player_id"] == batter_id]
        meta = b_meta.iloc[0].to_dict() if not b_meta.empty else {"player_id": batter_id}

        pts = [p for p in PITCH_TYPE_ORDER if (p in set(df_ks["pitch_type"])) or (p in set(df_reg["pitch_type"]))]
        by_pitch_type = []
        for pt in pts:
            sk = df_ks[df_ks["pitch_type"] == pt]
            sr = df_reg[df_reg["pitch_type"] == pt]
            by_pitch_type.append({
                "pitch_type": pt,
                "ks_n": len(sk),
                "ks_swing": _rate_metric(int(sk["is_swing"].sum()), len(sk)),
                "ks_whiff": _rate_metric(int(sk["is_whiff"].sum()), int(sk["is_swing"].sum())),
                "ks_avg_rv": _safe_float(sk["pitch_rv"].mean(), 4),
                "ks_pa": _pa_stats_from_pitches(sk),
                "reg_n": len(sr),
                "reg_swing": _rate_metric(int(sr["is_swing"].sum()), len(sr)),
                "reg_whiff": _rate_metric(int(sr["is_whiff"].sum()), int(sr["is_swing"].sum())),
                "reg_avg_rv": _safe_float(sr["pitch_rv"].mean(), 4),
                "reg_pa": _pa_stats_from_pitches(sr),
            })

        # Zone discipline (Inside Zone vs Chase outside zone)
        def zone_disc(d: pd.DataFrame) -> dict[str, Any]:
            inz = d[d["in_strike_zone"] == True]
            outz = d[d["in_strike_zone"] == False]
            return {
                "n": len(d),
                "zone_swing_pct": _rate_metric(int(inz["is_swing"].sum()), len(inz)),
                "zone_whiff_pct": _rate_metric(int(inz["is_whiff"].sum()), int(inz["is_swing"].sum())),
                "chase_pct": _rate_metric(int(outz["is_swing"].sum()), len(outz)),
                "chase_whiff_pct": _rate_metric(int(outz["is_whiff"].sum()), int(outz["is_swing"].sum())),
            }

        # Speed bands (<130, 130-140, 140-148, 148+)
        speed_bands = []
        for lo, hi, lbl in [(0, 129.9, "<130 km/h"), (130, 139.9, "130-140"), (140, 147.9, "140-148"), (148, 200, "148+ km/h")]:
            sk = df_ks[(df_ks["speed_kmh"] >= lo) & (df_ks["speed_kmh"] <= hi)]
            sr = df_reg[(df_reg["speed_kmh"] >= lo) & (df_reg["speed_kmh"] <= hi)]
            speed_bands.append({
                "band": lbl,
                "ks_n": len(sk), "ks_swing": _rate_metric(int(sk["is_swing"].sum()), len(sk)),
                "ks_whiff": _rate_metric(int(sk["is_whiff"].sum()), int(sk["is_swing"].sum())),
                "ks_pa": _pa_stats_from_pitches(sk),
                "reg_n": len(sr), "reg_swing": _rate_metric(int(sr["is_swing"].sum()), len(sr)),
                "reg_whiff": _rate_metric(int(sr["is_whiff"].sum()), int(sr["is_swing"].sum())),
                "reg_pa": _pa_stats_from_pitches(sr),
            })

        # Platoon splits (vs LHP / vs RHP)
        platoon = {}
        for hand in ["L", "R"]:
            sk = df_ks[df_ks["pitcher_throws"] == hand]
            sr = df_reg[df_reg["pitcher_throws"] == hand]
            platoon[hand] = {
                "ks_n": len(sk), "ks_whiff": _rate_metric(int(sk["is_whiff"].sum()), int(sk["is_swing"].sum())),
                "ks_pa": _pa_stats_from_pitches(sk),
                "reg_n": len(sr), "reg_whiff": _rate_metric(int(sr["is_whiff"].sum()), int(sr["is_swing"].sum())),
                "reg_pa": _pa_stats_from_pitches(sr),
            }

        # By Count
        by_count = []
        for c_str in COUNT_ORDER:
            sk = df_ks[df_ks["count_before"] == c_str]
            sr = df_reg[df_reg["count_before"] == c_str]
            if sk.empty and sr.empty:
                continue
            by_count.append({
                "count": c_str,
                "ks_n": len(sk), "ks_swing": _rate_metric(int(sk["is_swing"].sum()), len(sk)),
                "ks_whiff": _rate_metric(int(sk["is_whiff"].sum()), int(sk["is_swing"].sum())),
                "reg_n": len(sr), "reg_swing": _rate_metric(int(sr["is_swing"].sum()), len(sr)),
                "reg_whiff": _rate_metric(int(sr["is_whiff"].sum()), int(sr["is_swing"].sum())),
            })

        # Sequence combos faced (top 10 in KS)
        seq_faced = []
        s2 = df_ks[df_ks["same_pa_prev_pitch_type"].notna()]
        if not s2.empty:
            g = s2.groupby(["same_pa_prev_pitch_type", "pitch_type"]).agg(
                n=("pitch_rv", "size"),
                swings=("is_swing", "sum"),
                whiffs=("is_whiff", "sum"),
                avg_rv=("pitch_rv", "mean"),
            ).reset_index().sort_values("n", ascending=False).head(10)
            for r in g.itertuples():
                seq_faced.append({
                    "pair": f"{r.same_pa_prev_pitch_type} → {r.pitch_type}",
                    "n": int(r.n),
                    "swing": _rate_metric(int(r.swings), int(r.n)),
                    "whiff": _rate_metric(int(r.whiffs), int(r.swings)),
                    "avg_rv": _safe_float(r.avg_rv, 4),
                })

        return {
            "player": meta,
            "ks_summary": {"pitches": len(df_ks), "pa_stats": _pa_stats_from_pitches(df_ks), "discipline": zone_disc(df_ks)},
            "reg_summary": {"pitches": len(df_reg), "pa_stats": _pa_stats_from_pitches(df_reg), "discipline": zone_disc(df_reg)},
            "by_pitch_type": by_pitch_type,
            "speed_bands": speed_bands,
            "platoon": platoon,
            "by_count": by_count,
            "seq_faced": seq_faced,
            "zone_grid_ks": self._build_location_heatmap(df_ks),
            "zone_grid_reg": self._build_location_heatmap(df_reg),
        }

    # ==========================================================
    # 06. CATCHER ANALYSIS
    # ==========================================================
    def get_catcher_analysis(self, catcher_id: str | None, fp: FilterParams) -> dict[str, Any]:
        # Summary of all 4 KS catchers + detailed drill-down on selected catcher
        all_c_summary = []
        for cid, grp in self.df_ks.groupby("catcher_id"):
            cname = grp["catcher_name"].iloc[0]
            team = grp["fielding_team"].iloc[0]
            reg_c = self.df_reg[self.df_reg["catcher_id"] == cid]
            mcol = f"model_{fp.model_key}_category"
            aligned_n = int((grp[mcol] == "aligned").sum())
            eval_n = int((grp[mcol] != "insufficient_data").sum())
            all_c_summary.append({
                "catcher_id": cid,
                "catcher_name": cname,
                "team": team,
                "ks_n": len(grp),
                "reg_n": len(reg_c),
                "whiff": _rate_metric(int(grp["is_whiff"].sum()), int(grp["is_swing"].sum())),
                "strike": _rate_metric(int(grp["is_strike_gained"].sum()), len(grp)),
                "model_aligned_rate": _rate_metric(aligned_n, eval_n),
            })
        all_c_summary.sort(key=lambda x: x["ks_n"], reverse=True)

        target_cid = catcher_id or (all_c_summary[0]["catcher_id"] if all_c_summary else None)
        fp_c = FilterParams(**asdict(fp))
        fp_c.catcher_id = target_cid
        df_ks = self.apply_filters(fp_c, override_dataset="KS2026")
        df_reg = self.apply_filters(fp_c, override_dataset="REG2026")

        n_ks, n_reg = len(df_ks), len(df_reg)
        pts = [p for p in PITCH_TYPE_ORDER if (p in set(df_ks["pitch_type"])) or (p in set(df_reg["pitch_type"]))]

        # Pitch mix KS vs REG
        pitch_mix = []
        for pt in pts:
            ck = int((df_ks["pitch_type"] == pt).sum())
            cr = int((df_reg["pitch_type"] == pt).sum())
            uk = round(ck / n_ks * 100, 1) if n_ks > 0 else 0.0
            ur = round(cr / n_reg * 100, 1) if n_reg > 0 else 0.0
            pitch_mix.append({"pitch_type": pt, "ks_n": ck, "ks_pct": uk, "reg_n": cr, "reg_pct": ur, "diff_pp": round(uk - ur, 1)})

        # High-leverage (RISP) vs Empty bases
        risp_ks = df_ks[(df_ks["on_2b"] == 1) | (df_ks["on_3b"] == 1)]
        empty_ks = df_ks[df_ks["base_state"] == "000"]
        crisis_mix = []
        for pt in pts:
            c_risp = int((risp_ks["pitch_type"] == pt).sum())
            c_emp = int((empty_ks["pitch_type"] == pt).sum())
            crisis_mix.append({
                "pitch_type": pt,
                "risp_n": c_risp, "risp_den": len(risp_ks), "risp_pct": round(c_risp / len(risp_ks) * 100, 1) if len(risp_ks) > 0 else 0.0,
                "empty_n": c_emp, "empty_den": len(empty_ks), "empty_pct": round(c_emp / len(empty_ks) * 100, 1) if len(empty_ks) > 0 else 0.0,
            })

        # Same-pitcher comparison across different catchers (controlling for pitcher identity!)
        same_pitcher_cmp = []
        for pid, pgrp in self.df_ks.groupby("pitcher_id"):
            if pgrp["catcher_id"].nunique() >= 2:
                pname = pgrp["pitcher_name"].iloc[0]
                team = pgrp["fielding_team"].iloc[0]
                by_c = []
                for cid, cgrp in pgrp.groupby("catcher_id"):
                    cn = len(cgrp)
                    vc = cgrp["pitch_type"].value_counts()
                    top_mix = {pt: round(int(vc.get(pt, 0)) / cn * 100, 1) for pt in PITCH_TYPE_ORDER[:6] if vc.get(pt, 0) > 0}
                    by_c.append({
                        "catcher_id": cid, "catcher_name": cgrp["catcher_name"].iloc[0],
                        "n": cn, "mix": top_mix,
                        "whiff": _rate_metric(int(cgrp["is_whiff"].sum()), int(cgrp["is_swing"].sum())),
                    })
                same_pitcher_cmp.append({"pitcher_id": pid, "pitcher_name": pname, "team": team, "catchers": by_c})

        # Pitcher-catcher pairings for this catcher
        pairings = []
        for pid, grp in df_ks.groupby("pitcher_id"):
            mcol = f"model_{fp.model_key}_category"
            al = int((grp[mcol] == "aligned").sum())
            ev = int((grp[mcol] != "insufficient_data").sum())
            pairings.append({
                "pitcher_id": pid,
                "pitcher_name": grp["pitcher_name"].iloc[0],
                "n": len(grp),
                "top_pitch": grp["pitch_type"].value_counts().index[0] if len(grp) > 0 else None,
                "whiff": _rate_metric(int(grp["is_whiff"].sum()), int(grp["is_swing"].sum())),
                "model_aligned": _rate_metric(al, ev),
            })
        pairings.sort(key=lambda x: x["n"], reverse=True)

        # First pitch & putaway mix for this catcher
        fp_sub = df_ks[df_ks["is_first_pitch"] == True]
        pa_sub = df_ks[df_ks["is_putaway_pitch"] == True]
        situation_patterns = {
            "first_pitch": [{"pitch_type": k, "n": int(v), "pct": round(int(v) / len(fp_sub) * 100, 1)} for k, v in fp_sub["pitch_type"].value_counts().items()] if len(fp_sub) > 0 else [],
            "putaway": [{"pitch_type": k, "n": int(v), "pct": round(int(v) / len(pa_sub) * 100, 1)} for k, v in pa_sub["pitch_type"].value_counts().items()] if len(pa_sub) > 0 else [],
        }

        return {
            "caveat": "실제 구종 선택은 투수·포수·벤치(사인/전력분석)의 공동 의사결정일 수 있으며, 포수 개인의 선택이나 인과적 효과로 단정할 수 없습니다.",
            "all_catchers": all_c_summary,
            "selected_catcher_id": target_cid,
            "ks_n": n_ks,
            "reg_n": n_reg,
            "pitch_mix": pitch_mix,
            "crisis_mix": crisis_mix,
            "situation_patterns": situation_patterns,
            "pairings": pairings,
            "same_pitcher_comparison": same_pitcher_cmp,
            "sequence_preview": self.get_sequence_analysis(fp_c)["primary"]["transition_matrix"],
        }

    # ==========================================================
    # 07. MODEL COMPARISON
    # ==========================================================
    def get_model_comparison(self, fp: FilterParams) -> dict[str, Any]:
        df = self.apply_filters(fp, override_dataset="KS2026")
        n = len(df)

        # Filtered category counts for Model A, B, C
        cats = {}
        for mk in ["a", "b", "c"]:
            col = f"model_{mk}_category"
            vc = df[col].value_counts().to_dict() if n > 0 else {}
            cats[mk] = {
                "aligned": int(vc.get("aligned", 0)),
                "divergent": int(vc.get("divergent", 0)),
                "uncertain": int(vc.get("uncertain", 0)),
                "insufficient_data": int(vc.get("insufficient_data", 0)),
                "total": n,
                "mean_rv_diff": _safe_float(df[f"model_{mk}_rv_diff"].mean(), 5) if n > 0 else None,
            }

        # Filtered A -> B -> C explanation transition
        a_div = df[df["model_a_category"] == "divergent"] if n > 0 else df
        transitions = {
            "a_divergent": len(a_div),
            "explained_by_b": int(a_div["model_b_category"].isin(["aligned", "uncertain"]).sum()) if len(a_div) > 0 else 0,
            "explained_by_c": int(a_div["model_c_category"].isin(["aligned", "uncertain"]).sum()) if len(a_div) > 0 else 0,
            "explained_by_b_or_c": int((a_div["model_b_category"].isin(["aligned", "uncertain"]) | a_div["model_c_category"].isin(["aligned", "uncertain"])).sum()) if len(a_div) > 0 else 0,
            "unexplained_all_abc": int(((df["model_a_category"] == "divergent") & (df["model_b_category"] == "divergent") & (df["model_c_category"] == "divergent")).sum()) if n > 0 else 0,
        }

        # Unexplained / notable divergent pitches list (for follow-up journalism / interview candidates)
        notable = df[
            (df["model_a_category"] == "divergent")
            & (df["model_b_category"] == "divergent")
            & (df["model_c_category"] == "divergent")
        ].sort_values("model_c_rv_diff", ascending=False).head(30)

        # By pitcher alignment summary (Model C)
        by_pitcher = []
        if n > 0:
            for pid, grp in df.groupby("pitcher_id"):
                vc = grp["model_c_category"].value_counts()
                by_pitcher.append({
                    "pitcher_id": pid,
                    "pitcher_name": grp["pitcher_name"].iloc[0],
                    "team": grp["fielding_team"].iloc[0],
                    "n": len(grp),
                    "aligned": int(vc.get("aligned", 0)),
                    "uncertain": int(vc.get("uncertain", 0)),
                    "divergent": int(vc.get("divergent", 0)),
                    "insufficient": int(vc.get("insufficient_data", 0)),
                    "mean_rv_diff_c": _safe_float(grp["model_c_rv_diff"].mean(), 5),
                })
            by_pitcher.sort(key=lambda x: x["n"], reverse=True)

        return {
            "filtered_n": n,
            "metrics": self.model_metrics,
            "filtered_categories": cats,
            "filtered_transitions": transitions,
            "by_pitcher": by_pitcher,
            "interview_candidates": self._serialize_pitches(notable),
        }

    # ==========================================================
    # 08. DATA EXPLORER & EXPORT
    # ==========================================================
    def query_pitches_page(
        self,
        fp: FilterParams,
        page: int = 1,
        page_size: int = 50,
        sort_by: str = "game_pitch_seq",
        sort_dir: str = "asc",
    ) -> dict[str, Any]:
        df = self.apply_filters(fp)
        total = len(df)
        if sort_by in df.columns:
            df = df.sort_values(sort_by, ascending=(sort_dir != "desc"), kind="mergesort")
        start = max(0, (page - 1) * page_size)
        end = start + page_size
        page_df = df.iloc[start:end]
        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": max(1, (total + page_size - 1) // page_size),
            "rows": self._serialize_pitches(page_df),
        }

    def export_csv_bytes(self, fp: FilterParams, columns: list[str] | None = None) -> bytes:
        df = self.apply_filters(fp)
        if columns:
            valid_cols = [c for c in columns if c in df.columns]
            if valid_cols:
                df = df[valid_cols]
        buf = io.StringIO()
        # Preserve filter conditions & analysis criteria in header comments
        buf.write(f"# INTUITION LAB CSV Export | rows={len(df)} | filters={json.dumps(fp.to_clean_dict(), ensure_ascii=False)}\n")
        df.to_csv(buf, index=False)
        return buf.getvalue().encode("utf-8-sig")

    def get_data_meta_bundle(self) -> dict[str, Any]:
        # Missingness summary for KS & REG
        missing = []
        for col in self.df_ks.columns:
            k_null = int(self.df_ks[col].isna().sum())
            r_null = int(self.df_reg[col].isna().sum())
            if k_null > 0 or r_null > 0:
                missing.append({
                    "column": col,
                    "ks_nulls": k_null,
                    "ks_null_pct": round(k_null / len(self.df_ks) * 100, 2),
                    "reg_nulls": r_null,
                    "reg_null_pct": round(r_null / len(self.df_reg) * 100, 2),
                })

        docs_text = {}
        for fn in ["DATA_COLLECTION_REPORT.md", "DATA_QUALITY_REPORT.md", "SOURCE_MANIFEST.md"]:
            p = DOCS_DIR / fn
            if p.exists():
                docs_text[fn] = p.read_text(encoding="utf-8")

        return {
            "data_dictionary": self.data_dict,
            "validation_summary": self.val_summary,
            "missingness": missing,
            "games": self.df_meta.to_dict(orient="records"),
            "plate_appearances_ks": self.df_pa.fillna("").to_dict(orient="records"),
            "players": self.df_players.fillna("").to_dict(orient="records"),
            "docs": docs_text,
        }

    def _serialize_pitches(self, df: pd.DataFrame) -> list[dict[str, Any]]:
        if df.empty:
            return []
        cols = [
            "dataset", "game_id", "game_date", "series_game", "stadium", "home_team", "away_team",
            "inning", "top_bot", "batting_team", "fielding_team",
            "home_score_before", "away_score_before", "score_diff_pitching_team",
            "outs_before", "on_1b", "on_2b", "on_3b", "base_state",
            "pitcher_id", "pitcher_name", "pitcher_throws",
            "batter_id", "batter_name", "batter_bats", "catcher_id", "catcher_name",
            "game_pitch_seq", "pa_id", "pa_pitch_seq", "pitcher_game_pitch_count", "times_through_order",
            "balls_before", "strikes_before", "balls_after", "strikes_after", "count_before", "count_after",
            "pitch_type", "pitch_type_code", "same_pa_prev_pitch_type", "speed_kmh",
            "plate_x_ft", "plate_y_ft", "plate_z_ft", "sz_top_ft", "sz_bot_ft",
            "in_strike_zone", "zone_cell", "zone_batter_rel",
            "pitch_result_raw", "pitch_result", "pitch_result_text",
            "is_swing", "is_whiff", "is_in_play", "is_strike_gained", "is_pa_last_pitch",
            "pa_result_text", "pa_outcome_category", "fielding_position",
            "pfx_x_cm", "pfx_z_cm", "release_x_ft", "release_y_ft", "release_z_ft",
            "vx0_fps", "vy0_fps", "vz0_fps", "ax_fps2", "ay_fps2", "az_fps2", "flight_time_sec",
            "pitch_rv", "raw_record_id", "cross_validation_status",
            "model_a_rec_type", "model_a_category", "model_a_rv_diff",
            "model_b_rec_type", "model_b_category", "model_b_rv_diff",
            "model_c_rec_type", "model_c_rec_code", "model_c_category", "model_c_rv_diff",
            "model_c_rec_rv", "model_c_actual_rv", "model_c_se_diff", "model_c_rv_residual",
            "model_a_rv_residual", "model_b_rv_residual",
            "selection_prob_actual", "selection_prob_top_type", "selection_prob_top", "surprise_index",
            # v3.0 720G Two-Axis & 3-Perspective Fields
            "v3_actual_exp_rv", "v3_actual_se_rv", "v3_actual_ci95_lo", "v3_actual_ci95_hi",
            "v3_actual_zone_prob", "v3_is_top1_match", "v3_actual_rank", "v3_n_candidates",
            "v3_rv_gap_from_best", "v3_rarity_tier", "v3_raw_sample_n", "v3_batter_sample_n",
            "v3_h2h_sample_n", "v3_effective_sample_n", "v3_se_diff", "v3_prob_actual_better",
            "v3_reliability_tier", "v3_comparable", "v3_stuff_cluster_label",
            "v3_batter_vuln_rv", "v3_seq2_rv_lift", "v3_seq3_rv_lift", "v3_catcher_seq_rv",
            "v3_flight_time_diff_ms",
            "m272_rec_type", "m272_actual_exp_rv", "m272_se_diff", "m272_actual_rank", "m272_rv_gap",
            "v4_p1_prob", "v4_p2_prob", "v4_p3_prob", "v4_p4_prob", "v4_catcher_shift_pp",
        ]
        cols.extend(c for c in df.columns if c.startswith("v5_"))
        avail = [c for c in cols if c in df.columns]
        # Replace NaN/inf with None cleanly via pandas json roundtrip or dict clean
        sub = df[avail]
        return json.loads(sub.to_json(orient="records", force_ascii=False))

    # ==========================================================
    # 09. PERSPECTIVE — ONE PITCH, THREE PERSPECTIVES
    # ==========================================================
    def get_perspective_analysis(self, raw_record_id: str) -> dict[str, Any]:
        sub = self.df_ks[self.df_ks["raw_record_id"] == raw_record_id]
        if sub.empty:
            return {"error": "pitch_not_found"}
        row = sub.iloc[0]
        gid = row["game_id"]
        pa_id = row["pa_id"]
        pid = row["pitcher_id"]
        bid = row["batter_id"]
        cid = row["catcher_id"]
        seq = int(row["game_pitch_seq"])
        cnt = row["count_before"]
        bats = row["batter_bats"]

        df_g = self.df_ks[self.df_ks["game_id"] == gid].sort_values("game_pitch_seq").reset_index(drop=True)
        pa_df = df_g[df_g["pa_id"] == pa_id].sort_values("pa_pitch_seq")
        pa_pitches = self._serialize_pitches(pa_df)

        # Navigation: prev/next pitch & prev/next PA within game
        idx_in_g = int(df_g.index[df_g["raw_record_id"] == raw_record_id][0])
        prev_pitch_id = df_g.iloc[idx_in_g - 1]["raw_record_id"] if idx_in_g > 0 else None
        next_pitch_id = df_g.iloc[idx_in_g + 1]["raw_record_id"] if idx_in_g < len(df_g) - 1 else None

        pa_order = df_g.drop_duplicates("pa_id")["pa_id"].tolist()
        pa_idx = pa_order.index(pa_id)
        prev_pa_pitch_id = df_g[df_g["pa_id"] == pa_order[pa_idx - 1]].iloc[-1]["raw_record_id"] if pa_idx > 0 else None
        next_pa_pitch_id = df_g[df_g["pa_id"] == pa_order[pa_idx + 1]].iloc[0]["raw_record_id"] if pa_idx < len(pa_order) - 1 else None

        cands = self.cand_by_raw_id.get(raw_record_id, [])

        # --- 1) PITCHER PERSPECTIVE (strictly pre-pitch!) ---
        p_reg = self.df_reg[self.df_reg["pitcher_id"] == pid]
        p_today_before = df_g[(df_g["pitcher_id"] == pid) & (df_g["game_pitch_seq"] < seq)]
        n_reg_tot = len(p_reg)
        n_today_tot = len(p_today_before)

        repertoire_cards = []
        for c in cands:
            pt = c["candidate_pitch_type"]
            r_pt = p_reg[p_reg["pitch_type"] == pt]
            r_pt_hand = r_pt[r_pt["batter_bats"] == bats]
            r_pt_cnt = r_pt[r_pt["count_before"] == cnt]
            t_pt = p_today_before[p_today_before["pitch_type"] == pt]
            b_vs_pt = self.df_reg[(self.df_reg["batter_id"] == bid) & (self.df_reg["pitch_type"] == pt)]

            reg_spd = _safe_float(r_pt["speed_kmh"].mean(), 1)
            tod_spd = _safe_float(t_pt["speed_kmh"].mean(), 1)
            reg_px = _safe_float(r_pt["pfx_x_cm"].mean(), 1)
            tod_px = _safe_float(t_pt["pfx_x_cm"].mean(), 1)
            reg_pz = _safe_float(r_pt["pfx_z_cm"].mean(), 1)
            tod_pz = _safe_float(t_pt["pfx_z_cm"].mean(), 1)
            reg_usage = round(len(r_pt) / n_reg_tot * 100, 1) if n_reg_tot > 0 else 0.0
            tod_usage = round(len(t_pt) / n_today_tot * 100, 1) if n_today_tot > 0 else None

            repertoire_cards.append({
                "pitch_type": pt,
                "pitch_type_code": c["candidate_pitch_code"],
                "is_actual": c["is_actual"],
                "reg_n": len(r_pt),
                "reg_usage_pct": reg_usage,
                "today_n": len(t_pt),
                "today_usage_pct": tod_usage,
                "usage_diff_today_pp": round(tod_usage - reg_usage, 1) if tod_usage is not None else None,
                "reg_avg_speed": reg_spd,
                "today_avg_speed": tod_spd,
                "speed_delta_today": round(tod_spd - reg_spd, 1) if (tod_spd is not None and reg_spd is not None) else None,
                "pfx_x_delta_today": round(tod_px - reg_px, 1) if (tod_px is not None and reg_px is not None) else None,
                "pfx_z_delta_today": round(tod_pz - reg_pz, 1) if (tod_pz is not None and reg_pz is not None) else None,
                "vs_hand_whiff": _rate_metric(int(r_pt_hand["is_whiff"].sum()), int(r_pt_hand["is_swing"].sum())),
                "vs_hand_rv": _safe_float(r_pt_hand["pitch_rv"].mean(), 4),
                "vs_batter_whiff": _rate_metric(int(b_vs_pt["is_whiff"].sum()), int(b_vs_pt["is_swing"].sum())),
                "vs_batter_n": len(b_vs_pt),
                "count_whiff": _rate_metric(int(r_pt_cnt["is_whiff"].sum()), int(r_pt_cnt["is_swing"].sum())),
                "count_strike": _rate_metric(int(r_pt_cnt["is_strike_gained"].sum()), len(r_pt_cnt)),
                "count_n": len(r_pt_cnt),
                "today_whiff": _rate_metric(int(t_pt["is_whiff"].sum()), int(t_pt["is_swing"].sum())),
                "today_strike": _rate_metric(int(t_pt["is_strike_gained"].sum()), len(t_pt)),
                "today_rv": _safe_float(t_pt["pitch_rv"].mean(), 4),
                "in_zone_pct_reg": _rate_metric(int(r_pt["in_strike_zone"].sum()), len(r_pt)),
                "selection_prob_pct": c.get("selection_prob_pct"),
                "a_exp_rv": c["a_exp_rv"], "a_se_rv": c["a_se_rv"],
                "b_exp_rv": c["b_exp_rv"], "b_se_rv": c["b_se_rv"],
                "c_exp_rv": c["c_exp_rv"], "c_se_rv": c["c_se_rv"],
                "c_whiff_prob": c["c_whiff_prob"], "c_strike_prob": c["c_strike_prob"],
                # v3 720G hierarchical & 3-perspective candidate attributes
                "rank": c.get("rank"),
                "ci95_lo": c.get("ci95_lo"),
                "ci95_hi": c.get("ci95_hi"),
                "n_eff": c.get("n_eff"),
                "h2h_n": c.get("h2h_n"),
                "cluster_label": c.get("cluster_label"),
                "batter_vuln_rv": c.get("batter_vuln_rv"),
                "seq2_rv_lift": c.get("seq2_rv_lift"),
                "seq2_wh_lift": c.get("seq2_wh_lift"),
                "seq2_n": c.get("seq2_n"),
                "seq3_rv_lift": c.get("seq3_rv_lift"),
                "seq3_n": c.get("seq3_n"),
                "catcher_seq_rv": c.get("catcher_seq_rv"),
                "zone_prob": c.get("zone_prob"),
                "exp_speed_diff": c.get("exp_speed_diff"),
                "flight_time_diff_ms": c.get("flight_time_diff_ms"),
                "m272_exp_rv": c.get("m272_exp_rv"),
                "m272_se_rv": c.get("m272_se_rv"),
                "v4_p1_prob_pct": c.get("v4_p1_prob_pct"),
                "v4_p3_prob_pct": c.get("v4_p3_prob_pct"),
                "v4_catcher_shift_pp": c.get("v4_catcher_shift_pp"),
                **{key: value for key, value in c.items() if key.startswith("v5_")},
            })

        # --- 2) CATCHER PERSPECTIVE (Inter-pitch sequencing & transitions) ---
        pa_transitions = []
        for i in range(len(pa_pitches)):
            cur_p = pa_pitches[i]
            prev_p = pa_pitches[i - 1] if i > 0 else None
            if prev_p:
                spd_d = round(cur_p["speed_kmh"] - prev_p["speed_kmh"], 1) if (cur_p["speed_kmh"] is not None and prev_p["speed_kmh"] is not None) else None
                dx_cm = round((cur_p["plate_x_ft"] - prev_p["plate_x_ft"]) * 30.48, 1) if (cur_p["plate_x_ft"] is not None and prev_p["plate_x_ft"] is not None) else None
                dz_cm = round((cur_p["plate_z_ft"] - prev_p["plate_z_ft"]) * 30.48, 1) if (cur_p["plate_z_ft"] is not None and prev_p["plate_z_ft"] is not None) else None
                zone_move = f"{'존내' if prev_p['in_strike_zone'] else '존밖'}→{'존내' if cur_p['in_strike_zone'] else '존밖'}"
                repeat = cur_p["pitch_type"] == prev_p["pitch_type"]
            else:
                spd_d, dx_cm, dz_cm, zone_move, repeat = None, None, None, "초구", False
            pa_transitions.append({
                "raw_record_id": cur_p["raw_record_id"],
                "pa_pitch_seq": cur_p["pa_pitch_seq"],
                "pitch_type": cur_p["pitch_type"],
                "speed_kmh": cur_p["speed_kmh"],
                "count_before": cur_p["count_before"],
                "count_after": cur_p["count_after"],
                "pitch_result": cur_p["pitch_result"],
                "pitch_result_text": cur_p["pitch_result_text"],
                "speed_diff_kmh": spd_d,
                "horiz_shift_cm": dx_cm,
                "vert_shift_cm": dz_cm,
                "zone_move": zone_move,
                "is_repeat": repeat,
                "selection_prob_pct": round(cur_p["selection_prob_actual"] * 100, 1) if cur_p.get("selection_prob_actual") is not None else None,
            })

        # Regular-season follow-up pitch mix given previous pitch in this PA
        prev_pt_now = row["same_pa_prev_pitch_type"]
        if pd.notna(prev_pt_now):
            reg_follow = p_reg[p_reg["same_pa_prev_pitch_type"] == prev_pt_now]
        else:
            reg_follow = p_reg[p_reg["pa_pitch_seq"] == 1]
        reg_follow_mix = []
        if not reg_follow.empty:
            fn = len(reg_follow)
            for pt_k, grp in reg_follow.groupby("pitch_type"):
                reg_follow_mix.append({
                    "pitch_type": pt_k,
                    "n": len(grp),
                    "den": fn,
                    "pct": round(len(grp) / fn * 100, 1),
                    "whiff": _rate_metric(int(grp["is_whiff"].sum()), int(grp["is_swing"].sum())),
                    "avg_rv": _safe_float(grp["pitch_rv"].mean(), 4),
                })
            reg_follow_mix.sort(key=lambda x: x["n"], reverse=True)

        # --- 3) BATTER PERSPECTIVE (Selection Prob Timeline + Trajectory Overlay) ---
        sel_timeline = []
        for pp in pa_pitches:
            pp_cands = self.cand_by_raw_id.get(pp["raw_record_id"], [])
            probs_map = {c["candidate_pitch_type"]: c.get("selection_prob_pct", 0.0) for c in pp_cands}
            sel_timeline.append({
                "pa_pitch_seq": pp["pa_pitch_seq"],
                "count_before": pp["count_before"],
                "actual": pp["pitch_type"],
                "probs": probs_map,
            })

        # Build trajectory overlay: actual pitches in PA + reg avg trajectories + today prior avg trajectories
        traj_series = []
        for pp in pa_pitches:
            if pp.get("vx0_fps") is not None and pp.get("flight_time_sec") is not None:
                traj_series.append({
                    "id": f"actual_{pp['raw_record_id']}",
                    "label": f"#{pp['pa_pitch_seq']} {pp['pitch_type']} ({pp['speed_kmh']}km/h · 실측)",
                    "pitch_type": pp["pitch_type"],
                    "kind": "actual",
                    "speed_kmh": pp["speed_kmh"],
                    "x0": pp["release_x_ft"], "y0": pp["release_y_ft"], "z0": pp["release_z_ft"],
                    "vx0": pp["vx0_fps"], "vy0": pp["vy0_fps"], "vz0": pp["vz0_fps"],
                    "ax": pp["ax_fps2"], "ay": pp["ay_fps2"], "az": pp["az_fps2"],
                    "flight_time_sec": pp["flight_time_sec"],
                })
        # Add top 3 regular season avg trajectories of this pitcher
        for rt in sorted(self.v2_reg_trajectories.get(pid, []), key=lambda x: x["n"], reverse=True)[:4]:
            traj_series.append({
                "id": f"reg_{rt['pitch_type_code']}",
                "label": f"{rt['pitch_type']} ({rt['speed_kmh']}km/h · 정규평균 n={rt['n']})",
                "pitch_type": rt["pitch_type"],
                "kind": "reg_avg",
                "speed_kmh": rt["speed_kmh"],
                "x0": rt["x0"], "y0": rt["y0"], "z0": rt["z0"],
                "vx0": rt["vx0"], "vy0": rt["vy0"], "vz0": rt["vz0"],
                "ax": rt["ax"], "ay": rt["ay"], "az": rt["az"],
                "flight_time_sec": rt["flight_time_sec"],
            })
        # Add today prior avg trajectories (strictly before current pitch)
        if not p_today_before.empty:
            for pt_k, grp in p_today_before.groupby("pitch_type"):
                if len(grp) >= 2 and grp["vx0_fps"].notna().all():
                    traj_series.append({
                        "id": f"today_{pt_k}",
                        "label": f"{pt_k} ({grp['speed_kmh'].mean():.1f}km/h · 당일직전평균 n={len(grp)})",
                        "pitch_type": pt_k,
                        "kind": "today_avg",
                        "speed_kmh": round(float(grp["speed_kmh"].mean()), 1),
                        "x0": float(grp["release_x_ft"].mean()), "y0": float(grp["release_y_ft"].mean()), "z0": float(grp["release_z_ft"].mean()),
                        "vx0": float(grp["vx0_fps"].mean()), "vy0": float(grp["vy0_fps"].mean()), "vz0": float(grp["vz0_fps"].mean()),
                        "ax": float(grp["ax_fps2"].mean()), "ay": float(grp["ay_fps2"].mean()), "az": float(grp["az_fps2"].mean()),
                        "flight_time_sec": float(grp["flight_time_sec"].mean()),
                    })

        return {
            "pitch": self._serialize_pitches(sub)[0],
            "pa_pitches": pa_pitches,
            "navigation": {
                "prev_pitch_id": prev_pitch_id,
                "next_pitch_id": next_pitch_id,
                "prev_pa_pitch_id": prev_pa_pitch_id,
                "next_pa_pitch_id": next_pa_pitch_id,
            },
            "pitcher_view": {
                "repertoire_cards": repertoire_cards,
                "today_pitches_before": n_today_tot,
                "reg_pitches_total": n_reg_tot,
            },
            "catcher_view": {
                "pa_transitions": pa_transitions,
                "prev_pitch_context": prev_pt_now if pd.notna(prev_pt_now) else "초구 (1구)",
                "reg_follow_mix": reg_follow_mix,
            },
            "batter_view": {
                "batter_bats": bats,
                "candidates": cands,
                "selection_prob_timeline": sel_timeline,
                "trajectory_overlay": traj_series,
                "surprise_index": _safe_float(row.get("surprise_index"), 3),
            },
        }

    # ==========================================================
    # 10. EXPERIMENT — MODEL ALIGNED VS DIVERGENT OUTCOMES + 1,592 PITCH MAP
    # ==========================================================
    def get_experiment_data(self, fp: FilterParams) -> dict[str, Any]:
        df = self.apply_filters(fp, override_dataset="KS2026")
        # Compact 1,592-pitch map for Section 11-A
        pitch_map = [
            {
                "raw_record_id": r.raw_record_id,
                "series_game": int(r.series_game),
                "pa_id": r.pa_id,
                "inning": int(r.inning),
                "top_bot": r.top_bot,
                "pitcher_name": r.pitcher_name,
                "batter_name": r.batter_name,
                "catcher_name": r.catcher_name,
                "pitch_type": r.pitch_type,
                "speed_kmh": _safe_float(r.speed_kmh, 1),
                "count_before": r.count_before,
                "pitch_result_text": r.pitch_result_text,
                "pitch_rv": _safe_float(r.pitch_rv, 4),
                "surprise_index": _safe_float(getattr(r, "surprise_index", None), 3),
                "selection_prob_pct": round(float(r.selection_prob_actual) * 100, 1) if pd.notna(getattr(r, "selection_prob_actual", None)) else None,
                "a_diff": _safe_float(getattr(r, "model_a_rv_diff", None), 4),
                "a_res": _safe_float(getattr(r, "model_a_rv_residual", None), 4),
                "a_cat": getattr(r, "model_a_category", None),
                "b_diff": _safe_float(getattr(r, "model_b_rv_diff", None), 4),
                "b_res": _safe_float(getattr(r, "model_b_rv_residual", None), 4),
                "b_cat": getattr(r, "model_b_category", None),
                "c_diff": _safe_float(getattr(r, "model_c_rv_diff", None), 4),
                "c_res": _safe_float(getattr(r, "model_c_rv_residual", None), 4),
                "c_cat": getattr(r, "model_c_category", None),
                "v3_rank": int(getattr(r, "v3_actual_rank", 1)) if pd.notna(getattr(r, "v3_actual_rank", None)) else None,
                "v3_rel": getattr(r, "v3_reliability_tier", None),
                "v3_se_diff": _safe_float(getattr(r, "v3_se_diff", None), 4),
                "m272_gap": _safe_float(getattr(r, "m272_rv_gap", None), 4),
            }
            for r in df.itertuples()
        ]
        return {
            "filtered_n": len(df),
            "experiment": self.v2_experiment,
            "pitch_map": pitch_map,
        }

    # ==========================================================
    # 11. CASEBOOK — AUTO RECOMMENDED RESEARCH CASES
    # ==========================================================
    def get_casebook_auto(self) -> dict[str, Any]:
        return {
            "total": len(self.v2_casebook_auto),
            "cases": self.v2_casebook_auto,
        }

    def get_v4_research(self) -> dict[str, Any]:
        return {
            **self.v4_research,
            "model_metrics": self.model_metrics,
        }

    def get_v5_research(self) -> dict[str, Any]:
        return _research_bundle("v5_duel_bundle.json")

    # These six standalone requests can arrive together on a cold server.
    # Reading each file directly avoids loading the full pitch engine per request.
    @staticmethod
    def get_v6_research() -> dict[str, Any]:
        return _research_bundle("v6/v6_summary.json")

    @staticmethod
    def get_v6_game(game: int) -> dict[str, Any]:
        if game not in range(1, 6):
            raise ValueError("Expected a KS game from 1 to 5")
        return _research_bundle(f"v6/v6_game_{game}.json")

    @staticmethod
    def get_v7_research() -> dict[str, Any]:
        return _research_bundle("v7/v7_summary.json")

    @staticmethod
    def get_v7_game(game: int) -> dict[str, Any]:
        if game not in range(1, 6):
            raise ValueError("Expected a KS game from 1 to 5")
        return _research_bundle(f"v7/v7_game_{game}.json")

    def get_wf_research(self) -> dict[str, Any]:
        return _research_bundle("walk_forward_bundle.json")
