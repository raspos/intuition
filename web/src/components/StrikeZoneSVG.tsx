import React, { useMemo, useState } from "react";
import { getPitchColor, PITCH_RESULT_LABELS } from "../constants/pitches";

export interface PitchPoint {
  raw_record_id: string;
  pa_pitch_seq: number;
  game_pitch_seq: number;
  pitch_type: string;
  speed_kmh: number | null;
  plate_x_ft: number | null;
  plate_z_ft: number | null;
  sz_top_ft: number | null;
  sz_bot_ft: number | null;
  pitch_result: string;
  pitch_result_raw: string;
  batter_bats: string | null;
  release_x_ft?: number | null;
  release_y_ft?: number | null;
  release_z_ft?: number | null;
  vx0_fps?: number | null;
  vy0_fps?: number | null;
  vz0_fps?: number | null;
  ax_fps2?: number | null;
  ay_fps2?: number | null;
  az_fps2?: number | null;
  flight_time_sec?: number | null;
  plate_y_ft?: number | null;
}

interface StrikeZoneSVGProps {
  pitches: PitchPoint[];
  selectedId: string | null;
  onSelect: (p: PitchPoint) => void;
  showTrajectory?: boolean;
}

/**
 * High-precision Strike Zone & PTS Trajectory Viewer
 * Coordinate System (Naver/KBO PTS):
 * - Catcher View (default): plate_x_ft < 0 is LEFT (3B side, inside to RHB), > 0 is RIGHT (1B side, inside to LHB).
 * - Pitcher View (mirrored X): X sign is inverted (-plate_x_ft), so 1B side is LEFT and 3B side is RIGHT.
 */
export const StrikeZoneSVG: React.FC<StrikeZoneSVGProps> = ({
  pitches,
  selectedId,
  onSelect,
  showTrajectory = true,
}) => {
  const [perspective, setPerspective] = useState<"catcher" | "pitcher">("catcher");
  const [showLines, setShowLines] = useState<boolean>(true);
  const [trajView, setTrajView] = useState<"none" | "top" | "side">("top");

  const selectedPitch = useMemo(
    () => pitches.find((p) => p.raw_record_id === selectedId) || pitches[pitches.length - 1] || null,
    [pitches, selectedId]
  );

  // Use batter-specific strike zone height from selected pitch (fallback KBO avg 1.55 ~ 3.35 ft)
  const szTop = selectedPitch?.sz_top_ft ?? 3.35;
  const szBot = selectedPitch?.sz_bot_ft ?? 1.55;
  const halfPlate = 0.7083; // 17 inches / 2 in feet

  // SVG viewport in feet: X in [-2.0, 2.0], Z in [0.4, 4.5]
  const W = 360;
  const H = 370;
  const xMin = -2.0;
  const xMax = 2.0;
  const zMin = 0.4;
  const zMax = 4.5;

  const mapX = (px: number) => {
    const signed = perspective === "catcher" ? px : -px;
    return ((signed - xMin) / (xMax - xMin)) * W;
  };
  const mapZ = (pz: number) => ((zMax - pz) / (zMax - zMin)) * H;

  // Compute exact 9-parameter PTS trajectory points for the selected pitch
  const trajPoints = useMemo(() => {
    const p = selectedPitch;
    if (
      !p ||
      p.release_x_ft == null ||
      p.release_y_ft == null ||
      p.release_z_ft == null ||
      p.vx0_fps == null ||
      p.vy0_fps == null ||
      p.vz0_fps == null ||
      p.ax_fps2 == null ||
      p.ay_fps2 == null ||
      p.az_fps2 == null ||
      p.flight_time_sec == null
    ) {
      return null;
    }
    const pts: Array<{ x: number; y: number; z: number; t: number }> = [];
    const steps = 32;
    const T = p.flight_time_sec;
    for (let i = 0; i <= steps; i++) {
      const t = (T * i) / steps;
      const x = p.release_x_ft + p.vx0_fps * t + 0.5 * p.ax_fps2 * t * t;
      const y = p.release_y_ft + p.vy0_fps * t + 0.5 * p.ay_fps2 * t * t;
      const z = p.release_z_ft + p.vz0_fps * t + 0.5 * p.az_fps2 * t * t;
      pts.push({ x, y, z, t });
    }
    return pts;
  }, [selectedPitch]);

  const batterHand = selectedPitch?.batter_bats || "R";
  // In Catcher View: RHB stands on LEFT (3B side), LHB stands on RIGHT (1B side). Pitcher view mirrors this.
  const batterSide =
    perspective === "catcher"
      ? batterHand === "R"
        ? "left"
        : "right"
      : batterHand === "R"
      ? "right"
      : "left";

  const renderMarker = (p: PitchPoint, cx: number, cy: number, isSel: boolean) => {
    const color = getPitchColor(p.pitch_type);
    const r = isSel ? 13 : 10;
    const strokeW = isSel ? 2.5 : 1.3;
    const strokeColor = isSel ? "#ffffff" : "#090d16";

    // Distinct marker shapes by pitch outcome:
    // Swinging strike -> diamond, Called strike -> square, In-play -> double-ring circle, Ball/Foul -> circle
    if (p.pitch_result === "swinging_strike" || p.pitch_result === "missed_bunt") {
      const pts = `${cx},${cy - r - 1} ${cx + r + 1},${cy} ${cx},${cy + r + 1} ${cx - r - 1},${cy}`;
      return <polygon points={pts} fill={color} stroke={strokeColor} strokeWidth={strokeW} />;
    }
    if (p.pitch_result === "called_strike") {
      return (
        <rect
          x={cx - r}
          y={cy - r}
          width={r * 2}
          height={r * 2}
          rx={2}
          fill={color}
          stroke={strokeColor}
          strokeWidth={strokeW}
        />
      );
    }
    if (p.pitch_result === "in_play") {
      return (
        <>
          <circle cx={cx} cy={cy} r={r + 2.5} fill="none" stroke="#38bdf8" strokeWidth={1.6} />
          <circle cx={cx} cy={cy} r={r} fill={color} stroke={strokeColor} strokeWidth={strokeW} />
        </>
      );
    }
    return (
      <circle
        cx={cx}
        cy={cy}
        r={r}
        fill={p.pitch_result === "ball" ? "transparent" : color}
        stroke={p.pitch_result === "ball" ? color : strokeColor}
        strokeWidth={p.pitch_result === "ball" ? (isSel ? 3 : 2.2) : strokeW}
      />
    );
  };

  return (
    <div className="flex flex-col gap-2.5">
      {/* Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <div className="flex items-center gap-1 bg-slate-100 dark:bg-[#090d16] p-0.5 rounded border border-slate-200 dark:border-slate-800 font-mono">
          <button
            onClick={() => setPerspective("catcher")}
            className={`px-2 py-0.5 rounded ${
              perspective === "catcher"
                ? "bg-sky-600 text-white font-semibold"
                : "text-slate-500 dark:text-slate-400"
            }`}
          >
            포수 시점
          </button>
          <button
            onClick={() => setPerspective("pitcher")}
            className={`px-2 py-0.5 rounded ${
              perspective === "pitcher"
                ? "bg-sky-600 text-white font-semibold"
                : "text-slate-500 dark:text-slate-400"
            }`}
          >
            투수 시점
          </button>
        </div>

        <div className="flex items-center gap-2">
          <label className="flex items-center gap-1 cursor-pointer text-slate-600 dark:text-slate-300">
            <input
              type="checkbox"
              checked={showLines}
              onChange={(e) => setShowLines(e.target.checked)}
              className="rounded border-slate-600 accent-sky-500"
            />
            <span>순서 연결선</span>
          </label>
          {showTrajectory && (
            <div className="flex items-center gap-0.5 bg-slate-100 dark:bg-[#090d16] p-0.5 rounded border border-slate-200 dark:border-slate-800 font-mono">
              {(["top", "side", "none"] as const).map((tv) => (
                <button
                  key={tv}
                  onClick={() => setTrajView(tv)}
                  className={`px-1.5 py-0.5 rounded text-[10px] ${
                    trajView === tv ? "bg-indigo-600 text-white" : "text-slate-400"
                  }`}
                >
                  {tv === "top" ? "궤적:상공" : tv === "side" ? "궤적:측면" : "숨김"}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Main Strike Zone SVG */}
      <div className="relative flex justify-center bg-slate-50 dark:bg-[#090d16] rounded-lg border border-slate-200 dark:border-[#1e2a40] p-2">
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full max-w-[360px] h-auto select-none">
          {/* Background subtle coordinate grid */}
          {[-1.5, -1.0, -0.5, 0, 0.5, 1.0, 1.5].map((gx) => (
            <line
              key={`gx-${gx}`}
              x1={mapX(gx)}
              y1={0}
              x2={mapX(gx)}
              y2={H}
              stroke="currentColor"
              className="text-slate-200 dark:text-slate-800/70"
              strokeWidth={gx === 0 ? 1 : 0.5}
              strokeDasharray={gx === 0 ? "3 3" : undefined}
            />
          ))}
          {[1.0, 2.0, 3.0, 4.0].map((gz) => (
            <line
              key={`gz-${gz}`}
              x1={0}
              y1={mapZ(gz)}
              x2={W}
              y2={mapZ(gz)}
              stroke="currentColor"
              className="text-slate-200 dark:text-slate-800/70"
              strokeWidth={0.5}
            />
          ))}

          {/* Batter stance indicator */}
          <g opacity={0.45}>
            <rect
              x={batterSide === "left" ? 12 : W - 52}
              y={mapZ(szTop) - 10}
              width={40}
              height={mapZ(szBot) - mapZ(szTop) + 20}
              rx={4}
              fill="none"
              stroke="currentColor"
              strokeDasharray="4 3"
              className="text-slate-400"
            />
            <text
              x={batterSide === "left" ? 32 : W - 32}
              y={mapZ((szTop + szBot) / 2)}
              textAnchor="middle"
              className="fill-slate-400 text-[10px] font-mono"
            >
              {batterHand === "R" ? "RHB" : batterHand === "L" ? "LHB" : "BAT"}
            </text>
          </g>

          {/* Official 17-inch Strike Zone (Batter-specific top/bottom) */}
          <rect
            x={mapX(perspective === "catcher" ? -halfPlate : halfPlate)}
            y={mapZ(szTop)}
            width={Math.abs(mapX(halfPlate) - mapX(-halfPlate))}
            height={mapZ(szBot) - mapZ(szTop)}
            fill="rgba(56, 189, 248, 0.06)"
            stroke="#38bdf8"
            strokeWidth={1.8}
          />
          {/* 3x3 internal grid */}
          {[1, 2].map((i) => {
            const leftX = mapX(perspective === "catcher" ? -halfPlate : halfPlate);
            const widthPx = Math.abs(mapX(halfPlate) - mapX(-halfPlate));
            const heightPx = mapZ(szBot) - mapZ(szTop);
            return (
              <g key={`sz-grid-${i}`}>
                <line
                  x1={leftX + (widthPx * i) / 3}
                  y1={mapZ(szTop)}
                  x2={leftX + (widthPx * i) / 3}
                  y2={mapZ(szBot)}
                  stroke="#38bdf8"
                  strokeOpacity={0.35}
                  strokeWidth={0.8}
                />
                <line
                  x1={leftX}
                  y1={mapZ(szTop) + (heightPx * i) / 3}
                  x2={leftX + widthPx}
                  y2={mapZ(szTop) + (heightPx * i) / 3}
                  stroke="#38bdf8"
                  strokeOpacity={0.35}
                  strokeWidth={0.8}
                />
              </g>
            );
          })}

          {/* Home Plate Pentagon at bottom */}
          <polygon
            points={`${mapX(-halfPlate)},${H - 24} ${mapX(halfPlate)},${H - 24} ${mapX(halfPlate)},${H - 16} ${mapX(0)},${H - 8} ${mapX(-halfPlate)},${H - 16}`}
            fill="none"
            stroke="#94a3b8"
            strokeWidth={1.5}
          />

          {/* Sequence Connecting Lines */}
          {showLines && pitches.length > 1 && (
            <polyline
              fill="none"
              stroke="#64748b"
              strokeWidth={1.2}
              strokeDasharray="3 3"
              opacity={0.75}
              points={pitches
                .filter((p) => p.plate_x_ft != null && p.plate_z_ft != null)
                .map((p) => `${mapX(p.plate_x_ft!)},${mapZ(p.plate_z_ft!)}`)
                .join(" ")}
            />
          )}

          {/* Pitch Markers */}
          {pitches.map((p) => {
            if (p.plate_x_ft == null || p.plate_z_ft == null) return null;
            const cx = mapX(p.plate_x_ft);
            const cy = mapZ(p.plate_z_ft);
            const isSel = selectedPitch?.raw_record_id === p.raw_record_id;
            return (
              <g
                key={p.raw_record_id}
                onClick={() => onSelect(p)}
                className="cursor-pointer"
              >
                {isSel && (
                  <circle
                    cx={cx}
                    cy={cy}
                    r={18}
                    fill="none"
                    stroke="#38bdf8"
                    strokeWidth={1.5}
                    strokeDasharray="3 2"
                  />
                )}
                {renderMarker(p, cx, cy, isSel)}
                <text
                  x={cx}
                  y={cy + 3.5}
                  textAnchor="middle"
                  className={`text-[10px] font-mono font-bold pointer-events-none ${
                    p.pitch_result === "ball"
                      ? "fill-slate-800 dark:fill-slate-100"
                      : "fill-white"
                  }`}
                >
                  {p.pa_pitch_seq}
                </text>
              </g>
            );
          })}

          {/* Zone Height & Axis Annotations */}
          <text x={8} y={14} className="fill-slate-400 text-[9px] font-mono">
            {perspective === "catcher" ? "포수 시점 (좌=3루 / 우=1루)" : "투수 시점 (좌=1루 / 우=3루)"}
          </text>
          <text x={W - 8} y={14} textAnchor="end" className="fill-slate-400 text-[9px] font-mono">
            SZ: {szBot.toFixed(2)}~{szTop.toFixed(2)} ft
          </text>
          <text x={W / 2} y={H - 28} textAnchor="middle" className="fill-slate-500 text-[9px]">
            ※ 실제 투구 통과 위치 (포수 요구 위치 아님)
          </text>
        </svg>
      </div>

      {/* PTS 9-Parameter Actual Trajectory Plot (Top-Down or Side View) */}
      {showTrajectory && trajView !== "none" && trajPoints && selectedPitch && (
        <div className="bg-slate-50 dark:bg-[#090d16] rounded-lg border border-slate-200 dark:border-[#1e2a40] p-2">
          <div className="flex items-center justify-between text-[10px] font-mono text-slate-400 mb-1">
            <span>
              PTS 원본 9-계수 실제 궤적 ({trajView === "top" ? "상공 탑뷰 Y→X" : "측면 뷰 Y→Z"})
            </span>
            <span className="text-sky-400">
              {selectedPitch.pitch_type} {selectedPitch.speed_kmh}km/h · T={selectedPitch.flight_time_sec?.toFixed(3)}s
            </span>
          </div>
          <svg viewBox="0 0 360 105" className="w-full h-[105px]">
            {/* Mound (y=60.5) on left, Home Plate (y=0.7) on right */}
            <line x1={25} y1={52} x2={335} y2={52} stroke="#334155" strokeWidth={0.8} strokeDasharray="3 3" />
            <line x1={335} y1={10} x2={335} y2={95} stroke="#38bdf8" strokeWidth={1.5} />
            <text x={25} y={98} className="fill-slate-500 text-[9px] font-mono">릴리스({selectedPitch.release_y_ft?.toFixed(0)}ft)</text>
            <text x={335} y={98} textAnchor="end" className="fill-sky-400 text-[9px] font-mono">홈플레이트</text>

            {/* Reference straight line (no break) */}
            {(() => {
              const p0 = trajPoints[0];
              const pEnd = trajPoints[trajPoints.length - 1];
              const mapY = (y: number) => 25 + ((55 - y) / (55 - 0.7)) * 310;
              const mapVal = (v: number) =>
                trajView === "top" ? 52 - (v / 2.8) * 38 : 90 - ((v - 0.5) / 6.5) * 78;
              const straightX = p0.x + (selectedPitch.vx0_fps || 0) * (selectedPitch.flight_time_sec || 0);
              const straightZ = p0.z + (selectedPitch.vz0_fps || 0) * (selectedPitch.flight_time_sec || 0);
              const pathD = trajPoints
                .map((pt, idx) => `${idx === 0 ? "M" : "L"} ${mapY(pt.y).toFixed(1)} ${mapVal(trajView === "top" ? pt.x : pt.z).toFixed(1)}`)
                .join(" ");
              return (
                <>
                  <line
                    x1={mapY(p0.y)}
                    y1={mapVal(trajView === "top" ? p0.x : p0.z)}
                    x2={mapY(pEnd.y)}
                    y2={mapVal(trajView === "top" ? straightX : straightZ)}
                    stroke="#64748b"
                    strokeWidth={1}
                    strokeDasharray="2 2"
                    opacity={0.6}
                  />
                  <path
                    d={pathD}
                    fill="none"
                    stroke={getPitchColor(selectedPitch.pitch_type)}
                    strokeWidth={2.5}
                  />
                  <circle
                    cx={mapY(pEnd.y)}
                    cy={mapVal(trajView === "top" ? pEnd.x : pEnd.z)}
                    r={4}
                    fill={getPitchColor(selectedPitch.pitch_type)}
                    stroke="#ffffff"
                    strokeWidth={1.2}
                  />
                </>
              );
            })()}
          </svg>
        </div>
      )}

      {/* Marker Shape Legend */}
      <div className="flex flex-wrap items-center justify-center gap-3 text-[10px] text-slate-500 dark:text-slate-400">
        <span>■ 루킹 스트라이크</span>
        <span>◆ 헛스윙</span>
        <span>○ 볼(빈원)</span>
        <span>● 파울</span>
        <span>◎ 인플레이 타격</span>
      </div>
    </div>
  );
};
