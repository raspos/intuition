import React, { useMemo, useState } from "react";
import { getPitchColor } from "../constants/pitches";

export interface TrajSeries {
  id: string;
  label: string;
  pitch_type: string;
  kind: "actual" | "reg_avg" | "today_avg";
  speed_kmh: number | null;
  x0: number;
  y0: number;
  z0: number;
  vx0: number;
  vy0: number;
  vz0: number;
  ax: number;
  ay: number;
  az: number;
  flight_time_sec: number;
}

interface TrajectoryOverlaySVGProps {
  series: TrajSeries[];
  batterBats?: string | null;
  mode?: "top" | "side" | "batter";
}

function samplePts(s: TrajSeries, steps = 36) {
  const pts: Array<{ x: number; y: number; z: number; t: number }> = [];
  const T = s.flight_time_sec || 0.42;
  for (let i = 0; i <= steps; i++) {
    const t = (T * i) / steps;
    pts.push({
      x: s.x0 + s.vx0 * t + 0.5 * s.ax * t * t,
      y: s.y0 + s.vy0 * t + 0.5 * s.ay * t * t,
      z: s.z0 + s.vz0 * t + 0.5 * s.az * t * t,
      t,
    });
  }
  return pts;
}

/**
 * Section 6 & 11-C: Multi-Pitch Trajectory Overlay (Actual vs Regular Season Avg vs Today Prior Avg)
 * Clearly distinguishes actual observed PTS trajectories (solid) from average reference trajectories (dashed/dotted).
 */
export const TrajectoryOverlaySVG: React.FC<TrajectoryOverlaySVGProps> = ({
  series,
  batterBats = "R",
  mode = "top",
}) => {
  const [view, setView] = useState<"top" | "side" | "batter">(mode);

  const sampled = useMemo(
    () =>
      series
        .filter((s) => Number.isFinite(s.vx0) && Number.isFinite(s.ax) && Number.isFinite(s.flight_time_sec))
        .map((s) => ({ ...s, pts: samplePts(s) })),
    [series]
  );

  // Arrival time spread & release spread summary
  const summary = useMemo(() => {
    if (sampled.length < 2) return null;
    const times = sampled.map((s) => s.flight_time_sec * 1000);
    const maxDiffMs = Math.max(...times) - Math.min(...times);
    const relXs = sampled.map((s) => s.x0);
    const relZs = sampled.map((s) => s.z0);
    const relSpreadCm =
      Math.sqrt(
        Math.pow(Math.max(...relXs) - Math.min(...relXs), 2) +
          Math.pow(Math.max(...relZs) - Math.min(...relZs), 2)
      ) * 30.48;
    return { maxDiffMs: maxDiffMs.toFixed(1), relSpreadCm: relSpreadCm.toFixed(1) };
  }, [sampled]);

  const W = 440;
  const H = 200;

  // Perspective projection from Batter's Box (eye at x = -2.2 for RHB / +2.2 for LHB, y = 2.0, z = 4.5)
  const projectBatter = (pt: { x: number; y: number; z: number }) => {
    const eyeX = batterBats === "L" ? 2.1 : -2.1;
    const eyeY = -1.2;
    const eyeZ = 4.6;
    const depth = Math.max(1.2, pt.y - eyeY);
    const fov = 260;
    const sx = W / 2 + ((pt.x - eyeX) / depth) * fov * 2.2;
    const sy = H * 0.56 - ((pt.z - eyeZ) / depth) * fov * 2.2;
    return { sx, sy };
  };

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <div className="flex items-center gap-1 bg-slate-100 dark:bg-[#090d16] p-0.5 rounded border border-slate-200 dark:border-slate-800 font-mono">
          {(["top", "side", "batter"] as const).map((v) => (
            <button
              key={v}
              onClick={() => setView(v)}
              className={`px-2 py-0.5 rounded ${
                view === v ? "bg-indigo-600 text-white font-semibold" : "text-slate-400"
              }`}
            >
              {v === "top" ? "상공 탑뷰 (수평 분리)" : v === "side" ? "측면 뷰 (낙차 비교)" : `${batterBats === "L" ? "좌타석" : "우타석"} 시점 투영`}
            </button>
          ))}
        </div>
        {summary && (
          <div className="font-mono text-[10px] text-slate-400 flex gap-3">
            <span>도달시간 차: <strong className="text-sky-400">{summary.maxDiffMs} ms</strong></span>
            <span>릴리스 분포폭: <strong className="text-amber-400">{summary.relSpreadCm} cm</strong></span>
          </div>
        )}
      </div>

      <div className="bg-slate-50 dark:bg-[#080c15] rounded-lg border border-slate-200 dark:border-[#1e2a40] p-2">
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-[200px]">
          {view !== "batter" ? (
            <>
              {/* Reference axes for top/side */}
              <line x1={30} y1={H / 2} x2={W - 25} y2={H / 2} stroke="#1e293b" strokeWidth={1} strokeDasharray="3 3" />
              {/* Tunnel separation reference at ~23.8 ft from plate */}
              {(() => {
                const mapY = (y: number) => 30 + ((55 - y) / (55 - 0.7)) * (W - 55);
                const xTunnel = mapY(23.8);
                return (
                  <>
                    <line x1={xTunnel} y1={14} x2={xTunnel} y2={H - 18} stroke="#f59e0b" strokeOpacity={0.5} strokeDasharray="3 3" />
                    <text x={xTunnel} y={11} textAnchor="middle" className="fill-amber-400 text-[9px] font-mono">
                      분리 참고 구간 (23.8ft)
                    </text>
                    <line x1={W - 25} y1={14} x2={W - 25} y2={H - 18} stroke="#38bdf8" strokeWidth={1.6} />
                    <text x={30} y={H - 5} className="fill-slate-500 text-[9px] font-mono">릴리스(55ft)</text>
                    <text x={W - 25} y={H - 5} textAnchor="end" className="fill-sky-400 text-[9px] font-mono">홈플레이트</text>
                  </>
                );
              })()}

              {sampled.map((s) => {
                const mapY = (y: number) => 30 + ((55 - y) / (55 - 0.7)) * (W - 55);
                const mapVal = (v: number) =>
                  view === "top" ? H / 2 - (v / 2.6) * (H * 0.42) : H - 24 - ((v - 0.5) / 6.2) * (H - 40);
                const d = s.pts
                  .map((pt, i) => `${i === 0 ? "M" : "L"} ${mapY(pt.y).toFixed(1)} ${mapVal(view === "top" ? pt.x : pt.z).toFixed(1)}`)
                  .join(" ");
                const end = s.pts[s.pts.length - 1];
                const dash = s.kind === "actual" ? undefined : s.kind === "today_avg" ? "6 3" : "3 3";
                const sw = s.kind === "actual" ? 2.6 : 1.5;
                const op = s.kind === "actual" ? 0.95 : 0.6;
                return (
                  <g key={s.id}>
                    <path d={d} fill="none" stroke={getPitchColor(s.pitch_type)} strokeWidth={sw} strokeDasharray={dash} opacity={op} />
                    <circle
                      cx={mapY(end.y)}
                      cy={mapVal(view === "top" ? end.x : end.z)}
                      r={s.kind === "actual" ? 4.5 : 3}
                      fill={getPitchColor(s.pitch_type)}
                      stroke={s.kind === "actual" ? "#ffffff" : "none"}
                      strokeWidth={1.2}
                      opacity={op}
                    />
                  </g>
                );
              })}
            </>
          ) : (
            <>
              {/* Batter's perspective strike zone projection at y=0.7083 */}
              {(() => {
                const tl = projectBatter({ x: -0.7083, y: 0.7083, z: 3.35 });
                const br = projectBatter({ x: 0.7083, y: 0.7083, z: 1.55 });
                return (
                  <rect
                    x={Math.min(tl.sx, br.sx)}
                    y={Math.min(tl.sy, br.sy)}
                    width={Math.abs(br.sx - tl.sx)}
                    height={Math.abs(br.sy - tl.sy)}
                    fill="rgba(56, 189, 248, 0.08)"
                    stroke="#38bdf8"
                    strokeWidth={1.4}
                  />
                );
              })()}
              {sampled.map((s) => {
                const d = s.pts
                  .map((pt, i) => {
                    const p2 = projectBatter(pt);
                    return `${i === 0 ? "M" : "L"} ${p2.sx.toFixed(1)} ${p2.sy.toFixed(1)}`;
                  })
                  .join(" ");
                const endP = projectBatter(s.pts[s.pts.length - 1]);
                const dash = s.kind === "actual" ? undefined : s.kind === "today_avg" ? "6 3" : "3 3";
                return (
                  <g key={s.id}>
                    <path
                      d={d}
                      fill="none"
                      stroke={getPitchColor(s.pitch_type)}
                      strokeWidth={s.kind === "actual" ? 2.6 : 1.5}
                      strokeDasharray={dash}
                      opacity={s.kind === "actual" ? 0.95 : 0.55}
                    />
                    <circle
                      cx={endP.sx}
                      cy={endP.sy}
                      r={s.kind === "actual" ? 5.5 : 3.2}
                      fill={getPitchColor(s.pitch_type)}
                      stroke={s.kind === "actual" ? "#ffffff" : "none"}
                      strokeWidth={1.3}
                    />
                  </g>
                );
              })}
              <text x={8} y={14} className="fill-slate-400 text-[9px] font-mono">
                {batterBats === "L" ? "좌타석 시점 (3D 투시 투영 · PTS 원본 9-계수)" : "우타석 시점 (3D 투시 투영 · PTS 원본 9-계수)"}
              </text>
            </>
          )}
        </svg>
      </div>

      {/* Legend distinguishing Actual vs Average Reference */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] text-slate-400 font-mono">
        <div className="flex flex-wrap gap-2">
          {sampled.map((s) => (
            <span key={s.id} className="inline-flex items-center gap-1">
              <span
                className="w-4 h-0.5 inline-block"
                style={{
                  backgroundColor: getPitchColor(s.pitch_type),
                  borderTop: s.kind === "actual" ? "2.5px solid" : s.kind === "today_avg" ? "2px dashed" : "2px dotted",
                  borderColor: getPitchColor(s.pitch_type),
                }}
              />
              <span className={s.kind === "actual" ? "text-slate-900 dark:text-white font-bold" : ""}>{s.label}</span>
            </span>
          ))}
        </div>
        <span className="text-[9px] font-sans">※ 실선=실측 투구 / 파선=당일 이전 평균 / 점선=정규시즌 평균 (시선·인지 시점 측정 아님)</span>
      </div>
    </div>
  );
};
