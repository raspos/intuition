import React, { createContext, useContext, useEffect, useState, useCallback } from "react";
import {
  GlobalFilters,
  DEFAULT_FILTERS,
  filtersToQueryParams,
  queryParamsToFilters,
  apiGet,
} from "../api/client";

export type MenuId =
  | "decision"
  | "strategy"
  | "summary"
  | "overview"
  | "game"
  | "sequence"
  | "pitcher"
  | "batter"
  | "catcher"
  | "model"
  | "data"
  | "perspective"
  | "experiment"
  | "duel"
  | "casebook";

export interface SavedCaseEntry {
  id: string;
  savedAt: string;
  raw_record_id: string;
  series_game: number;
  inning: number;
  top_bot: string;
  pa_id: string;
  pitcher_name: string;
  batter_name: string;
  catcher_name: string;
  count_before: string;
  pitch_type: string;
  speed_kmh: number | null;
  pa_result_text: string;
  tag: string;
  fact_note: string;           // FACT: 실제 관측된 데이터
  model_note: string;          // MODEL: 통계 모델의 추정치
  interpretation_note: string; // INTERPRETATION: 연구자 가설 및 해석
  interview_questions: string; // 인터뷰 질문
  interview_evidence: string;  // 실제 선수 인터뷰 / 근거 자료
}

export interface FilterOptions {
  games: Array<Record<string, any>>;
  pitchers: Array<{ pitcher_id: string; pitcher_name: string; fielding_team: string; pitcher_throws: string; ks_pitches: number }>;
  batters: Array<{ batter_id: string; batter_name: string; batting_team: string; batter_bats: string; ks_pitches: number }>;
  catchers: Array<{ catcher_id: string; catcher_name: string; fielding_team: string; ks_pitches: number }>;
  pitch_types: string[];
  counts: string[];
  pitch_results: string[];
  pa_outcomes: string[];
  innings: number[];
}

interface LabContextValue {
  menu: MenuId;
  setMenu: (m: MenuId) => void;
  filters: GlobalFilters;
  updateFilters: (patch: Partial<GlobalFilters>) => void;
  resetFilters: () => void;
  jumpToDataWithFilter: (patch: Partial<GlobalFilters>) => void;
  jumpToGamePitch: (seriesGame: number, paId?: string, rawRecordId?: string) => void;
  jumpToPerspective: (rawRecordId: string) => void;
  perspectivePitchId: string | null;
  setPerspectivePitchId: (id: string | null) => void;
  focusTarget: { seriesGame?: number; paId?: string; rawRecordId?: string } | null;
  clearFocusTarget: () => void;
  savedCases: SavedCaseEntry[];
  saveCaseEntry: (entry: SavedCaseEntry) => void;
  removeCaseEntry: (id: string) => void;
  options: FilterOptions | null;
  darkMode: boolean;
  toggleDarkMode: () => void;
  largeFont: boolean;
  toggleLargeFont: () => void;
  activeFilterCount: number;
}

const CASEBOOK_STORAGE_KEY = "intuition_lab_casebook_v2";
const LabContext = createContext<LabContextValue | null>(null);

export const LabProvider: React.FC<{ children: React.ReactNode; archiveMenu?:MenuId }> = ({ children,archiveMenu }) => {
  const [menu, setMenuState] = useState<MenuId>(() => {
    const qs = new URLSearchParams(window.location.search);
    if(archiveMenu) return archiveMenu;
    const m = qs.get("tab") as MenuId | null;
    const valid: MenuId[] = [
      "decision", "strategy", "summary", "overview", "game", "sequence", "pitcher", "batter", "catcher",
      "model", "data", "perspective", "experiment", "casebook", "duel",
    ];
    return m && valid.includes(m) ? m : "decision";
  });

  const [filters, setFilters] = useState<GlobalFilters>(() =>
    queryParamsToFilters(new URLSearchParams(window.location.search))
  );

  const [perspectivePitchId, setPerspectivePitchId] = useState<string | null>(() => {
    const qs = new URLSearchParams(window.location.search);
    return qs.get("pitch") || null;
  });

  const [savedCases, setSavedCases] = useState<SavedCaseEntry[]>(() => {
    try {
      const raw = localStorage.getItem(CASEBOOK_STORAGE_KEY);
      return raw ? JSON.parse(raw) : [];
    } catch {
      return [];
    }
  });

  const [options, setOptions] = useState<FilterOptions | null>(null);
  const [focusTarget, setFocusTarget] = useState<{ seriesGame?: number; paId?: string; rawRecordId?: string } | null>(null);
  const [darkMode, setDarkMode] = useState<boolean>(() => {
    try { return localStorage.getItem("intuition_lab_theme") === "dark"; } catch { return false; }
  });
  const [largeFont, setLargeFont] = useState<boolean>(() => {
    try {
      return localStorage.getItem("intuition_lab_large_font") === "1";
    } catch {
      return false;
    }
  });

  useEffect(() => {
    document.documentElement.classList.toggle("dark", darkMode);
    try { localStorage.setItem("intuition_lab_theme", darkMode ? "dark" : "light"); } catch { /* session only */ }
  }, [darkMode]);

  useEffect(() => {
    document.documentElement.classList.toggle("font-lg", largeFont);
    try {
      localStorage.setItem("intuition_lab_large_font", largeFont ? "1" : "0");
    } catch {
      // ignore
    }
  }, [largeFont]);

  useEffect(() => {
    apiGet<FilterOptions>("/api/filters/options").then(setOptions).catch(console.error);
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem(CASEBOOK_STORAGE_KEY, JSON.stringify(savedCases));
    } catch {
      // ignore storage quota
    }
  }, [savedCases]);

  useEffect(() => {
    const extra: Record<string, string | undefined> = archiveMenu ? {tab:"method",archive:menu} : {tab:menu};
    if (menu === "perspective" && perspectivePitchId) extra.pitch = perspectivePitchId;
    const qs = filtersToQueryParams(filters, extra);
    const nextUrl = `${window.location.pathname}?${qs.toString()}`;
    window.history.replaceState(null, "", nextUrl);
  }, [filters, menu, perspectivePitchId]);

  const setMenu = useCallback((m: MenuId) => setMenuState(m), []);
  const updateFilters = useCallback((patch: Partial<GlobalFilters>) => setFilters((prev) => ({ ...prev, ...patch })), []);
  const resetFilters = useCallback(() => setFilters(DEFAULT_FILTERS), []);

  const jumpToDataWithFilter = useCallback((patch: Partial<GlobalFilters>) => {
    setFilters((prev) => ({ ...prev, ...patch }));
    setMenuState("data");
  }, []);

  const jumpToGamePitch = useCallback((seriesGame: number, paId?: string, rawRecordId?: string) => {
    setFocusTarget({ seriesGame, paId, rawRecordId });
    setMenuState("game");
  }, []);

  const jumpToPerspective = useCallback((rawRecordId: string) => {
    setPerspectivePitchId(rawRecordId);
    setMenuState("perspective");
  }, []);

  const saveCaseEntry = useCallback((entry: SavedCaseEntry) => {
    setSavedCases((prev) => {
      const idx = prev.findIndex((x) => x.id === entry.id);
      if (idx >= 0) {
        const next = [...prev];
        next[idx] = entry;
        return next;
      }
      return [entry, ...prev];
    });
  }, []);

  const removeCaseEntry = useCallback((id: string) => {
    setSavedCases((prev) => prev.filter((x) => x.id !== id));
  }, []);

  const clearFocusTarget = useCallback(() => setFocusTarget(null), []);
  const toggleDarkMode = useCallback(() => setDarkMode((d) => !d), []);
  const toggleLargeFont = useCallback(() => setLargeFont((v) => !v), []);

  const activeFilterCount = Object.entries(filters).reduce((acc, [k, v]) => {
    if (k === "dataset" && v === "KS2026") return acc;
    if (k === "model_key" && v === "c") return acc;
    if (Array.isArray(v)) return acc + (v.length > 0 ? 1 : 0);
    return acc + (v !== "" && v !== null && v !== undefined ? 1 : 0);
  }, 0);

  return (
    <LabContext.Provider
      value={{
        menu,
        setMenu,
        filters,
        updateFilters,
        resetFilters,
        jumpToDataWithFilter,
        jumpToGamePitch,
        jumpToPerspective,
        perspectivePitchId,
        setPerspectivePitchId,
        focusTarget,
        clearFocusTarget,
        savedCases,
        saveCaseEntry,
        removeCaseEntry,
        options,
        darkMode,
        toggleDarkMode,
        largeFont,
        toggleLargeFont,
        activeFilterCount,
      }}
    >
      {children}
    </LabContext.Provider>
  );
};

export function useLab() {
  const ctx = useContext(LabContext);
  if (!ctx) throw new Error("useLab must be used inside LabProvider");
  return ctx;
}
