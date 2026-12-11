import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { TranscriptRow } from "@/lib/types";

const POLL_INTERVAL_MS = 2000;

export function useTranscripts() {
  const [rows, setRows] = useState<TranscriptRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const timerRef = useRef<number | null>(null);

  const refresh = useCallback(async () => {
    try {
      const data = await api.listTranscripts();
      setRows(data);
      setError(null);
      return data;
    } catch (e) {
      setError((e as Error).message);
      return [];
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;

    const tick = async () => {
      if (cancelled) return;
      const data = await refresh();
      const hasPending = data.some((r) => r.status === "pending");
      if (!cancelled) {
        timerRef.current = window.setTimeout(tick, hasPending ? POLL_INTERVAL_MS : 15000);
      }
    };

    tick();

    return () => {
      cancelled = true;
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    };
  }, [refresh]);

  const pendingCount = rows.filter((r) => r.status === "pending").length;

  return { rows, loading, error, refresh, pendingCount };
}
