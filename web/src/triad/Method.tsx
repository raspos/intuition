import React,{useState} from "react";
import {Download,ChevronRight} from "lucide-react";
import {fmt,labels,type Group} from "./shared";

type Row=Record<string,any>;
const names:Row={league:"정규시즌 전체",roster:"KS 투수의 정규시즌",ks:"한국시리즈"};
const models:Row={prob:"M2 · 기존 선택 모형",b1:"B1 · 구사율",b2:"B2 · 좌우와 카운트",b3:"B3 · 배터리",b4:"B4 · 당일 이력",b5:"B5 · 직전 공",b6:"B6 · 맞대결",b7:"B7 · 구위 변화",b8:"B8 · 경기 상황",x1:"X1 · 포수 제외",x2:"X2 · 포수 포함"};
const events:Row={rv6:"실제 RV / 100구",residual:"실제 − 예상 RV / 100구",whiff:"헛스윙률 차이 (%p)",strike:"스트라이크율 차이 (%p)",ball:"볼 비율 차이 (%p)"};
const downloads:Row={RESULTS:"연구 결과",PATTERN_METHOD:"선택 모형 검증",CROSS:"교차 분류",OUTCOMES:"실제·기대 성과",KS_CLASSIFICATION:"KS 투구별 분류",CONDITIONS:"상황별 결과",SENSITIVITY:"기준 민감도",ADJUSTED:"조건 보정"};
const more:Row={SCORES:"모형 비교",MONTH:"월별 검증",CALIBRATION:"보정 구간",TYPE:"구종별 점수",PITCHER:"투수별 점수"};
for(const [key,label] of Object.entries(more))for(const scope of ["REG","KS"])downloads["PATTERN_"+scope+"_"+key]=(scope==="REG"?"정규":"KS")+" · "+label;
function Table({columns,rows}:{columns:string[];rows:any[][]}){
 return <div className="tri-scroll" tabIndex={0}><table className="tri-table"><thead><tr>{columns.map(c=><th key={c}>{c}</th>)}</tr></thead>
 <tbody>{rows.map((row,i)=><tr key={i}>{row.map((cell,j)=>j?<td key={j}>{cell}</td>:<th key={j}>{cell}</th>)}</tr>)}</tbody></table></div>
}
function Fold({title,children}:{title:string;children:React.ReactNode}){return <details><summary>{title}</summary><div className="tri-body">{children}</div></details>}
const per=(n:number)=>fmt(n,2)+"%";
function Scope({period,select}:{period:string;select:(k:string)=>void}){return <select aria-label="비교 대상" value={period} onChange={e=>select(e.target.value)}>{Object.keys(names).map(k=><option key={k} value={k}>{names[k]}</option>)}</select>}
export function Method({data,home,archives,open}:{data:Row;home:Row;archives:Record<string,string>;open:(a:string)=>void}){
 const [period,select]=useState("league");
 const [event,change]=useState("rv6");
 const sel=<Scope period={period} select={select}/>;
 const v=data.pattern,groups=home.scopes;
 const stats=v.regular.find((r:Row)=>r.stage===v.winner), opt=data.models.find((r:Row)=>r.model==="m5");
 const scores=(a:Row[])=>a.map(r=>[models[r.stage],fmt(r.n),fmt(r.logloss,5),fmt(r.brier,5),per(r.top1_pct),per(r.top2_pct),per(100*r.ece)]);
 const scoreHead=["모형","표본","LogLoss","Brier","1위","2위 이내","ECE"];
 const cond=data.conditions.filter((r:Row)=>r.scope===period);
 const context=[...new Set<string>(cond.map((r:Row)=>r.situation))];
 const interval=(r:Row)=>fmt(r.lo*100,3)+" ~ "+fmt(r.hi*100,3);
 return <div className="tri-method">
 <h1>연구 방법과 검증</h1>
 <div className="tri-models">
  <div><b className="ink-O">OPTIMIZATION</b><strong>경기 제약과 실행 가능성 · M5</strong>
    <p>정규 {fmt(opt.n)}구 · RV RMSE {fmt(opt.rmse,6)} · 관측 지지 {per(opt.supported_pct)}</p></div>
  <div><b className="ink-P">PATTERN</b><strong>구종 선택 확률 · {v.winner.toUpperCase()}</strong>
    <p>정규 {fmt(stats.n)}구 · 1위 {per(stats.top1_pct)} · LogLoss {fmt(stats.logloss,5)}</p></div>
 </div>
 <Fold title="데이터와 시간순 검증">
   <p>2026 KBO 경기 중계 기록과 투구 추적 자료를 연결했습니다. 정규시즌 720경기 221,538구를 시간순으로 사용했습니다. 3월 이력과 4~5월의 사전 예측을 바탕으로 6~10월에 매월 전월까지 학습하고 당일에는 직전 투구까지의 기록만 갱신했습니다.</p>
   <Table columns={["기간","학습 종료","평가 시작","경기","전체","평가","제외"]} rows={v.folds.map((f:Row)=>[f.fold,f.train_end,f.eval_start,f.games,fmt(f.total),fmt(f.n),fmt(f.total-f.n)])}/>
   <p>정규 평가 139,735구 중 사전 후보 밖 구종 954구와 실제 구종 미기록 1구를 제외했습니다. KS 5경기 1,592구는 전부 평가했습니다. 이전 연구에서 결과를 여러 차례 확인했으며 학습·모형 선정에서는 제외했습니다.</p>
 </Fold>
 <Fold title="모델 추천과 기대 실점">
   <p>v6의 RV는 해당 투구에 따른 득점에 투구 후 기대실점을 더하고 투구 전 기대실점을 뺀 값입니다. 주자 8상태 × 아웃 3상태에 볼카운트 12개를 결합하고 희소 상태를 축소 추정합니다. 음수가 투수에게 유리합니다. 100구 환산은 1구 평균에 100을 곱합니다.</p>
   <Table columns={["정규 모형","RMSE","MAE","관측 지지","희소 추천","분포 거리"]} rows={data.models.map((m:Row)=>[m.model.toUpperCase(),fmt(m.rmse,6),fmt(m.mae,6),per(m.supported_pct),per(m.mass_rare_pct),fmt(m.total_variation,3)])}/>
   <p>M5의 예측 오차는 M4보다 작지 않았습니다. 관측 지지 비중이 높고 투수별 구사 가능성, 표본, 평균 추정 구간과 기존 대안 규칙이 함께 검증돼 v6.0 추천을 고정했습니다. M6는 오차가 커졌고 M7과 M8의 전략 효과도 확인되지 않았습니다. 추천은 현재 모형의 제안입니다. 던지지 않은 공의 실제 결과는 알 수 없습니다.</p>
   <p>실행 후보에서 예상 RV에 평균 표준오차의 절반, 표본 비용 σ / (2√(n+20)), 확률 비용 −0.005 ln p를 더한 점수가 가장 낮은 구종을 추천합니다. σ는 과거 학습 RV의 표준편차, p는 기존 M2의 확률입니다. 새 PATTERN 확률을 추천 점수에 넣지 않았습니다.</p>
 </Fold>
 <Fold title="패턴 예측력과 확률 보정">
   <p>사용 이력에서 출발해 구종별 선택 확률의 합을 100%로 맞춥니다. 이전 P1~P4의 배터리·상황 정보를 확장한 조건부 로짓 모형에 투수·타자 이력, 직전 1~3구, 당일 구위와 위치, 최근 노출을 넣었습니다. X1은 포수와 배터리 정보를 빼고 다시 적합한 대조 모형입니다.</p>
   <Table columns={scoreHead} rows={scores(v.regular)}/>
   <p>기존 모형 중 정규 로그 손실이 가장 낮은 B4와 비교했습니다. X2의 로그 손실 차이는 −0.04137, 경기 군집 95% 구간은 −0.04409 ~ −0.03865입니다. 구간 상한이 0보다 낮고 Brier도 낮아 X2를 선정했습니다. 1위 확률과 적중률의 차이를 10개 구간에서 가중 평균한 ECE는 오히려 커졌습니다.</p>
   <b>한국시리즈에서의 재평가</b><Table columns={scoreHead} rows={scores(v.ks.filter((r:Row)=>["b4","prob","x1","x2"].includes(r.stage)))}/>
 </Fold>
 <Fold title="세 집단 분류와 교차 집계">
   <p>실제 구종이 추천 1위면 OPTIMIZATION, 추천과 다르고 선택 확률 1위면 PATTERN, 두 1위 모두와 다르면 INTUITION입니다. 동점은 실제 결과를 보기 전에 정해진 기존 후보 순서를 따릅니다. 과거 DATA·INTUITION 이분류나 Model C 삼분류와 별개입니다.</p>
   <Table columns={["집단","두 모델","추천만","예측만","둘 다 불일치","평가 전체"]} rows={Object.entries(names).map(([k,t])=>[t,...["both","opt","pred","neither"].map(j=>fmt(groups[k].cross[j])),fmt(groups[k].n)])}/>
   <p>추천과 예측 사이에 가치의 우열을 두지 않습니다. INTUITION은 분류를 위한 정의이며 실제 선수의 의도나 오류를 뜻하지 않습니다.</p>
 </Fold>
 <Fold title="실행 가능성, 관측 지지와 희소 구종">
   <p>투수의 과거 구종 표본이 15구 이상이고 기존 선택 확률 3% 이상, 좌우·카운트 표본 3구 이상, 당일 2구 이상 중 하나를 충족하면 허용합니다. 과거 5구와 상황 3구 이상을 함께 충족하거나 당일 3구 이상이어도 가능합니다. 모두 제한되면 전체 후보를 복원합니다.</p>
   <p>관측 지지는 기존 B8 확률 2% 이상과 투수·타자 좌우·카운트·구종 표본 3구 이상을 함께 요구합니다. 실제 구종의 희소 여부는 과거 사용률 5% 미만으로 판단합니다. 표본 수 n과 유효 경기 수는 다릅니다. 유효 경기 수는 셀의 경기별 표본 수 합의 제곱을 제곱합으로 나눕니다.</p>
   <p>이전 M1 공통 131,406구에서 희소 추천은 M5 예상 RV만 사용하면 15.05%, 실행 가능성 적용 후 4.53%, 표본·확률 비용까지 반영하면 0.27%였습니다. 위 모형 비교의 희소 지표는 과거 사용률이 있는 132,996구 기준입니다. 과도한 억제 가능성이 남습니다.</p>
 </Fold>
 <Fold title="동률과 대안, 분류 민감도">
   {sel}<Table columns={["기준","추천","패턴","직관","직관 비중"]} rows={data.sensitivity.filter((r:Row)=>r.scope===period).map((r:Row)=>[r.rule==="두 모형 모두 2위 이내"?"각 모델의 상위 2개":r.rule,fmt(r.O),fmt(r.P),fmt(r.I),per(100*r.I/r.n)])}/>
   <p>상위 2개를 적용할 때도 추천에 먼저 포함하고 나머지에서 패턴 일치를 셉니다. 추천 대안은 조정 점수가 1위와 0.01 이내이고 평균의 근사 95% 구간이 겹치는 실행 후보입니다. 별도 RV 민감도는 전체 최저 예상 RV와의 격차를, 확률 민감도는 PATTERN 최대 확률과의 격차를 사용합니다. 기본 분류는 그대로 둡니다.</p>
 </Fold>
 <Fold title="조건 보정과 경기 단위 신뢰구간">
   {sel}<select aria-label="보정 지표" value={event} onChange={e=>change(e.target.value)}>{Object.entries(events).map(([k,l])=><option key={k} value={k}>{l}</option>)}</select>
   <Table columns={["집단 차이","표본","경기","보정 차이","95% 구간"]} rows={data.adjusted.filter((r:Row)=>r.scope===period&&r.field===event).map((r:Row)=>[r.pair.split("−").map((k:Group)=>labels[k]).join(" − "),fmt(r.n),r.games,fmt(r.diff*100,3),interval(r)])}/>
   <p>선형 회귀로 주자·아웃, 카운트, 투타 좌우, 이닝, 점수 차, 후반 접전, 선발 여부와 타순 회전을 보정했습니다. 같은 경기의 오차를 묶어 경기 수 − 1 자유도의 t 구간을 계산했습니다. 한국시리즈 5경기로는 차이를 정밀하게 구분하기 어렵습니다. 관측 연관성을 인과 효과로 해석하지 않습니다.</p>
 </Fold>
 <Fold title="경기 상황과 타석 길이">
   {sel}<Table columns={["상황","전체 투구","추천","패턴","직관"]} rows={context.map(k=>{const s=cond.filter((r:Row)=>r.situation===k);return [k,fmt(s[0].total),...s.map((r:Row)=>per(100*r.n/r.total))]})}/>
   <p>상황별 표본은 서로 겹칩니다. 긴 타석은 더 많은 투구를 기여합니다. 각 타석에 같은 총 가중치를 주면 다음과 같이 비중이 변합니다.</p>
   <Table columns={["가중 기준",...Object.values(labels)]} rows={[["투구 동일",...groups[period].counts.map((n:number)=>per(100*n/groups[period].n))],["타석 동일",...groups[period].equal_pa.map((n:number)=>per(100*n))]]}/>
   <p>타석 성과는 종료구의 분류만 사용합니다. 한국시리즈 413타석 중 무투구 고의4구 2건을 제외한 411타석입니다. 헛스윙률의 분모는 투구 또는 스윙으로 구분합니다.</p>
 </Fold>
 <Fold title="누출 점검과 연구 한계">
   <p>6월 {v.leakage.games}경기에서 경기 81번째부터 이후까지 {fmt(v.leakage.altered_rows)}구의 구종과 사후 관측을 바꿨습니다. 81번째 공의 {fmt(v.leakage.candidates)}개 후보에서 사전 입력과 PATTERN 예측의 최대 변화는 {v.leakage.max_change}이었습니다. 이 검사는 해당 시점과 교란 변수에 한정됩니다.</p>
   <p>실제 사인, 거부 여부, 목표 코스, 타자의 예상은 알 수 없습니다. 포수 포함 전후 차이는 두 모형의 예측 차이입니다. 구단에서 행동 예측과 성과 추천을 어떻게 결합하는지는 전문가 인터뷰로 확인할 질문입니다. 성과 추천의 현실성과 불확실성 개선을 후속 과제로 남겼습니다.</p>
 </Fold>
 <Fold title="이전 연구 기록과 분석 도구">
   <p>버전별 분류와 실험 화면을 원래 정의로 보존했습니다. 날짜별 공개 글과 이 브라우저에 저장한 개인 기록도 여기에서 열 수 있습니다.</p>
   <div className="tri-refs">{Object.entries(archives).map(([k,l])=><button key={k} onClick={()=>open(k)}>{l}<ChevronRight size={16}/></button>)}</div>
 </Fold>
 <Fold title="연구 문서와 CSV 다운로드">
   <div className="tri-refs">{Object.entries(downloads).map(([k,l])=><a href={"./research/"+k+(["RESULTS","PATTERN_METHOD"].includes(k)?".md":".csv")} key={k} download>{l}<Download size={16}/></a>)}</div>
   <a className="tri-link" href="https://github.com/raspos/intuition/tree/main/docs" target="_blank" rel="noreferrer">이전 연구 보고서와 원본 집계표 ↗</a>
 </Fold>
 </div>
}
