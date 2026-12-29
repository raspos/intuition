import React, { useRef, useState } from "react";
import { Download, Info, Maximize2, X } from "lucide-react";

interface ChartCardProps {
  title: string;
  subtitle?: string;
  rightSlot?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  filename?: string;
}

export const ChartCard: React.FC<ChartCardProps> = ({
  title,
  subtitle,
  rightSlot,
  children,
  className = "",
  filename = "intuition_chart",
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [showNote, setShowNote] = useState(false);

  const handleSavePng = () => {
    const svg = containerRef.current?.querySelector("svg");
    if (!svg) return;
    // An SVG loaded as an image has no access to the page's theme or font rules.
    const dark = document.documentElement.classList.contains("dark");
    const copy = svg.cloneNode(true) as SVGSVGElement;
    const selector = 'text, .recharts-errorBar line, [stroke^="var("]';
    const originals = svg.querySelectorAll(selector);
    copy.querySelectorAll<SVGElement>(selector).forEach((node, i) => {
      const visual = getComputedStyle(originals[i]);
      node.style.fill = visual.fill;
      node.style.stroke = visual.stroke;
      node.style.fontFamily = visual.fontFamily;
      node.style.fontSize = visual.fontSize;
      node.style.fontWeight = visual.fontWeight;
    });
    const svgStr = new XMLSerializer().serializeToString(copy);
    const svgBlob = new Blob([svgStr], { type: "image/svg+xml;charset=utf-8" });
    const url = URL.createObjectURL(svgBlob);
    const img = new Image();
    img.onload = () => {
      const rect = svg.getBoundingClientRect();
      const scale = 2;
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(400, rect.width) * scale;
      canvas.height = Math.max(260, rect.height) * scale;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.fillStyle = dark ? "#161f30" : "#ffffff";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.scale(scale, scale);
      ctx.drawImage(img, 0, 0, rect.width, rect.height);
      URL.revokeObjectURL(url);
      const a = document.createElement("a");
      a.download = `${filename}.png`;
      a.href = canvas.toDataURL("image/png");
      a.click();
    };
    img.src = url;
  };

  return (
    <>
      <div
        className={`bg-white dark:bg-[#161f30] border border-slate-200 dark:border-[#27354d] rounded-xl flex flex-col ${className}`}
      >
        <div className="px-4 py-3 border-b border-slate-100 dark:border-[#233148] flex items-center justify-between gap-2">
          <div className="min-w-0 flex items-center gap-2">
            <h3 className="text-base font-bold tracking-tight text-slate-900 dark:text-slate-100 truncate">
              {title}
            </h3>
            {subtitle && (
              <button
                type="button"
                onClick={() => setShowNote((v) => !v)}
                title={showNote ? "설명 접기" : "설명 보기"}
                className={`p-1 rounded-md shrink-0 transition ${
                  showNote
                    ? "bg-sky-500/20 text-sky-400"
                    : "text-slate-400 hover:text-sky-400 hover:bg-slate-100 dark:hover:bg-slate-800"
                }`}
              >
                <Info className="w-4 h-4" />
              </button>
            )}
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            {rightSlot}
            <button
              onClick={handleSavePng}
              title="차트 이미지(PNG) 저장"
              className="p-1.5 rounded text-slate-400 hover:text-sky-400 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              <Download className="w-4 h-4" />
            </button>
            <button
              onClick={() => setExpanded(true)}
              title="차트 확대"
              className="p-1.5 rounded text-slate-400 hover:text-sky-400 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              <Maximize2 className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Collapsible subtitle explanation — hidden by default */}
        {subtitle && showNote && (
          <div className="px-4 py-2 bg-slate-50 dark:bg-[#1c273b] border-b border-slate-100 dark:border-[#233148] text-sm text-slate-600 dark:text-slate-300 leading-relaxed">
            {subtitle}
          </div>
        )}

        <div ref={containerRef} className="p-4 flex-1 min-h-0">
          {children}
        </div>
      </div>

      {expanded && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setExpanded(false)}
        >
          <div
            className="bg-white dark:bg-[#161f30] border border-slate-200 dark:border-slate-700 rounded-xl w-full max-w-5xl max-h-[88vh] flex flex-col overflow-hidden shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-3.5 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold text-slate-900 dark:text-white">{title}</h3>
                {subtitle && <p className="text-sm text-slate-500 dark:text-slate-300 mt-0.5">{subtitle}</p>}
              </div>
              <button
                onClick={() => setExpanded(false)}
                className="p-1.5 rounded hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-400"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="p-5 overflow-auto flex-1 min-h-[460px]">{children}</div>
          </div>
        </div>
      )}
    </>
  );
};
