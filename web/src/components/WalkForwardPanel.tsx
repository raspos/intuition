import React, {useEffect, useState} from "react";
import { ArrowUpRight, ChevronDown } from "lucide-react";
import { apiGet } from "../api/client";
import { useLab } from "../context/FilterContext";
import { CollapsibleNote } from "./CollapsibleNote";

type Row = Record<string,any>;
const labels = ["선택 분류", "투수별 변화", "추천과 구사", "기준 민감도", "순위별 성과", "실제 RV 차이", "추천 확률"];
const groups = ["정규 리그", "정규 · KS 25명", "한국시리즈"];
const pitchNames:Record<string,string> = {FF:"직구",SL:"슬라이더",CH:"체인지업",CU:"커브",SI:"투심",FC:"커터",FS:"포크",ST:"스위퍼",KN:"너클볼"};
const fmt = (x:number, digits=2) => x==null ? "—" : x.toLocaleString("ko-KR",{minimumFractionDigits:digits,maximumFractionDigits:digits});
const signed = (x:number, digits=2) => (x>0?"+":"")+fmt(x,digits);
const pct = (x:number) => x == null ? "—" : fmt(x)+"%";
const n = (x:number) => fmt(x,0)+"구";
const names:Record<string,string> = {aligned:"일치",uncertain:"불확실",divergent:"불일치"};
const colors = ["#16b899","#8b9cb2","#ed9262"];
const tiny = "text-xs text-slate-600 dark:text-slate-400";
const link = "font-bold text-sky-700 dark:text-sky-300 hover:underline";
const btn = "px-3 py-2 text-sm rounded-lg font-semibold transition ";
function buttons(items:string[],sel:number,change:(i:number)=>void) {
  return <div className="flex flex-wrap gap-1">{items.map((item,i)=><button key={i} onClick={()=>change(i)} aria-pressed={sel===i}
    className={btn+(sel===i?"bg-sky-700 text-white":"text-slate-600 hover:bg-slate-200 dark:text-slate-300 dark:hover:bg-slate-700")}>{item}</button>)}</div>
}
function Table({heads,rows}:{heads:string[],rows:React.ReactNode[][]}) {
  return <div className="overflow-x-auto"><table className="w-full text-sm tabular-nums whitespace-nowrap text-right">
    <thead><tr>{heads.map((h,i)=><th className={"px-2 py-2 first:text-left "+tiny} key={i}>{h}</th>)}</tr></thead>
    <tbody>{rows.map((row,i)=><tr key={i} className="border-t border-slate-200 dark:border-slate-700/70 hover:bg-slate-100 dark:hover:bg-slate-800">
      {row.map((a,j)=><td key={j} className="px-2 py-2 first:text-left">{a}</td>)}</tr>)}</tbody></table></div>
}
function Bar({x,color="#38bdf8",max=100}:{x:number,color?:string,max?:number}){
  return <div className="h-2.5 rounded-sm overflow-hidden bg-slate-100 dark:bg-slate-700 min-w-[80px]">
    <div className="h-full rounded-sm" style={{width:Math.min(x/max*100,100)+"%",backgroundColor:color}}/></div>
}
function Delta({x,max,ci}:{x:number,max:number,ci?:number[]}){
  const at=(a:number)=>Math.min(100,Math.max(0,50+50*a/max));
  return <div className="relative h-5 min-w-[140px] rounded-sm bg-slate-100 dark:bg-slate-800">
    <div className="absolute h-full w-px bg-slate-500 left-1/2"/>
    {ci?<><div className="absolute h-0.5 bg-slate-500 dark:bg-slate-300 top-[9px]" style={{left:at(ci[0])+"%",width:at(ci[1])-at(ci[0])+"%"}}/>
      <span className="absolute w-3 h-3 top-1 rounded-full bg-sky-500 -translate-x-1/2" style={{left:at(x)+"%"}}/></>:
      <div className="absolute top-1 h-3" style={{background:x>0?colors[2]:colors[0],left:Math.min(50,at(x))+"%",width:Math.abs(at(x)-50)+"%"}}/>}
  </div>
}
function Stack({r}:{r:Row}) {
  return <div className="space-y-1.5">
    <div className="flex rounded-md overflow-hidden h-8 font-bold tabular-nums text-slate-950 text-sm">
      {Object.keys(names).map((k,i)=><div key={k} style={{width:r[k+"_pct"]+"%",background:colors[i]}} className="flex items-center justify-center overflow-hidden">
        {r[k+"_pct"]>12 ? fmt(r[k+"_pct"],1)+"%" : ""}</div>)}
    </div>
    <div className={"flex gap-x-4 gap-y-1 flex-wrap tabular-nums "+tiny}>{Object.keys(names).map((k,i)=><span key={k}>
      <span aria-hidden="true" className="inline-block size-2.5 rounded-full border border-slate-700/40 dark:border-slate-200/40" style={{backgroundColor:colors[i]}}/> {names[k]} {fmt(r[k],0)} · {pct(r[k+"_pct"])}</span>)}</div>
  </div>
}
export function WalkForwardPanel(){
  const [v,set]=useState<Row|null>(null);
  const [chart,choose]=useState(0);
  const [gi,group]=useState(2);
  const [filter,select]=useState<{key:string,id:string,label:string}|null>(null);
  const [idx,index]=useState(0);
  const {jumpToPerspective,jumpToGamePitch,resetFilters,setMenu}=useLab();
  useEffect(()=>{ apiGet<Row>("/api/research/wf").then(set).catch(()=>set({})) },[]);
  if(!v) return <div className={tiny}>시간순 평가 불러오는 중…</div>;
  if(!v.groups) return <div>시간순 평가 자료를 불러오지 못했습니다.</div>;
  const gs:Row[]=v.groups,g=gs[gi],key=g.group;
  const subset=(a:Row[])=>a.filter(r=>r.group===key);
  const support=subset(v.support.summary)[0];
  const click=(k:string,id:string,label:string)=><button className={link} onClick={()=>{select({key:k,id,label});index(0)}}>{label} ↗</button>;
  const matches:Row[]=filter ? v.examples.filter((r:Row)=>String(r[filter.key])===String(filter.id)):[];
  const p=matches[idx];
  const pitches=[...v.pitchers].sort((a,b)=>b.change_pp-a.change_pp);
  const showGroup=[2,3,6].includes(chart);
  const diff=v.context.ks_minus_reg25_pp;
  const [lo,hi]=v.context.approx_game_ci_pp;
  const forRank=(i:number)=>gs.map(r=>r.by_rank[i]);
  const largest=Math.max(...gs.flatMap(r=>r.by_rank.map((a:Row)=>Math.abs(a.rv))));
  const adj=gs.map(r=>r.adjusted.find((a:Row)=>a.outcome==="rv"));
  const bound=Math.max(...adj.flatMap(r=>[Math.abs(r.game.lo),Math.abs(r.game.hi)]));
  const more=<div className="flex flex-wrap gap-2 items-center justify-between border-t border-slate-200 dark:border-slate-700 pt-3">
    <span className={tiny}>Model C · v3.0.0 / WF1 · {showGroup ? groups[gi]+" "+n(g.n) : gs.map((r,i)=>groups[i]+" "+n(r.n)).join(" · ")}</span>
    <button className={link+" text-sm flex gap-1 items-center"} onClick={()=>setMenu("duel")}>타자와의 정보 대결 <ArrowUpRight size={16}/></button>
  </div>
  return <section aria-label="정규시즌 시간순 검증" className="rounded-xl bg-white dark:bg-[#161f30] border border-slate-200 dark:border-[#27354d] p-4 md:p-5 space-y-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><div className="font-bold text-xs tracking-widest text-sky-700 dark:text-sky-300">WALK-FORWARD · MODEL C 삼분류</div>
        <h2 className="text-xl font-bold mt-1">한국시리즈에서 불일치가 늘었을까?</h2>
        <p className="text-sm mt-1">같은 투수 25명의 정규시즌 대비 <b>{signed(diff)}%p</b> · 경기 군집 근사 95% 구간 {signed(lo)}~{signed(hi)}%p</p>
      </div>
      <div className="text-right"><span className={tiny}>KS 불일치 · {n(gs[2].divergent)} / {n(gs[2].n)}</span>
        <div className="text-2xl font-black tabular-nums text-orange-700 dark:text-orange-300">{pct(gs[2].divergent_pct)}</div></div>
    </div>
    {buttons(labels.map((a,i)=>String.fromCharCode(65+i)+" · "+a),chart,i=>{choose(i);select(null)})}
    {showGroup && buttons(groups,gi,i=>{group(i);select(null)})}
    {filter && <div className="bg-sky-50 dark:bg-sky-950/60 border border-sky-500/30 rounded-lg p-3 flex gap-3 flex-wrap items-center text-sm sticky top-2 z-10">
      <b>KS · {filter.label} {n(matches.length)}</b>
      {p ? <><select className="rounded bg-white dark:bg-slate-800 p-1.5 max-w-full" aria-label="한국시리즈 투구 선택" value={idx} onChange={e=>index(Number(e.target.value))}>
        {matches.map((a,i)=><option key={a.raw_record_id} value={i}>{a.series_game}차전 {a.inning}회 #{a.game_pitch_seq} · {a.pitcher_name} → {a.batter_name} · {a.count_before} {a.pitch_type}</option>)}</select>
        <button className={link} onClick={()=>{resetFilters();jumpToGamePitch(p.series_game,p.pa_id,p.raw_record_id)}}>GAME ↗</button>
        <button className={link} onClick={()=>{resetFilters();jumpToPerspective(p.raw_record_id)}}>PERSPECTIVE ↗</button></> : "KS 실제 투구 기록이 없습니다."}
      <button className="ml-auto" onClick={()=>select(null)}>닫기</button>
    </div>}
    {chart===0 && <>
      {gs.map((r,i)=><div key={r.group} className="grid lg:grid-cols-[10rem_1fr] items-start gap-2">
        <div><b className="text-sm">{groups[i]}</b> <span className={"lg:block "+tiny}>{r.games}경기 · {n(r.n)}</span></div>
        <Stack r={r}/></div>)}
      <CollapsibleNote title="분모와 시간순 검증 구간">
        <p>3~5월부터 학습해 6~10월을 월별로 평가했습니다. 월초 후보에 없는 구종·신규 투수·미상 {n(gs[0].excluded)}를 제외했습니다. 기존 KS는 실제 구종을 추가한 2구를 포함합니다. 이 2구 제외 시 {n(v.strict_ks.n)} 중 {n(v.strict_ks.divergent)} 불일치입니다.</p>
        <Table heads={["평가월","학습 경기","대상","분류 가능","리그 불일치","25명 불일치"]} rows={v.folds.slice(0,5).map((r:Row)=>[r.fold,r.train_games,n(r.total),n(r.eligible),...gs.slice(0,2).map(a=>pct(v.monthly.find((m:Row)=>m.group===a.group && m.fold===r.fold).divergent_pct))])}/>
      </CollapsibleNote>
    </>}
    {chart===1 && <>
      <p className={tiny}>투수 이름을 눌러 KS 투구를 선택하세요. 가로축은 KS − 정규시즌입니다.</p>
      <div className="overflow-y-auto max-h-[27rem]"><Table heads={["투수","정규 표본","정규 불일치","KS 표본","KS 불일치","감소 ← 0 → 증가","변화 %p","ΔRV 변화"]}
        rows={pitches.map(r=>[click("pitcher_id",r.pitcher_id,r.pitcher_name),n(r.reg_n),pct(r.reg_pct),n(r.ks_n),pct(r.ks_pct),
          <Delta x={r.change_pp} max={Math.max(...pitches.map(a=>Math.abs(a.change_pp)))}/>,signed(r.change_pp),signed(r.change_delta_rv,4)])}/></div>
    </>}
    {chart===2 && <>
      <div className="text-sm">평소 사용률 5% 미만 구종 · 추천 <b>{pct(support.rare_rec_pct)}</b> / 실제 <b>{pct(support.rare_actual_pct)}</b></div>
      <Table heads={["구종","추천 구수","추천 비중","실제 구수","실제 비중","차이 %p"]} rows={subset(v.support.rows).sort((a,b)=>b.actual_n-a.actual_n).map(r=>[
        click("pitch_type_code",r.pitch_type_code,pitchNames[r.pitch_type_code]||r.pitch_type_code),fmt(r.rec_n,0),<>{pct(r.rec_pct)}<Bar x={r.rec_pct} color={colors[2]}/></>,fmt(r.actual_n,0),<>{pct(r.actual_pct)}<Bar x={r.actual_pct}/></>,signed(r.diff_pp)])}/>
      <p className={tiny}>구종을 누르면 해당 구종을 실제로 던진 KS 투구를 살펴볼 수 있습니다. 희소 추천만으로 오류를 판정할 수 없습니다.</p>
    </>}
    {chart===3 && <>
      <Table heads={["판정 기준","불일치 비율","일치","불확실","불일치","불일치 − 일치 RV"]} rows={subset(v.sensitivity).map(r=>[r.label,<Bar x={r.divergent_pct} color={colors[2]}/>,pct(r.aligned_pct),pct(r.uncertain_pct),pct(r.divergent_pct),signed(r.diff_rv,5)])}/>
      <CollapsibleNote title="추천 방식 A~E와 재추출 안정성">
        <Table heads={["추천 방식","평균 후보 수","실제 포함률","관측 RV RMSE","MAE"]} rows={subset(v.methods).map((r,i)=>[["A · 1위","B · 상위 2","C · 상위 3","D · 유사 집합","E · 구사 가능성"][i],fmt(r.mean_size),pct(r.coverage_pct),fmt(r.rmse,5),fmt(r.mae,5)])}/>
        <p>D는 ΔRV가 0.01 및 1 SE 이내, E는 RV − 0.01 × ln(구사 확률)이 가장 낮은 공입니다. 집합의 평균 예측을 실제 RV와 비교했습니다. 포함률은 추천의 성과가 아닙니다.</p>
        {subset(v.stability).map(a=><p key={a.unit}>{a.unit==="games"?"경기":"타석"} 단위 {a.m}회 · 기존 1위와 {pct(a.top_agree_pct)} 일치 · SE 상관 {fmt(a.se_corr,3)}</p>)}
        <p>계층 사전을 고정하고 Ridge를 다시 적합했습니다. 후보 1위 비율은 부트스트랩 경험 비율입니다.</p>
      </CollapsibleNote>
    </>}
    {chart===4 && <Table heads={["기대 RV 순위","집단","표본","투수 유리 ← 0 → 타자 유리","실제 RV","헛스윙 / 스윙","스트라이크 획득"]} rows={[0,1,2,3].flatMap(i=>forRank(i).map((r,j)=>[j===0?["1위","2위","3위","4위 이하"][i]:"",groups[j],n(r.n),<Delta x={r.rv} max={largest}/>,signed(r.rv,5),pct(r.whiff_pct),pct(r.strike_pct)]))}/>}
    {chart===5 && <>
      <p className="text-sm">불일치 − 일치 · 불확실 제외 · 보정 후 관측 차이와 경기 군집 95% 구간</p>
      <Table heads={["집단","표본","일치 RV","불일치 RV","보정 차이","투수 유리 ← 0 → 타자 유리","95% 구간"]} rows={adj.map((a,i)=>[groups[i],n(a.n),signed(gs[i].by_category[0].rv,5),signed(gs[i].by_category[2].rv,5),signed(a.coef,5),<Delta x={a.coef} max={bound} ci={[a.game.lo,a.game.hi]}/>,signed(a.game.lo,4)+" ~ "+signed(a.game.hi,4)])}/>
      <p className={tiny}>투수·타자·구종·카운트·주자·아웃·이닝을 보정했습니다. KS는 5경기로 구간이 불안정합니다.</p>
      <CollapsibleNote title="관측 RV와 기대 RV, 타석 종료 결과">
        <Table heads={["집단","분류","표본","실제 RV","기대 RV","잔차","볼","종료구","출루율"]} rows={gs.flatMap((q,i)=>q.by_category.map((r:Row)=>[groups[i],names[r.category],n(r.n),signed(r.rv,5),signed(r.expected_rv,5),signed(r.residual,5),pct(r.ball_pct),n(r.terminal_pa.n),fmt(r.terminal_pa.obp,3)]))}/>
      </CollapsibleNote>
    </>}
    {chart===6 && <>
      <p className="text-sm">추천 구종의 예상 구사 확률이 5% 미만인 비중 <b>{pct(support.low_prob_pct)}</b></p>
      <Table heads={["구사 확률","추천 비중","표본","비율"]} rows={subset(v.support.bins).map((r,i)=>[r.label,<Bar x={r.pct} color={i===0?colors[2]:"#38bdf8"}/>,n(r.n),pct(r.pct)])}/>
      <CollapsibleNote title="구사 가능성과 관측 근거">{v.support.notes.slice(2,5).map((t:string)=><p key={t}>{t}</p>)}</CollapsibleNote>
    </>}
    {more}
    <CollapsibleNote title="일치·불확실·불일치의 기준과 해석">
      <p>1순위 일치 외에는 실제 구종과 최우선 후보의 기대 RV 차이가 1 SE 이상이면 불일치입니다. 나머지는 불확실입니다. DATA/INTUITION 이분류와 구분합니다.</p>
      <p>고정된 평가 집단을 비교하므로 경기 필터는 적용되지 않습니다. 미선택 구종의 실제 결과는 알 수 없습니다. 관측 차이에서 의도나 판단 오류를 추론하지 않습니다.</p>
      <p>실제 RV는 음수가 투수에게 유리합니다. 헛스윙률은 스윙 기준, 스트라이크 획득률은 인플레이 아웃을 포함한 투구 기준입니다. 2스트라이크 이후 일반 파울은 제외합니다.</p>
    </CollapsibleNote>
  </section>
}
