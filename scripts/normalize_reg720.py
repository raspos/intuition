"""
INTUITION LAB 3.0 — 720-Game Regular Season Normalizer & Validator
Normalizes all 720 completed 2026 KBO regular season games from
data/raw/regular_season_2026/*.json.gz into data/processed/regular_season_720.parquet,
preserving the original 272-game SS/KT dataset as data/processed/regular_season_272.parquet
for direct apples-to-apples 272G vs 720G model benchmarking.
"""

from __future__ import annotations

import gzip
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
REG_RAW_DIR = RAW_DIR / "regular_season_2026"
PROC_DIR = DATA_DIR / "processed"
VAL_DIR = DATA_DIR / "validation"

sys.path.insert(0, str(ROOT / "scripts"))
from normalize import parse_game_relays

KST = timezone(timedelta(hours=9))


def _parse_one_file(fpath_str: str) -> tuple[str, list[dict], int]:
    fpath = Path(fpath_str)
    with gzip.open(fpath, "rt", encoding="utf-8") as f:
        payload = json.load(f)
    meta = payload["meta"]
    gid = payload["game_id"]
    innings_dict = {int(k): v for k, v in payload["innings"].items()}
    p_rows, _, _ = parse_game_relays(
        game_id=gid,
        game_date=meta["date"],
        away_team=meta["away"],
        home_team=meta["home"],
        stadium=None,
        series_game=None,
        innings_dict=innings_dict,
        collected_at=payload.get("collected_at", datetime.now(KST).isoformat()),
        source_name="naver_sports_relay_pts_regular_2026_720g",
    )
    return gid, p_rows, len(p_rows)


def main():
    t0 = time.time()
    PROC_DIR.mkdir(parents=True, exist_ok=True)
    VAL_DIR.mkdir(parents=True, exist_ok=True)

    # Preserve 272-game snapshot before anything else
    reg272_src = DATA_DIR / "regular_season_reference.parquet"
    reg272_bak = PROC_DIR / "regular_season_272.parquet"
    if reg272_src.exists() and not reg272_bak.exists():
        df272 = pd.read_parquet(reg272_src)
        if df272["game_id"].nunique() <= 280:
            df272.to_parquet(reg272_bak, index=False)
            print(f"[Backup] Saved 272G reference ({len(df272):,} pitches, {df272['game_id'].nunique()} games) -> {reg272_bak}", flush=True)

    files = sorted(REG_RAW_DIR.glob("*.json.gz"))
    print(f"[Normalize720] Found {len(files)} regular season raw game files", flush=True)

    all_rows: list[dict] = []
    errors = []
    with ProcessPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(_parse_one_file, str(fp)): fp.name for fp in files}
        done = 0
        for fut in as_completed(futs):
            done += 1
            fname = futs[fut]
            try:
                _, rows, _ = fut.result()
                all_rows.extend(rows)
            except Exception as exc:
                errors.append({"file": fname, "error": str(exc)})
            if done % 100 == 0 or done == len(files):
                print(f"  Parsed {done}/{len(files)} games | pitches={len(all_rows):,} | {time.time()-t0:.1f}s", flush=True)

    df720 = pd.DataFrame(all_rows)
    df720 = df720.sort_values(["game_date", "game_id", "game_pitch_seq"]).reset_index(drop=True)

    # Strict duplicate check
    dup_raw = int(df720.duplicated(subset=["raw_record_id"]).sum())
    if dup_raw > 0:
        df720 = df720.drop_duplicates(subset=["raw_record_id"], keep="first").reset_index(drop=True)

    out_path = PROC_DIR / "regular_season_720.parquet"
    df720.to_parquet(out_path, index=False)

    # Validate against KS 58 players
    df_ks = pd.read_parquet(DATA_DIR / "ks2026_pitches.parquet")
    ks_pitchers = set(df_ks["pitcher_id"].dropna())
    ks_batters = set(df_ks["batter_id"].dropna())
    ks_catchers = set(df_ks["catcher_id"].dropna())
    ks_all = ks_pitchers | ks_batters | ks_catchers

    reg_pitchers = set(df720["pitcher_id"].dropna())
    reg_batters = set(df720["batter_id"].dropna())
    reg_catchers = set(df720["catcher_id"].dropna())
    reg_all = reg_pitchers | reg_batters | reg_catchers

    def cov(col: str) -> float:
        return round(float(df720[col].notna().mean() * 100.0), 3) if col in df720.columns else 0.0

    def miss(col: str) -> float:
        return round(float(df720[col].isna().mean() * 100.0), 3) if col in df720.columns else 100.0

    summary = {
        "validated_at": datetime.now(KST).isoformat(),
        "games_count": int(df720["game_id"].nunique()),
        "total_pitches": int(len(df720)),
        "date_range": [str(df720["game_date"].min()), str(df720["game_date"].max())],
        "strict_leak_free_before_ks": bool(str(df720["game_date"].max()) < "2026-11-03"),
        "duplicate_raw_record_ids_removed": dup_raw,
        "parse_errors": errors,
        "teams_count": int(df720["fielding_team"].nunique()),
        "unique_pitchers": int(len(reg_pitchers)),
        "unique_batters": int(len(reg_batters)),
        "unique_catchers": int(len(reg_catchers)),
        "ks_linkage": {
            "ks_players_total": len(ks_all),
            "ks_players_linked": len(ks_all & reg_all),
            "ks_linkage_rate_pct": round(len(ks_all & reg_all) / max(1, len(ks_all)) * 100.0, 2),
            "ks_pitchers_linked": f"{len(ks_pitchers & reg_pitchers)}/{len(ks_pitchers)}",
            "ks_batters_linked": f"{len(ks_batters & reg_batters)}/{len(ks_batters)}",
            "ks_catchers_linked": f"{len(ks_catchers & reg_catchers)}/{len(ks_catchers)}",
        },
        "coverage_pct": {
            "pitch_type": cov("pitch_type"),
            "speed_kmh": cov("speed_kmh"),
            "plate_x_ft": cov("plate_x_ft"),
            "plate_z_ft": cov("plate_z_ft"),
            "pfx_x_cm": cov("pfx_x_cm"),
            "pfx_z_cm": cov("pfx_z_cm"),
            "release_x_ft": cov("release_x_ft"),
            "catcher_id": cov("catcher_id"),
            "pitcher_throws": cov("pitcher_throws"),
            "batter_bats": cov("batter_bats"),
        },
        "missingness_pct": {
            "pitch_type": miss("pitch_type"),
            "speed_kmh": miss("speed_kmh"),
            "plate_x_ft": miss("plate_x_ft"),
            "plate_z_ft": miss("plate_z_ft"),
            "pfx_x_cm": miss("pfx_x_cm"),
            "pfx_z_cm": miss("pfx_z_cm"),
            "catcher_id": miss("catcher_id"),
        },
    }

    val_path = VAL_DIR / "reg720_validation.json"
    val_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    print(f"[Normalize720] Saved {out_path} in {time.time()-t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
