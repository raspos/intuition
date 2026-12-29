"""V6 time-ordered evaluation. No fitting, model selection or row-level exports here."""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.metrics import roc_auc_score

PICKS = {"primary": "primary", "common": "common", **{f"m{i}": f"top{i}" for i in range(1, 6)}}
RV_MODELS = ("m1", "m3", "m4", "m5")
EVENTS = ("whiff", "strike", "bb", "run_event")
FOCUS = ("페덱", "우규민", "원태인", "고영표")
RARE = 0.05


def _mean(x):
    return float(np.mean(x)) if len(x) else None


def _pct(x):
    return 100 * float(np.mean(x)) if len(x) else None


def _count(x):
    return int(np.count_nonzero(x))


def _cluster_ci(effect, influence, groups):
    """Cluster sandwich for a scalar statistic. Influence values include the divisor."""
    _, inverse = np.unique(groups, return_inverse=True)
    scores = np.bincount(inverse, weights=influence)
    g = len(scores)
    empty = dict(lo=None, hi=None, se=None, p=None, clusters=g)
    if g < 2 or effect is None:
        return empty
    se = np.sqrt((scores @ scores) * g / (g - 1))
    if not np.isfinite(se) or se < 1e-14:
        return empty
    half = stats.t.ppf(.975, g - 1) * se
    return dict(lo=float(effect - half), hi=float(effect + half), se=float(se),
                p=float(2 * stats.t.sf(abs(effect / se), g - 1)), clusters=g)


def _interval(x, games):
    mean = _mean(x)
    return _cluster_ci(mean, (x - mean) / len(x) if len(x) else np.empty(0), games)


def _prefix(prefix, row):
    return {prefix + k: v for k, v in row.items()}


def _contrast(rv, match, game, pa):
    """Observed outcomes only, with an independent cluster calculation for PA and game."""
    hit, other = rv[match], rv[~match]
    diff = _mean(other) - _mean(hit) if len(other) and len(hit) else None
    # Require at least two clusters on either side of the contrast.
    score = np.zeros(len(rv))
    if diff is not None:
        score[match] = -(hit - hit.mean()) / len(hit)
        score[~match] = (other - other.mean()) / len(other)

    def ci(group):
        enough = min(len(np.unique(group[match])), len(np.unique(group[~match]))) >= 2
        return _cluster_ci(diff if enough else None, score, group)

    return dict(n=len(rv), data_n=len(hit), intuition_n=len(other), data_pct=_pct(match),
                data_rv=_mean(hit), intuition_rv=_mean(other), diff_rv=diff,
                **ci(game), **_prefix("pa_", ci(pa)))


def _error(pred, obs):
    err = pred - obs
    good = np.isfinite(err)
    err = err[good]
    return dict(rmse=float(np.sqrt(np.mean(err ** 2))) if len(err) else None,
                mae=_mean(np.abs(err)), bias=_mean(err), rv_n=len(err))


def _calibration(tag, pred, y, game, bins, common):
    """Ten fixed-width reliability bins. For M2, compare top-class confidence to accuracy."""
    ok = np.isfinite(pred) & np.isfinite(y)
    pred, y, game = pred[ok], y[ok], game[ok]
    if not (np.all((pred >= 0) & (pred <= 1)) and np.isin(y, [0, 1]).all()):
        raise ValueError(f"Invalid event probability or label: {tag}")
    error = pred - y
    b = np.minimum(9, (10 * pred).astype(int))
    ece = 0.
    for k in np.unique(b):
        keep = b == k
        ece += abs(error[keep].sum())
        bins.append(dict(**tag, lo=int(k)/10, hi=(int(k)+1)/10, n=_count(keep),
                         observed_pct=_pct(y[keep]), predicted_pct=_pct(pred[keep])))
    clipped = np.clip(pred, 1e-12, 1 - 1e-12)
    loss = -np.where(y > 0, np.log(clipped), np.log1p(-clipped))
    return dict(**tag, n=len(y), missing=int(common-len(y)), positive=int(y.sum()),
                observed_pct=_pct(y), predicted_pct=_pct(pred), brier=_mean(error**2),
                logloss=_mean(loss), auc=float(roc_auc_score(y, pred)) if len(np.unique(y)) == 2 else None,
                ece=float(ece/len(y)) if len(y) else None, calibration_bias=_mean(error),
                **_prefix("bias_", _interval(error, game)))


def _contexts(d):
    a, b, c = (d[col].to_numpy() == 1 for col in ("on_1b", "on_2b", "on_3b"))
    n = a.astype(int) + b + c
    late = (d.inning >= 7) & (d.score_diff_pitching_team.abs() <= 2)
    return [
        ("empty", "주자 없음", n == 0),
        ("first", "1루 주자 포함", a), ("second", "2루 주자 포함", b), ("third", "3루 주자 포함", c),
        ("first_only", "1루 단독", a & (n == 1)), ("second_only", "2루 단독", b & (n == 1)),
        ("third_only", "3루 단독", c & (n == 1)), ("risp", "득점권", b | c),
        ("multiple", "복수 주자", n >= 2), ("loaded", "만루", n == 3),
        ("late_close", "7회 이후 2점차 이내", late.to_numpy()),
    ]


def _values(rv, old):
    ok = np.isfinite(rv) & np.isfinite(old)
    y, x = rv[ok], old[ok]
    r = float(np.corrcoef(y, x)[0, 1]) if len(x) and x.std() > 0 and y.std() > 0 else None
    return dict(paired_n=len(x), mean_rv6=_mean(y), mean_old_rv=_mean(x),
                delta_rv=_mean(y-x), mean_abs_delta=_mean(np.abs(y-x)), corr=r,
                sign_flip_pct=_pct(x*y < 0))


def _paired_test(group, model, reference, score, loss, ref_loss, game, pa):
    keep = np.isfinite(loss) & np.isfinite(ref_loss)
    diff = loss[keep] - ref_loss[keep]
    return dict(group=group, model=model, reference=reference, score=score, n=len(diff),
                loss=_mean(loss[keep]), ref_loss=_mean(ref_loss[keep]), difference=_mean(diff),
                **_interval(diff, game[keep]), **_prefix("pa_", _interval(diff, pa[keep])))


def compare(d, c, docs):
    """Inputs are already-scored pitches and ex-ante candidates. Align exclusively by ID."""
    n = len(d)
    keys = pd.Index(d.raw_record_id)
    if not keys.is_unique or keys.hasnans:
        raise ValueError("Pitch IDs must be complete and unique")
    parent = keys.get_indexer(c.raw_record_id)
    if np.any(parent < 0):
        raise ValueError("Candidate without pitch")
    codes, names = pd.factorize(c.code)
    if (codes < 0).any() or c.duplicated(["raw_record_id", "code"]).any():
        raise ValueError("Missing or duplicate candidate")
    code_count = len(names)
    k = np.bincount(parent, minlength=n)

    def positions(col):
        flag = c[col].fillna(False).astype(bool).to_numpy()
        pos = np.full(n, -1, dtype=np.int64)
        pos[parent[flag]] = np.flatnonzero(flag)
        if _count(pos >= 0) != _count(flag):
            raise ValueError(f"Multiple {col} candidates on one pitch")
        return pos

    def values(col, pos):
        a = c[col].to_numpy(dtype=float, na_value=np.nan)
        return np.where(pos >= 0, a[pos], np.nan)

    actual = positions("actual")
    picks = {model: positions(flag) for model, flag in PICKS.items()}
    known = actual >= 0
    if not np.array_equal(names.take(codes[actual[known]]).to_numpy(), d.pitch_type_code.to_numpy()[known]):
        raise ValueError("Actual candidate disagrees with pitch record")
    ks = d.dataset.eq("KS2026").to_numpy()
    reg = d.dataset.eq("REG2026").to_numpy()
    groups = dict(league=reg, ks_pitchers=reg & d.pitcher_id.isin(d.loc[ks, "pitcher_id"]).to_numpy(), ks=ks)
    game = pd.factorize(d.game_id)[0]
    pa = pd.factorize(pd.MultiIndex.from_frame(d[["game_id", "pa_id"]]))[0]
    if (game < 0).any() or d.pa_id.isna().any():
        raise ValueError("Missing game or plate appearance")
    rv = d.rv6.to_numpy(dtype=float, na_value=np.nan)
    old = d.pitch_rv.to_numpy(dtype=float, na_value=np.nan)
    valid = d.valid.fillna(False).astype(bool).to_numpy() & np.isfinite(rv)
    eligible = valid & known
    y = {key: d[col].to_numpy(dtype=float, na_value=np.nan) for key, col in
         dict(whiff="is_whiff", strike="is_strike_gained", bb="bb", run_event="run_event",
              steal="steal", wp="wp", dp="dp").items()}
    use = c.use.to_numpy(dtype=float, na_value=np.nan)
    prob = c.prob.to_numpy(dtype=float, na_value=np.nan)
    total_prob = np.bincount(parent, weights=prob, minlength=n)
    prob_ok = np.isclose(total_prob, 1., atol=1e-5) & (k > 0)
    if ((prob < 0) | (prob > 1)).any():
        raise ValueError("Selection probabilities outside [0,1]")
    sum_sq = np.bincount(parent, weights=prob**2, minlength=n)
    available = {m: eligible & (picks[m] >= 0) for m in picks}
    available["m2"] &= prob_ok
    estimates = {m: values(m, actual) for m in RV_MODELS}
    for m in RV_MODELS:
        available[m] &= np.isfinite(estimates[m]) & np.isfinite(values(m, picks[m]))
    matched = {m: (pick == actual) & known for m, pick in picks.items()}
    alt = c.alt.fillna(False).astype(bool).to_numpy()
    alt_count = np.bincount(parent[alt], minlength=n)
    if not alt[picks["m5"][available["m5"]]].all():
        raise ValueError("M5 winner missing from alternatives")
    situations = _contexts(d)
    state = {key: d[key].to_numpy(dtype=float, na_value=np.nan)
             for key in ("remaining_runs", "re_before", "re24_before")}
    players = [(str(pid), str(name), d.pitcher_id.eq(pid).to_numpy())
               for pid, name in d.loc[ks & d.pitcher_name.isin(FOCUS), ["pitcher_id", "pitcher_name"]]
               .drop_duplicates().itertuples(index=False, name=None)]
    out = {name: [] for name in (
        "metrics", "events", "calibration", "choices", "transitions", "contexts", "pitchers",
        "frequency", "alternatives", "coverage", "monthly", "targets", "tests", "selection",
        "policy", "legacy_transitions", "support",
    )}

    def choice(index, hit):
        row = _contrast(rv[index], hit, game[index], pa[index])
        paired = np.isfinite(old[index])
        x, match = old[index][paired], hit[paired]
        row.update(old_n=len(x), old_data_rv=_mean(x[match]), old_intuition_rv=_mean(x[~match]),
                   old_diff_rv=float(x[~match].mean() - x[match].mean()) if match.any() and (~match).any() else None)
        return row

    def target(group, key, label, mask):
        # Expected runs remaining in this half-inning use a different target from one-pitch RV.
        ix = np.flatnonzero(mask & valid)
        j = ix[np.isfinite(old[ix])]
        re = state["re_before"][ix]
        re24 = state["re24_before"][ix]
        runs = state["remaining_runs"][ix]
        paired = np.isfinite(re) & np.isfinite(re24) & np.isfinite(runs)
        err = re[paired]-runs[paired]
        err24 = re24[paired]-runs[paired]
        row = dict(group=group, key=key, label=label, total=_count(mask), n=len(ix),
                   games=len(np.unique(game[ix])), **_values(rv[ix], old[ix]),
                   **_prefix("delta_", _interval(rv[j]-old[j], game[j])),
                   re_n=_count(paired), mean_remaining_runs=_mean(runs[paired]),
                   mean_re=_mean(re[paired]), mean_re24=_mean(re24[paired]))
        for prefix, pred in (("re_",re), ("re24_",re24)):
            metrics = _error(pred[paired], runs[paired])
            metrics.pop("rv_n")
            row.update(_prefix(prefix, metrics))
        row.update(**_prefix("re_mse_delta_", _interval(err**2-err24**2, game[ix[paired]])),
                   re_mse_delta=_mean(err**2-err24**2))
        for event, obs in y.items():
            z = obs[ix]
            finite = z[np.isfinite(z)]
            row.update({event+"_n": len(finite), event+"_count": int(finite.sum()), event+"_pct": _pct(finite)})
        out["targets"].append(row)

    def frequency(group, m, ix, pid="", name=""):
        actual_n = np.bincount(codes[actual[ix]], minlength=code_count)
        rec_n = np.bincount(codes[picks[m][ix]], minlength=code_count)
        total = len(ix)
        for code, nr, na in zip(names, rec_n, actual_n):
            if nr + na:
                out["frequency"].append(dict(group=group, model=m, pitcher_id=pid, pitcher_name=name,
                    code=str(code), n=total, actual=int(na), rec=int(nr), actual_pct=100*float(na)/total,
                    rec_pct=100*float(nr)/total, gap_pp=100*float(nr-na)/total))

    def summary(group, m, mask):
        ix = np.flatnonzero(mask & available[m])
        a, b = actual[ix], picks[m][ix]
        hit = a == b
        historical = np.isfinite(use[a]) & np.isfinite(use[b])
        rare_rec, rare_actual = use[b[historical]] < RARE, use[a[historical]] < RARE
        gap = (rare_rec.astype(float)-rare_actual) * 100
        supported = prob_ok[ix]
        low = prob[b[supported]] < RARE
        row = dict(group=group, model=m, total=_count(mask), n=len(ix), games=len(np.unique(game[ix])),
                   hit=_count(hit), hit_pct=_pct(hit), rare_n=_count(historical),
                   rare_rec=_count(rare_rec), rare_actual=_count(rare_actual),
                   rare_rec_pct=_pct(rare_rec), rare_actual_pct=_pct(rare_actual),
                   rare_gap_pp=_mean(gap), prob_n=_count(supported), low_prob_pct=_pct(low),
                   rec_prob_pct=_pct(prob[b[supported]]), **_values(rv[ix], old[ix]))
        if m in RV_MODELS:
            row.update(_error(estimates[m][ix], rv[ix]))
        else:
            row.update(rv_n=0, rmse=None, mae=None, bias=None)
        return row, ix, gap, game[ix[historical]]

    def transition(group, m, ix, historic=False):
        before = legacy[ix] if historic else matched["m1"][ix]
        after = matched[m][ix]
        subset = {"both_data": before & after, "to_data": ~before & after,
                  "to_intuition": before & ~after, "both_intuition": ~before & ~after}
        changed = before != after
        rec_changed = (d.legacy.to_numpy()[ix] != names.take(codes[picks[m][ix]]).to_numpy()
                       if historic else picks["m1"][ix] != picks[m][ix])
        row = dict(group=group, model=m, n=len(ix), changed=_count(changed), changed_pct=_pct(changed),
                   rec_changed=_count(rec_changed), rec_changed_pct=_pct(rec_changed),
                   shift_pp=_mean(100*(after.astype(float) - before)),
                   **_prefix("m1_", choice(ix, before)), **_prefix("new_", choice(ix, after)))
        for key, flag in subset.items():
            row[key] = _count(flag)
            row[key+"_rv"] = _mean(rv[ix[flag]])
        out["legacy_transitions" if historic else "transitions"].append(row)

    def support(group, m, ix):
        # Evaluate overlap at the recommended action, without substituting an unobserved outcome.
        chosen = picks[m][ix]
        for key, selected in (
            ("low", prob_ok[ix] & (prob[chosen] < RARE)),
            ("supported", prob_ok[ix] & (prob[chosen] >= RARE)),
            ("unknown", ~prob_ok[ix]),
        ):
            subset = ix[selected]
            hit = matched[m][subset]
            same = subset[hit]
            others = subset[~hit]
            out["support"].append(dict(group=group, model=m, key=key, n=len(subset),
                games=len(np.unique(game[subset])), hit=len(same), hit_pct=_pct(hit),
                matched_rv=_mean(rv[same]), other_rv=_mean(rv[others]),
                **_prefix("matched_", _interval(rv[same], game[same])),
                **_prefix("other_", _interval(rv[others], game[others]))))

    def alternatives(group, ix):
        top = matched["m5"][ix]
        inside = alt[actual[ix]]
        second = inside & ~top
        outside = ~inside
        row = dict(group=group, n=len(ix), mean_size=_mean(alt_count[ix]), hit=_count(inside),
                   hit_pct=_pct(inside), multi_pct=_pct(alt_count[ix] > 1),
                   candidates=int(k[ix].sum()), included_candidates=int(alt_count[ix].sum()),
                   mean_share_pct=_pct(alt_count[ix] / k[ix]), **_prefix("set_",choice(ix,inside)))
        for label, flag in (("top",top), ("other",second), ("outside",outside)):
            sub = ix[flag]
            row[label+"_n"] = len(sub)
            row[label+"_rv"] = _mean(rv[sub])
            row[label+"_old_rv"] = _mean(old[sub][np.isfinite(old[sub])])
            row.update(_prefix(label+"_", _interval(rv[sub], game[sub])))
        out["alternatives"].append(row)

    def policy(group, ix):
        ix = ix[raw5[ix] >= 0]
        a, raw, chosen = actual[ix], raw5[ix], picks["m5"][ix]
        changed = raw != chosen
        prior = np.isfinite(use[raw]) & np.isfinite(use[chosen])
        away = changed & (raw == a)
        toward = changed & (chosen == a)
        out["policy"].append(dict(group=group, n=len(ix), changed=_count(changed), changed_pct=_pct(changed),
            raw_hit_pct=_pct(raw == a), hit_pct=_pct(chosen == a), raw_rare_pct=_pct(use[raw[prior]] < RARE),
            rare_rec_pct=_pct(use[chosen[prior]] < RARE), rare_n=_count(prior),
            raw_prob_pct=_pct(prob[raw[prob_ok[ix]]]), rec_prob_pct=_pct(prob[chosen[prob_ok[ix]]]),
            to_data=_count(toward), to_intuition=_count(away),
            to_data_rv=_mean(rv[ix[toward]]), to_intuition_rv=_mean(rv[ix[away]]),
            **_prefix("raw_", choice(ix, raw == a))))

    def selection(group, ix):
        # Model 2 is a distribution across ex-ante candidates, not an RV forecast.
        hit = matched["m2"][ix].astype(float)
        tag = dict(group=group, model="m2", event="top1")
        row = _calibration(tag, prob[picks["m2"][ix]], hit, game[ix], out["calibration"], len(ix))
        p_actual = prob[actual[ix]]
        out["selection"].append(dict(group=group, n=len(ix), logloss=_mean(-np.log(np.clip(p_actual,1e-12,1.))),
            brier=_mean(sum_sq[ix] - 2*p_actual + 1), zero_actual=_count(p_actual == 0),
            ece=row["ece"], observed_pct=row["observed_pct"], predicted_pct=row["predicted_pct"],
            top1_brier=row["brier"]))

    def score_events(group, m, ix, row):
        for event in EVENTS:
            pred = event_preds[m,event][ix]
            obs = y[event][ix]
            tag = dict(group=group, model=m, event=event)
            result = _calibration(tag, pred, obs, game[ix], out["calibration"], len(ix))
            out["events"].append(result)
            row[event+"_auc"] = result["auc"]

    def tests(group, group_mask):
        for reference, m in (("m1","m3"),("m1","m4"),("m1","m5"),
                             ("m3","m4"),("m3","m5"),("m4","m5")):
            ix = np.flatnonzero(group_mask & available[m] & available[reference])
            err, ref_err = (estimates[x][ix] - rv[ix] for x in (m, reference))
            for score, fn in (("rv_mse",np.square),("rv_mae",np.abs)):
                out["tests"].append(_paired_test(group, m, reference, score,
                    fn(err), fn(ref_err), game[ix], pa[ix]))
            if reference == "m1":
                continue
            for event in EVENTS:
                e, ref = (event_preds[x,event][ix] - y[event][ix] for x in (m, reference))
                out["tests"].append(_paired_test(group,m,reference,"brier_"+event,
                    e**2,ref**2,game[ix],pa[ix]))

    raw5 = positions("raw5")
    event_preds = {(m, event): values(m + "_" + event, actual)
                   for m in ("m3","m4","m5") for event in EVENTS}
    all_models = np.logical_and.reduce(list(available.values()))
    legacy = d.legacy.eq(d.pitch_type_code).fillna(False).astype(bool).to_numpy()
    legacy_known = d.legacy.notna().to_numpy()
    situ = values("situ", actual)
    limited = c.limited.fillna(False).astype(bool).to_numpy() if "limited" in c else None
    fold_masks = {str(f): d.fold.eq(f).to_numpy() for f in d.loc[reg, "fold"].unique()}
    for group, mask in groups.items():
        valid_group = mask & valid
        common = np.flatnonzero(mask & all_models)
        no_actual = valid_group & ~known
        missing = d.pitch_type_code.isna().to_numpy()
        out["coverage"].append(dict(group=group, total=_count(mask), valid=_count(valid_group),
            invalid=_count(mask & ~valid), n=_count(mask & eligible), missing_actual=_count(no_actual),
            unknown=_count(no_actual & missing), no_candidates=_count(no_actual & ~missing & (k == 0)),
            outside=_count(no_actual & ~missing & (k > 0)), single=_count(mask & eligible & (k == 1)),
            m1_missing=_count(mask & eligible & ~available["m1"]),
            m2_prob_missing=_count(mask & eligible & ~prob_ok),
            missing_use=_count(mask & eligible & ~np.isfinite(values("use", actual))),
            missing_situ=_count(mask & eligible & ~np.isfinite(situ)),
            m5_missing=_count(mask & eligible & ~available["m5"]),
            m5_extra=_count(mask & available["m5"] & ~available["m1"]),
            common_n=len(common)))
        target(group, "all", "전체", mask)
        for key, label, cond in situations:
            target(group, key, label, mask & cond)
        for m in PICKS:
            row, ix, gap, gap_game = summary(group, m, mask)
            row.update(common_n=len(common), common_hit_pct=_pct(matched[m][common]),
                       common_rmse=_error(estimates[m][common],rv[common])["rmse"] if m in RV_MODELS else None,
                       **_prefix("hit_", _interval(100. * matched[m][ix], game[ix])),
                       **_prefix("rare_gap_", _interval(gap, gap_game)))
            if m == "m1":
                row.update(_prefix("old_", _error(estimates[m][ix],old[ix])))
            if m in RV_MODELS:
                out["choices"].append(dict(group=group, model=m, **choice(ix,matched[m][ix])))
                support(group, m, ix)
                if limited is not None:
                    row.update(limited_n=_count(limited[picks[m][ix]]), limited_pct=_pct(limited[picks[m][ix]]))
                if m != "m1":
                    transition(group, m, np.flatnonzero(mask & available["m1"] & available[m]))
                    if group == "ks":
                        transition(group, m, ix[legacy_known[ix]], historic=True)
                    score_events(group, m, ix, row)
            elif m == "m2":
                selection(group, ix)
            if m == "m5":
                alternatives(group, ix)
                policy(group, ix)
            out["metrics"].append(row)
            frequency(group,m,ix)
            for key, label, cond in situations:
                detail, *_ = summary(group, m, mask & cond)
                out["contexts"].append(dict(key=key, label=label, **detail))
            if group != "ks_pitchers":
                for pid, name, flag in players:
                    detail, subset, *_ = summary(group, m, mask & flag)
                    out["pitchers"].append(dict(pitcher_id=pid, pitcher_name=name, **detail))
                    frequency(group,m,subset,pid,name)
            if group != "ks":
                for fold, fold_mask in fold_masks.items():
                    month, *_ = summary(group, m, mask & fold_mask)
                    out["monthly"].append(dict(fold=fold, **month))
        tests(group, mask)

    # Frozen KS membership includes two out-of-set selections. Never insert these into ex-ante scores.
    old_ix = np.flatnonzero(ks & legacy_known)
    if len(old_ix) != 1592 or _count(legacy[old_ix]) != 390:
        raise ValueError("Legacy KS DATA/INTUITION baseline changed")
    kept = old_ix[valid[old_ix]]
    out["legacy_ks"] = dict(
        **_contrast(old[old_ix], legacy[old_ix], game[old_ix], pa[old_ix]),
        **_prefix("valid_",choice(kept,legacy[kept])))
    out["notes"] = [
        "정규 리그 안에 KS 출전 투수 집단이 포함된다. 월별 평가는 직전 월까지 학습한 모형을 사용한다. KS는 학습 미포함 연구 평가셋이다.",
        "전이를 확인하고 실제 구종이 후보에 있는 투구에서 각 모형의 추천이 있는 경우를 집계했다. 공통 표본은 일곱 방식 모두 평가 가능한 경우다.",
        "M1은 기존 후보, M2~M5는 과거 및 당일 직전까지 확인한 후보를 사용한다. 기존 KS 이분류는 사후 후보 2구까지 포함해 별도 보존했다.",
        "과거 사용률을 계산할 수 없는 신규 투수는 당일 직전까지의 최빈 구종을 주력·상황 최빈 기준으로 썼다. 희소 구종 비율은 과거 사용률이 확인된 투구에서 계산했다.",
        "주력·상황 최빈·M2의 구종 적중은 선택 예측을 평가한다. M2 로그손실·Brier는 후보 내 다중분류, ECE는 1위 신뢰도 기준이다. 최적 선택의 증거로 해석할 수 없다.",
        "반이닝 잔여 득점과 투구당 상황 RV는 목표가 다르다. 잔여 득점은 두 RE 값과 관측치가 모두 있는 경우를 비교했다. 투구당 오차는 실제 구종의 예측을 사용했다.",
        "M1의 예측은 구 RV 척도다. 공통 목표 오차는 신규 RV와 비교하고 원래 목표 오차도 병기했다. 타깃 정의 변경과 예측 성능 변화를 완전히 분리할 수 없다.",
        "모든 사건은 투구당 발생을 기준으로 한다. 스트라이크는 카운트에 반영되는 스트라이크로 인플레이 아웃과 2스트라이크 이후 일반 파울을 제외했다.",
        "ECE는 폭 0.1인 10구간의 표본 가중 절대 오차다. 로그손실은 10의 음의 12승으로 확률 하한을 뒀다.",
        "DATA는 해당 모형 1위 일치, INTUITION은 나머지다. 실제 RV 차이는 INTUITION에서 DATA를 뺀 값이며 음수는 투수에게 유리하다. 대안집합은 별도로 비교했다.",
        "월별 과거 사용률 5% 미만을 희소로 분류했다. 추천 구사확률 5% 미만은 비교 관측이 부족할 수 있다. 전이 누락과 후보 밖 제외도 선택 편향의 원인이다.",
        "짝지은 오차 차이는 뒤 모형에서 기준 모형을 뺀 값이다. 구간은 경기 및 타석별로 따로 산출한 군집 t 근사 95% 구간이다. KS는 5경기이고 여러 가설을 탐색하므로 해석에 주의한다.",
        "득점권은 2루 또는 3루 주자가 있을 때, 복수 주자는 만루 포함, 후반 접전은 7회부터 투구 직전 2점차 이내다. 상황별 표본이 겹친다.",
        "실제로 던지지 않은 구종의 성과는 관측할 수 없다. 추천이 바뀐 집단의 관측 RV 차이는 대안 전략으로 전환했을 때의 인과효과를 추정하지 않는다.",
    ]
    if docs is not None:
        for name, rows in out.items():
            if name != "notes":
                frame = pd.DataFrame(rows if isinstance(rows, list) else [rows])
                frame.round(9).to_csv(Path(docs)/f"V6_{name.upper()}.csv", index=False, encoding="utf-8-sig")
    return out
