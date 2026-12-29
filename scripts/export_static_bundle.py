"""
INTUITION LAB — Static Bundle Exporter for GitHub Pages (scripts/export_static_bundle.py)
Generates compact, pre-aggregated static JSON bundles under web/public/static-data/
for the research workstation on GitHub Pages. Regular-season data is published
only as aggregate references. Pitch-level exports are limited to KS.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from analytics import FilterParams, IntuitionDataEngine

OUT_DIR = ROOT / "web" / "public" / "static-data"


def _sanitize(obj):
    import math
    if isinstance(obj, float):
        return None if (math.isnan(obj) or math.isinf(obj)) else obj
    if isinstance(obj, dict):
        return {k: _sanitize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize(v) for v in obj]
    return obj


def write_json(name: str, obj):
    path = OUT_DIR / name
    clean = _sanitize(obj)
    txt = json.dumps(clean, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    path.write_text(txt, encoding="utf-8")
    print(f"  wrote {name:28s} {len(txt.encode('utf-8'))/1024:8.1f} KB")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print("=== Exporting INTUITION LAB Static Data Bundle ===")
    eng = IntuitionDataEngine()

    # 1. Full 1,592 KS pitches (exact schema used by all views)
    ks_pitches = eng._serialize_pitches(eng.df_ks.sort_values(["series_game", "game_pitch_seq"]))
    write_json("ks_pitches.json", ks_pitches)

    # 2. Counterfactual Model A/B/C candidates indexed by raw_record_id
    write_json("ks_candidates.json", eng.cand_by_raw_id)

    # 3. Core metadata bundle (games, PAs, players, filter options, validation, docs, model metrics)
    meta_bundle = eng.get_data_meta_bundle()
    meta_bundle["filter_options"] = eng.filter_options
    meta_bundle["catcher_timeline"] = eng.catcher_timeline
    meta_bundle["model_metrics"] = eng.model_metrics
    write_json("ks_meta_bundle.json", meta_bundle)

    # 4. Precomputed 2026 regular-season comparison baselines
    #    - Overall regular-season pitch mix & sequence comparison
    #    - Every KS pitcher's (25) regular-season profile + per-count mix
    #    - Every KS batter's (33) regular-season profile
    #    - Every KS catcher's (4) regular-season profile
    fp_ks = FilterParams(dataset="KS2026")
    ov_full = eng.get_overview(fp_ks)
    seq_full = eng.get_sequence_analysis(fp_ks)

    reg_by_pitcher = {}
    for p in eng.filter_options["pitchers"]:
        pid = p["pitcher_id"]
        pa = eng.get_pitcher_analysis(pid, FilterParams(dataset="KS2026"))
        # Extract pitcher regular-season per-count pitch usage for GAME inspector
        p_reg = eng.df_reg[eng.df_reg["pitcher_id"] == pid]
        count_mix = {}
        for cnt_str, grp in p_reg.groupby("count_before"):
            cn = len(grp)
            vc = grp["pitch_type"].value_counts()
            count_mix[cnt_str] = [
                {"pitch_type": k, "n": int(v), "den": cn, "pct": round(int(v) / cn * 100, 1)}
                for k, v in vc.items()
            ]
        reg_by_pitcher[pid] = {
            "reg_n": pa["reg_n"],
            "repertoire_reg": {
                r["pitch_type"]: {
                    "reg_n": r["reg_n"],
                    "reg_den": r["reg_den"],
                    "reg_usage_pct": r["reg_usage_pct"],
                    "reg_speed": r["reg_speed"],
                    "reg_pfx_x": r["reg_pfx_x"],
                    "reg_pfx_z": r["reg_pfx_z"],
                    "reg_rel_x": r["reg_rel_x"],
                    "reg_rel_z": r["reg_rel_z"],
                    "reg_whiff": r["reg_whiff"],
                    "reg_strike": r["reg_strike"],
                    "reg_avg_rv": r["reg_avg_rv"],
                }
                for r in pa["repertoire"]
            },
            "platoon_reg": {h: {k: v for k, v in pa["platoon"][h].items() if k.startswith("reg_")} for h in ("L", "R")},
            "tto_reg": {t["tto"]: {k: v for k, v in t.items() if k.startswith("reg_")} for t in pa["tto"]},
            "pc_bins_reg": {b["bin"]: {k: v for k, v in b.items() if k.startswith("reg_")} for b in pa["pitch_count_bins"]},
            "count_mix": count_mix,
            "location_heatmap_reg": pa["location_heatmap_reg"],
        }

    reg_by_batter = {}
    for b in eng.filter_options["batters"]:
        bid = b["batter_id"]
        ba = eng.get_batter_analysis(bid, FilterParams(dataset="KS2026"))
        reg_by_batter[bid] = {
            "reg_summary": ba["reg_summary"],
            "by_pitch_type_reg": {
                r["pitch_type"]: {
                    "reg_n": r["reg_n"],
                    "reg_swing": r["reg_swing"],
                    "reg_whiff": r["reg_whiff"],
                    "reg_avg_rv": r["reg_avg_rv"],
                    "reg_pa": r["reg_pa"],
                }
                for r in ba["by_pitch_type"]
            },
            "speed_bands_reg": {s["band"]: {k: v for k, v in s.items() if k.startswith("reg_")} for s in ba["speed_bands"]},
            "platoon_reg": {h: {k: v for k, v in ba["platoon"][h].items() if k.startswith("reg_")} for h in ("L", "R")},
            "by_count_reg": {c["count"]: {k: v for k, v in c.items() if k.startswith("reg_")} for c in ba["by_count"]},
        }

    reg_by_catcher = {}
    for c in eng.filter_options["catchers"]:
        cid = c["catcher_id"]
        ca = eng.get_catcher_analysis(cid, FilterParams(dataset="KS2026"))
        reg_by_catcher[cid] = {
            "reg_n": ca["reg_n"],
            "pitch_mix_reg": {r["pitch_type"]: {"reg_n": r["reg_n"], "reg_pct": r["reg_pct"]} for r in ca["pitch_mix"]},
        }

    reg_precomputed = {
        "reg_total_games": int(eng.df_reg["game_id"].nunique()),
        "reg_total_pitches": len(eng.df_reg),
        "overview_reg_pitch_mix": {
            r["pitch_type"]: {"reg_n": r["reg_n"], "reg_usage_pct": r["reg_usage_pct"], "reg_avg_speed": r["reg_avg_speed"]}
            for r in ov_full["pitch_type_mix"]
        },
        "sequence_reg_full": seq_full["regular_season_comparison"],
        "by_pitcher": reg_by_pitcher,
        "by_batter": reg_by_batter,
        "by_catcher": reg_by_catcher,
    }
    write_json("reg_precomputed.json", reg_precomputed)

    # 5. INTUITION LAB 2.0 static bundle (Experiment, Reg Trajectories, Auto Casebook, Reg follow-up mix)
    reg_follow_by_pitcher = {}
    for p in eng.filter_options["pitchers"]:
        pid = p["pitcher_id"]
        p_reg = eng.df_reg[eng.df_reg["pitcher_id"] == pid]
        fmap = {}
        # First pitch follow-up
        fp_sub = p_reg[p_reg["pa_pitch_seq"] == 1]
        if not fp_sub.empty:
            fn = len(fp_sub)
            fmap["__FIRST__"] = sorted(
                [
                    {
                        "pitch_type": k, "n": len(g), "den": fn, "pct": round(len(g) / fn * 100, 1),
                        "whiff": {"pct": round(g["is_whiff"].sum() / g["is_swing"].sum() * 100, 1) if g["is_swing"].sum() else None, "num": int(g["is_whiff"].sum()), "den": int(g["is_swing"].sum())},
                        "avg_rv": round(float(g["pitch_rv"].mean()), 4),
                    }
                    for k, g in fp_sub.groupby("pitch_type")
                ],
                key=lambda x: x["n"], reverse=True,
            )
        for prev_pt, sub in p_reg[p_reg["same_pa_prev_pitch_type"].notna()].groupby("same_pa_prev_pitch_type"):
            fn = len(sub)
            fmap[prev_pt] = sorted(
                [
                    {
                        "pitch_type": k, "n": len(g), "den": fn, "pct": round(len(g) / fn * 100, 1),
                        "whiff": {"pct": round(g["is_whiff"].sum() / g["is_swing"].sum() * 100, 1) if g["is_swing"].sum() else None, "num": int(g["is_whiff"].sum()), "den": int(g["is_swing"].sum())},
                        "avg_rv": round(float(g["pitch_rv"].mean()), 4),
                    }
                    for k, g in sub.groupby("pitch_type")
                ],
                key=lambda x: x["n"], reverse=True,
            )
        reg_follow_by_pitcher[pid] = fmap

    v2_bundle = {
        "experiment": eng.v2_experiment,
        "reg_trajectories": eng.v2_reg_trajectories,
        "casebook_auto": eng.v2_casebook_auto,
        "reg_follow_by_pitcher": reg_follow_by_pitcher,
        "v4_research": eng.v4_research,
    }
    write_json("v2_bundle.json", v2_bundle)

    # Standalone files for on-demand loading. Empty objects clear stale optional results.
    write_json("v5_duel_bundle.json", eng.get_v5_research())
    write_json("walk_forward_bundle.json", eng.get_wf_research())
    write_json("v6_summary.json", eng.get_v6_research())
    for game in range(1, 6):
        bundle = eng.get_v6_game(game)
        if bundle:
            expected = set(eng.df_ks.loc[eng.df_ks.series_game.eq(game), "raw_record_id"])
            ids = [pitch["raw_record_id"] for pitch in bundle["pitches"]]
            if len(ids) != len(expected) or set(ids) != expected:
                raise ValueError(f"V6 export does not match KS game {game}")
        write_json(f"v6_game_{game}.json", bundle)
    write_json("v7_summary.json", eng.get_v7_research())
    for game in range(1, 6):
        bundle = eng.get_v7_game(game)
        if bundle:
            expected = set(eng.df_ks.loc[eng.df_ks.series_game.eq(game), "raw_record_id"])
            ids = [pitch["raw_record_id"] for pitch in bundle["pitches"]]
            if len(ids) != len(expected) or set(ids) != expected:
                raise ValueError(f"V7 export does not match KS game {game}")
        write_json(f"v7_game_{game}.json", bundle)
    print("=== Static bundle export complete! ===")


if __name__ == "__main__":
    main()
