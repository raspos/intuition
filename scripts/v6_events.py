"""Reconstruct pitch and separate non-pitch events from read-only Naver relay snapshots.

base_before/after are first-second-third, e.g. '100' for first base only.
The feed's base fields are batting-order slots, never player identifiers.
"""
from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import groupby
from pathlib import Path
from typing import NamedTuple
import gzip
import json
import re

import pandas as pd


def _sources(root):
    raw = Path(root) / "data/raw"
    for path in sorted((raw / "regular_season_2026").glob("*.json.gz")):
        yield (path,)
    for _, series in groupby(sorted((raw / "ks2026").glob("*_relay_inn*.json")),
                            key=lambda p: p.name.split("_")[0]):
        yield tuple(series)


def _compact(paths):
    """Match normalize.py ordering. Preserve substitutions sharing a seqno with a lineup record."""
    first = paths[0]
    if first.suffix == ".gz":
        data = json.loads(gzip.decompress(first.read_bytes()))
        gid = data["game_id"]
        innings = sorted((int(k), v) for k, v in data["innings"].items())
    else:
        gid = first.name.split("_")[0]
        innings = [(int(p.stem[-2:]), json.loads(p.read_bytes())) for p in paths]
    order, names, scores = {}, {}, {}
    opts = []
    seen, emitted = set(), set()
    duplicates = Counter()
    for i, item in innings:
        trd = item["result"]["textRelayData"]
        for side, name in enumerate(["away", "home"]):
            for player in (trd.get(name+"Lineup") or {}).get("batter", []):
                pid = str(player["pcode"])
                names[pid] = player.get("name")
                order[pid] = str(player.get("batOrder"))
            for inn, runs in trd.get("inningScore", {}).get(name, {}).items():
                if str(runs).isdigit():
                    scores[f"{inn}_{side}"] = int(runs)
        at_bats = [r for r in trd["textRelays"] if r.get("textOptions")]
        at_bats.sort(key=lambda r: min(int(e.get("seqno") or 0) for e in r["textOptions"]))
        for ab in at_bats:
            for ev in sorted(ab["textOptions"], key=lambda e: int(e.get("seqno") or 0)):
                seq = int(ev.get("seqno") or 0)
                tag = ev["type"]
                if seq in seen:
                    duplicates[tag] += 1
                    if (seq, tag) in emitted or tag != 2:
                        continue
                seen.add(seq)
                emitted.add((seq, tag))
                s = ev["currentGameState"]
                side = int(ab["homeOrAway"])
                change = ev.get("playerChange") or {}
                opts.append((int(ab.get("inn") or i), side, seq, tag, ev.get("text") or "",
                             ev.get("ptsPitchId"), ev.get("pitchResult"), ev.get("pitchNum"),
                             s.get("pitcher"), s.get("batter"), str((ev.get("batterRecord") or {}).get("batOrder") or ""),
                             (change.get("inPlayer") or {}).get("playerId"),
                             (change.get("outPlayer") or {}).get("playerId"),
                             int(s["out"]), s["base1"] + s["base2"] + s["base3"],
                             int(s["homeScore" if side else "awayScore"]), int(s["ball"]), int(s["strike"])))
    opts.sort(key=lambda e: e[2])
    return gid, scores, order, names, dict(duplicates), opts


def _games(root):
    with ThreadPoolExecutor(max_workers=3) as pool:
        yield from pool.map(_compact, _sources(root))


class Line(NamedTuple):
    inn: int
    side: int
    seq: int
    tag: int
    text: str
    pts: str | None
    result: str | None
    pitch: int | None
    pitcher: str
    batter: str
    slot: str
    incoming: str | None
    outgoing: str | None
    outs: int
    bases: str
    score: int
    balls: int
    strikes: int


def _actions(lines):
    """Group every runner line of the same play, including delayed scoring on type 24."""
    kind, events = None, []
    for i, r in enumerate(lines):
        start = None
        if r.tag == 1 and r.pitch is not None:
            start = "pitch"
        elif r.tag == 7 and "피치클락" in r.text:
            start = "pitch_clock"
        elif r.tag == 7 and "투수판 이탈" in r.text:
            # Some successful pickoffs are annotated with a step-off *after* the third out.
            if kind != "pickoff" or not events or events[-1].outs != 3:
                start = "disengagement"
        elif r.tag in (13, 23):
            if "자동 고의" in r.text:
                start = "auto_ibb"
            elif kind not in ("pitch", "pitch_clock"):
                start = "unlinked_pa"
        elif r.tag in (14, 24):
            # A pickoff error can first appear on the second or third runner's line.
            if not i or lines[i-1].tag not in (14, 24):
                j = i+1
                while j < len(lines) and lines[j].tag in (14, 24):
                    j += 1
                action = " ".join(z.text for z in lines[i:j])
                if "견제" in action:
                    start = "pickoff"
                elif "보크" in action:
                    start = "balk"
                elif not events:
                    start = "runner_only"
        elif r.tag == 2 and ": 대주자 " in r.text:
            start = "pinch_runner"
        elif r.tag in (8, 2, 0, 99):
            if events:
                yield kind, events
            kind, events = None, []
            continue
        else:
            continue  # announcements and video reviews are not new plays
        if start:
            if events:
                yield kind, events
            kind, events = start, []
        events.append(r)
    if events:
        yield kind, events


def _occupancy(bases):
    return "".join("0" if slot == "0" else "1" for slot in bases)


def _running(play, runners, names):
    counts = Counter()
    actors = {names.get(pid) for pid in [*runners, play[0].batter] if pid}
    for r in play:
        if r.tag not in (14, 24):
            continue
        runner, _, action = r.text.partition(" : ")
        origin = re.match(r"([123])루주자 (.+)", runner)
        # Exclude defensive indifference and other runners' advances during a failed double steal.
        sb = action.startswith(("도루로", "이중도루로"))
        cs = action.startswith("도루실패")
        counts["sb_success"] += int(sb)
        counts["caught_stealing"] += int(cs)
        if origin:
            idx = int(origin[1]) - 1
            if origin[2].strip() not in actors or ((sb or cs) and names.get(runners[idx]) != origin[2].strip()):
                counts["unresolved_name"] += 1
            if idx == 0:
                counts["sb1_attempt"] += int(sb or cs)
                counts["sb1_success"] += int(sb)
        counts["runner_out"] += int("아웃" in action.split("(")[0])
        counts["advance"] += int("진루실패" not in action and ("진루" in action or "홈인" in action))
    text = " | ".join(r.text for r in play)
    return dict(sb_attempt=counts["sb_success"] + counts["caught_stealing"],
                sb_success=counts["sb_success"], caught_stealing=counts["caught_stealing"],
                sb1_attempt=counts["sb1_attempt"], sb1_success=counts["sb1_success"],
                runner_out=counts["runner_out"], advance=counts["advance"],
                wild_pitch=int("폭투" in text), passed_ball=int("포일" in text),
                pickoff=int("견제" in text), pitcher_pickoff=int("투수 견제" in text),
                disengagement=text.count("투수판 이탈"), balk=int("보크" in text),
                unresolved_name=counts["unresolved_name"], text=text)


def _half(gid, lines, start_score, final_score, order, names):
    first = lines[0]
    active = {}
    outs, slots, score, count = first.outs, first.bases, start_score, "0-0"
    prev_pitch = None
    events = []
    invalid = set()
    pts_seen = set()
    for kind, play in _actions(lines):
        lead, end = play[0], play[-1]
        is_pitch = kind == "pitch"
        flags = []
        rid = f"{gid}:{lead.seq}:{lead.pts or 'NO_PTS'}" if is_pitch else None
        if is_pitch and lead.pts not in (None, "-1"):
            if lead.pts in pts_seen:
                invalid.add("duplicate_pts")
            pts_seen.add(lead.pts)
        pa_end = any(x.tag in (13, 23) for x in play)
        if kind == "unlinked_pa":
            invalid.add("unlinked_pa")
        # The previous completed play is the pre-event state. Score/base/out values on a
        # pitch or a substitution header can already contain the outcome of the current play.
        if is_pitch and (outs, slots, score) != (lead.outs, lead.bases, lead.score):
            flags.append("snapshot_disagrees")
        runners = [active.get(slot) for slot in slots]
        changed = any(x.tag in (13, 23, 14, 24) for x in play) or kind == "pitch_clock"
        no, ns, nr = (end.outs, end.bases, end.score) if changed else (outs, slots, score)
        nc = f"{lead.balls}-{lead.strikes}" if is_pitch or kind == "pitch_clock" else count
        if pa_end:
            nc = "0-0"
        if no < outs or no > 3 or outs >= 3 or nr < score or nr > final_score:
            invalid.add("state_reversal")
        if count not in COUNTS or nc not in COUNTS:
            invalid.add("count_out_of_range")
        if no < 3 and no - outs + nr - score + sum(x != "0" for x in ns) != int(pa_end) + sum(x != "0" for x in slots):
            flags.append("runner_balance")
            invalid.add("incomplete_play")
        movement = _running(play, runners, names)
        if movement["unresolved_name"]:
            flags.append("runner_name")
        event = dict(raw_record_id=rid, prev_pitch_id=prev_pitch, game_id=gid, inning=lead.inn,
                     top_bot="BOT" if lead.side else "TOP", seqno=lead.seq, seqno_end=end.seq,
                     event_kind=kind, pitcher_id=lead.pitcher, batter_id=lead.batter,
                     time=lead.pts if is_pitch and lead.pts != "-1" else None,
                     outs_before=outs, outs_after=no, base_before=_occupancy(slots), base_after=_occupancy(ns),
                     count_before=count, count_after=nc, runs=nr-score, runs_remaining=final_score-score,
                     inning_end=False, pa_end=pa_end, runner1_id=runners[0], runner2_id=runners[1],
                     runner3_id=runners[2], event_valid=True, flags=",".join(flags), **movement)
        events.append(event)
        if is_pitch:
            prev_pitch = rid
        if pa_end and lead.batter in order:
            active[order[lead.batter]] = lead.batter
        if kind == "pinch_runner":
            change = re.match(r"([123])루주자 (.+?) : 대주자 (\S+)", lead.text)
            if change:
                slot = slots[int(change[1]) - 1]
                new = lead.incoming
                if not new:
                    # Use only the announced name and known slot, never a subsequent runner outcome.
                    choices = [pid for pid in order if order[pid] == slot and names.get(pid) == change[3]]
                    new = choices[0] if len(choices) == 1 else None
                    event["flags"] = "lineup_match" if new else "unknown_substitute"
                active[slot] = new
        outs, slots, score, count = no, ns, nr, nc
    if events:
        events[-1]["inning_end"] = True
        if score != final_score:
            invalid.add("score_mismatch")
        if invalid:
            for ev in events:
                ev["event_valid"] = False
                ev["flags"] = ",".join(filter(None, [ev["flags"], *sorted(invalid)]))
    return events


COUNTS = {f"{b}-{s}" for b in range(4) for s in range(3)}


def _ledger(games):
    all_rows, duplicate = [], Counter()
    for gid, scores, order, names, dups, lines in games:
        duplicate.update({str(k):v for k,v in dups.items()})
        score = [0,0]
        for (inn, h), records in groupby(sorted(lines, key=lambda r: r[:3]), key=lambda r: tuple(r[:2])):
            records = [Line(*r) for r in records]
            end = score[h] + scores.get(f"{inn}_{h}", 0)
            all_rows.extend(_half(gid, records, score[h], end, order, names))
            score[h] = end
    frame = pd.DataFrame.from_records(all_rows)
    del all_rows
    pitch = frame.event_kind.eq("pitch")
    flags = frame["flags"].str.split(",").explode()
    audit = dict(games=frame.game_id.nunique(), pitches=int(pitch.sum()), nonpitch=int((~pitch).sum()),
                 event_counts=frame.event_kind.value_counts().to_dict(), flags=flags[flags.ne("")].value_counts().to_dict(),
                 duplicate_seqno_by_type=dict(duplicate), valid_pitches=int((pitch & frame.event_valid).sum()))
    valid = frame[frame.event_valid]
    halves = ["game_id", "inning", "top_bot"]
    g = valid.groupby(halves, sort=False)
    if not frame.loc[pitch, "raw_record_id"].is_unique or not g.inning_end.sum().eq(1).all():
        raise ValueError("Invalid pitch IDs or half-inning boundaries")
    if not g.runs.sum().equals(g.runs_remaining.first()) or not valid.runs.ge(0).all():
        raise ValueError("Half-inning run reconciliation failed")
    for field in ("base", "outs", "count"):
        jump = g[field + "_before"].shift(-1).ne(valid[field + "_after"])
        if (jump & ~valid.inning_end).any():
            raise ValueError(f"Discontinuous {field} in an eligible half-inning")
    audit["excluded_halves"] = (frame[~frame.event_valid].groupby(halves).size().rename("events")
                               .reset_index().to_dict("records"))
    for ds, mask in [("KS2026", frame.game_id.str.startswith("7777")),
                     ("REG2026", ~frame.game_id.str.startswith("7777"))]:
        ok = frame[mask & frame.event_valid]
        p = ok[ok.event_kind.eq("pitch")]
        runner_ids = {}
        for i in range(3):
            occupied = p.base_before.str[i].eq("1")
            runner_ids[str(i+1)] = dict(occupied=int(occupied.sum()),
                                       unlinked=int((occupied & p[f"runner{i+1}_id"].isna()).sum()))
        audit[ds] = dict(n=len(p), excluded=int((mask & pitch & ~frame.event_valid).sum()),
                         halves=int(ok.inning_end.sum()), runs=int(ok.runs.sum()), pitch_runs=int(p.runs.sum()),
                         runner_ids=runner_ids, sb1_attempt=int(p.sb1_attempt.sum()), sb1_success=int(p.sb1_success.sum()),
                         pickoff=int(ok.pickoff.sum()), pitcher_pickoff=int(ok.pitcher_pickoff.sum()),
                         disengagement=int(ok.disengagement.sum()), nonpitch=len(ok)-len(p))
    audit["notes"] = [
        "1루·2루·3루 순서로 100은 1루만 점유. raw base1~3은 타순 번호이며 출루 타자와 대주자 교체를 추적해 선수 ID를 연결했다. 확인 불가는 결측이다.",
        "마지막 유효 사건을 투구 전 상태로 사용한다. 타격 결과와 후속 주자 줄을 합산해 지연 표기된 홈인을 반영한다. 투구와 이어진 도루·폭투·포일은 해당 투구에 귀속한다.",
        "투구별 도루 시도는 도루 성공·도루실패 표기 합계다. 무관심 도루와 이중도루 실패 중 다른 주자의 진루는 제외한다. 명시적 견제·보크·자동 고의사구·피치클락은 분리한다.",
        "견제 명시 건수는 성공·실패와 송구 실책 등 기록된 사건만 포착한다. 무사 귀루한 모든 견제구의 횟수는 알 수 없다. 투수판 이탈은 별도 항목이다.",
        "타순 및 주자 이름 검증은 중계 기록 범위에 한정한다. 반이닝 재생 중 중복·점수 역행·주자 불일치 등으로 상태가 불명확한 경우 반이닝 전체를 제외한다.",
    ]
    return (frame[pitch].reset_index(drop=True), frame[~pitch].reset_index(drop=True), audit)


def build_events(root: Path):
    """Return pitch ledger, separate events and audit counts. Never write source data."""
    return _ledger(_games(root))
