import React, { useEffect, useState } from "react";
import { AlertTriangle } from "lucide-react";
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
import { ChartCard } from "../components/ChartCard";
import { fmtRate, getPitchColor } from "../constants/pitches";

export const CatcherPage: React.FC = () => {
  const { filters, jumpToDataWithFilter } = useLab();
  const [catcherId, setCatcherId] = useState<string>(filters.catcher_id || "");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    const qs = filtersToQueryParams(filters, { catcher_id: catcherId || undefined });
    apiGet<any>("/api/catcher", qs)
      .then((res) => {
        setData(res);
        if (!catcherId && res.selected_catcher_id) {
          setCatcherId(res.selected_catcher_id);
        }
      })
      .catch(console.error)
      .finally(() => setLoading(false));
  }, [catcherId, filters.series_games, filters.model_key]);

  if (loading && !data) {
    return <div className="p-8 text-xs font-mono text-slate-400">포수 데이터 로딩 중...</div>;
  }
  if (!data) return null;

  return (
    <div className="space-y-4">
      <div>
        <div className="text-[10px] font-mono uppercase tracking-widest text-sky-500">06 · CATCHER</div>
        <h1 className="text-lg font-black tracking-tight text-slate-900 dark:text-white">
          포수별 실제 볼배합 패턴 · 위기 상황 · 동일 투수 비교
        </h1>
      </div>

      {/* Mandatory Non-Causal Caveat Banner */}
      <div className="bg-amber-500/10 border border-amber-500/30 rounded-lg p-3 flex items-start gap-2.5 text-xs text-amber-200">
        <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
        <div>
          <strong className="text-amber-300">해석 주의 (인과적 효과 단정 금지):</strong> {data.caveat} 단순 포수별 평균 차이는 등판 투수진 구성·상대 타선·경기 상황의 차이를 포함하므로, 하단의 <em>동일 투수 기준 포수별 비교</em>를 함께 검토해야 합니다.
        </div>
      </div>

      {/* All 4 KS Catchers Selector Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
        {data.all_catchers.map((c: any) => {
          const active = c.catcher_id === data.selected_catcher_id;
          return (
            <button
              key={c.catcher_id}
              onClick={() => setCatcherId(c.catcher_id)}
              className={`text-left p-3 rounded-lg border transition ${
                active
                  ? "bg-sky-500/15 border-sky-500"
                  : "bg-white dark:bg-[#0f1623] border-slate-200 dark:border-[#1e2a40] hover:border-sky-500/50"
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="font-black text-sm text-slate-900 dark:text-white">{c.catcher_name}</span>
                <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800">{c.team}</span>
              </div>
              <div className="mt-1.5 text-[11px] font-mono space-y-0.5 text-slate-500 dark:text-slate-300">
                <div>KS {c.ks_n}구 · 정규 {c.reg_n.toLocaleString()}구</div>
                <div>Whiff {fmtRate(c.whiff)}</div>
                <div>Model {filters.model_key.toUpperCase()} 일치: {fmtRate(c.model_aligned_rate)}</div>
              </div>
            </button>
          );
        })}
      </div>

      {/* Pitch Mix (KS vs REG) + High Leverage (RISP vs Empty) */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <ChartCard
          title="구종 선택 분포 (한국시리즈 vs 2026 정규시즌, %p 변화)"
          subtitle={`KS ${data.ks_n}구 vs 정규시즌 ${data.reg_n.toLocaleString()}구`}
          filename={`catcher_${data.selected_catcher_id}_mix`}
        >
          <div className="h-[240px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.pitch_mix} margin={{ top: 8, right: 12, left: -12, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" opacity={0.4} />
                <XAxis dataKey="pitch_type" tick={{ fontSize: 11, fill: "#94a3b8" }} />
                <YAxis tick={{ fontSize: 11, fill: "#94a3b8" }} unit="%" />
                <Tooltip contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 11 }} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="ks_pct" name="한국시리즈(%)" fill="#38bdf8" radius={[3, 3, 0, 0]} />
                <Bar dataKey="reg_pct" name="정규시즌(%)" fill="#475569" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="위기 상황(득점권 RISP) vs 주자 없음 볼배합 비교"
          subtitle="주자 2·3루 상황에서의 구종 선택 비중 변화"
          filename={`catcher_${data.selected_catcher_id}_risp`}
        >
          <div className="h-[240px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.crisis_mix} margin={{ top: 8, right: 12, left: -12, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" opacity={0.4} />
                <XAxis dataKey="pitch_type" tick={{ fontSize: 11, fill: "#94a3b8" }} />
                <YAxis tick={{ fontSize: 11, fill: "#94a3b8" }} unit="%" />
                <Tooltip contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 11 }} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="risp_pct" name="득점권 RISP(%)" fill="#f43f5e" radius={[3, 3, 0, 0]} />
                <Bar dataKey="empty_pct" name="주자 없음(%)" fill="#64748b" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      {/* First Pitch / Putaway + Pitcher Pairings */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
        <ChartCard title="초구 및 결정구 구종 패턴 (KS)" subtitle="초구(1구) vs 결정구(2S 마지막구)" filename="catcher_situations" className="lg:col-span-5">
          <div className="space-y-3 text-xs">
            <div>
              <div className="text-[10px] font-mono text-sky-400 mb-1">초구 (First Pitch)</div>
              <div className="flex flex-wrap gap-1.5">
                {data.situation_patterns.first_pitch.map((x: any) => (
                  <span key={x.pitch_type} className="px-2 py-1 rounded bg-slate-100 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-800 font-mono text-[11px]">
                    <span className="inline-block w-2 h-2 rounded-full mr-1" style={{ backgroundColor: getPitchColor(x.pitch_type) }} />
                    {x.pitch_type} {x.pct}% ({x.n})
                  </span>
                ))}
              </div>
            </div>
            <div>
              <div className="text-[10px] font-mono text-rose-400 mb-1">결정구 (Putaway · 2S 마지막구)</div>
              <div className="flex flex-wrap gap-1.5">
                {data.situation_patterns.putaway.map((x: any) => (
                  <span key={x.pitch_type} className="px-2 py-1 rounded bg-slate-100 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-800 font-mono text-[11px]">
                    <span className="inline-block w-2 h-2 rounded-full mr-1" style={{ backgroundColor: getPitchColor(x.pitch_type) }} />
                    {x.pitch_type} {x.pct}% ({x.n})
                  </span>
                ))}
              </div>
            </div>
          </div>
        </ChartCard>

        <ChartCard title="투수 · 포수 조합별 패턴 및 모델 일치율" subtitle="행 클릭 시 해당 배터리 원본 투구 조회" filename="catcher_pairings" className="lg:col-span-7">
          <div className="overflow-x-auto max-h-[240px] overflow-y-auto">
            <table className="w-full text-left text-[11px] tabular-nums">
              <thead className="sticky top-0 bg-white dark:bg-[#0f1623] border-b border-slate-200 dark:border-slate-800 text-[10px] font-mono text-slate-400">
                <tr>
                  <th className="py-1.5 px-2">투수</th>
                  <th className="py-1.5 px-2 text-right">투구수</th>
                  <th className="py-1.5 px-2">최다 구종</th>
                  <th className="py-1.5 px-2 text-right">헛스윙률</th>
                  <th className="py-1.5 px-2 text-right">Model {filters.model_key.toUpperCase()} 일치율</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                {data.pairings.map((p: any) => (
                  <tr
                    key={p.pitcher_id}
                    onClick={() => jumpToDataWithFilter({ pitcher_id: p.pitcher_id, catcher_id: data.selected_catcher_id })}
                    className="hover:bg-sky-500/10 cursor-pointer"
                  >
                    <td className="py-1.5 px-2 font-bold">{p.pitcher_name}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{p.n}</td>
                    <td className="py-1.5 px-2">{p.top_pitch}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{fmtRate(p.whiff)}</td>
                    <td className="py-1.5 px-2 text-right font-mono">{fmtRate(p.model_aligned)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ChartCard>
      </div>

      {/* Same-Pitcher Comparison Across Catchers */}
      <ChartCard
        title="동일 투수 기준 포수별 볼배합 비교 (한국시리즈 중 2명 이상 포수와 호흡한 투수)"
        subtitle="투수 고유 구종 레퍼토리를 고정한 상태에서 포수별 구종 비중 차이 관찰"
        filename="catcher_same_pitcher"
      >
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5 text-xs">
          {data.same_pitcher_comparison.map((sp: any) => (
            <div key={sp.pitcher_id} className="p-2.5 rounded-lg bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-800 space-y-2">
              <div className="font-bold flex justify-between">
                <span>투수 {sp.pitcher_name}</span>
                <span className="font-mono text-[10px] text-slate-400">{sp.team}</span>
              </div>
              {sp.catchers.map((c: any) => (
                <div key={c.catcher_id} className="text-[11px] border-t border-slate-200 dark:border-slate-800 pt-1.5">
                  <div className="flex justify-between font-mono">
                    <span className="font-sans font-semibold text-sky-400">포수 {c.catcher_name}</span>
                    <span>{c.n}구 · Wh {c.whiff.pct ?? "—"}%</span>
                  </div>
                  <div className="flex flex-wrap gap-1 mt-1 font-mono text-[10px]">
                    {Object.entries(c.mix).map(([pt, pct]: any) => (
                      <span key={pt} className="px-1.5 py-0.2 rounded bg-slate-200/70 dark:bg-slate-800">
                        {pt} {pct}%
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          ))}
        </div>
      </ChartCard>
    </div>
  );
};
