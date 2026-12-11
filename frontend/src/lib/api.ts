import type {
  AppSettings,
  ApplyRulesSummary,
  PlaylistPreview,
  PlaylistSubmitResult,
  SearchHit,
  Tag,
  TagRule,
  TagWithCount,
  TranscribeResponse,
  Transcript,
  TranscriptRow,
  VisualTranscriptExport,
  VisualTranscriptResult,
  MediaAskResult,
} from "./types";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!(init?.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const res = await fetch(path, {
    ...init,
    headers,
  });
  if (!res.ok) {
    const body = await res.text();
    let message = body;
    try {
      const parsed = JSON.parse(body) as { detail?: unknown; error?: unknown; message?: unknown };
      const candidate = parsed.detail ?? parsed.error ?? parsed.message;
      if (typeof candidate === "string") message = candidate;
    } catch {
      // Keep a plain-text server response as-is.
    }
    throw new Error(message ? `${res.status} ${message}` : `${res.status} Request failed`);
  }
  if (res.status === 204) return null as T;
  const ctype = res.headers.get("content-type") || "";
  return ctype.includes("application/json") ? ((await res.json()) as T) : (null as T);
}

export const api = {
  listTranscripts: (signal?: AbortSignal) =>
    request<TranscriptRow[]>("/api/transcripts", { signal }),
  getTranscript: (id: number, signal?: AbortSignal) =>
    request<Transcript>(`/api/transcripts/${id}`, { signal }),
  searchTranscripts: (q: string, limit = 40, options?: { signal?: AbortSignal }) =>
    request<SearchHit[]>(
      `/api/transcripts/search?q=${encodeURIComponent(q)}&limit=${limit}`,
      { signal: options?.signal }
    ),
  createTranscription: (url: string, force = false, visual_mode = false) =>
    request<TranscribeResponse>("/api/transcribe", {
      method: "POST",
      body: JSON.stringify({ url, force, visual_mode }),
    }),
  transcribeFile: (path: string, title?: string, visual_mode = false) =>
    request<TranscribeResponse>("/api/transcribe-file", {
      method: "POST",
      body: JSON.stringify({ path, title, visual_mode }),
    }),
  deleteTranscript: (id: number) =>
    request<null>(`/api/transcripts/${id}`, { method: "DELETE" }),
  updateText: (id: number, text: string) =>
    request<null>(`/api/transcripts/${id}/text`, {
      method: "PATCH",
      body: JSON.stringify({ text }),
    }),
  updateTitle: (id: number, title: string) =>
    request<null>(`/api/transcripts/${id}/title`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    }),
  retranscribe: (id: number) =>
    request<null>(`/api/transcripts/${id}/retranscribe`, { method: "POST" }),
  retranscribeAllErrored: () =>
    request<{ queued: number }>("/api/transcripts/retranscribe-errored", {
      method: "POST",
    }),
  getVisualTranscript: (id: number, signal?: AbortSignal) =>
    request<VisualTranscriptResult>(`/api/transcripts/${id}/visual`, { signal }),
  generateVisualTranscript: (id: number) =>
    request<VisualTranscriptResult>(`/api/transcripts/${id}/visual`, {
      method: "POST",
    }),
  exportVisualTranscript: (id: number) =>
    request<VisualTranscriptExport>(`/api/transcripts/${id}/visual-export`, {
      method: "POST",
    }),
  listTags: () => request<TagWithCount[]>("/api/tags"),
  createTag: (name: string) =>
    request<Tag>("/api/tags", {
      method: "POST",
      body: JSON.stringify({ name }),
    }),
  deleteTag: (id: number) =>
    request<{ ok: true }>(`/api/tags/${id}`, { method: "DELETE" }),
  setTranscriptTags: (id: number, tag_ids: number[]) =>
    request<{ ok: true }>(`/api/transcripts/${id}/tags`, {
      method: "PUT",
      body: JSON.stringify({ tag_ids }),
    }),
  listTagRules: () => request<TagRule[]>("/api/tag-rules"),
  createTagRule: (tag_id: number, keyword: string) =>
    request<TagRule>("/api/tag-rules", {
      method: "POST",
      body: JSON.stringify({ tag_id, keyword }),
    }),
  deleteTagRule: (id: number) =>
    request<{ ok: true }>(`/api/tag-rules/${id}`, { method: "DELETE" }),
  applyTagRulesToAll: () =>
    request<ApplyRulesSummary>("/api/tag-rules/apply-all", { method: "POST" }),
  previewPlaylist: (url: string) =>
    request<PlaylistPreview>("/api/playlist/preview", {
      method: "POST",
      body: JSON.stringify({ url }),
    }),
  submitPlaylist: (urls: string[], tag_name?: string, visual_mode = false) =>
    request<PlaylistSubmitResult>("/api/playlist/submit", {
      method: "POST",
      body: JSON.stringify({ urls, tag_name, visual_mode }),
    }),
  getSettings: () => request<AppSettings>("/api/settings"),
  updateSettings: (body: { model: string; device: string; compute: string }) =>
    request<AppSettings>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  modelStatus: (signal?: AbortSignal) =>
    request<{
      state: "idle" | "loading" | "ready" | "error";
      model: string | null;
      device: string | null;
      started_at: number | null;
      ready_at: number | null;
      error: string | null;
      bytes_on_disk: number;
    }>("/api/model-status", { signal }),
  preloadModel: () =>
    request<{ ok: boolean; already?: "loading" }>("/api/model-preload", { method: "POST" }),
  mediaStatus: () => request<{ configured: boolean }>("/api/media/status"),
  saveMediaKey: (apiKey: string, signal?: AbortSignal) =>
    request<{ configured: true }>("/api/media/key", {
      method: "PUT",
      body: JSON.stringify({ api_key: apiKey }),
      signal,
    }),
  clearMediaKey: () => request<null>("/api/media/key", { method: "DELETE" }),
  askMedia: ({
    question,
    apiKey,
    url,
    file,
    sessionId,
    playbackSeconds,
    mode,
    turnContent,
    signal,
  }: {
    question: string;
    apiKey?: string;
    url?: string;
    file?: File;
    sessionId?: number;
    playbackSeconds?: number;
    mode?: string;
    turnContent?: string;
    signal?: AbortSignal;
  }) => {
    const form = new FormData();
    form.set("question", question);
    if (apiKey) form.set("api_key", apiKey);
    if (url) form.set("url", url);
    if (file) form.set("file", file);
    if (sessionId != null) form.set("session_id", String(sessionId));
    if (playbackSeconds != null) form.set("playback_seconds", String(playbackSeconds));
    if (mode) form.set("mode", mode);
    if (turnContent) form.set("turn_content", turnContent);
    return request<MediaAskResult>("/api/media/ask", {
      method: "POST",
      body: form,
      signal,
    });
  },
  uploadStudioMedia: (sessionId: number, file: File) => {
    const form = new FormData();
    form.set("file", file);
    return request<{ ok: true; size: number }>(`/api/studio/sessions/${sessionId}/media`, {
      method: "PUT",
      body: form,
    });
  },
  transcribeStudioSession: (sessionId: number) =>
    request<TranscribeResponse>(`/api/studio/sessions/${sessionId}/transcribe`, {
      method: "POST",
    }),
};

const PLAYLIST_URL_PATTERNS: RegExp[] = [
  /[?&]list=/i, // YouTube playlist
  /youtube\.com\/(c|channel|@)[\w\-.]+/i, // YouTube channel
  /youtube\.com\/playlist/i,
  /youtube\.com\/results\?/i, // search results (still let yt-dlp try)
];

export function looksLikePlaylist(url: string): boolean {
  return PLAYLIST_URL_PATTERNS.some((re) => re.test(url));
}
