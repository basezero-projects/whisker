export type AvaloniaHost = (body: string) => void;

export interface DesktopWindow extends Window {
  invokeCSharpAction?: AvaloniaHost;
}

export function getDesktopHost(): AvaloniaHost | null {
  if (typeof window === "undefined") return null;
  const fn = (window as DesktopWindow).invokeCSharpAction;
  return typeof fn === "function" ? fn : null;
}

export function postDesktopMessage(payload: Record<string, unknown>): boolean {
  const host = getDesktopHost();
  if (!host) return false;
  host(JSON.stringify(payload));
  return true;
}
