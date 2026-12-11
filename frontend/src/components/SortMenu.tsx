import { useEffect, useRef, useState } from "react";
import { ArrowUpDown, Check } from "lucide-react";

export type SortKey =
  | "date-desc"
  | "date-asc"
  | "duration-desc"
  | "duration-asc"
  | "title-asc"
  | "title-desc";

const OPTIONS: Array<{ value: SortKey; label: string; short: string }> = [
  { value: "date-desc", label: "Newest first", short: "Newest" },
  { value: "date-asc", label: "Oldest first", short: "Oldest" },
  { value: "duration-desc", label: "Duration (longest)", short: "Longest" },
  { value: "duration-asc", label: "Duration (shortest)", short: "Shortest" },
  { value: "title-asc", label: "Title A–Z", short: "A–Z" },
  { value: "title-desc", label: "Title Z–A", short: "Z–A" },
];

interface Props {
  value: SortKey;
  onChange: (k: SortKey) => void;
}

export function SortMenu({ value, onChange }: Props) {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener("mousedown", onDown);
    return () => window.removeEventListener("mousedown", onDown);
  }, [open]);

  const current = OPTIONS.find((o) => o.value === value) ?? OPTIONS[0];

  return (
    <div ref={wrapRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="inline-flex items-center gap-1.5 h-6 px-2 rounded-full border border-border-hairline bg-bg-elevated-2 text-[11px] text-fg-muted hover:text-fg hover:border-border-strong transition-colors"
        aria-label="Sort history"
        title="Sort history"
      >
        <ArrowUpDown className="w-3 h-3" />
        <span>Sort: {current.short}</span>
      </button>

      {open && (
        <div className="absolute left-0 top-[calc(100%+4px)] z-30 w-[180px] rounded-md border border-border-strong bg-bg-elevated shadow-lg py-1">
          <div className="px-3 py-1 text-[10px] text-fg-subtle uppercase tracking-wider">
            Sort by
          </div>
          {OPTIONS.map((o) => {
            const active = o.value === value;
            return (
              <button
                key={o.value}
                type="button"
                onClick={() => {
                  onChange(o.value);
                  setOpen(false);
                }}
                className={`w-full text-left px-3 py-1.5 text-[12px] text-fg hover:bg-bg-elevated-2 flex items-center justify-between gap-2 ${
                  active ? "bg-[var(--surface-active,rgba(255,255,255,0.06))]" : ""
                }`}
              >
                <span>{o.label}</span>
                {active && <Check className="w-3 h-3 text-fg-muted" />}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
