import React, { useId } from "react";
import type { Pitch } from "./DecisionPitch";

// The field shows occupancy before the selected pitch. No trailed ball or intended location is inferred.
export function Field({ p }: { p: Pitch }) {
  const id = useId().replace(/:/g,"");
  const fill = (name: string) => "url(#"+id+name+")";
  const runners = [[202,103,p.on_1b],[145,53,p.on_2b],[88,103,p.on_3b]];
  const field = "M145 162 L26 58 Q145 -43 264 58 Z";
  return <svg viewBox="0 -17 290 198" className="h-full w-full" aria-hidden="true">
    <defs>
      <linearGradient id={id+"grass"} x1="0" x2="0.35" y1="0" y2="1">
        <stop stopColor="#41d4ae"/><stop offset="1" stopColor="#127864"/>
      </linearGradient>
      <linearGradient id={id+"clay"} x1=".25" x2=".8" y1="0" y2="1">
        <stop stopColor="#ffce90"/><stop offset="1" stopColor="#c87748"/>
      </linearGradient>
      <pattern id={id+"grassCut"} patternUnits="userSpaceOnUse" width="33" height="32" patternTransform="rotate(42)">
        <rect width="16" height="32" fill="white" opacity=".11"/>
      </pattern>
    </defs>
    <g fill="none" stroke="#7599e4" opacity=".3">
      <path d="M9 54 Q145 -71 281 54" strokeWidth="2" strokeDasharray="1 4"/>
      <path d="M16 54 Q145 -61 274 54" strokeWidth="7"/>
      <path d="M11 66 L145 180 279 66" strokeWidth="2"/>
    </g>
    <path d={field} transform="translate(0 5)" fill="#0b333a" stroke="#122b45" strokeWidth="9" strokeLinejoin="round"/>
    <path d={field} fill={fill("grass")} stroke="#81d5ca" strokeWidth="2" strokeLinejoin="round"/>
    <path d={field} fill={fill("grassCut")}/>
    <path d="M29 60 Q145 -36 261 60" fill="none" stroke="#e3af74" strokeWidth="4"/>
    <path d="M74 100 Q89 43 145 43 Q201 43 216 100 L145 162 Z" fill={fill("clay")}/>
    <path d="M145 61 192 103 145 145 98 103Z" fill="#168568"/>
    <path d="M145 61 192 103 145 145 98 103Z" fill={fill("grassCut")}/>
    <ellipse cx="145" cy="103" rx="11" ry="9" fill="#ecae73"/>
    <path d="M141 103h8" stroke="#fffbef" strokeWidth="2"/>
    <path d="M25 47 145 154 265 47 M88 103 145 53 202 103" fill="none" stroke="#fffcf2" strokeWidth="1.4"/>
    <path d="M138 149h14v7l-7 5-7-5z" fill="white"/>
    {runners.map(([x,y,on],i)=><g key={i} transform={"translate("+x+" "+y+")"}>
      {!!on && <circle r="15" fill="#ffe36b" opacity=".5"/>}
      <rect x="-6" y="-6" width="12" height="12" rx="1" transform="rotate(45)"
        fill={on?"#ffeb47":"#ffffff"} stroke={on?"#382812":"#795633"} strokeWidth={on?2:1}/>
      {!!on && <circle r="3.5" fill="#162e43"/>}
    </g>)}
  </svg>;
}

function Lights({label,n,max,color}: {label:string;n:number;max:number;color:string}) {
  return <div className="flex items-center gap-2" aria-label={label+" "+n}>
    <span className="w-3 text-sm font-bold">{label}</span>
    {Array.from({length:max},(_,j)=><span key={j} className="size-2.5 rounded-full"
      style={{background:j<n?color:"#ffffff26", boxShadow:j<n?"0 0 9px "+color+"55":undefined}}/>)}
  </div>;
}

// Fixed dates and home fields from the five KS game records.
const dates = ["11.03","11.04","11.06","11.07","11.08"];
export function Scoreboard({p,bases}: {p:Pitch;bases:string}) {
  const [b,s] = p.count_before.split("-").map(Number);
  const pitcherKT = (p.series_game<=2)===(p.top_bot==="TOP");
  const delta=p.score_diff_pitching_team;
  const team=pitcherKT?"KT":"삼성";
  return <section aria-label="투구 직전 경기 상황" className="score-strip">
    <div className="score-players">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm font-semibold text-blue-100">
        <span className="rounded-md bg-white/15 px-2 py-1 text-white">{p.series_game}차전</span>
        <span className="font-mono text-xs tracking-wide">2026.{dates[p.series_game-1]}</span>
        <span>{p.inning}회{p.top_bot==="TOP"?"초":"말"}</span>
        <span className="text-blue-200/75">/</span><span>타석 {p.pa_pitch_seq}구째</span>
      </div>
      <div className="mt-4 flex items-center gap-5">
        <div><p className="text-sm font-semibold text-blue-200">{team} · 투수</p>
          <h2>{p.pitcher_name}</h2></div>
        <span className="mt-4 font-black italic text-blue-200/70">VS</span>
        <div><p className="text-sm font-semibold text-blue-200">{pitcherKT?"삼성":"KT"} · 타자</p>
          <h2>{p.batter_name}</h2></div>
      </div>
      <p className="mt-3 text-sm text-blue-100">포수 <b className="text-white">{p.catcher_name || "미상"}</b>
        <span className="mx-3 text-blue-200/50">|</span>
        <span>{delta===0?"동점":team+" "+Math.abs(delta)+"점 "+(delta>0?"리드":"열세")}</span></p>
    </div>
    <div className="score-count">
      <div className="space-y-2">
        <Lights label="B" n={b} max={3} color="#5df5be"/>
        <Lights label="S" n={s} max={2} color="#ffda62"/>
        <Lights label="O" n={p.outs_before} max={2} color="#ff746d"/>
      </div>
      <p className="mt-3 text-sm font-semibold text-white">{b}볼 {s}스트라이크 · {p.outs_before}사</p>
    </div>
    <div className="score-field">
      <div className="score-diamond"><Field p={p}/></div>
      <div className="relative text-center text-sm font-semibold text-white">{bases}</div>
    </div>
  </section>;
}

export function Baseball({color}: {color:string}) {
  return <svg aria-hidden="true" viewBox="0 0 48 48" width="42" height="42" style={{color}}>
    <g transform="rotate(28 24 24)">
      <circle cx="24" cy="24" r="21" fill="currentColor" opacity=".09"/>
      <circle cx="24" cy="24" r="20" fill="none" stroke="currentColor" strokeWidth="2"/>
      <g stroke="currentColor" fill="none" strokeLinecap="round">
        <path d="M12 8Q27 24 12 40 M36 8Q21 24 36 40" strokeWidth="1.8"/>
        {[14,19,24,29,34].map((y,i)=>{
          const x=[16,18.5,19.5,18.5,16][i];
          return <path key={y} strokeWidth="1.5" d={"M"+(x-2)+" "+(y+1)+"l4 -2M"+(46-x)+" "+(y-1)+"l4 2"}/>;
        })}
      </g>
    </g>
  </svg>;
}
