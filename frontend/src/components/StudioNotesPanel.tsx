import { useEffect, useId, useState } from "react";
import { Check, Clock3, Pencil, Plus, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { fmtTime } from "@/lib/format";
import type { StudioNote } from "@/lib/studio";
import { cn } from "@/lib/utils";

interface Props {
  notes: StudioNote[];
  currentTime: number;
  disabled?: boolean;
  onSeek: (seconds: number) => void;
  onAdd: (content: string, timestamp: number) => Promise<unknown>;
  onUpdate: (noteId: number, content: string, timestamp: number) => Promise<unknown>;
  onDelete: (noteId: number) => Promise<unknown>;
  className?: string;
}

export function StudioNotesPanel({
  notes,
  currentTime,
  disabled,
  onSeek,
  onAdd,
  onUpdate,
  onDelete,
  className,
}: Props) {
  const inputId = useId();
  const [draft, setDraft] = useState("");
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editingText, setEditingText] = useState("");
  const [saving, setSaving] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    if (editingId && !notes.some((note) => note.id === editingId)) {
      setEditingId(null);
      setEditingText("");
    }
  }, [editingId, notes]);

  const saveDraft = async () => {
    const content = draft.trim();
    if (!content || saving) return;
    setSaving(true);
    setActionError(null);
    try {
      await onAdd(content, currentTime);
      setDraft("");
    } catch (caught) {
      setActionError((caught as Error).message);
    } finally {
      setSaving(false);
    }
  };

  const saveEdit = async (note: StudioNote) => {
    const content = editingText.trim();
    if (!content || saving) return;
    setSaving(true);
    setActionError(null);
    try {
      await onUpdate(note.id, content, note.seconds);
      setEditingId(null);
      setEditingText("");
    } catch (caught) {
      setActionError((caught as Error).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className={cn("flex min-h-0 flex-col border-l border-border-hairline bg-bg-elevated-1", className)}>
      <div className="border-b border-border-hairline px-4 py-3">
        <h2 className="text-[12px] font-semibold text-fg">Notes</h2>
        <p className="mt-0.5 text-[10px] text-fg-subtle">Saved at the current moment</p>
      </div>

      <div className="space-y-2 border-b border-border-hairline p-3">
        <label htmlFor={inputId} className="sr-only">New timestamped note</label>
        <Textarea
          id={inputId}
          rows={2}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          placeholder="Write down what you learned"
          className="resize-none border-border-hairline bg-bg-base text-[12px]"
          disabled={disabled || saving}
          onKeyDown={(event) => {
            if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
              event.preventDefault();
              void saveDraft();
            }
          }}
        />
        <div className="flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1 text-[10px] tabular-nums text-fg-subtle">
            <Clock3 className="h-3 w-3" /> {fmtTime(currentTime)}
          </span>
          <Button size="xs" variant="outline" onClick={() => void saveDraft()} disabled={disabled || saving || !draft.trim()}>
            <Plus /> Save note
          </Button>
        </div>
        {actionError && <p role="alert" className="text-[10px] text-danger">{actionError}</p>}
      </div>

      <div className="min-h-0 flex-1 space-y-2 overflow-y-auto p-3">
        {notes.length === 0 ? (
          <p className="px-1 py-3 text-[11px] leading-relaxed text-fg-subtle">
            Notes stay with this media and reopen at the moment you saved them.
          </p>
        ) : notes.map((note) => {
          const editing = editingId === note.id;
          return (
            <article key={note.id} className="rounded-md border border-border-hairline bg-bg-base p-2.5">
              {editing ? (
                <Textarea
                  autoFocus
                  rows={3}
                  value={editingText}
                  onChange={(event) => setEditingText(event.target.value)}
                  className="resize-none border-border-hairline bg-bg-elevated-1 text-[12px]"
                  disabled={saving}
                />
              ) : (
                <p className="whitespace-pre-wrap text-[12px] leading-relaxed text-fg">{note.body}</p>
              )}
              <div className="mt-2 flex items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={() => onSeek(note.seconds)}
                  className="inline-flex items-center gap-1 rounded px-1.5 py-1 text-[10px] tabular-nums text-fg-subtle hover:bg-[var(--surface-hover)] hover:text-fg"
                >
                  <Clock3 className="h-3 w-3" /> {fmtTime(note.seconds)}
                </button>
                <div className="flex items-center gap-0.5">
                  {editing ? (
                    <>
                      <Button size="icon-xs" variant="ghost" onClick={() => void saveEdit(note)} disabled={saving || !editingText.trim()} aria-label="Save note">
                        <Check />
                      </Button>
                      <Button size="icon-xs" variant="ghost" onClick={() => setEditingId(null)} disabled={saving} aria-label="Cancel editing">
                        <X />
                      </Button>
                    </>
                  ) : (
                    <Button
                      size="icon-xs"
                      variant="ghost"
                      onClick={() => {
                        setEditingId(note.id);
                        setEditingText(note.body);
                      }}
                      aria-label="Edit note"
                    >
                      <Pencil />
                    </Button>
                  )}
                  <Button
                    size="icon-xs"
                    variant="ghost"
                    onClick={() => {
                      if (window.confirm("Delete this note?")) {
                        setActionError(null);
                        void onDelete(note.id).catch((caught: Error) => setActionError(caught.message));
                      }
                    }}
                    disabled={saving}
                    aria-label="Delete note"
                    className="hover:text-red-400"
                  >
                    <Trash2 />
                  </Button>
                </div>
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}
