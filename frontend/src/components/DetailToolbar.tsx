import { useEffect, useRef, useState } from "react";
import { AudioLines, Check, ChevronDown, Copy, Download, Edit2, Images, LoaderCircle, RefreshCw, Sparkles, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { modKey, shiftKey } from "@/lib/platform";
import { cn } from "@/lib/utils";
import type { VisualTranscriptStatus } from "@/lib/types";

export type CopyVariant = "plain" | "timestamps" | "markdown";
export type DownloadFormat = "txt" | "srt" | "vtt" | "pdf";

interface Props {
  onCopy: (variant: CopyVariant) => Promise<boolean | void> | boolean | void;
  onDownload: (format: DownloadFormat) => Promise<void> | void;
  onEdit: () => void;
  onRetranscribe: () => void;
  onGenerateVisuals: () => void;
  onExportVisuals: () => void;
  onAskClaude: () => void;
  onAskMedia: () => void;
  onDelete: () => void;
  visualStatus: VisualTranscriptStatus;
  visualImageCount: number;
  visualLoading?: boolean;
  visualExporting?: boolean;
  askClaudeActive?: boolean;
  askMediaActive?: boolean;
  className?: string;
}

const COPY_VARIANTS: Array<{ id: CopyVariant; label: string; hint: string }> = [
  { id: "plain", label: "Plain text", hint: `Default · ${modKey}${shiftKey}C` },
  { id: "timestamps", label: "With timestamps", hint: "[0:00] prefix per line" },
  { id: "markdown", label: "As Markdown", hint: "title + source + bolded timestamps" },
];

const COPIED_RESET_MS = 1500;

export function DetailToolbar({
  onCopy,
  onDownload,
  onEdit,
  onRetranscribe,
  onGenerateVisuals,
  onExportVisuals,
  onAskClaude,
  onAskMedia,
  onDelete,
  visualStatus,
  visualImageCount,
  visualLoading,
  visualExporting,
  askClaudeActive,
  askMediaActive,
  className,
}: Props) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [copyMenuOpen, setCopyMenuOpen] = useState(false);
  const [copiedVariant, setCopiedVariant] = useState<CopyVariant | null>(null);
  const copyWrapRef = useRef<HTMLDivElement>(null);
  const downloadWrapRef = useRef<HTMLDivElement>(null);
  const copiedTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (!copyMenuOpen) return;
    const onDown = (e: MouseEvent) => {
      if (!copyWrapRef.current?.contains(e.target as Node)) setCopyMenuOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setCopyMenuOpen(false);
    };
    window.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [copyMenuOpen]);

  useEffect(() => {
    if (!menuOpen) return;
    const onDown = (e: MouseEvent) => {
      if (!downloadWrapRef.current?.contains(e.target as Node)) setMenuOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMenuOpen(false);
    };
    window.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [menuOpen]);

  useEffect(() => {
    return () => {
      if (copiedTimeoutRef.current) clearTimeout(copiedTimeoutRef.current);
    };
  }, []);

  const fireCopy = async (variant: CopyVariant) => {
    const ok = await onCopy(variant);
    if (ok === false) return;
    if (copiedTimeoutRef.current) clearTimeout(copiedTimeoutRef.current);
    setCopiedVariant(variant);
    copiedTimeoutRef.current = setTimeout(() => {
      setCopiedVariant(null);
      copiedTimeoutRef.current = null;
    }, COPIED_RESET_MS);
  };

  const copied = copiedVariant !== null;

  return (
    <div
      className={cn(
        "sticky top-0 z-10 flex flex-wrap gap-2 py-3 px-6 bg-bg-base border-b border-border-hairline",
        className
      )}
    >
      <div className="relative inline-flex" ref={copyWrapRef}>
        <Button
          onClick={() => fireCopy("plain")}
          aria-label="Copy transcript"
          className="bg-fg-brightest text-[#0a0a0a] hover:bg-fg-muted font-semibold h-8 pl-3 pr-2 rounded-r-none"
        >
          {copied ? (
            <>
              <Check className="w-3.5 h-3.5 mr-1.5 text-emerald-500" />
              <span role="status" aria-live="polite">Copied</span>
            </>
          ) : (
            <>
              <Copy className="w-3.5 h-3.5 mr-1.5" />
              Copy transcript
            </>
          )}
        </Button>
        <button
          type="button"
          onClick={() => setCopyMenuOpen((o) => !o)}
          className="h-8 w-7 inline-flex items-center justify-center bg-fg-brightest text-[#0a0a0a] hover:bg-fg-muted font-semibold border-l border-[rgba(0,0,0,0.12)] rounded-r-md"
          aria-label="Copy variants"
        >
          <ChevronDown className="w-3 h-3" />
        </button>
        {copyMenuOpen && (
          <div className="absolute top-full left-0 mt-1 bg-bg-elevated-2 border border-border-hairline rounded-md min-w-[240px] overflow-hidden z-20">
            {COPY_VARIANTS.map((v) => (
              <button
                key={v.id}
                onClick={() => {
                  fireCopy(v.id);
                  setCopyMenuOpen(false);
                }}
                className="block w-full text-left px-3 py-2 text-[13px] text-fg hover:bg-[var(--surface-hover)]"
              >
                <div>{v.label}</div>
                <div className="text-[11px] text-fg-subtle">{v.hint}</div>
              </button>
            ))}
          </div>
        )}
      </div>
      <div className="relative" ref={downloadWrapRef}>
        <Button
          variant="outline"
          onClick={() => setMenuOpen((o) => !o)}
          className="bg-bg-elevated-2 border-border-hairline text-fg h-8 px-3"
        >
          <Download className="w-3.5 h-3.5 mr-1.5" />
          Download
          <ChevronDown className="w-3 h-3 ml-1 opacity-70" />
        </Button>
        {menuOpen && (
          <div className="absolute top-full left-0 mt-1 bg-bg-elevated-2 border border-border-hairline rounded-md min-w-[160px] overflow-hidden z-20">
            {(["txt", "srt", "vtt", "pdf"] as const).map((fmt) => (
              <button
                key={fmt}
                onClick={() => {
                  onDownload(fmt);
                  setMenuOpen(false);
                }}
                className="block w-full text-left px-3 py-2 text-[13px] text-fg hover:bg-[var(--surface-hover)]"
              >
                {fmt === "txt" && "Plain text (.txt)"}
                {fmt === "srt" && "Subtitles (.srt)"}
                {fmt === "vtt" && "Subtitles (.vtt)"}
                {fmt === "pdf" && "PDF (.pdf)"}
              </button>
            ))}
            {visualStatus === "done" && (
              <button
                onClick={() => {
                  onExportVisuals();
                  setMenuOpen(false);
                }}
                disabled={visualExporting}
                className="block w-full border-t border-border-hairline text-left px-3 py-2 text-[13px] text-fg hover:bg-[var(--surface-hover)] disabled:opacity-50"
              >
                {visualExporting
                  ? "Saving visual transcript..."
                  : "Visual transcript (.md + images)"}
              </button>
            )}
          </div>
        )}
      </div>
      <Button
        variant="outline"
        onClick={onGenerateVisuals}
        disabled={visualLoading || visualStatus === "pending" || visualStatus === "processing" || visualStatus === "done"}
        className="bg-bg-elevated-2 border-border-hairline text-fg h-8 px-3"
      >
        {visualStatus === "pending" || visualStatus === "processing" ? (
          <LoaderCircle className="w-3.5 h-3.5 mr-1.5 animate-spin" />
        ) : (
          <Images className="w-3.5 h-3.5 mr-1.5" />
        )}
        {visualLoading && "Checking visuals"}
        {!visualLoading && visualStatus === "none" && "Generate visuals"}
        {visualStatus === "pending" && "Visuals queued"}
        {visualStatus === "processing" && "Finding visuals"}
        {visualStatus === "error" && "Retry visuals"}
        {visualStatus === "done" && `${visualImageCount} visual${visualImageCount === 1 ? "" : "s"}`}
      </Button>
      <Button
        variant="outline"
        onClick={onEdit}
        className="bg-bg-elevated-2 border-border-hairline text-fg h-8 px-3"
      >
        <Edit2 className="w-3.5 h-3.5 mr-1.5" />
        Edit
      </Button>
      <Button
        variant="outline"
        onClick={onRetranscribe}
        className="bg-bg-elevated-2 border-border-hairline text-fg h-8 px-3"
      >
        <RefreshCw className="w-3.5 h-3.5 mr-1.5" />
        Re-transcribe
      </Button>
      <Button
        variant="outline"
        onClick={onAskClaude}
        className={cn(
          "bg-bg-elevated-2 border-border-hairline text-fg h-8 px-3",
          askClaudeActive && "border-border-strong text-fg-brightest"
        )}
      >
        <Sparkles className="w-3.5 h-3.5 mr-1.5" />
        Ask Claude
      </Button>
      <Button
        variant="outline"
        onClick={onAskMedia}
        className={cn(
          "bg-bg-elevated-2 border-border-hairline text-fg h-8 px-3",
          askMediaActive && "border-border-strong text-fg-brightest"
        )}
      >
        <AudioLines className="w-3.5 h-3.5 mr-1.5" />
        Ask media
      </Button>
      <Button
        variant="outline"
        onClick={onDelete}
        className="bg-bg-elevated-2 border-border-hairline text-fg h-8 px-3 hover:text-danger hover:border-danger/50"
      >
        <Trash2 className="w-3.5 h-3.5 mr-1.5" />
        Delete
      </Button>
    </div>
  );
}
