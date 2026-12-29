import React, { useMemo, useRef, useState } from "react";
import { ArrowRight, ChevronDown, Download, FileText, PencilLine, Plus, Search, Trash2, Upload, X } from "lucide-react";
import { useLab } from "../context/FilterContext";
import { ResearchSummaryPage } from "./ResearchSummaryPage";
import { WalkForwardPanel } from "../components/WalkForwardPanel";

type Entry = { id: string; date: string; title: string; body: string };
type Post = Entry & { version?: string };
const key = "intuition_lab_summary_notes_v1";
const field = "min-w-0 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-600 dark:bg-slate-900";
const btn = "inline-flex items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-sm font-semibold transition hover:bg-slate-100 dark:hover:bg-slate-700";
const primary = "inline-flex items-center justify-center gap-1.5 rounded-lg bg-sky-700 px-4 py-2 text-sm font-bold text-white hover:bg-sky-800";
const muted = "text-sm text-slate-600 dark:text-slate-300";

// Frozen research summaries. Insert subsequent publications here, newest first within a day.
const published: Post[] = [
  { id: "v72", date: "2026-12-30", version: "v7.2", title: "최적화, 패턴, 통합 판단을 따로 비교하면?",
    body: "한국시리즈 1,592구에서 최적화 일치는 539구, 패턴 일치는 756구였습니다. 두 모델을 합치면 공통 302구는 한 번만 세어 DATA 993구, INTUITION 599구입니다. 100구당 실제 RV는 DATA +0.050점, INTUITION +0.082점이었습니다. 세 실험 모두 다섯 경기의 군집 95% 구간에 차이 0이 포함됐습니다." },
  { id: "v71", date: "2026-12-30", version: "v7.1", title: "두 모델이 함께 맞힌 302구의 성과",
    body: "중간 연구에서 공통 일치를 각 모델의 성과에 포함했습니다. 패턴만 맞힌 454구의 100구당 실제 RV는 +1.342점, 공통 일치까지 포함한 756구의 실제 RV는 +0.651점입니다. 7.0의 구성비와 분모가 다릅니다." },
  { id: "triad", date: "2026-12-30", version: "v7.0", title: "추천과 달랐던 1,053구 중 예측할 수 있었던 공은?",
    body: "한국시리즈 1,592구 중 539구는 모델 추천과 일치했습니다. 나머지 1,053구 중 454구는 패턴 모델이 1위로 예측했고, 599구는 두 모델의 1위와 모두 달랐습니다. 두 모델이 모두 맞힌 302구는 추천 일치에 한 번만 셌습니다.\n\n두 모델과 모두 다른 선택의 비중은 정규시즌 평가에서 39.67%, 한국시리즈에서 37.63%였습니다. 직관은 이 선택을 가리키는 연구 용어입니다. 다섯 경기에서 상황을 보정한 성과 차이의 95% 구간은 모두 0을 포함했습니다." },
  { id: "v7", date: "2026-12-29", version: "v7.0", title: "좋은 공과 좋은 볼배합은 어떻게 다를까?",
    body: "정규시즌 6~10월에 구종의 단독 가치와 앞선 공을 반영한 가치를 비교했습니다. 이어지는 한 공까지 예측한 M8의 오차는 다음 공의 기여를 0으로 둔 기준과 비슷했습니다.\n\n혼합 전략은 실제로 관측된 선택이 부족해 효과의 우열을 판단하기 어렵습니다. 기존 추천을 유지하고, 한국시리즈 25명 투수의 사례를 연구용으로 제공합니다." },
  { id: "v6policy", date: "2026-12-29", version: "v6.0 보충", title: "희소 구종 추천율이 0.27%로 낮아진 이유",
    body: "정규시즌 공통 131,406구에서 직전 월까지 사용률이 5% 미만인 구종의 추천 비중은 M5 기대 RV만 적용하면 15.05%, 구사 가능성 기준을 적용하면 4.53%였습니다. 오차 항까지 넣으면 4.60%, 여기에 표본 페널티만 더하면 0.96%, 선택 확률 페널티만 더하면 1.47%였습니다. 두 페널티를 모두 더하면 0.27%로 내려갔습니다.\n\n실제 구사율 2.53%는 비교용입니다. 추천을 이 비율에 맞추거나 구사율만으로 전략 효과를 판단하지 않았습니다." },
  { id: "v6", date: "2026-12-29", version: "v6.0", title: "경기 제약을 반영한 구종 추천과 검증",
    body: "정규시즌 공통 131,406구에서 상황 RV 예측 오차가 줄었습니다. M4에서 M5로 바꾼 추가 효과는 뚜렷하지 않았습니다.\n\n과거 사용률 5% 미만 구종의 실제 구사율은 2.53%였습니다. 기존 M1은 10.60%, M5 기대 RV만 쓰면 15.05%, 제약까지 적용하면 0.27%를 추천했습니다. 희소 구종을 지나치게 억제할 가능성이 남습니다.\n\nKS 1,592구 중 DATA는 390구에서 539구로 바뀌었습니다. 총 567구가 다른 집단으로 이동했고 949구에서 실제 구종이 1위 또는 합리적 대안에 포함됐습니다. 두 집단의 관측 성과 차이는 경기 단위 95% 구간에 0을 포함합니다." },
  { id: "v5", date: "2026-12-29", version: "v5.0", title: "정규시즌 월별 검증과 타자 관점의 정보 대결",
    body: "정규시즌과 한국시리즈의 일치율, 불확실 구간, 저빈도 구종 추천을 구분해 비교합니다. 타자 관점에서는 직전 볼배합이 다음 구종을 예상하는 데 얼마나 도움이 됐는지 살펴봅니다." },
  { id: "v4", date: "2026-12-29", version: "v4.0", title: "한국시리즈 DATA와 INTUITION · 미팅용 연구 요약",
    body: "기존 720경기 모델의 KS 1,592구를 분석한 자료입니다. 이분류의 DATA 390구와 INTUITION 1,202구를 기준으로 가설과 포수별 선택, 대표 사례를 검토합니다." },
];

function today() {
  const d = new Date();
  return [d.getFullYear(), String(d.getMonth()+1).padStart(2,"0"), String(d.getDate()).padStart(2,"0")].join("-");
}
function blank(): Entry { return { id: "", date: today(), title: "", body: "" }; }
function parseNotes(raw: string) {
  const rows: unknown = JSON.parse(raw);
  if (!Array.isArray(rows) || !rows.every(r => r && typeof r.id === "string" && /^note-[a-zA-Z0-9-]+$/.test(r.id)
    && typeof r.date === "string" && /^\d{4}-\d\d-\d\d$/.test(r.date) && !isNaN(Date.parse(r.date))
    && new Date(r.date).toISOString().slice(0,10) === r.date && typeof r.title === "string"
    && r.title.trim() && typeof r.body === "string" && r.body.trim())) throw new Error("invalid notes");
  return rows.map(({id,date,title,body}): Entry => ({id,date,title,body}));
}
function loadNotes() {
  try { return { notes: parseNotes(localStorage.getItem(key) ?? "[]"), unreadable: false }; }
  catch { return { notes: [] as Entry[], unreadable: true }; }
}

export function SummaryBoard() {
  const { setMenu } = useLab();
  const [initial] = useState(loadNotes);
  const [notes, setNotes] = useState(initial.notes);
  const [draft, edit] = useState<Entry | null>(null);
  const [open, expand] = useState("");
  const [query, search] = useState("");
  const [date, filter] = useState("");
  const [status, report] = useState("");
  const [remove, confirm] = useState("");
  const upload = useRef<HTMLInputElement>(null);
  const posts = useMemo<Post[]>(() => [...notes,...published].sort((a,b) => b.date.localeCompare(a.date)),[notes]);
  const days = Array.from(new Set(posts.map(p => p.date)));
  const visible = posts.filter(p => (!date || date === p.date) &&
    [p.title,p.body,p.version,p.date].join(" ").toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
  const grouped = new Map<string, Post[]>();
  for (const p of visible) {
    if (!grouped.has(p.date)) grouped.set(p.date,[]);
    grouped.get(p.date)!.push(p);
  }
  function persist(next: Entry[], message: string) {
    if (initial.unreadable) return false;
    try {
      localStorage.setItem(key,JSON.stringify(next));
      setNotes(next); report(message); confirm(""); return true;
    } catch { report("브라우저에 저장하지 못했습니다. 저장 공간과 사이트 권한을 확인해 주세요."); return false; }
  }
  function save(e: React.FormEvent) {
    e.preventDefault();
    if (!draft || !draft.title.trim() || !draft.body.trim() || !draft.date) {
      report("날짜, 제목과 본문을 모두 입력해 주세요."); return;
    }
    const saved = { ...draft,id:draft.id || "note-"+crypto.randomUUID(),title:draft.title.trim(),body:draft.body.trim() };
    if (persist([saved,...notes.filter(n => n.id!==saved.id)],"이 브라우저에 저장했습니다.")) {
      edit(null); search(""); filter(""); expand(saved.id);
    }
  }
  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(notes,null,2)], {type:"application/json"}));
    const a = document.createElement("a");
    a.href=url; a.download="intuition-summary-"+today()+".json"; a.click();
    window.setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  async function restore(file?: File) {
    if (!file) return;
    try {
      const ids = new Set(notes.map(n => n.id));
      const fresh = parseNotes(await file.text()).filter(n => {
        if (ids.has(n.id)) return false;
        ids.add(n.id); return true;
      });
      if (persist([...fresh,...notes], "기존 글을 유지하고 "+fresh.length+"건을 추가했습니다.")) {
        search(""); filter("");
      }
    } catch { report("읽을 수 없는 형식입니다. 이 게시판에서 내보낸 JSON 파일을 선택해 주세요."); }
    finally { if (upload.current) upload.current.value=""; }
  }
  return <div className="mx-auto max-w-6xl space-y-6">
    <header className="flex flex-wrap items-end justify-between gap-4">
      <div>
        <div className="text-xs font-bold tracking-widest text-sky-700 dark:text-sky-300">SUMMARY</div>
        <h1 className="mt-1 text-2xl font-black">연구 요약 게시판</h1>
        <p className={muted+" mt-1"}>공개 연구 {published.length}건 · 내 기록 {notes.length}건</p>
      </div>
      <button type="button" className={primary} disabled={initial.unreadable || !!draft}
        onClick={()=>{ edit(blank()); report(""); confirm(""); }}><Plus size={17}/>요약 쓰기</button>
    </header>
    {initial.unreadable && <p role="alert">기존 저장소를 읽을 수 없어 공개 글만 표시합니다. 브라우저의 사이트 저장 권한을 확인해 주세요.</p>}
    {status && <p role="status" className={muted}>{status}</p>}
    {draft && <form onSubmit={save} className="space-y-3 rounded-xl border border-sky-400/60 bg-white p-4 shadow-sm dark:bg-[#161f30]">
      <div className="flex items-center justify-between"><h2 className="font-bold">{draft.id?"요약 수정":"새 요약"}</h2>
        <button type="button" aria-label="작성 취소" className={btn} onClick={()=>edit(null)}><X size={16}/></button>
      </div>
      <div className="grid gap-3 sm:grid-cols-[12rem_minmax(0,1fr)]">
        <label className="grid gap-1 text-sm">기록일<input type="date" required className={field}
          value={draft.date} onChange={e=>edit({...draft,date:e.target.value})}/></label>
        <label className="grid gap-1 text-sm">제목<input required maxLength={180} autoFocus className={field}
          value={draft.title} onChange={e=>edit({...draft,title:e.target.value})}/></label>
      </div>
      <label className="grid gap-1 text-sm">본문<textarea className={field+" leading-relaxed"} rows={7} required
        value={draft.body} onChange={e=>edit({...draft,body:e.target.value})}/></label>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className={muted}>내 기록은 이 브라우저에만 저장되며 다른 방문자에게 공개되지 않습니다.</p>
        <button type="submit" className={primary}>내 기록 저장</button>
      </div>
    </form>}
    <div className="flex flex-wrap gap-2">
      <label className={field+" flex flex-1 items-center gap-2"}><Search size={16}/>
        <input aria-label="요약 검색" type="search" className="min-w-0 flex-1 bg-transparent outline-none" placeholder="제목, 본문, 버전 검색" value={query} onChange={e=>search(e.target.value)}/>
      </label>
      <select aria-label="날짜 선택" className={field} value={date} onChange={e=>filter(e.target.value)}>
        <option value="">모든 날짜</option>{days.map(d=><option key={d}>{d}</option>)}
      </select>
    </div>
    {visible.length===0 && <div className="py-10 text-center"><p>조건에 맞는 요약이 없습니다.</p>
      <button className={btn} onClick={()=>{ filter(""); search(""); }}>전체 보기</button></div>}
    {Array.from(grouped,([day,rows])=><section className="space-y-2" key={day}>
      <div className="flex items-center gap-3"><h2 className="font-bold tabular-nums"><time dateTime={day}>{day.split("-").join(". ")}</time></h2>
        <span className={muted}>{rows.length}건</span><div className="h-px flex-1 bg-slate-200 dark:bg-slate-700"/></div>
      <div className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white shadow-sm dark:divide-slate-700 dark:border-slate-700 dark:bg-[#161f30]">
        {rows.map(p=><article key={p.id} className="min-w-0">
          <button type="button" aria-expanded={open===p.id} onClick={()=>{ expand(open===p.id?"":p.id);confirm(""); }}
            className="flex w-full items-center gap-3 rounded-xl p-4 text-left hover:bg-sky-500/5 sm:gap-5 sm:p-5">
            <span className={"shrink-0 rounded-md px-2 py-1 text-xs font-bold "+(p.version?"bg-sky-100 text-sky-800 dark:bg-sky-500/15 dark:text-sky-300":"bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300")}>{p.version||"내 기록"}</span>
            <span className="min-w-0 flex-1"><span className="block break-words font-bold">{p.title}</span>
              {open!==p.id && <span className={muted+" mt-1 block truncate"}>{p.body.split("\n")[0]}</span>}
            </span><ChevronDown size={18} className={"shrink-0 transition "+(open===p.id?"rotate-180":"")}/>
          </button>
          {open===p.id && <div className="min-w-0 space-y-4 px-4 pb-5 sm:px-5">
            <div className="whitespace-pre-wrap break-words leading-relaxed">{p.body}</div>
            {p.id==="v7" && <button className={primary} onClick={()=>setMenu("strategy")}>볼배합 전략 열기 <ArrowRight size={16}/></button>}
            {(p.id==="v6" || p.id==="v6policy") && <button className={primary} onClick={()=>setMenu("decision")}>구종 추천 비교 열기 <ArrowRight size={16}/></button>}
            {p.id==="v5" && <><button className={primary} onClick={()=>setMenu("duel")}>정보 대결 열기 <ArrowRight size={16}/></button><WalkForwardPanel/></>}
            {p.id==="v4" && <ResearchSummaryPage/>}
            {!p.version && <div className="flex flex-wrap items-center gap-2">
              <button className={btn} disabled={!!draft} onClick={()=>{ edit(p); report(""); confirm(""); window.scrollTo(0,0); }}><PencilLine size={15}/>수정</button>
              {remove!==p.id ? <button className={btn} disabled={!!draft} onClick={()=>confirm(p.id)}><Trash2 size={15}/>삭제</button> :
                <><span className={muted}>이 기록을 삭제할까요?</span><button className={btn+" text-red-600 dark:text-red-300"}
                  onClick={()=>{ if (persist(notes.filter(n=>n.id!==p.id),"내 기록을 삭제했습니다.")) expand(""); }}>삭제 확인</button>
                  <button className={btn} onClick={()=>confirm("")}>취소</button></>}
            </div>}
          </div>}
        </article>)}
      </div>
    </section>)}
    <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 py-3 dark:border-slate-700">
      <span className={muted+" flex items-center gap-2"}><FileText size={16}/>내 기록은 이 브라우저에만 보관됩니다.</span>
      <div className="flex flex-wrap gap-2">
        <button className={btn} onClick={download} disabled={!notes.length}><Download size={15}/>내 기록 내보내기</button>
        <button className={btn} disabled={initial.unreadable || !!draft} onClick={()=>upload.current?.click()}><Upload size={15}/>가져오기</button>
        <input ref={upload} type="file" hidden accept=".json,application/json" onChange={e=>restore(e.target.files?.[0])}/>
      </div>
    </footer>
  </div>;
}
