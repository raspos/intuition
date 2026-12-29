/**
 * INTUITION LAB — Client-Side Static Analytics Engine (for GitHub Pages static deployment)
 * Mirrors backend/analytics.py response schemas identically using static-data/*.json bundles.
 */

import { GlobalFilters, queryParamsToFilters } from "./client";

const PITCH_ORDER = ["직구", "투심", "체인지업", "슬라이더", "커터", "포크", "커브", "스위퍼", "너클커브", "너클볼"];
const COUNT_ORDER = ["0-0", "0-1", "0-2", "1-0", "1-1", "1-2", "2-0", "2-1", "2-2", "3-0", "3-1", "3-2"];
const ZONE_CELLS = ["Z1", "Z2", "Z3", "Z4", "Z5", "Z6", "Z7", "Z8", "Z9", "O_HIGH", "O_LOW", "O_LEFT", "O_RIGHT"];

interface StaticStore {
  ksPitches: any[];
  ksCandidates: Record<string, any[]>;
  meta: any;
  reg: any;
  v2: any;
}

const base = import.meta.env.BASE_URL || "./";
const v = "5.0.0";
let storePromise: Promise<StaticStore> | null = null;

type ResearchFile = "v6_summary.json" | `v6_game_${number}.json` | "v7_summary.json" | `v7_game_${number}.json` | "v5_duel_bundle.json" | "walk_forward_bundle.json";
const researchCache = new Map<ResearchFile, Promise<Record<string, unknown>>>();

function loadResearch(file: ResearchFile): Promise<Record<string, unknown>> {
  const cached = researchCache.get(file);
  if (cached) return cached;
  const request = fetch(`${base}static-data/${file}?v=${v}`, { cache: "no-cache" })
    .then((res) => {
      if (res.status === 404 || (res.ok && res.headers.get("content-type")?.includes("text/html"))) return {};
      if (!res.ok) throw new Error(`HTTP ${res.status} (${file})`);
      return res.json();
    })
    .catch((error) => {
      researchCache.delete(file);
      throw error;
    });
  researchCache.set(file, request);
  return request;
}

async function loadStore(): Promise<StaticStore> {
  if (!storePromise) {
    storePromise = (async () => {
      const [ksPitches, ksCandidates, meta, reg, v2] = await Promise.all([
        fetch(`${base}static-data/ks_pitches.json?v=${v}`, { cache: "no-cache" }).then((r) => r.json()),
        fetch(`${base}static-data/ks_candidates.json?v=${v}`, { cache: "no-cache" }).then((r) => r.json()),
        fetch(`${base}static-data/ks_meta_bundle.json?v=${v}`, { cache: "no-cache" }).then((r) => r.json()),
        fetch(`${base}static-data/reg_precomputed.json?v=${v}`, { cache: "no-cache" }).then((r) => r.json()),
        fetch(`${base}static-data/v2_bundle.json?v=${v}`, { cache: "no-cache" }).then((r) => r.json()),
      ]);
      return { ksPitches, ksCandidates, meta, reg, v2 };
    })();
  }
  return storePromise;
}

function round(v: number | null | undefined, d = 3): number | null {
  if (v === null || v === undefined || Number.isNaN(v)) return null;
  const f = Math.pow(10, d);
  return Math.round(v * f) / f;
}

function mean(arr: number[]): number | null {
  const valid = arr.filter((x) => typeof x === "number" && Number.isFinite(x));
  if (!valid.length) return null;
  return valid.reduce((a, b) => a + b, 0) / valid.length;
}

function quantile(arr: number[], q: number): number | null {
  const valid = arr.filter((x) => typeof x === "number" && Number.isFinite(x)).sort((a, b) => a - b);
  if (!valid.length) return null;
  const pos = (valid.length - 1) * q;
  const lo = Math.floor(pos);
  const hi = Math.ceil(pos);
  return valid[lo] + (valid[hi] - valid[lo]) * (pos - lo);
}

function rate(num: number, den: number) {
  return { pct: den > 0 ? round((num / den) * 100, 1) : null, num, den };
}

function paStats(rows: any[]) {
  const term = rows.filter((r) => r.is_pa_last_pitch);
  const pa = term.length;
  if (!pa) return { pa: 0, ab: 0, hits: 0, hr: 0, bb: 0, so: 0, ba: null, obp: null, slg: null, ops: null };
  const cnt: Record<string, number> = {};
  for (const r of term) cnt[r.pa_outcome_category] = (cnt[r.pa_outcome_category] || 0) + 1;
  const h1 = cnt["1B"] || 0;
  const h2 = cnt["2B"] || 0;
  const h3 = cnt["3B"] || 0;
  const hr = cnt["HR"] || 0;
  const hits = h1 + h2 + h3 + hr;
  const bb = (cnt["BB"] || 0) + (cnt["IBB"] || 0);
  const hbp = cnt["HBP"] || 0;
  const sf = cnt["SF"] || 0;
  const sh = cnt["SH"] || 0;
  const so = cnt["SO"] || 0;
  const ab = Math.max(0, pa - bb - hbp - sf - sh - (cnt["OTHER"] || 0));
  const tb = h1 + 2 * h2 + 3 * h3 + 4 * hr;
  const ba = ab > 0 ? round(hits / ab, 3) : null;
  const obpDen = ab + bb + hbp + sf;
  const obp = obpDen > 0 ? round((hits + bb + hbp) / obpDen, 3) : null;
  const slg = ab > 0 ? round(tb / ab, 3) : null;
  const ops = obp !== null && slg !== null ? round(obp + slg, 3) : null;
  return { pa, ab, hits, hr, bb, so, ba, obp, slg, ops };
}

function applyFilters(rows: any[], f: GlobalFilters): any[] {
  const sMin = f.speed_min ? Number(f.speed_min) : null;
  const sMax = f.speed_max ? Number(f.speed_max) : null;
  const q = f.search ? f.search.trim().toLowerCase() : "";
  const mCol = `model_${f.model_key}_category`;

  return rows.filter((r) => {
    if (f.series_games.length && !f.series_games.includes(r.series_game)) return false;
    if (f.innings.length && !f.innings.includes(r.inning)) return false;
    if (f.top_bot && r.top_bot !== f.top_bot) return false;
    if (f.pitcher_id && r.pitcher_id !== f.pitcher_id) return false;
    if (f.batter_id && r.batter_id !== f.batter_id) return false;
    if (f.catcher_id && r.catcher_id !== f.catcher_id) return false;
    if (f.pitcher_throws && r.pitcher_throws !== f.pitcher_throws) return false;
    if (f.batter_bats && r.batter_bats !== f.batter_bats) return false;
    if (f.pitch_types.length && !f.pitch_types.includes(r.pitch_type)) return false;
    if (sMin !== null && (r.speed_kmh == null || r.speed_kmh < sMin)) return false;
    if (sMax !== null && (r.speed_kmh == null || r.speed_kmh > sMax)) return false;
    if (f.zone_filter) {
      if (f.zone_filter === "IN_ZONE" && !r.in_strike_zone) return false;
      else if (f.zone_filter === "OUT_ZONE" && r.in_strike_zone) return false;
      else if (f.zone_filter !== "IN_ZONE" && f.zone_filter !== "OUT_ZONE") {
        if (r.zone_cell !== f.zone_filter && r.zone_batter_rel !== f.zone_filter) return false;
      }
    }
    if (f.counts.length && !f.counts.includes(r.count_before)) return false;
    if (f.base_state_filter) {
      if (f.base_state_filter === "BASES_EMPTY" && r.base_state !== "000") return false;
      else if (f.base_state_filter === "ON_BASE" && r.base_state === "000") return false;
      else if (f.base_state_filter === "RISP" && !(r.on_2b === 1 || r.on_3b === 1)) return false;
      else if (!["BASES_EMPTY", "ON_BASE", "RISP"].includes(f.base_state_filter) && r.base_state !== f.base_state_filter)
        return false;
    }
    if (f.outs.length && !f.outs.includes(r.outs_before)) return false;
    if (f.score_diff_filter) {
      const sd = r.score_diff_pitching_team;
      if (f.score_diff_filter === "LEADING" && !(sd > 0)) return false;
      if (f.score_diff_filter === "TIED" && sd !== 0) return false;
      if (f.score_diff_filter === "TRAILING" && !(sd < 0)) return false;
      if (f.score_diff_filter === "CLOSE" && Math.abs(sd) > 2) return false;
    }
    if (f.prev_pitch_types.length && !f.prev_pitch_types.includes(r.same_pa_prev_pitch_type)) return false;
    if (f.pitch_seq_filter) {
      if (f.pitch_seq_filter === "FIRST" && r.pa_pitch_seq !== 1) return false;
      else if (f.pitch_seq_filter === "TWO_STRIKE" && r.strikes_before !== 2) return false;
      else if (f.pitch_seq_filter === "PUTAWAY" && !(r.is_pa_last_pitch && r.strikes_before === 2)) return false;
      else if (f.pitch_seq_filter === "4+" && r.pa_pitch_seq < 4) return false;
      else if (/^\d+$/.test(f.pitch_seq_filter) && r.pa_pitch_seq !== Number(f.pitch_seq_filter)) return false;
    }
    if (f.pitch_results.length && !f.pitch_results.includes(r.pitch_result)) return false;
    if (f.pa_outcomes.length && !f.pa_outcomes.includes(r.pa_outcome_category)) return false;
    if (f.model_category && r[mCol] !== f.model_category) return false;
    if (q) {
      const hay = `${r.pitcher_name || ""} ${r.batter_name || ""} ${r.catcher_name || ""} ${r.pitch_type || ""} ${r.pa_result_text || ""}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

function buildZoneHeatmap(rows: any[]) {
  const total = rows.length;
  const cells = ZONE_CELLS.map((zc) => {
    const sub = rows.filter((r) => r.zone_cell === zc);
    const n = sub.length;
    const sw = sub.filter((r) => r.is_swing).length;
    const wh = sub.filter((r) => r.is_whiff).length;
    const st = sub.filter((r) => r.is_strike_gained).length;
    return {
      cell: zc,
      n,
      pct: total > 0 ? round((n / total) * 100, 1) : 0,
      whiff_rate: rate(wh, sw),
      swing_rate: rate(sw, n),
      strike_rate: rate(st, n),
      avg_rv: round(mean(sub.map((r) => r.pitch_rv)), 4),
    };
  });
  return { zone_cells: cells, density_bins: [], total };
}

function buildSequence(rows: any[]) {
  const seq2 = rows.filter((r) => r.same_pa_prev_pitch_type);
  const n2 = seq2.length;
  const pts = PITCH_ORDER.filter((pt) => rows.some((r) => r.pitch_type === pt));

  const matrix = pts
    .map((from) => {
      const subF = seq2.filter((r) => r.same_pa_prev_pitch_type === from);
      const den = subF.length;
      if (!den) return null;
      return {
        from,
        total: den,
        cells: pts.map((to) => {
          const subFT = subF.filter((r) => r.pitch_type === to);
          const n = subFT.length;
          return {
            from,
            to,
            n,
            den,
            pct: round((n / den) * 100, 1),
            whiff_rate: rate(subFT.filter((r) => r.is_whiff).length, subFT.filter((r) => r.is_swing).length),
            avg_rv: round(mean(subFT.map((r) => r.pitch_rv)), 4),
          };
        }),
      };
    })
    .filter(Boolean);

  // 2-pitch combos
  const c2Map = new Map<string, any[]>();
  for (const r of seq2) {
    const k = `${r.same_pa_prev_pitch_type}|||${r.pitch_type}`;
    if (!c2Map.has(k)) c2Map.set(k, []);
    c2Map.get(k)!.push(r);
  }
  const combos_2 = Array.from(c2Map.entries())
    .map(([k, arr]) => {
      const [from, to] = k.split("|||");
      // compute speed/loc diff from same_pa_prev in rows if needed
      const spdDiffs: number[] = [];
      const locDists: number[] = [];
      const paMap = new Map<string, any[]>();
      for (const x of rows) {
        if (!paMap.has(x.pa_id)) paMap.set(x.pa_id, []);
        paMap.get(x.pa_id)!.push(x);
      }
      for (const r of arr) {
        const siblings = paMap.get(r.pa_id) || [];
        const prev = siblings.find((s) => s.pa_pitch_seq === r.pa_pitch_seq - 1);
        if (prev) {
          if (r.speed_kmh != null && prev.speed_kmh != null) spdDiffs.push(r.speed_kmh - prev.speed_kmh);
          if (r.plate_x_ft != null && prev.plate_x_ft != null && r.plate_z_ft != null && prev.plate_z_ft != null) {
            const dx = (r.plate_x_ft - prev.plate_x_ft) * 30.48;
            const dz = (r.plate_z_ft - prev.plate_z_ft) * 30.48;
            locDists.push(Math.sqrt(dx * dx + dz * dz));
          }
        }
      }
      return {
        pair: `${from} → ${to}`,
        from,
        to,
        n: arr.length,
        pct: n2 > 0 ? round((arr.length / n2) * 100, 1) : 0,
        whiff_rate: rate(arr.filter((r) => r.is_whiff).length, arr.filter((r) => r.is_swing).length),
        strike_rate: rate(arr.filter((r) => r.is_strike_gained).length, arr.length),
        avg_rv: round(mean(arr.map((r) => r.pitch_rv)), 4),
        avg_speed_diff_kmh: round(mean(spdDiffs), 1),
        avg_loc_dist_cm: round(mean(locDists), 1),
      };
    })
    .sort((a, b) => b.n - a.n)
    .slice(0, 20);

  // Full PA patterns + 3-pitch combos
  const byPa = new Map<string, any[]>();
  for (const r of rows) {
    if (!byPa.has(r.pa_id)) byPa.set(r.pa_id, []);
    byPa.get(r.pa_id)!.push(r);
  }
  const c3Map = new Map<string, any[]>();
  const patMap = new Map<string, any[]>();
  let n3 = 0;
  for (const arr of byPa.values()) {
    arr.sort((a, b) => a.pa_pitch_seq - b.pa_pitch_seq);
    const pat = arr.map((x) => x.pitch_type).join(" → ");
    if (!patMap.has(pat)) patMap.set(pat, []);
    patMap.get(pat)!.push(arr[arr.length - 1]);
    for (let i = 2; i < arr.length; i++) {
      if (arr[i].pitcher_id === arr[i - 1].pitcher_id && arr[i - 1].pitcher_id === arr[i - 2].pitcher_id) {
        n3++;
        const k = `${arr[i - 2].pitch_type} → ${arr[i - 1].pitch_type} → ${arr[i].pitch_type}`;
        if (!c3Map.has(k)) c3Map.set(k, []);
        c3Map.get(k)!.push(arr[i]);
      }
    }
  }
  const combos_3 = Array.from(c3Map.entries())
    .map(([triple, arr]) => ({
      triple,
      n: arr.length,
      pct: n3 > 0 ? round((arr.length / n3) * 100, 1) : 0,
      whiff_rate: rate(arr.filter((r) => r.is_whiff).length, arr.filter((r) => r.is_swing).length),
      avg_rv: round(mean(arr.map((r) => r.pitch_rv)), 4),
    }))
    .sort((a, b) => b.n - a.n)
    .slice(0, 15);

  const pa_patterns = Array.from(patMap.entries())
    .map(([pattern, ends]) => ({
      pattern,
      n: ends.length,
      so_rate: rate(ends.filter((e) => e.pa_outcome_category === "SO").length, ends.length),
      hit_rate: rate(ends.filter((e) => ["1B", "2B", "3B", "HR"].includes(e.pa_outcome_category)).length, ends.length),
      out_rate: rate(ends.filter((e) => ["OUT", "GDP", "SO", "SH"].includes(e.pa_outcome_category)).length, ends.length),
    }))
    .sort((a, b) => b.n - a.n)
    .slice(0, 15);

  // First pitch & Putaway
  const firsts = rows.filter((r) => r.pa_pitch_seq === 1);
  const first_pitch = pts
    .map((pt) => {
      const sub = firsts.filter((r) => r.pitch_type === pt);
      if (!sub.length) return null;
      const pids = new Set(sub.map((x) => x.pa_id));
      const ends = rows.filter((r) => pids.has(r.pa_id) && r.is_pa_last_pitch);
      return {
        pitch_type: pt,
        n: sub.length,
        usage_pct: firsts.length ? round((sub.length / firsts.length) * 100, 1) : 0,
        first_strike_rate: rate(sub.filter((r) => r.is_strike_gained).length, sub.length),
        pa_stats: paStats(ends),
      };
    })
    .filter(Boolean);

  const putaways = rows.filter((r) => r.is_pa_last_pitch && r.strikes_before === 2);
  const putaway = pts
    .map((pt) => {
      const sub = putaways.filter((r) => r.pitch_type === pt);
      if (!sub.length) return null;
      return {
        pitch_type: pt,
        n: sub.length,
        usage_pct: putaways.length ? round((sub.length / putaways.length) * 100, 1) : 0,
        so_rate: rate(sub.filter((r) => r.pa_outcome_category === "SO").length, sub.length),
        whiff_rate: rate(sub.filter((r) => r.is_whiff).length, sub.filter((r) => r.is_swing).length),
        in_zone_rate: rate(sub.filter((r) => r.in_strike_zone).length, sub.length),
        avg_plate_x: round(mean(sub.map((r) => r.plate_x_ft)), 2),
        avg_plate_z: round(mean(sub.map((r) => r.plate_z_ft)), 2),
        avg_rv: round(mean(sub.map((r) => r.pitch_rv)), 4),
      };
    })
    .filter(Boolean);

  // By prev result & Repeat vs Switch
  const prevPairs: Array<{ cur: any; prev: any }> = [];
  for (const arr of byPa.values()) {
    for (let i = 1; i < arr.length; i++) {
      if (arr[i].pitcher_id === arr[i - 1].pitcher_id) prevPairs.push({ cur: arr[i], prev: arr[i - 1] });
    }
  }
  const by_prev_result = ["called_strike", "ball", "swinging_strike", "foul"]
    .map((pr) => {
      const matched = prevPairs.filter((x) => x.prev.pitch_result === pr).map((x) => x.cur);
      if (!matched.length) return null;
      const row: any = {
        prev_result: pr,
        n: matched.length,
        repeat_rate: rate(matched.filter((r) => r.pitch_type === r.same_pa_prev_pitch_type).length, matched.length),
      };
      for (const pt of PITCH_ORDER.slice(0, 8)) {
        row[pt] = round((matched.filter((r) => r.pitch_type === pt).length / matched.length) * 100, 1);
      }
      return row;
    })
    .filter(Boolean);

  const rep = prevPairs.filter((x) => x.cur.pitch_type === x.prev.pitch_type).map((x) => x.cur);
  const swPairs = prevPairs.filter((x) => x.cur.pitch_type !== x.prev.pitch_type);
  const sw = swPairs.map((x) => x.cur);

  return {
    n_seq2: n2,
    n_seq3: n3,
    pitch_types: pts,
    transition_matrix: matrix,
    combos_2,
    combos_3,
    pa_patterns,
    first_pitch,
    putaway,
    by_prev_result,
    repeat_vs_switch: {
      repeat_n: rep.length,
      repeat_pct: n2 ? round((rep.length / n2) * 100, 1) : null,
      repeat_whiff: rate(rep.filter((r) => r.is_whiff).length, rep.filter((r) => r.is_swing).length),
      repeat_avg_rv: round(mean(rep.map((r) => r.pitch_rv)), 4),
      switch_n: sw.length,
      switch_whiff: rate(sw.filter((r) => r.is_whiff).length, sw.filter((r) => r.is_swing).length),
      switch_avg_rv: round(mean(sw.map((r) => r.pitch_rv)), 4),
      avg_abs_speed_diff_switch_kmh: round(mean(swPairs.map((x) => Math.abs(x.cur.speed_kmh - x.prev.speed_kmh))), 1),
      avg_loc_dist_cm: round(
        mean(
          prevPairs.map((x) =>
            Math.sqrt(
              Math.pow((x.cur.plate_x_ft - x.prev.plate_x_ft) * 30.48, 2) +
                Math.pow((x.cur.plate_z_ft - x.prev.plate_z_ft) * 30.48, 2)
            )
          )
        ),
        1
      ),
      avg_abs_vert_shift_cm: round(mean(prevPairs.map((x) => Math.abs((x.cur.plate_z_ft - x.prev.plate_z_ft) * 30.48))), 1),
      avg_abs_horiz_shift_cm: round(mean(prevPairs.map((x) => Math.abs((x.cur.plate_x_ft - x.prev.plate_x_ft) * 30.48))), 1),
    },
  };
}

export async function handleStaticApi(path: string, params?: URLSearchParams): Promise<any> {
  // Research aggregates have fixed denominators and do not depend on KS filters.
  if (path === "/api/research/v6") return loadResearch("v6_summary.json");
  const decision = path.match(/^\/api\/research\/v6\/game\/([1-5])$/);
  if (decision) return loadResearch(`v6_game_${Number(decision[1])}.json`);
  if (path === "/api/research/v7") return loadResearch("v7_summary.json");
  const strategy = path.match(/^\/api\/research\/v7\/game\/([1-5])$/);
  if (strategy) return loadResearch(`v7_game_${Number(strategy[1])}.json`);
  if (path === "/api/research/v5") return loadResearch("v5_duel_bundle.json");
  if (path === "/api/research/wf") return loadResearch("walk_forward_bundle.json");
  const s = await loadStore();
  const qs = params || new URLSearchParams();
  const fp = queryParamsToFilters(qs);

  if (path === "/api/filters/options") {
    return s.meta.filter_options;
  }

  if (path === "/api/data/meta") {
    return s.meta;
  }

  if (path === "/api/overview") {
    const rows = applyFilters(s.ksPitches, fp);
    const n = rows.length;
    const by_game = [1, 2, 3, 4, 5].map((g) => {
      const m = s.meta.games.find((x: any) => x.series_game === g);
      return {
        series_game: g,
        game_id: m.game_id,
        date: m.game_date,
        matchup: `${m.away_team}@${m.home_team}`,
        score: `${m.away_score}-${m.home_score}`,
        filtered_pitches: rows.filter((r) => r.series_game === g).length,
        total_pitches: m.relay_pitches,
      };
    });

    const regMixMap = s.reg.overview_reg_pitch_mix || {};
    const pitch_type_mix = PITCH_ORDER.map((pt) => {
      const sub = rows.filter((r) => r.pitch_type === pt);
      const regInfo = regMixMap[pt] || { reg_n: 0, reg_usage_pct: 0, reg_avg_speed: null };
      if (!sub.length && !regInfo.reg_n) return null;
      const usage = n > 0 ? round((sub.length / n) * 100, 2)! : 0;
      const spds = sub.map((r) => r.speed_kmh).filter((x) => x != null);
      return {
        pitch_type: pt,
        n: sub.length,
        usage_pct: usage,
        reg_n: regInfo.reg_n,
        reg_usage_pct: regInfo.reg_usage_pct,
        usage_diff_pp: round(usage - regInfo.reg_usage_pct, 2),
        avg_speed: round(mean(spds), 1),
        min_speed: spds.length ? round(Math.min(...spds), 1) : null,
        max_speed: spds.length ? round(Math.max(...spds), 1) : null,
        p25_speed: round(quantile(spds, 0.25), 1),
        p75_speed: round(quantile(spds, 0.75), 1),
        reg_avg_speed: regInfo.reg_avg_speed,
        whiff_per_swing: rate(sub.filter((r) => r.is_whiff).length, sub.filter((r) => r.is_swing).length),
        whiff_per_pitch: rate(sub.filter((r) => r.is_whiff).length, sub.length),
        strike_rate: rate(sub.filter((r) => r.is_strike_gained).length, sub.length),
        avg_rv: round(mean(sub.map((r) => r.pitch_rv)), 4),
      };
    }).filter(Boolean);

    const count_mix = COUNT_ORDER.map((c) => {
      const sub = rows.filter((r) => r.count_before === c);
      if (!sub.length) return null;
      const obj: any = { count: c, n: sub.length };
      for (const pt of PITCH_ORDER.slice(0, 8)) {
        obj[pt] = round((sub.filter((r) => r.pitch_type === pt).length / sub.length) * 100, 1);
      }
      return obj;
    }).filter(Boolean);

    const batMap = new Map<string, any[]>();
    for (const r of rows) {
      const k = `${r.pitcher_id}|${r.catcher_id}`;
      if (!batMap.has(k)) batMap.set(k, []);
      batMap.get(k)!.push(r);
    }
    const battery_combos = Array.from(batMap.values())
      .map((arr) => ({
        pitcher_id: arr[0].pitcher_id,
        pitcher_name: arr[0].pitcher_name,
        catcher_id: arr[0].catcher_id,
        catcher_name: arr[0].catcher_name,
        team: arr[0].fielding_team,
        n: arr.length,
        whiff_rate: rate(arr.filter((r) => r.is_whiff).length, arr.filter((r) => r.is_swing).length),
        strike_rate: rate(arr.filter((r) => r.is_strike_gained).length, arr.length),
        avg_rv: round(mean(arr.map((r) => r.pitch_rv)), 4),
      }))
      .sort((a, b) => b.n - a.n)
      .slice(0, 20);

    return {
      summary: {
        filtered_pitches: n,
        filtered_games: new Set(rows.map((r) => r.game_id)).size,
        filtered_pas: new Set(rows.map((r) => r.pa_id)).size,
        ks_total_games: 5,
        ks_total_pitches: s.ksPitches.length,
        ks_total_pa_records: s.meta.plate_appearances_ks.length,
        reg_matched_pitches: s.reg.reg_total_pitches,
        reg_total_games: s.reg.reg_total_games,
        reg_total_pitches: s.reg.reg_total_pitches,
        whiff_per_swing: rate(rows.filter((r) => r.is_whiff).length, rows.filter((r) => r.is_swing).length),
        strike_rate: rate(rows.filter((r) => r.is_strike_gained).length, n),
        in_zone_rate: rate(rows.filter((r) => r.in_strike_zone).length, n),
        avg_speed: round(mean(rows.map((r) => r.speed_kmh)), 1),
      },
      by_game,
      pitch_type_mix,
      count_mix,
      location_heatmap: buildZoneHeatmap(rows),
      battery_combos,
      validation_status: s.meta.validation_summary,
    };
  }

  if (path.startsWith("/api/game/")) {
    const gNum = Number(path.split("/").pop());
    const gameMeta = s.meta.games.find((x: any) => x.series_game === gNum);
    const gid = gameMeta.game_id;
    const fpG = { ...fp, series_games: [gNum] };
    const pitches = applyFilters(s.ksPitches, fpG).sort((a, b) => a.game_pitch_seq - b.game_pitch_seq);
    const fullGamePitches = s.ksPitches.filter((r) => r.game_id === gid);
    const paMap = new Map<string, any[]>();
    for (const r of fullGamePitches) {
      if (!paMap.has(r.pa_id)) paMap.set(r.pa_id, []);
      paMap.get(r.pa_id)!.push(r);
    }
    const filteredPaSet = new Set(pitches.map((r) => r.pa_id));
    const prevP: Record<string, string> = {};
    const prevC: Record<string, string> = {};

    const plate_appearances = s.meta.plate_appearances_ks
      .filter((pa: any) => pa.game_id === gid)
      .map((pa: any) => {
        const grp = paMap.get(pa.pa_id) || [];
        const fteam = pa.fielding_team;
        const pChg = fteam in prevP && prevP[fteam] !== pa.pitcher_id;
        const cChg = fteam in prevC && prevC[fteam] !== pa.catcher_id;
        prevP[fteam] = pa.pitcher_id;
        prevC[fteam] = pa.catcher_id;
        const first = grp[0];
        return {
          ...pa,
          inning: Number(pa.inning),
          pitch_count: Number(pa.pitch_count),
          is_no_pitch_event: String(pa.is_no_pitch_event) === "True",
          outs_before: first ? first.outs_before : null,
          base_state: first ? first.base_state : "000",
          pitcher_changed: pChg,
          catcher_changed: cChg,
          matches_filter: filteredPaSet.has(pa.pa_id) || String(pa.is_no_pitch_event) === "True",
        };
      });

    return {
      game_meta: gameMeta,
      plate_appearances,
      pitches,
      catcher_timeline: s.meta.catcher_timeline.filter((c: any) => c.game_id === gid),
    };
  }

  if (path.startsWith("/api/pitch/")) {
    const rid = decodeURIComponent(path.slice("/api/pitch/".length));
    const row = s.ksPitches.find((r) => r.raw_record_id === rid);
    if (!row) return { error: "not_found" };
    const pReg = s.reg.by_pitcher[row.pitcher_id];
    const ptReg = pReg?.repertoire_reg?.[row.pitch_type];
    const bReg = s.reg.by_batter[row.batter_id];
    const bPtReg = bReg?.by_pitch_type_reg?.[row.pitch_type];
    const prior = s.ksPitches
      .filter((r) => r.game_id === row.game_id && r.pitcher_id === row.pitcher_id && r.pitch_type === row.pitch_type && r.game_pitch_seq < row.game_pitch_seq)
      .sort((a, b) => a.game_pitch_seq - b.game_pitch_seq)
      .slice(-12)
      .map((r) => ({
        game_pitch_seq: r.game_pitch_seq,
        pitcher_pitch_num: r.pitcher_game_pitch_count,
        pitch_type: r.pitch_type,
        speed_kmh: round(r.speed_kmh, 1),
        pfx_x_cm: round(r.pfx_x_cm, 1),
        pfx_z_cm: round(r.pfx_z_cm, 1),
        release_z_ft: round(r.release_z_ft, 2),
      }));

    return {
      pitch: row,
      pitcher_reg_summary: {
        total_n: pReg?.reg_n || 0,
        pt_n: ptReg?.reg_n || 0,
        pt_usage_pct: ptReg?.reg_usage_pct ?? null,
        pt_avg_speed: ptReg?.reg_speed ?? null,
        pt_avg_pfx_x: ptReg?.reg_pfx_x ?? null,
        pt_avg_pfx_z: ptReg?.reg_pfx_z ?? null,
        pt_whiff_rate: ptReg?.reg_whiff || rate(0, 0),
        pt_strike_rate: ptReg?.reg_strike || rate(0, 0),
        pt_avg_rv: ptReg?.reg_avg_rv ?? null,
        count_before: row.count_before,
        count_usage: pReg?.count_mix?.[row.count_before] || [],
      },
      batter_reg_summary: {
        total_n: bReg?.reg_summary?.pitches || 0,
        pt_n: bPtReg?.reg_n || 0,
        pt_swing_rate: bPtReg?.reg_swing || rate(0, 0),
        pt_whiff_rate: bPtReg?.reg_whiff || rate(0, 0),
        pt_avg_rv: bPtReg?.reg_avg_rv ?? null,
        pt_pa_stats: bPtReg?.reg_pa || paStats([]),
      },
      same_game_prior_trend: prior,
      model_candidates: s.ksCandidates[rid] || [],
    };
  }

  if (path === "/api/sequence") {
    const rows = applyFilters(s.ksPitches, fp);
    return {
      primary: buildSequence(rows),
      regular_season_comparison: s.reg.sequence_reg_full,
    };
  }

  if (path.startsWith("/api/pitcher/")) {
    const pid = path.split("/").pop()!;
    const rows = applyFilters(s.ksPitches, { ...fp, pitcher_id: pid });
    const pReg = s.reg.by_pitcher[pid] || { reg_n: 0, repertoire_reg: {}, platoon_reg: {}, tto_reg: {}, pc_bins_reg: {} };
    const player = s.meta.players.find((x: any) => x.player_id === pid) || { player_id: pid };
    const nKs = rows.length;
    const pts = PITCH_ORDER.filter((pt) => rows.some((r) => r.pitch_type === pt) || pReg.repertoire_reg?.[pt]);

    const repertoire = pts.map((pt) => {
      const sk = rows.filter((r) => r.pitch_type === pt);
      const rg = pReg.repertoire_reg?.[pt] || { reg_n: 0, reg_den: pReg.reg_n, reg_usage_pct: 0, reg_whiff: rate(0, 0), reg_strike: rate(0, 0) };
      const uk = nKs ? round((sk.length / nKs) * 100, 1)! : 0;
      return {
        pitch_type: pt,
        ks_n: sk.length,
        ks_den: nKs,
        ks_usage_pct: uk,
        reg_n: rg.reg_n,
        reg_den: rg.reg_den,
        reg_usage_pct: rg.reg_usage_pct,
        usage_diff_pp: round(uk - rg.reg_usage_pct, 1),
        ks_speed: round(mean(sk.map((r) => r.speed_kmh)), 1),
        reg_speed: rg.reg_speed ?? null,
        ks_pfx_x: round(mean(sk.map((r) => r.pfx_x_cm)), 1),
        ks_pfx_z: round(mean(sk.map((r) => r.pfx_z_cm)), 1),
        ks_rel_x: round(mean(sk.map((r) => r.release_x_ft)), 2),
        ks_rel_z: round(mean(sk.map((r) => r.release_z_ft)), 2),
        ks_whiff: rate(sk.filter((r) => r.is_whiff).length, sk.filter((r) => r.is_swing).length),
        reg_whiff: rg.reg_whiff,
        ks_strike: rate(sk.filter((r) => r.is_strike_gained).length, sk.length),
        reg_strike: rg.reg_strike,
        ks_avg_rv: round(mean(sk.map((r) => r.pitch_rv)), 4),
        reg_avg_rv: rg.reg_avg_rv ?? null,
      };
    });

    const platoon: any = {};
    for (const h of ["L", "R"]) {
      const sk = rows.filter((r) => r.batter_bats === h);
      platoon[h] = {
        ks_n: sk.length,
        ks_whiff: rate(sk.filter((r) => r.is_whiff).length, sk.filter((r) => r.is_swing).length),
        ks_strike: rate(sk.filter((r) => r.is_strike_gained).length, sk.length),
        ks_pa: paStats(sk),
        ...(pReg.platoon_reg?.[h] || { reg_n: 0, reg_whiff: rate(0, 0), reg_pa: paStats([]) }),
      };
    }

    const tto = [
      { v: 1, lbl: "1회전" },
      { v: 2, lbl: "2회전" },
      { v: 3, lbl: "3회전+" },
    ].map(({ v, lbl }) => {
      const sk = rows.filter((r) => (v < 3 ? r.times_through_order === v : r.times_through_order >= 3));
      return {
        tto: lbl,
        ks_n: sk.length,
        ks_speed: round(mean(sk.map((r) => r.speed_kmh)), 1),
        ks_whiff: rate(sk.filter((r) => r.is_whiff).length, sk.filter((r) => r.is_swing).length),
        ...(pReg.tto_reg?.[lbl] || { reg_n: 0, reg_whiff: rate(0, 0) }),
      };
    });

    const pitch_count_bins = [
      [1, 25, "1-25구"],
      [26, 50, "26-50구"],
      [51, 75, "51-75구"],
      [76, 999, "76구+"],
    ].map(([lo, hi, lbl]: any) => {
      const sk = rows.filter((r) => r.pitcher_game_pitch_count >= lo && r.pitcher_game_pitch_count <= hi);
      return {
        bin: lbl,
        ks_n: sk.length,
        ks_speed: round(mean(sk.map((r) => r.speed_kmh)), 1),
        ks_whiff: rate(sk.filter((r) => r.is_whiff).length, sk.filter((r) => r.is_swing).length),
        ...(pReg.pc_bins_reg?.[lbl] || { reg_n: 0, reg_speed: null }),
      };
    });

    const cMap = new Map<string, any[]>();
    for (const r of rows) {
      if (!cMap.has(r.catcher_id)) cMap.set(r.catcher_id, []);
      cMap.get(r.catcher_id)!.push(r);
    }
    const by_catcher = Array.from(cMap.entries()).map(([cid, arr]) => {
      const mix: Record<string, number> = {};
      for (const pt of pts) mix[pt] = round((arr.filter((x) => x.pitch_type === pt).length / arr.length) * 100, 1)!;
      return {
        catcher_id: cid,
        catcher_name: arr[0].catcher_name,
        ks_n: arr.length,
        mix,
        whiff: rate(arr.filter((r) => r.is_whiff).length, arr.filter((r) => r.is_swing).length),
      };
    });

    const by_count = COUNT_ORDER.map((c) => {
      const sk = rows.filter((r) => r.count_before === c);
      if (!sk.length) return null;
      const obj: any = { count: c, ks_n: sk.length };
      for (const pt of pts) obj[pt] = round((sk.filter((x) => x.pitch_type === pt).length / sk.length) * 100, 1);
      return obj;
    }).filter(Boolean);

    return {
      player,
      ks_n: nKs,
      reg_n: pReg.reg_n || 0,
      repertoire,
      platoon,
      tto,
      pitch_count_bins,
      by_catcher,
      by_count,
      scatter_ks: rows.map((r) => ({
        pitch_type: r.pitch_type,
        speed: round(r.speed_kmh, 1),
        pfx_x: round(r.pfx_x_cm, 1),
        pfx_z: round(r.pfx_z_cm, 1),
        rel_x: round(r.release_x_ft, 2),
        rel_z: round(r.release_z_ft, 2),
      })),
      location_heatmap_ks: buildZoneHeatmap(rows),
      location_heatmap_reg: pReg.location_heatmap_reg,
    };
  }

  if (path.startsWith("/api/batter/")) {
    const bid = path.split("/").pop()!;
    const rows = applyFilters(s.ksPitches, { ...fp, batter_id: bid });
    const bReg = s.reg.by_batter[bid] || { reg_summary: { pitches: 0, pa_stats: paStats([]), discipline: { zone_swing_pct: rate(0, 0), chase_pct: rate(0, 0) } }, by_pitch_type_reg: {}, speed_bands_reg: {}, platoon_reg: {} };
    const player = s.meta.players.find((x: any) => x.player_id === bid) || { player_id: bid };
    const pts = PITCH_ORDER.filter((pt) => rows.some((r) => r.pitch_type === pt) || bReg.by_pitch_type_reg?.[pt]);

    const inz = rows.filter((r) => r.in_strike_zone);
    const outz = rows.filter((r) => !r.in_strike_zone);
    const by_pitch_type = pts.map((pt) => {
      const sk = rows.filter((r) => r.pitch_type === pt);
      const rg = bReg.by_pitch_type_reg?.[pt] || { reg_n: 0, reg_swing: rate(0, 0), reg_whiff: rate(0, 0), reg_pa: paStats([]) };
      return {
        pitch_type: pt,
        ks_n: sk.length,
        ks_swing: rate(sk.filter((r) => r.is_swing).length, sk.length),
        ks_whiff: rate(sk.filter((r) => r.is_whiff).length, sk.filter((r) => r.is_swing).length),
        ks_avg_rv: round(mean(sk.map((r) => r.pitch_rv)), 4),
        ks_pa: paStats(sk),
        ...rg,
      };
    });

    const speed_bands = [
      [0, 129.9, "<130 km/h"],
      [130, 139.9, "130-140"],
      [140, 147.9, "140-148"],
      [148, 200, "148+ km/h"],
    ].map(([lo, hi, lbl]: any) => {
      const sk = rows.filter((r) => r.speed_kmh >= lo && r.speed_kmh <= hi);
      return {
        band: lbl,
        ks_n: sk.length,
        ks_whiff: rate(sk.filter((r) => r.is_whiff).length, sk.filter((r) => r.is_swing).length),
        ...(bReg.speed_bands_reg?.[lbl] || { reg_n: 0, reg_whiff: rate(0, 0) }),
      };
    });

    const platoon: any = {};
    for (const h of ["L", "R"]) {
      const sk = rows.filter((r) => r.pitcher_throws === h);
      platoon[h] = {
        ks_n: sk.length,
        ks_whiff: rate(sk.filter((r) => r.is_whiff).length, sk.filter((r) => r.is_swing).length),
        ks_pa: paStats(sk),
        ...(bReg.platoon_reg?.[h] || { reg_n: 0, reg_whiff: rate(0, 0), reg_pa: paStats([]) }),
      };
    }

    const s2 = rows.filter((r) => r.same_pa_prev_pitch_type);
    const sm = new Map<string, any[]>();
    for (const r of s2) {
      const k = `${r.same_pa_prev_pitch_type} → ${r.pitch_type}`;
      if (!sm.has(k)) sm.set(k, []);
      sm.get(k)!.push(r);
    }
    const seq_faced = Array.from(sm.entries())
      .map(([pair, arr]) => ({
        pair,
        n: arr.length,
        whiff: rate(arr.filter((r) => r.is_whiff).length, arr.filter((r) => r.is_swing).length),
        avg_rv: round(mean(arr.map((r) => r.pitch_rv)), 4),
      }))
      .sort((a, b) => b.n - a.n)
      .slice(0, 10);

    return {
      player,
      ks_summary: {
        pitches: rows.length,
        pa_stats: paStats(rows),
        discipline: {
          n: rows.length,
          zone_swing_pct: rate(inz.filter((r) => r.is_swing).length, inz.length),
          zone_whiff_pct: rate(inz.filter((r) => r.is_whiff).length, inz.filter((r) => r.is_swing).length),
          chase_pct: rate(outz.filter((r) => r.is_swing).length, outz.length),
          chase_whiff_pct: rate(outz.filter((r) => r.is_whiff).length, outz.filter((r) => r.is_swing).length),
        },
      },
      reg_summary: bReg.reg_summary,
      by_pitch_type,
      speed_bands,
      platoon,
      seq_faced,
      zone_grid_ks: buildZoneHeatmap(rows),
    };
  }

  if (path === "/api/catcher") {
    const mCol = `model_${fp.model_key}_category`;
    const cGroups = new Map<string, any[]>();
    for (const r of s.ksPitches) {
      if (!cGroups.has(r.catcher_id)) cGroups.set(r.catcher_id, []);
      cGroups.get(r.catcher_id)!.push(r);
    }
    const all_catchers = Array.from(cGroups.entries())
      .map(([cid, arr]) => ({
        catcher_id: cid,
        catcher_name: arr[0].catcher_name,
        team: arr[0].fielding_team,
        ks_n: arr.length,
        reg_n: s.reg.by_catcher[cid]?.reg_n || 0,
        whiff: rate(arr.filter((r) => r.is_whiff).length, arr.filter((r) => r.is_swing).length),
        strike: rate(arr.filter((r) => r.is_strike_gained).length, arr.length),
        model_aligned_rate: rate(
          arr.filter((r) => r[mCol] === "aligned").length,
          arr.filter((r) => r[mCol] !== "insufficient_data").length
        ),
      }))
      .sort((a, b) => b.ks_n - a.ks_n);

    const targetCid = fp.catcher_id || all_catchers[0]?.catcher_id;
    const rows = applyFilters(s.ksPitches, { ...fp, catcher_id: targetCid });
    const cReg = s.reg.by_catcher[targetCid] || { reg_n: 0, pitch_mix_reg: {} };
    const pts = PITCH_ORDER.filter((pt) => rows.some((r) => r.pitch_type === pt) || cReg.pitch_mix_reg?.[pt]);

    const pitch_mix = pts.map((pt) => {
      const ck = rows.filter((r) => r.pitch_type === pt).length;
      const rg = cReg.pitch_mix_reg?.[pt] || { reg_n: 0, reg_pct: 0 };
      const uk = rows.length ? round((ck / rows.length) * 100, 1)! : 0;
      return { pitch_type: pt, ks_n: ck, ks_pct: uk, reg_n: rg.reg_n, reg_pct: rg.reg_pct, diff_pp: round(uk - rg.reg_pct, 1) };
    });

    const risp = rows.filter((r) => r.on_2b === 1 || r.on_3b === 1);
    const emp = rows.filter((r) => r.base_state === "000");
    const crisis_mix = pts.map((pt) => ({
      pitch_type: pt,
      risp_pct: risp.length ? round((risp.filter((r) => r.pitch_type === pt).length / risp.length) * 100, 1) : 0,
      empty_pct: emp.length ? round((emp.filter((r) => r.pitch_type === pt).length / emp.length) * 100, 1) : 0,
    }));

    const firsts = rows.filter((r) => r.pa_pitch_seq === 1);
    const puts = rows.filter((r) => r.is_pa_last_pitch && r.strikes_before === 2);
    const countDist = (arr: any[]) =>
      PITCH_ORDER.map((pt) => ({ pitch_type: pt, n: arr.filter((r) => r.pitch_type === pt).length }))
        .filter((x) => x.n > 0)
        .sort((a, b) => b.n - a.n)
        .map((x) => ({ ...x, pct: round((x.n / arr.length) * 100, 1) }));

    const pMap = new Map<string, any[]>();
    for (const r of rows) {
      if (!pMap.has(r.pitcher_id)) pMap.set(r.pitcher_id, []);
      pMap.get(r.pitcher_id)!.push(r);
    }
    const pairings = Array.from(pMap.entries())
      .map(([pid, arr]) => {
        const top = countDist(arr)[0]?.pitch_type || null;
        return {
          pitcher_id: pid,
          pitcher_name: arr[0].pitcher_name,
          n: arr.length,
          top_pitch: top,
          whiff: rate(arr.filter((r) => r.is_whiff).length, arr.filter((r) => r.is_swing).length),
          model_aligned: rate(arr.filter((r) => r[mCol] === "aligned").length, arr.filter((r) => r[mCol] !== "insufficient_data").length),
        };
      })
      .sort((a, b) => b.n - a.n);

    // Same pitcher comparison across catchers
    const allP = new Map<string, any[]>();
    for (const r of s.ksPitches) {
      if (!allP.has(r.pitcher_id)) allP.set(r.pitcher_id, []);
      allP.get(r.pitcher_id)!.push(r);
    }
    const same_pitcher_comparison: any[] = [];
    for (const [pid, arr] of allP.entries()) {
      const cids = new Set(arr.map((r) => r.catcher_id));
      if (cids.size >= 2) {
        const catchers = Array.from(cids).map((cid) => {
          const sub = arr.filter((r) => r.catcher_id === cid);
          const mix: Record<string, number> = {};
          for (const pt of PITCH_ORDER.slice(0, 6)) {
            const c = sub.filter((r) => r.pitch_type === pt).length;
            if (c > 0) mix[pt] = round((c / sub.length) * 100, 1)!;
          }
          return {
            catcher_id: cid,
            catcher_name: sub[0].catcher_name,
            n: sub.length,
            mix,
            whiff: rate(sub.filter((r) => r.is_whiff).length, sub.filter((r) => r.is_swing).length),
          };
        });
        same_pitcher_comparison.push({ pitcher_id: pid, pitcher_name: arr[0].pitcher_name, team: arr[0].fielding_team, catchers });
      }
    }

    return {
      caveat: "실제 구종 선택은 투수·포수·벤치(사인/전력분석)의 공동 의사결정일 수 있으며, 포수 개인의 선택이나 인과적 효과로 단정할 수 없습니다.",
      all_catchers,
      selected_catcher_id: targetCid,
      ks_n: rows.length,
      reg_n: cReg.reg_n || 0,
      pitch_mix,
      crisis_mix,
      situation_patterns: { first_pitch: countDist(firsts), putaway: countDist(puts) },
      pairings,
      same_pitcher_comparison,
    };
  }

  if (path === "/api/model") {
    const rows = applyFilters(s.ksPitches, fp);
    const n = rows.length;
    const filtered_categories: any = {};
    for (const mk of ["a", "b", "c"]) {
      const col = `model_${mk}_category`;
      filtered_categories[mk] = {
        aligned: rows.filter((r) => r[col] === "aligned").length,
        divergent: rows.filter((r) => r[col] === "divergent").length,
        uncertain: rows.filter((r) => r[col] === "uncertain").length,
        insufficient_data: rows.filter((r) => r[col] === "insufficient_data").length,
        total: n,
      };
    }
    const aDiv = rows.filter((r) => r.model_a_category === "divergent");
    const filtered_transitions = {
      a_divergent: aDiv.length,
      explained_by_b: aDiv.filter((r) => ["aligned", "uncertain"].includes(r.model_b_category)).length,
      explained_by_c: aDiv.filter((r) => ["aligned", "uncertain"].includes(r.model_c_category)).length,
      explained_by_b_or_c: aDiv.filter((r) => ["aligned", "uncertain"].includes(r.model_b_category) || ["aligned", "uncertain"].includes(r.model_c_category)).length,
      unexplained_all_abc: rows.filter((r) => r.model_a_category === "divergent" && r.model_b_category === "divergent" && r.model_c_category === "divergent").length,
    };

    const pMap = new Map<string, any[]>();
    for (const r of rows) {
      if (!pMap.has(r.pitcher_id)) pMap.set(r.pitcher_id, []);
      pMap.get(r.pitcher_id)!.push(r);
    }
    const by_pitcher = Array.from(pMap.entries())
      .map(([pid, arr]) => ({
        pitcher_id: pid,
        pitcher_name: arr[0].pitcher_name,
        team: arr[0].fielding_team,
        n: arr.length,
        aligned: arr.filter((r) => r.model_c_category === "aligned").length,
        uncertain: arr.filter((r) => r.model_c_category === "uncertain").length,
        divergent: arr.filter((r) => r.model_c_category === "divergent").length,
        mean_rv_diff_c: round(mean(arr.map((r) => r.model_c_rv_diff)), 5),
      }))
      .sort((a, b) => b.n - a.n);

    const interview_candidates = rows
      .filter((r) => r.model_a_category === "divergent" && r.model_b_category === "divergent" && r.model_c_category === "divergent")
      .sort((a, b) => (b.model_c_rv_diff || 0) - (a.model_c_rv_diff || 0))
      .slice(0, 30);

    return {
      filtered_n: n,
      metrics: s.meta.model_metrics,
      filtered_categories,
      filtered_transitions,
      by_pitcher,
      interview_candidates,
    };
  }

  if (path === "/api/pitches") {
    const rows = applyFilters(s.ksPitches, fp);
    const sortBy = qs.get("sort_by") || "game_pitch_seq";
    const sortDir = qs.get("sort_dir") === "desc" ? -1 : 1;
    const sorted = [...rows].sort((a, b) => {
      const av = a[sortBy];
      const bv = b[sortBy];
      if (av === bv) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      return av > bv ? sortDir : -sortDir;
    });
    const page = Math.max(1, Number(qs.get("page") || 1));
    const pageSize = Math.max(10, Number(qs.get("page_size") || 50));
    const start = (page - 1) * pageSize;
    return {
      total: sorted.length,
      page,
      page_size: pageSize,
      total_pages: Math.max(1, Math.ceil(sorted.length / pageSize)),
      rows: sorted.slice(start, start + pageSize),
    };
  }

  if (path.startsWith("/api/perspective/pitch/")) {
    const rid = decodeURIComponent(path.slice("/api/perspective/pitch/".length));
    const row = s.ksPitches.find((r) => r.raw_record_id === rid);
    if (!row) return { error: "pitch_not_found" };
    const gid = row.game_id;
    const paId = row.pa_id;
    const pid = row.pitcher_id;
    const bid = row.batter_id;
    const seq = row.game_pitch_seq;

    const gamePitches = s.ksPitches.filter((r) => r.game_id === gid).sort((a, b) => a.game_pitch_seq - b.game_pitch_seq);
    const paPitches = gamePitches.filter((r) => r.pa_id === paId).sort((a, b) => a.pa_pitch_seq - b.pa_pitch_seq);
    const idxG = gamePitches.findIndex((r) => r.raw_record_id === rid);
    const prev_pitch_id = idxG > 0 ? gamePitches[idxG - 1].raw_record_id : null;
    const next_pitch_id = idxG < gamePitches.length - 1 ? gamePitches[idxG + 1].raw_record_id : null;

    const paOrder: string[] = [];
    for (const gp of gamePitches) if (!paOrder.includes(gp.pa_id)) paOrder.push(gp.pa_id);
    const paIdx = paOrder.indexOf(paId);
    const prev_pa_pitch_id = paIdx > 0 ? gamePitches.filter((r) => r.pa_id === paOrder[paIdx - 1]).slice(-1)[0]?.raw_record_id : null;
    const next_pa_pitch_id = paIdx < paOrder.length - 1 ? gamePitches.find((r) => r.pa_id === paOrder[paIdx + 1])?.raw_record_id : null;

    const cands = s.ksCandidates[rid] || [];
    const pReg = s.reg.by_pitcher[pid] || { reg_n: 0, repertoire_reg: {}, count_mix: {} };
    const bReg = s.reg.by_batter[bid] || { by_pitch_type_reg: {} };
    const todayBefore = gamePitches.filter((r) => r.pitcher_id === pid && r.game_pitch_seq < seq);
    const nToday = todayBefore.length;

    const repertoire_cards = cands.map((c: any) => {
      const pt = c.candidate_pitch_type;
      const rg = pReg.repertoire_reg?.[pt] || {};
      const br = bReg.by_pitch_type_reg?.[pt] || {};
      const tPt = todayBefore.filter((r) => r.pitch_type === pt);
      const todSpd = round(mean(tPt.map((r) => r.speed_kmh)), 1);
      const todPx = round(mean(tPt.map((r) => r.pfx_x_cm)), 1);
      const todPz = round(mean(tPt.map((r) => r.pfx_z_cm)), 1);
      const todUsage = nToday > 0 ? round((tPt.length / nToday) * 100, 1) : null;
      const regUsage = rg.reg_usage_pct ?? 0;
      const cntList = pReg.count_mix?.[row.count_before] || [];
      const cntHit = cntList.find((x: any) => x.pitch_type === pt);
      return {
        pitch_type: pt,
        pitch_type_code: c.candidate_pitch_code,
        is_actual: c.is_actual,
        reg_n: rg.reg_n || 0,
        reg_usage_pct: regUsage,
        today_n: tPt.length,
        today_usage_pct: todUsage,
        usage_diff_today_pp: todUsage !== null ? round(todUsage - regUsage, 1) : null,
        reg_avg_speed: rg.reg_speed ?? null,
        today_avg_speed: todSpd,
        speed_delta_today: todSpd !== null && rg.reg_speed != null ? round(todSpd - rg.reg_speed, 1) : null,
        pfx_x_delta_today: todPx !== null && rg.reg_pfx_x != null ? round(todPx - rg.reg_pfx_x, 1) : null,
        pfx_z_delta_today: todPz !== null && rg.reg_pfx_z != null ? round(todPz - rg.reg_pfx_z, 1) : null,
        vs_hand_whiff: rg.reg_whiff || rate(0, 0),
        vs_hand_rv: rg.reg_avg_rv ?? null,
        vs_batter_whiff: br.reg_whiff || rate(0, 0),
        vs_batter_n: br.reg_n || 0,
        count_whiff: rg.reg_whiff || rate(0, 0),
        count_strike: rg.reg_strike || rate(0, 0),
        count_n: cntHit?.n || 0,
        today_whiff: rate(tPt.filter((r) => r.is_whiff).length, tPt.filter((r) => r.is_swing).length),
        today_strike: rate(tPt.filter((r) => r.is_strike_gained).length, tPt.length),
        today_rv: round(mean(tPt.map((r) => r.pitch_rv)), 4),
        selection_prob_pct: c.selection_prob_pct,
        a_exp_rv: c.a_exp_rv, a_se_rv: c.a_se_rv,
        b_exp_rv: c.b_exp_rv, b_se_rv: c.b_se_rv,
        c_exp_rv: c.c_exp_rv, c_se_rv: c.c_se_rv,
        c_whiff_prob: c.c_whiff_prob, c_strike_prob: c.c_strike_prob,
        rank: c.rank,
        ci95_lo: c.ci95_lo,
        ci95_hi: c.ci95_hi,
        n_eff: c.n_eff,
        h2h_n: c.h2h_n,
        cluster_label: c.cluster_label,
        batter_vuln_rv: c.batter_vuln_rv,
        seq2_rv_lift: c.seq2_rv_lift,
        seq2_wh_lift: c.seq2_wh_lift,
        seq2_n: c.seq2_n,
        seq3_rv_lift: c.seq3_rv_lift,
        seq3_n: c.seq3_n,
        catcher_seq_rv: c.catcher_seq_rv,
        zone_prob: c.zone_prob,
        exp_speed_diff: c.exp_speed_diff,
        flight_time_diff_ms: c.flight_time_diff_ms,
        m272_exp_rv: c.m272_exp_rv,
        m272_se_rv: c.m272_se_rv,
        v4_p1_prob_pct: c.v4_p1_prob_pct,
        v4_p3_prob_pct: c.v4_p3_prob_pct,
        v4_catcher_shift_pp: c.v4_catcher_shift_pp,
        ...Object.fromEntries(Object.entries(c).filter(([key]) => key.startsWith("v5_"))),
      };
    });

    const pa_transitions = paPitches.map((curP, i) => {
      const prevP = i > 0 ? paPitches[i - 1] : null;
      return {
        raw_record_id: curP.raw_record_id,
        pa_pitch_seq: curP.pa_pitch_seq,
        pitch_type: curP.pitch_type,
        speed_kmh: curP.speed_kmh,
        count_before: curP.count_before,
        count_after: curP.count_after,
        pitch_result: curP.pitch_result,
        pitch_result_text: curP.pitch_result_text,
        speed_diff_kmh: prevP ? round(curP.speed_kmh - prevP.speed_kmh, 1) : null,
        horiz_shift_cm: prevP ? round((curP.plate_x_ft - prevP.plate_x_ft) * 30.48, 1) : null,
        vert_shift_cm: prevP ? round((curP.plate_z_ft - prevP.plate_z_ft) * 30.48, 1) : null,
        zone_move: prevP ? `${prevP.in_strike_zone ? "존내" : "존밖"}→${curP.in_strike_zone ? "존내" : "존밖"}` : "초구",
        is_repeat: prevP ? curP.pitch_type === prevP.pitch_type : false,
        selection_prob_pct: curP.selection_prob_actual != null ? round(curP.selection_prob_actual * 100, 1) : null,
      };
    });

    const prevKey = row.same_pa_prev_pitch_type || "__FIRST__";
    const reg_follow_mix = s.v2?.reg_follow_by_pitcher?.[pid]?.[prevKey] || [];

    const selection_prob_timeline = paPitches.map((pp) => {
      const ppCands = s.ksCandidates[pp.raw_record_id] || [];
      const probs: Record<string, number> = {};
      for (const c of ppCands) probs[c.candidate_pitch_type] = c.selection_prob_pct || 0;
      return { pa_pitch_seq: pp.pa_pitch_seq, count_before: pp.count_before, actual: pp.pitch_type, probs };
    });

    const trajectory_overlay: any[] = [];
    for (const pp of paPitches) {
      if (pp.vx0_fps != null && pp.flight_time_sec != null) {
        trajectory_overlay.push({
          id: `actual_${pp.raw_record_id}`,
          label: `#${pp.pa_pitch_seq} ${pp.pitch_type} (${pp.speed_kmh}km/h · 실측)`,
          pitch_type: pp.pitch_type,
          kind: "actual",
          speed_kmh: pp.speed_kmh,
          x0: pp.release_x_ft, y0: pp.release_y_ft, z0: pp.release_z_ft,
          vx0: pp.vx0_fps, vy0: pp.vy0_fps, vz0: pp.vz0_fps,
          ax: pp.ax_fps2, ay: pp.ay_fps2, az: pp.az_fps2,
          flight_time_sec: pp.flight_time_sec,
        });
      }
    }
    const regTrajs = [...(s.v2?.reg_trajectories?.[pid] || [])].sort((a: any, b: any) => b.n - a.n).slice(0, 4);
    for (const rt of regTrajs) {
      trajectory_overlay.push({
        id: `reg_${rt.pitch_type_code}`,
        label: `${rt.pitch_type} (${rt.speed_kmh}km/h · 정규평균 n=${rt.n})`,
        pitch_type: rt.pitch_type,
        kind: "reg_avg",
        ...rt,
      });
    }
    // Today prior avg trajectories
    const todByPt = new Map<string, any[]>();
    for (const tp of todayBefore) {
      if (!todByPt.has(tp.pitch_type)) todByPt.set(tp.pitch_type, []);
      todByPt.get(tp.pitch_type)!.push(tp);
    }
    for (const [ptk, arr] of todByPt.entries()) {
      if (arr.length >= 2) {
        trajectory_overlay.push({
          id: `today_${ptk}`,
          label: `${ptk} (${round(mean(arr.map((x) => x.speed_kmh)), 1)}km/h · 당일직전 n=${arr.length})`,
          pitch_type: ptk,
          kind: "today_avg",
          speed_kmh: round(mean(arr.map((x) => x.speed_kmh)), 1),
          x0: mean(arr.map((x) => x.release_x_ft)), y0: mean(arr.map((x) => x.release_y_ft)), z0: mean(arr.map((x) => x.release_z_ft)),
          vx0: mean(arr.map((x) => x.vx0_fps)), vy0: mean(arr.map((x) => x.vy0_fps)), vz0: mean(arr.map((x) => x.vz0_fps)),
          ax: mean(arr.map((x) => x.ax_fps2)), ay: mean(arr.map((x) => x.ay_fps2)), az: mean(arr.map((x) => x.az_fps2)),
          flight_time_sec: mean(arr.map((x) => x.flight_time_sec)),
        });
      }
    }

    return {
      pitch: row,
      pa_pitches: paPitches,
      navigation: { prev_pitch_id, next_pitch_id, prev_pa_pitch_id, next_pa_pitch_id },
      pitcher_view: { repertoire_cards, today_pitches_before: nToday, reg_pitches_total: pReg.reg_n || 0 },
      catcher_view: { pa_transitions, prev_pitch_context: row.same_pa_prev_pitch_type || "초구 (1구)", reg_follow_mix },
      batter_view: {
        batter_bats: row.batter_bats,
        candidates: cands,
        selection_prob_timeline,
        trajectory_overlay,
        surprise_index: row.surprise_index ?? null,
      },
    };
  }

  if (path === "/api/experiment") {
    const rows = applyFilters(s.ksPitches, fp);
    const pitch_map = rows.map((r) => ({
      raw_record_id: r.raw_record_id,
      series_game: r.series_game,
      pa_id: r.pa_id,
      inning: r.inning,
      top_bot: r.top_bot,
      pitcher_name: r.pitcher_name,
      batter_name: r.batter_name,
      catcher_name: r.catcher_name,
      pitch_type: r.pitch_type,
      speed_kmh: round(r.speed_kmh, 1),
      count_before: r.count_before,
      pitch_result_text: r.pitch_result_text,
      pitch_rv: round(r.pitch_rv, 4),
      surprise_index: round(r.surprise_index, 3),
      selection_prob_pct: r.selection_prob_actual != null ? round(r.selection_prob_actual * 100, 1) : null,
      a_diff: round(r.model_a_rv_diff, 4), a_res: round(r.model_a_rv_residual, 4), a_cat: r.model_a_category,
      b_diff: round(r.model_b_rv_diff, 4), b_res: round(r.model_b_rv_residual, 4), b_cat: r.model_b_category,
      c_diff: round(r.model_c_rv_diff, 4), c_res: round(r.model_c_rv_residual, 4), c_cat: r.model_c_category,
      v3_rank: r.v3_actual_rank ?? null,
      v3_rel: r.v3_reliability_tier ?? null,
      v3_se_diff: round(r.v3_se_diff, 4),
      m272_gap: round(r.m272_rv_gap, 4),
    }));
    return { filtered_n: rows.length, experiment: s.v2?.experiment || {}, pitch_map };
  }

  if (path === "/api/casebook/auto") {
    const cases = s.v2?.casebook_auto || [];
    return { total: cases.length, cases };
  }

  if (path === "/api/research/v4") {
    return {
      ...(s.v2?.v4_research || {}),
      model_metrics: s.meta?.model_metrics || {},
    };
  }

  throw new Error(`Unknown static API path: ${path}`);
}

export async function exportStaticCsv(filters: GlobalFilters) {
  const s = await loadStore();
  const rows = applyFilters(s.ksPitches, filters);
  if (!rows.length) return;
  const headers = Object.keys(rows[0]);
  const esc = (v: any) => {
    const str = v == null ? "" : String(v);
    return /[",\n]/.test(str) ? `"${str.replace(/"/g, '""')}"` : str;
  };
  const lines = [
    `# INTUITION LAB CSV Export (Static Mode) | rows=${rows.length} | filters=${JSON.stringify(filters)}`,
    headers.join(","),
    ...rows.map((r) => headers.map((h) => esc(r[h])).join(",")),
  ];
  const blob = new Blob(["\ufeff" + lines.join("\n")], { type: "text/csv;charset=utf-8;" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `intuition_lab_${filters.dataset.toLowerCase()}_filtered.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
}
