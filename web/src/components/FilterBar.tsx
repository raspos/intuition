import React, { useState } from "react";
import { Filter, RotateCcw, Link2, ChevronDown, ChevronUp, Check } from "lucide-react";
import { useLab } from "../context/FilterContext";
import { PITCH_ORDER, MODEL_CATEGORY_META, PITCH_RESULT_LABELS } from "../constants/pitches";

interface FilterBarProps {
  filteredCount?: number;
  totalLabel?: string;
}

export const FilterBar: React.FC<FilterBarProps> = ({ filteredCount, totalLabel }) => {
  const { filters, updateFilters, resetFilters, options, activeFilterCount } = useLab();
  const [expanded, setExpanded] = useState(false);
  const [copied, setCopied] = useState(false);

  const toggleArr = <T,>(arr: T[], val: T): T[] =>
    arr.includes(val) ? arr.filter((x) => x !== val) : [...arr, val];

  const copyShareUrl = () => {
    navigator.clipboard.writeText(window.location.href).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    });
  };

  return (
    <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-2.5 space-y-2">
      {/* Compact Primary Bar */}
      <div className="flex flex-wrap items-center gap-2 justify-between">
        <div className="flex flex-wrap items-center gap-1.5">
          {/* Dataset Switch */}
          <div className="flex items-center bg-slate-100 dark:bg-[#090d16] rounded p-0.5 border border-slate-200 dark:border-slate-800 text-[11px] font-mono">
            {(["KS2026", "REG2026", "ALL"] as const).map((ds) => (
              <button
                key={ds}
                onClick={() => updateFilters({ dataset: ds })}
                className={`px-2 py-0.5 rounded transition ${
                  filters.dataset === ds
                    ? "bg-sky-600 text-white font-semibold"
                    : "text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
                }`}
              >
                {ds === "KS2026" ? "KS 2026" : ds === "REG2026" ? "정규시즌" : "전체"}
              </button>
            ))}
          </div>

          {/* Series Game Quick Pills */}
          {filters.dataset !== "REG2026" && (
            <div className="flex items-center gap-0.5">
              {[1, 2, 3, 4, 5].map((g) => {
                const on = filters.series_games.includes(g);
                return (
                  <button
                    key={g}
                    onClick={() => updateFilters({ series_games: toggleArr(filters.series_games, g) })}
                    className={`px-2 py-1 text-[11px] font-mono rounded border transition ${
                      on
                        ? "bg-sky-500/20 border-sky-500 text-sky-400 font-bold"
                        : "bg-slate-50 dark:bg-[#141d2e] border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-400 hover:border-slate-400"
                    }`}
                  >
                    G{g}
                  </button>
                );
              })}
            </div>
          )}

          {/* Pitcher Select */}
          <select
            value={filters.pitcher_id}
            onChange={(e) => updateFilters({ pitcher_id: e.target.value })}
            className="h-7 px-2 text-xs rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200"
          >
            <option value="">투수 전체</option>
            {options?.pitchers.map((p) => (
              <option key={p.pitcher_id} value={p.pitcher_id}>
                {p.pitcher_name} ({p.fielding_team}·{p.pitcher_throws}·{p.ks_pitches}구)
              </option>
            ))}
          </select>

          {/* Batter Select */}
          <select
            value={filters.batter_id}
            onChange={(e) => updateFilters({ batter_id: e.target.value })}
            className="h-7 px-2 text-xs rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200"
          >
            <option value="">타자 전체</option>
            {options?.batters.map((b) => (
              <option key={b.batter_id} value={b.batter_id}>
                {b.batter_name} ({b.batting_team}·{b.batter_bats}·{b.ks_pitches}구)
              </option>
            ))}
          </select>

          {/* Catcher Select */}
          <select
            value={filters.catcher_id}
            onChange={(e) => updateFilters({ catcher_id: e.target.value })}
            className="h-7 px-2 text-xs rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200"
          >
            <option value="">포수 전체</option>
            {options?.catchers.map((c) => (
              <option key={c.catcher_id} value={c.catcher_id}>
                {c.catcher_name} ({c.fielding_team}·{c.ks_pitches}구)
              </option>
            ))}
          </select>

          {/* Expand Detailed Filters */}
          <button
            onClick={() => setExpanded((v) => !v)}
            className={`h-7 px-2.5 text-xs rounded border flex items-center gap-1 transition ${
              expanded || activeFilterCount > 0
                ? "bg-sky-500/15 border-sky-500/40 text-sky-500 dark:text-sky-400"
                : "bg-slate-50 dark:bg-[#141d2e] border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300"
            }`}
          >
            <Filter className="w-3.5 h-3.5" />
            <span>상세 필터</span>
            {activeFilterCount > 0 && (
              <span className="ml-0.5 px-1.5 py-0.2 rounded-full bg-sky-500 text-white text-[10px] font-mono">
                {activeFilterCount}
              </span>
            )}
            {expanded ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
          </button>
        </div>

        {/* Right Status & Actions */}
        <div className="flex items-center gap-2 text-xs">
          {filteredCount !== undefined && (
            <div className="px-2.5 py-1 rounded bg-slate-100 dark:bg-[#090d16] border border-slate-200 dark:border-slate-800 font-mono tabular-nums">
              <span className="text-slate-500 dark:text-slate-400 mr-1.5">{totalLabel || "조회"}:</span>
              <span className="font-bold text-sky-600 dark:text-sky-400">{filteredCount.toLocaleString()}</span>
              <span className="text-slate-500 ml-0.5">구</span>
            </div>
          )}
          <button
            onClick={copyShareUrl}
            title="현재 분석 조건 URL 복사 (재현용)"
            className="h-7 px-2 text-xs rounded border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 flex items-center gap-1"
          >
            {copied ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Link2 className="w-3.5 h-3.5" />}
            <span className="hidden sm:inline">{copied ? "URL 복사됨" : "조건 URL"}</span>
          </button>
          <button
            onClick={resetFilters}
            className="h-7 px-2 text-xs rounded border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:bg-rose-500/10 hover:text-rose-400 hover:border-rose-500/30 flex items-center gap-1"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>초기화</span>
          </button>
        </div>
      </div>

      {/* Expanded Multi-Dimensional Filter Grid */}
      {expanded && (
        <div className="pt-2.5 border-t border-slate-200 dark:border-[#1e2a40] grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          {/* Pitch Types */}
          <div className="space-y-1">
            <div className="text-[10px] font-mono uppercase text-slate-400">구종 (복수 선택)</div>
            <div className="flex flex-wrap gap-1">
              {PITCH_ORDER.map((pt) => {
                const on = filters.pitch_types.includes(pt);
                return (
                  <button
                    key={pt}
                    onClick={() => updateFilters({ pitch_types: toggleArr(filters.pitch_types, pt) })}
                    className={`px-2 py-0.5 rounded border text-[11px] ${
                      on
                        ? "bg-sky-600 border-sky-500 text-white font-semibold"
                        : "bg-slate-50 dark:bg-[#141d2e] border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300"
                    }`}
                  >
                    {pt}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Previous Pitch Type */}
          <div className="space-y-1">
            <div className="text-[10px] font-mono uppercase text-slate-400">직전 구종 (동일 타석)</div>
            <div className="flex flex-wrap gap-1">
              {PITCH_ORDER.map((pt) => {
                const on = filters.prev_pitch_types.includes(pt);
                return (
                  <button
                    key={pt}
                    onClick={() => updateFilters({ prev_pitch_types: toggleArr(filters.prev_pitch_types, pt) })}
                    className={`px-2 py-0.5 rounded border text-[11px] ${
                      on
                        ? "bg-amber-600 border-amber-500 text-white font-semibold"
                        : "bg-slate-50 dark:bg-[#141d2e] border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300"
                    }`}
                  >
                    {pt}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Count Before */}
          <div className="space-y-1">
            <div className="text-[10px] font-mono uppercase text-slate-400">투구 직전 볼카운트</div>
            <div className="flex flex-wrap gap-1">
              {(options?.counts || ["0-0", "0-1", "0-2", "1-0", "1-1", "1-2", "2-0", "2-1", "2-2", "3-0", "3-1", "3-2"]).map((c) => {
                const on = filters.counts.includes(c);
                return (
                  <button
                    key={c}
                    onClick={() => updateFilters({ counts: toggleArr(filters.counts, c) })}
                    className={`px-1.5 py-0.5 rounded border font-mono text-[11px] ${
                      on
                        ? "bg-sky-600 border-sky-500 text-white font-bold"
                        : "bg-slate-50 dark:bg-[#141d2e] border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300"
                    }`}
                  >
                    {c}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Situation: Base / Outs / Score / Inning */}
          <div className="space-y-1.5">
            <div className="text-[10px] font-mono uppercase text-slate-400">상황 (주자 · 아웃 · 점수차 · 이닝)</div>
            <div className="grid grid-cols-2 gap-1.5">
              <select
                value={filters.base_state_filter}
                onChange={(e) => updateFilters({ base_state_filter: e.target.value })}
                className="h-7 px-1.5 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700"
              >
                <option value="">주자 전체</option>
                <option value="BASES_EMPTY">주자 없음 (000)</option>
                <option value="ON_BASE">주자 있음</option>
                <option value="RISP">득점권 (2·3루)</option>
                <option value="111">만루 (111)</option>
              </select>
              <select
                value={filters.score_diff_filter}
                onChange={(e) => updateFilters({ score_diff_filter: e.target.value })}
                className="h-7 px-1.5 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700"
              >
                <option value="">점수차 전체</option>
                <option value="LEADING">투수팀 리드</option>
                <option value="TIED">동점</option>
                <option value="TRAILING">투수팀 열세</option>
                <option value="CLOSE">접전 (±2점)</option>
              </select>
              <select
                value={filters.outs.join(",")}
                onChange={(e) => updateFilters({ outs: e.target.value ? [parseInt(e.target.value, 10)] : [] })}
                className="h-7 px-1.5 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700"
              >
                <option value="">아웃 전체</option>
                <option value="0">0 아웃</option>
                <option value="1">1 아웃</option>
                <option value="2">2 아웃</option>
              </select>
              <select
                value={filters.innings.join(",")}
                onChange={(e) => updateFilters({ innings: e.target.value ? [parseInt(e.target.value, 10)] : [] })}
                className="h-7 px-1.5 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700"
              >
                <option value="">이닝 전체</option>
                {Array.from({ length: 12 }, (_, i) => i + 1).map((inn) => (
                  <option key={inn} value={inn}>{inn}회</option>
                ))}
              </select>
            </div>
          </div>

          {/* Handedness & Speed Range */}
          <div className="space-y-1.5">
            <div className="text-[10px] font-mono uppercase text-slate-400">좌우 유형 · 구속 범위(km/h)</div>
            <div className="grid grid-cols-2 gap-1.5">
              <select
                value={filters.pitcher_throws}
                onChange={(e) => updateFilters({ pitcher_throws: e.target.value })}
                className="h-7 px-1.5 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700"
              >
                <option value="">투수 좌우 전체</option>
                <option value="R">우투 (RHP)</option>
                <option value="L">좌투 (LHP)</option>
              </select>
              <select
                value={filters.batter_bats}
                onChange={(e) => updateFilters({ batter_bats: e.target.value })}
                className="h-7 px-1.5 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700"
              >
                <option value="">타자 좌우 전체</option>
                <option value="R">우타 (RHB)</option>
                <option value="L">좌타 (LHB)</option>
              </select>
              <input
                type="number"
                placeholder="최소 구속"
                value={filters.speed_min}
                onChange={(e) => updateFilters({ speed_min: e.target.value })}
                className="h-7 px-2 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700 font-mono"
              />
              <input
                type="number"
                placeholder="최대 구속"
                value={filters.speed_max}
                onChange={(e) => updateFilters({ speed_max: e.target.value })}
                className="h-7 px-2 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700 font-mono"
              />
            </div>
          </div>

          {/* Zone & Pitch Seq */}
          <div className="space-y-1.5">
            <div className="text-[10px] font-mono uppercase text-slate-400">투구 위치 · 투구 순번</div>
            <div className="grid grid-cols-2 gap-1.5">
              <select
                value={filters.zone_filter}
                onChange={(e) => updateFilters({ zone_filter: e.target.value })}
                className="h-7 px-1.5 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700"
              >
                <option value="">코스 전체</option>
                <option value="IN_ZONE">스트라이크존 안</option>
                <option value="OUT_ZONE">스트라이크존 밖</option>
                <option value="O_HIGH">존 밖 높음</option>
                <option value="O_LOW">존 밖 낮음</option>
                <option value="O_LEFT">존 밖 좌측(포수)</option>
                <option value="O_RIGHT">존 밖 우측(포수)</option>
                {["Z1", "Z2", "Z3", "Z4", "Z5", "Z6", "Z7", "Z8", "Z9"].map((z) => (
                  <option key={z} value={z}>존 셀 {z}</option>
                ))}
              </select>
              <select
                value={filters.pitch_seq_filter}
                onChange={(e) => updateFilters({ pitch_seq_filter: e.target.value })}
                className="h-7 px-1.5 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700"
              >
                <option value="">투구 순번 전체</option>
                <option value="FIRST">초구 (1구)</option>
                <option value="TWO_STRIKE">2스트라이크 상황</option>
                <option value="PUTAWAY">결정구 (2S 마지막구)</option>
                <option value="2">2구째</option>
                <option value="3">3구째</option>
                <option value="4+">4구 이상</option>
              </select>
            </div>
          </div>

          {/* Pitch Result & PA Outcome */}
          <div className="space-y-1.5">
            <div className="text-[10px] font-mono uppercase text-slate-400">투구 결과 · 타석 결과</div>
            <div className="grid grid-cols-2 gap-1.5">
              <select
                value={filters.pitch_results[0] || ""}
                onChange={(e) => updateFilters({ pitch_results: e.target.value ? [e.target.value] : [] })}
                className="h-7 px-1.5 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700"
              >
                <option value="">투구 결과 전체</option>
                {Object.entries(PITCH_RESULT_LABELS).map(([k, v]) => (
                  <option key={k} value={k}>{v.label}</option>
                ))}
              </select>
              <select
                value={filters.pa_outcomes[0] || ""}
                onChange={(e) => updateFilters({ pa_outcomes: e.target.value ? [e.target.value] : [] })}
                className="h-7 px-1.5 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700"
              >
                <option value="">타석 결과 전체</option>
                {["HR", "3B", "2B", "1B", "BB", "SO", "OUT", "GDP", "HBP", "ERR", "SF", "SH"].map((o) => (
                  <option key={o} value={o}>{o}</option>
                ))}
              </select>
            </div>
          </div>

          {/* Model Comparison Alignment */}
          <div className="space-y-1.5">
            <div className="text-[10px] font-mono uppercase text-slate-400">정량 모델 선택 분류 (KS)</div>
            <div className="grid grid-cols-2 gap-1.5">
              <select
                value={filters.model_key}
                onChange={(e) => updateFilters({ model_key: e.target.value as "a" | "b" | "c" })}
                className="h-7 px-1.5 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700"
              >
                <option value="a">Model A (정적)</option>
                <option value="b">Model B (상황)</option>
                <option value="c">Model C (적응형)</option>
              </select>
              <select
                value={filters.model_category}
                onChange={(e) => updateFilters({ model_category: e.target.value })}
                className="h-7 px-1.5 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700"
              >
                <option value="">분류 전체</option>
                {Object.entries(MODEL_CATEGORY_META).map(([k, v]) => (
                  <option key={k} value={k}>{v.short}</option>
                ))}
              </select>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
