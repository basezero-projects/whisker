import { jsPDF } from "jspdf";
import { fmtTime } from "./format";
import type { Segment } from "./types";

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
