import React, { useEffect, useState } from "react";
import { AlertTriangle } from "lucide-react";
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
import { fmtNum, fmtRate, MODEL_CATEGORY_META } from "../constants/pitches";

export const ExperimentPage: React.FC = () => {
  const { filters, updateFilters, jumpToPerspective } = useLab();
  const [data, setData] = useState<any>(null);
  const [subTab, setSubTab] = useState<"outcomes" | "pitchmap" | "pa_study">("outcomes");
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
          <div className="text-[10px] font-mono uppercase tracking-widest text-indigo-400 font-bold">
            10 · EXPERIMENT — 모델 일치·불일치 실제 성과 & 타석 단위 연구
          </div>
          <h1 className="text-lg font-black tracking-tight text-slate-900 dark:text-white">
            정량 모델과 다른 선택은 실제로 어떤 결과를 가져왔는가?
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Model A / B / C selector */}
          <div className="flex items-center bg-slate-100 dark:bg-[#0f1623] p-0.5 rounded border border-slate-200 dark:border-slate-800 text-xs font-mono">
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
          <div className="flex items-center bg-slate-100 dark:bg-[#0f1623] p-0.5 rounded border border-slate-200 dark:border-slate-800 text-xs font-mono">
            {[
              ["outcomes", "일치·불일치 성과 (단순/보정)"],
              ["pitchmap", `전체 투구 지도 (${mapPoints.length}구)`],
              ["pa_study", "타석 단위 볼배합 (7유형)"],
            ].map(([id, lbl]) => (
              <button
                key={id}
                onClick={() => setSubTab(id as any)}
                className={`px-2.5 py-1 rounded ${subTab === id ? "bg-sky-600 text-white font-bold" : "text-slate-400"}`}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Observational Bias & Non-Causality Banner */}
      <div className="bg-amber-500/10 border border-amber-500/30 rounded-lg p-3 flex items-start gap-2 text-xs text-amber-200">
        <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
        <div>
          <strong className="text-amber-300">관측 데이터 선택 편향 주의:</strong> {data.experiment?.caveats?.selection_bias} 모든 수치에 표본 수(n)와 95% 신뢰구간(CI)을 병기합니다.
        </div>
      </div>

      <FilterBar filteredCount={data.filtered_n} totalLabel="KS 평가 투구" />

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
              <table className="w-full text-left text-[11px] font-mono tabular-nums whitespace-nowrap">
                <thead className="border-b border-slate-200 dark:border-slate-800 text-[10px] text-slate-400">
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
                          <span className={`px-2 py-0.5 rounded border text-[10px] font-bold ${MODEL_CATEGORY_META[k]?.badgeClass}`}>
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
                          <span className="text-[9px] text-slate-400">[{fmtNum(g.rv_dist.ci_lo, 4)}, {fmtNum(g.rv_dist.ci_hi, 4)}]</span>
                        </td>
                        <td className="py-2 px-2 text-right">
                          {fmtNum(g.rv_residual_dist.mean, 4)}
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
                    <XAxis dataKey="label" tick={{ fontSize: 10, fill: "#94a3b8" }} />
                    <YAxis tick={{ fontSize: 10, fill: "#94a3b8" }} />
                    <ReferenceLine y={0} stroke="#64748b" />
                    <Tooltip
                      contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 11 }}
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
                      <span className="text-[10px] text-slate-400">n={v.n} · p={v.p_value}</span>
                    </div>
                    <div className="mt-1 flex items-center justify-between">
                      <span>불일치 − 일치 보정 계수:</span>
                      <strong className={v.p_value < 0.05 ? "text-amber-400" : "text-slate-300"}>
                        {v.divergent_vs_aligned_coef > 0 ? "+" : ""}{v.divergent_vs_aligned_coef} (SE ±{v.se})
                      </strong>
                    </div>
                    <div className="text-[10px] text-slate-400 mt-0.5">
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
            <table className="w-full text-left text-xs font-mono tabular-nums">
              <thead className="border-b border-slate-200 dark:border-slate-800 text-[10px] text-slate-400">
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
                      {fmtNum(r.rv_dist.mean, 4)} <span className="text-[10px] text-slate-400">[{fmtNum(r.rv_dist.ci_lo, 4)}, {fmtNum(r.rv_dist.ci_hi, 4)}]</span>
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
                  tick={{ fontSize: 10, fill: "#94a3b8" }}
                  label={{ value: "모델 추천 대비 기대 RV 차이 (클수록 모델과 다른 선택)", position: "bottom", fill: "#94a3b8", fontSize: 11 }}
                />
                <YAxis
                  type="number"
                  dataKey="y"
                  name="실제-예측 잔차(×100)"
                  tick={{ fontSize: 10, fill: "#94a3b8" }}
                  label={{ value: "실제−예측 RV 잔차 (음수=투수 호성과)", angle: -90, position: "insideLeft", fill: "#94a3b8", fontSize: 11 }}
                />
                <ZAxis range={[28, 28]} />
                <ReferenceLine y={0} stroke="#64748b" strokeDasharray="4 4" />
                <Tooltip
                  contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 11 }}
                  content={({ active, payload }) => {
                    if (!active || !payload?.length) return null;
                    const p = payload[0].payload;
                    return (
                      <div className="bg-slate-900 border border-slate-700 rounded p-2 text-[11px] font-mono space-y-0.5 shadow-xl">
                        <div className="font-sans font-bold text-white">
                          {p.series_game}차전 {p.inning}{p.top_bot === "TOP" ? "초" : "말"} · {p.pitcher_name} vs {p.batter_name}
                        </div>
                        <div>{p.pitch_type} {p.speed_kmh}km/h ({p.count_before}) · {p.pitch_result_text}</div>
                        <div className="text-sky-400">기대ΔRV: +{p.x} / 잔차: {p.y > 0 ? `+${p.y}` : p.y}</div>
                        <div className="text-amber-400">선택확률 {p.selection_prob_pct}% · Surprise {p.surprise_index}</div>
                        <div className="text-[10px] text-emerald-400 font-sans pt-0.5">클릭 → 3관점 분석(PERSPECTIVE) 열기</div>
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
          <div className="flex justify-center gap-4 text-[11px] font-mono mt-1">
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
        <ChartCard
          title="타석 단위 전체 볼배합 유형별 실제 성과 비교 (한국시리즈 투구 타석 411 PA)"
          subtitle="투구 단위 기대값의 단순 합산을 최적 전체 볼배합이라고 주장하지 않으며, 순차적 동적 최적화는 별도 실험 모델 영역으로 구분합니다"
          filename="experiment_pa_study"
        >
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-mono tabular-nums">
              <thead className="border-b border-slate-200 dark:border-slate-800 text-[10px] text-slate-400">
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
                    <td className="py-2 px-2 font-sans text-[11px] text-slate-400">{r.desc}</td>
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
      )}
    </div>
  );
};
