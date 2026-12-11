import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

type Status = Awaited<ReturnType<typeof api.modelStatus>>;

/**
 * Shows a banner while the Whisper model is downloading or loading into VRAM,
 * so the user has visible feedback during the multi-minute first-run download
 * instead of a silent "Waiting to start..." state.
 *
 * Polls /api/model-status every 2s until state == "ready", then unmounts.
 * On the engine side, WHISKER_PRELOAD_MODEL=1 (set by the Tauri shell) causes
 * the model to start downloading the moment uvicorn boots, so this banner
 * usually appears within a second or two of app launch.
 */
export function ModelLoadBanner() {
  const [status, setStatus] = useState<Status | null>(null);
  const [reachedReady, setReachedReady] = useState(false);
  const [bootStartedAt] = useState(() => Date.now());
  // Forces a re-render every second so the "Engine starting… Xs elapsed"
  // fallback actually advances even when /api/model-status never responds
  // (e.g. engine wedged on GIL-holding GPU init). Without this, fetch()
  // hangs forever, setStatus never fires, React never re-renders, and the
  // banner stays in its initial null state with no visible feedback.
  const [, forceTick] = useState(0);

  useEffect(() => {
    let alive = true;
    let timer: number | null = null;
    let pollTimer: number | null = null;

    const tick = async () => {
      // Race the fetch against a 4s ceiling so a hung engine can't pin the
      // banner in a forever-pending state. AbortController would be cleaner
      // but the existing api.request() helper doesn't take a signal.
      try {
        const s = await Promise.race([
          api.modelStatus(),
          new Promise<never>((_, rej) =>
            setTimeout(() => rej(new Error("status-timeout")), 4000)
          ),
        ]);
        if (!alive) return;
        setStatus(s);
        if (s.state === "ready") {
          setReachedReady(true);
          return;
        }
      } catch {
        // engine wedged / still booting — keep polling, fallback covers it
      }
      pollTimer = window.setTimeout(tick, 2000);
    };
    tick();

    // 1 Hz heartbeat so the elapsed-time fallback advances visibly.
    timer = window.setInterval(() => forceTick((n) => n + 1), 1000);

    return () => {
      alive = false;
      if (pollTimer !== null) window.clearTimeout(pollTimer);
      if (timer !== null) window.clearInterval(timer);
    };
  }, []);

  // Once we've seen "ready" once, hide forever (don't flicker on settings change).
  if (reachedReady) return null;

  // Engine hasn't responded yet — show a "starting" pill so the user has
  // some feedback that something is happening between launch and first
  // /api/model-status response.
  if (status === null) {
    const sec = Math.max(0, Math.round((Date.now() - bootStartedAt) / 1000));
    // Don't render at all for the first ~3s to avoid flashing on warm boot.
    if (sec < 3) return null;
    return (
      <div
        role="status"
        aria-live="polite"
        className="flex items-center gap-3 px-4 py-2 text-sm border-b bg-accent/10 border-accent/30 text-fg"
      >
        <span
          className="inline-block h-3 w-3 rounded-full border-2 border-current border-t-transparent animate-spin"
          aria-hidden
        />
        <span className="flex-1">
          Engine starting… <span className="text-fg-muted">{sec}s elapsed</span>
        </span>
      </div>
    );
  }

  if (status.state === "ready" || status.state === "idle") return null;

  const gb = (status.bytes_on_disk / 1e9).toFixed(2);
  const elapsed =
    status.started_at != null ? Math.max(0, Math.round(Date.now() / 1000 - status.started_at)) : 0;
  const elapsedLabel =
    elapsed >= 60 ? `${Math.floor(elapsed / 60)}m ${elapsed % 60}s` : `${elapsed}s`;

  const isError = status.state === "error";

  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "flex items-center gap-3 px-4 py-2 text-sm border-b",
        isError
          ? "bg-danger/10 border-danger/30 text-danger"
          : "bg-accent/10 border-accent/30 text-fg"
      )}
    >
      {!isError && (
        <span
          className="inline-block h-3 w-3 rounded-full border-2 border-current border-t-transparent animate-spin"
          aria-hidden
        />
      )}
      <span className="flex-1">
        {isError ? (
          <>Failed to load transcription model: {status.error || "unknown error"}</>
        ) : (
          <>
            Loading transcription model
            {status.model ? ` (${status.model})` : ""}…{" "}
            <span className="text-fg-muted">
              {gb} GB cached · {elapsedLabel} elapsed
            </span>
          </>
        )}
      </span>
    </div>
  );
}
