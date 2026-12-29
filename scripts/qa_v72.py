"""7.2 release checks from archived pitch-level forecasts and game records."""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import t
from scipy.sparse import csr_matrix
from scipy.sparse.linalg import lsmr
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
RID,G,P = "raw_record_id","game_id","pitcher_id"
PAIRS = {"O":"NO","P":"NP","D":"I"}
CROSS = ["opt","both","pred","neither"]
FILES = {"O":"OPTIMIZATION_EXPERIMENT","P":"PATTERN_EXPERIMENT","D":"DATA_VS_INTUITION"}
VALUE = ["rv_rank","rv_gap","pattern","pattern_rank","prob_gap","surprise"]


def close(a,b,tol=1e-8):
    return bool(np.allclose(np.asarray(a,float),np.asarray(b,float),rtol=0,atol=tol,equal_nan=True))


def csv(key):
    return pd.read_csv(ROOT/"docs"/("V72_"+key+".csv"),encoding="utf-8-sig",
                       dtype={"id":str,P:str,"label":str},keep_default_na=False,na_values=[""])


def compare(rows,source):
    """Check every exported field without rounding a denominator or a p-value first."""
    short = pd.DataFrame(rows)
    if len(short)!=len(source) or set(short)-set(source):
        return False
    ref = source.reset_index(drop=True)
    for key in short:
        if pd.api.types.is_numeric_dtype(ref[key]):
            if not close(short[key],ref[key]):
                return False
        elif short[key].fillna("").astype(str).tolist()!=ref[key].fillna("").astype(str).tolist():
            return False
    return True


def _evidence(d):
    raw = pd.read_parquet(ROOT/"data/processed/enriched_pitches.parquet",
                          columns=[RID,"is_in_play","is_whiff","pitch_result_raw","is_ball","is_swing"])
    raw = raw.set_index(RID,verify_integrity=True).loc[d.index]
    for a,b in [("is_whiff","whiff"),("is_ball","ball"),("is_swing","is_swing")]:
        assert close(raw[a],d[b])
    d = d.copy()
    d["is_in_play"] = raw.is_in_play
    d["residual"] = d.rv6-d.expected
    d["surprise"] = -np.log2(d.pattern)
    root = ROOT/"data/processed/v7/strategy_01"
    cols = [RID,"inning","count_before","base_before","outs_before","late","pa_pitch_seq","today",
            "score_diff_pitching_team","times_through_order"]
    parts = []
    for f in d.fold.unique():
        x = pd.read_parquet(root/f"{f}_pitches.parquet",columns=cols).set_index(RID)
        c = pd.read_parquet(root/f"{f}_candidates.parquet",columns=[RID,"top5","actual","lo","hi"])
        for flag,prefix in (("top5","opt_"),("actual","")):
            actual = c[c[flag]].set_index(RID,verify_integrity=True)
            for k in ("lo","hi"):
                x[prefix+k] = actual[k]
        parts.append(x)
    extra = pd.concat(parts,verify_integrity=True).reindex(d.index)
    d[extra.columns] = extra
    gained = raw.pitch_result_raw.isin(["S","T","V","W"]) | (
        raw.pitch_result_raw.eq("F") & ~d.count_before.str.endswith("-2"))
    assert close(gained,d.strike)
    d["length"] = d.groupby([G,"pa_id"]).code.transform("size")
    return d


def _labels(x):
    o,p = x.opt.eq(x.code),x.pred.eq(x.code)
    return dict(O=o,NO=~o,P=p,NP=~p,D=o|p,I=~(o|p),opt=o&~p,both=o&p,pred=p&~o,neither=~(o|p))


def _outcome(x):
    pa = x.loc[x.pa_end]
    value = pa.pa_outcome_category.map({"1B":1,"2B":2,"3B":3,"HR":4}).fillna(0)
    free = pa.pa_outcome_category.isin(["HBP","BB","IBB"]).sum()
    ab = pa.pa_outcome_category.isin(["1B","2B","3B","HR","ERR","FC","SO","GDP","OUT"]).sum()
    hits = value.gt(0).sum()
    ob = ab+free+pa.sf.sum()
    return dict(n=len(x),games=x[G].nunique(),rv=x.rv6.mean(),rv100=x.rv6.mean()*100,
                expected=x.expected.mean(),residual=x.residual.mean(),
                swings=x.is_swing.sum(),whiff=x.whiff.mean(),whiff_swing=x.whiff.sum()/x.is_swing.sum(),
                strike=x.strike.mean(),ball=x.ball.mean(),inplay=x.is_in_play.mean(),
                whiff_count=x.whiff.sum(),strike_count=x.strike.sum(),ball_count=x.ball.sum(),
                inplay_count=x.is_in_play.sum(),pa=len(pa),hits=hits,free=free,ab=ab,total_bases=value.sum(),
                obp_den=ob,sf=pa.sf.sum(),k_count=pa.k.sum(),bb_count=pa.bb.sum(),
                avg=hits/ab,obp=(hits+free)/ob,slg=value.sum()/ab,ops=(hits+free)/ob+value.sum()/ab,
                k=pa.k.mean(),walk=pa.bb.mean(),mean_length=pa.length.mean(),**x[VALUE].mean().to_dict())


def _groups(d,home,old,archive,method,check):
    k = d.fold.eq("KS")
    tabs = {e:csv(f) for e,f in FILES.items()}
    quad = csv("CROSS_MODEL_ANALYSIS")
    scopes = {}
    partition = outcomes = details = True
    for scope,flag in [("league",~k),("roster",~k & d[P].isin(d.loc[k,P])),("ks",k)]:
        x = d.loc[flag & d.group.notna()]
        scopes[scope] = x
        labels = _labels(x)
        rec = home["overlap"][scope]
        n = len(x)
        cross = {j:int(labels[j].sum()) for j in CROSS}
        totals = [int(labels[j].sum()) for j in PAIRS]
        w = 1/x.groupby([G,"pa_id"]).code.transform("size")
        same = x.opt.eq(x.pred).sum()
        partition &= (rec["n"]==n and rec["total"]==flag.sum() and rec["counts"]==totals
                   and rec["same_top"]==same and rec["terminal"]==x.pa_end.sum()
                   and rec["union"]==totals[0]+totals[1]-cross["both"]==totals[2]
                   and rec["cross"]==cross==old["overlap"][scope]["cross"]==archive["scopes"][scope]["cross"]
                   and sum(cross.values())==n and sum(rec["invalid"].values())==flag.sum()-n
                   and close(rec["equal_pa"],[w[labels[j]].sum()/w.sum() for j in PAIRS]))
        table = pd.concat([f[f.scope.eq(scope)&f.section.eq("primary")] for f in tabs.values()])
        table = pd.concat([table,quad[quad.scope.eq(scope)]]).set_index("group",verify_integrity=True)
        assert set(table.index)==set(labels)
        for row in rec["metrics"]+rec["detail"]:
            group = row["group"]
            z = x[labels[group]]
            expected = _outcome(z)
            expected.update(total=n,share=len(z)/n)
            outcomes &= close(list(expected.values()),[row[k] for k in expected])
            outcomes &= close(list(expected.values()),table.loc[group,list(expected)])
            if group in CROSS:
                partition &= (table.loc[group,"same_top"]==same and table.loc[group,"both"]==cross["both"])
        for prev in old["overlap"][scope]["metrics"]+old["overlap"][scope]["detail"]:
            key = prev["group"]
            outcomes &= close([prev[k] for k in ("rv","n","pa")],table.loc[key,["rv","n","pa"]])
        for exp,tab in tabs.items():
            extra = tab[tab.scope.eq(scope)&~tab.section.eq("primary")]
            ui = [entry for entry in method["details"][scope] if entry["experiment"]==exp]
            details &= compare(ui,extra.assign(experiment=exp))
            for section,z in extra.groupby("section"):
                if section in ("adjusted_rank","raw_rank","prob_rank","probability"):
                    details &= z.n.sum()==z.total.iloc[0]
                if section=="probability":
                    for row in z.itertuples():
                        low,high = map(int,row.label.split("-"))
                        part = x[(x.pattern>=low/100)&(x.pattern<(high/100 if high<100 else 1.01))]
                        details &= len(part)==row.n and (not len(part) or close(part.rv6.mean(),row.rv))
    partition &= home["overlap"]["ks"]["counts"]==[539,756,993] and len(scopes["league"])==138780
    check("73_v72_partitions",bool(partition),"O/NO, P/NP, D/I, four cells and v7.0/v7.1 archives")
    check("74_v72_outcomes",bool(outcomes),"30 groups, RV, swings, balls, strikes, terminal PA and AB/OB denominators")
    check("75_v72_details",bool(details),"rank partitions, probability bins, JSON and CSV subgroups")
    return scopes


def _sensitivity(scopes,method,check):
    tab = csv("SENSITIVITY")
    ok = compare(method["sensitivity"],tab) and compare(method["context"],csv("CONTEXT"))
    for scope,x in scopes.items():
        f = _labels(x)
        o,p = f["O"],f["P"]
        e = x.eligible.eq(True)
        alt = x.alt.eq(True)
        top_o,top_p = x.adj_rank.le(2),x.pattern_rank.le(2)
        rules = {(k,"top1"):f[k] for k in PAIRS}
        rules.update({("O","top2"):top_o,("O","alternatives"):alt,("O","rv_gap_01"):o|(e&x.rv_gap.le(.01)),
                      ("O","ci_overlap"):o|(e&x.hi.ge(x.opt_lo)&x.lo.le(x.opt_hi)),
                      ("P","top2"):top_p,("D","top2_union"):top_o|top_p,
                      ("D","alternatives_or_gap"):alt|p|x.prob_gap.le(.05),
                      ("D","far_both_complement"):~(f["I"]&~top_o&~top_p&~alt&x.rv_gap.gt(.01)&x.pattern.lt(.1)&x.prob_gap.gt(.05))})
        for a in [5,10,20]:
            rules["P",f"prob_ge_{a}"] = x.pattern.ge(a/100)
        for a in [2,5,10]:
            rules["P",f"gap_le_{a}"] = x.prob_gap.le(a/100)
        ref = tab[tab.scope.eq(scope)].set_index(["experiment","rule"],verify_integrity=True)
        ok &= set(ref.index)==set(rules)
        for idx,hit in rules.items():
            r = ref.loc[idx]
            ok &= r.match==hit.sum() and r.nonmatch==(~hit).sum() and r.n==len(hit)
            ok &= close(r["diff"],x.rv6[~hit].mean()-x.rv6[hit].mean())
    check("76_v72_sensitivity",bool(ok),f"{len(tab)} cutoffs, eligible ranks, overlap and context exports")


def _stats(scopes,method,check):
    tests = csv("STATISTICAL_TESTS")
    ok = compare(method["tests"],tests)
    regression = True
    names = {"rv6":"rv","is_in_play":"inplay"}
    for scope,x in scopes.items():
        f = _labels(x)
        tab = tests.loc[tests.scope.eq(scope)]
        assert len(tab)==378
        vals = {k:_outcome(x[v]) for k,v in f.items()}
        stat = tab.set_index(["kind","experiment","spec","field","predictor","other"],verify_integrity=True)
        assert len(stat)==378
        for _,r in tab[(tab.kind=="contrast")&(tab.spec=="raw")].iterrows():
            a = r.experiment
            field = names.get(r.field,r.field)
            ok &= close(r["diff"],vals[PAIRS[a]][field]-vals[a][field])
        sorted_rows = tab.dropna(subset=["p"]).sort_values("p")
        m = len(sorted_rows)
        holm = np.minimum(1.,np.maximum.accumulate(sorted_rows.p.to_numpy()*np.arange(m,0,-1)))
        ok &= close(holm,sorted_rows.p_holm) and close(tab.family_n,m)
        critical = t.ppf(.975,tab.games-1)
        ok &= (close(tab["diff"]-critical*tab.se,tab.lo) and close(tab["diff"]+critical*tab.se,tab.hi)
               and close(t.sf(abs(tab["diff"]/tab.se),tab.games-1)*2,tab.p))
        single = tab[tab.kind.eq("contrast")].set_index(["experiment","spec","field"])
        for _,r in tab[tab.kind.eq("paired")].iterrows():
            a,b = [single.loc[k,r.spec,r.field] for k in [r.experiment,r.other]]
            ok &= close(r["diff"],a["diff"]-b["diff"]) and close(r.se**2,a.se**2+b.se**2-2*r.cov_ab)
        rv = tab[tab.field.eq("rv6")]
        for _,r in rv[rv.spec.eq("raw") & rv.kind.eq("slope")].iterrows():
            cov = x[r.predictor].cov(x.rv6)
            ok &= close(cov/x[r.predictor].var(),r["diff"])
        # Independent sparse least squares for the primary adjusted endpoint.
        cols = ["pitcher_id","batter_id","catcher_id","count_before","base_before","outs_before",
                "inning","score_diff_pitching_team","times_through_order"]
        for spec in ["context","with_type"]:
            mat = pd.get_dummies(x[cols+(["code"] if spec=="with_type" else [])].astype(str),
                                 sparse=True,dtype=float).sparse.to_coo().tocsr()
            from scipy.sparse import hstack,diags
            z = hstack((mat,csr_matrix(x.today.to_numpy(float)[:,None])),format="csr")
            z = z@diags(1/np.maximum(1.,np.asarray(z.power(2).sum(axis=0)).ravel()**.5))
            for k in PAIRS:
                treatment = (~f[k]).to_numpy(float)
                nuisance = lsmr(z,treatment,atol=1e-10,btol=1e-10,maxiter=1000)[0]
                residual = treatment-z@nuisance
                estimate = (residual@x.rv6.to_numpy())/(residual@treatment)
                regression &= close(single.loc[(k,spec,"rv6"),"diff"],estimate,2e-7)
    check("77_v72_tests",bool(ok),f"{len(tests)} tests, raw effects, slopes, covariance, t intervals and Holm")
    check("78_v72_adjustment",bool(regression),"18 independently partialled RV contrasts with and without pitch type")


def _players(scopes,players,check):
    tab = csv("PLAYER_ANALYSIS")
    ok = True
    for scope,x in scopes.items():
        f = _labels(x)
        for role in ("pitcher","catcher","batter"):
            ids = x[role+"_id"].astype(str)
            sub = tab[tab.scope.eq(scope)&tab.role.eq(role)].set_index("id",verify_integrity=True)
            ok &= set(sub.index)==set(ids) and close(sub.n,ids.value_counts().reindex(sub.index))
            for label,used in f.items():
                sums = x.rv6[used].groupby(ids).agg(["mean","size"]).reindex(sub.index)
                ok &= close(sub[label],sums["size"].fillna(0)) and close(sub[label+"_rv"],sums["mean"])
            if scope=="roster":
                continue
            if scope=="ks":
                ok &= set(sub.index)=={str(p["id"]) for p in players[role]}
            prefix = "ks" if scope=="ks" else "reg"
            for p in players[role]:
                pid = str(p["id"])
                rec = p[prefix]
                if pid not in sub.index:
                    ok &= rec["n"]==0
                    continue
                ref = sub.loc[pid]
                ok &= (rec["counts"]==ref[CROSS].tolist() and rec["n"]==ref["n"]
                       and rec["optHits"]==ref.O and rec["correct"]==ref.P and rec["consensus"]==ref.same_top)
                items = {r["label"]:r[prefix] for r in p["rows"] if r["section"] in ["group","cross"]}
                ok &= set(items)==set(f)
                for label,part in items.items():
                    ok &= part["n"]==ref[label]
                    if part["n"] and (scope=="ks" or part["n"]>=5):
                        ok &= close(part["rv"],ref[label+"_rv"])
                    if scope=="ks":
                        refs = np.flatnonzero((ids.eq(pid)&f[label]).to_numpy())
                        ok &= part["refs"]==refs.tolist()
    check("79_v72_players",bool(ok),f"{len(tab)} cohort/player rows and pitch links for all three roles")


def _links(scopes,players,c,check):
    ks = scopes["ks"]
    pub = pd.DataFrame(players["pitches"]).set_index("id",verify_integrity=True)
    exported = csv("KS_PITCHES").set_index(RID,verify_integrity=True)
    ok = (ks.index.equals(pub.index) and ks.index.equals(exported.index) and players["crossOrder"]==CROSS)
    for k in ["opt","pred","code","cross"]:
        ok &= ks[k].eq(pub[k]).all() and ks[k].eq(exported[k]).all()
    for k in [*VALUE,*PAIRS,"rv6","residual","expected","is_in_play","adj_rank"]:
        value = _labels(ks)[k] if k in PAIRS else ks[k]
        ok &= close(exported[k],value)
    typ = csv("PITCH_TYPES")
    # The forecasts have not changed since 7.1. Check all pitchers, then the
    # complete KS candidate masses including candidates with zero actual pitches.
    older = pd.read_csv(ROOT/"docs/overlap/PITCH_TYPES.csv",dtype={P:str})
    keys = ["scope",P,"code"]
    prev = older.set_index(keys,verify_integrity=True).sort_index()
    fresh = typ.set_index(keys,verify_integrity=True).sort_index()
    fields = ["actual","opt","pred","prob_sum","prob_mean","opt_hits","pred_hits","both",
              "opt_precision","pred_precision","opt_recall","pred_recall"]
    ok &= prev.index.equals(fresh.index) and close(prev[fields],fresh[fields])
    for scope,x in scopes.items():
        per = fresh.loc[scope]
        for key in ("code","opt","pred"):
            obs = x.groupby([P,key if key!="code" else "code"]).size()
            ok &= close(per["actual" if key=="code" else key],obs.reindex(per.index,fill_value=0))
        ok &= close(per.prob_sum,per.n*per.prob_mean)
    masses = c.pattern.groupby([c[RID].map(ks[P]),c.code]).sum()
    ok &= close(fresh.loc["ks"].prob_sum,masses.reindex(fresh.loc["ks"].index))
    check("80_v72_ks_types",bool(ok),f"KS pitch log and {len(typ)} pitcher-type rows, top choices vs probability")


def verify_v72(d,c,check,strict_json):
    def get(k):
        name = f"static-data/{k}.json"
        return strict_json((ROOT/"web/public"/name).read_bytes())
    home,method,players = [get(f"v72_{k}") for k in ("home","method","players")]
    aligned = True
    for key,record in [("home",home),("method",method),("players",players)]:
        aligned &= record==strict_json((ROOT/f"web/dist/static-data/v72_{key}.json").read_bytes())
    check("72_v72_static",aligned and len(players["pitches"])==1592,"strict public and built v7.2 JSON")
    d = _evidence(d)
    scopes = _groups(d,home,get("overlap_home"),get("triad_home"),method,check)
    scopes["ks"] = scopes["ks"].sort_values(["series_game","game_pitch_seq"])
    _sensitivity(scopes,method,check)
    with threadpool_limits(2):
        _stats(scopes,method,check)
    _players(scopes,players,check)
    _links(scopes,players,c,check)
