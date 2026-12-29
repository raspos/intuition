"""
INTUITION LAB 3.0 — Incremental 720-Game Regular Season Collector
Reuses all 272 already-cached SS/KT regular season files in data/raw/regular_season_2026/
and fetches only the remaining 448 completed 2026 KBO regular season games listed in
E-WAR's 2026_games.csv (strictly SR_ID=0, CANCEL_SC_ID=0, GAME_STATE_SC=3, G_DT < 20261103).
Does NOT modify E-WAR or KS raw files.
"""

import gzip
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from pathlib import Path
import threading

import pandas as pd

# Reuse TLS12Adapter & fetch_game_all_innings from collect.py
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from collect import EWAR_GAMES_CSV, RAW_DIR, REG_RAW_DIR, make_session, fetch_game_all_innings

KST = timezone(timedelta(hours=9))
_thread_local = threading.local()


def get_thread_session():
    if not hasattr(_thread_local, "session"):
        _thread_local.session = make_session()
    return _thread_local.session


def load_all_720_games() -> list[dict]:
    df = pd.read_csv(EWAR_GAMES_CSV, dtype=str)
    reg = df[
        (df["SR_ID"] == "0")
        & (df["CANCEL_SC_ID"] == "0")
        & (df["GAME_STATE_SC"] == "3")
        & (df["G_DT"] < "20261103")
    ].copy()
    reg = reg.drop_duplicates(subset=["G_ID"]).sort_values(["G_DT", "G_ID"])
    games = []
    for r in reg.itertuples():
        gid = f"{r.G_ID}2026"
        games.append({
            "game_id": gid,
            "kbo_game_id": r.G_ID,
            "date": f"{r.G_DT[:4]}-{r.G_DT[4:6]}-{r.G_DT[6:8]}",
            "away": r.AWAY_ID,
            "home": r.HOME_ID,
        })
    return games


def collect_one(meta: dict) -> tuple[str, str, int]:
    gid = meta["game_id"]
    out_path = REG_RAW_DIR / f"{gid}.json.gz"
    if out_path.exists() and out_path.stat().st_size > 100:
        return gid, "cached", 0

    session = get_thread_session()
    innings = fetch_game_all_innings(session, gid, max_inning=15)
    if not innings:
        return gid, "empty", 0

    payload = {
        "game_id": gid,
        "meta": meta,
        "collected_at": datetime.now(KST).isoformat(),
        "innings": {str(k): v for k, v in innings.items()},
    }
    with gzip.open(out_path, "wt", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    return gid, "ok", len(innings)


def main(workers: int = 10):
    REG_RAW_DIR.mkdir(parents=True, exist_ok=True)
    games = load_all_720_games()
    print(f"[Reg720] Official completed 2026 regular season games from E-WAR 2026_games.csv: {len(games)}", flush=True)
    stats = {"total": len(games), "ok": 0, "cached": 0, "empty": 0, "error": 0, "errors": []}
    t0 = time.time()

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(collect_one, g): g for g in games}
        done = 0
        for fut in as_completed(futs):
            done += 1
            g = futs[fut]
            try:
                gid, status, inn_n = fut.result()
                stats[status] += 1
            except Exception as exc:
                stats["error"] += 1
                stats["errors"].append({"game_id": g["game_id"], "error": str(exc)})
            if done % 40 == 0 or done == len(games):
                elapsed = time.time() - t0
                print(
                    f"  Progress: {done}/{len(games)} | ok={stats['ok']} cached={stats['cached']} "
                    f"empty={stats['empty']} err={stats['error']} | {elapsed:.1f}s",
                    flush=True,
                )

    stats["collected_at"] = datetime.now(KST).isoformat()
    (RAW_DIR / "regular_season_2026_720_manifest.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[Reg720] DONE in {time.time()-t0:.1f}s -> ok={stats['ok']} cached={stats['cached']} empty={stats['empty']} err={stats['error']}", flush=True)


if __name__ == "__main__":
    main(workers=10)
