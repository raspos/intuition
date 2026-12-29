import React, { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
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
import { ChartCard } from "../components/ChartCard";
import { fmtNum, fmtRate, getPitchColor } from "../constants/pitches";

export const PitcherPage: React.FC = () => {
  const { filters, options, jumpToDataWithFilter } = useLab();
  const [pitcherId, setPitcherId] = useState<string>(filters.pitcher_id || "");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!pitcherId && options?.pitchers?.length) {
      setPitcherId(options.pitchers[0].pitcher_id);
    }
  }, [options, pitcherId]);

  useEffect(() => {
    if (!pitcherId) return;
    setLoading(true);
    const qs = filtersToQueryParams(filters);
    apiGet<any>(`/api/pitcher/${pitcherId}`, qs)
      .then(setData)
      .catch(console.error)
      .finally(() => setLoading(false));
  }, [pitcherId, filters.series_games, filters.counts, filters.batter_bats, filters.base_state_filter]);

  const p = data?.player;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-[10px] font-mono uppercase tracking-widest text-sky-500">04 · PITCHER</div>
          <h1 className="text-lg font-black tracking-tight text-slate-900 dark:text-white">
            투수별 정규시즌 vs 한국시리즈 비교 연구
          </h1>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={pitcherId}
            onChange={(e) => setPitcherId(e.target.value)}
            className="h-8 px-3 text-xs font-semibold rounded-md bg-white dark:bg-[#0f1623] border border-slate-300 dark:border-slate-700"
          >
            {options?.pitchers.map((pt) => (
              <option key={pt.pitcher_id} value={pt.pitcher_id}>
                {pt.pitcher_name} ({pt.fielding_team} · {pt.pitcher_throws}HP · KS {pt.ks_pitches}구)
              </option>
            ))}
          </select>
          {pitcherId && (
            <button
              onClick={() => jumpToDataWithFilter({ pitcher_id: pitcherId })}
              className="h-8 px-3 text-xs font-mono rounded-md bg-sky-600 text-white hover:bg-sky-500"
            >
              원본 투구 조회
            </button>
          )}
        </div>
      </div>

      {loading && !data && <div className="p-8 text-xs font-mono text-slate-400">투수 데이터 로딩 중...</div>}

      {data && (
        <>
          {/* Player Banner */}
          <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="px-2.5 py-1 rounded bg-sky-500/15 border border-sky-500/30 font-mono text-xs font-bold text-sky-400">
                {p?.team} · {p?.hit_type_raw || p?.throws}
              </div>
              <div>
                <div className="text-base font-black text-slate-900 dark:text-white">{p?.player_name} <span className="text-xs font-mono text-slate-400">ID:{p?.player_id}</span></div>
                <div className="text-[11px] font-mono text-slate-400">
                  한국시리즈 {data.ks_n.toLocaleString()}구 vs 2026 정규시즌 {data.reg_n.toLocaleString()}구 (KS 이전)
                </div>
              </div>
            </div>
            <div className="flex gap-4 text-xs font-mono">
              <div>
                <span className="text-slate-400 mr-1">vs 좌타(KS):</span>
                <strong>{data.platoon.L.ks_n}구 · Whiff {fmtRate(data.platoon.L.ks_whiff)} · 피타율 {data.platoon.L.ks_pa.ba ?? "—"}</strong>
              </div>
              <div>
                <span className="text-slate-400 mr-1">vs 우타(KS):</span>
                <strong>{data.platoon.R.ks_n}구 · Whiff {fmtRate(data.platoon.R.ks_whiff)} · 피타율 {data.platoon.R.ks_pa.ba ?? "—"}</strong>
              </div>
            </div>
          </div>

          {/* Repertoire Side-by-Side Table (%p diff + numerator/denominator) */}
          <ChartCard
            title="구종별 정규시즌 vs 한국시리즈 비교 (사용률 변화 %p · 구속 · 무브먼트 · 릴리스 · 성과)"
            subtitle="모든 비율 지표에 (분자/분모) 표본 수 병기 · 행 클릭 시 해당 구종 투구 조회"
            filename={`pitcher_${pitcherId}_repertoire`}
          >
            <div className="overflow-x-auto">
              <table className="w-full text-left text-[11px] tabular-nums whitespace-nowrap">
                <thead className="border-b border-slate-200 dark:border-slate-800 text-[10px] font-mono text-slate-400">
                  <tr>
                    <th className="py-1.5 px-2">구종</th>
                    <th className="py-1.5 px-2 text-right">KS 사용률 (n/N)</th>
                    <th className="py-1.5 px-2 text-right">정규 사용률 (n/N)</th>
                    <th className="py-1.5 px-2 text-right">변화(%p)</th>
                    <th className="py-1.5 px-2 text-right">구속(KS/정규)</th>
                    <th className="py-1.5 px-2 text-right">무브 H/V(KS cm)</th>
                    <th className="py-1.5 px-2 text-right">릴리스 X/Z(KS ft)</th>
                    <th className="py-1.5 px-2 text-right">KS 헛스윙률</th>
                    <th className="py-1.5 px-2 text-right">정규 헛스윙률</th>
                    <th className="py-1.5 px-2 text-right">KS / 정규 RV</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                  {data.repertoire.map((r: any) => (
                    <tr
                      key={r.pitch_type}
                      onClick={() => jumpToDataWithFilter({ pitcher_id: pitcherId, pitch_types: [r.pitch_type] })}
                      className="hover:bg-sky-500/10 cursor-pointer"
                    >
                      <td className="py-2 px-2 font-bold flex items-center gap-1.5">
                        <span className="w-2.5 h-2.5 rounded-sm" style={{ backgroundColor: getPitchColor(r.pitch_type) }} />
                        {r.pitch_type}
                      </td>
                      <td className="py-2 px-2 text-right font-mono font-semibold">
                        {r.ks_usage_pct}% <span className="text-slate-400">({r.ks_n}/{r.ks_den})</span>
                      </td>
                      <td className="py-2 px-2 text-right font-mono text-slate-400">
                        {r.reg_usage_pct}% ({r.reg_n}/{r.reg_den})
                      </td>
                      <td className={`py-2 px-2 text-right font-mono font-bold ${r.usage_diff_pp > 0 ? "text-emerald-400" : r.usage_diff_pp < 0 ? "text-rose-400" : "text-slate-400"}`}>
                        {r.usage_diff_pp > 0 ? "+" : ""}{r.usage_diff_pp}%p
                      </td>
                      <td className="py-2 px-2 text-right font-mono">
                        {fmtNum(r.ks_speed, 1)} / <span className="text-slate-400">{fmtNum(r.reg_speed, 1)}</span>
                      </td>
                      <td className="py-2 px-2 text-right font-mono">
                        {fmtNum(r.ks_pfx_x, 1)} / {fmtNum(r.ks_pfx_z, 1)}
                      </td>
                      <td className="py-2 px-2 text-right font-mono text-slate-400">
                        {fmtNum(r.ks_rel_x, 2)} / {fmtNum(r.ks_rel_z, 2)}
                      </td>
                      <td className="py-2 px-2 text-right font-mono">{fmtRate(r.ks_whiff)}</td>
                      <td className="py-2 px-2 text-right font-mono text-slate-400">{fmtRate(r.reg_whiff)}</td>
                      <td className="py-2 px-2 text-right font-mono">
                        {fmtNum(r.ks_avg_rv, 4)} / <span className="text-slate-400">{fmtNum(r.reg_avg_rv, 4)}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </ChartCard>

          {/* Movement Scatter + Release Point Scatter */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
            <ChartCard
              title="한국시리즈 구종별 무브먼트 분포 (수평 pfx_x vs 수직 유도 pfx_z, cm)"
              subtitle="중력 가속도 보정 수직 무브먼트(IVB) · 점별 실측 PTS 계수"
              filename={`pitcher_${pitcherId}_movement`}
            >
              <div className="h-[260px]">
                <ResponsiveContainer width="100%" height="100%">
                  <ScatterChart margin={{ top: 10, right: 16, bottom: 10, left: -10 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" opacity={0.4} />
                    <XAxis type="number" dataKey="pfx_x" name="수평(cm)" domain={[-60, 60]} tick={{ fontSize: 10, fill: "#94a3b8" }} unit="cm" />
                    <YAxis type="number" dataKey="pfx_z" name="수직(cm)" domain={[-55, 65]} tick={{ fontSize: 10, fill: "#94a3b8" }} unit="cm" />
                    <ZAxis range={[36, 36]} />
                    <Tooltip
                      contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 11 }}
                      formatter={(v: any, n: string) => [`${v} cm`, n]}
                    />
                    <Scatter data={data.scatter_ks} name="KS 투구">
                      {data.scatter_ks.map((pt: any, idx: number) => (
                        <Cell key={idx} fill={getPitchColor(pt.pitch_type)} fillOpacity={0.8} />
                      ))}
                    </Scatter>
                  </ScatterChart>
                </ResponsiveContainer>
              </div>
            </ChartCard>

            <ChartCard
              title="한국시리즈 구종별 릴리스 포인트 (X vs Z, ft)"
              subtitle="터널링 일관성 확인용 릴리스 좌표 분포"
              filename={`pitcher_${pitcherId}_release`}
            >
              <div className="h-[260px]">
                <ResponsiveContainer width="100%" height="100%">
                  <ScatterChart margin={{ top: 10, right: 16, bottom: 10, left: -10 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" opacity={0.4} />
                    <XAxis type="number" dataKey="rel_x" name="릴리스 X" domain={[-4, 4]} tick={{ fontSize: 10, fill: "#94a3b8" }} unit="ft" />
                    <YAxis type="number" dataKey="rel_z" name="릴리스 Z" domain={[2.5, 7.2]} tick={{ fontSize: 10, fill: "#94a3b8" }} unit="ft" />
                    <ZAxis range={[36, 36]} />
                    <Tooltip contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 11 }} />
                    <Scatter data={data.scatter_ks} name="릴리스 포인트">
                      {data.scatter_ks.map((pt: any, idx: number) => (
                        <Cell key={idx} fill={getPitchColor(pt.pitch_type)} fillOpacity={0.8} />
                      ))}
                    </Scatter>
                  </ScatterChart>
                </ResponsiveContainer>
              </div>
            </ChartCard>
          </div>

          {/* TTO + Cumulative Pitch Count + Catcher Splits */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
            <ChartCard title="타순 대면 횟수(TTO)별 변화" subtitle="1회전 / 2회전 / 3회전+ (KS vs 정규시즌)" filename={`pitcher_${pitcherId}_tto`}>
              <table className="w-full text-left text-[11px] font-mono tabular-nums">
                <thead className="border-b border-slate-200 dark:border-slate-800 text-[10px] text-slate-400">
                  <tr>
                    <th className="py-1">회전</th>
                    <th className="py-1 text-right">KS 구속(n)</th>
                    <th className="py-1 text-right">KS Whiff</th>
                    <th className="py-1 text-right">정규 Whiff</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                  {data.tto.map((t: any) => (
                    <tr key={t.tto}>
                      <td className="py-1.5 font-sans font-bold">{t.tto}</td>
                      <td className="py-1.5 text-right">{fmtNum(t.ks_speed, 1)} ({t.ks_n})</td>
                      <td className="py-1.5 text-right">{fmtRate(t.ks_whiff)}</td>
                      <td className="py-1.5 text-right text-slate-400">{fmtRate(t.reg_whiff)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ChartCard>

            <ChartCard title="경기 내 누적 투구 수 구간별 변화" subtitle="구속 유지력 및 헛스윙 변화 (KS vs 정규)" filename={`pitcher_${pitcherId}_pc`}>
              <table className="w-full text-left text-[11px] font-mono tabular-nums">
                <thead className="border-b border-slate-200 dark:border-slate-800 text-[10px] text-slate-400">
                  <tr>
                    <th className="py-1">구간</th>
                    <th className="py-1 text-right">KS 구속(n)</th>
                    <th className="py-1 text-right">정규 구속(n)</th>
                    <th className="py-1 text-right">KS Whiff</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                  {data.pitch_count_bins.map((b: any) => (
                    <tr key={b.bin}>
                      <td className="py-1.5 font-sans font-bold">{b.bin}</td>
                      <td className="py-1.5 text-right">{fmtNum(b.ks_speed, 1)} ({b.ks_n})</td>
                      <td className="py-1.5 text-right text-slate-400">{fmtNum(b.reg_speed, 1)} ({b.reg_n})</td>
                      <td className="py-1.5 text-right">{fmtRate(b.ks_whiff)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ChartCard>

            <ChartCard title="포수별 투구 패턴 (한국시리즈)" subtitle="호흡 맞춘 포수별 구종 배합" filename={`pitcher_${pitcherId}_catcher`}>
              <div className="space-y-2 text-[11px]">
                {data.by_catcher.map((c: any) => (
                  <div key={c.catcher_id} className="p-2 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-800">
                    <div className="flex justify-between font-bold">
                      <span>포수 {c.catcher_name}</span>
                      <span className="font-mono">{c.ks_n}구 · Whiff {fmtRate(c.whiff)}</span>
                    </div>
                    <div className="flex flex-wrap gap-1 mt-1 font-mono text-[10px]">
                      {Object.entries(c.mix).map(([pt, pct]: any) => pct > 0 && (
                        <span key={pt} className="px-1.5 py-0.5 rounded bg-slate-200/70 dark:bg-slate-800">
                          {pt} {pct}%
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </ChartCard>
          </div>

          {/* Count-specific Pitch Selection Chart */}
          <ChartCard title="볼카운트별 구종 선택 비율 (한국시리즈)" subtitle="해당 투수의 카운트별 구종 배분" filename={`pitcher_${pitcherId}_count`}>
            <div className="h-[220px]">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.by_count} margin={{ top: 8, right: 12, left: -12, bottom: 4 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" opacity={0.4} />
                  <XAxis dataKey="count" tick={{ fontSize: 10, fill: "#94a3b8" }} />
                  <YAxis tick={{ fontSize: 10, fill: "#94a3b8" }} unit="%" domain={[0, 100]} />
                  <Tooltip contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 11 }} />
                  <Legend wrapperStyle={{ fontSize: 10 }} />
                  {data.repertoire.map((r: any) => (
                    <Bar key={r.pitch_type} dataKey={r.pitch_type} stackId="p" fill={getPitchColor(r.pitch_type)} />
                  ))}
                </BarChart>
              </ResponsiveContainer>
            </div>
          </ChartCard>
        </>
      )}
    </div>
  );
};
