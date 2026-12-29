"""7.2 KS roster profiles. Regular-season output contains aggregates only.

Three two-way experiments share the same pool of eligible pitches. The
four cross categories are kept as a separate diagnostic. No refitting.
"""
from collections import Counter

import numpy as np
import pandas as pd
from scipy.stats import t as student

RID = "raw_record_id"
ROLES = ("pitcher", "catcher", "batter")
CROSS = ("opt", "both", "pred", "neither")


def rounded(x):
    return round(float(x), 9) if np.isfinite(x) else None


def ratio(a, b):
    return rounded(a/b) if b else None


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
    valid = d.reason.isna().to_numpy()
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
               "called","is_in_play","pa_end","k","bb","sf","rv_rank","rv_gap",
               "pattern_rank","prob_gap")}
    if any(not np.isfinite(v[valid]).all() for v in values.values()):
        raise ValueError("Missing player outcome or forecast on eligible pitches")
    if (values["pattern"][valid] <= 0).any():
        raise ValueError("Nonpositive observed probability")
    values["surprise"] = num("surprise")
    np.testing.assert_allclose(values["surprise"][valid],
                               -np.log2(values["pattern"][valid]),atol=1e-8)
    pa = d.pa_outcome_category.where(d.pa_end.eq(True))
    bases = pa.map({"1B":1,"2B":2,"3B":3,"HR":4}).fillna(0).to_numpy()
    values.update(bases=bases, hits=bases>0, ab=pa.isin(
        ["1B","2B","3B","HR","ERR","OUT","GDP","FC","SO"]).to_numpy(),
        passes=pa.isin(["BB","IBB","HBP"]).to_numpy(),
        residual=values["rv6"]-values["expected"])
    np.testing.assert_allclose(values["pattern"][valid],
        prob["pattern"][np.flatnonzero(valid),chosen[valid]],atol=2e-6)
    o, p = valid & (chosen==opt), valid & (chosen==top)
    group = pd.Categorical(d.cross, categories=CROSS).codes
    if not np.array_equal(group, np.select(
            [o & ~p, o & p, p & ~o, valid], [0,1,2,3], default=-1)):
        raise ValueError("Incorrect four-way selection counts")
    model_masks = {"O":o, "NO":valid&~o, "P":p, "NP":valid&~p, "D":o|p, "I":group==3}
    for left,right in (("O","NO"),("P","NP"),("D","I")):
        if not np.array_equal(model_masks[left].astype(int)+model_masks[right],valid):
            raise ValueError("Experiment partition mismatch")
    same_top = valid & (opt==top)
    columns = [RID,"series_game","game_pitch_seq","inning","top_bot","count_before",
               "pitcher_name","catcher_name","batter_name","code","opt","pred","cross"]
    details = log[columns].rename(columns={RID:"id","series_game":"game","game_pitch_seq":"seq",
        "top_bot":"half","count_before":"count","pitcher_name":"pitcher",
        "catcher_name":"catcher","batter_name":"batter"})
    details = details.astype(object).where(details.notna(),None)
    out = {"pitches":details.to_dict("records"), "crossOrder":list(CROSS)}
    reason = d.reason.fillna("사유 미기록").to_numpy()

    def outcomes(ix, public, ci=False):
        n = len(ix)
        counts = np.bincount(group[ix],minlength=4).tolist()
        result = {"n":n, "counts":counts, "optHits":counts[0]+counts[1],
                  "correct":counts[1]+counts[2],"consensus":int(same_top[ix].sum())}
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
                called=rate("called"), inplay=int(total("is_in_play")), hits=int(total("hits")),
                pa=int(total("pa_end")), k=int(total("k")), bb=int(total("bb")))
            if ci:
                ab = int(total("ab"))
                passes = int(total("passes"))
                ob_den = ab+passes+int(total("sf"))
                ops = ((result["hits"]+passes)/ob_den + total("bases")/ab
                       if ab and ob_den and (public or ab>=5) else np.nan)
                result.update(rv100=rounded(100*total("rv6")/n),residual=rate("residual"),
                              inplayRate=rate("is_in_play"),ab=ab,avg=rate("hits",ab),
                              obp=ratio(result["hits"]+passes,ob_den) if public or ob_den>=5 else None,
                              obDen=ob_den, slg=rate("bases",ab),ops=rounded(ops), kRate=rate("k",result["pa"]),
                              bbRate=rate("bb",result["pa"]))
        result.update(pattern=rounded(total("pattern")/n),
            withC=rounded(total("pattern_with_catcher")/n), noC=rounded(total("pattern_no_catcher")/n))
        if ci:
            which = games[ix]
            ng = len(np.unique(which))
            result.update(games=ng,meanRank=rate("rv_rank"),meanGap=rate("rv_gap"),
                          patternRank=rate("pattern_rank"),probGap=rate("prob_gap"),
                          surprise=rate("surprise"))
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
            oh = np.bincount(chosen[sub[o[sub]]], minlength=k)
            ph = np.bincount(chosen[sub[p[sub]]], minlength=k)
            res["types"] = [
                dict(code=str(codes[i]), **{key:int(x[i]) for key,x in acc.items()},
                     optHits=int(oh[i]),predHits=int(ph[i]),
                     meanProb=rounded(ps["pattern"][i]/len(sub)),
                     optPrecision=ratio(oh[i],acc["opt"][i]),predPrecision=ratio(ph[i],acc["pred"][i]),
                     optRecall=ratio(oh[i],acc["actual"][i]),predRecall=ratio(ph[i],acc["actual"][i]),
                     mass=rounded(ps["pattern"][i]), withC=rounded(ps["pattern_with_catcher"][i]),
                     noC=rounded(ps["pattern_no_catcher"][i]))
                for i in np.flatnonzero((ps["pattern"]>0)|(acc["actual"]>0)|
                                         (acc["opt"]>0)|(acc["pred"]>0))]
            if not np.isclose(sum(x["mass"] for x in res["types"]),len(sub),atol=1e-5):
                raise ValueError("Player probability distribution is not normalized")
            if (oh.sum()!=res["optHits"] or ph.sum()!=res["correct"]
                    or any(v.sum()!=res["n"] for v in acc.values())):
                raise ValueError("Player pitch-type totals disagree with cross counts")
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
    prob_actual = values["pattern"]
    predictable = {"5% 미만":prob_actual<.05, "5~10% 미만":(prob_actual>=.05)&(prob_actual<.1),
                   "10~20% 미만":(prob_actual>=.1)&(prob_actual<.2), "20~40% 미만":(prob_actual>=.2)&(prob_actual<.4),
                   "40~60% 미만":(prob_actual>=.4)&(prob_actual<.6), "60% 이상":prob_actual>=.6}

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
            model = section in ("group", "cross")
            if not model and not len(left) and not len(right):
                return
            row = dict(section=section,label=label,
                       ks=summary(left,True,split,model),
                       reg=summary(right,False,split,model))
            if who:
                row.update(otherId=who)
            if which:
                row.update(code=which)
            item["rows"].append(row)
        for label, keep in model_masks.items():
            add("group",label,post[keep[post]],before[keep[before]])
        for j, label in enumerate(CROSS):
            keep = group==j
            add("cross",label,post[keep[post]],before[keep[before]])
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
