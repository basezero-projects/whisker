import { useCallback, useEffect, useState } from "react";

const STORAGE_KEY = "transcribe:sidebar-w";
const DEFAULT_WIDTH = 280;
const MIN_WIDTH = 200;
const MAX_WIDTH = 480;

function clamp(v: number): number {
  return Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, v));
}

export function useSidebarWidth() {
  const [width, setWidthState] = useState<number>(() => {
    const raw = localStorage.getItem(STORAGE_KEY);
    const n = raw ? parseInt(raw, 10) : DEFAULT_WIDTH;
    return Number.isFinite(n) ? clamp(n) : DEFAULT_WIDTH;
  });

  useEffect(() => {
    document.documentElement.style.setProperty("--sidebar-w", `${width}px`);
  }, [width]);

  const setWidth = useCallback((next: number) => {
    setWidthState(clamp(next));
  }, []);

  const persist = useCallback((next: number) => {
    const c = clamp(next);
    setWidthState(c);
    localStorage.setItem(STORAGE_KEY, String(c));
  }, []);

  const reset = useCallback(() => {
    setWidthState(DEFAULT_WIDTH);
    localStorage.setItem(STORAGE_KEY, String(DEFAULT_WIDTH));
  }, []);

  return { width, setWidth, persist, reset, min: MIN_WIDTH, max: MAX_WIDTH };
}
