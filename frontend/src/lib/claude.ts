// "Ask Claude" API wrappers.

export type ClaudeModel = "claude-sonnet-4-6" | "claude-opus-4-7";

export interface ClaudeStatus {
  configured: boolean;
  default_model: ClaudeModel;
  max_output_tokens: number;
  models: ClaudeModel[];
}

export interface ClaudeUsage {
  input_tokens: number;
  output_tokens: number;
  cache_creation_input_tokens: number;
  cache_read_input_tokens: number;
}

export interface ClaudeAskResponse {
  response: string;
  model: ClaudeModel;
  usage: ClaudeUsage;
}

export interface ClaudeUsageSummary {
  today: ClaudeUsage & { n: number };
  last_30_days: ClaudeUsage & { n: number };
  all_time: ClaudeUsage & { n: number };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`${res.status}: ${body}`);
  }
  return res.json() as Promise<T>;
}

export const claudeApi = {
  status: () => request<ClaudeStatus>("/api/claude/status"),
  usage: () => request<ClaudeUsageSummary>("/api/claude/usage"),
  ask: (
    id: number,
    instruction: string | null,
    model: ClaudeModel | null,
    signal?: AbortSignal
  ) =>
    request<ClaudeAskResponse>(`/api/transcripts/${id}/ask`, {
      method: "POST",
      body: JSON.stringify({ instruction, model }),
      signal,
    }),
};

export const MODEL_LABELS: Record<ClaudeModel, string> = {
  "claude-sonnet-4-6": "Sonnet 4.6",
  "claude-opus-4-7": "Opus 4.7",
};

// Anthropic prices per 1M tokens (as of skill cache date).
const PRICES: Record<ClaudeModel, { input: number; output: number }> = {
  "claude-sonnet-4-6": { input: 3.0, output: 15.0 },
  "claude-opus-4-7": { input: 5.0, output: 25.0 },
};

export function estimateCostCents(model: ClaudeModel, usage: ClaudeUsage): number {
  const p = PRICES[model];
  const inputBase = usage.input_tokens * p.input;
  const cacheWrite = usage.cache_creation_input_tokens * p.input * 1.25;
  const cacheRead = usage.cache_read_input_tokens * p.input * 0.1;
  const output = usage.output_tokens * p.output;
  // prices are per 1M; convert to cents (÷ 1_000_000 × 100 = ÷ 10_000)
  return (inputBase + cacheWrite + cacheRead + output) / 10_000;
}

export function formatTokens(n: number): string {
  if (n < 1000) return `${n}`;
  if (n < 10_000) return `${(n / 1000).toFixed(1)}k`;
  return `${Math.round(n / 1000)}k`;
}
