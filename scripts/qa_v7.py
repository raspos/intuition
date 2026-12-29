"""v7 deployment gates. Called from qa_verify.py after the v6 checks."""
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
RID, PID, PT = "raw_record_id", "pitcher_id", "pitch_type_code"
FOLDS = [f"2026-{m:02d}" for m in range(6,11)]+["KS"]
B = [f"b{i}" for i in range(1,9)]
S = [f"s{i}" for i in range(1,6)]
TRANSITIONS = ["stop8","ball8","strike8","foul8","other8"]
EVENTS = "strike favorable whiff k bb dp xbh score_run wp run_event steal".split()


def _close(x,y,tolerance=2e-7):
    return bool(np.allclose(x,y,atol=tolerance,rtol=0,equal_nan=True))


def _bundles(check,strict_json,client):
    root = ROOT/"data/processed/v7"
    rows = []
    equal = True
    for game in range(6):
        name = f"v7_game_{game}.json" if game else "v7_summary.json"
        path = f"/api/research/v7/game/{game}" if game else "/api/research/v7"
        response = client.get(path)
        response.raise_for_status()
        data = strict_json(response.content)
        equal &= bool(data)
        for folder in (root,ROOT/"web/public/static-data",ROOT/"web/dist/static-data"):
            equal &= data==strict_json((folder/name).read_bytes())
        if game:
            equal &= data["game"]==game and all(int(p["series_game"])==game for p in data["pitches"])
            rows.extend(data["pitches"])
        else:
            summary = data
    equal &= all(client.get("/api/research/v7/game/"+k).status_code==422 for k in ("0","6","abc"))
    check("51_v7_api_export_build",equal and summary["version"]=="7.0" and len(rows)==1592,
          f"API + strict JSON + public + dist, 5 games, {len(rows)} pitches")
    return summary,rows


def _ks(eng,rows,d,c,tables,check):
    games = pd.DataFrame(rows).set_index(RID,verify_integrity=True)
    source = eng.df_ks.set_index(RID,verify_integrity=True)
    ref = d.set_index(RID,verify_integrity=True).reindex(games.index)
    pub = pd.DataFrame([{RID:p[RID],**a} for p in rows for a in p["candidates"]])
    pub = pub.set_index([RID,"code"],verify_integrity=True).sort_index()
    saved = c.set_index([RID,"code"],verify_integrity=True).sort_index()
    ok = (len(games)==1592 and set(games.index)==set(source.index)
          and games[PT].eq(source[PT].reindex(games.index)).all()
          and games.legacy.eq(source.model_c_rec_code.reindex(games.index)).all()
          and games.legacy.eq(games[PT]).sum()==390 and _close(games.rv6,ref.rv6)
          and pub.index.equals(saved.index) and len(pub)==9793
          and set(B+S+TRANSITIONS+["support","eligible6","top5","top6","top8","m6","m8",
                  "lo6","hi6","lo8","hi8","pair_n8","follow8","next8","actual"])<=set(pub))
    for field in pub:
        if field=="follow8":
            ok &= pub[field].fillna("-").equals(saved[field].fillna("-"))
        else:
            ok &= _close(pub[field].to_numpy(float),saved[field].to_numpy(float),1e-8)
    check("52_v7_ks_archive_candidates",bool(ok),f"KS={len(games)}, candidates={len(pub)}, v3 DATA=390")
    ids = set(ref[PID].astype(str))
    cases = pd.DataFrame(tables["cases"]).set_index(RID,verify_integrity=True)
    strat = pd.DataFrame(tables["strategy"])
    actual = c[c.actual].set_index(RID).reindex(cases.index)
    ok = (len(ids)==25 and set(cases.index)==set(games.index) and set(cases[PID].astype(str))==ids
          and cases.code.eq(games[PT].reindex(cases.index)).all() and _close(cases.s5,actual.s5)
          and _close(cases.b8,actual.b8) and _close(cases.m6,actual.m6)
          and set(cases.category)<=set(["individual","combination","unexplained","insufficient"])
          and bool(tables["adaptation"]) and bool(tables["interaction"]))
    for key in ("M5","M6","M7","M8"):
        subset = strat.loc[strat.group.eq("ks") & strat.model.eq(key)]
        ok &= set(subset[PID].astype(str))-{"ALL"}==ids
    check("53_v7_player_and_casebook",bool(ok),f"pitchers={len(ids)}, KS cases={len(cases)}")


def _fold_checks(d,c):
    ix = pd.Index(d[RID]).get_indexer(c[RID])
    assert ix.min()>=0 and not c.duplicated([RID,"code"]).any()
    size = len(d)
    def total(a):
        return np.bincount(ix,weights=np.asarray(a,float),minlength=size)
    def values(k):
        return c[k].to_numpy(float)
    seen = total(np.ones(len(ix)))>0
    act = c.actual.to_numpy(bool)
    choice = not (total(act)>1).any() and np.array_equal(act,c.code.to_numpy()==d[PT].to_numpy()[ix])
    for k in B+S:
        a = values(k)
        choice &= (np.isfinite(a).all() and a.min()>=0 and a.max()<=1+1e-7
                   and _close(total(a)[seen],1.,2e-6))
        if k in B:
            choice &= bool((a>0).all())
    eligible = c.eligible6.to_numpy(bool)
    allowed = ~c.limited.to_numpy(bool)
    strategy = (np.array_equal(eligible,allowed|(total(allowed)[ix]==0))
                and _close(c.s3,c.top6) and _close(c.s2,c.b8)
                and np.array_equal(c.support,(c.b8>=.02)&(c.cell_n>=3)))
    habitual = c.use.fillna(c.today_n).to_numpy(float)
    strategy &= _close(c.s1,habitual/total(habitual)[ix])
    for k,score in [("top6","m6"),("top8","m8"),("s4","isolated"),("s5","m6")]:
        a = values(k)
        mu = values(score)
        best = np.full(size,np.inf)
        np.minimum.at(best,ix[eligible],mu[eligible])
        gap = mu-best[ix]
        margin = 0. if k.startswith("top") else .01
        active = a>0
        strategy &= (np.isfinite(mu).all() and _close(total(a)[seen],1.,2e-6)
                     and not (active & ~eligible).any() and (gap[active]<=margin+1e-7).all())
        if margin:
            # A float32 export may round a candidate exactly onto the boundary.
            strategy &= (not (eligible & ~active & (gap<margin-1e-7)).any()
                         and _close(a[active],1./total(active)[ix[active]]))
    probs = c[TRANSITIONS+["base8","end8","swing8","miss8","follow_prob8"]].to_numpy(float)
    tree = (np.isfinite(probs).all() and probs.min()>=0 and probs.max()<=1+1e-7
            and _close(probs[:,:5].sum(axis=1),1.) and (c.base8+c.stop8<=1+1e-7).all()
            and (c.end8<=c.stop8+1e-7).all() and (c.miss8<=c.swing8+1e-7).all()
            and (c.follow_n8<=c.pair_n8).all() and (c.pair_n8>=0).all()
            and _close(c.m8,values("m6")+values("next8"))
            and ((c.lo6<=c.m6)&(c.m6<=c.hi6)&(c.lo8<=c.m8)&(c.m8<=c.hi8)).all())
    # Compare the realized-action predictions and policies without retaining all
    # unselected candidates from 720 games in memory.
    subset = d[[RID,PID,"game_id","game_pitch_seq","pa_id","batter_id","pa_end","fold","valid","rv6",*EVENTS]].copy()
    keys = ["m4","m5","m6","m8","no_type","s5","top8",*B]+["m6_"+e for e in EVENTS]
    subset = subset.join(c.loc[act,[RID,*keys]].set_index(RID),on=RID,validate="1:1")
    subset["dm5"] = total(values("s5")*values("m6"))
    subset["dm8"] = total(values("top8")*values("m8"))
    for k in B:
        subset["sq_"+k] = total(values(k)**2)
    return bool(choice),bool(strategy),bool(tree),subset



def _assessment(d,summary,check):
    v = summary["validation"]
    rv = pd.DataFrame(v["rv"]).set_index(["group","model"],verify_integrity=True)
    scores = pd.DataFrame(v["selection"]).set_index(["group","stage"],verify_integrity=True)
    events = pd.DataFrame(v["events"]).set_index(["group","model","event"],verify_integrity=True)
    monthly = pd.DataFrame(v["monthly"]).set_index(["fold","model"],verify_integrity=True)
    d = d.sort_values(["game_id","game_pitch_seq"]).reset_index(drop=True)
    valid = d.valid.to_numpy(bool)
    known = valid & d.m6.notna().to_numpy()
    ks = d.fold.eq("KS").to_numpy()
    participants = d.loc[ks,PID].unique()
    scope = {"league":~ks,"ks":ks,"ks_pitchers":~ks & d[PID].isin(participants).to_numpy()}
    y = d.rv6.to_numpy(float)
    next_pitch = d.game_pitch_seq.shift(-1).eq(d.game_pitch_seq+1)
    for k in ("game_id","pa_id",PID,"batter_id"):
        next_pitch &= d[k].shift(-1).eq(d[k])
    cont = next_pitch.to_numpy() & ~d.pa_end.to_numpy(bool)
    y2 = np.where(cont,np.roll(y,-1),0.)
    acc = cal = True
    def errors(mask,model,row):
        if model=="m8":
            mask = mask & (~cont | np.roll(valid,-1))
        err = (d[model].to_numpy(float)-y-(y2 if model=="m8" else 0))[mask]
        return row.n==len(err) and _close([row.rmse,row.mae,row.bias],
            [np.sqrt(np.mean(err**2)),np.mean(abs(err)),err.mean()],1e-8)
    people = pd.DataFrame(v["players"])
    people["pitcher_id"]=people.pitcher_id.astype(str)
    players = people.set_index(["group","pitcher_id","model"],verify_integrity=True)
    individual = True
    for pid in participants:
        for name in ("ks","ks_pitchers"):
            mask = scope[name] & known & d[PID].eq(pid).to_numpy()
            for model in ["m4","m5","m6","m8","no_type"]:
                individual &= errors(mask,model,players.loc[(name,str(pid),model),:])
            row=players.loc[(name,str(pid),"b8"),:]
            individual &= row.n==mask.sum() and np.isclose(row.logloss,-np.log(d.b8.to_numpy(float)[mask]).mean())
    check("61_v7_pitcher_checks",bool(individual),f"{len(participants)} pitchers, regular + KS, RV, pairs, B8")
    for f in FOLDS[:-1]:
        acc &= errors(known & d.fold.eq(f).to_numpy(),"m6",monthly.loc[f,"m6"])
    for group,scope_mask in scope.items():
        used = scope_mask & known
        for model in ["m4","m5","m6","no_type","m8"]:
            acc &= errors(used,model,rv.loc[group,model])
        for k in B:
            row = scores.loc[group,k]
            prob = d[k].to_numpy(float)[used]
            brier = 1.+d["sq_"+k].to_numpy(float)[used]-2.*prob
            acc &= (row.n==used.sum() and row.total==scope_mask.sum()
                    and row.outside==row.total-row.n
                    and _close([row.logloss,row.brier],[-np.log(prob).mean(),brier.mean()],1e-8))
        for e in EVENTS:
            row = events.loc[group,"m6",e]
            p,z = d["m6_"+e].to_numpy(float)[used],d[e].to_numpy(float)[used]
            bins = np.minimum((p*10).astype(int),9)
            ece = abs(np.bincount(bins,weights=p-z)).sum()/len(p)
            cal &= (p.min()>=0 and p.max()<=1 and row.n==len(p)
                    and _close([row.ece,row.brier],[ece,np.mean((p-z)**2)],1e-8))
    check("58_v7_out_of_time",bool(acc),f"regular={sum(known&~ks)}, KS={sum(known&ks)}, B1–B8, RV and 2-pitch RV")
    check("59_v7_event_scores",bool(cal),f"{len(EVENTS)} outcomes × {len(scope)} cohorts, ECE + Brier")

    policy = summary["policy"]
    ope = pd.DataFrame(policy["overall"]).set_index(["strategy","cap"],verify_integrity=True)
    players = pd.DataFrame(policy["pitchers"])
    one = known & ~ks
    two = one & (~cont | np.roll(one,-1))
    w = d.s5.to_numpy(float)/d.b8.to_numpy(float)
    f = d.top8.to_numpy(float)/d.b8.to_numpy(float)
    joint = f*np.where(cont,np.roll(w,-1),1.)
    residual = y-d.m6.to_numpy(float)
    temporal = y+np.where(cont,np.roll(d.dm5,-1),0.)-d.m8.to_numpy(float)
    residual2 = np.where(cont,np.roll(residual,-1),0.)
    ok = (set(players[PID].astype(str))==set(map(str,participants)) and len(ope)==44
          and set(ope.group)=={"league"} and set(ope.games)=={d.loc[one,"game_id"].nunique()}
          and (ope.dr_lo<=ope.dr_hi).all() and (ope.ipw_lo<=ope.ipw_hi).all()
          and (ope.ess>0).all() and (ope.ess<=ope.n+1e-6).all()
          and ope.support_pct.between(0,100).all())
    for cap in ["none","5","10","20"]:
        limit = np.inf if cap=="none" else int(cap)
        ok &= _close(ope.loc["S2",cap].ipw,y[one].mean(),1e-8)
        for name,select,first,final in [("S5",one,w,w),("M8_S5",two,f,joint)]:
            a,b = np.minimum(first,limit),np.minimum(final,limit)
            if name=="S5":
                ipw,dr = a*y,d.dm5.to_numpy(float)+a*residual
            else:
                ipw = a*y+b*y2
                dr = d.dm8.to_numpy(float)+a*temporal+b*residual2
            row = ope.loc[name,cap]
            ess = b[select].sum()**2/np.sum(b[select]**2)
            raw = final[select].sum()**2/np.sum(final[select]**2)
            enough = (raw>=max(100,select.sum()*.1) and row.games>=10 and row.support_pct>=90
                      and .8<=first[select].mean()<=1.2 and .8<=final[select].mean()<=1.2)
            ok &= (row.n==select.sum() and enough==row.enough and _close([row.ess,row.raw_ess],[ess,raw],1e-5)
                   and _close([row.ipw,row.dr],[ipw[select].mean(),dr[select].mean()],1e-8))
    check("60_v7_regular_policy",bool(ok),f"n={one.sum()}, pairs={two.sum()}, {len(ope)} policies × caps, IPW/DR/ESS")


def verify_v7(eng,check,strict_json,client):
    summary,rows = _bundles(check,strict_json,client)
    root = ROOT/"data/processed/v7/strategy_01"
    base = ROOT/"data/processed/v6"
    old = strict_json((base/"folds.json").read_bytes())
    frozen = strict_json((root/"regular_validated.json").read_bytes())
    folds = summary["folds"]
    match = (len(old)==len(folds)==8 and [x["fold"] for x in folds]==["2026-04","2026-05",*FOLDS]
             and frozen["policies"]==summary["policy"]["overall"] and frozen["adopt"] is False)
    for key in ("rv","selection","events","monthly"):
        match &= frozen["validation"][key]==[x for x in summary["validation"][key] if x["group"]=="league"]
    choice = strategy = tree = True
    parts = []
    total = 0
    for meta,prior in zip(folds,old):
        f = meta["fold"]
        match &= (meta==strict_json((root/(f+"_info.json")).read_bytes())
                  and meta["train_end"]<meta["eval_start"]
                  and all(meta[k]==prior[k] for k in ["fold","train_end","eval_start","train_games",
                                                "train_n","eval_n","eval_games","candidates","invalid"]))
        if f not in FOLDS:
            continue
        d = pd.read_parquet(root/(f+"_pitches.parquet"))
        c = pd.read_parquet(root/(f+"_candidates.parquet"))
        old_c = pd.read_parquet(base/(f+"_candidates.parquet"))
        match &= (c[old_c.columns].equals(old_c) and len(c)==meta["candidates"] and len(d)==meta["eval_n"]
                  and d.fold.eq(f).all() and d.dataset.eq("KS2026" if f=="KS" else "REG2026").all()
                  and str(d.game_date.min())[:10]==meta["eval_start"] and 0<meta["stack_n"]<meta["train_n"])
        del old_c
        with np.load(root/(f+"_fit.npz"),allow_pickle=False) as fit:
            match &= (np.array_equal(fit["ends"],meta["dimensions"]) and len(fit["ends"])==8
                      and all(np.isfinite(fit[k]).all() for k in ("center","scale","coef","covariance")))
        if f=="KS":
            _ks(eng,rows,d,c,summary["tables"],check)
        a,b,t,part = _fold_checks(d,c)
        parts.append(part)
        choice &= a
        strategy &= b
        tree &= t
        total += len(c)
        del c,d
    d = pd.concat(parts,ignore_index=True)
    match &= d[RID].is_unique and folds[-1]["train_games"]==720
    check("54_v7_frozen_folds",bool(match),"5 OOF + KS, historical cutoffs, v6 archive, pre-KS estimates")
    check("55_v7_candidate_probabilities",choice,f"B1–B8 + S1–S5, {total} candidates")
    check("56_v7_policy_mass",strategy,"S1–S5 definitions, eligibility, support and M6/M8 ranks")
    check("57_v7_two_pitch_tree",tree,"M8 transition probabilities, counts, continuation and intervals")
    _assessment(d,summary,check)
