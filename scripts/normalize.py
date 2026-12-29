"""
INTUITION PROJECT — Data Normalizer (normalize.py)
Transforms raw Naver Sports relay & boxscore JSONs into analysis-ready,
E-WAR-compatible datasets for 2026 Korean Series (Games 1-5) and
2026 Regular Season (SS/KT pre-KS games, strictly leak-free).
"""

import argparse
import gzip
import json
import math
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
KS_RAW_DIR = RAW_DIR / "ks2026"
REG_RAW_DIR = RAW_DIR / "regular_season_2026"
PROC_DIR = DATA_DIR / "processed"

EWAR_PROFILES_CSV = Path(r"C:\Users\kimwo\OneDrive\바탕 화면\_Projects\e-war\data\raw\profiles.csv")

TEAM_NAME_MAP = {
    "SS": "삼성",
    "KT": "KT",
    "LG": "LG",
    "OB": "두산",
    "HT": "KIA",
    "SK": "SSG",
    "LT": "롯데",
    "HH": "한화",
    "NC": "NC",
    "WO": "키움",
}

# Standardized pitch type mapping (Korean raw -> canonical English & Korean)
PITCH_TYPE_MAP = {
    "직구": ("FF", "직구"),
    "포심": ("FF", "직구"),
    "투심": ("SI", "투심"),
    "싱커": ("SI", "투심"),
    "커터": ("FC", "커터"),
    "슬라이더": ("SL", "슬라이더"),
    "스위퍼": ("ST", "스위퍼"),
    "커브": ("CU", "커브"),
    "너클커브": ("KC", "너클커브"),
    "체인지업": ("CH", "체인지업"),
    "포크": ("FS", "포크"),
    "스플리터": ("FS", "포크"),
    "너클볼": ("KN", "너클볼"),
}

PITCH_RESULT_MAP = {
    "T": ("called_strike", False, False, False),
    "B": ("ball", False, False, False),
    "S": ("swinging_strike", True, True, False),
    "F": ("foul", True, False, False),
    "H": ("in_play", True, False, True),
    "W": ("foul_bunt", True, False, False),
    "V": ("missed_bunt", True, True, False),
}

POS_WORDS = ["투수", "포수", "1루수", "2루수", "3루수", "유격수", "좌익수", "중견수", "우익수", "좌중간", "우중간"]

KS_META = [
    {"series_game": 1, "game_id": "77771103SSKT02026", "date": "2026-11-03", "away": "SS", "home": "KT", "stadium": "수원"},
    {"series_game": 2, "game_id": "77771104SSKT02026", "date": "2026-11-04", "away": "SS", "home": "KT", "stadium": "수원"},
    {"series_game": 3, "game_id": "77771106KTSS02026", "date": "2026-11-06", "away": "KT", "home": "SS", "stadium": "대구"},
    {"series_game": 4, "game_id": "77771107KTSS02026", "date": "2026-11-07", "away": "KT", "home": "SS", "stadium": "대구"},
    {"series_game": 5, "game_id": "77771108KTSS02026", "date": "2026-11-08", "away": "KT", "home": "SS", "stadium": "대구"},
]


def parse_handedness(hit_type: str | None) -> tuple[str | None, str | None]:
    """Parse Korean handedness string like '우투좌타', '우언우타', '좌투양타' -> (throws, bats)."""
    if not hit_type or not isinstance(hit_type, str):
        return None, None
    throws = None
    bats = None
    if "우투" in hit_type or "우언" in hit_type or "우사" in hit_type:
        throws = "R"
    elif "좌투" in hit_type or "좌언" in hit_type or "좌사" in hit_type:
        throws = "L"
    if "우타" in hit_type:
        bats = "R"
    elif "좌타" in hit_type:
        bats = "L"
    elif "양타" in hit_type:
        bats = "S"
    return throws, bats


def parse_fielding_position(text: str | None) -> str | None:
    """Extract primary fielding position from play outcome text (E-WAR pbp_fielding compatible)."""
    if not text or not isinstance(text, str):
        return None
    body = text.split(" : ", 1)[-1]
    body = re.sub(r"\(.*?\)", "", body).strip()
    if any(w in body for w in ("삼진", "볼넷", "몸에 맞는", "고의4구", "고의사구")):
        return None
    for pos in POS_WORDS:
        if body.startswith(pos):
            return pos
    return None


def compute_pts_kinematics(pts: dict[str, Any] | None) -> dict[str, Any]:
    """Compute plate_z and induced vertical / horizontal movement from 9-param PTS kinematics."""
    out = {
        "plate_x_ft": None,
        "plate_y_ft": None,
        "plate_z_ft": None,
        "sz_top_ft": None,
        "sz_bot_ft": None,
        "release_x_ft": None,
        "release_y_ft": None,
        "release_z_ft": None,
        "vx0_fps": None,
        "vy0_fps": None,
        "vz0_fps": None,
        "ax_fps2": None,
        "ay_fps2": None,
        "az_fps2": None,
        "pfx_x_cm": None,
        "pfx_z_cm": None,
        "flight_time_sec": None,
        "batter_stance_pts": None,
    }
    if not pts or not isinstance(pts, dict):
        return out

    def _f(k):
        v = pts.get(k)
        if v is None or v == "":
            return None
        try:
            return float(v)
        except (ValueError, TypeError):
            return None

    x0, y0, z0 = _f("x0"), _f("y0"), _f("z0")
    vx0, vy0, vz0 = _f("vx0"), _f("vy0"), _f("vz0")
    ax, ay, az = _f("ax"), _f("ay"), _f("az")
    cpx, cpy = _f("crossPlateX"), _f("crossPlateY")
    top_sz, bot_sz = _f("topSz"), _f("bottomSz")

    out["plate_x_ft"] = cpx
    out["plate_y_ft"] = cpy
    out["sz_top_ft"] = top_sz
    out["sz_bot_ft"] = bot_sz
    out["release_x_ft"] = x0
    out["release_y_ft"] = y0
    out["release_z_ft"] = z0
    out["vx0_fps"] = vx0
    out["vy0_fps"] = vy0
    out["vz0_fps"] = vz0
    out["ax_fps2"] = ax
    out["ay_fps2"] = ay
    out["az_fps2"] = az
    out["batter_stance_pts"] = pts.get("stance")

    # Solve y0 + vy0*t + 0.5*ay*t^2 = y_target for flight time t > 0
    y_target = cpy if cpy is not None else 0.7083
    if y0 is not None and vy0 is not None and ay is not None:
        a = 0.5 * ay
        b = vy0
        c = y0 - y_target
        t = None
        if abs(a) < 1e-9:
            if abs(b) > 1e-9:
                t = -c / b
        else:
            disc = b * b - 4 * a * c
            if disc >= 0:
                sqrt_d = math.sqrt(disc)
                t1 = (-b - sqrt_d) / (2 * a)
                t2 = (-b + sqrt_d) / (2 * a)
                cands = [x for x in (t1, t2) if 0.05 < x < 1.5]
                if cands:
                    t = min(cands)
        if t is not None:
            out["flight_time_sec"] = round(t, 5)
            if z0 is not None and vz0 is not None and az is not None:
                pz = z0 + vz0 * t + 0.5 * az * (t ** 2)
                out["plate_z_ft"] = round(pz, 5)
            if ax is not None:
                # Horizontal break in cm (ft -> cm: * 30.48)
                out["pfx_x_cm"] = round(0.5 * ax * (t ** 2) * 30.48, 2)
            if az is not None:
                # Gravity-removed induced vertical break in cm (g = -32.174 ft/s^2)
                out["pfx_z_cm"] = round(0.5 * (az + 32.174) * (t ** 2) * 30.48, 2)
    return out


def build_player_lookup_from_trd(trd: dict, roster_acc: dict[str, dict], away_team: str, home_team: str) -> tuple[dict, dict]:
    """
    Extract player info from homeLineup/awayLineup/homeEntry/awayEntry.
    Returns (away_starting_catcher, home_starting_catcher).
    """
    starters = {"away": None, "home": None}
    for side_key, team_code, side_label in [
        ("awayLineup", away_team, "away"),
        ("homeLineup", home_team, "home"),
    ]:
        lu = trd.get(side_key) or {}
        for role_key, role_name in [("batter", "batter"), ("pitcher", "pitcher")]:
            for p in lu.get(role_key) or []:
                pid = str(p.get("pcode") or "").strip()
                if not pid:
                    continue
                throws, bats = parse_handedness(p.get("hitType"))
                existing = roster_acc.get(pid, {})
                roster_acc[pid] = {
                    "player_id": pid,
                    "player_name": p.get("name") or existing.get("player_name"),
                    "team": team_code,
                    "hit_type_raw": p.get("hitType") or existing.get("hit_type_raw"),
                    "throws": throws or existing.get("throws"),
                    "bats": bats or existing.get("bats"),
                    "birth_date": p.get("birth") or existing.get("birth_date"),
                    "pos_name": p.get("posName") or existing.get("pos_name"),
                }
                if role_key == "batter" and (p.get("pos") == 2 or p.get("posName") == "포수"):
                    if p.get("seqno") == 1 and starters[side_label] is None:
                        starters[side_label] = {"player_id": pid, "player_name": p.get("name")}
        # Also scan entries for bench players
        entry_key = "awayEntry" if side_label == "away" else "homeEntry"
        for p in (trd.get(entry_key) or []):
            if not isinstance(p, dict):
                continue
            pid = str(p.get("pcode") or "").strip()
            if not pid:
                continue
            throws, bats = parse_handedness(p.get("hitType"))
            if pid not in roster_acc:
                roster_acc[pid] = {
                    "player_id": pid,
                    "player_name": p.get("name"),
                    "team": team_code,
                    "hit_type_raw": p.get("hitType"),
                    "throws": throws,
                    "bats": bats,
                    "birth_date": p.get("birth"),
                    "pos_name": p.get("posName"),
                }

    # Fallback if starting catcher had seqno != 1
    for side_key, side_label in [("awayLineup", "away"), ("homeLineup", "home")]:
        if starters[side_label] is None:
            lu = trd.get(side_key) or {}
            cands = [b for b in (lu.get("batter") or []) if b.get("pos") == 2 or b.get("posName") == "포수"]
            if cands:
                cands.sort(key=lambda x: int(x.get("seqno") or 99))
                starters[side_label] = {"player_id": str(cands[0].get("pcode")), "player_name": cands[0].get("name")}

    return starters["away"], starters["home"]


def parse_game_relays(
    game_id: str,
    game_date: str,
    away_team: str,
    home_team: str,
    stadium: str | None,
    series_game: int | None,
    innings_dict: dict[int, dict],
    collected_at: str,
    source_name: str = "naver_sports_relay_pts",
) -> tuple[list[dict], list[dict], dict[str, dict]]:
    """
    Parse all innings of a single game in strict chronological (seqno) order.
    Tracks defensive catchers, pitcher game pitch counts, times through order,
    previous pitch type, pre/post counts, and no-pitch PA events (e.g., auto IBB).
    """
    roster: dict[str, dict] = {}
    name_to_id_by_team: dict[str, dict[str, str]] = {away_team: {}, home_team: {}}

    # Gather player roster & starting catchers from inning 1 (and update across innings)
    cur_catcher: dict[str, dict | None] = {away_team: None, home_team: None}
    for inn in sorted(innings_dict.keys()):
        trd = (innings_dict[inn].get("result") or {}).get("textRelayData") or {}
        ac, hc = build_player_lookup_from_trd(trd, roster, away_team, home_team)
        if cur_catcher[away_team] is None and ac is not None:
            cur_catcher[away_team] = ac
        if cur_catcher[home_team] is None and hc is not None:
            cur_catcher[home_team] = hc

    for pid, info in roster.items():
        t = info.get("team")
        nm = info.get("player_name")
        if t in name_to_id_by_team and nm:
            name_to_id_by_team[t][nm] = pid

    # Flatten all at-bats and events across innings, deduplicating by seqno
    # Note: textRelays in Naver API are reverse-chronological within an inning,
    # while textOptions within an at-bat are chronological (ascending seqno).
    raw_events = []
    seen_seqnos = set()
    ab_uid_counter = 0

    for inn in sorted(innings_dict.keys()):
        trd = (innings_dict[inn].get("result") or {}).get("textRelayData") or {}
        relays = trd.get("textRelays") or []
        # Sort atbats by minimum seqno ascending
        ab_list = []
        for ab in relays:
            opts = ab.get("textOptions") or []
            if not opts:
                continue
            min_seq = min(int(e.get("seqno") or 0) for e in opts)
            ab_list.append((min_seq, ab))
        ab_list.sort(key=lambda x: x[0])

        for _, ab in ab_list:
            pts_by_id = {
                p["pitchId"]: p
                for p in (ab.get("ptsOptions") or [])
                if isinstance(p, dict) and p.get("pitchId")
            }
            ab_title = ab.get("title") or ""
            ab_inn = ab.get("inn")
            ab_hoa = str(ab.get("homeOrAway"))  # '0' = top (away batting), '1' = bottom (home batting)
            opts = sorted(ab.get("textOptions") or [], key=lambda e: int(e.get("seqno") or 0))
            ab_uid_counter += 1
            ab_uid = f"{game_id}_AB{ab_uid_counter:03d}"

            # Find PA final outcome event (type 13 or 23) within this at-bat
            pa_outcome_text = None
            pa_outcome_type = None
            for ev in opts:
                if ev.get("type") in (13, 23) and ev.get("text"):
                    pa_outcome_text = ev.get("text")
                    pa_outcome_type = ev.get("type")

            for ev in opts:
                seq = int(ev.get("seqno") or 0)
                if seq in seen_seqnos:
                    continue
                seen_seqnos.add(seq)
                raw_events.append({
                    "seqno": seq,
                    "ab_uid": ab_uid,
                    "ab_title": ab_title,
                    "inning": int(ab_inn) if ab_inn is not None else inn,
                    "home_or_away": ab_hoa,
                    "pa_outcome_text": pa_outcome_text,
                    "pa_outcome_type": pa_outcome_type,
                    "pts_by_id": pts_by_id,
                    "ev": ev,
                })

    raw_events.sort(key=lambda x: x["seqno"])

    pitches_rows: list[dict] = []
    pa_records: dict[str, dict] = {}

    game_pitch_seq = 0
    pitcher_pitch_counts: dict[str, int] = {}
    pitcher_pa_counts: dict[str, int] = {}
    pitcher_prev_pitch: dict[str, str | None] = {}
    pitcher_prev_pitch_code: dict[str, str | None] = {}
    ab_pitch_state: dict[str, dict] = {}
    last_inning_half_state: dict[tuple[int, str], dict] = {}
    seen_pitcher_ab: set[tuple[str, str]] = set()

    for item in raw_events:
        ev = item["ev"]
        et = ev.get("type")
        txt = ev.get("text") or ""
        ab_uid = item["ab_uid"]
        hoa = item["home_or_away"]
        defense_team = home_team if hoa == "0" else away_team
        offense_team = away_team if hoa == "0" else home_team
        state = ev.get("currentGameState") or {}

        # Track catcher substitutions (type=2)
        if et == 2 and "포수" in txt:
            # Pattern 1: "... : 포수 {name} (으)로 교체"
            m1 = re.search(r":\s*포수\s+([가-힣A-Za-z]+)\s*\(으\)로\s*교체", txt)
            # Pattern 2: "{old_pos} {name} : 포수(으)로 수비위치 변경"
            m2 = re.search(r"([가-힣A-Za-z]+)\s*:\s*포수\(으\)로\s*수비위치\s*변경", txt)
            new_c_name = None
            if m1:
                new_c_name = m1.group(1).strip()
            elif m2:
                new_c_name = m2.group(1).strip()
            if new_c_name:
                new_c_id = name_to_id_by_team.get(defense_team, {}).get(new_c_name)
                if new_c_id is None:
                    # fallback search across all roster
                    for pid, info in roster.items():
                        if info.get("player_name") == new_c_name:
                            new_c_id = pid
                            break
                cur_catcher[defense_team] = {"player_id": new_c_id, "player_name": new_c_name}

        # Track PA-level records (especially no-pitch events like automatic IBB)
        if et in (13, 23) and ab_uid not in pa_records:
            pid_p = str(state.get("pitcher") or "").strip() or None
            pid_b = str(state.get("batter") or "").strip() or None
            is_auto_ibb = ("자동 고의4구" in txt) or ("자동 고의사구" in txt)
            catcher_now = cur_catcher.get(defense_team) or {}
            pa_records[ab_uid] = {
                "game_id": game_id,
                "game_date": game_date,
                "series_game": series_game,
                "pa_id": ab_uid,
                "inning": item["inning"],
                "top_bot": "TOP" if hoa == "0" else "BOT",
                "batting_team": offense_team,
                "fielding_team": defense_team,
                "atbat_title": item["ab_title"],
                "pitcher_id": pid_p,
                "pitcher_name": roster.get(pid_p, {}).get("player_name") if pid_p else None,
                "batter_id": pid_b,
                "batter_name": roster.get(pid_b, {}).get("player_name") if pid_b else None,
                "catcher_id": catcher_now.get("player_id"),
                "catcher_name": catcher_now.get("player_name"),
                "pitch_count": 0,
                "is_no_pitch_event": is_auto_ibb,
                "no_pitch_event_type": "automatic_ibb" if is_auto_ibb else None,
                "pa_result_text": txt,
                "fielding_position": parse_fielding_position(txt),
                "seqno_result": item["seqno"],
            }

        # Track non-pitch count changes (e.g., pitch clock violation ball/strike, type=7)
        if et == 7 and ("피치클락" in txt or "스트라이크" in txt or "볼" in txt):
            cb = state.get("ball")
            cs = state.get("strike")
            if cb is not None and cs is not None and str(cb).isdigit() and str(cs).isdigit():
                ab_pitch_state[ab_uid] = {"b_after": int(cb), "s_after": int(cs)}

        # Process actual pitch events (type=1 with pitchNum)
        if et != 1 or ev.get("pitchNum") is None:
            continue

        game_pitch_seq += 1
        pid_p = str(state.get("pitcher") or "").strip() or None
        pid_b = str(state.get("batter") or "").strip() or None

        # Update pitcher PA count & times through order (TTO)
        if pid_p and (pid_p, ab_uid) not in seen_pitcher_ab:
            seen_pitcher_ab.add((pid_p, ab_uid))
            pitcher_pa_counts[pid_p] = pitcher_pa_counts.get(pid_p, 0) + 1
        bf_num = pitcher_pa_counts.get(pid_p, 1) if pid_p else None
        tto = ((bf_num - 1) // 9) + 1 if bf_num else None

        # Update pitcher cumulative pitch count in game
        if pid_p:
            pitcher_pitch_counts[pid_p] = pitcher_pitch_counts.get(pid_p, 0) + 1
        pitcher_game_pitch_num = pitcher_pitch_counts.get(pid_p) if pid_p else None

        # Pre-pitch & post-pitch ball/strike counts
        b_after = int(state["ball"]) if state.get("ball") is not None and str(state.get("ball")).isdigit() else None
        s_after = int(state["strike"]) if state.get("strike") is not None and str(state.get("strike")).isdigit() else None
        prev_ab = ab_pitch_state.get(ab_uid)
        if prev_ab is None:
            b_before, s_before = 0, 0
        else:
            b_before, s_before = prev_ab["b_after"], prev_ab["s_after"]
        ab_pitch_state[ab_uid] = {"b_after": b_after, "s_after": s_after}

        # Pre-pitch game state (score, outs, runners)
        outs_before = int(state["out"]) if state.get("out") is not None and str(state.get("out")).isdigit() else None
        home_score_before = int(state["homeScore"]) if state.get("homeScore") is not None else None
        away_score_before = int(state["awayScore"]) if state.get("awayScore") is not None else None
        on_1b = 1 if str(state.get("base1") or "0") not in ("0", "", "None") else 0
        on_2b = 1 if str(state.get("base2") or "0") not in ("0", "", "None") else 0
        on_3b = 1 if str(state.get("base3") or "0") not in ("0", "", "None") else 0
        base_state = f"{on_1b}{on_2b}{on_3b}"

        # Score diff from pitching team's perspective
        if home_score_before is not None and away_score_before is not None:
            if defense_team == home_team:
                score_diff_pitching = home_score_before - away_score_before
            else:
                score_diff_pitching = away_score_before - home_score_before
        else:
            score_diff_pitching = None

        # Pitch type & result normalization
        stuff_raw = (ev.get("stuff") or "").strip() or None
        pitch_type_code, pitch_type_kr = PITCH_TYPE_MAP.get(stuff_raw, (None, stuff_raw)) if stuff_raw else (None, None)

        speed_raw = ev.get("speed")
        try:
            speed_kmh = float(speed_raw) if speed_raw not in (None, "", "0") else None
        except (ValueError, TypeError):
            speed_kmh = None

        pr_raw = ev.get("pitchResult")
        pr_label, is_swing, is_whiff, is_in_play = PITCH_RESULT_MAP.get(pr_raw, (None, None, None, None))

        # PTS kinematics
        pts_id = ev.get("ptsPitchId")
        pts = item["pts_by_id"].get(pts_id) if pts_id else None
        kin = compute_pts_kinematics(pts)

        # Player metadata
        p_info = roster.get(pid_p, {}) if pid_p else {}
        b_info = roster.get(pid_b, {}) if pid_b else {}
        catcher_now = cur_catcher.get(defense_team) or {}

        # Batter handedness: prefer PTS stance if switch hitter ('S'), else roster bats
        b_bats = b_info.get("bats")
        if b_bats == "S" and kin["batter_stance_pts"] in ("L", "R"):
            b_bats_effective = kin["batter_stance_pts"]
        else:
            b_bats_effective = b_bats or kin["batter_stance_pts"]

        # Previous pitch info (within same pitcher in same game)
        prev_pt_kr = pitcher_prev_pitch.get(pid_p) if pid_p else None
        prev_pt_code = pitcher_prev_pitch_code.get(pid_p) if pid_p else None
        if pid_p:
            pitcher_prev_pitch[pid_p] = pitch_type_kr
            pitcher_prev_pitch_code[pid_p] = pitch_type_code

        # Check core field completeness
        has_missing_core = any(
            x is None
            for x in [pitch_type_kr, speed_kmh, kin["plate_x_ft"], kin["plate_z_ft"], pid_p, pid_b, catcher_now.get("player_id")]
        )

        # Extract batting order from atbat_title (e.g., "7번타자 허경민")
        m_ord = re.match(r"^(\d+)번타자", item["ab_title"])
        batting_order = int(m_ord.group(1)) if m_ord else None

        row = {
            # Game info
            "game_id": game_id,
            "game_date": game_date,
            "series_game": series_game,
            "stadium": stadium,
            "home_team": home_team,
            "away_team": away_team,
            "inning": item["inning"],
            "top_bot": "TOP" if hoa == "0" else "BOT",
            "batting_team": offense_team,
            "fielding_team": defense_team,
            "home_score_before": home_score_before,
            "away_score_before": away_score_before,
            "score_diff_pitching_team": score_diff_pitching,
            "outs_before": outs_before,
            "on_1b": on_1b,
            "on_2b": on_2b,
            "on_3b": on_3b,
            "base_state": base_state,
            # Player info
            "pitcher_id": pid_p,
            "pitcher_name": p_info.get("player_name"),
            "pitcher_throws": p_info.get("throws"),
            "batter_id": pid_b,
            "batter_name": b_info.get("player_name"),
            "batter_bats": b_bats_effective,
            "batter_bats_roster": b_bats,
            "batting_order": batting_order,
            "catcher_id": catcher_now.get("player_id"),
            "catcher_name": catcher_now.get("player_name"),
            # Pitch sequencing & counts
            "game_pitch_seq": game_pitch_seq,
            "pa_id": ab_uid,
            "pa_pitch_seq": int(ev.get("pitchNum")),
            "pitcher_game_pitch_count": pitcher_game_pitch_num,
            "pitcher_bf_num": bf_num,
            "times_through_order": tto,
            "balls_before": b_before,
            "strikes_before": s_before,
            "balls_after": b_after,
            "strikes_after": s_after,
            "count_before": f"{b_before}-{s_before}" if b_before is not None and s_before is not None else None,
            "count_after": f"{b_after}-{s_after}" if b_after is not None and s_after is not None else None,
            # Pitch characteristics
            "pitch_type_raw": stuff_raw,
            "pitch_type": pitch_type_kr,
            "pitch_type_code": pitch_type_code,
            "prev_pitch_type": prev_pt_kr,
            "prev_pitch_type_code": prev_pt_code,
            "speed_kmh": speed_kmh,
            # Actual pitch location (NOT catcher target — target is unavailable and not inferred)
            "plate_x_ft": kin["plate_x_ft"],
            "plate_y_ft": kin["plate_y_ft"],
            "plate_z_ft": kin["plate_z_ft"],
            "sz_top_ft": kin["sz_top_ft"],
            "sz_bot_ft": kin["sz_bot_ft"],
            "catcher_target_x_ft": None,  # Unavailable in public KBO/Naver PTS
            "catcher_target_z_ft": None,  # Unavailable in public KBO/Naver PTS
            # Pitch outcome
            "pitch_result_raw": pr_raw,
            "pitch_result": pr_label,
            "pitch_result_text": txt,
            "is_swing": is_swing,
            "is_whiff": is_whiff,
            "is_in_play": is_in_play,
            "pa_result_text": item["pa_outcome_text"],
            # Additional physics & batted ball (null where unavailable)
            "spin_rate_rpm": None,  # Unavailable in Naver PTS API
            "pfx_x_cm": kin["pfx_x_cm"],
            "pfx_z_cm": kin["pfx_z_cm"],
            "release_x_ft": kin["release_x_ft"],
            "release_y_ft": kin["release_y_ft"],
            "release_z_ft": kin["release_z_ft"],
            "vx0_fps": kin["vx0_fps"],
            "vy0_fps": kin["vy0_fps"],
            "vz0_fps": kin["vz0_fps"],
            "ax_fps2": kin["ax_fps2"],
            "ay_fps2": kin["ay_fps2"],
            "az_fps2": kin["az_fps2"],
            "flight_time_sec": kin["flight_time_sec"],
            "exit_velocity_kmh": None,  # Unavailable in Naver PTS API
            "launch_angle_deg": None,   # Unavailable in Naver PTS API
            "fielding_position": parse_fielding_position(item["pa_outcome_text"]) if is_in_play else None,
            # Provenance & quality
            "source": source_name,
            "raw_record_id": f"{game_id}:{item['seqno']}:{pts_id or 'NO_PTS'}",
            "seqno": item["seqno"],
            "pts_pitch_id": pts_id,
            "collected_at": collected_at,
            "has_missing_core_field": has_missing_core,
            "cross_validation_status": "pending",
        }
        pitches_rows.append(row)

        # Ensure PA record exists and increment pitch_count
        if ab_uid not in pa_records:
            pa_records[ab_uid] = {
                "game_id": game_id,
                "game_date": game_date,
                "series_game": series_game,
                "pa_id": ab_uid,
                "inning": item["inning"],
                "top_bot": "TOP" if hoa == "0" else "BOT",
                "batting_team": offense_team,
                "fielding_team": defense_team,
                "atbat_title": item["ab_title"],
                "pitcher_id": pid_p,
                "pitcher_name": p_info.get("player_name"),
                "batter_id": pid_b,
                "batter_name": b_info.get("player_name"),
                "catcher_id": catcher_now.get("player_id"),
                "catcher_name": catcher_now.get("player_name"),
                "pitch_count": 0,
                "is_no_pitch_event": False,
                "no_pitch_event_type": None,
                "pa_result_text": item["pa_outcome_text"],
                "fielding_position": parse_fielding_position(item["pa_outcome_text"]),
                "seqno_result": None,
            }
        pa_records[ab_uid]["pitch_count"] += 1

    pa_list = list(pa_records.values())
    return pitches_rows, pa_list, roster


def normalize_korean_series() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, dict]]:
    manifest_path = RAW_DIR / "ks2026_collection_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    collected_map = {m["game_id"]: m["collected_at"] for m in manifest}

    all_pitches = []
    all_pas = []
    game_meta_rows = []
    combined_roster: dict[str, dict] = {}

    for meta in KS_META:
        gid = meta["game_id"]
        rec = json.loads((KS_RAW_DIR / f"{gid}_record.json").read_text(encoding="utf-8"))
        ginfo = rec["result"]["recordData"]["gameInfo"]
        pb = rec["result"]["recordData"]["pitchersBoxscore"]
        sb = rec["result"]["recordData"]["scoreBoard"]

        innings_dict = {}
        for p in sorted(KS_RAW_DIR.glob(f"{gid}_relay_inn*.json")):
            inn_num = int(p.stem.split("_inn")[-1])
            innings_dict[inn_num] = json.loads(p.read_text(encoding="utf-8"))

        p_rows, pa_rows, roster = parse_game_relays(
            game_id=gid,
            game_date=meta["date"],
            away_team=meta["away"],
            home_team=meta["home"],
            stadium=ginfo.get("stadium") or meta["stadium"],
            series_game=meta["series_game"],
            innings_dict=innings_dict,
            collected_at=collected_map.get(gid, datetime.now(KST).isoformat()),
            source_name="naver_sports_relay_pts",
        )
        all_pitches.extend(p_rows)
        all_pas.extend(pa_rows)
        combined_roster.update(roster)

        away_box_p = sum(int(x.get("bf") or 0) for x in pb.get("away", []))
        home_box_p = sum(int(x.get("bf") or 0) for x in pb.get("home", []))
        away_runs = sb.get("rheb", {}).get("away", {}).get("r")
        home_runs = sb.get("rheb", {}).get("home", {}).get("r")

        game_meta_rows.append({
            "game_id": gid,
            "game_date": meta["date"],
            "series_game": meta["series_game"],
            "stadium": ginfo.get("stadium") or meta["stadium"],
            "away_team": meta["away"],
            "home_team": meta["home"],
            "away_team_name": ginfo.get("aFullName"),
            "home_team_name": ginfo.get("hFullName"),
            "start_time": ginfo.get("gtime"),
            "innings": len(innings_dict),
            "is_extra_innings": len(innings_dict) > 9,
            "away_score": away_runs,
            "home_score": home_runs,
            "pts_flag": ginfo.get("ptsFlag"),
            "relay_pitches": len(p_rows),
            "boxscore_pitches": away_box_p + home_box_p,
            "boxscore_away_pitches": away_box_p,
            "boxscore_home_pitches": home_box_p,
            "pitch_count_diff": len(p_rows) - (away_box_p + home_box_p),
            "pa_records": len(pa_rows),
            "no_pitch_pa_events": sum(1 for x in pa_rows if x["is_no_pitch_event"]),
            "collected_at": collected_map.get(gid),
        })

    df_pitches = pd.DataFrame(all_pitches)
    df_pas = pd.DataFrame(all_pas)
    df_meta = pd.DataFrame(game_meta_rows)
    return df_pitches, df_pas, df_meta, combined_roster


def normalize_regular_season() -> tuple[pd.DataFrame, dict[str, dict]]:
    files = sorted(REG_RAW_DIR.glob("*.json.gz"))
    print(f"[Normalize Regular Season] Reading {len(files)} raw game files...")
    all_pitches = []
    reg_roster: dict[str, dict] = {}
    for idx, fp in enumerate(files, 1):
        with gzip.open(fp, "rt", encoding="utf-8") as f:
            payload = json.load(f)
        meta = payload["meta"]
        gid = payload["game_id"]
        # Strict anti-leakage guard: must be strictly before KS Game 1 (2026-11-03)
        if meta["date"] >= "2026-11-03":
            continue
        innings_dict = {int(k): v for k, v in payload["innings"].items()}
        p_rows, _, roster = parse_game_relays(
            game_id=gid,
            game_date=meta["date"],
            away_team=meta["away"],
            home_team=meta["home"],
            stadium=None,
            series_game=None,
            innings_dict=innings_dict,
            collected_at=payload.get("collected_at", datetime.now(KST).isoformat()),
            source_name="naver_sports_relay_pts_regular_2026",
        )
        all_pitches.extend(p_rows)
        reg_roster.update(roster)
        if idx % 50 == 0 or idx == len(files):
            print(f"  Parsed {idx}/{len(files)} games | cumulative pitches={len(all_pitches):,}")

    df_reg = pd.DataFrame(all_pitches)
    return df_reg, reg_roster


def build_player_mapping(
    df_ks: pd.DataFrame,
    df_reg: pd.DataFrame,
    ks_roster: dict[str, dict],
) -> pd.DataFrame:
    ewar_prof = pd.read_csv(EWAR_PROFILES_CSV, dtype=str)
    ewar_map = {}
    for r in ewar_prof.itertuples():
        pid = str(r.playerId).strip()
        if pid not in ewar_map:
            ewar_map[pid] = {"birth": r.birth, "position": r.position, "kind": r.kind}

    ks_pids = set(df_ks["pitcher_id"].dropna()) | set(df_ks["batter_id"].dropna()) | set(df_ks["catcher_id"].dropna())
    ks_pitchers = set(df_ks["pitcher_id"].dropna())
    ks_batters = set(df_ks["batter_id"].dropna())
    ks_catchers = set(df_ks["catcher_id"].dropna())

    reg_thrown = df_reg.groupby("pitcher_id").size().to_dict() if not df_reg.empty else {}
    reg_seen = df_reg.groupby("batter_id").size().to_dict() if not df_reg.empty else {}
    reg_caught = df_reg.groupby("catcher_id").size().to_dict() if not df_reg.empty else {}

    ks_thrown = df_ks.groupby("pitcher_id").size().to_dict()
    ks_seen = df_ks.groupby("batter_id").size().to_dict()
    ks_caught = df_ks.groupby("catcher_id").size().to_dict()

    rows = []
    for pid in sorted(ks_pids):
        info = ks_roster.get(pid, {})
        ep = ewar_map.get(pid)
        roles = []
        if pid in ks_pitchers:
            roles.append("pitcher")
        if pid in ks_catchers:
            roles.append("catcher")
        if pid in ks_batters:
            roles.append("batter")
        rows.append({
            "player_id": pid,
            "player_name": info.get("player_name"),
            "team": info.get("team"),
            "ks_roles": "|".join(roles),
            "throws": info.get("throws"),
            "bats": info.get("bats"),
            "hit_type_raw": info.get("hit_type_raw"),
            "birth_date": info.get("birth_date") or (ep["birth"] if ep else None),
            "ewar_profile_matched": ep is not None,
            "ewar_position_raw": ep["position"] if ep else None,
            "ks_pitches_thrown": int(ks_thrown.get(pid, 0)),
            "ks_pitches_seen": int(ks_seen.get(pid, 0)),
            "ks_pitches_caught": int(ks_caught.get(pid, 0)),
            "reg2026_pitches_thrown": int(reg_thrown.get(pid, 0)),
            "reg2026_pitches_seen": int(reg_seen.get(pid, 0)),
            "reg2026_pitches_caught": int(reg_caught.get(pid, 0)),
            "reg2026_linked": (reg_thrown.get(pid, 0) + reg_seen.get(pid, 0) + reg_caught.get(pid, 0)) > 0,
        })
    return pd.DataFrame(rows).sort_values(["team", "ks_roles", "player_name"]).reset_index(drop=True)


def write_data_dictionary():
    dd = {
        "project": "INTUITION PROJECT — 2026 KBO Korean Series Pitch-by-Pitch Dataset",
        "generated_at": datetime.now(KST).isoformat(),
        "coordinate_system": {
            "source": "Naver Sports PTS (Pitch Tracking System)",
            "units": "feet (ft) for positions and zone boundaries; ft/s for velocity; ft/s^2 for acceleration; cm for induced movement; km/h for pitch speed",
            "plate_x_ft": "Horizontal location crossing home plate from catcher perspective (negative = left / 3B side, positive = right / 1B side)",
            "plate_y_ft": "Depth plane where crossPlateX is measured (typically 0.7083 ft = middle of home plate front edge)",
            "plate_z_ft": "Vertical height above ground crossing plate_y_ft, computed via z0 + vz0*t + 0.5*az*t^2",
            "actual_vs_target": "plate_x_ft and plate_z_ft represent ACTUAL pitch crossing locations. Catcher requested target (catcher_target_x_ft, catcher_target_z_ft) is NOT available in public KBO/Naver feeds and is strictly left null.",
        },
        "null_policy": "Missing or unavailable fields (spin_rate_rpm, exit_velocity_kmh, launch_angle_deg, catcher_target_x_ft, catcher_target_z_ft) are explicitly stored as null and never imputed or fabricated.",
        "anti_leakage_policy": "regular_season_reference.parquet contains strictly 2026 KBO regular season games played before 2026-11-03 (KS Game 1).",
        "tables": {
            "ks2026_pitches": {
                "files": ["data/ks2026_pitches.csv", "data/ks2026_pitches.parquet"],
                "grain": "1 row = 1 actual pitch thrown in 2026 KBO Korean Series Games 1-5",
                "key_columns": {
                    "game_id": "17-char Naver/KBO game ID (e.g., 77771103SSKT02026)",
                    "series_game": "Korean Series game number (1-5)",
                    "balls_before / strikes_before": "Exact pre-pitch ball/strike count",
                    "balls_after / strikes_after": "Exact post-pitch ball/strike count from Naver currentGameState",
                    "pitch_type / pitch_type_code": "Normalized Korean pitch name and MLB-style code (FF/SI/FC/SL/ST/CU/CH/FS)",
                    "prev_pitch_type": "Previous pitch thrown by the same pitcher in the same game (for pitch sequencing)",
                    "pitcher_game_pitch_count": "Cumulative pitch count of pitcher in current game (including current pitch)",
                    "times_through_order": "Times through batting order (1=BF 1-9, 2=BF 10-18, 3=BF 19-27, ...)",
                    "catcher_id / catcher_name": "Defensive catcher on the field for this exact pitch (tracks mid-game substitutions via type=2 relay events)",
                    "pfx_x_cm / pfx_z_cm": "Horizontal break (cm) and gravity-removed induced vertical break (cm)",
                },
            },
            "ks2026_plate_appearances": {
                "files": ["data/ks2026_plate_appearances.csv"],
                "grain": "1 row = 1 plate appearance record (including 0-pitch automatic intentional walks flagged by is_no_pitch_event=True)",
            },
            "ks2026_game_metadata": {
                "files": ["data/ks2026_game_metadata.csv"],
                "grain": "1 row = 1 Korean Series game with official boxscore pitch reconciliation",
            },
            "regular_season_reference": {
                "files": ["data/regular_season_reference.parquet"],
                "grain": "1 row = 1 actual pitch thrown in 2026 regular season games involving SS or KT prior to 2026-11-03",
            },
            "player_mapping": {
                "files": ["data/player_mapping.csv"],
                "grain": "1 row = 1 unique player (pitcher/batter/catcher) appearing in 2026 KS, linked to E-WAR profiles.csv and 2026 regular season pitch counts",
            },
        },
    }
    (DATA_DIR / "data_dictionary.json").write_text(
        json.dumps(dd, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def main():
    parser = argparse.ArgumentParser(description="INTUITION 2026 KS & Regular Season Normalizer")
    parser.add_argument("--ks-only", action="store_true", help="Normalize only KS 2026")
    args = parser.parse_args()

    PROC_DIR.mkdir(parents=True, exist_ok=True)

    print("=== Normalizing 2026 Korean Series (Games 1-5) ===")
    df_ks, df_pas, df_meta, ks_roster = normalize_korean_series()
    print(f"KS pitches: {len(df_ks):,} | PA records: {len(df_pas):,} | Games: {len(df_meta)}")

    if not args.ks_only and REG_RAW_DIR.exists() and any(REG_RAW_DIR.glob("*.json.gz")):
        print("=== Normalizing 2026 Regular Season Reference (SS/KT) ===")
        df_reg, _ = normalize_regular_season()
        print(f"Regular season pitches: {len(df_reg):,} across {df_reg['game_id'].nunique()} games")
    else:
        df_reg = pd.DataFrame()

    df_players = build_player_mapping(df_ks, df_reg, ks_roster)

    # Save primary deliverables under data/ (and processed copies under data/processed/)
    df_ks.to_csv(DATA_DIR / "ks2026_pitches.csv", index=False, encoding="utf-8-sig")
    df_ks.to_parquet(DATA_DIR / "ks2026_pitches.parquet", index=False)
    df_ks.to_parquet(PROC_DIR / "ks2026_pitches.parquet", index=False)

    df_pas.to_csv(DATA_DIR / "ks2026_plate_appearances.csv", index=False, encoding="utf-8-sig")
    df_pas.to_csv(PROC_DIR / "ks2026_plate_appearances.csv", index=False, encoding="utf-8-sig")

    df_meta.to_csv(DATA_DIR / "ks2026_game_metadata.csv", index=False, encoding="utf-8-sig")
    df_players.to_csv(DATA_DIR / "player_mapping.csv", index=False, encoding="utf-8-sig")

    if not df_reg.empty:
        df_reg.to_parquet(DATA_DIR / "regular_season_reference.parquet", index=False)
        df_reg.to_parquet(PROC_DIR / "regular_season_reference.parquet", index=False)

    write_data_dictionary()
    print("=== Normalization complete! ===")


if __name__ == "__main__":
    main()
