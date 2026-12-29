import React from "react";
import { getPitchColor } from "../constants/pitches";

interface CandidateRow {
  candidate_pitch_type: string;
  candidate_pitch_code: string;
  is_actual: boolean;
  rank?: number;
  c_exp_rv: number;
  c_se_rv: number;
  ci95_lo?: number;
  ci95_hi?: number;
  m272_exp_rv?: number | null;
  reg_pitcher_pt_n?: number;
  n_eff?: number;
  selection_prob_pct?: number | null;
  catcher_seq_rv?: number | null;
  seq2_rv_lift?: number | null;
  zone_prob?: number | null;
  flight_time_diff_ms?: number | null;
}

/**
 * Section 7 Visualization:
 * Pitch-type Expected Value Rank & 95% Confidence Interval Error-Bar Chart
 * with Actual Choice, Top-1 Recommendation, and 272G vs 720G Estimate Comparison.
 */
export const RankConfidenceChart: React.FC<{
  candidates: CandidateRow[];
  show272Shift?: boolean;
}> = ({ candidates, show272Shift = true }) => {
  if (!candidates?.length) {
    return <div className="text-sm text-slate-400 py-4 text-center">후보 구종 데이터 없음</div>;
  }

  // Sort by expected RV ascending (lower RV = better for pitcher => Rank 1 at top)
  const sorted = [...candidates].sort((a, b) => (a.c_exp_rv ?? 0) - (b.c_exp_rv ?? 0));

  // Convert to pitcher value = -RV * 100 (higher = better for pitcher)
  const vals = sorted.map((c) => {
    const val = -c.c_exp_rv * 100;
    const lo = c.ci95_hi != null ? -c.ci95_hi * 100 : -(c.c_exp_rv + 1.96 * (c.c_se_rv || 0)) * 100;
    const hi = c.ci95_lo != null ? -c.ci95_lo * 100 : -(c.c_exp_rv - 1.96 * (c.c_se_rv || 0)) * 100;
    const v272 = c.m272_exp_rv != null ? -c.m272_exp_rv * 100 : null;
    return { c, val, lo, hi, v272 };
  });

  const allPts = vals.flatMap((v) => [v.lo, v.hi, v.val, ...(v.v272 != null ? [v.v272] : [])]);
  const minV = Math.min(...allPts, -2);
  const maxV = Math.max(...allPts, 2);
  const pad = Math.max(0.6, (maxV - minV) * 0.12);
  const domMin = minV - pad;
  const domMax = maxV + pad;
  const toPct = (x: number) => ((x - domMin) / Math.max(domMax - domMin, 1e-6)) * 100;
  const zeroPct = toPct(0);

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono text-slate-400">
        <span>투수 기대가치 (-RV×100, 우측일수록 유리) · 95% 신뢰구간</span>
        <div className="flex items-center gap-3">
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-sky-400 inline-block" /> 720G 추정
          </span>
          {show272Shift && (
            <span className="inline-flex items-center gap-1">
              <span className="w-2.5 h-2.5 rotate-45 border border-amber-400 bg-amber-400/30 inline-block" /> 272G 기존
            </span>
          )}
        </div>
      </div>

      <div className="space-y-2">
        {vals.map(({ c, val, lo, hi, v272 }, idx) => {
          const rankNum = c.rank ?? idx + 1;
          const isBest = rankNum === 1;
          const color = getPitchColor(c.candidate_pitch_type);
          const leftPct = Math.max(0, Math.min(100, toPct(lo)));
          const rightPct = Math.max(0, Math.min(100, toPct(hi)));
          const midPct = Math.max(0, Math.min(100, toPct(val)));
          const p272 = v272 != null ? Math.max(0, Math.min(100, toPct(v272))) : null;

          return (
            <div
              key={c.candidate_pitch_code}
              className={`p-2.5 rounded-lg border transition ${
                c.is_actual
                  ? "bg-sky-500/12 border-sky-400/80"
                  : isBest
                  ? "bg-emerald-500/8 border-emerald-500/40"
                  : "bg-slate-50 dark:bg-[#1c273b] border-slate-200 dark:border-slate-700/70"
              }`}
            >
              <div className="flex items-center justify-between gap-2 text-sm mb-1">
                <div className="flex items-center gap-2 min-w-0">
                  <span
                    className={`w-6 h-6 rounded-md font-mono text-xs font-bold flex items-center justify-center shrink-0 ${
                      isBest ? "bg-emerald-500/20 text-emerald-300" : "bg-slate-200 dark:bg-slate-800 text-slate-500 dark:text-slate-300"
                    }`}
                  >
                    {rankNum}
                  </span>
                  <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ backgroundColor: color }} />
                  <span className="font-bold text-slate-900 dark:text-white whitespace-nowrap">{c.candidate_pitch_type}</span>
                  {c.is_actual && (
                    <span className="px-1.5 py-0.5 rounded bg-sky-500 text-white text-xs font-bold shrink-0">실제</span>
                  )}
                  {isBest && (
                    <span className="px-1.5 py-0.5 rounded bg-emerald-600/80 text-white text-xs font-bold shrink-0">추천</span>
                  )}
                </div>
                <span className={`font-mono text-sm font-bold shrink-0 ${val >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                  {val >= 0 ? "+" : ""}{val.toFixed(2)}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 font-mono text-xs text-slate-400 mb-1.5">
                <span>n={c.reg_pitcher_pt_n ?? 0} · n_eff={c.n_eff != null ? Math.round(c.n_eff) : "—"}</span>
                {c.selection_prob_pct != null && (
                  <span className="text-amber-300 font-semibold">선택 {c.selection_prob_pct}%</span>
                )}
              </div>

              {/* Horizontal 95% CI Error Bar */}
              <div className="relative h-5 flex items-center">
                <div className="w-full h-1.5 rounded-full bg-slate-200 dark:bg-slate-800 relative">
                  {/* Zero reference line */}
                  {zeroPct >= 0 && zeroPct <= 100 && (
                    <div
                      className="absolute -top-1.5 h-4 w-px bg-slate-400/50"
                      style={{ left: `${zeroPct}%` }}
                    />
                  )}
                  {/* 95% CI interval bar */}
                  <div
                    className="absolute top-0 h-1.5 rounded-full opacity-75"
                    style={{
                      left: `${leftPct}%`,
                      width: `${Math.max(1.5, rightPct - leftPct)}%`,
                      backgroundColor: color,
                    }}
                  />
                  {/* 272G reference diamond */}
                  {show272Shift && p272 != null && (
                    <div
                      title={`272G 기존 추정: ${v272! >= 0 ? "+" : ""}${v272!.toFixed(2)}`}
                      className="absolute -top-1 w-3 h-3 -ml-1.5 rotate-45 border border-amber-400 bg-amber-400/40"
                      style={{ left: `${p272}%` }}
                    />
                  )}
                  {/* 720G point estimate */}
                  <div
                    title={`720G 추정: ${val >= 0 ? "+" : ""}${val.toFixed(2)} (95% CI [${lo.toFixed(2)}, ${hi.toFixed(2)}])`}
                    className="absolute -top-1.5 w-4 h-4 -ml-2 rounded-full border-2 border-white shadow"
                    style={{ left: `${midPct}%`, backgroundColor: color }}
                  />
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};

/**
 * Section 4: Two-Axis Independent Uncertainty Panel
 * Axis A: Model Position of Actual Choice (Match, Rank, ΔRV, Selection Prob, Rarity)
 * Axis B: Estimation Reliability (Raw n, Effective n_eff, Covariance SE_diff, Posterior P, Reliability Tier)
 */
export const TwoAxisPanel: React.FC<{ pitch: any }> = ({ pitch }) => {
  if (!pitch) return null;
  const hasV3 = pitch.v3_actual_rank != null;
  if (!hasV3) return null;

  const isTop1 = Boolean(pitch.v3_is_top1_match);
  const relTier = pitch.v3_reliability_tier || "보통 (비교가능)";
  const relColor = relTier.startsWith("충분")
    ? "text-emerald-400 bg-emerald-500/15 border-emerald-500/40"
    : relTier.startsWith("보통")
    ? "text-sky-400 bg-sky-500/15 border-sky-500/40"
    : "text-amber-300 bg-amber-500/15 border-amber-500/40";

  return (
    <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-sm">
      {/* AXIS A: Model Position */}
      <div className="p-3.5 rounded-xl bg-white dark:bg-[#161f30] border border-slate-200 dark:border-[#27354d] space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-xs font-mono font-bold text-sky-400">축 A · 모델 내 위치 (720G v3/v4)</span>
          <span className={`px-2 py-0.5 rounded text-xs font-bold ${isTop1 ? "bg-emerald-500/20 text-emerald-300" : "bg-rose-500/20 text-rose-300"}`}>
            {isTop1 ? "DATA · 1순위 일치" : `INTUITION · ${pitch.v3_actual_rank}순위/${pitch.v3_n_candidates}`}
          </span>
        </div>
        <div className="grid grid-cols-2 gap-2 font-mono text-xs">
          <div className="p-2 rounded bg-slate-50 dark:bg-[#1c273b]">
            <div className="text-slate-400">최우선 추천</div>
            <div className="text-sm font-bold text-emerald-400 mt-0.5">{pitch.model_c_rec_type}</div>
          </div>
          <div className="p-2 rounded bg-slate-50 dark:bg-[#1c273b]">
            <div className="text-slate-400">최우선 대비 ΔRV</div>
            <div className="text-sm font-bold text-slate-900 dark:text-white mt-0.5">
              +{Number(pitch.v3_rv_gap_from_best ?? 0).toFixed(4)}
            </div>
          </div>
          <div className="p-2 rounded bg-slate-50 dark:bg-[#1c273b]">
            <div className="text-slate-400">선택 확률</div>
            <div className="text-sm font-bold text-amber-300 mt-0.5">
              {pitch.selection_prob_actual != null ? `${(pitch.selection_prob_actual * 100).toFixed(1)}%` : "—"}
            </div>
          </div>
          <div className="p-2 rounded bg-slate-50 dark:bg-[#1c273b]">
            <div className="text-slate-400">희소성 (Surprise)</div>
            <div className="text-sm font-bold text-slate-900 dark:text-white mt-0.5">
              {pitch.surprise_index != null ? Number(pitch.surprise_index).toFixed(2) : "—"} · {pitch.v3_rarity_tier?.split(" ")[0] || ""}
            </div>
          </div>
        </div>
      </div>

      {/* AXIS B: Estimation Reliability */}
      <div className="p-3.5 rounded-xl bg-white dark:bg-[#161f30] border border-slate-200 dark:border-[#27354d] space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-xs font-mono font-bold text-indigo-400">축 B · 추정 신뢰도</span>
          <span className={`px-2 py-0.5 rounded border text-xs font-bold ${relColor}`}>{relTier}</span>
        </div>
        <div className="grid grid-cols-2 gap-2 font-mono text-xs">
          <div className="p-2 rounded bg-slate-50 dark:bg-[#1c273b]">
            <div className="text-slate-400">원표본 / 유효 n_eff</div>
            <div className="text-sm font-bold text-slate-900 dark:text-white mt-0.5">
              {pitch.v3_raw_sample_n ?? 0} / <span className="text-sky-400">{pitch.v3_effective_sample_n ?? "—"}</span>
            </div>
          </div>
          <div className="p-2 rounded bg-slate-50 dark:bg-[#1c273b]">
            <div className="text-slate-400">공분산 SE_diff</div>
            <div className="text-sm font-bold text-slate-900 dark:text-white mt-0.5">
              ±{Number(pitch.v3_se_diff ?? 0).toFixed(4)}
            </div>
          </div>
          <div className="p-2 rounded bg-slate-50 dark:bg-[#1c273b]">
            <div className="text-slate-400">부트스트랩 비율(실제≤추천)</div>
            <div className="text-sm font-bold text-indigo-300 mt-0.5">
              {pitch.v3_prob_actual_better != null ? `${(pitch.v3_prob_actual_better * 100).toFixed(1)}%` : "—"}
            </div>
          </div>
          <div className="p-2 rounded bg-slate-50 dark:bg-[#1c273b]">
            <div className="text-slate-400">투수 군집 / H2H</div>
            <div className="text-xs font-sans font-bold text-slate-900 dark:text-white mt-0.5 truncate">
              {pitch.v3_stuff_cluster_label || "—"} (H2H {pitch.v3_h2h_sample_n ?? 0})
            </div>
          </div>
        </div>
      </div>

      {/* 272G -> 720G Shift & Actual FACT */}
      <div className="p-3.5 rounded-xl bg-white dark:bg-[#161f30] border border-slate-200 dark:border-[#27354d] space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-xs font-mono font-bold text-emerald-400">실제 관측(FACT) · 272G→720G 변화</span>
          {pitch.m272_rec_type && pitch.m272_rec_type !== pitch.model_c_rec_type && (
            <span className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-300 text-xs font-bold">추천 변경</span>
          )}
        </div>
        <div className="grid grid-cols-2 gap-2 font-mono text-xs">
          <div className="p-2 rounded bg-sky-500/10 border border-sky-500/30">
            <div className="text-sky-300">실제 투구 RV</div>
            <div className={`text-sm font-bold mt-0.5 ${pitch.pitch_rv < 0 ? "text-emerald-400" : "text-rose-400"}`}>
              {pitch.pitch_rv != null ? `${pitch.pitch_rv > 0 ? "+" : ""}${Number(pitch.pitch_rv).toFixed(4)}` : "—"}
            </div>
          </div>
          <div className="p-2 rounded bg-slate-50 dark:bg-[#1c273b]">
            <div className="text-slate-400">272G → 720G 추천</div>
            <div className="text-sm font-bold text-slate-900 dark:text-white mt-0.5">
              {pitch.m272_rec_type || "—"} → <span className="text-emerald-400">{pitch.model_c_rec_type}</span>
            </div>
          </div>
          <div className="p-2 rounded bg-slate-50 dark:bg-[#1c273b]">
            <div className="text-slate-400">272G → 720G 순위</div>
            <div className="text-sm font-bold text-slate-900 dark:text-white mt-0.5">
              {pitch.m272_actual_rank ?? "—"}위 → {pitch.v3_actual_rank}위
            </div>
          </div>
          <div className="p-2 rounded bg-slate-50 dark:bg-[#1c273b]">
            <div className="text-slate-400">SE_diff 변화</div>
            <div className="text-xs font-bold text-slate-900 dark:text-white mt-0.5">
              {pitch.m272_se_diff != null ? Number(pitch.m272_se_diff).toFixed(4) : "—"} → {Number(pitch.v3_se_diff ?? 0).toFixed(4)}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
