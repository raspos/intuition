import React, { useEffect, useState } from "react";
import { Download, Search, ChevronLeft, ChevronRight, Columns } from "lucide-react";
import { apiGet, downloadFilteredCsv, filtersToQueryParams } from "../api/client";
import { useLab } from "../context/FilterContext";
import { FilterBar } from "../components/FilterBar";
import { fmtNum, getPitchColor, MODEL_CATEGORY_META } from "../constants/pitches";

const ALL_COLUMNS = [
  { key: "dataset", label: "구분" },
  { key: "game_date", label: "날짜" },
  { key: "series_game", label: "차전" },
  { key: "game_pitch_seq", label: "투구#" },
  { key: "inning", label: "이닝" },
  { key: "pitcher_name", label: "투수" },
  { key: "batter_name", label: "타자" },
  { key: "catcher_name", label: "포수" },
  { key: "count_before", label: "카운트" },
  { key: "base_state", label: "주자" },
  { key: "outs_before", label: "아웃" },
  { key: "pitch_type", label: "구종" },
  { key: "same_pa_prev_pitch_type", label: "직전구종" },
  { key: "speed_kmh", label: "구속" },
  { key: "plate_x_ft", label: "X(ft)" },
  { key: "plate_z_ft", label: "Z(ft)" },
  { key: "pfx_x_cm", label: "H무브(cm)" },
  { key: "pfx_z_cm", label: "V무브(cm)" },
  { key: "pitch_result", label: "결과" },
  { key: "pa_result_text", label: "타석결과" },
  { key: "pitch_rv", label: "투구RV" },
  { key: "model_c_rec_type", label: "모델C추천" },
  { key: "model_c_category", label: "모델C분류" },
];

export const DataPage: React.FC = () => {
  const { filters, updateFilters, jumpToGamePitch } = useLab();
  const [subTab, setSubTab] = useState<"pitches" | "pas" | "games" | "players" | "docs">("pitches");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [sortBy, setSortBy] = useState("game_pitch_seq");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");
  const [visibleCols, setVisibleCols] = useState<string[]>([
    "dataset", "game_date", "game_pitch_seq", "inning", "pitcher_name", "batter_name", "catcher_name",
    "count_before", "base_state", "pitch_type", "same_pa_prev_pitch_type", "speed_kmh",
    "plate_x_ft", "plate_z_ft", "pitch_result", "pa_result_text", "model_c_rec_type", "model_c_category",
  ]);
  const [showColPicker, setShowColPicker] = useState(false);

  const [pitchRes, setPitchRes] = useState<any>(null);
  const [metaBundle, setMetaBundle] = useState<any>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    setPage(1);
  }, [filters]);

  useEffect(() => {
    if (subTab !== "pitches") return;
    setLoading(true);
    const qs = filtersToQueryParams(filters, {
      page,
      page_size: pageSize,
      sort_by: sortBy,
      sort_dir: sortDir,
    });
    apiGet<any>("/api/pitches", qs)
      .then(setPitchRes)
      .catch(console.error)
      .finally(() => setLoading(false));
  }, [subTab, filters, page, pageSize, sortBy, sortDir]);

  useEffect(() => {
    if (subTab !== "pitches" && !metaBundle) {
      apiGet<any>("/api/data/meta").then(setMetaBundle).catch(console.error);
    }
  }, [subTab, metaBundle]);

  const handleSort = (col: string) => {
    if (sortBy === col) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(col);
      setSortDir("asc");
    }
  };

  const handleDownloadCsv = () => {
    downloadFilteredCsv(filters);
  };

  const toggleCol = (key: string) => {
    setVisibleCols((prev) => (prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]));
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <div className="text-[10px] font-mono uppercase tracking-widest text-sky-500">08 · DATA</div>
          <h1 className="text-lg font-black tracking-tight text-slate-900 dark:text-white">
            원천 데이터 탐색 · 조건부 CSV 추출 · 데이터 사전 · 품질 검증
          </h1>
        </div>
        <div className="flex items-center gap-1 bg-slate-100 dark:bg-[#0f1623] p-1 rounded border border-slate-200 dark:border-slate-800 text-xs font-mono">
          {[
            ["pitches", "투구 데이터 (86,031)"],
            ["pas", "KS 타석 (413)"],
            ["games", "KS 경기 (5)"],
            ["players", "선수 매핑 (58)"],
            ["docs", "사전 · 결측 · 검증보고"],
          ].map(([id, lbl]) => (
            <button
              key={id}
              onClick={() => setSubTab(id as any)}
              className={`px-2.5 py-1 rounded transition ${
                subTab === id ? "bg-sky-600 text-white font-bold" : "text-slate-500 dark:text-slate-400 hover:text-white"
              }`}
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>

      {subTab === "pitches" && (
        <>
          <FilterBar filteredCount={pitchRes?.total} />

          {/* Search, Column Picker, CSV Export Toolbar */}
          <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="relative flex-1 min-w-[200px] max-w-md">
              <Search className="w-3.5 h-3.5 absolute left-2.5 top-2 text-slate-400" />
              <input
                type="text"
                value={filters.search}
                onChange={(e) => updateFilters({ search: e.target.value })}
                placeholder="투수 · 타자 · 포수 · 구종 · 타석결과 텍스트 검색..."
                className="w-full h-7 pl-8 pr-3 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700"
              />
            </div>

            <div className="flex items-center gap-2">
              <div className="relative">
                <button
                  onClick={() => setShowColPicker((v) => !v)}
                  className="h-7 px-2.5 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-[#141d2e] flex items-center gap-1"
                >
                  <Columns className="w-3.5 h-3.5" />
                  <span>열 선택 ({visibleCols.length})</span>
                </button>
                {showColPicker && (
                  <div className="absolute right-0 mt-1 z-30 w-56 max-h-72 overflow-y-auto bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-slate-700 rounded-lg shadow-xl p-2 grid grid-cols-2 gap-1 text-[11px]">
                    {ALL_COLUMNS.map((c) => (
                      <label key={c.key} className="flex items-center gap-1.5 cursor-pointer py-0.5">
                        <input
                          type="checkbox"
                          checked={visibleCols.includes(c.key)}
                          onChange={() => toggleCol(c.key)}
                          className="accent-sky-500"
                        />
                        <span>{c.label}</span>
                      </label>
                    ))}
                  </div>
                )}
              </div>

              <select
                value={pageSize}
                onChange={(e) => setPageSize(Number(e.target.value))}
                className="h-7 px-2 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-700 font-mono"
              >
                {[50, 100, 200].map((ps) => (
                  <option key={ps} value={ps}>{ps}행/쪽</option>
                ))}
              </select>

              <button
                onClick={handleDownloadCsv}
                className="h-7 px-3 rounded bg-emerald-600 hover:bg-emerald-500 text-white font-semibold flex items-center gap-1.5"
              >
                <Download className="w-3.5 h-3.5" />
                <span>필터 결과 CSV 다운로드</span>
              </button>
            </div>
          </div>

          {/* Server-Side Paginated High-Density Table */}
          <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg overflow-hidden">
            <div className="overflow-x-auto max-h-[540px] overflow-y-auto">
              <table className="w-full text-left text-[11px] tabular-nums whitespace-nowrap">
                <thead className="sticky top-0 z-10 bg-slate-100 dark:bg-[#141d2e] border-b border-slate-200 dark:border-slate-800 text-[10px] font-mono text-slate-400">
                  <tr>
                    {ALL_COLUMNS.filter((c) => visibleCols.includes(c.key)).map((c) => (
                      <th
                        key={c.key}
                        onClick={() => handleSort(c.key)}
                        className="py-2 px-2 cursor-pointer hover:text-sky-400 select-none"
                      >
                        {c.label} {sortBy === c.key ? (sortDir === "asc" ? "▲" : "▼") : ""}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                  {loading && (
                    <tr>
                      <td colSpan={visibleCols.length} className="p-6 text-center text-slate-400 font-mono">
                        데이터 조회 중...
                      </td>
                    </tr>
                  )}
                  {!loading &&
                    (pitchRes?.rows || []).map((r: any) => (
                      <tr
                        key={r.raw_record_id}
                        onClick={() => r.dataset === "KS2026" && jumpToGamePitch(r.series_game, r.pa_id, r.raw_record_id)}
                        className={`${r.dataset === "KS2026" ? "cursor-pointer hover:bg-sky-500/10" : "hover:bg-slate-50 dark:hover:bg-slate-800/30"}`}
                      >
                        {ALL_COLUMNS.filter((c) => visibleCols.includes(c.key)).map((c) => {
                          const v = r[c.key];
                          if (c.key === "pitch_type") {
                            return (
                              <td key={c.key} className="py-1.5 px-2 font-semibold">
                                <span className="inline-flex items-center gap-1">
                                  <span className="w-2 h-2 rounded-full" style={{ backgroundColor: getPitchColor(v) }} />
                                  {v}
                                </span>
                              </td>
                            );
                          }
                          if (c.key === "model_c_category") {
                            return (
                              <td key={c.key} className="py-1.5 px-2">
                                {v ? (
                                  <span className={`px-1.5 py-0.5 rounded border text-[10px] ${MODEL_CATEGORY_META[v]?.badgeClass}`}>
                                    {MODEL_CATEGORY_META[v]?.short}
                                  </span>
                                ) : (
                                  <span className="text-slate-500">—</span>
                                )}
                              </td>
                            );
                          }
                          if (["plate_x_ft", "plate_z_ft", "pfx_x_cm", "pfx_z_cm"].includes(c.key)) {
                            return <td key={c.key} className="py-1.5 px-2 font-mono">{fmtNum(v, 2)}</td>;
                          }
                          if (c.key === "pitch_rv") {
                            return <td key={c.key} className="py-1.5 px-2 font-mono">{fmtNum(v, 4)}</td>;
                          }
                          return (
                            <td key={c.key} className="py-1.5 px-2 max-w-[200px] truncate font-mono">
                              {v ?? "—"}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>

            {/* Pagination Bar */}
            {pitchRes && (
              <div className="px-3 py-2 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between text-xs font-mono">
                <span className="text-slate-400">
                  총 {pitchRes.total.toLocaleString()}건 · 페이지 {pitchRes.page} / {pitchRes.total_pages}
                </span>
                <div className="flex items-center gap-1.5">
                  <button
                    disabled={page <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    className="px-2 py-1 rounded border border-slate-200 dark:border-slate-700 disabled:opacity-30 flex items-center gap-1"
                  >
                    <ChevronLeft className="w-3.5 h-3.5" /> 이전
                  </button>
                  <button
                    disabled={page >= pitchRes.total_pages}
                    onClick={() => setPage((p) => Math.min(pitchRes.total_pages, p + 1))}
                    className="px-2 py-1 rounded border border-slate-200 dark:border-slate-700 disabled:opacity-30 flex items-center gap-1"
                  >
                    다음 <ChevronRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            )}
          </div>
        </>
      )}

      {subTab === "pas" && metaBundle && (
        <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg overflow-hidden">
          <div className="px-3.5 py-2 border-b border-slate-200 dark:border-slate-800 text-xs font-bold">
            한국시리즈 타석(PA) 단위 레코드 (413건 · 0구 자동 고의4구 2건 포함)
          </div>
          <div className="overflow-x-auto max-h-[560px] overflow-y-auto">
            <table className="w-full text-left text-[11px] font-mono tabular-nums whitespace-nowrap">
              <thead className="sticky top-0 bg-slate-100 dark:bg-[#141d2e] border-b border-slate-200 dark:border-slate-800 text-[10px] text-slate-400">
                <tr>
                  <th className="py-1.5 px-2">차전</th>
                  <th className="py-1.5 px-2">PA ID</th>
                  <th className="py-1.5 px-2">이닝</th>
                  <th className="py-1.5 px-2">투수</th>
                  <th className="py-1.5 px-2">타자</th>
                  <th className="py-1.5 px-2">포수</th>
                  <th className="py-1.5 px-2 text-right">투구수</th>
                  <th className="py-1.5 px-2">비투구사건</th>
                  <th className="py-1.5 px-2">타석 최종 결과</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                {metaBundle.plate_appearances_ks.map((r: any) => (
                  <tr key={r.pa_id} className={r.is_no_pitch_event === "True" ? "bg-amber-500/10" : ""}>
                    <td className="py-1.5 px-2">{r.series_game}차전</td>
                    <td className="py-1.5 px-2 text-slate-400">{r.pa_id}</td>
                    <td className="py-1.5 px-2">{r.inning}{r.top_bot === "TOP" ? "초" : "말"}</td>
                    <td className="py-1.5 px-2 font-sans">{r.pitcher_name}</td>
                    <td className="py-1.5 px-2 font-sans font-bold">{r.batter_name}</td>
                    <td className="py-1.5 px-2 font-sans">{r.catcher_name}</td>
                    <td className="py-1.5 px-2 text-right">{r.pitch_count}</td>
                    <td className="py-1.5 px-2">{r.no_pitch_event_type || "—"}</td>
                    <td className="py-1.5 px-2 font-sans">{r.pa_result_text}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {subTab === "games" && metaBundle && (
        <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg overflow-hidden p-3">
          <table className="w-full text-left text-xs font-mono tabular-nums">
            <thead className="border-b border-slate-200 dark:border-slate-800 text-[10px] text-slate-400">
              <tr>
                <th className="py-2 px-2">차전</th>
                <th className="py-2 px-2">경기 ID</th>
                <th className="py-2 px-2">날짜/구장</th>
                <th className="py-2 px-2">매치업(스코어)</th>
                <th className="py-2 px-2 text-right">이닝</th>
                <th className="py-2 px-2 text-right">릴레이 투구</th>
                <th className="py-2 px-2 text-right">박스스코어 투구</th>
                <th className="py-2 px-2 text-right">차이</th>
                <th className="py-2 px-2 text-right">PA(비투구)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
              {metaBundle.games.map((g: any) => (
                <tr key={g.game_id}>
                  <td className="py-2 px-2 font-bold">{g.series_game}차전</td>
                  <td className="py-2 px-2 text-sky-400">{g.game_id}</td>
                  <td className="py-2 px-2 font-sans">{g.game_date} · {g.stadium}</td>
                  <td className="py-2 px-2 font-sans font-bold">{g.away_team} {g.away_score} - {g.home_score} {g.home_team}</td>
                  <td className="py-2 px-2 text-right">{g.innings}</td>
                  <td className="py-2 px-2 text-right">{g.relay_pitches}</td>
                  <td className="py-2 px-2 text-right">{g.boxscore_pitches}</td>
                  <td className="py-2 px-2 text-right text-emerald-400 font-bold">{g.pitch_count_diff}</td>
                  <td className="py-2 px-2 text-right">{g.pa_records} ({g.no_pitch_pa_events})</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {subTab === "players" && metaBundle && (
        <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg overflow-hidden">
          <div className="overflow-x-auto max-h-[560px] overflow-y-auto">
            <table className="w-full text-left text-[11px] font-mono tabular-nums whitespace-nowrap">
              <thead className="sticky top-0 bg-slate-100 dark:bg-[#141d2e] border-b border-slate-200 dark:border-slate-800 text-[10px] text-slate-400">
                <tr>
                  <th className="py-1.5 px-2">ID</th>
                  <th className="py-1.5 px-2">선수명</th>
                  <th className="py-1.5 px-2">팀</th>
                  <th className="py-1.5 px-2">역할</th>
                  <th className="py-1.5 px-2">투타</th>
                  <th className="py-1.5 px-2 text-right">KS 투구/상대/포구</th>
                  <th className="py-1.5 px-2 text-right">정규 투구/상대/포구</th>
                  <th className="py-1.5 px-2 text-center">E-WAR 매칭</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                {metaBundle.players.map((p: any) => (
                  <tr key={p.player_id}>
                    <td className="py-1.5 px-2 text-slate-400">{p.player_id}</td>
                    <td className="py-1.5 px-2 font-sans font-bold">{p.player_name}</td>
                    <td className="py-1.5 px-2">{p.team}</td>
                    <td className="py-1.5 px-2">{p.ks_roles}</td>
                    <td className="py-1.5 px-2 font-sans">{p.hit_type_raw}</td>
                    <td className="py-1.5 px-2 text-right">{p.ks_pitches_thrown} / {p.ks_pitches_seen} / {p.ks_pitches_caught}</td>
                    <td className="py-1.5 px-2 text-right text-sky-400">{p.reg2026_pitches_thrown} / {p.reg2026_pitches_seen} / {p.reg2026_pitches_caught}</td>
                    <td className="py-1.5 px-2 text-center text-emerald-400">{p.ewar_profile_matched === "True" ? "OK" : "NO"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {subTab === "docs" && metaBundle && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
          <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-4 space-y-3">
            <h3 className="text-xs font-bold uppercase font-mono text-sky-400">결측 현황 (Missingness Audit)</h3>
            <table className="w-full text-left text-[11px] font-mono">
              <thead className="border-b border-slate-200 dark:border-slate-800 text-slate-400">
                <tr>
                  <th className="py-1">컬럼</th>
                  <th className="py-1 text-right">KS 결측</th>
                  <th className="py-1 text-right">정규 결측</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                {metaBundle.missingness.map((m: any) => (
                  <tr key={m.column}>
                    <td className="py-1">{m.column}</td>
                    <td className="py-1 text-right">{m.ks_nulls} ({m.ks_null_pct}%)</td>
                    <td className="py-1 text-right text-slate-400">{m.reg_nulls} ({m.reg_null_pct}%)</td>
                  </tr>
                ))}
              </tbody>
            </table>

            <h3 className="text-xs font-bold uppercase font-mono text-sky-400 pt-2">데이터 사전 (data_dictionary.json)</h3>
            <pre className="text-[10px] font-mono bg-slate-100 dark:bg-[#090d16] p-3 rounded border border-slate-200 dark:border-slate-800 overflow-x-auto max-h-[340px]">
              {JSON.stringify(metaBundle.data_dictionary, null, 2)}
            </pre>
          </div>

          <div className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-4 space-y-3 max-h-[680px] overflow-y-auto">
            <h3 className="text-xs font-bold uppercase font-mono text-sky-400">원천 출처 및 품질 검증 보고서</h3>
            {Object.entries(metaBundle.docs || {}).map(([fn, txt]: any) => (
              <div key={fn} className="space-y-1">
                <div className="text-xs font-mono font-bold text-amber-400">{fn}</div>
                <pre className="text-[11px] whitespace-pre-wrap font-sans bg-slate-100 dark:bg-[#090d16] p-3 rounded border border-slate-200 dark:border-slate-800 leading-relaxed">
                  {txt}
                </pre>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
