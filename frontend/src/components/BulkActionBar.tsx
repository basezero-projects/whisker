import { useEffect, useRef, useState } from "react";
import { Plus, Tag as TagIcon, Trash2, RotateCcw, X } from "lucide-react";
import { api } from "@/lib/api";
import type { TagWithCount } from "@/lib/types";

interface Props {
  count: number;
  onDelete: () => void;
  onRetranscribe: () => void;
  onTag: (tagId: number) => Promise<void> | void;
  onCancel: () => void;
}

export function BulkActionBar({
  count,
  onDelete,
  onRetranscribe,
  onTag,
  onCancel,
}: Props) {
  const [tagOpen, setTagOpen] = useState(false);
  const [allTags, setAllTags] = useState<TagWithCount[]>([]);
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!tagOpen) return;
    api.listTags().then(setAllTags).catch(() => {});
    const onDown = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) setTagOpen(false);
    };
    window.addEventListener("mousedown", onDown);
    return () => window.removeEventListener("mousedown", onDown);
  }, [tagOpen]);

  const q = query.trim().toLowerCase();
  const suggestions = allTags.filter((t) => !q || t.name.toLowerCase().includes(q));
  const exactMatch = allTags.find((t) => t.name.toLowerCase() === q);

  const applyTag = async (tagId: number) => {
    setBusy(true);
    try {
      await onTag(tagId);
      setTagOpen(false);
      setQuery("");
    } finally {
      setBusy(false);
    }
  };

  const createAndApply = async () => {
    const name = query.trim();
    if (!name) return;
    setBusy(true);
    try {
      const t = await api.createTag(name);
      await onTag(t.id);
      window.dispatchEvent(new CustomEvent("whisker:tags-changed"));
      setTagOpen(false);
      setQuery("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      ref={wrapRef}
      className="relative mb-2 flex items-center gap-1 h-8 px-2 rounded-md bg-[var(--surface-active)] border border-border-hairline"
    >
      <span className="text-[11px] text-fg-muted tabular-nums pr-1">
        <span className="text-fg font-medium">{count}</span> selected
      </span>
      <span className="text-fg-subtle text-[11px]">·</span>
      <button
        type="button"
        onClick={onDelete}
        className="inline-flex items-center gap-1 h-6 px-1.5 rounded text-[11px] text-fg-muted hover:text-fg hover:bg-[var(--surface-hover)] transition-colors"
        title="Delete selected"
      >
        <Trash2 className="w-3 h-3" />
        Delete
      </button>
      <button
        type="button"
        onClick={onRetranscribe}
        className="inline-flex items-center gap-1 h-6 px-1.5 rounded text-[11px] text-fg-muted hover:text-fg hover:bg-[var(--surface-hover)] transition-colors"
        title="Re-transcribe selected"
      >
        <RotateCcw className="w-3 h-3" />
        Re-transcribe
      </button>
      <button
        type="button"
        onClick={() => setTagOpen((v) => !v)}
        className="inline-flex items-center gap-1 h-6 px-1.5 rounded text-[11px] text-fg-muted hover:text-fg hover:bg-[var(--surface-hover)] transition-colors"
        title="Tag selected"
      >
        <TagIcon className="w-3 h-3" />
        Tag
      </button>
      <button
        type="button"
        onClick={onCancel}
        className="ml-auto inline-flex items-center gap-1 h-6 px-1.5 rounded text-[11px] text-fg-subtle hover:text-fg hover:bg-[var(--surface-hover)] transition-colors"
        title="Cancel selection"
      >
        <X className="w-3 h-3" />
        Cancel
      </button>

      {tagOpen && (
        <div className="absolute left-0 top-[calc(100%+4px)] z-30 w-[260px] rounded-md border border-border-strong bg-bg-elevated shadow-lg overflow-hidden">
          <input
            autoFocus
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && query.trim()) {
                e.preventDefault();
                if (exactMatch) applyTag(exactMatch.id);
                else createAndApply();
              }
              if (e.key === "Escape") setTagOpen(false);
            }}
            placeholder="Search or create…"
            className="w-full bg-bg-base border-0 border-b border-border-hairline px-3 py-2 text-[12px] text-fg placeholder:text-fg-subtle focus:outline-none"
          />
          <div className="max-h-[220px] overflow-y-auto py-1">
            {suggestions.length === 0 && query.trim() && !exactMatch && (
              <button
                onClick={createAndApply}
                disabled={busy}
                className="w-full text-left px-3 py-2 text-[12px] text-fg hover:bg-[var(--surface-hover)] flex items-center gap-1.5"
              >
                <Plus className="w-3 h-3" />
                Create "{query.trim()}" and apply
              </button>
            )}
            {suggestions.map((t) => (
              <button
                key={t.id}
                onClick={() => applyTag(t.id)}
                disabled={busy}
                className="w-full text-left px-3 py-1.5 text-[12px] text-fg hover:bg-[var(--surface-hover)] flex items-center justify-between gap-2"
              >
                <span className="truncate">{t.name}</span>
                <span className="text-[10px] text-fg-subtle tabular-nums">
                  {t.transcript_count}
                </span>
              </button>
            ))}
            {suggestions.length === 0 && !query.trim() && allTags.length === 0 && (
              <div className="px-3 py-2 text-[12px] text-fg-subtle">
                No tags yet. Type a name to create one.
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
