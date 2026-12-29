import React,{useState} from "react";
import {ArrowDown,ArrowUpRight, ChevronRight,NotebookText} from "lucide-react";
import {Group,Role,Stack,groupKeys,labels,pitchName,fmt} from "./shared";

type Metric={group:Group;n:number;pa:number;ab:number;swings:number;whiff:number;whiff_swing:number;ball:number;strike:number;avg:number;ops:number;k:number;walk:number;rv:number;rv_lo:number;rv_hi:number;expected:number;residual:number};
type Props={home:any;onPitch:(game:number,id:string)=>void;onPlayer:(r:Role,id:string)=>void;onArchive:()=>void};
const signed=(v:number,d=2)=>v==null?"—":(v>0?"+":"")+fmt(v,d);
const pct=(v:number)=>v==null?"—":fmt(v*100,1)+"%";
const rosterNames:Record<string,string>={league:"정규 전체",roster:"KS 출전 투수",ks:"한국시리즈"};
const explain={O:"모델 추천과 일치",P:"패턴 예측만 일치",I:"두 모델 모두 불일치"};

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

function Outcomes({s}:{s:any}){
 const [period,select]=useState("ks");
 const [metric,set]=useState("rv");
 const rows:Metric[]=s[period].metrics;
 const extent=Math.max(1,Math.ceil(Math.max(...rows.flatMap(x=>[Math.abs(x.rv_lo),Math.abs(x.rv_hi)]))*100));
 const pos=(v:number)=>50+50*v*100/extent+"%";
 return <section className="tri-results">
   <div className="tri-title"><h2>실제 성과</h2><select aria-label="성과 비교 대상" value={period} onChange={e=>select(e.target.value)}>
     {["ks","league","roster"].map(k=><option value={k} key={k}>{rosterNames[k]}</option>)}</select></div>
   <div className="tri-tabs">{[["rv","실점 가치"],["pitch","투구 결과"],["pa","타석 종료"]].map(([k,l])=><button key={k} aria-pressed={k===metric} onClick={()=>set(k)}>{l}</button>)}</div>
   {metric==="rv"?<>
     <div className="tri-axisnote">← 낮을수록 투수 유리 <span>RV / 100구 · 95% 신뢰구간</span></div>
     <div className="tri-rvplot">
       {rows.map(x=><div className="tri-rvrow" key={x.group}>
         <div><b className={"ink-"+x.group}>{labels[x.group]}</b><small>{fmt(x.n)}구</small></div>
         <div className="tri-range"><span className={"seg-"+x.group} style={{left:pos(x.rv_lo),width:(x.rv_hi-x.rv_lo)*5000/extent+"%"}}/>
           <b className={"seg-"+x.group} style={{left:pos(x.rv)}}/></div>
         <div><strong>{signed(x.rv*100)}</strong><small>{signed(x.rv_lo*100)} ~ {signed(x.rv_hi*100)}</small></div>
       </div>)}
       <div className="tri-rvrow tri-rvticks"><div/><div><span>−{extent}</span><b>0</b><span>+{extent}</span></div><div/></div>
     </div>
     <details className="tri-small"><summary>1구당 실제·예상 RV와 차이</summary>
       <table className="tri-table"><thead><tr><th>분류</th><th>실제</th><th>예상</th><th>실제 − 예상</th></tr></thead>
       <tbody>{rows.map(x=><tr key={x.group}><th>{labels[x.group]}</th><td>{signed(x.rv,4)}</td><td>{signed(x.expected,4)}</td><td>{signed(x.residual,4)}</td></tr>)}</tbody></table>
       <p>예상은 실제 구종에 대한 투구 전 예측입니다. 원래 RV의 부호를 유지했습니다. 신뢰구간은 경기 단위로 계산했으며 한국시리즈는 5경기입니다.</p></details>
   </>:<div className="tri-simple"><table className="tri-table"><thead><tr><th>{metric==="pa"?"종료구 기준":"투구 기준"}</th>{rows.map(x=><th key={x.group} className={"ink-"+x.group}>{labels[x.group]}</th>)}</tr></thead>
      <tbody>{(metric==="pa"?[["pa","종료 타석"],["ab","타수"],["avg","피타율"],["ops","피OPS"],["k","삼진율"],["walk","볼넷률"]]:[["n","투구"],["swings","스윙"],["whiff","헛스윙 / 투구"],["whiff_swing","헛스윙 / 스윙"],["strike","스트라이크 / 투구"],["ball","볼 / 투구"]]).map(([k,l])=><tr key={k}><th>{l}</th>{rows.map(row=>{
       const v=Number(row[k as keyof Metric]);return <td key={row.group}>{row[k as keyof Metric]==null?"—":["n","pa","ab","swings"].includes(k)?fmt(v):["avg","ops"].includes(k)?fmt(v,3):pct(v)}</td>})}</tr>)}</tbody></table>
       <p className="tri-small">{metric==="pa"?"각 타석 마지막 투구의 분류입니다. 투구 없이 끝난 타석은 제외했습니다.":"스트라이크는 카운트에 반영된 스트라이크입니다."}</p></div>}
 </section>
}

export function Summary({home,onPitch,onPlayer,onArchive}:Props){
 const [reg,change]=useState("league");
 const [team,filter]=useState("전체");
 const {scopes:s,arms,cases}=home;
 const ks=s.ks;
 return <div className="tri-summary">
   <section className="tri-lead"><div><h1><span>무엇을 던져야 하는가.</span> <span>무엇을 던질 것인가.</span><br/><strong>실제로 무엇을 던졌는가.</strong></h1>
    <p>2026 KBO <i/> 정규시즌 720경기 · 221,538구 <i/> 한국시리즈 5경기 · 1,592구</p></div><Ballpark/></section>
   <div className="tri-pair">
   <section className="tri-break">
    <div className="tri-title"><h2>한국시리즈 투구 선택</h2><span>{fmt(ks.n)}구</span></div>
    <Stack counts={ks.counts} large/>
    <div className="tri-three">{groupKeys.map((k,i)=><div key={k}><b className={"ink-"+k}>{labels[k]}</b><strong>{fmt(ks.counts[i])}<small>구</small></strong><span>{explain[k]}</span></div>)}</div>
    <p className="tri-caveat">INTUITION은 두 모델의 1위와 다른 선택을 뜻하며, 선수의 심리적 직관을 측정하지 않습니다.</p>
    <div className="tri-divider"/>
    <div className="tri-title"><h3>정규시즌과 비교</h3><div className="tri-toggle">{["league","roster"].map(k=><button key={k} aria-pressed={reg===k} onClick={()=>change(k)}>{rosterNames[k]}</button>)}</div></div>
    {[reg,"ks"].map(k=><div className="tri-comprow" key={k}><span>{k==="ks"?"한국시리즈":"정규시즌"}<small>{fmt(s[k].n)}구</small></span><Stack counts={s[k].counts} large/></div>)}
    <details className="tri-small"><summary>평가 제외 {fmt(s[reg].total-s[reg].n)}구 · 한국시리즈 {ks.total-ks.n}구</summary>
    <p>6~10월 {fmt(s[reg].total)}구 중 {Object.entries(s[reg].invalid).map(([k,n])=>k+" "+fmt(Number(n))+"구").join(", ")}를 제외했습니다. 두 모델 모두 일치한 공은 모델 추천에만 집계했습니다.</p></details>
   </section>
   <Outcomes s={s}/></div>
   <div className="tri-pair tri-lower">
    <section>
      <div className="tri-title"><h2>투수별 선택 <small>{arms.length}명</small></h2>
        <div className="tri-toggle">{["전체",...Array.from(new Set<string>(arms.map((r:any)=>r.team)))].map(k=><button key={k} aria-pressed={team===k} onClick={()=>filter(k)}>{k==="SS"?"삼성":k}</button>)}</div>
      </div>
      <div className="tri-arm tri-armhead"><span>투수</span><span>투구 <ArrowDown size={12}/></span><span>선택 비중</span><span className="ink-O">OPT</span><span className="ink-P">PAT</span><span className="ink-I">INT</span></div>
      {arms.filter((a:any)=>team==="전체"||a.team===team).map((a:any)=><button className="tri-arm" key={a.id} onClick={()=>onPlayer("pitcher",a.id)}>
        <span><b>{a.name}</b><small>{a.team==="SS"?"삼성":a.team}</small></span><span>{a.n}</span><Stack counts={a.counts}/>{a.counts.map((n:number,i:number)=><span key={i}>{fmt(n/a.n*100,1)}%</span>)}<ChevronRight size={15}/></button>)}
    </section>
    <section><div className="tri-title"><h2>세 구종으로 갈린 선택</h2><span>경기별 첫 사례</span></div>
      <details className="tri-small"><summary>사례 선정 기준</summary><p>추천, 예측, 실제 구종이 모두 다르고 실제 구종의 과거 표본이 관측 지지 기준을 충족한 각 경기의 첫 투구입니다. 투구 결과를 기준으로 고르지 않았습니다.</p></details>
      {cases.map((x:any)=><button className="tri-case" key={x.raw_record_id} onClick={()=>onPitch(x.series_game,x.raw_record_id)}>
        <span><b>{x.series_game}차전</b> {x.inning}회{x.top_bot==="TOP"?"초":"말"} · {x.count_before}<ArrowUpRight size={17}/></span>
        <strong>{x.pitcher_name} <small>vs</small> {x.batter_name}</strong>
        <span className="tri-picks"><span>모델 추천 <b>{pitchName(x.opt)}</b></span><span>패턴 예측 <b>{pitchName(x.pred)}</b></span><span>실제 <b>◆ {pitchName(x.code)}</b></span></span>
      </button>)}
      <button className="tri-link" onClick={onArchive}><NotebookText size={17}/> 날짜별 연구 게시판 <ChevronRight size={15}/></button>
    </section>
   </div>
 </div>
}
