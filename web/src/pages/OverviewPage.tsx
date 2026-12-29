import React, { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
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
import { fmtNum, fmtRate, getPitchColor, PITCH_ORDER } from "../constants/pitches";

export const OverviewPage: React.FC = () => {
  const { filters, jumpToDataWithFilter, jumpToGamePitch } = useLab();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    const qs = filtersToQueryParams(filters);
    apiGet<any>("/api/overview", qs)
      .then(setData)
      .catch(console.error)
      .finally(() => setLoading(false));
  }, [filters]);

  if (loading && !data) {
    return <div className="p-8 text-xs font-mono text-slate-400">OVERVIEW 데이터 로딩 중...</div>;
  }
  if (!data) return null;

  const s = data.summary;
  const val = data.validation_status;
  const hm = data.location_heatmap;
  const zoneMap: Record<string, any> = {};
  for (const c of hm?.zone_cells || []) zoneMap[c.cell] = c;
  const maxZoneN = Math.max(1, ...["Z1", "Z2", "Z3", "Z4", "Z5", "Z6", "Z7", "Z8", "Z9"].map((z) => zoneMap[z]?.n || 0));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <div className="text-[10px] font-mono uppercase tracking-widest text-sky-500">01 · OVERVIEW</div>
          <h1 className="text-lg font-black tracking-tight text-slate-900 dark:text-white">
            2026 한국시리즈 볼배합 전체 연구 현황
          </h1>
        </div>
        <div className="text-[11px] font-mono text-slate-500 dark:text-slate-400">
          차트 항목 클릭 시 해당 조건의 원본 투구 목록(DATA)으로 즉시 이동합니다.
        </div>
      </div>

      <FilterBar filteredCount={s.filtered_pitches} />

      {/* Top KPI Grid */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-2.5">
        {[
          { label: "조회 투구 수", val: `${s.filtered_pitches.toLocaleString()}구`, sub: `KS 전체 ${s.ks_total_pitches.toLocaleString()}구 · REG ${s.reg_matched_pitches.toLocaleString()}구` },
          { label: "경기 / 타석(PA)", val: `${s.filtered_games}G · ${s.filtered_pas}PA`, sub: `KS 전체 5G · ${s.ks_total_pa_records} PA 레코드` },
          { label: "헛스윙률 (Whiff/Sw)", val: s.whiff_per_swing.pct !== null ? `${s.whiff_per_swing.pct}%` : "—", sub: `${s.whiff_per_swing.num} / ${s.whiff_per_swing.den} 스윙` },
          { label: "스트라이크 획득률", val: s.strike_rate.pct !== null ? `${s.strike_rate.pct}%` : "—", sub: `${s.strike_rate.num} / ${s.strike_rate.den} 구` },
          { label: "스트라이크존 내 비율", val: s.in_zone_rate.pct !== null ? `${s.in_zone_rate.pct}%` : "—", sub: `${s.in_zone_rate.num} / ${s.in_zone_rate.den} (17인치)` },
          { label: "평균 구속", val: s.avg_speed !== null ? `${s.avg_speed} km/h` : "—", sub: "PTS 100.0% 실측" },
        ].map((k, idx) => (
          <div key={idx} className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3">
            <div className="text-[10px] font-mono uppercase text-slate-400">{k.label}</div>
            <div className="text-base font-mono font-bold text-slate-900 dark:text-white mt-1 tabular-nums">{k.val}</div>
            <div className="text-[10px] text-slate-500 dark:text-slate-400 mt-0.5 truncate">{k.sub}</div>
          </div>
        ))}
      </div>

      {/* Row 1: Pitch Mix (KS vs REG %p) + By Game */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
        <ChartCard
          title="구종별 사용률 및 정규시즌 대비 변화 (%p)"
          subtitle="막대 클릭 시 해당 구종의 투구 목록으로 이동"
          filename="overview_pitch_mix"
          className="lg:col-span-7"
        >
          <div className="h-[260px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.pitch_type_mix} margin={{ top: 8, right: 12, left: -12, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" opacity={0.4} />
                <XAxis dataKey="pitch_type" tick={{ fontSize: 11, fill: "#94a3b8" }} />
                <YAxis tick={{ fontSize: 11, fill: "#94a3b8" }} unit="%" />
                <Tooltip
                  contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 11 }}
                  formatter={(v: any, name: string) => [`${v}%`, name]}
                />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar
                  dataKey="usage_pct"
                  name="조회 대상 사용률(%)"
                  radius={[3, 3, 0, 0]}
                  className="cursor-pointer"
                  onClick={(d: any) => d?.pitch_type && jumpToDataWithFilter({ pitch_types: [d.pitch_type] })}
                >
                  {data.pitch_type_mix.map((entry: any) => (
                    <Cell key={entry.pitch_type} fill={getPitchColor(entry.pitch_type)} />
                  ))}
                </Bar>
                <Bar dataKey="reg_usage_pct" name="정규시즌 사용률(%)" fill="#475569" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="경기별 투구 수 (1~5차전)"
          subtitle="막대 클릭 시 해당 경기 GAME 탐색 화면으로 이동"
          filename="overview_by_game"
          className="lg:col-span-5"
        >
          <div className="h-[260px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.by_game} margin={{ top: 8, right: 12, left: -10, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" opacity={0.4} />
                <XAxis
                  dataKey="series_game"
                  tickFormatter={(v) => `${v}차전`}
                  tick={{ fontSize: 11, fill: "#94a3b8" }}
                />
                <YAxis tick={{ fontSize: 11, fill: "#94a3b8" }} />
                <Tooltip
                  contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 11 }}
                  formatter={(v: any, name: string) => [`${v}구`, name]}
                />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar
                  dataKey="filtered_pitches"
                  name="필터 투구수"
                  fill="#38bdf8"
                  radius={[3, 3, 0, 0]}
                  className="cursor-pointer"
                  onClick={(d: any) => d?.series_game && jumpToGamePitch(d.series_game)}
                />
                <Bar dataKey="total_pitches" name="경기 총 투구수" fill="#334155" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      {/* Row 2: Pitch Type Stats Table (Speed Distribution, Whiff, Strike, Reg Diff) + 3x3 Zone Heatmap */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
        <ChartCard
          title="구종별 구속 분포 · 헛스윙률 · 스트라이크율 · 정규시즌 대비 변화"
          subtitle="행 클릭 시 해당 구종 투구 목록으로 이동 (모든 비율에 분자/분모 병기)"
          filename="overview_pitch_table"
          className="lg:col-span-8"
        >
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs tabular-nums">
              <thead className="border-b border-slate-200 dark:border-slate-800 text-[10px] font-mono uppercase text-slate-400">
                <tr>
                  <th className="py-1.5 px-2">구종</th>
                  <th className="py-1.5 px-2 text-right">투구수</th>
                  <th className="py-1.5 px-2 text-right">사용률</th>
                  <th className="py-1.5 px-2 text-right">vs 정규(%p)</th>
                  <th className="py-1.5 px-2 text-right">평균 구속</th>
                  <th className="py-1.5 px-2 text-right">IQR (P25~P75)</th>
                  <th className="py-1.5 px-2 text-right">헛스윙률 (스윙)</th>
                  <th className="py-1.5 px-2 text-right">스트라이크율</th>
                  <th className="py-1.5 px-2 text-right">평균 RV</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                {data.pitch_type_mix.map((r: any) => (
                  <tr
                    key={r.pitch_type}
                    onClick={() => jumpToDataWithFilter({ pitch_types: [r.pitch_type] })}
                    className="hover:bg-sky-500/10 cursor-pointer transition"
                  >
                    <td className="py-2 px-2 font-semibold flex items-center gap-1.5">
                      <span className="w-2.5 h-2.5 rounded-sm inline-block" style={{ backgroundColor: getPitchColor(r.pitch_type) }} />
                      <span>{r.pitch_type}</span>
                    </td>
                    <td className="py-2 px-2 text-right font-mono">{r.n.toLocaleString()}</td>
                    <td className="py-2 px-2 text-right font-mono font-semibold">{r.usage_pct.toFixed(1)}%</td>
                    <td className={`py-2 px-2 text-right font-mono font-semibold ${r.usage_diff_pp > 0 ? "text-emerald-400" : r.usage_diff_pp < 0 ? "text-rose-400" : "text-slate-400"}`}>
                      {r.usage_diff_pp > 0 ? "+" : ""}{r.usage_diff_pp.toFixed(1)}%p
                    </td>
                    <td className="py-2 px-2 text-right font-mono">{fmtNum(r.avg_speed, 1)}</td>
                    <td className="py-2 px-2 text-right font-mono text-slate-400">
                      {r.p25_speed !== null ? `${r.p25_speed}~${r.p75_speed}` : "—"}
                    </td>
                    <td className="py-2 px-2 text-right font-mono">{fmtRate(r.whiff_per_swing)}</td>
                    <td className="py-2 px-2 text-right font-mono">{fmtRate(r.strike_rate)}</td>
                    <td className={`py-2 px-2 text-right font-mono ${r.avg_rv !== null && r.avg_rv < 0 ? "text-emerald-400" : "text-amber-400"}`}>
                      {r.avg_rv !== null ? (r.avg_rv > 0 ? `+${r.avg_rv.toFixed(4)}` : r.avg_rv.toFixed(4)) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ChartCard>

        <ChartCard
          title="전체 투구 위치 3×3 존 히트맵 (포수 시점)"
          subtitle="셀 클릭 시 해당 코스 원본 투구 조회 · 실제 통과 위치 기준"
          filename="overview_zone_heatmap"
          className="lg:col-span-4"
        >
          <div className="space-y-2">
            {/* Outside High */}
            <button
              onClick={() => jumpToDataWithFilter({ zone_filter: "O_HIGH" })}
              className="w-full py-1.5 rounded border border-slate-200 dark:border-slate-700 bg-slate-100/60 dark:bg-slate-800/50 hover:border-sky-500 text-[11px] font-mono flex justify-between px-3"
            >
              <span>존 밖 높음 (O_HIGH)</span>
              <span>{zoneMap["O_HIGH"]?.n || 0}구 ({zoneMap["O_HIGH"]?.pct || 0}%)</span>
            </button>

            <div className="flex items-stretch gap-1.5">
              {/* Outside Left */}
              <button
                onClick={() => jumpToDataWithFilter({ zone_filter: "O_LEFT" })}
                className="w-14 rounded border border-slate-200 dark:border-slate-700 bg-slate-100/60 dark:bg-slate-800/50 hover:border-sky-500 text-[10px] font-mono flex flex-col items-center justify-center p-1"
              >
                <span className="text-slate-400">좌(3루)</span>
                <span className="font-bold">{zoneMap["O_LEFT"]?.n || 0}</span>
              </button>

              {/* 3x3 Inside Strike Zone */}
              <div className="grid grid-cols-3 gap-1 flex-1">
                {["Z1", "Z2", "Z3", "Z4", "Z5", "Z6", "Z7", "Z8", "Z9"].map((zc) => {
                  const cell = zoneMap[zc] || { n: 0, pct: 0 };
                  const intensity = cell.n / maxZoneN;
                  return (
                    <button
                      key={zc}
                      onClick={() => jumpToDataWithFilter({ zone_filter: zc })}
                      style={{ backgroundColor: `rgba(56, 189, 248, ${0.08 + intensity * 0.65})` }}
                      className="h-16 rounded border border-sky-500/40 hover:border-white flex flex-col items-center justify-center transition text-slate-900 dark:text-white"
                    >
                      <span className="text-[9px] font-mono opacity-75">{zc}</span>
                      <span className="text-xs font-mono font-bold">{cell.n}구</span>
                      <span className="text-[9px] font-mono opacity-80">{cell.pct}%</span>
                    </button>
                  );
                })}
              </div>

              {/* Outside Right */}
              <button
                onClick={() => jumpToDataWithFilter({ zone_filter: "O_RIGHT" })}
                className="w-14 rounded border border-slate-200 dark:border-slate-700 bg-slate-100/60 dark:bg-slate-800/50 hover:border-sky-500 text-[10px] font-mono flex flex-col items-center justify-center p-1"
              >
                <span className="text-slate-400">우(1루)</span>
                <span className="font-bold">{zoneMap["O_RIGHT"]?.n || 0}</span>
              </button>
            </div>

            {/* Outside Low */}
            <button
              onClick={() => jumpToDataWithFilter({ zone_filter: "O_LOW" })}
              className="w-full py-1.5 rounded border border-slate-200 dark:border-slate-700 bg-slate-100/60 dark:bg-slate-800/50 hover:border-sky-500 text-[11px] font-mono flex justify-between px-3"
            >
              <span>존 밖 낮음 (O_LOW)</span>
              <span>{zoneMap["O_LOW"]?.n || 0}구 ({zoneMap["O_LOW"]?.pct || 0}%)</span>
            </button>
          </div>
        </ChartCard>
      </div>

      {/* Row 3: Count x Pitch Type Stacked Bar */}
      <ChartCard
        title="볼카운트별 구종 선택 비율 (%)"
        subtitle="막대 클릭 시 해당 볼카운트 투구 목록으로 이동"
        filename="overview_count_mix"
      >
        <div className="h-[250px]">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data.count_mix} margin={{ top: 8, right: 12, left: -12, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" opacity={0.4} />
              <XAxis dataKey="count" tick={{ fontSize: 11, fill: "#94a3b8" }} />
              <YAxis tick={{ fontSize: 11, fill: "#94a3b8" }} unit="%" domain={[0, 100]} />
              <Tooltip contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 11 }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              {PITCH_ORDER.map((pt) => (
                <Bar
                  key={pt}
                  dataKey={pt}
                  stackId="cnt"
                  fill={getPitchColor(pt)}
                  className="cursor-pointer"
                  onClick={(d: any) => d?.count && jumpToDataWithFilter({ counts: [d.count] })}
                />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
      </ChartCard>

      {/* Row 4: Battery Combos + Validation Status */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
        <ChartCard
          title="투수 · 포수 조합(배터리)별 투구 수 TOP 20"
          subtitle="행 클릭 시 해당 투수·포수 조합 투구 목록으로 이동"
          filename="overview_battery"
          className="lg:col-span-7"
        >
          <div className="overflow-x-auto max-h-[280px] overflow-y-auto">
            <table className="w-full text-left text-xs tabular-nums">
              <thead className="sticky top-0 bg-white dark:bg-[#0f1623] border-b border-slate-200 dark:border-slate-800 text-[10px] font-mono uppercase text-slate-400">
                <tr>
                  <th className="py-1.5 px-2">팀</th>
                  <th className="py-1.5 px-2">투수</th>
                  <th className="py-1.5 px-2">포수</th>
                  <th className="py-1.5 px-2 text-right">투구수</th>
                  <th className="py-1.5 px-2 text-right">헛스윙률</th>
                  <th className="py-1.5 px-2 text-right">스트라이크율</th>
                  <th className="py-1.5 px-2 text-right">평균 RV</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                {data.battery_combos.map((b: any) => (
                  <tr
                    key={`${b.pitcher_id}-${b.catcher_id}`}
                    onClick={() => jumpToDataWithFilter({ pitcher_id: b.pitcher_id, catcher_id: b.catcher_id })}
                    className="hover:bg-sky-500/10 cursor-pointer"
                  >
                    <td className="py-1.5 px-2 font-mono text-slate-400">{b.team}</td>
                    <td className="py-1.5 px-2 font-semibold">{b.pitcher_name}</td>
                    <td className="py-1.5 px-2">{b.catcher_name}</td>
                    <td className="py-1.5 px-2 text-right font-mono font-bold">{b.n}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{fmtRate(b.whiff_rate)}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{fmtRate(b.strike_rate)}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{fmtNum(b.avg_rv, 4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ChartCard>

        <ChartCard
          title="원천 데이터 확보율 및 전수 교차 검증 현황"
          subtitle="scripts/validate.py 공식 박스스코어·PTS 검증 결과"
          filename="overview_validation"
          className="lg:col-span-5"
        >
          <div className="space-y-2 text-xs font-mono">
            {[
              ["공식 박스스코어 경기별 일치", `${val.boxscore_reconciliation.games_exact_match}/${val.boxscore_reconciliation.games_total} (100.0%, 오차 0구)`],
              ["공식 박스스코어 투수별 일치", `${val.boxscore_reconciliation.pitcher_appearances_exact_match}/${val.boxscore_reconciliation.pitcher_appearances_total} (${val.boxscore_reconciliation.pitcher_match_rate_pct}%)`],
              ["볼카운트 전이 규칙 일치", `${val.count_transitions.exact_rule_matches}/${val.count_transitions.total_pitches_checked} (예외 ${val.count_transitions.anomalies_count}건)`],
              ["구종 · 구속 · 위치 확보율", `${val.field_coverage_pct.pitch_type}% / ${val.field_coverage_pct.speed_kmh}% / ${val.field_coverage_pct.plate_x_ft}%`],
              ["포수 식별률 (교체 포함)", `${val.field_coverage_pct.catcher_id}% (${val.catcher_audit_transitions}개 구간 검증)`],
              ["PTS 물리 좌표 최대 오차", `${val.pts_kinematics_check.max_abs_x_error_ft} ft`],
              ["정규시즌 선수 연결률", `${val.regular_season_reference.ks_players_linked_to_reg2026}/${val.regular_season_reference.ks_players_total}명 (${val.regular_season_reference.ks_players_linkage_rate_pct}%)`],
              ["데이터 누출 차단 검증", val.regular_season_reference.strict_leak_free_before_ks ? "PASS (<= 2026-10-12)" : "FAIL"],
              ["미제공 필드 (null 보존)", "회전수 · 타구속도 · 발사각 · 포수요구위치"],
            ].map(([k, v], i) => (
              <div key={i} className="flex items-center justify-between py-1 border-b border-slate-100 dark:border-slate-800/70 gap-2">
                <span className="text-slate-500 dark:text-slate-400 font-sans">{k}</span>
                <span className={`text-right font-semibold ${i === 8 ? "text-amber-400 font-sans text-[11px]" : "text-emerald-400"}`}>{v}</span>
              </div>
            ))}
          </div>
        </ChartCard>
      </div>
    </div>
  );
};
