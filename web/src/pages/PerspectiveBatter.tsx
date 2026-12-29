import React, { useState } from "react";
import {
  CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart,
  Tooltip, XAxis, YAxis, ZAxis,
} from "recharts";
import { PredictabilityQuadChart } from "../components/PredictabilityQuadChart";
import { CollapsibleNote } from "../components/CollapsibleNote";
import { fmtNum, getPitchColor } from "../constants/pitches";

type Model = "a" | "b" | "c";
type Candidate = React.ComponentProps<typeof PredictabilityQuadChart>["candidates"][number] & {
  rank: number;
  batter_n: number;
  v5_binfo_rank: number;
  v5_binfo_prob_pct: number;
  v5_bat_intrinsic_rv: number;
  v5_bat_matchup_rv: number;
  v5_bat_matchup_swing_pct: number;
  v5_bat_matchup_whiff_pct: number;
  v5_bat_iz_contact_pct: number;
  v5_bat_chase_pct: number;
  v5_bat_exp_ba: number;
  v5_bat_exp_slg: number;
};
type CandidateShares = Record<string, [number, number]>;
export type TopShares = Record<string, CandidateShares>;

const axes = {
  pitcher: "투수 기대가치",
  intrinsic: "타자 고유 기대가치",
  matchup: "상대 투수 반영 타자 기대가치",
  whiff: "타자 예상 헛스윙 확률",
};
export type BatterAxis = keyof typeof axes;
const pct = (n?: number) => fmtNum(n, 1, "%");
const rv = (c: Candidate, mk: Model) => c[`${mk}_exp_rv` as const];
const yValue = (c: Candidate, axis: BatterAxis, mk: Model) => {
  switch (axis) {
    case "pitcher": return -100 * rv(c, mk);
    case "intrinsic": return 100 * c.v5_bat_intrinsic_rv;
    case "matchup": return 100 * c.v5_bat_matchup_rv;
    case "whiff": return c.v5_bat_matchup_whiff_pct;
  }
};

export const BatterScatter: React.FC<{
  candidates: Candidate[];
  modelKey: Model;
  surpriseIndex?: number | null;
  axis: BatterAxis;
  onAxis: (axis: BatterAxis) => void;
}> = ({ candidates, modelKey, surpriseIndex, axis, onAxis }) => {
  const [legacy, setLegacy] = useState(false);
  const [highlight, setHighlight] = useState<string | null>(null);
  const baseline = <PredictabilityQuadChart candidates={candidates} modelKey={modelKey} surpriseIndex={surpriseIndex} />;
  if (!candidates?.length || !candidates.every(c => Number.isFinite(c.v5_binfo_prob_pct))) return baseline;

  const mk = modelKey.toUpperCase();
  const best = modelKey === "c" ? candidates.find(c => c.rank === 1) :
    candidates.reduce((a, b) => rv(a, modelKey) <= rv(b, modelKey) ? a : b);
  const points = candidates.map(c => ({
    code: c.candidate_pitch_code, name: c.candidate_pitch_type, actual: c.is_actual,
    best: c === best, x: c.v5_binfo_prob_pct, y: yValue(c, axis, modelKey),
    n: c.reg_pitcher_pt_n, batterN: c.batter_n,
  })).filter(d => Number.isFinite(d.y)).sort((a, b) => b.x - a.x);
  const mean = (key: "x" | "y") => points.reduce((sum, d) => sum + d[key], 0) / points.length;
  const unit = axis === "whiff" ? "스윙당 헛스윙 (%)" :
    axis === "pitcher" ? `Model ${mk} · −RV × 100 · ↑ 투수 유리` : "RV × 100 · ↑ 타자 유리";
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <div className="inline-flex gap-1 rounded-md bg-slate-100 p-1 dark:bg-slate-950" role="group" aria-label="예측 모형 선택">
          {(["v5 B_INFO", "기존 선택확률"] as const).map((label, i) => (
            <button key={label} type="button" aria-pressed={legacy === !!i}
              onClick={() => setLegacy(!!i)}
              className={`rounded px-2 py-1 ${legacy === !!i ? "bg-indigo-600 text-white" : "text-slate-600 dark:text-slate-300"}`}>
              {label}
            </button>
          ))}
        </div>
        <span className="text-slate-600 dark:text-slate-300">후보 {candidates.length}종</span>
      </div>
      {legacy ? baseline : (
        <>
          <label className="flex items-center gap-2 text-sm font-semibold">
            <span className="shrink-0">세로축</span>
            <select value={axis} onChange={e => onAxis(e.currentTarget.value as BatterAxis)}
              className="min-w-0 flex-1 rounded border border-slate-300 bg-white px-2 py-1.5 dark:border-slate-600 dark:bg-slate-900">
              {Object.entries(axes).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
          </label>
          <div className="flex flex-wrap justify-between gap-x-2 text-xs font-medium text-slate-600 dark:text-slate-300">
            <span>가로축 · B_INFO 구종 확률 (%)</span><span>{unit}</span>
          </div>
          {points.length ? (
            <div className="h-56" role="img" aria-label={`B_INFO 예측 확률과 ${axes[axis]} 산점도. 구종별 수치는 아래 표에서 확인할 수 있습니다.`}>
              <ResponsiveContainer width="100%" height="100%">
                <ScatterChart margin={{ top: 12, right: 15, left: -8, bottom: 0 }}>
                  <CartesianGrid stroke="#64748b" strokeOpacity={0.3} strokeDasharray="3 3" />
                  <XAxis type="number" dataKey="x" domain={[0, "auto"]} unit="%" tick={{ fill: "#94a3b8", fontSize: 12 }} />
                  <YAxis type="number" dataKey="y" unit={axis === "whiff" ? "%" : ""}
                    domain={axis === "whiff" ? [0, "auto"] : ["auto", "auto"]}
                    tick={{ fill: "#94a3b8", fontSize: 12 }} tickFormatter={v => String(Number(v.toFixed(2)))} />
                  <ZAxis range={[115, 115]} />
                  <ReferenceLine x={mean("x")} stroke="#94a3b8" strokeDasharray="4 4" />
                  <ReferenceLine y={mean("y")} stroke="#94a3b8" strokeDasharray="4 4" />
                  <Tooltip content={({ active, payload }) => {
                    const point = payload?.[0]?.payload as (typeof points)[number] | undefined;
                    if (!active || !point) return null;
                    return (
                      <div className="rounded-lg border border-slate-500 bg-slate-900 p-3 text-sm text-slate-50 shadow-lg">
                        <strong>{point.name}{point.actual && " · 실제"}{point.best && ` · Model ${mk} 1위`}</strong>
                        <p>B_INFO {fmtNum(point.x, 2, "%")}</p>
                        <p>{axes[axis]} {axis === "whiff" ? pct(point.y) : fmtNum(point.y, 3, " / 100구")}</p>
                        <p>정규 표본 · 투수 {point.n}구 · 타자 {point.batterN}구</p>
                      </div>
                    );
                  }} />
                  <Scatter data={points} isAnimationActive={false}>
                    {points.map(d => (
                      <Cell key={d.code} fill={getPitchColor(d.name)}
                        fillOpacity={highlight && d.code !== highlight ? 0.25 : 1}
                        stroke={d.actual ? "#38bdf8" : d.best ? "#34d399" : "#475569"}
                        strokeWidth={d.actual || d.best ? 3 : 1} />
                    ))}
                  </Scatter>
                </ScatterChart>
              </ResponsiveContainer>
            </div>
          ) : <p className="text-sm">이 후보의 기대 성과 자료가 없습니다.</p>}
          <div className="flex flex-wrap gap-x-3 gap-y-1.5 text-sm tabular-nums">
            {points.map(d => (
              <button type="button" key={d.code} onFocus={() => setHighlight(d.code)} onBlur={() => setHighlight(null)}
                onMouseEnter={() => setHighlight(d.code)} onMouseLeave={() => setHighlight(null)}
                className={`inline-flex items-center gap-1.5 rounded px-1 py-0.5 ${d.actual ? "font-bold bg-sky-500/15" : ""}`}>
                <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: getPitchColor(d.name) }} />
                {d.name} {pct(d.x)}
                {d.actual && <span className="text-sky-700 dark:text-sky-300">실제</span>}
                {d.best && <span className="text-emerald-700 dark:text-emerald-300">{mk} 1위</span>}
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  );
};

export const BatterCandidates: React.FC<{
  candidates: Candidate[];
  batter: string;
  top?: CandidateShares | null;
}> = ({ candidates, batter, top }) => {
  if (!candidates?.length || !candidates.every(c => Number.isFinite(c.v5_binfo_rank))) return null;
  const sorted = [...candidates].sort((a, b) => a.v5_binfo_rank - b.v5_binfo_rank);
  const actual = sorted.find(c => c.is_actual);
  return (
    <section className="min-w-0 space-y-3 rounded-xl border border-slate-200 bg-white p-4 dark:border-[#27354d] dark:bg-[#161f30]">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-bold text-slate-900 dark:text-slate-100">{batter} · 후보 구종별 타자 기대 성과</h3>
        <span className="text-sm tabular-nums text-slate-600 dark:text-slate-300">
          v5.0 · B_INFO {sorted.length}종
          {actual && <strong className="ml-3 text-sky-700 dark:text-sky-300">
            실제 {actual.candidate_pitch_type} · 예상 {actual.v5_binfo_rank}위 · {fmtNum(actual.v5_binfo_prob_pct, 2, "%")}
          </strong>}
        </span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full whitespace-nowrap text-right text-sm tabular-nums">
          <caption className="sr-only">구종 예측, 타자 고유 및 상대 투수 반영 모형과 Model C 부트스트랩 비교</caption>
          <thead className="text-slate-600 dark:text-slate-300">
            <tr className="border-b border-slate-200 dark:border-slate-700">
              <th scope="col" className="py-2 text-left">구종</th>
              <th scope="col" className="px-2">B_INFO</th>
              <th scope="col" className="px-2">타자 표본</th>
              <th scope="col" className="px-2">고유 RV</th>
              <th scope="col" className="px-2">상대 반영 RV</th>
              <th scope="col" className="px-2">스윙률</th>
              <th scope="col" className="px-2">스윙당 헛스윙</th>
              <th scope="col" className="px-2">Model C RV</th>
              <th scope="col" className="px-2">경기 1위<br />200회</th>
              <th scope="col" className="px-2">타석 1위<br />100회</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-700/60">
            {sorted.map(c => {
              const shares = top?.[c.candidate_pitch_code];
              return (
                <tr key={c.candidate_pitch_code} className={c.is_actual ? "bg-sky-500/10 font-semibold" : ""}>
                  <th scope="row" className="py-2 pr-2 text-left">
                    <span className="mr-2 inline-block h-2.5 w-2.5 rounded-full" style={{ backgroundColor: getPitchColor(c.candidate_pitch_type) }} />
                    {c.candidate_pitch_type}
                    {c.is_actual && <span className="ml-2 text-sky-700 dark:text-sky-300">실제</span>}
                  </th>
                  <td className="px-2">{fmtNum(c.v5_binfo_prob_pct, 2, "%")}</td>
                  <td className="px-2">{c.batter_n}구</td>
                  <td className="px-2">{fmtNum(c.v5_bat_intrinsic_rv, 5)}</td>
                  <td className="px-2">{fmtNum(c.v5_bat_matchup_rv, 5)}</td>
                  <td className="px-2">{pct(c.v5_bat_matchup_swing_pct)}</td>
                  <td className="px-2">{pct(c.v5_bat_matchup_whiff_pct)}</td>
                  <td className="px-2">{fmtNum(c.c_exp_rv, 5)}</td>
                  <td className="px-2">{pct(shares?.[0])}</td>
                  <td className="px-2">{pct(shares?.[1])}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap justify-between gap-2 text-sm text-slate-600 dark:text-slate-300">
        <span>표의 RV는 1구당 득점 가치 · 양수는 타자 유리 · 음수는 투수 유리</span>
        <span>{top === null ? "부트스트랩 비율 조회 중" : top ? "경기·타석 1위 비율은 Model C 부트스트랩 기준" : "부트스트랩 자료를 불러오지 못했습니다."}</span>
      </div>
      <CollapsibleNote title="타자 모형과 부트스트랩 비율 읽기">
        <p>B_INFO는 투구 전 정보로 추정한 구종 확률을 후보 안에서 합계 100%로 환산합니다. 타자가 실제로 무엇을 예상했는지는 확인할 수 없습니다.</p>
        <p>BAT_INTRINSIC은 정규시즌 구종별 타자 대응을, BAT_MATCHUP은 상대 투수의 구위와 맞대결 등을 반영합니다. 스윙률과 스윙당 헛스윙 확률은 상대 투수를 반영한 추정치입니다.</p>
        {actual && <p>실제 구종에 대한 타자 고유 추정치 · 존 안 컨택 {pct(actual.v5_bat_iz_contact_pct)} · 존 밖 스윙 {pct(actual.v5_bat_chase_pct)} · 기대 타율 {fmtNum(actual.v5_bat_exp_ba, 3)} · 기대 장타율 {fmtNum(actual.v5_bat_exp_slg, 3)}</p>}
        <p>정규시즌을 경기 또는 타석 단위로 다시 뽑아 각 후보가 Model C에서 최소 RV를 기록한 비율입니다. 이 비율은 재추출 시 순위 안정성을 보여주며 실제 구사 확률이나 베이지안 사후확률로 해석할 수 없습니다.</p>
        <p>선택하지 않은 구종의 결과는 관측할 수 없습니다. 모형 간 차이로 구종 선택의 인과효과를 판단하기는 어렵습니다.</p>
      </CollapsibleNote>
    </section>
  );
};
