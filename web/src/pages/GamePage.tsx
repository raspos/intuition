import React, { useEffect, useMemo, useState } from "react";
import { apiGet, filtersToQueryParams } from "../api/client";
import { useLab } from "../context/FilterContext";
import { StrikeZoneSVG, PitchPoint } from "../components/StrikeZoneSVG";
import { FilmstripView } from "../components/FilmstripView";
import { ChartCard } from "../components/ChartCard";
import {
  fmtNum,
  fmtRate,
  getPitchColor,
  MODEL_CATEGORY_META,
  PITCH_RESULT_LABELS,
} from "../constants/pitches";

const BaseDiamond: React.FC<{ baseState: string }> = ({ baseState }) => {
  const b1 = baseState?.[0] === "1";
  const b2 = baseState?.[1] === "1";
  const b3 = baseState?.[2] === "1";
  return (
    <svg viewBox="0 0 28 24" className="w-6 h-5 shrink-0">
      <rect x="11" y="2" width="6" height="6" transform="rotate(45 14 5)" fill={b2 ? "#f59e0b" : "none"} stroke="#64748b" strokeWidth="1.2" />
      <rect x="18" y="9" width="6" height="6" transform="rotate(45 21 12)" fill={b1 ? "#f59e0b" : "none"} stroke="#64748b" strokeWidth="1.2" />
      <rect x="4" y="9" width="6" height="6" transform="rotate(45 7 12)" fill={b3 ? "#f59e0b" : "none"} stroke="#64748b" strokeWidth="1.2" />
    </svg>
  );
};

export const GamePage: React.FC = () => {
  const { filters, updateFilters, options, focusTarget, clearFocusTarget, jumpToPerspective } = useLab();
  const [seriesGame, setSeriesGame] = useState<number>(focusTarget?.seriesGame || 1);
  const [inningFilter, setInningFilter] = useState<string>("");
  const [topBotFilter, setTopBotFilter] = useState<string>("");
  const [gameData, setGameData] = useState<any>(null);
  const [selectedPaId, setSelectedPaId] = useState<string | null>(null);
  const [selectedPitchId, setSelectedPitchId] = useState<string | null>(null);
  const [pitchDetail, setPitchDetail] = useState<any>(null);
  const [zoneDisplay, setZoneDisplay] = useState<"combined" | "filmstrip">("combined");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (focusTarget?.seriesGame) {
      setSeriesGame(focusTarget.seriesGame);
    }
  }, [focusTarget]);

  useEffect(() => {
    setLoading(true);
    const qs = filtersToQueryParams(filters, {
      innings: inningFilter || undefined,
      top_bot: topBotFilter || undefined,
    });
    apiGet<any>(`/api/game/${seriesGame}`, qs)
      .then((res) => {
        setGameData(res);
        if (focusTarget?.rawRecordId) {
          const found = res.pitches.find((p: any) => p.raw_record_id === focusTarget.rawRecordId);
          if (found) {
            setSelectedPaId(found.pa_id);
            setSelectedPitchId(found.raw_record_id);
            clearFocusTarget();
            return;
          }
        }
        if (focusTarget?.paId) {
          setSelectedPaId(focusTarget.paId);
          const firstP = res.pitches.find((p: any) => p.pa_id === focusTarget.paId);
          setSelectedPitchId(firstP?.raw_record_id || null);
          clearFocusTarget();
          return;
        }
        if (res.pitches.length > 0) {
          setSelectedPaId(res.pitches[0].pa_id);
          setSelectedPitchId(res.pitches[0].raw_record_id);
        } else {
          setSelectedPaId(null);
          setSelectedPitchId(null);
        }
      })
      .catch(console.error)
      .finally(() => setLoading(false));
  }, [seriesGame, inningFilter, topBotFilter, filters.pitcher_id, filters.batter_id, filters.catcher_id, filters.pitch_types, filters.counts, filters.model_category]);

  useEffect(() => {
    if (!selectedPitchId) {
      setPitchDetail(null);
      return;
    }
    apiGet<any>(`/api/pitch/${encodeURIComponent(selectedPitchId)}`)
      .then(setPitchDetail)
      .catch(console.error);
  }, [selectedPitchId]);

  const paPitches: PitchPoint[] = useMemo(() => {
    if (!gameData || !selectedPaId) return [];
    return gameData.pitches.filter((p: any) => p.pa_id === selectedPaId);
  }, [gameData, selectedPaId]);

  // Group PAs by inning & top/bot for left sidebar
  const groupedPAs = useMemo(() => {
    if (!gameData) return [];
    const map = new Map<string, { key: string; inning: number; top_bot: string; items: any[] }>();
    for (const pa of gameData.plate_appearances) {
      if (inningFilter && String(pa.inning) !== inningFilter) continue;
      if (topBotFilter && pa.top_bot !== topBotFilter) continue;
      const key = `${pa.inning}-${pa.top_bot}`;
      if (!map.has(key)) {
        map.set(key, { key, inning: pa.inning, top_bot: pa.top_bot, items: [] });
      }
      map.get(key)!.items.push(pa);
    }
    return Array.from(map.values());
  }, [gameData, inningFilter, topBotFilter]);

  const handleSelectPA = (pa: any) => {
    setSelectedPaId(pa.pa_id);
    const matched = gameData?.pitches.filter((p: any) => p.pa_id === pa.pa_id) || [];
    setSelectedPitchId(matched.length > 0 ? matched[matched.length - 1].raw_record_id : null);
  };

  const handleSelectPitchRow = (p: any) => {
    setSelectedPaId(p.pa_id);
    setSelectedPitchId(p.raw_record_id);
  };

  const meta = gameData?.game_meta;
  const selP = pitchDetail?.pitch;
  const mk = filters.model_key;

  return (
    <div className="space-y-3">
      {/* Top Game Selector & Score Ribbon */}
      <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 flex-wrap">
            <span className="text-[10px] font-mono uppercase tracking-widest text-sky-500 mr-1">02 · GAME</span>
            {(options?.games || [1, 2, 3, 4, 5].map((n) => ({ series_game: n }))).map((g: any) => {
              const active = seriesGame === g.series_game;
              return (
                <button
                  key={g.series_game}
                  onClick={() => {
                    setSeriesGame(g.series_game);
                    setInningFilter("");
                    setTopBotFilter("");
                  }}
                  className={`px-2.5 py-1.5 rounded-md border text-xs font-mono transition flex items-center gap-1.5 ${
                    active
                      ? "bg-sky-600 border-sky-500 text-white font-bold"
                      : "bg-slate-50 dark:bg-[#141d2e] border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-300 hover:border-sky-500/50"
                  }`}
                >
                  <span>{g.series_game}차전</span>
                  {g.away_team && (
                    <span className="text-[10px] opacity-85">
                      {g.away_team} {g.away_score}:{g.home_score} {g.home_team}
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          {meta && (
            <div className="flex items-center gap-3 text-xs font-mono bg-slate-100 dark:bg-[#090d16] px-3 py-1.5 rounded border border-slate-200 dark:border-slate-800">
              <span>{meta.game_date} · {meta.stadium}</span>
              <span className="font-bold text-slate-900 dark:text-white">
                {meta.away_team_name} {meta.away_score} - {meta.home_score} {meta.home_team_name}
              </span>
              <span className="text-sky-400">{meta.innings}이닝 · {meta.relay_pitches}구</span>
            </div>
          )}
        </div>

        {/* Sub-filters inside GAME */}
        <div className="flex flex-wrap items-center gap-2 text-xs pt-2 border-t border-slate-100 dark:border-slate-800/80">
          <select
            value={inningFilter}
            onChange={(e) => setInningFilter(e.target.value)}
            className="h-7 px-2 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700"
          >
            <option value="">이닝 전체</option>
            {Array.from({ length: meta?.innings || 9 }, (_, i) => i + 1).map((inn) => (
              <option key={inn} value={inn}>{inn}회</option>
            ))}
          </select>
          <select
            value={topBotFilter}
            onChange={(e) => setTopBotFilter(e.target.value)}
            className="h-7 px-2 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700"
          >
            <option value="">초·말 전체</option>
            <option value="TOP">초 (원정 공격)</option>
            <option value="BOT">말 (홈 공격)</option>
          </select>
          <select
            value={filters.pitcher_id}
            onChange={(e) => updateFilters({ pitcher_id: e.target.value })}
            className="h-7 px-2 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700"
          >
            <option value="">투수 전체</option>
            {options?.pitchers.map((p) => (
              <option key={p.pitcher_id} value={p.pitcher_id}>{p.pitcher_name} ({p.fielding_team})</option>
            ))}
          </select>
          <select
            value={filters.batter_id}
            onChange={(e) => updateFilters({ batter_id: e.target.value })}
            className="h-7 px-2 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700"
          >
            <option value="">타자 전체</option>
            {options?.batters.map((b) => (
              <option key={b.batter_id} value={b.batter_id}>{b.batter_name} ({b.batting_team})</option>
            ))}
          </select>
          <select
            value={filters.catcher_id}
            onChange={(e) => updateFilters({ catcher_id: e.target.value })}
            className="h-7 px-2 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700"
          >
            <option value="">포수 전체</option>
            {options?.catchers.map((c) => (
              <option key={c.catcher_id} value={c.catcher_id}>{c.catcher_name} ({c.fielding_team})</option>
            ))}
          </select>
          <select
            value={filters.model_key}
            onChange={(e) => updateFilters({ model_key: e.target.value as "a" | "b" | "c" })}
            className="h-7 px-2 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700 font-mono"
          >
            <option value="a">비교 모델: A (정적)</option>
            <option value="b">비교 모델: B (상황)</option>
            <option value="c">비교 모델: C (적응형)</option>
          </select>
          <span className="ml-auto font-mono text-slate-400">
            표시 투구: <strong className="text-sky-400">{gameData?.pitches.length || 0}</strong>구
          </span>
        </div>
      </div>

      {/* Main 3-Column Research Workstation */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-3">
        {/* LEFT: Plate Appearance Timeline */}
        <div className="xl:col-span-3 bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg flex flex-col max-h-[610px]">
          <div className="px-3 py-2 border-b border-slate-100 dark:border-slate-800 flex items-center justify-between">
            <span className="text-xs font-bold">경기 타석(PA) 목록</span>
            <span className="text-[10px] font-mono text-slate-400">{gameData?.plate_appearances.length || 0} PA</span>
          </div>
          <div className="overflow-y-auto divide-y divide-slate-100 dark:divide-slate-800/60 flex-1">
            {loading && !gameData && <div className="p-4 text-xs text-slate-400">로딩 중...</div>}
            {groupedPAs.map((grp) => (
              <div key={grp.key}>
                <div className="sticky top-0 z-10 px-3 py-1 bg-slate-100 dark:bg-[#141d2e] text-[10px] font-mono font-bold text-slate-600 dark:text-slate-300 border-y border-slate-200 dark:border-slate-800">
                  {grp.inning}회{grp.top_bot === "TOP" ? "초" : "말"} ({grp.items[0]?.batting_team} 공격)
                </div>
                {grp.items.map((pa) => {
                  const isSel = selectedPaId === pa.pa_id;
                  return (
                    <button
                      key={pa.pa_id}
                      onClick={() => handleSelectPA(pa)}
                      className={`w-full text-left px-3 py-2 transition border-l-2 ${
                        isSel
                          ? "bg-sky-500/15 border-sky-500"
                          : pa.matches_filter
                          ? "hover:bg-slate-50 dark:hover:bg-slate-800/50 border-transparent"
                          : "opacity-40 border-transparent"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <BaseDiamond baseState={pa.base_state} />
                          <span className="font-bold text-xs truncate text-slate-900 dark:text-white">
                            {pa.batter_name}
                          </span>
                          <span className="text-[10px] font-mono text-slate-400">
                            {pa.outs_before != null ? `${pa.outs_before}O` : ""}
                          </span>
                        </div>
                        <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 shrink-0">
                          {pa.is_no_pitch_event ? "0구·IBB" : `${pa.pitch_count}구`}
                        </span>
                      </div>
                      <div className="flex flex-wrap items-center gap-1 mt-1 text-[10px] text-slate-500 dark:text-slate-400">
                        <span>P:{pa.pitcher_name}</span>
                        <span>·</span>
                        <span>C:{pa.catcher_name}</span>
                        {pa.pitcher_changed && (
                          <span className="px-1 rounded bg-amber-500/20 text-amber-400 font-bold">투수교체</span>
                        )}
                        {pa.catcher_changed && (
                          <span className="px-1 rounded bg-purple-500/20 text-purple-400 font-bold">포수교체</span>
                        )}
                      </div>
                      <div className="text-[10px] text-slate-600 dark:text-slate-300 truncate mt-0.5">
                        {pa.pa_result_text}
                      </div>
                    </button>
                  );
                })}
              </div>
            ))}
          </div>
        </div>

        {/* CENTER: Large Interactive Strike Zone + PTS Trajectory + Filmstrip Toggle */}
        <ChartCard
          title={
            selP
              ? `${selP.inning}회${selP.top_bot === "TOP" ? "초" : "말"} · P ${selP.pitcher_name}(${selP.pitcher_throws}) vs B ${selP.batter_name}(${selP.batter_bats}) · C ${selP.catcher_name}`
              : "인터랙티브 스트라이크존 & PTS 궤적"
          }
          subtitle={selP ? `타석 결과: ${selP.pa_result_text} · 공 클릭 시 우측 상세 분석 갱신` : "좌측에서 타석을 선택하세요"}
          filename={`game${seriesGame}_${selectedPaId || "zone"}`}
          rightSlot={
            <div className="flex items-center gap-1 text-[10px] font-mono">
              <button
                onClick={() => setZoneDisplay((m) => (m === "combined" ? "filmstrip" : "combined"))}
                className="px-2 py-0.5 rounded border border-slate-300 dark:border-slate-700 hover:border-sky-400"
              >
                {zoneDisplay === "combined" ? "필름스트립 보기" : "통합 존 보기"}
              </button>
              {selP && (
                <button
                  onClick={() => jumpToPerspective(selP.raw_record_id)}
                  className="px-2 py-0.5 rounded bg-indigo-600 text-white font-bold hover:bg-indigo-500"
                >
                  3관점 분석 →
                </button>
              )}
            </div>
          }
          className="xl:col-span-5"
        >
          {zoneDisplay === "combined" ? (
            <StrikeZoneSVG
              pitches={paPitches}
              selectedId={selectedPitchId}
              onSelect={(p) => setSelectedPitchId(p.raw_record_id)}
              showTrajectory={true}
            />
          ) : (
            <FilmstripView
              pitches={paPitches as any}
              selectedId={selectedPitchId}
              onSelect={setSelectedPitchId}
              modelKey={mk}
            />
          )}
          {/* Quick pitch sequence strip inside PA */}
          {paPitches.length > 0 && (
            <div className="mt-2.5 flex flex-wrap gap-1.5 justify-center">
              {paPitches.map((p) => {
                const active = p.raw_record_id === selectedPitchId;
                return (
                  <button
                    key={p.raw_record_id}
                    onClick={() => setSelectedPitchId(p.raw_record_id)}
                    className={`px-2 py-1 rounded border text-[11px] font-mono flex items-center gap-1.5 transition ${
                      active
                        ? "bg-sky-500/20 border-sky-400 text-sky-300 font-bold"
                        : "bg-slate-50 dark:bg-[#141d2e] border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-300"
                    }`}
                  >
                    <span className="w-2 h-2 rounded-full" style={{ backgroundColor: getPitchColor(p.pitch_type) }} />
                    <span>#{p.pa_pitch_seq} {p.pitch_type}</span>
                    <span className="opacity-75">{p.speed_kmh}</span>
                  </button>
                );
              })}
            </div>
          )}
        </ChartCard>

        {/* RIGHT: Pitch Detail + Regular Season Context + Quantitative Model Comparison */}
        <div className="xl:col-span-4 bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg flex flex-col max-h-[610px] overflow-y-auto p-3 space-y-3 text-xs">
          {!selP ? (
            <div className="text-slate-400 p-4 text-center">투구를 선택하면 상세 정보가 표시됩니다.</div>
          ) : (
            <>
              {/* 1. Selected Pitch Summary */}
              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="px-2 py-0.5 rounded font-bold text-white text-xs" style={{ backgroundColor: getPitchColor(selP.pitch_type) }}>
                      {selP.pitch_type}
                    </span>
                    <span className="font-mono font-bold text-sm">{selP.speed_kmh} km/h</span>
                    <span className="font-mono text-slate-400">#{selP.game_pitch_seq}구 (타석 {selP.pa_pitch_seq}구)</span>
                  </div>
                  <span className="font-mono font-bold text-sky-400">
                    {selP.count_before} → {selP.count_after}
                  </span>
                </div>
                <div className="grid grid-cols-3 gap-1.5 font-mono text-[11px] bg-slate-50 dark:bg-[#090d16] p-2 rounded border border-slate-200 dark:border-slate-800">
                  <div>
                    <div className="text-[9px] text-slate-400">실제 통과 좌표(ft)</div>
                    <div>X {fmtNum(selP.plate_x_ft, 2)} / Z {fmtNum(selP.plate_z_ft, 2)}</div>
                  </div>
                  <div>
                    <div className="text-[9px] text-slate-400">수평/수직 무브먼트</div>
                    <div>H {fmtNum(selP.pfx_x_cm, 1)} / V {fmtNum(selP.pfx_z_cm, 1)}cm</div>
                  </div>
                  <div>
                    <div className="text-[9px] text-slate-400">릴리스 포인트(ft)</div>
                    <div>X {fmtNum(selP.release_x_ft, 2)} / Z {fmtNum(selP.release_z_ft, 2)}</div>
                  </div>
                </div>
                <div className="flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400">
                  <span>결과: <strong className="text-slate-900 dark:text-slate-100">{selP.pitch_result_text}</strong></span>
                  <span>투구 RV: <strong className="font-mono">{fmtNum(selP.pitch_rv, 4)}</strong></span>
                </div>
              </div>

              {/* 2. Regular Season Context (Pitcher & Batter & Count Usage) */}
              {pitchDetail?.pitcher_reg_summary && (
                <div className="border-t border-slate-200 dark:border-slate-800 pt-2.5 space-y-2">
                  <div className="text-[10px] font-mono uppercase text-sky-400 font-bold">
                    정규시즌 사전 데이터 (2026-03-28 ~ 10-12 · 누출 0%)
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div className="p-2 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-800 space-y-0.5">
                      <div className="font-bold text-[11px]">투수 {selP.pitcher_name} · {selP.pitch_type}</div>
                      <div className="font-mono text-[10px] text-slate-400">표본: {pitchDetail.pitcher_reg_summary.pt_n} / {pitchDetail.pitcher_reg_summary.total_n}구 ({pitchDetail.pitcher_reg_summary.pt_usage_pct ?? "—"}%)</div>
                      <div className="font-mono text-[10px]">구속 {fmtNum(pitchDetail.pitcher_reg_summary.pt_avg_speed, 1)} · Whiff {fmtRate(pitchDetail.pitcher_reg_summary.pt_whiff_rate)}</div>
                      <div className="font-mono text-[10px]">Str {fmtRate(pitchDetail.pitcher_reg_summary.pt_strike_rate)} · RV {fmtNum(pitchDetail.pitcher_reg_summary.pt_avg_rv, 4)}</div>
                    </div>
                    <div className="p-2 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-800 space-y-0.5">
                      <div className="font-bold text-[11px]">타자 {selP.batter_name} vs {selP.pitch_type}</div>
                      <div className="font-mono text-[10px] text-slate-400">표본: {pitchDetail.batter_reg_summary.pt_n}구 ({pitchDetail.batter_reg_summary.pt_pa_stats.pa} PA)</div>
                      <div className="font-mono text-[10px]">Swing {fmtRate(pitchDetail.batter_reg_summary.pt_swing_rate)}</div>
                      <div className="font-mono text-[10px]">Whiff {fmtRate(pitchDetail.batter_reg_summary.pt_whiff_rate)} · BA {pitchDetail.batter_reg_summary.pt_pa_stats.ba ?? "—"}</div>
                    </div>
                  </div>

                  {/* Pitcher count-specific pitch mix in Regular Season */}
                  {pitchDetail.pitcher_reg_summary.count_usage.length > 0 && (
                    <div className="space-y-1">
                      <div className="text-[10px] text-slate-400 font-mono">
                        {selP.pitcher_name} 정규시즌 {selP.count_before} 카운트 구종 사용률 (n={pitchDetail.pitcher_reg_summary.count_usage[0].den})
                      </div>
                      <div className="flex flex-wrap gap-1">
                        {pitchDetail.pitcher_reg_summary.count_usage.map((u: any) => (
                          <span
                            key={u.pitch_type}
                            className={`px-1.5 py-0.5 rounded font-mono text-[10px] border ${
                              u.pitch_type === selP.pitch_type
                                ? "border-sky-400 bg-sky-500/20 font-bold"
                                : "border-slate-700 bg-slate-800/50 text-slate-300"
                            }`}
                          >
                            {u.pitch_type} {u.pct}% ({u.n})
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* 3. Same-Game Prior Velocity & Movement Trend */}
              {pitchDetail?.same_game_prior_trend?.length > 0 && (
                <div className="border-t border-slate-200 dark:border-slate-800 pt-2.5 space-y-1">
                  <div className="text-[10px] font-mono uppercase text-slate-400">
                    당일 직전 동일 구종({selP.pitch_type}) 구속·무브먼트 추이 ({pitchDetail.same_game_prior_trend.length}구)
                  </div>
                  <div className="flex gap-1 overflow-x-auto pb-1">
                    {pitchDetail.same_game_prior_trend.slice(-6).map((t: any) => (
                      <div key={t.game_pitch_seq} className="px-2 py-1 rounded bg-slate-100 dark:bg-[#090d16] border border-slate-200 dark:border-slate-800 font-mono text-[10px] shrink-0">
                        <div className="text-slate-400">P#{t.pitcher_pitch_num}</div>
                        <div className="font-bold">{t.speed_kmh}</div>
                        <div className="text-[9px] text-slate-400">{t.pfx_x_cm}/{t.pfx_z_cm}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* 4. Quantitative Model Comparison (A/B/C Counterfactual Estimates) */}
              {pitchDetail?.model_candidates?.length > 0 && (
                <div className="border-t border-slate-200 dark:border-slate-800 pt-2.5 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-[10px] font-mono uppercase text-amber-400 font-bold">
                      정량 모델 비교 (Model {mk.toUpperCase()} · 반사실적 추정치)
                    </span>
                    {selP[`model_${mk}_category`] && (
                      <span className={`px-1.5 py-0.5 rounded border text-[10px] font-bold ${MODEL_CATEGORY_META[selP[`model_${mk}_category`]]?.badgeClass}`}>
                        {MODEL_CATEGORY_META[selP[`model_${mk}_category`]]?.label}
                      </span>
                    )}
                  </div>
                  <table className="w-full text-left text-[11px] font-mono tabular-nums">
                    <thead className="text-[9px] text-slate-400 border-b border-slate-200 dark:border-slate-800">
                      <tr>
                        <th className="py-1">후보 구종</th>
                        <th className="py-1 text-right">기대RV(±SE)</th>
                        <th className="py-1 text-right">Whiff%</th>
                        <th className="py-1 text-right">Str%</th>
                        <th className="py-1 text-right">정규n</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800/50">
                      {[...pitchDetail.model_candidates]
                        .sort((a: any, b: any) => a[`${mk}_exp_rv`] - b[`${mk}_exp_rv`])
                        .map((c: any, idx: number) => (
                          <tr key={c.candidate_pitch_code} className={c.is_actual ? "bg-sky-500/15 font-bold" : ""}>
                            <td className="py-1 flex items-center gap-1">
                              <span className="w-2 h-2 rounded-full" style={{ backgroundColor: getPitchColor(c.candidate_pitch_type) }} />
                              <span>{c.candidate_pitch_type}</span>
                              {idx === 0 && <span className="text-[9px] px-1 rounded bg-emerald-500/20 text-emerald-400">추천</span>}
                              {c.is_actual && <span className="text-[9px] px-1 rounded bg-sky-500/20 text-sky-400">실제</span>}
                            </td>
                            <td className="py-1 text-right">
                              {c[`${mk}_exp_rv`].toFixed(4)} <span className="text-[9px] text-slate-400">±{c[`${mk}_se_rv`].toFixed(4)}</span>
                            </td>
                            <td className="py-1 text-right">{(c[`${mk}_whiff_prob`] * 100).toFixed(1)}%</td>
                            <td className="py-1 text-right">{(c[`${mk}_strike_prob`] * 100).toFixed(1)}%</td>
                            <td className="py-1 text-right text-slate-400">{c.reg_pitcher_pt_n}</td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                  <p className="text-[9px] text-slate-500 leading-relaxed">
                    ※ 추천 구종을 던졌을 때의 결과는 관측 불가한 반사실적 추정치이며, 모델 불일치를 오류나 비합리적 판단으로 분류하지 않습니다.
                  </p>
                </div>
              )}
            </>
          )}
        </div>
      </div>

      {/* BOTTOM: Full Game Pitch Data Table (All 15 Required Columns) */}
      <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg overflow-hidden">
        <div className="px-3.5 py-2 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
          <span className="text-xs font-bold">경기 전체 투구 데이터 테이블 (행 클릭 시 스트라이크존·상세정보 즉시 연동)</span>
          <span className="text-[10px] font-mono text-slate-400">
            모델 기준: Model {mk.toUpperCase()} · {gameData?.pitches.length || 0}행
          </span>
        </div>
        <div className="overflow-x-auto max-h-[360px] overflow-y-auto">
          <table className="w-full text-left text-[11px] tabular-nums whitespace-nowrap">
            <thead className="sticky top-0 z-10 bg-slate-100 dark:bg-[#141d2e] text-[10px] font-mono uppercase text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
              <tr>
                <th className="py-1.5 px-2">#</th>
                <th className="py-1.5 px-2">이닝</th>
                <th className="py-1.5 px-2">투수</th>
                <th className="py-1.5 px-2">타자</th>
                <th className="py-1.5 px-2">포수</th>
                <th className="py-1.5 px-2">카운트(전)</th>
                <th className="py-1.5 px-2">주자/아웃</th>
                <th className="py-1.5 px-2">구종</th>
                <th className="py-1.5 px-2 text-right">구속</th>
                <th className="py-1.5 px-2">실제 좌표(X,Z)</th>
                <th className="py-1.5 px-2">투구 결과</th>
                <th className="py-1.5 px-2">직전 구종</th>
                <th className="py-1.5 px-2">타석 결과</th>
                <th className="py-1.5 px-2">모델 추천({mk.toUpperCase()})</th>
                <th className="py-1.5 px-2">선택 분류</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
              {(gameData?.pitches || []).map((p: any) => {
                const isSel = p.raw_record_id === selectedPitchId;
                const cat = p[`model_${mk}_category`];
                const recType = p[`model_${mk}_rec_type`];
                return (
                  <tr
                    key={p.raw_record_id}
                    onClick={() => handleSelectPitchRow(p)}
                    className={`cursor-pointer transition ${
                      isSel ? "bg-sky-500/20 font-semibold" : "hover:bg-slate-50 dark:hover:bg-slate-800/40"
                    }`}
                  >
                    <td className="py-1.5 px-2 font-mono">{p.game_pitch_seq}</td>
                    <td className="py-1.5 px-2 font-mono">{p.inning}{p.top_bot === "TOP" ? "초" : "말"}</td>
                    <td className="py-1.5 px-2">{p.pitcher_name}</td>
                    <td className="py-1.5 px-2">{p.batter_name}</td>
                    <td className="py-1.5 px-2 text-slate-400">{p.catcher_name}</td>
                    <td className="py-1.5 px-2 font-mono">{p.count_before}</td>
                    <td className="py-1.5 px-2 font-mono">{p.base_state} · {p.outs_before}O</td>
                    <td className="py-1.5 px-2">
                      <span className="inline-flex items-center gap-1">
                        <span className="w-2 h-2 rounded-full" style={{ backgroundColor: getPitchColor(p.pitch_type) }} />
                        {p.pitch_type}
                      </span>
                    </td>
                    <td className="py-1.5 px-2 text-right font-mono">{p.speed_kmh}</td>
                    <td className="py-1.5 px-2 font-mono text-slate-400">
                      ({fmtNum(p.plate_x_ft, 2)}, {fmtNum(p.plate_z_ft, 2)})
                    </td>
                    <td className="py-1.5 px-2">{PITCH_RESULT_LABELS[p.pitch_result]?.label || p.pitch_result}</td>
                    <td className="py-1.5 px-2 text-slate-400">{p.same_pa_prev_pitch_type || "—(초구)"}</td>
                    <td className="py-1.5 px-2 max-w-[180px] truncate text-slate-400">{p.pa_result_text}</td>
                    <td className="py-1.5 px-2 font-mono">{recType || "미산출"}</td>
                    <td className="py-1.5 px-2">
                      {cat ? (
                        <span className={`px-1.5 py-0.5 rounded border text-[10px] ${MODEL_CATEGORY_META[cat]?.badgeClass}`}>
                          {MODEL_CATEGORY_META[cat]?.short}
                        </span>
                      ) : (
                        <span className="text-slate-500">미산출</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
