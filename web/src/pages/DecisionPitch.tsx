import { Scoreboard, Baseball } from "./Scoreboard";
import React, { useState } from "react";
import { ArrowUpRight, Pin, X } from "lucide-react";
import { CollapsibleNote } from "../components/CollapsibleNote";
import { useLab } from "../context/FilterContext";
import { accent, btn, count, DataTable, muted, number, pct, pitchName, PitchMark, rv, Section, small, Switch } from "./DecisionUI";

type N = number | null;
type Candidate = {
  code: string; actual: boolean; use: N; situ: N; prob: N;
  m1: N; m3: N; m4: N; m5: N; primary: boolean; common: boolean;
  top1: boolean; top2: boolean; top3: boolean; top4: boolean; top5: boolean;
  alt: boolean; lo: N; hi: N; n: N; cell_n: N; limited: boolean; score: N;
  flight: N; low: N; zone: N; ball: N; steal: N; success: N; wp: N; dp: N;
  advance: N; k: N; bb: N; hbp: N; hit: N; xbh: N; sf: N; gb: N; run_event: N;
  m5_whiff: N; m5_strike: N;
  success_cond: N; score_run: N; multi: N; out: N; speed: N; px: N; pz: N;
  spread: N; today_n: N; delta_speed: N; delta_spread: N;
};
export type Pitch = {
  raw_record_id: string; series_game: number; game_pitch_seq: number; inning: number; top_bot: string;
  pa_id: string; pa_pitch_seq: number; outs_before: number; on_1b: boolean; on_2b: boolean; on_3b: boolean;
  score_diff_pitching_team: number; count_before: string; pitcher_name: string; catcher_name: string;
  batter_name: string; pitch_type_code: string; pitch_type: string; pitch_result_text: string;
  pa_result_text: string; pitch_rv: N; rv6: N; valid: boolean; re_before: N; legacy: string;
  candidates: Candidate[];
};

export function bases(p: Pitch) {
  return p.on_1b && p.on_2b && p.on_3b ? "만루" :
    [p.on_1b && "1루", p.on_2b && "2루", p.on_3b && "3루"].filter(Boolean).join("·") || "주자 없음";
}
export const situation = (p: Pitch) => `${p.series_game}차전 ${p.inning}회${p.top_bot === "TOP" ? "초" : "말"} #${p.game_pitch_seq}`;
export const lead = (p: Pitch) => p.candidates.find(c => c.top5);
export const ratio = (x: N, digits = 1) => pct(x == null ? null : x * 100, digits);
const altList = (p: Pitch) => p.candidates.filter(c => c.alt && !c.top5).map(c => pitchName(c.code)).join(" · ");
const ci = (c: Candidate) => c.lo == null || c.hi == null ? "—" : `[${rv(c.lo)}, ${rv(c.hi)}]`;

function Probability({ value }: { value: N }) {
  if (value == null) return <>—</>;
  return <span className="inline-flex min-w-[4rem] flex-col text-right tabular-nums">
    {ratio(value, 2)}
    <span className="my-0.5 h-1 rounded-sm bg-slate-200 dark:bg-slate-700">
      <span className="block h-1 rounded-sm bg-sky-600 dark:bg-sky-400" style={{ width: Math.min(100, Math.max(0, 100 * value)) + "%" }}/>
    </span>
  </span>;
}

function Interval({ c, domain }: { c: Candidate; domain: number }) {
  if (c.lo == null || c.hi == null || c.m5 == null) return <>—</>;
  const pos = (n: number) => 50 + n / domain * 49;
  return <div className="space-y-1">
    <div className="relative h-3.5 min-w-40 rounded-sm bg-slate-100 dark:bg-slate-800" aria-hidden>
      <span className="absolute inset-y-0 left-1/2 w-px bg-slate-500"/>
      <span className="absolute top-1/2 h-0.5 -translate-y-1/2 bg-slate-500 dark:bg-slate-300"
        style={{ left: pos(c.lo) + "%", width: pos(c.hi) - pos(c.lo) + "%" }}/>
      <span className={"absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full " +
        (c.top5 ? "bg-sky-600 dark:bg-sky-400" : "bg-slate-700 dark:bg-slate-300")}
        style={{ left: pos(c.m5) + "%" }}/>
    </div>
    <span className={small}>{ci(c)}</span>
  </div>;
}

function CandidatePanel({ p, before }: { p: Pitch; before: boolean }) {
  const [section, setSection] = useState(0);
  const [focus, setFocus] = useState<{ id: string; code: string } | null>(null);
  const sorted = [...p.candidates].sort((a, b) => Number(b.top5) - Number(a.top5) ||
    (a.score ?? Infinity) - (b.score ?? Infinity));
  const domain = Math.max(.0001, ...sorted.flatMap(c => [Math.abs(c.lo ?? 0), Math.abs(c.hi ?? 0), Math.abs(c.m5 ?? 0)]));
  const active = sorted.find(c => focus?.id === p.raw_record_id && c.code === focus.code) ?? sorted[0];
  if (!active) return <p className={muted}>평가 가능한 후보 구종이 없습니다.</p>;
  const display = [
    { label: "기대 성과", headers: ["M5 기대 RV", "95% 근사 구간", "제약 반영 점수", "구사 가능성", "과거 사용률", "상황 사용률", "표본", "상황 표본"],
      values: (c: Candidate) => [rv(c.m5), <Interval c={c} domain={domain}/>, rv(c.score), <Probability value={c.prob}/>,
        ratio(c.use), ratio(c.situ), count(c.n), count(c.cell_n)] },
    { label: "타격과 출루", headers: ["존 진입", "볼", "스트라이크", "헛스윙", "삼진", "볼넷", "사구", "단타", "장타"],
      values: (c: Candidate) => [c.zone, c.ball, c.m5_strike, c.m5_whiff, c.k, c.bb, c.hbp, c.hit, c.xbh]
        .map(v => <Probability value={v}/>) },
    { label: "주루 위험", headers: ["주루 사건", "도루 시도", "도루 성공", "시도당 성공", "폭투·포일", "주자 진루", "존 하단 미만", "도달시간 (초)"],
      values: (c: Candidate) => [...[c.run_event, c.steal, c.success, c.success_cond, c.wp, c.advance, c.low]
        .map(v => <Probability value={v}/>), number(c.flight, 3)] },
    { label: "실점과 수비", headers: ["실점", "2점 이상", "아웃 획득", "땅볼·병살", "병살", "희생플라이"],
      values: (c: Candidate) => [c.score_run, c.multi, c.out, c.gb, c.dp, c.sf]
        .map(v => <Probability value={v}/>) },
    { label: "구위와 당일 변화", headers: ["구속 (km/h)", "가로 무브먼트 (cm)", "세로 무브먼트 (cm)", "위치 산포 (ft)", "당일 표본", "구속 변화 (km/h)", "산포 변화 (ft)"],
      values: (c: Candidate) => [number(c.speed, 1), number(c.px, 1), number(c.pz, 1), number(c.spread, 3),
        count(c.today_n), number(c.delta_speed, 2, true), number(c.delta_spread, 3, true)] },
    { label: "모델별 추천", headers: ["M1 · RV", "M2 · 가능성", "M3 · RV", "M4 · RV", "M5 · RV", "주력", "상황 최빈"],
      values: (c: Candidate) => [c.m1, c.prob, c.m3, c.m4, c.m5].map((v, i) => {
        const winner = [c.top1, c.top2, c.top3, c.top4, c.top5][i];
        return <span className={winner ? accent + " font-semibold" : ""}>{winner && "1위 · "}{i === 1 ? ratio(v) : rv(v)}</span>;
      }).concat([<span>{c.primary ? "✓" : "—"}</span>, <span>{c.common ? "✓" : "—"}</span>]) },
  ];
  const { label, headers, values } = display[section];
  const leader = lead(p);
  return <Section title={`후보 ${sorted.length}종 · 투구 전 추정`} right={<span className={small}>낮은 RV가 투수에게 유리</span>}>
    <Switch labels={display.map(d => d.label)} value={section} onChange={setSection} label="후보 구종별 지표"/>
    <DataTable label={label} headers={["구종", ...headers]}
      rows={sorted.map(c => [<button type="button" onClick={() => setFocus({ id: p.raw_record_id, code: c.code })} aria-pressed={active === c}
        className="inline-flex items-center gap-2 rounded py-1 hover:underline">
        <PitchMark code={c.code}/>
        {c.top5 ? <span className={accent}>M5 1위</span> : c.alt && <span className="text-emerald-700 dark:text-emerald-300">대안</span>}
        {c.limited && <span className="text-amber-800 dark:text-amber-300">제한</span>}
        {!before && c.actual && <span>실제</span>}
      </button>, ...values(c)])} rowStyle={i => sorted[i] === active ? "bg-sky-500/10" : ""} />
    <div className="rounded-lg bg-slate-50 p-3 text-sm leading-relaxed dark:bg-slate-900">
      <div className="flex flex-wrap items-center gap-2">
        <b><PitchMark code={active.code}/></b>
        <span className={muted}>구종명을 눌러 다른 후보와 비교</span>
      </div>
      <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 tabular-nums">
        <span>기대 RV <b>{rv(active.m5)}</b></span>
        <span>구사 가능성 <b>{ratio(active.prob)}</b></span>
        <span>상황 표본 <b>{count(active.cell_n)}구</b></span>
        <span>주루 사건 <b>{ratio(active.run_event, 2)}</b></span>
        <span>실점 위험 <b>{ratio(active.score_run, 2)}</b></span>
        {leader && active !== leader && <>
          <span>1위 대비 기대 RV <b>{rv(active.m5 == null || leader.m5 == null ? null : active.m5 - leader.m5)}</b></span>
          <span>1위 대비 점수 <b>{rv(active.score == null || leader.score == null ? null : active.score - leader.score)}</b></span>
        </>}
      </div>
      <p className="mt-2">
        {active.top5 ? (active.limited ? "모든 구종의 근거가 제한돼 전체 후보 중 조정 점수가 가장 낮은 구종을 표시합니다." : "사용 근거를 충족한 후보 중 조정 점수가 가장 낮습니다.") :
          active.limited && !leader?.limited ? "과거 또는 당일 사용 근거가 부족해 우선순위에서 제외했습니다." :
          active.alt ? "1위와 점수 차이가 0.01 이내이고 기대 RV 구간이 겹쳐 대안에 포함했습니다." :
          leader?.score != null && active.score != null && active.score - leader.score > .01 ?
            "1위와 조정 점수 차이가 0.01을 초과합니다." : "기대 RV의 95% 구간이 1위와 겹치지 않습니다."}
        {active.score != null && active.m5 != null && active.prob != null && active.prob > 0 && <>
          {" "}구사 확률 비용 {rv(-.005*Math.log(active.prob))} · 표본과 불확실성 비용 {rv(active.score-active.m5+.005*Math.log(active.prob))}
        </>}
      </p>
      {active.limited && <p className="mt-1 text-amber-800 dark:text-amber-300">비교할 관측 사례나 구사 가능성이 제한적입니다. 이 후보의 기대값은 신중히 해석해야 합니다.</p>}
    </div>
    <CollapsibleNote title="후보 표와 구간 읽기">
      <p>표본은 과거 해당 투수·구종의 투구 수입니다. 상황 표본은 타자 좌우와 볼카운트까지 같은 경우만 셉니다.</p>
      <p>M1의 후보는 정규시즌에 5회 이상 또는 2% 이상 던진 구종입니다. M2~M5는 학습 기간이나 당일 직전까지 한 번이라도 던진 구종을 사용합니다.</p>
      <p>기대 RV의 단위는 투구당 득점입니다. 구간의 가운데 세로선은 0, 점은 M5 기대 RV, 가로선은 95% 근사 구간입니다. 실제 결과의 범위를 보장하지 않습니다.</p>
      <p>구간은 과거 특성을 고정한 경기 군집 추정치입니다. 기대득점과 과거 분포 자체의 추정오차, 추천 후보를 골라 생기는 편향은 모두 반영하지 못합니다.</p>
      <p>타격·주루·실점 위험은 과거 관측을 바탕으로 표본이 작을수록 더 넓은 집단의 평균에 가깝게 조정한 추정치입니다. 헛스윙과 스트라이크 확률은 M5의 별도 회귀모형으로 계산합니다.</p>
      <p>주루 사건에는 도루·주루사·폭투·포일이 포함됩니다. 도루는 모든 출발 주자를 합산한 투구 기준입니다. 주루사에는 타자주자의 추가 진루 중 아웃도 포함됩니다. 도루 시도당 성공률 외에는 헛스윙을 포함해 투구당 확률을 표시합니다. 사건은 서로 겹칠 수 있습니다.</p>
      <p>존 하단 미만은 과거 관측 비율입니다. 공의 도달시간으로 투수의 도루 저지 동작 시간을 직접 측정할 수 없습니다. 계산할 수 없는 값은 —로 표시합니다.</p>
      <p>상황 최빈은 투수·타자 좌우·카운트를 참조하고 주력은 투수의 과거 최빈 구종입니다. M2는 주자·아웃·배터리·직전 구종·당일 구사 빈도까지 반영합니다.</p>
      <p>근거 제한 여부는 과거 표본과 구사 확률, 상황 표본, 당일 직전 구사 이력으로 판단합니다. 모든 후보의 근거가 제한적이면 후보를 전부 남깁니다.</p>
      <p>추천은 각 모형이 산출한 비교 결과입니다. 현장의 판단 근거와 선택하지 않은 공의 실제 결과는 확인할 수 없습니다.</p>
    </CollapsibleNote>
  </Section>;
}

function HeadToHead({ saved, current, before, onClear }: {
  saved: Pitch; current: Pitch; before: boolean; onClear: () => void;
}) {
  function column(q: Pitch) {
    const next = lead(q);
    return [
      <PitchMark code={q.legacy}/>, <PitchMark code={next?.code}/>, rv(next?.m5), ratio(next?.prob ?? null),
      ratio(next?.run_event ?? null, 2), ratio(next?.score_run ?? null, 2), altList(q) || "—", ...before ? [] : [q.pitch_type, q.pitch_result_text, rv(q.rv6)],
    ];
  }
  const left = column(saved), right = column(current);
  return <Section title="두 투구 나란히 보기" right={<button className={btn} onClick={onClear}><X size={15}/>비교 해제</button>}>
    <DataTable label="고정한 사례와 현재 사례" headers={["항목", "고정 · " + situation(saved), "현재 · " + situation(current)]}
      rows={[
        ["매치업", ...[saved, current].map(p => p.pitcher_name + " → " + p.batter_name)],
        ["상황", ...[saved, current].map(p => p.count_before + " · " + p.outs_before + "사 · " + bases(p))],
        ...["기존 추천", "M5 추천", "M5 기대 RV", "구사 가능성", "주루 사건", "실점 위험", "다른 대안", ...before ? [] : ["실제 구종", "투구 결과", "실제 RV"]]
          .map((label, i) => [label, left[i], right[i]]),
      ]}/>
  </Section>;
}

export function PitchDetail({ p, saved, pin }: {
  p: Pitch; saved: Pitch | null; pin: (q: Pitch | null) => void;
}) {
  const [before, setBefore] = useState(true);
  const { jumpToGamePitch, jumpToPerspective, resetFilters } = useLab();
  const old = p.candidates.find(c => c.code === p.legacy);
  const next = lead(p);
  const raw = p.candidates.filter(c => c.m5 != null).sort((a,b) => a.m5! - b.m5!)[0];
  const actual = p.candidates.find(c => c.actual);
  const pinned = saved?.raw_record_id === p.raw_record_id;
  return <>
    <Scoreboard p={p} bases={bases(p)}/>
    <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
      <div className="flex items-center gap-3">
        <h2 className="text-xl font-extrabold tracking-tight">추천 구종 비교</h2>
        {old && next && <span className="text-sm font-semibold text-[#2458ed] dark:text-blue-300">{next.code===old.code?"추천 유지":"추천 변경"}</span>}
      </div>
      <Switch labels={["투구 전", "실제 결과 포함"]} value={before ? 0 : 1} onChange={v => setBefore(!v)} label="관측 결과 표시"/>
    </div>
    <div className="grid gap-4 md:grid-cols-2">
      {[old, next].map((c,i)=><article className={"pick-card"+(i?" pick-new":"")} key={i}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-3">
            <Baseball color={i?"#3469f7":"#d35f43"}/>
            <div>
              <p className={"text-sm font-semibold "+(i?"text-[#2458ed] dark:text-blue-300":muted)}>
                {i?"M5 · 경기 제약과 볼배합":"Model C · 기존 추천"}</p>
              <div className="flex items-baseline gap-2">
                <h3 className="text-2xl font-extrabold tracking-tight">{pitchName(i ? next?.code : p.legacy)}</h3>
                <span className="font-mono text-sm text-slate-500 dark:text-slate-300">{i?next?.code:p.legacy}</span>
              </div>
            </div>
          </div>
          {c && <div className="text-right"><div className={muted}>구사 가능성</div>
            <b className="text-xl tabular-nums">{ratio(c.prob)}</b></div>}
        </div>
        {c ? <>
          <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-slate-100 dark:bg-white/10">
            <div className={"h-full rounded-full "+(i?"bg-[#3269f5]":"bg-[#d9765b]")} style={{width:((c.prob??0)*100)+"%"}}/>
          </div>
          <dl className="mt-4 grid grid-cols-3 gap-2 tabular-nums">
            {[["M5 기대 RV",rv(c.m5)],["주루 사건",ratio(c.run_event,2)],["실점 위험",ratio(c.score_run,2)]].map(([title,v])=>
              <div key={title}><dt className={muted}>{title}</dt><dd className="mt-1 text-base font-bold sm:text-lg">{v}</dd></div>)}
          </dl>
          <div className="mt-4 flex flex-wrap gap-x-5 border-t border-slate-200/70 pt-3 text-sm tabular-nums text-slate-600 dark:border-white/10 dark:text-slate-300">
            <span>M1 기대 RV {rv(c.m1)}</span><span>M3 상황 RV {rv(c.m3)}</span>
          </div>
        </> : <p className={muted}>투구 전 후보에서 비교할 값이 없습니다.</p>}
      </article>)}
    </div>
    <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
      <div className="flex flex-wrap items-center gap-2"><b className="mr-1">M5 대안</b>
        {p.candidates.filter(c=>c.alt&&!c.top5).map(c=><span key={c.code} className="rounded-full border border-slate-200 bg-white px-3 py-1 font-semibold dark:border-slate-700 dark:bg-slate-800"><PitchMark code={c.code}/></span>)}
        {!altList(p) && <span className={muted}>추가 후보 없음</span>}
      </div>
      <span className={muted}>투구 전 기대득점 <b>{number(p.re_before,3)}</b></span>
    </div>
    <div className="space-y-3">
      {!before && <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-5 py-4">
        <div className="flex flex-wrap items-center gap-3">
          <b className="text-sm text-emerald-800 dark:text-emerald-300">실제 투구</b>
          <strong className="text-lg">{p.pitch_type} · {p.pitch_result_text}</strong>
          <span className={muted}>타석 결과 · {p.pa_result_text || "기록 없음"}</span>
        </div>
        <div className="text-sm tabular-nums">기존 RV {rv(p.pitch_rv)} · 상황 RV {rv(p.rv6)}</div>
        <div className="w-full text-sm">기존 {p.legacy === p.pitch_type_code ? "DATA" : "INTUITION"} · M5 {p.valid && actual && next ?
          (actual.top5 ? "DATA" : "INTUITION") : "비교 보류"} · {actual?.alt ? "실제 구종은 추천 집합에 포함" : actual ? "실제 구종은 추천 집합 밖" : "사전 후보 밖"}</div>
      </div>}
      <div className="flex flex-wrap items-center justify-between gap-3">
        {next && <div className={muted}>
          기대 RV 1위 <b>{pitchName(raw?.code)}</b> · 조정 점수 {pitchName(next.code)} {rv(next.score)}
          {old && old !== next && <> / {pitchName(old.code)} {rv(old.score)}</>}
          {next.limited && <strong className="ml-2 text-amber-800 dark:text-amber-300">추천 근거 제한</strong>}
        </div>}
        <div className="flex flex-wrap gap-2">
          <button type="button" className={btn} onClick={() => pin(pinned ? null : p)}>
            <Pin size={15}/>{pinned ? "비교 해제" : saved ? "기준 교체" : "비교 기준 고정"}
          </button>
          <button type="button" className={btn} onClick={() => { resetFilters(); jumpToGamePitch(p.series_game, p.pa_id, p.raw_record_id); }}>경기 <ArrowUpRight size={15}/></button>
          <button type="button" className={btn} onClick={() => { resetFilters(); jumpToPerspective(p.raw_record_id); }}>관점 <ArrowUpRight size={15}/></button>
        </div>
      </div>
      <CollapsibleNote title="기존 추천과 신규 추천의 비교 기준">
        <p>M3은 주자·아웃·카운트별 가치와 선수·구종별 과거 성과, M4는 타격·주루·실점 위험, M5는 순서·반복 노출·당일 구위와 반응까지 반영합니다.</p>
        <p>M5는 근거가 있는 후보에서 보수적 점수가 낮은 구종을 우선합니다. 기대 RV에 표준오차의 절반과 표본 부족 비용, 구사 확률 비용을 더합니다. 주루와 실점 위험을 다시 더하지 않습니다.</p>
        <p>대안은 1위와 점수 차이가 0.01 이내이며 기대 RV의 95% 구간이 겹치는 가용 구종입니다. 점수와 대안 기준은 연구 가정입니다. 실제 득점이나 승리 확률을 보장하지 않습니다.</p>
        <p>왼쪽은 기존 720경기 Model C의 한국시리즈 추천입니다. 두 카드의 지표는 같은 사전 후보 표에서 읽습니다. 과거 실제 구종을 후보에 추가한 2구는 사전 후보로 평가하는 M1과 다를 수 있습니다.</p>
        <p>상황 RV는 해당 투구에서 기록한 득점에 투구 후 기대득점을 더하고 투구 전 기대득점을 뺀 값입니다. 사건 전이를 확인할 수 없는 투구는 성과 비교에서 제외합니다.</p>
        <p>DATA와 INTUITION은 실제 구종이 1위 추천과 일치하는지에 따른 연구용 분류입니다. 판단 오류와 실제 의도를 알 수 없습니다.</p>
      </CollapsibleNote>
      {pinned && <p className={muted}>현재 투구를 고정했습니다. 다른 투구를 선택하면 두 사례가 함께 표시됩니다.</p>}
    </div>
    {saved && !pinned && <HeadToHead saved={saved} current={p} before={before} onClear={() => pin(null)}/>}
    <CandidatePanel p={p} before={before}/>
  </>;
}
