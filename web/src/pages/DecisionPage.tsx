import React, { useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, RotateCcw, SlidersHorizontal } from "lucide-react";
import { apiGet } from "../api/client";
import { CollapsibleNote } from "../components/CollapsibleNote";
import { ComparisonView, type Comparison } from "./DecisionValidation";
import { bases, lead, PitchDetail, situation, type Pitch } from "./DecisionPitch";
import { btn, count, field, muted, pitchName, small } from "./DecisionUI";

type Result = { version: string; comparison: Comparison; notes: string[] };
type Game = { game: number; pitches: Pitch[] };
const games = [1, 2, 3, 4, 5];
const all = { game: "", pitcher: "", batter: "", catcher: "", count: "", runner: "", inning: "", outs: "", selection: "", rec: "" };
const runners: Record<string, [string, (p: Pitch) => boolean]> = {
  first: ["1루 포함", p => !!p.on_1b], risp: ["득점권", p => !!(p.on_2b || p.on_3b)],
  loaded: ["만루", p => !!(p.on_1b && p.on_2b && p.on_3b)], third: ["3루 포함", p => !!p.on_3b],
  late_close: ["후반 접전", p => p.inning >= 7 && Math.abs(p.score_diff_pitching_team) <= 2],
  empty: ["주자 없음", p => !p.on_1b && !p.on_2b && !p.on_3b],
  second: ["2루 포함", p => !!p.on_2b],
  first_only: ["1루 단독", p => !!(p.on_1b && !p.on_2b && !p.on_3b)],
  second_only: ["2루 단독", p => !!(!p.on_1b && p.on_2b && !p.on_3b)],
  third_only: ["3루 단독", p => !!(!p.on_1b && !p.on_2b && p.on_3b)],
  multiple: ["주자 2명 이상", p => [p.on_1b, p.on_2b, p.on_3b].filter(Boolean).length >= 2],
};
const criteria: Record<string, [string, (p: Pitch) => boolean]> = {
  change: ["추천 변경", p => !!lead(p) && p.legacy !== lead(p)?.code],
  same: ["추천 유지", p => p.legacy === lead(p)?.code],
  limited: ["M5 근거 제한", p => !!lead(p)?.limited],
  alternatives: ["다른 대안 있음", p => p.candidates.some(c => c.alt && !c.top5)],
  no_recommendation: ["추천 보류", p => !lead(p)],
};

function Select({ label, items, value, onChange }: {
  label: string; items: [string, string][]; value: string; onChange: (v: string) => void;
}) {
  return <label className={small + " block min-w-0 space-y-1"}>
    <span>{label}</span>
    <select className={field} value={value} onChange={e => onChange(e.currentTarget.value)}>
      <option value="">전체</option>
      {items.map(([val, name]) => <option key={val} value={val}>{name}</option>)}
    </select>
  </label>;
}

const distinct = (values: string[], fn = (s: string) => s) =>
  [...new Set(values.filter(Boolean))].sort((a, b) => a.localeCompare(b, "ko", { numeric: true }))
    .map(v => [v, fn(v)] as [string, string]);

function Explorer({ pitches, status, visible }: { pitches: Pitch[]; status: string; visible: boolean }) {
  const [f, set] = useState(all);
  const [expanded, toggleFilters] = useState(false);
  const [selected, choose] = useState("");
  const [saved, pin] = useState<Pitch | null>(null);
  const options = useMemo(() => ({
    pitcher: distinct(pitches.map(p => p.pitcher_name)), batter: distinct(pitches.map(p => p.batter_name)),
    catcher: distinct(pitches.map(p => p.catcher_name)), count: distinct(pitches.map(p => p.count_before)),
    inning: distinct(pitches.map(p => String(p.inning)), v => v + "회"),
    outs: distinct(pitches.map(p => String(p.outs_before)), v => v + "사"),
    rec: distinct(pitches.map(p => lead(p)?.code ?? ""), pitchName),
  }), [pitches]);
  const matches = useMemo(() => pitches.filter(p =>
    (!f.game || String(p.series_game) === f.game) &&
    (!f.pitcher || p.pitcher_name === f.pitcher) && (!f.batter || p.batter_name === f.batter) &&
    (!f.catcher || p.catcher_name === f.catcher) && (!f.count || p.count_before === f.count) &&
    (!f.inning || String(p.inning) === f.inning) && (!f.outs || String(p.outs_before) === f.outs) &&
    (!f.rec || lead(p)?.code === f.rec) && (!f.runner || runners[f.runner][1](p)) &&
    (!f.selection || criteria[f.selection][1](p))), [pitches, f]);
  const change = (patch: Partial<typeof all>) => { set({ ...f, ...patch }); choose(""); };
  const idx = Math.max(matches.findIndex(p => p.raw_record_id === selected), 0);
  const current = matches[idx];
  const control = (key: keyof typeof f, label: string, items: [string, string][]) =>
    <Select label={label} items={items} value={f[key]} onChange={v => change({ [key]: v })}/>;
  if (!visible) return null;
  const activeFilters = Object.values(f).filter(Boolean).length - Number(!!f.game);
  return <div className="space-y-5">
    <section aria-label="투구 탐색 조건" className="space-y-3">
      <div className="score-controls">
        <label className="shrink-0 rounded-lg border border-slate-200 bg-white px-2 text-sm dark:border-slate-700 dark:bg-slate-800">
          <span className="sr-only">차전 선택</span>
          <select value={f.game} onChange={e=>change({game:e.target.value})}>
            <option value="">전체 경기</option>{games.map(g=><option value={g} key={g}>{g}차전</option>)}
          </select>
        </label>
        {current && <div className="score-jump">
          <button className={btn} aria-label="이전 투구" disabled={!idx} onClick={()=>choose(matches[idx-1].raw_record_id)}><ChevronLeft size={17}/></button>
        <label className="min-w-0 flex-1">
          <span className="sr-only">투구 선택</span>
          <select className="text-sm" value={current.raw_record_id} onChange={e => choose(e.currentTarget.value)}>
            {matches.map((p, i) => <option key={p.raw_record_id} value={p.raw_record_id}>
              {i+1}. {situation(p)} · {p.pitcher_name} → {p.batter_name} · {p.count_before} · {bases(p)}
            </option>)}
          </select>
        </label>
          <span className={muted+" whitespace-nowrap tabular-nums"}>{count(idx+1)} / {count(matches.length)}</span>
          <button className={btn} aria-label="다음 투구" disabled={idx===matches.length-1} onClick={()=>choose(matches[idx+1].raw_record_id)}><ChevronRight size={17}/></button>
        </div>}
        <button type="button" className={btn+" ml-auto"} onClick={()=>toggleFilters(!expanded)} aria-expanded={expanded}>
          <SlidersHorizontal size={16}/>상세 필터 {activeFilters>0 ? activeFilters : ""}
        </button>
        {(activeFilters>0 || !!f.game) && <button className={btn} aria-label="조건 초기화" onClick={()=>change(all)}><RotateCcw size={16}/></button>}
      </div>
      {expanded && <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-700 dark:bg-[#161f30]">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-5">
        {control("pitcher", "투수", options.pitcher)}
        {control("catcher", "포수", options.catcher)}
        {control("batter", "타자", options.batter)}
        {control("runner", "주자 · 후반 접전", Object.entries(runners).map(([k, [label]]) => [k, label]))}
        {control("selection", "추천 비교", Object.entries(criteria).map(([k, [label]]) => [k, label]))}
      </div>
      <div>
        <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
          {control("inning", "이닝", options.inning)}
          {control("outs", "아웃", options.outs)}
          {control("count", "카운트", options.count)}
          {control("rec", "M5 추천 구종", options.rec)}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className={small}>집중 사례</span>
        {["페덱", "우규민", "원태인", "고영표"].map(pitcher => <button type="button" key={pitcher}
          onClick={() => change({ pitcher: f.pitcher === pitcher ? "" : pitcher })}
          aria-pressed={f.pitcher === pitcher} className={f.pitcher === pitcher ? "rounded bg-[#2458ed] px-2 py-1 text-sm font-semibold text-white" : "rounded bg-slate-100 px-2 py-1 text-sm font-semibold hover:underline dark:bg-slate-800"}>
          {pitcher}
        </button>)}
        <span className={small}>후반 접전 · 7회 이후 2점 차 이내</span>
      </div>
      </div>}
      {!current && <p className={muted}>{status || "조건에 맞는 투구가 없습니다. 탐색 조건을 바꿔 보세요."}</p>}
      {current && status && <p className={muted} role="status">{status}</p>}
    </section>
    {current && <PitchDetail p={current} saved={saved} pin={pin}/>}
  </div>;
}

export function DecisionPage() {
  const [tab, select] = useState(0);
  const [result, setResult] = useState<Result | null>(null);
  const [loaded, setLoaded] = useState<Record<number, Pitch[]>>({});
  const [errors, setErrors] = useState<string[]>([]);
  const [attempt, retry] = useState(0);
  useEffect(() => {
    let active = true;
    setErrors([]);
    const failed = (label: string) => { if (active) setErrors(prev => [...prev, label]); };
    apiGet<Result>("/api/research/v6").then(r => {
      if (!r?.comparison) throw Error("summary");
      if (active) setResult(r);
    }).catch(() => failed("검증 요약"));
    for (const game of games) {
      apiGet<Game>("/api/research/v6/game/" + game).then(r => {
        if (!r?.pitches?.length) throw Error("pitches");
        if (active) setLoaded(prev => ({ ...prev, [game]: r.pitches }));
      }).catch(() => failed(game + "차전"));
    }
    return () => { active = false; };
  }, [attempt]);
  const pitches = useMemo(() => games.flatMap(g => loaded[g] ?? []), [loaded]);
  const gameCount = Object.keys(loaded).length;
  const progress = gameCount === games.length ? "" : errors.length ? "일부 자료만 표시" : `경기 자료 불러오는 중 · ${gameCount}/5`;
  return <div className="decision-canvas space-y-5">
    <header className="flex flex-wrap items-end justify-between gap-3">
      <div>
        <div className="text-xs font-extrabold tracking-[0.16em] text-[#2458ed] dark:text-blue-300">KOREAN SERIES &nbsp; / &nbsp; 2026</div>
        <h1 className="mt-2 text-[1.7rem] font-extrabold leading-tight tracking-tight sm:text-[2rem]">볼배합 의사결정</h1>
      </div>
      <div className={muted+" flex items-center gap-2 font-semibold"}>
        <span>삼성 vs KT</span><span className="opacity-40">/</span>
        <span>{count(pitches.length)}구</span><span className="rounded-md bg-blue-100 px-2 py-1 font-mono text-xs font-bold text-blue-800 dark:bg-blue-500/20 dark:text-blue-200">v{result?.version||"6.0"}</span>
      </div>
    </header>
    <div className="score-tabs" role="group" aria-label="연구 화면">
      {["투구별 비교", "M1~M5 검증", "분류 변화와 성과"].map((label,i)=>
        <button key={label} type="button" aria-pressed={tab===i} onClick={()=>select(i)}>{label}</button>)}
    </div>
    {errors.length > 0 && <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg bg-amber-500/10 p-3 text-sm">
      {errors.join(", ")} 자료를 불러올 수 없습니다. <button type="button" className={btn} onClick={() => retry(v => v+1)}>다시 시도</button>
    </div>}
    <Explorer visible={tab === 0} pitches={pitches} status={progress}/>
    {tab !== 0 && (result ? <ComparisonView data={result.comparison} outcomes={tab === 2}/> :
      !errors.length && <p role="status" className={muted}>검증 자료를 불러오는 중입니다.</p>)}
    {result?.notes?.length ? <CollapsibleNote title="자료 범위와 추정의 한계">
      {result.notes.map((note, i) => <p key={i}>{note}</p>)}
    </CollapsibleNote> : null}
  </div>;
}
