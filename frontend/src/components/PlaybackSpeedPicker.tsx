import { useEffect, useRef, useState } from "react";
import { Gauge } from "lucide-react";

const SPEEDS = [0.5, 0.75, 1, 1.25, 1.5, 1.75, 2, 2.5, 3];

interface Props {
  value: number;
  onChange: (v: number) => void;
}

export function PlaybackSpeedPicker({ value, onChange }: Props) {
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

  const fmt = (v: number) => (Number.isInteger(v) ? `${v}×` : `${v}×`);

  return (
    <div ref={wrapRef} className="relative text-[12px]">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex items-center gap-1.5 h-7 px-2 rounded-md border border-border-hairline hover:border-border-strong bg-bg-elevated text-fg tabular-nums"
        aria-label="Playback speed"
        title="Playback speed"
      >
        <Gauge className="w-3.5 h-3.5 text-fg-muted" />
        <span className="font-mono">{fmt(value)}</span>
      </button>

      {open && (
        <div className="absolute right-0 top-[calc(100%+4px)] z-50 w-[120px] rounded-md border border-border-strong bg-bg-elevated shadow-lg py-1">
          <div className="px-3 py-1 text-[11px] text-fg-muted uppercase tracking-wider">
            Speed
          </div>
          {SPEEDS.map((s) => {
            const active = Math.abs(s - value) < 1e-6;
            return (
              <button
                key={s}
                type="button"
                onClick={() => {
                  onChange(s);
                  setOpen(false);
                }}
                className={`w-full text-left px-3 py-1.5 font-mono tabular-nums text-fg hover:bg-bg-elevated-2 ${
                  active ? "bg-[var(--surface-active,rgba(255,255,255,0.06))]" : ""
                }`}
              >
                {fmt(s)}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
