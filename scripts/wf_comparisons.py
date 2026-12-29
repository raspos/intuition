"""시간순 검증 투구와 기존 KS Model C의 선택 분류·관측 성과 비교.

이 모듈은 모델을 학습하지 않는다. 호출자가 투구 직전 정보로 산출한 예측과
평가 가능 여부를 이용한다. 공개 CSV에는 집계만 기록한다.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from scipy import linalg, sparse, stats
from threadpoolctl import threadpool_limits


CLASSES = ("aligned", "uncertain", "divergent")
CONTROLS = ("pitcher_id", "batter_id", "pitch_type_code", "count_before",
            "base_state", "outs_before", "inning")
HITS = ("1B", "2B", "3B", "HR")
REACH = (*HITS, "BB", "IBB", "HBP")
NON_AB = ("BB", "IBB", "HBP", "SH", "SF", "OTHER")
FOCUS = ("페덱", "우규민", "양창섭")
RARE = 0.05


def _round(x, digits=6):
    return round(float(x), digits) if pd.notna(x) and np.isfinite(x) else None


def _pct(num, den):
    return _round(100 * num / den, 4) if den else None


def _terminal(d):
    """실제 투구가 있는 타석의 마지막 공에만 타석 결과를 귀속한다."""
    vc = d.loc[d.is_pa_last_pitch, "pa_outcome_category"].value_counts()
    n = int(vc.sum())
    hits = int(sum(vc.get(k, 0) for k in HITS))
    bases = int(sum(i * vc.get(k, 0) for i, k in enumerate(HITS, 1)))
    bb, hbp = int(vc.get("BB", 0) + vc.get("IBB", 0)), int(vc.get("HBP", 0))
    so, other = int(vc.get("SO", 0)), int(vc.get("OTHER", 0))
    known = n - other
    ab = int(n - sum(vc.get(k, 0) for k in NON_AB))
    obp_den = int(ab + bb + hbp + vc.get("SF", 0))
    obp = (hits + bb + hbp) / obp_den if obp_den else None
    slg = bases / ab if ab else None
    return dict(n=n, ab=ab, hits=hits, hr=int(vc.get("HR", 0)), bb=bb, so=so,
                ba=_round(hits / ab) if ab else None, obp=_round(obp), slg=_round(slg),
                ops=_round(obp + slg) if ab else None, bb_pct=_pct(bb, known), so_pct=_pct(so, known),
                other=other, bb_so_den=known, hbp=hbp, obp_den=obp_den)


def _results(d):
    n = len(d)
    swings, whiffs = int(d.is_swing.sum()), int(d.is_whiff.sum())
    strikes, balls = int(d.is_strike_gained.sum()), int(d.is_ball.sum())
    return dict(n=n, delta_rv=_round(d.model_c_rv_diff.mean()), rv=_round(d.pitch_rv.mean()),
                expected_rv=_round(d.model_c_actual_exp_rv.mean()),
                residual=_round((d.pitch_rv - d.model_c_actual_exp_rv).mean()),
                swings=swings, whiffs=whiffs, strikes=strikes, balls=balls,
                whiff_pct=_pct(whiffs, swings), strike_pct=_pct(strikes, n),
                ball_pct=_pct(balls, n), terminal_pa=_terminal(d))


def _cluster(influence, keys, estimate, params):
    """One-way CR1 with rank correction and a G−1 t reference."""
    codes, unique = pd.factorize(keys, sort=False)
    n, g = len(codes), len(unique)
    if g < 2 or n <= params:
        return dict(n=g, se=None, lo=None, hi=None, p=None)
    u = np.bincount(codes, weights=influence)
    se = np.sqrt((u @ u) * g / (g - 1) * (n - 1) / (n - params))
    if se <= 1e-14:
        return dict(n=g, se=None, lo=None, hi=None, p=None)
    margin = stats.t.ppf(0.975, g - 1) * se
    return dict(n=g, se=_round(se), lo=_round(estimate - margin),
                hi=_round(estimate + margin), p=float(2 * stats.t.sf(abs(estimate / se), g - 1)))


def _adjust_block(d, outcomes):
    """FWL via sparse indicators. Solve the small cross-product for all outcomes at once."""
    n = len(d)
    names = list(outcomes)
    x = (d.model_c_category == "divergent").to_numpy(dtype=float)
    data = np.column_stack([x, *outcomes.values()]).astype(float)
    counts = dict(n=n, n_divergent=int(x.sum()), n_aligned=n - int(x.sum()))
    blocks = []
    for col in CONTROLS:
        codes, labels = pd.factorize(d[col], use_na_sentinel=False)
        blocks.append(sparse.csr_matrix((np.ones(n), (np.arange(n), codes)),
                                         shape=(n, len(labels))))
    design = sparse.hstack(blocks, format="csr")
    gram = (design.T @ design).toarray()
    # Full indicators include an intercept. Account for rank loss in disconnected subgroups.
    with threadpool_limits(limits=1, user_api="blas"):
        coef, _, rank, _ = linalg.lstsq(gram, design.T @ data, cond=1e-11,
                                         lapack_driver="gelsy", overwrite_a=True)
        resid = data - design @ coef
        xx = float(resid[:, 0] @ resid[:, 0])
        if xx < 1e-10 or rank + 1 >= n:
            return [dict(outcome=key, **counts, coef=None, pa=None, game=None) for key in names]
        beta = (resid[:, 0] @ resid[:, 1:]) / xx
    scores = resid[:, :1] * (resid[:, 1:] - resid[:, :1] * beta) / xx
    return [dict(outcome=key, **counts, coef=_round(beta[j]), rank=int(rank + 1),
                 pa=_cluster(scores[:, j], d.pa_id, beta[j], rank + 1),
                 game=_cluster(scores[:, j], d.game_id, beta[j], rank + 1))
            for j, key in enumerate(names)]


def _adjusted(d):
    # 불확실은 별도 집계한다. 보정 대비는 불일치에서 일치를 뺀 차이로 한정한다.
    valid = d.loc[d.model_c_category.ne("uncertain")]
    swings = valid.loc[valid.is_swing]
    pa = valid.loc[valid.is_pa_last_pitch & ~valid.pa_outcome_category.isin(("SH", "OTHER"))]
    return (_adjust_block(valid, dict(rv=valid.pitch_rv, expected_rv=valid.model_c_actual_exp_rv,
                                      residual=valid.pitch_rv - valid.model_c_actual_exp_rv,
                                      strike=valid.is_strike_gained, ball=valid.is_ball))
            + _adjust_block(swings, dict(whiff=swings.is_whiff))
            + _adjust_block(pa, dict(on_base=pa.pa_outcome_category.isin(REACH))))


def _summary(d):
    n = len(d)
    y = d.model_c_category.eq("divergent").to_numpy(dtype=float) * 100
    rows = dict(games=int(d.game_id.nunique()), pitchers=int(d.pitcher_id.nunique()),
                **_results(d))
    rows["divergent_game"] = _cluster((y - y.mean()) / n, d.game_id, y.mean(), 1) if n else None
    if n:
        rows["divergent_game"].pop("p")  # 구간만 제시한다. 0% 가설을 검정하지 않는다.
    for key in CLASSES:
        rows[key] = int(d.model_c_category.eq(key).sum())
        rows[key + "_pct"] = _pct(rows[key], n)
    rank = d.v3_actual_rank.clip(upper=4)
    for i, key in enumerate(("rank1", "rank2", "rank3", "rank4plus"), 1):
        rows[key] = int(rank.eq(i).sum())
        rows[key + "_pct"] = _pct(rows[key], n)
    return rows


def _pitcher_table(reg, ks):
    rows = []
    for pid, k in ks.groupby("pitcher_id"):
        row = dict(pitcher_id=str(pid), pitcher_name=str(k.pitcher_name.iloc[0]))
        for period, frame in (("reg", reg.loc[reg.pitcher_id.eq(pid)]), ("ks", k)):
            divergent = frame.model_c_category.eq("divergent")
            aligned = frame.model_c_category.eq("aligned")
            row.update({f"{period}_{key}": value for key, value in
                        dict(n=len(frame), games=int(frame.game_id.nunique()),
                             pct=_pct(divergent.sum(), len(frame)), delta_rv=_round(frame.model_c_rv_diff.mean()),
                             aligned=int(aligned.sum()), divergent=int(divergent.sum()),
                             aligned_rv=_round(frame.loc[aligned, "pitch_rv"].mean()),
                             divergent_rv=_round(frame.loc[divergent, "pitch_rv"].mean())).items()})
        row["change_pp"] = (_round(100 * (row["ks_divergent"] / row["ks_n"]
                                        - row["reg_divergent"] / row["reg_n"]), 4)
                            if row["reg_n"] else None)
        row["change_delta_rv"] = (_round(row["ks_delta_rv"] - row["reg_delta_rv"])
                                  if row["reg_n"] else None)
        rows.append(row)
    return sorted(rows, key=lambda row: -row["ks_n"])


def _focus(reg, ks):
    """세 투수의 입체적 분해. 각 차원 안에서만 분모를 합산한다."""
    rows = []
    for name in FOCUS:
        pid, = ks.loc[ks.pitcher_name.eq(name), "pitcher_id"].unique()
        for period, data in (("reg", reg), ("ks", ks)):
            p = data.loc[data.pitcher_id.eq(pid)]
            dimensions = dict(
                pitch=p.pitch_type_code, recommendation=p.model_c_rec_code, count=p.count_before,
                batter=p.batter_name.fillna("미상") + " (" + p.batter_id.astype(str) + ")",
                catcher=p.catcher_name.fillna("미상"),
                inning=pd.cut(p.inning, [0, 3, 6, np.inf], labels=["1~3회", "4~6회", "7회 이상"]),
                workload=pd.cut(p.pitcher_game_pitch_count_before, [-1, 29, 59, 89, np.inf],
                                labels=["0~29구", "30~59구", "60~89구", "90구 이상"]),
                rarity=np.select([p.rec_use.isna(), p.rec_use.lt(RARE)],
                                 ["표본 없음", "사용률 5% 미만"], default="사용률 5% 이상"),
            )
            for dimension, values in dimensions.items():
                for value, sub in p.groupby(values, observed=True, dropna=False):
                    n = len(sub)
                    dv = int(sub.model_c_category.eq("divergent").sum())
                    rows.append(dict(pitcher_id=str(pid), pitcher_name=name, period=period,
                                     dimension=dimension, value=str(value), n=n,
                                     games=int(sub.game_id.nunique()), divergent=dv,
                                     divergent_pct=_pct(dv, n), delta_rv=_round(sub.model_c_rv_diff.mean()),
                                     rv=_round(sub.pitch_rv.mean()), rec_use_pct=_round(100 * sub.rec_use.mean(), 4),
                                     rec_prob_pct=_round(100 * sub.rec_prob.mean(), 4),
                                     rare_rec_n=int(sub.rec_use.lt(RARE).sum()),
                                     rare_rec_pct=_pct(sub.rec_use.lt(RARE).sum(), sub.rec_use.count()),
                                     low_prob_pct=_pct(sub.rec_prob.lt(RARE).sum(), sub.rec_prob.count())))
    return rows


def _context(reg25, ks):
    """Evaluate composition and single-game leverage without refitting or tuning."""
    reg_y = reg25.model_c_category.eq("divergent").astype(float)
    ks_y = ks.model_c_category.eq("divergent").astype(float)
    reg_r = reg_y.groupby(reg25.pitcher_id).mean()
    weights = ks.pitcher_id.value_counts(normalize=True)
    matched = weights.index.intersection(reg_r.index)
    coverage = weights.loc[matched].sum()
    standard = float((weights.loc[matched] * reg_r.loc[matched]).sum() / coverage) if coverage else np.nan
    leave_one = []
    for gid, frame in ks.groupby("game_id", sort=True):
        included = ks_y.loc[ks.game_id.ne(gid)]
        leave_one.append(dict(game_id=str(gid), n=len(included), divergent_pct=_pct(included.sum(), len(included))))
    # G=5 in KS. Welch reference combines independent season-specific game scores.
    def game_variance(frame, y):
        per_game = ((y - y.mean()) / len(y)).groupby(frame.game_id).sum()
        g = len(per_game)
        return float((per_game ** 2).sum() * g / (g - 1)), g - 1

    vr, dr = game_variance(reg25, reg_y)
    vk, dk = game_variance(ks, ks_y)
    diff = 100 * (ks_y.mean() - reg_y.mean())
    df = (vr + vk) ** 2 / (vr ** 2 / dr + vk ** 2 / dk)
    margin = stats.t.ppf(0.975, df) * 100 * np.sqrt(vr + vk)
    return dict(reg_ks_weighted_pct=_round(100 * standard, 4), ks_weight_coverage_pct=_round(coverage * 100, 4),
                ks_minus_reg25_pp=_round(diff, 4), approx_game_ci_pp=[_round(diff - margin, 4),
                                                                      _round(diff + margin, 4)],
                ks_leave_one_game_out=leave_one,
                notes=[
                    "Model C는 1순위 일치, 나머지 중 ΔRV가 SE_diff 이상이면 불일치, 미만이면 불확실로 구분한다.",
                    "정규시즌 두 집단은 겹친다. KS 투수별 투구 비중으로 정규시즌을 재가중해 구성 효과를 점검한다.",
                    "KS와 같은 투수의 정규시즌 간 비보정 불일치율 차이 구간은 기간별 경기 군집 분산과 Welch 근사다. 동일 선수의 시즌 간 상관은 반영하지 않는다.",
                    "월별 학습량과 시즌 시점이 함께 변하므로 월별 차이를 학습량 효과로 단정할 수 없다.",
                    "보정치는 불확실을 뺀 불일치 − 일치다. 투수·타자·구종·볼카운트·주자 배치·아웃·이닝 고정효과를 사용한다.",
                    "계수 단위는 RV 또는 확률이다. 95% 구간은 타석과 경기별로 따로 군집화한 t 근사다. KS는 5경기라 추론이 불안정하다.",
                    "헛스윙은 스윙당, 스트라이크 획득·볼은 투구당 비율이다. 스트라이크 획득은 인플레이 아웃(OUT·GDP·SH)과 번트 파울을 포함하고 2스트라이크 이후 일반 파울은 제외한다.",
                    "타석 성과는 종료구로 한 번만 집계한다. 볼넷률·삼진율의 분모는 기타(OTHER)를 뺀 종료구 수다. 출루 보정은 희생번트와 기타를 제외한다.",
                    "음의 RV는 투수에게 유리하다. 실제 던지지 않은 대안의 성과는 관측할 수 없어 보정치도 인과효과로 해석할 수 없다.",
                ])


def _write_tables(docs, out):
    def save(key, rows):
        pd.json_normalize(rows, sep="_").to_csv(docs / f"WALK_FORWARD_{key}.csv", index=False, encoding="utf-8-sig")

    save("PITCHERS", out["pitchers"])
    save("FOCUS", out["focus"])
    group_rows, adj_rows = [], []
    for g in out["groups"]:
        tag = dict(group=g["group"], label=g["label"])
        group_rows.append({k: v for k, v in g.items() if not isinstance(v, list)})
        group_rows.extend({**tag, **item} for item in g["by_category"] + g["by_rank"])
        adj_rows.extend({**tag, **item} for item in g["adjusted"])
    save("GROUPS", group_rows + out["monthly"])
    save("ADJUSTED", adj_rows)


def build_comparisons(df: pd.DataFrame, docs: Path) -> dict:
    """정규시즌은 평가 가능 투구만, 기존 KS는 1,592구 전부. 원본 df는 수정하지 않는다."""
    cols = list(dict.fromkeys([*CONTROLS, "game_id", "pa_id", "dataset", "fold", "eligible",
                               "pitcher_name", "batter_name", "catcher_name", "pitcher_game_pitch_count_before",
                               "is_swing", "is_whiff", "is_strike_gained", "is_ball", "is_pa_last_pitch",
                               "pa_outcome_category", "model_c_rec_code", "model_c_category", "model_c_rv_diff",
                               "model_c_se_diff", "model_c_actual_exp_rv", "v3_actual_rank", "pitch_rv",
                               "rec_use", "rec_prob"]))
    ks = df.loc[df.dataset.eq("KS2026"), cols]
    reg_mask = df.dataset.eq("REG2026")
    eligible = df.eligible.fillna(False).astype(bool)
    reg = df.loc[reg_mask & eligible, cols]
    reg25 = reg.loc[reg.pitcher_id.isin(ks.pitcher_id)]
    excluded = df.loc[reg_mask & ~eligible, ["pitcher_id", "fold", "exclusion"]]
    if len(ks) != 1592 or ks.pitcher_id.nunique() != 25:
        raise ValueError("기존 KS 평가 범위를 확인하세요.")
    original = np.select([ks.v3_actual_rank.eq(1), ks.model_c_rv_diff.ge(ks.model_c_se_diff)],
                         ["aligned", "divergent"], default="uncertain")
    if (not np.array_equal(ks.model_c_category.to_numpy(), original)
            or tuple(int((original == c).sum()) for c in CLASSES) != (390, 238, 964)):
        raise ValueError("기존 KS Model C 분류와 일치하지 않습니다.")
    groups, monthly = [], []
    for key, label, d, n_out in [
        ("league", "정규시즌 리그", reg, len(excluded)),
        ("ks_pitchers", "정규시즌 KS 출전 투수", reg25, int(excluded.pitcher_id.isin(ks.pitcher_id).sum())),
        ("ks", "한국시리즈", ks, 0),
    ]:
        if (not d.model_c_category.isin(CLASSES).all()
                or not d.v3_actual_rank.ge(1).all()
                or not d.v3_actual_rank.eq(1).equals(d.model_c_category.eq("aligned"))
                or not np.isfinite(d[["pitch_rv", "model_c_actual_exp_rv", "model_c_rv_diff"]].to_numpy(float)).all()
                or d.loc[d.is_pa_last_pitch, "pa_id"].duplicated().any()
                or (d.is_whiff & ~d.is_swing).any()):
            raise ValueError(f"분류·순위·관측값·타석 식별자 확인 필요: {key}")
        cats = [dict(category=c, **_results(d.loc[d.model_c_category.eq(c)])) for c in CLASSES]
        ranks = [dict(rank=i, **_results(d.loc[d.v3_actual_rank.clip(upper=4).eq(i)])) for i in range(1, 5)]
        groups.append(dict(group=key, label=label, excluded=n_out, **_summary(d),
                           by_category=cats, by_rank=ranks, adjusted=_adjusted(d)))
        if key != "ks":
            for fold, m in d.groupby("fold", sort=True):
                monthly.append(dict(group=key, fold=str(fold), **_summary(m)))
    exclusions = [dict(fold=str(fold), reason=str(reason), n=int(n))
                  for (fold, reason), n in excluded.groupby(["fold", "exclusion"], dropna=False).size().items()]
    out = dict(groups=groups, monthly=monthly, exclusions=exclusions,
               pitchers=_pitcher_table(reg25, ks), focus=_focus(reg25, ks), context=_context(reg25, ks))
    _write_tables(Path(docs), out)
    return out
