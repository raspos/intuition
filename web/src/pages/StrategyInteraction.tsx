import React, { useState } from "react";
import { CollapsibleNote } from "../components/CollapsibleNote";
import { accent, count, DataTable, muted, number, pct, PitchMark, rv, Section, small, Switch } from "./DecisionUI";
import { action, caption, context, Empty, highlight, interval, Meter, PitchSelector, ratio, Row, safe,
  Scope, scopeRows, spell, stageName, Stat, sub, warning } from "./StrategyShared";

const binLabel: Record<string,string> = { none:"선행 투구 없음", "(0,0.25]":"0% 초과~25%", "(0.25,0.5]":"25% 초과~50%", "(0.5,1]":"50% 초과" };
const codeOptions = (rows: Row[]) => [...new Set<string>(rows.map(r=>r.code).filter(v=>v && v!=="ALL"))];
const groupCI = (r:Row) => interval(r.mean_ci_lo,r.mean_ci_hi);
const bySize = (a:Row,b:Row) => b.n-a.n;

export function Interaction(scope: Scope) {
  const [selection,set] = useState("");
  const [measure,mode] = useState(0);
  const rows = scopeRows(scope.data.tables.interaction,scope).filter(r=>r.axis==="lag1" && r.code!=="ALL");
  const codes = codeOptions([...rows].sort(bySize));
  const prev = [...new Set<string>(rows.map(r=>String(r.level)))].sort((a,b)=>a==="-"?-1:b==="-"?1:a.localeCompare(b));
  const id = (r:Row) => r.level+"|"+r.code;
  const lookup = new Map(rows.map(r => [id(r),r]));
  const current = lookup.get(selection) ?? rows.find(r=>r.code==="CH"&&r.level==="SI") ?? [...rows].sort(bySize)[0];
  if (!current) return <Empty/>;
  const key = ["delta","m6","isolated"][measure];
  const max = Math.max(.000001,...rows.map(r=>Math.abs(r[key] ?? 0)));
  const contexts = scopeRows(scope.data.tables.interaction,scope).filter(r=>r.axis==="context" && r.code===current.code);
  const matching = scope.data.tables.cases.find(r => (scope.who==="ALL" || r.pitcher_name===scope.player) && r.code===current.code && (r.lag1 || "-")===current.level);
  return <>
    <Section title="직전 구종에 따라 같은 공의 가치가 달라질까?" right={<span className={small}>{caption(scope)} · M6</span>}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Switch label="히트맵 기준" value={measure} onChange={mode} labels={["조합 − 단독","조합 RV","단독 RV"]}/>
        <div className={small+" inline-flex items-center gap-2"}><span className={safe}>투수 유리 −</span>
          <span aria-hidden className="h-2 w-20 rounded bg-gradient-to-r from-teal-500 via-slate-200 to-orange-500"/>
          <span className={warning}>+ 타자 유리</span>
        </div>
      </div>
      <div className={small}>행은 직전 구종, 열은 이번 후보입니다. 숫자 아래는 해당 후보가 있었던 투구 수입니다. 칸을 선택해 근거를 확인하세요.</div>
      <div className="overflow-auto" role="region" aria-label="직전 구종별 기대 성과 히트맵" tabIndex={0}>
        <table className="w-full border-separate border-spacing-1 text-center text-sm tabular-nums">
          <thead><tr><th className="sticky left-0 z-[1] bg-white text-left dark:bg-[#161f30]">직전 ↓</th>
            {codes.map(c=><th key={c} className="pb-1"><PitchMark code={c}/></th>)}</tr></thead>
          <tbody>{prev.map(last=><tr key={last}>
            <th scope="row" className="sticky left-0 z-[1] whitespace-nowrap bg-white pr-2 text-left dark:bg-[#161f30]">{spell(last)}</th>
            {codes.map(c=>{
              const r=lookup.get(last+"|"+c),v=r?.[key];
              if(!r || v==null) return <td key={c} className="rounded-lg bg-slate-50 dark:bg-slate-800">—</td>;
              return <td key={c}><button type="button" className={"min-w-[5.35rem] w-full rounded-lg px-1 py-2 hover:ring-1 hover:ring-inset hover:ring-blue-500 "+
                (r===current?"ring-2 ring-inset ring-[#2458ed] dark:ring-sky-300":"")}
                style={{backgroundColor:"rgba("+(v<0?"13,172,145":"236,124,49")+","+(0.045+0.27*Math.sqrt(Math.abs(v)/max))+")"}}
                aria-pressed={r===current} aria-label={spell(last)+" 이후 "+spell(c)+" "+rv(v)+" · "+r.n+"구"} onClick={()=>set(id(r))}>
                <strong>{rv(v)}</strong><span className="block text-xs font-medium">{count(r.n)}구</span>
              </button></td>;
            })}
          </tr>)}</tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className={sub}>{spell(current.level)} → {spell(current.code)} · 실제 선택 {count(current.actual_n)}구 · 관측 RV {rv(current.rv)}</h3>
        {scope.group==="ks" && matching && <button className={action} onClick={()=>scope.show(matching.raw_record_id)}>볼배합 트리 열기</button>}
      </div>
      <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        <Stat label="단독 기대 RV" value={rv(current.isolated)} detail={"후보 "+count(current.n)+"구"}/>
        <Stat label="조합 기대 RV" value={rv(current.m6)} detail={"경기 군집 95% "+groupCI(current)}/>
        <Stat label="조합 − 단독" value={rv(current.delta)} detail={"차이 95% "+interval(current.delta_ci_lo,current.delta_ci_hi)}/>
        <Stat label="관측 지지 비율" value={pct(current.support_pct)} detail={"실행 가능 "+pct(current.eligible_pct)}/>
      </div>
      <CollapsibleNote title="직전 공부터 최근 구사 비중까지 단계별 기대 RV">
        <DataTable label="M6 단계별 예측" headers={["입력", "단독", "직전 1구", "직전 2~3구", "타석 노출", "경기 노출", "최근 비중", "M6"]}
          rows={[[spell(current.code), ...["isolated","after1","after3","after_pa","after_game","after_share","m6"].map(k=>rv(current[k]))]]}/>
        <p>각 칸은 해당 후보가 투구 전에 있었던 상황의 추정 평균입니다. 관측 RV에는 실제로 그 구종을 선택한 공만 포함합니다. 단독 대비 차이는 모형에 정보를 더했을 때의 변화이며 인과적 시너지를 뜻하지 않습니다.</p>
        <p>구간은 경기별 변동을 반영한 평균 M6 추정 구간입니다. 경기 수가 부족하면 비웁니다. 같은 투수와 직전·현재 구종 조합의 과거 표본 평균은 {number(current.pair_n,1)}구입니다.</p>
      </CollapsibleNote>
    </Section>
    {contexts.length>0 && <Section title={spell(current.code)+" · 상황별 선택과 기대 성과"} right={<span className={small}>{caption(scope)} · M6</span>}>
      <DataTable label="상황별 구종 활용" headers={["상황","후보 기회","실제 사용","사용률","B8 예측","M6","경기 군집 95%","지지"]}
        rows={contexts.map(r=>[context[r.level]??r.level,count(r.n),count(r.actual_n),<Meter v={r.n?100*r.actual_n/r.n:null}/>,ratio(r.b8),rv(r.m6),groupCI(r),pct(r.support_pct)])}/>
      <p className={muted}>상황별 표본은 서로 겹칩니다. 사용률은 해당 후보가 있었던 기회 중 실제 선택한 비율입니다.</p>
    </Section>}
  </>;
}

export function Exposure(scope: Scope) {
  const [tab,change] = useState(0);
  const [pitch,setPitch] = useState("CH");
  const [direction,setDirection] = useState(0);
  const axis = ["exp_pa","exp_game","prior_pa","share5","share10"][tab];
  const all = scopeRows(scope.data.tables.interaction,scope);
  const codes = codeOptions([...all].sort(bySize));
  const code = codes.includes(pitch)?pitch:codes[0];
  const bins = ["none","0","1","1-3","2+","4+","(0,0.25]","(0.25,0.5]","(0.5,1]"];
  const rows = all.filter(r=>r.axis===axis && r.code===code).sort((a,b)=>bins.indexOf(String(a.level))-bins.indexOf(String(b.level)));
  const max = Math.max(.00001,...rows.flatMap(r=>[Math.abs(r.m6??0),Math.abs(r.rv??0)]));
  const adaptation = scopeRows(scope.data.tables.adaptation,scope).filter(r=>r.bin===["all","up","down","same"][direction]);
  const choices = [...new Set<string>(adaptation.map(r=>r.code))];
  const [part,selectPart] = useState("ALL");
  const partKey = choices.includes(part)?part:choices[0];
  const byInfo = adaptation.filter(r=>r.code===partKey);
  return <>
    <Section title="같은 구종을 다시 보았을 때" right={code && <PitchSelector codes={codes} code={code} changeTo={setPitch}/>}>
      <Switch label="노출 기준" labels={["같은 타석","같은 경기","타자의 이전 타석","직전 5구 비중","직전 10구 비중"]} value={tab} onChange={change}/>
      {rows.length ? <>
        <div className="flex flex-wrap justify-between gap-2">
          <b>{spell(code)} · 투구 전 {tab<3?"노출 횟수":"구사 비중"}</b>
          <span className={small}>{caption(scope)} · <b className={accent}>M6 추정</b> / <b className={safe}>실제 선택 관측</b></span>
        </div>
        {rows.map(r=><div key={r.level} className="grid grid-cols-[5rem_1fr_4.75rem] items-center gap-2 text-sm tabular-nums sm:grid-cols-[9rem_1fr_6rem]">
          <b>{binLabel[r.level]??(r.level+(tab<3?"회":"%"))}</b>
          <div aria-hidden className="relative space-y-1 rounded-md bg-slate-100 py-2 dark:bg-slate-800">
            <div className="absolute inset-y-0 left-1/2 w-px bg-slate-400"/>
            {[r.m6,r.rv].map((v,i)=><div key={i} className={"h-2.5 rounded-sm "+(i?"bg-[#008577] dark:bg-[#52dac1]":"bg-[#2458ed] dark:bg-[#7fa6ff]")}
              style={{marginLeft:50+Math.min(0,v??0)/max*49+"%",width:Math.abs(v??0)/max*49+"%"}}/>)}
          </div>
          <div className="text-right"><div className={accent}>{rv(r.m6)}</div><div className={safe}>{rv(r.rv)}</div></div>
        </div>)}
        <DataTable label="노출별 성과" headers={["투구 전 노출","후보 수","관측 수","M6 기대 RV","경기 군집 95%","관측 RV","스윙","헛스윙","스윙당 컨택","인플레이 RV","B8","지지"]}
          rows={rows.map(r=>[binLabel[r.level]??r.level,count(r.n),count(r.actual_n),rv(r.m6),groupCI(r),rv(r.rv),
            pct(r.swing_pct),pct(r.whiff_pct),pct(r.contact_pct),rv(r.inplay_rv),ratio(r.b8),pct(r.support_pct)])}/>
        <p className={muted}>왼쪽은 투수 유리, 오른쪽은 타자 유리입니다. 타석이 길어지며 남는 상황이 달라지므로 단순 차이를 적응 효과로 해석할 수 없습니다.</p>
      </> : <Empty/>}
    </Section>
    <Section title="예측 확률의 변화와 타자의 반응" right={partKey && <PitchSelector codes={choices} code={partKey} changeTo={selectPart}/>}>
      <Switch label="앞 단계 대비 실제 구종의 확률" labels={["전체", "상승", "하락", "동일"]} value={direction} onChange={setDirection}/>
      <DataTable label="정보 추가에 따른 관측 타격" headers={["예측 단계","투구 수","평균 확률","변화 (%p)","스윙","헛스윙","컨택","파울","루킹","인플레이 수","인플레이 RV","관측 RV","M6"]}
        rows={byInfo.map(r=>[stageName(r.stage),count(r.n),ratio(r.prob),number(r.delta==null?null:r.delta*100,2,true),
          ...["swing","whiff","contact","foul","called"].map(k=>pct(r[k+"_pct"])),count(r.inplay_n),rv(r.inplay_rv),rv(r.rv),rv(r.m6)])}/>
      <p className={muted}>앞 단계보다 실제 선택 구종의 예측 확률이 어떻게 변했는지로 나눴습니다. 컨택은 스윙당, 스윙·헛스윙·파울·루킹은 투구당 비율입니다. 정규시즌은 분모 5개 미만의 관측값을 숨깁니다. 타자의 의도는 관측할 수 없습니다.</p>
    </Section>
  </>;
}
