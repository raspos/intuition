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
import { ChartCard } from "../components/ChartCard";
import { CollapsibleNote } from "../components/CollapsibleNote";
import { fmtRate, getPitchColor } from "../constants/pitches";

export const CatcherPage: React.FC = () => {
  const { filters, jumpToDataWithFilter } = useLab();
  const [catcherId, setCatcherId] = useState<string>(filters.catcher_id || "");
  const [data, setData] = useState<any>(null);
  const [v4, setV4] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiGet<any>("/api/research/v4").then(setV4).catch(console.error);
  }, []);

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
        <div className="text-xs font-mono uppercase tracking-widest text-sky-500">10 · CATCHER</div>
        <h1 className="text-xl font-black tracking-tight text-slate-900 dark:text-white">
          CATCHER FINGERPRINT · 포수 선택 확률 모델 (P1~P4) · 동일 투수 비교
        </h1>
      </div>

      <CollapsibleNote title="포수 분석 해석 주의 보기 (인과 단정 금지)">
        <p>
          {data.caveat} 단순 포수별 평균 차이는 등판 투수진 구성·상대 타선·경기 상황의 차이를 포함하므로, 하단의 <strong>동일 투수 기준 포수별 비교</strong> 및 <strong>조건 보정(OLS)</strong> 결과를 함께 검토해야 합니다.
        </p>
      </CollapsibleNote>

      {/* SECTION 6: CATCHER FINGERPRINT TABLE (All 4 KS Catchers: KS vs 720G Reg) */}
      {v4?.catcher_fingerprint?.catchers?.length > 0 && (
        <ChartCard
          title="CATCHER FINGERPRINT — 한국시리즈 포수 4인 볼배합 지문 (KS vs 720G 정규시즌)"
          subtitle="초구·결정구 변화구 비중, 연속 구사율, 구속차·코스 이동, 2S 유인구(존밖%), 득점권 변화, DATA 일치율, INTUITION 성과, 예측 가능성"
          filename="catcher_fingerprint_v4"
        >
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm font-mono tabular-nums whitespace-nowrap">
              <thead className="border-b border-slate-200 dark:border-slate-700 text-xs text-slate-400">
                <tr>
                  <th className="py-2 px-2">포수 (팀)</th>
                  <th className="py-2 px-2 text-right">KS / 정규</th>
                  <th className="py-2 px-2 text-right">초구변화%</th>
                  <th className="py-2 px-2 text-right">결정구변화%</th>
                  <th className="py-2 px-2 text-right">연속구사%</th>
                  <th className="py-2 px-2 text-right">평균|Δ구속|</th>
                  <th className="py-2 px-2 text-right">2S존밖(유인구)%</th>
                  <th className="py-2 px-2 text-right">RISP변화Δ</th>
                  <th className="py-2 px-2 text-right">DATA일치%</th>
                  <th className="py-2 px-2 text-right">INTU RV / 헛스윙</th>
                  <th className="py-2 px-2 text-right">평균 선택확률</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
                {v4.catcher_fingerprint.catchers.map((c: any) => (
                  <tr key={c.catcher_id} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                    <td className="py-2 px-2 font-sans font-bold text-slate-900 dark:text-white">{c.catcher_name} ({c.team})</td>
                    <td className="py-2 px-2 text-right">{c.ks.n} / <span className="text-slate-400">{c.reg720.n.toLocaleString()}</span></td>
                    <td className="py-2 px-2 text-right">{c.ks.first_pitch_brk.pct}% <span className="text-xs text-slate-400">({c.reg720.first_pitch_brk.pct}%)</span></td>
                    <td className="py-2 px-2 text-right">{c.ks.putaway_brk.pct}% <span className="text-xs text-slate-400">({c.reg720.putaway_brk.pct}%)</span></td>
                    <td className="py-2 px-2 text-right">{c.ks.repeat_rate.pct}% <span className="text-xs text-slate-400">({c.reg720.repeat_rate.pct}%)</span></td>
                    <td className="py-2 px-2 text-right">{c.ks.mean_abs_speed_diff_kmh} <span className="text-xs text-slate-400">({c.reg720.mean_abs_speed_diff_kmh})</span></td>
                    <td className="py-2 px-2 text-right text-amber-300">{c.ks.out_of_zone_2s.pct}% <span className="text-xs text-slate-400">({c.reg720.out_of_zone_2s.pct}%)</span></td>
                    <td className="py-2 px-2 text-right">{c.ks.risp_brk_diff_pp != null ? `${c.ks.risp_brk_diff_pp > 0 ? "+" : ""}${c.ks.risp_brk_diff_pp}%p` : "—"}</td>
                    <td className="py-2 px-2 text-right text-emerald-400 font-bold">{c.ks.data_match_rate.pct}%</td>
                    <td className="py-2 px-2 text-right">
                      <span className={c.ks.intuition_avg_rv < 0 ? "text-emerald-400 font-bold" : "text-rose-400 font-bold"}>{c.ks.intuition_avg_rv}</span>
                      <span className="text-xs text-slate-400"> / {c.ks.intuition_whiff.pct}%</span>
                    </td>
                    <td className="py-2 px-2 text-right text-sky-400">{c.ks.mean_sel_prob_pct}% (S {c.ks.mean_surprise})</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {/* Within-team condition-adjusted catcher OLS */}
          {v4.catcher_fingerprint.condition_adjusted_within_team && (
            <div className="mt-3 pt-3 border-t border-slate-200 dark:border-slate-700/70 grid grid-cols-1 md:grid-cols-2 gap-2.5 text-xs font-mono">
              {Object.entries(v4.catcher_fingerprint.condition_adjusted_within_team).map(([tm, v]: any) => (
                <div key={tm} className="p-2.5 rounded-lg bg-slate-50 dark:bg-[#1c273b]">
                  <div className="font-sans font-bold text-slate-900 dark:text-white">{v.comparison} (n={v.n?.toLocaleString()})</div>
                  <div className="text-slate-300 mt-1">
                    변화구 비중 차이: <strong>{v.brk_rate_diff_pp > 0 ? "+" : ""}{v.brk_rate_diff_pp}%p</strong> (p={v.brk_p_value}) · RV 차이: {v.rv_diff > 0 ? "+" : ""}{v.rv_diff} (p={v.rv_p_value})
                  </div>
                </div>
              ))}
            </div>
          )}
        </ChartCard>
      )}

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
                <span className="text-xs font-mono px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800">{c.team}</span>
              </div>
              <div className="mt-1.5 text-sm font-mono space-y-0.5 text-slate-500 dark:text-slate-300">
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
                <XAxis dataKey="pitch_type" tick={{ fontSize: 13, fill: "#94a3b8" }} />
                <YAxis tick={{ fontSize: 13, fill: "#94a3b8" }} unit="%" />
                <Tooltip contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 13 }} />
                <Legend wrapperStyle={{ fontSize: 13 }} />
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
                <XAxis dataKey="pitch_type" tick={{ fontSize: 13, fill: "#94a3b8" }} />
                <YAxis tick={{ fontSize: 13, fill: "#94a3b8" }} unit="%" />
                <Tooltip contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 13 }} />
                <Legend wrapperStyle={{ fontSize: 13 }} />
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
              <div className="text-xs font-mono text-sky-400 mb-1">초구 (First Pitch)</div>
              <div className="flex flex-wrap gap-1.5">
                {data.situation_patterns.first_pitch.map((x: any) => (
                  <span key={x.pitch_type} className="px-2 py-1 rounded bg-slate-100 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-800 font-mono text-sm">
                    <span className="inline-block w-2 h-2 rounded-full mr-1" style={{ backgroundColor: getPitchColor(x.pitch_type) }} />
                    {x.pitch_type} {x.pct}% ({x.n})
                  </span>
                ))}
              </div>
            </div>
            <div>
              <div className="text-xs font-mono text-rose-400 mb-1">결정구 (Putaway · 2S 마지막구)</div>
              <div className="flex flex-wrap gap-1.5">
                {data.situation_patterns.putaway.map((x: any) => (
                  <span key={x.pitch_type} className="px-2 py-1 rounded bg-slate-100 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-800 font-mono text-sm">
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
            <table className="w-full text-left text-sm tabular-nums">
              <thead className="sticky top-0 bg-white dark:bg-[#0f1623] border-b border-slate-200 dark:border-slate-800 text-xs font-mono text-slate-400">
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
                <span className="font-mono text-xs text-slate-400">{sp.team}</span>
              </div>
              {sp.catchers.map((c: any) => (
                <div key={c.catcher_id} className="text-sm border-t border-slate-200 dark:border-slate-800 pt-1.5">
                  <div className="flex justify-between font-mono">
                    <span className="font-sans font-semibold text-sky-400">포수 {c.catcher_name}</span>
                    <span>{c.n}구 · Wh {c.whiff.pct ?? "—"}%</span>
                  </div>
                  <div className="flex flex-wrap gap-1 mt-1 font-mono text-xs">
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
