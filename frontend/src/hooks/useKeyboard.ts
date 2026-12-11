import { useEffect, useRef } from "react";

export interface ShortcutHandler {
  (e: KeyboardEvent): void;
}

export interface ShortcutOptions {
  enabled?: boolean;
  allowInInput?: boolean;
}

function isInputFocused(): boolean {
  const el = document.activeElement;
  if (!el) return false;
  const tag = el.tagName;
  // A focused select takes letters for type-ahead, so single-key shortcuts must
  // not fire there either.
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (el as HTMLElement).isContentEditable;
}

function matches(e: KeyboardEvent, combo: string): boolean {
  const parts = combo.toLowerCase().split("+").map((p) => p.trim());
  const key = parts[parts.length - 1];
  const mods = parts.slice(0, -1);
  const needCtrlOrCmd = mods.includes("mod");
  const needShift = mods.includes("shift");
  const needAlt = mods.includes("alt");

  if (needCtrlOrCmd && !(e.ctrlKey || e.metaKey)) return false;
  if (!needCtrlOrCmd && (e.ctrlKey || e.metaKey) && key !== "c") return false;
  if (needAlt !== e.altKey) return false;

  const pressed = e.key.toLowerCase();
  // "?" inherently requires shift; handle before the shift guard
  if (key === "?") return pressed === "?" || (pressed === "/" && e.shiftKey);
  if (needShift !== e.shiftKey) return false;
  if (key === "enter") return pressed === "enter";
  if (key === "esc" || key === "escape") return pressed === "escape";
  if (key === "space") return pressed === " ";
  if (key === "slash") return pressed === "/";
  return pressed === key;
}

export function useKeyboardShortcut(
  combo: string,
  handler: ShortcutHandler,
  options: ShortcutOptions = {}
): void {
  const { enabled = true, allowInInput = false } = options;
  const handlerRef = useRef(handler);
  handlerRef.current = handler;

  useEffect(() => {
    if (!enabled) return;
    const onKey = (e: KeyboardEvent) => {
      if (!allowInInput && isInputFocused()) return;
      if (matches(e, combo)) handlerRef.current(e);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [combo, enabled, allowInInput]);
}
