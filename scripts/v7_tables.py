"""V7 descriptive tables. Input predictions are fixed before any KS inspection.

All comparisons use raw_record_id. No row-level regular season data is exported.
"""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import t as student

RID = "raw_record_id"
PID = "pitcher_id"
PITCH = "pitcher_name"
FOCUS = ("고영표", "원태인", "페덱", "우규민")
GROUPS = ["group", PID, PITCH]
STAGES = ["isolated", "after1", "after3", "after_pa", "after_game", "after_share", "m6"]
LEVELS = {"individual": "단독 기준 1위", "combination": "조합 반영 후 1위",
          "unexplained": "두 기준 모두 비1위", "insufficient": "판단 자료 부족"}
MODELS = dict(M1="top1", M2="top2", M3="top3", M4="top4", M5="top5",
              M6="top6", M7="s5", M8="top8", S1="s1", S2="s2", S3="s3", S4="s4", S5="s5")


def ratio(x, n):
    return np.divide(x, n, out=np.full(np.shape(n), np.nan, dtype=float), where=n > 0)


def records(df):
    """Use native scalars and null for an unidentified quantity, including zero exposure."""
    df = df.round(7)
    return df.astype(object).where(df.notna(), None).to_dict("records")


def csv(df, path, append=False):
    df.to_csv(path, index=False, encoding="utf-8-sig", float_format="%.6g" if path.stem=="V7_PITCH_INTERACTION" else "%.7g",
              mode="a" if append else "w", header=not append)


def flag(series):
    return series.fillna(False).astype(bool).to_numpy()


class Population:
    """Index the game, pitcher and study populations once. Their rows overlap by design."""
    def __init__(self, d, c):
        if not d[RID].is_unique or c.duplicated([RID, "code"]).any():
            raise ValueError("Duplicate pitch or duplicate pitch/candidate")
        self.ix = pd.Index(d[RID]).get_indexer(c[RID])
        if self.ix.min() < 0:
            raise ValueError("Unlinked candidate")
        self.valid = flag(d.valid) & d.code.notna().to_numpy() & np.isfinite(d.rv6.to_numpy(float))
        self.ks = d.dataset.eq("KS2026").to_numpy()
        self.game, games = pd.factorize(d.game_id)
        self.ng = len(games)
        self.crit = np.full(self.ng + 1, np.nan)
        self.crit[2:] = student.ppf(.975, np.arange(1, self.ng))
        pid = d[PID].astype(str)
        self.ks_ids = set(pid[self.ks])
        names = d.groupby(pid, sort=False)[PITCH].last()
        who, key = pd.factorize(pd.MultiIndex.from_arrays((self.ks, pid)))
        meta = pd.DataFrame([("ks" if k else "league", p, names[p]) for k,p in key], columns=GROUPS)
        all_meta = pd.DataFrame([("league", "ALL", "리그 전체"), ("ks", "ALL", "한국시리즈 전체"),
                                 ("ks_pitchers", "ALL", "한국시리즈 출전 투수")], columns=GROUPS)
        self.meta = pd.concat([meta, all_meta], ignore_index=True)
        # Each pitcher appears once per season split in CSV. The UI shows regular KS
        # pitchers under ks_pitchers, in the same namespace as their pooled estimate.
        self.who = who
        self.total = len(meta) + self.ks.astype(int)
        self.cohort = (~self.ks) & pid.isin(self.ks_ids).to_numpy()
        self.code = pd.Index(sorted(set(d.code.dropna()) | set(c.code)) + ["ALL"])
        self.actual_code = self.code.get_indexer(d.code)
        self.candidate = self.code.get_indexer(c.code)
        self.actual = flag(c.actual)
        observed = self.ix[self.actual]
        if (len(np.unique(observed)) != len(observed) or
                not np.array_equal(self.actual_code[observed], self.candidate[self.actual])):
            raise ValueError("Incorrect actual candidate")
        self.y = {
            "swing": flag(d.is_swing), "whiff": flag(d.is_whiff), "contact": flag(d.contact),
            "foul": flag(d.foul), "called": flag(d.called), "inplay": flag(d.inplay),
            "rv": d.rv6.fillna(0).to_numpy(float),
        }
        self.y["inplay_rv"] = self.y["inplay"] * self.y["rv"]
        self.y["inplay_hit"] = self.y["inplay"] & ((d.hit + d.xbh).to_numpy() > 0)

    def blocks(self, ix):
        yield np.arange(len(ix)), self.who[ix]
        yield np.arange(len(ix)), self.total[ix]
        sub = np.flatnonzero(self.cohort[ix])
        if len(sub):
            yield sub, np.full(len(sub), len(self.meta)-1)

    def ui(self, df):
        q = df.loc[df[PID].isin(self.ks_ids | {"ALL"})].copy()
        q.loc[q.group.eq("league") & q[PID].ne("ALL"), "group"] = "ks_pitchers"
        return q


class Cells:
    """Numeric grouping with arbitrary row weights and game-clustered ratio intervals."""
    def __init__(self, pop, who, code, game, level=None):
        self.pop = pop
        key = who * len(pop.code) + code
        if level is not None:
            nlev = int(level.max()) + 1
            key = key * nlev + level
        self.g, idx = pd.factorize(key)
        if level is not None:
            idx, self.level = divmod(idx, nlev)
        who_id, code_id = divmod(idx, len(pop.code))
        self.frame = pop.meta.iloc[who_id].reset_index(drop=True)
        self.frame["code"] = pop.code.to_numpy()[code_id]
        self.by_game, nested = pd.factorize(self.g * pop.ng + game)
        self.parent = nested // pop.ng
        self.games = np.bincount(self.parent)

    def total(self, values):
        return np.bincount(self.g, weights=values, minlength=len(self.frame))

    def ci(self, mean, numerator, denominator):
        # Variation across game clusters of the descriptive mean, conditional on
        # fixed fitted models. It does not identify individual treatment effects.
        residual = numerator - mean[self.g] * denominator
        s = np.bincount(self.by_game, weights=residual)
        ss = np.bincount(self.parent, weights=s*s)
        se = np.sqrt(ss * ratio(self.games, self.games-1)) / self.total(denominator)
        half = self.pop.crit[self.games] * se
        return mean-half, mean+half


def outcomes(cell, pos, actual, counts):
    """Only selected outcomes. Hide small regular-season response cells."""
    y, frame = cell.pop.y, cell.frame
    reg = frame.group.ne("ks").to_numpy()
    def obs(key):
        return cell.total(y[key][pos] * actual)
    def rate(numer, denom):
        return np.where(reg & (denom < 5), np.nan, ratio(numer, denom))
    swing, play = obs("swing"), obs("inplay")
    res = {key+"_pct": 100 * rate(obs(key), counts) for key in ("swing","whiff","foul","called")}
    res.update(contact_pct=100*rate(obs("contact"), swing), miss_swing_pct=100*rate(obs("whiff"), swing),
               rv=rate(obs("rv"), counts), inplay_rv=rate(obs("inplay_rv"), play),
               inplay_hit_pct=100*rate(obs("inplay_hit"), play),
               swing_n=np.where(reg & (counts<5), np.nan, swing),
               inplay_n=np.where(reg & (counts<5), np.nan, play))
    return res


def axes(d, c, pop):
    """Within-PA lag strings are chronological. prev also crosses PA boundaries."""
    ii = pop.ix
    yield "all", np.zeros(len(ii), dtype=int), ["all"]
    for key in ["prev", "lag1", "lag2", "lag3"]:
        text = d[key].fillna("-")
        if key in ("lag2", "lag3"):
            joined = text + ">" + d.lag1 if key == "lag2" else text + ">" + d.lag2 + ">" + d.lag1
            text = joined.where(text.ne("-"))
        levels, labels = pd.factorize(text)
        yield key, levels[ii], labels.to_numpy()
    for key in ["exp_pa","exp_game","prior_pa"]:
        x = c[key].to_numpy(float)
        yield key, np.where(np.isfinite(x), np.where(x == 0, 0, np.where(x < (4 if key=="exp_game" else 2), 1, 2)), -1), (
            ["0","1-3","4+"] if key=="exp_game" else ["0","1","2+"])
    for key in ["share5","share10"]:
        x = c[key].to_numpy(float)
        labels = ["none","0","(0,0.25]","(0.25,0.5]","(0.5,1]"]
        bucket = np.select([~np.isfinite(x), x==0, x<=.25, x<=.5], [0,1,2,3], default=4)
        yield key, bucket, labels
        # Cross-pitch exposures are separate strata, not additive contrasts.
        for k, pt in enumerate(pop.code[:-1]):
            prev = np.full(len(d), -1)
            pick = pop.candidate==k
            prev[ii[pick]] = bucket[pick]
            other = prev[ii]
            other[(other==0) | pick] = -1
            if np.any(other>=0):
                yield key+"_other", other, [pt+"@"+s for s in labels]
    a,b,r = (d[f"on_{k}b"].eq(1).to_numpy() for k in [1,2,3])
    for label, mask in dict(empty=~(a|b|r), first_only=a&~b&~r, first_lt2=a&d.outs_before.lt(2).to_numpy(),
            second_only=~a&b&~r, third_only=~a&~b&r, risp=b|r, loaded=a&b&r, late_close=flag(d.late),
            large_gap=d.score_diff_pitching_team.abs().ge(5).to_numpy(), switch=flag(d.high_hook)).items():
        yield "context", mask[ii].astype(int)-1, [label]


def interactions(d, c, pop, docs):
    public = GROUPS + ["code","axis","level","n","actual_n","games",*STAGES,"delta","rv","b8","pair_n",
                       "eligible_pct","support_pct","lo","hi","mean_ci_lo","mean_ci_hi","delta_ci_lo","delta_ci_hi"]
    values = {k:c[k].to_numpy(dtype=float) for k in STAGES+["b8","pair_n","seq_n","cell_n","n","lo6","hi6"]}
    values.update(eligible_pct=flag(c.eligible6)*100., support_pct=flag(c.support)*100.)
    valid = pop.valid[pop.ix] & np.isfinite(values["m6"])
    out, append = [], False
    for axis, levels, labels in axes(d, c, pop):
        idx = np.flatnonzero(valid & (levels >= 0))
        selected = pop.ix[idx]
        if not len(idx):
            continue
        for j, who in pop.blocks(selected):
            rows = idx[j]
            pos = selected[j]
            cell = Cells(pop, who, pop.candidate[rows], pop.game[pos], levels[rows])
            f = cell.frame
            f["axis"], f["level"] = axis, np.asarray(labels)[cell.level]
            actual, n = pop.actual[rows], np.bincount(cell.g)
            actual_n = cell.total(actual).astype(int)
            f["n"], f["actual_n"], f["games"] = n, actual_n, cell.games
            f["actual_pct"] = 100 * actual_n/n
            for key, x in values.items():
                name = dict(n="history_n", lo6="lo",hi6="hi").get(key,key)
                f[name] = cell.total(x[rows]) / n
            f["delta"] = f.m6 - f.isolated
            ones = np.ones(len(rows))
            f["mean_ci_lo"], f["mean_ci_hi"] = cell.ci(f.m6.to_numpy(), values["m6"][rows], ones)
            f["delta_ci_lo"], f["delta_ci_hi"] = cell.ci(f.delta.to_numpy(),
                values["m6"][rows] - values["isolated"][rows], ones)
            for key,v in outcomes(cell,pos,actual,actual_n).items():
                f[key] = v
            csv(f, docs/"V7_PITCH_INTERACTION.csv", append)
            append = True
            if axis in {"prev","lag2","lag3","share5_other","share10_other"}:
                continue
            response = ["whiff_pct", "contact_pct", "swing_pct", "inplay_rv"] if axis in (
                "exp_pa", "exp_game", "prior_pa", "share5", "share10") else []
            ui = pop.ui(f[public+response])
            if not ui.empty:
                out.extend(records(ui))
    return out


def adaptation(c, pop, docs):
    """B-stage changes are evaluated at the pitch actually chosen, never the forecast winner."""
    obs = np.flatnonzero(pop.actual & pop.valid[pop.ix])
    pos = pop.ix[obs]
    m6 = c.m6.to_numpy(float)[obs]
    b = c[[f"b{j}" for j in range(1,9)]].to_numpy(float)[obs]
    out, append = [], False
    for step in range(8):
        prob = b[:,step]
        diff = prob - b[:,max(0,step-1)]
        direction = np.select([diff>1e-7, diff< -1e-7], [1,2], default=3)
        for by_stage in ([False, True] if step else [False]):
            level = direction if by_stage else np.zeros(len(obs), dtype=int)
            for rows, who in pop.blocks(pos):
                ix = pos[rows]
                n_ones = np.ones(len(ix))
                for code in (pop.candidate[obs[rows]], np.full(len(rows),len(pop.code)-1)):
                    cell = Cells(pop, who, code, pop.game[ix], level[rows])
                    f = cell.frame
                    f["stage"] = f"B{step+1}"
                    f["bin"] = np.array(["all","up","down","same"])[cell.level]
                    n = np.bincount(cell.g)
                    f["n"], f["games"] = n, cell.games
                    f["prob"] = cell.total(prob[rows])/n
                    f["delta"] = cell.total(diff[rows])/n if step else np.nan
                    f["m6"] = cell.total(m6[rows])/n
                    for key,v in outcomes(cell,ix,n_ones,n).items():
                        f[key] = v
                    f["rv_ci_lo"], f["rv_ci_hi"] = cell.ci(
                        f.rv.to_numpy(), pop.y["rv"][ix], n_ones)
                    f["residual"] = f.rv - f.m6
                    csv(f, docs/"V7_BATTER_ADAPTATION.csv", append)
                    append = True
                    ui = pop.ui(f)
                    out.extend(records(ui.loc[ui.code.eq("ALL") | ui[PID].eq("ALL")]))
    return out


def strategies(c, pop, docs):
    """Compare mass on the same forecast occasions, including out-of-menu actual pitches.

    The candidate-wise cross-model forecast is the ONE-pitch M6 functional throughout.
    Only the columns with suffix 8 include natural continuation at pitch two.
    """
    K = len(pop.code)
    N = len(pop.meta)
    ix = pop.ix
    hist = c.n.to_numpy(float)
    freq = c.use.to_numpy(float)
    risk = {key:c[key].to_numpy(float) for key in ["m6","lo6","hi6","m8","lo8","hi8","b8","cell_n","n"]}
    supported = flag(c.support)
    rare = (freq < .05) & (hist>0)
    valid_row = pop.valid[ix]
    feasible = flag(c.eligible6)
    parts = []
    for model, key in MODELS.items():
        weight = c[key].fillna(0).to_numpy(float)
        total = np.bincount(ix, weights=weight, minlength=len(pop.valid))
        if (not np.isfinite(weight).all() or (weight<0).any() or
                not np.allclose(total[total>0], 1., atol=1e-5)):
            raise ValueError("Invalid recommendation distribution: "+model)
        occasion = pop.valid & (total>0)
        pitches = np.flatnonzero(occasion)
        chosen = np.flatnonzero(valid_row & (weight>0))
        w = weight[chosen] / total[ix[chosen]]
        actual = np.zeros((N,K))
        games = np.zeros(N, dtype=int)
        amounts = {v:np.zeros((N,K)) for v in (
            "rec_n","match_n","support_pct","eligible_pct","rare_pct","unseen_pct",
            "expected_rv","lo","hi","expected_rv8","lo8","hi8","b8","cell_n","history_n")}
        for j, who in pop.blocks(pitches):
            rows = pitches[j]
            code = pop.actual_code[rows]
            actual += np.bincount(who*K+code, minlength=N*K).reshape(N,K)
            bygame = np.unique(who*pop.ng + pop.game[rows])
            games += np.bincount(bygame//pop.ng,minlength=N)
        for j, who in pop.blocks(ix[chosen]):
            rows = chosen[j]
            cells = who*K + pop.candidate[rows]
            def sums(v):
                return np.bincount(cells, weights=w[j]*v, minlength=N*K).reshape(N,K)
            amounts["rec_n"] += sums(1.)
            for k, v in dict(match_n=pop.actual,support_pct=supported,eligible_pct=feasible,rare_pct=rare,
                             unseen_pct=hist==0).items():
                amounts[k] += sums(v[rows])
            for k, v in risk.items():
                label = dict(m6="expected_rv",lo6="lo",hi6="hi",m8="expected_rv8",n="history_n").get(k,k)
                amounts[label] += sums(v[rows])
        for mat in [actual,*amounts.values()]:
            mat[:,-1] = mat.sum(axis=1)
        rec = amounts["rec_n"]
        if not np.allclose(actual[:,-1], rec[:,-1]):
            raise ValueError("Unbalanced recommendation denominator: "+model)
        n = actual[:,-1]
        hhi = ratio((rec[:,:-1]**2).sum(axis=1), n*n)
        observed_hhi = ratio((actual[:,:-1]**2).sum(axis=1), n*n)
        tv = ratio(abs(rec[:,:-1]-actual[:,:-1]).sum(axis=1),2*n)
        # Include zero shares on the whole observed candidate menu, even under a deterministic policy.
        menu = np.zeros((N,K), dtype=bool)
        ridx = np.flatnonzero(occasion[ix])
        for j, who in pop.blocks(ix[ridx]):
            menu[who,pop.candidate[ridx[j]]] = True
        a,k = np.nonzero(menu | (actual>0))
        f = pop.meta.iloc[a].reset_index(drop=True)
        f["code"],f["model"] = pop.code.to_numpy()[k], model
        f["n"],f["games"] = n[a].astype(int), games[a]
        f["actual_n"] = actual[a,k].astype(int)
        for name,mat in amounts.items():
            vals = mat[a,k]
            if name not in ("rec_n","match_n"):
                vals = ratio(vals,rec[a,k])
            f[name] = vals * (100 if name.endswith("_pct") else 1)
        f["actual_pct"] = f.actual_n*100/f.n
        f["rec_pct"] = f.rec_n*100/f.n
        f["gap_pct_pt"] = f.rec_pct - f.actual_pct
        f["match_pct"] = f.match_n*100/f.n
        f["tv_pct"], f["hhi"], f["actual_hhi"] = tv[a]*100,hhi[a],observed_hhi[a]
        parts.append(f)
    result = pd.concat(parts, ignore_index=True)
    csv(result, docs/"V7_PITCHER_STRATEGY.csv")
    return records(pop.ui(result))


def scenarios(d, c, pop, docs):
    """Five dimensions, with a separate descriptive interview index. KS only."""
    detail = [RID, "series_game","game_pitch_seq","inning","top_bot","count_before","outs_before",
              "base_before", PID,PITCH,"batter_name","catcher_name","lag1","lag2","lag3","code",
              "legacy","rv6","valid"]
    p = d.loc[pop.ks,detail].sort_values(["series_game","game_pitch_seq"]).copy()
    p["series_game"] = p.series_game.astype(int)
    fields = STAGES + ["lo6","hi6","n","pair_n","seq_n","cell_n","eligible6","limited","support",
              "exp_pa","exp_game","share5","share10","prior_pa","b1","b8","s1","s2","s3","s4","s5",
              "m8","next8","lo8","hi8"]
    x = c.loc[pop.ks[pop.ix],[RID,"code","actual","top1","top2","top3","top4","top5","top6","top8"]+fields].copy()
    for key in ["isolated","m6"]:
        scores = x[key].where(x.eligible6)
        x[key+"_rank"] = scores.groupby(x[RID]).rank("first")
        x[key+"_gap"] = x[key] - scores.groupby(x[RID]).transform("min")
    x["isolated_rank_all"] = x.groupby(RID).isolated.rank("first")
    x["m6_rank_all"] = x.groupby(RID).m6.rank("first")
    choices = {f"m{i}":x[f"top{i}"] for i in (1,2,3,4,5,6,8)}
    choices["isolated"] = x.isolated_rank.eq(1)
    for label,mask in choices.items():
        best = x.loc[flag(mask)].set_index(RID).code
        p[label+"_code"] = p[RID].map(best)
        p[label+"_match"] = p.code.eq(p[label+"_code"]).where(p[label+"_code"].notna())
    p["legacy_match"] = p.legacy.eq(p.code).where(p.legacy.notna())
    p["v3_binary"] = np.where(p.legacy.isna(), None, np.where(p.legacy.eq(p.code), "DATA", "INTUITION"))
    p = p.merge(x.loc[x.actual,[RID,*fields,"isolated_rank","m6_rank","isolated_gap","m6_gap",
                              "isolated_rank_all","m6_rank_all"]], how="left", on=RID, validate="1:1")
    p = p.rename(columns={"lo6":"lo","hi6":"hi","rv6":"rv"})
    p["delta"] = p.m6 - p.isolated
    p["m7_mass"] = p.s5
    p["width"] = p.hi - p.lo
    known = flag(p.valid) & flag(p.support) & flag(p.eligible6) & ~p.limited.fillna(True).astype(bool)
    known &= p[["m6","isolated","lo","hi","m6_rank","isolated_rank","s5"]].notna().all(axis=1)
    p["category"] = np.select([~known, p.isolated_rank.eq(1), p.m6_rank.eq(1)],
                              ["insufficient","individual","combination"], default="unexplained")
    p["category_label"] = p.category.map(LEVELS)
    if len(p)!=int(pop.ks.sum()) or not p[RID].is_unique:
        raise ValueError("Lost a KS pitch")
    if len(p)==1592 and p.legacy_match.sum()!=390:
        raise ValueError("Archived v3 definition changed")
    csv(p, docs/"V7_DATA_VS_INTUITION.csv")
    casebook(p,docs)
    public = [RID,"series_game","game_pitch_seq","inning","top_bot","count_before","outs_before",
              "base_before",PID,PITCH,"batter_name","catcher_name","lag1","code","legacy","m5_code",
              "isolated_code","m6_code","isolated_rank","m6_rank","isolated","m6","b8","delta","s5",
              "n","cell_n","pair_n","support","limited","lo","hi","rv","category"]
    return records(p[public])


def casebook(p,docs):
    questions = {
        "individual":"단독 기대값과 별개로 이 구종을 고를 때 포수와 어떤 정보를 주고받았나요?",
        "combination":"직전 구종이나 같은 타석의 반응이 다음 구종 선택에 어떤 영향을 줬나요?",
        "unexplained":"모형에 없는 제구 감각, 목표 코스, 타자 움직임 또는 주자 상황이 있었나요?",
        "insufficient":"평소와 다른 구종을 준비했거나 이 경기에서 구종의 분류가 다르게 기록될 여지가 있었나요?",
    }
    text = ["# INTUITION LAB v7.0 · 한국시리즈 인터뷰 사례집", "",
        f"한국시리즈 {len(p):,}구 전수를 분류했다. 투수별로 각 분류에서 시간순 첫 사례를 실었다. 실제 결과와 승패는 선별에 사용하지 않았다.",
        "한국시리즈는 학습 미포함 연구 평가셋이다. 이전 연구에서 결과를 반복적으로 확인했다.",
        "실제 사인·의도, 투구 동작 시간, 포수 송구 시간, 목표 코스는 알 수 없다. 모형 간 순위 이동은 인과적인 조합 효과를 뜻하지 않는다.",
        "", "## 다섯 차원의 읽는 법", "",
        "- 단독 순위와 조합 순위는 실행 가능한 후보들 사이에서 공격팀 기대 RV가 낮은 순이다. 순위 구분은 점추정에 따른다.",
        "- B8은 실제 구종에 부여한 선택 확률이다. 타자의 생각을 관찰한 값으로 해석할 수 없다.",
        "- 조합 변화량은 M6에서 단독 예측을 뺀 값이다. 음수면 모형상 투수에게 유리한 방향이다. 단계별 예측 모형은 각각 다시 적합했다.",
        "- S5는 실험적 혼합 전략이 실제 구종에 배분한 확률이다. 0이거나 낮아도 개별 선택을 전략 위반으로 판정하지 않는다.",
        "- 구간은 M6 조건부 평균에 대한 경기 집락 근사 95% 구간이다. 관측 지지는 B8 2% 이상, 투수·타자 좌우·카운트·구종 셀 3구 이상을 함께 요구한다.",
        "- 해당 구종이 제한됐거나 실행 불가·지지 부족·추정 누락이면 판단을 보류한다. 다른 행은 단독 1위, 조합 반영 후 1위, 두 기준 모두 비1위 순으로 구분한다.",
        "- 두 기준 모두 1위가 아니어도 충분히 설명 가능한 선택일 수 있다. 인터뷰 우선순위를 위한 구분이며 오판을 뜻하지 않는다.",
        "", "## 분류별 건수", "", "|분류|투구|기존 v3 DATA|M5 1위 일치|S5 배분 양수|", "|---|---:|---:|---:|---:|"]
    for category,label in LEVELS.items():
        a = p.loc[p.category==category]
        text.append(f"|{label}|{len(a):,}|{a.legacy_match.sum():,}|{a.m5_match.sum():,}|{a.s5.gt(0).sum():,}|")
    text += ["", "## 기존 단일 1위 비교", "",
        "실제 RV는 공격팀 관점의 v6 상태 가치다. 각 기준이 다른 투구를 묶으므로 그룹 차이로 전략의 우열을 판단할 수 없다. v3 이분류와 Model C 삼분류의 경계는 다르다. 혼합 전략 M7은 단일 1위 비교에서 제외했다.",
        "", "|기준|일치 수|일치 평균 RV|그 외 수|그 외 평균 RV|", "|---|---:|---:|---:|---:|"]
    def fmt(x, digits=4):
        return "—" if pd.isna(x) else f"{x:.{digits}f}"
    for k in ("legacy","m1","m2","m3","m4","m5","isolated","m6","m8"):
        same = p.loc[p[k+"_match"].eq(True),"rv"]
        other = p.loc[p[k+"_match"].eq(False),"rv"]
        label = {"legacy":"v3","isolated":"단독"}.get(k,k.upper())
        text.append(f"|{label}|{len(same)}|{fmt(same.mean())}|{len(other)}|{fmt(other.mean())}|")
    text += ["", "## 함께 읽는 집계표", "",
        "- V7_PITCH_INTERACTION.csv의 n은 해당 후보가 있었던 기회 수, actual_n은 실제 사용 수다. prev는 같은 경기 투수의 직전 구종, lag1~3은 같은 타석·투수·타자 내 오래된 순서다. ‘-’는 직전 기록이 없거나 구종 미상이다.",
        "- exp_pa·exp_game은 같은 타석·경기, prior_pa는 동일 경기 타자의 이전 타석까지의 해당 구종 경험이다. share5·share10은 직전 최대 5·10구 내 구사 비율이다. other 행의 @ 앞 코드는 비교 구종이며 그 후보가 있었던 기회에서만 비교한다.",
        "- context의 조건은 서로 겹친다. 큰 점수 차는 5점 이상, 후반 접전은 7회 이후 2점 차 이내, 교체 위험은 직전 월까지 학습한 이력 기반 예측 상위 구간이다.",
        "- mean_ci와 delta_ci는 모형을 고정한 기회별 예측 평균 및 조합 변화량의 경기 집락 근사 95% 구간이다. 한 경기만 있으면 생략한다. lo·hi는 개별 추정 구간 끝점의 평균으로 집단 구간과 다르다.",
        "- V7_BATTER_ADAPTATION.csv에서 B1~B8은 실제 선택이 후보 안에 있는 투구만 포함한다. 증감 구분은 직전 단계의 확률 대비 절댓값 0.0000001 이내를 동일로 둔다. 스윙·헛스윙·파울·루킹은 투구당, 컨택과 miss_swing은 스윙당이다. 정규시즌 반응은 분모가 5회 미만이면 숨겼다.",
        "- V7_PITCHER_STRATEGY.csv는 모형별 배분이 존재하는 유효 투구 기준이다. 실제 선택이 후보 밖이어도 포함한다. rec_n은 추천 질량, match_n은 실제 선택에 부여한 질량이다. support_pct와 rare_pct는 해당 추천 질량 안의 관측 지지·과거 구사율 5% 미만 비중이다. 이력 0구는 unseen_pct에 따로 뒀다.",
        "- expected_rv는 각 전략의 배분에 공통 M6 한 구 예측을 적용한 평균이다. expected_rv8은 후속 자연 구사를 포함하는 두 구 기준이다. tv_pct는 실제와 추천 분포의 총변동거리 × 100, hhi는 추천 비중 제곱합이다. 분포 전체 지표는 코드별 행에 반복한다.",
        "- CSV의 league는 정규시즌 투수별 및 리그 전체, ks_pitchers는 그중 한국시리즈 출전 투수의 정규시즌 총계, ks는 한국시리즈 투수별 및 전체다. ALL은 총계라 다른 행에 더하지 않는다."]
    names = p[[PID,PITCH]].drop_duplicates().copy()
    names["order"] = names[PITCH].map(dict(zip(FOCUS,range(len(FOCUS))))).fillna(99)
    for pid,name,_ in names.sort_values(["order",PITCH]).itertuples(index=False,name=None):
        sub = p.loc[p[PID].eq(pid)]
        text += ["",f"## {name} · {len(sub)}구", ""]
        for row in sub.drop_duplicates("category").itertuples(index=False):
            half = "초" if row.top_bot=="TOP" else "말"
            text += [f"### {row.category_label} · {row.series_game}차전 {row.inning}회{half} 경기 {row.game_pitch_seq}구", "",
                f"- {row.batter_name} 상대, {row.count_before}, {row.outs_before}아웃, 주자 {row.base_before} (1·2·3루 순). 같은 타석 직전 {row.lag1}, 실제 {row.code}, v3 {row.legacy}, M5 {row.m5_code}.",
                f"- 단독 {fmt(row.isolated_rank,0)}위 ({fmt(row.isolated)}), M6 {fmt(row.m6_rank,0)}위 ({fmt(row.m6)}), 변화 {fmt(row.delta)}. M6 1위 {row.m6_code}.",
                f"- M6 구간 [{fmt(row.lo)}, {fmt(row.hi)}], B8 {fmt(row.b8*100,2)}%, S5 {fmt(row.s5*100,2)}%.",
                f"- 이전 이력 {fmt(row.n,0)}구, 조건 셀 {fmt(row.cell_n,0)}구, 직전 구종 조합 {fmt(row.pair_n,0)}구. 관측 지지 {'충족' if row.support==True else '부족'}, 구종 제한 {'있음' if row.limited==True else '없음'}.",
                f"- {questions[row.category]}",f"- 기록 ID `{row.raw_record_id}`", ""]
    (docs/"V7_CASEBOOK.md").write_text("\n".join(text), encoding="utf-8")


def tables(d,c,docs):
    docs = Path(docs)
    docs.mkdir(exist_ok=True, parents=True)
    pop = Population(d,c)
    if not pop.ks.any():
        raise ValueError("KS replay required for the interview index")
    return dict(
        interaction=interactions(d,c,pop,docs),
        adaptation=adaptation(c,pop,docs),
        strategy=strategies(c,pop,docs),
        cases=scenarios(d,c,pop,docs),
        notes=[
            "v7.0 · 정규시즌 6~10월 시간순 평가와 한국시리즈 학습 미포함 연구 평가. 한국시리즈는 과거 연구에서 반복 확인했다.",
            "상호작용 n은 구종 후보가 있었던 기회, actual_n은 실제 사용 수다. 예측값은 기회 전체의 평균이며 실제 RV와 반응은 사용분만 집계했다.",
            "단독과 M6의 차이는 순차적으로 특성을 추가한 모형의 예측 차이다. 인과적 시너지나 실제 타자의 예상은 확인할 수 없다.",
            "lo·hi는 각 후보의 M6 평균 95% 구간 끝점을 평균한 값이다. mean_ci와 delta_ci는 모형을 고정한 경기 집락 근사 평균 구간이며 한 경기만 있으면 생략한다.",
            "전략별 n은 유효 상태·구종이 확인되고 해당 전략의 배분이 나온 투구다. 실제 선택이 후보 밖이어도 포함한다. M7은 S5이며 혼합 추천 수는 배분 확률의 합이다.",
            "전략 기대 RV는 공통 M6 한 구 예측의 배분 가중 평균이다. M8의 두 구 전망 및 관측자료 정책가치 추정과 구분한다.",
            "관측 지지는 B8 2% 이상과 투수·타자 좌우·카운트·구종 이력 3구 이상이다. 제한 여부는 별도다. 희소는 과거 사용 이력이 있으면서 비중이 5% 미만인 구종이다.",
            "B단계는 실제 구종이 후보에 있는 투구만 집계한다. 헛스윙·스윙·파울·루킹은 투구당, 컨택은 스윙당이다. 정규 관측 지표는 해당 분모 5개 미만에서 숨긴다.",
            "단독 1위와 M6 1위는 실행 가능한 후보 내 순위다. 구종 제한·지지 부족·누락 시 판단을 보류한다. 실험적 혼합 확률만으로 전략 위반을 판정하지 않는다.",
        ])
