"""KS roster profiles. Regular-season output contains aggregates only.

All player, situation and pitch-type views use the same parent-supplied
eligibility and mutually exclusive O/P/I labels. No ranking is recomputed.
"""
from collections import Counter

import numpy as np
import pandas as pd
from scipy.stats import t as student

RID = "raw_record_id"
ROLES = ("pitcher", "catcher", "batter")
GROUPS = ("O", "P", "I")


def rounded(x):
    return round(float(x), 7) if np.isfinite(x) else None


def build_players(d, c):
    """Return profiles and an ordered, KS-only game-link index, safe for strict JSON."""
    d = d.reset_index(drop=True)
    if not d[RID].is_unique or c.duplicated([RID, "code"]).any():
        raise ValueError("Duplicate pitch or candidate")
    parent = pd.Index(d[RID]).get_indexer(c[RID])
    if (parent < 0).any():
        raise ValueError("Candidate has no pitch")
    ks = d.dataset.eq("KS2026").to_numpy()
    reg = d.dataset.eq("REG2026").to_numpy()
    if not (ks | reg).all():
        raise ValueError("Undefined sample")
    valid = d.group.isin(GROUPS).to_numpy()
    if d.group.notna().sum() != valid.sum():
        raise ValueError("Unexpected classification")
    log = d.loc[ks].sort_values(["series_game", "game_pitch_seq"])
    order = np.full(len(d), -1, dtype=int)
    order[log.index] = np.arange(len(log))
    games, game_ids = pd.factorize(d.game_id)
    critical = np.full(len(game_ids)+1, np.nan)
    critical[2:] = student.ppf(.975, np.arange(1,len(game_ids)))
    player = {r: d[r+"_id"].astype("string").fillna("").to_numpy(str) for r in ROLES}
    names = {r: dict(zip(player[r][log.index], log[r+"_name"])) for r in ROLES}
    # All group sums below refer to the same valid throws. Missing optional
    # estimates stay missing rather than being silently added as zero.
    codes = pd.Index(sorted(c.code.dropna().unique()))
    k = len(codes)
    code = codes.get_indexer(c.code)
    chosen = codes.get_indexer(d.code)
    opt = codes.get_indexer(d.opt)
    top = codes.get_indexer(d.pred)
    if min(code.min(), chosen[valid].min(initial=0), opt[valid].min(initial=0),
           top[valid].min(initial=0)) < 0:
        raise ValueError("Unknown pitch type in a classified pitch")
    actual = c.actual.fillna(False).astype(bool).to_numpy()
    idx = parent[actual]
    if len(np.unique(idx)) != len(idx) or not np.array_equal(chosen[idx], code[actual]):
        raise ValueError("Incorrect actual candidate")
    selected = np.full(len(d), -1, dtype=int)
    selected[idx] = np.flatnonzero(actual)
    if np.any(selected[valid] < 0):
        raise ValueError("Classified pitch outside the candidate set")
    prob = {}
    for key in ("pattern", "pattern_with_catcher", "pattern_no_catcher"):
        a = np.zeros((len(d),k), dtype=float)
        a[parent,code] = c[key].to_numpy(dtype=float,na_value=np.nan)
        ok = valid & np.isfinite(a).all(axis=1)
        if key=="pattern" and not np.array_equal(ok,valid):
            raise ValueError("Missing selected pattern probabilities")
        if (a[ok] < 0).any() or not np.allclose(a[ok].sum(axis=1), 1., atol=2e-5):
            raise ValueError("Invalid probability mass: "+key)
        prob[key] = a
    def num(key):
        return d[key].to_numpy(dtype=float,na_value=np.nan)
    values = {field:num(field) for field in ("rv6","expected","pattern","pattern_with_catcher",
               "pattern_no_catcher","is_swing","is_whiff","contact","strike","ball","foul",
               "called","inplay","hit","xbh","pa_end","k","bb")}
    if not np.isfinite(values["rv6"][valid]).all():
        raise ValueError("Missing RV for classified pitch")
    np.testing.assert_allclose(values["pattern"][valid],
        prob["pattern"][np.flatnonzero(valid),chosen[valid]],atol=2e-6)
    group = pd.Categorical(d.group, categories=GROUPS).codes
    if not np.array_equal(group[valid], np.select([chosen==opt,chosen==top],[0,1],default=2)[valid]):
        raise ValueError("Inconsistent O/P/I mapping")
    columns = [RID,"series_game","game_pitch_seq","inning","top_bot","count_before",
               "pitcher_name","catcher_name","batter_name","code","opt","pred","group"]
    details = log[columns].rename(columns={RID:"id","series_game":"game","game_pitch_seq":"seq",
        "top_bot":"half","count_before":"count","pitcher_name":"pitcher",
        "catcher_name":"catcher","batter_name":"batter"})
    details = details.astype(object).where(details.notna(),None)
    out = {"pitches":details.to_dict("records")}
    reason = d.reason.fillna("사유 미기록").to_numpy()

    def outcomes(ix, public, ci=False):
        n = len(ix)
        counts = np.bincount(group[ix],minlength=3).tolist()
        result = {"n":n, "counts":counts}
        if not n:
            return result
        def total(key):
            return values[key][ix].sum()
        def rate(key,den=n):
            if not den or (not public and den<5):
                return None
            return rounded(total(key)/den)
        # A response is computed on pitches, except for the two explicitly
        # swing-conditional rates. Terminal PA counts do not include auto IBB.
        if public or n>=5:
            sw = total("is_swing")
            result.update(rv=rate("rv6"), expected=rate("expected"), swing=rate("is_swing"),
                whiff=rate("is_whiff"), miss=rate("is_whiff",sw), contact=rate("contact",sw),
                strike=rate("strike"),ball=rate("ball"), swings=int(sw), foul=rate("foul"),
                called=rate("called"), inplay=int(total("inplay")), hits=int(total("hit")+total("xbh")),
                pa=int(total("pa_end")), k=int(total("k")), bb=int(total("bb")))
        result.update(pattern=rounded(total("pattern")/n),
            withC=rounded(total("pattern_with_catcher")/n), noC=rounded(total("pattern_no_catcher")/n),
            correct=int((chosen[ix]==top[ix]).sum()))
        if ci:
            which = games[ix]
            ng = len(np.unique(which))
            result["games"] = ng
            if ng>1 and (public or n>=5):
                y = values["rv6"][ix]
                s = np.bincount(which, weights=y-y.mean())
                hw = critical[ng]*np.sqrt(ng/(ng-1)*s.dot(s))/n
                result["ci"] = [rounded(y.mean()-hw),rounded(y.mean()+hw)]
        return result

    def summary(ix, public, mix=False, ci=False):
        sub = ix[valid[ix]]
        res = outcomes(sub, public, ci)
        res["total"] = len(ix)
        if public:
            res["refs"] = np.sort(order[sub]).tolist()
        if mix and len(sub):
            acc = {key:np.bincount(a[sub],minlength=k) for key,a in
                   (("actual",chosen),("opt",opt),("pred",top))}
            ps = {key:x[sub].sum(axis=0) for key,x in prob.items()}
            res["types"] = [
                dict(code=str(codes[i]), **{key:int(x[i]) for key,x in acc.items()},
                     mass=rounded(ps["pattern"][i]), withC=rounded(ps["pattern_with_catcher"][i]),
                     noC=rounded(ps["pattern_no_catcher"][i]))
                for i in np.flatnonzero((ps["pattern"]>0)|(acc["actual"]>0)|
                                         (acc["opt"]>0)|(acc["pred"]>0))]
            if not np.isclose(sum(x["mass"] for x in res["types"]),len(sub),atol=1e-5):
                raise ValueError("Player probability distribution is not normalized")
        return res

    first,second,third = (d["on_"+str(i)+"b"].eq(1).to_numpy() for i in (1,2,3))
    conditions = {
        "주자 없음":~(first|second|third), "1루 단독":first&~second&~third,
        "1루 점유 · 2사 미만":first&d.outs_before.lt(2).to_numpy(),
        "득점권":second|third, "만루":first&second&third, "후반 접전":d.late.eq(True).to_numpy(),
        "투수 유리":d.strikes.gt(d.balls).to_numpy(), "타자 유리":d.strikes.lt(d.balls).to_numpy(),
        "2스트라이크":d.strikes.eq(2).to_numpy(), "좌타자":d.batter_bats.eq("L").to_numpy(),
        "우타자":d.batter_bats.eq("R").to_numpy(),
    }
    if "high_hook" in d:
        conditions["교체 위험 상위"] = d.high_hook.eq(True).to_numpy()
    count = d.count_before.to_numpy()
    series = d.series_game.to_numpy(dtype=float,na_value=np.nan)
    exposures = {}
    for field,label in (("exp_pa","같은 타석"), ("prior_pa","이전 타석"), ("exp_game","투수 당일")):
        x = np.full(len(d),np.nan)
        x[idx] = c[field].to_numpy(dtype=float)[actual]
        bins = [(0,1,"첫 노출" if field=="exp_pa" else "0회"),
                (1,4 if field=="exp_game" else 2,"1~3회" if field=="exp_game" else "1회"),
                (4 if field=="exp_game" else 2,np.inf,"4회 이상" if field=="exp_game" else "2회 이상")]
        for lo,hi,text in bins:
            exposures[label+" · "+text] = (x>=lo)&(x<hi)
    p = values["pattern"]
    predictable = {"20% 미만":p<.2, "20~40% 미만":(p>=.2)&(p<.4),
                   "40~60% 미만":(p>=.4)&(p<.6), "60% 이상":p>=.6}

    def profile(role,pid,ix):
        post = ix[ks[ix]]
        before = ix[reg[ix]]
        team = d.fielding_team.iloc[post[0]]
        if role=="batter":
            teams = log.loc[log.game_id.eq(d.game_id.iloc[post[0]]),"fielding_team"].dropna().unique()
            team = next((t for t in teams if t!=team),None)
        name = names[role][pid]
        item = {"id":pid,"name":name,"team":team,
                "ks":summary(post,True,True,True),"reg":summary(before,False,True,True),"rows":[]}
        for key,subset in [("ks",post),("reg",before)]:
            item[key]["excluded"] = dict(Counter(reason[subset[~valid[subset]]]))
        def add(section,label,left,right, *, split=False, who=None, which=None):
            if not len(left) and not len(right):
                return
            row = dict(section=section,label=label,
                       ks=summary(left,True,split,section=="group"),
                       reg=summary(right,False,split,section=="group"))
            if who:
                row.update(otherId=who)
            if which:
                row.update(code=which)
            item["rows"].append(row)
        for j, label in enumerate(GROUPS):
            keep = group==j
            add("group",label,post[keep[post]],before[keep[before]])
        for game in sorted(set(series[post])):
            add("game",f"{game:.0f}차전",post[series[post]==game],before[:0],split=True)
        other = "catcher" if role=="pitcher" else "pitcher"
        for partner,n in Counter(player[other][post]).most_common():
            add("pair",names[other][partner],post[player[other][post]==partner],
                before[player[other][before]==partner],split=True,who=partner)
        for label,mask in conditions.items():
            if role=="batter" and label in ("좌타자","우타자"):
                continue
            add("context",label,post[mask[post]],before[mask[before]],split=True)
        for b in range(4):
            for s in range(3):
                label=f"{b}-{s}"
                add("count",label,post[count[post]==label],before[count[before]==label],split=True)
        if role=="batter":
            for j,code_name in enumerate(codes):
                left,right = post[chosen[post]==j],before[chosen[before]==j]
                add("response",str(code_name),left,right,which=str(code_name))
            for label,mask in exposures.items():
                add("exposure",label,post[mask[post]],before[mask[before]])
                for j,code_name in enumerate(codes):
                    left = post[mask[post] & (chosen[post]==j)]
                    right = before[mask[before] & (chosen[before]==j)]
                    add("exposure",label,left,right,which=str(code_name))
            for label,mask in predictable.items():
                add("prob",label,post[mask[post]],before[mask[before]])
        return item

    for role in ROLES:
        roster = Counter(player[role][log.index])
        out[role] = [profile(role,pid,np.flatnonzero(player[role]==pid)) for pid,_ in roster.most_common()]
        if sum(p["ks"]["n"] for p in out[role]) != int(valid[ks].sum()):
            raise ValueError("Missing KS player")
    return out
