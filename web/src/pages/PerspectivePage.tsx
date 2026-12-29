import React, { useEffect, useMemo, useState } from "react";
import {
  Bookmark,
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  Film,
  Layers,
  Check,
} from "lucide-react";
import { apiGet, filtersToQueryParams } from "../api/client";
import { useLab } from "../context/FilterContext";
import { StrikeZoneSVG } from "../components/StrikeZoneSVG";
import { FilmstripView } from "../components/FilmstripView";
import { TrajectoryOverlaySVG } from "../components/TrajectoryOverlaySVG";
import { PredictabilityQuadChart, SelectionProbTimeline } from "../components/PredictabilityQuadChart";
import { ChartCard } from "../components/ChartCard";
import {
  fmtNum,
  fmtRate,
  getPitchColor,
  MODEL_CATEGORY_META,
  PITCH_RESULT_LABELS,
} from "../constants/pitches";

type ViewMode = "compare" | "pitcher" | "catcher" | "batter";

export const PerspectivePage: React.FC = () => {
  const {
    perspectivePitchId,
    setPerspectivePitchId,
    filters,
    updateFilters,
    saveCaseEntry,
    savedCases,
    jumpToGamePitch,
  } = useLab();

  const [viewMode, setViewMode] = useState<ViewMode>("compare");
  const [seriesGame, setSeriesGame] = useState<number>(1);
  const [gamePitches, setGamePitches] = useState<any[]>([]);
  const [data, setData] = useState<any>(null);
  const [zoneMode, setZoneMode] = useState<"combined" | "filmstrip">("filmstrip");
  const [loading, setLoading] = useState(true);
  const [justSaved, setJustSaved] = useState(false);

  // Load game pitch list for quick PA selector
  useEffect(() => {
    apiGet<any>(`/api/game/${seriesGame}`, filtersToQueryParams(filters))
      .then((res) => {
        setGamePitches(res.pitches || []);
        if (!perspectivePitchId && res.pitches?.length) {
          setPerspectivePitchId(res.pitches[0].raw_record_id);
        }
      })
      .catch(console.error);
  }, [seriesGame]);

  // Load full 3-perspective analysis for selected pitch
  useEffect(() => {
    if (!perspectivePitchId) return;
    setLoading(true);
    apiGet<any>(`/api/perspective/pitch/${encodeURIComponent(perspectivePitchId)}`)
      .then((res) => {
        setData(res);
        if (res?.pitch?.series_game && res.pitch.series_game !== seriesGame) {
          setSeriesGame(res.pitch.series_game);
        }
      })
      .catch(console.error)
      .finally(() => setLoading(false));
  }, [perspectivePitchId]);

  const paOptions = useMemo(() => {
    const map = new Map<string, any>();
    for (const p of gamePitches) {
      if (!map.has(p.pa_id)) {
        map.set(p.pa_id, {
          pa_id: p.pa_id,
          first_raw_id: p.raw_record_id,
          label: `${p.inning}${p.top_bot === "TOP" ? "초" : "말"} · ${p.pitcher_name} vs ${p.batter_name} (${p.pa_result_text.split(" : ").pop()})`,
        });
      }
    }
    return Array.from(map.values());
  }, [gamePitches]);

  const mk = filters.model_key;
  const p = data?.pitch;
  const nav = data?.navigation;
  const pv = data?.pitcher_view;
  const cv = data?.catcher_view;
  const bv = data?.batter_view;
  const isSaved = p ? savedCases.some((c) => c.raw_record_id === p.raw_record_id) : false;

  const handleSaveCase = () => {
    if (!p) return;
    saveCaseEntry({
      id: `case_${p.raw_record_id}`,
      savedAt: new Date().toISOString(),
      raw_record_id: p.raw_record_id,
      series_game: p.series_game,
      inning: p.inning,
      top_bot: p.top_bot,
      pa_id: p.pa_id,
      pitcher_name: p.pitcher_name,
      batter_name: p.batter_name,
      catcher_name: p.catcher_name,
      count_before: p.count_before,
      pitch_type: p.pitch_type,
      speed_kmh: p.speed_kmh,
      pa_result_text: p.pa_result_text,
      tag: p[`model_${mk}_category`] || "research",
      fact_note: `[FACT] ${p.series_game}차전 ${p.inning}${p.top_bot === "TOP" ? "초" : "말"} ${p.count_before} (주자 ${p.base_state}, ${p.outs_before}O) · P ${p.pitcher_name} / C ${p.catcher_name} vs B ${p.batter_name} → ${p.pitch_type} ${p.speed_kmh}km/h (${p.pitch_result_text}, 실제 RV ${fmtNum(p.pitch_rv, 4)})`,
      model_note: `[MODEL] A:${p.model_a_rec_type} / B:${p.model_b_rec_type} / C:${p.model_c_rec_type} (${MODEL_CATEGORY_META[p.model_c_category]?.label || ""}) · 선택확률 ${p.selection_prob_actual != null ? (p.selection_prob_actual * 100).toFixed(1) + "%" : "—"} (Surprise ${fmtNum(p.surprise_index, 2)})`,
      interpretation_note: "",
      interview_questions: "",
      interview_evidence: "",
    });
    setJustSaved(true);
    setTimeout(() => setJustSaved(false), 1800);
  };

  // Pitcher strengths vs today summary
  const pitcherHighlights = useMemo(() => {
    const cards: any[] = pv?.repertoire_cards || [];
    if (!cards.length) return null;
    const bestReg = [...cards].filter((c) => c.reg_n >= 15).sort((a, b) => a.a_exp_rv - b.a_exp_rv)[0];
    const withToday = cards.filter((c) => c.today_n >= 2);
    const bestToday = [...withToday].sort((a, b) => (a.today_rv ?? 9) - (b.today_rv ?? 9))[0];
    const bigShift = [...withToday]
      .filter((c) => c.speed_delta_today != null)
      .sort((a, b) => Math.abs(b.speed_delta_today) - Math.abs(a.speed_delta_today))[0];
    const bigUsage = [...withToday]
      .filter((c) => c.usage_diff_today_pp != null)
      .sort((a, b) => Math.abs(b.usage_diff_today_pp) - Math.abs(a.usage_diff_today_pp))[0];
    return { bestReg, bestToday, bigShift, bigUsage };
  }, [pv]);

  return (
    <div className="space-y-3.5">
      {/* Top Perspective Switcher & Pitch Navigator */}
      <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="text-[10px] font-mono uppercase tracking-widest text-indigo-400 font-bold">
              09 · PERSPECTIVE — 하나의 공, 세 개의 관점
            </div>
            <h1 className="text-base font-black tracking-tight text-slate-900 dark:text-white">
              투수 · 포수 · 타자 다중 관점 볼배합 연구실
            </h1>
          </div>

          {/* 4 Perspective Mode Tabs (Top-Level Primary Control) */}
          <div className="flex items-center gap-1 bg-slate-100 dark:bg-[#090d16] p-1 rounded-lg border border-slate-200 dark:border-slate-800 text-xs font-bold">
            {(
              [
                ["compare", "3개 관점 비교"],
                ["pitcher", "투수의 관점"],
                ["catcher", "포수의 관점"],
                ["batter", "타자의 관점"],
              ] as const
            ).map(([id, lbl]) => (
              <button
                key={id}
                onClick={() => setViewMode(id)}
                className={`px-3 py-1.5 rounded-md transition ${
                  viewMode === id
                    ? "bg-indigo-600 text-white shadow"
                    : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>

        {/* Game / PA Selector + Prev/Next Pitch & PA Navigation + Casebook Save */}
        <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100 dark:border-slate-800 text-xs">
          <div className="flex items-center gap-1">
            {[1, 2, 3, 4, 5].map((g) => (
              <button
                key={g}
                onClick={() => {
                  setSeriesGame(g);
                  apiGet<any>(`/api/game/${g}`).then((res) => {
                    if (res.pitches?.length) setPerspectivePitchId(res.pitches[0].raw_record_id);
                  });
                }}
                className={`px-2 py-1 rounded border font-mono text-[11px] ${
                  seriesGame === g
                    ? "bg-sky-600 border-sky-500 text-white font-bold"
                    : "bg-slate-50 dark:bg-[#141d2e] border-slate-200 dark:border-slate-800 text-slate-500"
                }`}
              >
                {g}차전
              </button>
            ))}
          </div>

          <select
            value={p?.pa_id || ""}
            onChange={(e) => {
              const found = paOptions.find((x) => x.pa_id === e.target.value);
              if (found) setPerspectivePitchId(found.first_raw_id);
            }}
            className="h-7 px-2 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700 max-w-[300px] text-xs"
          >
            {paOptions.map((o) => (
              <option key={o.pa_id} value={o.pa_id}>{o.label}</option>
            ))}
          </select>

          <div className="flex items-center gap-1 font-mono">
            <button
              disabled={!nav?.prev_pa_pitch_id}
              onClick={() => nav?.prev_pa_pitch_id && setPerspectivePitchId(nav.prev_pa_pitch_id)}
              className="h-7 px-2 rounded border border-slate-200 dark:border-slate-700 disabled:opacity-30 hover:bg-slate-100 dark:hover:bg-slate-800 flex items-center gap-0.5 text-[11px]"
              title="이전 타석"
            >
              <ChevronsLeft className="w-3.5 h-3.5" /> 이전타석
            </button>
            <button
              disabled={!nav?.prev_pitch_id}
              onClick={() => nav?.prev_pitch_id && setPerspectivePitchId(nav.prev_pitch_id)}
              className="h-7 px-2 rounded border border-slate-200 dark:border-slate-700 disabled:opacity-30 hover:bg-slate-100 dark:hover:bg-slate-800 flex items-center gap-0.5 text-[11px]"
              title="이전 공"
            >
              <ChevronLeft className="w-3.5 h-3.5" /> 이전공
            </button>
            <button
              disabled={!nav?.next_pitch_id}
              onClick={() => nav?.next_pitch_id && setPerspectivePitchId(nav.next_pitch_id)}
              className="h-7 px-2 rounded border border-slate-200 dark:border-slate-700 disabled:opacity-30 hover:bg-slate-100 dark:hover:bg-slate-800 flex items-center gap-0.5 text-[11px]"
              title="다음 공"
            >
              다음공 <ChevronRight className="w-3.5 h-3.5" />
            </button>
            <button
              disabled={!nav?.next_pa_pitch_id}
              onClick={() => nav?.next_pa_pitch_id && setPerspectivePitchId(nav.next_pa_pitch_id)}
              className="h-7 px-2 rounded border border-slate-200 dark:border-slate-700 disabled:opacity-30 hover:bg-slate-100 dark:hover:bg-slate-800 flex items-center gap-0.5 text-[11px]"
              title="다음 타석"
            >
              다음타석 <ChevronsRight className="w-3.5 h-3.5" />
            </button>
          </div>

          <div className="ml-auto flex items-center gap-1.5">
            <select
              value={mk}
              onChange={(e) => updateFilters({ model_key: e.target.value as "a" | "b" | "c" })}
              className="h-7 px-2 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700 font-mono text-[11px]"
            >
              <option value="a">기준: Model A</option>
              <option value="b">기준: Model B</option>
              <option value="c">기준: Model C</option>
            </select>
            {p && (
              <button
                onClick={() => jumpToGamePitch(p.series_game, p.pa_id, p.raw_record_id)}
                className="h-7 px-2.5 rounded border border-slate-200 dark:border-slate-700 text-[11px] hover:border-sky-400"
              >
                GAME 화면으로
              </button>
            )}
            <button
              onClick={handleSaveCase}
              className={`h-7 px-2.5 rounded text-[11px] font-bold flex items-center gap-1 transition ${
                justSaved || isSaved
                  ? "bg-amber-500/20 border border-amber-500/50 text-amber-400"
                  : "bg-sky-600 hover:bg-sky-500 text-white"
              }`}
            >
              {justSaved ? <Check className="w-3.5 h-3.5" /> : <Bookmark className="w-3.5 h-3.5" />}
              <span>{justSaved ? "CASEBOOK 저장됨" : isSaved ? "보관함에 있음" : "사례 저장"}</span>
            </button>
          </div>
        </div>
      </div>

      {loading && !data && <div className="p-8 text-xs font-mono text-slate-400">다중 관점 데이터 로딩 중...</div>}

      {p && data && (
        <>
          {/* Situation Context Banner (FACT vs MODEL visually separated) */}
          <div className="bg-slate-900 dark:bg-[#0d1422] text-white border border-slate-700/80 rounded-lg px-4 py-2.5 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3 text-xs">
              <span className="px-2 py-0.5 rounded bg-sky-500/20 text-sky-300 font-mono font-bold">
                FACT · {p.series_game}차전 {p.inning}회{p.top_bot === "TOP" ? "초" : "말"}
              </span>
              <span className="font-mono">점수 {p.away_team} {p.away_score_before}:{p.home_score_before} {p.home_team}</span>
              <span className="font-mono">주자 {p.base_state} · {p.outs_before}아웃</span>
              <span className="font-mono font-bold text-amber-300">카운트 {p.count_before} → {p.count_after}</span>
              <span className="text-slate-300">
                P <strong>{p.pitcher_name}({p.pitcher_throws})</strong> · C <strong>{p.catcher_name}</strong> vs B <strong>{p.batter_name}({p.batter_bats})</strong>
              </span>
            </div>
            <div className="flex items-center gap-2 font-mono text-xs">
              <span className="px-2 py-0.5 rounded font-bold text-white" style={{ backgroundColor: getPitchColor(p.pitch_type) }}>
                실제: {p.pitch_type} {p.speed_kmh}km/h
              </span>
              <span className="text-slate-300">{p.pitch_result_text}</span>
              <span className="text-slate-400">| {p.pa_result_text.split(" : ").pop()}</span>
            </div>
          </div>

          {/* ============================================================== */}
          {/* MODE 1: 3-WAY SIMULTANEOUS COMPARISON (REPRESENTATIVE SCREEN)  */}
          {/* ============================================================== */}
          {viewMode === "compare" && (
            <div className="space-y-3">
              <div className="grid grid-cols-1 xl:grid-cols-3 gap-3">
                {/* COL 1: PITCHER PERSPECTIVE */}
                <ChartCard
                  title="투수의 관점 — 내가 던질 수 있는 공"
                  subtitle={`정규시즌 ${pv.reg_pitches_total}구 · 당일 직전 ${pv.today_pitches_before}구 기준 (투구 전 정보만 사용)`}
                  filename={`persp_pitcher_${p.game_pitch_seq}`}
                >
                  <div className="space-y-2.5 text-xs">
                    <div className="text-[11px] text-slate-400">
                      질문: <strong className="text-slate-200">"현재 상황에서 어떤 공이 나에게 유리한가?"</strong>
                    </div>
                    <div className="space-y-1.5 max-h-[320px] overflow-y-auto pr-1">
                      {[...pv.repertoire_cards]
                        .sort((a: any, b: any) => a[`${mk}_exp_rv`] - b[`${mk}_exp_rv`])
                        .map((c: any) => (
                          <div
                            key={c.pitch_type_code}
                            className={`p-2 rounded border ${
                              c.is_actual
                                ? "bg-sky-500/15 border-sky-400"
                                : "bg-slate-50 dark:bg-[#141d2e] border-slate-200 dark:border-slate-800"
                            }`}
                          >
                            <div className="flex items-center justify-between">
                              <span className="font-bold flex items-center gap-1.5">
                                <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: getPitchColor(c.pitch_type) }} />
                                {c.pitch_type}
                                {c.is_actual && <span className="text-[9px] px-1 rounded bg-sky-500 text-white">실제</span>}
                              </span>
                              <span className="font-mono text-[11px]">
                                기대RV <strong>{c[`${mk}_exp_rv`].toFixed(4)}</strong>
                                <span className="text-slate-400 text-[9px]"> ±{c[`${mk}_se_rv`].toFixed(4)}</span>
                              </span>
                            </div>
                            <div className="mt-1 grid grid-cols-2 gap-x-2 gap-y-0.5 font-mono text-[10px] text-slate-400">
                              <span>정규사용 {c.reg_usage_pct}% (n={c.reg_n})</span>
                              <span>당일직전 {c.today_n}구 ({c.today_avg_speed ?? "—"}km/h)</span>
                              <span>구속변화 {c.speed_delta_today != null ? `${c.speed_delta_today > 0 ? "+" : ""}${c.speed_delta_today}` : "—"}km/h</span>
                              <span>무브Δ H:{c.pfx_x_delta_today ?? "—"} V:{c.pfx_z_delta_today ?? "—"}cm</span>
                              <span>Whiff추정 {(c.c_whiff_prob * 100).toFixed(1)}%</span>
                              <span>Str추정 {(c.c_strike_prob * 100).toFixed(1)}%</span>
                            </div>
                          </div>
                        ))}
                    </div>
                    <p className="text-[9px] text-slate-500">※ 구종의 성과와 투수의 심리적 자신감은 별개이며, 자신감은 별도 근거 없이 추정하지 않습니다.</p>
                  </div>
                </ChartCard>

                {/* COL 2: CATCHER PERSPECTIVE */}
                <ChartCard
                  title="포수의 관점 — 앞선 공과의 연결"
                  subtitle={`직전 맥락: ${cv.prev_pitch_context} · 실제 위치≠요구 위치, 단독 결정 단정 금지`}
                  filename={`persp_catcher_${p.game_pitch_seq}`}
                >
                  <div className="space-y-2.5 text-xs">
                    <div className="text-[11px] text-slate-400">
                      질문: <strong className="text-slate-200">"앞선 투구를 고려할 때 어떻게 연결할 것인가?"</strong>
                    </div>
                    <div className="space-y-1.5 max-h-[210px] overflow-y-auto">
                      {cv.pa_transitions.map((t: any) => (
                        <button
                          key={t.raw_record_id}
                          onClick={() => setPerspectivePitchId(t.raw_record_id)}
                          className={`w-full text-left p-2 rounded border transition text-[11px] ${
                            t.raw_record_id === p.raw_record_id
                              ? "bg-indigo-500/15 border-indigo-400"
                              : "bg-slate-50 dark:bg-[#141d2e] border-slate-200 dark:border-slate-800 hover:border-slate-600"
                          }`}
                        >
                          <div className="flex items-center justify-between font-mono">
                            <span className="font-sans font-bold">
                              #{t.pa_pitch_seq} {t.pitch_type} {t.speed_kmh}
                              {t.is_repeat && <span className="ml-1 text-[9px] px-1 rounded bg-amber-500/20 text-amber-400">연속</span>}
                            </span>
                            <span>{t.count_before}→{t.count_after} · {PITCH_RESULT_LABELS[t.pitch_result]?.short}</span>
                          </div>
                          <div className="mt-0.5 font-mono text-[10px] text-slate-400 flex flex-wrap gap-2">
                            <span>구속차: {t.speed_diff_kmh != null ? `${t.speed_diff_kmh > 0 ? "+" : ""}${t.speed_diff_kmh}` : "초구"}</span>
                            <span>코스Δ: H{t.horiz_shift_cm ?? "—"} / V{t.vert_shift_cm ?? "—"}cm</span>
                            <span>{t.zone_move}</span>
                          </div>
                        </button>
                      ))}
                    </div>
                    <div className="border-t border-slate-200 dark:border-slate-800 pt-2">
                      <div className="text-[10px] font-mono text-slate-400 mb-1">
                        정규시즌 동일 직전 맥락({cv.prev_pitch_context}) 후속 구종 TOP
                      </div>
                      <div className="flex flex-wrap gap-1 font-mono text-[10px]">
                        {cv.reg_follow_mix.slice(0, 5).map((f: any) => (
                          <span key={f.pitch_type} className="px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800">
                            {f.pitch_type} {f.pct}% ({f.n}/{f.den})
                          </span>
                        ))}
                      </div>
                    </div>
                  </div>
                </ChartCard>

                {/* COL 3: BATTER PERSPECTIVE */}
                <ChartCard
                  title="타자의 관점 — 다음 공 선택 확률 & 예측 가능성"
                  subtitle="관측 패턴 기반 확률 추정(합=100%) · 타자 실제 생각 단정 금지"
                  filename={`persp_batter_${p.game_pitch_seq}`}
                >
                  <div className="space-y-2.5 text-xs">
                    <div className="text-[11px] text-slate-400">
                      질문: <strong className="text-slate-200">"지금까지 패턴을 보면 다음 공은 무엇일 가능성이 높은가?"</strong>
                    </div>
                    <PredictabilityQuadChart
                      candidates={bv.candidates}
                      modelKey={mk}
                      surpriseIndex={bv.surprise_index}
                    />
                  </div>
                </ChartCard>
              </div>

              {/* FULL PA TIMELINE + FILMSTRIP / COMBINED ZONE TOGGLE */}
              <ChartCard
                title={`타석 전체 볼배합 타임라인 (${data.pa_pitches.length}구 · 타석 결과: ${p.pa_result_text})`}
                subtitle="카드를 클릭하면 위 3개 관점이 동시에 갱신됩니다 · 통합 스트라이크존 / 필름스트립 전환 지원"
                filename={`persp_filmstrip_${p.pa_id}`}
                rightSlot={
                  <div className="flex items-center gap-1 bg-slate-100 dark:bg-[#090d16] p-0.5 rounded border border-slate-200 dark:border-slate-800 text-[10px] font-mono">
                    <button
                      onClick={() => setZoneMode("filmstrip")}
                      className={`px-2 py-0.5 rounded flex items-center gap-1 ${zoneMode === "filmstrip" ? "bg-sky-600 text-white" : "text-slate-400"}`}
                    >
                      <Film className="w-3 h-3" /> 필름스트립
                    </button>
                    <button
                      onClick={() => setZoneMode("combined")}
                      className={`px-2 py-0.5 rounded flex items-center gap-1 ${zoneMode === "combined" ? "bg-sky-600 text-white" : "text-slate-400"}`}
                    >
                      <Layers className="w-3 h-3" /> 통합 존 + 궤적
                    </button>
                  </div>
                }
              >
                {zoneMode === "filmstrip" ? (
                  <FilmstripView
                    pitches={data.pa_pitches}
                    selectedId={p.raw_record_id}
                    onSelect={setPerspectivePitchId}
                    modelKey={mk}
                  />
                ) : (
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start">
                    <StrikeZoneSVG
                      pitches={data.pa_pitches}
                      selectedId={p.raw_record_id}
                      onSelect={(pt) => setPerspectivePitchId(pt.raw_record_id)}
                      showTrajectory={true}
                    />
                    <TrajectoryOverlaySVG series={bv.trajectory_overlay} batterBats={bv.batter_bats} mode="top" />
                  </div>
                )}
              </ChartCard>

              {/* BOTTOM: MODEL A/B/C COMPARISON BAR (Not forced into a single score!) */}
              <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3 grid grid-cols-1 md:grid-cols-4 gap-3 text-xs font-mono">
                {(["a", "b", "c"] as const).map((k) => {
                  const cat = p[`model_${k}_category`];
                  return (
                    <div key={k} className="p-2.5 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-800 space-y-1">
                      <div className="flex justify-between items-center">
                        <span className="font-bold text-slate-400">MODEL {k.toUpperCase()}</span>
                        {cat && (
                          <span className={`px-1.5 py-0.2 rounded border text-[10px] ${MODEL_CATEGORY_META[cat]?.badgeClass}`}>
                            {MODEL_CATEGORY_META[cat]?.short}
                          </span>
                        )}
                      </div>
                      <div>추천: <strong className="text-emerald-400">{p[`model_${k}_rec_type`]}</strong> (실제: <strong>{p.pitch_type}</strong>)</div>
                      <div className="text-[10px] text-slate-400">
                        ΔRV: +{fmtNum(p[`model_${k}_rv_diff`], 4)} (공분산 SE ±{fmtNum(p[`model_${k}_se_diff`], 4)})
                      </div>
                    </div>
                  );
                })}
                <div className="p-2.5 rounded bg-sky-500/10 border border-sky-500/30 space-y-1">
                  <div className="font-bold text-sky-400">실제 관측 성과 (FACT)</div>
                  <div>실제 RV: <strong className={p.pitch_rv < 0 ? "text-emerald-400" : "text-rose-400"}>{fmtNum(p.pitch_rv, 4)}</strong></div>
                  <div className="text-[10px] text-slate-300">
                    선택확률 {p.selection_prob_actual != null ? `${(p.selection_prob_actual * 100).toFixed(1)}%` : "—"} · Surprise {fmtNum(p.surprise_index, 2)}
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* ============================================================== */}
          {/* MODE 2: PITCHER PERSPECTIVE (FOCUSED DEEP VIEW)                */}
          {/* ============================================================== */}
          {viewMode === "pitcher" && (
            <div className="space-y-3">
              {pitcherHighlights && (
                <div className="grid grid-cols-2 lg:grid-cols-4 gap-2.5 text-xs">
                  <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3">
                    <div className="text-[10px] font-mono text-slate-400">평소 가장 효과적인 구종 (정규)</div>
                    <div className="font-bold text-sm mt-0.5 text-emerald-400">{pitcherHighlights.bestReg?.pitch_type || "—"}</div>
                    <div className="text-[10px] font-mono text-slate-400">기대RV {pitcherHighlights.bestReg?.a_exp_rv?.toFixed(4)} (n={pitcherHighlights.bestReg?.reg_n})</div>
                  </div>
                  <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3">
                    <div className="text-[10px] font-mono text-slate-400">당일 직전까지 성과 최고 구종</div>
                    <div className="font-bold text-sm mt-0.5 text-sky-400">{pitcherHighlights.bestToday?.pitch_type || "표본 부족"}</div>
                    <div className="text-[10px] font-mono text-slate-400">당일 RV {fmtNum(pitcherHighlights.bestToday?.today_rv, 4)} (n={pitcherHighlights.bestToday?.today_n ?? 0})</div>
                  </div>
                  <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3">
                    <div className="text-[10px] font-mono text-slate-400">당일 구속 변화 최대 구종</div>
                    <div className="font-bold text-sm mt-0.5 text-amber-400">{pitcherHighlights.bigShift?.pitch_type || "—"}</div>
                    <div className="text-[10px] font-mono text-slate-400">평소 대비 {pitcherHighlights.bigShift?.speed_delta_today != null ? `${pitcherHighlights.bigShift.speed_delta_today > 0 ? "+" : ""}${pitcherHighlights.bigShift.speed_delta_today} km/h` : "—"}</div>
                  </div>
                  <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3">
                    <div className="text-[10px] font-mono text-slate-400">당일 사용률 변화 최대 구종</div>
                    <div className="font-bold text-sm mt-0.5 text-indigo-400">{pitcherHighlights.bigUsage?.pitch_type || "—"}</div>
                    <div className="text-[10px] font-mono text-slate-400">{pitcherHighlights.bigUsage?.usage_diff_today_pp != null ? `${pitcherHighlights.bigUsage.usage_diff_today_pp > 0 ? "+" : ""}${pitcherHighlights.bigUsage.usage_diff_today_pp}%p` : "—"}</div>
                  </div>
                </div>
              )}

              <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
                <ChartCard title="투수 시점 스트라이크존 & PTS 실제 궤적" subtitle="마운드에서 홈플레이트를 바라보는 시점 (투수 시점 권장)" filename="pitcher_view_zone" className="lg:col-span-5">
                  <StrikeZoneSVG
                    pitches={data.pa_pitches}
                    selectedId={p.raw_record_id}
                    onSelect={(pt) => setPerspectivePitchId(pt.raw_record_id)}
                    showTrajectory={true}
                  />
                </ChartCard>

                <ChartCard title="선택 가능한 구종별 카드 (정규시즌 + 당일 직전 변화 + 모델 기대값)" subtitle="투구 직전 관측 데이터만 사용 · 성과와 심리적 자신감 구분" filename="pitcher_view_cards" className="lg:col-span-7">
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                    {pv.repertoire_cards.map((c: any) => (
                      <div key={c.pitch_type_code} className={`p-3 rounded-lg border text-xs space-y-1.5 ${c.is_actual ? "bg-sky-500/15 border-sky-400" : "bg-slate-50 dark:bg-[#141d2e] border-slate-200 dark:border-slate-800"}`}>
                        <div className="flex items-center justify-between">
                          <span className="font-black text-sm flex items-center gap-1.5">
                            <span className="w-3 h-3 rounded-full" style={{ backgroundColor: getPitchColor(c.pitch_type) }} />
                            {c.pitch_type}
                            {c.is_actual && <span className="text-[10px] px-1.5 py-0.2 rounded bg-sky-500 text-white font-mono">실제 선택</span>}
                          </span>
                          <span className="font-mono text-[11px] text-slate-400">정규 {c.reg_usage_pct}% (n={c.reg_n})</span>
                        </div>
                        <div className="grid grid-cols-2 gap-1 font-mono text-[11px]">
                          <div>당일 직전: {c.today_avg_speed ?? "—"}km/h ({c.today_n}구)</div>
                          <div>구속 Δ: <strong className={c.speed_delta_today > 0 ? "text-emerald-400" : "text-amber-400"}>{c.speed_delta_today != null ? `${c.speed_delta_today > 0 ? "+" : ""}${c.speed_delta_today}` : "—"}</strong></div>
                          <div>무브 Δ: H{c.pfx_x_delta_today ?? "—"} / V{c.pfx_z_delta_today ?? "—"}cm</div>
                          <div>타자상대 Whiff: {fmtRate(c.vs_batter_whiff)}</div>
                          <div>카운트 Str: {fmtRate(c.count_strike)}</div>
                          <div>당일 Str: {fmtRate(c.today_strike)}</div>
                        </div>
                        <div className="pt-1.5 border-t border-slate-200 dark:border-slate-700/60 font-mono text-[11px] flex justify-between">
                          <span>Model {mk.toUpperCase()} 기대RV:</span>
                          <strong className="text-sky-400">{c[`${mk}_exp_rv`].toFixed(4)} ±{c[`${mk}_se_rv`].toFixed(4)}</strong>
                        </div>
                      </div>
                    ))}
                  </div>
                </ChartCard>
              </div>
            </div>
          )}

          {/* ============================================================== */}
          {/* MODE 3: CATCHER PERSPECTIVE (SEQUENCING & INTER-PITCH LINKS)   */}
          {/* ============================================================== */}
          {viewMode === "catcher" && (
            <div className="space-y-3">
              <ChartCard title="볼배합 필름스트립 — 1구부터 마지막 공까지 투구 간 연결" subtitle="실제 투구 위치 기준 (포수 요구 위치 아님 · 배터리/벤치 공동 결정 가능성 명시)" filename="catcher_filmstrip">
                <FilmstripView
                  pitches={data.pa_pitches}
                  selectedId={p.raw_record_id}
                  onSelect={setPerspectivePitchId}
                  perspective="catcher"
                  modelKey={mk}
                />
              </ChartCard>

              <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
                <ChartCard title="타석 내 투구 간 관계 분석표" subtitle="구종 전환 · 구속 차 · 상하/좌우 코스 변화 · 존 안팎 이동 · 동일 구종 반복" filename="catcher_transitions" className="lg:col-span-7">
                  <table className="w-full text-left text-xs font-mono tabular-nums">
                    <thead className="border-b border-slate-200 dark:border-slate-800 text-[10px] text-slate-400">
                      <tr>
                        <th className="py-1.5 px-2">#</th>
                        <th className="py-1.5 px-2">구종/구속</th>
                        <th className="py-1.5 px-2">카운트</th>
                        <th className="py-1.5 px-2 text-right">구속차</th>
                        <th className="py-1.5 px-2 text-right">좌우/상하Δ(cm)</th>
                        <th className="py-1.5 px-2">존 이동</th>
                        <th className="py-1.5 px-2">타자 반응</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                      {cv.pa_transitions.map((t: any) => (
                        <tr
                          key={t.raw_record_id}
                          onClick={() => setPerspectivePitchId(t.raw_record_id)}
                          className={`cursor-pointer ${t.raw_record_id === p.raw_record_id ? "bg-sky-500/20 font-bold" : "hover:bg-slate-50 dark:hover:bg-slate-800/40"}`}
                        >
                          <td className="py-1.5 px-2">#{t.pa_pitch_seq}</td>
                          <td className="py-1.5 px-2 font-sans">
                            {t.pitch_type} {t.speed_kmh} {t.is_repeat && <span className="text-[9px] text-amber-400">[반복]</span>}
                          </td>
                          <td className="py-1.5 px-2">{t.count_before}→{t.count_after}</td>
                          <td className="py-1.5 px-2 text-right">{t.speed_diff_kmh != null ? `${t.speed_diff_kmh > 0 ? "+" : ""}${t.speed_diff_kmh}` : "—"}</td>
                          <td className="py-1.5 px-2 text-right">{t.horiz_shift_cm ?? "—"} / {t.vert_shift_cm ?? "—"}</td>
                          <td className="py-1.5 px-2 font-sans">{t.zone_move}</td>
                          <td className="py-1.5 px-2 font-sans">{t.pitch_result_text}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </ChartCard>

                <ChartCard title={`정규시즌 동일 직전 구종(${cv.prev_pitch_context}) 이후 후속 배합`} subtitle={`${p.pitcher_name} 투수의 정규시즌 연속 선택 패턴 및 성과`} filename="catcher_reg_follow" className="lg:col-span-5">
                  <table className="w-full text-left text-xs font-mono tabular-nums">
                    <thead className="border-b border-slate-200 dark:border-slate-800 text-[10px] text-slate-400">
                      <tr>
                        <th className="py-1.5 px-2">다음 구종</th>
                        <th className="py-1.5 px-2 text-right">비중 (n/N)</th>
                        <th className="py-1.5 px-2 text-right">헛스윙률</th>
                        <th className="py-1.5 px-2 text-right">평균 RV</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                      {cv.reg_follow_mix.map((f: any) => (
                        <tr key={f.pitch_type} className={f.pitch_type === p.pitch_type ? "bg-sky-500/15 font-bold" : ""}>
                          <td className="py-1.5 px-2 font-sans">{f.pitch_type}</td>
                          <td className="py-1.5 px-2 text-right">{f.pct}% ({f.n}/{f.den})</td>
                          <td className="py-1.5 px-2 text-right">{fmtRate(f.whiff)}</td>
                          <td className="py-1.5 px-2 text-right">{fmtNum(f.avg_rv, 4)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </ChartCard>
              </div>
            </div>
          )}

          {/* ============================================================== */}
          {/* MODE 4: BATTER PERSPECTIVE (TRAJECTORY + SELECTION PROB)       */}
          {/* ============================================================== */}
          {viewMode === "batter" && (
            <div className="space-y-3">
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
                <ChartCard
                  title={`타자 시점 구종 궤적 중첩 비교 (${bv.batter_bats === "L" ? "좌타석" : "우타석"})`}
                  subtitle="실측 타석 투구(실선) vs 당일 이전 평균(파선) vs 정규시즌 평균(점선) · PTS 9-계수"
                  filename="batter_traj_overlay"
                  className="lg:col-span-7"
                >
                  <TrajectoryOverlaySVG series={bv.trajectory_overlay} batterBats={bv.batter_bats} mode="batter" />
                </ChartCard>

                <ChartCard
                  title="예측 가능성 vs 투수 기대가치 (4사분면 & Surprise Index)"
                  subtitle="선택 확률은 과거 패턴 기반 모델 추정치(합=100%)이며 타자의 실제 생각이 아닙니다"
                  filename="batter_predictability_quad"
                  className="lg:col-span-5"
                >
                  <PredictabilityQuadChart
                    candidates={bv.candidates}
                    modelKey={mk}
                    surpriseIndex={bv.surprise_index}
                  />
                </ChartCard>
              </div>

              <ChartCard
                title="타석 내 투구 진행에 따른 다음 구종 선택 확률 변화 (100% 누적)"
                subtitle="매 투구의 관측 결과(볼카운트·직전 구종/결과)가 반영된 다음 시점의 예측 확률 추이"
                filename="batter_sel_prob_timeline"
              >
                <SelectionProbTimeline timeline={bv.selection_prob_timeline} />
              </ChartCard>
            </div>
          )}
        </>
      )}
    </div>
  );
};
