"""
INTUITION PROJECT — Raw Data Collector (collect.py)
Collects 2026 KBO Korean Series (Games 1-5) and 2026 Regular Season (SS/KT)
pitch-by-pitch relay (with PTS tracking) and official boxscore records from Naver Sports API.
Preserves all raw API responses separately under data/raw/.
"""

import argparse
import gzip
import json
import ssl
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

import certifi
import pandas as pd
import requests
from urllib3.util.ssl_ import create_urllib3_context

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
KS_RAW_DIR = RAW_DIR / "ks2026"
REG_RAW_DIR = RAW_DIR / "regular_season_2026"

EWAR_GAMES_CSV = Path(r"C:\Users\kimwo\OneDrive\바탕 화면\_Projects\e-war\data\raw\review\2026_games.csv")

KS_GAMES = [
    {"series_game": 1, "game_id": "77771103SSKT02026", "date": "2026-11-03", "away": "SS", "home": "KT"},
    {"series_game": 2, "game_id": "77771104SSKT02026", "date": "2026-11-04", "away": "SS", "home": "KT"},
    {"series_game": 3, "game_id": "77771106KTSS02026", "date": "2026-11-06", "away": "KT", "home": "SS"},
    {"series_game": 4, "game_id": "77771107KTSS02026", "date": "2026-11-07", "away": "KT", "home": "SS"},
    {"series_game": 5, "game_id": "77771108KTSS02026", "date": "2026-11-08", "away": "KT", "home": "SS"},
]

BASE_URL = "https://api-gw.sports.naver.com"


class TLS12Adapter(requests.adapters.HTTPAdapter):
    """Force TLS 1.2 + certifi CA bundle to avoid Naver API-GW TLS 1.3 hang."""

    def init_poolmanager(self, *args, **kwargs):
        ctx = create_urllib3_context()
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_verify_locations(certifi.where())
        kwargs["ssl_context"] = ctx
        return super().init_poolmanager(*args, **kwargs)


def make_session() -> requests.Session:
    s = requests.Session()
    s.mount("https://", TLS12Adapter())
    s.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
        "Accept-Encoding": "gzip, deflate",
        "Origin": "https://m.sports.naver.com",
        "Referer": "https://m.sports.naver.com/",
    })
    return s


def get_json_with_retry(
    session: requests.Session,
    url: str,
    params: dict | None = None,
    referer: str | None = None,
    retries: int = 3,
    timeout: int = 15,
) -> dict[str, Any]:
    headers = {"Referer": referer} if referer else {}
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            resp = session.get(url, params=params, headers=headers, timeout=timeout)
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:
            last_err = exc
            time.sleep(0.5 * attempt)
    raise RuntimeError(f"Failed GET {url} params={params}: {last_err}")


def fetch_game_all_innings(session: requests.Session, game_id: str, max_inning: int = 15) -> dict[int, dict]:
    """Fetch relay JSON for each inning until no textRelays are returned."""
    referer = f"https://m.sports.naver.com/game/{game_id}/relay"
    innings_data: dict[int, dict] = {}
    for inn in range(1, max_inning + 1):
        data = get_json_with_retry(
            session,
            f"{BASE_URL}/schedule/games/{game_id}/relay",
            params={"inning": inn},
            referer=referer,
        )
        trd = (data.get("result") or {}).get("textRelayData") or {}
        relays = trd.get("textRelays") or []
        if not relays:
            break
        innings_data[inn] = data
        time.sleep(0.05)
    return innings_data


def collect_korean_series() -> list[dict]:
    KS_RAW_DIR.mkdir(parents=True, exist_ok=True)
    session = make_session()
    collected_at = datetime.now(KST).isoformat()

    # 1. Fetch schedule metadata
    sched = get_json_with_retry(
        session,
        f"{BASE_URL}/schedule/games",
        params={
            "fields": "basic,schedule,baseball",
            "upperCategoryId": "kbaseball",
            "fromDate": "2026-11-01",
            "toDate": "2026-11-10",
            "size": 100,
        },
    )
    (RAW_DIR / "ks2026_schedule.json").write_text(
        json.dumps(sched, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    manifest_entries = []
    for meta in KS_GAMES:
        gid = meta["game_id"]
        gnum = meta["series_game"]
        print(f"[KS Game {gnum}] Collecting {gid} ({meta['date']} {meta['away']}@{meta['home']})...")

        # Record / Boxscore
        rec = get_json_with_retry(
            session,
            f"{BASE_URL}/schedule/games/{gid}/record",
            referer=f"https://m.sports.naver.com/game/{gid}/record",
        )
        rec_path = KS_RAW_DIR / f"{gid}_record.json"
        rec_path.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")

        # Relay by inning
        innings = fetch_game_all_innings(session, gid, max_inning=15)
        total_pitches = 0
        seen_seqnos = set()
        for inn, idata in innings.items():
            inn_path = KS_RAW_DIR / f"{gid}_relay_inn{inn:02d}.json"
            inn_path.write_text(json.dumps(idata, ensure_ascii=False), encoding="utf-8")
            trd = idata["result"]["textRelayData"]
            for ab in trd.get("textRelays", []):
                for ev in ab.get("textOptions", []):
                    if ev.get("type") == 1 and "pitchNum" in ev:
                        seq = ev.get("seqno")
                        if seq not in seen_seqnos:
                            seen_seqnos.add(seq)
                            total_pitches += 1

        # Boxscore pitch sum check
        pb = rec["result"]["recordData"]["pitchersBoxscore"]
        away_bf = sum(int(p.get("bf") or 0) for p in pb.get("away", []))
        home_bf = sum(int(p.get("bf") or 0) for p in pb.get("home", []))
        box_total = away_bf + home_bf

        print(
            f"  -> {len(innings)} innings | relay pitches={total_pitches} | "
            f"boxscore pitches={box_total} (away={away_bf}, home={home_bf}) | diff={total_pitches - box_total}"
        )

        manifest_entries.append({
            "series_game": gnum,
            "game_id": gid,
            "date": meta["date"],
            "innings_collected": len(innings),
            "relay_pitch_count": total_pitches,
            "boxscore_pitch_count": box_total,
            "collected_at": collected_at,
            "sources": [
                f"{BASE_URL}/schedule/games/{gid}/record",
                f"{BASE_URL}/schedule/games/{gid}/relay?inning=1..{len(innings)}",
            ],
        })

    (RAW_DIR / "ks2026_collection_manifest.json").write_text(
        json.dumps(manifest_entries, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest_entries


def load_regular_season_target_games() -> list[dict]:
    """Load 2026 regular season games involving SS or KT prior to KS (2026-11-03)."""
    df = pd.read_csv(EWAR_GAMES_CSV, dtype=str)
    # SR_ID == '0' is KBO regular season, GAME_STATE_SC == '3' is completed game
    reg = df[
        (df["SR_ID"] == "0")
        & (df["GAME_STATE_SC"] == "3")
        & (df["G_DT"] < "20261103")
        & (df["AWAY_ID"].isin(["SS", "KT"]) | df["HOME_ID"].isin(["SS", "KT"]))
    ].copy()
    reg = reg.drop_duplicates(subset=["G_ID"]).sort_values(["G_DT", "G_ID"])
    games = []
    for r in reg.itertuples():
        # Naver gameId format: {G_ID}2026 (17 chars)
        gid = f"{r.G_ID}2026"
        games.append({
            "game_id": gid,
            "kbo_game_id": r.G_ID,
            "date": f"{r.G_DT[:4]}-{r.G_DT[4:6]}-{r.G_DT[6:8]}",
            "away": r.AWAY_ID,
            "home": r.HOME_ID,
        })
    return games


def _collect_one_regular_game(meta: dict) -> tuple[str, str, int]:
    gid = meta["game_id"]
    out_path = REG_RAW_DIR / f"{gid}.json.gz"
    if out_path.exists() and out_path.stat().st_size > 100:
        return gid, "cached", 0

    session = make_session()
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


def collect_regular_season(workers: int = 6) -> dict:
    REG_RAW_DIR.mkdir(parents=True, exist_ok=True)
    games = load_regular_season_target_games()
    print(f"[Regular Season 2026] Target SS/KT games before 2026-11-03: {len(games)}")

    stats = {"total": len(games), "ok": 0, "cached": 0, "empty": 0, "error": 0, "errors": []}
    t0 = time.time()

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(_collect_one_regular_game, g): g for g in games}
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
            if done % 25 == 0 or done == len(games):
                elapsed = time.time() - t0
                print(
                    f"  Progress: {done}/{len(games)} | ok={stats['ok']} cached={stats['cached']} "
                    f"empty={stats['empty']} err={stats['error']} | {elapsed:.1f}s"
                )

    stats["collected_at"] = datetime.now(KST).isoformat()
    (RAW_DIR / "regular_season_2026_manifest.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return stats


def main():
    parser = argparse.ArgumentParser(description="INTUITION 2026 KS & Regular Season Collector")
    parser.add_argument("--ks-only", action="store_true", help="Collect only 2026 KS Games 1-5")
    parser.add_argument("--reg-only", action="store_true", help="Collect only 2026 Regular Season SS/KT games")
    parser.add_argument("--workers", type=int, default=6, help="Thread workers for regular season collection")
    args = parser.parse_args()

    if not args.reg_only:
        collect_korean_series()
    if not args.ks_only:
        collect_regular_season(workers=args.workers)


if __name__ == "__main__":
    main()
