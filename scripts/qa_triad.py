"""Independent deployment checks on the published three-way comparison."""
from pathlib import Path
import hashlib

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
RID, PID, G = "raw_record_id","pitcher_id","game_id"
PRED = ["pattern","pattern_no_catcher","pattern_with_catcher"]
GROUPS = ["O","P","I"]
FOLDS = [f"2026-{m:02d}" for m in range(6,11)]+["KS"]


def near(a,b,tol=2e-8):
    return bool(np.allclose(np.asarray(a,float),np.asarray(b,float),atol=tol,rtol=0,equal_nan=True))


def _published(check,strict_json):
    def get(key):
        name = f"static-data/triad_{key}.json"
        src = (ROOT/"web/public"/name).read_bytes()
        payload = strict_json(src)
        assert src==(ROOT/"web/dist"/name).read_bytes(),f"stale build {name}"
        return payload
    home,method,players = get("home"),get("method"),get("players")
    games = []
    counts = {}
    for game in range(1,6):
        response = get(f"game_{game}")
        pitches = response["pitches"]
        assert response["game"]==game and all(int(p["series_game"])==game for p in pitches)
        games.extend(pitches)
        counts[game] = len(pitches)
    ok = (len(games)==1592 and len({p[RID] for p in games})==1592
          and counts=={row["game"]:row["n"] for row in home["games"]} and len(home["arms"])==25)
    check("62_triad_static",ok,"8 strict JSON files, matching public and dist, games="+str(counts))
    return home,method,players,games


def _preselection(path,method,strict_json,check):
    fixed = strict_json((path/"selection.json").read_bytes())
    fit = strict_json((path/"fit.json").read_bytes())
    final = strict_json((path/"pattern.json").read_bytes())
    public = method["pattern"]
    same = (fixed["fit_sha256"]==hashlib.sha256((path/"fit.json").read_bytes()).hexdigest()
            and fixed["regular"]==final["regular"] and fixed["folds"]==final["folds"][:-1]
            and fixed["rule"]==final["rule"]==public["rule"]
            and fixed["winner"]==final["winner"]==public["winner"]
            and [x["fold"] for x in final["folds"]]==FOLDS and all(x["train_end"]<x["eval_start"] for x in final["folds"])
            and [x["fold"] for x in fit["folds"]]==["2026-04","2026-05",*FOLDS[:-1]])
    for scope in ("regular","ks"):
        tab = pd.DataFrame(final[scope]).set_index("stage",verify_integrity=True).sort_index()
        published = pd.DataFrame(public[scope]).set_index("stage",verify_integrity=True).sort_index()
        same &= tab.index.equals(published.index) and near(tab,published[tab.columns])
    table = pd.DataFrame(fixed["regular"]).set_index("stage",verify_integrity=True)
    ref = table.drop(["x1","x2"]).logloss.idxmin()
    proposed = table.loc[["x1","x2"]]
    successful = proposed[(proposed.hi<0)&(proposed.brier<table.loc[ref,"brier"])]
    winner = successful.logloss.idxmin() if len(successful) else ref
    leak = fit["leakage"]
    same &= (winner==fixed["winner"] and ref==fixed["reference"] and fixed["leakage"]==leak
             and leak["games"]==leak["pitches"]==123 and leak["candidates"]==658
             and max(abs(leak[k]) for k in ("max_feature_change","max_change","masked_catcher_x1"))<1e-12
             and leak["masked_catcher_x2"]>0 and len(fit["features"])==len(fit["final"]["x2"])
             and fit["nc"]==len(fit["final"]["x1"]))
    check("63_triad_regular_selection",bool(same),f"reference={ref}, winner={winner}, probes={leak['pitches']}")
    return final


def _replay(path,meta,check):
    parts = []
    probability = archive = True
    total = 0
    for info in meta["folds"]:
        f = info["fold"]
        hist = ROOT/"data/processed/v7/strategy_01"
        fields = [RID,G,PID,"catcher_id","batter_id","game_pitch_seq","series_game","pa_id","code","valid",
                  "rv6","is_swing","whiff","strike","ball","pa_end","bb","k","game_date","pa_outcome_category","sf"]
        d = pd.read_parquet(hist/f"{f}_pitches.parquet",columns=fields)
        d["fold"] = f
        keys = [RID,"code","actual","use","n","cell_n","limited","score","top5","m5","alt","lo","hi"]
        c = pd.read_parquet(hist/f"{f}_candidates.parquet",columns=keys+["support","b8"])
        old = pd.read_parquet(ROOT/f"data/processed/v6/{f}_candidates.parquet",columns=keys)
        p = pd.read_parquet(path/f"{f}.parquet")
        digest = hashlib.sha256("\n".join(c[RID].astype(str)+"|"+c.code.astype(str)).encode()).hexdigest()
        archive &= (p.index.equals(c.index) and old.equals(c[keys]) and len(c)==info["candidates"]
                    and digest==info["key_sha256"] and d[RID].is_unique and len(d)==info["total"]
                    and info["train_end"]<d.game_date.min() and not c.duplicated([RID,"code"]).any())
        total += len(c)
        ix = pd.Index(d[RID]).get_indexer(c[RID])
        assert ix.min()>=0 and (np.diff(ix)>=0).all()
        c[PRED] = p[PRED]
        probability &= (set(p)==set(PRED) and p.dtypes.eq("float64").all()
                        and (p>0).all().all() and (p<=1).all().all()
                        and near(p.groupby(ix,sort=False).sum(),1.,1e-12))
        if meta["winner"] in ("x1","x2"):
            probability &= p.pattern.equals(p[PRED[1 if meta["winner"]=="x1" else 2]])
        chosen = c.code.to_numpy()==d.code.to_numpy()[ix]
        archive &= np.array_equal(chosen,c.actual)
        c["eligible"] = ~c.limited | c.limited.groupby(ix).transform("all")
        c["rank"] = c.score.where(c.eligible).groupby(ix).rank("first")
        c["rv_rank"] = c.m5.groupby(ix).rank("first")
        c["pattern_rank"] = c.pattern.groupby(ix).rank("first",ascending=False)
        archive &= np.array_equal(c["rank"].eq(1),c.top5)
        d = d.set_index(RID,verify_integrity=True)
        actual = c.loc[chosen].set_index(RID,verify_integrity=True)
        opt = c.loc[c["rank"].eq(1)].set_index(RID,verify_integrity=True)
        top = c.loc[c.pattern_rank.eq(1)].set_index(RID,verify_integrity=True)
        d["opt"],d["pred"] = opt.code,top.code
        d["expected"] = actual.m5
        d["adj_rank"] = actual["rank"]
        d["rv_gap"] = actual.m5-opt.m5
        d["prob_gap"] = top.pattern-actual.pattern
        d["best_gap"] = actual.m5-c.groupby(RID).m5.min()
        d["top_prob"] = top.pattern
        d["brier"] = 1.+c.pattern.pow(2).groupby(c[RID]).sum()-2.*actual.pattern
        for k in [*PRED,"pattern_rank","rv_rank","alt","support","eligible","n","cell_n"]:
            d[k] = actual[k]
        measured = d.valid & d.index.isin(actual.index)
        hit_o,hit_p = d.code.eq(d.opt),d.code.eq(d.pred)
        d["group"] = pd.Series(np.where(hit_o,"O",np.where(hit_p,"P","I")),index=d.index).where(measured)
        d["cross"] = pd.Series(np.where(hit_o,np.where(hit_p,"both","opt"),np.where(hit_p,"pred","neither")),
                               index=d.index).where(measured)
        archive &= (measured.sum()==info["n"] and info["invalid"]+info["outside"]+info["empty"]==len(d)-measured.sum())
        parts.append(d)
    check("64_triad_pattern_probabilities",bool(probability),f"{total} candidate rows × 3 distributions")
    check("65_triad_folds_archive",bool(archive and total==732288),"v6 inputs, v7 candidate order and eligibility")
    return pd.concat(parts,verify_integrity=True),c


def _cases(games,eng,ks,c,check):
    pub = pd.DataFrame(games).set_index(RID,verify_integrity=True).reindex(ks.index)
    source = eng.df_ks.set_index(RID,verify_integrity=True).reindex(ks.index)
    ok = (len(ks)==1592 and ks.group.notna().all() and pub.reason.isna().all()
          and ks.code.eq(source.pitch_type_code).all() and ks.code.eq(pub.pitch_type_code).all())
    for k in ["code","opt","pred","cross","group"]:
        ok &= pub[k].eq(ks[k]).all()
    for k in [*PRED,"rv6","expected","rv_gap","prob_gap","best_gap","rv_rank","adj_rank","support","pa_end","is_swing"]:
        ok &= near(ks[k],pub[k])
    ok &= near(pub.is_whiff,ks.whiff) and near(pub.is_strike_gained,ks.strike)
    check("66_triad_ks_cross",bool(ok),f"KS actual choices, decisions and four-way splits, n={len(ks)}")
    visible = pd.DataFrame([{RID:p[RID],**r} for p in games for r in p["candidates"]])
    visible = visible.set_index([RID,"code"],verify_integrity=True).sort_index()
    original = c.set_index([RID,"code"],verify_integrity=True).sort_index()
    ranks = visible.index.equals(original.index) and len(visible)==9793
    for k in [*PRED,"rank","rv_rank","pattern_rank","score","top5","m5","use","n","cell_n","limited","alt",
              "actual","eligible","lo","hi"]:
        ranks &= near(visible[k],original[k])
    counts = visible.cell_n
    ranks &= (near(visible[PRED].groupby(level=0).sum(),1.) and visible.ess[counts==0].isna().all()
              and (visible.ess[counts>0]>=1-1e-8).all() and (visible.ess[counts>0]<=counts[counts>0]+1e-8).all())
    rare = visible["use"].lt(.05)
    ranks &= (visible["rank"].eq(1)&rare).sum()==(original.top5&original["use"].lt(.05)).sum()
    check("67_triad_candidates",bool(ranks),f"ranks, usage, ESS, intervals, n={len(visible)}")



def _outcomes(home,method,d,ks_mask,meta,check):
    scopes = {"league":~ks_mask,"ks":ks_mask,"roster":~ks_mask & d[PID].isin(d.loc[ks_mask,PID])}
    metrics = splits = checks = True
    for key,mask in scopes.items():
        cur = home["scopes"][key]
        frame = d[mask & d.group.notna()]
        n = len(frame)
        counts = [int(frame.group.eq(g).sum()) for g in GROUPS]
        cross = frame.cross.value_counts().to_dict()
        splits &= (cur["total"]==mask.sum() and cur["n"]==n and cur["counts"]==counts and cur["cross"]==cross
                   and sum(cur["invalid"].values())==len(d[mask])-n and cur["terminal"]==frame.pa_end.sum()
                   and sum(counts)==sum(cross.values())==n and counts[0]==cross.get("both",0)+cross.get("opt",0))
        pa = frame.groupby([G,"pa_id"]).size()
        weights = 1/frame.groupby([G,"pa_id"]).group.transform("size")
        splits &= cur["represented"]==len(pa) and near(cur["equal_pa"],
            [weights[frame.group.eq(g)].sum()/len(pa) for g in GROUPS])
        if key!="roster":
            result = next(x for x in meta["regular" if key=="league" else "ks"] if x["stage"]==meta["winner"])
            high = frame.top_prob.to_numpy()
            hit = frame.pred.eq(frame.code).to_numpy()
            bins = np.minimum((high*10).astype(int),9)
            ece = abs(np.bincount(bins,weights=high-hit)).sum()/n
            checks &= (n==result["n"] and near([result[k] for k in ["logloss","brier","top1_pct","top2_pct","ece"]],
                        [-np.log(frame.pattern).mean(),frame.brier.mean(),100*hit.mean(),100*frame.pattern_rank.le(2).mean(),ece]))
        for m in cur["metrics"]:
            r = frame.loc[frame.group.eq(m["group"])]
            end = r.loc[r.pa_end]
            hits = end.pa_outcome_category.map({"1B":1,"2B":2,"3B":3,"HR":4}).fillna(0)
            ab = end.pa_outcome_category.isin(["1B","2B","3B","HR","ERR","OUT","GDP","FC","SO"]).sum()
            free = end.pa_outcome_category.isin(["BB","IBB","HBP"]).sum()
            avg = hits.gt(0).sum()/ab
            ops = hits.sum()/ab+(hits.gt(0).sum()+free)/(ab+free+end.sf.sum())
            metrics &= (m["n"]==len(r) and m["swings"]==r.is_swing.sum() and m["pa"]==len(end) and m["ab"]==ab
                        and near([m[k] for k in ("whiff","whiff_swing","strike","ball","k","walk","rv","expected","residual","avg","ops")],
                         [r.whiff.mean(),r.whiff.sum()/r.is_swing.sum(),r.strike.mean(),r.ball.mean(),end.k.mean(),end.bb.mean(),
                          r.rv6.mean(),r.expected.mean(),(r.rv6-r.expected).mean(),avg,ops])
                        and all(m[k+"_lo"]<=m[k]<=m[k+"_hi"] for k in ("rv","expected","residual")))
        sensitivity = [r for r in method["sensitivity"] if r["scope"]==key]
        adjustment = [r for r in method["adjusted"] if r["scope"]==key]
        checks &= (len(sensitivity)>=7 and len(adjustment)>=15
                   and all(sum(x[k] for k in GROUPS)==x["n"]==n for x in sensitivity)
                   and all(x["lo"]<=x["diff"]<=x["hi"] and x["n"]==n for x in adjustment))
    splits &= home["scopes"]["league"]["n"]==138780 and home["scopes"]["ks"]["n"]==1592
    check("68_triad_partition",bool(splits),"league, KS roster, KS. Three classes, four intersections, PA weights")
    check("69_triad_denominators",bool(metrics),"swings, pitches, terminal plate appearances, observed and expected RV")
    check("70_triad_scoring",bool(checks),"log loss, Brier, top-1/2, ECE, sensitivity and adjusted contrasts")


def verify_triad(eng,check,strict_json,client):
    path = ROOT/"data/processed/triad/pattern"
    home,method,players,games = _published(check,strict_json)
    meta = _preselection(path,method,strict_json,check)
    d,c = _replay(path,meta,check)
    ks_mask = d.fold.eq("KS")
    ks = d.loc[ks_mask].sort_values(["series_game","game_pitch_seq"])
    _cases(games,eng,ks,c,check)
    _outcomes(home,method,d,ks_mask,meta,check)
    details = pd.DataFrame(players["pitches"]).set_index("id",verify_integrity=True)
    ok = (details.index.equals(ks.index) and details.group.eq(ks.group).all()
          and near(details.game,ks.series_game) and near(details.seq,ks.game_pitch_seq)
          and len(players["pitcher"])==25)
    for role in ("pitcher","catcher","batter"):
        key = role+"_id"
        ok &= {str(a["id"]) for a in players[role]}==set(ks[key].astype(str))
        for which,scope in [("ks",ks_mask),("reg",~ks_mask)]:
            partition = d.loc[scope & d.group.notna()].groupby([key,"group"]).size().unstack(fill_value=0)
            partition.index = partition.index.astype(str)
            for person in players[role]:
                item = person[which]
                sid = str(person["id"])
                counts = partition.loc[sid,GROUPS].tolist() if sid in partition.index else [0,0,0]
                ok &= item["n"]==sum(counts) and item["counts"]==counts
    check("71_triad_player_links",bool(ok),"pitcher, catcher and batter keys, all KS links and season splits")
    from qa_v72 import verify_v72
    verify_v72(d,c,check,strict_json)
