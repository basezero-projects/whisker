import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { AudioLines, Copy, ExternalLink, Images, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DetailToolbar, type CopyVariant } from "./DetailToolbar";
import { TranscriptView } from "./TranscriptView";
import { EditView } from "./EditView";
import { PhaseIndicator } from "./PhaseIndicator";
import { AskClaudePanel } from "./AskClaudePanel";
import { MediaAskPanel } from "./MediaAskPanel";
import { TagPicker } from "./TagPicker";
import { AudioPlayer } from "./AudioPlayer";
import { EditableTitle } from "./EditableTitle";
import { api } from "@/lib/api";
import { claudeApi, type ClaudeStatus } from "@/lib/claude";
import { fmtTime, toMarkdown, toSrt, toTimestampedText, toVtt } from "@/lib/format";
import { useKeyboardShortcut } from "@/hooks/useKeyboard";
import type { Transcript, VisualTranscriptExport, VisualTranscriptResult } from "@/lib/types";

const MAX_VISUAL_POLL_ERRORS = 5;

function safeHttpUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    return parsed.protocol === "http:" || parsed.protocol === "https:"
      ? parsed.toString()
      : null;
  } catch {
    return null;
  }
}

interface Props {
  row: Transcript | null;
  onRefresh: () => Promise<unknown>;
  readingMode?: boolean;
  onExitReadingMode?: () => void;
  searchSeek?: { id: number; query: string; token: number } | null;
  onSearchSeekConsumed?: () => void;
  searchHighlight?: { id: number; query: string } | null;
  onDelete: (id: number) => Promise<void> | void;
}

export function Detail({
  row,
  onRefresh,
  readingMode = false,
  onExitReadingMode,
  searchSeek,
  onSearchSeekConsumed,
  searchHighlight,
  onDelete,
}: Props) {
  const [editing, setEditing] = useState(false);
  const [askOpen, setAskOpen] = useState(false);
  const [mediaAskOpen, setMediaAskOpen] = useState(false);
  const [claudeStatus, setClaudeStatus] = useState<ClaudeStatus | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [currentTime, setCurrentTime] = useState<number>(0);
  const activeTranscriptIdRef = useRef<number | null>(row?.id ?? null);
  const [visual, setVisual] = useState<VisualTranscriptResult | null>(null);
  const [visualTranscriptId, setVisualTranscriptId] = useState<number | null>(null);
  const [visualLoading, setVisualLoading] = useState(false);
  const [visualRequestError, setVisualRequestError] = useState<string | null>(null);
  const [visualRequestErrorTranscriptId, setVisualRequestErrorTranscriptId] = useState<number | null>(null);
  const [visualExport, setVisualExport] = useState<VisualTranscriptExport | null>(null);
  const [visualExportTranscriptId, setVisualExportTranscriptId] = useState<number | null>(null);
  const [visualExporting, setVisualExporting] = useState(false);

  activeTranscriptIdRef.current = row?.id ?? null;
  const scopedVisual = row?.status === "done" && visualTranscriptId === row.id ? visual : null;
  const scopedVisualExport = row?.status === "done" && visualExportTranscriptId === row.id ? visualExport : null;
  const scopedVisualRequestError = visualRequestErrorTranscriptId === row?.id ? visualRequestError : null;

  useEffect(() => {
    claudeApi.status().then(setClaudeStatus).catch(() => setClaudeStatus(null));
  }, []);

  useEffect(() => {
    setEditing(false);
    setAskOpen(false);
    setMediaAskOpen(false);
    setCurrentTime(0);
    setVisual(null);
    setVisualTranscriptId(null);
    setVisualRequestError(null);
    setVisualRequestErrorTranscriptId(null);
    setVisualExport(null);
    setVisualExportTranscriptId(null);
    setVisualExporting(false);
  }, [row?.id, row?.status]);

  useEffect(() => {
    const transcriptId = row?.id;
    if (!transcriptId || row?.status !== "done") {
      setVisualLoading(false);
      return;
    }

    const controller = new AbortController();
    setVisualLoading(true);
    api.getVisualTranscript(transcriptId, controller.signal)
      .then((result) => {
        if (controller.signal.aborted || activeTranscriptIdRef.current !== transcriptId) return;
        setVisual(result);
        setVisualTranscriptId(transcriptId);
        setVisualRequestError(null);
        setVisualRequestErrorTranscriptId(null);
      })
      .catch((error: Error) => {
        if (controller.signal.aborted || activeTranscriptIdRef.current !== transcriptId) return;
        setVisualRequestError(error.message);
        setVisualRequestErrorTranscriptId(transcriptId);
      })
      .finally(() => {
        if (!controller.signal.aborted && activeTranscriptIdRef.current === transcriptId) {
          setVisualLoading(false);
        }
      });

    return () => {
      controller.abort();
    };
  }, [row?.id, row?.status]);

  useEffect(() => {
    if (!row || (scopedVisual?.status !== "pending" && scopedVisual?.status !== "processing")) return;
    const transcriptId = row.id;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let activeController: AbortController | null = null;
    let failures = 0;

    const poll = async () => {
      activeController?.abort();
      const controller = new AbortController();
      activeController = controller;
      try {
        const result = await api.getVisualTranscript(transcriptId, controller.signal);
        if (cancelled || controller.signal.aborted || activeTranscriptIdRef.current !== transcriptId) return;
        failures = 0;
        setVisual(result);
        setVisualTranscriptId(transcriptId);
        setVisualRequestError(null);
        setVisualRequestErrorTranscriptId(null);
        if (result.status === "pending" || result.status === "processing") {
          timer = setTimeout(poll, 1500);
        }
      } catch (error) {
        if (cancelled || controller.signal.aborted || activeTranscriptIdRef.current !== transcriptId) return;
        failures += 1;
        setVisualRequestError((error as Error).message);
        setVisualRequestErrorTranscriptId(transcriptId);
        if (failures < MAX_VISUAL_POLL_ERRORS) {
          const delay = Math.min(15000, 3000 * 2 ** (failures - 1));
          timer = setTimeout(poll, delay);
        }
      }
    };

    timer = setTimeout(poll, 1200);
    return () => {
      cancelled = true;
      activeController?.abort();
      if (timer) clearTimeout(timer);
    };
  }, [row?.id, scopedVisual?.status]);

  useEffect(() => {
    if (!searchSeek || !row) return;
    if (searchSeek.id !== row.id) return;
    if (row.status !== "done" || !row.audio_path) return;
    const segs = row.segments;
    if (!segs || segs.length === 0) return;
    const needle = searchSeek.query.trim().toLowerCase();
    if (!needle) {
      onSearchSeekConsumed?.();
      return;
    }
    const hit = segs.find((s) => s.text.toLowerCase().includes(needle));
    if (!hit) {
      onSearchSeekConsumed?.();
      return;
    }
    const a = audioRef.current;
    if (!a) {
      // audio element not mounted yet; retry once on next frame
      const frame = requestAnimationFrame(() => {
        audioRef.current?.play().catch(() => {});
        if (audioRef.current) audioRef.current.currentTime = hit.start;
        setCurrentTime(hit.start);
        onSearchSeekConsumed?.();
      });
      return () => cancelAnimationFrame(frame);
    }
    a.currentTime = hit.start;
    a.play().catch(() => {});
    setCurrentTime(hit.start);
    onSearchSeekConsumed?.();
  }, [searchSeek, row, onSearchSeekConsumed]);

  const seekAudio = useCallback((seconds: number) => {
    const a = audioRef.current;
    if (!a) return;
    a.currentTime = seconds;
    a.play().catch(() => {});
  }, []);

  const seekBy = useCallback((delta: number) => {
    const a = audioRef.current;
    if (!a) return;
    const max = Number.isFinite(a.duration) ? a.duration : Infinity;
    a.currentTime = Math.max(0, Math.min(max, a.currentTime + delta));
  }, []);

  const togglePlay = useCallback(() => {
    const a = audioRef.current;
    if (!a) return;
    if (a.paused) a.play().catch(() => {});
    else a.pause();
  }, []);

  const handleCopy = useCallback(
    async (variant: CopyVariant = "plain"): Promise<boolean> => {
      if (!row || row.status !== "done") return false;
      let payload = "";
      switch (variant) {
        case "plain":
          payload = row.text || "";
          break;
        case "timestamps":
          payload =
            row.segments && row.segments.length
              ? toTimestampedText(row.segments)
              : row.text || "";
          break;
        case "markdown":
          payload = toMarkdown(
            row.title || row.url,
            row.url,
            row.text,
            row.segments
          );
          break;
      }
      try {
        await navigator.clipboard.writeText(payload);
        // Intentionally no toast: DetailToolbar shows an inline "Copied" checkmark.
        return true;
      } catch (e) {
        toast.error(`Copy failed: ${(e as Error).message}`);
        return false;
      }
    },
    [row]
  );

  useKeyboardShortcut(
    "mod+shift+c",
    (e) => {
      e.preventDefault();
      handleCopy("plain");
    },
    { enabled: !!row && row.status === "done" && !editing }
  );

  const playbackEnabled =
    !!row && row.status === "done" && !editing && !readingMode && !!row.audio_path;

  useKeyboardShortcut(
    "space",
    (e) => {
      e.preventDefault();
      togglePlay();
    },
    { enabled: playbackEnabled }
  );
  useKeyboardShortcut(
    "arrowleft",
    (e) => {
      e.preventDefault();
      seekBy(-5);
    },
    { enabled: playbackEnabled }
  );
  useKeyboardShortcut(
    "arrowright",
    (e) => {
      e.preventDefault();
      seekBy(5);
    },
    { enabled: playbackEnabled }
  );
  useKeyboardShortcut(
    "shift+arrowleft",
    (e) => {
      e.preventDefault();
      seekBy(-30);
    },
    { enabled: playbackEnabled }
  );
  useKeyboardShortcut(
    "shift+arrowright",
    (e) => {
      e.preventDefault();
      seekBy(30);
    },
    { enabled: playbackEnabled }
  );

  const visualStatus = scopedVisual?.status ?? "none";

  const handleGenerateVisuals = async () => {
    if (!row || row.status !== "done") return;
    if (visualStatus === "pending" || visualStatus === "processing") return;
    const transcriptId = row.id;
    setVisualRequestError(null);
    setVisualRequestErrorTranscriptId(null);
    setVisualExport(null);
    setVisualExportTranscriptId(null);
    setVisual({
      status: "pending",
      phase: "Starting visual analysis...",
      error: null,
      images: [],
    });
    setVisualTranscriptId(transcriptId);
    try {
      const result = await api.generateVisualTranscript(transcriptId);
      if (activeTranscriptIdRef.current !== transcriptId) return;
      setVisual(result);
      setVisualTranscriptId(transcriptId);
    } catch (error) {
      if (activeTranscriptIdRef.current !== transcriptId) return;
      setVisual({
        status: "error",
        phase: null,
        error: (error as Error).message,
        images: [],
      });
      setVisualTranscriptId(transcriptId);
      setVisualRequestError((error as Error).message);
      setVisualRequestErrorTranscriptId(transcriptId);
      toast.error(`Couldn't generate visuals: ${(error as Error).message}`);
    }
  };

  const handleVisualExport = async () => {
    if (!row || visualStatus !== "done" || visualExporting) return;
    const transcriptId = row.id;
    setVisualExporting(true);
    try {
      const result = await api.exportVisualTranscript(transcriptId);
      if (activeTranscriptIdRef.current !== transcriptId) return;
      setVisualExport(result);
      setVisualExportTranscriptId(transcriptId);
      toast.success(`Saved visual transcript with ${result.image_count} screenshots`);
    } catch (error) {
      if (activeTranscriptIdRef.current !== transcriptId) return;
      toast.error(`Export failed: ${(error as Error).message}`);
    } finally {
      if (activeTranscriptIdRef.current === transcriptId) {
        setVisualExporting(false);
      }
    }
  };

  const copyVisualExport = async (kind: "path" | "prompt") => {
    if (!scopedVisualExport) return;
    const value = kind === "path"
      ? scopedVisualExport.markdown_path
      : `Read the visual transcript at "${scopedVisualExport.markdown_path}". Use the linked screenshots with the timestamped transcript to follow the tutorial accurately.`;
    try {
      await navigator.clipboard.writeText(value);
      toast.success(kind === "path" ? "Markdown path copied" : "Prompt copied for Codex or Claude");
    } catch (error) {
      toast.error(`Copy failed: ${(error as Error).message}`);
    }
  };

  if (!row) {
    return (
      <section className="flex-1 min-h-0 overflow-y-auto px-6 py-10">
        <div className="mx-auto max-w-[720px]">
          <div className="flex flex-col items-center justify-center py-12 text-center">
            <AudioLines className="mb-4 h-8 w-8 text-fg-muted" />
            <h2 className="text-[18px] font-semibold text-fg">Ask about audio or video</h2>
            <p className="mt-2 max-w-md text-[13px] leading-relaxed text-fg-subtle">
              Give Gemini a local media file or public YouTube video and ask what happens,
              what you hear, or where to find a specific moment.
            </p>
            <Button
              onClick={() => setMediaAskOpen((value) => !value)}
              className="mt-4 h-9 bg-fg-brightest px-4 font-semibold text-[#0a0a0a] hover:bg-fg-muted"
            >
              <AudioLines className="mr-1.5 h-3.5 w-3.5" />
              {mediaAskOpen ? "Close media question" : "Ask about media"}
            </Button>
          </div>
          {mediaAskOpen && (
            <MediaAskPanel
              transcriptId={null}
              sourceUrl=""
              canSeekPlayer={false}
              onSeekPlayer={() => {}}
              onClose={() => setMediaAskOpen(false)}
            />
          )}
        </div>
      </section>
    );
  }

  if (row.status === "pending") {
    return (
      <section className="flex-1 min-h-0 overflow-y-auto p-6 space-y-6">
        <header>
          <h2 className="text-[22px] font-semibold tracking-[-0.015em] leading-tight break-all">
            {row.title || row.url}
          </h2>
        </header>
        <PhaseIndicator key={row.id} phase={row.phase} />
      </section>
    );
  }

  const safeSourceUrl = safeHttpUrl(row.url);

  if (row.status === "error") {
    return (
      <section className="flex-1 min-h-0 overflow-y-auto p-6 space-y-4">
        <h2 className="text-[22px] font-semibold tracking-[-0.015em] leading-tight break-all">
          {row.title || row.url}
        </h2>
        <div className="text-[12px] text-fg-muted break-all">
          {safeSourceUrl ? (
            <a
              href={safeSourceUrl}
              target="_blank"
              rel="noreferrer"
              className="hover:text-fg"
            >
              {row.url}
            </a>
          ) : (
            <span className="inline-block rounded bg-bg-elevated-2 px-1.5 py-0.5 font-mono text-[11px] text-fg-muted">
              {row.url}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            onClick={async () => {
              try {
                await api.retranscribe(row.id);
                await onRefresh();
              } catch (e) {
                toast.error(`Re-transcribe failed: ${(e as Error).message}`);
              }
            }}
            className="bg-bg-elevated-2 border-border-hairline text-fg"
          >
            Re-transcribe
          </Button>
          <Button
            variant="outline"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(row.error || "");
                toast.success("Error copied");
              } catch (e) {
                toast.error(`Copy failed: ${(e as Error).message}`);
              }
            }}
            className="bg-bg-elevated-2 border-border-hairline text-fg"
          >
            Copy error
          </Button>
          <Button
            variant="outline"
            onClick={() => onDelete(row.id)}
            className="bg-bg-elevated-2 border-border-hairline text-fg hover:text-danger hover:border-danger/50"
          >
            <Trash2 className="w-3.5 h-3.5 mr-1.5" />
            Delete
          </Button>
        </div>
        <pre className="whitespace-pre-wrap m-0 font-mono text-[12px] leading-[1.5] text-danger bg-bg-elevated-2 border border-danger/30 rounded-md p-4 overflow-x-auto">
          {row.error || "(no error message)"}
        </pre>
      </section>
    );
  }

  const handleDownload = async (format: "txt" | "srt" | "vtt" | "pdf") => {
    const safeName = (row.title || "transcript").replace(/[^\w\-]+/g, "_");
    try {
      let blob: Blob;
      if (format === "txt") {
        blob = new Blob([row.text || ""], { type: "text/plain" });
      } else if (format === "srt") {
        blob = new Blob([toSrt(row.segments || [])], { type: "application/x-subrip" });
      } else if (format === "vtt") {
        blob = new Blob([toVtt(row.segments || [])], { type: "text/vtt" });
      } else {
        const { toPdf } = await import("@/lib/pdf");
        blob = toPdf(row.title || row.url, row.url, row.text, row.segments);
      }
      const objectUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objectUrl;
      a.download = `${safeName}.${format}`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (e) {
      toast.error(`Download failed: ${(e as Error).message}`);
    }
  };

  const handleRetranscribe = async () => {
    if (!confirm("Re-run transcription? This will clear the current transcript.")) return;
    try {
      await api.retranscribe(row.id);
      await onRefresh();
    } catch (e) {
      toast.error(`Re-transcribe failed: ${(e as Error).message}`);
    }
  };

  const handleSave = async (text: string) => {
    try {
      await api.updateText(row.id, text);
      toast.success("Edit saved");
      setEditing(false);
      await onRefresh();
    } catch (e) {
      toast.error(`Save failed: ${(e as Error).message}`);
    }
  };

  const handleRename = async (title: string): Promise<boolean> => {
    try {
      await api.updateTitle(row.id, title);
      await onRefresh();
      toast.success("Title updated");
      return true;
    } catch (e) {
      toast.error(`Rename failed: ${(e as Error).message}`);
      return false;
    }
  };

  if (readingMode) {
    return (
      <section className="flex-1 min-h-0 overflow-y-auto">
        <div className="max-w-[720px] mx-auto px-6 py-10">
          <div className="flex items-start justify-between gap-4 mb-8">
            <h2 className="text-[26px] font-semibold tracking-[-0.02em] leading-tight break-all">
              {row.title || row.url}
            </h2>
            <Button
              variant="ghost"
              size="sm"
              onClick={onExitReadingMode}
              className="text-fg-muted hover:text-fg shrink-0"
              aria-label="Exit reading mode"
            >
              Exit (Esc)
            </Button>
          </div>
          <TranscriptView
            segments={row.segments}
            text={row.text}
            readingMode
            visualImages={scopedVisual?.images}
          />
        </div>
      </section>
    );
  }

  return (
    <section className="flex-1 min-h-0 overflow-y-auto">
      <header className="px-6 pt-6 mb-4 space-y-2">
        <EditableTitle
          value={row.title || row.url}
          onSave={handleRename}
          placeholder="Untitled"
          className="text-[22px] font-semibold tracking-[-0.015em] leading-tight"
        />
        <div className="flex items-center gap-2 text-[12px] text-fg-muted">
          {row.duration != null && <span className="font-mono">{fmtTime(row.duration)}</span>}
          {row.duration != null && <span>·</span>}
          {safeSourceUrl ? (
            <a
              href={safeSourceUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-fg-muted hover:text-fg"
            >
              source
              <ExternalLink className="w-3 h-3" />
            </a>
          ) : (
            <span
              className="inline-flex max-w-[320px] items-center truncate rounded border border-border-hairline bg-bg-elevated-2 px-1.5 py-0.5 font-mono text-[11px] text-fg-muted"
              title={row.url}
            >
              {row.url}
            </span>
          )}
        </div>
        <TagPicker
          transcriptId={row.id}
          tags={row.tags || []}
          onChanged={() => {
            onRefresh();
            window.dispatchEvent(new CustomEvent("whisker:tags-changed"));
          }}
        />
      </header>
      {!editing && (
        <DetailToolbar
          onCopy={handleCopy}
          onDownload={handleDownload}
          onEdit={() => setEditing(true)}
          onRetranscribe={handleRetranscribe}
          onGenerateVisuals={handleGenerateVisuals}
          onExportVisuals={handleVisualExport}
          visualStatus={visualStatus}
          visualImageCount={scopedVisual?.images.length ?? 0}
          visualLoading={visualLoading}
          visualExporting={visualExporting}
          onAskClaude={() => setAskOpen((v) => !v)}
          askClaudeActive={askOpen}
          onAskMedia={() => setMediaAskOpen((value) => !value)}
          askMediaActive={mediaAskOpen}
          onDelete={() => onDelete(row.id)}
        />
      )}
      <div className="px-6 pb-6 mt-4">
        {!editing && (visualStatus === "pending" || visualStatus === "processing") && (
          <div className="mb-3 flex items-center gap-2 rounded-md border border-border-hairline bg-bg-elevated-2 px-3 py-2 text-[12px] text-fg-muted">
            <Images className="h-3.5 w-3.5 shrink-0" />
            {scopedVisual?.phase || "Selecting useful screenshots and matching them to the transcript..."}
          </div>
        )}
        {!editing && (visualStatus === "error" || scopedVisualRequestError) && (
          <div className="mb-3 rounded-md border border-danger/30 bg-bg-elevated-2 px-3 py-2.5 text-[12px]">
            <div className="font-medium text-danger">Visual transcript failed</div>
            <div className="mt-1 break-words text-fg-muted">
              {scopedVisual?.error || scopedVisualRequestError}
            </div>
            <Button
              variant="outline"
              size="sm"
              onClick={handleGenerateVisuals}
              className="mt-2 h-7 border-border-hairline bg-bg-base text-fg"
            >
              Retry visuals
            </Button>
          </div>
        )}
        {!editing && scopedVisual?.warning && (
          <div className="mb-3 rounded-md border border-border-hairline bg-bg-elevated-2 px-3 py-2 text-[12px] text-fg-muted">
            {scopedVisual.warning}
          </div>
        )}
        {!editing && scopedVisualExport && (
          <div className="mb-3 rounded-md border border-border-strong bg-bg-elevated-2 p-3">
            <div className="text-[12px] font-medium text-fg-brightest">
              Visual transcript saved
            </div>
            <div className="mt-1 break-all font-mono text-[11px] text-fg-muted">
              {scopedVisualExport.markdown_path}
            </div>
            <div className="mt-2 flex flex-wrap gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => copyVisualExport("prompt")}
                className="h-7 border-border-hairline bg-bg-base text-fg"
              >
                <Copy className="mr-1.5 h-3.5 w-3.5" />
                Copy prompt for Codex or Claude
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={() => copyVisualExport("path")}
                className="h-7 border-border-hairline bg-bg-base text-fg"
              >
                Copy path
              </Button>
            </div>
          </div>
        )}
        {!editing && askOpen && (
          <AskClaudePanel
            transcriptId={row.id}
            status={claudeStatus}
            onClose={() => setAskOpen(false)}
            onUsageChanged={() =>
              window.dispatchEvent(new CustomEvent("whisker:claude-usage-changed"))
            }
          />
        )}
        {!editing && mediaAskOpen && (
          <MediaAskPanel
            transcriptId={row.id}
            sourceUrl={row.url}
            canSeekPlayer={Boolean(row.audio_path)}
            onSeekPlayer={seekAudio}
            onClose={() => setMediaAskOpen(false)}
          />
        )}
        {!editing && row.audio_path && (
          <div className="mb-3">
            <AudioPlayer
              key={row.id}
              src={`/api/transcripts/${row.id}/audio`}
              audioRef={audioRef}
              onTimeUpdate={setCurrentTime}
            />
          </div>
        )}
        {editing ? (
          <EditView
            key={row.id}
            initial={row.text || ""}
            onSave={handleSave}
            onCancel={() => setEditing(false)}
          />
        ) : (
          <TranscriptView
            segments={row.segments}
            text={row.text}
            onTimestampClick={row.audio_path ? seekAudio : undefined}
            currentTime={row.audio_path ? currentTime : undefined}
            highlightQuery={
              searchHighlight && searchHighlight.id === row.id
                ? searchHighlight.query
                : undefined
            }
            visualImages={scopedVisual?.images}
          />
        )}
      </div>
    </section>
  );
}
