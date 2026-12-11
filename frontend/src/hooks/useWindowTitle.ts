import { useEffect } from "react";

export function useWindowTitle(title: string | null): void {
  useEffect(() => {
    const full = title ? `Whisker Studio · ${title}` : "Whisker Studio";
    document.title = full;

    // Sync Tauri native window title when available.
    const tauriWindow = (window as any).__TAURI__?.window;
    if (tauriWindow?.getCurrentWindow) {
      try {
        tauriWindow.getCurrentWindow().setTitle(full);
      } catch {
        // ignore — browser dev server
      }
    }
  }, [title]);
}
