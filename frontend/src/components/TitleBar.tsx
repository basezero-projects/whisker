import { AudioLines, Download, LoaderCircle, PanelLeft, Minus, Square, X, HelpCircle, Settings } from "lucide-react";
import { QueueBadge } from "./QueueBadge";
import { TokenUsageBadge } from "./TokenUsageBadge";
import type { UpdaterHandle } from "@/hooks/useUpdater";
import { isMac, modKey } from "@/lib/platform";

// Avalonia host bridge. When hosted by Avalonia's NativeWebView, the runtime
// injects `invokeCSharpAction(body)` to post messages to WebMessageReceived on
// the .NET side for native window operations (drag, min/max/close). Outside
// Avalonia (plain browser), the bridge is null and the buttons no-op cleanly.
type AvaloniaHost = (body: string) => void;
const avalonia: AvaloniaHost | null = (() => {
  const fn = (window as unknown as { invokeCSharpAction?: AvaloniaHost })
    .invokeCSharpAction;
  return typeof fn === "function" ? fn : null;
})();
const postToHost = (action: string) => {
  avalonia?.(JSON.stringify({ kind: "window", action }));
};

interface Props {
  pendingCount: number;
  /** Omitted while the sidebar is hidden (Studio), so the button disappears. */
  onToggleSidebar?: () => void;
  onQueueClick?: () => void;
  onOpenHelp: () => void;
  onOpenSettings: () => void;
  onOpenStudio: () => void;
  studioActive?: boolean;
  updater?: UpdaterHandle;
}

export function TitleBar({
  pendingCount,
  onToggleSidebar,
  onQueueClick,
  onOpenHelp,
  onOpenSettings,
  onOpenStudio,
  studioActive,
  updater,
}: Props) {
  // Window-control routing to the Avalonia host via WebMessageReceived.
  // On macOS, the native title bar handles drag and window buttons.
  const startDrag = (e: React.MouseEvent) => {
    if (isMac) return;
    if ((e.target as HTMLElement).closest("button")) return;
    postToHost("drag");
  };

  const handleDoubleClick = (e: React.MouseEvent) => {
    if (isMac) return;
    if ((e.target as HTMLElement).closest("button")) return;
    postToHost("toggle-maximize");
  };

  const minimize = () => postToHost("minimize");
  const toggleMaximize = () => postToHost("toggle-maximize");
  const close = () => postToHost("close");

  const updateState = updater?.state;
  const showUpdateCta =
    Boolean(updater?.supported) &&
    Boolean(updateState?.availableVersion) &&
    (updateState?.status === "downloading" ||
      updateState?.status === "ready" ||
      updateState?.status === "installing");
  const updateBusy =
    updateState?.status === "installing" ||
    (updateState?.status === "downloading" && Boolean(updateState.installQueued));
  const updateLabel =
    updateState?.status === "installing"
      ? "Restarting..."
      : updateState?.status === "downloading" && updateState.installQueued
        ? updateState.progress > 0
          ? `Getting update ${updateState.progress}%...`
          : "Getting update..."
        : `Update now · v${updateState?.availableVersion ?? ""}`;

  return (
    <div
      onMouseDown={startDrag}
      onDoubleClick={handleDoubleClick}
      className="shrink-0 flex items-center h-8 select-none relative z-50 bg-bg-base border-b border-border-hairline"
    >
      {/* The two sides split the leftover width evenly, which keeps the logo centered
          on the window. When the right side needs more than half (narrow windows, the
          queue badge), it takes the room and the logo moves left instead of sitting on
          the Studio button. */}
      <div className="flex flex-1 items-center">
        {onToggleSidebar && (
          <button
            type="button"
            onClick={onToggleSidebar}
            className="titlebar-btn ml-1"
            aria-label="Toggle history"
            title={`Toggle history (${modKey}B)`}
          >
            <PanelLeft className="w-4 h-4" />
          </button>
        )}
      </div>

      <div className="flex shrink-0 items-center gap-2 px-2">
        <img
          src="/favicon.svg"
          alt="Whisker"
          className="w-5 h-5"
          draggable={false}
        />
        {pendingCount > 0 && (
          <QueueBadge count={pendingCount} onClick={onQueueClick} />
        )}
      </div>

      <div className="flex flex-1 items-center justify-end">
        <div className="flex items-center gap-2 pr-1">
          {showUpdateCta && updater && (
            <button
              type="button"
              onClick={updater.installNow}
              disabled={updateBusy}
              className="titlebar-btn h-6 w-auto gap-1.5 rounded-full border border-[#d4af37]/50 bg-[#d4af37]/15 px-2.5 text-[11px] font-medium text-[#f0d370] hover:bg-[#d4af37]/25 disabled:opacity-70"
              title="Install update and restart Whisker"
            >
              {updateBusy ? (
                <LoaderCircle className="h-3 w-3 animate-spin" />
              ) : (
                <Download className="h-3 w-3" />
              )}
              {updateLabel}
            </button>
          )}
          <button
            type="button"
            onClick={onOpenStudio}
            className={`titlebar-btn h-7 w-auto gap-1.5 px-2 text-[11px] ${
              studioActive ? "bg-[var(--surface-active)] text-fg" : ""
            }`}
            aria-pressed={studioActive}
            title="Open Studio"
          >
            <AudioLines className="h-3.5 w-3.5" />
            Studio
          </button>
          <TokenUsageBadge />
        </div>
        <div className="flex items-center">
          <button
            type="button"
            onClick={onOpenSettings}
            className="titlebar-btn"
            aria-label="Settings"
            title="Settings"
          >
            <Settings className="w-4 h-4" />
          </button>

          <button
            type="button"
            onClick={onOpenHelp}
            className="titlebar-btn"
            aria-label="Keyboard shortcuts"
            title="Keyboard shortcuts"
          >
            <HelpCircle className="w-4 h-4" />
          </button>

          {!isMac && (
            <>
              <button
                type="button"
                onClick={minimize}
                className="window-btn"
                aria-label="Minimize"
              >
                <Minus className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={toggleMaximize}
                className="window-btn"
                aria-label="Maximize"
              >
                <Square className="w-3 h-3" />
              </button>
              <button
                type="button"
                onClick={close}
                className="window-btn window-btn-close"
                aria-label="Close"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
