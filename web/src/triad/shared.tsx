import React from "react";

export type Role="pitcher"|"catcher"|"batter";
export type Group="O"|"P"|"I";
export const labels={O:"OPTIMIZATION",P:"PATTERN",I:"INTUITION"};
export const groupKeys:Group[]=["O","P","I"];
const names:Record<string,string>={FF:"직구",SI:"투심",FC:"커터",SL:"슬라이더",CU:"커브",CH:"체인지업",FS:"포크",ST:"스위퍼",KN:"너클볼"};
const colors:Record<string,string>={FF:"#d6524a",SI:"#c56c23",FC:"#9170ad",SL:"#b49a24",CU:"#218fb1",CH:"#368b67",FS:"#008d8b",ST:"#c64f82",KN:"#70849b"};
export function pitchName(code?:string|null){return code?names[code]??code:"—";}
export function pitchColor(code?:string|null){return code?colors[code]??"#8290a5":"#8290a5";}
export const fmt=(n:number|null|undefined,d=0)=>n==null||!Number.isFinite(n)?"—":n.toLocaleString("en-US",{minimumFractionDigits:d,maximumFractionDigits:d});
export function Stack({counts,large=false}:{counts:readonly number[];large?:boolean}){
 const total=counts.reduce((a,b)=>a+b,0);
 const tip=counts.map((n,i)=>labels[groupKeys[i]]+" "+fmt(n)+"구"+(total?" ("+fmt(n/total*100,1)+"%)":"")).join(" · ");
 return <span role="img" aria-label={tip} title={tip} className={"tri-stack"+(large?" large":"")}>{total>0&&counts.map((n,i)=>n>0?<span className={"seg-"+groupKeys[i]} key={i} style={{width:(100*n/total)+"%"}}>{large&&n/total>.13?fmt(n/total*100,1)+"%":""}</span>:null)}</span>
}
export function Legend(){return <div className="tri-legend">{groupKeys.map(k=><span key={k}><i className={"seg-"+k}/>{labels[k]}</span>)}</div>}
