import { useCallback, useEffect, useState } from "react";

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

type AvaloniaHost = (body: string) => void;

interface DesktopWindow extends Window {
  invokeCSharpAction?: AvaloniaHost;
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

function getHost(): AvaloniaHost | null {
  if (typeof window === "undefined") return null;
  const fn = (window as DesktopWindow).invokeCSharpAction;
  return typeof fn === "function" ? fn : null;
}

function sendUpdaterAction(action: "get-state" | "check" | "install" | "dismiss-error") {
  getHost()?.(JSON.stringify({ kind: "updater", action }));
}

export function useUpdater(): UpdaterHandle {
  const [inDesktopHost] = useState(() => getHost() !== null);
  const [state, setState] = useState<UpdateState>(DEFAULT_STATE);

  useEffect(() => {
    if (!inDesktopHost) return;
    const win = window as DesktopWindow;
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

  return {
    inDesktopHost,
    supported: inDesktopHost && state.status !== "unsupported",
    state,
    checkForUpdates,
    installNow,
    dismissError,
  };
}
