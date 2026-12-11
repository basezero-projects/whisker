import { useEffect, useMemo, useRef, useState } from "react";
import { fmtTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import {
  Dialog,
  DialogContent,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import type { Segment, VisualTranscriptImage } from "@/lib/types";

interface Props {
  segments: Segment[] | null;
  text: string | null;
  onTimestampClick?: (seconds: number) => void;
  currentTime?: number;
  readingMode?: boolean;
  highlightQuery?: string;
  visualImages?: VisualTranscriptImage[];
}

// Split a string into chunks that alternate between non-match and match regions
// based on a case-insensitive substring query. Returns chunks preserving original case.
function splitOnQuery(
  text: string,
  query: string
): Array<{ match: boolean; text: string }> {
  if (!query) return [{ match: false, text }];
  const q = query.toLowerCase();
  const lower = text.toLowerCase();
  const out: Array<{ match: boolean; text: string }> = [];
  let i = 0;
  while (i < text.length) {
    const hit = lower.indexOf(q, i);
    if (hit < 0) {
      out.push({ match: false, text: text.slice(i) });
      break;
    }
    if (hit > i) out.push({ match: false, text: text.slice(i, hit) });
    out.push({ match: true, text: text.slice(hit, hit + q.length) });
    i = hit + q.length;
  }
  return out.filter((c) => c.text.length > 0);
}

// Given a starting character offset within a segment's full text, split a substring
// by word boundaries (from the segment.words array) and return chunks annotated with
// whether each chunk is the currently-playing word.
function splitByActiveWord(
  chunk: string,
  chunkStart: number,
  words: NonNullable<Segment["words"]>,
  currentTime: number,
  fullText: string
): Array<{ active: boolean; text: string }> {
  // Find the active word index
  const activeIdx = words.findIndex(
    (w) => currentTime >= w.start && currentTime < w.end
  );
  if (activeIdx < 0) return [{ active: false, text: chunk }];

  const activeWord = words[activeIdx];
  const needle = activeWord.text;
  if (!needle) return [{ active: false, text: chunk }];

  // Locate the active word occurrence in fullText. faster-whisper's word.text often
  // includes leading whitespace; trim it for matching.
  const trimmed = needle.replace(/^\s+/, "");
  if (!trimmed) return [{ active: false, text: chunk }];

  // Find the occurrence-index of this word in the segment's full text by counting
  // how many times this word appears in words[] at or before activeIdx.
  let occurrenceIdx = 0;
  for (let i = 0; i < activeIdx; i++) {
    if (words[i].text.replace(/^\s+/, "") === trimmed) occurrenceIdx++;
  }

  // Find the Nth occurrence of trimmed in fullText (case-sensitive first pass;
  // fall back to case-insensitive if needed).
  const findNth = (hay: string, needleStr: string, n: number): number => {
    let from = 0;
    let seen = 0;
    while (from <= hay.length) {
      const idx = hay.indexOf(needleStr, from);
      if (idx < 0) return -1;
      if (seen === n) return idx;
      seen++;
      from = idx + Math.max(1, needleStr.length);
    }
    return -1;
  };
  let startInFull = findNth(fullText, trimmed, occurrenceIdx);
  if (startInFull < 0) {
    const lowerHay = fullText.toLowerCase();
    startInFull = findNth(lowerHay, trimmed.toLowerCase(), occurrenceIdx);
  }
  if (startInFull < 0) return [{ active: false, text: chunk }];
  const endInFull = startInFull + trimmed.length;

  const chunkEnd = chunkStart + chunk.length;
  // Does the active word intersect this chunk?
  if (endInFull <= chunkStart || startInFull >= chunkEnd) {
    return [{ active: false, text: chunk }];
  }

  const aStart = Math.max(startInFull, chunkStart);
  const aEnd = Math.min(endInFull, chunkEnd);
  const relA = aStart - chunkStart;
  const relB = aEnd - chunkStart;

  const out: Array<{ active: boolean; text: string }> = [];
  if (relA > 0) out.push({ active: false, text: chunk.slice(0, relA) });
  out.push({ active: true, text: chunk.slice(relA, relB) });
  if (relB < chunk.length) out.push({ active: false, text: chunk.slice(relB) });
  return out.filter((c) => c.text.length > 0);
}

const EMPTY_IMAGES: VisualTranscriptImage[] = [];

export function TranscriptView({
  segments,
  text,
  onTimestampClick,
  currentTime,
  readingMode = false,
  highlightQuery,
  visualImages = EMPTY_IMAGES,
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const activeRowRef = useRef<HTMLDivElement>(null);
  const lastAutoScrollIdxRef = useRef<number>(-1);

  const imagesBySegment = useMemo(() => {
    const map = new Map<number, VisualTranscriptImage[]>();
    for (const image of visualImages) {
      const bucket = map.get(image.segment_index);
      if (bucket) bucket.push(image);
      else map.set(image.segment_index, [image]);
    }
    return map;
  }, [visualImages]);

  const activeIdx =
    !readingMode && segments && segments.length > 0 && currentTime != null
      ? segments.findIndex((s) => currentTime >= s.start && currentTime < s.end)
      : -1;

  useEffect(() => {
    lastAutoScrollIdxRef.current = -1;
  }, [segments, readingMode]);

  useEffect(() => {
    if (readingMode || !segments || segments.length === 0) return;
    if (activeIdx < 0) return;
    if (activeIdx === lastAutoScrollIdxRef.current) return;
    lastAutoScrollIdxRef.current = activeIdx;
    const el = activeRowRef.current;
    if (!el) return;
    el.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [activeIdx, readingMode, segments]);

  const queryStr =
    !readingMode && highlightQuery ? highlightQuery.trim() : "";

  if (!segments || segments.length === 0) {
    const body = text || "";
    if (!queryStr) {
      return (
        <pre
          className={cn(
            "whitespace-pre-wrap m-0 font-sans text-fg",
            readingMode
              ? "text-[16px] leading-[1.8] bg-transparent p-0"
              : "text-[14px] leading-[1.7] bg-bg-elevated-2 p-4 rounded-[var(--radius-md)]"
          )}
        >
          {body}
        </pre>
      );
    }
    const chunks = splitOnQuery(body, queryStr);
    return (
      <pre
        className={cn(
          "whitespace-pre-wrap m-0 font-sans text-fg",
          readingMode
            ? "text-[16px] leading-[1.8] bg-transparent p-0"
            : "text-[14px] leading-[1.7] bg-bg-elevated-2 p-4 rounded-[var(--radius-md)]"
        )}
      >
        {chunks.map((c, i) =>
          c.match ? (
            <mark
              key={i}
              className="bg-[var(--surface-active)] text-fg-brightest px-0.5 rounded-sm"
            >
              {c.text}
            </mark>
          ) : (
            <span key={i}>{c.text}</span>
          )
        )}
      </pre>
    );
  }

  if (readingMode) {
    return (
      <div className="text-[16px] leading-[1.8] text-fg space-y-4">
        {segments.map((s, i) => {
          const images = imagesBySegment.get(i) ?? EMPTY_IMAGES;
          return (
            <div key={i} className="space-y-3">
              <p className="m-0">{s.text}</p>
              {images.map((image) => (
                <VisualFrame key={image.file} image={image} />
              ))}
            </div>
          );
        })}
      </div>
    );
  }

  const flash = (el: HTMLElement) => {
    el.classList.remove("segment-flash");
    void el.offsetWidth;
    el.classList.add("segment-flash");
  };

  const renderSegmentText = (s: Segment, active: boolean) => {
    // Match-query pre-pass, then interleave active-word highlight within non-match chunks
    // of the active segment only.
    const queryChunks = queryStr
      ? splitOnQuery(s.text, queryStr)
      : [{ match: false, text: s.text }];

    const canWordHighlight =
      active && currentTime != null && s.words && s.words.length > 0;

    // Track running offset within s.text so word-boundary splitting knows where it is.
    let offset = 0;
    const nodes: React.ReactNode[] = [];
    queryChunks.forEach((c, i) => {
      const startOffset = offset;
      offset += c.text.length;
      if (c.match) {
        nodes.push(
          <mark
            key={`m-${i}`}
            className="bg-[var(--surface-active)] text-fg-brightest px-0.5 rounded-sm"
          >
            {c.text}
          </mark>
        );
        return;
      }
      if (!canWordHighlight) {
        nodes.push(<span key={`t-${i}`}>{c.text}</span>);
        return;
      }
      const wordChunks = splitByActiveWord(
        c.text,
        startOffset,
        s.words!,
        currentTime!,
        s.text
      );
      wordChunks.forEach((wc, j) => {
        if (wc.active) {
          nodes.push(
            <span
              key={`w-${i}-${j}`}
              className="bg-white/10 text-fg-brightest rounded-sm px-[1px] -mx-[1px]"
            >
              {wc.text}
            </span>
          );
        } else {
          nodes.push(<span key={`w-${i}-${j}`}>{wc.text}</span>);
        }
      });
    });
    return nodes;
  };

  return (
    <div
      ref={containerRef}
      className="bg-bg-elevated-2 rounded-[var(--radius-md)] p-4 text-[14px] leading-[1.7]"
    >
      {segments.map((s, i) => {
        const active = i === activeIdx;
        const images = imagesBySegment.get(i) ?? EMPTY_IMAGES;
        return (
          <div
            key={i}
            ref={active ? activeRowRef : undefined}
            className={cn(
              "grid grid-cols-[60px_1fr] gap-3 py-0.5 transition-colors scroll-my-12",
              active && "bg-[var(--surface-active)] rounded -mx-1 px-1"
            )}
          >
            <button
              type="button"
              onClick={(e) => {
                const row = e.currentTarget.parentElement as HTMLElement;
                flash(row);
                onTimestampClick?.(s.start);
              }}
              className="font-mono text-[12px] text-fg-muted hover:text-fg text-left cursor-pointer"
            >
              {fmtTime(s.start)}
            </button>
            <div className="min-w-0">
              <span className={cn("text-fg", active && "text-fg-brightest")}>
                {renderSegmentText(s, active)}
              </span>
              {images.length > 0 && (
                <div className="mt-3 mb-2 grid gap-3 sm:grid-cols-2">
                  {images.map((image) => (
                    <VisualFrame key={image.file} image={image} />
                  ))}
                </div>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function VisualFrame({ image }: { image: VisualTranscriptImage }) {
  const [loadState, setLoadState] = useState<"loading" | "loaded" | "error">("loading");

  return (
    <Dialog>
      <figure className="overflow-hidden rounded-md border border-border-hairline bg-bg-base">
        <DialogTrigger asChild>
          <button
            type="button"
            className="block w-full text-left focus:outline-none focus:ring-1 focus:ring-inset focus:ring-fg-muted"
            title="Open larger screenshot"
          >
            <div className="relative bg-black">
              {loadState !== "loaded" && (
                <div
                  role="status"
                  className="absolute inset-0 flex items-center justify-center px-3 text-center text-[12px] text-fg-muted"
                >
                  {loadState === "loading"
                    ? "Loading screenshot..."
                    : "Screenshot couldn't be loaded"}
                </div>
              )}
              <img
                src={image.url}
                alt={`Video screenshot at ${fmtTime(image.timestamp)}`}
                loading="lazy"
                onLoad={() => setLoadState("loaded")}
                onError={() => setLoadState("error")}
                className={cn(
                  "block w-full max-h-[360px] object-contain bg-black",
                  loadState === "loaded" ? "h-auto opacity-100" : "h-28 opacity-0"
                )}
              />
            </div>
          </button>
        </DialogTrigger>
        <figcaption className="px-2.5 py-1.5 font-mono text-[11px] text-fg-muted">
          Screenshot at {fmtTime(image.timestamp)}
        </figcaption>
      </figure>
      <DialogContent
        aria-describedby={undefined}
        className="w-auto sm:max-w-[calc(100vw-3rem)] border-border-hairline bg-bg-base p-4 text-fg"
      >
        <DialogTitle className="pr-8 text-sm">
          Screenshot at {fmtTime(image.timestamp)}
        </DialogTitle>
        <img
          src={image.url}
          alt={`Video screenshot at ${fmtTime(image.timestamp)}`}
          className="max-h-[calc(100vh-10rem)] max-w-full rounded-md object-contain"
        />
      </DialogContent>
    </Dialog>
  );
}
