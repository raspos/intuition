import { WalkForwardPanel } from "../components/WalkForwardPanel";
import React, { useEffect, useState } from "react";
import { ArrowRight, CheckCircle2, Eye, AlertCircle } from "lucide-react";
import {
  CartesianGrid,
  ComposedChart,
  Line,
  Bar,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiGet } from "../api/client";
import { useLab } from "../context/FilterContext";
import { ChartCard } from "../components/ChartCard";
import { CollapsibleNote } from "../components/CollapsibleNote";
import { fmtNum, fmtRate } from "../constants/pitches";

export const ResearchSummaryPage: React.FC = () => {
  const { setMenu, jumpToPerspective } = useLab();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiGet<any>("/api/research/v4")
      .then(setData)
      .catch(console.error)
      .finally(() => setLoading(false));
  }, []);

  if (loading && !data) {
    return <div className="p-8 text-sm font-mono text-slate-400">RESEARCH SUMMARY 로딩 중...</div>;
  }
  if (!data?.data_vs_intuition) {
    return <div className="p-8 text-sm text-slate-400">연구 요약 데이터가 아직 준비되지 않았습니다.</div>;
  }

  const dvi = data.data_vs_intuition;
  const gd = dvi.groups.DATA;
  const gi = dvi.groups.INTUITION;
  const olsCtx = dvi.adjusted_ols?.context_pitcher_fe?.outcomes || {};
  const olsFull = dvi.adjusted_ols?.full_pitcher_batter_fe?.outcomes || {};
  const subseg = data.intuition_subsegments;
  const r2Aud = subseg?.rank2_concentration_audit;
  const p14 = data.catcher_p1_p4;
  const cfp = data.catcher_fingerprint;
  const bat = data.batter_predictability;
  const paSt = data.pa_strategy;
  const rep12 = data.representative_12_cases;
  const bstab = data.bootstrap_stability;

  const decileChart = (bat?.decile_curve || []).map((d: any) => ({
    label: `${d.mean_prob_pct}%`,
    rv100: d.mean_rv != null ? Number((d.mean_rv * 100).toFixed(2)) : 0,
    whiff: d.whiff_pct ?? 0,
    n: d.n,
  }));

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="text-xs font-mono uppercase tracking-widest text-indigo-400 font-bold">
            01 · RESEARCH SUMMARY — 미팅 브리핑용 연구 결과 요약
          </div>
          <h1 className="text-2xl font-black tracking-tight text-slate-900 dark:text-white mt-0.5">
            2026 한국시리즈 볼배합 연구
          </h1>
        </div>
        <div className="text-xs font-mono text-slate-400">
          v5.0 · 기준 모델 {data.base_model_version} · 학습 720G(221,538구) · 평가 KS(1,592구)
        </div>
      </div>

      <WalkForwardPanel />
      <h2 className="text-lg font-bold">v4.0 · DATA / INTUITION 이분류</h2>
      {/* Top Executive KPI Callout Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="p-4 rounded-xl bg-white dark:bg-[#161f30] border border-slate-200 dark:border-[#27354d]">
          <div className="text-xs font-mono text-slate-400">Q1. 한국시리즈 선택 비율</div>
          <div className="text-xl font-black font-mono mt-1">
            <span className="text-emerald-400">DATA {gd.share_pct}%</span>
            <span className="text-slate-500 mx-1.5">/</span>
            <span className="text-sky-400">INTU {gi.share_pct}%</span>
          </div>
          <div className="text-xs font-mono text-slate-400 mt-1">DATA {gd.n}구 · INTUITION {gi.n}구 (합 1,592구)</div>
        </div>

        <div className="p-4 rounded-xl bg-white dark:bg-[#161f30] border border-slate-200 dark:border-[#27354d]">
          <div className="text-xs font-mono text-slate-400">Q2·Q3. 실제 RV 차이 (PA군집 보정)</div>
          <div className="text-xl font-black font-mono mt-1 text-slate-900 dark:text-white">
            {fmtNum(olsCtx.pitch_rv?.coef_intuition_minus_data, 4)}
            <span className="text-sm font-normal text-slate-400 ml-1.5">(p={olsCtx.pitch_rv?.pa_cluster?.p_value})</span>
          </div>
          <div className="text-xs text-slate-400 mt-1">
            실제 RV 유의차 없음 · 기대 대비 잔차 <strong className="text-emerald-400">{fmtNum(olsCtx.rv_res?.coef_intuition_minus_data, 4)} (p={olsCtx.rv_res?.pa_cluster?.p_value})</strong>
          </div>
        </div>

        <div className="p-4 rounded-xl bg-white dark:bg-[#161f30] border border-slate-200 dark:border-[#27354d]">
          <div className="text-xs font-mono text-slate-400">Q6. 가장 유리한 INTUITION 유형</div>
          <div className="text-xl font-black font-mono mt-1 text-emerald-400">
            모델 2순위 ({r2Aud?.overall_rv > 0 ? "+" : ""}{r2Aud?.overall_rv})
          </div>
          <div className="text-xs text-slate-400 mt-1">
            n={r2Aud?.total_n}구 · 투수/경기 1개 제외 시에도 모두 RV&lt;0 유지
          </div>
        </div>

        <div className="p-4 rounded-xl bg-white dark:bg-[#161f30] border border-slate-200 dark:border-[#27354d]">
          <div className="text-xs font-mono text-slate-400">Q4·Q5. 포수 추가 & 타자 예측</div>
          <div className="text-xl font-black font-mono mt-1 text-amber-300">
            {p14?.catcher_shift_summary?.pct_pitches_shift_ge_5pp}% 변동
          </div>
          <div className="text-xs text-slate-400 mt-1">
            포수 추가(P1→P3) 5%p↑ 변동 비율 · 저빈도(10~25%) 헛스윙 최고
          </div>
        </div>
      </div>

      {/* SECTION 01 & 02 & 03: Questions, Operational Definitions, Data & Methods */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
        <ChartCard title="01. 연구 배경 및 6대 핵심 질문" filename="summary_s01">
          <ul className="space-y-2 text-sm text-slate-700 dark:text-slate-200">
            <li><strong className="text-sky-400">Q1.</strong> KS에서 DATA 모델 일치 선택은 얼마나 자주 나왔는가?</li>
            <li><strong className="text-sky-400">Q2.</strong> DATA와 INTUITION의 실제 성과 차이는 무엇인가?</li>
            <li><strong className="text-sky-400">Q3.</strong> 투수·타자·상황 통제 및 군집 SE 후에도 유지되는가?</li>
            <li><strong className="text-sky-400">Q4.</strong> 투수·포수 선택 성향 차이와 포수 모델(P1~P4) 효과는?</li>
            <li><strong className="text-sky-400">Q5.</strong> 예측하기 어려운 공은 실제로 더 효과적인가? (비선형)</li>
            <li><strong className="text-sky-400">Q6.</strong> INTUITION은 어떤 유형·상황에서 효과적이었는가?</li>
          </ul>
        </ChartCard>

        <ChartCard title="02. DATA와 INTUITION의 조작적 정의" filename="summary_s02">
          <div className="space-y-2.5 text-sm">
            <div className="p-2.5 rounded-lg bg-emerald-500/10 border border-emerald-500/30">
              <strong className="text-emerald-400">DATA ({gd.n}구 · {gd.share_pct}%)</strong>
              <p className="text-slate-300 text-xs mt-0.5">720G 8계층 정량 모델이 최우선(1순위) 추천한 구종 선택</p>
            </div>
            <div className="p-2.5 rounded-lg bg-sky-500/10 border border-sky-500/30">
              <strong className="text-sky-400">INTUITION ({gi.n}구 · {gi.share_pct}%)</strong>
              <p className="text-slate-300 text-xs mt-0.5">모델 최우선 추천 외 구종(2순위 이하) 선택 · 전 투구 유지</p>
            </div>
            <CollapsibleNote title="조작적 정의 및 기본 가정 보기">
              <p>본 구분은 연구용 조작적 정의이며 선수의 실제 심리 과정을 확정하지 않습니다. 최종 구종은 배터리 합의 사인대로 던졌다고 가정하되, 실제 투구 위치의 일치나 선제안 주체는 단정하지 않습니다.</p>
            </CollapsibleNote>
          </div>
        </ChartCard>

        <ChartCard title="03. 분석 데이터 및 검증 체계" filename="summary_s03">
          <div className="space-y-2 text-sm font-mono">
            <div className="flex justify-between py-1 border-b border-slate-200 dark:border-slate-700/60">
              <span className="text-slate-400 font-sans">정규시즌 학습셋</span>
              <span className="font-bold">720G · 221,538구</span>
            </div>
            <div className="flex justify-between py-1 border-b border-slate-200 dark:border-slate-700/60">
              <span className="text-slate-400 font-sans">한국시리즈 평가셋</span>
              <span className="font-bold text-sky-400">5G · 1,592구 · 413 PA</span>
            </div>
            <div className="flex justify-between py-1 border-b border-slate-200 dark:border-slate-700/60">
              <span className="text-slate-400 font-sans">구종/구속/포수 확보율</span>
              <span className="font-bold text-emerald-400">100.0% (PTS 99.96%)</span>
            </div>
            <div className="flex justify-between py-1">
              <span className="text-slate-400 font-sans">부트스트랩 안정성 (M=15 vs 50)</span>
              <span className="font-bold">일치 {bstab?.top1_rec_agreement_pct}% · r={bstab?.boot_se_diff_corr_r}</span>
            </div>
            <button onClick={() => setMenu("model")} className="w-full mt-1 py-1.5 rounded-lg bg-slate-100 dark:bg-[#1c273b] hover:bg-sky-500/20 text-xs font-sans font-bold text-sky-400 flex items-center justify-center gap-1">
              11 MODEL 상세 검증 보기 <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </ChartCard>
      </div>

      {/* SECTION 04: DATA vs INTUITION Comparison (Simple + Condition-Adjusted Clustered SE) */}
      <ChartCard
        title="04. DATA vs INTUITION 실제 성과 전수 비교 (1,592구 · 단순 & 조건 보정 · PA/경기 군집 SE)"
        subtitle="음수 RV가 투수 유리 · 공 단위 독립성 대신 타석(411 PA) 및 경기(5G) 군집 표준오차를 병기"
        filename="summary_s04_dvi"
        rightSlot={
          <button onClick={() => setMenu("experiment")} className="px-2.5 py-1 rounded bg-sky-600 text-white text-xs font-bold flex items-center gap-1">
            상세 분석 <ArrowRight className="w-3.5 h-3.5" />
          </button>
        }
      >
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
          <div className="xl:col-span-7 overflow-x-auto">
            <table className="w-full text-left text-sm font-mono tabular-nums whitespace-nowrap">
              <thead className="border-b border-slate-200 dark:border-slate-700 text-xs text-slate-400">
                <tr>
                  <th className="py-2 px-2">집단</th>
                  <th className="py-2 px-2 text-right">n (비중)</th>
                  <th className="py-2 px-2 text-right">헛스윙률</th>
                  <th className="py-2 px-2 text-right">스트라이크율</th>
                  <th className="py-2 px-2 text-right">2S 삼진%</th>
                  <th className="py-2 px-2 text-right">실제 RV [PA군집 95% CI]</th>
                  <th className="py-2 px-2 text-right">종료구 OPS</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                {[gd, gi].map((g: any) => (
                  <tr key={g.label}>
                    <td className="py-2.5 px-2 font-sans font-bold text-slate-900 dark:text-white">{g.label}</td>
                    <td className="py-2.5 px-2 text-right font-bold">{g.n} ({g.share_pct}%)</td>
                    <td className="py-2.5 px-2 text-right text-sky-400">{fmtRate(g.whiff_rate)}</td>
                    <td className="py-2.5 px-2 text-right">{fmtRate(g.strike_rate)}</td>
                    <td className="py-2.5 px-2 text-right">{fmtRate(g.putaway_so_rate)}</td>
                    <td className="py-2.5 px-2 text-right">
                      <strong className={g.rv_dist.mean < 0 ? "text-emerald-400" : "text-rose-400"}>{fmtNum(g.rv_dist.mean, 4)}</strong>{" "}
                      <span className="text-xs text-slate-400">[{fmtNum(g.rv_pa_cluster.ci_lo, 4)}, {fmtNum(g.rv_pa_cluster.ci_hi, 4)}]</span>
                    </td>
                    <td className="py-2.5 px-2 text-right">{g.terminal_pa.ops} ({g.terminal_pa.pa}PA)</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="xl:col-span-5 space-y-2 text-xs font-mono">
            <div className="font-sans font-bold text-sm text-indigo-300">동일 조건 보정 OLS (INTUITION − DATA)</div>
            {(["pitch_rv", "rv_res", "is_whiff_int"] as const).map((k) => {
              const r1 = olsCtx[k];
              const r2 = olsFull[k];
              if (!r1) return null;
              return (
                <div key={k} className="p-2.5 rounded-lg bg-slate-50 dark:bg-[#1c273b] border border-slate-200 dark:border-slate-700/70">
                  <div className="flex justify-between font-sans font-bold text-slate-900 dark:text-white">
                    <span>{r1.label}</span>
                    <span className={r1.pa_cluster.p_value < 0.05 ? "text-emerald-400" : "text-slate-400"}>
                      {r1.coef_intuition_minus_data > 0 ? "+" : ""}{r1.coef_intuition_minus_data}
                    </span>
                  </div>
                  <div className="text-slate-400 mt-1">
                    PA군집 SE ±{r1.pa_cluster.se} (p={r1.pa_cluster.p_value}) · 경기군집 p={r1.game_cluster.p_value}
                  </div>
                  {r2 && (
                    <div className="text-slate-400">
                      타자FE 추가 시: {r2.coef_intuition_minus_data > 0 ? "+" : ""}{r2.coef_intuition_minus_data} (PA군집 p={r2.pa_cluster.p_value})
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </ChartCard>

      {/* SECTION 05 & 06: Rank Performance + Catcher P1-P4 & Fingerprint */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
        <ChartCard
          title="05. 모델 순위별 실제 성과 & 2순위 집중도 검증"
          subtitle="2순위(-0.0236)의 양호한 성과가 특정 선수나 특정 1경기에 편중됐는지 Leave-One-Out 검증 포함"
          filename="summary_s05_rank"
          className="lg:col-span-6"
        >
          <div className="space-y-3">
            <table className="w-full text-left text-sm font-mono tabular-nums">
              <thead className="border-b border-slate-200 dark:border-slate-700 text-xs text-slate-400">
                <tr>
                  <th className="py-1.5 px-2">유형</th>
                  <th className="py-1.5 px-2 text-right">n</th>
                  <th className="py-1.5 px-2 text-right">헛스윙률</th>
                  <th className="py-1.5 px-2 text-right">실제 RV [PA군집 CI]</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                {(subseg?.by_rank || []).map((r: any) => (
                  <tr key={r.label}>
                    <td className="py-2 px-2 font-sans font-bold">{r.label}</td>
                    <td className="py-2 px-2 text-right">{r.n}</td>
                    <td className="py-2 px-2 text-right text-sky-400">{fmtRate(r.whiff_rate)}</td>
                    <td className="py-2 px-2 text-right">
                      <strong className={r.rv_dist.mean < 0 ? "text-emerald-400" : "text-rose-400"}>{fmtNum(r.rv_dist.mean, 4)}</strong>{" "}
                      <span className="text-xs text-slate-400">[{fmtNum(r.rv_pa_cluster.ci_lo, 4)}, {fmtNum(r.rv_pa_cluster.ci_hi, 4)}]</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="p-2.5 rounded-lg bg-slate-50 dark:bg-[#1c273b] text-xs space-y-1">
              <div className="font-bold text-emerald-400">2순위 집중도 감사 (n={r2Aud?.total_n})</div>
              <div className="text-slate-300">
                • 임의의 투수 1명 제외(LOPO) 시 모두 RV&lt;0 유지: <strong>{r2Aud?.robust_negative_across_all_lopo ? "예 (편중 아님)" : "아니오"}</strong>
                <br />• 임의의 경기 1개 제외(LOGO) 시 모두 RV&lt;0 유지: <strong>{r2Aud?.robust_negative_across_all_logo ? "예 (전 경기 일관)" : "아니오"}</strong>
              </div>
            </div>
          </div>
        </ChartCard>

        <ChartCard
          title="06. 포수 선택 확률 모델 (P1→P4) & 포수 4인 요약"
          subtitle="관측된 최종 구종 기반 조건부 확률 · 포수 개인 단독 효과 단정 금지"
          filename="summary_s06_catcher"
          className="lg:col-span-6"
          rightSlot={
            <button onClick={() => setMenu("catcher")} className="px-2.5 py-1 rounded bg-indigo-600 text-white text-xs font-bold flex items-center gap-1">
              포수 지문 <ArrowRight className="w-3.5 h-3.5" />
            </button>
          }
        >
          <div className="space-y-3">
            <table className="w-full text-left text-sm font-mono tabular-nums">
              <thead className="border-b border-slate-200 dark:border-slate-700 text-xs text-slate-400">
                <tr>
                  <th className="py-1.5 px-2">모델</th>
                  <th className="py-1.5 px-2 text-right">Val720 LL</th>
                  <th className="py-1.5 px-2 text-right">Val720 Brier</th>
                  <th className="py-1.5 px-2 text-right">Val Top-1</th>
                  <th className="py-1.5 px-2 text-right">KS LL</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                {(p14?.models || []).map((m: any) => (
                  <tr key={m.key}>
                    <td className="py-1.5 px-2 font-sans font-bold">{m.name}</td>
                    <td className={`py-1.5 px-2 text-right ${m.key === p14.best_val_720g_logloss ? "text-emerald-400 font-bold" : ""}`}>{m.val_720g_logloss}</td>
                    <td className="py-1.5 px-2 text-right">{m.val_720g_brier}</td>
                    <td className="py-1.5 px-2 text-right">{m.val_720g_top1_pct}%</td>
                    <td className={`py-1.5 px-2 text-right ${m.key === p14.best_ks_logloss ? "text-sky-400 font-bold" : ""}`}>{m.ks_logloss}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 font-mono text-xs">
              {(cfp?.catchers || []).map((c: any) => (
                <div key={c.catcher_id} className="p-2 rounded bg-slate-50 dark:bg-[#1c273b]">
                  <div className="font-sans font-bold text-slate-900 dark:text-white">{c.catcher_name} ({c.team})</div>
                  <div className="text-slate-400 mt-0.5">KS {c.ks.n}구 · DATA {c.ks.data_match_rate.pct}%</div>
                  <div className={c.ks.intuition_avg_rv < 0 ? "text-emerald-400" : "text-rose-400"}>INTU RV {c.ks.intuition_avg_rv}</div>
                </div>
              ))}
            </div>
          </div>
        </ChartCard>
      </div>

      {/* SECTION 07: Batter Predictability Continuous Nonlinear Curve + PA Strategy */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
        <ChartCard
          title="07. 타자 예측 가능성(10분위 연속 곡선)과 실제 성과"
          subtitle="선택 확률(%) 증가에 따른 실제 RV(×100, 음수=투수 유리) 및 헛스윙률(%) 변화 · 비선형 2차항 검정 병기"
          filename="summary_s07_batter_curve"
          className="lg:col-span-7"
        >
          <div className="h-[230px]">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={decileChart} margin={{ top: 8, right: 12, left: -12, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" opacity={0.4} />
                <XAxis dataKey="label" tick={{ fontSize: 12, fill: "#94a3b8" }} />
                <YAxis yAxisId="rv" tick={{ fontSize: 12, fill: "#94a3b8" }} />
                <YAxis yAxisId="wh" orientation="right" tick={{ fontSize: 12, fill: "#38bdf8" }} unit="%" />
                <ReferenceLine yAxisId="rv" y={0} stroke="#64748b" strokeDasharray="3 3" />
                <Tooltip />
                <Bar yAxisId="rv" dataKey="rv100" name="실제 RV ×100 (음수=투수 유리)" fill="#6366f1" fillOpacity={0.7} radius={[3, 3, 0, 0]} />
                <Line yAxisId="wh" type="monotone" dataKey="whiff" name="헛스윙률(%)" stroke="#38bdf8" strokeWidth={2.5} dot={{ r: 3.5 }} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
          <div className="mt-2 flex flex-wrap gap-3 text-xs font-mono text-slate-400">
            <span>RV 2차항 p={bat?.nonlinearity_tests?.pitch_rv?.unadjusted_quadratic?.p_b2} (통제 후 p={bat?.nonlinearity_tests?.pitch_rv?.controlled_quadratic?.p_b2})</span>
            <span>헛스윙 선형 p={bat?.nonlinearity_tests?.is_whiff_int?.unadjusted_linear?.p_value}</span>
          </div>
        </ChartCard>

        <ChartCard
          title="타석 전체 전략 비교 (411 투구 타석)"
          subtitle="타석 종료구 기준 1회 집계 (중복 귀속 차단)"
          filename="summary_s07_pa"
          className="lg:col-span-5"
        >
          <table className="w-full text-left text-sm font-mono tabular-nums">
            <thead className="border-b border-slate-200 dark:border-slate-700 text-xs text-slate-400">
              <tr>
                <th className="py-1.5 px-2">전략</th>
                <th className="py-1.5 px-2 text-right">PA</th>
                <th className="py-1.5 px-2 text-right">OPS</th>
                <th className="py-1.5 px-2 text-right">삼진%</th>
                <th className="py-1.5 px-2 text-right">타석RV</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
              {[...(paSt?.by_share || []), ...(paSt?.by_putaway || [])].map((r: any) => (
                <tr key={r.label}>
                  <td className="py-2 px-2 font-sans font-bold text-xs">{r.label}</td>
                  <td className="py-2 px-2 text-right">{r.pa}</td>
                  <td className="py-2 px-2 text-right text-sky-400">{r.ops}</td>
                  <td className="py-2 px-2 text-right">{r.so_rate?.pct}%</td>
                  <td className="py-2 px-2 text-right">{fmtNum(r.mean_pa_rv, 3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </ChartCard>
      </div>

      {/* SECTION 08: Representative 12 Cases Quick Gallery */}
      <ChartCard
        title="08. 대표적인 한국시리즈 사례 12선 (4유형 × 3건 균형 선정)"
        subtitle={rep12?.selection_criteria}
        filename="summary_s08_cases12"
        rightSlot={
          <button onClick={() => setMenu("casebook")} className="px-2.5 py-1 rounded bg-amber-600 text-white text-xs font-bold flex items-center gap-1">
            전체 12사례 · 인터뷰 질문 <ArrowRight className="w-3.5 h-3.5" />
          </button>
        }
      >
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-2.5">
          {(rep12?.cases || []).map((c: any) => {
            const isGood = c.quadrant_key.endsWith("good");
            const isData = c.quadrant_key.startsWith("data");
            return (
              <button
                key={c.case_id}
                onClick={() => jumpToPerspective(c.raw_record_id)}
                className="text-left p-3 rounded-xl bg-slate-50 dark:bg-[#1c273b] border border-slate-200 dark:border-slate-700/70 hover:border-sky-400 transition space-y-1.5"
              >
                <div className="flex items-center justify-between gap-1 text-xs font-mono">
                  <span className={`px-1.5 py-0.5 rounded font-bold ${isData ? "bg-emerald-500/20 text-emerald-300" : "bg-sky-500/20 text-sky-300"}`}>
                    #{c.case_no} {isData ? "DATA" : "INTU"} · {isGood ? "호성과" : "불리"}
                  </span>
                  <span className="text-slate-400">{c.series_game}차전 {c.inning_str}</span>
                </div>
                <div className="font-bold text-sm text-slate-900 dark:text-white truncate">
                  {c.pitcher_name}/{c.catcher_name} vs {c.batter_name}
                </div>
                <div className="text-xs font-mono text-slate-300">
                  실제 <strong>{c.actual_pitch}</strong> ({c.actual_rank}위) vs 추천 {c.model_rec_pitch}
                </div>
                <div className="flex items-center justify-between text-xs font-mono pt-1 border-t border-slate-200 dark:border-slate-700/60">
                  <span className={c.actual_rv < 0 ? "text-emerald-400 font-bold" : "text-rose-400 font-bold"}>
                    RV {c.actual_rv > 0 ? "+" : ""}{c.actual_rv}
                  </span>
                  <span className="text-sky-400 flex items-center gap-0.5 font-sans">
                    <Eye className="w-3.5 h-3.5" /> 3관점 열기
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      </ChartCard>

      {/* SECTION 09 & 10: Conclusions & Limitations / Follow-Up Interview Agenda */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <ChartCard title="09. 현재까지의 연구 결론 (유의·미지지 결과 병기)" filename="summary_s09_conclusions">
          <div className="space-y-2.5 text-sm text-slate-700 dark:text-slate-200">
            <div className="flex items-start gap-2">
              <AlertCircle className="w-4 h-4 text-amber-400 shrink-0 mt-1" />
              <div><strong>[가설 미지지]</strong> DATA(390구)와 INTUITION(1,202구) 간 전체 실제 투구 RV 차이는 단순·조건보정·군집 SE 모두 통계적으로 유의하지 않았습니다(PA군집 p={olsCtx.pitch_rv?.pa_cluster?.p_value}).</div>
            </div>
            <div className="flex items-start gap-2">
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-1" />
              <div><strong>[유의한 발견 1]</strong> 기대 RV 대비 실제 RV 잔차에서는 INTUITION이 모델 예측치보다 유의하게 투수 유리 방향({fmtNum(olsCtx.rv_res?.coef_intuition_minus_data, 4)}, PA군집 p={olsCtx.rv_res?.pa_cluster?.p_value})으로 관측됐습니다.</div>
            </div>
            <div className="flex items-start gap-2">
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-1" />
              <div><strong>[유의한 발견 2]</strong> 직관적 대안은 모델과 크게 벗어난 공이 아니라 <strong>근접 2순위(n={r2Aud?.total_n}, RV {r2Aud?.overall_rv})·소폭 차이(ΔRV&lt;0.005)</strong> 구간에서 가장 효과적이었으며 특정 선수/경기에 편중되지 않았습니다.</div>
            </div>
            <div className="flex items-start gap-2">
              <AlertCircle className="w-4 h-4 text-sky-400 shrink-0 mt-1" />
              <div><strong>[타자 예측성]</strong> 극희소(&lt;10%)는 오히려 실점 위험이 높고, 적정 저빈도(10~25%)에서 헛스윙률이 가장 높았으나 연속 비선형성은 표본 한계로 단정할 수 없습니다.</div>
            </div>
          </div>
        </ChartCard>

        <ChartCard title="10. 연구의 한계 및 후속 취재 과제" filename="summary_s10_limits">
          <div className="space-y-2.5 text-sm text-slate-700 dark:text-slate-200">
            <p>• <strong>포수 요구 위치 부재:</strong> 실제 통과 좌표만 존재하며 사인 미트 위치는 미제공(`null`). 구종 선택의 옳고 그름과 제구 실행을 완벽히 분리하기 어렵습니다.</p>
            <p>• <strong>관측 데이터 선택 편향:</strong> 조건 보정(OLS FE)을 적용해도 당일 구위·타자 타이밍·벤치 사인 등 미관측 현장 변수가 남아 인과 효과로 단정할 수 없습니다.</p>
            <p>• <strong>한국시리즈 평가셋 성격:</strong> 학습에는 미포함됐으나 연구 고도화 과정에서 수치가 반복 점검되어 완전 미개봉 검증셋이 아닌 연구 평가셋으로 해석합니다.</p>
            <p>• <strong>후속 취재 과제:</strong> 대표 사례 12선(`04 CASEBOOK`)을 바탕으로 투수·포수에게 2순위/대안 구종 선택의 당일 근거를 직접 인터뷰 검증할 예정입니다.</p>
          </div>
        </ChartCard>
      </div>
    </div>
  );
};
