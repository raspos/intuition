import React, { useEffect, useMemo, useState } from "react";
import { apiGet } from "../api/client";
import { CollapsibleNote } from "../components/CollapsibleNote";
import { btn, muted, small, Switch } from "./DecisionUI";
import { Bundle, Choice, Empty, Pitch, ScopeControl, action, line } from "./StrategyShared";
import { Interaction, Exposure } from "./StrategyInteraction";
import { Tree, Cases } from "./StrategyTree";
import { Distribution, Validation } from "./StrategyResearch";

const tabs = ["조합 가치","볼배합 트리","노출과 적응","혼합 전략","모델 검증","정보 대결","인터뷰 후보"];
const focus = ["고영표","원태인","페덱","우규민"];

export function StrategyPage() {
  const [tab,setTab] = useState(0);
  const [group,changeGroup] = useState("ks");
  const [person,select] = useState("고영표");
  const [chosen,choose] = useState("");
  const [summary,save] = useState<Bundle>();
  const [pitches,load] = useState<Pitch[]>();
  const [error,fail] = useState(false);
  const [request,retry] = useState(0);
  const ksOnly = [1,5,6].includes(tab);
  const cohort = ksOnly ? "ks" : group;
  useEffect(()=>{
    let active=true;
    fail(false);
    if (!summary) apiGet<Bundle>("/api/research/v7").then(b=>active && save(b)).catch(()=>active && fail(true));
    else if (ksOnly && !pitches) Promise.all([1,2,3,4,5].map(n=>apiGet<{pitches:Pitch[]}>("/api/research/v7/game/"+n)))
      .then(games=>active && load(games.flatMap(g=>g.pitches))).catch(()=>active && fail(true));
    return ()=>{active=false;};
  },[summary,ksOnly,pitches,request]);
  const players = useMemo(()=>{
    const names = new Map<string,string>();
    summary?.tables.strategy.forEach(r=>{
      if (r.group==="ks" && r.pitcher_id!=null && r.pitcher_id!=="ALL" && r.pitcher_name)
        names.set(r.pitcher_name,String(r.pitcher_id));
    });
    return names;
  },[summary]);
  const selected = cohort!=="league" && players.has(person) ? person : "";
  const who = players.get(selected) ?? "ALL";
  const failed = <Empty>연구 자료를 불러오지 못했습니다. <button className={btn} onClick={()=>retry(request+1)}>다시 시도</button></Empty>;
  if (!summary) return error ? failed : <Empty>볼배합 연구 자료를 불러오는 중입니다.</Empty>;
  const scope = {data:summary, group:cohort, who, player:selected||"전체 투수", show:(id:string,to=1)=>{choose(id);setTab(to);}};
  const explorer = {...scope,chosen,choose,pitches:(pitches??[]).filter(p=>!selected || p.pitcher_name===selected)};
  const pick = (name:string)=>{select(name);choose("");};
  return <div className="decision-canvas min-w-0 space-y-5 text-[#122442] dark:text-slate-100">
    <header className="relative isolate overflow-hidden rounded-2xl bg-gradient-to-r from-[#10223e] via-[#16365c] to-[#1a49a6] px-5 py-6 text-white sm:px-7 sm:py-8">
      <div className="absolute -right-10 -top-14 -z-10 hidden h-64 w-64 rotate-45 rounded-[28px] border-2 border-white/20 sm:block" aria-hidden>
        <span className="absolute bottom-8 left-8 right-8 top-8 rounded-lg border-2 border-white/20"/>
        <span className="absolute -left-2 top-8 h-4 w-4 bg-white/50"/>
        <span className="absolute bottom-6 left-6 h-4 w-4 bg-white/60"/>
        <span className="absolute bottom-6 right-6 h-4 w-4 bg-white/60"/>
      </div>
      <div className="text-xs font-bold tracking-[.16em] text-[#b9e7ff]">STRATEGY LAB · V{summary.version} / 연구용</div>
      <h1 className="mt-2 text-2xl font-extrabold leading-tight tracking-tight sm:text-3xl">좋은 공과 좋은 볼배합은 어떻게 다를까?</h1>
      <p className="mt-3 max-w-3xl text-sm leading-relaxed text-[#e4eeff]">기대 RV가 낮을수록 투수에게 유리합니다. 구종을 선택할 확률과 선택했을 때의 가치를 따로 살펴보세요.</p>
    </header>
    <div className="min-w-0 space-y-4 rounded-2xl border border-[#dfe6ef] bg-white p-4 dark:border-slate-700 dark:bg-[#161f30] sm:p-5">
      <Switch label="연구 화면" labels={tabs} value={tab} onChange={setTab}/>
      <div className={line+" flex flex-wrap items-center gap-3"}>
        {ksOnly?<b className="text-sm">한국시리즈 · 투구별 탐색</b>:<ScopeControl value={cohort} set={changeGroup}/>}
        {cohort!=="league" && <>
          <Choice label="투수" value={selected} set={pick} items={[["","전체 투수"],...[...players.keys()].sort((a,b)=>a.localeCompare(b,"ko")).map(n=>[n,n] as [string,string])]}/>
          <div className="flex flex-wrap gap-1.5">
            {focus.filter(n=>players.has(n)).map(n=><button key={n} aria-pressed={n===selected} className={n===selected?action:btn} onClick={()=>pick(n)}>{n}</button>)}
          </div>
        </>}
      </div>
      <div className={small}>정규시즌은 과거 경기로 학습해 이후 경기를 검증했습니다. 한국시리즈는 학습·모형 선택에서 제외했고 연구 과정에서 여러 차례 검토했습니다.</div>
    </div>
    {ksOnly && !pitches ? error ? failed : <Empty>한국시리즈 투구와 후보별 예측을 불러오는 중입니다.</Empty> :
      tab===0 ? <Interaction {...scope}/> : tab===2 ? <Exposure {...scope}/> :
      tab===3 ? <Distribution {...scope}/> : tab===4 ? <Validation {...scope}/> :
      tab===6 ? <Cases {...explorer} key={who}/> : <Tree {...explorer} info={tab===5} key={who}/>}
    <CollapsibleNote title="모형의 적용 범위와 해석상 주의점">
      <div className={muted+" space-y-2"}>
        <p>관측 지지는 구종 선택 확률 B8이 2% 이상이고 같은 투수·구종·타자 좌우·카운트의 과거 표본이 3구 이상일 때 표시합니다. 지지가 확인돼도 우월한 전략으로 단정할 수 없습니다.</p>
        <p>실측 투구 동작 시간, 포수 송구 시간과 목표 코스는 관측할 수 없습니다. 기대 실점과 승리 확률은 서로 다른 지표입니다.</p>
        {[...new Set([...(summary.notes??[]),...(summary.tables.notes??[])])].map(t=><p key={t}>{t}</p>)}
      </div>
    </CollapsibleNote>
  </div>;
}
