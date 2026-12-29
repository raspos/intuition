"""Model C 추천의 관측 근거를 점검한다. 전체 시즌 참조치는 사후 기술표에만 쓴다."""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import t


ID = "raw_record_id"
PT = "pitch_type_code"
REC = "model_c_rec_code"
RARE = 0.05
LIMITS = (0., RARE, .10, .20, .35, np.inf)
LABELS = ("5% 미만", "5~10% 미만", "10~20% 미만", "20~35% 미만", "35% 이상")


def _pct(a, b):
    return round(float(a) * 100 / b, 4) if b else None


def _attach(df, cand):
    # 'parent' is local to a given month. Join by the globally unique pitch ID.
    kept = ["dataset", "game_id", "pitcher_id", "pitcher_name", "batter_bats", "count_before",
            PT, REC, "rec_prob", "rec_n", "rec_eff", "rec_use", "eligible", "in_support", "exclusion"]
    d = df[[ID, *kept]].set_index(ID, verify_integrity=True)
    eligible = d.eligible.fillna(False).astype(bool)
    recommended = d[REC].notna()
    context = ["side_use", "count_use", "cell_use", "cell_total", "side_n", "count_n", "cell_n"]
    top = cand.loc[cand["rank"].eq(1), [ID, PT, *context]].set_index(ID, verify_integrity=True)
    act = cand.loc[cand.actual.fillna(False).astype(bool), [ID, PT, "use"]].set_index(ID, verify_integrity=True)
    for mask, reference, code in [(eligible, act, PT), (recommended, top, REC)]:
        observed = d.loc[mask, code]
        if len(observed) != len(reference) or not observed.eq(reference[PT].reindex(observed.index)).all():
            raise ValueError("투구별 후보의 실제 또는 1순위 구종이 일치하지 않습니다.")
    if (eligible & ~recommended).any() or not d.loc[recommended, "rec_prob"].between(0, 1).all():
        raise ValueError("후보 추천 또는 예상 구사 확률을 확인하세요.")
    d = d.join(top[context]).join(act["use"].rename("actual_use"))
    if (d.loc[eligible, "actual_use"].isna().any()
            or d.loc[recommended, ["rec_use", "rec_n", "rec_eff", "cell_n"]].isna().any().any()):
        raise ValueError("희소성 판정에 필요한 학습 이력이 없습니다.")
    d["eligible"] = eligible
    d["rare_rec"] = d.rec_use.lt(RARE)
    d["rare_actual"] = d.actual_use.lt(RARE)
    d["low_prob"] = d.rec_prob.lt(RARE)
    d["small_sample"] = (d.rec_n < 15) | (d.rec_eff < 65)
    d["no_cell"] = d.cell_n.eq(0)
    for level in ("side", "count", "cell"):
        d[f"{level}_unobserved"] = d[f"{level}_use"].isna()
    d["limited"] = d.small_sample | d.no_cell | d.low_prob
    return d


def _summary(group, d):
    n = len(d)
    out = dict(group=group, n=n, in_support_n=int(d.in_support.sum()))
    for col in ("rare_rec", "rare_actual", "low_prob", "small_sample", "no_cell", "limited"):
        count = int(d[col].sum())
        out[col + "_n"] = count
        out[col + "_pct"] = _pct(count, n)
    # Paired contrast on the same opportunities. Keep the small KS game count visible.
    contrast = 100. * (d.rare_rec.astype(int) - d.rare_actual.astype(int))
    diff = float(contrast.mean())
    cluster = ((contrast - diff) / n).groupby(d.game_id).sum()
    g = len(cluster)
    ci = None
    if g > 1:
        margin = t.ppf(.975, g - 1) * np.sqrt((cluster @ cluster) * g / (g - 1))
        ci = [round(float(diff - margin), 4), round(float(diff + margin), 4)]
    out.update(rare_diff_pp=round(diff, 4), games=g, rare_game_ci_pp=ci)
    return out


def _coverage(group, all_rows):
    available = all_rows[all_rows[REC].notna()]
    extra = available[~available.eligible]
    return dict(group=group, total=len(all_rows), n=len(available),
                no_recommendation_n=len(all_rows) - len(available),
                eligible_n=int(available.eligible.sum()),
                outside_n=int(extra.exclusion.eq("outside_repertoire").sum()),
                unknown_n=int(extra.exclusion.eq("unknown_pitch").sum()),
                rare_rec_n=int(available.rare_rec.sum()),
                rare_rec_pct=_pct(available.rare_rec.sum(), len(available)),
                extra_n=len(extra), extra_rare_rec_n=int(extra.rare_rec.sum()),
                extra_rare_rec_pct=_pct(extra.rare_rec.sum(), len(extra)))


def _chart_rows(group, d):
    n = len(d)
    actual, recommended = d[PT].value_counts(), d[REC].value_counts()
    return [dict(group=group, pitch_type_code=str(code), n=n,
                 actual_n=int(a), rec_n=int(b), actual_pct=_pct(a, n),
                 rec_pct=_pct(b, n), diff_pp=_pct(b - a, n))
            for code in actual.index.union(recommended.index)
            for a, b in [(actual.get(code, 0), recommended.get(code, 0))]]


def _pitchers(d, reg, by=None):
    """One row per pitcher and pitch type, optionally stratified by side or count."""
    keys = ["pitcher_id"] + ([by] if by else [])
    codes = keys + [PT]
    names = d.drop_duplicates("pitcher_id").set_index("pitcher_id").pitcher_name
    denom = d.groupby(keys, observed=True).size().rename("n")
    actual = d.groupby(codes, observed=True).size().rename("actual_n")
    rec = d.groupby(keys + [REC], observed=True).agg(
        rec_n=(REC, "size"), rare_rec_n=("rare_rec", "sum"), limited_n=("limited", "sum"),
        low_prob_n=("low_prob", "sum"), no_cell_n=("no_cell", "sum"),
        train_n_min=("rec_n", "min"), train_n_mean=("rec_n", "mean"),
        eff_min=("rec_eff", "min"), eff_mean=("rec_eff", "mean"),
        train_use_pct=("rec_use", "mean"), rec_prob_pct=("rec_prob", "mean"),
        side_n_mean=("side_n", "mean"), side_use_pct=("side_use", "mean"),
        count_n_mean=("count_n", "mean"), count_use_pct=("count_use", "mean"),
        cell_n_mean=("cell_n", "mean"), cell_use_pct=("cell_use", "mean"),
        side_unobserved_n=("side_unobserved", "sum"), count_unobserved_n=("count_unobserved", "sum"),
        cell_unobserved_n=("cell_unobserved", "sum"),
    ).rename_axis(codes)
    for col in ("train_use_pct", "rec_prob_pct", "side_use_pct", "count_use_pct", "cell_use_pct"):
        rec[col] *= 100
    # Only retrospective columns use the full regular season. Unknown types remain in
    # the denominator. Include types used in the season even when never recommended.
    season_n = reg.groupby(codes, observed=True).size().rename("full_reg_n")
    season_total = reg.groupby(keys, observed=True).size().rename("full_reg_total")
    tab = pd.concat([actual, rec, season_n], axis=1).reset_index()
    tab = tab.merge(denom.reset_index(), on=keys, how="inner", validate="many_to_one")
    tab = tab.merge(season_total.reset_index(), on=keys, how="left", validate="many_to_one")
    for col in ("actual_n", "rec_n", "rare_rec_n", "limited_n", "low_prob_n", "no_cell_n",
                "side_unobserved_n", "count_unobserved_n", "cell_unobserved_n", "full_reg_n", "full_reg_total"):
        tab[col] = tab[col].fillna(0).astype(int)
    tab["full_reg_use_pct"] = 100 * tab.full_reg_n / tab.full_reg_total.replace(0, np.nan)
    tab["actual_pct"] = 100 * tab.actual_n / tab.n
    tab["rec_pct"] = 100 * tab.rec_n / tab.n
    tab["diff_pp"] = tab.rec_pct - tab.actual_pct
    tab["pitcher_name"] = tab.pitcher_id.map(names)
    front = ["pitcher_id", "pitcher_name"]
    if by:
        tab["dimension"] = by
        tab = tab.rename(columns={by: "value"})
        front.extend(["dimension", "value"])
    front.extend([PT, "n", "actual_n", "rec_n", "actual_pct", "rec_pct", "diff_pp",
                  "full_reg_n", "full_reg_total", "full_reg_use_pct"])
    if tab.actual_n.sum() != len(d) or tab.rec_n.sum() != len(d):
        raise ValueError("투수별 집계의 실제·추천 횟수와 평가 분모가 다릅니다.")
    return tab[front + [x for x in tab if x not in front]].sort_values(front[:front.index(PT) + 1])


def build_support(df: pd.DataFrame, cand: pd.DataFrame, reg: pd.DataFrame, docs: Path) -> dict:
    d = _attach(df, cand)
    regular = d[d.dataset.eq("REG2026")]
    ks = d[d.dataset.eq("KS2026")]
    ids = ks.pitcher_id.unique()
    groups = {"league": regular, "ks_pitchers": regular[regular.pitcher_id.isin(ids)], "ks": ks}
    ref = reg.loc[reg.dataset.eq("REG2026"), ["pitcher_id", "batter_bats", "count_before", PT]]
    result = dict(rows=[], bins=[], summary=[], coverage=[], notes=[
        "적격 투구마다 추천과 실제 구종의 동일 투수 학습 사용률을 비교한다. 희소는 5% 미만이다. 정규시즌은 전월 말까지, KS는 정규시즌 전체가 학습 기간이다.",
        "희소 추천율과 희소 구사율 차이는 추천에서 실제를 뺀 %p다. 95% 구간은 투구별 차이를 경기로 군집화한 t 근사다. KS는 5경기로 구간이 불안정하다.",
        "구사 확률은 학습 중 투수·타자 좌우·카운트 빈도를 좌우별 및 카운트별 사용률로 축소 추정한 뒤 후보 안에서 재정규화한 값이다. v4 P4와는 별개다.",
        "추천 확률 5% 미만, 투수의 해당 구종 15구 미만, 유효표본 65 미만, 또는 같은 좌우·카운트에서 구사 기록이 없으면 근거 제한으로 표시한다. 조건은 겹칠 수 있다.",
        "유효표본에는 다른 계층에서 빌린 정보도 들어간다. 희소하거나 관측 근거가 적어도 추천 오류 또는 실제 구사 불가능을 뜻하지 않는다.",
        "정규시즌 coverage는 실제 구종이 후보 밖이거나 미상이어도 사전 추천이 있으면 포함한다. KS 본표는 기존 사후 후보 추가 2구를 포함한다.",
        "CSV의 full_reg는 사후 비교용 정규시즌 전체 집계다. 나머지 학습 표본·비율·확률은 그 구종을 추천한 시점별 최솟값 또는 평균이다. 학습 관측 기회가 없는 비율은 비워 두며 평균에서 제외한다.",
    ])
    tables, context, league_tables = [], [], {}
    for group, rows in groups.items():
        if group != "ks":
            result["coverage"].append(_coverage(group, rows))
        block = rows[rows.eligible]
        result["summary"].append(_summary(group, block))
        result["rows"].extend(_chart_rows(group, block))
        counts = np.histogram(block.rec_prob, bins=LIMITS)[0]
        if int(counts.sum()) != len(block):
            raise ValueError("추천 확률 분포 분모 불일치")
        result["bins"].extend(dict(group=group, label=label, n=int(count), pct=_pct(count, len(block)))
                              for label, count in zip(LABELS, counts))
        # The second group is an exact subset. Reuse the league aggregates.
        for by, target in ((None, tables), ("batter_bats", context), ("count_before", context)):
            if group == "ks_pitchers":
                src = league_tables[by]
                table = src.loc[src.pitcher_id.isin(ids)].copy()
                table["group"] = group
            else:
                table = _pitchers(block, ref, by)
                table.insert(0, "group", group)
                if group == "league":
                    league_tables[by] = table
            target.append(table)
    for stem, frames in [("SUPPORT", tables), ("SUPPORT_CONTEXT", context)]:
        pd.concat(frames, ignore_index=True).round(5).to_csv(
            Path(docs) / f"WALK_FORWARD_{stem}.csv", index=False, encoding="utf-8-sig")
    return result
