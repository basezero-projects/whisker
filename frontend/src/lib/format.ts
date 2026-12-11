import { jsPDF } from "jspdf";
import type { Segment } from "./types";

const URL_RE = /^https?:\/\/\S+$/i;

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
      parts.push(`**${fmtTime(s.start)}** — ${s.text.trim()}`);
    }
  } else if (text) {
    parts.push("## Transcript");
    parts.push("");
    parts.push(text);
  }
  return parts.join("\n");
}

export function toPdf(
  title: string,
  url: string | null,
  text: string | null,
  segments: Segment[] | null
): Blob {
  // A4 portrait in millimeters.
  const doc = new jsPDF({ unit: "mm", format: "a4", orientation: "portrait" });
  const pageW = doc.internal.pageSize.getWidth();
  const pageH = doc.internal.pageSize.getHeight();
  const margin = 18;
  const contentW = pageW - margin * 2;
  // Timestamp column width in mm (fits "00:00:00" in courier 10pt comfortably).
  const tsColW = 18;
  const textColX = margin + tsColW;
  const textColW = contentW - tsColW;

  const today = new Date();
  const dateStr = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;

  let y = margin;

  // Header: title (helvetica bold, wraps)
  doc.setTextColor(0, 0, 0);
  doc.setFont("helvetica", "bold");
  doc.setFontSize(18);
  const titleText = title && title.trim() ? title : "(untitled)";
  const titleLines = doc.splitTextToSize(titleText, contentW);
  doc.text(titleLines, margin, y + 6);
  y += 6 + (titleLines.length - 1) * 7 + 2;

  // Subtitle row: URL on left, date on right
  doc.setFont("helvetica", "normal");
  doc.setFontSize(9);
  doc.setTextColor(90, 90, 90);
  if (url) {
    const urlLines = doc.splitTextToSize(url, contentW - 30);
    doc.text(urlLines, margin, y + 5);
    y += urlLines.length * 4;
  }
  doc.text(dateStr, pageW - margin, y + (url ? -3 : 5), { align: "right" });
  if (!url) y += 5;

  y += 3;

  // Horizontal rule
  doc.setDrawColor(200, 200, 200);
  doc.setLineWidth(0.2);
  doc.line(margin, y, pageW - margin, y);
  y += 6;

  // Body
  doc.setTextColor(0, 0, 0);
  doc.setFontSize(10);
  const lineH = 4.6;
  const bodyBottom = pageH - margin - 6; // reserve footer space

  const ensureSpace = (need: number) => {
    if (y + need > bodyBottom) {
      doc.addPage();
      y = margin;
    }
  };

  if (segments && segments.length > 0) {
    for (const seg of segments) {
      const ts = fmtTime(seg.start);
      const body = seg.text.trim();
      const wrapped: string[] = doc.splitTextToSize(body, textColW);
      ensureSpace(Math.max(lineH, wrapped.length * lineH));

      doc.setFont("courier", "normal");
      doc.setTextColor(80, 80, 80);
      doc.text(ts, margin, y);

      doc.setFont("helvetica", "normal");
      doc.setTextColor(0, 0, 0);
      for (let i = 0; i < wrapped.length; i++) {
        if (i > 0) {
          ensureSpace(lineH);
        }
        doc.text(wrapped[i], textColX, y);
        y += lineH;
      }
      y += 1.5;
    }
  } else if (text) {
    doc.setFont("helvetica", "normal");
    const paragraphs = text.split(/\n\s*\n/);
    for (const p of paragraphs) {
      const wrapped: string[] = doc.splitTextToSize(p.replace(/\n/g, " ").trim(), contentW);
      for (const line of wrapped) {
        ensureSpace(lineH);
        doc.text(line, margin, y);
        y += lineH;
      }
      y += lineH * 0.6;
    }
  }

  // Footer: page N of M
  const total = doc.getNumberOfPages();
  for (let i = 1; i <= total; i++) {
    doc.setPage(i);
    doc.setFont("helvetica", "normal");
    doc.setFontSize(8);
    doc.setTextColor(140, 140, 140);
    doc.text(`${i} / ${total}`, pageW - margin, pageH - margin + 4, { align: "right" });
  }

  return doc.output("blob");
}

export function relativeTime(iso: string): string {
  const then = new Date(iso).getTime();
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
