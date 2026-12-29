import { WalkForwardPanel } from "../components/WalkForwardPanel";
import React, { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ErrorBar,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import { apiGet, filtersToQueryParams } from "../api/client";
import { useLab } from "../context/FilterContext";
import { FilterBar } from "../components/FilterBar";
import { ChartCard } from "../components/ChartCard";
import { CollapsibleNote } from "../components/CollapsibleNote";
import { fmtNum, fmtRate, MODEL_CATEGORY_META } from "../constants/pitches";

export const ExperimentPage: React.FC = () => {
  const { filters, updateFilters, jumpToPerspective } = useLab();
  const [data, setData] = useState<any>(null);
  const [subTab, setSubTab] = useState<"wf" | "v3_study" | "outcomes" | "pitchmap" | "pa_study">("wf");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    apiGet<any>("/api/experiment", filtersToQueryParams(filters))
      .then(setData)
      .catch(console.error)
      .finally(() => setLoading(false));
  }, [filters]);

  if (loading && !data) {
    return <div className="p-8 text-xs font-mono text-slate-400">EXPERIMENT 데이터 로딩 중...</div>;
  }
  if (!data) return null;

  const mk = filters.model_key;
  const expM = data.experiment?.by_model?.[mk];
  const v3ks = data.experiment?.v3_ks_outcomes;
  const v4r = data.experiment?.v4_research;
  const shift272 = data.experiment?.shift_272_vs_720;
  const groups = expM?.groups || {};
  const adj = expM?.condition_adjusted_divergent_vs_aligned || {};
  const surpRows = expM?.surprise_vs_outcome || [];
  const paStudy = data.experiment?.pa_level_study || [];

  // Build CI chart data for RV distribution comparison (Section 11-E: mean + 95% CI, not mean only!)
  const rvCiChart = ["aligned", "uncertain", "divergent"]
    .filter((k) => groups[k]?.n > 0)
    .map((k) => {
      const d = groups[k].rv_dist;
      const mean100 = d.mean != null ? Number((d.mean * 100).toFixed(2)) : 0;
      const lo100 = d.ci_lo != null ? Number((d.ci_lo * 100).toFixed(2)) : 0;
      const hi100 = d.ci_hi != null ? Number((d.ci_hi * 100).toFixed(2)) : 0;
      return {
        key: k,
        label: `${MODEL_CATEGORY_META[k]?.short} (n=${groups[k].n})`,
        mean100,
        err: [Math.max(0, mean100 - lo100), Math.max(0, hi100 - mean100)],
        ciStr: `[${lo100}, ${hi100}]`,
        iqrStr: `Q25:${(d.q25 * 100).toFixed(1)} / Med:${(d.median * 100).toFixed(1)} / Q75:${(d.q75 * 100).toFixed(1)}`,
        color: MODEL_CATEGORY_META[k]?.color,
      };
    });

  // 1,592-pitch map points (Section 11-A)
  const mapPoints = (data.pitch_map || []).map((p: any) => ({
    ...p,
    x: p[`${mk}_diff`] != null ? Number((p[`${mk}_diff`] * 100).toFixed(2)) : 0, // Expected RV gap * 100
    y: p[`${mk}_res`] != null ? Number((p[`${mk}_res`] * 100).toFixed(2)) : 0,   // Actual - Predicted RV residual * 100
    cat: p[`${mk}_cat`],
  }));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <div className="text-xs font-mono uppercase tracking-widest text-indigo-400 font-bold">
            03 · EXPERIMENT — DATA vs INTUITION 실제 성과 & 타석 단위 연구
          </div>
          <h1 className="text-xl font-black tracking-tight text-slate-900 dark:text-white">
            정량 모델과 다른 선택은 실제로 어떤 결과를 가져왔는가?
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Model A / B / C selector */}
          <div hidden={subTab==="wf"} className={(subTab==="wf"?"hidden ":"flex ")+"items-center bg-slate-100 dark:bg-[#0f1623] p-0.5 rounded border border-slate-200 dark:border-slate-800 text-xs font-mono"}>
            {(["a", "b", "c"] as const).map((k) => (
              <button
                key={k}
                onClick={() => updateFilters({ model_key: k })}
                className={`px-2.5 py-1 rounded ${mk === k ? "bg-indigo-600 text-white font-bold" : "text-slate-400"}`}
              >
                Model {k.toUpperCase()}
              </button>
            ))}
          </div>

          {/* Focused Sub-tabs to prevent overload */}
          <div className="flex flex-wrap items-center bg-slate-100 dark:bg-[#161f30] p-1 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-mono">
            {[
              ["wf", "정규시즌 비교"],
              ["v3_study", "720G 순위·ΔRV·확률별"],
              ["outcomes", "일치·불일치 (보정)"],
              ["pitchmap", `투구 지도 (${mapPoints.length}구)`],
              ["pa_study", "타석 볼배합 (7유형)"],
            ].map(([id, lbl]) => (
              <button
                key={id}
                onClick={() => setSubTab(id as any)}
                className={`px-3 py-1.5 rounded-md ${subTab === id ? "bg-sky-600 text-white font-bold" : "text-slate-400 hover:text-white"}`}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>
      </div>

      <CollapsibleNote title="관측 편향 · 해석 주의 보기">
        <p>
          <strong>관측 데이터 선택 편향 주의:</strong> {data.experiment?.caveats?.selection_bias} 모든 수치에 표본 수(n)와 95% 신뢰구간(CI)을 병기하며, 조건 보정 결과도 인과적 효과로 단정하지 않습니다.
        </p>
      </CollapsibleNote>

      {subTab === "wf" ? <WalkForwardPanel /> : <FilterBar filteredCount={data.filtered_n} totalLabel="KS 평가 투구" />}

      {/* ============================================================== */}
      {/* TAB 0: SECTION 6 — 720G v3.0 RANK / ΔRV / PROB / 3-PERSPECTIVE */}
      {/* ============================================================== */}
      {subTab === "v3_study" && v3ks && (
        <div className="space-y-4">
          {/* Top-1 Match vs Non-Match + Condition-Adjusted Summary */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
            <ChartCard
              title="실제 선택 순위별 실제 성과 (720G 8계층 모델 · KS 1,592구)"
              subtitle="실제 관측 성과(FACT)이며 반사실적 추정치와 분리 표기 · 음수 RV가 투수 유리"
              filename="exp_v3_by_rank"
              className="lg:col-span-7"
            >
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm font-mono tabular-nums whitespace-nowrap">
                  <thead className="border-b border-slate-200 dark:border-slate-700 text-xs text-slate-400">
                    <tr>
                      <th className="py-2 px-2">모델 내 순위</th>
                      <th className="py-2 px-2 text-right">n</th>
                      <th className="py-2 px-2 text-right">헛스윙률</th>
                      <th className="py-2 px-2 text-right">스트라이크율</th>
                      <th className="py-2 px-2 text-right">실제 RV [95% CI]</th>
                      <th className="py-2 px-2 text-right">평균 선택확률</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                    {(v3ks.by_rank || []).map((r: any) => (
                      <tr key={r.label} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                        <td className="py-2 px-2 font-sans font-bold text-slate-900 dark:text-white">{r.label}</td>
                        <td className="py-2 px-2 text-right font-bold">{r.n}</td>
                        <td className="py-2 px-2 text-right text-sky-400">{fmtRate(r.whiff_rate)}</td>
                        <td className="py-2 px-2 text-right">{fmtRate(r.strike_rate)}</td>
                        <td className="py-2 px-2 text-right">
                          <span className={r.rv_dist?.mean < 0 ? "text-emerald-400 font-bold" : "text-rose-400 font-bold"}>
                            {fmtNum(r.rv_dist?.mean, 4)}
                          </span>{" "}
                          <span className="text-xs text-slate-400">
                            [{fmtNum(r.rv_dist?.ci_lo, 4)}, {fmtNum(r.rv_dist?.ci_hi, 4)}]
                          </span>
                        </td>
                        <td className="py-2 px-2 text-right text-amber-300">{r.mean_sel_prob_pct ?? "—"}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </ChartCard>

            <ChartCard
              title="축 B 추정 신뢰도 등급별 실제 성과 (전 투구 포함)"
              subtitle="불확실하거나 표본이 적은 투구도 제외하지 않고 신뢰도 등급별로 분리 관찰"
              filename="exp_v3_by_reliability"
              className="lg:col-span-5"
            >
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm font-mono tabular-nums whitespace-nowrap">
                  <thead className="border-b border-slate-200 dark:border-slate-700 text-xs text-slate-400">
                    <tr>
                      <th className="py-2 px-2">신뢰도 등급</th>
                      <th className="py-2 px-2 text-right">n</th>
                      <th className="py-2 px-2 text-right">평균 n_eff</th>
                      <th className="py-2 px-2 text-right">헛스윙률</th>
                      <th className="py-2 px-2 text-right">실제 RV</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                    {(v3ks.by_reliability || []).map((r: any) => (
                      <tr key={r.label}>
                        <td className="py-2 px-2 font-sans font-bold text-slate-900 dark:text-white">{r.label}</td>
                        <td className="py-2 px-2 text-right font-bold">{r.n}</td>
                        <td className="py-2 px-2 text-right text-sky-400">{r.mean_n_eff ?? "—"}</td>
                        <td className="py-2 px-2 text-right">{fmtRate(r.whiff_rate)}</td>
                        <td className="py-2 px-2 text-right">{fmtNum(r.rv_dist?.mean, 4)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </ChartCard>
          </div>

          {/* Expected RV Gap Bins + Selection Probability Bins */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
            <ChartCard
              title="기대 성과 차이(ΔRV) 구간별 실제 성과"
              subtitle="최우선 추천 대비 기대 RV 차이가 클수록 실제 관측 성과가 달라지는지 검증"
              filename="exp_v3_by_gap"
            >
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm font-mono tabular-nums whitespace-nowrap">
                  <thead className="border-b border-slate-200 dark:border-slate-700 text-xs text-slate-400">
                    <tr>
                      <th className="py-2 px-2">기대 RV 차이 구간</th>
                      <th className="py-2 px-2 text-right">n</th>
                      <th className="py-2 px-2 text-right">헛스윙률</th>
                      <th className="py-2 px-2 text-right">실제 RV [95% CI]</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                    {(v3ks.by_gap || []).map((r: any) => (
                      <tr key={r.label}>
                        <td className="py-2 px-2 font-sans font-bold">{r.label}</td>
                        <td className="py-2 px-2 text-right">{r.n}</td>
                        <td className="py-2 px-2 text-right text-sky-400">{fmtRate(r.whiff_rate)}</td>
                        <td className="py-2 px-2 text-right">
                          {fmtNum(r.rv_dist?.mean, 4)}{" "}
                          <span className="text-xs text-slate-400">[{fmtNum(r.rv_dist?.ci_lo, 4)}, {fmtNum(r.rv_dist?.ci_hi, 4)}]</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </ChartCard>

            <ChartCard
              title="구종 선택 확률 구간별 실제 성과 (720G 보정 모델)"
              subtitle="선택 확률은 과거 패턴 추정치이며 타자 심리가 아님"
              filename="exp_v3_by_sel_prob"
            >
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm font-mono tabular-nums whitespace-nowrap">
                  <thead className="border-b border-slate-200 dark:border-slate-700 text-xs text-slate-400">
                    <tr>
                      <th className="py-2 px-2">선택 확률 구간</th>
                      <th className="py-2 px-2 text-right">n</th>
                      <th className="py-2 px-2 text-right">헛스윙률</th>
                      <th className="py-2 px-2 text-right">실제 RV [95% CI]</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                    {(v3ks.by_sel_prob || []).map((r: any) => (
                      <tr key={r.label}>
                        <td className="py-2 px-2 font-sans font-bold">{r.label}</td>
                        <td className="py-2 px-2 text-right">{r.n}</td>
                        <td className="py-2 px-2 text-right text-amber-300">{fmtRate(r.whiff_rate)}</td>
                        <td className="py-2 px-2 text-right">
                          {fmtNum(r.rv_dist?.mean, 4)}{" "}
                          <span className="text-xs text-slate-400">[{fmtNum(r.rv_dist?.ci_lo, 4)}, {fmtNum(r.rv_dist?.ci_hi, 4)}]</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </ChartCard>
          </div>

          {/* 3-Perspective Independent Summaries + 272G -> 720G Pitcher Shift */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
            <ChartCard
              title="포수 관점 시퀀스 리프트 & 투수 구위 군집별 성과"
              subtitle="세 관점의 결과를 단일 점수로 합산하지 않고 독립 검증"
              filename="exp_v3_perspectives"
            >
              <div className="space-y-4">
                <div>
                  <div className="text-xs font-mono font-bold text-indigo-300 mb-1.5">포수 관점 · 2구 시퀀스 RV 리프트별 성과</div>
                  <table className="w-full text-left text-sm font-mono tabular-nums">
                    <thead className="border-b border-slate-200 dark:border-slate-700 text-xs text-slate-400">
                      <tr>
                        <th className="py-1.5 px-2">시퀀스 구분</th>
                        <th className="py-1.5 px-2 text-right">n</th>
                        <th className="py-1.5 px-2 text-right">헛스윙률</th>
                        <th className="py-1.5 px-2 text-right">실제 RV</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                      {(v3ks.perspectives?.catcher_seq_summary || []).map((r: any) => (
                        <tr key={r.label}>
                          <td className="py-1.5 px-2 font-sans font-bold">{r.label}</td>
                          <td className="py-1.5 px-2 text-right">{r.n}</td>
                          <td className="py-1.5 px-2 text-right text-sky-400">{fmtRate(r.whiff_rate)}</td>
                          <td className="py-1.5 px-2 text-right">{fmtNum(r.rv_dist?.mean, 4)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div>
                  <div className="text-xs font-mono font-bold text-sky-300 mb-1.5">투수 관점 · Level 3 구위 군집별 KS 성과</div>
                  <table className="w-full text-left text-sm font-mono tabular-nums">
                    <thead className="border-b border-slate-200 dark:border-slate-700 text-xs text-slate-400">
                      <tr>
                        <th className="py-1.5 px-2">구위 군집</th>
                        <th className="py-1.5 px-2 text-right">n</th>
                        <th className="py-1.5 px-2 text-right">헛스윙률</th>
                        <th className="py-1.5 px-2 text-right">실제 RV</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                      {(v3ks.perspectives?.pitcher_clusters || []).map((r: any) => (
                        <tr key={r.label}>
                          <td className="py-1.5 px-2 font-sans font-bold">{r.label}</td>
                          <td className="py-1.5 px-2 text-right">{r.n}</td>
                          <td className="py-1.5 px-2 text-right">{fmtRate(r.whiff_rate)}</td>
                          <td className="py-1.5 px-2 text-right">{fmtNum(r.rv_dist?.mean, 4)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </ChartCard>

            {shift272?.by_pitcher?.length > 0 && (
              <ChartCard
                title="272경기 vs 720경기 모델 투수별 추정 불확실성 변화"
                subtitle="720경기 확장 + 8계층 축소 추정 적용 전후 투수별 SE_diff 및 추천 구종 변경 건수"
                filename="exp_v3_shift_272_720"
              >
                <div className="overflow-x-auto max-h-[320px] overflow-y-auto">
                  <table className="w-full text-left text-sm font-mono tabular-nums whitespace-nowrap">
                    <thead className="sticky top-0 bg-white dark:bg-[#161f30] border-b border-slate-200 dark:border-slate-700 text-xs text-slate-400">
                      <tr>
                        <th className="py-2 px-2">투수</th>
                        <th className="py-2 px-2 text-right">KS구</th>
                        <th className="py-2 px-2 text-right">SE(272→720)</th>
                        <th className="py-2 px-2 text-right">변화%</th>
                        <th className="py-2 px-2 text-right">추천변경</th>
                        <th className="py-2 px-2 text-right">평균 n_eff</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                      {shift272.by_pitcher.slice(0, 14).map((r: any) => (
                        <tr key={r.pitcher_id}>
                          <td className="py-1.5 px-2 font-sans font-bold">{r.pitcher_name} <span className="text-xs text-slate-400">({r.team})</span></td>
                          <td className="py-1.5 px-2 text-right">{r.ks_n}</td>
                          <td className="py-1.5 px-2 text-right text-xs">{r.se_diff_272} → {r.se_diff_720}</td>
                          <td className={`py-1.5 px-2 text-right font-bold ${r.se_change_pct < 0 ? "text-emerald-400" : "text-amber-300"}`}>
                            {r.se_change_pct > 0 ? "+" : ""}{r.se_change_pct}%
                          </td>
                          <td className="py-1.5 px-2 text-right">{r.rec_changed_n}</td>
                          <td className="py-1.5 px-2 text-right text-sky-400">{r.mean_n_eff}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </ChartCard>
            )}
          </div>
        </div>
      )}

      {/* ============================================================== */}
      {/* TAB 1: OUTCOMES BY ALIGNMENT GROUP (SIMPLE + CONDITION-ADJUSTED) */}
      {/* ============================================================== */}
      {subTab === "outcomes" && expM && (
        <div className="space-y-3">
          {/* Simple Observed Outcomes Table across 4 groups */}
          <ChartCard
            title={`Model ${mk.toUpperCase()} 선택 분류별 실제 관측 성과 (단순 집계 · 한국시리즈 1,592구)`}
            subtitle="RV는 타자 관점 기대실점 변화(음수일수록 투수 유리) · 95% 부트스트랩 신뢰구간 및 사분위 포함"
            filename={`experiment_outcomes_${mk}`}
          >
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm font-mono tabular-nums whitespace-nowrap">
                <thead className="border-b border-slate-200 dark:border-slate-800 text-xs text-slate-400">
                  <tr>
                    <th className="py-2 px-2">연구 그룹</th>
                    <th className="py-2 px-2 text-right">투구수(n)</th>
                    <th className="py-2 px-2 text-right">헛스윙률</th>
                    <th className="py-2 px-2 text-right">스윙률</th>
                    <th className="py-2 px-2 text-right">스트라이크율</th>
                    <th className="py-2 px-2 text-right">볼률</th>
                    <th className="py-2 px-2 text-right">존 내%</th>
                    <th className="py-2 px-2 text-right">결정구 삼진률</th>
                    <th className="py-2 px-2 text-right">실제 RV [95% CI]</th>
                    <th className="py-2 px-2 text-right">예측대비 RV 잔차</th>
                    <th className="py-2 px-2 text-right">평균 Surprise</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                  {["aligned", "uncertain", "divergent", "insufficient_data"].map((k) => {
                    const g = groups[k];
                    if (!g || g.n === 0) return null;
                    return (
                      <tr key={k}>
                        <td className="py-2 px-2 font-sans">
                          <span className={`px-2 py-0.5 rounded border text-xs font-bold ${MODEL_CATEGORY_META[k]?.badgeClass}`}>
                            {MODEL_CATEGORY_META[k]?.label}
                          </span>
                        </td>
                        <td className="py-2 px-2 text-right font-bold">{g.n}</td>
                        <td className="py-2 px-2 text-right">{fmtRate(g.whiff_rate)}</td>
                        <td className="py-2 px-2 text-right">{fmtRate(g.swing_rate)}</td>
                        <td className="py-2 px-2 text-right">{fmtRate(g.strike_rate)}</td>
                        <td className="py-2 px-2 text-right">{fmtRate(g.ball_rate)}</td>
                        <td className="py-2 px-2 text-right">{fmtRate(g.in_zone_rate)}</td>
                        <td className="py-2 px-2 text-right">{fmtRate(g.putaway_so_rate)}</td>
                        <td className="py-2 px-2 text-right">
                          <strong>{fmtNum(g.rv_dist.mean, 4)}</strong>{" "}
                          <span className="text-xs text-slate-400">[{fmtNum(g.rv_dist.ci_lo, 4)}, {fmtNum(g.rv_dist.ci_hi, 4)}]</span>
                        </td>
                        <td className="py-2 px-2 text-right">
                          {fmtNum(g.rv_residual_dist?.mean ?? g.residual_dist?.mean, 4)}
                        </td>
                        <td className="py-2 px-2 text-right text-amber-400">{fmtNum(g.mean_surprise, 2)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </ChartCard>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
            {/* Distribution + 95% CI ErrorBar Chart (Section 11-E) */}
            <ChartCard
              title="그룹별 실제 투구 RV 평균 및 95% 부트스트랩 신뢰구간 (×100)"
              subtitle="음수일수록 투수에게 유리 · 평균뿐 아니라 신뢰구간(오차막대) 및 IQR 확인"
              filename={`experiment_ci_${mk}`}
              className="lg:col-span-6"
            >
              <div className="h-[220px]">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={rvCiChart} margin={{ top: 14, right: 16, left: -10, bottom: 4 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" opacity={0.4} />
                    <XAxis dataKey="label" tick={{ fontSize: 12, fill: "#94a3b8" }} />
                    <YAxis tick={{ fontSize: 12, fill: "#94a3b8" }} />
                    <ReferenceLine y={0} stroke="#64748b" />
                    <Tooltip
                      contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 13 }}
                      formatter={(v: any, _: any, p: any) => [`${v} (95% CI ${p.payload.ciStr}) | ${p.payload.iqrStr}`, "실제 RV ×100"]}
                    />
                    <Bar dataKey="mean100" radius={[4, 4, 0, 0]}>
                      {rvCiChart.map((d) => (
                        <Cell key={d.key} fill={d.color} fillOpacity={0.85} />
                      ))}
                      <ErrorBar dataKey="err" width={6} strokeWidth={2} stroke="#f8fafc" />
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </ChartCard>

            {/* Condition-Adjusted Fixed-Effect OLS Comparison */}
            <ChartCard
              title="조건 보정 비교: 모델 불일치 vs 모델 일치 (동일 투수·좌우·카운트·득점권·이닝 통제)"
              subtitle="HC3 강건 표준오차 기반 OLS 고정효과 추정 (인과적 효과가 아닌 조건부 관측 차이)"
              filename={`experiment_adjusted_${mk}`}
              className="lg:col-span-6"
            >
              <div className="space-y-2.5 text-xs font-mono">
                {Object.entries(adj).map(([k, v]: any) => (
                  <div key={k} className="p-2.5 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-800">
                    <div className="flex justify-between items-center">
                      <span className="font-sans font-bold text-slate-900 dark:text-white">{v.label}</span>
                      <span className="text-xs text-slate-400">n={v.n} · p={v.p_value}</span>
                    </div>
                    <div className="mt-1 flex items-center justify-between">
                      <span>불일치 − 일치 보정 계수:</span>
                      <strong className={v.p_value < 0.05 ? "text-amber-400" : "text-slate-300"}>
                        {v.divergent_vs_aligned_coef > 0 ? "+" : ""}{v.divergent_vs_aligned_coef} (SE ±{v.se})
                      </strong>
                    </div>
                    <div className="text-xs text-slate-400 mt-0.5">
                      95% CI: [{v.ci_lo}, {v.ci_hi}] · 통제: {v.controls}
                    </div>
                  </div>
                ))}
              </div>
            </ChartCard>
          </div>

          {/* Predictability (Surprise Index Quartiles) vs Actual Outcome */}
          <ChartCard
            title="예측 가능성(Surprise Index 4분위)과 실제 성과 간 관계 검증"
            subtitle="Surprise Index = -ln P(실제 구종) · 높을수록 관측 패턴상 의외의 구종 (타자가 실제로 놀랐다고 단정 금지)"
            filename={`experiment_surprise_${mk}`}
          >
            <table className="w-full text-left text-sm font-mono tabular-nums">
              <thead className="border-b border-slate-200 dark:border-slate-800 text-xs text-slate-400">
                <tr>
                  <th className="py-1.5 px-2">Surprise 분위</th>
                  <th className="py-1.5 px-2 text-right">표본(n)</th>
                  <th className="py-1.5 px-2 text-right">평균 선택확률</th>
                  <th className="py-1.5 px-2 text-right">평균 Surprise</th>
                  <th className="py-1.5 px-2 text-right">헛스윙률</th>
                  <th className="py-1.5 px-2 text-right">스트라이크율</th>
                  <th className="py-1.5 px-2 text-right">실제 RV [95% CI]</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                {surpRows.map((r: any) => (
                  <tr key={r.quartile}>
                    <td className="py-1.5 px-2 font-sans font-bold">{r.quartile}</td>
                    <td className="py-1.5 px-2 text-right">{r.n}</td>
                    <td className="py-1.5 px-2 text-right text-sky-400">{r.mean_prob_pct}%</td>
                    <td className="py-1.5 px-2 text-right text-amber-400">{r.mean_surprise}</td>
                    <td className="py-1.5 px-2 text-right">{fmtRate(r.whiff_rate)}</td>
                    <td className="py-1.5 px-2 text-right">{fmtRate(r.strike_rate)}</td>
                    <td className="py-1.5 px-2 text-right">
                      {fmtNum(r.rv_dist.mean, 4)} <span className="text-xs text-slate-400">[{fmtNum(r.rv_dist.ci_lo, 4)}, {fmtNum(r.rv_dist.ci_hi, 4)}]</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ChartCard>
        </div>
      )}

      {/* ============================================================== */}
      {/* TAB 2: SECTION 11-A ALL 1,592 PITCHES MAP                      */}
      {/* ============================================================== */}
      {subTab === "pitchmap" && (
        <ChartCard
          title={`한국시리즈 전체 투구 지도 (${mapPoints.length}구 · Model ${mk.toUpperCase()} 기준)`}
          subtitle="X축: 모델 추천과 실제 선택의 기대 RV 차이(×100) · Y축: 실제 성과와 예측 성과의 잔차(×100, 음수=투수 호성과) · 점 클릭 시 3관점 분석으로 이동"
          filename={`experiment_pitchmap_${mk}`}
        >
          <div className="h-[460px]">
            <ResponsiveContainer width="100%" height="100%">
              <ScatterChart margin={{ top: 14, right: 24, bottom: 20, left: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" opacity={0.4} />
                <XAxis
                  type="number"
                  dataKey="x"
                  name="기대RV 차이(×100)"
                  tick={{ fontSize: 12, fill: "#94a3b8" }}
                  label={{ value: "모델 추천 대비 기대 RV 차이 (클수록 모델과 다른 선택)", position: "bottom", fill: "#94a3b8", fontSize: 13 }}
                />
                <YAxis
                  type="number"
                  dataKey="y"
                  name="실제-예측 잔차(×100)"
                  tick={{ fontSize: 12, fill: "#94a3b8" }}
                  label={{ value: "실제−예측 RV 잔차 (음수=투수 호성과)", angle: -90, position: "insideLeft", fill: "#94a3b8", fontSize: 13 }}
                />
                <ZAxis range={[28, 28]} />
                <ReferenceLine y={0} stroke="#64748b" strokeDasharray="4 4" />
                <Tooltip
                  contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 13 }}
                  content={({ active, payload }) => {
                    if (!active || !payload?.length) return null;
                    const p = payload[0].payload;
                    return (
                      <div className="bg-[#162033] text-slate-100 border border-slate-500 rounded-lg p-3 text-sm font-mono space-y-1 shadow-xl">
                        <div className="font-sans font-bold text-white">
                          {p.series_game}차전 {p.inning}{p.top_bot === "TOP" ? "초" : "말"} · {p.pitcher_name} vs {p.batter_name}
                        </div>
                        <div>{p.pitch_type} {p.speed_kmh}km/h ({p.count_before}) · {p.pitch_result_text}</div>
                        <div className="text-sky-400">기대ΔRV: +{p.x} / 잔차: {p.y > 0 ? `+${p.y}` : p.y}</div>
                        <div className="text-amber-400">선택확률 {p.selection_prob_pct}% · Surprise {p.surprise_index}</div>
                        <div className="text-xs text-emerald-400 font-sans pt-0.5">클릭 → 3관점 분석(PERSPECTIVE) 열기</div>
                      </div>
                    );
                  }}
                />
                <Scatter
                  data={mapPoints}
                  className="cursor-pointer"
                  onClick={(pt: any) => pt?.raw_record_id && jumpToPerspective(pt.raw_record_id)}
                >
                  {mapPoints.map((p: any) => (
                    <Cell
                      key={p.raw_record_id}
                      fill={MODEL_CATEGORY_META[p.cat]?.color || "#64748b"}
                      fillOpacity={0.72}
                    />
                  ))}
                </Scatter>
              </ScatterChart>
            </ResponsiveContainer>
          </div>
          <div className="flex justify-center gap-4 text-sm font-mono mt-1">
            {["aligned", "uncertain", "divergent"].map((k) => (
              <span key={k} className="inline-flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: MODEL_CATEGORY_META[k]?.color }} />
                {MODEL_CATEGORY_META[k]?.label}
              </span>
            ))}
          </div>
        </ChartCard>
      )}

      {/* ============================================================== */}
      {/* TAB 3: SECTION 10 PA-LEVEL FULL SEQUENCE STUDY                 */}
      {/* ============================================================== */}
      {subTab === "pa_study" && (
        <div className="space-y-4">
          {v4r?.pa_strategy?.length_bias_controlled && (
            <ChartCard
              title="타석 길이 편향 통제 비교 (1~2구 / 3~4구 / 5구 이상 · 411 투구 타석)"
              subtitle={v4r.pa_strategy.caveat}
              filename="experiment_pa_length_bias"
            >
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm font-mono tabular-nums whitespace-nowrap">
                  <thead className="border-b border-slate-200 dark:border-slate-700 text-xs text-slate-400">
                    <tr>
                      <th className="py-2 px-2">타석 길이</th>
                      <th className="py-2 px-2 text-right">전체 PA</th>
                      <th className="py-2 px-2 text-right">DATA 비중↑ (PA · OPS · RV)</th>
                      <th className="py-2 px-2 text-right">INTU 비중↑ (PA · OPS · RV)</th>
                      <th className="py-2 px-2 text-right">결정구 DATA (PA · 삼진% · OPS)</th>
                      <th className="py-2 px-2 text-right">결정구 INTU (PA · 삼진% · OPS)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                    {v4r.pa_strategy.length_bias_controlled.map((row: any) => (
                      <tr key={row.len_bin}>
                        <td className="py-2 px-2 font-sans font-bold text-slate-900 dark:text-white">{row.len_bin}</td>
                        <td className="py-2 px-2 text-right font-bold">{row.total_pa}</td>
                        <td className="py-2 px-2 text-right">{row.data_heavy.pa}PA · {row.data_heavy.ops ?? "—"} · {fmtNum(row.data_heavy.mean_pa_rv, 3)}</td>
                        <td className="py-2 px-2 text-right">{row.intuition_heavy.pa}PA · {row.intuition_heavy.ops ?? "—"} · {fmtNum(row.intuition_heavy.mean_pa_rv, 3)}</td>
                        <td className="py-2 px-2 text-right text-emerald-400">{row.putaway_data.pa}PA · K {row.putaway_data.so_rate?.pct ?? "—"}% · {row.putaway_data.ops ?? "—"}</td>
                        <td className="py-2 px-2 text-right text-sky-400">{row.putaway_intuition.pa}PA · K {row.putaway_intuition.so_rate?.pct ?? "—"}% · {row.putaway_intuition.ops ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </ChartCard>
          )}
          <ChartCard
            title="타석 단위 전체 볼배합 유형별 실제 성과 비교 (한국시리즈 투구 타석 411 PA)"
            subtitle="투구 단위 기대값의 단순 합산을 최적 전체 볼배합이라고 주장하지 않으며, 순차적 동적 최적화는 별도 실험 모델 영역으로 구분합니다"
            filename="experiment_pa_study"
          >
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm font-mono tabular-nums">
              <thead className="border-b border-slate-200 dark:border-slate-800 text-xs text-slate-400">
                <tr>
                  <th className="py-2 px-2">타석 볼배합 유형</th>
                  <th className="py-2 px-2">분류 기준</th>
                  <th className="py-2 px-2 text-right">타석(PA)</th>
                  <th className="py-2 px-2 text-right">평균 투구수</th>
                  <th className="py-2 px-2 text-right">피타율(BA)</th>
                  <th className="py-2 px-2 text-right">피출루율(OBP)</th>
                  <th className="py-2 px-2 text-right">피OPS</th>
                  <th className="py-2 px-2 text-right">삼진율</th>
                  <th className="py-2 px-2 text-right">볼넷율</th>
                  <th className="py-2 px-2 text-right">평균 Surprise</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                {paStudy.map((r: any) => (
                  <tr key={r.label} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                    <td className="py-2 px-2 font-sans font-bold text-slate-900 dark:text-white">{r.label}</td>
                    <td className="py-2 px-2 font-sans text-sm text-slate-400">{r.desc}</td>
                    <td className="py-2 px-2 text-right font-bold">{r.pa}</td>
                    <td className="py-2 px-2 text-right">{r.avg_pitches_per_pa ?? "—"}</td>
                    <td className="py-2 px-2 text-right">{r.ba ?? "—"}</td>
                    <td className="py-2 px-2 text-right">{r.obp ?? "—"}</td>
                    <td className="py-2 px-2 text-right font-bold text-sky-400">{r.ops ?? "—"}</td>
                    <td className="py-2 px-2 text-right">{fmtRate(r.so_rate)}</td>
                    <td className="py-2 px-2 text-right">{fmtRate(r.bb_rate)}</td>
                    <td className="py-2 px-2 text-right text-amber-400">{r.mean_surprise ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          </ChartCard>
        </div>
      )}
    </div>
  );
};
