import { useCallback, useEffect, useMemo, useState } from "react";

const STORAGE_KEY = "whisker:sidebar-pinned";

export function useSidebarPinned() {
  const [pinned, setPinnedState] = useState<boolean>(() => {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw === null) return true;
      return raw === "1";
    } catch {
      return true;
    }
  });

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, pinned ? "1" : "0");
    } catch {
      // ignore storage errors
    }
  }, [pinned]);

  const toggle = useCallback(() => setPinnedState((p) => !p), []);

  return useMemo(
    () => ({ pinned, setPinned: setPinnedState, toggle }),
    [pinned, toggle]
  );
}
