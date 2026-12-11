export type StudioMode = "music" | "tutorial" | "transcribe" | "ask";
export type StudioSourceType = "file" | "youtube";

export interface StudioTurn {
  id: number;
  session_id: number;
  role: "user" | "assistant";
  content: string;
  mode: StudioMode;
  playback_seconds: number | null;
  timestamps: Array<{ seconds: number; label: string }>;
  created_at: string;
}

export interface StudioNote {
  id: number;
  session_id: number;
  body: string;
  label: string;
  seconds: number;
  created_at: string;
  updated_at: string;
}

export interface StudioSessionSummary {
  id: number;
  title: string;
  source_type: StudioSourceType;
  source_url: string | null;
  source_label: string;
  mode: StudioMode;
  created_at: string;
  updated_at: string;
}

export type StudioSession = StudioSessionSummary;

export interface StudioSessionDetail {
  session: StudioSession;
  turns: StudioTurn[];
  notes: StudioNote[];
}

export interface CreateStudioSessionInput {
  title: string;
  source_type: StudioSourceType;
  source_url?: string | null;
  source_label: string;
  mode: StudioMode;
}

export interface UpdateStudioSessionInput {
  title?: string;
  mode?: StudioMode;
  source_label?: string;
}

export interface AddStudioTurnInput {
  role: "user" | "assistant";
  content: string;
  playback_seconds?: number | null;
  timestamps?: Array<{ seconds: number; label: string }>;
}

export interface AddStudioNoteInput {
  body: string;
  label: string;
  seconds: number;
}

async function studioRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!(init?.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, { ...init, headers });
  if (!response.ok) {
    const body = await response.text();
    let message = body;
    try {
      const parsed = JSON.parse(body) as { detail?: unknown };
      if (typeof parsed.detail === "string") message = parsed.detail;
    } catch {
      // Preserve a plain-text server response.
    }
    throw new Error(message ? `${response.status} ${message}` : `${response.status} Request failed`);
  }
  if (response.status === 204) return null as T;
  return (await response.json()) as T;
}

export const studioApi = {
  listSessions: () => studioRequest<StudioSessionSummary[]>("/api/studio/sessions"),
  getSession: (sessionId: number) =>
    studioRequest<StudioSessionDetail>(`/api/studio/sessions/${sessionId}`),
  createSession: (input: CreateStudioSessionInput) =>
    studioRequest<StudioSession>("/api/studio/sessions", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  updateSession: (sessionId: number, input: UpdateStudioSessionInput) =>
    studioRequest<StudioSession>(`/api/studio/sessions/${sessionId}`, {
      method: "PATCH",
      body: JSON.stringify(input),
    }),
  deleteSession: (sessionId: number) =>
    studioRequest<null>(`/api/studio/sessions/${sessionId}`, {
      method: "DELETE",
    }),
  addTurn: (sessionId: number, input: AddStudioTurnInput) =>
    studioRequest<StudioTurn>(`/api/studio/sessions/${sessionId}/turns`, {
      method: "POST",
      body: JSON.stringify(input),
    }),
  addNote: (sessionId: number, input: AddStudioNoteInput) =>
    studioRequest<StudioNote>(`/api/studio/sessions/${sessionId}/notes`, {
      method: "POST",
      body: JSON.stringify(input),
    }),
  updateNote: (sessionId: number, noteId: number, input: Partial<AddStudioNoteInput>) =>
    studioRequest<StudioNote>(
      `/api/studio/sessions/${sessionId}/notes/${noteId}`,
      { method: "PATCH", body: JSON.stringify(input) }
    ),
  deleteNote: (sessionId: number, noteId: number) =>
    studioRequest<null>(
      `/api/studio/sessions/${sessionId}/notes/${noteId}`,
      { method: "DELETE" }
    ),
  attachLocalFile: (sessionId: number, file: File, signal?: AbortSignal) => {
    const form = new FormData();
    form.set("file", file);
    return studioRequest<{ stored: true; size: number }>(
      `/api/studio/sessions/${sessionId}/media`,
      { method: "PUT", body: form, signal }
    );
  },
  hasLocalFile: async (sessionId: number) => {
    const response = await fetch(`/api/studio/sessions/${sessionId}/media`, { method: "HEAD" });
    if (response.status === 404) return false;
    if (!response.ok) throw new Error(`${response.status} Could not check the saved media.`);
    return true;
  },
  mediaUrl: (sessionId: number) => `/api/studio/sessions/${sessionId}/media`,
};
