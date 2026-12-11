import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  AlertCircle,
  AudioLines,
  BookOpenCheck,
  Check,
  Clipboard,
  ExternalLink,
  FileAudio2,
  KeyRound,
  Lightbulb,
  LoaderCircle,
  MessageCircleQuestion,
  Play,
  RotateCcw,
  Sparkles,
  Subtitles,
  WandSparkles,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { StudioLibraryPanel } from "@/components/StudioLibraryPanel";
import { StudioNotesPanel } from "@/components/StudioNotesPanel";
import { YouTubePlayer, type YouTubePlayerHandle } from "@/components/YouTubePlayer";
import { useStudioLibrary } from "@/hooks/useStudioLibrary";
import { publishMediaKeyStatus, useMediaKeyStatus } from "@/hooks/useMediaKeyStatus";
import { api } from "@/lib/api";
import { fmtTime } from "@/lib/format";
import { keyStorageLabel, localDeviceLabel } from "@/lib/platform";
import {
  studioApi,
  type StudioMode,
  type StudioSession,
} from "@/lib/studio";
import { cn } from "@/lib/utils";

const MEDIA_ACCEPT = [
  ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus",
  ".mp4", ".mov", ".webm", ".avi", ".mpeg", ".mpg",
].join(",");

const MODE_DETAILS: Array<{
  id: StudioMode;
  label: string;
  hint: string;
  icon: typeof AudioLines;
}> = [
  { id: "music", label: "Describe this music", hint: "Arrangement, structure, sound, and a Suno starting point", icon: AudioLines },
  { id: "tutorial", label: "Walk me through this tutorial", hint: "Beginner steps, controls, and useful pause points", icon: BookOpenCheck },
  { id: "transcribe", label: "Transcribe", hint: "Run local Whisper or ask Gemini for a structured transcript", icon: Subtitles },
  { id: "ask", label: "Ask anything", hint: "Ask about what you can see or hear", icon: MessageCircleQuestion },
];

const MODE_PROMPTS: Record<StudioMode, string> = {
  music: `Analyze this music for someone who wants to create something with a similar feel. Give a timestamped structure, tempo feel, likely genre influences, instrumentation, vocal treatment, dynamics, and production details. Separate what you can hear clearly from what you are inferring. If key or BPM is uncertain, say so. Finish with a concise section called "Suno starting point" that describes style, mood, instruments, tempo feel, vocals, and song structure without copying lyrics or pretending to know details you cannot hear.`,
  tutorial: `Teach this tutorial to a beginner. Break it into numbered, timestamped steps. Name visible controls and menu paths when you can read them, explain jargon in plain language, identify prerequisites, and include short pause points where the learner should stop and try the step. If text or an action is unclear, say exactly what you could not verify instead of guessing.`,
  transcribe: `Create a clean timestamped transcript. Identify speakers only when the distinction is reliable. Preserve important non-speech audio in brackets. Mark uncertain words as [unclear] rather than inventing them. End with a short list of the most useful moments.`,
  ask: "Answer the question using the audio and video. Use timestamps for evidence. Say when something is uncertain or unavailable in the media.",
};

function youtubeVideoId(value: string | null): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    if (url.protocol !== "https:") return null;
    const host = url.hostname.toLowerCase().replace(/^www\./, "");
    const path = url.pathname.replace(/\/$/, "");
    const id = host === "youtu.be"
      ? path.slice(1)
      : host === "youtube.com" || host === "m.youtube.com"
        ? path === "/watch"
          ? url.searchParams.get("v")
          : path.match(/^\/(?:shorts|live|embed)\/([^/]+)$/)?.[1] ?? null
        : null;
    return id && /^[a-zA-Z0-9_-]{11}$/.test(id) ? id : null;
  } catch {
    return null;
  }
}

function youtubeTimestampUrl(value: string | null, seconds: number): string | null {
  if (!value || !youtubeVideoId(value)) return null;
  try {
    const url = new URL(value);
    url.searchParams.set("t", `${Math.max(0, Math.floor(seconds))}s`);
    return url.toString();
  } catch {
    return null;
  }
}

function parseTime(value: string): number | null {
  const parts = value.trim().split(":").map(Number);
  if (parts.length < 1 || parts.length > 3 || parts.some((part) => !Number.isFinite(part) || part < 0)) {
    return null;
  }
  return parts.reduce((total, part) => total * 60 + part, 0);
}

// Engine limits for a studio note (backend/studio_routes.py).
const NOTE_LABEL_MAX = 500;
const NOTE_BODY_MAX = 10_000;

// A timestamp chip saves only the line of the answer it came from. Whole answers
// can pass the engine's note limit. The time has to stand on its own, so the
// 1:05 chip can't pick up a line about 11:05 or 1:05:30, and a label alone is
// the last resort because Gemini's labels are free text.
function timestampNoteBody(label: string, answer: string, seconds: number): string {
  const lines = answer.split(/\n+/).map((line) => line.trim()).filter(Boolean);
  const timePattern = new RegExp(`(?<![0-9:])0?${fmtTime(seconds)}(?![0-9:])`);
  const hasTime = (item: string) => timePattern.test(item);
  const hasLabel = (item: string) => label !== "" && item.includes(label);
  const line = lines.find((item) => hasTime(item) && hasLabel(item))
    || lines.find(hasTime)
    || lines.find(hasLabel)
    || "";
  const body = !line || line === label ? label : `${label}\n\n${line}`;
  return body.slice(0, NOTE_BODY_MAX);
}

function localIsVideo(session: StudioSession): boolean {
  return /\.(mp4|mov|webm|avi|mpeg|mpg)$/i.test(session.source_label || "");
}

interface Props {
  onTranscriptCreated: (transcriptId: number) => void;
}

export function MediaStudio({ onTranscriptCreated }: Props) {
  const library = useStudioLibrary();
  const sourceUrlId = useId();
  const sourceFileId = useId();
  const sourceTitleId = useId();
  const keyId = useId();
  const questionId = useId();
  const youtubeRef = useRef<YouTubePlayerHandle | null>(null);
  const localMediaRef = useRef<HTMLMediaElement | null>(null);
  const requestRef = useRef<AbortController | null>(null);
  const conversationEndRef = useRef<HTMLDivElement | null>(null);
  const [newMode, setNewMode] = useState<StudioMode>("ask");
  const [newTitle, setNewTitle] = useState("");
  const [newUrl, setNewUrl] = useState("");
  const [newFile, setNewFile] = useState<File | null>(null);
  const [creating, setCreating] = useState(false);
  const { configured, checkFailed: keyCheckFailed, retry: retryKeyStatus } = useMediaKeyStatus();
  const [apiKey, setApiKey] = useState("");
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState<string | null>(null);
  // Set when the ask succeeded (so it is already saved) but reloading the
  // conversation failed. Kept apart from askError so it never reads as a failed ask.
  const [reloadNotice, setReloadNotice] = useState<{ answer: string } | null>(null);
  const [savingNoteKeys, setSavingNoteKeys] = useState<Set<string>>(new Set());
  const savingNoteKeysRef = useRef<Set<string>>(new Set());
  const [currentTime, setCurrentTime] = useState(0);
  const [youtubeReady, setYoutubeReady] = useState(false);
  const [fallbackTime, setFallbackTime] = useState("0:00");
  const [replayUntil, setReplayUntil] = useState<number | null>(null);
  const [sunoDraft, setSunoDraft] = useState("");
  const [sunoCopied, setSunoCopied] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [reattaching, setReattaching] = useState(false);

  const session = library.activeSession;
  const videoId = youtubeVideoId(session?.source_url ?? null);
  const fallbackSourceUrl = youtubeTimestampUrl(session?.source_url ?? null, currentTime);
  const lastRelevantTimestamp = [...library.turns]
    .reverse()
    .find((turn) => turn.role === "assistant" && turn.timestamps.length > 0)
    ?.timestamps[0]?.seconds ?? null;

  useEffect(() => {
    return () => requestRef.current?.abort();
  }, []);

  useEffect(() => {
    setCurrentTime(0);
    setFallbackTime("0:00");
    setReplayUntil(null);
    setAskError(null);
    setReloadNotice(null);
    setAsking(false);
    setQuestion("");
    setSunoDraft("");
    requestRef.current?.abort();
    requestRef.current = null;
  }, [session?.id]);

  useEffect(() => {
    conversationEndRef.current?.scrollIntoView({ block: "nearest" });
  }, [library.turns.length, asking]);

  const stopReplayAtBoundary = useCallback((seconds: number) => {
    setCurrentTime(seconds);
    if (replayUntil !== null && seconds >= replayUntil) {
      localMediaRef.current?.pause();
      youtubeRef.current?.pause();
      setReplayUntil(null);
    }
  }, [replayUntil]);

  const handleYoutubeTime = useCallback((seconds: number) => {
    stopReplayAtBoundary(seconds);
  }, [stopReplayAtBoundary]);

  const handleYoutubeReady = useCallback((ready: boolean) => {
    setYoutubeReady(ready);
  }, []);

  const seek = useCallback((seconds: number, play = false) => {
    const safeSeconds = Math.max(0, seconds);
    setCurrentTime(safeSeconds);
    setFallbackTime(fmtTime(safeSeconds));
    if (session?.source_type === "youtube") {
      youtubeRef.current?.seek(safeSeconds);
      if (play) youtubeRef.current?.play();
    } else if (localMediaRef.current) {
      localMediaRef.current.currentTime = safeSeconds;
      if (play) void localMediaRef.current.play().catch(() => {});
    }
  }, [session?.source_type]);

  const replaySegment = useCallback((seconds: number) => {
    const start = Math.max(0, seconds - 4);
    setReplayUntil(seconds + 12);
    seek(start, true);
  }, [seek]);

  const createSession = async () => {
    const youtubeId = youtubeVideoId(newUrl.trim());
    if (!newFile && !youtubeId) {
      toast.error("Choose a local media file or enter a complete HTTPS YouTube video link");
      return;
    }
    setCreating(true);
    try {
      const title = newTitle.trim() || newFile?.name || `YouTube ${youtubeId}`;
      await library.createSession({
        title,
        source_type: newFile ? "file" : "youtube",
        source_url: newFile ? null : newUrl.trim(),
        source_label: newFile?.name || "YouTube video",
        mode: newMode,
      }, newFile || undefined);
      // createSession already opened it unless the person went elsewhere meanwhile.
      setNewTitle("");
      setNewFile(null);
      setNewUrl("");
    } catch (caught) {
      toast.error(`Could not start Studio: ${(caught as Error).message}`);
    } finally {
      setCreating(false);
    }
  };

  const changeMode = async (mode: StudioMode) => {
    if (!session || mode === session.mode || asking) return;
    try {
      await library.updateSession({ mode });
      setQuestion("");
    } catch (caught) {
      toast.error(`Could not change mode: ${(caught as Error).message}`);
    }
  };

  const ask = async (
    displayQuestion: string,
    fullQuestion: string,
    options?: { atPlayhead?: boolean; makeSunoPrompt?: boolean }
  ) => {
    if (!session || asking) return;
    const keyForRequest = apiKey.trim();
    if (configured === null) {
      setAskError(keyCheckFailed
        ? "Could not check your Gemini setup. Press Retry below and try again."
        : "Still checking Gemini setup. Try again in a moment.");
      return;
    }
    if (configured === false && !keyForRequest) {
      setAskError(`Enter your Gemini API key. Whisker will save it securely on ${localDeviceLabel}.`);
      return;
    }
    const controller = new AbortController();
    requestRef.current?.abort();
    requestRef.current = controller;
    setAsking(true);
    setAskError(null);
    setReloadNotice(null);
    let answered: string | null = null;
    try {
      if (configured === false) {
        await api.saveMediaKey(keyForRequest, controller.signal);
        if (controller.signal.aborted || requestRef.current !== controller) return;
        setApiKey("");
        publishMediaKeyStatus(true);
      }
      const result = await api.askMedia({
        question: fullQuestion,
        turnContent: displayQuestion,
        sessionId: session.id,
        playbackSeconds: options?.atPlayhead ? currentTime : undefined,
        mode: session.mode,
        signal: controller.signal,
      });
      if (controller.signal.aborted || requestRef.current !== controller) return;
      // The engine has saved this exchange by now, so a failure past this point
      // must not look like a failed ask: retrying would pay for it twice.
      answered = result.answer;
      if (options?.makeSunoPrompt) setSunoDraft(result.answer);
      setQuestion("");
      await library.selectSession(session.id);
    } catch (caught) {
      if (controller.signal.aborted || requestRef.current !== controller) return;
      if (answered !== null) setReloadNotice({ answer: answered });
      else setAskError((caught as Error).message);
    } finally {
      if (requestRef.current === controller) {
        requestRef.current = null;
        setAsking(false);
      }
    }
  };

  const submitModeQuestion = () => {
    if (!session) return;
    const userQuestion = question.trim();
    const preset = MODE_PROMPTS[session.mode];
    const display = userQuestion || MODE_DETAILS.find((item) => item.id === session.mode)!.label;
    const full = session.mode === "ask"
      ? `${preset}\n\nQuestion: ${userQuestion}`
      : userQuestion
        ? `${preset}\n\nAlso answer this request: ${userQuestion}`
        : preset;
    if (session.mode === "ask" && !userQuestion) return;
    void ask(display, full);
  };

  const explainMoment = () => {
    const display = `Explain this moment at ${fmtTime(currentTime)}`;
    const full = `At ${fmtTime(currentTime)}, explain exactly what is happening in the audio and video. Connect it to the surrounding 15 seconds and the current ${session?.mode || "ask"} task. Be direct about anything you cannot see or hear clearly.`;
    void ask(display, full, { atPlayhead: true });
  };

  const makeSunoPrompt = () => {
    void ask(
      "Make a Suno prompt",
      `Using your analysis and our conversation, write one paste-ready Suno prompt. Include genre blend, mood, approximate tempo feel, key only if confident, instruments, production texture, vocal character, energy arc, and section structure. Do not copy lyrics or name an artist as a substitute for describing the sound. Keep uncertain details qualified. Output only the prompt.`,
      { makeSunoPrompt: true }
    );
  };

  const makeSimpler = () => {
    void ask(
      "Explain that more simply",
      "Explain your last answer again for a complete beginner. Use shorter sentences, define technical words, and keep the useful timestamps. Do not add details that are not supported by the media."
    );
  };

  const startTranscription = async () => {
    if (!session || transcribing) return;
    if (session.source_type === "file" && library.localMediaAvailable !== true) return;
    setTranscribing(true);
    try {
      const result = session.source_type === "file"
        ? await api.transcribeStudioSession(session.id)
        : await api.createTranscription(session.source_url || "");
      onTranscriptCreated(result.id);
      if ("duplicate" in result && result.duplicate) {
        toast.info("Already in your library");
      } else {
        toast.success("Transcription queued");
      }
    } catch (caught) {
      toast.error(`Could not start transcription: ${(caught as Error).message}`);
    } finally {
      setTranscribing(false);
    }
  };

  const saveTimestampAsNote = async (
    key: string,
    seconds: number,
    label: string,
    answer: string
  ) => {
    if (savingNoteKeysRef.current.has(key)) return;
    savingNoteKeysRef.current.add(key);
    setSavingNoteKeys(new Set(savingNoteKeysRef.current));
    try {
      await library.addNote({
        body: timestampNoteBody(label, answer, seconds),
        label: label.slice(0, NOTE_LABEL_MAX),
        seconds,
      });
      toast.success(`Note saved at ${fmtTime(seconds)}`);
    } catch (caught) {
      toast.error(`Could not save note: ${(caught as Error).message}`);
    } finally {
      savingNoteKeysRef.current.delete(key);
      setSavingNoteKeys(new Set(savingNoteKeysRef.current));
    }
  };

  // Opening a session reloads its conversation, so the notice that a reload
  // failed stops being true once a load succeeds.
  const openSession = (sessionId: number | null) => {
    void library.selectSession(sessionId).then(() => setReloadNotice(null), () => {});
  };

  return (
    <section className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-border-hairline bg-bg-base md:flex-row">
      <StudioLibraryPanel
        sessions={library.sessions}
        activeSessionId={session?.id ?? null}
        loading={library.loading}
        onSelect={openSession}
        onNew={() => void library.selectSession(null)}
        onDelete={(id) => {
          if (window.confirm("Delete this Studio session and its saved notes?")) {
            void library.deleteSession(id).catch((caught: Error) => toast.error(caught.message));
          }
        }}
        className="hidden w-52 shrink-0 md:flex"
      />
      <div className="flex items-center gap-2 border-b border-border-hairline bg-bg-elevated px-3 py-2 md:hidden">
        <select
          value={session?.id ?? ""}
          onChange={(event) => {
            const value = event.target.value;
            openSession(value ? Number(value) : null);
          }}
          className="h-8 min-w-0 flex-1 rounded-md border border-border-hairline bg-bg-base px-2 text-[11px] text-fg"
          aria-label="Studio session"
        >
          <option value="">New Studio session</option>
          {library.sessions.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
        </select>
        <Button size="sm" variant="outline" onClick={() => void library.selectSession(null)}>New</Button>
      </div>

      {!session ? (
        <div className="min-w-0 flex-1 overflow-y-auto p-6 lg:p-10">
          <div className="mx-auto max-w-3xl">
            <div className="mb-8">
              <h1 className="text-2xl font-semibold tracking-[-0.025em] text-fg-brightest">Open media in Studio</h1>
              <p className="mt-2 max-w-xl text-[13px] leading-relaxed text-fg-muted">
                Choose a song, video, or tutorial, then select what you want help with.
              </p>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              {MODE_DETAILS.map((mode) => {
                const Icon = mode.icon;
                return (
                  <button
                    key={mode.id}
                    type="button"
                    onClick={() => setNewMode(mode.id)}
                    className={cn(
                      "rounded-xl border p-4 text-left transition-colors",
                      newMode === mode.id
                        ? "border-border-hard bg-bg-elevated-2"
                        : "border-border-hairline bg-bg-elevated hover:border-border-strong"
                    )}
                  >
                    <Icon className="h-4 w-4 text-fg-muted" />
                    <div className="mt-3 text-[13px] font-medium text-fg">{mode.label}</div>
                    <div className="mt-1 text-[11px] leading-relaxed text-fg-subtle">{mode.hint}</div>
                  </button>
                );
              })}
            </div>

            <div className="mt-5 rounded-xl border border-border-hairline bg-bg-elevated p-4">
              <div className="mb-3 space-y-1.5">
                <label htmlFor={sourceTitleId} className="text-[11px] font-medium text-fg-muted">
                  Project title <span className="font-normal text-fg-subtle">(optional)</span>
                </label>
                <Input
                  id={sourceTitleId}
                  value={newTitle}
                  onChange={(event) => setNewTitle(event.target.value)}
                  placeholder="Example: Mixing tutorial or late night demo"
                  disabled={creating}
                  maxLength={160}
                  className="border-border-hairline bg-bg-base"
                />
              </div>
              <div className="grid gap-3 md:grid-cols-[1fr_auto_1fr] md:items-end">
                <div className="space-y-1.5">
                  <label htmlFor={sourceUrlId} className="text-[11px] font-medium text-fg-muted">YouTube video</label>
                  <Input
                    id={sourceUrlId}
                    value={newUrl}
                    onChange={(event) => { setNewUrl(event.target.value); setNewFile(null); }}
                    placeholder="https://www.youtube.com/watch?v=..."
                    disabled={creating}
                    aria-invalid={Boolean(newUrl.trim()) && !youtubeVideoId(newUrl.trim())}
                    className="border-border-hairline bg-bg-base"
                  />
                </div>
                <span className="pb-2 text-center text-[11px] text-fg-subtle">or</span>
                <div className="space-y-1.5">
                  <label htmlFor={sourceFileId} className="text-[11px] font-medium text-fg-muted">Local audio or video</label>
                  <label
                    htmlFor={sourceFileId}
                    className="flex h-9 cursor-pointer items-center gap-2 rounded-md border border-border-hairline bg-bg-base px-3 text-[12px] text-fg-muted hover:border-border-strong hover:text-fg"
                  >
                    <FileAudio2 className="h-3.5 w-3.5" />
                    <span className="truncate">{newFile?.name || "Choose a file"}</span>
                  </label>
                  <input
                    id={sourceFileId}
                    type="file"
                    accept={MEDIA_ACCEPT}
                    disabled={creating}
                    className="sr-only"
                    onChange={(event) => {
                      setNewFile(event.target.files?.[0] || null);
                      setNewUrl("");
                      event.target.value = "";
                    }}
                  />
                </div>
              </div>
              <div className="mt-4 flex justify-end">
                <Button
                  onClick={() => void createSession()}
                  disabled={creating || (!newFile && !youtubeVideoId(newUrl.trim()))}
                  className="bg-fg-brightest font-semibold text-[#0a0a0a] hover:bg-fg-muted"
                >
                  {creating ? <LoaderCircle className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Play className="mr-1.5 h-3.5 w-3.5" />}
                  Open in Studio
                </Button>
              </div>
            </div>
            {library.error && <p className="mt-3 text-[12px] text-danger">{library.error}</p>}
          </div>
        </div>
      ) : (
        <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-y-auto xl:flex-row xl:overflow-hidden">
          <div className="min-w-0 p-4 lg:p-5 xl:flex-1 xl:overflow-y-auto">
            <div className="mx-auto max-w-4xl space-y-4">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-fg-subtle">Now studying</p>
                  <h1 className="mt-1 truncate text-[16px] font-semibold text-fg">{session.title}</h1>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => void startTranscription()}
                  disabled={transcribing || (session.source_type === "file" && library.localMediaAvailable !== true)}
                >
                  {transcribing ? <LoaderCircle className="animate-spin" /> : <Subtitles />}
                  Transcribe locally
                </Button>
              </div>

              {session.source_type === "youtube" && videoId ? (
                <YouTubePlayer
                  key={videoId}
                  ref={youtubeRef}
                  videoId={videoId}
                  onReadyChange={handleYoutubeReady}
                  onTimeUpdate={handleYoutubeTime}
                />
              ) : library.localMediaAvailable === null ? (
                library.mediaCheckError ? (
                  <div role="alert" className="flex aspect-video flex-col items-center justify-center gap-3 rounded-xl border border-danger/40 bg-bg-elevated p-6 text-center text-[12px] text-danger">
                    <span>Could not check the saved media. {library.mediaCheckError}</span>
                    <Button variant="outline" size="sm" onClick={() => openSession(session.id)}>
                      <RotateCcw /> Retry
                    </Button>
                  </div>
                ) : (
                  <div className="flex aspect-video items-center justify-center rounded-xl border border-border-hairline bg-bg-elevated text-[12px] text-fg-muted">
                    <LoaderCircle className="mr-2 h-3.5 w-3.5 animate-spin" /> Checking saved media
                  </div>
                )
              ) : library.localMediaAvailable === false ? (
                <div className="flex aspect-video flex-col items-center justify-center rounded-xl border border-dashed border-border-strong bg-bg-elevated p-6 text-center">
                  <FileAudio2 className="h-6 w-6 text-fg-muted" />
                  <div className="mt-3 text-[13px] font-medium text-fg">Reconnect the original file</div>
                  <p className="mt-1 max-w-sm text-[11px] leading-relaxed text-fg-subtle">
                    Your conversation and notes are safe. Choose {session.source_label} again to restore playback and media questions.
                  </p>
                  <label className={cn(
                    "mt-4 inline-flex h-8 items-center rounded-md border border-border-hairline bg-bg-base px-3 text-[11px] text-fg",
                    reattaching ? "cursor-wait opacity-50" : "cursor-pointer hover:border-border-strong"
                  )}>
                    {reattaching ? <LoaderCircle className="mr-1.5 h-3 w-3 animate-spin" /> : <FileAudio2 className="mr-1.5 h-3 w-3" />}
                    Choose file
                    <input
                      type="file"
                      accept={MEDIA_ACCEPT}
                      className="sr-only"
                      disabled={reattaching}
                      onChange={(event) => {
                        const picked = event.target.files?.[0];
                        event.target.value = "";
                        if (!picked) return;
                        setReattaching(true);
                        void library.attachLocalFile(picked)
                          .then(() => toast.success("Media reconnected"))
                          .catch((caught: Error) => toast.error(caught.message))
                          .finally(() => setReattaching(false));
                      }}
                    />
                  </label>
                </div>
              ) : localIsVideo(session) ? (
                <video
                  ref={(element) => { localMediaRef.current = element; }}
                  src={studioApi.mediaUrl(session.id)}
                  controls
                  preload="metadata"
                  onTimeUpdate={(event) => stopReplayAtBoundary(event.currentTarget.currentTime)}
                  className="max-h-[420px] w-full rounded-xl border border-border-hairline bg-black"
                />
              ) : (
                <div className="rounded-xl border border-border-hairline bg-bg-elevated p-5">
                  <div className="mb-4 flex items-center gap-3">
                    <div className="flex h-10 w-10 items-center justify-center rounded-full bg-bg-elevated-2">
                      <AudioLines className="h-4 w-4 text-fg-muted" />
                    </div>
                    <div className="min-w-0">
                    <div className="truncate text-[13px] font-medium text-fg">{session.source_label || session.title}</div>
                      <div className="text-[11px] text-fg-subtle">Local audio</div>
                    </div>
                  </div>
                  <audio
                    ref={(element) => { localMediaRef.current = element; }}
                    src={studioApi.mediaUrl(session.id)}
                    controls
                    preload="metadata"
                    onTimeUpdate={(event) => stopReplayAtBoundary(event.currentTarget.currentTime)}
                    className="w-full"
                  />
                </div>
              )}

              <div className="flex flex-wrap items-center gap-2 rounded-lg border border-border-hairline bg-bg-elevated px-3 py-2.5">
                <span className="font-mono text-[12px] tabular-nums text-fg">{fmtTime(currentTime)}</span>
                <Button variant="outline" size="sm" onClick={explainMoment} disabled={asking || configured === null}>
                  <Lightbulb /> Explain this moment
                </Button>
                {session.source_type === "youtube" && !youtubeReady && (
                  <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
                    <label htmlFor="studio-fallback-time" className="text-[10px] text-fg-subtle">Set playhead</label>
                    <Input
                      id="studio-fallback-time"
                      value={fallbackTime}
                      onChange={(event) => setFallbackTime(event.target.value)}
                      onBlur={() => {
                        const parsed = parseTime(fallbackTime);
                        if (parsed !== null) seek(parsed);
                      }}
                      onKeyDown={(event) => {
                        if (event.key === "Enter") {
                          const parsed = parseTime(fallbackTime);
                          if (parsed !== null) seek(parsed);
                        }
                      }}
                      className="h-7 w-20 border-border-hairline bg-bg-base font-mono text-[11px]"
                      aria-label="Current playhead time"
                    />
                    {fallbackSourceUrl && (
                      <a
                        href={fallbackSourceUrl}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex h-7 items-center gap-1 rounded-md border border-border-hairline bg-bg-base px-2 text-[10px] text-fg hover:border-border-strong"
                      >
                        <ExternalLink className="h-3 w-3" />
                        Open at {fmtTime(currentTime)}
                      </a>
                    )}
                  </div>
                )}
              </div>

              <div className="flex gap-2 overflow-x-auto pb-1">
                {MODE_DETAILS.map((mode) => {
                  const Icon = mode.icon;
                  return (
                    <button
                      key={mode.id}
                      type="button"
                      onClick={() => void changeMode(mode.id)}
                      disabled={asking}
                      className={cn(
                        "inline-flex shrink-0 items-center gap-1.5 rounded-full border px-3 py-1.5 text-[11px] transition-colors",
                        session.mode === mode.id
                          ? "border-border-hard bg-fg text-bg-base"
                          : "border-border-hairline bg-bg-elevated text-fg-muted hover:border-border-strong hover:text-fg"
                      )}
                    >
                      <Icon className="h-3 w-3" /> {mode.label}
                    </button>
                  );
                })}
              </div>

              <div className="space-y-3 rounded-xl border border-border-hairline bg-bg-elevated p-4">
                {library.turns.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-border-hairline px-4 py-5 text-[12px] leading-relaxed text-fg-muted">
                    {MODE_DETAILS.find((mode) => mode.id === session.mode)?.hint}. Whisker will use timestamps and call out anything it cannot verify.
                  </div>
                ) : (
                  <div className="max-h-[460px] space-y-3 overflow-y-auto pr-1">
                    {library.turns.map((turn) => (
                      <article
                        key={turn.id}
                        className={cn(
                          "rounded-lg px-3 py-2.5 text-[12px] leading-relaxed",
                          turn.role === "user"
                            ? "ml-10 bg-bg-elevated-2 text-fg"
                            : "mr-4 border border-border-hairline bg-bg-base text-fg"
                        )}
                      >
                        <div className="whitespace-pre-wrap">{turn.content}</div>
                        {turn.timestamps?.length > 0 && (
                          <div className="mt-3 flex flex-wrap gap-1.5">
                            {turn.timestamps.map((timestamp, index) => (
                              <div key={`${turn.id}-${timestamp.seconds}-${index}`} className="inline-flex overflow-hidden rounded-md border border-border-hairline bg-bg-elevated">
                                <button
                                  type="button"
                                  onClick={() => replaySegment(timestamp.seconds)}
                                  className="inline-flex items-center gap-1.5 px-2 py-1 text-[10px] text-fg-muted hover:text-fg"
                                  title="Replay a short segment"
                                >
                                  <RotateCcw className="h-2.5 w-2.5" />
                                  {fmtTime(timestamp.seconds)} {timestamp.label}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => void saveTimestampAsNote(
                                    `${turn.id}-${index}`,
                                    timestamp.seconds,
                                    timestamp.label,
                                    turn.content
                                  )}
                                  disabled={savingNoteKeys.has(`${turn.id}-${index}`)}
                                  className="border-l border-border-hairline px-2 text-[10px] text-fg-subtle hover:text-fg disabled:opacity-50"
                                  aria-label={`Save ${timestamp.label} as a note`}
                                >
                                  <Check className="h-2.5 w-2.5" />
                                </button>
                              </div>
                            ))}
                          </div>
                        )}
                      </article>
                    ))}
                    {asking && (
                      <div className="mr-4 flex items-center gap-2 rounded-lg border border-border-hairline bg-bg-base px-3 py-3 text-[12px] text-fg-muted">
                        <LoaderCircle className="h-3.5 w-3.5 animate-spin" /> Watching and listening
                      </div>
                    )}
                    <div ref={conversationEndRef} />
                  </div>
                )}

                {configured === null && keyCheckFailed && (
                  <div role="alert" className="flex items-center gap-2 rounded-md border border-danger/40 px-3 py-2 text-[11px] text-danger">
                    <AlertCircle className="h-3 w-3 shrink-0" /> Could not check your Gemini setup.
                    <Button variant="outline" size="sm" onClick={() => void retryKeyStatus()}>
                      <RotateCcw /> Retry
                    </Button>
                  </div>
                )}

                {configured === false && (
                  <div className="space-y-1.5">
                    <label htmlFor={keyId} className="flex items-center gap-1.5 text-[11px] text-fg-muted">
                      <KeyRound className="h-3 w-3" /> Gemini API key
                    </label>
                    <Input
                      id={keyId}
                      type="password"
                      value={apiKey}
                      onChange={(event) => setApiKey(event.target.value)}
                      autoComplete="off"
                      placeholder={`Saved securely on ${localDeviceLabel}`}
                      disabled={asking}
                      className="h-8 border-border-hairline bg-bg-base font-mono text-[11px]"
                    />
                    <p className="text-[10px] leading-relaxed text-fg-subtle">
                      Enter it once. Whisker stores it in {keyStorageLabel} for future media questions.
                    </p>
                  </div>
                )}

                <div className="space-y-2">
                  <label htmlFor={questionId} className="sr-only">Ask about this media</label>
                  <Textarea
                    id={questionId}
                    value={question}
                    onChange={(event) => setQuestion(event.target.value)}
                    rows={2}
                    maxLength={4000}
                    disabled={asking}
                    placeholder={
                      session.mode === "ask"
                        ? "What do you want to know?"
                        : "Add a specific question, or leave this blank to use the selected mode"
                    }
                    className="resize-none border-border-hairline bg-bg-base text-[12px]"
                    onKeyDown={(event) => {
                      if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
                        event.preventDefault();
                        submitModeQuestion();
                      }
                    }}
                  />
                  <div className="flex flex-wrap items-center gap-2">
                    {library.turns.some((turn) => turn.role === "assistant") && (
                      <Button variant="outline" size="sm" onClick={makeSimpler} disabled={asking || configured === null}>
                        Simpler
                      </Button>
                    )}
                    {session.mode === "music" && library.turns.some((turn) => turn.role === "assistant") && (
                      <Button variant="outline" size="sm" onClick={makeSunoPrompt} disabled={asking || configured === null}>
                        <WandSparkles /> Make a Suno prompt
                      </Button>
                    )}
                    {session.mode === "tutorial" && lastRelevantTimestamp !== null && (
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => replaySegment(lastRelevantTimestamp)}
                      >
                        <RotateCcw /> Replay relevant segment
                      </Button>
                    )}
                    <div className="flex-1" />
                    <Button
                      onClick={submitModeQuestion}
                      disabled={asking || configured === null || (session.mode === "ask" && !question.trim())}
                      className="bg-fg-brightest font-semibold text-[#0a0a0a] hover:bg-fg-muted"
                    >
                      {asking ? <LoaderCircle className="animate-spin" /> : <Sparkles />}
                      {session.mode === "music" && !question.trim() ? "Analyze music" :
                        session.mode === "tutorial" && !question.trim() ? "Build walkthrough" :
                          session.mode === "transcribe" && !question.trim() ? "Transcribe with Gemini" : "Ask"}
                    </Button>
                  </div>
                </div>

                {reloadNotice && (
                  <div className="space-y-2 rounded-md border border-border-hairline px-3 py-2 text-[11px] text-fg-muted">
                    <p>Your answer was saved, but the conversation could not be reloaded. Reopen this session to see it. Here is the answer.</p>
                    <div className="whitespace-pre-wrap text-[12px] text-fg">{reloadNotice.answer}</div>
                  </div>
                )}

                {askError && (
                  <div role="alert" className="flex items-start gap-2 rounded-md border border-danger/40 px-3 py-2 text-[11px] text-danger">
                    <AlertCircle className="mt-0.5 h-3 w-3 shrink-0" /> {askError}
                  </div>
                )}
              </div>

              {sunoDraft && (
                <section className="rounded-xl border border-border-strong bg-bg-elevated p-4">
                  <div className="flex items-center justify-between gap-2">
                    <h2 className="text-[12px] font-semibold text-fg">Suno prompt</h2>
                    <div className="flex items-center gap-2">
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={async () => {
                          try {
                            await library.addNote({
                              body: sunoDraft,
                              label: "Suno prompt",
                              seconds: currentTime,
                            });
                            toast.success("Suno prompt saved to notes");
                          } catch (caught) {
                            toast.error(`Could not save note: ${(caught as Error).message}`);
                          }
                        }}
                      >
                        <Check /> Save as note
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={async () => {
                          try {
                            await navigator.clipboard.writeText(sunoDraft);
                            setSunoCopied(true);
                            setTimeout(() => setSunoCopied(false), 1500);
                          } catch (caught) {
                            toast.error(`Copy failed: ${(caught as Error).message}`);
                          }
                        }}
                      >
                        {sunoCopied ? <Check /> : <Clipboard />}
                        {sunoCopied ? "Copied" : "Copy"}
                      </Button>
                    </div>
                  </div>
                  <Textarea
                    value={sunoDraft}
                    onChange={(event) => setSunoDraft(event.target.value)}
                    rows={7}
                    className="mt-3 resize-y border-border-hairline bg-bg-base text-[12px] leading-relaxed"
                    aria-label="Editable Suno prompt"
                  />
                </section>
              )}

            </div>
          </div>

          {/* One instance for every width, keyed by session so a draft never follows you to another one. */}
          <div className="shrink-0 p-4 pt-0 xl:flex xl:w-64 xl:p-0 [&>section]:w-full">
            <StudioNotesPanel
              key={session.id}
              notes={library.notes}
              currentTime={currentTime}
              disabled={asking}
              onSeek={(seconds) => seek(seconds, true)}
              onAdd={(content, timestamp) => library.addNote({ body: content, label: "Note", seconds: timestamp })}
              onUpdate={(id, content, timestamp) => library.updateNote(id, {
                body: content,
                seconds: timestamp ?? undefined,
              })}
              onDelete={(id) => library.deleteNote(id)}
            />
          </div>
        </div>
      )}
    </section>
  );
}
