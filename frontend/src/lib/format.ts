import type { Segment } from "./types";

export const URL_RE = /^https?:\/\/\S+$/i;

export function isValidHttpUrl(value: string): boolean {
  const trimmed = value.trim();
  if (!URL_RE.test(trimmed)) return false;
  try {
    const parsed = new URL(trimmed);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

export function fmtTime(sec: number): string {
  const s = Math.floor(sec % 60);
  const m = Math.floor(sec / 60) % 60;
  const h = Math.floor(sec / 3600);
  return h
    ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`
    : `${m}:${String(s).padStart(2, "0")}`;
}

export function srtTime(sec: number): string {
  const ms = Math.floor((sec % 1) * 1000);
  const s = Math.floor(sec) % 60;
  const m = Math.floor(sec / 60) % 60;
  const h = Math.floor(sec / 3600);
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")},${String(ms).padStart(3, "0")}`;
}

export function vttTime(sec: number): string {
  return srtTime(sec).replace(",", ".");
}

export function toSrt(segments: Segment[]): string {
  const lines: (string | number)[] = [];
  segments.forEach((s, i) => {
    lines.push(i + 1, `${srtTime(s.start)} --> ${srtTime(s.end)}`, s.text.trim(), "");
  });
  return lines.join("\n");
}

export function toVtt(segments: Segment[]): string {
  const lines: string[] = ["WEBVTT", ""];
  segments.forEach((s) => {
    lines.push(`${vttTime(s.start)} --> ${vttTime(s.end)}`, s.text.trim(), "");
  });
  return lines.join("\n");
}

export function parseUrls(raw: string): string[] {
  return raw
    .split(/\r?\n/)
    .map((s) => s.trim())
    .filter((s) => s && URL_RE.test(s));
}

export function toTimestampedText(segments: Segment[]): string {
  return segments
    .map((s) => `[${fmtTime(s.start)}] ${s.text.trim()}`)
    .join("\n");
}

export function toMarkdown(
  title: string,
  url: string,
  text: string | null,
  segments: Segment[] | null
): string {
  const parts: string[] = [];
  parts.push(`# ${title || "(untitled)"}`);
  parts.push("");
  if (url) {
    parts.push(`Source: ${url}`);
    parts.push("");
  }
  if (segments && segments.length > 0) {
    parts.push("## Transcript");
    parts.push("");
    for (const s of segments) {
      parts.push(`**${fmtTime(s.start)}** - ${s.text.trim()}`);
    }
  } else if (text) {
    parts.push("## Transcript");
    parts.push("");
    parts.push(text);
  }
  return parts.join("\n");
}

// Parse SQLite/ISO timestamps as UTC when no timezone offset is present.
export function parseUtcTime(value: string): number {
  const trimmed = value.trim();
  if (!trimmed) return Number.NaN;
  const hasOffset = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(trimmed);
  let normalized = trimmed;
  if (!hasOffset && /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?$/.test(trimmed)) {
    normalized = `${trimmed.replace(" ", "T")}Z`;
  }
  return Date.parse(normalized);
}

export function relativeTime(iso: string): string {
  const then = parseUtcTime(iso);
  if (!Number.isFinite(then)) return "";
  const now = Date.now();
  const diff = Math.max(0, now - then);
  const s = Math.floor(diff / 1000);
  if (s < 60) return "just now";
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ago`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ago`;
  const d = Math.floor(h / 24);
  if (d < 7) return `${d}d ago`;
  const w = Math.floor(d / 7);
  if (w < 5) return `${w}w ago`;
  const mo = Math.floor(d / 30);
  if (mo < 12) return `${mo}mo ago`;
  return `${Math.floor(d / 365)}y ago`;
}
