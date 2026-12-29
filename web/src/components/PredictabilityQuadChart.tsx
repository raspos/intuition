import React from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import { getPitchColor, PITCH_ORDER } from "../constants/pitches";

interface CandidateItem {
  candidate_pitch_type: string;
  candidate_pitch_code: string;
  is_actual: boolean;
  selection_prob_pct: number;
  a_exp_rv: number;
  b_exp_rv: number;
  c_exp_rv: number;
  c_se_rv: number;
  reg_pitcher_pt_n: number;
}

/**
 * Section 7: Predictability (Selection Probability %) vs Pitcher Expected Pitch Value (-Exp RV)
 * Four quadrants highlighting Actual chosen pitch vs Model recommended pitch.
 */
export const PredictabilityQuadChart: React.FC<{
  candidates: CandidateItem[];
  modelKey?: "a" | "b" | "c";
  surpriseIndex?: number | null;
}> = ({ candidates, modelKey = "c", surpriseIndex }) => {
  if (!candidates?.length) {
    return <div className="p-4 text-xs text-slate-400">후보 구종 데이터가 없습니다.</div>;
  }

  // Pitcher value = -exp_rv (higher = better for pitcher). Identify SINGLE best pitch (no duplicate ✓추천!)
  let bestIdx = 0;
  let minRawRv = Infinity;
  candidates.forEach((c: any, idx: number) => {
    const rv = Number(c[`${modelKey}_exp_rv`] ?? 0);
    if (c.rank === 1 && modelKey === "c") {
      bestIdx = idx;
      minRawRv = -Infinity;
    } else if (minRawRv !== -Infinity && rv < minRawRv) {
      minRawRv = rv;
      bestIdx = idx;
    }
  });

  const pts = candidates.map((c: any, idx: number) => ({
    name: c.candidate_pitch_type,
    prob: c.selection_prob_pct,
    pitcherValue: Number((-c[`${modelKey}_exp_rv`] * 100).toFixed(2)), // runs saved per 100 pitches (+ is good for pitcher)
    se100: Number((c[`${modelKey}_se_rv`] * 100).toFixed(2)),
    isActual: c.is_actual,
    isBest: idx === bestIdx,
    n: c.reg_pitcher_pt_n,
  }));

  const avgProb = pts.reduce((a, b) => a + b.prob, 0) / pts.length;
  const avgVal = pts.reduce((a, b) => a + b.pitcherValue, 0) / pts.length;

  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between text-xs font-mono text-slate-400">
        <span>X: 선택확률(%) · Y: 투수가치</span>
        {surpriseIndex != null && (
          <span className="px-2 py-0.5 rounded bg-amber-500/15 text-amber-400 font-bold">
            Surprise = {surpriseIndex.toFixed(2)}
          </span>
        )}
      </div>

      <div className="h-[220px] relative">
        {/* Subtle 4-quadrant labels */}
        <div className="pointer-events-none absolute top-2 left-12 text-xs text-emerald-400/70 font-sans z-10">
          고효율 · 저예측
        </div>
        <div className="pointer-events-none absolute top-2 right-5 text-xs text-sky-400/70 font-sans z-10">
          고효율 · 고예측
        </div>
        <div className="pointer-events-none absolute bottom-8 left-12 text-xs text-slate-500 font-sans z-10">
          저효율 · 저예측
        </div>
        <div className="pointer-events-none absolute bottom-8 right-5 text-xs text-rose-400/70 font-sans z-10">
          저효율 · 고예측
        </div>

        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart margin={{ top: 14, right: 18, bottom: 10, left: -12 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" opacity={0.4} />
            <XAxis type="number" dataKey="prob" name="선택확률" unit="%" domain={[0, "auto"]} tick={{ fontSize: 12, fill: "#94a3b8" }} />
            <YAxis type="number" dataKey="pitcherValue" name="투수기대가치" tick={{ fontSize: 12, fill: "#94a3b8" }} />
            <ZAxis range={[90, 90]} />
            <ReferenceLine x={avgProb} stroke="#475569" strokeDasharray="3 3" />
            <ReferenceLine y={avgVal} stroke="#475569" strokeDasharray="3 3" />
            <Tooltip
              contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 13 }}
              formatter={(v: any, name: string, props: any) => {
                if (name === "선택확률") return [`${v}%`, "선택 확률(추정)"];
                return [`${v > 0 ? "+" : ""}${v} (±${props?.payload?.se100}) /100구`, "투수 기대가치"];
              }}
              labelFormatter={(_: any, payload: any) => {
                const p = payload?.[0]?.payload;
                if (!p) return "";
                return `${p.name}${p.isActual ? " [실제 선택]" : ""}${p.isBest ? " [모델 1순위 추천]" : ""} (정규 n=${p.n})`;
              }}
            />
            <Scatter data={pts} name="후보 구종">
              {pts.map((p) => (
                <Cell
                  key={p.name}
                  fill={getPitchColor(p.name)}
                  stroke={p.isActual ? "var(--chart-error)" : p.isBest ? "#10b981" : "none"}
                  strokeWidth={p.isActual ? 3 : p.isBest ? 2.5 : 0}
                />
              ))}
            </Scatter>
          </ScatterChart>
        </ResponsiveContainer>
      </div>

      <div className="flex flex-wrap gap-2 text-xs font-mono text-slate-400">
        {pts.map((p) => (
          <span
            key={p.name}
            className={`px-1.5 py-0.5 rounded border ${
              p.isActual ? "border-sky-700 text-sky-950 dark:border-white dark:text-white font-bold bg-sky-500/20" : "border-slate-700"
            }`}
          >
            {p.name} {p.prob}%
            {p.isActual && " ★실제"}
            {p.isBest && " ✓추천"}
          </span>
        ))}
      </div>
    </div>
  );
};

/**
 * Section 11-D: Evolution of Next-Pitch Selection Probabilities across a Plate Appearance
 */
export const SelectionProbTimeline: React.FC<{
  timeline: Array<{ pa_pitch_seq: number; count_before: string; actual: string; probs: Record<string, number> }>;
}> = ({ timeline }) => {
  if (!timeline?.length) return null;

  const pitchKeys = PITCH_ORDER.filter((pt) =>
    timeline.some((t) => (t.probs[pt] || 0) > 0)
  );
  const rows = timeline.map((t) => ({
    label: `#${t.pa_pitch_seq} (${t.count_before})→${t.actual}`,
    ...t.probs,
  }));

  return (
    <div className="h-[190px]">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} margin={{ top: 6, right: 10, left: -16, bottom: 4 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" opacity={0.4} />
          <XAxis dataKey="label" tick={{ fontSize: 12, fill: "#94a3b8" }} />
          <YAxis tick={{ fontSize: 12, fill: "#94a3b8" }} unit="%" domain={[0, 100]} />
          <Tooltip contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #334155", fontSize: 13 }} />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          {pitchKeys.map((pt) => (
            <Bar key={pt} dataKey={pt} stackId="sp" fill={getPitchColor(pt)} />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
};
