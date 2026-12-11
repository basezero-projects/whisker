import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { toast } from "sonner";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";
import { isValidHttpUrl, parseUrls } from "@/lib/format";
import { modKey } from "@/lib/platform";
import { cn } from "@/lib/utils";

interface Props {
  onSubmit: (urls: string[]) => Promise<boolean | void> | boolean | void;
  visualMode: boolean;
  onVisualModeChange: (enabled: boolean) => void;
  disabled?: boolean;
  className?: string;
}

export interface UrlBarHandle {
  focus: () => void;
}

export const UrlBar = forwardRef<UrlBarHandle, Props>(function UrlBar(
  { onSubmit, visualMode, onVisualModeChange, disabled, className },
  ref
) {
  const [value, setValue] = useState("");
  const [multiMode, setMultiMode] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useImperativeHandle(ref, () => ({
    focus: () => {
      if (multiMode) textareaRef.current?.focus();
      else inputRef.current?.focus();
    },
  }));

  useEffect(() => {
    if (multiMode && textareaRef.current) {
      textareaRef.current.style.height = "auto";
      const h = Math.min(textareaRef.current.scrollHeight, 6 * 24);
      textareaRef.current.style.height = `${h}px`;
    }
  }, [value, multiMode]);

  const detected = multiMode ? parseUrls(value) : [];

  const submit = async () => {
    if (disabled || submitting) return;
    let urls: string[];
    if (multiMode) {
      urls = parseUrls(value);
      if (!urls.length) {
        toast.error("Enter at least one valid http:// or https:// URL");
        return;
      }
    } else {
      const trimmed = value.trim();
      if (!trimmed) return;
      if (!isValidHttpUrl(trimmed)) {
        toast.error("Enter a valid http:// or https:// URL");
        return;
      }
      urls = [trimmed];
    }

    setSubmitting(true);
    try {
      const ok = await onSubmit(urls);
      if (ok !== false) {
        setValue("");
        setMultiMode(false);
      }
    } catch (e) {
      toast.error(`Failed: ${(e as Error).message}`);
    } finally {
      setSubmitting(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey && !multiMode) {
      e.preventDefault();
      void submit();
    }
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
      e.preventDefault();
      void submit();
    }
  };

  const handlePaste = (e: React.ClipboardEvent) => {
    const text = e.clipboardData.getData("text") || "";
    const urls = parseUrls(text);
    if (urls.length > 1 || text.includes("\n")) {
      e.preventDefault();
      setValue(text);
      setMultiMode(true);
      setTimeout(() => textareaRef.current?.focus(), 0);
    }
  };

  const isBusy = Boolean(disabled) || submitting;

  return (
    <div className={cn("relative flex items-start gap-2 w-full", className)}>
      <div className="relative flex-1">
        {multiMode ? (
          <Textarea
            ref={textareaRef}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Paste multiple video URLs, one per line"
            className="font-mono text-[13px] leading-6 min-h-[44px] bg-bg-elevated border-border-hairline resize-none"
            disabled={isBusy}
          />
        ) : (
          <Input
            ref={inputRef}
            type="url"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={handleKeyDown}
            onPaste={handlePaste}
            placeholder="Paste any video URL, or multiple URLs (one per line)"
            className="h-11 bg-bg-elevated border-border-hairline pr-14"
            disabled={isBusy}
            autoFocus
          />
        )}
        {!multiMode && (
          <span className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-[10px] text-fg-subtle font-mono px-1.5 py-0.5 rounded border border-border-hairline">
            {modKey}K
          </span>
        )}
      </div>
      <Button
        onClick={() => void submit()}
        disabled={isBusy || !value.trim()}
        className="h-11 px-5 bg-fg-brightest text-[#0a0a0a] hover:bg-fg-muted font-semibold"
      >
        {submitting ? "Queueing..." : "Transcribe"}
      </Button>
      <label
        className="h-11 shrink-0 inline-flex items-center gap-2 rounded-md border border-border-hairline bg-bg-elevated px-3 text-[12px] text-fg-muted cursor-pointer select-none"
        title="Select useful screenshots and match them to the transcript"
      >
        <input
          type="checkbox"
          checked={visualMode}
          onChange={(event) => onVisualModeChange(event.target.checked)}
          disabled={isBusy}
          className="h-3.5 w-3.5 accent-white"
        />
        Visual transcript
      </label>
      {multiMode && (
        <span className="absolute text-[11px] text-fg-muted mt-[52px]">
          {detected.length} URL{detected.length === 1 ? "" : "s"} detected · will queue sequentially
        </span>
      )}
    </div>
  );
});
