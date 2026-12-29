"""Publish aggregates of rolling predictions and replayable KS decisions only."""
import gc
import json
import numpy as np
from intuition_v7 import (OUT, DOCS, load, MONTHS, EVAL, KS, UI, EXTRA, PUBLIC, MORE, RID, save)
from v7_validation import validation, pitcher_checks
from v7_policy import evaluate_policy
from v7_tables import tables


def report(folder):
    read = lambda name: json.loads((folder/name).read_text(encoding="utf-8"))
    pre = read("regular_validated.json")
    folds = [read(f"{f}_info.json") for f in MONTHS+KS]
    d,c = load(folder,EVAL+KS)
    dk = d[d.fold.eq("KS")]
    assert len(dk)==1592 and dk.pitcher_id.nunique()==25
    by_pitch = {key: part[PUBLIC+MORE].to_dict("records")
                for key,part in c[c[RID].isin(dk[RID])].groupby(RID)}
    assert len(by_pitch)==len(dk)
    for game,part in dk.groupby("series_game"):
        rows = part.sort_values("game_pitch_seq")[UI+EXTRA].to_dict("records")
        for row in rows:
            row["candidates"] = by_pitch[row[RID]]
        save(OUT/f"v7_game_{int(game)}.json",dict(game=int(game),pitches=rows))
    del by_pitch
    print("Scoring regular and KS separately", flush=True)
    scores = validation(d,c,DOCS)
    scores["players"] = pitcher_checks(d,c,DOCS)
    policy = evaluate_policy(d,c,DOCS)
    for section,metric in [("rv","rmse"),("selection","logloss"),("events","brier")]:
        ref=[r[metric] for r in pre["validation"][section]]
        final=[r[metric] for r in scores[section] if r["group"]=="league"]
        np.testing.assert_allclose(ref,final,atol=1e-8)
    np.testing.assert_allclose([r["dr"] for r in pre["policies"]],
                               [r["dr"] for r in policy["overall"]],atol=1e-8)
    gc.collect()
    print("Regular scores reproduced. Building interactions and cases",flush=True)
    study = tables(d,c,DOCS)
    save(OUT/"v7_summary.json",dict(version="7.0",tables=study,validation=scores,
        policy=policy,folds=folds,notes=[
            "정규시즌 6~10월을 순차 평가한 연구 모형이다. 한국시리즈는 학습에 포함하지 않았으며, 기존 연구에서 결과를 반복 검토했다.",
            "M6·M7·M8은 실험 단계다. 기존 운영 추천과 DATA·INTUITION 정의를 유지했다.",
            "실제 사인, 목표 코스, 투구 동작 시간, 포수 송구 시간, 타자의 예상은 관측할 수 없다. 승리 확률은 추정하지 않았다."]))
    print("Publication bytes",[(p.name,p.stat().st_size) for p in OUT.glob("v7*.json")])
