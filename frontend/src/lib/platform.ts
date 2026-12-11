export const isMac =
  typeof navigator !== "undefined" &&
  /mac|iphone|ipad|ipod/i.test(navigator.platform || navigator.userAgent || "");

export const modKey = isMac ? "⌘" : "Ctrl+";
export const shiftKey = isMac ? "⇧" : "Shift+";
