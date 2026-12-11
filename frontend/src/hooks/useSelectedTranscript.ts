import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { Transcript } from "@/lib/types";

const POLL_INTERVAL_MS = 2000;
const MAX_POLL_ERRORS = 5;

export function useSelectedTranscript(
  id: number | null,
  statusHint?: "pending" | "done" | "error" | null,
) {
  const [row, setRow] = useState<Transcript | null>(null);
  const [loading, setLoading] = useState(false);
  const timerRef = useRef<number | null>(null);
  const controllerRef = useRef<AbortController | null>(null);
  const requestIdRef = useRef(0);
  const activeIdRef = useRef<number | null>(id);
  const lastStatusRef = useRef<Transcript["status"] | null>(null);
  activeIdRef.current = id;

  const fetchTranscript = useCallback(async (transcriptId: number): Promise<Transcript | null> => {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    const reqId = ++requestIdRef.current;

    try {
      const data = await api.getTranscript(transcriptId, controller.signal);
      if (
        controller.signal.aborted ||
        reqId !== requestIdRef.current ||
        activeIdRef.current !== transcriptId ||
        data.id !== transcriptId
      ) {
        return null;
      }
      lastStatusRef.current = data.status;
      setRow(data);
      return data;
    } catch {
      return null;
    }
  }, []);

  useEffect(() => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    controllerRef.current?.abort();
    controllerRef.current = null;

    if (id === null) {
      requestIdRef.current += 1;
      lastStatusRef.current = null;
      setRow(null);
      setLoading(false);
      return;
    }

    // Clear stale transcript when switching to a different ID, but keep the
    // existing row visible when re-fetching the same transcript on statusHint change.
    setRow((prev) => (prev && prev.id === id ? prev : null));
    lastStatusRef.current = statusHint ?? null;

    let cancelled = false;
    let consecutiveErrors = 0;
    setLoading(true);

    const tick = async () => {
      if (cancelled || activeIdRef.current !== id) return;
      const data = await fetchTranscript(id);
      if (cancelled || activeIdRef.current !== id) return;
      setLoading(false);
      if (data) {
        consecutiveErrors = 0;
        if (data.status === "pending") {
          timerRef.current = window.setTimeout(tick, POLL_INTERVAL_MS);
        }
      } else if (
        (lastStatusRef.current === "pending" || statusHint === "pending") &&
        consecutiveErrors < MAX_POLL_ERRORS
      ) {
        consecutiveErrors += 1;
        const delay = Math.min(15000, POLL_INTERVAL_MS * 2 ** (consecutiveErrors - 1));
        timerRef.current = window.setTimeout(tick, delay);
      }
    };

    void tick();

    return () => {
      cancelled = true;
      controllerRef.current?.abort();
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };
    // statusHint is intentionally a trigger: when the list-level poll flips this row
    // to/from pending (e.g. after "Retry all"), we re-fetch and resume polling.
  }, [id, fetchTranscript, statusHint]);

  const refresh = useCallback(
    () => (id !== null ? fetchTranscript(id) : Promise.resolve(null)),
    [id, fetchTranscript]
  );

  return { row, loading, refresh };
}
