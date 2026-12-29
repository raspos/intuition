import React, { useEffect, useRef, useState } from "react";
import { getPitchColor } from "../constants/pitches";

type Numeric = number | null | undefined;
export const number = (v: Numeric, places = 4, plus = false) =>
  v == null || !Number.isFinite(v) ? "—" : (plus && v > 0 ? "+" : "") + v.toLocaleString("ko-KR", {
    minimumFractionDigits: places, maximumFractionDigits: places,
  });
export const count = (v: Numeric) => number(v, 0);
export const rv = (v: Numeric) => number(v, 4, true);
export const pct = (v: Numeric, places = 1) => v == null || !Number.isFinite(v) ? "—" : number(v, places) + "%";
export const muted = "text-sm font-medium leading-relaxed text-[#354a65] dark:text-slate-300";
export const small = "text-[0.8125rem] font-medium leading-relaxed text-[#344864] dark:text-slate-400";
export const accent = "text-[#2458ed] dark:text-[#8eb5ff]";
const focus = " focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2458ed] focus-visible:ring-offset-2 dark:focus-visible:ring-offset-slate-900";
export const btn = "inline-flex min-h-10 items-center justify-center gap-1.5 rounded-lg border border-[#d9e0eb] bg-white px-3.5 py-2 text-sm font-semibold text-[#122442] transition-colors hover:border-[#2458ed] hover:text-[#2458ed] disabled:cursor-not-allowed disabled:opacity-40 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-100 dark:hover:bg-slate-700" + focus;
export const field = "min-h-10 min-w-0 w-full rounded-lg border border-[#d5deeb] bg-white px-3 py-2 text-sm font-medium text-[#122442] transition-colors hover:border-[#9aafcf] dark:border-slate-600 dark:bg-slate-900 dark:text-slate-100" + focus;

const pitches: Record<string, string> = {
  FF: "직구", SL: "슬라이더", ST: "스위퍼", SI: "투심", CU: "커브",
  CH: "체인지업", FC: "커터", FS: "포크", KN: "너클볼",
};
export const pitchName = (code?: string | null) => code ? pitches[code] ?? code : "—";

export function PitchMark({ code }: { code?: string | null }) {
  const name = pitchName(code);
  return <span className="inline-flex items-center gap-2 whitespace-nowrap">
    <span className="h-2.5 w-2.5 shrink-0 rounded-full ring-1 ring-inset ring-black/10" style={{ backgroundColor: getPitchColor(name) }} />
    {name}
  </span>;
}

export function Section({ title, right, children }: {
  title: React.ReactNode; right?: React.ReactNode; children: React.ReactNode;
}) {
  return <section className="min-w-0 rounded-2xl border border-[#dfe6ef] bg-white text-[#122442] shadow-[0_3px_12px_rgba(18,36,66,0.035)] dark:border-[#2a3950] dark:bg-[#161f30] dark:text-slate-100">
    <div className="flex flex-wrap items-center justify-between gap-x-5 gap-y-3 px-4 pt-5 sm:px-6 sm:pt-6">
      <h2 className="flex items-center gap-2.5 text-lg font-extrabold leading-snug tracking-tight">
        <span aria-hidden className="h-5 w-1 shrink-0 -skew-x-12 rounded-sm bg-[#2458ed] dark:bg-[#709afa]"/>
        {title}
      </h2>
      {right}
    </div>
    <div className="min-w-0 space-y-5 p-4 sm:px-6 sm:pb-6 sm:pt-5">{children}</div>
  </section>;
}

export function DataTable({ label, headers, rows, rowStyle }: {
  label: string; headers: string[]; rows: React.ReactNode[][]; rowStyle?: (index: number) => string;
}) {
  const area = useRef<HTMLDivElement>(null);
  const [overflow, setOverflow] = useState(false);
  useEffect(() => {
    const box = area.current;
    if (!box) return;
    const measure = () => setOverflow(box.scrollWidth > box.clientWidth + 2);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(box);
    if (box.firstElementChild) observer.observe(box.firstElementChild);
    return () => observer.disconnect();
  }, []);
  return <div className="min-w-0">
    {overflow && <div className={small + " mb-1.5 text-right"}>좌우로 스크롤해 전체 열 보기 ↔</div>}
    <div ref={area} className={"max-h-[36rem] max-w-full overflow-auto rounded-xl border border-[#e0e7f0] dark:border-slate-700 " + focus}
      role="region" aria-label={label} tabIndex={overflow ? 0 : undefined}>
      <table className="w-full border-separate border-spacing-0 whitespace-nowrap text-right text-sm tabular-nums">
        <caption className="sr-only">{label}</caption>
        <thead className="text-[#455973] dark:text-slate-300">
          <tr>{headers.map((h, i) => <th key={i} scope="col"
            className="sticky top-0 z-10 border-b border-[#dce4ef] bg-[#f0f4fa] px-3.5 py-3 text-[0.8125rem] font-bold first:left-0 first:z-20 first:text-left dark:border-slate-600 dark:bg-[#223049]">{h}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map(([label, ...cells], i) => {
            const style = rowStyle?.(i);
            const selected = !!style?.includes("bg-");
            return <tr key={i} className={"group " + (style || "hover:bg-[#f4f7fd] dark:hover:bg-slate-800/60")}>
              <th scope="row" className={"sticky left-0 z-[1] border-b border-[#e9eef5] px-3.5 py-3.5 text-left font-bold dark:border-slate-700/60 " +
                (overflow ? "shadow-[4px_0_8px_-5px_rgba(18,36,66,.23)] " : "") +
                (selected ? "bg-[#e7efff] text-[#184acf] dark:bg-[#213754] dark:text-sky-200" :
                  "bg-white group-hover:bg-[#f4f7fd] dark:bg-[#161f30] dark:group-hover:bg-slate-800")}>{label}</th>
              {cells.map((v, j) => <td key={j} className="border-b border-[#e9eef5] px-3.5 py-3.5 dark:border-slate-700/60">{v}</td>)}
            </tr>;
          })}
          {!rows.length && <tr><td colSpan={headers.length} className={muted + " py-6 text-center"}>이 조건에서 비교할 표본이 없습니다.</td></tr>}
        </tbody>
      </table>
    </div>
  </div>;
}

export function Switch({ labels, value, onChange, label }: {
  labels: string[]; value: number; onChange: (v: number) => void; label: string;
}) {
  const primary = label === "연구 화면" || label === "검증 항목";
  return <div className={primary
    ? "flex max-w-full flex-wrap gap-x-5 gap-y-1 border-b border-[#d7e0ee] dark:border-slate-700 sm:gap-x-7"
    : "inline-flex max-w-full flex-wrap gap-1 rounded-xl border border-[#e1e7f0] bg-[#f4f6f9] p-1 dark:border-slate-700 dark:bg-[#0e1624]"}
    role="group" aria-label={label}>
    {labels.map((name, i) => <button key={name} type="button" onClick={() => onChange(i)} aria-pressed={i === value}
      className={"min-h-10 text-sm font-bold transition-colors " + (primary
        ? "-mb-px border-b-[3px] py-3 sm:text-base " + (i === value ? "border-[#2458ed] " + accent : "border-transparent text-slate-600 hover:text-[#2458ed] dark:text-slate-300 dark:hover:text-white")
        : "rounded-lg px-3 py-2 sm:px-4 " + (i === value ? "bg-[#2458ed] text-white shadow-sm" : "text-[#445674] hover:bg-white dark:text-slate-300 dark:hover:bg-slate-800")) + focus}>
      {name}
    </button>)}
  </div>;
}
