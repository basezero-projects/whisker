import { useCallback, useEffect, useState } from "react";
import { Sparkles } from "lucide-react";
import { claudeApi, formatTokens, type ClaudeUsageSummary } from "@/lib/claude";

const POLL_MS = 60_000;

export function TokenUsageBadge() {
  const [summary, setSummary] = useState<ClaudeUsageSummary | null>(null);
  const [tooltip, setTooltip] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const data = await claudeApi.usage();
      setSummary(data);
    } catch {
      /* ignore */
    }
  }, []);

  useEffect(() => {
    refresh();
    const id = window.setInterval(refresh, POLL_MS);
    const onChanged = () => refresh();
    window.addEventListener("whisker:claude-usage-changed", onChanged);
    return () => {
      window.clearInterval(id);
      window.removeEventListener("whisker:claude-usage-changed", onChanged);
    };
  }, [refresh]);

  if (!summary || summary.today.n === 0) return null;

  const today = summary.today;
  const totalToday =
    today.input_tokens +
    today.output_tokens +
    today.cache_creation_input_tokens +
    today.cache_read_input_tokens;

  return (
    <div
      className="relative"
      onMouseEnter={() => setTooltip(true)}
      onMouseLeave={() => setTooltip(false)}
    >
      <div className="pointer-events-auto inline-flex items-center gap-1.5 h-6 px-2 text-[10px] uppercase tracking-[0.06em] text-fg-muted rounded-full border border-border-hairline">
        <Sparkles className="w-3 h-3" />
        {formatTokens(totalToday)} today
      </div>
      {tooltip && (
        <div className="absolute top-full right-0 mt-1 min-w-[220px] bg-bg-elevated-2 border border-border-hairline rounded-md p-3 text-[11px] text-fg-muted z-50 shadow-lg pointer-events-auto">
          <div className="text-fg text-[12px] font-medium mb-2">Claude usage</div>
          <Row label="Today" data={today} />
          <Row label="Last 30 days" data={summary.last_30_days} />
          <Row label="All-time" data={summary.all_time} />
        </div>
      )}
    </div>
  );
}

function Row({
  label,
  data,
}: {
  label: string;
  data: ClaudeUsageSummary["today"];
}) {
  const total =
    data.input_tokens +
    data.output_tokens +
    data.cache_creation_input_tokens +
    data.cache_read_input_tokens;
  return (
    <div className="flex items-center justify-between gap-4 py-0.5">
      <span>{label}</span>
      <span className="font-mono text-fg">
        {formatTokens(total)} · {data.n} req
      </span>
    </div>
  );
}
