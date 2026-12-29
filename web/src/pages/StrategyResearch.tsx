import React, { useState } from "react";
import { CollapsibleNote } from "../components/CollapsibleNote";
import { accent, count, DataTable, muted, number, pct, pitchName, PitchMark, rv, Section, small, Switch } from "./DecisionUI";
import { caption, Choice, Empty, groupLabels, groups, highlight, Hold, interval, Meter, modelName,
  ratio, risks, Row, Scope, scopeRows, stageName, Stat, sub, warning } from "./StrategyShared";

const n6=(v?:number)=>number(v,6,true);
const range=(a?:number,b?:number)=>a==null||b==null?"—":"["+n6(a)+", "+n6(b)+"]";
const cohort=(s:Scope)=>groupLabels[groups.indexOf(s.group)];
const compare=(s:string)=>s==="M8"?"M8 · 이후 자연 선택":s.includes("_")?s.replace("_"," → "):modelName(s);

function Matrix({scope,mix}:{scope:Scope;mix:boolean}) {
  const models=mix?["S1","S2","S3","S4","S5"]:["M1","M2","M3","M4","M5","M6","M7","M8"];
  const [method,setMethod]=useState(mix?"S5":"M6");
  const [mode,setMode]=useState(0);
  const all=scopeRows(scope.data.tables.strategy,scope).filter(r=>models.includes(r.model));
  const totals=all.filter(r=>r.code==="ALL").sort((a,b)=>a.model.localeCompare(b.model));
  const rows=all.filter(r=>r.code!=="ALL");
  const codes=[...new Set<string>(rows.map(r=>r.code))];
  const find=(m:string,k:string)=>rows.find(r=>r.model===m && r.code===k);
  const ref=totals.find(r=>r.model===method)??totals[0];
  if (!ref) return <Empty/>;
  const active=ref.model;
  const selected=rows.filter(r=>r.model===active).sort((a,b)=>b.actual_n-a.actual_n);
  const base=(k:string)=>find(active,k);
  codes.sort((a,b)=>(base(b)?.actual_n??0)-(base(a)?.actual_n??0));
  return <>
    <Section title={mix?"어떤 비율로 섞어 던질까?":"모델을 바꾸면 어떤 구종이 늘어날까?"} right={<span className={small}>{caption(scope)}</span>}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Switch label="표시 단위" labels={["구사 비중","환산 투구 수","실제 대비 차이"]} value={mode} onChange={setMode}/>
        <Choice label="상세 비교" value={active} set={setMethod} items={totals.map(r=>[r.model,modelName(r.model)])}/>
      </div>
      <p className={muted}>{mix?"S1은 평소 비중, S2는 상황별 선택 예측, S3는 M6 1위입니다. S4와 S5는 각각 단독·조합 기준 1위에서 RV 0.01 이내인 실행 후보를 균등하게 섞습니다.":"M2는 선택 확률이 높은 구종, M7은 S5 혼합, M8은 두 공을 고려한 첫 구종을 표시합니다."}</p>
      <DataTable label="실제 구사 분포와 모델별 배분" headers={["구종","실제 · "+active,...models]}
        rows={codes.map(k=>[<PitchMark code={k}/>,mode===1?count(base(k)?.actual_n):<Meter v={base(k)?.actual_pct} tone="slate"/>,
          ...models.map(m=>{
            const r=find(m,k);
            return <span className={m===active?accent+" font-bold":""}>{!r?"—":mode===1?number(r.rec_n,1):mode===2?number(r.gap_pct_pt,1,true)+"%p":pct(r.rec_pct)}</span>;
          })])}/>
      <div className={small}>실제 열은 {active}의 평가 대상 {count(ref.n)}구 기준입니다. 모델마다 후보가 있는 표본이 다를 수 있어 차이는 각 모델의 평가 표본에서 계산했습니다. 혼합 전략의 구수는 확률을 더한 값입니다.</div>
      <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        <Stat label={active+" · M6 기준 1구 RV"} value={rv(ref.expected_rv)} detail={"95% 끝점 평균 "+interval(ref.lo,ref.hi)}/>
        <Stat label="배분 중 관측 지지" value={pct(ref.support_pct)} detail={"실행 가능 "+pct(ref.eligible_pct)}/>
        <Stat label="희소 구종 배분" value={pct(ref.rare_pct)} detail="과거 사용 비중 5% 미만"/>
        <Stat label="실제 분포와 거리" value={pct(ref.tv_pct)} detail="총변동거리 · 0이면 동일"/>
      </div>
      <h3 className={sub}>{modelName(active)} · 구종별 근거</h3>
      <DataTable label="전략별 실제와 추정 성과 근거" headers={["구종","실제 수","배분 수","배분 비중","차이 (%p)","M6 1구 RV","95% 끝점 평균","지지","평균 과거 표본","평균 상황 표본"]}
        rows={selected.map(r=>[<PitchMark code={r.code}/>,count(r.actual_n),number(r.rec_n,1),<Meter v={r.rec_pct}/>,number(r.gap_pct_pt,1,true),rv(r.expected_rv),interval(r.lo,r.hi),pct(r.support_pct),number(r.history_n,1),number(r.cell_n,1)])}/>
    </Section>
    <Section title="같은 1구 기준으로 비교한 배분과 근거" right={<span className={small}>{caption(scope)}</span>}>
      <DataTable label="전략별 후보 배분 근거" headers={["모형","기회","경기","M6 기준 RV","95% 끝점 평균","지지","실행 가능","희소","실제 선택 배분","구종 집중도","실제 집중도","분포 거리"]}
        rowStyle={i=>totals[i].model===active?highlight:""}
        rows={totals.map(r=>[modelName(r.model),count(r.n),count(r.games),rv(r.expected_rv),interval(r.lo,r.hi),pct(r.support_pct),pct(r.eligible_pct),
          pct(r.rare_pct),pct(r.match_pct),number(r.hhi,3),number(r.actual_hhi,3),pct(r.tv_pct)])}/>
      <p className={muted}>구간은 각 후보의 M6 근사 95% 구간 양 끝을 전략 비중으로 평균했습니다. 집단 평균의 신뢰구간은 아래 정책 평가에서 별도로 확인합니다. 집중도는 구종별 비중 제곱의 합이며 클수록 한 구종에 쏠립니다.</p>
    </Section>
  </>;
}

function Policy(scope:Scope) {
  const policy=scope.data.policy;
  const [period,switchPeriod]=useState(0);
  const [cap,setCap]=useState("10");
  const [strategy,pick]=useState("S5");
  const personal=scope.who!=="ALL";
  const list:Row[]=personal ? policy.pitchers.filter(r=>String(r.pitcher_id)===scope.who || r.pitcher_name===scope.player) :
    scope.group==="league"?policy.overall:policy.ks_pitchers??[];
  const who=personal?scope.player:scope.group==="league"?"리그 전체":"KS 출전 투수";
  const take=list.filter(r=>String(r.cap)===(personal?"10":cap) && Number(r.horizon)===period+1);
  const monthly=policy.monthly.filter(r=>r.strategy===strategy);
  const each=[...new Set<string>(policy.monthly.map(r=>r.strategy))];
  return <>
    <Section title="실제로 던지지 않은 대안은 얼마나 검증할 수 있을까?" right={<span className={small}>v{scope.data.version} · 정규시즌 · {who}</span>}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Switch label="평가 기간" labels={["1구","최대 2구"]} value={period} onChange={switchPeriod}/>
        {personal?<b className={small}>투수별 가중치 상한 10</b>:<Choice label="가중치 상한" value={cap} set={setCap} items={[["none","제한 없음"],["5","5"],["10","10"],["20","20"]]}/>}
      </div>
      <p className={muted}>정규시즌에서 실제 구종이 사전 후보에 있는 경로만 평가합니다. {period?"두 공 전략은 동일 타석·투수·타자의 최대 두 공 합계입니다.":"한 공의 추정 가치는 다음 공의 효과를 포함하지 않습니다."} 관측되지 않은 사인·제구·부상 등의 영향이 남아 있어 인과적 우열은 보류합니다.</p>
      <DataTable label="역확률 가중과 이중강건 추정" headers={["전략","표본 진단","대상","경기","경로 일치","관측 RV","모형 평균","IPW","IPW 95%","DR","DR 95%","DR − 관측","차이 95%"]}
        rows={take.map(r=>[compare(r.strategy),<Hold ok={r.enough}/>,count(r.n),count(r.games),count(r.matches),rv(r.observed),rv(r.dm),
          rv(r.ipw),interval(r.ipw_lo,r.ipw_hi),rv(r.dr),interval(r.dr_lo,r.dr_hi),rv(r.delta),interval(r.delta_lo,r.delta_hi)])}/>
      <h3 className={sub}>유효표본과 관측자료 지지</h3>
      <DataTable label="가중치와 지지 진단" headers={["전략","지지","B8 2% 미만","상황 표본 평균","제한 전 ESS","제한 후 ESS","ESS 비중","가중치 제한 비율","원 가중치 평균","원 최댓값"]}
        rows={take.map(r=>[compare(r.strategy),<Meter v={r.support_pct}/>,pct(r.weak_pct),number(r.mean_cell_n,1),number(r.raw_ess,1),number(r.ess,1),pct(r.ess_pct),pct(r.clipped_pct),number(r.raw_weight_mean,3),number(r.raw_weight_max,2)])}/>
      <p className={muted}>IPW는 관측된 결과를 선택 확률비로 가중하고, DR은 모형 예측을 실제 결과로 보정합니다. 유효표본 수(ESS)와 지지 진단은 전략의 효과를 입증하지 않습니다.</p>
      <CollapsibleNote title="전략 평가의 전제와 판단 보류 기준">
        {policy.notes?.map(t=><p key={t}>{t}</p>)}
      </CollapsibleNote>
      {!!each.length && <CollapsibleNote title="리그 전체 · 월별 안정성 점검">
        <Choice label="전략" value={strategy} set={pick} items={each.map(s=>[s,compare(s)])}/>
        <DataTable label="월별 추정 안정성" headers={["평가 월","표본","지지","ESS","DR","95% 구간","진단"]}
          rows={monthly.map(r=>[r.fold,count(r.n),pct(r.support_pct),number(r.ess,1),rv(r.dr),interval(r.dr_lo,r.dr_hi),<Hold ok={r.enough}/>])}/>
      </CollapsibleNote>}
    </Section>
  </>;
}

export function Distribution(scope:Scope) {
  return <><Matrix scope={scope} mix/><Policy {...scope}/></>;
}

export function Validation(scope:Scope) {
  const v=scope.data.validation;
  const same=(r:Row)=>r.group===scope.group;
  const [event,setEvent]=useState("whiff");
  const players=v.players.filter(r=>same(r) && String(r.pitcher_id)===scope.who);
  const pred=v.rv.filter(same),one=pred.filter(r=>r.model!=="m8"),two=pred.find(r=>r.model==="m8");
  const stages=v.selection.filter(same);
  const events=v.events.filter(r=>same(r)&&r.event===event);
  const contexts=v.situations.filter(r=>same(r)&&r.event===event);
  const title=cohort(scope)+" · 집단 전체 · v"+scope.data.version;
  return <>
    <Matrix scope={scope} mix={false}/>
    {scope.who!=="ALL" && <Section title={scope.player+"의 실제 선택을 얼마나 잘 예측했나?"} right={<span className={small}>v{scope.data.version} · {cohort(scope)}</span>}>
      {players.length ? <>
        <DataTable label="투수별 예측 오차" headers={["모형","경기","표본","RMSE","MAE","평균 편향","기준","MSE 차이","차이 95%"]}
          rows={players.filter(r=>r.rmse!=null).map(r=>[modelName(r.model),count(r.games),count(r.n),number(r.rmse,6),number(r.mae,6),rv(r.bias),r.model==="m8"?"후속 0":"M4",n6(r.delta),range(r.lo,r.hi)])}/>
        <p className={muted}>M8은 최대 두 공의 합으로 다음 공의 가치를 0으로 둔 M6와 비교합니다. 한 경기만 관측된 경우 차이의 구간을 표시하지 않습니다. M7의 전략 평가는 혼합 전략 탭에 있습니다.</p>
        <CollapsibleNote title={scope.player+" · M2와 B1~B8 선택 확률 검증"}>
          <DataTable label="투수별 구종 선택 확률 검증" headers={["단계","경기","표본","로그 손실","기준","차이","차이 95%"]}
            rows={players.filter(r=>r.logloss!=null).map(r=>[r.model==="prob"?"M2":stageName(r.model),count(r.games),count(r.n),number(r.logloss,5),r.reference.toUpperCase(),n6(r.delta),range(r.lo,r.hi)])}/>
        </CollapsibleNote>
      </> : <Empty>이번 기간에 채점할 투구가 없습니다.</Empty>}
    </Section>}
    <Section title="실제 선택한 구종의 결과를 얼마나 잘 예측했나?" right={<span className={small}>{title}</span>}>
      <p className={muted}>아래 검증 지표는 {cohort(scope)} 전체 기준입니다. 오차가 낮을수록 예측이 정확합니다. 기준 대비 평균제곱오차 차이의 경기 군집 95% 구간이 0을 포함하면 개선을 단정하기 어렵습니다.</p>
      <DataTable label="모형별 실제 선택 구종의 기대 RV 예측" headers={["1구 모형","표본","RMSE","MAE","평균 편향","M4 대비 MSE","차이 95%","구종 제외 대비","차이 95%"]}
        rowStyle={i=>one[i].model==="m6"?highlight:""}
        rows={one.map(r=>[modelName(r.model),count(r.n),number(r.rmse,6),number(r.mae,6),rv(r.bias),n6(r.vs_m4),range(r.lo,r.hi),n6(r.vs_no_type),range(r.base_lo,r.base_hi)])}/>
      {two && <>
        <h3 className={sub}>최대 2구 합계 · M8 별도 검증</h3>
        <DataTable label="두 공 합계 검증" headers={["모형","표본","RMSE","MAE","후속 0 가정 대비 MSE","차이 95%"]}
          rows={[[modelName(two.model),count(two.n),number(two.rmse,6),number(two.mae,6),n6(two.vs_zero_next),range(two.pair_lo,two.pair_hi)]]}/>
      </>}
      <CollapsibleNote title="시간순 검증과 사건 정의">{v.notes.map(t=><p key={t}>{t}</p>)}</CollapsibleNote>
    </Section>
    <Section title="선택 확률 · 정보가 추가될 때의 예측력" right={<span className={small}>{title}</span>}>
      <DataTable label="다중분류 확률 검증" headers={["단계","표본","로그 손실","손실 차이","차이 95%","Brier","1위 적중","2위 이내","보정 오차","2% 미만"]}
        rows={stages.map(r=>[r.stage==="prob"?"M2 · 기존":stageName(r.stage),count(r.n),number(r.logloss,5),n6(r.delta),range(r.lo,r.hi),number(r.brier,5),
          pct(r.top1_pct),pct(r.top2_pct),ratio(r.ece,2),pct(r.extreme_pct)])}/>
      <p className={muted}>로그 손실과 Brier 점수가 작을수록 실제 구종 예측이 정확합니다. 손실 차이는 직전 단계 대비이며 기존 M2만 B1과 비교합니다. 보정 오차는 예측 확률과 관측 빈도의 차이입니다.</p>
    </Section>
    <Section title="전술 목적별 결과와 상황" right={<Choice label="투구당 사건" value={event} set={setEvent} items={Object.entries(risks)}/>}>
      <div className={small}>{title} · M6의 사건 확률을 구종 제외 기준과 비교합니다.</div>
      <DataTable label="사건별 보정 오차" headers={["모형","표본","관측","예측","Brier","보정 오차","Brier 차이","차이 95%"]}
        rows={events.map(r=>[modelName(r.model),count(r.n),pct(r.observed_pct,2),pct(r.predicted_pct,2),number(r.brier,6),ratio(r.ece,2),n6(r.delta_brier),range(r.lo,r.hi)])}/>
      <DataTable label="상황별 실제 사건" headers={["상황","표본","관측 수","관측 비율","M6 예측","평균 RE","관측 RV","사건 발생 RV","미발생 RV"]}
        rows={contexts.map(r=>[r.label,count(r.n),count(r.event_n),pct(r.observed_pct,2),pct(r.predicted_pct,2),rv(r.mean_re),rv(r.baseline_rv),rv(r.event_rv),rv(r.no_event_rv)])}/>
      <p className={muted}>상황은 중복될 수 있습니다. 사건별 RV 차이에는 타자와 카운트의 차이도 반영됩니다. 배터리가 실제로 무엇을 우선했는지는 알 수 없습니다.</p>
    </Section>
  </>;
}
