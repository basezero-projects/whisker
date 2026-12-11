import { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";
import { fmtTime } from "@/lib/format";
import type { Phase } from "@/lib/types";

const STEPS: Array<{ phase: Phase; label: string }> = [
  { phase: "downloading", label: "Downloading audio" },
  { phase: "loading model", label: "Loading model" },
  { phase: "transcribing", label: "Transcribing" },
];

interface Props {
  phase: Phase;
}

export function PhaseIndicator({ phase }: Props) {
  const [elapsed, setElapsed] = useState(0);
  const phaseStartRef = useRef<number>(Date.now());
  const lastPhaseRef = useRef<Phase>(phase);

  useEffect(() => {
    if (phase !== lastPhaseRef.current) {
      phaseStartRef.current = Date.now();
      lastPhaseRef.current = phase;
      setElapsed(0);
    }
    const tick = () => setElapsed(Math.floor((Date.now() - phaseStartRef.current) / 1000));
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [phase]);

  const currentIndex = STEPS.findIndex((s) => s.phase === phase);
  const activeLabel = currentIndex >= 0 ? STEPS[currentIndex].label : "Waiting to start";

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between text-[13px]">
        <span className="text-fg">{activeLabel}…</span>
        <div className="flex items-center gap-3 text-fg-subtle">
          <div className="flex gap-1.5">
            {STEPS.map((_, i) => (
              <span
                key={i}
                className={cn(
                  "w-1.5 h-1.5 rounded-full transition-colors",
                  i < currentIndex && "bg-fg-muted",
                  i === currentIndex && "bg-fg animate-pulse",
                  i > currentIndex && "bg-border-hairline"
                )}
              />
            ))}
          </div>
          <span className="font-mono text-[12px]">{fmtTime(elapsed)}</span>
        </div>
      </div>
      <div className="relative h-1 rounded-full bg-bg-elevated-2 overflow-hidden">
        <div className="absolute inset-0 phase-shimmer" />
      </div>
    </div>
  );
}
