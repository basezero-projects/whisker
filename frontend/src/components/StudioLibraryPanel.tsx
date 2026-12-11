import { Clock3, FileAudio2, Link2, LoaderCircle, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { StudioSessionSummary } from "@/lib/studio";

interface Props {
  sessions: StudioSessionSummary[];
  activeSessionId: number | null;
  loading: boolean;
  onSelect: (sessionId: number) => void;
  onNew: () => void;
  onDelete: (sessionId: number) => void;
  className?: string;
}

const relativeTime = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });

function ageLabel(value: string): string {
  const utc = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : value + "Z";
  const ageMs = new Date(utc).getTime() - Date.now();
  const minutes = Math.round(ageMs / 60_000);
  if (Math.abs(minutes) < 60) return relativeTime.format(minutes, "minute");
  const hours = Math.round(minutes / 60);
  if (Math.abs(hours) < 24) return relativeTime.format(hours, "hour");
  return relativeTime.format(Math.round(hours / 24), "day");
}

export function StudioLibraryPanel({
  sessions,
  activeSessionId,
  loading,
  onSelect,
  onNew,
  onDelete,
  className,
}: Props) {
  return (
    <aside className={cn("flex min-h-0 flex-col border-r border-border-hairline bg-bg-elevated-1", className)}>
      <div className="flex items-center justify-between border-b border-border-hairline px-3 py-2.5">
        <span className="text-[11px] font-semibold uppercase tracking-[0.1em] text-fg-subtle">
          Studio
        </span>
        <Button size="icon-xs" variant="ghost" onClick={onNew} aria-label="Start a new Studio session">
          <Plus />
        </Button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-2">
        {loading && sessions.length === 0 ? (
          <div className="flex items-center gap-2 px-2 py-4 text-[12px] text-fg-subtle">
            <LoaderCircle className="h-3.5 w-3.5 animate-spin" />
            Loading sessions
          </div>
        ) : sessions.length === 0 ? (
          <button
            type="button"
            onClick={onNew}
            className="w-full rounded-md border border-dashed border-border-hairline px-3 py-5 text-left text-[12px] leading-relaxed text-fg-subtle hover:border-border-strong hover:text-fg"
          >
            Open a song, video, or tutorial to begin.
          </button>
        ) : (
          <div className="space-y-1">
            {sessions.map((session) => {
              const active = session.id === activeSessionId;
              const SourceIcon = session.source_type === "file" ? FileAudio2 : Link2;
              return (
                <div
                  key={session.id}
                  className={cn(
                    "group relative rounded-md border transition-colors",
                    active
                      ? "border-border-strong bg-bg-elevated-2"
                      : "border-transparent hover:bg-bg-elevated-2"
                  )}
                >
                  <button
                    type="button"
                    onClick={() => onSelect(session.id)}
                    className="w-full px-2.5 py-2.5 pr-8 text-left"
                    aria-current={active ? "page" : undefined}
                  >
                    <div className="flex items-start gap-2">
                      <SourceIcon className="mt-0.5 h-3.5 w-3.5 shrink-0 text-fg-subtle" />
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-[12px] font-medium text-fg">{session.title}</div>
                        <div className="mt-1 flex items-center gap-1.5 text-[10px] text-fg-subtle">
                          <Clock3 className="h-2.5 w-2.5" />
                          {ageLabel(session.updated_at)}
                        </div>
                      </div>
                    </div>
                  </button>
                  <button
                    type="button"
                    onClick={(event) => {
                      event.stopPropagation();
                      onDelete(session.id);
                    }}
                    className="absolute right-1.5 top-2 hidden h-6 w-6 items-center justify-center rounded text-fg-subtle hover:bg-[var(--surface-hover)] hover:text-red-400 group-hover:flex focus:flex"
                    aria-label={`Delete ${session.title}`}
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </aside>
  );
}
