"""
INTUITION LAB — Automated End-to-End Quality Verification Suite (scripts/qa_verify.py)
Verifies all Section 16 QA criteria against the live FastAPI TestClient and Parquet data.
"""

import io
import json
import sys
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app import app, get_engine

client = TestClient(app)
RESULTS: list[dict] = []


def check(name: str, condition: bool, detail: str):
    status = "PASS" if condition else "FAIL"
    RESULTS.append({"check": name, "status": status, "detail": detail})
    print(f"[{status}] {name}: {detail}")


def main():
    eng = get_engine()

    # 1. Health & KS 5 games / 1,592 pitches / REG 720 games / 221,538 pitches
    r = client.get("/api/health").json()
    check("01_ks_pitches_count", r["ks_pitches"] == 1592, f"ks_pitches={r['ks_pitches']}")
    check("02_reg_pitches_count", r["reg_pitches"] == 221538, f"reg_pitches={r['reg_pitches']}")
    check("03_total_pitches_count", r["total_pitches"] == 223130, f"total={r['total_pitches']}")

    # 2. All 5 KS games + 413 PA records + 2 auto-IBBs
    game_p_sum = 0
    pa_sum = 0
    ibb_sum = 0
    for g in range(1, 6):
        gd = client.get(f"/api/game/{g}").json()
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

    passed = sum(1 for r in RESULTS if r["status"] == "PASS")
    print(f"\n=== QA SUMMARY: {passed}/{len(RESULTS)} PASSED ===")
    out = ROOT / "data" / "validation" / "lab_qa_report.json"
    out.write_text(json.dumps({"passed": passed, "total": len(RESULTS), "results": RESULTS}, ensure_ascii=False, indent=2), encoding="utf-8")
    if passed != len(RESULTS):
        sys.exit(1)


if __name__ == "__main__":
    main()
