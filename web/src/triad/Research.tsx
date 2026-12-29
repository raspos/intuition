import React,{useState} from "react";
import {fmt,pitchName} from "./shared";

type Row=Record<string,any>;
const exp:Row={O:"최적화",P:"패턴",D:"통합"};
const specs:Row={raw:"단순 차이",context:"상황 보정",with_type:"상황 + 구종"};
const questions:Row={rv6:"실제 RV / 100구",expected:"예상 RV / 100구",residual:"실제 − 예상 / 100구",whiff:"헛스윙 / 투구 (%p)",whiff_swing:"헛스윙 / 스윙 (%p)",strike:"스트라이크 (%p)",ball:"볼 (%p)",is_in_play:"인플레이 (%p)",avg:"피타율",obp:"피출루율",slg:"피장타율",ops:"피OPS",k:"삼진 / 타석 (%p)",walk:"볼넷 / 타석 (%p)"};
const variables:Row={rv_rank:["예상 RV 순위 1단계 하락",1],rv_gap:["ΔRV +0.01점",.01],pattern:["실제 구종 확률 +10%p",.1],prob_gap:["1위와 차이 +10%p",.1],pattern_rank:["확률 순위 1단계 하락",1],surprise:["Surprise +1비트",1]};
const rules:Row={top1:"1위",top2:"상위 2개",alternatives:"유사 대안 포함",rv_gap_01:"ΔRV ≤ 0.01 포함",ci_overlap:"추정 구간 중첩",prob_ge_5:"확률 ≥ 5%",prob_ge_10:"확률 ≥ 10%",prob_ge_20:"확률 ≥ 20%",gap_le_2:"확률 차 ≤ 2%p",gap_le_5:"확률 차 ≤ 5%p",gap_le_10:"확률 차 ≤ 10%p",top2_union:"양쪽 상위 2개 합집합",alternatives_or_gap:"대안 또는 확률 차 ≤ 5%p",far_both_complement:"두 기준 모두 먼 경우만 제외"};
const subsets:Row={second_opt:"추천 순위 2위",second_rv:"예상 RV 2위",alternative:"유사 대안",second_pattern:"패턴 2위",within_05:"확률 차 ≤ 5%p",close_either:"대안 또는 확률 차 ≤ 5%p",far_both:"두 기준 모두 먼 선택",not_ranked:"구사 가능성 제한",limited:"구사 가능성 제한",delta_gt_01:"ΔRV > 0.01",delta_negative:"ΔRV < 0",within_01:"|ΔRV| ≤ 0.01"};
const sets:Row={adjusted_rank:"최적화 불일치 · 최종 추천 순위",raw_rank:"최적화 불일치 · 예상 RV 순위",nonmatch:"최적화 불일치 · 대안과 격차",probability:"실제 구종의 예측 확률",prob_rank:"패턴 불일치 · 확률 순위",intuition:"INTUITION 세부 분석"};
const signed=(x:number|null,d=3)=>x==null?"—":(x>0?"+":"")+fmt(x,d);
const pval=(v:number)=>v==null?"—":v<.001?"<0.001":fmt(v,3);
function T({cols,rows}:{cols:string[];rows:any[][]}){
 return <div className="tri-scroll" tabIndex={0}><table className="tri-table"><thead><tr>{cols.map(c=><th key={c}>{c}</th>)}</tr></thead>
 <tbody>{rows.map((r,i)=><tr key={i}>{r.map((v,j)=>j?<td key={j}>{v}</td>:<th key={j}>{v}</th>)}</tr>)}</tbody></table></div>
}
function Select({labels,value,onChange,title}:{labels:Row;value:string;onChange:(s:string)=>void;title:string}){
 return <select aria-label={title} value={value} onChange={e=>onChange(e.target.value)}>{Object.entries(labels).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>
}
export function Research({data,scope}:{data:Row;scope:string}){
 const [measure,pick]=useState("rv6"),[spec,choose]=useState("raw"),[subset,subsetPick]=useState("intuition");
 const tests=data.tests.filter((r:Row)=>r.scope===scope);
 const factor=["avg","ops","obp","slg"].includes(measure)?1:100;
 const ci=(r:Row,factor:number,pa=false)=>signed(r[pa?"pa_lo":"lo"]*factor)+" ~ "+signed(r[pa?"pa_hi":"hi"]*factor);
 const main=tests.filter((r:Row)=>r.kind==="contrast"&&r.field===measure);
 const paired=tests.filter((r:Row)=>r.kind==="paired"&&r.field===measure&&r.spec===spec);
 const slopes=tests.filter((r:Row)=>r.kind==="slope"&&r.field==="rv6"&&r.spec===spec);
 const details=data.details[scope].filter((r:Row)=>r.section===subset);
 return <div className="tri-body">
 <p><b>불일치 − 일치</b>로 계산합니다. 통합 실험은 INTUITION − DATA입니다. 실제 RV 차이가 양수면 일치군에서 실점 가치가 더 낮았습니다. 같은 공을 세 번 비교하므로 실험 간 차이에는 공분산을 반영합니다.</p>
 <Select labels={questions} value={measure} onChange={pick} title="실험 성과 지표"/>
 <T cols={["실험","조건","표본","차이","경기 군집 95%","표준화 차이","p","Holm p","타석 군집 95%"]} rows={main.map((r:Row)=>[exp[r.experiment],specs[r.spec],fmt(r.n),signed(r.diff*factor),ci(r,factor),signed(r.effect),pval(r.p),pval(r.p_holm),ci(r,factor,true)])}/>
 <p>상황 보정은 투수·타자·포수·볼카운트·주자·아웃·이닝·점수 차·누적 투구 수·타순 회전을 고려합니다. 구종을 추가하면 같은 종류의 공 안에서 비교해 구종 선택에 따른 차이 일부가 빠집니다. 각 조건에서 따로 추정한 관측 연관성입니다.</p>
 <p>평가 집단마다 378개 비교의 양측 p값에 Holm 보정을 적용했습니다. 95% 구간은 개별 비교 기준입니다. 표준화 차이는 결과의 표준편차 단위이며 OPS는 출루율과 장타율 차이를 더해 원단위만 제공합니다. OPS의 표본 수는 출루율 분모이며 타수는 별도입니다.</p>
 {scope==="ks"&&<p><strong>한국시리즈는 5경기입니다.</strong> 경기 군집 구간은 자유도 4인 t 근사입니다. 같은 경기 안의 타석들도 연관될 수 있어 타석 군집 구간은 참고용입니다.</p>}
 <details><summary>실험 간 차이와 연속 분석</summary><div className="tri-body">
 <Select labels={specs} value={spec} onChange={choose} title="보정 조건"/>
 <b>{questions[measure]} · 공통 표본을 고려한 실험 간 차이</b>
 <T cols={["두 차이의 차","차이","95% 구간","Holm p"]} rows={paired.map((r:Row)=>[exp[r.experiment]+" − "+exp[r.other],signed(r.diff*factor),ci(r,factor),pval(r.p_holm)])}/>
 <b>설명 변수가 변할 때 실제 RV 차이 · 100구당</b>
 <T cols={["변화 단위","기울기 환산","95% 구간","Holm p"]} rows={slopes.map((r:Row)=>{const [v,f]=variables[r.predictor];return [v,signed(r.diff*f*100),ci(r,f*100),pval(r.p_holm)]})}/>
 <p>각 변수의 선형 기울기를 별도로 추정합니다. ΔRV는 실제 구종과 최종 추천 구종의 예상 RV 차이입니다. Surprise는 −log₂(실제 구종 확률)로, 1비트가 늘면 확률은 절반이 됩니다. 타자가 예상한 구종은 알 수 없습니다.</p>
 </div></details>
 <details><summary>순위·확률 구간과 INTUITION 세부 분석</summary><div className="tri-body">
 <Select labels={sets} value={subset} onChange={subsetPick} title="구간 분석"/>
 <T cols={["구분","투구","비중","실제 RV / 100구","예상 RV / 100구","헛스윙 / 투구"]} rows={details.map((r:Row)=>[
 subsets[r.label]??(subset==="probability"?r.label.replace("-","~")+"%":r.label+"위"),fmt(r.n),fmt(100*r.share,2)+"%",r.n?signed(100*r.rv):"—",r.n?signed(100*r.expected):"—",r.n?fmt(100*r.whiff,2)+"%":"—"])}/>
 <p>확률 구간은 하한을 포함하고 상한을 제외합니다. 마지막은 100%까지입니다. 대안과 세부 항목은 겹칠 수 있습니다. 두 기준 모두 먼 선택은 최적화 상위 2개와 유사 대안 밖이면서 ΔRV가 0.01보다 크고, 패턴 순위 3위 이하·확률 10% 미만·1위와 차이 5%p 초과를 함께 충족한 공입니다.</p>
 {scope==="ks"&&<><b>인터뷰 후보 · 기준별 첫 사례, 중복 제외</b><div className="tri-refs">{data.examples.map((r:Row)=><a key={r.reason} href={"?tab=game&game="+r.series_game+"&pitch="+encodeURIComponent(r.raw_record_id)}><span>{subsets[r.reason]}<br/>{r.series_game}차전 {r.game_pitch_seq}구 · {r.pitcher_name} vs {r.batter_name}<br/>{pitchName(r.code)} ↗</span></a>)}</div></>}
 </div></details>
 <details><summary>판정 기준별 민감도</summary><div className="tri-body">
 <T cols={["실험","비교 기준","해당 투구","비중","RV 차 / 100구","경기 군집 95%"]} rows={data.sensitivity.filter((r:Row)=>r.scope===scope).map((r:Row)=>[exp[r.experiment],rules[r.rule],fmt(r.match),fmt(r.rate*100,2)+"%",r.diff!=null?signed(r.diff*100):"—",r.diff!=null?ci(r,100):"—"])}/>
 <p>주 분석은 각 모델의 1위 기준으로 고정했습니다. 대안은 구사 가능 후보 중 조정 점수 차가 0.01 이내이고 평균의 추정 구간이 겹치는 구종입니다. 최소 확률 조건은 1위 여부와 별개로 적용합니다. 감도 분석의 개별 95% 구간은 탐색용입니다.</p>
 </div></details>
 </div>
}
