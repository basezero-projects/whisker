import { useEffect } from "react";
import { postDesktopMessage } from "@/lib/desktopHost";

export function useWindowTitle(title: string | null): void {
  useEffect(() => {
    const full = title ? `Whisker Studio · ${title}` : "Whisker Studio";
    document.title = full;
    postDesktopMessage({ kind: "window", action: "set-title", title: full });
  }, [title]);
}
