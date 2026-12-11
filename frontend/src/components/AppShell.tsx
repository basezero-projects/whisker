import { useCallback, useEffect, useRef } from "react";
import { cn } from "@/lib/utils";

interface Props {
  header: React.ReactNode;
  sidebar: React.ReactNode;
  detail: React.ReactNode;
  urlBar: React.ReactNode;
  narrow: boolean;
  medium: boolean;
  sidebarPinned: boolean;
  sidebarWidth: number;
  onSidebarWidthChange: (width: number) => void;
  onSidebarWidthCommit: (width: number) => void;
  onSidebarWidthReset: () => void;
  minWidth: number;
  maxWidth: number;
}

export function AppShell({
  header,
  sidebar,
  detail,
  urlBar,
  narrow,
  medium,
  sidebarPinned,
  sidebarWidth,
  onSidebarWidthChange,
  onSidebarWidthCommit,
  onSidebarWidthReset,
  minWidth,
  maxWidth,
}: Props) {
  const draggingRef = useRef(false);
  const startXRef = useRef(0);
  const startWidthRef = useRef(0);

  const onPointerMove = useCallback(
    (e: PointerEvent) => {
      if (!draggingRef.current) return;
      const dx = e.clientX - startXRef.current;
      const next = Math.min(maxWidth, Math.max(minWidth, startWidthRef.current + dx));
      onSidebarWidthChange(next);
    },
    [onSidebarWidthChange, minWidth, maxWidth]
  );

  const onPointerUp = useCallback(
    (e: PointerEvent) => {
      if (!draggingRef.current) return;
      draggingRef.current = false;
      const dx = e.clientX - startXRef.current;
      const next = Math.min(maxWidth, Math.max(minWidth, startWidthRef.current + dx));
      onSidebarWidthCommit(next);
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
    },
    [onSidebarWidthCommit, minWidth, maxWidth]
  );

  const onPointerCancel = useCallback(() => {
    if (!draggingRef.current) return;
    draggingRef.current = false;
    document.body.style.cursor = "";
    document.body.style.userSelect = "";
  }, []);

  useEffect(() => {
    window.addEventListener("pointermove", onPointerMove);
    window.addEventListener("pointerup", onPointerUp);
    window.addEventListener("pointercancel", onPointerCancel);
    return () => {
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerup", onPointerUp);
      window.removeEventListener("pointercancel", onPointerCancel);
      if (draggingRef.current) {
        draggingRef.current = false;
        document.body.style.cursor = "";
        document.body.style.userSelect = "";
      }
    };
  }, [onPointerMove, onPointerUp, onPointerCancel]);

  const onHandlePointerDown = (e: React.PointerEvent) => {
    e.preventDefault();
    draggingRef.current = true;
    startXRef.current = e.clientX;
    startWidthRef.current = sidebarWidth;
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
  };

  const showInlineSidebar = !narrow && sidebarPinned;
  const gridTemplate = !showInlineSidebar
    ? "1fr"
    : medium
    ? "240px 1fr"
    : `${sidebarWidth}px 1fr`;

  return (
    <div className="h-full flex flex-col bg-bg-base text-fg">
      {header}
      {urlBar && <div className="px-6 py-3 border-b border-border-hairline">{urlBar}</div>}
      <div
        className="flex-1 min-h-0 grid gap-3 p-3"
        style={{ gridTemplateColumns: gridTemplate }}
      >
        {showInlineSidebar && (
          <div className="relative min-h-0">
            {sidebar}
            {!medium && (
              <div
                onPointerDown={onHandlePointerDown}
                onDoubleClick={onSidebarWidthReset}
                className={cn(
                  "absolute top-0 right-[-2px] w-1 h-full cursor-col-resize",
                  "hover:bg-border-strong transition-colors"
                )}
                role="separator"
                aria-label="Resize sidebar"
              />
            )}
          </div>
        )}
        <div className="flex flex-col min-h-0">{detail}</div>
      </div>
    </div>
  );
}
