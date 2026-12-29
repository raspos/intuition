import React,{Suspense,lazy,useEffect,useState} from "react";
import {ArrowLeft, Moon, Sun} from "lucide-react";
import type {MenuId} from "./context/FilterContext";
import type {Role} from "./triad/shared";
import {Summary} from "./triad/Summary";
import "./triad/triad.css";

const GameLab=lazy(()=>import("./triad/GameLab").then(m=>({default:m.GameLab})));
const PlayerLab=lazy(()=>import("./triad/PlayerLab").then(m=>({default:m.PlayerLab})));
const Method=lazy(()=>import("./triad/Method").then(m=>({default:m.Method})));
const History=lazy(()=>import("./History"));
const tabs={summary:"SUMMARY",game:"GAME LAB",player:"PLAYER LAB",method:"METHOD"} as const;
type Tab=keyof typeof tabs;
const roles:Role[]=["pitcher","catcher","batter"];
export const archives:Record<string,string>={summary:"날짜별 연구 게시판",strategy:"볼배합 전략 연구",decision:"경기 제약과 추천 검증",experiment:"데이터와 직관",casebook:"사례 보관함",perspective:"세 가지 관점",duel:"타자와의 대결",overview:"연구 현황",game:"이전 경기별 투구",pitcher:"투수 분석",catcher:"포수 분석",batter:"타자 분석",sequence:"볼배합 패턴",model:"이전 모형 검증",data:"원천 데이터"};
type Route={tab:Tab; game:number; id:string; role:Role; player:string; view:Role; archive:string};
function current():Route {
  const q=new URLSearchParams(location.search);
  const old=q.get("tab")||"summary", legacyRole=roles.find(r=>r===old);
  const role=legacyRole??roles.find(r=>r===q.get("role"))??"pitcher";
  const id=q.get("pitch")||q.get("raw_record_id")||"";
  const detail=old==="perspective"&&id;
  const tab:Tab=detail?"game":legacyRole?"player":Object.hasOwnProperty.call(tabs,old)?old as Tab:archives[old]?"method":"summary";
  const archive=tab==="method"?(old==="method"?q.get("archive")||"":old):"";
  const n=Number(q.get("game")||q.get("series_game")||q.get("series_games")?.split(",")[0]||1);
  return {tab,game:Number.isInteger(n)&&n>=1&&n<=5?n:1,id,role,
    player:q.get("player")||q.get(role+"_id")||"",view:roles.find(r=>r===q.get("view"))??"pitcher",
    archive:Object.hasOwnProperty.call(archives,archive)?archive:""};
}
function query(r:Route){
  const p=new URLSearchParams({tab:r.tab});
  if(r.tab==="game"){p.set("game",String(r.game));if(r.id)p.set("pitch",r.id);p.set("view",r.view)}
  if(r.tab==="player"){p.set("role",r.role);if(r.player)p.set("player",r.player)}
  if(r.archive)p.set("archive",r.archive);
  return "?"+p;
}
const cache=new Map<string,Promise<any>>();
function load(name:string){
  if(!cache.has(name))cache.set(name,fetch("./static-data/"+(name.startsWith("game_")?"triad_":"v72_")+name+".json?v=7.2").then(r=>{
    if(!r.ok)throw Error(String(r.status));return r.json()
  }).catch(err=>{cache.delete(name);throw err}));
  return cache.get(name)!;
}
function useBundle(name:string){
  const [state,set]=useState<{key:string;value?:any;error?:boolean}>({key:""});
  const [retry,setRetry]=useState(0);
  useEffect(()=>{
    if(!name)return;
    let active=true;
    load(name).then(value=>active&&set({key:name,value})).catch(()=>active&&set({key:name,error:true}));
    return ()=>{active=false};
  },[name,retry]);
  return {data:state.key===name?state.value:undefined,failed:state.key===name&&state.error,retry:()=>{set({key:""});setRetry(x=>x+1)}};
}
const Research=lazy(()=>import("./triad/Research").then(m=>({default:m.Research})));
function Experiments({scope}:{scope:string}){
 const [show,setShow]=useState(false);
 const {data,failed,retry}=useBundle(show?"method":"");
 return <div className="tri-method" style={{maxWidth:"100%",marginTop:"1rem"}}>
  <details onToggle={e=>setShow(e.currentTarget.open)}><summary>조건 보정 · 세부 분석 · 민감도</summary>
   {show&&(failed?<button className="tri-link" onClick={retry}>다시 불러오기</button>:<Suspense fallback={<p>분석표를 불러오고 있습니다.</p>}>{data?<Research scope={scope} data={data}/>:<p role="status">분석표를 불러오고 있습니다.</p>}</Suspense>)}
  </details></div>
}
function usePreference(k:string,on:string,off:string,cls:string){
  const [active,flip]=useState(()=>{try{return localStorage.getItem(k)===on}catch{return false}});
  useEffect(()=>{document.documentElement.classList.toggle(cls,active);try{localStorage.setItem(k,active?on:off)}catch{}},[active]);
  return [active,()=>flip(b=>!b)] as const;
}
function reloadHome(){
  const home = new URL("./", window.location.href);
  if (window.location.href !== home.href) {
    window.location.assign(home.href);
    return;
  }
  window.scrollTo(0, 0);
  window.location.reload();
}
function Mark(){
 return <svg aria-hidden viewBox="0 0 40 40" width="33" height="33">
    <circle cx="20" cy="20" r="19.6" fill="var(--blue)"/>
    <g transform="rotate(32 20 20)" fill="none" stroke="var(--paper)" strokeLinecap="round">
    {[0,180].map(a=><g key={a} transform={"rotate("+a+" 20 20)"}>
      <path d="M7.1 6.1 Q22 20 7.1 33.9" strokeWidth="1.65"/>
      <path d="m8.4 10.9 3.8-2.3m-.4 6.7 4.1-1.5m-3.4 6.5 4.2-.6m-5 5.2 4.1.8m-7.5 3.6 3.8 1.8" strokeWidth="1.5"/>
    </g>)}</g>
 </svg>
}
export default function App(){
 const [r,set]=useState(current);
 const [dark,toggle]=usePreference("intuition_lab_theme","dark","light","dark");
 const [large,font]=usePreference("intuition_lab_large_font","1","0","font-lg");
 const {data:home,failed,retry}=useBundle("home");
 const game=(r.id&&home?.games?.find((x:any)=>r.id.startsWith(x.prefix+":"))?.game)||r.game;
 const section=useBundle(r.archive||!home||r.tab==="summary"?"":r.tab==="player"?"players":r.tab==="game"?"game_"+game:"method");
 function nav(patch:Partial<Route>,replace=false){
   const next={...r,archive:"",game,...patch};
   const url=query(next);
   if(location.search!==url)window.history[replace?"replaceState":"pushState"](null,"",url);
   set(next);
   if(next.tab!==r.tab||!!next.archive!==!!r.archive)window.scrollTo(0,0);
 }
 useEffect(()=>{const pop=()=>set(current());window.addEventListener("popstate",pop);return ()=>window.removeEventListener("popstate",pop)},[]);
 useEffect(()=>{document.title=tabs[r.tab]+" · INTUITION LAB 7.2 · 2026 한국시리즈"},[r.tab]);
 const onPitch=(game:number,id:string)=>nav({tab:"game",game,id},r.tab==="game");
 const onPlayer=(role:Role,player:string)=>nav({tab:"player",role,player},r.tab==="player");
 const loading=<p className="tri-load" role="status">기록을 불러오고 있습니다.</p>;
 const err=failed||section.failed;
 return <div className="triad">
   <header className="tri-top"><div className="tri-width">
     <button className="tri-brand" onClick={reloadHome} aria-label="INTUITION LAB 홈"><Mark/><span>INTUITION <em>LAB</em></span></button>
     <nav aria-label="주요 메뉴">{(Object.keys(tabs) as Tab[]).map(k=><a key={k} href={query({...r,tab:k,archive:""})} aria-current={r.tab===k?"page":undefined}
         onClick={e=>{if(e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;e.preventDefault();nav({tab:k})}}>{tabs[k]}</a>)}</nav>
     <div className="tri-tools"><button onClick={font} aria-pressed={large} title={large?"기본 크기 16px":"큰 글자 18px"}>{large?"가−":"가+"}</button>
       <button onClick={toggle} aria-label={dark?"라이트 모드":"다크 모드"}>{dark?<Sun size={19}/>:<Moon size={19}/>}</button></div>
   </div></header>
   <main className="tri-width tri-main"><Suspense fallback={loading}>
    {err?<div className="tri-load" role="alert">자료를 불러오지 못했습니다. <button onClick={failed?retry:section.retry}>다시 불러오기</button></div>
     :r.archive?<><button onClick={()=>nav({tab:"method"})} className="tri-link"><ArrowLeft size={17}/> METHOD · 이전 연구 기록</button><History key={r.archive} view={r.archive as MenuId}/></>
     :!home?loading:r.tab==="summary"?<Summary research={scope=><Experiments scope={scope}/>} home={home} onPitch={onPitch} onPlayer={onPlayer} onArchive={()=>nav({tab:"method",archive:"summary"})}/>
     :!section.data?loading:r.tab==="game"?<GameLab data={section.data} game={game} id={r.id} role={r.view} onRole={view=>nav({view},true)} onPitch={onPitch} onPlayer={onPlayer}/>
     :r.tab==="player"?<PlayerLab data={section.data} role={r.role} player={r.player} onPlayer={onPlayer} onPitch={onPitch}/>
     :<Method data={section.data} home={home} archives={archives} open={(archive:string)=>nav({tab:"method",archive})}/>}
   </Suspense></main>
 </div>
}
