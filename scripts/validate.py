"""
INTUITION PROJECT — Cross-Validation & Quality Audit (validate.py)
Validates 2026 Korean Series pitch-by-pitch data against official Naver/KBO boxscores,
verifies count transitions, pitcher/catcher substitutions, PA totals, PTS kinematics,
and regular season linkage & anti-leakage guarantees.
"""

import json
import zipfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
KS_RAW_DIR = RAW_DIR / "ks2026"
VAL_DIR = DATA_DIR / "validation"

PARTIAL_ZIP = Path(r"C:\Users\kimwo\OneDrive\바탕 화면\INTUITION_2026_KS_pitch_relay_partial.zip")
INITIAL_REF_COUNTS = {1: 321, 2: 363, 3: 279, 4: 328, 5: 301}


def validate_all() -> dict:
    VAL_DIR.mkdir(parents=True, exist_ok=True)

    df_ks = pd.read_parquet(DATA_DIR / "ks2026_pitches.parquet")
    df_pa = pd.read_csv(DATA_DIR / "ks2026_plate_appearances.csv", dtype=str)
    df_meta = pd.read_csv(DATA_DIR / "ks2026_game_metadata.csv")
    df_players = pd.read_csv(DATA_DIR / "player_mapping.csv", dtype=str)

    reg_path = DATA_DIR / "regular_season_reference.parquet"
    df_reg = pd.read_parquet(reg_path) if reg_path.exists() else pd.DataFrame()

    report: dict = {
        "validated_at": datetime.now(KST).isoformat(),
        "games_collected": int(df_meta["game_id"].nunique()),
        "total_pitches": int(len(df_ks)),
        "total_pa_records": int(len(df_pa)),
    }

    # 1. Duplicate check
    dup_raw_id = int(df_ks.duplicated(subset=["raw_record_id"]).sum())
    dup_game_seq = int(df_ks.duplicated(subset=["game_id", "seqno"]).sum())
    report["duplicates"] = {
        "raw_record_id_duplicates": dup_raw_id,
        "game_seqno_duplicates": dup_game_seq,
    }

    # 2. Pitcher-level & Game-level boxscore cross-validation
    pitcher_checks = []
    game_checks = []
    pa_box_checks = []

    for r in df_meta.itertuples():
        gid = r.game_id
        gnum = int(r.series_game)
        rec = json.loads((KS_RAW_DIR / f"{gid}_record.json").read_text(encoding="utf-8"))
        rd = rec["result"]["recordData"]
        pb = rd["pitchersBoxscore"]
        bb = rd["battersBoxscore"]

        df_g = df_ks[df_ks["game_id"] == gid]
        relay_by_p = df_g.groupby("pitcher_id").size().to_dict()

        box_total = 0
        for side, team in [("away", r.away_team), ("home", r.home_team)]:
            for p in pb.get(side, []):
                pcode = str(p.get("pcode"))
                pname = p.get("name")
                box_pitches = int(p.get("bf") or 0)
                relay_pitches = int(relay_by_p.get(pcode, 0))
                box_total += box_pitches
                pitcher_checks.append({
                    "series_game": gnum,
                    "game_id": gid,
                    "team": team,
                    "pitcher_id": pcode,
                    "pitcher_name": pname,
                    "boxscore_pitches": box_pitches,
                    "relay_pitches": relay_pitches,
                    "diff": relay_pitches - box_pitches,
                    "exact_match": relay_pitches == box_pitches,
                })

        # Official PA check from battersBoxscore (count non-empty inn1..inn25 entries)
        def count_box_pa(batters_list):
            tot = 0
            for b in batters_list:
                for k, v in b.items():
                    if k.startswith("inn") and v is not None and str(v).strip() != "":
                        tot += 1
            return tot

        box_pa_away = count_box_pa(bb.get("away", []))
        box_pa_home = count_box_pa(bb.get("home", []))
        box_pa_total = box_pa_away + box_pa_home
        relay_pa_total = int((df_pa["game_id"] == gid).sum())
        pa_box_checks.append({
            "series_game": gnum,
            "game_id": gid,
            "boxscore_pa_total": box_pa_total,
            "relay_pa_records": relay_pa_total,
            "diff": relay_pa_total - box_pa_total,
        })

        game_checks.append({
            "series_game": gnum,
            "game_id": gid,
            "initial_ref_pitches": INITIAL_REF_COUNTS[gnum],
            "boxscore_pitches": box_total,
            "relay_pitches": int(len(df_g)),
            "diff_vs_boxscore": int(len(df_g)) - box_total,
            "diff_vs_initial_ref": int(len(df_g)) - INITIAL_REF_COUNTS[gnum],
            "exact_match": (len(df_g) == box_total) and (len(df_g) == INITIAL_REF_COUNTS[gnum]),
        })

    df_pcheck = pd.DataFrame(pitcher_checks)
    df_gcheck = pd.DataFrame(game_checks)
    df_pacheck = pd.DataFrame(pa_box_checks)

    df_pcheck.to_csv(VAL_DIR / "pitcher_boxscore_reconciliation.csv", index=False, encoding="utf-8-sig")
    df_gcheck.to_csv(VAL_DIR / "game_boxscore_reconciliation.csv", index=False, encoding="utf-8-sig")
    df_pacheck.to_csv(VAL_DIR / "pa_boxscore_reconciliation.csv", index=False, encoding="utf-8-sig")

    report["boxscore_reconciliation"] = {
        "games_exact_match": int(df_gcheck["exact_match"].sum()),
        "games_total": int(len(df_gcheck)),
        "pitcher_appearances_exact_match": int(df_pcheck["exact_match"].sum()),
        "pitcher_appearances_total": int(len(df_pcheck)),
        "pitcher_match_rate_pct": round(df_pcheck["exact_match"].mean() * 100, 2),
        "total_abs_pitch_diff": int(df_pcheck["diff"].abs().sum()),
        "pa_boxscore_total": int(df_pacheck["boxscore_pa_total"].sum()),
        "pa_relay_total": int(df_pacheck["relay_pa_records"].sum()),
    }

    # 3. Count transition validation
    count_anomalies = []
    for r in df_ks.itertuples():
        bb, sb = r.balls_before, r.strikes_before
        ba, sa = r.balls_after, r.strikes_after
        pr = r.pitch_result_raw
        expected_b, expected_s = bb, sb
        if pr == "B":
            expected_b = bb + 1
        elif pr in ("T", "S", "V", "W"):
            expected_s = sb + 1
        elif pr == "F":
            expected_s = sb + 1 if sb < 2 else 2
        elif pr == "H":
            pass  # in-play keeps count
        if (ba != expected_b) or (sa != expected_s):
            count_anomalies.append({
                "series_game": r.series_game,
                "game_id": r.game_id,
                "inning": r.inning,
                "top_bot": r.top_bot,
                "pa_id": r.pa_id,
                "pa_pitch_seq": r.pa_pitch_seq,
                "batter_name": r.batter_name,
                "pitch_result_raw": pr,
                "before": f"{bb}-{sb}",
                "after": f"{ba}-{sa}",
                "expected_after": f"{expected_b}-{expected_s}",
                "pa_result_text": r.pa_result_text,
            })

    df_ca = pd.DataFrame(count_anomalies)
    df_ca.to_csv(VAL_DIR / "count_transition_anomalies.csv", index=False, encoding="utf-8-sig")
    report["count_transitions"] = {
        "total_pitches_checked": int(len(df_ks)),
        "exact_rule_matches": int(len(df_ks) - len(df_ca)),
        "anomalies_count": int(len(df_ca)),
        "anomaly_rate_pct": round(len(df_ca) / len(df_ks) * 100, 3),
    }

    # 4. Field coverage rates
    n = len(df_ks)
    def pct(col):
        return round(float(df_ks[col].notna().sum()) / n * 100, 2)

    report["field_coverage_pct"] = {
        "pitch_type": pct("pitch_type"),
        "speed_kmh": pct("speed_kmh"),
        "plate_x_ft": pct("plate_x_ft"),
        "plate_z_ft": pct("plate_z_ft"),
        "sz_top_ft": pct("sz_top_ft"),
        "sz_bot_ft": pct("sz_bot_ft"),
        "release_xyz": round(float(df_ks[["release_x_ft", "release_y_ft", "release_z_ft"]].notna().all(axis=1).sum()) / n * 100, 2),
        "movement_pfx_xz": round(float(df_ks[["pfx_x_cm", "pfx_z_cm"]].notna().all(axis=1).sum()) / n * 100, 2),
        "pitcher_id": pct("pitcher_id"),
        "pitcher_throws": pct("pitcher_throws"),
        "batter_id": pct("batter_id"),
        "batter_bats": pct("batter_bats"),
        "catcher_id": pct("catcher_id"),
        "catcher_name": pct("catcher_name"),
        "spin_rate_rpm": pct("spin_rate_rpm"),
        "exit_velocity_kmh": pct("exit_velocity_kmh"),
        "launch_angle_deg": pct("launch_angle_deg"),
        "catcher_target_x_ft": pct("catcher_target_x_ft"),
    }

    # 5. PTS kinematic self-consistency check: crossPlateX vs x0 + vx0*t + 0.5*ax*t^2
    x_pred = df_ks["release_x_ft"] + df_ks["vx0_fps"] * df_ks["flight_time_sec"] + 0.5 * df_ks["ax_fps2"] * (df_ks["flight_time_sec"] ** 2)
    x_err = (df_ks["plate_x_ft"] - x_pred).abs()
    report["pts_kinematics_check"] = {
        "max_abs_x_error_ft": round(float(x_err.max()), 5),
        "mean_abs_x_error_ft": round(float(x_err.mean()), 5),
        "plate_z_min_ft": round(float(df_ks["plate_z_ft"].min()), 3),
        "plate_z_max_ft": round(float(df_ks["plate_z_ft"].max()), 3),
    }

    # 6. Catcher substitution timeline audit
    catcher_audit = []
    for (gid, fteam), grp in df_ks.groupby(["game_id", "fielding_team"]):
        grp = grp.sort_values("game_pitch_seq")
        changes = grp[grp["catcher_id"] != grp["catcher_id"].shift(1)]
        for row in changes.itertuples():
            catcher_audit.append({
                "series_game": int(row.series_game),
                "game_id": gid,
                "fielding_team": fteam,
                "first_game_pitch_seq": int(row.game_pitch_seq),
                "inning": int(row.inning),
                "top_bot": row.top_bot,
                "catcher_id": row.catcher_id,
                "catcher_name": row.catcher_name,
            })
    pd.DataFrame(catcher_audit).to_csv(VAL_DIR / "catcher_timeline_audit.csv", index=False, encoding="utf-8-sig")
    report["catcher_audit_transitions"] = len(catcher_audit)

    # 7. Regular season linkage & anti-leakage verification
    if not df_reg.empty:
        max_reg_date = str(df_reg["game_date"].max())
        min_reg_date = str(df_reg["game_date"].min())
        leak_free = max_reg_date < "2026-11-03"
        linked_players = int((df_players["reg2026_linked"] == "True").sum())
        total_players = int(len(df_players))
        ks_pitcher_rows = df_players[df_players["ks_roles"].str.contains("pitcher", na=False)]
        ks_batter_rows = df_players[df_players["ks_roles"].str.contains("batter", na=False)]
        p_linked = int((ks_pitcher_rows["reg2026_pitches_thrown"].astype(int) > 0).sum())
        b_linked = int((ks_batter_rows["reg2026_pitches_seen"].astype(int) > 0).sum())

        report["regular_season_reference"] = {
            "games_count": int(df_reg["game_id"].nunique()),
            "total_pitches": int(len(df_reg)),
            "date_range": [min_reg_date, max_reg_date],
            "strict_leak_free_before_ks": leak_free,
            "reg_pitch_type_coverage_pct": round(float(df_reg["pitch_type"].notna().mean() * 100), 2),
            "reg_speed_coverage_pct": round(float(df_reg["speed_kmh"].notna().mean() * 100), 2),
            "reg_location_coverage_pct": round(float(df_reg["plate_x_ft"].notna().mean() * 100), 2),
            "ks_players_total": total_players,
            "ks_players_linked_to_reg2026": linked_players,
            "ks_players_linkage_rate_pct": round(linked_players / total_players * 100, 2) if total_players else 0.0,
            "ks_pitchers_linked": f"{p_linked}/{len(ks_pitcher_rows)}",
            "ks_batters_linked": f"{b_linked}/{len(ks_batter_rows)}",
            "ewar_profile_matched": int((df_players["ewar_profile_matched"] == "True").sum()),
        }
    else:
        report["regular_season_reference"] = {"status": "not_yet_built"}

    # 8. Update cross_validation_status in KS pitches
    if (
        report["boxscore_reconciliation"]["total_abs_pitch_diff"] == 0
        and dup_raw_id == 0
        and dup_game_seq == 0
    ):
        df_ks["cross_validation_status"] = "verified_boxscore_exact"
    else:
        df_ks["cross_validation_status"] = "verified_with_warnings"

    df_ks.to_csv(DATA_DIR / "ks2026_pitches.csv", index=False, encoding="utf-8-sig")
    df_ks.to_parquet(DATA_DIR / "ks2026_pitches.parquet", index=False)
    df_ks.to_parquet(DATA_DIR / "processed" / "ks2026_pitches.parquet", index=False)

    (VAL_DIR / "validation_summary.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


if __name__ == "__main__":
    validate_all()
