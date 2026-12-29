import React, { createContext, useContext, useEffect, useState, useCallback } from "react";
import {
  GlobalFilters,
  DEFAULT_FILTERS,
  filtersToQueryParams,
  queryParamsToFilters,
  apiGet,
} from "../api/client";

export type MenuId =
  | "overview"
  | "game"
  | "sequence"
  | "pitcher"
  | "batter"
  | "catcher"
  | "model"
  | "data";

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
  focusTarget: { seriesGame?: number; paId?: string; rawRecordId?: string } | null;
  clearFocusTarget: () => void;
  options: FilterOptions | null;
  darkMode: boolean;
  toggleDarkMode: () => void;
  activeFilterCount: number;
}

const LabContext = createContext<LabContextValue | null>(null);

export const LabProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [menu, setMenuState] = useState<MenuId>(() => {
    const qs = new URLSearchParams(window.location.search);
    const m = qs.get("tab") as MenuId | null;
    const valid: MenuId[] = ["overview", "game", "sequence", "pitcher", "batter", "catcher", "model", "data"];
    return m && valid.includes(m) ? m : "overview";
  });

  const [filters, setFilters] = useState<GlobalFilters>(() =>
    queryParamsToFilters(new URLSearchParams(window.location.search))
  );

  const [options, setOptions] = useState<FilterOptions | null>(null);
  const [focusTarget, setFocusTarget] = useState<{ seriesGame?: number; paId?: string; rawRecordId?: string } | null>(null);
  const [darkMode, setDarkMode] = useState<boolean>(true);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", darkMode);
  }, [darkMode]);

  useEffect(() => {
    apiGet<FilterOptions>("/api/filters/options").then(setOptions).catch(console.error);
  }, []);

  // Synchronize URL query parameters for full analysis reproducibility
  useEffect(() => {
    const qs = filtersToQueryParams(filters, { tab: menu });
    const nextUrl = `${window.location.pathname}?${qs.toString()}`;
    window.history.replaceState(null, "", nextUrl);
  }, [filters, menu]);

  const setMenu = useCallback((m: MenuId) => setMenuState(m), []);

  const updateFilters = useCallback((patch: Partial<GlobalFilters>) => {
    setFilters((prev) => ({ ...prev, ...patch }));
  }, []);

  const resetFilters = useCallback(() => {
    setFilters(DEFAULT_FILTERS);
  }, []);

  const jumpToDataWithFilter = useCallback((patch: Partial<GlobalFilters>) => {
    setFilters((prev) => ({ ...prev, ...patch }));
    setMenuState("data");
  }, []);

  const jumpToGamePitch = useCallback((seriesGame: number, paId?: string, rawRecordId?: string) => {
    setFocusTarget({ seriesGame, paId, rawRecordId });
    setMenuState("game");
  }, []);

  const clearFocusTarget = useCallback(() => setFocusTarget(null), []);
  const toggleDarkMode = useCallback(() => setDarkMode((d) => !d), []);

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
        focusTarget,
        clearFocusTarget,
        options,
        darkMode,
        toggleDarkMode,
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
