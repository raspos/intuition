import React from "react";
import {
  ListChecks,
  Swords,
  Activity,
  BarChart3,
  Bookmark,
  BrainCircuit,
  Crosshair,
  Database,
  Eye,
  FileText,
  FlaskConical,
  GitBranch,
  Moon,
  Shield,
  Sun,
  User,
} from "lucide-react";
import { MenuId, useLab } from "../context/FilterContext";

const NAV_GROUPS: Array<{
  group: string;
  items: Array<{ id: MenuId; num: string; label: string; sub: string; icon: React.ReactNode }>;
}> = [
  {
    group: "다중 관점 연구",
    items: [
      { id: "decision", num: "01", label: "DECISION", sub: "경기 제약과 추천 검증", icon: <ListChecks className="w-4 h-4" /> },
      { id: "perspective", num: "02", label: "PERSPECTIVE", sub: "투수·포수·타자 3관점", icon: <Eye className="w-4 h-4" /> },
      { id: "experiment", num: "03", label: "EXPERIMENT", sub: "DATA vs INTUITION", icon: <FlaskConical className="w-4 h-4" /> },
      { id: "duel", num: "03B", label: "DUEL", sub: "타자 관점 · 정보 대결", icon: <Swords className="w-4 h-4" /> },
      { id: "casebook", num: "04", label: "CASEBOOK", sub: "대표 사례 12선·보관함", icon: <Bookmark className="w-4 h-4" /> },
    ],
  },
  {
    group: "경기 · 현황",
    items: [
      { id: "overview", num: "05", label: "OVERVIEW", sub: "전체 연구 현황", icon: <BarChart3 className="w-4 h-4" /> },
      { id: "game", num: "06", label: "GAME", sub: "경기별 투구 탐색", icon: <Crosshair className="w-4 h-4" /> },
    ],
  },
  {
    group: "볼배합 · 선수",
    items: [
      { id: "sequence", num: "07", label: "SEQUENCE", sub: "볼배합 · 전환 행렬", icon: <GitBranch className="w-4 h-4" /> },
      { id: "pitcher", num: "08", label: "PITCHER", sub: "투수 분석", icon: <Activity className="w-4 h-4" /> },
      { id: "batter", num: "09", label: "BATTER", sub: "타자 분석", icon: <User className="w-4 h-4" /> },
      { id: "catcher", num: "10", label: "CATCHER", sub: "포수 지문·P1~P4", icon: <Shield className="w-4 h-4" /> },
    ],
  },
  {
    group: "모델 · 원천",
    items: [
      { id: "model", num: "11", label: "MODEL", sub: "720G·P1~P4 검증", icon: <BrainCircuit className="w-4 h-4" /> },
      { id: "data", num: "12", label: "DATA", sub: "원천 데이터 · CSV", icon: <Database className="w-4 h-4" /> },
    ],
  },
  {
    group: "연구 기록",
    items: [
      { id: "summary", num: "13", label: "SUMMARY", sub: "날짜별 연구 요약 게시판", icon: <FileText className="w-4 h-4" /> },
    ],
  },
];

export const Sidebar: React.FC = () => {
  const { menu, setMenu, darkMode, toggleDarkMode, largeFont, toggleLargeFont, savedCases } = useLab();

  return (
    <aside className="w-full lg:w-64 lg:fixed lg:inset-y-0 lg:left-0 z-30 flex flex-col bg-white dark:bg-[#131b2b] border-b lg:border-b-0 lg:border-r border-slate-200 dark:border-[#27354d]">
      <div className="px-4 py-3.5 border-b border-slate-200 dark:border-[#27354d] flex items-center justify-between gap-2">
        <div>
          <div className="flex items-center gap-1.5">
            <span className="text-xs font-mono font-bold tracking-wider uppercase text-sky-500">databrew</span>
            <span className="text-xs font-mono px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-300 font-bold">v6.0</span>
          </div>
          <div className="text-base font-black tracking-tight text-slate-900 dark:text-white leading-tight mt-0.5">
            INTUITION LAB
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            onClick={toggleLargeFont}
            title={largeFont ? "기본 글자 크기" : "큰 글자 크기"}
            className={`px-2 py-1 rounded-md border text-xs font-bold transition ${
              largeFont
                ? "bg-sky-600 border-sky-500 text-white"
                : "border-slate-200 dark:border-slate-600 text-slate-600 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800"
            }`}
          >
            {largeFont ? "가-" : "가+"}
          </button>
          <button
            onClick={toggleDarkMode}
            title={darkMode ? "라이트 모드" : "다크 모드"}
            className="p-1.5 rounded-md border border-slate-200 dark:border-slate-600 text-slate-600 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            {darkMode ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
          </button>
        </div>
      </div>

      <nav className="flex lg:flex-col overflow-x-auto lg:overflow-y-auto p-2.5 gap-2 lg:gap-2.5 flex-1">
        {NAV_GROUPS.map((g) => (
          <div key={g.group} className="flex lg:flex-col gap-0.5 shrink-0">
            <div className="hidden lg:block px-2.5 text-xs font-semibold tracking-wide text-slate-400 mb-0.5">
              {g.group}
            </div>
            {g.items.map((item) => {
              const active = menu === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => setMenu(item.id)}
                  className={`flex items-center gap-2.5 px-3 py-1.5 rounded-lg text-left transition whitespace-nowrap lg:whitespace-normal shrink-0 ${
                    active
                      ? "bg-sky-500/15 text-sky-600 dark:text-sky-300 border border-sky-500/35 font-semibold"
                      : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800/70 border border-transparent"
                  }`}
                >
                  <span className={active ? "text-sky-400" : "text-slate-400"}>{item.icon}</span>
                  <div className="leading-snug flex-1 min-w-0">
                    <div className="text-sm font-bold tracking-tight flex items-center justify-between gap-1">
                      <span>{item.num} {item.label}</span>
                      {item.id === "casebook" && savedCases.length > 0 && (
                        <span className="px-1.5 py-0.5 rounded-full bg-amber-500/20 text-amber-300 text-xs">
                          {savedCases.length}
                        </span>
                      )}
                    </div>
                    <div className="text-xs text-slate-500 dark:text-slate-400 hidden lg:block truncate">{item.sub}</div>
                  </div>
                </button>
              );
            })}
          </div>
        ))}
      </nav>

      <div className="hidden lg:block px-4 py-3 border-t border-slate-200 dark:border-[#27354d] text-xs text-slate-500 dark:text-slate-400 space-y-1 font-mono">
        <div className="flex justify-between">
          <span>KS 2026</span>
          <span className="text-slate-800 dark:text-slate-200 font-semibold">5G · 1,592P</span>
        </div>
        <div className="flex justify-between">
          <span>REG 2026</span>
          <span className="text-slate-800 dark:text-slate-200 font-semibold">720G · 221,538P</span>
        </div>
        <div className="flex justify-between">
          <span>MODEL</span>
          <span className="text-emerald-400 font-semibold">v6.0 · 720G</span>
        </div>
      </div>
    </aside>
  );
};
