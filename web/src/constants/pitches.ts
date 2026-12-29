export const PITCH_COLORS: Record<string, string> = {
  직구: "#ef4444",       // Red
  투심: "#f97316",       // Orange
  커터: "#a855f7",       // Purple
  슬라이더: "#eab308",   // Yellow
  스위퍼: "#ec4899",     // Pink
  커브: "#06b6d4",       // Cyan
  너클커브: "#0ea5e9",   // Sky
  체인지업: "#22c55e",   // Green
  포크: "#14b8a6",       // Teal
  너클볼: "#94a3b8",     // Slate
};

export const PITCH_ORDER = [
  "직구",
  "투심",
  "체인지업",
  "슬라이더",
  "커터",
  "포크",
  "커브",
  "스위퍼",
];

export const PITCH_RESULT_LABELS: Record<string, { label: string; short: string; color: string }> = {
  called_strike: { label: "루킹 스트라이크", short: "CS", color: "#f59e0b" },
  swinging_strike: { label: "헛스윙", short: "SW", color: "#ef4444" },
  ball: { label: "볼", short: "B", color: "#22c55e" },
  foul: { label: "파울", short: "F", color: "#94a3b8" },
  in_play: { label: "인플레이 타격", short: "IP", color: "#38bdf8" },
  foul_bunt: { label: "번트 파울", short: "FB", color: "#a1a1aa" },
  missed_bunt: { label: "번트 헛스윙", short: "MB", color: "#f43f5e" },
};

export const MODEL_CATEGORY_META: Record<string, { label: string; short: string; badgeClass: string; color: string }> = {
  aligned: {
    label: "모델 추천과 일치",
    short: "일치",
    badgeClass: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30",
    color: "#10b981",
  },
  uncertain: {
    label: "기대 성과 차이 불확실",
    short: "불확실",
    badgeClass: "bg-amber-500/15 text-amber-400 border-amber-500/30",
    color: "#f59e0b",
  },
  divergent: {
    label: "모델 추천과 불일치",
    short: "불일치",
    badgeClass: "bg-rose-500/15 text-rose-400 border-rose-500/30",
    color: "#f43f5e",
  },
  insufficient_data: {
    label: "판단 데이터 부족",
    short: "데이터부족",
    badgeClass: "bg-slate-500/15 text-slate-400 border-slate-500/30",
    color: "#64748b",
  },
};

export const TEAM_NAMES: Record<string, string> = {
  SS: "삼성",
  KT: "KT",
  LG: "LG",
  OB: "두산",
  HT: "KIA",
  SK: "SSG",
  LT: "롯데",
  HH: "한화",
  NC: "NC",
  WO: "키움",
};

export function getPitchColor(pt?: string | null): string {
  if (!pt) return "#64748b";
  return PITCH_COLORS[pt] || "#64748b";
}

// All named pitch swatches take dark ink. The darker fallback needs white.
export function getPitchTextColor(pt?: string | null): string {
  return pt && PITCH_COLORS[pt] ? "#020617" : "#ffffff";
}

export function fmtRate(m?: { pct: number | null; num: number; den: number } | null): string {
  if (!m || m.pct === null || m.pct === undefined || m.den === 0) return "— (0/0)";
  return `${m.pct.toFixed(1)}% (${m.num}/${m.den})`;
}

export function fmtNum(v: number | null | undefined, digits = 1, suffix = ""): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return `${v.toFixed(digits)}${suffix}`;
}
