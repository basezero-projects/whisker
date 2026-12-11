import { useCallback, useEffect, useMemo, useState } from "react";
import {
  getDesktopHost,
  postDesktopMessage,
  type DesktopWindow,
} from "@/lib/desktopHost";

export type UpdateStatus =
  | "idle"
  | "checking"
  | "downloading"
  | "ready"
  | "installing"
  | "up_to_date"
  | "error"
  | "unsupported";

export interface UpdateState {
  status: UpdateStatus;
  currentVersion: string;
  availableVersion: string | null;
  progress: number;
  installQueued: boolean;
  isManual: boolean;
  error: string | null;
}

export interface UpdaterHandle {
  /** True when hosted inside the Avalonia desktop shell (even in dev). */
  inDesktopHost: boolean;
  /** True when the installed desktop build supports Velopack OTA updates. */
  supported: boolean;
  state: UpdateState;
  checkForUpdates: () => void;
  installNow: () => void;
  dismissError: () => void;
}

interface UpdaterDesktopWindow extends DesktopWindow {
  __whiskerUpdateState?: (state: UpdateState) => void;
}

const DEFAULT_STATE: UpdateState = {
  status: "unsupported",
  currentVersion: "",
  availableVersion: null,
  progress: 0,
  installQueued: false,
  isManual: false,
  error: null,
};

function sendUpdaterAction(action: "get-state" | "check" | "install" | "dismiss-error") {
  postDesktopMessage({ kind: "updater", action });
}

export function useUpdater(): UpdaterHandle {
  const [inDesktopHost] = useState(() => getDesktopHost() !== null);
  const [state, setState] = useState<UpdateState>(DEFAULT_STATE);

  useEffect(() => {
    if (!inDesktopHost) return;
    const win = window as UpdaterDesktopWindow;
    win.__whiskerUpdateState = (next: UpdateState) => {
      setState(next);
    };
    sendUpdaterAction("get-state");
    return () => {
      delete win.__whiskerUpdateState;
    };
  }, [inDesktopHost]);

  const checkForUpdates = useCallback(() => {
    if (!inDesktopHost) return;
    sendUpdaterAction("check");
  }, [inDesktopHost]);

  const installNow = useCallback(() => {
    if (!inDesktopHost) return;
    sendUpdaterAction("install");
  }, [inDesktopHost]);

  const dismissError = useCallback(() => {
    if (!inDesktopHost) return;
    sendUpdaterAction("dismiss-error");
  }, [inDesktopHost]);

  return useMemo(
    () => ({
      inDesktopHost,
      supported: inDesktopHost && state.status !== "unsupported",
      state,
      checkForUpdates,
      installNow,
      dismissError,
    }),
    [inDesktopHost, state, checkForUpdates, installNow, dismissError]
  );
}
