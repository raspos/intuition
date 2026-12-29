import React, { useState } from "react";
import { CollapsibleNote } from "../components/CollapsibleNote";
import { accent, count, DataTable, field, muted, number, pct, PitchMark, rv, Section, small, Switch } from "./DecisionUI";

type Row = Record<string, any>;
type Rows = "metrics" | "events" | "selection" | "choices" | "transitions" | "contexts" | "pitchers" |
  "frequency" | "alternatives" | "legacy_transitions" | "policy" | "coverage" | "monthly" | "targets" | "tests" | "calibration";
export type Comparison = Record<Rows, Row[]> & { notes: string[]; legacy_ks: Row };
const titles: Record<string, string> = {
  primary: "투수 주력", common: "상황 최빈", m1: "M1 · 기존 8계층", m2: "M2 · 구사 가능성",
  m3: "M3 · 상황 가치", m4: "M4 · 경기 제약", m5: "M5 · 적응형",
};
const risks: Record<string, string> = { whiff: "헛스윙", strike: "스트라이크", bb: "볼넷", run_event: "주루 사건", top1: "구종 1위" };
const groups = ["정규 리그", "정규 · KS 25명", "한국시리즈"];
const place = (x: Row, digits = 4, prefix = "") => x[prefix+"lo"] == null || x[prefix+"hi"] == null ? "—" :
  `[${number(x[prefix+"lo"], digits, true)}, ${number(x[prefix+"hi"], digits, true)}]`;
const model = (r: Row) => titles[r.model] || r.model;
const selectedRow = (items: Row[], key: string) => (i: number) => items[i].model === key ? "bg-sky-500/10 font-semibold" : "";

function RateBar({ value }: { value: number | null }) {
  return <div className="flex items-center justify-end gap-2">
    <div className="h-2 w-20 overflow-hidden rounded-sm bg-slate-200 dark:bg-slate-700" aria-hidden>
      <div className="h-full bg-sky-600 dark:bg-sky-400" style={{ width: (value ?? 0) + "%" }}/>
    </div><span className="min-w-[3.5rem]">{pct(value)}</span>
  </div>;
}

function ModelSelect({ current, update }: { current: string; update: (s: string) => void }) {
  return <select aria-label="집계 기준 모델" className={field + " max-w-56"} value={current} onChange={e => update(e.target.value)}>
    {Object.entries(titles).map(([k, title]) => <option key={k} value={k}>{title}</option>)}
  </select>;
}

function Outcomes({ data, keyName }: { data: Comparison; keyName: string }) {
  const [index, setIndex] = useState(2);
  const rows = data.choices.filter(r => r.group === keyName);
  const transition = data.transitions.find(r => r.group === keyName && r.model === ["m3","m4","m5"][index]);
  const legacy = data.legacy_ks;
  const alt = data.alternatives.find(r => r.group === keyName);
  return <>
    <Section title="1위 일치 여부와 실제 성과" right={<span className={small}>투구당 상황 RV · 음수는 투수 유리</span>}>
      <DataTable label="DATA와 INTUITION 관측 성과" headers={["모델", "표본", "DATA", "INTUITION", "DATA 비율", "DATA RV", "INTUITION RV", "차이", "경기 군집 95% 구간", "타석 군집 95% 구간"]}
        rows={rows.map(r => [model(r), count(r.n), count(r.data_n), count(r.intuition_n), <RateBar value={r.data_pct}/>,
          rv(r.data_rv), rv(r.intuition_rv), rv(r.diff_rv), place(r), place(r, 4, "pa_")])}/>
      <div className={muted}>DATA는 1위 일치, INTUITION은 나머지입니다. 차이는 INTUITION에서 DATA를 뺀 값입니다.</div>
      {keyName === "ks" && legacy && <div className="rounded-lg bg-slate-100 p-3 text-sm dark:bg-slate-900">
        <b>기존 v3 이분류 보존본</b> · {count(legacy.n)}구 · DATA {count(legacy.data_n)}구 / INTUITION {count(legacy.intuition_n)}구 · 기존 RV 차이 {rv(legacy.diff_rv)}
        {data.legacy_transitions?.filter(r => r.model === "m5").map(r => <p key={r.model} className="mt-2">
          KS 전체를 M5로 재분류하면 DATA {count(r.new_data_n)}구 · INTUITION {count(r.new_intuition_n)}구입니다.
          {" "}DATA로 이동 {count(r.to_data)}구 · INTUITION으로 이동 {count(r.to_intuition)}구 · 추천 변경 {count(r.rec_changed)}구.
          {" "}같은 상황 RV에서 두 집단의 차이는 {rv(r.m1_diff_rv)}에서 {rv(r.new_diff_rv)}로 바뀝니다.
        </p>)}
        <p className={muted + " mt-1"}>기존 KS 표는 사후에 후보로 추가한 2구를 포함합니다. 위 M1은 실제 구종이 사전 후보에 있고 전이를 확인한 표본에서만 평가했습니다.</p>
      </div>}
    </Section>
    {transition && <Section title="같은 투구에서 분류가 바뀐 경우" right={<Switch labels={["M1 → M3","M1 → M4","M1 → M5"]} label="전환 비교" value={index} onChange={setIndex}/>}>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {[["공통 투구", count(transition.n) + "구"], ["추천 변경", pct(transition.rec_changed_pct)],
          ["이분류 변경", pct(transition.changed_pct)], ["DATA 비중 변화", number(transition.shift_pp, 2, true) + "%p"]].map(([k,v]) =>
          <div key={k} className="rounded-lg bg-slate-100 p-3 dark:bg-slate-900"><div className={small}>{k}</div><b className="text-lg">{v}</b></div>)}
      </div>
      <DataTable label="모형 간 이분류 이동" headers={["M1", transition.model.toUpperCase(), "투구 수", "비중", "관측 상황 RV"]}
        rows={([["DATA","DATA","both_data"], ["DATA","INTUITION","to_intuition"],
          ["INTUITION","DATA","to_data"], ["INTUITION","INTUITION","both_intuition"]]).map(([a,b,k]) => [
            a, b, count(transition[k]), <RateBar value={transition.n ? 100*transition[k]/transition.n : null}/>, rv(transition[k+"_rv"]),
          ])}/>
      <DataTable label="동일 분모의 성과 차이" headers={["기준", "DATA 비율", "DATA RV", "INTUITION RV", "차이", "경기 군집 95% 구간"]}
        rows={["m1_","new_"].map((k,i) => [i ? model(transition) : titles.m1, pct(transition[k+"data_pct"]), rv(transition[k+"data_rv"]),
          rv(transition[k+"intuition_rv"]), rv(transition[k+"diff_rv"]), place(transition, 4, k)])}/>
    </Section>}
    {alt && <Section title="M5 대안 집합과 관측 결과" right={<span className={small}>{count(alt.n)}구 · 1위 포함 평균 {number(alt.mean_size,2)}종</span>}>
      <p className={muted}>복수 후보 {pct(alt.multi_pct)} · 실제 구종 포함 {pct(alt.hit_pct)} · 아래 대안 분류는 위 이분류와 별개입니다.</p>
      <DataTable label="M5 1위·대안·집합 밖" headers={["판정", "표본", "상황 RV", "경기 군집 95% 구간", "기존 RV"]}
        rows={[["top","1위 일치"], ["other","다른 대안"], ["outside","집합 밖"]].map(([k,title]) =>
          [title, count(alt[k+"_n"]), rv(alt[k+"_rv"]), place(alt,4,k+"_"), rv(alt[k+"_old_rv"])])}/>
    </Section>}
  </>;
}

function Validation({ data, keyName }: { data: Comparison; keyName: string }) {
  const [tab, select] = useState(0);
  const [mk, setMk] = useState("m5");
  const [person, setPerson] = useState("");
  const [event, setEvent] = useState("whiff");
  const sub = (name: Rows) => (data[name] || []).filter(r => r.group === keyName);
  const one = (name: Rows) => sub(name).filter(r => r.model === mk);
  const metrics = sub("metrics"), m2 = sub("selection")[0], policy = sub("policy")[0];
  const m5 = metrics.find(r => r.model === "m5");
  const prior = sub("coverage")[0];
  const paired = sub("tests").filter(r => r.model === "m5" && r.score === "rv_mse" && (r.reference === "m4" || r.reference === "m1"));
  const events = sub("events").filter(r => r.event === event);
  const highlights = data.pitchers.filter(r => r.model === mk && r.group === (keyName === "ks_pitchers" ? "league" : keyName));
  const frequency = data.frequency.filter(r => r.model === mk && r.group === (person && keyName === "ks_pitchers" ? "league" : keyName) && (r.pitcher_name || "") === person);
  const tests = sub("tests").filter(r => r.score === "rv_mse" || r.score === "rv_mae");
  const picker = <ModelSelect current={mk} update={setMk}/>;
  return <>
    <Switch label="검증 항목" labels={["예측 오차", "구사 가능성과 위험", "상황·투수별 추천", "기대득점 검증"]} value={tab} onChange={select}/>
    {tab === 0 && <>
      {m5 && policy && <Section title="정확도와 희소 구종 추천을 따로 보면">
        <div className="grid gap-4 text-sm leading-relaxed md:grid-cols-2">
          <div>
            <b className={accent}>실제 구종의 RV 오차</b>
            {paired.map(r => <p key={r.reference}>M5와 {r.reference.toUpperCase()}의 평균제곱오차 차이 {number(r.difference,6,true)} · 경기 군집 95% 구간 {place(r,6)}.
              {" "}{r.lo <= 0 && r.hi >= 0 ? "오차 감소가 뚜렷하지 않습니다." : r.hi < 0 ? "M5의 오차가 작았습니다." : "M5의 오차가 컸습니다."}</p>)}
          </div>
          <div>
            <b className={accent}>과거 사용률 5% 미만</b>
            <p>실제 {pct(m5.rare_actual_pct,2)} · 기대 RV만으로 선택 {pct(policy.raw_rare_pct,2)} · 제약 적용 {pct(m5.rare_rec_pct,2)}</p>
            <p>{m5.rare_rec_pct < m5.rare_actual_pct ? "제약을 적용한 뒤 실제보다 적게 추천했습니다. 희소 구종을 지나치게 억제할 가능성이 있습니다." : "제약 적용 후에도 실제 이상으로 추천했습니다."}</p>
            <p className={muted}>과거 사용률 확인 {count(m5.rare_n)}구 · 이전 월까지 이력이 없는 {count(prior?.missing_use)}구 제외</p>
          </div>
        </div>
      </Section>}
      <Section title="추천 일치율과 실제 구종의 상황 RV 예측 오차">
        <DataTable label="모델별 검증 결과" headers={["모델", "표본", "일치율", "RMSE", "MAE", "평균 오차", "희소 추천", "실제 희소", "공통 일치율", "공통 RMSE"]}
          rows={metrics.map(r => [model(r), count(r.n), <RateBar value={r.hit_pct}/>, number(r.rmse), number(r.mae), rv(r.bias),
            pct(r.rare_rec_pct), pct(r.rare_actual_pct), pct(r.common_hit_pct), number(r.common_rmse)])}
          rowStyle={selectedRow(metrics,"m5")}/>
        <p className={muted}>일치율만으로 추천 성과를 판단할 수 없습니다. M1의 기존 RV 기준 RMSE는 {number(metrics.find(r => r.model === "m1")?.old_rmse)}입니다.</p>
        {policy && <div className="space-y-1 rounded-lg bg-slate-100 p-3 text-sm dark:bg-slate-900">
          <b>M5 기대 RV 단독 → 제약 반영</b> · {count(policy.n)}구 중 추천 {pct(policy.changed_pct)} 변경
          <div>일치율 {pct(policy.raw_hit_pct)} → {pct(policy.hit_pct)} · 희소 추천 {pct(policy.raw_rare_pct)} → {pct(policy.rare_rec_pct)}</div>
        </div>}
      </Section>
      <Section title="동일 투구에서 예측 오차 차이" right={<span className={small}>비교 모형 − 기준 모형 · 음수는 오차 감소</span>}>
        <DataTable label="오차의 짝 비교" headers={["기준 → 비교", "척도", "표본", "오차 차이", "경기 군집 95% 구간", "타석 군집 95% 구간"]}
          rows={tests.map(r => [r.reference.toUpperCase() + " → " + r.model.toUpperCase(), r.score === "rv_mse" ? "MSE" : "MAE",
            count(r.n), number(r.difference,6,true), place(r,6), place(r,6,"pa_")])}/>
      </Section>
    </>}
    {tab === 1 && <>
      {m2 && <Section title="M2 구사 가능성 · 실제 구종 예측">
        <DataTable label="M2 다중분류 검증" headers={["표본", "로그손실", "Brier", "1위 ECE", "1위 평균 확률", "실제 일치율"]}
          rows={[[count(m2.n), number(m2.logloss), number(m2.brier), number(m2.ece), pct(m2.predicted_pct), pct(m2.observed_pct)]]}/>
      </Section>}
      <Section title="투구당 사건 확률 검증" right={<select aria-label="검증 사건" className={field + " max-w-44"} value={event} onChange={e => setEvent(e.target.value)}>
        {Object.entries(risks).filter(([k]) => k !== "top1").map(([k,v]) => <option key={k} value={k}>{v}</option>)}
      </select>}>
        <DataTable label="사건별 확률과 오차" headers={["모델", "표본", "발생 건수", "실제", "예측", "AUC", "Brier", "로그손실", "ECE"]}
          rows={events.map(r => [model(r), count(r.n), count(r.positive), pct(r.observed_pct, 2), pct(r.predicted_pct, 2),
            number(r.auc), number(r.brier, 6), number(r.logloss), number(r.ece)])}/>
        <CollapsibleNote title="확률 구간별 보정 확인">
          <DataTable label="확률 보정표" headers={["모델", "확률 구간", "표본", "실제", "예측"]}
            rows={sub("calibration").filter(r => r.event === event || r.event === "top1").map(r =>
              [model(r), pct(r.lo*100,0) + "~" + pct(r.hi*100,0), count(r.n), pct(r.observed_pct,2), pct(r.predicted_pct,2)])}/>
        </CollapsibleNote>
      </Section>
    </>}
    {tab === 2 && <>
      <Section title="주자·점수 상황별 결과" right={picker}>
        <DataTable label="상황별 추천 성과" headers={["상황", "표본", "일치율", "희소 추천", "실제 희소", "추천 구사 확률", "상황 RV", "기존 RV", "RMSE"]}
          rows={one("contexts").map(r => [r.label, count(r.n), <RateBar value={r.hit_pct}/>, pct(r.rare_rec_pct), pct(r.rare_actual_pct),
            pct(r.rec_prob_pct), rv(r.mean_rv6), rv(r.mean_old_rv), number(r.rmse)])}/>
      </Section>
      <Section title={titles[mk] + " · 투수별 추천"} right={<span className={small}>구종별 빈도를 보려면 투수 선택</span>}>
        <DataTable label="집중 사례 4인" headers={["투수", "표본", "일치율", "희소 추천", "실제 희소", "추천 구사 확률", "RMSE"]}
          rows={highlights.map(r => [<button type="button" onClick={() => setPerson(r.pitcher_name)} className={accent + " underline"}>{r.pitcher_name}</button>,
            count(r.n), <RateBar value={r.hit_pct}/>, pct(r.rare_rec_pct), pct(r.rare_actual_pct), pct(r.rec_prob_pct), number(r.rmse)])}/>
        <select aria-label="구종별 추천 빈도의 투수" className={field + " max-w-52"} value={person} onChange={e => setPerson(e.target.value)}>
          <option value="">집단 전체</option>{highlights.map(r => <option key={r.pitcher_id}>{r.pitcher_name}</option>)}
        </select>
        <DataTable label="추천과 실제 구종 비중" headers={["구종", "표본", "추천", "실제", "추천 비율", "실제 비율", "차이 (%p)"]}
          rows={frequency.map(r => [<PitchMark code={r.code}/>, count(r.n), count(r.rec), count(r.actual), <RateBar value={r.rec_pct}/>,
            <RateBar value={r.actual_pct}/>, number(r.gap_pp,2,true)])}/>
      </Section>
      {keyName !== "ks" && <Section title={titles[mk] + " · 정규시즌 시간순 평가"}>
        <DataTable label="정규시즌 월별 평가" headers={["평가 월", "경기", "표본", "일치율", "희소 추천", "RMSE", "MAE"]}
          rows={one("monthly").map(r => [r.fold, count(r.games), count(r.n), pct(r.hit_pct), pct(r.rare_rec_pct), number(r.rmse), number(r.mae)])}/>
      </Section>}
    </>}
    {tab === 3 && <Section title="반이닝 잔여 득점과 투구당 RV" right={<span className={small}>전이 확인 가능 전체 · 후보 밖 포함</span>}>
      <DataTable label="기존과 세분 기대득점의 검증" headers={["상황", "RE 표본", "RE24 RMSE", "세분 RE RMSE", "RE24 MAE", "세분 RE MAE", "기존 RV", "상황 RV", "부호 반전"]}
        rows={sub("targets").map(r => [r.label, count(r.re_n), number(r.re24_rmse), number(r.re_rmse), number(r.re24_mae),
          number(r.re_mae), rv(r.mean_old_rv), rv(r.mean_rv6), pct(r.sign_flip_pct)])}/>
      <p className={muted}>기대득점 오차는 반이닝 종료까지의 결과로 검증합니다. 투구당 RV는 그 한 구에서 생긴 득점과 기대득점 변화를 나타냅니다.</p>
      <DataTable label="상황별 사건 발생률" headers={["상황", "표본", "헛스윙", "스트라이크", "볼넷", "주루 사건", "도루 시도", "폭투·포일", "병살"]}
        rows={sub("targets").map(r => [r.label, count(r.n), ...["whiff", "strike", "bb", "run_event", "steal", "wp", "dp"].map(k => pct(r[k+"_pct"], 2))])}/>
    </Section>}
  </>;
}

export function ComparisonView({ data, outcomes }: { data: Comparison; outcomes: boolean }) {
  const [group, set] = useState(0);
  const keyName = ["league","ks_pitchers","ks"][group];
  const scope = data.coverage.find(r => r.group === keyName);
  return <div className="min-w-0 space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <Switch labels={groups} label="평가 집단" value={group} onChange={set}/>
      {scope && <p className={muted}>평가 대상 {count(scope.total)}구 · 전이 확인 {count(scope.valid)}구 · 후보 내 {count(scope.n)}구 · 공통 {count(scope.common_n)}구</p>}
    </div>
    {outcomes ? <Outcomes data={data} keyName={keyName}/> : <Validation data={data} keyName={keyName}/>}
    <CollapsibleNote title="평가 범위와 지표 해석">
      {scope && <p>전이 확인 불가 {count(scope.invalid)}구 · 구종 미상 {count(scope.unknown)}구 · 사전 후보 없음 {count(scope.no_candidates)}구 · 후보 밖 {count(scope.outside)}구 · 단일 후보 {count(scope.single)}구</p>}
      {data.notes.map((v, i) => <p key={i}>{v}</p>)}
    </CollapsibleNote>
  </div>;
}
