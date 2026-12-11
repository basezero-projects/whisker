import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

type Status = Awaited<ReturnType<typeof api.modelStatus>>;

const STATUS_TIMEOUT_MS = 4000;
const POLL_INTERVAL_MS = 2000;

/**
 * Shows a banner while the Whisper model is downloading or loading into VRAM,
 * so the user has visible feedback during the multi-minute first-run download
 * instead of a silent "Waiting to start..." state.
 *
 * Polls /api/model-status every 2s while booting or loading, then stops once
 * state is "ready", "idle", or "error". Re-arms when Settings dispatches
 * "whisker:model-preload-started".
 */
export function ModelLoadBanner() {
  const [status, setStatus] = useState<Status | null>(null);
  const [reachedReady, setReachedReady] = useState(false);
  const [polling, setPolling] = useState(true);
  const [pollEpoch, setPollEpoch] = useState(0);
  const [bootStartedAt] = useState(() => Date.now());
  const [, forceTick] = useState(0);

  useEffect(() => {
    const onPreloadStarted = () => {
      setReachedReady(false);
      setPolling(true);
      setPollEpoch((n) => n + 1);
    };
    window.addEventListener("whisker:model-preload-started", onPreloadStarted);
    return () => {
      window.removeEventListener("whisker:model-preload-started", onPreloadStarted);
    };
  }, []);

  useEffect(() => {
    let alive = true;
    let pollTimer: number | null = null;
    let activeController: AbortController | null = null;

    const tick = async () => {
      activeController?.abort();
      const controller = new AbortController();
      activeController = controller;
      const timeoutId = window.setTimeout(() => controller.abort(), STATUS_TIMEOUT_MS);

      try {
        const s = await api.modelStatus(controller.signal);
        if (!alive) return;
        setStatus(s);
        if (s.state === "ready" || s.state === "idle" || s.state === "error") {
          if (s.state === "ready") setReachedReady(true);
          setPolling(false);
          return;
        }
      } catch {
        // Engine still booting or timed out: keep polling until it answers.
        if (!alive) return;
      } finally {
        window.clearTimeout(timeoutId);
      }

      if (alive) {
        pollTimer = window.setTimeout(() => {
          void tick();
        }, POLL_INTERVAL_MS);
      }
    };

    setPolling(true);
    void tick();

    return () => {
      alive = false;
      activeController?.abort();
      if (pollTimer !== null) window.clearTimeout(pollTimer);
    };
  }, [pollEpoch]);

  // Run the 1 Hz elapsed ticker only while actively polling during boot or model loading.
  const shouldTickElapsed =
    polling && !reachedReady && (status === null || status.state === "loading");

  useEffect(() => {
    if (!shouldTickElapsed) return;
    const timer = window.setInterval(() => forceTick((n) => n + 1), 1000);
    return () => window.clearInterval(timer);
  }, [shouldTickElapsed]);

  if (reachedReady) return null;

  // Engine has not responded yet: show a starting banner after 3s so warm boots do not flash.
  if (status === null) {
    const sec = Math.max(0, Math.round((Date.now() - bootStartedAt) / 1000));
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
          Engine starting... <span className="text-fg-muted">{sec}s elapsed</span>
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
            {status.model ? ` (${status.model})` : ""}...{" "}
            <span className="text-fg-muted">
              {gb} GB cached · {elapsedLabel} elapsed
            </span>
          </>
        )}
      </span>
    </div>
  );
}
