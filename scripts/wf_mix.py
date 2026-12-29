"""관측 볼배합과 투구 전 확률 혼합 실험. 결과물은 집계만 공개한다."""

from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import t


VERSION = "WF1 · MIX1"
PRIOR = 12.0  # WF1의 카운트·좌우 사용 확률과 같은 의사표본 수
POLICIES = ("single", "usage", "transition")
RID = "raw_record_id"
PT = "pitch_type_code"
KEYS = ["game_id", "pa_id", "pitcher_id", "batter_id"]


def _number(x):
    return round(float(x), 7) if np.isfinite(x) else None


def _history(df):
    # 제외된 투구도 관측한 과거에 속한다. 같은 타석 내 투수 교체도 경계로 둔다.
    d = df.sort_values(["game_id", "game_pitch_seq"]).reset_index(drop=True)
    if d.duplicated(["game_id", "game_pitch_seq"]).any():
        raise ValueError("경기 내 투구 순번 중복")
    boundary = d[KEYS].ne(d[KEYS].shift()).any(axis=1) | d.pa_pitch_seq.diff().ne(1)
    block = boundary.cumsum()
    p = d.groupby(block, sort=False)[PT]
    d["start"] = boundary
    d["prev"] = p.shift()
    d["prev2"] = p.shift(2)
    d["prev3"] = p.shift(3)
    d["seen"] = d.groupby([block, PT], sort=False, dropna=False).cumcount()
    if d.loc[d.pa_pitch_seq.eq(1), "prev"].notna().any():
        raise ValueError("타석 경계를 넘은 직전 구종")
    return d


def _policy_values(d, cand, docs):
    """전환 빈도는 월초에 동결한다. KS는 정규시즌만 사용한다."""
    cols = [*KEYS, "game_pitch_seq", "pa_pitch_seq", PT, "game_date"]
    reg = _history(pd.read_parquet(
        docs.parent / "data/processed/enriched_pitches.parquet",
        columns=cols, filters=[("dataset", "==", "REG2026")]))
    if len(reg) != 221538:
        raise ValueError("전환모형 학습 원본에 정규시즌 전체가 필요합니다.")
    # 전환표는 평가 월 이전 원본으로 계산한다. 실험에는 사전 후보만 남긴다.
    keys = ["pitcher_id", "prev", PT]
    c = cand[[RID, PT, "use", "prob", "rv", "rank", "actual"]].merge(
        d[[RID, "pitcher_id", "prev", "fold"]], on=RID, how="inner", validate="many_to_one")
    if c.duplicated([RID, PT]).any() or not c.prob.gt(0).all():
        raise ValueError("평가 후보 집합 또는 확률 오류")
    c["prior_n"] = 0
    for fold, f in c.groupby("fold", sort=False):
        prior = reg if fold == "KS" else reg.loc[reg.game_date.lt(fold + "-01")]
        hist = prior.groupby(keys, sort=False).size()
        idx = pd.MultiIndex.from_frame(f[keys])
        c.loc[f.index, "prior_n"] = hist.reindex(idx, fill_value=0).to_numpy()
    del reg
    g = c.groupby(RID, sort=False)
    c["single"] = c["rank"].eq(1).astype(float)
    c["usage"] = c.prob
    c["transition"] = (c.prior_n + PRIOR * c.prob) / (g.prior_n.transform("sum") + PRIOR)
    if len(g) != len(d) or not g.actual.sum().eq(1).all():
        raise ValueError("관측구가 사전 후보에 정확히 한 번 포함되어야 합니다.")
    if not np.allclose(g[list(POLICIES)].sum(), 1.0):
        raise ValueError("혼합 정책 확률 합 오류")
    # 사용률 공동 1위는 모두 주력으로 간주한다.
    c["primary"] = c.use.eq(g.use.transform("max"))
    c["same"] = c[PT].eq(c.prev)
    c["prev_primary"] = c.primary & c.same
    per_pitch = pd.DataFrame({
        "primary": c.loc[c.actual].set_index(RID).primary,
        "prev_primary": g.prev_primary.max(),
        "prev_supported": g.same.max(),
        "max_prob": g.usage.max(),
        "chosen_prob": c.loc[c.actual].set_index(RID).usage,
        "transition_history": g.prior_n.sum(),
    })
    # 전부 고정된 관측 이력에서 한 번의 선택만 바꿔 가중한 모형값이다.
    for key in POLICIES:
        prob = c[key]
        actual = c.actual.astype(float)
        stats = pd.DataFrame({
            "expected_rv": prob * c.rv,
            "brier": (prob - actual) ** 2,
            "entropy": -prob * np.log(prob.where(prob > 0, 1.0)),
            "repeat": prob * c.same,
            "observed_prob": prob * actual,
        }).groupby(c[RID], sort=False).sum()
        # 공동 최대는 한 후보를 임의 지정하지 않고 1/k로 배분한다.
        top = prob.eq(g[key].transform("max"))
        ties = top.groupby(c[RID], sort=False).transform("sum")
        stats["hit"] = ((top & c.actual) / ties).groupby(c[RID], sort=False).sum()
        per_pitch = per_pitch.join(stats.add_prefix(key + "_"))
    return d.join(per_pitch, on=RID, validate="one_to_one")


def _measures(s):
    out = []
    for key in POLICIES:
        sub = s.filter(regex="^" + key + "_").rename(columns=lambda x: x[len(key)+1:])
        zero = int(sub.observed_prob.eq(0).sum())
        repeat = sub.loc[s.prev.notna(), "repeat"]
        out.append(dict(key=key, n=len(s), zero_support_n=zero,
                        logloss=None if zero else _number(-np.log(sub.observed_prob).mean()),
                        top1_pct=_number(100 * sub.hit.mean()), brier=_number(sub.brier.mean()),
                        entropy=_number(sub.entropy.mean()), expected_rv=_number(sub.expected_rv.mean()),
                        repeat_n=len(repeat), repeat_pct=_number(100 * repeat.mean())))
    return out


def _groups(s, key):
    # 전환 조합의 성과는 마지막 한 구의 관측값이다. 구간 누적 RV가 아니다.
    g = s.groupby(key, sort=False, observed=True)
    tab = g.agg(n=(RID, "size"), pa=("pa_id", "nunique"), games=("game_id", "nunique"),
                rv=("pitch_rv", "mean"), expected_rv=("model_c_actual_exp_rv", "mean"),
                swings=("is_swing", "sum"), whiffs=("is_whiff", "sum"),
                strikes=("is_strike_gained", "sum"), max_prob=("max_prob", "mean"),
                actual_prob=("chosen_prob", "mean"))
    tab["whiff_pct"] = 100 * tab.whiffs / tab.swings.replace(0, np.nan)
    tab["strike_pct"] = 100 * tab.strikes / tab.n
    tab["residual"] = tab.rv - tab.expected_rv
    vals = tab.rename_axis("key").reset_index().sort_values(["n", "key"], ascending=[False, True])
    vals = vals.round(7)
    return vals.astype(object).where(vals.notna(), None).to_dict("records")


def _contrast(s, key, exposure):
    # 각 투수×구종×카운트 안의 비교로 제한한다. 겹치는 조건이 없는 투구는 뺀다.
    x = exposure.astype(float)
    cells = [s.pitcher_id, s[PT], s.count_before]
    xbar = x.groupby(cells, sort=False).transform("mean")
    mask = xbar.gt(0) & xbar.lt(1)
    within = (x - xbar)[mask]
    y = s.pitch_rv - s.pitch_rv.groupby(cells, sort=False).transform("mean")
    groups = s.loc[mask, "game_id"]
    g = groups.nunique()
    result = dict(key=key, n=len(within), exposed=int(x[mask].sum()), games=int(g),
                  diff_rv=None, game_lo=None, game_hi=None)
    if not len(within):
        return result
    ss = (within ** 2).sum()
    diff = (within * y[mask]).sum() / ss
    result.update(diff_rv=_number(diff))
    if g > 1:
        score = within * (y[mask] - diff * within) / ss
        se = np.sqrt((score.groupby(groups).sum() ** 2).sum() * g / (g-1))
        margin = t.ppf(.975, g-1) * se
        result.update(game_lo=_number(diff-margin), game_hi=_number(diff+margin))
    return result


def _labels(s):
    def bins(x):
        return pd.cut(x, [0, .1, .25, .5, np.inf], right=False,
                      labels=["<10%", "10~<25%", "25~<50%", "≥50%"])

    def join(*args):
        key = args[0]
        for value in args[1:]:
            key = key + "→" + value
        return key

    role = pd.Series(np.where(s.primary, "주력", "보조"), index=s.index)
    prev_role = pd.Series(np.select([s.start, s.prev.isna(), ~s.prev_supported, s.prev_primary],
                                    ["시작", "미상", "후보 밖", "주력"], default="보조"), index=s.index)
    repeat = np.select([s.start, s.prev.isna(), s.prev.eq(s[PT])], ["시작", "미상", "반복"], default="전환")
    seen = np.select([s.seen.eq(0), s.seen.eq(1)], ["첫 노출", "두 번째"], default="세 번째 이상")
    return dict(by_repeat=pd.Series(repeat, index=s.index), by_exposure=pd.Series(seen, index=s.index),
                by_usage=role, by_switch=join(prev_role, role), by_predictability=bins(s.max_prob),
                by_actual_prob=bins(s.chosen_prob), pairs=join(s.prev, s[PT]),
                triples=join(s.prev2, s.prev, s[PT]), prior_pairs=join(s.prev2, s.prev),
                prior_triples=join(s.prev3, s.prev2, s.prev))


def build_mix(df, cand, docs):
    """관측 이력을 전수로 재구성한 뒤 사전 후보 안에서만 비교한다."""
    docs = Path(docs)
    fields = [RID, "dataset", "fold", "eligible", "in_support", *KEYS, "game_pitch_seq",
              "pa_pitch_seq", PT, "count_before", "pitch_rv", "model_c_actual_exp_rv",
              "is_whiff", "is_swing", "is_strike_gained"]
    all_pitches = _history(df[fields])
    if not all_pitches[RID].is_unique:
        raise ValueError("투구 식별자 중복")
    ids = all_pitches.loc[all_pitches.dataset.eq("KS2026"), "pitcher_id"].unique()
    valid = all_pitches.eligible.fillna(False).astype(bool) & all_pitches.in_support.fillna(False).astype(bool)
    scored = _policy_values(all_pitches[valid], cand, docs)
    groups, rows, sequences, measures, contrasts = [], [], [], [], []
    reg = all_pitches.dataset.eq("REG2026")
    for tag, mask in (("league", reg), ("ks_pitchers", reg & all_pitches.pitcher_id.isin(ids)), ("ks", ~reg)):
        s = scored[mask.loc[scored.index]]
        previous = s[s.prev.notna()]
        checks = [
            _contrast(previous, "repeat", previous.prev.eq(previous[PT])),
            _contrast(previous, "seen", previous.seen.gt(0)),
            _contrast(s, "predictable", s.max_prob.ge(.5)),
        ]
        result = dict(group=tag, n=len(s), excluded=int(mask.sum()-len(s)),
                      observed_rv=_number(s.pitch_rv.mean()), policies=_measures(s),
                      transition_history_n=int(s.transition_history.gt(0).sum()), contrasts=checks)
        for name, keys in _labels(s).items():
            table = _groups(s, keys)
            seq = not name.startswith("by_")
            dest = sequences if seq else rows
            dest.extend(dict(group=tag, dimension=name, **r) for r in table)
            result[name] = table[:10] if seq else table
        measures.extend(dict(group=tag, **p) for p in result["policies"])
        contrasts.extend(dict(group=tag, **p) for p in checks)
        groups.append(result)
    for name, values in [("MIX", rows), ("SEQUENCES", sequences),
                         ("POLICIES", measures), ("MIX_CONTRASTS", contrasts)]:
        pd.DataFrame(values).to_csv(docs / f"WALK_FORWARD_{name}.csv", index=False, encoding="utf-8-sig")
    return dict(version=VERSION, groups=groups, notes=[
        "정규와 KS 모두 투구 전 후보에 실제 구종이 있는 경우만 비교한다. 후보 밖 투구도 이후 투구 이력에 포함한다.",
        "같은 타석·투수·타자 안에서 주력은 과거 사용률 공동 1위까지, 보조는 그 외다. 노출은 해당 구종의 타석 내 누적 순번이다.",
        "pairs·triples는 현재 구종을 포함한다. prior_pairs·prior_triples는 직전 2·3구 조합별 다음 공의 성과다. 화면은 빈도 상위 10개, CSV는 전체다.",
        "사전 예측가능성은 사용확률 최댓값이다. 실제 선택 확률은 관측 구종을 확인한 뒤 그 구종의 사전 확률로 구간을 나눴다.",
        "repeat는 반복−전환, seen은 재노출−첫 노출로 모두 직전 구종이 확인된 투구를 썼다. predictable은 사전 예측가능성 50% 이상−미만이다.",
        "대비값은 투수×구종×카운트 고정효과와 경기 군집 t 근사 95% 구간이다. 타석 진행에 따른 생존 편향과 KS 5경기의 불확실성이 있어 적응의 증거로 단정할 수 없다.",
        "single은 최저 RV만 사용하고 usage는 WF1의 타자 좌우·카운트별 구사 확률이다. transition은 과거 정규시즌 투수·직전 구종별 전환 횟수에 usage를 12구만큼 더해 정규화한 실험이다.",
        "전환표는 매월 직전까지 동결하며 KS에는 정규시즌만 쓴다. 과거 전환 이력이 없거나 첫 공이면 usage와 같다.",
        "로그손실은 실제 구종에 확률 0을 준 경우 무한대로 JSON에서는 비운다. 반복률은 직전 구종이 확인된 투구의 반복 확률 평균이다. 엔트로피는 자연로그 단위다.",
        "예측 지표는 관측 선택과의 유사성이다. 정책 기대 RV는 관측 이력을 고정한 한 구의 후보별 모형값 가중평균이다. 후속 카운트·타자 반응·최종 득점은 검증하지 않았다.",
    ])
