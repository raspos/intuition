import React, {useState} from "react";
import { CollapsibleNote } from "../components/CollapsibleNote";
import { Scoreboard } from "./Scoreboard";
import { bases } from "./DecisionPitch";
import { accent, btn, count, DataTable, muted, number, PitchMark, pitchName, rv, Section, small, Switch } from "./DecisionUI";
import { action, Candidate, caption, change, Choice, Empty, Evidence, Explorer, highlight, Hold, interval,
  Jump, labelOf, line, Meter, modelName, Navigator, Pitch, ratio, risks, spell, stageName, Stat, statuses, sub, tag, warning } from "./StrategyShared";

function Outcome({p,next}:{p:Pitch;next?:Pitch}) {
  return <div className={line+" flex flex-wrap items-center justify-between gap-3"}>
    <div className="space-y-1">
      <span className={small}>투구 후 관측 · {labelOf(p)}</span>
      <div className={sub}>{p.pitch_type} · {p.pitch_result_text || "결과 미상"} · RV {p.valid?rv(p.rv6):"확인 불가"}</div>
      <div className={muted}>{p.pa_end ? "타석 종료 · "+(p.pa_result_text||"상세 결과 미상") : next ?
        "다음 투구 전 "+next.count_before+" · "+next.outs_before+"사 · "+bases(next) : "동일 투수·타자의 후속 투구 없음"}</div>
    </div>
    <Jump p={p}/>
  </div>;
}

function Branch({c}:{c:Candidate}) {
  const states = [["상대 전환·종료","stop8"],["계속 · 볼 +1","ball8"],["계속 · 스트라이크 +1","strike8"],["계속 · 2스트라이크 파울","foul8"],["그 외 계속","other8"]];
  return <div className="space-y-4">
    <div className="grid items-center gap-4 md:grid-cols-[1fr_1.4fr_1fr]">
      <div className="rounded-xl bg-[#122442] p-4 text-white">
        <span className="text-xs font-bold text-[#bce2ff]">이번 공 · M6</span>
        <div className="mt-2 text-lg font-bold">{spell(c.code)} {rv(c.m6)}</div>
        <div className="mt-1 text-sm">과거 같은 투수·구종·카운트 {count(c.pair_n8)}구</div>
      </div>
      <div className="space-y-2 border-l-2 border-slate-300 pl-4 text-sm dark:border-slate-600">
        {states.map(([label,key])=><div className="relative flex flex-wrap items-center justify-between gap-1" key={key}>
          <span className="absolute -left-[1.32rem] h-2 w-2 rounded-full bg-[#2458ed] dark:bg-blue-300"/>
          <span>{label}</span><Meter v={c[key]==null?null:c[key]*100}/>
        </div>)}
      </div>
      <div className="rounded-xl bg-[#eaf2ff] p-4 dark:bg-[#203453]">
        <span className={small}>계속될 때 최빈 후속 구종</span>
        <div className="mt-1 text-lg font-bold">{pitchName(c.follow8)} {ratio(c.follow_prob8)}</div>
        <div className={muted}>실제 연속 사례 {count(c.follow_n8)}회</div>
        <div className={muted}>종료 포함 후속 RV {rv(c.next8)}</div>
      </div>
    </div>
    <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
      <Stat label="두 공 합산 · M8" value={rv(c.m8)} detail={"근사 95% "+interval(c.lo8,c.hi8)}/>
      <Stat label="타석 종료" value={ratio(c.end8)}/>
      <Stat label="계속되며 주자·아웃 변화" value={ratio(c.base8)}/>
      <Stat label="스윙 / 헛스윙" value={ratio(c.swing8)+" / "+ratio(c.miss8)} detail="투구당 확률"/>
    </div>
    <Evidence c={c}/>
    <p className={muted}>M8은 동일 타석·투수·타자가 이어질 때 최대 두 공의 기대 RV를 더합니다. 종료 시 후속 가치는 0입니다. 최빈 후속 구종은 과거 선택 경향입니다. 주자·아웃 변화는 카운트 전이와 겹칠 수 있습니다.</p>
  </div>;
}

function Duel({p,c}:{p:Pitch;c:Candidate}) {
  const all=p.candidates;
  const order = [...all].filter(q=>q.eligible6 && q.m6!=null).sort((a,b)=>a.m6!-b.m6!);
  const rank = order.indexOf(c)+1;
  return <>
    <div className="grid gap-3 sm:grid-cols-3">
      <Stat label={p.pitcher_name+" · 배합 가치 M6"} value={rv(c.m6)} detail={(rank?rank+"위 · ":"")+"단독 "+rv(c.isolated)+" → 조합 "+rv(c.m6)}/>
      <Stat label={(p.catcher_name||"포수 미상")+" · 배터리 정보 추가"} value={ratio(c.b3)} detail={"B2 대비 "+number(change(c.b3,c.b2)==null?null:(c.b3-c.b2)*100,2,true)+"%p"}/>
      <Stat label={p.batter_name+" · 선택 예측 B8"} value={ratio(c.b8)} detail={"같은 타석 "+count(c.exp_pa)+"회 · 이전 타석 "+count(c.prior_pa)+"회"}/>
    </div>
    <Evidence c={c}/>
    <div className={muted}>B1~B8은 투구 전에 얻을 수 있는 정보를 더하며 다음 구종을 예측한 값입니다. 포수의 사인과 타자의 실제 예상은 관측할 수 없습니다.</div>
    <DataTable label="정보별 구종 예측 확률" headers={["정보 단계",...all.map(q=>pitchName(q.code)),pitchName(c.code)+" 변화 (%p)"]}
      rows={Array.from({length:8},(_,j)=>{
        const k="b"+(j+1),d=change(c[k],c["b"+j]);
        return [stageName(k),...all.map(q=>q===c?<Meter v={c[k]==null?null:c[k]*100}/>:ratio(q[k])),number(d==null?null:d*100,2,true)];
      })}/>
    <DataTable label="선택 확률과 전략의 차이" headers={["후보","과거 S1","B8 예측 S2","단일 S3","단독 혼합 S4","조합 혼합 S5","같은 경기","최근 5구","최근 10구"]}
      rows={all.map(q=>[<PitchMark code={q.code}/>,...[1,2,3,4,5].map(n=>ratio(q["s"+n])),count(q.exp_game)+"회",ratio(q.share5),ratio(q.share10)])}
      rowStyle={i=>all[i]===c?highlight:""}/>
  </>;
}

export function Tree(props:Explorer & {info:boolean}) {
  const {pitches,chosen,choose,info}=props;
  const [game,setGame]=useState("");
  const [target,select]=useState<{id:string;code:string}>();
  const rows=pitches.filter(q=>!game || String(q.series_game)===game);
  const p=rows.find(q=>q.raw_record_id===chosen)??rows[0];
  if(!p) return <Empty/>;
  const pa=pitches.filter(q=>q.pa_id===p.pa_id && q.series_game===p.series_game && q.pitcher_id===p.pitcher_id && q.batter_id===p.batter_id);
  const next=pa[pa.indexOf(p)+1];
  const options=p.candidates;
  const current=options.find(q=>target?.id===p.raw_record_id && target?.code===q.code)??options.find(q=>q.actual)??options.find(q=>q.top6)??options[0];
  const games=[...new Set(pitches.map(q=>String(q.series_game)))];
  return <>
    <Section title={info?"투수·포수·타자의 정보 대결":"한 타석의 선택과 대안"} right={<Choice label="경기" value={game} set={v=>{setGame(v);choose("");}} items={[["","전체"],...games.map(n=>[n,n+"차전"] as [string,string])]}/>}>
      <Navigator p={p} rows={rows} choose={choose}/>
      <Scoreboard p={p} bases={bases(p)}/>
      <div className={small}>실제 타석 · 공을 선택해 당시의 투구 전 정보와 후보를 확인하세요.</div>
      <div className="flex flex-wrap gap-2">
        {pa.map(q=><button key={q.raw_record_id} aria-pressed={q===p} className={q===p?action:btn} onClick={()=>choose(q.raw_record_id)}>
          {q.pa_pitch_seq}구 · {q.count_before} · {q.pitch_type}
        </button>)}
      </div>
      <div className={muted}>투구 전 {count(p.today)}구 · 최근 순서 {[p.lag3,p.lag2,p.lag1].filter(k=>k && k!=="-").map(spell).join(" → ")||"선행 투구 없음"} · 직전 결과 {p.prev_result||"—"}</div>
    </Section>
    <Section title={info?"무엇을 던질까, 무엇이 유리할까?":"이번 공에서 갈라지는 다음 상태"} right={<span className={small}>v{props.data.version} · {info?"B1~B8":"M8 · 2구 탐색"}</span>}>
      {current ? <>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-5">
          {options.map(q=><button className={"rounded-xl border p-3 text-left "+(q===current?"border-[#2458ed] bg-[#edf3ff] ring-1 ring-[#2458ed] dark:bg-[#203453]":"border-slate-300 hover:border-[#2458ed] dark:border-slate-600")}
            key={q.code} aria-pressed={q===current} onClick={()=>select({id:p.raw_record_id,code:q.code})}>
            <div className="font-bold"><PitchMark code={q.code}/></div>
            <div className={small}>{q.actual?"실제 선택":"대안"} · {ratio(q.b8)} 예상</div>
            <div className={small}>M6 {rv(q.m6)}</div>
            <div className={small}>M8 {rv(q.m8)}</div>
          </button>)}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className={sub}>{pitchName(current.code)} · {current.actual?"실제 선택":"대안의 추정치"}</h3>
          <button className={btn} onClick={()=>props.show(p.raw_record_id,info?1:5)}>{info?"볼배합 트리":"정보 대결"} 보기</button>
        </div>
        {info?<Duel p={p} c={current}/>:<Branch c={current}/>}
        <DataTable label="후보별 추정과 관측 지지" headers={["후보","M6 1구","M6 근사 95%","M8 최대 2구","M8 근사 95%","투수·구종","상황 일치","관측 지지","M6 실행","단독 RV","M5","M5 근사 95%","M7 · S5"]}
          rowStyle={i=>options[i]===current?highlight:""}
          rows={options.map(q=>[<PitchMark code={q.code}/>,rv(q.m6)+(q.top6?" · 1위":""),interval(q.lo6,q.hi6),rv(q.m8)+(q.top8?" · 1위":""),interval(q.lo8,q.hi8),
            count(q.n),count(q.cell_n),<Hold ok={q.support}/>,q.eligible6?"후보":"제한",rv(q.isolated),rv(q.m5)+(q.top5?" · 1위":""),interval(q.lo,q.hi),ratio(q.s5)])}/>
        <CollapsibleNote title="M6 구종별 전술 목적과 위험 · 투구당 추정 확률">
          <DataTable label="투구당 전술 목적" headers={["결과",...options.map(q=>pitchName(q.code))]}
            rows={Object.entries(risks).map(([k,l])=>[l,...options.map(q=>ratio(q["m6_"+k],2))])}/>
          <p>사건은 동시에 일어날 수 있습니다. 주자 유무만으로 배터리가 우선한 목표를 알 수 없습니다.</p>
        </CollapsibleNote>
        <CollapsibleNote title="조합 정보 추가에 따른 후보별 기대 RV">
          <DataTable label="단계별 조합 추정" headers={["구종","단독","직전 1구","직전 2~3구","타석 노출","당일 노출","최근 비중","M6","2구 조합 표본","직전 3구 표본"]}
            rows={options.map(q=>[pitchName(q.code),...[q.isolated,q.after1,q.after3,q.after_pa,q.after_game,q.after_share,q.m6].map(rv),count(q.pair_n),count(q.seq_n)])}/>
        </CollapsibleNote>
      </> : <Empty>이 공은 후보별 추정치가 없습니다.</Empty>}
      {!options.some(q=>q.actual) && <p className={warning}>실제 구종은 사전 후보에 없어 후보별 비교에서 제외했습니다.</p>}
      <Outcome p={p} next={next}/>
    </Section>
  </>;
}

function Legacy({pool}:{pool:Pitch[]}) {
  const comparison = ["v3","M1","M2","M3","M4","M5","M6","M8"].map(key=>{
    const keep:number[]=[], other:number[]=[];
    let omitted=0;
    for (const p of pool) {
      const top = key==="v3" ? p.legacy : p.candidates.find(q=>q["top"+key.slice(1)])?.code;
      if (!top || !p.valid || p.rv6==null || !p.pitch_type_code) { omitted++; continue; }
      (top===p.pitch_type_code?keep:other).push(p.rv6);
    }
    const mean=(xs:number[])=>xs.length?xs.reduce((a,b)=>a+b,0)/xs.length:null;
    return [key==="v3"?"v3 · 기존 분류":modelName(key),count(keep.length),rv(mean(keep)),count(other.length),rv(mean(other)),
      rv(change(mean(other),mean(keep))),count(omitted)];
  });
  return <CollapsibleNote title="기존 DATA·INTUITION과 단일 1위 기준별 관측 성과">
    <div className="space-y-3">
      <p>선택한 투수·구종의 전체 {count(pool.length)}구에서 1위 일치를 DATA로, 나머지를 INTUITION으로 구분했습니다. 인터뷰 분류 필터는 적용하지 않습니다. 추천·관측 결과를 확인할 수 없는 투구는 제외합니다.</p>
      <DataTable label="기존 1위 일치와 관측 성과" headers={["기준","일치","일치 RV","미일치","미일치 RV","미일치 − 일치","제외"]} rows={comparison}/>
      <p>모든 행은 같은 1구 관측 RV로 계산합니다. M8도 첫 공만 비교합니다. 혼합 전략 M7에는 단일 1위 판정을 적용하지 않습니다. 집단 구성이 기준마다 달라 전략의 우열이나 판단 오류로 해석할 수 없습니다.</p>
    </div>
  </CollapsibleNote>;
}

export function Cases(props:Explorer) {
  const [mode,setMode]=useState(0);
  const [code,setCode]=useState("");
  const index=new Map(props.data.tables.cases.map(r=>[r.raw_record_id,r]));
  const keys=["unexplained","combination","individual","insufficient","all"];
  const codes=[...new Set(props.pitches.map(p=>p.pitch_type_code))];
  const pool=props.pitches.filter(q=>!code||q.pitch_type_code===code);
  const matches=(k:string)=>pool.filter(p=>k==="all" || index.get(p.raw_record_id)?.category===k);
  const rows=matches(keys[mode]);
  const p=rows.find(q=>q.raw_record_id===props.chosen)??rows[0];
  const r=p && index.get(p.raw_record_id);
  const options:[string,string][] = [["","전체 구종"],...codes.map(c=>[c,pitchName(c)] as [string,string])];
  return <>
    <Section title="모델이 설명하지 못한 선택" right={<Choice label="실제 구종" value={code} set={setCode} items={options}/>}>
      <Switch label="사례 분류" labels={keys.map(k=>(statuses[k]||"전체")+" "+count(matches(k).length))} value={mode} onChange={setMode}/>
      <p className={muted}>실제 선택의 단독 순위와 실행 가능한 조합 순위를 구분합니다. 관측 지지·표본·추정치가 부족하면 판단을 보류합니다. 혼합 확률이 낮아도 한 공만으로 전략 위반을 판단할 수 없습니다.</p>
      {p && r ? <>
        <Navigator p={p} rows={rows} choose={props.choose}/>
        <Scoreboard p={p} bases={bases(p)}/>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <b>{p.pitch_type} · {statuses[r.category]}</b><span className={small}>{caption(props)} · {labelOf(p)}</span>
        </div>
        <div className="grid grid-cols-2 gap-2 lg:grid-cols-5">
          <Stat label="단독 순위" value={r.isolated_rank==null?"—":r.isolated_rank+"위"} detail={"1위 "+pitchName(r.isolated_code)}/>
          <Stat label="B8 선택 확률" value={ratio(r.b8,2)} detail={"상황 표본 "+count(r.cell_n)+"구"}/>
          <Stat label="M6 조합 RV" value={rv(r.m6)} detail={"단독 대비 "+rv(r.delta)}/>
          <Stat label="M7 · S5 배합" value={ratio(r.s5)} detail={"조합 표본 "+count(r.pair_n)+"구"}/>
          <Stat label="자료 지지" value={<Hold ok={r.support && r.category!=="insufficient"}/>} detail={"투수·구종 "+count(r.n)+"구"}/>
        </div>
        <div className={muted}>실제 구종의 M6 근사 95% 구간 {interval(r.lo,r.hi)} · 기존 KS 분류 {p.legacy?(p.legacy===p.pitch_type_code?"DATA":"INTUITION"):"—"} · {r.m6_rank==null?"M6 순위 미확인":"M6 "+r.m6_rank+"위"}</div>
        <div className="flex flex-wrap gap-2">
          <button className={action} onClick={()=>props.show(p.raw_record_id)}>대안 구종과 근거 보기</button>
          <button className={btn} onClick={()=>props.show(p.raw_record_id,5)}>정보 대결 보기</button>
        </div>
        <div className="rounded-xl bg-[#edf3ff] p-4 dark:bg-[#203453]">
          <b>인터뷰 질문</b>
          <p className={muted+" mt-1"}>{p.count_before}에서 {p.pitch_type}을 선택할 때 어떤 결과를 우선하셨나요? 이전 공과 타자의 반응, 그날의 구종별 감각이 선택에 어떤 영향을 주었나요?</p>
        </div>
        <Outcome p={p} next={props.pitches.find(q=>q.series_game===p.series_game && q.pa_id===p.pa_id && q.game_pitch_seq===p.game_pitch_seq+1 && q.pitcher_id===p.pitcher_id && q.batter_id===p.batter_id)}/>
      </>:<Empty/>}
      <Legacy pool={pool}/>
    </Section>
  </>;
}
