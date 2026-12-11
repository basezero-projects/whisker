import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { Transcript } from "@/lib/types";

const POLL_INTERVAL_MS = 2000;

export function useSelectedTranscript(
  id: number | null,
  statusHint?: "pending" | "done" | "error" | null,
) {
  const [row, setRow] = useState<Transcript | null>(null);
  const [loading, setLoading] = useState(false);
  const timerRef = useRef<number | null>(null);

  const refresh = useCallback(async (transcriptId: number) => {
    try {
      const data = await api.getTranscript(transcriptId);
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
    if (id === null) {
      setRow(null);
      return;
    }

    let cancelled = false;
    setLoading(true);

    const tick = async () => {
      if (cancelled) return;
      const data = await refresh(id);
      setLoading(false);
      if (data && data.status === "pending" && !cancelled) {
        timerRef.current = window.setTimeout(tick, POLL_INTERVAL_MS);
      }
    };

    tick();

    return () => {
      cancelled = true;
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    };
    // statusHint is intentionally a trigger: when the list-level poll flips this row
    // to/from pending (e.g. after "Retry all"), we re-fetch and resume polling.
  }, [id, refresh, statusHint]);

  return { row, loading, refresh: () => (id !== null ? refresh(id) : Promise.resolve(null)) };
}
