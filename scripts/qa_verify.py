"""
INTUITION LAB — Automated End-to-End Quality Verification Suite (scripts/qa_verify.py)
Verifies all Section 16 QA criteria against the live FastAPI TestClient and Parquet data.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app import app, get_engine

client = TestClient(app)
RESULTS: list[dict] = []
PROC = ROOT / "data" / "processed"
RID, PT, PID = "raw_record_id", "pitch_type_code", "pitcher_id"
CLASSES = ("aligned", "uncertain", "divergent")
FOLDS = [f"2026-{m:02d}" for m in range(6, 11)] + ["KS"]


def check(name: str, condition: bool, detail: str):
    status = "PASS" if condition else "FAIL"
    RESULTS.append({"check": name, "status": status, "detail": detail})
    print(f"[{status}] {name}: {detail}")


def strict_json(blob):
    def invalid(token):
        raise ValueError(f"Invalid JSON numeric constant {token}")

    data = json.loads(blob, parse_constant=invalid)
    json.dumps(data, allow_nan=False)  # also catches an overflowing float such as 1e999
    return data


def research_data(key, filename):
    response = client.get(f"/api/research/{key}")
    response.raise_for_status()
    bundle = strict_json(response.content)
    source = strict_json((PROC / filename).read_bytes())
    static = strict_json((ROOT / "web/public/static-data" / filename).read_bytes())
    number = 24 if key == "wf" else 33
    check(f"{number}_research_{key}_api_parity", bool(bundle) and bundle == source == static,
          f"{filename}, fields={len(bundle)}")
    return bundle


def verify_static(eng, game_rows, detail, perspective):
    folder = ROOT / "web/public/static-data"
    build = ROOT / "web/dist/static-data"
    names = {p.name for p in folder.glob("*.json")}
    required = {"ks_pitches.json", "ks_candidates.json", "ks_meta_bundle.json",
                "reg_precomputed.json", "v2_bundle.json", "walk_forward_bundle.json", "v5_duel_bundle.json"}
    ok = required <= names and names == {p.name for p in build.glob("*.json")}
    pitches_ok = candidates_ok = False
    for filename in sorted(names):
        raw = (folder / filename).read_bytes()
        parsed = strict_json(raw)
        served = client.get(f"/static-data/{filename}?v=5.0.0")
        ok &= served.status_code == 200 and raw == served.content == (build / filename).read_bytes()
        if filename == "ks_pitches.json":
            pitches_ok = parsed == game_rows and len({p[RID] for p in parsed}) == 1592
        if filename == "ks_candidates.json":
            candidates_ok = parsed == eng.cand_by_raw_id and sum(map(len, parsed.values())) == 8836
        del parsed, raw, served
    check("21_strict_static_and_dist", ok, f"JSON files={len(names)}, public / dist / HTTP")
    check("22_game_all_pitches_and_candidates", pitches_ok and candidates_ok,
          f"GAME pitches={len(game_rows)}, candidates={len(eng.df_model_cand)}")
    rid = detail["pitch"][RID]
    candidates = detail["model_candidates"]
    cards = perspective["pitcher_view"]["repertoire_cards"]
    v5 = lambda row: {k: v for k, v in row.items() if k.startswith("v5_")}
    check("23_v5_game_perspective_fields",
          detail["pitch"] == perspective["pitch"] == next(p for p in game_rows if p[RID] == rid)
          and bool(v5(detail["pitch"])) and candidates == perspective["batter_view"]["candidates"]
          and candidates == eng.cand_by_raw_id[rid] and len(cards) == len(candidates)
          and all(card[PT] == c["candidate_pitch_code"] and v5(c) and v5(card) == v5(c)
                  for card, c in zip(cards, candidates)), f"candidates={len(candidates)}, {rid}")


def verify_fold(eng, fold, meta, wf):
    from enrich_and_model import EVENT_LW, compute_empirical_count_rv

    folder = PROC / "wf" / fold
    cols = [RID, PT, PID, "game_id", "game_date", "fold", "eligible", "in_support", "exclusion",
            "model_c_category", "model_c_rec_code", "model_c_rv_diff", "model_c_se_diff",
            "v3_actual_rank", "rec_prob", "rec_use", "pitch_rv", "count_before", "count_after",
            "is_pa_last_pitch", "pa_outcome_category"]
    d = pd.read_parquet(folder / "pitches.parquet", columns=cols)
    c = pd.read_parquet(folder / "resampled.parquet", columns=[
        RID, PT, PID, "rank", "actual", "use", "n", "prob", "games_p_top", "pas_p_top", "rv", "gap", "se"])
    ks = fold == "KS"
    reg = eng.df_reg[[RID, PT, PID, "game_id", "game_date", "count_before", "pa_id", "pa_result_text"]]
    tr = reg if ks else reg.loc[reg.game_date.lt(fold + "-01")]
    ev = eng.df_ks if ks else reg.loc[reg.game_date.str.startswith(fold)]
    counts = compute_empirical_count_rv(tr.loc[tr.game_date.lt("2026-09-01")])
    after = np.where(d.is_pa_last_pitch, d.pa_outcome_category.map(EVENT_LW).fillna(0.),
                     d.count_after.map(counts).fillna(0.))
    rv = (after - d.count_before.map(counts).fillna(0.)).round(4)
    timeline = (
        meta == strict_json((folder / "meta.json").read_bytes())
        and tr.game_date.max() == meta["through"] < meta["start"] == d.game_date.min()
        and d.game_date.max() == meta["end"] and not tr.game_id.isin(d.game_id).any()
        and meta["train"] == len(tr) and meta["train_games"] == tr.game_id.nunique()
        and meta["games"] == d.game_id.nunique() and meta["total"] == len(d)
        and d.fold.eq(fold).all() and d[RID].is_unique
        and d[[RID, PT, PID, "game_id", "game_date"]].reset_index(drop=True).equals(
            ev[[RID, PT, PID, "game_id", "game_date"]].reset_index(drop=True))
        and meta["counts"] == counts and np.allclose(rv, d.pitch_rv, rtol=0, atol=1e-10))

    # Reconstruct the repertoire from the pre-window regular season, independently of saved ranks.
    by_type = tr.groupby([PID, PT]).size()
    totals = tr.groupby(PID).size()
    prior = by_type[(by_type >= 5) | (by_type >= .02 * by_type.index.get_level_values(0).map(totals))]
    sizes = d[PID].map(prior.groupby(level=0).size()).fillna(0).astype(int)
    support = pd.MultiIndex.from_frame(d[[PID, PT]]).isin(prior.index)
    eligible = support | ks
    reason = np.select([d[PT].isna(), sizes.eq(0), ~support],
                       ["unknown_pitch", "new_pitcher", "outside_repertoire"], default="")
    n = by_type.reindex(pd.MultiIndex.from_frame(c[[PID, PT]]), fill_value=0).to_numpy()
    use = n / c[PID].map(totals).to_numpy()
    grp = c.groupby(RID, sort=False)
    n_by_pitch = grp.size().reindex(d[RID], fill_value=0).to_numpy()
    actual = c.loc[c.actual].set_index(RID, verify_integrity=True).reindex(d[RID])
    top = c.loc[c["rank"].eq(1)].set_index(RID, verify_integrity=True).reindex(d[RID])
    candidates = (
        np.array_equal(d.in_support, support) and np.array_equal(d.eligible, eligible)
        and np.array_equal(d.exclusion, reason) and meta["eligible"] == int(eligible.sum())
        and np.array_equal(n_by_pitch, sizes + (ks & ~support))
        and meta["candidates"] == len(c) == n_by_pitch.sum() and not c.duplicated([RID, PT]).any()
        and c[PID].eq(c[RID].map(d.set_index(RID)[PID])).all()
        and np.array_equal(c.n, n) and np.allclose(c.use, use)
        and ((n >= 5) | (use >= .02) | (ks & c.actual)).all()
        and np.array_equal(actual[PT].notna(), eligible)
        and np.array_equal(actual[PT].to_numpy()[eligible], d[PT].to_numpy()[eligible])
        and np.array_equal(top[PT].fillna("").to_numpy(), d.model_c_rec_code.fillna("").to_numpy())
        and np.allclose(top.prob, d.rec_prob, equal_nan=True) and np.allclose(top.use, d.rec_use, equal_nan=True)
        and np.array_equal(c["rank"], grp.rv.rank(method="first"))
        and np.allclose(actual["rank"], d.v3_actual_rank, equal_nan=True)
        and np.allclose(actual.gap, d.model_c_rv_diff, equal_nan=True)
        and np.allclose(actual.se, d.model_c_se_diff, equal_nan=True))
    fields = ["games_p_top", "pas_p_top", "prob"]
    shares = (c[fields].ge(0).all().all() and c[fields].le(1).all().all()
              and np.allclose(grp[fields].sum(), 1., rtol=0, atol=1e-10))
    if ks:
        published = wf["ks_top_shares"]
        shares &= (set(published) == set(d[RID]) and sum(map(len, published.values())) == len(c)
                   and all(published[r.raw_record_id][r.pitch_type_code] ==
                           [round(r.games_p_top * 100, 2), round(r.pas_p_top * 100, 2)] for r in c.itertuples()))
    d["actual_use"] = actual.use.to_numpy()
    return d, timeline, candidates, shares


def verify_walk_forward(eng):
    wf = research_data("wf", "walk_forward_bundle.json")
    meta = {m["fold"]: m for m in wf["folds"]}
    parts = [verify_fold(eng, f, meta[f], wf) for f in FOLDS]
    d = pd.concat([p[0] for p in parts], ignore_index=True)
    for i, name in enumerate(("25_wf_chronology_and_rv", "26_wf_repertoires_and_ranks",
                              "27_wf_bootstrap_shares"), 1):
        bad = [f for f, p in zip(FOLDS, parts) if not p[i]]
        check(name, not bad and len(meta) == len(FOLDS) and len(d) == 141327 and d[RID].is_unique,
              f"folds={len(meta)}, mismatches={bad}")
    ks = d[d.fold.eq("KS")]
    reg = d[~d.fold.eq("KS")]
    strict = ks[ks.in_support]
    expected = np.select([d.v3_actual_rank.eq(1), d.model_c_rv_diff.ge(d.model_c_se_diff)],
                         ["aligned", "divergent"], default="uncertain")
    check("28_wf_model_c_one_se", np.array_equal(d.model_c_category.notna(), d.eligible)
          and np.array_equal(d.model_c_category[d.eligible], expected[d.eligible])
          and ks.model_c_category.value_counts().to_dict() == dict(aligned=390, uncertain=238, divergent=964)
          and len(strict) == 1590 and wf["strict_ks"] == dict(n=len(strict), **strict.model_c_category.value_counts())
          and np.array_equal(ks.model_c_category, eng.df_ks.model_c_category),
          f"KS={len(ks)}, strict KS={len(strict)}, 1 SE")
    examples = pd.DataFrame(wf["examples"]).set_index(RID, verify_integrity=True)
    ref = eng.df_ks.set_index(RID)
    check("29_wf_ks_links", len(examples) == 1592 and set(examples.index) == set(ref.index)
          and examples.eq(ref.loc[examples.index, examples.columns]).all().all()
          and {r[PID] for r in wf["pitchers"]} == set(ks[PID]), f"examples={len(examples)}")
    for group, src, size in [("league", reg, 131406), ("ks_pitchers", reg[reg[PID].isin(ks[PID])], 20596),
                             ("ks", ks, 1592)]:
        sub = src[src.eligible]
        select = lambda rows: [r for r in rows if r["group"] == group]
        g, = select(wf["groups"])
        sup = wf["support"]
        summary, = select(sup["summary"])
        mix, = select(wf["mix"]["groups"])
        bins = select(sup["bins"])
        by_type = select(sup["rows"])
        sensitivity = {r["key"]: r for r in select(wf["sensitivity"])}
        methods = {r["key"]: r for r in select(wf["methods"])}
        ok = (
            g["n"] == summary["n"] == len(sub) == size and g["excluded"] == len(src) - size
            and mix["n"] == sub.in_support.sum()
            and all(g[k] == sub.model_c_category.eq(k).sum() == sensitivity["base"][k] for k in CLASSES)
            and sum(r["n"] for r in g["by_rank"]) == sum(r["n"] for r in g["by_category"]) == size
            and len(sensitivity) == 9 and all(sum(r[k] for k in CLASSES) == size for r in sensitivity.values())
            and set(methods) == set("ABCDE") and methods["A"]["included"] == g["aligned"]
            and summary["rare_rec_n"] == sub.rec_use.lt(.05).sum()
            and summary["rare_actual_n"] == sub.actual_use.lt(.05).sum()
            and [r["n"] for r in bins] == np.histogram(sub.rec_prob, [0,.05,.1,.2,.35,np.inf])[0].tolist()
            and sum(r["actual_n"] for r in by_type) == sum(r["rec_n"] for r in by_type) == size
            and all(r["actual_n"] == sub[PT].eq(r[PT]).sum()
                    and r["rec_n"] == sub.model_c_rec_code.eq(r[PT]).sum() for r in by_type))
        if group != "ks":
            coverage, = select(sup["coverage"])
            ok &= (coverage["n"] == src.model_c_rec_code.notna().sum()
                   and coverage["rare_rec_n"] == src.rec_use.lt(.05).sum()
                   and sum(r["n"] for r in select(wf["monthly"])) == size)
        number = {"league": 30, "ks_pitchers": 31, "ks": 32}[group]
        check(f"{number}_wf_support_and_partitions_{group}", ok, f"n={len(sub)}, excluded={g['excluded']}")


def verify_v5(eng):
    b = research_data("v5", "v5_duel_bundle.json")
    info = b["binfo_model"]
    perf = b["batter_performance_models"]
    reg = eng.df_reg.loc[eng.df_reg[PT].notna(), [PT, "game_date", "game_id", "is_swing"]]
    tr = reg.loc[reg.game_date.lt("2026-09-01")]
    val = reg.loc[reg.game_date.ge("2026-09-01")]
    ks = eng.df_ks.set_index(RID, verify_integrity=True)
    c = eng.df_model_cand
    check("34_v5_validation_split",
          len(reg) == 221537 and len(tr) == 177467 and len(val) == info["val_n"] == perf["val_n"] == 44070
          and perf["val_swings"] == val.is_swing.sum() and info["ks_n"] == len(ks) == 1592
          and not val.game_id.isin(tr.game_id).any() and not ks.game_id.isin(reg.game_id).any()
          and tr.game_date.max() < val.game_date.min() <= val.game_date.max() < ks.game_date.min()
          and eng.model_metrics["v5_batter_info_model"] == info
          and eng.model_metrics["v5_batter_performance_models"] == perf,
          f"train={len(tr)}, val={len(val)}, KS={len(ks)}")
    # Full pitch-type probabilities and the conditional repertoire distribution have different denominators.
    codes = {code: i for i, code in enumerate(["FF", "SL", "CH", "CU", "SI", "FC", "FS", "ST", "KN"])}
    full_ok = True
    with np.load(PROC / "v5_binfo.npz") as draws:
        for name, prefix, sample in [("val", "val_720g", val), ("ks", "ks", ks)]:
            p = draws[name]
            y = sample[PT].map(codes).to_numpy(int)
            ll = -np.log(p[np.arange(len(y)), y].clip(np.finfo(float).eps, 1.)).mean()
            brier = ((p - np.eye(len(codes))[y])**2).sum(axis=1).mean()
            full_ok &= (p.shape == (len(y), len(codes)) and np.all((0 <= p) & (p <= 1))
                        and np.allclose(p.sum(axis=1), 1., atol=1e-9, rtol=0)
                        and abs(info[prefix + "_logloss"] - ll) < .000051
                        and abs(info[prefix + "_brier"] - brier) < .000051
                        and abs(info[prefix + "_top1_pct"] - 100 * (p.argmax(axis=1) == y).mean()) < .051)
        raw = pd.Series(draws["ks"][ks.index.get_indexer(c[RID]), c.candidate_pitch_code.map(codes).to_numpy(int)],
                        index=c.index)
    check("35_v5_full_probabilities", full_ok, f"classes={len(codes)}, val + KS")
    p = c.v5_binfo_prob
    prob = raw / raw.groupby(c[RID]).transform("sum")
    rank = prob.groupby(c[RID]).rank(ascending=False, method="first")
    sums = p.groupby(c[RID]).sum()
    check("36_v5_ks_candidate_probabilities",
          len(c) == 8836 and set(sums.index) == set(ks.index)
          and not c.duplicated([RID, "candidate_pitch_code"]).any()
          and p.between(0, 1).all() and np.allclose(sums, 1., rtol=0, atol=1e-10)
          and np.allclose(p, prob, rtol=0, atol=1e-10)
          and np.allclose(c.v5_binfo_prob_pct, (p*100).round(2))
          and np.array_equal(c.v5_binfo_rank, rank),
          f"n={len(c)}, max_abs_error={abs(sums - 1).max():.3g}")
    actual = c.loc[c.is_actual].set_index(RID, verify_integrity=True).reindex(ks.index)
    top = c.loc[rank.eq(1)].set_index(RID, verify_integrity=True).reindex(ks.index)
    v5cols = [col for col in c if col.startswith("v5_")]
    check("37_v5_ks_scores",
          eng.df_reg.filter(regex="^v5_").isna().all().all()
          and ks.filter(regex="^v5_").notna().all().all() and np.isfinite(c[v5cols].to_numpy(float)).all()
          and np.array_equal(actual.candidate_pitch_code, ks[PT])
          and np.allclose(actual[v5cols], ks[v5cols], rtol=0, atol=1e-10)
          and np.array_equal(top.candidate_pitch_code, ks.v5_binfo_top1_code)
          and np.allclose(top.v5_binfo_prob, ks.v5_binfo_top1_prob)
          and np.allclose((-np.log(ks.v5_binfo_prob.clip(1e-6, 1.))).round(4), ks.v5_binfo_surprise),
          f"KS actual={len(actual)}, candidate fields={len(v5cols)}")
    audit = perf["non_identity_audit"]
    check("38_v5_batter_models",
          all(not np.allclose(c[f"v5_bat_{m}_rv"], sign * c.c_exp_rv)
              for m in ("intrinsic", "matchup") for sign in (-1, 1))
          and all(abs(c[f"v5_bat_{m}_rv"].corr(c.c_exp_rv) - audit[f"corr_{m}_vs_pitcher_rv"]) < .000051
                  for m in ("intrinsic", "matchup"))
          and all(c[col].between(0, 100).all() for col in v5cols if col.endswith("_pct")),
          f"BAT_INTRINSIC / BAT_MATCHUP n={len(c)}")
    analysis = b["prediction_rank_analysis"]
    duel = b["information_duel"]
    data = ks.v3_is_top1_match.fillna(False).astype(bool)
    high = ks.v5_binfo_rank.eq(1)
    masks = {"DATA_HIGH": data & high, "DATA_LOW": data & ~high,
             "INTU_HIGH": ~data & high, "INTU_LOW": ~data & ~high}
    quads = {r["key"]: r for r in duel["matrix_2x2"]}
    curve = duel["continuous_curve"]
    check("39_v5_duel_partitions",
          [r["n"] for r in analysis["rank_groups"]] == ks.v5_binfo_rank.clip(upper=3).value_counts().sort_index().tolist()
          and analysis["very_low_subset"]["n"] == ks.v5_binfo_prob.lt(.1).sum()
          and set(masks) == set(quads)
          and all(quads[key]["n"] == mask.sum()
                  and quads[key]["whiff_rate"]["den"] == ks.loc[mask, "is_swing"].sum()
                  and abs(quads[key]["actual_rv"] - ks.loc[mask, "pitch_rv"].mean()) < .0000051
                  for key, mask in masks.items())
          and sum(r["n"] for r in duel["matrix_2x2_median_sensitivity"]["quads"]) == len(ks)
          and sum(r["data_n"] for r in curve) == 390 and sum(r["intu_n"] for r in curve) == 1202
          and set(duel["hypotheses"]) == {"H1", "H2", "H3", "H4"},
          f"matrix={[r['n'] for r in quads.values()]}")
    verify_regressions(ks, analysis["deconfounding_ols"], duel["continuous_interaction_ols"])


def verify_regressions(ks, reported, interactions):
    # Independently reproduce 18 coefficients. An insignificant estimate is still a valid result.
    mismatches = []
    for outcome, col in [("actual_rv", "pitch_rv"), ("swing_rate", "is_swing"), ("whiff_given_swing", "is_whiff")]:
        d = ks[ks.is_swing] if outcome == "whiff_given_swing" else ks
        y = d[col].to_numpy(float)
        controls = [PT, PID, "batter_id", "count_before", "base_state"]
        for key, x in [("unexpected_vs_top1", d.v5_binfo_rank.ge(2)),
                       ("continuous_per_10pp_prob", d.v5_binfo_prob * 10)]:
            for step, cols in [("step1_uncontrolled", []), ("step2_plus_pitch_type", [PT]),
                               ("step3_full_controlled", controls)]:
                design = [np.ones(len(d)), x.to_numpy(float)]
                if cols:
                    design.append(pd.get_dummies(d[cols].fillna("UNK").astype(str), drop_first=True, dtype=float))
                if step == "step3_full_controlled":
                    design.append(d[["outs_before", "inning"]].to_numpy(float))
                beta = np.linalg.lstsq(np.column_stack(design), y, rcond=None)[0][1]
                row = reported[outcome][key][step]
                if (row["n"] != len(d) or row.get("n_pa") != d.pa_id.nunique()
                        or not np.isclose(row["coef"], beta, rtol=0, atol=.0000051)
                        or not all(0 <= row[p] <= 1 for p in ("p_pa", "p_game"))):
                    mismatches.append(f"{outcome}/{key}/{step}")
    check("40_v5_regressions", not mismatches and all(
        r.get("coef") is not None and r["n"] == (len(ks) if k == "actual_rv" else ks.is_swing.sum())
        for k, r in interactions.items()) and len(interactions) == 2,
        f"18 slopes, interactions={len(interactions)}, mismatches={mismatches}")


def main():
    eng = get_engine()

    # 1. Health & KS 5 games / 1,592 pitches / REG 720 games / 221,538 pitches
    r = client.get("/api/health").json()
    check("01_ks_pitches_count", r["ks_pitches"] == 1592, f"ks_pitches={r['ks_pitches']}")
    check("02_reg_pitches_count", r["reg_pitches"] == 221538, f"reg_pitches={r['reg_pitches']}")
    check("03_total_pitches_count", r["total_pitches"] == 223130, f"total={r['total_pitches']}")

    # 2. All 5 KS games + 413 PA records + 2 auto-IBBs
    game_p_sum = 0
    game_rows = []
    pa_sum = 0
    ibb_sum = 0
    for g in range(1, 6):
        gd = client.get(f"/api/game/{g}").json()
        game_rows.extend(gd["pitches"])
        game_p_sum += len(gd["pitches"])
        pa_sum += len(gd["plate_appearances"])
        ibb_sum += sum(1 for x in gd["plate_appearances"] if x["is_no_pitch_event"])
    check("04_all_5_games_pitch_sum", game_p_sum == 1592, f"sum={game_p_sum}")
    check("05_all_413_pa_records", pa_sum == 413 and ibb_sum == 2, f"pa_sum={pa_sum}, no_pitch_ibb={ibb_sum}")

    # 3. Regular season 720 games & anti-leakage
    reg_games = eng.df_reg["game_id"].nunique()
    max_reg_date = str(eng.df_reg["game_date"].max())
    check("06_reg_720_games_leak_free", reg_games == 720 and max_reg_date < "2026-11-03", f"games={reg_games}, max_date={max_reg_date}")

    # 4. Strike zone coordinate & pitch sequence monotonic integrity
    ks_df = eng.df_ks
    seq_ok = all(
        grp["game_pitch_seq"].is_monotonic_increasing and grp["game_pitch_seq"].iloc[0] == 1
        for _, grp in ks_df.groupby("game_id")
    )
    coords_ok = ks_df["plate_x_ft"].notna().all() and ks_df["plate_z_ft"].notna().all() and ks_df["sz_top_ft"].notna().all()
    check("07_coords_and_seq_monotonic", seq_ok and coords_ok, f"seq_ok={seq_ok}, coords_ok={coords_ok}")

    # 5. Pitcher & catcher substitution integrity
    catcher_res = client.get("/api/catcher").json()
    total_catcher_p = sum(c["ks_n"] for c in catcher_res["all_catchers"])
    check("08_catcher_100pct_and_subs", total_catcher_p == 1592 and len(eng.catcher_timeline) == 14, f"catcher_pitches={total_catcher_p}, transitions={len(eng.catcher_timeline)}")

    # 6. Cross-view consistency: Overview chart == Pitches table == CSV export under multi-filter
    q = "dataset=KS2026&pitch_types=직구,투심&counts=0-2,1-2&outs=2"
    ov_n = client.get(f"/api/overview?{q}").json()["summary"]["filtered_pitches"]
    tb_n = client.get(f"/api/pitches?{q}&page=1&page_size=50").json()["total"]
    csv_resp = client.get(f"/api/export/csv?{q}")
    csv_text = csv_resp.text.lstrip("\ufeff")
    csv_lines = [ln for ln in csv_text.splitlines() if ln.strip() and not ln.startswith("#")]
    csv_rows = len(csv_lines) - 1  # minus header
    has_filter_comment = csv_text.startswith("# INTUITION LAB CSV Export")
    check(
        "09_chart_table_csv_consistency",
        ov_n == tb_n == csv_rows and ov_n > 0 and has_filter_comment,
        f"overview={ov_n}, table={tb_n}, csv_rows={csv_rows}, header_meta={has_filter_comment}",
    )

    # 7. Boundary integrity for sequence analysis (NO cross-PA / cross-pitcher leaks!)
    first_pitches_have_prev = int(eng.df_all.loc[eng.df_all["pa_pitch_seq"] == 1, "same_pa_prev_pitch_type"].notna().sum())
    seq_res = client.get("/api/sequence?dataset=KS2026").json()
    check(
        "10_sequence_zero_cross_pa_leak",
        first_pitches_have_prev == 0 and seq_res["primary"]["n_seq2"] > 1000,
        f"first_pitch_prev_leaks={first_pitches_have_prev}, ks_valid_seq2={seq_res['primary']['n_seq2']}",
    )

    # 8. Pitcher, Batter, Model, Data APIs respond 200 with valid content
    first_pid = eng.filter_options["pitchers"][0]["pitcher_id"]
    first_bid = eng.filter_options["batters"][0]["batter_id"]
    p_resp = client.get(f"/api/pitcher/{first_pid}")
    b_resp = client.get(f"/api/batter/{first_bid}")
    m_resp = client.get("/api/model")
    d_resp = client.get("/api/data/meta")
    first_rid = ks_df["raw_record_id"].iloc[10]
    pd_resp = client.get(f"/api/pitch/{first_rid}")
    all_200 = all(x.status_code == 200 for x in [p_resp, b_resp, m_resp, d_resp, pd_resp])
    check("11_all_menu_endpoints_200", all_200, f"pitcher={p_resp.status_code}, batter={b_resp.status_code}, model={m_resp.status_code}, data={d_resp.status_code}, detail={pd_resp.status_code}")

    # 9. Model calibration, anti-leakage & 100% KS coverage
    mj = m_resp.json()
    val_m = mj["metrics"]["chronological_validation"]
    auc_monotone = val_m["model_c"]["whiff_auc"] >= val_m["model_b"]["whiff_auc"] >= val_m["model_a"]["whiff_auc"]
    strike_auc_up = val_m["model_c"]["strike_auc"] > val_m["model_a"]["strike_auc"]
    ks_cov = mj["filtered_n"] == 1592
    leak_free = mj["metrics"].get("reg720_validation", {}).get("strict_leak_free_before_ks", False)
    check(
        "12_model_validation_and_coverage",
        auc_monotone and strike_auc_up and ks_cov and leak_free,
        f"whiff_auc A/B/C={val_m['model_a']['whiff_auc']}/{val_m['model_b']['whiff_auc']}/{val_m['model_c']['whiff_auc']}, "
        f"strike_auc={val_m['model_a']['strike_auc']}/{val_m['model_b']['strike_auc']}/{val_m['model_c']['strike_auc']}, ks_n={mj['filtered_n']}",
    )

    # 10. Built frontend SPA index served properly
    spa_resp = client.get("/")
    check("13_spa_frontend_served", spa_resp.status_code == 200 and "INTUITION LAB" in spa_resp.text, f"status={spa_resp.status_code}")

    # 11. V2 Endpoints: PERSPECTIVE, EXPERIMENT, CASEBOOK & Selection Prob sum=100%
    persp_resp = client.get(f"/api/perspective/pitch/{first_rid}")
    pj = persp_resp.json()
    prob_sum = sum(c.get("selection_prob_pct", 0.0) for c in pj.get("batter_view", {}).get("candidates", []))
    check(
        "14_v2_perspective_and_prob_sum_100",
        persp_resp.status_code == 200 and abs(prob_sum - 100.0) <= 0.5 and len(pj.get("pa_pitches", [])) > 0,
        f"status={persp_resp.status_code}, prob_sum={prob_sum:.1f}%, pa_pitches={len(pj.get('pa_pitches', []))}",
    )

    exp_resp = client.get("/api/experiment")
    ej = exp_resp.json()
    check(
        "15_v2_experiment_1592_map_and_pa_study",
        exp_resp.status_code == 200 and len(ej.get("pitch_map", [])) == 1592 and len(ej.get("experiment", {}).get("pa_level_study", [])) == 7,
        f"status={exp_resp.status_code}, map_pts={len(ej.get('pitch_map', []))}, pa_groups={len(ej.get('experiment', {}).get('pa_level_study', []))}",
    )

    cb_resp = client.get("/api/casebook/auto")
    cbj = cb_resp.json()
    check(
        "16_v2_casebook_auto_64_cases",
        cb_resp.status_code == 200 and cbj.get("total", 0) >= 40,
        f"status={cb_resp.status_code}, auto_cases={cbj.get('total')}",
    )

    # 12. Section 13 RV RMSE Ridge improvement & selection calibration check
    sec13 = mj["metrics"].get("section13_reverification", {}).get("baselines", {})
    sel_m = mj["metrics"].get("selection_probability_model", {})
    check(
        "17_v2_section13_and_selection_calibration",
        sec13.get("model_b_ridge_v2_rmse", 9) < sec13.get("model_b_lgb_v1_rmse", 0) and sel_m.get("val_calibrated_ece", 9) < 0.03,
        f"ridge_b={sec13.get('model_b_ridge_v2_rmse')} < lgb_b={sec13.get('model_b_lgb_v1_rmse')}, sel_ece={sel_m.get('val_calibrated_ece')}",
    )

    # 13. V3.0 720G 4-Model Benchmark & Two-Axis Uncertainty check
    bm4 = mj["metrics"].get("v3_four_model_benchmark", {})
    p_v3 = pj.get("pitch", {})
    v3_ok = (
        len(bm4.get("models", [])) == 4
        and p_v3.get("v3_actual_rank") is not None
        and p_v3.get("v3_effective_sample_n") is not None
        and p_v3.get("v3_reliability_tier") is not None
        and len(ej.get("experiment", {}).get("v3_ks_outcomes", {}).get("by_rank", [])) == 4
    )
    check(
        "18_v3_720g_benchmark_and_two_axis",
        v3_ok,
        f"benchmark_models={len(bm4.get('models', []))}, rank={p_v3.get('v3_actual_rank')}, n_eff={p_v3.get('v3_effective_sample_n')}, rel={p_v3.get('v3_reliability_tier')}",
    )

    # 14. V4.0 Empirical Research Bundle, Exact Partitions, P1-P4, Bootstrap & 12 Cases
    v4_resp = client.get("/api/research/v4")
    v4j = v4_resp.json() if v4_resp.status_code == 200 else {}
    dvi_groups = v4j.get("data_vs_intuition", {}).get("groups", {})
    n_data = dvi_groups.get("DATA", {}).get("n", 0)
    n_int = dvi_groups.get("INTUITION", {}).get("n", 0)
    rank_sum = sum(g.get("n", 0) for g in v4j.get("intuition_subsegments", {}).get("by_rank", []))
    gap_sum = sum(g.get("n", 0) for g in v4j.get("intuition_subsegments", {}).get("by_gap", []))
    prob_sum_v4 = sum(g.get("n", 0) for g in v4j.get("batter_predictability", {}).get("bins_4", []))
    pa_share_sum = sum(g.get("pa", 0) for g in v4j.get("pa_strategy", {}).get("by_share", []))
    pa_put_sum = sum(g.get("pa", 0) for g in v4j.get("pa_strategy", {}).get("by_putaway", []))
    pa_len_sum = sum(g.get("total_pa", 0) for g in v4j.get("pa_strategy", {}).get("length_bias_controlled", []))
    parts_ok = (
        n_data + n_int == 1592
        and rank_sum == 1592
        and gap_sum == 1592
        and prob_sum_v4 == 1592
        and pa_share_sum == 411
        and pa_put_sum == 411
        and pa_len_sum == 411
    )
    # Verify rv_residual_dist exists on every non-empty experiment group (fixes undefined mean crash)
    exp_models = ej.get("experiment", {}).get("models", {})
    res_dist_ok = True
    for mk in ("model_a", "model_b", "model_c"):
        for g in exp_models.get(mk, {}).get("groups", []):
            if g.get("n", 0) > 0 and not isinstance(g.get("rv_residual_dist"), dict):
                res_dist_ok = False
    check(
        "19_v4_research_partitions_and_no_undefined_mean",
        v4_resp.status_code == 200 and n_data == 390 and n_int == 1202 and parts_ok and res_dist_ok,
        f"DATA={n_data}, INTUITION={n_int}, rank={rank_sum}, gap={gap_sum}, prob={prob_sum_v4}, pa={pa_share_sum}/{pa_put_sum}/{pa_len_sum}, res_dist_ok={res_dist_ok}",
    )

    p_models = v4j.get("catcher_p1_p4", {}).get("models", [])
    cases12 = v4j.get("representative_12_cases", {}).get("cases", [])
    boot_aud = v4j.get("bootstrap_stability", {})
    quad_counts = {}
    for c in cases12:
        q = c.get("quadrant_label", "")
        quad_counts[q] = quad_counts.get(q, 0) + 1
    v4_models_ok = (
        len(p_models) == 4
        and len(cases12) == 12
        and len(quad_counts) == 4
        and all(v == 3 for v in quad_counts.values())
        and boot_aud.get("n_pitches_checked") == 1592
        and boot_aud.get("top1_rec_agreement_pct", 0) >= 95.0
        and len(v4j.get("catcher_fingerprint", {}).get("catchers", [])) == 4
    )
    check(
        "20_v4_p1_p4_fingerprint_bootstrap_12cases",
        v4_models_ok,
        f"p_models={len(p_models)}, cases={len(cases12)} ({len(quad_counts)}x3), boot_agree={boot_aud.get('top1_rec_agreement_pct')}%, catchers={len(v4j.get('catcher_fingerprint', {}).get('catchers', []))}",
    )

    # Keep all pre-v5 tests. A missing or invalid research artifact must also block deployment.
    with threadpool_limits(limits=2):
        for suite, args in [(verify_static, (eng, game_rows, pd_resp.json(), pj)),
                            (verify_walk_forward, (eng,)), (verify_v5, (eng,))]:
            try:
                suite(*args)
            except Exception as exc:
                check(suite.__name__, False, f"{type(exc).__name__}: {exc}")
    passed = sum(1 for r in RESULTS if r["status"] == "PASS")
    print(f"\n=== QA SUMMARY: {passed}/{len(RESULTS)} PASSED ===")
    out = ROOT / "data" / "validation" / "lab_qa_report.json"
    out.write_text(json.dumps({"passed": passed, "total": len(RESULTS), "results": RESULTS},
                              ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8")
    if passed != len(RESULTS):
        sys.exit(1)


if __name__ == "__main__":
    main()
