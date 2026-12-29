import React from "react";
import {
  Activity, BarChart3, Bookmark, BrainCircuit, Crosshair, Database,
  Eye, FileText, FlaskConical, GitBranch, ListChecks, Menu, Network, Moon,
  PanelLeftClose, PanelLeftOpen, Shield, Sun, Swords, User, X,
  type LucideIcon,
} from "lucide-react";
import { type MenuId, useLab } from "../context/FilterContext";

type Entry = { id: MenuId; label: string; icon: LucideIcon; english?: string };
const NAV_GROUPS: { group: string; items: Entry[] }[] = [
  {
    group: "볼배합 연구",
    items: [
      { id: "decision", label: "추천 검증", icon: ListChecks, english: "DECISION" },
      { id: "strategy", label: "볼배합 전략", icon: Network, english: "STRATEGY LAB" },
      { id: "perspective", label: "세 가지 관점", icon: Eye, english: "PERSPECTIVE" },
      { id: "experiment", label: "데이터와 직관", icon: FlaskConical, english: "EXPERIMENT" },
      { id: "duel", label: "타자와의 대결", icon: Swords, english: "DUEL" },
      { id: "casebook", label: "사례 보관함", icon: Bookmark, english: "CASEBOOK" },
    ],
  },
  {
    group: "경기와 선수",
    items: [
      { id: "overview", label: "연구 현황", icon: BarChart3 },
      { id: "game", label: "경기별 투구", icon: Crosshair },
      { id: "sequence", label: "볼배합 패턴", icon: GitBranch },
      { id: "pitcher", label: "투수 분석", icon: Activity },
      { id: "batter", label: "타자 분석", icon: User },
      { id: "catcher", label: "포수 분석", icon: Shield },
    ],
  },
  {
    group: "자료실",
    items: [
      { id: "model", label: "모델 검증", icon: BrainCircuit },
      { id: "data", label: "원천 데이터", icon: Database },
      { id: "summary", label: "연구 요약", icon: FileText, english: "SUMMARY" },
    ],
  },
];

const Brand = ({ compact = false }: { compact?: boolean }) => (
  <div className="flex items-center gap-2 whitespace-nowrap">
    <svg viewBox="0 0 40 40" className="h-9 w-9 shrink-0" aria-hidden="true">
      <circle cx="20" cy="20" r="19" fill="#2458ed" />
      <g transform="rotate(32 20 20)" fill="none" stroke="white" strokeLinecap="round">
        {[0, 180].map(angle => (
          <g key={angle} transform={`rotate(${angle} 20 20)`}>
            <path d="M7.1 6.1 Q22 20 7.1 33.9" strokeWidth="1.65" />
            <path d="m8.4 10.9 3.8-2.3m-.4 6.7 4.1-1.5m-3.4 6.5 4.2-.6m-5 5.2 4.1.8m-7.5 3.6 3.8 1.8" strokeWidth="1.5" />
          </g>
        ))}
      </g>
    </svg>
    <span className={compact ? "sr-only" : "text-[1.07rem] font-black italic leading-none tracking-[-0.055em]"}>
      INTUITION <span className="text-[#2458ed] dark:text-[#91b1ff]">LAB</span>
    </span>
  </div>
);

const button = "inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl transition-colors hover:bg-slate-200/60 dark:hover:bg-slate-700 focus-visible:outline-[#2458ed]";
const surface = "bg-[#fcfdff] text-[#132443] border-slate-200 dark:bg-[#131b2b] dark:text-slate-100 dark:border-[#29374e]";
type Props = { collapsed: boolean; onCollapse: () => void };

export const Sidebar: React.FC<Props> = ({ collapsed, onCollapse }) => {
  const { menu, setMenu, darkMode, toggleDarkMode, largeFont, toggleLargeFont, savedCases } = useLab();
  const drawer = React.useRef<HTMLDialogElement>(null);
  React.useEffect(() => {
    const desktop = window.matchMedia("(min-width: 1024px)");
    const close = () => drawer.current?.close();
    desktop.addEventListener("change", close);
    return () => desktop.removeEventListener("change", close);
  }, []);
  React.useEffect(() => { drawer.current?.close(); }, [menu]);

  const navigation = (compact: boolean) => (
    <nav aria-label="연구 메뉴" className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-3 pb-4">
      {NAV_GROUPS.map(({ group, items }, index) => (
        <section key={group} className={index ? "mt-4" : ""}>
          <h2 className={compact ? "sr-only" : "px-3 pb-1.5 text-xs font-bold tracking-wide text-slate-500 dark:text-slate-400"}>{group}</h2>
          {compact && index > 0 && <div className="mx-2 mb-3 h-px bg-slate-200 dark:bg-slate-700" />}
          {items.map(({ id, label, icon: Icon, english }) => {
            const active = menu === id;
            const count = id === "casebook" && savedCases.length;
            return (
              <button
                key={id}
                aria-current={active ? "page" : undefined}
                aria-label={`${label}${english ? " " + english : ""}${count ? " " + count + "건" : ""}`}
                onClick={() => { drawer.current?.close(); setMenu(id); }}
                className={`group my-0.5 flex w-full items-center rounded-[0.7rem] focus-visible:outline-offset-1 focus-visible:outline-[#2458ed] ${compact ? "h-11 justify-center" : "min-h-11 gap-2.5 px-3 lg:min-h-[2.375rem]"} ${active
                  ? "bg-[#2458ed] text-white shadow-sm"
                  : "hover:bg-[#eaf0ff] hover:text-[#164bda] dark:hover:bg-[#223354] dark:hover:text-white"}`}
              >
                <Icon size={18} strokeWidth={active ? 2.25 : 1.8} aria-hidden="true" className={active ? "" : "opacity-75"} />
                {compact ? (
                  <span aria-hidden="true" className="fixed left-[4.5rem] z-50 hidden whitespace-nowrap rounded-lg bg-[#132443] px-3 py-2 text-sm font-semibold text-white shadow-lg group-hover:block group-focus-visible:block dark:bg-[#334662]">
                    {label}
                  </span>
                ) : (
                  <>
                    <span className={`whitespace-nowrap text-[0.94rem] tracking-tight ${active ? "font-bold" : "font-semibold"}`}>{label}</span>
                    {count ? (
                      <span className="ml-auto rounded-full bg-slate-200 px-2 text-xs font-bold tabular-nums text-[#132443]">{count}</span>
                    ) : english && (
                      <span className={`ml-auto text-[0.625rem] font-semibold tracking-wide ${active ? "text-white" : "text-slate-500 dark:text-slate-400"}`}>{english}</span>
                    )}
                  </>
                )}
              </button>
            );
          })}
        </section>
      ))}
    </nav>
  );

  const tools = (compact: boolean) => (
    <div className={`flex shrink-0 items-center border-t border-slate-200 px-3 py-2 dark:border-[#29374e] ${compact ? "flex-col gap-1" : "gap-1.5"}`}>
      {!compact && <span className="mr-auto pl-2 text-xs font-bold text-slate-500 dark:text-slate-400">databrew · v7.0</span>}
      <button aria-pressed={largeFont} title={largeFont ? "기본 글자 16px" : "큰 글자 18px"} onClick={toggleLargeFont}
        className={`${button} text-sm font-bold ${largeFont ? "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-200" : ""}`}>
        {largeFont ? "가-" : "가+"}
      </button>
      <button aria-label={darkMode ? "라이트 모드" : "다크 모드"} onClick={toggleDarkMode} className={button}>
        {darkMode ? <Sun size={18} /> : <Moon size={18} />}
      </button>
    </div>
  );

  return (
    <>
      <aside className={`${surface} sticky top-0 z-30 hidden h-dvh shrink-0 flex-col border-r lg:flex ${collapsed ? "w-[4.25rem]" : "w-[16.5rem]"}`}>
        <div className={`flex shrink-0 items-center gap-2 py-5 ${collapsed ? "flex-col" : "justify-between pl-5 pr-3"}`}>
          <Brand compact={collapsed} />
          <button className={button} aria-label={collapsed ? "메뉴 펼치기" : "메뉴 접기"} aria-expanded={!collapsed} onClick={onCollapse}>
            {collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
          </button>
        </div>
        {navigation(collapsed)}
        {tools(collapsed)}
      </aside>
      <header className={`${surface} flex items-center justify-between border-b px-4 py-2 lg:hidden`}>
        <Brand />
        <button className={button} aria-haspopup="dialog" aria-label="메뉴 열기" onClick={() => drawer.current?.showModal()}>
          <Menu size={22} />
        </button>
      </header>
      <dialog ref={drawer} aria-label="메뉴" onClick={e => { if (e.target === e.currentTarget) drawer.current?.close(); }}
        className={`${surface} m-0 ml-auto h-dvh max-h-none w-[19rem] max-w-[94vw] border-l p-0 shadow-xl backdrop:bg-slate-950/45`}>
        <div className="flex h-full flex-col">
          <div className="flex shrink-0 items-center justify-between px-4 py-4">
            <Brand />
            <button className={button} aria-label="메뉴 닫기" onClick={() => drawer.current?.close()}><X size={21} /></button>
          </div>
          {navigation(false)}
          {tools(false)}
        </div>
      </dialog>
    </>
  );
};
