import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { TranscriptRow } from "@/lib/types";

const POLL_INTERVAL_MS = 2000;
const MAX_POLL_ERRORS = 5;

export function useTranscripts() {
  const [rows, setRows] = useState<TranscriptRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const timerRef = useRef<number | null>(null);
  const controllerRef = useRef<AbortController | null>(null);
  const requestIdRef = useRef(0);
  const mountedRef = useRef(false);
  const hasPendingRef = useRef(false);
  const consecutiveErrorsRef = useRef(0);

  const clearTimer = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const refresh = useCallback(async (): Promise<TranscriptRow[]> => {
    clearTimer();
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    const reqId = ++requestIdRef.current;

    try {
      const data = await api.listTranscripts(controller.signal);
      if (
        controller.signal.aborted ||
        reqId !== requestIdRef.current ||
        !mountedRef.current
      ) {
        return [];
      }
      consecutiveErrorsRef.current = 0;
      const hasPending = data.some((r) => r.status === "pending");
      hasPendingRef.current = hasPending;
      setRows(data);
      setError(null);
      if (hasPending) {
        timerRef.current = window.setTimeout(() => {
          void refresh();
        }, POLL_INTERVAL_MS);
      }
      return data;
    } catch (e) {
      if (
        controller.signal.aborted ||
        reqId !== requestIdRef.current ||
        !mountedRef.current
      ) {
        return [];
      }
      setError((e as Error).message);
      if (hasPendingRef.current && consecutiveErrorsRef.current < MAX_POLL_ERRORS) {
        consecutiveErrorsRef.current += 1;
        const delay = Math.min(15000, POLL_INTERVAL_MS * 2 ** (consecutiveErrorsRef.current - 1));
        timerRef.current = window.setTimeout(() => {
          void refresh();
        }, delay);
      }
      return [];
    } finally {
      if (reqId === requestIdRef.current && mountedRef.current) {
        setLoading(false);
      }
    }
  }, [clearTimer]);

  useEffect(() => {
    mountedRef.current = true;
    void refresh();
    return () => {
      mountedRef.current = false;
      clearTimer();
      controllerRef.current?.abort();
    };
  }, [refresh, clearTimer]);

  const pendingCount = rows.filter((r) => r.status === "pending").length;

  return { rows, loading, error, refresh, pendingCount };
}
