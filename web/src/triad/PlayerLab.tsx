import React, {useEffect, useRef, useState} from "react";
import {ArrowUpRight, ChevronLeft, ChevronRight, ListFilter, X} from "lucide-react";
import {type Role, type Group, labels, groupKeys, Stack, fmt, pitchName, pitchColor} from "./shared";
import "./player.css";

type Period = "ks" | "reg";
type Section = "group" | "response" | "context" | "count" | "pair" | "game" | "exposure" | "prob";
type Optional = number | null | undefined;
type Mix = {
  code:string; actual:number; opt:number; pred:number; mass:number; withC:Optional; noC:Optional;
};
type Stat = {
  n:number; total:number; counts:number[]; games?:number; refs?:number[]; types?:Mix[];
  excluded?:Record<string,number>; ci?:number[]; rv?:Optional; expected?:Optional; correct?:number;
  pattern?:Optional; withC?:Optional; noC?:Optional; swing?:Optional; swings?:number; whiff?:Optional;
  miss?:Optional; contact?:Optional; strike?:Optional; ball?:Optional; foul?:Optional; called?:Optional;
  inplay?:number; hits?:number; pa?:number; k?:number; bb?:number;
};
type Pair = {ks:Stat;reg:Stat};
type Row = Pair & {section:Section;label:string;otherId?:string;code?:string};
type Profile = Pair & {id:string;name:string;team:string;rows:Row[]};
type Pitch = {
  id:string; game:number; seq:number; inning:number; half:"TOP"|"BOT"; count:string;
  code:string; opt:string; pred:string; pitcher:string; batter:string; catcher:string; group:Group;
};
type Players = Record<Role,Profile[]> & {pitches:Pitch[]};
type Jump = (game:number,id:string)=>void;
type Props = {
  data:Players; role:Role; player:string; onPlayer:(role:Role,id:string)=>void; onPitch:Jump;
};
type LinkState = {title:string;refs:number[];code?:string};
type Open = (s:LinkState)=>void;
const roleNames = {pitcher:"투수",catcher:"포수",batter:"타자"};
const roles:Role[] = ["pitcher","catcher","batter"];
const periods:Period[] = ["ks","reg"];
const periodName = {ks:"한국시리즈",reg:"정규 6~10월"};
const pct = (x:Optional)=>x==null?"—":fmt(100*x,1)+"%";
const share = (x:Optional,n:number)=>x==null||!n?"—":pct(x/n);
const signed = (x:Optional,d=3)=>x==null?"—":(x>0&&Number(x.toFixed(d))>0?"+":"")+fmt(x,d);
const change = (a:Optional,b:Optional,n=1)=>a==null||b==null||!n?null:100*(a-b)/n;
const pp = (x:Optional)=>x==null?"—":signed(x,1)+"%p";
const amount = (n:Optional)=>n==null?"—":fmt(n)+"구";
const isSame = (a:Row,b:Row|null)=>a===b;
const team = (s:string)=>s==="SS"?"삼성":s;
const defaultPlayer = (players:Profile[],role:Role)=>(
  role==="pitcher"?players.find(x=>x.name==="고영표"):undefined
) ?? players[0];

function Tabs<T extends string>({items,current,set,label}:{items:[T,string][];current:T;set:(v:T)=>void;label:string}) {
  return <div className="pl-tabs" role="group" aria-label={label}>
    {items.map(([v,name])=><button type="button" aria-pressed={v===current} key={v}
      onClick={()=>set(v)}>{name}</button>)}
  </div>;
}
function Kind({code}:{code:string}) {
  return <span className="pl-kind"><i style={{background:pitchColor(code)}}/>{pitchName(code)}</span>;
}
function GroupName({k}:{k:Group}) {
  return <span className="pl-group"><i className={"seg-"+k}/>{labels[k]}</span>;
}
function Links({x,title,open,code}:{x:Stat;title:string;open:Open;code?:string}) {
  const refs=x.refs??[];
  return refs.length?<button type="button" className="pl-link" aria-label={title+" 한국시리즈 투구 목록"}
    onClick={()=>open({refs,title,code})}>KS <ArrowUpRight size={14}/></button>:<span aria-label="한국시리즈 대응 표본 없음">—</span>;
}
function Small({n}:{n:number}) {
  return n>0&&n<20?<span className="pl-small" aria-label="20구 미만 소표본">소표본</span>:null;
}

function PitchList({state,pitches,onPitch,close}:{state:LinkState;pitches:Pitch[];onPitch:Jump;close:()=>void}) {
  const ref=useRef<HTMLDialogElement>(null);
  const all=state.refs.map(i=>pitches[i]);
  const modes = (["code","opt","pred"] as const).map(k=>({
    k, label:{code:"실제",opt:"추천",pred:"패턴 1위"}[k], pool:all.filter(x=>x[k]===state.code),
  }));
  const [mode,setMode]=useState<string>(modes.find(x=>x.pool.length)?.k??"all");
  const rows=modes.find(x=>x.k===mode)?.pool??all;
  useEffect(()=>{
    const box=ref.current;
    box?.showModal();
    return ()=>box?.close();
  },[]);
  return <dialog ref={ref} onCancel={close} onClick={e=>{if(e.target===e.currentTarget)close();}}
    className="pl-dialog" aria-label="한국시리즈 투구 목록">
    <div>
      <div className="pl-head"><h3>한국시리즈 · {state.title}</h3>
        <button className="pl-icon" onClick={close} aria-label="목록 닫기"><X size={19}/></button></div>
      {state.code&&<Tabs label="해당 구종의 선택 주체" current={mode} set={setMode}
        items={[...modes.map(x=>[x.k,x.label+" "+fmt(x.pool.length)] as [string,string]),["all","조건 전체 "+fmt(all.length)]]}/>}
      <div className="pl-note">{amount(rows.length)} 중 한 공을 선택하면 경기 화면으로 이동합니다.</div>
      <div className="pl-log">
        {rows.map(p=><button key={p.id} onClick={()=>{close();onPitch(p.game,p.id);}}>
          <span><b>{p.game}차전</b> {p.inning}회{p.half==="TOP"?"초":"말"} · {p.seq}구</span>
          <span>{p.pitcher} 대 {p.batter} <small>{p.count}</small></span>
          <Kind code={p.code}/><GroupName k={p.group}/><ArrowUpRight size={15}/>
        </button>)}
        {!rows.length&&<p className="pl-note">해당 기준을 충족한 투구가 없습니다.</p>}
      </div>
    </div>
  </dialog>;
}

function Comparison({profile,period,setPeriod,open}:{profile:Profile;period:Period;setPeriod:(p:Period)=>void;open:Open}) {
  return <section className="pl-compare" aria-label="정규시즌과 한국시리즈 비교">
    <div className="pl-compare-line pl-column-names">
      <span>비교 기간</span><span>평가 투구</span><span>선택 비중</span>
      {groupKeys.map(k=><GroupName key={k} k={k}/>)}<span>실제 RV / 구</span><span>패턴 적중률</span><span/>
    </div>
    {periods.map(s=>{
      const stat=profile[s];
      return <div className="pl-compare-line" key={s} data-active={s===period}>
        <button type="button" className="pl-pick" aria-pressed={s===period} onClick={()=>setPeriod(s)}>
          {periodName[s]}</button>
        <span className="pl-n"><b>{amount(stat.n)}</b> · {stat.games??0}경기</span>
        <div className="pl-stack"><Stack counts={stat.counts}/></div>
        {groupKeys.map((k,i)=><span className="pl-group-count" key={k}>
          <GroupName k={k}/><span>{fmt(stat.counts[i])} <small>{share(stat.counts[i],stat.n)}</small></span>
        </span>)}
        <span className="pl-num"><small>실제 RV / 구 </small><b>{signed(stat.rv)}</b></span>
        <span className="pl-num"><small>패턴 적중 </small>{share(stat.correct,stat.n)}</span>
        <div className="pl-jump">{s==="ks"&&<Links x={stat} title={profile.name} open={open}/>}</div>
      </div>;
    })}
    <div className="pl-head pl-note">
      <span>실제 RV는 한 구당 득점 변화 · 낮을수록 투수 유리</span>
      <details><summary>평가 제외 {fmt(profile.reg.total-profile.reg.n+profile.ks.total-profile.ks.n)}구 · 집계 기준</summary>
        {periods.map(k=><p key={k}>{periodName[k]} 전체 {amount(profile[k].total)} · 제외 {amount(profile[k].total-profile[k].n)}
          {Object.entries(profile[k].excluded??{}).map(([why,n])=>" · "+why+" "+amount(n))}</p>)}
        <p>두 모델과 모두 일치하면 OPTIMIZATION에 한 번만 넣습니다. 패턴 적중률은 두 모델 동시 일치도 포함합니다.</p>
        <p>KS 링크는 해당 조건의 한국시리즈 투구를 엽니다. 정규시즌은 6~10월 시간순 검증 집계만 제공합니다.</p>
        <p>20구 미만은 소표본으로 표시합니다. 정규시즌의 관측 성과는 분모 5회 미만이면 숨깁니다. 대시는 자료 부족 또는 해당 표본 없음입니다.</p>
      </details>
    </div>
  </section>;
}

function Distribution({x,ks,open}:{x:Stat;ks:Stat;open:Open}) {
  const [unit,setUnit]=useState<"count"|"share">("count");
  const fields=["actual","opt","mass","pred"] as const;
  const rows=[...(x.types??[])].sort((a,b)=>b.actual-a.actual||b.opt-a.opt);
  return <div className="pl-dist">
    <div className="pl-head">
      <h3>구종 분포</h3>
      <Tabs label="분포 단위" items={[["count","구 수"],["share","비율"]]} current={unit} set={setUnit}/>
    </div>
    <div className="pl-over">
      <table aria-label="실제, 최적화 추천, 패턴 확률 합계와 1위 횟수 비교">
        <thead><tr><th>구종</th><th>● 실제</th><th>모델 추천</th><th>패턴 확률합</th><th>패턴 1위</th><th>추천 − 실제</th><th>경기</th></tr></thead>
        <tbody>{rows.map(m=>{
          const diff=m.opt-m.actual;
          const hasKS=ks.types?.some(t=>t.code===m.code);
          return <tr key={m.code}><th><Kind code={m.code}/></th>
            {fields.map(key=><td className={key==="actual"?"pl-actual":""} key={key}>
              <span className="pl-track"><i style={{background:pitchColor(m.code),width:Math.min(100,100*m[key]/x.n)+"%"}}/></span>
              {unit==="count"?fmt(m[key],key==="mass"?1:0):share(m[key],x.n)}
            </td>)}
            <td><strong className="pl-difference">{unit==="count"?signed(diff,0):pp(100*diff/x.n)}</strong></td>
            <td>{hasKS?<Links x={ks} title={pitchName(m.code)} open={open} code={m.code}/>:"—"}</td>
          </tr>;
        })}</tbody>
      </table>
    </div>
    <p className="pl-note">막대는 0~100% 공통 축입니다. 확률합은 각 구종의 선택 확률을 누적한 예상 구 수입니다.</p>
  </div>;
}

function Catcher({x,ks,open}:{x:Stat;ks:Stat;open:Open}) {
  const diff=change(x.withC,x.noC);
  return <div>
    <div className="pl-head"><h3>포수 정보와 선택 확률</h3><strong>{pp(diff)}</strong></div>
    <p className="pl-note">실제 구종의 평균 확률 변화 · 포함 − 제외</p>
    <div className="pl-over"><table aria-label="포수 정보 포함 전후의 평균 예측 확률">
      <thead><tr><th>구종</th><th>제외</th><th>포함</th><th>변화</th><th>경기</th></tr></thead>
      <tbody>{(x.types??[]).map(m=><tr key={m.code}>
        <th><Kind code={m.code}/></th><td>{share(m.noC,x.n)}</td><td>{share(m.withC,x.n)}</td>
        <td><b>{pp(change(m.withC,m.noC,x.n))}</b></td>
        <td>{ks.types?.some(t=>t.code===m.code)?<Links x={ks} title={pitchName(m.code)} open={open} code={m.code}/>:"—"}</td>
      </tr>)}</tbody>
    </table></div>
    <details className="pl-note"><summary>포수 정보 비교 기준</summary>
      <p>포수를 포함한 모형과 제외하고 다시 학습한 모형을 같은 투구에서 비교했습니다. 표는 각 구종의 확률합을 전체 평가 투구로 나눈 값입니다.</p>
      <p>선정된 패턴 모형과 구분한 진단입니다. 포수의 사인, 투수의 거부 여부와 포수 단독의 인과 효과는 알 수 없습니다.</p>
    </details>
  </div>;
}

function Batter({profile,period,open}:{profile:Profile;period:Period;open:Open}) {
  const [mode,setMode]=useState<"reaction"|"outcome">("reaction");
  const rows=profile.rows.filter(r=>r.section==="response"&&r[period].n).sort((a,b)=>b[period].n-a[period].n);
  return <div>
    <div className="pl-head"><h3>구종별 대응</h3><Tabs label="타격 지표" items={[["reaction","스윙"],["outcome","타격 결과"]]}
      current={mode} set={setMode}/></div>
    <div className="pl-over"><table aria-label="타자의 구종별 실제 타격 반응">
      <thead><tr><th>구종</th><th>투구</th>
        {mode==="reaction"?<><th>스윙</th><th>헛스윙</th><th>컨택</th></>:<><th>인플레이</th><th>안타</th><th>실제 RV</th></>}
        <th>경기</th></tr></thead>
      <tbody>{rows.map(r=>{
        const x=r[period];
        return <tr key={r.code}><th><Kind code={r.label}/></th><td>{fmt(x.n)}</td>
          {mode==="reaction"?<><td>{pct(x.swing)}</td><td>{pct(x.whiff)}</td><td>{pct(x.contact)}</td></>:
            <><td>{fmt(x.inplay)}</td><td>{fmt(x.hits)}</td><td>{signed(x.rv)}</td></>}
          <td><Links x={r.ks} title={pitchName(r.label)} open={open}/></td></tr>;
      })}</tbody>
    </table></div>
    <p className="pl-note">{mode==="reaction"?"스윙·헛스윙은 투구당, 컨택은 스윙당 비율입니다.":"안타는 종료구 기준 건수 · 실제 RV는 한 구당 득점 변화입니다."}</p>
  </div>;
}

function Results({profile,period,open,role}:{profile:Profile;period:Period;open:Open;role:Role}) {
  const [metric,set]=useState<"rv"|"pitch"|"pa">("rv");
  const batter=role==="batter";
  return <div>
    <div className="pl-head">
      <h3>{batter?"상대 투수의 선택과 결과":"선택별 실제 성과"}</h3>
      <Tabs label="성과 기준" items={[["rv","RV"],["pitch","투구"],["pa","종료구"]]} current={metric} set={set}/>
    </div>
    <div className="pl-over"><table aria-label="선택 분류에 따른 관측 결과">
      <thead><tr><th>분류</th><th>투구</th>
        {metric==="rv"?<><th>실제 RV</th><th>{batter?"평균 선택 확률":"예상 RV"}</th><th>95% 구간</th></>:
          metric==="pitch"?<><th>헛스윙</th><th>스트라이크</th><th>볼</th></>:
            <><th>종료구</th><th>삼진</th><th>볼넷</th></>}<th>경기</th></tr></thead>
      <tbody>{groupKeys.map(k=>{
        const pair=profile.rows.find(r=>r.section==="group"&&r.label===k);
        const x=pair?.[period];
        return <tr key={k}>
          <th><GroupName k={k}/></th><td>{fmt(x?.n??0)}</td>
          {metric==="rv"?<><td><b>{signed(x?.rv)}</b></td><td>{batter?pct(x?.pattern):signed(x?.expected)}</td>
            <td>{x?.ci?x.ci.map(v=>signed(v,3)).join(" ~ "):"—"}</td></>:
            metric==="pitch"?<><td>{pct(x?.whiff)}</td><td>{pct(x?.strike)}</td><td>{pct(x?.ball)}</td></>:
            <><td>{fmt(x?.pa)}</td><td>{fmt(x?.k)}</td><td>{fmt(x?.bb)}</td></>}
          <td>{pair?<Links x={pair.ks} title={labels[k]} open={open}/>:"—"}</td>
        </tr>;
      })}</tbody>
    </table></div>
    <p className="pl-note">{metric==="rv"?"한 구당 RV · 실제 평균의 경기 단위 95% 근사 구간. 한 경기만 있으면 생략합니다.":
      metric==="pitch"?"모든 비율은 투구당입니다.":"타석을 끝낸 공의 선택 분류별 건수입니다. 비투구 사건은 제외했습니다."}</p>
  </div>;
}

function frequent(x:Stat,k:"actual"|"opt"|"pred") {
  const first=x.types?.reduce((a,b)=>a[k]>=b[k]?a:b);
  if(!first)return "—";
  const tied=x.types?.filter(m=>m[k]===first[k])??[];
  return <span title={tied.map(v=>pitchName(v.code)).join(" · ")}>
    <Kind code={first.code}/>{tied.length>1?" 외 "+(tied.length-1):""} <small>{share(first[k],x.n)}</small>
  </span>;
}
function Breakdown({profile,period,role,open,onPlayer}:{
  profile:Profile;period:Period;role:Role;open:Open;onPlayer:Props["onPlayer"];
}) {
  const batter=role==="batter", catcher=role==="catcher";
  const options:[Section,string][] = [];
  if (batter)options.push(["exposure","반복 노출"],["prob","예측 가능성"]);
  if (catcher||batter)options.push(["pair",catcher?"배터리":"상대 투수"]);
  options.push(["context","상황"],["count","볼카운트"]);
  if (role==="pitcher")options.push(["pair","포수"]);
  if(period==="ks")options.push(["game","경기"]);
  const [tab,select]=useState<Section>(options[0][0]);
  const [kind,choose]=useState("");
  const [detail,set]=useState<Row|null>(null);
  const current=options.some(x=>x[0]===tab)?tab:options[0][0];
  const linkedRole=role==="pitcher"?"catcher":"pitcher";
  const choices=profile.rows.filter(r=>r.section==="response"&&r[period].n);
  const type=choices.some(r=>r.code===kind)?kind:"";
  const rows=profile.rows.filter(r=>r.section===current&&r[period].n&&
    (current!=="exposure"||(r.code??"")===type));
  const active=detail&&rows.includes(detail)?detail:null;
  const heading=options.find(x=>x[0]===current)?.[1];
  const filtered=current==="exposure"||current==="prob";
  return <section className="pl-breakdown">
    <div className="pl-head">
      <h3>{batter?"타자의 경험과 상대 선택":catcher?"배터리와 상황별 구사":"상황별 선택"}</h3>
      <Tabs items={options} label="분석 범위" current={current} set={v=>{select(v);set(null);}}/>
      {current==="exposure"&&<select aria-label="노출 구종" value={type} onChange={e=>choose(e.target.value)}>
        <option value="">전체 구종</option>
        {choices.map(r=><option key={r.label} value={r.label}>{pitchName(r.label)}</option>)}
      </select>}
    </div>
    <div className="pl-over"><table aria-label={heading+"별 투구 상세"}>
      <thead><tr><th>{current==="prob"?"실제 구종의 확률":heading}</th><th>투구</th>
        <th><span className="pl-compact-key">{groupKeys.map(k=><span key={k}><i className={"seg-"+k}/>{k}</span>)}</span></th>
        {batter?<><th>스윙</th><th>헛스윙</th><th>컨택</th><th>안타</th></>:
          <><th>실제 최다</th><th>추천 최다</th><th>패턴 1위 최다</th></>}
        <th>평균 확률</th><th>패턴 적중</th>{catcher&&<th>포수 포함 변화</th>}<th>실제 RV / 구</th><th>경기</th>
      </tr></thead>
      <tbody>{rows.map(row=>{
        const x=row[period];
        return <tr key={row.label+"-"+row.otherId} data-active={isSame(row,active)}>
          <th>{filtered?row.label:
            <button className="pl-drill" type="button" aria-expanded={row===active}
              onClick={()=>set(row===active?null:row)}>{row.label}<ListFilter size={14}/></button>}</th>
          <td>{fmt(x.n)}</td>
          <td><div className="pl-mini-stack"><Stack counts={x.counts}/><small>{x.counts.map(n=>fmt(n)).join(" · ")}</small></div></td>
          {batter?<><td>{pct(x.swing)}</td><td>{pct(x.whiff)}</td><td>{pct(x.contact)}</td><td>{fmt(x.hits)}</td></>:
            <><td>{frequent(x,"actual")}</td><td>{frequent(x,"opt")}</td><td>{frequent(x,"pred")}</td></>}
          <td>{pct(x.pattern)}</td><td>{share(x.correct,x.n)}</td>
          {catcher&&<td>{pp(change(x.withC,x.noC))}</td>}
          <td>{signed(x.rv)}</td><td><Links x={row.ks} title={row.label} open={open}/></td>
        </tr>;
      })}</tbody>
    </table></div>
    {!rows.length&&<p className="pl-note">이 조건에 해당하는 평가 투구가 없습니다.</p>}
    <div className="pl-note">
      {current==="pair"&&"한국시리즈에서 만난 조합만 비교합니다. "}
      {current==="context"&&"조건 간에 투구가 겹칩니다. "}
      {current==="exposure"&&"같은 구종의 앞선 횟수입니다. 이전 타석은 당일 같은 투수와 타자의 대결, 당일은 그 투수의 전체 상대 기준입니다. "}
      {current==="prob"&&"실제 구종에 부여한 모델 확률입니다. 타자의 예상은 관측되지 않았습니다. "}
      {batter&&"스윙·헛스윙은 투구당, 컨택은 스윙당 비율입니다. "}
      {!filtered&&"조건명을 누르면 해당 구종 분포를 확인할 수 있습니다. "}
      평균 확률은 실제 선택 구종 기준입니다.
    </div>
    {active&&<div className="pl-expanded">
      <div className="pl-head"><h3>{active.label} · {amount(active[period].n)} <Small n={active[period].n}/></h3>
        {active.otherId&&<button type="button" className="pl-link" onClick={()=>onPlayer(linkedRole,active.otherId!)}>
          {active.label} {roleNames[linkedRole]} 분석 <ArrowUpRight size={14}/></button>}
        <button type="button" className="pl-icon" aria-label="분포 닫기" onClick={()=>set(null)}><X size={17}/></button>
      </div>
      <div className={catcher?"pl-columns":""}>
        <Distribution x={active[period]} ks={active.ks} open={open}/>
        {catcher&&<Catcher x={active[period]} ks={active.ks} open={open}/>}
      </div>
    </div>}
  </section>;
}

export function PlayerLab({data,role,player,onPlayer,onPitch}:Props) {
  const [period,setPeriod]=useState<Period>("ks");
  const [links,open]=useState<LinkState|null>(null);
  const players=data?.[role]??[];
  const profile=players.find(x=>x.id===player)??defaultPlayer(players,role);
  const active=players.indexOf(profile);
  const step=(stepBy:number)=>onPlayer(role,players[(active+stepBy+players.length)%players.length].id);
  useEffect(()=>{open(null);},[role,player]);
  if (!profile)return <p>선수별 집계 자료가 없습니다.</p>;
  const stat=profile[period];
  return <div className="pl-root">
    <div className="pl-heading">
      <h1>선수별 분석</h1>
      <Tabs label="선수 역할" items={roles.map(r=>[r,roleNames[r]])} current={role}
        set={r=>{
          const chosen=data[r].find(x=>x.id===profile.id)??defaultPlayer(data[r],r);
          if(chosen)onPlayer(r,chosen.id);
        }}/>
      <div className="pl-select">
        <button type="button" className="pl-icon" aria-label="이전 선수" onClick={()=>step(-1)}><ChevronLeft size={18}/></button>
        <select aria-label={roleNames[role]+" 선택"} value={profile.id} onChange={e=>onPlayer(role,e.target.value)}>
          {players.map(x=><option key={x.id} value={x.id}>{x.name} · {team(x.team)} · {amount(x.ks.n)}</option>)}
        </select>
        <button type="button" className="pl-icon" aria-label="다음 선수" onClick={()=>step(1)}><ChevronRight size={18}/></button>
      </div>
      <small>KS {roleNames[role]} {players.length}명</small>
    </div>
    <Comparison profile={profile} period={period} setPeriod={setPeriod} open={open}/>
    <div className="pl-body" key={role+profile.id}>
      <div className="pl-head pl-period">
        <h2>{profile.name} <small>{team(profile.team)} · {amount(stat.n)}</small> <Small n={stat.n}/></h2>
        <Tabs label="상세 분석 기간" items={periods.map(k=>[k,periodName[k]])} current={period} set={setPeriod}/>
        <Links x={profile.ks} title={profile.name} open={open}/>
      </div>
      {!stat.n?<p className="pl-note">이 기간에는 평가 가능한 투구가 없습니다.</p>:<>
        <div className="pl-columns">
          <Distribution x={stat} ks={profile.ks} open={open}/>
          {role==="catcher"?<Catcher x={stat} ks={profile.ks} open={open}/>:role==="batter"?
            <Batter profile={profile} period={period} open={open}/>:
            <Results profile={profile} period={period} open={open} role={role}/>}
        </div>
        <Breakdown profile={profile} period={period} role={role} open={open} onPlayer={onPlayer}/>
        {role!=="pitcher"&&<div className="pl-more"><Results profile={profile} period={period} open={open} role={role}/></div>}
      </>}
    </div>
    {links&&<PitchList state={links} pitches={data.pitches} onPitch={onPitch} close={()=>open(null)}/>}
  </div>;
}
