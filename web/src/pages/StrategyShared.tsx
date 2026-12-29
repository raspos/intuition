import React from "react";
import { useLab } from "../context/FilterContext";
import { ArrowUpRight, ChevronLeft, ChevronRight } from "lucide-react";
import type { Pitch as V6 } from "./DecisionPitch";
import { accent, btn, count, field, muted, number, pct, pitchName, rv, small, Switch } from "./DecisionUI";

type N = number | null;
export type Row = Record<string, any>;
export type Candidate = V6["candidates"][number] & Record<string, any> & {
  isolated: N; after1: N; after3: N; after_pa: N; after_game: N; after_share: N;
  m6: N; lo6: N; hi6: N; eligible6: boolean; top6: boolean; support: boolean;
  exp_pa: number; exp_game: number; prior_pa: number; share5: N; share10: N; pair_n: N; seq_n: N;
  b8: N; s5: N; m8: N; top8: boolean; stop8: N; ball8: N; strike8: N; foul8: N;
  other8: N; base8: N; pair_n8: N; follow8: string | null; follow_n8: N; next8: N; lo8: N; hi8: N;
};
export type Pitch = Omit<V6, "candidates"> & {
  pitcher_id: string; batter_id: string; today: number; pa_end: boolean;
  prev_result: string | null; batter_bats: string; pitcher_throws: string; high_hook: boolean;
  lag1: string | null; lag2: string | null; lag3: string | null; candidates: Candidate[];
};
export type Bundle = {
  version: string; notes: string[];
  tables: { interaction: Row[]; strategy: Row[]; adaptation: Row[]; cases: Row[]; notes: string[] };
  validation: { players: Row[]; rv: Row[]; selection: Row[]; events: Row[]; situations: Row[]; notes: string[] };
  policy: { overall: Row[]; pitchers: Row[]; monthly: Row[]; ks_pitchers: Row[]; two_pitch: Row[]; notes: string[] };
};
export type Scope = { data: Bundle; group: string; who: string; player: string; show: (id: string, tab?: number) => void };
export type Explorer = Scope & { pitches: Pitch[]; chosen: string; choose: (id: string) => void };
export const groups = ["league", "ks_pitchers", "ks"];
export const groupLabels = ["정규 리그", "정규 · KS 투수", "한국시리즈"];
export const models: Record<string,string> = {
  M1: "기존 기대 RV", M2: "구사 가능성", M3: "상황 가치", M4: "경기 제약", M5: "기존 적응형",
  M6: "조합과 노출", M7: "혼합 전략", M8: "2구 탐색", M8_S5: "2구째 S5",
  S1: "평소 구사", S2: "상황 예측", S3: "단일 1위", S4: "단독 가치 혼합", S5: "조합 가치 혼합",
  SITUATION: "상황 평균", PITCHER: "투수 평균", NO_TYPE: "구종 제외",
  AFTER1: "직전 1구 추가", AFTER3: "2~3구 이력 추가", AFTER_PA: "타석 노출 추가",
  AFTER_GAME: "경기 노출 추가", AFTER_SHARE: "최근 구사 비중 추가", ISOLATED: "구종 자체",
};
export const modelName = (key: string) => {
  const k = key.toUpperCase();
  return models[k] ? (/^[MS]\d/.test(k) ? k+" · " : "")+models[k] : key;
};
export const stageLabels = ["투수 구사 성향", "타자 좌우·카운트", "포수·배터리", "당일 구사 성향",
  "타석 내 직전 구종·결과", "이전 타석 경험", "구속·무브먼트 변화", "상황별 선택 제약"];
export const stageName = (k: string) => k.toUpperCase() + " · " + (stageLabels[Number(k.slice(1))-1] ?? "선택 모형");
export const risks: Record<string,string> = {strike:"스트라이크", favorable:"유리한 카운트", whiff:"헛스윙", k:"삼진", bb:"볼넷", dp:"병살",
  xbh:"장타", score_run:"실점", wp:"폭투·포일", run_event:"주루 사건", steal:"도루 시도"};
export const statuses: Record<string,string> = {
  individual:"단독 가치 1위", combination:"조합에서 1위", unexplained:"두 기준 모두 미일치", insufficient:"판단 자료 부족",
};
export const context: Record<string,string> = {
  empty:"주자 없음",first_only:"1루 단독",first_lt2:"1루 포함·2아웃 미만",second_only:"2루 단독",third_only:"3루 단독",
  risp:"득점권",loaded:"만루",late_close:"후반 접전",large_gap:"큰 점수 차",switch:"투수 교체 여건",
};
export const scopeRows = (rows: Row[], scope: Scope) => rows.filter(r => r.group === scope.group &&
  String(r.pitcher_id ?? "ALL") === scope.who);
export const ratio = (n?: N, digits=1) => pct(n == null ? null : n*100,digits);
export const interval = (a?: N,b?: N) => a == null || b == null ? "추정 불가" : "["+rv(a)+", "+rv(b)+"]";
export const change = (a?: N,b?: N) => a == null || b == null ? null : a-b;
export const spell = (k?: string | null) => !k || k === "-" || k === "FIRST" ? "초구" : pitchName(k);
export const labelOf = (p: Pitch) => p.series_game+"차전 "+p.inning+"회"+(p.top_bot==="TOP"?"초":"말")+" #"+p.game_pitch_seq;
export const line = "border-t border-slate-200 pt-4 dark:border-slate-700";
export const action = "inline-flex min-h-10 items-center gap-1.5 rounded-lg bg-[#2458ed] px-3.5 py-2 text-sm font-bold text-white hover:bg-[#1944c5]";
export const tag = "rounded-md bg-blue-50 px-2 py-1 text-xs font-bold text-blue-900 dark:bg-blue-500/15 dark:text-blue-200";
export const warning = "font-semibold text-[#94420a] dark:text-[#ffca8b]";
export const safe = "font-semibold text-[#006756] dark:text-[#78efc6]";
export const highlight = "bg-[#edf3ff] font-semibold dark:bg-[#203453]";
export const sub = "text-base font-bold tracking-tight";
export const caption = (s: Scope) => "v"+s.data.version+" · "+groupLabels[groups.indexOf(s.group)]+" · "+s.player;

export function Empty({ children }: { children?: React.ReactNode }) {
  return <p role="status" className={muted+" rounded-xl border border-dashed border-slate-300 p-5 text-center dark:border-slate-600"}>
    {children ?? "선택한 조건에서 비교할 관측 자료가 없습니다."}
  </p>;
}
export function Choice({ label, value, set, items }: {label:string;value:string;set:(v:string)=>void;items:[string,string][]}) {
  return <label className={small+" flex min-w-0 max-w-full flex-wrap items-center gap-2"}>
    <span>{label}</span><select className={field+" max-w-full flex-1"} value={value} onChange={e=>set(e.target.value)}>
      {items.map(([key,name])=><option key={key} value={key}>{name}</option>)}
    </select>
  </label>;
}
export function Stat({label,value,detail}:{label:string; value: React.ReactNode; detail?:React.ReactNode}) {
  return <div className="min-w-0 space-y-1 rounded-xl bg-[#f2f6fb] p-3.5 dark:bg-[#101725]">
    <div className={small}>{label}</div>
    <div className="text-xl font-extrabold tracking-tight tabular-nums">{value}</div>
    {detail != null && <div className={small}>{detail}</div>}
  </div>;
}
export function Meter({v,tone="blue",digits=1}:{v?:N;tone?:"blue"|"teal"|"slate";digits?:number}) {
  const color = {blue:"bg-[#2458ed] dark:bg-[#7fa6ff]",teal:"bg-[#008577] dark:bg-[#52dac1]",slate:"bg-[#5f728f] dark:bg-[#b1c6e5]"}[tone];
  return <div className="flex items-center justify-end gap-2">
    <div aria-hidden="true" className="h-2 w-16 overflow-hidden rounded-sm bg-[#dfe7f2] dark:bg-slate-700">
      <div className={"h-full "+color} style={{width:Math.min(100,Math.max(v??0,0))+"%"}}/>
    </div>
    <span className="min-w-[3.7rem] text-right tabular-nums">{pct(v,digits)}</span>
  </div>;
}
export function Hold({ok}:{ok?:boolean}) {
  return <span className={ok?safe:warning}>{ok?"지지 확인":"판단 보류"}</span>;
}
export function Jump({p}:{p:Pitch}) {
  const {jumpToGamePitch,jumpToPerspective,resetFilters} = useLab();
  return <div className="flex flex-wrap gap-2">
    <button className={btn} onClick={()=>{resetFilters();jumpToGamePitch(p.series_game,p.pa_id,p.raw_record_id);}}>GAME <ArrowUpRight size={15}/></button>
    <button className={btn} onClick={()=>{resetFilters();jumpToPerspective(p.raw_record_id);}}>PERSPECTIVE <ArrowUpRight size={15}/></button>
  </div>;
}
export function Navigator({p,rows,choose}:{p:Pitch;rows:Pitch[];choose:(id:string)=>void}) {
  const i = rows.indexOf(p);
  return <div className="flex flex-wrap items-center gap-2">
    <button className={btn} aria-label="이전 투구" disabled={i<=0} onClick={()=>choose(rows[i-1].raw_record_id)}><ChevronLeft size={17}/></button>
    <select aria-label="분석할 한국시리즈 투구" className={field+" min-w-0 flex-1"} value={p.raw_record_id} onChange={e=>choose(e.target.value)}>
      {rows.map(q=><option key={q.raw_record_id} value={q.raw_record_id}>{labelOf(q)} · {q.pitcher_name} → {q.batter_name} · {q.count_before} · {q.pitch_type}</option>)}
    </select>
    <button className={btn} aria-label="다음 투구" disabled={i>=rows.length-1} onClick={()=>choose(rows[i+1].raw_record_id)}><ChevronRight size={17}/></button>
    <span className={small+" tabular-nums"}>{count(i+1)} / {count(rows.length)}구</span>
  </div>;
}
export function PitchSelector({code, changeTo, codes}:{code:string;changeTo:(code:string)=>void;codes:string[]}) {
  return <Choice label="구종" value={code} set={changeTo} items={codes.map(k=>[k,k==="ALL"?"전체 구종":pitchName(k)])}/>;
}
export function ScopeControl({value,set}:{value:string;set:(s:string)=>void}) {
  return <Switch label="평가 표본" labels={groupLabels} value={groups.indexOf(value)} onChange={i=>set(groups[i])}/>;
}
export function Evidence({c}:{c:Candidate}) {
  return <div className={small+" flex flex-wrap gap-x-4 gap-y-1 tabular-nums"}>
    <span>M6 · 95% 근사 구간 {interval(c.lo6,c.hi6)}</span>
    <span>투수×구종 {count(c.n)}구 · 좌우×카운트 일치 {count(c.cell_n)}구</span>
    <span>선택 확률 B8 {ratio(c.b8,2)}</span>
    <Hold ok={c.support}/>
    <span className={c.eligible6 ? accent : warning}>{c.eligible6?"실행 후보":"실행 근거 제한"}</span>
  </div>;
}
