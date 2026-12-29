"""Regular-season policy ablation, using one set of pre-pitch forecasts for every rule.

Run with the directory printed by v6_regular_replay.py. The script does not fit or
select a new rule. The published decision model and KS artifacts are never written.
"""
import argparse
from collections import defaultdict
from itertools import permutations, product
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import t as student_t
from v6_regular_replay import RID, G, EVAL, fingerprint

PARTS = "GENP"
RULES = ["".join(k for j,k in enumerate(PARTS) if mask & 2**j) or "raw" for mask in range(16)]
ORDER = [0,1,3,7,15]
CUTS = (.02,.05,.10)


def interval(v, game):
    # Paired game-clustered t interval on the pitch-weighted statistic.
    values = np.asarray(v,dtype=float)
    ng = np.unique(game).size
    mu = values.mean()
    score = np.bincount(game,weights=values-mu)
    radius = student_t.ppf(.975,ng-1)*np.sqrt(ng/(ng-1)*np.sum(score**2))/len(v)
    return float(mu),float(mu-radius),float(mu+radius)


def read_verified(folder):
    checks = json.loads((folder/"verified.json").read_text(encoding="utf8"))[2:]
    assert [m["fold"] for m in checks]==EVAL
    pitches,candidates=[],[]
    offset = 0
    for m in checks:
        fold = m["fold"]
        pf,cf = [folder/f"{fold}_{s}.parquet" for s in ("pitches","candidates")]
        assert fingerprint(pf)==m["pitch_hash"] and fingerprint(cf)==m["candidate_hash"]
        d,c = pd.read_parquet(pf),pd.read_parquet(cf)
        assert d.fold.eq(fold).all() and m["train_end"]<m["first"] and m["top_changes"]==0
        assert d.valid.all() and np.array_equal(d[RID].to_numpy()[c.parent],c[RID])
        c["parent"] += offset
        offset += len(d)
        pitches.append(d)
        candidates.append(c)
    d,c = [pd.concat(parts,ignore_index=True) for parts in [pitches,candidates]]
    assert d[RID].is_unique and len(d)==139735 and d[G].nunique()==455
    return d,c,checks


def evaluate(folder):
    d,c,checks = read_verified(folder)
    g = c.parent.to_numpy()
    assert (np.diff(g)>=0).all() and not c.duplicated(["parent","code"]).any()
    start = np.r_[0,np.flatnonzero(np.diff(g))+1]
    available_pitches = g[start]
    n = len(d)
    mx = np.arange(len(c))
    def positions(flag):
        result = np.full(n,-1,dtype=int)
        result[g[flag]] = mx[flag]
        assert int((result>=0).sum())==int(np.sum(flag))
        return result
    actual = positions(c.actual.to_numpy())
    orig = positions(c.top5.to_numpy())
    first = positions(c.raw5.to_numpy())
    use = c.use.to_numpy()
    known = (actual>=0) & np.isfinite(use[actual])
    common = known & np.isfinite(c.m1.to_numpy()[actual])
    exante = (first>=0)&np.isfinite(use[first])
    assert (common.sum(),known.sum())==(131406,132996)
    assert (np.isfinite(use)==exante[g]).all()
    game = pd.factorize(d[G])[0]
    fold = d.fold.to_numpy()
    months = ["all",*EVAL]
    m = c.m5.to_numpy()
    e,ns,p = [c[k].to_numpy() for k in "ENP"]
    num,cell,today,prob = [c[k].to_numpy() for k in ["n","cell_n","today_n","prob"]]
    gate1 = (num>=15)&((prob>=.03)|(cell>=3)|(today>=2))
    gate2 = (num>=5)&(cell>=3)
    gate3 = today>=3
    eligible = gate1|gate2|gate3
    assert np.array_equal(eligible,~c.limited.to_numpy())
    def available(allowed):
        return allowed | (np.bincount(g[allowed],minlength=n)[g]==0)
    gate = available(eligible)
    def winner(score,allowed=None):
        z = score if allowed is None else np.where(allowed,score,np.inf)
        minimum = np.minimum.reduceat(z,start)
        ties = z==np.repeat(minimum,np.diff(np.r_[start,len(z)]))
        choice = np.full(n,-1,dtype=int)
        choice[available_pitches] = np.minimum.reduceat(np.where(ties,mx,len(c)),start)
        assert np.isfinite(z[choice[available_pitches]]).all()
        return choice
    def alternatives(score,chosen,allowed=None):
        j = chosen[g]
        subset = (score<=score[j]+.01)&(c.hi.to_numpy()>=c.lo.to_numpy()[j])&(c.lo.to_numpy()<=c.hi.to_numpy()[j])
        if allowed is not None:
            subset &= allowed
        return subset
    results = defaultdict(list)
    picks = {}
    sets = {}
    def index(mask,month):
        return np.flatnonzero(mask if month=="all" else mask&(fold==month))
    def summarize(ix,choice,alts,cut,ref):
        j,a=choice[ix],actual[ix]
        assert np.all(j>=0)
        rare=use[j]<cut
        act=a>=0
        a1=a[act]
        ar=use[a1]<cut
        kept=alts[a1]
        delta=(rare.astype(int)-(use[ref[ix]]<cut))*100.
        diff,l,h=interval(delta,game[ix])
        return dict(n=len(ix),games=len(np.unique(game[ix])),rare_rec=int(rare.sum()),
                    rare_pct=100*rare.mean(),paired_diff_pp=diff,lo=l,hi=h,
                    changed_pct=100*(j!=ref[ix]).mean(),low_prob_pct=100*(prob[j]<.05).mean(),
                    n_lt5_pct=100*(num[j]<5).mean(),limited_pct=100*(~eligible[j]).mean(),
                    predicted_cost_100=100*(m[j]-m[first[ix]]).mean(),
                    n_actual=len(a1),actual_rare=int(ar.sum()),actual_rare_pct=100*ar.mean(),
                    match_pct=100*(j[act]==a1).mean(),actual_in_set_pct=100*kept.mean(),
                    rare_in_set=int(kept[ar].sum()),rare_in_set_pct=100*kept[ar].mean(),
                    rare_top_hit=int((j[act][ar]==a1[ar]).sum()))
    for mask in range(16):
        allowed = gate if mask&1 else None
        score = m+(e if mask&2 else 0)+(ns if mask&4 else 0)+(p if mask&8 else 0)
        picks[mask] = winner(score,allowed)
        sets[mask] = alternatives(score,picks[mask],allowed)
    assert np.array_equal(first,picks[0]) and np.array_equal(orig,picks[15])
    assert np.array_equal(c.alt,sets[15])
    for label,cohort in [("common",common),("known",known),("pre",exante)]:
        for month in months:
            ix=index(cohort,month)
            for mask in range(16):
                cuts = CUTS if month=="all" else [.05]
                for cut in cuts:
                    row=summarize(ix,picks[mask],sets[mask],cut,picks[0])
                    results["rules"].append(dict(cohort=label,fold=month,rule=RULES[mask],threshold=cut,**row))
    # Marginal suppression averaged over all 24 insertion orders. Interactions are shared.
    rare = (use[np.stack([picks[i] for i in range(16)])]<.05).astype(float)*100
    marginal = np.zeros((4,n))
    for order in permutations(range(4)):
        mask=0
        for j in order:
            plus=mask|2**j
            marginal[j]+= (rare[plus]-rare[mask])/24
            mask=plus
    np.testing.assert_allclose(marginal.sum(0),rare[15]-rare[0],atol=1e-10)
    for month in months:
        ix=index(common,month)
        a=actual[ix]
        ar=use[a]<.05
        for j,k in enumerate(PARTS):
            mu,lo,hi=interval(marginal[j,ix],game[ix])
            results["contributions"].append(dict(fold=month,component=k,n=len(ix),avg_pp=mu,lo=lo,hi=hi,
                alone_pp=(rare[2**j,ix]-rare[0,ix]).mean(),
                last_pp=(rare[15,ix]-rare[15-2**j,ix]).mean()))
        for j,k in [*zip(ORDER,ORDER[1:]),(3,11),(11,15),(3,15),(1,15)]:
            r1,r2=rare[j,ix]>0,rare[k,ix]>0
            mu,lo,hi=interval(rare[k,ix]-rare[j,ix],game[ix])
            results["steps"].append(dict(fold=month,start=RULES[j],end=RULES[k],n=len(ix),
                from_rare=int(r1.sum()),to_rare=int(r2.sum()),lost=int((r1&~r2).sum()),
                gained=int((~r1&r2).sum()),delta_pp=mu,lo=lo,hi=hi))
        raw=rare[3,ix]>0
        both=(rare[15,ix]==0)&raw
        for name,sub in [("all",raw),("n_lt15",raw&(num[picks[3][ix]]<15)),
                         ("n_15_49",raw&(num[picks[3][ix]]>=15)&(num[picks[3][ix]]<50)),
                         ("n_ge50",raw&(num[picks[3][ix]]>=50))]:
            n_lost=rare[7,ix]==0
            p_lost=rare[11,ix]==0
            results["overlap"].append(dict(fold=month,band=name,ge_rare=int(sub.sum()),
                combined_lost=int((sub&both).sum()),either_alone=int((sub&both&n_lost&p_lost).sum()),
                only_N=int((sub&both&n_lost&~p_lost).sum()),only_P=int((sub&both&~n_lost&p_lost).sum()),
                joint_only=int((sub&both&~p_lost&~n_lost).sum()),kept=int((sub&~both).sum())))
        for name,permitted in [("history_15",num>=15),("base",gate1),
                               ("plus_cell",gate1|gate2),("plus_today",eligible),("fallback",gate)]:
            allowed=available(permitted)
            choice=winner(m,allowed)
            results["gate"].append(dict(fold=month,rule=name,n=len(ix),
                no_supported_pitch=int((np.bincount(g[permitted],minlength=n)[ix]==0).sum()),
                actual_allowed=int(permitted[a].sum()),actual_rare=int(ar.sum()),
                rare_allowed=int(permitted[a[ar]].sum()),regular_allowed=int(permitted[a[~ar]].sum()),
                rare_rec=int((use[choice[ix]]<.05).sum())))
    # Continuous dose-response, without solving for a target rate.
    weights = [0,.25,.5,.75,1.]
    for wn,wp in product(weights,repeat=2):
        score=m+e+wn*ns+wp*p
        choice=winner(score,gate)
        alts=alternatives(score,choice,gate)
        for month in months:
            ix=index(common,month)
            row=summarize(ix,choice,alts,.05,picks[3])
            sizes=np.bincount(g[alts],minlength=n)
            results["weights"].append(dict(fold=month,n_weight=wn,p_weight=wp,
                avg_alternatives=sizes[ix].mean(),**row))
    # Calibration of actual actions only. Never score a counterfactual against a different pitch.
    y=d.rv6.to_numpy()
    for cohort,mask in [("common",common),("known",known)]:
        for month in months:
            ix=index(mask,month)
            a=actual[ix]
            r=use[a]<.05
            assert np.all(a>=0)
            for name,sel in [("all",a>=0),("regular",~r),("rare",r),
                             ("rare_eligible",r&gate[a]),("rare_filtered",r&~gate[a]),
                             ("rare_eligible_n50",r&gate[a]&(num[a]>=50)),
                             ("rare_ge_winner",r&(picks[3][ix]==a)),
                             ("rare_ge_to_regular",r&(picks[3][ix]==a)&(rare[15,ix]==0)),
                             ("rare_final_winner",r&(orig[ix]==a))]:
                if not sel.any():
                    continue
                group=game[ix[sel]]
                error=y[ix[sel]]-m[a[sel]]
                mu,lo,hi=interval(error,group) if np.unique(group).size>1 else (error.mean(),None,None)
                results["residuals"].append(dict(cohort=cohort,fold=month,band=name,n=int(sel.sum()),
                    games=np.unique(group).size,observed=y[ix[sel]].mean(),predicted=m[a[sel]].mean(),
                    residual=mu,lo=lo,hi=hi,rmse=np.sqrt(np.mean(error**2)),mae=np.mean(np.abs(error))))
    # Run-level QA against the previously reported aggregate, independent of implementation.
    previous=pd.read_csv(Path(__file__).resolve().parents[1]/"docs"/"V6_SENSITIVITY.csv")
    previous=previous[previous.group.eq("league")].set_index(["rule","threshold"])
    for row in results["rules"]:
        label={"raw":"raw5","G":"eligible5","GENP":"final5"}.get(row["rule"])
        if label and row["cohort"]=="common" and row["fold"]=="all":
            ref=previous.loc[(label,row["threshold"])]
            assert row["n"]==ref.n
            np.testing.assert_allclose([row["rare_pct"],row["match_pct"],row["actual_rare_pct"]],
                                       [ref.rec_pct,ref.hit_pct,ref.actual_pct],atol=1e-7)
    for row in results["overlap"]:
        assert row["combined_lost"]==sum(row[k] for k in ["either_alone","only_N","only_P","joint_only"])
    for row in results["rules"]:
        if row["fold"]=="all" and row["threshold"]==.05:
            monthly=[m for m in results["rules"] if m["fold"]!="all" and m["cohort"]==row["cohort"]
                     and m["rule"]==row["rule"]]
            for key in ["rare_rec","actual_rare","n","n_actual","rare_in_set"]:
                assert row[key]==sum(i[key] for i in monthly)
    results["audit"]=[{k:v for k,v in info.items() if not k.endswith("_hash")} for info in checks]
    return {k:pd.DataFrame(v) for k,v in results.items()}


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("folder",type=Path,help="A verified regular-season replay directory")
    ap.add_argument("--out",type=Path,default=Path(__file__).resolve().parents[1]/"docs"/"v6_policy")
    args=ap.parse_args()
    frames=evaluate(args.folder)
    args.out.mkdir(parents=True,exist_ok=True)
    for key,frame in frames.items():
        frame.round(10).to_csv(args.out/f"{key}.csv",index=False,encoding="utf-8-sig")
    print("QA PASS", {name:len(table) for name,table in frames.items()})
    print(frames["contributions"].query("fold=='all'").round(6).to_string(index=False))
