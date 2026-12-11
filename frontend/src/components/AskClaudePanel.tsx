import { useEffect, useRef, useState } from "react";
import { Sparkles, X, AlertCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { modKey } from "@/lib/platform";
import {
  claudeApi,
  estimateCostCents,
  formatTokens,
  MODEL_LABELS,
  type ClaudeModel,
  type ClaudeAskResponse,
  type ClaudeStatus,
} from "@/lib/claude";

const DEFAULT_INSTRUCTION_PLACEHOLDER =
  "Summarize this in 3 to 5 bullets with timestamps, or ask anything else about the video.";

const FALLBACK_MODELS = Object.keys(MODEL_LABELS) as ClaudeModel[];

interface Props {
  transcriptId: number;
  status: ClaudeStatus | null;
  onClose: () => void;
  onUsageChanged: () => void;
}

export function AskClaudePanel({
  transcriptId,
  status,
  onClose,
  onUsageChanged,
}: Props) {
  const [instruction, setInstruction] = useState("");
  const [model, setModel] = useState<ClaudeModel>(
    status?.default_model || "claude-sonnet-4-6"
  );
  const modelTouchedRef = useRef(false);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<ClaudeAskResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const transcriptIdRef = useRef(transcriptId);
  transcriptIdRef.current = transcriptId;

  useEffect(() => {
    textareaRef.current?.focus();
  }, []);

  useEffect(() => {
    if (status?.default_model && !modelTouchedRef.current) {
      setModel(status.default_model);
    }
  }, [status?.default_model]);

  useEffect(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setLoading(false);
    setResult(null);
    setError(null);
  }, [transcriptId]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const notConfigured = status && !status.configured;

  const submit = async () => {
    if (loading) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const reqTranscriptId = transcriptId;

    setLoading(true);
    setError(null);
    try {
      const res = await claudeApi.ask(
        reqTranscriptId,
        instruction.trim() || null,
        model,
        controller.signal
      );
      if (
        controller.signal.aborted ||
        abortRef.current !== controller ||
        transcriptIdRef.current !== reqTranscriptId
      ) {
        return;
      }
      setResult(res);
      onUsageChanged();
    } catch (e) {
      if (
        controller.signal.aborted ||
        abortRef.current !== controller ||
        transcriptIdRef.current !== reqTranscriptId
      ) {
        return;
      }
      setError((e as Error).message);
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
        setLoading(false);
      }
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
      e.preventDefault();
      void submit();
    }
  };

  const availableModels =
    status?.models && status.models.length > 0 ? status.models : FALLBACK_MODELS;

  return (
    <div className="mt-3 bg-bg-elevated-2 border border-border-hairline rounded-[var(--radius-md)] overflow-hidden">
      <div className="flex items-center justify-between px-4 py-2.5 border-b border-border-hairline">
        <div className="flex items-center gap-2 text-[13px] font-medium text-fg">
          <Sparkles className="w-3.5 h-3.5" />
          Ask Claude
        </div>
        <button
          type="button"
          onClick={onClose}
          className="w-6 h-6 inline-flex items-center justify-center rounded text-fg-subtle hover:text-fg hover:bg-[var(--surface-hover)]"
          aria-label="Close"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      </div>

      {notConfigured && (
        <div className="px-4 py-3 flex items-start gap-2 text-[12px] text-fg-muted border-b border-border-hairline">
          <AlertCircle className="w-3.5 h-3.5 mt-0.5 shrink-0 text-danger" />
          <div>
            <div className="text-fg mb-1">Claude Code CLI not found.</div>
            Whisker shells out to the <code className="font-mono">claude</code> CLI so requests
            use your Claude plan (no API key). Install Claude Code and run{" "}
            <code className="font-mono">claude login</code>, then restart the
            Whisker backend.
          </div>
        </div>
      )}

      <div className="p-4 space-y-3">
        <Textarea
          ref={textareaRef}
          value={instruction}
          onChange={(e) => setInstruction(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={DEFAULT_INSTRUCTION_PLACEHOLDER}
          rows={2}
          className="resize-none bg-bg-base border-border-hairline text-[13px]"
          disabled={loading || Boolean(notConfigured)}
        />
        <div className="flex items-center gap-2">
          <label className="text-[11px] text-fg-subtle uppercase tracking-[0.08em]">
            Model
          </label>
          <select
            value={model}
            onChange={(e) => {
              modelTouchedRef.current = true;
              setModel(e.target.value as ClaudeModel);
            }}
            className="h-8 bg-bg-base border border-border-hairline rounded-md px-2 text-[12px] text-fg focus:outline-none focus:border-border-strong"
            disabled={loading || Boolean(notConfigured)}
          >
            {availableModels.map((m) => (
              <option key={m} value={m}>
                {MODEL_LABELS[m]}
              </option>
            ))}
          </select>
          <div className="flex-1" />
          <span className="text-[11px] text-fg-subtle">{modKey}Enter to send</span>
          <Button
            onClick={() => void submit()}
            disabled={loading || Boolean(notConfigured)}
            className="h-8 px-3 bg-fg-brightest text-[#0a0a0a] hover:bg-fg-muted font-semibold"
          >
            {loading ? "Thinking..." : "Send"}
          </Button>
        </div>

        {error && (
          <div className="text-[12px] text-danger border border-danger/40 rounded-md px-3 py-2">
            {error}
          </div>
        )}

        {result && (
          <div className="space-y-2">
            <pre className="whitespace-pre-wrap m-0 font-sans text-[13px] leading-[1.6] text-fg bg-bg-base border border-border-hairline rounded-md p-3">
              {result.response}
            </pre>
            <div className="text-[11px] text-fg-subtle flex items-center gap-3 flex-wrap">
              <span>{MODEL_LABELS[result.model]}</span>
              <span>·</span>
              <span>
                {formatTokens(
                  result.usage.input_tokens +
                    result.usage.cache_creation_input_tokens +
                    result.usage.cache_read_input_tokens
                )}{" "}
                in · {formatTokens(result.usage.output_tokens)} out
              </span>
              {result.usage.cache_read_input_tokens > 0 && (
                <>
                  <span>·</span>
                  <span className="text-fg-muted">
                    {formatTokens(result.usage.cache_read_input_tokens)} cached
                    hit (90% off)
                  </span>
                </>
              )}
              <span>·</span>
              <span>
                ~${(estimateCostCents(result.model, result.usage) / 100).toFixed(4)}
              </span>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
