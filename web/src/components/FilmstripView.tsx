import React from "react";
import { getPitchColor, MODEL_CATEGORY_META, PITCH_RESULT_LABELS } from "../constants/pitches";

interface FilmstripPitch {
  raw_record_id: string;
  pa_pitch_seq: number;
  game_pitch_seq: number;
  pitch_type: string;
  speed_kmh: number | null;
  plate_x_ft: number | null;
  plate_z_ft: number | null;
  sz_top_ft: number | null;
  sz_bot_ft: number | null;
  count_before: string;
  count_after: string;
  pitch_result: string;
  pitch_result_text: string;
  model_c_rec_type?: string | null;
  model_c_category?: string | null;
  selection_prob_actual?: number | null;
  surprise_index?: number | null;
  pitch_rv?: number | null;
}

interface FilmstripViewProps {
  pitches: FilmstripPitch[];
  selectedId: string | null;
  onSelect: (rawRecordId: string) => void;
  perspective?: "catcher" | "pitcher";
  modelKey?: "a" | "b" | "c";
}

/**
 * Section 11-B: Pitch Sequence Filmstrip
 * Renders each pitch of a plate appearance side-by-side as a compact Strike Zone card.
 */
export const FilmstripView: React.FC<FilmstripViewProps> = ({
  pitches,
  selectedId,
  onSelect,
  perspective = "catcher",
  modelKey = "c",
}) => {
  if (!pitches.length) {
    return (
      <div className="p-4 text-center text-xs text-slate-400 border border-dashed border-slate-700 rounded-lg">
        표시할 투구가 없습니다 (0구 자동 고의4구 등).
      </div>
    );
  }

  const halfPlate = 0.7083;
  const W = 112;
  const H = 116;
  const xMin = -1.85;
  const xMax = 1.85;
  const zMin = 0.5;
  const zMax = 4.4;

  const mapX = (px: number) => {
    const signed = perspective === "catcher" ? px : -px;
    return ((signed - xMin) / (xMax - xMin)) * W;
  };
  const mapZ = (pz: number) => ((zMax - pz) / (zMax - zMin)) * H;

  return (
    <div className="flex gap-2.5 overflow-x-auto pb-2">
      {pitches.map((p: any, idx) => {
        const isSel = p.raw_record_id === selectedId;
        const szTop = p.sz_top_ft ?? 3.35;
        const szBot = p.sz_bot_ft ?? 1.55;
        const color = getPitchColor(p.pitch_type);
        const recType = p[`model_${modelKey}_rec_type`] || p.model_c_rec_type;
        const cat = p[`model_${modelKey}_category`] || p.model_c_category;
        const selPct = p.selection_prob_actual != null ? (p.selection_prob_actual * 100).toFixed(1) : null;
        const prev = idx > 0 ? pitches[idx - 1] : null;
        const spdDiff =
          prev && prev.speed_kmh != null && p.speed_kmh != null ? p.speed_kmh - prev.speed_kmh : null;

        return (
          <button
            key={p.raw_record_id}
            onClick={() => onSelect(p.raw_record_id)}
            className={`w-36 shrink-0 rounded-lg border p-2 text-left transition flex flex-col gap-1.5 ${
              isSel
                ? "bg-sky-500/15 border-sky-400 ring-1 ring-sky-400/60"
                : "bg-white dark:bg-[#0d1422] border-slate-200 dark:border-[#1e2a40] hover:border-sky-500/50"
            }`}
          >
            {/* Header: Pitch # + Count */}
            <div className="flex items-center justify-between font-mono text-[10px]">
              <span className="font-bold text-slate-900 dark:text-white">#{p.pa_pitch_seq}구</span>
              <span className="px-1 py-0.2 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                {p.count_before}→{p.count_after}
              </span>
            </div>

            {/* Pitch Type & Velocity */}
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1 text-xs font-bold">
                <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: color }} />
                {p.pitch_type}
              </span>
              <span className="font-mono text-xs font-bold text-slate-900 dark:text-slate-100">
                {p.speed_kmh ?? "—"}
                {spdDiff !== null && (
                  <span className={`text-[9px] ml-0.5 ${spdDiff > 0 ? "text-rose-400" : "text-sky-400"}`}>
                    ({spdDiff > 0 ? "+" : ""}{spdDiff.toFixed(0)})
                  </span>
                )}
              </span>
            </div>

            {/* Mini Strike Zone SVG */}
            <div className="bg-slate-50 dark:bg-[#080c15] rounded border border-slate-200 dark:border-slate-800 flex justify-center">
              <svg viewBox={`0 0 ${W} ${H}`} className="w-[112px] h-[116px]">
                <rect
                  x={mapX(perspective === "catcher" ? -halfPlate : halfPlate)}
                  y={mapZ(szTop)}
                  width={Math.abs(mapX(halfPlate) - mapX(-halfPlate))}
                  height={mapZ(szBot) - mapZ(szTop)}
                  fill="rgba(56, 189, 248, 0.07)"
                  stroke="#38bdf8"
                  strokeWidth={1.2}
                />
                {/* Previous pitch ghost */}
                {prev && prev.plate_x_ft != null && prev.plate_z_ft != null && (
                  <>
                    <circle
                      cx={mapX(prev.plate_x_ft)}
                      cy={mapZ(prev.plate_z_ft)}
                      r={3.5}
                      fill="none"
                      stroke="#64748b"
                      strokeWidth={1}
                      strokeDasharray="2 1"
                    />
                    {p.plate_x_ft != null && p.plate_z_ft != null && (
                      <line
                        x1={mapX(prev.plate_x_ft)}
                        y1={mapZ(prev.plate_z_ft)}
                        x2={mapX(p.plate_x_ft)}
                        y2={mapZ(p.plate_z_ft)}
                        stroke="#64748b"
                        strokeWidth={0.9}
                        strokeDasharray="2 2"
                      />
                    )}
                  </>
                )}
                {/* Actual pitch location */}
                {p.plate_x_ft != null && p.plate_z_ft != null && (
                  <circle
                    cx={mapX(p.plate_x_ft)}
                    cy={mapZ(p.plate_z_ft)}
                    r={6.5}
                    fill={p.pitch_result === "ball" ? "transparent" : color}
                    stroke={p.pitch_result === "ball" ? color : "#ffffff"}
                    strokeWidth={1.8}
                  />
                )}
                <text x={4} y={H - 4} className="fill-slate-500 text-[8px] font-mono">
                  {p.plate_x_ft != null ? `${p.plate_x_ft.toFixed(2)},${p.plate_z_ft?.toFixed(2)}` : ""}
                </text>
              </svg>
            </div>

            {/* Result + Model + Selection Prob */}
            <div className="space-y-0.5 text-[10px] font-mono">
              <div className="truncate font-sans font-semibold text-slate-700 dark:text-slate-200">
                {PITCH_RESULT_LABELS[p.pitch_result]?.label || p.pitch_result}
              </div>
              <div className="flex justify-between text-slate-400">
                <span>추천:{recType || "—"}</span>
                {cat && (
                  <span style={{ color: MODEL_CATEGORY_META[cat]?.color }} className="font-bold">
                    {MODEL_CATEGORY_META[cat]?.short}
                  </span>
                )}
              </div>
              <div className="flex justify-between text-slate-400">
                <span>예측확률:</span>
                <span className="text-sky-400 font-bold">
                  {selPct !== null ? `${selPct}%` : "—"}
                  {p.surprise_index != null && <span className="text-amber-400 ml-1">S:{p.surprise_index.toFixed(1)}</span>}
                </span>
              </div>
            </div>
          </button>
        );
      })}
    </div>
  );
};
