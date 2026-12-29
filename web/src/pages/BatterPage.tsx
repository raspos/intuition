import React, { useEffect, useState } from "react";
import { apiGet, filtersToQueryParams } from "../api/client";
import { useLab } from "../context/FilterContext";
import { ChartCard } from "../components/ChartCard";
import { fmtNum, fmtRate, getPitchColor } from "../constants/pitches";

export const BatterPage: React.FC = () => {
  const { filters, options, jumpToDataWithFilter } = useLab();
  const [batterId, setBatterId] = useState<string>(filters.batter_id || "");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!batterId && options?.batters?.length) {
      setBatterId(options.batters[0].batter_id);
    }
  }, [options, batterId]);

  useEffect(() => {
    if (!batterId) return;
    setLoading(true);
    const qs = filtersToQueryParams(filters);
    apiGet<any>(`/api/batter/${batterId}`, qs)
      .then(setData)
      .catch(console.error)
      .finally(() => setLoading(false));
  }, [batterId, filters.series_games, filters.pitcher_throws, filters.counts]);

  const b = data?.player;
  const zoneMap: Record<string, any> = {};
  for (const c of data?.zone_grid_ks?.zone_cells || []) zoneMap[c.cell] = c;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-[10px] font-mono uppercase tracking-widest text-sky-500">05 · BATTER</div>
          <h1 className="text-lg font-black tracking-tight text-slate-900 dark:text-white">
            타자별 구종 · 코스 · 구속 구간 대응 분석
          </h1>
          <p className="text-[11px] text-slate-500 dark:text-slate-400">
            ※ 타석 단위 성과(PA/BA/OPS)와 투구 단위 성과(Swing%/Whiff%/RV)를 명확히 분리 표기합니다. 존 셀 클릭 시 원본 투구를 조회합니다.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={batterId}
            onChange={(e) => setBatterId(e.target.value)}
            className="h-8 px-3 text-xs font-semibold rounded-md bg-white dark:bg-[#0f1623] border border-slate-300 dark:border-slate-700"
          >
            {options?.batters.map((bt) => (
              <option key={bt.batter_id} value={bt.batter_id}>
                {bt.batter_name} ({bt.batting_team} · {bt.batter_bats}HB · KS {bt.ks_pitches}구)
              </option>
            ))}
          </select>
          {batterId && (
            <button
              onClick={() => jumpToDataWithFilter({ batter_id: batterId })}
              className="h-8 px-3 text-xs font-mono rounded-md bg-sky-600 text-white hover:bg-sky-500"
            >
              원본 투구 조회
            </button>
          )}
        </div>
      </div>

      {loading && !data && <div className="p-8 text-xs font-mono text-slate-400">타자 데이터 로딩 중...</div>}

      {data && (
        <>
          {/* Summary Banner: PA Metrics vs Pitch Discipline Metrics */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
            <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="font-black text-sm">{b?.player_name} ({b?.team} · {b?.hit_type_raw})</span>
                <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-sky-500/15 text-sky-400">타석 단위 성과 (PA)</span>
              </div>
              <div className="grid grid-cols-2 gap-2 text-xs font-mono">
                <div className="p-2 rounded bg-slate-50 dark:bg-[#141d2e]">
                  <div className="text-[10px] text-slate-400">한국시리즈 ({data.ks_summary.pa_stats.pa} PA / {data.ks_summary.pitches}구)</div>
                  <div className="font-bold mt-0.5">
                    BA {data.ks_summary.pa_stats.ba ?? "—"} · OBP {data.ks_summary.pa_stats.obp ?? "—"} · OPS {data.ks_summary.pa_stats.ops ?? "—"}
                  </div>
                  <div className="text-[10px] text-slate-400">H {data.ks_summary.pa_stats.hits} · HR {data.ks_summary.pa_stats.hr} · BB {data.ks_summary.pa_stats.bb} · SO {data.ks_summary.pa_stats.so}</div>
                </div>
                <div className="p-2 rounded bg-slate-50 dark:bg-[#141d2e]">
                  <div className="text-[10px] text-slate-400">2026 정규시즌 ({data.reg_summary.pa_stats.pa} PA / {data.reg_summary.pitches}구)</div>
                  <div className="font-bold mt-0.5">
                    BA {data.reg_summary.pa_stats.ba ?? "—"} · OBP {data.reg_summary.pa_stats.obp ?? "—"} · OPS {data.reg_summary.pa_stats.ops ?? "—"}
                  </div>
                  <div className="text-[10px] text-slate-400">H {data.reg_summary.pa_stats.hits} · HR {data.reg_summary.pa_stats.hr} · BB {data.reg_summary.pa_stats.bb} · SO {data.reg_summary.pa_stats.so}</div>
                </div>
              </div>
            </div>

            <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="font-bold text-xs">스트라이크존 안팎 반응 (투구 단위 선구안)</span>
                <span className="text-[10px] font-mono text-slate-400">KS vs 정규시즌</span>
              </div>
              <div className="grid grid-cols-2 gap-2 text-xs font-mono">
                <div className="p-2 rounded bg-slate-50 dark:bg-[#141d2e] space-y-0.5">
                  <div className="text-[10px] text-sky-400">존 내 스윙 / 헛스윙 (KS)</div>
                  <div>Z-Swing: {fmtRate(data.ks_summary.discipline.zone_swing_pct)}</div>
                  <div>Z-Whiff: {fmtRate(data.ks_summary.discipline.zone_whiff_pct)}</div>
                  <div className="text-[10px] text-slate-400">정규 Z-Swing {data.reg_summary.discipline.zone_swing_pct.pct ?? "—"}%</div>
                </div>
                <div className="p-2 rounded bg-slate-50 dark:bg-[#141d2e] space-y-0.5">
                  <div className="text-[10px] text-rose-400">존 밖 유인구 반응 (KS)</div>
                  <div>Chase%: {fmtRate(data.ks_summary.discipline.chase_pct)}</div>
                  <div>O-Whiff: {fmtRate(data.ks_summary.discipline.chase_whiff_pct)}</div>
                  <div className="text-[10px] text-slate-400">정규 Chase {data.reg_summary.discipline.chase_pct.pct ?? "—"}%</div>
                </div>
              </div>
            </div>
          </div>

          {/* Pitch Type Performance Table + Interactive Clickable Strike Zone Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
            <ChartCard
              title="구종별 상대 성과 (한국시리즈 vs 정규시즌)"
              subtitle="행 클릭 시 해당 타자·구종 원본 투구 조회"
              filename={`batter_${batterId}_pitch_types`}
              className="lg:col-span-8"
            >
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[11px] tabular-nums whitespace-nowrap">
                  <thead className="border-b border-slate-200 dark:border-slate-800 text-[10px] font-mono text-slate-400">
                    <tr>
                      <th className="py-1.5 px-2">구종</th>
                      <th className="py-1.5 px-2 text-right">KS 투구</th>
                      <th className="py-1.5 px-2 text-right">KS Swing%</th>
                      <th className="py-1.5 px-2 text-right">KS Whiff%</th>
                      <th className="py-1.5 px-2 text-right">KS 타석 BA(PA)</th>
                      <th className="py-1.5 px-2 text-right">정규 투구</th>
                      <th className="py-1.5 px-2 text-right">정규 Whiff%</th>
                      <th className="py-1.5 px-2 text-right">정규 타석 BA(PA)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                    {data.by_pitch_type.map((r: any) => (
                      <tr
                        key={r.pitch_type}
                        onClick={() => jumpToDataWithFilter({ batter_id: batterId, pitch_types: [r.pitch_type] })}
                        className="hover:bg-sky-500/10 cursor-pointer"
                      >
                        <td className="py-1.5 px-2 font-bold flex items-center gap-1.5">
                          <span className="w-2.5 h-2.5 rounded-sm" style={{ backgroundColor: getPitchColor(r.pitch_type) }} />
                          {r.pitch_type}
                        </td>
                        <td className="py-1.5 px-2 text-right font-mono">{r.ks_n}</td>
                        <td className="py-1.5 px-2 text-right font-mono">{fmtRate(r.ks_swing)}</td>
                        <td className="py-1.5 px-2 text-right font-mono">{fmtRate(r.ks_whiff)}</td>
                        <td className="py-1.5 px-2 text-right font-mono">{r.ks_pa.ba ?? "—"} ({r.ks_pa.pa})</td>
                        <td className="py-1.5 px-2 text-right font-mono text-slate-400">{r.reg_n}</td>
                        <td className="py-1.5 px-2 text-right font-mono text-slate-400">{fmtRate(r.reg_whiff)}</td>
                        <td className="py-1.5 px-2 text-right font-mono text-slate-400">{r.reg_pa.ba ?? "—"} ({r.reg_pa.pa})</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </ChartCard>

            <ChartCard
              title="코스별 반응 스트라이크존 (포수 시점)"
              subtitle="영역 클릭 시 해당 코스 원본 투구 목록 조회"
              filename={`batter_${batterId}_zone`}
              className="lg:col-span-4"
            >
              <div className="space-y-1.5">
                <button
                  onClick={() => jumpToDataWithFilter({ batter_id: batterId, zone_filter: "O_HIGH" })}
                  className="w-full py-1 rounded border border-slate-200 dark:border-slate-700 hover:border-sky-400 text-[10px] font-mono flex justify-between px-2.5"
                >
                  <span>존 밖 높음</span>
                  <span>{zoneMap["O_HIGH"]?.n || 0}구 · Sw {zoneMap["O_HIGH"]?.swing_rate?.pct ?? "—"}%</span>
                </button>
                <div className="grid grid-cols-3 gap-1">
                  {["Z1", "Z2", "Z3", "Z4", "Z5", "Z6", "Z7", "Z8", "Z9"].map((zc) => {
                    const cell = zoneMap[zc] || { n: 0 };
                    const rv = cell.avg_rv;
                    const bg =
                      cell.n === 0
                        ? "rgba(100,116,139,0.08)"
                        : rv !== null && rv > 0
                        ? "rgba(244,63,94,0.28)"
                        : "rgba(56,189,248,0.25)";
                    return (
                      <button
                        key={zc}
                        onClick={() => jumpToDataWithFilter({ batter_id: batterId, zone_filter: zc })}
                        style={{ backgroundColor: bg }}
                        className="h-16 rounded border border-slate-300 dark:border-slate-700 hover:border-white flex flex-col items-center justify-center font-mono text-[10px]"
                      >
                        <span className="opacity-65">{zc}</span>
                        <span className="font-bold text-xs">{cell.n}구</span>
                        <span className="text-[9px]">Wh {cell.whiff_rate?.pct ?? "—"}%</span>
                      </button>
                    );
                  })}
                </div>
                <div className="grid grid-cols-2 gap-1">
                  <button
                    onClick={() => jumpToDataWithFilter({ batter_id: batterId, zone_filter: "O_LEFT" })}
                    className="py-1 rounded border border-slate-200 dark:border-slate-700 hover:border-sky-400 text-[10px] font-mono"
                  >
                    좌(3루): {zoneMap["O_LEFT"]?.n || 0}구
                  </button>
                  <button
                    onClick={() => jumpToDataWithFilter({ batter_id: batterId, zone_filter: "O_RIGHT" })}
                    className="py-1 rounded border border-slate-200 dark:border-slate-700 hover:border-sky-400 text-[10px] font-mono"
                  >
                    우(1루): {zoneMap["O_RIGHT"]?.n || 0}구
                  </button>
                </div>
                <button
                  onClick={() => jumpToDataWithFilter({ batter_id: batterId, zone_filter: "O_LOW" })}
                  className="w-full py-1 rounded border border-slate-200 dark:border-slate-700 hover:border-sky-400 text-[10px] font-mono flex justify-between px-2.5"
                >
                  <span>존 밖 낮음</span>
                  <span>{zoneMap["O_LOW"]?.n || 0}구 · Sw {zoneMap["O_LOW"]?.swing_rate?.pct ?? "—"}%</span>
                </button>
              </div>
            </ChartCard>
          </div>

          {/* Speed Bands + Platoon + Sequence Combos Faced */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
            <ChartCard title="구속 구간별 대응 성과" subtitle="KS vs 정규시즌" filename={`batter_${batterId}_speed`}>
              <table className="w-full text-left text-[11px] font-mono tabular-nums">
                <thead className="border-b border-slate-200 dark:border-slate-800 text-[10px] text-slate-400">
                  <tr>
                    <th className="py-1">구간</th>
                    <th className="py-1 text-right">KS(n)</th>
                    <th className="py-1 text-right">KS Whiff</th>
                    <th className="py-1 text-right">정규 Whiff</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                  {data.speed_bands.map((s: any) => (
                    <tr key={s.band}>
                      <td className="py-1.5 font-sans font-semibold">{s.band}</td>
                      <td className="py-1.5 text-right">{s.ks_n}</td>
                      <td className="py-1.5 text-right">{fmtRate(s.ks_whiff)}</td>
                      <td className="py-1.5 text-right text-slate-400">{fmtRate(s.reg_whiff)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ChartCard>

            <ChartCard title="좌우 투수별 상대 성과" subtitle="vs LHP / vs RHP" filename={`batter_${batterId}_platoon`}>
              <div className="space-y-2 text-xs font-mono">
                {(["L", "R"] as const).map((h) => (
                  <div key={h} className="p-2.5 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-800">
                    <div className="font-sans font-bold text-sky-400">vs {h === "L" ? "좌투수 (LHP)" : "우투수 (RHP)"}</div>
                    <div className="mt-1">KS: {data.platoon[h].ks_n}구 · Whiff {fmtRate(data.platoon[h].ks_whiff)} · BA {data.platoon[h].ks_pa.ba ?? "—"} ({data.platoon[h].ks_pa.pa}PA)</div>
                    <div className="text-slate-400">정규: {data.platoon[h].reg_n}구 · Whiff {fmtRate(data.platoon[h].reg_whiff)} · BA {data.platoon[h].reg_pa.ba ?? "—"} ({data.platoon[h].reg_pa.pa}PA)</div>
                  </div>
                ))}
              </div>
            </ChartCard>

            <ChartCard title="상대한 구종 조합 TOP 10 (KS)" subtitle="동일 타석 내 직전→현재 구종 대응" filename={`batter_${batterId}_seq`}>
              <table className="w-full text-left text-[11px] font-mono tabular-nums">
                <thead className="border-b border-slate-200 dark:border-slate-800 text-[10px] text-slate-400">
                  <tr>
                    <th className="py-1">구종 조합</th>
                    <th className="py-1 text-right">n</th>
                    <th className="py-1 text-right">Whiff</th>
                    <th className="py-1 text-right">RV</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                  {data.seq_faced.map((s: any) => (
                    <tr key={s.pair}>
                      <td className="py-1 font-sans">{s.pair}</td>
                      <td className="py-1 text-right">{s.n}</td>
                      <td className="py-1 text-right">{fmtRate(s.whiff)}</td>
                      <td className="py-1 text-right">{fmtNum(s.avg_rv, 4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ChartCard>
          </div>
        </>
      )}
    </div>
  );
};
