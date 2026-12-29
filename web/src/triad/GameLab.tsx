import React, { useEffect, useMemo, useRef, useState } from "react";
import { ArrowUpRight, Check, ChevronLeft, ChevronRight, Copy, Info, RotateCcw } from "lucide-react";
import { labels, pitchColor, pitchName, type Role } from "./shared";
import "./game.css";

type V = number | null | undefined;
interface Candidate {
  code: string; pattern: V; rank: V; rv_rank: V; m5: V; score: V; lo: V; hi: V;
  n: V; cell_n: V; ess: V; limited: boolean; eligible: boolean; support: boolean;
  today_n: V; delta_speed: V; delta_spread: V; speed: V; use: V; situ: V;
  pattern_with_catcher: V; pattern_no_catcher: V; pair_n: V; exp_pa: V; prior_pa: V;
  v5_bat_intrinsic_rv: V; history_n: V; history_swing: V; history_whiff: V;
}
interface Pitch {
  raw_record_id: string; game_pitch_seq: number; pa_id: string; pa_pitch_seq: number; inning: number; top_bot: string;
  game_date: string; stadium: string; away_team: string; home_team: string; away_score_before: V; home_score_before: V;
  on_1b: boolean; on_2b: boolean; on_3b: boolean; count_before: string; outs_before: V;
  pitcher_id: string; pitcher_name: string; batter_id: string; batter_name: string; catcher_id: string; catcher_name: string;
  pitcher_throws: string; batter_bats: string; today: V; pitch_type: string;
  speed_kmh: V; plate_x_ft: V; plate_z_ft: V; sz_top_ft: V; sz_bot_ft: V;
  pitch_result_text: string; pa_result_text: string; pa_outcome_category: string;
  cross: "opt" | "pred" | "both" | "neither" | null; reason: string | null; opt: string | null; pred: string | null; code: string;
  candidates: Candidate[]; rv6: V; valid: boolean; lag1: string; prev_result: string | null;
}
type Select = (q:Pitch)=>void;
type Props = {
  data: {game:number;pitches:Pitch[]} | null; game:number; id:string; role:Role;
  onPitch:(game:number,id:string)=>void; onRole:(r:Role)=>void; onPlayer:(r:Role,id:string)=>void;
};
const roles:Record<Role,string> = {pitcher:"투수",catcher:"포수",batter:"타자"};
const outcomes:Record<string,string> = {"1B":"안타","2B":"2루타","3B":"3루타",HR:"홈런",OUT:"아웃",SO:"삼진",BB:"볼넷",HBP:"사구",GDP:"병살",ERR:"실책",FC:"야선",SH:"희생번트",SF:"희생플라이"};
const fmt = (x:V,d=0,sign=false) => x == null || !Number.isFinite(x) ? "—" : (sign && x>0 ? "+" : "")+x.toLocaleString("ko-KR",{minimumFractionDigits:d,maximumFractionDigits:d});
const rv = (x:V) => fmt(x,4,true);
const pct = (x:V,scale=100) => x==null ? "—" : fmt(x*scale,1)+"%";
const pp = (a:V,b:V) => a==null||b==null?"—":fmt((a-b)*100,1,true)+"%p";
const interval = (c:Candidate) => c.lo==null||c.hi==null?"—":rv(c.lo)+" ~ "+rv(c.hi);
const pitch = (code?:string|null) => !code || code==="-" ? "—" : pitchName(code);
const inning = (p:Pitch) => p.inning+"회"+(p.top_bot==="TOP"?"초":"말");
const result = (p:Pitch) => p.pitch_result_text?.replace(/^\s*\d+구\s*/,"") || "—";
const paResult = (p:Pitch) => p.pa_result_text?.replace(/^.*?[:：]\s*/,"") || "—";
const hand = (s:string) => s==="L"?"좌":s==="R"?"우":s==="S"?"양":"";
const bases = (p:Pitch) => [p.on_1b?"1루":"",p.on_2b?"2루":"",p.on_3b?"3루":""].filter(Boolean).join("·") || "주자 없음";
const team = (s:string) => s==="SS"?"삼성":s||"—";
const unique = (a:string[]) => Array.from(new Set(a.filter(Boolean)));
const empty:Pitch[]=[];
function Dot({code}:{code:string}) {
  return <span className="gl-pitch"><i aria-hidden style={{backgroundColor:pitchColor(code)}}/>{pitch(code)}</span>;
}
function Hint({title,children}:{title:string;children:React.ReactNode}) {
  return <details className="gl-hint"><summary title={title} aria-label={title}><Info size={15}/></summary><div>{children}</div></details>;
}
function Share({id}:{id:string}) {
  const [state,change]=useState<"ready"|"copied"|"manual">("ready");
  useEffect(()=>{change("ready")},[id]);
  useEffect(()=>{
    if(state!=="copied") return;
    const timer=window.setTimeout(()=>change("ready"),1800);
    return ()=>window.clearTimeout(timer);
  },[state]);
  async function copy(){
    try {await navigator.clipboard.writeText(window.location.href);change("copied")}
    catch {change("manual")}
  }
  return <div className="gl-share">
    <button className="gl-btn" onClick={copy} aria-label="투구 링크 복사">
      {state==="copied"?<Check size={15}/>:<Copy size={15}/>}<span aria-live="polite">{state==="copied"?"복사 완료":"링크 복사"}</span>
    </button>
    {state==="manual" && <input aria-label="공유할 투구 주소" readOnly autoFocus onFocus={e=>e.currentTarget.select()} value={window.location.href}/>}
  </div>;
}

function Score({p}:{p:Pitch}) {
  const [balls,strikes]=(p.count_before||"").split("-").map(Number);
  return <section className="gl-score" aria-label="투구 직전 경기 상황">
    <div className="gl-score-top"><strong>{inning(p)}</strong><span>투구 직전</span></div>
    <div className="gl-board">
      <div>{[p.away_team,p.home_team].map((k,i)=><div key={i} className="gl-club">
        <span>{team(k)}{(i===0)===(p.top_bot==="TOP")&&<i aria-label="공격 중">◂</i>}</span>
        <b>{fmt(i?p.home_score_before:p.away_score_before)}</b>
      </div>)}</div>
      <div className="gl-base">
        <svg viewBox="0 0 86 54" role="img" aria-label={bases(p)}>
          <path d="M43 9 70 27 43 49 16 27Z" fill="none" stroke="#7489ad" strokeWidth="1.8"/>
          {[[70,27],[43,10],[16,27]].map(([x,y],i)=><rect key={i} x={x-7} y={y-7} width={14} height={14} rx={1}
            transform={"rotate(45 "+x+" "+y+")"} fill={[p.on_1b,p.on_2b,p.on_3b][i]?"#ffe895":"#354864"} stroke="#bacce5"/>)}
          <path d="M37 44H49V49L43 53 37 49Z" fill="#deebff"/>
        </svg>
        <span>{bases(p)}</span>
      </div>
      <div className="gl-lamps">{["B","S","O"].map((key,j)=>{
        const value=[balls,strikes,p.outs_before][j];
        return <div key={key}><span>{key}</span><span className="gl-sr">{fmt(value)}</span>
          {Array.from({length:j?2:3},(_,i)=><i key={i} aria-hidden data-on={value!=null&&value>i}/>)}
        </div>;
      })}</div>
    </div>
  </section>;
}

function Timeline({p,all,select}:{p:Pitch;all:Pitch[];select:Select}) {
  const [inningFilter,setInning]=useState("");
  const [arm,setArm]=useState("");
  const [bat,setBat]=useState("");
  const area=useRef<HTMLDivElement>(null);
  const choices=useMemo(()=>{
    const pas=new Map<string,Pitch[]>();
    all.forEach(q=>{
      if(!pas.has(q.pa_id)) pas.set(q.pa_id,[]);
      pas.get(q.pa_id)!.push(q);
    });
    return Array.from(pas.values());
  },[all]);
  const rows=choices.filter(pa=>pa.some(q=>(!inningFilter||inning(q)===inningFilter)&&(!arm||q.pitcher_name===arm)&&(!bat||q.batter_name===bat)));
  const anchor=(pa:Pitch[])=>pa.find(q=>!arm||arm===q.pitcher_name)??pa[0];
  const current=rows.find(pa=>pa[0].pa_id===p.pa_id);
  const clear=()=>{setInning("");setArm("");setBat("");};
  useEffect(()=>{
    const box=area.current;
    const el=box?.querySelector<HTMLElement>('[aria-current="true"]');
    if (!box || !el || !box.clientHeight) return;
    const y=el.getBoundingClientRect().top-box.getBoundingClientRect().top;
    if (y<32||y+el.offsetHeight>box.clientHeight) box.scrollTop+=y-box.clientHeight*.35;
  },[p.pa_id,inningFilter,arm,bat]);
  const sel=(label:string,values:string[],value:string,set:(s:string)=>void)=><select aria-label={label+" 필터"} value={value} onChange={e=>set(e.target.value)}>
    <option value="">{label}</option>{unique(values).map(v=><option key={v}>{v}</option>)}
  </select>;
  return <aside className="gl-left">
    <Score p={p}/>
    <div className="gl-journey">
      <div className="gl-line">
        <h2>경기 진행 <small>{rows.length}타석</small></h2>
        <button className="gl-reset" onClick={clear} disabled={!inningFilter&&!arm&&!bat}><RotateCcw size={13}/>초기화</button>
      </div>
      <div className="gl-filters">
        {sel("이닝",all.map(inning),inningFilter,setInning)}
        {sel("투수",all.map(q=>q.pitcher_name),arm,setArm)}
        {sel("타자",all.map(q=>q.batter_name),bat,setBat)}
      </div>
      <select className="gl-pa-picker" aria-label="타석 선택" value={current?p.pa_id:""} onChange={e=>{
        const row=rows.find(pa=>pa[0].pa_id===e.target.value);if(row)select(anchor(row));
      }}>
        {!current && <option value="">{rows.length?"타석 선택":"일치하는 타석 없음"}</option>}
        {rows.map(pa=>{
          const q=anchor(pa);
          return <option key={q.pa_id} value={q.pa_id}>{inning(q)} · {q.pitcher_name} → {q.batter_name} · {outcomes[q.pa_outcome_category]??paResult(q)} · #{q.game_pitch_seq}</option>;
        })}
      </select>
      <div className="gl-pa-list" ref={area} aria-label="이닝별 타석">
        {!rows.length&&<p>일치하는 타석이 없습니다.</p>}
        {rows.map((pa,i)=>{
          const q=anchor(pa);
          return <React.Fragment key={q.pa_id}>
            {(!i||inning(rows[i-1][0])!==inning(q)) && <div className="gl-inning">{inning(q)} <span>{team(q.top_bot==="TOP"?q.away_team:q.home_team)} 공격</span></div>}
            <button aria-current={pa===current} onClick={()=>select(q)} className="gl-atbat">
              <span><b>{q.batter_name}</b><small>{unique(pa.map(v=>v.pitcher_name)).join(" → ")}</small></span>
              <span>{outcomes[q.pa_outcome_category]??paResult(q)}</span>
              <span>{pa.length}구</span>
            </button>
          </React.Fragment>;
        })}
      </div>
    </div>
  </aside>;
}

function Zone({p,pa,select}:{p:Pitch;pa:Pitch[];select:Select}) {
  const points=pa.filter(q=>q.plate_x_ft!=null&&q.plate_z_ft!=null).sort((a,b)=>Number(a===p)-Number(b===p));
  const top=p.sz_top_ft, bottom=p.sz_bot_ft;
  const y0=Math.min(.36,...points.map(q=>q.plate_z_ft!-.32));
  const y1=Math.max(4.44,...points.map(q=>q.plate_z_ft!+.32));
  const width=Math.max(2.05,...points.map(q=>Math.abs(q.plate_x_ft!)+.32));
  const scale=Math.min(104/width,200/(y1-y0));
  const x=(v:number)=>110+v*scale;
  const y=(v:number)=>108+((y1+y0)/2-v)*scale;
  const half=17/24;
  return <figure className="gl-zone">
    <svg viewBox="0 0 220 220" role="group" aria-label="포수 시점의 투구 위치">
      {top!=null&&bottom!=null&&<>
        <rect x={x(-half)} width={scale*half*2} y={y(top)} height={scale*(top-bottom)} className="gl-zone-box"/>
        {[1,2].map(i=><g key={i} strokeDasharray="3 3" className="gl-split">
          <line x1={x(half*(2*i/3-1))} x2={x(half*(2*i/3-1))} y1={y(top)} y2={y(bottom)}/>
          <line x1={x(-half)} x2={x(half)} y1={y(top-(top-bottom)*i/3)} y2={y(top-(top-bottom)*i/3)}/>
        </g>)}
      </>}
      {points.map(q=><g key={q.raw_record_id} transform={"translate("+x(q.plate_x_ft!)+" "+y(q.plate_z_ft!)+")"}
        role="button" tabIndex={0} aria-label={q.pa_pitch_seq+"구 "+q.pitch_type+" "+result(q)} aria-pressed={q===p}
        className="gl-point" onClick={()=>select(q)} onKeyDown={e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();select(q);}}}>
        <title>{q.pa_pitch_seq}구 · {q.pitch_type} · {result(q)}</title>
        <circle r="14" fill="transparent"/>
        <circle r={q===p?12:10} stroke={pitchColor(q.code)} strokeWidth={q===p?3:2}/>
        <text dy=".35em" textAnchor="middle">{q.pa_pitch_seq}</text>
      </g>)}
    </svg>
    <figcaption>{p.plate_x_ft==null||p.plate_z_ft==null?"선택한 공 위치 미상":top==null||bottom==null?"존 경계 미상":"포수 시점 · 투구 순서"}</figcaption>
  </figure>;
}

function Sequence({p,pa,select}:{p:Pitch;pa:Pitch[];select:Select}) {
  const box=useRef<HTMLDivElement>(null);
  useEffect(()=>{
    const parent=box.current;
    const el=parent?.querySelector<HTMLElement>('[aria-current="true"]');
    if(!el||!parent) return;
    const dx=el.getBoundingClientRect().left-parent.getBoundingClientRect().left;
    const inset=parent.children[0].clientWidth;
    if(dx<inset) parent.scrollLeft+=dx-inset;
    else if(dx+el.clientWidth>parent.clientWidth) parent.scrollLeft+=dx+el.clientWidth-parent.clientWidth;
  },[p]);
  const changed=unique(pa.map(q=>q.pitcher_id)).length>1;
  return <div>
    <div className="gl-sequence" ref={box} role="group" aria-label="타석 전체 비교">
      <div className="gl-seq-label"><span>순서</span>{changed&&<span>투수</span>}<span>최적화</span><span>패턴</span><b>실제</b><span>결과</span></div>
      {pa.map(q=><button key={q.raw_record_id} className="gl-seq" aria-current={q===p} onClick={()=>select(q)}>
        <span>{q.pa_pitch_seq}구</span>{changed&&<span>{q.pitcher_name}</span>}
        <span>{pitch(q.opt)}</span><span>{pitch(q.pred)}</span>
        <b>{q.pitch_type||pitch(q.code)}</b><span>{result(q)}</span>
      </button>)}
    </div>
    <div className="gl-final"><span>타석 결과</span><strong>{paResult(p)}</strong></div>
  </div>;
}

function LivePitch({p,pa,select,prev,next,onPlayer}:{p:Pitch;pa:Pitch[];select:Select;prev?:Pitch;next?:Pitch;onPlayer:Props["onPlayer"]}) {
  return <section className="gl-live" aria-label="투구 시퀀스">
    <div className="gl-match">
      <div>
        <button onClick={()=>onPlayer("pitcher",p.pitcher_id)}>{p.pitcher_name}<ArrowUpRight size={14}/></button>
        <small>{hand(p.pitcher_throws)}투 · 이전 {fmt(p.today)}구</small>
      </div>
      <i>vs</i>
      <div>
        <button onClick={()=>onPlayer("batter",p.batter_id)}>{p.batter_name}<ArrowUpRight size={14}/></button>
        <small>{hand(p.batter_bats)}타 · {p.count_before}</small>
      </div>
    </div>
    <div className="gl-stage">
      <Zone p={p} pa={pa} select={select}/>
      <div className="gl-observation" aria-live="polite">
        <span>{inning(p)} · 타석 {p.pa_pitch_seq}구</span>
        <strong>{p.pitch_type||pitch(p.code)}</strong>
        <b>{fmt(p.speed_kmh)} <small>km/h</small></b>
        <em>{result(p)}</em>
        <span>관측 RV {p.valid?rv(p.rv6):"—"}</span>
      </div>
    </div>
    <div className="gl-skip">
      <button className="gl-btn" aria-keyshortcuts="ArrowLeft" onClick={()=>prev&&select(prev)} disabled={!prev}><ChevronLeft size={16}/>앞 공</button>
      <button onClick={()=>onPlayer("catcher",p.catcher_id)} disabled={!p.catcher_id}>포수 {p.catcher_name||"—"}<ArrowUpRight size={13}/></button>
      <button className="gl-btn" aria-keyshortcuts="ArrowRight" onClick={()=>next&&select(next)} disabled={!next}>다음 공<ChevronRight size={16}/></button>
    </div>
    <Sequence p={p} pa={pa} select={select}/>
  </section>;
}

function Comparison({p,cs}:{p:Pitch;cs:Candidate[]}) {
  const extent=Math.max(.0001,...cs.map(c=>Math.abs(c.m5??0)));
  const actual=cs.find(c=>c.code===p.code);
  const opt=cs.find(c=>c.code===p.opt), pred=cs.find(c=>c.code===p.pred);
  const diff=actual?.m5==null||opt?.m5==null?null:actual.m5-opt.m5;
  const scored=!!(p.cross && p.opt && p.pred && p.code && !p.reason);
  const optMatch=p.code===p.opt, predMatch=p.code===p.pred;
  return <section className="gl-comparison">
    <div className="gl-line">
      <h2>구종별 비교</h2>
      {scored?<div className="gl-matches" role="group" aria-label="최적화·패턴·통합 판단" aria-live="polite">
        <span title={labels.O} className={optMatch?"ink-O":""}>{optMatch&&<Check size={14} aria-hidden/>}최적화 {optMatch?"일치":"불일치"}</span>
        <span title={labels.P} className={predMatch?"ink-P":""}>{predMatch&&<Check size={14} aria-hidden/>}패턴 {predMatch?"일치":"불일치"}</span>
        <span className={optMatch||predMatch?"gl-isdata":"ink-I"}>통합 <strong>{optMatch||predMatch?"DATA":labels.I}</strong></span>
      </div>:<strong>평가 제외</strong>}
    </div>
    {!scored && <p className="gl-caption">{p.reason||"분류에 필요한 관측 정보가 부족합니다."}</p>}
    <div className="gl-caption">기대 RV는 1구당 점수입니다. 낮을수록 투수에게 유리합니다.</div>
    <table className="gl-comparison-table">
      <colgroup><col/><col/><col/><col/></colgroup>
      <thead><tr>
        <th>구종</th>
        <th>기대 RV · 순위<div className="gl-axis"><span>−</span>0<span>+</span></div></th>
        <th>선택 확률<div className="gl-axis"><span>0</span><span>100%</span></div></th>
        <th>실제</th>
      </tr></thead>
      <tbody>{cs.map(c=>{
        const value=c.m5==null?null:c.m5/extent*50;
        return <tr key={c.code} data-actual={c===actual}>
          <th scope="row"><Dot code={c.code}/></th>
          <td>
            <div className="gl-read"><span>{c.rv_rank==null?"—":c.rv_rank+"위"}</span><b>{rv(c.m5)}</b></div>
            <div className="gl-bar gl-rv" aria-hidden>{value!=null&&<i style={{left:50+Math.min(0,value)+"%",width:Math.abs(value)+"%"}}/>}</div>
            {c===opt && <strong className="gl-top">모델 추천</strong>}
          </td>
          <td>
            <div className="gl-read"><span/>{pct(c.pattern)}</div>
            <div className="gl-bar gl-prob" aria-hidden>{c.pattern!=null&&<i style={{width:c.pattern*100+"%"}}/>}</div>
            {c===pred && <strong className="gl-top">최다 예측</strong>}
          </td>
          <td>{c===actual&&<span aria-label="실제 선택" className="gl-mark">◆</span>}</td>
        </tr>;
      })}
      {!actual&&<tr data-actual="true"><th scope="row"><Dot code={p.code}/></th><td colSpan={2}>사전 후보 밖</td><td>◆</td></tr>}
      </tbody>
    </table>
    {actual && <div className="gl-facts">
      <span>실제 구종 − 추천 RV <b>{rv(diff)}</b></span>
      <span>최대 − 실제 확률 <b>{pp(pred?.pattern,actual.pattern)}</b></span>
      <span>상황 표본 <b>{fmt(actual.cell_n)}구</b></span>
      <span>기대 RV 95% 구간 <b>{interval(actual)}</b></span>
    </div>}
    <details className="gl-detail">
      <summary>추천 기준과 추정 근거</summary>
      <p>위 순위는 기대 RV 기준입니다. 모델 추천은 실행 후보 중 불확실성·희소성 등을 반영한 조정 점수가 가장 낮은 구종입니다. 던지지 않은 공의 결과는 알 수 없습니다.</p>
      <div className="gl-scroll">
        <table className="gl-stats">
          <thead><tr>{["구종","최종 순위","조정 점수","기대 RV 95% 구간","과거 투구","상황 표본","유효 경기","자료 지지"].map(k=><th key={k}>{k}</th>)}</tr></thead>
          <tbody>{cs.map(c=><tr key={c.code} data-actual={c===actual}>
            <th scope="row">{pitch(c.code)}</th><td>{fmt(c.rank)}</td><td>{rv(c.score)}</td>
            <td>{interval(c)}</td><td>{fmt(c.n)}</td><td>{fmt(c.cell_n)}</td><td>{fmt(c.ess,1)}</td>
            <td>{c.support==null?"—":c.support?"충족":"부족"}</td>
          </tr>)}</tbody>
        </table>
      </div>
      <p>상황 표본은 같은 투수·구종·타자 좌우·카운트의 과거 투구입니다. 유효 경기 수는 경기별 표본 쏠림을 반영합니다. 자료 지지는 별도 진단 기준인 조건부 확률 2% 이상과 상황 표본 3구 이상을 함께 적용합니다.</p>
    </details>
  </section>;
}

function Perspective({p,cs,role,onRole,onPlayer}:{p:Pitch;cs:Candidate[];role:Role;onRole:Props["onRole"];onPlayer:Props["onPlayer"]}) {
  const pid=p[(role+"_id") as "pitcher_id"|"catcher_id"|"batter_id"];
  const name=p[(role+"_name") as "pitcher_name"|"catcher_name"|"batter_name"];
  const info={
    pitcher:{
      head:["기대 RV","실행 가능성","과거 평균 구속","당일 투구","구속 변화","위치 산포 변화"],
      cells:(c:Candidate)=>[rv(c.m5),c.eligible==null?"—":!c.eligible?"제한":c.limited?"후보 복원":"가능",fmt(c.speed,1),fmt(c.today_n),fmt(c.delta_speed,1,true),fmt(c.delta_spread,2,true)],
      context:"1구당 RV · 구속 km/h · 위치 산포 ft",
      note:"구속과 산포는 당일 직전까지의 값에서 과거 평균을 뺀 변화입니다. 실행 가능한 구종이 없으면 후보를 복원합니다. 변화값이 없는 경우 —로 표시합니다."
    },
    catcher:{
      head:["포수 제외","포수 포함","확률 변화","상황별 구사율","직전 구종 조합 수","타석 내 노출"],
      cells:(c:Candidate)=>[pct(c.pattern_no_catcher),pct(c.pattern_with_catcher),pp(c.pattern_with_catcher,c.pattern_no_catcher),pct(c.situ),!p.lag1||p.lag1==="-"?"—":fmt(c.pair_n),fmt(c.exp_pa)],
      context:(!p.lag1||p.lag1==="-"?"선행 투구 없음":"직전 "+pitch(p.lag1)+" · "+(p.prev_result?.replace(/^\s*\d+구\s*/,"")||"—"))+" / "+bases(p)+" · "+p.count_before,
      note:"포수·배터리 정보를 넣기 전후의 진단용 선택 확률입니다. 차이를 포수의 인과 효과로 볼 수 없으며 사인·거부 여부는 모릅니다. 상황별 구사율은 투수·타자 좌우·카운트 기준입니다."
    },
    batter:{
      head:["예상 확률","이전 타석 노출","같은 타석 노출","정규시즌 표본","스윙률","헛스윙률","타자 기대 RV"],
      cells:(c:Candidate)=>[pct(c.pattern),fmt(c.prior_pa),fmt(c.exp_pa),fmt(c.history_n),pct(c.history_swing),pct(c.history_whiff),rv(c.v5_bat_intrinsic_rv)],
      context:"정규시즌 투구당 비율 · 타자 RV는 1구당 점수로 높을수록 유리 · 이번 반응 "+result(p),
      note:"타자 기대 RV는 이전 타자 전용 모형의 구종별 추정치로, 추천에 쓰인 투수 기대 RV와 산식이 다릅니다. 노출은 이 경기에서 같은 투수와 맞선 이전 타석과 현재 타석의 직전까지로 구분합니다. 선택 확률은 모형의 예측이며 타자의 실제 예상은 알 수 없습니다."
    }
  }[role];
  return <section className="gl-perspective">
    <div className="gl-line">
      <div role="group" aria-label="관점 전환" className="gl-roles">
        {(Object.keys(roles) as Role[]).map(r=><button key={r} aria-pressed={r===role} onClick={()=>onRole(r)}>{roles[r]}</button>)}
      </div>
      <button className="gl-player" onClick={()=>onPlayer(role,pid)} disabled={!pid}>{name||"—"}<ArrowUpRight size={14}/></button>
    </div>
    <div className="gl-context">{info.context}<Hint title={roles[role]+" 관점 지표 설명"}>{info.note}</Hint></div>
    <div className="gl-scroll">
      <table className="gl-stats gl-role-table">
        <thead><tr><th>구종</th>{info.head.map(t=><th key={t}>{t}</th>)}</tr></thead>
        <tbody>{cs.map(c=><tr key={c.code} data-actual={p.code===c.code}>
          <th scope="row"><Dot code={c.code}/></th>
          {info.cells(c).map((v,i)=><td key={i} data-label={info.head[i]}>{v}</td>)}
        </tr>)}</tbody>
      </table>
    </div>
  </section>;
}

export function GameLab({data,game,id,role,onPitch,onRole,onPlayer}:Props) {
  const all=data?.game===game?data.pitches:empty;
  const index=Math.max(0,all.findIndex(q=>q.raw_record_id===id));
  const p=all[index];
  const select=(q:Pitch)=>onPitch(game,q.raw_record_id);
  useEffect(()=>{
    function move(e:KeyboardEvent) {
      if(e.defaultPrevented||e.isComposing||e.metaKey||e.altKey||e.ctrlKey||e.shiftKey||
        (e.target instanceof Element && e.target.closest("input,textarea,select,[contenteditable=true],dialog"))) return;
      const q=e.key==="ArrowLeft"?all[index-1]:e.key==="ArrowRight"?all[index+1]:undefined;
      if(q){e.preventDefault();onPitch(game,q.raw_record_id);}
    }
    window.addEventListener("keydown",move);
    return ()=>window.removeEventListener("keydown",move);
  },[game,all,index,onPitch]);
  const pa=useMemo(()=>p?all.filter(q=>q.pa_id===p.pa_id):empty,[p,all]);
  const cs=useMemo(()=>[...(p?.candidates??[])].sort((a,b)=>(a.rv_rank??Infinity)-(b.rv_rank??Infinity)),[p]);
  return <div className="gl-game">
    <div className="gl-toolbar">
      <div className="gl-games" role="group" aria-label="한국시리즈 경기 선택">
        {[1,2,3,4,5].map(n=><button key={n} aria-pressed={game===n} onClick={()=>n!==game&&onPitch(n,"")}>{n}차전</button>)}
      </div>
      {p&&<>
        <div className="gl-date">{String(p.game_date??"—").slice(0,10).replace(/-/g,".")} · {p.stadium} <span>{p.game_pitch_seq} / {all.length}구</span></div>
        <Share id={p.raw_record_id}/>
      </>}
    </div>
    {!p?<div role="status" className="gl-loading">경기 자료를 불러오는 중입니다.</div>:<>
      {id&&id!==p.raw_record_id&&<p role="status">지정한 투구를 찾을 수 없어 경기 첫 공을 표시합니다.</p>}
      <div className="gl-workspace">
        <Timeline key={game} p={p} all={all} select={select}/>
        <LivePitch p={p} pa={pa} select={select} prev={all[index-1]} next={all[index+1]} onPlayer={onPlayer}/>
        <Comparison p={p} cs={cs}/>
        <Perspective p={p} cs={cs} role={role} onRole={onRole} onPlayer={onPlayer}/>
      </div>
    </>}
  </div>;
}
