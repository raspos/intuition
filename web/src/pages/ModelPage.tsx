import React, { useEffect, useState } from "react";
import { Info } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiGet, filtersToQueryParams } from "../api/client";
import { useLab } from "../context/FilterContext";
import { FilterBar } from "../components/FilterBar";
import { ChartCard } from "../components/ChartCard";
import { fmtNum, getPitchColor, MODEL_CATEGORY_META } from "../constants/pitches";

export const ModelPage: React.FC = () => {
  const { filters, jumpToDataWithFilter, jumpToGamePitch } = useLab();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    const qs = filtersToQueryParams(filters);
    apiGet<any>("/api/model", qs)
      .then(setData)
      .catch(console.error)
      .finally(() => setLoading(false));
  }, [filters]);

  if (loading && !data) {
    return <div className="p-8 text-xs font-mono text-slate-400">MODEL 비교 데이터 로딩 중...</div>;
  }
  if (!data) return null;

  const m = data.metrics;
  const fc = data.filtered_categories;
  const tr = data.filtered_transitions;

  const catChartData = (["a", "b", "c"] as const).map((k) => ({
    name: k === "a" ? "Model A (정적)" : k === "b" ? "Model B (상황)" : "Model C (적응형)",
    key: k,
    일치: fc[k].aligned,
    불확실: fc[k].uncertain,
    불일치: fc[k].divergent,
    데이터부족: fc[k].insufficient_data,
  }));

  const calData = (m.chronological_validation.model_c.whiff_calibration || []).map((c: any) => ({
    bin: c.bin,
    예측확률: Number((c.pred_mean * 100).toFixed(1)),
    관측비율: Number((c.obs_mean * 100).toFixed(1)),
    n: c.n,
  }));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <div className="text-[10px] font-mono uppercase tracking-widest text-sky-500">07 · MODEL</div>
          <h1 className="text-lg font-black tracking-tight text-slate-900 dark:text-white">
            정량 모델 비교 (Model A 정적 · Model B 상황 · Model C 적응형)
          </h1>
        </div>
        <div className="text-[11px] font-mono text-slate-400">
          버전: {m.model_version} · 시간순 검증 완료 · 사후 정보(구속/위치) 입력 차단
        </div>
      </div>

      {/* Research Philosophy Banner */}
      <div className="bg-sky-500/10 border border-sky-500/30 rounded-lg p-3 flex items-start gap-2.5 text-xs text-slate-700 dark:text-slate-200 leading-relaxed">
        <Info className="w-4 h-4 text-sky-400 shrink-0 mt-0.5" />
        <div>
          <strong className="text-sky-400">연구 철학 및 해석 원칙:</strong> 본 비교는 데이터와 직관의 우열을 판정하는 실험이 아닙니다. 모델 추천과 다른 선택을 실수나 비합리적 판단으로 분류하지 않으며, <em>일치율 자체를 모델 정확도나 선수의 판단 능력으로 간주하지 않습니다.</em> 추천 구종의 기대 성과는 관측 불가능한 <strong>반사실적(counterfactual) 추정치</strong>이며, Model A·B·C 모든 관측 정보를 반영한 뒤에도 설명되지 않는 불일치 선택은 <strong>후속 취재 대상</strong>으로 남깁니다.
        </div>
      </div>

      <FilterBar filteredCount={data.filtered_n} totalLabel="평가 투구 (KS)" />

      {/* A -> B -> C Explanation Transition Funnel Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-2.5">
        <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3">
          <div className="text-[10px] font-mono text-slate-400">Model A (정적) 불일치</div>
          <div className="text-lg font-mono font-bold text-rose-400 mt-1">{tr.a_divergent}구</div>
          <div className="text-[10px] text-slate-400">정규시즌 정적 통계로 미설명</div>
        </div>
        <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3">
          <div className="text-[10px] font-mono text-slate-400">→ Model B (상황)로 설명</div>
          <div className="text-lg font-mono font-bold text-sky-400 mt-1">
            {tr.explained_by_b}구 ({tr.a_divergent > 0 ? ((tr.explained_by_b / tr.a_divergent) * 100).toFixed(1) : 0}%)
          </div>
          <div className="text-[10px] text-slate-400">카운트·주자·시퀀스 반영 시 해소</div>
        </div>
        <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3">
          <div className="text-[10px] font-mono text-slate-400">→ Model C (적응형)로 설명</div>
          <div className="text-lg font-mono font-bold text-emerald-400 mt-1">
            {tr.explained_by_c}구 ({tr.a_divergent > 0 ? ((tr.explained_by_c / tr.a_divergent) * 100).toFixed(1) : 0}%)
          </div>
          <div className="text-[10px] text-slate-400">당일 구속·무브·반응 반영 시 해소</div>
        </div>
        <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3">
          <div className="text-[10px] font-mono text-slate-400">B 또는 C로 설명 합계</div>
          <div className="text-lg font-mono font-bold text-indigo-400 mt-1">
            {tr.explained_by_b_or_c}구 ({tr.a_divergent > 0 ? ((tr.explained_by_b_or_c / tr.a_divergent) * 100).toFixed(1) : 0}%)
          </div>
          <div className="text-[10px] text-slate-400">정적→상황·실시간 확장 효과</div>
        </div>
        <div className="bg-white dark:bg-[#0f1623] border border-rose-500/30 rounded-lg p-3">
          <div className="text-[10px] font-mono text-rose-400">A·B·C 모두 미설명 (취재 후보)</div>
          <div className="text-lg font-mono font-bold text-white mt-1">{tr.unexplained_all_abc}구</div>
          <div className="text-[10px] text-slate-400">현장 정보·인터뷰 확인 대상</div>
        </div>
      </div>

      {/* Model Validation Metrics Table + Category Distribution Chart */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
        <ChartCard
          title="시간순 검증(Chronological Val) & 한국시리즈 사실(Factual) Holdout 성능"
          subtitle={`Train: ${m.data_splits.train_period.join("~")} (${m.data_splits.train_n.toLocaleString()}구) → Val: ${m.data_splits.val_period.join("~")} (${m.data_splits.val_n.toLocaleString()}구)`}
          filename="model_validation_metrics"
          className="lg:col-span-7"
        >
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[11px] font-mono tabular-nums">
              <thead className="border-b border-slate-200 dark:border-slate-800 text-[10px] text-slate-400">
                <tr>
                  <th className="py-1.5 px-2">모델</th>
                  <th className="py-1.5 px-2 text-right">Val RV RMSE</th>
                  <th className="py-1.5 px-2 text-right">Val Whiff AUC</th>
                  <th className="py-1.5 px-2 text-right">Val Strike AUC</th>
                  <th className="py-1.5 px-2 text-right">Val Strike Brier</th>
                  <th className="py-1.5 px-2 text-right">KS Holdout Whiff AUC</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                {(["model_a", "model_b", "model_c"] as const).map((mk) => {
                  const vm = m.chronological_validation[mk];
                  const km = m.ks_holdout_factual_metrics[mk];
                  return (
                    <tr key={mk}>
                      <td className="py-2 px-2 font-sans font-bold text-slate-900 dark:text-white">{vm.model}</td>
                      <td className="py-2 px-2 text-right">{vm.rv_rmse}</td>
                      <td className="py-2 px-2 text-right text-sky-400 font-bold">{vm.whiff_auc}</td>
                      <td className="py-2 px-2 text-right text-emerald-400 font-bold">{vm.strike_auc}</td>
                      <td className="py-2 px-2 text-right">{vm.strike_brier}</td>
                      <td className="py-2 px-2 text-right text-amber-400">{km.whiff_auc}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="mt-3 text-[10px] text-slate-400 space-y-1">
            <div><strong>Model A (정적):</strong> 정규시즌 투수×구종 + 타자×구종 경험적 베이즈(Empirical Bayes) 축소 추정 + 표본 불확실성(SE).</div>
            <div><strong>Model B (상황):</strong> Model A 사전 + 상황 피처 (RV: 15-멤버 공분산 반영 Ridge 잔차 / 확률: 5-멤버 LightGBM).</div>
            <div><strong>Model C (적응형):</strong> Model B + 투구 직전 당일 구속·무브·릴리스 변화·직전 위치·타자 이전 반응·누적 투구수·TTO.</div>
          </div>

          {/* Section 13: Re-verification & Selection Probability Model Summary */}
          {m.section13_reverification && (
            <div className="mt-3 pt-2.5 border-t border-slate-200 dark:border-slate-800 space-y-1.5 text-[11px]">
              <div className="font-mono font-bold text-amber-400 text-[10px]">
                [v2.0 모델 재검증 진단] 단순 기준 모델 대비 RV RMSE & 공분산 불확실성 검증
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5 font-mono text-[10px]">
                <div className="p-1.5 rounded bg-slate-50 dark:bg-[#141d2e]">
                  <div className="text-slate-400">리그평균 상수</div>
                  <div className="font-bold">{m.section13_reverification.baselines.constant_league_mean_rmse}</div>
                </div>
                <div className="p-1.5 rounded bg-slate-50 dark:bg-[#141d2e]">
                  <div className="text-slate-400">v1 LGB (B/C)</div>
                  <div className="text-rose-400">{m.section13_reverification.baselines.model_b_lgb_v1_rmse} / {m.section13_reverification.baselines.model_c_lgb_v1_rmse}</div>
                </div>
                <div className="p-1.5 rounded bg-slate-50 dark:bg-[#141d2e]">
                  <div className="text-slate-400">v2 Ridge (B/C)</div>
                  <div className="text-emerald-400 font-bold">{m.section13_reverification.baselines.model_b_ridge_v2_rmse} / {m.section13_reverification.baselines.model_c_ridge_v2_rmse}</div>
                </div>
                {m.selection_probability_model && (
                  <div className="p-1.5 rounded bg-slate-50 dark:bg-[#141d2e]">
                    <div className="text-slate-400">선택확률 모델 (Val)</div>
                    <div className="text-sky-400 font-bold">LL {m.selection_probability_model.val_calibrated_logloss} · ECE {m.selection_probability_model.val_calibrated_ece}</div>
                  </div>
                )}
              </div>
              <ul className="list-disc pl-4 text-[10px] text-slate-400 space-y-0.5 leading-relaxed">
                {m.section13_reverification.diagnosis_summary.slice(0, 4).map((line: string, i: number) => (
                  <li key={i}>{line}</li>
                ))}
              </ul>
            </div>
          )}
        </ChartCard>

        <ChartCard
          title="모델별 4분류 분포 (현재 필터 기준)"
          subtitle="일치 / 불확실(|ΔRV| < SE_diff) / 불일치 / 데이터부족"
          filename="model_categories"
          className="lg:col-span-5"
        >
          <div className="h-[235px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={catChartData} margin={{ top: 8, right: 8, left: -12, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" opacity={0.4} />
                <XAxis dataKey="name" tick={{ fontSize: 10, fill: "#94a3b8" }} />
                <YAxis tick={{ fontSize: 10, fill: "#94a3b8" }} />
                <Tooltip contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 11 }} />
                <Legend wrapperStyle={{ fontSize: 10 }} />
                <Bar dataKey="일치" stackId="c" fill="#10b981" className="cursor-pointer" onClick={(d: any) => d?.key && jumpToDataWithFilter({ model_key: d.key, model_category: "aligned" })} />
                <Bar dataKey="불확실" stackId="c" fill="#f59e0b" className="cursor-pointer" onClick={(d: any) => d?.key && jumpToDataWithFilter({ model_key: d.key, model_category: "uncertain" })} />
                <Bar dataKey="불일치" stackId="c" fill="#f43f5e" className="cursor-pointer" onClick={(d: any) => d?.key && jumpToDataWithFilter({ model_key: d.key, model_category: "divergent" })} />
                <Bar dataKey="데이터부족" stackId="c" fill="#64748b" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      {/* Calibration Curve + By Pitcher Model C Breakdown */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
        <ChartCard
          title="Model C 헛스윙 확률 보정 곡선 (Calibration · 9~10월 검증셋)"
          subtitle="예측 확률 구간별 실제 관측 헛스윙률 일치도 검증"
          filename="model_calibration"
          className="lg:col-span-5"
        >
          <div className="h-[220px]">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={calData} margin={{ top: 8, right: 16, left: -10, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" opacity={0.4} />
                <XAxis dataKey="bin" tick={{ fontSize: 9, fill: "#94a3b8" }} />
                <YAxis tick={{ fontSize: 10, fill: "#94a3b8" }} unit="%" />
                <Tooltip contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 11 }} />
                <Legend wrapperStyle={{ fontSize: 10 }} />
                <Line type="monotone" dataKey="예측확률" stroke="#64748b" strokeDasharray="4 4" strokeWidth={1.5} dot={{ r: 3 }} />
                <Line type="monotone" dataKey="관측비율" stroke="#38bdf8" strokeWidth={2.2} dot={{ r: 4 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="투수별 Model C 선택 분류 현황"
          subtitle="일치율 자체는 선수의 판단 능력을 직접 평가하는 지표가 아닙니다"
          filename="model_by_pitcher"
          className="lg:col-span-7"
        >
          <div className="overflow-x-auto max-h-[240px] overflow-y-auto">
            <table className="w-full text-left text-[11px] font-mono tabular-nums">
              <thead className="sticky top-0 bg-white dark:bg-[#0f1623] border-b border-slate-200 dark:border-slate-800 text-[10px] text-slate-400">
                <tr>
                  <th className="py-1.5 px-2">투수</th>
                  <th className="py-1.5 px-2 text-right">총 투구</th>
                  <th className="py-1.5 px-2 text-right text-emerald-400">일치</th>
                  <th className="py-1.5 px-2 text-right text-amber-400">불확실</th>
                  <th className="py-1.5 px-2 text-right text-rose-400">불일치</th>
                  <th className="py-1.5 px-2 text-right">평균 ΔRV(C)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                {data.by_pitcher.map((p: any) => (
                  <tr key={p.pitcher_id} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                    <td className="py-1.5 px-2 font-sans font-bold">{p.pitcher_name} <span className="text-slate-400 font-mono text-[10px]">({p.team})</span></td>
                    <td className="py-1.5 px-2 text-right">{p.n}</td>
                    <td className="py-1.5 px-2 text-right text-emerald-400">{p.aligned}</td>
                    <td className="py-1.5 px-2 text-right text-amber-400">{p.uncertain}</td>
                    <td className="py-1.5 px-2 text-right text-rose-400">{p.divergent}</td>
                    <td className="py-1.5 px-2 text-right">{fmtNum(p.mean_rv_diff_c, 5)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ChartCard>
      </div>

      {/* Follow-up Journalism / Interview Candidates Table */}
      <ChartCard
        title="Model A·B·C 모두 미설명 선택 — 후속 취재 검토 대상 TOP 30 (ΔRV 순)"
        subtitle="행 클릭 시 GAME 화면의 해당 경기·타석·투구 스트라이크존으로 즉시 이동"
        filename="model_interview_candidates"
      >
        <div className="overflow-x-auto max-h-[340px] overflow-y-auto">
          <table className="w-full text-left text-[11px] tabular-nums whitespace-nowrap">
            <thead className="sticky top-0 bg-white dark:bg-[#0f1623] border-b border-slate-200 dark:border-slate-800 text-[10px] font-mono text-slate-400">
              <tr>
                <th className="py-1.5 px-2">경기/이닝</th>
                <th className="py-1.5 px-2">상황</th>
                <th className="py-1.5 px-2">투수 / 포수</th>
                <th className="py-1.5 px-2">타자</th>
                <th className="py-1.5 px-2">실제 구종</th>
                <th className="py-1.5 px-2">Model C 추천</th>
                <th className="py-1.5 px-2 text-right">기대 ΔRV (±SE)</th>
                <th className="py-1.5 px-2">실제 결과</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
              {data.interview_candidates.map((p: any) => (
                <tr
                  key={p.raw_record_id}
                  onClick={() => jumpToGamePitch(p.series_game, p.pa_id, p.raw_record_id)}
                  className="hover:bg-sky-500/10 cursor-pointer"
                >
                  <td className="py-1.5 px-2 font-mono">{p.series_game}차전 {p.inning}{p.top_bot === "TOP" ? "초" : "말"}</td>
                  <td className="py-1.5 px-2 font-mono">{p.count_before} · {p.base_state} · {p.outs_before}O</td>
                  <td className="py-1.5 px-2 font-semibold">{p.pitcher_name} / {p.catcher_name}</td>
                  <td className="py-1.5 px-2">{p.batter_name}</td>
                  <td className="py-1.5 px-2">
                    <span className="inline-flex items-center gap-1 font-semibold">
                      <span className="w-2 h-2 rounded-full" style={{ backgroundColor: getPitchColor(p.pitch_type) }} />
                      {p.pitch_type} ({p.speed_kmh})
                    </span>
                  </td>
                  <td className="py-1.5 px-2 font-mono text-emerald-400">{p.model_c_rec_type}</td>
                  <td className="py-1.5 px-2 text-right font-mono text-rose-400">
                    +{fmtNum(p.model_c_rv_diff, 4)} <span className="text-slate-400">(±{fmtNum(p.model_c_se_diff, 4)})</span>
                  </td>
                  <td className="py-1.5 px-2 text-slate-400 max-w-[200px] truncate">{p.pitch_result_text} · {p.pa_result_text}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </ChartCard>
    </div>
  );
};
