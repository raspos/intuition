import React, { useEffect, useState } from "react";
import { Bookmark, Download, Eye, Trash2, Plus } from "lucide-react";
import { apiGet } from "../api/client";
import { SavedCaseEntry, useLab } from "../context/FilterContext";
import { getPitchColor } from "../constants/pitches";

const AUTO_CATS = [
  { key: "all", label: "전체 자동 추천 (64)" },
  { key: "div_good", label: "모델 불일치 · 호성과" },
  { key: "div_bad", label: "모델 불일치 · 실점/피안타" },
  { key: "aligned_bad", label: "모델 일치 · 결과 불리" },
  { key: "rare_pitch", label: "정규시즌 저사용률(<8%)" },
  { key: "low_prob_good", label: "저선택확률 · 호성과" },
  { key: "model_disagree", label: "A/B/C 추천 불일치" },
  { key: "stuff_shift", label: "당일 구속 변화" },
  { key: "catcher_sub", label: "포수 교체 직후" },
];

export const CasebookPage: React.FC = () => {
  const { savedCases, saveCaseEntry, removeCaseEntry, jumpToPerspective } = useLab();
  const [subTab, setSubTab] = useState<"rep12" | "auto" | "archive">("rep12");
  const [catFilter, setCatFilter] = useState("all");
  const [quadFilter, setQuadFilter] = useState("all");
  const [autoData, setAutoData] = useState<any[]>([]);
  const [rep12, setRep12] = useState<any>(null);
  const [editingId, setEditingId] = useState<string | null>(null);

  useEffect(() => {
    apiGet<any>("/api/casebook/auto")
      .then((res) => setAutoData(res.cases || []))
      .catch(console.error);
    apiGet<any>("/api/research/v4")
      .then((res) => setRep12(res?.representative_12_cases || null))
      .catch(console.error);
  }, []);

  const filteredAuto = catFilter === "all" ? autoData : autoData.filter((c) => c.category_key === catFilter);

  const addAutoToArchive = (c: any) => {
    const entry: SavedCaseEntry = {
      id: c.case_id,
      savedAt: new Date().toISOString(),
      raw_record_id: c.raw_record_id,
      series_game: c.series_game,
      inning: c.inning,
      top_bot: c.top_bot,
      pa_id: c.pa_id,
      pitcher_name: c.pitcher_name,
      batter_name: c.batter_name,
      catcher_name: c.catcher_name,
      count_before: c.count_before,
      pitch_type: c.pitch_type,
      speed_kmh: c.speed_kmh,
      pa_result_text: c.pa_result_text,
      tag: c.category_label,
      fact_note: `[FACT] ${c.series_game}차전 ${c.inning}${c.top_bot === "TOP" ? "초" : "말"} ${c.count_before} (주자 ${c.base_state}, ${c.outs_before}O) · P ${c.pitcher_name} / C ${c.catcher_name} vs B ${c.batter_name} → ${c.pitch_type} ${c.speed_kmh}km/h (${c.pitch_result_text}, 실제 RV ${c.pitch_rv})`,
      model_note: `[MODEL] 추천 A:${c.model_a_rec} / B:${c.model_b_rec} / C:${c.model_c_rec} (${c.model_c_category}) · 선택확률 ${c.selection_prob_pct}% (Surprise ${c.surprise_index}) · ${c.reason}`,
      interpretation_note: "",
      interview_questions: "",
      interview_evidence: "",
    };
    saveCaseEntry(entry);
    setSubTab("archive");
    setEditingId(entry.id);
  };

  const exportJson = () => {
    const payload = {
      exported_at: new Date().toISOString(),
      project: "INTUITION LAB 2.0 Casebook",
      count: savedCases.length,
      cases: savedCases,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "intuition_lab_casebook.json";
    a.click();
    URL.revokeObjectURL(a.href);
  };

  const exportCsv = () => {
    if (!savedCases.length) return;
    const cols: Array<keyof SavedCaseEntry> = [
      "id", "savedAt", "series_game", "inning", "top_bot", "pitcher_name", "batter_name", "catcher_name",
      "count_before", "pitch_type", "speed_kmh", "tag", "fact_note", "model_note",
      "interpretation_note", "interview_questions", "interview_evidence", "raw_record_id",
    ];
    const esc = (v: any) => {
      const s = v == null ? "" : String(v);
      return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const lines = [cols.join(","), ...savedCases.map((c) => cols.map((k) => esc(c[k])).join(","))];
    const blob = new Blob(["\ufeff" + lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "intuition_lab_casebook.csv";
    a.click();
    URL.revokeObjectURL(a.href);
  };

  const exportCardImage = (c: SavedCaseEntry) => {
    const canvas = document.createElement("canvas");
    canvas.width = 960;
    canvas.height = 540;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.fillStyle = "#0b1120";
    ctx.fillRect(0, 0, 960, 540);
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 3;
    ctx.strokeRect(16, 16, 928, 508);

    ctx.fillStyle = "#38bdf8";
    ctx.font = "bold 14px monospace";
    ctx.fillText(`INTUITION LAB 2.0 CASEBOOK · ${c.tag}`, 40, 54);

    ctx.fillStyle = "#ffffff";
    ctx.font = "bold 24px sans-serif";
    ctx.fillText(
      `${c.series_game}차전 ${c.inning}${c.top_bot === "TOP" ? "초" : "말"} · ${c.pitcher_name}/${c.catcher_name} vs ${c.batter_name} (${c.pitch_type} ${c.speed_kmh}km/h)`,
      40,
      92
    );

    const drawBlock = (label: string, color: string, text: string, y: number) => {
      ctx.fillStyle = color;
      ctx.font = "bold 13px monospace";
      ctx.fillText(label, 40, y);
      ctx.fillStyle = "#e2e8f0";
      ctx.font = "14px sans-serif";
      const chunks = (text || "(기록 없음)").match(/.{1,68}/g) || [""];
      chunks.slice(0, 2).forEach((ln, i) => ctx.fillText(ln, 40, y + 22 + i * 20));
    };

    drawBlock("FACT (실제 관측 데이터)", "#38bdf8", c.fact_note, 145);
    drawBlock("MODEL (통계 모델 추정치)", "#fbbf24", c.model_note, 235);
    drawBlock("INTERPRETATION (연구자 가설 및 해석)", "#c084fc", c.interpretation_note, 325);
    drawBlock("INTERVIEW / EVIDENCE (인터뷰 질문 · 근거 자료)", "#34d399", `${c.interview_questions} ${c.interview_evidence}`.trim(), 415);

    const a = document.createElement("a");
    a.download = `casebook_${c.series_game}G_${c.pitcher_name}_${c.batter_name}.png`;
    a.href = canvas.toDataURL("image/png");
    a.click();
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <div className="text-xs font-mono uppercase tracking-widest text-indigo-400 font-bold">
            04 · CASEBOOK — 대표 사례 12선 & 연구 사례 아카이브
          </div>
          <h1 className="text-xl font-black tracking-tight text-slate-900 dark:text-white">
            FACT · MODEL · INTERPRETATION 연구 사례 보관함
          </h1>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex items-center bg-slate-100 dark:bg-[#161f30] p-1 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-mono">
            <button
              onClick={() => setSubTab("rep12")}
              className={`px-3 py-1 rounded ${subTab === "rep12" ? "bg-indigo-600 text-white font-bold" : "text-slate-400"}`}
            >
              대표 사례 12선
            </button>
            <button
              onClick={() => setSubTab("auto")}
              className={`px-3 py-1 rounded ${subTab === "auto" ? "bg-sky-600 text-white font-bold" : "text-slate-400"}`}
            >
              자동 후보 ({autoData.length})
            </button>
            <button
              onClick={() => setSubTab("archive")}
              className={`px-3 py-1 rounded ${subTab === "archive" ? "bg-amber-600 text-white font-bold" : "text-slate-400"}`}
            >
              내 보관함 ({savedCases.length})
            </button>
          </div>
          {savedCases.length > 0 && (
            <>
              <button onClick={exportCsv} className="h-8 px-2.5 rounded bg-emerald-600 text-white text-xs font-semibold flex items-center gap-1">
                <Download className="w-3.5 h-3.5" /> CSV
              </button>
              <button onClick={exportJson} className="h-8 px-2.5 rounded border border-slate-300 dark:border-slate-700 text-xs font-mono flex items-center gap-1">
                <Download className="w-3.5 h-3.5" /> JSON
              </button>
            </>
          )}
        </div>
      </div>

      {/* REPRESENTATIVE 12 CASES (4 Quadrants x 3) */}
      {subTab === "rep12" && rep12 && (
        <div className="space-y-3">
          <div className="p-3 rounded-lg bg-slate-50 dark:bg-[#161f30] border border-slate-200 dark:border-[#27354d] text-xs text-slate-300 leading-relaxed">
            <strong className="text-sky-400">선정 기준 공개:</strong> {rep12.selection_criteria}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {[
              ["all", "전체 12선"],
              ["data_good", "DATA · 호성과 (3)"],
              ["data_bad", "DATA · 불리 (3)"],
              ["intuition_good", "INTUITION · 호성과 (3)"],
              ["intuition_bad", "INTUITION · 불리 (3)"],
            ].map(([k, lbl]) => (
              <button
                key={k}
                onClick={() => setQuadFilter(k)}
                className={`px-3 py-1.5 rounded-lg border text-xs font-bold transition ${
                  quadFilter === k
                    ? "bg-indigo-600 border-indigo-500 text-white"
                    : "bg-white dark:bg-[#161f30] border-slate-200 dark:border-slate-700 text-slate-400"
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
            {(rep12.cases || [])
              .filter((c: any) => quadFilter === "all" || c.quadrant_key === quadFilter)
              .map((c: any) => {
                const isData = c.quadrant_key.startsWith("data");
                const isGood = c.quadrant_key.endsWith("good");
                return (
                  <div key={c.case_id} className="p-4 rounded-xl bg-white dark:bg-[#161f30] border border-slate-200 dark:border-[#27354d] space-y-2.5 text-sm">
                    <div className="flex items-center justify-between gap-2">
                      <span className={`px-2 py-0.5 rounded text-xs font-mono font-bold ${isData ? "bg-emerald-500/20 text-emerald-300" : "bg-sky-500/20 text-sky-300"}`}>
                        사례 #{c.case_no} · {c.quadrant_label}
                      </span>
                      <span className="text-xs font-mono text-slate-400">
                        {c.series_game}차전 {c.inning_str} · {c.score_str}
                      </span>
                    </div>
                    <div className="font-bold text-base text-slate-900 dark:text-white">
                      P {c.pitcher_name}({c.pitcher_throws}) / C {c.catcher_name} vs B {c.batter_name}({c.batter_bats})
                    </div>
                    <div className="text-xs font-mono text-slate-400">{c.situation_str} · {c.pa_result_text}</div>
                    <div className="p-2.5 rounded-lg bg-slate-50 dark:bg-[#1c273b] font-mono text-xs space-y-1">
                      <div>
                        실제: <strong className="text-white">{c.actual_pitch} {c.speed_kmh}km/h</strong> ({c.pitch_result_text}) ·{" "}
                        <span className={isGood ? "text-emerald-400 font-bold" : "text-rose-400 font-bold"}>RV {c.actual_rv > 0 ? "+" : ""}{c.actual_rv}</span>
                      </div>
                      <div>
                        모델: 1순위 <strong className="text-emerald-400">{c.model_rec_pitch}</strong> · 실제 {c.actual_rank}/{c.n_candidates}위 (ΔRV +{c.rv_gap}, SE ±{c.se_diff}, n_eff={c.n_eff})
                      </div>
                      <div>
                        3관점: 선택확률 {c.selection_prob_pct}% (S={c.surprise_index}) · 포수변화(P1→P3) {c.p1_prob_pct}%→{c.p3_prob_pct}% ({c.catcher_shift_pp > 0 ? "+" : ""}{c.catcher_shift_pp}%p)
                      </div>
                      <div className="text-slate-400 truncate" title={c.pa_sequence}>
                        타석 시퀀스: {c.pa_sequence}
                      </div>
                    </div>
                    <div className="space-y-1 text-xs text-slate-300">
                      <div className="font-bold text-amber-300">후속 인터뷰 질문</div>
                      <p>1. {c.interview_questions?.[0]}</p>
                      <p>2. {c.interview_questions?.[1]}</p>
                    </div>
                    <div className="flex items-center gap-2 pt-1">
                      <button
                        onClick={() => jumpToPerspective(c.raw_record_id)}
                        className="flex-1 h-8 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-xs font-bold flex items-center justify-center gap-1"
                      >
                        <Eye className="w-3.5 h-3.5" /> 3관점 분석 열기
                      </button>
                    </div>
                  </div>
                );
              })}
          </div>
        </div>
      )}

      {/* AUTO RECOMMENDED CANDIDATES */}
      {subTab === "auto" && (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-1.5">
            {AUTO_CATS.map((cat) => (
              <button
                key={cat.key}
                onClick={() => setCatFilter(cat.key)}
                className={`px-2.5 py-1 rounded-md border text-xs transition ${
                  catFilter === cat.key
                    ? "bg-indigo-600 border-indigo-500 text-white font-bold"
                    : "bg-white dark:bg-[#0f1623] border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-300"
                }`}
              >
                {cat.label}
              </button>
            ))}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {filteredAuto.map((c) => {
              const already = savedCases.some((s) => s.raw_record_id === c.raw_record_id);
              return (
                <div
                  key={c.case_id}
                  className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-3 flex flex-col justify-between gap-2 text-xs"
                >
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-400 font-bold text-xs">
                        {c.category_label}
                      </span>
                      <span className="font-mono text-xs text-slate-400">
                        {c.series_game}차전 {c.inning}{c.top_bot === "TOP" ? "초" : "말"} · {c.count_before}
                      </span>
                    </div>
                    <div className="font-bold text-sm text-slate-900 dark:text-white flex items-center justify-between">
                      <span>{c.pitcher_name} / {c.catcher_name} vs {c.batter_name}</span>
                      <span className="inline-flex items-center gap-1 text-xs font-mono">
                        <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: getPitchColor(c.pitch_type) }} />
                        {c.pitch_type} {c.speed_kmh}
                      </span>
                    </div>
                    <div className="text-sm text-slate-600 dark:text-slate-300 leading-relaxed">{c.reason}</div>
                    <div className="text-xs font-mono text-slate-400 flex justify-between pt-1 border-t border-slate-100 dark:border-slate-800">
                      <span>A:{c.model_a_rec} B:{c.model_b_rec} C:{c.model_c_rec}</span>
                      <span>확률 {c.selection_prob_pct}% · S:{c.surprise_index}</span>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 pt-1">
                    <button
                      onClick={() => jumpToPerspective(c.raw_record_id)}
                      className="flex-1 h-8 rounded bg-sky-600 hover:bg-sky-500 text-white font-semibold flex items-center justify-center gap-1 text-sm"
                    >
                      <Eye className="w-3.5 h-3.5" /> 3관점 분석 열기
                    </button>
                    <button
                      onClick={() => addAutoToArchive(c)}
                      className={`h-8 px-2.5 rounded border text-sm font-semibold flex items-center gap-1 ${
                        already
                          ? "border-amber-500/40 bg-amber-500/15 text-amber-400"
                          : "border-slate-300 dark:border-slate-700 hover:border-amber-400"
                      }`}
                    >
                      {already ? <Bookmark className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
                      {already ? "편집" : "보관함 저장"}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* SAVED RESEARCH ARCHIVE (FACT / MODEL / INTERPRETATION) */}
      {subTab === "archive" && (
        <div className="space-y-3">
          {savedCases.length === 0 ? (
            <div className="bg-white dark:bg-[#0f1623] border border-dashed border-slate-300 dark:border-slate-700 rounded-lg p-10 text-center text-xs text-slate-400">
              아직 저장된 연구 사례가 없습니다. <strong>자동 후보 추천</strong> 또는 <strong>09. PERSPECTIVE</strong>에서 관심 있는 투구를 저장해보세요.
            </div>
          ) : (
            savedCases.map((c) => {
              const isEdit = editingId === c.id;
              return (
                <div key={c.id} className="bg-white dark:bg-[#0f1623] border border-slate-200 dark:border-[#1e2a40] rounded-lg p-4 space-y-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 dark:border-slate-800 pb-2">
                    <div className="flex items-center gap-2">
                      <span className="px-2 py-0.5 rounded bg-amber-500/15 text-amber-400 font-bold text-xs">{c.tag}</span>
                      <span className="font-black text-sm">
                        {c.series_game}차전 {c.inning}{c.top_bot === "TOP" ? "초" : "말"} · {c.pitcher_name}/{c.catcher_name} vs {c.batter_name} ({c.pitch_type} {c.speed_kmh}km/h)
                      </span>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <button onClick={() => jumpToPerspective(c.raw_record_id)} className="h-8 px-2.5 rounded bg-sky-600 text-white font-semibold flex items-center gap-1 text-sm">
                        <Eye className="w-3.5 h-3.5" /> 3관점 열기
                      </button>
                      <button onClick={() => exportCardImage(c)} className="h-8 px-2 rounded border border-slate-300 dark:border-slate-700 text-sm flex items-center gap-1">
                        <Download className="w-3 h-3" /> 이미지(PNG)
                      </button>
                      <button onClick={() => setEditingId(isEdit ? null : c.id)} className="h-8 px-2.5 rounded border border-slate-300 dark:border-slate-700 text-sm">
                        {isEdit ? "완료" : "메모 편집"}
                      </button>
                      <button onClick={() => removeCaseEntry(c.id)} className="h-8 px-2 rounded border border-rose-500/30 text-rose-400 hover:bg-rose-500/10">
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>

                  {/* Three Epistemic Layers: FACT / MODEL / INTERPRETATION */}
                  <div className="grid grid-cols-1 lg:grid-cols-3 gap-2.5">
                    <div className="p-2.5 rounded bg-sky-500/5 border border-sky-500/30 space-y-1">
                      <div className="text-xs font-mono font-bold text-sky-400">FACT · 실제 관측된 데이터</div>
                      {isEdit ? (
                        <textarea
                          value={c.fact_note}
                          onChange={(e) => saveCaseEntry({ ...c, fact_note: e.target.value })}
                          rows={3}
                          className="w-full p-1.5 rounded bg-slate-900 border border-slate-700 text-xs"
                        />
                      ) : (
                        <p className="text-slate-700 dark:text-slate-200 leading-relaxed">{c.fact_note || "—"}</p>
                      )}
                    </div>

                    <div className="p-2.5 rounded bg-amber-500/5 border border-amber-500/30 space-y-1">
                      <div className="text-xs font-mono font-bold text-amber-400">MODEL · 통계 모델의 추정치</div>
                      {isEdit ? (
                        <textarea
                          value={c.model_note}
                          onChange={(e) => saveCaseEntry({ ...c, model_note: e.target.value })}
                          rows={3}
                          className="w-full p-1.5 rounded bg-slate-900 border border-slate-700 text-xs"
                        />
                      ) : (
                        <p className="text-slate-700 dark:text-slate-200 leading-relaxed">{c.model_note || "—"}</p>
                      )}
                    </div>

                    <div className="p-2.5 rounded bg-purple-500/5 border border-purple-500/30 space-y-1">
                      <div className="text-xs font-mono font-bold text-purple-400">INTERPRETATION · 연구자 가설 및 해석</div>
                      {isEdit ? (
                        <textarea
                          value={c.interpretation_note}
                          onChange={(e) => saveCaseEntry({ ...c, interpretation_note: e.target.value })}
                          placeholder="관측되지 않은 의도는 단정하지 말고 검증할 가설 형태로 기록..."
                          rows={3}
                          className="w-full p-1.5 rounded bg-slate-900 border border-slate-700 text-xs"
                        />
                      ) : (
                        <p className="text-slate-600 dark:text-slate-300 leading-relaxed">{c.interpretation_note || "(가설 미작성 — 메모 편집 클릭)"}</p>
                      )}
                    </div>
                  </div>

                  {/* Interview Questions & Actual Evidence */}
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-2.5">
                    <div className="p-2.5 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-800 space-y-1">
                      <div className="text-xs font-mono font-bold text-slate-400">인터뷰 질문 (후속 취재용)</div>
                      {isEdit ? (
                        <textarea
                          value={c.interview_questions}
                          onChange={(e) => saveCaseEntry({ ...c, interview_questions: e.target.value })}
                          placeholder="예: 이 카운트에서 정규시즌 사용률이 낮은 구종을 선택한 현장 배경은?"
                          rows={2}
                          className="w-full p-1.5 rounded bg-slate-900 border border-slate-700 text-xs"
                        />
                      ) : (
                        <p className="text-slate-600 dark:text-slate-300">{c.interview_questions || "—"}</p>
                      )}
                    </div>
                    <div className="p-2.5 rounded bg-slate-50 dark:bg-[#141d2e] border border-slate-200 dark:border-slate-800 space-y-1">
                      <div className="text-xs font-mono font-bold text-emerald-400">실제 선수 인터뷰 · 근거 자료</div>
                      {isEdit ? (
                        <textarea
                          value={c.interview_evidence}
                          onChange={(e) => saveCaseEntry({ ...c, interview_evidence: e.target.value })}
                          placeholder="인터뷰 인용, 기사 URL, 영상 타임스탬프 등..."
                          rows={2}
                          className="w-full p-1.5 rounded bg-slate-900 border border-slate-700 text-xs"
                        />
                      ) : (
                        <p className="text-slate-600 dark:text-slate-300">{c.interview_evidence || "—"}</p>
                      )}
                    </div>
                  </div>
                </div>
              );
            })
          )}
        </div>
      )}
    </div>
  );
};
