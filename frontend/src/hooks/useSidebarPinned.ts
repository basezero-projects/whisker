import { useCallback, useEffect, useState } from "react";

const STORAGE_KEY = "whisker:sidebar-pinned";

export function useSidebarPinned() {
  const [pinned, setPinnedState] = useState<boolean>(() => {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw === null) return true;
    return raw === "1";
  });

  useEffect(() => {
    localStorage.setItem(STORAGE_KEY, pinned ? "1" : "0");
  }, [pinned]);

  const toggle = useCallback(() => setPinnedState((p) => !p), []);

  return { pinned, setPinned: setPinnedState, toggle };
}
