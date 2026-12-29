export interface GlobalFilters {
  dataset: "KS2026" | "REG2026" | "ALL";
  series_games: number[];
  innings: number[];
  top_bot: string;
  pitcher_id: string;
  batter_id: string;
  catcher_id: string;
  pitcher_throws: string;
  batter_bats: string;
  pitch_types: string[];
  speed_min: string;
  speed_max: string;
  zone_filter: string;
  counts: string[];
  base_state_filter: string;
  outs: number[];
  score_diff_filter: string;
  prev_pitch_types: string[];
  pitch_seq_filter: string;
  pitch_results: string[];
  pa_outcomes: string[];
  model_key: "a" | "b" | "c";
  model_category: string;
  search: string;
}

export const DEFAULT_FILTERS: GlobalFilters = {
  dataset: "KS2026",
  series_games: [],
  innings: [],
  top_bot: "",
  pitcher_id: "",
  batter_id: "",
  catcher_id: "",
  pitcher_throws: "",
  batter_bats: "",
  pitch_types: [],
  speed_min: "",
  speed_max: "",
  zone_filter: "",
  counts: [],
  base_state_filter: "",
  outs: [],
  score_diff_filter: "",
  prev_pitch_types: [],
  pitch_seq_filter: "",
  pitch_results: [],
  pa_outcomes: [],
  model_key: "c",
  model_category: "",
  search: "",
};

export function filtersToQueryParams(f: GlobalFilters, extra?: Record<string, string | number | undefined>): URLSearchParams {
  const qs = new URLSearchParams();
  if (f.dataset) qs.set("dataset", f.dataset);
  if (f.series_games.length) qs.set("series_games", f.series_games.join(","));
  if (f.innings.length) qs.set("innings", f.innings.join(","));
  if (f.top_bot) qs.set("top_bot", f.top_bot);
  if (f.pitcher_id) qs.set("pitcher_id", f.pitcher_id);
  if (f.batter_id) qs.set("batter_id", f.batter_id);
  if (f.catcher_id) qs.set("catcher_id", f.catcher_id);
  if (f.pitcher_throws) qs.set("pitcher_throws", f.pitcher_throws);
  if (f.batter_bats) qs.set("batter_bats", f.batter_bats);
  if (f.pitch_types.length) qs.set("pitch_types", f.pitch_types.join(","));
  if (f.speed_min) qs.set("speed_min", f.speed_min);
  if (f.speed_max) qs.set("speed_max", f.speed_max);
  if (f.zone_filter) qs.set("zone_filter", f.zone_filter);
  if (f.counts.length) qs.set("counts", f.counts.join(","));
  if (f.base_state_filter) qs.set("base_state_filter", f.base_state_filter);
  if (f.outs.length) qs.set("outs", f.outs.join(","));
  if (f.score_diff_filter) qs.set("score_diff_filter", f.score_diff_filter);
  if (f.prev_pitch_types.length) qs.set("prev_pitch_types", f.prev_pitch_types.join(","));
  if (f.pitch_seq_filter) qs.set("pitch_seq_filter", f.pitch_seq_filter);
  if (f.pitch_results.length) qs.set("pitch_results", f.pitch_results.join(","));
  if (f.pa_outcomes.length) qs.set("pa_outcomes", f.pa_outcomes.join(","));
  if (f.model_key && f.model_key !== "c") qs.set("model_key", f.model_key);
  if (f.model_category) qs.set("model_category", f.model_category);
  if (f.search) qs.set("search", f.search);
  if (extra) {
    for (const [k, v] of Object.entries(extra)) {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    }
  }
  return qs;
}

export function queryParamsToFilters(qs: URLSearchParams): GlobalFilters {
  const parseInts = (s: string | null) =>
    s ? s.split(",").map((x) => parseInt(x, 10)).filter((n) => !Number.isNaN(n)) : [];
  const parseStrs = (s: string | null) =>
    s ? s.split(",").map((x) => x.trim()).filter(Boolean) : [];
  const ds = qs.get("dataset");
  const mk = qs.get("model_key");
  return {
    ...DEFAULT_FILTERS,
    dataset: ds === "REG2026" || ds === "ALL" ? ds : "KS2026",
    series_games: parseInts(qs.get("series_games")),
    innings: parseInts(qs.get("innings")),
    top_bot: qs.get("top_bot") || "",
    pitcher_id: qs.get("pitcher_id") || "",
    batter_id: qs.get("batter_id") || "",
    catcher_id: qs.get("catcher_id") || "",
    pitcher_throws: qs.get("pitcher_throws") || "",
    batter_bats: qs.get("batter_bats") || "",
    pitch_types: parseStrs(qs.get("pitch_types")),
    speed_min: qs.get("speed_min") || "",
    speed_max: qs.get("speed_max") || "",
    zone_filter: qs.get("zone_filter") || "",
    counts: parseStrs(qs.get("counts")),
    base_state_filter: qs.get("base_state_filter") || "",
    outs: parseInts(qs.get("outs")),
    score_diff_filter: qs.get("score_diff_filter") || "",
    prev_pitch_types: parseStrs(qs.get("prev_pitch_types")),
    pitch_seq_filter: qs.get("pitch_seq_filter") || "",
    pitch_results: parseStrs(qs.get("pitch_results")),
    pa_outcomes: parseStrs(qs.get("pa_outcomes")),
    model_key: mk === "a" || mk === "b" ? mk : "c",
    model_category: qs.get("model_category") || "",
    search: qs.get("search") || "",
  };
}

import { handleStaticApi, exportStaticCsv } from "./staticEngine";

let backendMode: "unknown" | "live" | "static" = "unknown";

async function detectBackend(): Promise<"live" | "static"> {
  if (backendMode !== "unknown") return backendMode;
  if (location.hostname.endsWith(".github.io")) return "static";
  try {
    const res = await fetch("/api/health", { cache: "no-store" });
    const ct = res.headers.get("content-type") || "";
    if (res.ok && ct.includes("application/json")) {
      backendMode = "live";
      return "live";
    }
  } catch {
    // Fall back to static bundle (GitHub Pages)
  }
  backendMode = "static";
  return "static";
}

export async function apiGet<T>(path: string, params?: URLSearchParams): Promise<T> {
  const mode = await detectBackend();
  if (mode === "static") {
    return handleStaticApi(path, params);
  }
  const url = params && params.toString() ? `${path}?${params.toString()}` : path;
  const res = await fetch(url);
  if (!res.ok) {
    throw new Error(`API ${res.status}: ${path}`);
  }
  return res.json();
}

export async function downloadFilteredCsv(filters: GlobalFilters) {
  const mode = await detectBackend();
  if (mode === "static") {
    return exportStaticCsv(filters);
  }
  const qs = filtersToQueryParams(filters);
  window.location.href = `/api/export/csv?${qs.toString()}`;
}
