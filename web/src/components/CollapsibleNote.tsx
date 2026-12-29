import React, { useState } from "react";
import { ChevronDown, ChevronRight, Info } from "lucide-react";

interface CollapsibleNoteProps {
  title?: string;
  children: React.ReactNode;
  defaultOpen?: boolean;
  className?: string;
}

export const CollapsibleNote: React.FC<CollapsibleNoteProps> = ({
  title = "해석 기준 · 유의사항 보기",
  children,
  defaultOpen = false,
  className = "",
}) => {
  const [open, setOpen] = useState(defaultOpen);

  return (
    <div className={`rounded-lg border border-slate-200/80 dark:border-slate-700/70 bg-slate-50/70 dark:bg-[#161f30]/70 ${className}`}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full px-3.5 py-2 flex items-center justify-between gap-2 text-left text-sm text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white transition"
      >
        <span className="flex items-center gap-2 font-medium">
          <Info className="w-4 h-4 text-slate-400 shrink-0" />
          <span>{title}</span>
        </span>
        {open ? (
          <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" />
        ) : (
          <ChevronRight className="w-4 h-4 text-slate-400 shrink-0" />
        )}
      </button>
      {open && (
        <div className="px-4 pb-3.5 pt-1 text-sm text-slate-600 dark:text-slate-300 leading-relaxed border-t border-slate-200/70 dark:border-slate-700/60 space-y-1.5">
          {children}
        </div>
      )}
    </div>
  );
};
