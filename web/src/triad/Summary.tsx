import React,{useState} from "react";
import {ArrowDown,ArrowUpRight,ChevronRight,NotebookText} from "lucide-react";
import {type Group,type Role,pitchName,fmt} from "./shared";
import "./summary72.css";

type Value=number|null;
type Cross="opt"|"both"|"pred"|"neither";
type Period="league"|"roster"|"ks";
type Tab="pitch"|"pa"|"rv"|"choice";
type Kind=Group|"NO"|"NP"|"D";
type Metric={
  group:Kind|Cross; obp:Value; slg:Value; rv_rank:Value; rv_gap:Value; pattern:Value; prob_gap:Value; pattern_rank:Value; surprise:Value; n:number; pa:number; ab:number; obp_den:number; swings:number;
  whiff:Value; whiff_swing:Value; ball:Value; strike:Value; inplay:Value;
  avg:Value; ops:Value; k:Value; walk:Value; rv:Value; rv_lo:Value; rv_hi:Value; expected:Value; residual:Value;
  hits:number; total_bases:number; bb_count:number; k_count:number; inplay_count:number; whiff_count:number; strike_count:number; ball_count:number;
};
type Cohort={n:number;total:number;invalid:Record<string,number>;games:number;cross:Record<Cross,number>;same_top:number;union:number;metrics:Metric[];detail:Metric[]};
type Home={
  overlap:Record<Period,Cohort>;
  arms:{id:string;name:string;team:string;n:number;cross:number[]}[];
  cases:{raw_record_id:string;series_game:number;inning:number;top_bot:string;count_before:string;pitcher_name:string;batter_name:string;opt:string;pred:string;code:string}[];
};
type Props={home:Home;onPitch:(game:number,id:string)=>void;onPlayer:(r:Role,id:string)=>void;onArchive:()=>void;research?:(scope:Period)=>React.ReactNode};
const crossKeys:Cross[]=["opt","both","pred","neither"];
const names:Record<Kind|Cross,string>={O:"최적화 일치",NO:"최적화 불일치",P:"패턴 일치",NP:"패턴 불일치",D:"DATA",I:"INTUITION",opt:"최적화만",both:"공통 일치",pred:"패턴만",neither:"모두 불일치"};
const colors:Record<Kind|Cross,string>={O:"O",P:"P",I:"I",D:"D",NO:"N",NP:"N",opt:"O",both:"overlap",pred:"P",neither:"I"};
const periodName:Record<Period,string>={league:"정규 전체",roster:"정규 · KS 출전 투수",ks:"한국시리즈"};
const tabName:Record<Tab,string>={pitch:"투구 결과",pa:"타석 종료",rv:"실점 가치",choice:"선택 근거"};
const signed=(v:Value,d=2)=>v==null?"—":(v>0&&v>=.5/10**d?"+":"")+fmt(Math.abs(v)<.5/10**d?0:v,d);
const scale=(v:Value)=>v==null?null:v*100;
const pct=(v:Value)=>v==null?"—":fmt(v*100,2)+"%";
const share=(n:number,total:number)=>total>0?pct(n/total):"—";
const sample=(x:Cohort)=>fmt(x.n)+"구";
function Ballpark(){
 return <svg className="park-art" viewBox="0 0 510 162" fill="none" aria-hidden>
   <defs>
     <linearGradient id="stadiumblue" x1="0" y1="0" x2="0.8" y2="1">
       <stop stopColor="#113f9e"/><stop offset="1" stopColor="#2778ee"/>
     </linearGradient>
     <pattern id="mow" width="35" height="40" patternTransform="skewX(-27)" patternUnits="userSpaceOnUse">
       <rect width="17.5" height="40" fill="#fff" opacity=".085"/>
     </pattern>
     <pattern id="seats" width="7" height="5" patternUnits="userSpaceOnUse"><rect width="3" height="2" rx="1" fill="#6894e4"/></pattern>
   </defs>
   <g fill="currentColor" opacity=".12">{[45,27,37,20,15,45,25,50,75,32,38,29,54,26,43,71,45,34,64,55,35,26].map((h,i)=><path key={i} d={"M"+(60+i*21)+" 96v-"+h+"h18v"+h+"z"}/>)}</g>
   <g stroke="currentColor" strokeWidth="1.5" opacity=".58">{[110,423].map(x=><g key={x} transform={"translate("+x+" 17)"}>
    <path d="M-3 15 -7 63 M3 15 7 63M-4 23 5 35 -6 48 6 61M4 23 -5 35 6 48 -6 61"/>
    <rect x="-18" y="0" width="36" height="16" rx="2" fill="var(--paper)"/>
    {Array.from({length:10},(_,i)=><circle key={i} cx={-13+(i%5)*6.5} cy={i<5?5:11} r="1.5" fill="currentColor"/>)}
   </g>)}</g>
   <path d="M58 107 Q80 51 240 43H316Q469 49 498 107L423 162H131Z" fill="var(--parkseat)"/>
   <path d="M58 107 Q80 51 240 43H316Q469 49 498 107L423 162H131Z" fill="url(#seats)"/>
   <path d="M70 109Q112 42 392 64Q454 74 488 110M72 119Q123 57 381 75Q448 80 483 119" stroke="#fff" opacity=".75" strokeWidth="2"/>
   <path d="M236 62V25H324V62Z" fill="#102e65" stroke="#5681cd" strokeWidth="2"/>
   <g fill="#e7effc">{Array.from({length:18},(_,i)=><rect key={i} x={246+(i%9)*8} y={35+Math.floor(i/9)*9} width="4" height="5" fill={i%4?"#f5fbff":"#ffc976"}/>)}</g>
   <path d="M83 125L93 107Q141 69 277 70Q426 70 470 107L480 125 394 161H167Z" fill="#152e63"/>
   <path d="M86 121Q124 80 277 80Q424 80 475 121L384 162H169Z" fill="url(#stadiumblue)"/>
   <path d="M86 121Q124 80 277 80Q424 80 475 121L384 162H169Z" fill="url(#mow)"/>
   <path d="M279 151L191 121Q194 101 279 98Q359 100 366 121Z" fill="#95bffe"/>
   <path d="M279 148L211 125 279 104 347 125Z" fill="#2565c5" stroke="#fff" strokeWidth="1.4"/>
   <path d="M109 91L279 149 451 91M109 91V64M451 91V64" stroke="#fff" strokeWidth="1.4" strokeLinejoin="round"/>
   <ellipse cx="279" cy="125" rx="10" ry="3.6" fill="#aecfff"/>
   {[[279,148],[211,125],[279,104],[347,125]].map(([x,y])=><path key={x+"-"+y} d={"M"+x+" "+(y-2.5)+"l6 2.5 -6 2.5 -6-2.5Z"} fill="white"/>)}
   <path d="M277 144 Q235 -12 24 46" stroke="currentColor" strokeWidth="1.6" strokeDasharray="4 5"/>
   <g transform="translate(144 37) rotate(-28)" stroke="#235dcc" strokeWidth="1.8">
     <circle r="21" fill="#fff"/>
     <path d="M-13-16Q3 0-13 16M13-16Q-3 0 13 16"/>
     {[-1,1].map(x=><path key={x} transform={"scale("+x+" 1)"} d="M-12-11l5-3m-3 8 6-2m-4 7h6m-7 5 6 2m-9 4 5 3" strokeWidth="1.5"/>)}
   </g>
 </svg>
}


function CrossStack({values}:{values:readonly number[]}) {
 const n=values.reduce((a,b)=>a+b,0);
 const description=crossKeys.map((k,j)=>names[k]+" "+fmt(values[j])+"구 ("+share(values[j],n)+")").join(" · ");
 return <span className="tri-stack s72-stack" role="img" title={description} aria-label={description}>
   {n>0&&crossKeys.map((k,j)=>values[j]>0?<span key={k} className={"seg-"+colors[k]} style={{width:values[j]/n*100+"%"}}/>:null)}
 </span>;
}
type Field=[string,(r:Metric)=>string];
const fields:Record<Tab,Field[]>={
 choice:[["평균 기대순위",r=>fmt(r.rv_rank,2)],["추천 대비 ΔRV",r=>signed(r.rv_gap,4)],["평균 예측 확률",r=>pct(r.pattern)],["최대와 차이 (%p)",r=>fmt(scale(r.prob_gap),2)],["평균 확률순위",r=>fmt(r.pattern_rank,2)],["Surprise (비트)",r=>fmt(r.surprise,2)]],
 rv:[["평가 투구",r=>fmt(r.n)],["100구당 RV",r=>signed(scale(r.rv))],["1구당 실제",r=>signed(r.rv,4)],["1구당 예상",r=>signed(r.expected,4)],["실제 − 예상",r=>signed(r.residual,4)]],
 pitch:[["투구",r=>fmt(r.n)],["스윙",r=>fmt(r.swings)],["헛스윙 / 투구",r=>pct(r.whiff)],["헛스윙 / 스윙",r=>pct(r.whiff_swing)],["스트라이크 / 투구",r=>pct(r.strike)],["볼 / 투구",r=>pct(r.ball)],["인플레이 / 투구",r=>pct(r.inplay)]],
 pa:[["종료 타석",r=>fmt(r.pa)],["타수",r=>fmt(r.ab)],["출루율 분모",r=>fmt(r.obp_den)],["피타율",r=>fmt(r.avg,3)],["피출루율",r=>fmt(r.obp,3)],["피장타율",r=>fmt(r.slg,3)],["피OPS",r=>fmt(r.ops,3)],["삼진 / 타석",r=>pct(r.k)],["볼넷 / 타석",r=>pct(r.walk)]],
};

const tabs:Tab[]=["pitch","pa","rv","choice"];
type Design={title:string;groups:[Kind,Kind];rule:string};
const designs:Design[]=[
 {title:"OPTIMIZATION",groups:["O","NO"],rule:"최적화 추천 1위와 실제 구종"},
 {title:"PATTERN",groups:["P","NP"],rule:"선택 확률 1위와 실제 구종"},
 {title:"DATA vs INTUITION",groups:["D","I"],rule:"하나 이상 일치 / 두 모델 모두 불일치"}
];
const tabHelp:Record<Tab,string>={
 pitch:"스트라이크는 카운트에 반영된 투구입니다. 헛스윙률은 투구당과 스윙당으로 나눴습니다.",
 pa:"타석을 끝낸 마지막 투구 기준입니다. 피타율·피장타율은 타수, 삼진율·볼넷률은 종료 타석을 분모로 합니다.",
 rv:"예상 RV는 실제 구종에 대한 투구 전 예측입니다. 실제 − 예상이 음수이면 예상보다 투수에게 유리했습니다.",
 choice:"실제 구종의 평균 순위와 확률입니다. ΔRV는 실제 구종과 추천 구종의 예상 RV 차이이며 Surprise는 선택 확률에 −log₂를 적용한 값입니다."
};
const metric=(s:Cohort,k:Kind)=>s.metrics.find(r=>r.group===k)!;
const short=(k:Metric["group"])=>k==="O"||k==="P"?"일치":k==="NO"||k==="NP"?"불일치":names[k];
const pctBar=(v:number,n:number)=>n>0?100*v/n+"%":"0%";
function Measures({rows,tab}:{rows:Metric[];tab:Tab}){
 return <div className="tri-scroll">
  <table className="tri-table s72-metrics">
   <thead><tr><th>{tab==="pa"?"종료구 기준":tabName[tab]}</th>
     {rows.map(r=><th key={r.group} className={"ink-"+colors[r.group]}>{short(r.group)}</th>)}
   </tr></thead>
   <tbody>{fields[tab].map(([title,value])=><tr key={title}><th scope="row">{title}</th>{rows.map(r=><td key={r.group}>{value(r)}</td>)}</tr>)}</tbody>
  </table>
 </div>;
}
function Plot({rows,extent}:{rows:Metric[];extent:number}){
 const pos=(v:number)=>50+50*v*100/extent+"%";
 return <div className="s72-plot" aria-label="100구당 실제 RV와 95% 신뢰구간">
  {rows.map(r=><div className="s72-rv" key={r.group}>
    <b className={"ink-"+colors[r.group]}>{short(r.group)}</b>
    <div className="tri-range" aria-hidden>
      {r.rv_lo!=null&&r.rv_hi!=null&&<span className={"seg-"+colors[r.group]} style={{left:pos(r.rv_lo),width:(r.rv_hi-r.rv_lo)*5000/extent+"%"}}/>}
      {r.rv!=null&&<b className={"seg-"+colors[r.group]} style={{left:pos(r.rv)}}/>}
    </div>
    <div><strong>{signed(scale(r.rv))}</strong><small>{signed(scale(r.rv_lo))} ~ {signed(scale(r.rv_hi))}</small></div>
  </div>)}
  <div className="s72-rv s72-ticks"><div/><div><span>−{extent}</span><span>0</span><span>+{extent}</span></div><div/></div>
 </div>;
}
function Experiment({design,s,refScope,extent,tab,compare}:{design:Design;s:Cohort;refScope:Cohort;extent:number;tab:Tab;compare:Period}){
 const rows=design.groups.map(k=>metric(s,k));
 const refs=design.groups.map(k=>metric(refScope,k));
 return <section className="s72-experiment">
   <h3>{design.title}</h3>
   <p className="s72-rule">{design.rule}</p>
   <div className="s72-sides">
     {rows.map(r=><div key={r.group}>
       <b className={"ink-"+colors[r.group]}>{names[r.group]}</b>
       <div><strong>{share(r.n,s.n)}</strong> <small>{fmt(r.n)}구</small></div>
     </div>)}
   </div>
   <div className="s72-bar" aria-hidden>{rows.map(r=><span key={r.group} className={"seg-"+colors[r.group]} style={{width:pctBar(r.n,s.n)}}/>)}</div>
   <div className="s72-reference">
     <span>{share(refs[0].n,refScope.n)}</span><span>{compare==="ks"?"한국시리즈":"정규 전체"}</span><span>{share(refs[1].n,refScope.n)}</span>
   </div>
   <Plot rows={rows} extent={extent}/>
   <div className="s72-reference s72-ref-rv">
     <span>{signed(scale(refs[0].rv))}</span><span>{compare==="ks"?"한국시리즈":"정규 전체"} · RV / 100구</span><span>{signed(scale(refs[1].rv))}</span>
   </div>
   <Measures rows={rows} tab={tab}/>
 </section>;
}
function Auxiliary({s,tab}:{s:Cohort;tab:Tab}){
 const detail=crossKeys.map(k=>s.detail.find(r=>r.group===k)!);
 return <details className="s72-extra">
   <summary>두 모델의 교차 분석 · {tabName[tab]}</summary>
   <div className="s72-cross">
     <div>
       <div className="s72-compare"><span>두 모델이 같은 구종을 1위로 선택</span><strong>{fmt(s.same_top)}구 · {share(s.same_top,s.n)}</strong></div>
       <div className="s72-compare"><span>두 모델 모두 실제 구종과 일치</span><strong>{fmt(s.cross.both)}구 · {share(s.cross.both,s.n)}</strong></div>
       <CrossStack values={crossKeys.map(k=>s.cross[k])}/>
       {crossKeys.map(k=><div className="s72-compare" key={k}><span><i className={"seg-"+colors[k]}/>{names[k]}</span><b>{fmt(s.cross[k])}구 · {share(s.cross[k],s.n)}</b></div>)}
     </div>
     <div>
       <Measures rows={detail} tab={tab}/>
       {tab!=="rv"&&<Measures rows={detail} tab="rv"/>}
     </div>
   </div>
 </details>;
}
function Roster({arms,onPlayer}:{arms:Home["arms"];onPlayer:Props["onPlayer"]}){
 const [team,filter]=useState("전체");
 const filtered=arms.filter(p=>team==="전체"||p.team===team);
 return <section>
    <div className="tri-title"><h2>한국시리즈 투수별 선택 <small>{filtered.length}명</small></h2>
      <div className="tri-toggle">{["전체",...Array.from(new Set(arms.map(r=>r.team)))].map(k=><button key={k} aria-pressed={team===k} onClick={()=>filter(k)}>{k==="SS"?"삼성":k}</button>)}</div>
    </div>
    <div className="s72-arm s72-head"><span>투수</span><span>투구 <ArrowDown size={12}/></span><span className="ink-O">최적화 일치</span><span className="ink-P">패턴 일치</span><span>DATA</span><span className="ink-I">INTUITION</span></div>
    {filtered.map(a=>{
      const [o,b,p,i]=a.cross;
      return <button className="s72-arm" key={a.id} onClick={()=>onPlayer("pitcher",a.id)}>
        <span><b>{a.name}</b> <small>{a.team==="SS"?"삼성":a.team}</small></span><span>{fmt(a.n)}</span>
        {[o+b,p+b,o+b+p,i].map((n,j)=><span key={j} title={fmt(n)+"구"}>
          <small>{["최적화 일치","패턴 일치","DATA","INTUITION"][j]}</small>
          {share(n,a.n)}
          <i aria-hidden><i className={"seg-"+["O","P","D","I"][j]} style={{width:pctBar(n,a.n)}}/></i>
        </span>)}
        <ChevronRight size={15}/>
      </button>;
    })}
 </section>;
}

export function Summary({home,onPitch,onPlayer,onArchive,research}:Props){
 const {overlap,arms,cases}=home;
 const [period,periodChange]=useState<Period>("ks");
 const [tab,change]=useState<Tab>("pitch");
 const s=overlap[period];
 const compare=period==="ks"?"league":"ks";
 const extent=Math.max(1,Math.ceil(100*Math.max(...s.metrics.flatMap(x=>[x.rv_lo,x.rv,x.rv_hi].map(n=>Math.abs(n??0))))));
 return <div className="tri-summary s72">
   <section className="tri-lead"><div><h1><span>무엇을 던져야 하는가.</span> <span>무엇을 던질 것인가.</span><br/><strong>실제로 무엇을 던졌는가.</strong></h1>
    <p>2026 KBO <i/> 정규시즌 720경기 · 221,538구 <i/> 한국시리즈 5경기 · 1,592구</p></div><Ballpark/></section>


   <div className="s72-heading">
     <div><h2>{periodName[period]} <span>{fmt(s.games)}경기 · {sample(s)}</span></h2></div>
     <div className="tri-toggle" role="group" aria-label="성과 비교 대상">
       {(["ks","league","roster"] as const).map(k=><button key={k} aria-pressed={k===period} onClick={()=>periodChange(k)}>{periodName[k]}</button>)}
     </div>
   </div>
   <div className="s72-controls">
     <div className="s72-unit">100구당 실제 RV · 95% 신뢰구간 <span>← 낮을수록 투수 유리</span></div>
     <div className="tri-tabs" role="group" aria-label="성과 지표">{tabs.map(k=><button key={k} aria-pressed={k===tab} onClick={()=>change(k)}>{tabName[k]}</button>)}</div>
   </div>
   <div className="s72-grid">
     {designs.map(design=><Experiment key={design.title} design={design} s={s} tab={tab} extent={extent} compare={compare} refScope={overlap[compare]}/>)}
   </div>
   <p className="tri-caveat">{tabHelp[tab]} INTUITION은 실제 심리적 직관을 측정한 값이 아닙니다.</p>
   <Auxiliary s={s} tab={tab}/>
   <details className="s72-extra">
     <summary>평가 기준과 제외 사유 · {fmt(s.total-s.n)}구 제외</summary>
     <p>같은 {sample(s)}를 세 기준으로 나눕니다. 최적화와 패턴은 상대 모델의 일치 여부와 무관하게 따로 집계합니다. 통합 비교의 DATA는 하나 이상 일치한 {fmt(s.union)}구로, 공통 일치한 공은 한 번만 셉니다.</p>
     <p>정규시즌은 6~10월의 시간순 검증 결과입니다. 정규시즌과 한국시리즈는 선수와 경기 상황 구성이 다릅니다. 한국시리즈는 학습에서 제외했으며 5경기뿐이라 불확실성이 큽니다. 같은 투구를 사용한 세 결과에는 중복이 있으며 관측 차이는 인과적 우열을 뜻하지 않습니다.</p>
     <p>패턴에서 벗어난 구종을 타자가 실제로 예상하지 못했는지는 확인할 수 없습니다. 기대 RV와 실제 RV는 공격팀 관점으로 양수이면 타자에게 유리합니다.</p>
     <p>{periodName[period]} {fmt(s.total)}구 중 {sample(s)} 평가 · {Object.entries(s.invalid).map(([k,n])=>k+" "+fmt(n)+"구").join(", ")||"제외 없음"}</p>
   </details>
   {research?.(period)}
   <div className="tri-pair tri-lower">
    <Roster arms={arms} onPlayer={onPlayer}/>
    <section><div className="tri-title"><h2>세 구종으로 갈린 선택</h2><span>경기별 첫 사례</span></div>
      <details className="tri-small"><summary>사례 선정 기준</summary><p>추천, 예측, 실제 구종이 모두 다르고 실제 구종의 과거 표본이 관측 지지 기준을 충족한 각 경기의 첫 투구입니다. 투구 결과를 기준으로 고르지 않았습니다.</p></details>
      {cases.map(x=><button className="tri-case" key={x.raw_record_id} onClick={()=>onPitch(x.series_game,x.raw_record_id)}>
        <span><b>{x.series_game}차전</b> {x.inning}회{x.top_bot==="TOP"?"초":"말"} · {x.count_before}<ArrowUpRight size={17}/></span>
        <strong>{x.pitcher_name} <small>vs</small> {x.batter_name}</strong>
        <span className="tri-picks"><span>모델 추천 <b>{pitchName(x.opt)}</b></span><span>패턴 예측 <b>{pitchName(x.pred)}</b></span><span>실제 <b>◆ {pitchName(x.code)}</b></span></span>
      </button>)}
      <button className="tri-link" onClick={onArchive}><NotebookText size={17}/> 날짜별 연구 게시판 <ChevronRight size={15}/></button>
    </section>
   </div>
 </div>
}
