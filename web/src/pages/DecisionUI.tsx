import React from "react";
import { getPitchColor } from "../constants/pitches";

type Numeric = number | null | undefined;
export const number = (v: Numeric, places = 4, plus = false) =>
  v == null || !Number.isFinite(v) ? "—" : (plus && v > 0 ? "+" : "") + v.toLocaleString("ko-KR", {
    minimumFractionDigits: places, maximumFractionDigits: places,
  });
export const count = (v: Numeric) => number(v, 0);
export const rv = (v: Numeric) => number(v, 4, true);
export const pct = (v: Numeric, places = 1) => v == null || !Number.isFinite(v) ? "—" : number(v, places) + "%";
export const muted = "text-sm text-slate-600 dark:text-slate-300";
export const small = "text-xs text-slate-600 dark:text-slate-400";
export const accent = "text-sky-700 dark:text-sky-300";
export const btn = "inline-flex items-center justify-center gap-1 rounded-md border border-slate-300 dark:border-slate-600 px-3 py-2 text-sm font-semibold hover:bg-slate-100 dark:hover:bg-slate-700 disabled:opacity-40 disabled:cursor-not-allowed";
export const field = "min-w-0 w-full rounded-md border border-slate-300 bg-white dark:bg-slate-900 dark:border-slate-600 px-2 py-2 text-slate-900 dark:text-slate-100 text-sm font-medium";

const pitches: Record<string, string> = {
  FF: "직구", SL: "슬라이더", ST: "스위퍼", SI: "투심", CU: "커브",
  CH: "체인지업", FC: "커터", FS: "포크", KN: "너클볼",
};
export const pitchName = (code?: string | null) => code ? pitches[code] ?? code : "—";

export function PitchMark({ code }: { code?: string | null }) {
  const name = pitchName(code);
  return <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
    <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: getPitchColor(name) }} />
    {name}
  </span>;
}

export function Section({ title, right, children }: {
  title: React.ReactNode; right?: React.ReactNode; children: React.ReactNode;
}) {
  return <section className="min-w-0 rounded-xl border border-slate-200 bg-white dark:border-[#27354d] dark:bg-[#161f30]">
    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-3 dark:border-[#27354d]">
      <h2 className="text-base font-bold tracking-tight">{title}</h2>
      {right}
    </div>
    <div className="min-w-0 space-y-3 p-3 sm:p-4">{children}</div>
  </section>;
}

export function DataTable({ label, headers, rows, rowStyle }: {
  label: string; headers: string[]; rows: React.ReactNode[][]; rowStyle?: (index: number) => string;
}) {
  return <div className="max-w-full overflow-x-auto" role="region" aria-label={label} tabIndex={0}>
    <table className="w-full whitespace-nowrap text-right text-sm tabular-nums">
      <caption className="sr-only">{label}</caption>
      <thead className="border-b border-slate-200 text-slate-600 dark:border-slate-700 dark:text-slate-300">
        <tr>{headers.map((h, i) => <th key={i} scope="col" className="px-2 py-2 first:text-left">{h}</th>)}</tr>
      </thead>
      <tbody className="divide-y divide-slate-100 dark:divide-slate-700/60">
        {rows.map(([label, ...cells], i) => <tr key={i} className={rowStyle?.(i) || "hover:bg-slate-50 dark:hover:bg-slate-800/60"}>
          <th scope="row" className="px-2 py-2 text-left">{label}</th>
          {cells.map((v, j) => <td key={j} className="px-2 py-2">{v}</td>)}
        </tr>)}
      </tbody>
    </table>
  </div>;
}

export function Switch({ labels, value, onChange, label }: {
  labels: string[]; value: number; onChange: (v: number) => void; label: string;
}) {
  return <div className="inline-flex max-w-full flex-wrap gap-1 rounded-lg border border-slate-200 bg-slate-100 p-1 dark:border-slate-700 dark:bg-[#101725]" role="group" aria-label={label}>
    {labels.map((name, i) => <button key={name} type="button" onClick={() => onChange(i)} aria-pressed={i === value}
      className={"rounded-md px-3 py-1.5 text-sm font-semibold transition " +
        (i === value ? "bg-indigo-600 text-white" : "text-slate-700 hover:bg-white dark:text-slate-300 dark:hover:bg-slate-800")}>
      {name}
    </button>)}
  </div>;
}
