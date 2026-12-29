import React, { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiGet, filtersToQueryParams } from "../api/client";
import { useLab } from "../context/FilterContext";
import { FilterBar } from "../components/FilterBar";
import { ChartCard } from "../components/ChartCard";
import { fmtNum, fmtRate, getPitchColor, PITCH_ORDER, PITCH_RESULT_LABELS } from "../constants/pitches";

export const SequencePage: React.FC = () => {
  const { filters, jumpToDataWithFilter } = useLab();
  const [data, setData] = useState<any>(null);
  const [viewSource, setViewSource] = useState<"primary" | "regular_season_comparison">("primary");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    const qs = filtersToQueryParams(filters);
    apiGet<any>("/api/sequence", qs)
      .then(setData)
      .catch(console.error)
      .finally(() => setLoading(false));
  }, [filters]);

  if (loading && !data) {
    return <div className="p-8 text-xs font-mono text-slate-400">SEQUENCE 분석 로딩 중...</div>;
  }
  if (!data) return null;

  const cur = data[viewSource];
  const ksRef = data.primary;
  const regRef = data.regular_season_comparison;
  const rs = cur.repeat_vs_switch;
  const rsReg = regRef.repeat_vs_switch;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <div className="text-[10px] font-mono uppercase tracking-widest text-sky-500">03 · SEQUENCE</div>
          <h1 className="text-lg font-black tracking-tight text-slate-900 dark:text-white">
            연속 투구 볼배합 · 전환 행렬 · 코스 전환 분석
          </h1>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            ※ 모든 연속 조합은 동일 타석(pa_id)·동일 투수·동일 타자 경계 내에서만 산출됩니다(타석/교체 경계 넘김 원천 차단).
          </p>
        </div>
        <div className="flex items-center gap-1 bg-slate-100 dark:bg-[#0f1623] p-1 rounded border border-slate-200 dark:border-slate-800 text-xs font-mono">
          <button
            onClick={() => setViewSource("primary")}
            className={`px-2.5 py-1 rounded ${viewSource === "primary" ? "bg-sky-600 text-white font-bold" : "text-slate-400"}`}
          >
            현재 조회 ({ksRef.n_seq2.toLocaleString()} 연속구)
          </button>
          <button
            onClick={() => setViewSource("regular_season_comparison")}
            className={`px-2.5 py-1 rounded ${viewSource === "regular_season_comparison" ? "bg-indigo-600 text-white font-bold" : "text-slate-400"}`}
          >
            동일 조건 정규시즌 ({regRef.n_seq2.toLocaleString()} 연속구)
          </button>
        </div>
      </div>

      <FilterBar filteredCount={cur.n_seq2} totalLabel="유효 연속 투구" />

      {/* Repeat vs Switch & Speed/Location Delta KPI Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-2.5">
        <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3">
          <div className="text-[10px] font-mono text-slate-400">동일 구종 연속 비율</div>
          <div className="text-base font-mono font-bold mt-1">{rs.repeat_pct ?? "—"}%</div>
          <div className="text-[10px] text-slate-400 font-mono">
            {rs.repeat_n}/{cur.n_seq2} · 정규 {rsReg.repeat_pct ?? "—"}%
          </div>
        </div>
        <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3">
          <div className="text-[10px] font-mono text-slate-400">연속 vs 전환 헛스윙률</div>
          <div className="text-sm font-mono font-bold mt-1">
            연속 {rs.repeat_whiff.pct ?? "—"}% / 전환 {rs.switch_whiff.pct ?? "—"}%
          </div>
          <div className="text-[10px] text-slate-400 font-mono">
            RV: {fmtNum(rs.repeat_avg_rv, 4)} vs {fmtNum(rs.switch_avg_rv, 4)}
          </div>
        </div>
        <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3">
          <div className="text-[10px] font-mono text-slate-400">구종 전환 평균 구속 차</div>
          <div className="text-base font-mono font-bold mt-1">{fmtNum(rs.avg_abs_speed_diff_switch_kmh, 1, " km/h")}</div>
          <div className="text-[10px] text-slate-400 font-mono">정규 {fmtNum(rsReg.avg_abs_speed_diff_switch_kmh, 1, " km/h")}</div>
        </div>
        <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3">
          <div className="text-[10px] font-mono text-slate-400">연속 투구 평균 위치 차</div>
          <div className="text-base font-mono font-bold mt-1">{fmtNum(rs.avg_loc_dist_cm, 1, " cm")}</div>
          <div className="text-[10px] text-slate-400 font-mono">정규 {fmtNum(rsReg.avg_loc_dist_cm, 1, " cm")}</div>
        </div>
        <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3">
          <div className="text-[10px] font-mono text-slate-400">평균 좌우 / 상하 이동</div>
          <div className="text-sm font-mono font-bold mt-1">
            H {fmtNum(rs.avg_abs_horiz_shift_cm, 1)} / V {fmtNum(rs.avg_abs_vert_shift_cm, 1)} cm
          </div>
          <div className="text-[10px] text-slate-400 font-mono">실제 통과 위치 기준</div>
        </div>
      </div>

      {/* Transition Matrix Heatmap */}
      <ChartCard
        title="구종 A → 구종 B 전환 행렬 (행 합계 = 100%)"
        subtitle="셀 클릭 시 해당 2구 조합(직전 구종 → 다음 구종) 원본 투구 목록으로 이동"
        filename="sequence_transition_matrix"
      >
        <div className="overflow-x-auto">
          <table className="w-full text-center text-[11px] font-mono border-collapse tabular-nums">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-400">
                <th className="py-1.5 px-2 text-left">직전(A) \ 다음(B)</th>
                <th className="py-1.5 px-2 text-right">분모(n)</th>
                {cur.pitch_types.map((pt: string) => (
                  <th key={pt} className="py-1.5 px-2">
                    <span className="inline-flex items-center gap-1">
                      <span className="w-2 h-2 rounded-sm" style={{ backgroundColor: getPitchColor(pt) }} />
                      {pt}
                    </span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
              {cur.transition_matrix.map((row: any) => (
                <tr key={row.from}>
                  <td className="py-1.5 px-2 text-left font-sans font-bold whitespace-nowrap">{row.from}</td>
                  <td className="py-1.5 px-2 text-right text-slate-400">{row.total}</td>
                  {row.cells.map((cell: any) => {
                    const alpha = Math.min(0.8, (cell.pct / 55) * 0.75);
                    return (
                      <td
                        key={`${cell.from}-${cell.to}`}
                        onClick={() =>
                          cell.n > 0 &&
                          jumpToDataWithFilter({
                            prev_pitch_types: [cell.from],
                            pitch_types: [cell.to],
                          })
                        }
                        style={{
                          backgroundColor: cell.n > 0 ? `rgba(56, 189, 248, ${alpha})` : "transparent",
                        }}
                        className={`py-1.5 px-1.5 border border-slate-100 dark:border-slate-800/50 ${
                          cell.n > 0 ? "cursor-pointer hover:ring-1 hover:ring-white" : "text-slate-600"
                        }`}
                        title={`${cell.from} → ${cell.to}: ${cell.pct}% (${cell.n}/${cell.den}) | Whiff ${fmtRate(cell.whiff_rate)} | RV ${fmtNum(cell.avg_rv, 4)}`}
                      >
                        <div className="font-bold">{cell.n > 0 ? `${cell.pct}%` : "·"}</div>
                        {cell.n > 0 && <div className="text-[9px] opacity-75">({cell.n})</div>}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </ChartCard>

      {/* 2-Pitch Combos + Previous Result Response */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
        <ChartCard
          title="2구 연속 구종 조합 TOP 20 (구속 차 · 위치 차 · 헛스윙 · 기대실점)"
          subtitle="행 클릭 시 해당 조합 투구 목록으로 이동"
          filename="sequence_combos_2"
          className="lg:col-span-7"
        >
          <div className="overflow-x-auto max-h-[340px] overflow-y-auto">
            <table className="w-full text-left text-[11px] tabular-nums">
              <thead className="sticky top-0 bg-white dark:bg-[#0f1623] border-b border-slate-200 dark:border-slate-800 text-[10px] font-mono text-slate-400">
                <tr>
                  <th className="py-1.5 px-2">조합 (A → B)</th>
                  <th className="py-1.5 px-2 text-right">n (%)</th>
                  <th className="py-1.5 px-2 text-right">구속차</th>
                  <th className="py-1.5 px-2 text-right">위치차(cm)</th>
                  <th className="py-1.5 px-2 text-right">헛스윙률</th>
                  <th className="py-1.5 px-2 text-right">평균 RV</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                {cur.combos_2.map((c: any) => (
                  <tr
                    key={c.pair}
                    onClick={() => jumpToDataWithFilter({ prev_pitch_types: [c.from], pitch_types: [c.to] })}
                    className="hover:bg-sky-500/10 cursor-pointer"
                  >
                    <td className="py-1.5 px-2 font-semibold">{c.pair}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{c.n} ({c.pct}%)</td>
                    <td className="py-1.5 px-2 text-right font-mono">{fmtNum(c.avg_speed_diff_kmh, 1)}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{fmtNum(c.avg_loc_dist_cm, 1)}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{fmtRate(c.whiff_rate)}</td>
                    <td className={`py-1.5 px-2 text-right font-mono ${c.avg_rv < 0 ? "text-emerald-400" : "text-amber-400"}`}>
                      {fmtNum(c.avg_rv, 4)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ChartCard>

        <ChartCard
          title="직전 투구 결과에 따른 다음 구종 선택 (%)"
          subtitle="루킹·볼·헛스윙·파울 직후 다음 투구 구종 분포"
          filename="sequence_by_prev_result"
          className="lg:col-span-5"
        >
          <div className="h-[260px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={cur.by_prev_result} margin={{ top: 8, right: 8, left: -14, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" opacity={0.4} />
                <XAxis
                  dataKey="prev_result"
                  tickFormatter={(v) => PITCH_RESULT_LABELS[v]?.label || v}
                  tick={{ fontSize: 10, fill: "#94a3b8" }}
                />
                <YAxis tick={{ fontSize: 10, fill: "#94a3b8" }} unit="%" domain={[0, 100]} />
                <Tooltip contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 11 }} />
                <Legend wrapperStyle={{ fontSize: 10 }} />
                {PITCH_ORDER.map((pt) => (
                  <Bar key={pt} dataKey={pt} stackId="pr" fill={getPitchColor(pt)} />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="mt-2 flex flex-wrap gap-2 text-[10px] font-mono text-slate-400">
            {cur.by_prev_result.map((r: any) => (
              <span key={r.prev_result} className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800/60">
                {PITCH_RESULT_LABELS[r.prev_result]?.short}: 동일구종반복 {fmtRate(r.repeat_rate)}
              </span>
            ))}
          </div>
        </ChartCard>
      </div>

      {/* 3-Pitch Combos + Full PA Patterns */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <ChartCard title="3구 연속 구종 조합 TOP 15" subtitle={`동일 타석 내 3구 이상 연속 (총 ${cur.n_seq3}건)`} filename="sequence_combos_3">
          <div className="overflow-x-auto max-h-[260px] overflow-y-auto">
            <table className="w-full text-left text-[11px] tabular-nums">
              <thead className="sticky top-0 bg-white dark:bg-[#0f1623] border-b border-slate-200 dark:border-slate-800 text-[10px] font-mono text-slate-400">
                <tr>
                  <th className="py-1.5 px-2">3구 조합</th>
                  <th className="py-1.5 px-2 text-right">n (%)</th>
                  <th className="py-1.5 px-2 text-right">3구째 헛스윙률</th>
                  <th className="py-1.5 px-2 text-right">평균 RV</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                {cur.combos_3.map((c: any) => (
                  <tr key={c.triple}>
                    <td className="py-1.5 px-2 font-medium">{c.triple}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{c.n} ({c.pct}%)</td>
                    <td className="py-1.5 px-2 text-right font-mono">{fmtRate(c.whiff_rate)}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{fmtNum(c.avg_rv, 4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ChartCard>

        <ChartCard title="타석 전체 볼배합 패턴 TOP 15" subtitle="타석 시작~종료까지 전체 구종 시퀀스별 결과" filename="sequence_pa_patterns">
          <div className="overflow-x-auto max-h-[260px] overflow-y-auto">
            <table className="w-full text-left text-[11px] tabular-nums">
              <thead className="sticky top-0 bg-white dark:bg-[#0f1623] border-b border-slate-200 dark:border-slate-800 text-[10px] font-mono text-slate-400">
                <tr>
                  <th className="py-1.5 px-2">타석 전체 패턴</th>
                  <th className="py-1.5 px-2 text-right">타석수</th>
                  <th className="py-1.5 px-2 text-right">삼진율</th>
                  <th className="py-1.5 px-2 text-right">피안타율</th>
                  <th className="py-1.5 px-2 text-right">아웃율</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                {cur.pa_patterns.map((p: any) => (
                  <tr key={p.pattern}>
                    <td className="py-1.5 px-2 font-medium">{p.pattern}</td>
                    <td className="py-1.5 px-2 text-right font-mono font-bold">{p.n}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{fmtRate(p.so_rate)}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{fmtRate(p.hit_rate)}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{fmtRate(p.out_rate)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ChartCard>
      </div>

      {/* First Pitch vs Putaway Pitch */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <ChartCard title="초구 구종과 타석 최종 결과" subtitle="초구 스트라이크율(투구 단위)과 타석 최종 BA/OPS(타석 단위) 구분 표기" filename="sequence_first_pitch">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[11px] tabular-nums">
              <thead className="border-b border-slate-200 dark:border-slate-800 text-[10px] font-mono text-slate-400">
                <tr>
                  <th className="py-1.5 px-2">초구 구종</th>
                  <th className="py-1.5 px-2 text-right">n (%)</th>
                  <th className="py-1.5 px-2 text-right">초구 Str%</th>
                  <th className="py-1.5 px-2 text-right">타석 PA</th>
                  <th className="py-1.5 px-2 text-right">최종 피타율</th>
                  <th className="py-1.5 px-2 text-right">최종 피OPS</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                {cur.first_pitch.map((r: any) => (
                  <tr key={r.pitch_type}>
                    <td className="py-1.5 px-2 font-semibold">{r.pitch_type}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{r.n} ({r.usage_pct}%)</td>
                    <td className="py-1.5 px-2 text-right font-mono">{fmtRate(r.first_strike_rate)}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{r.pa_stats.pa}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{r.pa_stats.ba ?? "—"}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{r.pa_stats.ops ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ChartCard>

        <ChartCard title="결정구 (2스트라이크 마지막 투구) 구종 · 위치 · 성과" subtitle="실제 통과 위치 기준 존 내 비율 및 평균 (X, Z) 좌표" filename="sequence_putaway">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[11px] tabular-nums">
              <thead className="border-b border-slate-200 dark:border-slate-800 text-[10px] font-mono text-slate-400">
                <tr>
                  <th className="py-1.5 px-2">결정구</th>
                  <th className="py-1.5 px-2 text-right">n (%)</th>
                  <th className="py-1.5 px-2 text-right">삼진률</th>
                  <th className="py-1.5 px-2 text-right">헛스윙률</th>
                  <th className="py-1.5 px-2 text-right">존 내%</th>
                  <th className="py-1.5 px-2 text-right">평균(X,Z)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                {cur.putaway.map((r: any) => (
                  <tr key={r.pitch_type}>
                    <td className="py-1.5 px-2 font-semibold">{r.pitch_type}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{r.n} ({r.usage_pct}%)</td>
                    <td className="py-1.5 px-2 text-right font-mono">{fmtRate(r.so_rate)}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{fmtRate(r.whiff_rate)}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{fmtRate(r.in_zone_rate)}</td>
                    <td className="py-1.5 px-2 text-right font-mono text-slate-400">
                      ({fmtNum(r.avg_plate_x, 2)}, {fmtNum(r.avg_plate_z, 2)})
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ChartCard>
      </div>
    </div>
  );
};
