import { useEffect, useId, useRef, useState } from "react";
import {
  AlertCircle,
  ExternalLink,
  KeyRound,
  LoaderCircle,
  Sparkles,
  Upload,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import { fmtTime } from "@/lib/format";
import { keyStorageLabel, localDeviceLabel, modKey } from "@/lib/platform";
import { publishMediaKeyStatus, useMediaKeyStatus } from "@/hooks/useMediaKeyStatus";
import type { MediaAskResult } from "@/lib/types";

const MEDIA_ACCEPT = [
  ".mp3",
  ".wav",
  ".m4a",
  ".aac",
  ".flac",
  ".ogg",
  ".opus",
  ".mp4",
  ".mov",
  ".webm",
  ".avi",
  ".mpeg",
  ".mpg",
].join(",");

function youtubeVideoId(value: string): string | null {
  try {
    const url = new URL(value);
    if (url.protocol !== "https:") return null;
    const host = url.hostname.toLowerCase().replace(/^www\./, "");
    const path = url.pathname.replace(/\/$/, "");
    let id: string | null = null;
    if (host === "youtu.be") {
      id = path.slice(1);
    } else if (host === "youtube.com" || host === "m.youtube.com") {
      id = path === "/watch" ? url.searchParams.get("v") : path.match(/^\/(?:shorts|live|embed)\/([^/]+)$/)?.[1] ?? null;
    }
    return id && /^[a-zA-Z0-9_-]{11}$/.test(id) ? id : null;
  } catch {
    return null;
  }
}

function youtubeUrlAt(sourceUrl: string, seconds: number): string {
  const url = new URL("https://www.youtube.com/watch");
  url.searchParams.set("v", youtubeVideoId(sourceUrl)!);
  url.searchParams.set("t", `${Math.max(0, Math.floor(seconds))}s`);
  return url.toString();
}

interface Props {
  transcriptId: number | null;
  sourceUrl: string;
  canSeekPlayer: boolean;
  onSeekPlayer: (seconds: number) => void;
  onClose: () => void;
}

export function MediaAskPanel({
  transcriptId,
  sourceUrl,
  canSeekPlayer,
  onSeekPlayer,
  onClose,
}: Props) {
  const inputId = useId();
  const keyId = useId();
  const sourceId = useId();
  const questionId = useId();
  const questionRef = useRef<HTMLTextAreaElement>(null);
  const localMediaRef = useRef<HTMLMediaElement | null>(null);
  const requestRef = useRef<AbortController | null>(null);
  const requestNumberRef = useRef(0);
  const initialYoutubeSource = youtubeVideoId(sourceUrl) ? sourceUrl : "";
  const { configured, checkFailed, retry: retryKeyStatus } = useMediaKeyStatus();
  const [question, setQuestion] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [sourceInput, setSourceInput] = useState(initialYoutubeSource);
  const [file, setFile] = useState<File | null>(null);
  const [fileUrl, setFileUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<MediaAskResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const youtubeSource = youtubeVideoId(sourceInput.trim()) ? sourceInput.trim() : null;

  useEffect(() => {
    questionRef.current?.focus();
  }, []);

  useEffect(() => {
    requestRef.current?.abort();
    requestNumberRef.current += 1;
    setFile(null);
    setSourceInput(initialYoutubeSource);
    setQuestion("");
    setApiKey("");
    setResult(null);
    setError(null);
    setLoading(false);
  }, [initialYoutubeSource, transcriptId]);

  useEffect(() => () => requestRef.current?.abort(), []);

  useEffect(() => {
    if (!file) {
      setFileUrl(null);
      return;
    }
    const nextUrl = URL.createObjectURL(file);
    setFileUrl(nextUrl);
    return () => URL.revokeObjectURL(nextUrl);
  }, [file]);

  const submit = async () => {
    const trimmedQuestion = question.trim();
    const keyForRequest = apiKey.trim();
    if (!trimmedQuestion || loading) return;
    if (!file && !youtubeSource) {
      setError("Enter a complete HTTPS YouTube video link or choose the original media file.");
      return;
    }
    if (configured === null) {
      setError(checkFailed
        ? "Could not check your Gemini setup. Press Retry and try again."
        : "Still checking Gemini setup. Try again in a moment.");
      return;
    }
    if (configured === false && !keyForRequest) {
      setError(`Enter your Gemini API key. Whisker will save it securely on ${localDeviceLabel}.`);
      return;
    }

    requestRef.current?.abort();
    const controller = new AbortController();
    requestRef.current = controller;
    const requestNumber = ++requestNumberRef.current;
    setLoading(true);
    setResult(null);
    setError(null);
    try {
      if (configured === false) {
        await api.saveMediaKey(keyForRequest, controller.signal);
        if (controller.signal.aborted || requestNumber !== requestNumberRef.current) return;
        setApiKey("");
        publishMediaKeyStatus(true);
      }
      const response = await api.askMedia({
        question: trimmedQuestion,
        file: file || undefined,
        url: file ? undefined : youtubeSource || undefined,
        signal: controller.signal,
      });
      if (requestNumber === requestNumberRef.current) setResult(response);
    } catch (caught) {
      if (controller.signal.aborted || requestNumber !== requestNumberRef.current) return;
      setError((caught as Error).message);
    } finally {
      if (requestNumber === requestNumberRef.current) {
        setLoading(false);
        requestRef.current = null;
      }
    }
  };

  const handleKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      void submit();
    }
  };

  const openTimestamp = (seconds: number) => {
    if (!file && youtubeSource) {
      window.open(youtubeUrlAt(youtubeSource, seconds), "_blank", "noopener,noreferrer");
      return;
    }
    if (file && localMediaRef.current) {
      localMediaRef.current.currentTime = seconds;
      void localMediaRef.current.play().catch(() => {});
      return;
    }
    if (canSeekPlayer) onSeekPlayer(seconds);
  };

  const timestampsAreClickable =
    (!file && Boolean(youtubeSource)) || (Boolean(file) && Boolean(fileUrl)) || canSeekPlayer;
  const fileIsVideo = Boolean(
    file && (file.type.startsWith("video/") || /\.(mp4|mov|webm|avi|mpeg|mpg)$/i.test(file.name))
  );

  return (
    <section className="mt-3 overflow-hidden rounded-[var(--radius-md)] border border-border-hairline bg-bg-elevated-2">
      <div className="flex items-center justify-between border-b border-border-hairline px-4 py-2.5">
        <div className="flex items-center gap-2 text-[13px] font-medium text-fg">
          <Sparkles className="h-3.5 w-3.5" />
          Ask Gemini about this media
        </div>
        <button
          type="button"
          onClick={onClose}
          className="inline-flex h-6 w-6 items-center justify-center rounded text-fg-subtle hover:bg-[var(--surface-hover)] hover:text-fg"
          aria-label="Close media question panel"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>

      <div className="space-y-3 p-4">
        <div className="rounded-md border border-border-hairline bg-bg-base px-3 py-2.5 text-[12px] text-fg-muted">
          {file ? (
            <div className="flex items-center justify-between gap-3">
              <span className="min-w-0 truncate text-fg">{file.name}</span>
              <button
                type="button"
                onClick={() => {
                  setFile(null);
                  setResult(null);
                  setError(null);
                }}
                disabled={loading}
                className="shrink-0 text-fg-subtle hover:text-fg disabled:cursor-not-allowed disabled:opacity-50"
              >
                Use another source
              </button>
            </div>
          ) : (
            <label
              htmlFor={inputId}
              className={`flex items-center gap-2 text-fg ${
                loading ? "cursor-not-allowed opacity-50" : "cursor-pointer hover:text-fg-brightest"
              }`}
            >
              <Upload className="h-3.5 w-3.5" />
              {sourceInput.trim() ? "Choose a local file instead" : "Choose the original audio or video file"}
            </label>
          )}
          <input
            id={inputId}
            type="file"
            accept={MEDIA_ACCEPT}
            className="sr-only"
            disabled={loading}
            onChange={(event) => {
              setFile(event.target.files?.[0] || null);
              setResult(null);
              setError(null);
              event.target.value = "";
            }}
          />
        </div>

        {!file && (
          <div className="space-y-1.5">
            <label htmlFor={sourceId} className="text-[11px] font-medium text-fg-muted">
              YouTube URL
            </label>
            <Input
              id={sourceId}
              type="url"
              value={sourceInput}
              onChange={(event) => {
                setSourceInput(event.target.value);
                setResult(null);
                setError(null);
              }}
              placeholder="https://www.youtube.com/watch?v=..."
              className="h-9 border-border-hairline bg-bg-base text-[12px]"
              disabled={loading}
              aria-invalid={Boolean(sourceInput.trim()) && !youtubeSource}
              aria-describedby={`${sourceId}-hint`}
            />
            <div
              id={`${sourceId}-hint`}
              className={`text-[11px] ${
                sourceInput.trim() && !youtubeSource ? "text-danger" : "text-fg-subtle"
              }`}
            >
              {sourceInput.trim() && !youtubeSource
                ? "Enter a complete HTTPS YouTube video link."
                : "Paste a public YouTube video link, or choose a local file above."}
            </div>
          </div>
        )}

        {file && fileUrl && (
          fileIsVideo ? (
            <video
              ref={(element) => { localMediaRef.current = element; }}
              src={fileUrl}
              controls
              preload="metadata"
              className="max-h-64 w-full rounded-md border border-border-hairline bg-black"
            />
          ) : (
            <audio
              ref={(element) => { localMediaRef.current = element; }}
              src={fileUrl}
              controls
              preload="metadata"
              className="w-full"
            />
          )
        )}

        <p className="text-[11px] leading-relaxed text-fg-subtle">
          Google receives the selected media and your question. Free API keys have limited quota,
          and Google may use free-tier requests to improve its products.
        </p>

        {configured === null && checkFailed && (
          <p className="flex items-center gap-2 text-[11px] text-danger">
            Could not check your Gemini setup.
            <button type="button" onClick={() => void retryKeyStatus()} className="underline hover:text-fg">Retry</button>
          </p>
        )}

        {configured === false && (
          <div className="space-y-1.5">
            <label htmlFor={keyId} className="flex items-center gap-1.5 text-[11px] font-medium text-fg-muted">
              <KeyRound className="h-3.5 w-3.5" />
              Gemini API key
            </label>
            <Input
              id={keyId}
              type="password"
              value={apiKey}
              onChange={(event) => setApiKey(event.target.value)}
              onKeyDown={handleKeyDown}
              autoComplete="off"
              spellCheck={false}
              placeholder={`Saved securely on ${localDeviceLabel}`}
              className="h-9 border-border-hairline bg-bg-base font-mono text-[12px]"
              disabled={loading}
            />
            <p className="text-[11px] leading-relaxed text-fg-subtle">
              Enter it once. Whisker stores it in {keyStorageLabel} and uses it for future media questions.
            </p>
          </div>
        )}

        <div className="space-y-1.5">
          <label htmlFor={questionId} className="block text-[11px] font-medium text-fg-muted">
            Question
          </label>
          <Textarea
            id={questionId}
            ref={questionRef}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="What happens at each major change? Include timestamps."
            rows={3}
            maxLength={4000}
            className="resize-none border-border-hairline bg-bg-base text-[13px]"
            disabled={loading}
          />
        </div>

        <div className="flex items-center justify-between gap-3">
          <span className="text-[11px] text-fg-subtle">{modKey}Enter to send</span>
          <Button
            onClick={() => void submit()}
            disabled={
              loading || !question.trim() || configured === null || (!file && !youtubeSource)
            }
            className="h-8 bg-fg-brightest px-3 font-semibold text-[#0a0a0a] hover:bg-fg-muted"
          >
            {loading && <LoaderCircle className="mr-1.5 h-3.5 w-3.5 animate-spin" />}
            {loading ? "Watching..." : "Ask media"}
          </Button>
        </div>

        {error && (
          <div role="alert" className="flex items-start gap-2 rounded-md border border-danger/40 px-3 py-2 text-[12px] text-danger">
            <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span className="break-words">{error}</span>
          </div>
        )}

        {result && (
          <div className="space-y-3" aria-live="polite">
            <div className="whitespace-pre-wrap rounded-md border border-border-hairline bg-bg-base p-3 text-[13px] leading-[1.6] text-fg">
              {result.answer}
            </div>
            {result.timestamps.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {result.timestamps.map((timestamp, index) => {
                  const label = `${fmtTime(timestamp.seconds)} ${timestamp.label}`;
                  return timestampsAreClickable ? (
                    <button
                      key={`${timestamp.seconds}-${index}`}
                      type="button"
                      onClick={() => openTimestamp(timestamp.seconds)}
                      className="inline-flex items-center gap-1.5 rounded-md border border-border-hairline bg-bg-base px-2.5 py-1.5 text-left text-[11px] text-fg-muted hover:border-border-strong hover:text-fg"
                      title={file ? "Play from this point" : "Open YouTube at this point"}
                    >
                      {label}
                      {!file && youtubeSource && <ExternalLink className="h-3 w-3 shrink-0" />}
                    </button>
                  ) : (
                    <span
                      key={`${timestamp.seconds}-${index}`}
                      className="rounded-md border border-border-hairline bg-bg-base px-2.5 py-1.5 text-[11px] text-fg-muted"
                    >
                      {label}
                    </span>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
