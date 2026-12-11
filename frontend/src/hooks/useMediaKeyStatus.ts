import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";

const MEDIA_KEY_EVENT = "whisker:media-key-status";

// null means the check failed, which says nothing about whether a key is saved.
export function publishMediaKeyStatus(configured: boolean | null) {
  window.dispatchEvent(new CustomEvent<boolean | null>(MEDIA_KEY_EVENT, { detail: configured }));
}

export function useMediaKeyStatus() {
  const [configured, setConfigured] = useState<boolean | null>(null);
  const [checkFailed, setCheckFailed] = useState(false);
  const requestRef = useRef(0);

  const check = useCallback(async (publish: boolean) => {
    const request = ++requestRef.current;
    setCheckFailed(false);
    let result: boolean | null;
    try {
      result = (await api.mediaStatus()).configured;
    } catch {
      result = null;
    }
    // A newer check or a published status replaced this one while it ran.
    if (request !== requestRef.current) return result;
    if (publish) {
      publishMediaKeyStatus(result);
    } else {
      setConfigured(result);
      setCheckFailed(result === null);
    }
    return result;
  }, []);

  // Automatic checks (on mount, or when a panel opens) stay in this panel, so
  // panels checking at the same moment can't overwrite each other.
  const refresh = useCallback(() => check(false), [check]);
  // A check the person starts tells every panel the answer, success or failure.
  const retry = useCallback(() => check(true), [check]);

  useEffect(() => {
    void refresh();
    const handleStatus = (event: Event) => {
      const detail = (event as CustomEvent<boolean | null>).detail;
      requestRef.current += 1;
      setConfigured(detail);
      setCheckFailed(detail === null);
    };
    window.addEventListener(MEDIA_KEY_EVENT, handleStatus);
    return () => window.removeEventListener(MEDIA_KEY_EVENT, handleStatus);
  }, [refresh]);

  return { configured, checkFailed, refresh, retry };
}
