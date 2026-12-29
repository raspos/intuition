import React, { useEffect, useState } from "react";
import { ArrowRight } from "lucide-react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { apiGet } from "../api/client";
import { ChartCard } from "../components/ChartCard";
import { CollapsibleNote } from "../components/CollapsibleNote";
import { useLab } from "../context/FilterContext";

type Maybe = number | null | undefined;
type Rate = { num: number; den: number; pct: Maybe };
type Group = {
  key: string; label: string; n: number; ab: number; ba: Maybe; slg: Maybe;
  swing_rate?: Rate; whiff_rate?: Rate; mean_binfo_prob_pct: Maybe;
  actual_rv: Maybe; actual_rv_ci95_lo: Maybe; actual_rv_ci95_hi: Maybe; rv_residual: Maybe;
};
type Bin = {
  bin: string; data_n: number; intu_n: number;
  data_rv: Maybe; intu_rv: Maybe; data_whiff_pct: Maybe; intu_whiff_pct: Maybe;
};
type Fit = {
  n: number; coef: Maybe; p_pa: Maybe; p_game?: Maybe;
  ci95_lo_pa?: Maybe; ci95_hi_pa?: Maybe;
};
type Steps = { step1_uncontrolled: Fit; step2_plus_pitch_type: Fit; step3_full_controlled: Fit };
type Regression = { unexpected_vs_top1: Steps; continuous_per_10pp_prob: Steps };
type BatterMetrics = { rv_rmse: number; rv_mae: number; swing_auc: number; whiff_auc: number; whiff_ece: number };
type Hypothesis = { verdict: string };
type Slope = Hypothesis & { slope_rv_per_10pp_raw: Fit; slope_rv_per_10pp_ctrl: Fit };
type Batter = {
  batter_id: string; batter_name: string; team: string; ks_exp_n: number; ks_exp_rv: Maybe;
  ks_unexp_n: number; ks_unexp_rv: Maybe; ks_unexp_whiff_pct: Maybe; ks_unexp_whiff_den: number;
  val720_unexp_n: number; val720_unexp_rv: Maybe;
};
type DuelBundle = {
  version: string; base_model_version: string;
  binfo_model: {
    val_n: number; ks_n: number; temperature: number; val_raw_logloss: number;
    val_720g_logloss: number; val_720g_brier: number; val_720g_top1_pct: number; val_720g_ece: number;
    ks_logloss: number; ks_brier: number; ks_top1_pct: number; ks_ece: number;
    features_summary: string; calibration_note: string;
  };
  batter_performance_models: {
    val_n: number; val_swings: number; bat_intrinsic: BatterMetrics; bat_matchup: BatterMetrics;
    non_identity_audit: {
      corr_intrinsic_vs_pitcher_rv: number; corr_matchup_vs_pitcher_rv: number;
      mad_intrinsic_vs_pitcher_rv: number; mad_matchup_vs_pitcher_rv: number;
    };
  };
  prediction_rank_analysis: {
    rank_groups: Group[]; very_low_subset: Group;
    by_pitch_family: Record<string, { label: string; n: number; groups: Group[] }>;
    deconfounding_ols: { actual_rv: Regression; whiff_given_swing: Regression; swing_rate: Regression };
  };
  information_duel: {
    matrix_2x2: Group[]; matrix_2x2_median_sensitivity: { median_prob_pct: number; quads: Group[] };
    continuous_curve: Bin[];
    continuous_interaction_ols: { actual_rv: Fit; whiff_given_swing: Fit };
    hypotheses: {
      H1: Slope;
      H2: Slope & { rank2_high_pred: Group; rank2_low_pred: Group;
        mediation_residual_before_prob: Fit; mediation_residual_after_prob: Fit };
      H3: Hypothesis & { within_team_controlled: Record<string, { label: string; ks_ols: Fit; val720_ols: Fit }> };
      H4: Hypothesis & { ks_batters: Batter[]; ks_kruskal_rv_p: Maybe; ks_chi2_whiff_p: Maybe;
        val720_n_batters_tested: number; val720_chi2_whiff_p: Maybe };
    };
  };
};

const number = (v: Maybe, places = 4, signed = false) =>
  v == null || !Number.isFinite(v) ? "—" : (signed && v > 0 ? "+" : "") + v.toFixed(places);
const count = (n: number) => n.toLocaleString("ko-KR");
const rv = (v: Maybe) => number(v, 4, true);
const pct = (v: Maybe) => v == null ? "—" : number(v, 1) + "%";
const rate = (r?: Rate) => r?.den ? pct(r.pct) + " (" + r.num + "/" + r.den + ")" : "—";
const p = (v: Maybe) => v == null ? "—" : v < 0.0001 ? "<0.0001" : number(v);
const muted = "text-sm text-slate-600 dark:text-slate-300";
const dataColor = "text-emerald-700 dark:text-emerald-300";
const intuColor = "text-sky-700 dark:text-sky-300";

function Panel({ title, note, children }: { title: string; note: string; children: React.ReactNode }) {
  return <section className="min-w-0 rounded-xl bg-white dark:bg-[#161f30] border border-slate-200 dark:border-[#27354d]">
    <div className="px-4 py-3 border-b border-slate-100 dark:border-[#233148] flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
      <h2 className="text-base font-bold tracking-tight">{title}</h2>
      <span className="text-xs text-slate-600 dark:text-slate-400">{note}</span>
    </div>
    <div className="p-4 space-y-3">{children}</div>
  </section>;
}

function Table({ headers, rows }: { headers: string[]; rows: React.ReactNode[][] }) {
  return <div className="max-w-full overflow-x-auto">
    <table className="w-full whitespace-nowrap text-sm text-right tabular-nums">
      <thead className="border-b border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300">
        <tr>{headers.map(h => <th key={h} scope="col" className="px-2 py-2 first:text-left">{h}</th>)}</tr>
      </thead>
      <tbody className="divide-y divide-slate-100 dark:divide-slate-700/60">
        {rows.map(([label, ...cells], i) => <tr key={i} className="hover:bg-slate-50 dark:hover:bg-slate-800/60">
          <th scope="row" className="px-2 py-2 text-left">{label}</th>
          {cells.map((c, j) => <td key={j} className="px-2 py-2">{c}</td>)}
        </tr>)}
      </tbody>
    </table>
  </div>;
}

function Switch({ label, options, second, set }: {
  label: string; options: [string, string]; second: boolean; set: (value: boolean) => void;
}) {
  return <div role="group" aria-label={label} className="inline-flex max-w-full bg-slate-100 dark:bg-[#101725] rounded-lg p-1">
    {options.map((name, i) => <button key={name} type="button" onClick={() => set(i === 1)}
      aria-pressed={second === (i === 1)}
      className={"rounded-md px-2.5 py-1.5 text-sm font-semibold transition " +
        (second === (i === 1) ? "bg-white shadow-sm text-sky-700 dark:bg-[#293952] dark:text-sky-200"
          : "text-slate-600 dark:text-slate-300 hover:text-sky-600")}>{name}</button>)}
  </div>;
}

function GroupTable({ groups }: { groups: Group[] }) {
  return <Table headers={["분류", "투구", "평균 확률", "스윙률", "헛스윙률", "타율 / 장타율", "타수", "실제 RV", "타석 95% 구간", "RV 잔차"]}
    rows={groups.map(g => [
      g.key === "prob_lt10" ? "10% 미만 · 중복" : g.label, count(g.n), pct(g.mean_binfo_prob_pct),
      rate(g.swing_rate), rate(g.whiff_rate), number(g.ba, 3) + " / " + number(g.slg, 3), g.ab ?? "—",
      rv(g.actual_rv), rv(g.actual_rv_ci95_lo) + " ~ " + rv(g.actual_rv_ci95_hi), rv(g.rv_residual),
    ])} />;
}

function fitRow(label: string, f: Fit, isProbability = false) {
  const format = (x: Maybe) => isProbability && x != null ? number(x * 100, 2, true) + "%p" : rv(x);
  return [label, count(f.n), format(f.coef), format(f.ci95_lo_pa) + " ~ " + format(f.ci95_hi_pa), p(f.p_pa), p(f.p_game)];
}
const fitHeaders = ["비교", "표본", "계수", "타석 군집 95% 구간", "타석 p", "경기 p"];

function InfoCurve({ duel, stamp }: { duel: DuelBundle["information_duel"]; stamp: string }) {
  const [whiff, setWhiff] = useState(false);
  const metric = whiff ? "스윙당 헛스윙률" : "투구당 실제 RV";
  const fit = whiff ? duel.continuous_interaction_ols.whiff_given_swing : duel.continuous_interaction_ols.actual_rv;
  const readValue = (d: Bin, isData: boolean) => whiff
    ? pct(isData ? d.data_whiff_pct : d.intu_whiff_pct) : rv(isData ? d.data_rv : d.intu_rv);
  return <ChartCard title="예상 확률별 성과" filename="duel_probability_curve" className="min-w-0"
    subtitle="선은 네 구간의 관측 평균을 연결합니다. 아래 회귀는 연속 확률을 사용해 예상 확률이 10%p 높을 때의 기울기 차이(INTUITION − DATA)를 추정합니다.">
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2 items-center justify-between">
        <Switch label="성과 지표" options={["실제 RV", "헛스윙률"]} second={whiff} set={setWhiff} />
        <span className="text-xs text-slate-600 dark:text-slate-400">{stamp}</span>
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm font-semibold">
        <span>{metric}</span><span className={dataColor}>● DATA</span><span className={intuColor}>┄ INTUITION</span>
      </div>
      <div className="h-[230px] min-w-0">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={duel.continuous_curve} margin={{top: 10, right: 20, left: 0, bottom: 0}}>
            <CartesianGrid stroke="#64748b" strokeDasharray="3 4" opacity={0.25} vertical={false}/>
            <XAxis dataKey="bin" tick={{fill:"#8496ad", fontSize:12}} tickLine={false} interval={0} padding={{left:18,right:10}}/>
            <YAxis width={54} tick={{fill:"#8496ad", fontSize:12}} tickLine={false} axisLine={false}
              domain={["auto","auto"]} tickFormatter={(v: number) => whiff ? v + "%" : number(v, 3)}/>
            {!whiff && <ReferenceLine y={0} stroke="#94a3b8" strokeDasharray="4 4"/>}
            <Tooltip content={({active, payload}) => {
              const d = payload?.[0]?.payload as Bin | undefined;
              if (!active || !d) return null;
              return <div className="rounded-lg border border-slate-500 bg-[#162033] px-3 py-2 text-sm shadow-lg text-slate-50 tabular-nums">
                <strong>예상 확률 {d.bin}</strong>
                <p className="text-emerald-200">DATA {readValue(d, true)} · {d.data_n}구</p>
                <p className="text-sky-200">INTUITION {readValue(d, false)} · {d.intu_n}구</p>
              </div>;
            }}/>
            <Line dataKey={whiff ? "data_whiff_pct" : "data_rv"} stroke="#10b981" strokeWidth={2.5}
              dot={{r:4}} isAnimationActive={false}/>
            <Line dataKey={whiff ? "intu_whiff_pct" : "intu_rv"} stroke="#0ea5e9" strokeWidth={2.5}
              strokeDasharray="6 4" dot={{r:4}} isAnimationActive={false}/>
          </LineChart>
        </ResponsiveContainer>
      </div>
      <div className={muted}>실제 구종에 부여한 확률 · 구간별 투구 수 (DATA / INTUITION)</div>
      <div className="grid grid-cols-4 gap-1 text-center text-xs tabular-nums">
        {duel.continuous_curve.map(b => <div key={b.bin} className="rounded-md py-1 bg-slate-50 dark:bg-slate-800">
          <div>{b.bin}</div><strong className={dataColor}>{b.data_n}</strong> / <strong className={intuColor}>{b.intu_n}</strong>
        </div>)}
      </div>
      <div className="text-sm tabular-nums">보정 기울기 차이 · 확률 +10%p당 <strong>{fitRow("",fit,whiff)[2]}</strong> · 타석 p {p(fit.p_pa)} · 경기 p {p(fit.p_game)}</div>
      <CollapsibleNote title="구간별 값과 연속 확률 회귀">
        <Table headers={["예상 확률", "DATA", "INTUITION"]} rows={duel.continuous_curve.map(d =>
          [d.bin, readValue(d,true), readValue(d,false)])}/>
        <p>보정한 INTUITION 기울기에서 DATA 기울기를 뺀 값입니다. RV는 전체 투구, 헛스윙은 스윙만 포함합니다.</p>
        <Table headers={fitHeaders} rows={[fitRow(metric, fit, whiff)]}/>
      </CollapsibleNote>
    </div>
  </ChartCard>;
}

function Hypotheses({ h, stamp }: { h: DuelBundle["information_duel"]["hypotheses"]; stamp: string }) {
  const { H1, H2, H3, H4 } = h;
  const batters = H4.ks_batters;
  const items: [string, string, string, React.ReactNode][] = [
    ["H1", "DATA에서 예상 확률이 높을수록 투수에게 불리한가?", H1.verdict,
      <Table headers={fitHeaders} rows={[fitRow("확률 +10%p당 RV", H1.slope_rv_per_10pp_raw),
        fitRow("조건 보정 후", H1.slope_rv_per_10pp_ctrl)]}/>],
    ["H2", "INTUITION에서 예상 확률이 낮을수록 투수에게 유리한가?", H2.verdict,
      <><Table headers={fitHeaders} rows={[fitRow("확률 +10%p당 RV",H2.slope_rv_per_10pp_raw),
        fitRow("조건 보정 후",H2.slope_rv_per_10pp_ctrl)]}/>
        <CollapsibleNote title="v3 추천 2순위와 RV 잔차 비교">
          <p>v3 추천 2순위만 보면 B_INFO 1순위는 {H2.rank2_high_pred.n}구, 실제 RV {rv(H2.rank2_high_pred.actual_rv)}입니다.
            B_INFO 2순위 이하는 {H2.rank2_low_pred.n}구, 실제 RV {rv(H2.rank2_low_pred.actual_rv)}입니다.</p>
          <p>전체 투구의 INTUITION − DATA 잔차 차이를 살폈습니다. 예상 확률을 추가한 뒤 계수가 달라져도 인과적 매개를 입증할 수 없습니다.</p>
          <Table headers={fitHeaders} rows={[fitRow("예상 확률 제외",H2.mediation_residual_before_prob),
            fitRow("예상 확률 포함",H2.mediation_residual_after_prob)]}/>
        </CollapsibleNote></>],
    ["H3", "같은 팀 포수에 따라 구종 예측 난도가 다른가?", H3.verdict,
      <Table headers={fitHeaders} rows={Object.values(H3.within_team_controlled).flatMap(t => {
        const names = t.label.split(" (")[0].replace(" vs "," − ");
        return [fitRow(names + " · 정규",t.val720_ols),fitRow(names + " · KS",t.ks_ols)];
      })}/>],
    ["H4", "예상 2순위 이하에서 타자별 성과가 다른가?", H4.verdict,
      <><Table headers={["성과", "검정", "대상 타자", "p"]} rows={[
        ["정규 헛스윙률", "카이제곱", H4.val720_n_batters_tested + "명", p(H4.val720_chi2_whiff_p)],
        ["KS 헛스윙률", "카이제곱", batters.filter(b => b.ks_unexp_whiff_den >= 10).length + "명", p(H4.ks_chi2_whiff_p)],
        ["KS 실제 RV", "Kruskal–Wallis", batters.filter(b => b.ks_unexp_n >= 15).length + "명", p(H4.ks_kruskal_rv_p)],
      ]}/>
        <CollapsibleNote title={"타자별 결과 · KS 예상 2순위 이하 10구 이상 " + batters.length + "명"}>
          <p>헛스윙률 검정은 예상 2순위 이하에서 정규시즌 40스윙, KS 10스윙 이상인 타자를 비교했습니다. KS RV 검정은 해당 구종을 15구 이상 상대한 타자를 비교했습니다.</p>
          <Table headers={["타자", "정규 2순위 이하", "정규 RV", "KS 1순위", "KS RV", "KS 2순위 이하", "KS RV (2+)", "KS 헛스윙률 (2+)"]}
            rows={batters.map(b => [b.batter_name + " · " + b.team, b.val720_unexp_n, rv(b.val720_unexp_rv),
              b.ks_exp_n, rv(b.ks_exp_rv), b.ks_unexp_n, rv(b.ks_unexp_rv), pct(b.ks_unexp_whiff_pct)])}/>
        </CollapsibleNote></>],
  ];
  return <Panel title="네 가지 가설의 검정 결과" note={stamp}>
    <div className="divide-y divide-slate-200 dark:divide-slate-700">
      {items.map(([id, question, verdict, view]) => <div key={id} className="space-y-2 py-4 first:pt-0 last:pb-0">
        <h3 className="font-bold"><span className="text-indigo-700 dark:text-indigo-300 mr-2">{id}</span>{question}</h3>
        <p className={muted}>{verdict}</p>
        {view}
      </div>)}
    </div>
    <CollapsibleNote title="검정 기준과 한계">
      <p>H1과 H2는 구종·투수·카운트·아웃·이닝을 보정합니다. H3는 투수·카운트를 보정하고 앞 포수에서 뒤 포수의 예측 난도를 뺍니다. 난도는 실제 구종 확률의 음의 자연로그입니다.</p>
      <p>정규시즌은 9월 이후 검증 구간입니다. H4는 타자 간 관측 차이만 살피며 타석 내 상관이나 상대 구종 차이를 보정하지 않았습니다. 여러 가설을 동시에 살핀 탐색적 결과이며 KS는 5경기라 경기 군집 추정이 불안정합니다.</p>
    </CollapsibleNote>
  </Panel>;
}

export function DuelPage() {
  const { setMenu } = useLab();
  const [bundle, setBundle] = useState<DuelBundle | null>(null);
  const [failed, setFailed] = useState(false);
  const [median, setMedian] = useState(false);
  const [continuous, setContinuous] = useState(false);

  useEffect(() => {
    let live = true;
    apiGet<DuelBundle>("/api/research/v5").then(result => {
      if (!live) return;
      if (result?.information_duel?.matrix_2x2?.length === 4) setBundle(result);
      else setFailed(true);
    }).catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, []);

  if (!bundle) return <div role="status" className="p-8 text-sm text-slate-600 dark:text-slate-300">
    {failed ? "정보 대결 분석 자료를 불러오지 못했습니다." : "정보 대결 분석을 불러오는 중입니다."}
  </div>;
  const { binfo_model: info, information_duel: duel, prediction_rank_analysis: rank, batter_performance_models: bat } = bundle;
  const { bat_intrinsic: intrinsic, bat_matchup: matchup, non_identity_audit: audit } = bat;
  const stamp = bundle.version + " · KS " + count(info.ks_n) + "구";
  const sensitivity = duel.matrix_2x2_median_sensitivity;
  const quads = median ? sensitivity.quads : duel.matrix_2x2;
  const med = pct(sensitivity.median_prob_pct);
  const adjustmentRows = [
    ["실제 RV", rank.deconfounding_ols.actual_rv, false],
    ["헛스윙률", rank.deconfounding_ols.whiff_given_swing, true],
    ["스윙률", rank.deconfounding_ols.swing_rate, true],
  ] as const;

  return <div className="space-y-5 text-slate-900 dark:text-slate-100">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <div className="text-xs font-mono tracking-widest text-indigo-700 dark:text-indigo-300 font-bold">INFORMATION DUEL · 정보 대결</div>
        <h1 className="text-2xl font-black tracking-tight mt-1">타자가 예상하기 쉬운 공은 결과도 달랐을까?</h1>
        <p className={muted + " mt-1"}>{stamp} · 추천 기준 {bundle.base_model_version}</p>
      </div>
      <button type="button" onClick={() => setMenu("perspective")} className="inline-flex items-center gap-2 px-3 py-2 rounded-lg text-sm font-bold bg-sky-700 text-white hover:bg-sky-800">
        한 구씩 세 관점으로 보기 <ArrowRight size={16}/>
      </button>
    </div>
    <CollapsibleNote title="연구 범위 · 예상 확률과 타자의 실제 판단">
      <p>실제 구종·스윙·결과는 관측값입니다. B_INFO는 투구 직전에 알 수 있는 정보로 아홉 구종의 확률을 추정합니다. 타자가 어떤 공을 노렸는지는 인터뷰로 확인할 영역입니다.</p>
      <p>DATA는 v3가 투수에게 추천한 1순위, INTUITION은 2순위 이하입니다. 이 이분류는 선택의 의도나 잘못을 뜻하지 않습니다. Model C의 일치·불확실·불일치 삼분류는 별도로 분석합니다.</p>
      <p>KS는 학습 미포함 연구 평가셋입니다. 현장 사인과 실제 제구 등 관측하지 못한 요인이 있어 두 집단의 결과로 대안 구종을 던졌을 때의 인과효과를 알 수 없습니다. 이 화면은 전체 표본을 사용합니다.</p>
    </CollapsibleNote>

    <div className="grid gap-4 xl:grid-cols-2">
      <Panel title="투수 추천 × 타자 예상 2×2" note={stamp}>
        <Switch label="예상 구종 구분" options={["예상 순위", "확률 중앙값"]} second={median} set={setMedian}/>
        <div className="grid grid-cols-2 gap-2 tabular-nums">
          {[median ? med + " 이상" : "B_INFO 1순위", median ? med + " 미만" : "B_INFO 2순위 이하"].map(label =>
            <div key={label} className="text-center text-sm font-semibold">{label}</div>)}
          {quads.map((g, i) => <div key={g.key} className={"min-w-0 rounded-lg px-3 py-3 space-y-1 border " +
            (i < 2 ? "border-emerald-500/30 bg-emerald-500/5" : "border-sky-500/30 bg-sky-500/5")}>
            <div className="flex flex-wrap gap-x-2 items-center justify-between text-sm">
              <strong className={i < 2 ? dataColor : intuColor}>{i < 2 ? "DATA" : "INTUITION"}</strong>
              <span>{count(g.n)}구</span>
            </div>
            <div className="text-xl font-bold tracking-tight">{rv(g.actual_rv)} <span className="text-xs font-normal">RV</span></div>
            <div className="text-xs text-slate-600 dark:text-slate-300">{rv(g.actual_rv_ci95_lo)} ~ {rv(g.actual_rv_ci95_hi)}</div>
            <div className="text-sm">헛스윙 {pct(g.whiff_rate?.pct)}</div>
          </div>)}
        </div>
        <div className={muted}>투구당 실제 RV · 타석 단위 95% 구간 · 양수는 타자 유리, 음수는 투수 유리</div>
        <CollapsibleNote title="분류 기준과 상세 성과">
          <p>행은 v3 추천 1순위 일치 여부, 열은 B_INFO의 예상 순위입니다. 중앙값 비교는 확률 기준을 달리한 보조 분석입니다. 기본 구분과 가설 검정은 바뀌지 않습니다.</p>
          <p>타석 단위 부트스트랩 구간을 표시합니다. 헛스윙률은 스윙당 비율입니다. 타율·장타율은 마지막 투구로 타석 결과를 한 번만 셉니다. 잔차는 실제 RV에서 Model C의 실제 구종 예측값을 뺀 값입니다.</p>
          <GroupTable groups={quads}/>
        </CollapsibleNote>
      </Panel>
      <InfoCurve duel={duel} stamp={stamp}/>
    </div>

    <Panel title="B_INFO 예상 순위별 실제 성과" note={stamp}>
      <GroupTable groups={[...rank.rank_groups, rank.very_low_subset]}/>
      <p className={muted}>1·2·3순위 이하로 나눈 세 집단은 서로 겹치지 않습니다. 예상 확률 10% 미만은 이 가운데 따로 집계한 부분집합입니다.</p>
      <CollapsibleNote title="직구 계열과 변화구 계열 따로 보기">
        {Object.values(rank.by_pitch_family).map(f => <div key={f.label} className="pt-2">
          <strong>{f.label} · {count(f.n)}구</strong><GroupTable groups={f.groups}/>
        </div>)}
      </CollapsibleNote>
    </Panel>

    <Panel title="구종 고정효과 보정 전후" note={stamp}>
      <Switch label="회귀에서 비교할 기준" options={["2순위 이하 − 1순위", "예상 확률 +10%p"]} second={continuous} set={setContinuous}/>
      <Table headers={fitHeaders} rows={adjustmentRows.flatMap(([label, reg, probability]) => {
        const steps = continuous ? reg.continuous_per_10pp_prob : reg.unexpected_vs_top1;
        return [fitRow(label + " · 보정 전",steps.step1_uncontrolled,probability),
          fitRow(label + " · 구종",steps.step2_plus_pitch_type,probability),
          fitRow(label + " · 구종과 상황",steps.step3_full_controlled,probability)];
      })}/>
      <CollapsibleNote title="회귀 계수 해석">
        <p>구종의 난이도 차이를 살피기 위해 구종별 평균 차이를 보정합니다. 마지막 단계에서는 투수·타자·카운트·주자 배치·아웃·이닝도 보정합니다.</p>
        <p>헛스윙률의 표본은 스윙 수, 실제 RV와 스윙률의 표본은 투구 수입니다. 구종을 보정해도 남는 차이에는 미관측 요인이 포함될 수 있습니다.</p>
      </CollapsibleNote>
    </Panel>
    <Hypotheses h={duel.hypotheses} stamp={stamp}/>

    <Panel title="타자 정보 모형 B_INFO" note={bundle.version + " · 정규시즌 시간순 검증과 KS"}>
      <Table headers={["평가 구간", "투구", "로그손실", "Brier", "1순위 적중률", "보정 오차 ECE"]}
        rows={[
          ["9월 이후 · 온도 보정 겸용", count(info.val_n), number(info.val_720g_logloss),number(info.val_720g_brier),pct(info.val_720g_top1_pct),number(info.val_720g_ece)],
          ["KS · 전체 구종",count(info.ks_n),number(info.ks_logloss),number(info.ks_brier),pct(info.ks_top1_pct),number(info.ks_ece)],
        ]}/>
      <div className={muted}>정규시즌 보정 전 로그손실 {number(info.val_raw_logloss,5)} · 온도 T {number(info.temperature)}</div>
      <CollapsibleNote title="입력 정보와 평가 범위">
        <p>{info.features_summary}</p>
        <p>8월 말까지 학습하고 9월 이후 성능을 확인했습니다. 학습 중 경기 단위 4폴드로 사전 통계를 계산해 같은 경기의 결과가 다시 입력되는 일을 줄였습니다.</p>
        <p>{info.calibration_note}</p>
        <p>KS는 정규시즌 구종이 기록된 전체 투구로 다시 학습한 뒤 평가했습니다. 위 표는 아홉 구종을 모두 비교합니다. 정보 대결은 매 투구의 후보 구종 안에서 확률 합을 100%로 다시 맞춥니다.</p>
      </CollapsibleNote>
    </Panel>

    <Panel title="타자 고유 대응과 상대 투수 반영" note={bundle.version + " · 정규시즌 9월 이후 " + count(bat.val_n) + "구 · " + count(bat.val_swings) + "스윙"}>
      <Table headers={["모형", "RV RMSE", "RV MAE", "스윙 AUC", "헛스윙 AUC", "헛스윙 ECE"]}
        rows={[intrinsic,matchup].map((model,i) => [
          i ? "BAT_MATCHUP · 투수 반영" : "BAT_INTRINSIC · 타자 고유",
          number(model.rv_rmse,5),number(model.rv_mae,5),number(model.swing_auc),number(model.whiff_auc),number(model.whiff_ece),
        ])}/>
      <CollapsibleNote title="모형 차이와 투수 기대 RV의 관계">
        <p>타자 고유 모형은 구종과 상대 투수의 좌우에 따른 타자 기록을 사용합니다. 대결 모형은 상대 투수 구속·무브먼트·맞대결 기록과 상황을 더합니다. 두 모형 모두 RV 양수가 타자에게 유리합니다.</p>
        <p>RMSE·MAE는 RV 예측 오차, ECE는 확률 보정 오차로 작을수록 좋습니다. AUC는 구분 성능으로 높을수록 좋습니다. 헛스윙은 스윙 기준입니다.</p>
        <p>KS 후보 구종별 Model C 예측값과의 상관 및 평균 절대 차이입니다. 상관만으로 모형의 독립성을 입증할 수 없습니다.</p>
        <Table headers={["모형", "상관계수", "평균 절대 차이"]}
          rows={[["타자 고유",number(audit.corr_intrinsic_vs_pitcher_rv),number(audit.mad_intrinsic_vs_pitcher_rv,5)],
            ["투수 반영",number(audit.corr_matchup_vs_pitcher_rv),number(audit.mad_matchup_vs_pitcher_rv,5)]]}/>
      </CollapsibleNote>
    </Panel>
  </div>;
}
