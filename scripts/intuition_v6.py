"""Build v6 independently. Run with no arguments, or --report to re-export saved predictions."""
from pathlib import Path
import gc
import json
import sys
import time

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from v6_events import build_events
from v6_model import (RID, PT, G, P, C, HALF, Y, RISK, prepare, expectation, value, features,
                      fit_predict, rank)

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT/"data/processed"
OUT = PROC/"v6"
FOLDS = [f"2026-{i:02d}" for i in range(6,11)]+["KS"]
COLS = """raw_record_id dataset game_id game_date series_game inning top_bot fielding_team
    pitcher_id pitcher_throws pitcher_name batter_id batter_name batter_bats catcher_id catcher_name
    score_diff_pitching_team outs_before count_before seqno game_pitch_seq pa_id pa_pitch_seq
    times_through_order pitch_type_code pitch_type pitch_result_text pa_result_text
    is_swing is_whiff is_strike_gained pitch_result_raw is_ball pa_outcome_category model_c_rec_code
    flight_time_sec speed_kmh pfx_x_cm pfx_z_cm plate_x_ft plate_z_ft sz_bot_ft in_strike_zone""".split()
UI = """raw_record_id series_game game_pitch_seq inning top_bot pa_id pa_pitch_seq outs_before
    on_1b on_2b on_3b score_diff_pitching_team count_before pitcher_name catcher_name batter_name
    pitch_type_code pitch_type pitch_result_text pa_result_text pitch_rv rv6 valid re_before legacy""".split()
PUBLIC = """code actual use situ prob m1 m3 m4 m5 primary common top1 top2 top3 top4 top5 raw5 alt
    lo hi n cell_n limited score flight low zone ball success_cond m5_whiff m5_strike speed px pz
    spread today_n delta_speed delta_spread""".split()+RISK
KEEP = [RID]+PUBLIC+[f"m{i}_{k}" for i in (3,4,5) for k in Y[1:] if f"m{i}_{k}" not in PUBLIC]


def clean(x):
    if isinstance(x,dict):
        return {str(k):clean(v) for k,v in x.items()}
    if isinstance(x,(list,tuple,np.ndarray)):
        return [clean(v) for v in x]
    if isinstance(x,np.generic):
        x = x.item()
    if isinstance(x,float):
        return round(x,9) if np.isfinite(x) else None
    return x


def save(path,obj):
    path.write_text(json.dumps(clean(obj),ensure_ascii=False,allow_nan=False,separators=(",",":")),encoding="utf8")


def source(rebuild=False):
    OUT.mkdir(exist_ok=True)
    if rebuild or not (OUT/"audit.json").exists():
        a,b,audit = build_events(ROOT)
        a.to_parquet(OUT/"events.parquet",index=False)
        b.to_parquet(OUT/"nonpitch.parquet",index=False)
        save(OUT/"audit.json",audit)
    else:
        a,b = [pd.read_parquet(OUT/f"{name}.parquet") for name in ["events","nonpitch"]]
    src = pd.read_parquet(PROC/"enriched_pitches.parquet",columns=COLS)
    assert len(src)==223130 and src[RID].is_unique
    return prepare(src,a,b)


def archive(q,c,fold):
    directory = PROC/"wf"/fold
    old = pd.read_parquet(directory/"pitches.parquet",columns=[RID,"pitch_rv"])
    q["pitch_rv"] = q[RID].map(old.set_index(RID).pitch_rv)
    prev = pd.read_parquet(directory/"candidates.parquet",columns=[RID,PT,"n","use","rv"])
    strict = prev.loc[(prev.n>=5)|(prev.use>=.02)].rename(columns={PT:"code"})
    c["m1"] = strict.set_index([RID,"code"]).rv.reindex(pd.MultiIndex.from_frame(c[[RID,"code"]])).to_numpy()
    return int(len(strict)-c.m1.notna().sum())


def verify_ledger(q,other):
    keys = HALF+["seqno","remaining_runs","runs","rv6","re_before","re_after","valid"]
    df = pd.concat([q[keys],other[keys]],ignore_index=True).sort_values(HALF+["seqno"])
    g = df[df.valid].groupby(HALF)
    residual = (g.rv6.sum() - g.runs.sum() + g.re_before.first()).abs().max()
    assert residual<1e-7, residual
    assert (g.remaining_runs.first()==g.runs.sum()).all()
    return float(residual)


def walk(rebuild=False):
    d,extra = source(rebuild)
    print("Ledger",len(d),len(extra),flush=True)
    xs,ys,groups,log = [],[],[],[]
    for fold in ["2026-04","2026-05"]+FOLDS:
        started = time.perf_counter()
        train = d.loc[d.fold.lt(fold) & d.valid & d.dataset.eq("REG2026")].copy()
        non = extra.loc[extra.fold.lt(fold)&extra.valid]
        q = d.loc[d.fold.eq(fold)].reset_index(drop=True)
        other = extra.loc[extra.fold.eq(fold)].copy()
        assert train.game_date.max() < q.game_date.min() and not set(train[G]) & set(q[G])
        re24,re = tables = expectation(train)
        value(train,tables)
        value(q,tables)
        value(other,tables)
        check = verify_ledger(q,other)
        print(fold, "preparing",len(train),"->",len(q),flush=True)
        c,x,ends = features(train.loc[train.code.notna()],q,non)
        info = dict(fold=fold,train_end=train.game_date.max(),eval_start=q.game_date.min(),
                    train_games=train.game_id.nunique(),train_n=len(train),eval_n=len(q),dimensions=ends,
                    candidates=len(c),invalid=int((~q.valid).sum()),re_residual=check,eval_games=q.game_id.nunique())
        del train
        if fold in FOLDS:
            info["m1_unshared"] = archive(q,c,fold)
            info["stack_n"] = sum(map(len,xs))
            params = fit_predict(np.vstack(xs),np.vstack(ys),np.concatenate(groups),x,ends,c,q)
            np.savez_compressed(OUT/f"{fold}_fit.npz",re24=re24,re=re,coef=params[0],
                                covariance=params[1],center=params[2],scale=params[3])
            rank(c)
            q.to_parquet(OUT/f"{fold}_pitches.parquet",index=False)
            other.to_parquet(OUT/f"{fold}_nonpitch.parquet",index=False)
            export = c[KEEP].copy()
            if fold!="KS":
                cols = export.select_dtypes(include="float64").columns
                export[cols] = export[cols].astype("float32")
            export.to_parquet(OUT/f"{fold}_candidates.parquet",index=False,compression="zstd")
            del export
        if fold!="KS":
            ix = c.actual.to_numpy() & q.valid.to_numpy()[c.parent]
            observed = q.iloc[c.parent.to_numpy()[ix]]
            xs.append(x[ix])
            ys.append(observed[Y].to_numpy(float))
            groups.append(observed[G].to_numpy())
        info["seconds"] = round(time.perf_counter()-started,2)
        print(info,flush=True)
        log.append(info)
        save(OUT/"folds.json",log)
        del c,x,q,other
        gc.collect()


def report():
    from v6_compare import compare
    def combine(suffix):
        return pd.concat([pd.read_parquet(OUT/f"{f}_{suffix}.parquet") for f in FOLDS],ignore_index=True)
    d,c = combine("pitches"),combine("candidates")
    print("Comparisons",len(d),len(c),flush=True)
    assert len(d)==141327 and d[RID].is_unique
    comparison = compare(d,c,ROOT/"docs")
    folds = json.loads((OUT/"folds.json").read_text(encoding="utf8"))
    audit = json.loads((OUT/"audit.json").read_text(encoding="utf8"))
    notes = [
        "정규시즌 3월부터 이력을 쌓아 4·5월 순차 예측을 학습에 쓰고 6~10월을 검증했다. KS는 학습에 포함하지 않은 연구 평가셋이다.",
        "투구별 RV는 공격팀 득점과 잔여 기대득점 변화의 합이다. 비투구 사건은 별도로 계산한다. 상태 복원이 불가능한 반이닝은 가치 평가에서 제외했다.",
        "비행시간은 공의 이동 시간이다. 투구 동작·포수 송구 시간, 목표 코스, 사인 노출, 노림수, 실제 선택 의도는 관측되지 않았다. 위치 분산은 제구의 대리 지표다.",
        "근거가 적은 후보의 위험은 리그와 유사 상황 쪽으로 축소했다. 득점권 주자의 진루 성향은 해당 주자가 있을 때 어느 주자든 진루한 빈도다. 견제 지표는 중계에 명시된 견제와 투수판 이탈만 포함한다.",
        "스트라이크는 루킹·헛스윙·번트 헛스윙 및 번트 파울, 2스트라이크 전 파울이다. 기존 분석에서 포함하던 인플레이 아웃은 별도 추적한다.",
        "경기 중요도는 후반 접전으로 근사했다. 독립적인 승리 확률 검증은 수행하지 않았다. 미선택 구종의 성과는 알 수 없으며 관측 차이는 전략의 인과 효과가 아니다."
    ]
    events = dict(pitch_n=audit["pitches"],nonpitch_n=audit["nonpitch"],
                  invalid_n=audit["pitches"]-audit["valid_pitches"],event_counts=audit["event_counts"])
    save(OUT/"v6_summary.json",dict(version="6.0",comparison=comparison,events=events,notes=notes,folds=folds))
    by_pitch = {rid:grp[PUBLIC].to_dict("records") for rid,grp in c.loc[c[RID].isin(d.loc[d.fold.eq("KS"),RID])].groupby(RID)}
    for game,part in d.loc[d.fold.eq("KS")].groupby("series_game"):
        pitches = part.sort_values("game_pitch_seq")[UI].to_dict("records")
        for row in pitches:
            row["candidates"] = by_pitch.get(row[RID],[])
        save(OUT/f"v6_game_{int(game)}.json",dict(game=int(game),pitches=pitches))
    print("v6 output",list(comparison),flush=True)


if __name__=="__main__":
    with threadpool_limits(2):
        if "--report" not in sys.argv:
            walk("--rebuild-events" in sys.argv)
        report()
