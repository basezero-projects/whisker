const platformHint =
  typeof navigator !== "undefined"
    ? navigator.platform || navigator.userAgent || ""
    : "";

export const isMac = /mac|iphone|ipad|ipod/i.test(platformHint);
export const isWindows = /win/i.test(platformHint);

export const modKey = isMac ? "⌘" : "Ctrl+";
export const shiftKey = isMac ? "⇧" : "Shift+";

export const keyStorageLabel = isMac
  ? "macOS Keychain"
  : isWindows
    ? "Windows encrypted storage"
    : "encrypted local storage";

export const localDeviceLabel = isMac
  ? "this Mac"
  : isWindows
    ? "this PC"
    : "this device";
