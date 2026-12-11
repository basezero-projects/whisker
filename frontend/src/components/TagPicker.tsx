import { useEffect, useRef, useState } from "react";
import { Plus } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import type { Tag, TagWithCount } from "@/lib/types";
import { TagPill } from "./TagPill";

interface Props {
  transcriptId: number;
  tags: Tag[];
  onChanged: () => void;
}

export function TagPicker({ transcriptId, tags, onChanged }: Props) {
  const [allTags, setAllTags] = useState<TagWithCount[]>([]);
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const load = () => {
      api.listTags().then(setAllTags).catch(() => {});
    };
    load();
    window.addEventListener("whisker:tags-changed", load);
    return () => window.removeEventListener("whisker:tags-changed", load);
  }, []);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener("mousedown", onDown);
    return () => window.removeEventListener("mousedown", onDown);
  }, [open]);

  const assignedIds = new Set(tags.map((t) => t.id));
  const q = query.trim().toLowerCase();
  const suggestions = allTags
    .filter((t) => !assignedIds.has(t.id))
    .filter((t) => !q || t.name.toLowerCase().includes(q));
  const exactMatch = allTags.find((t) => t.name.toLowerCase() === q);

  const setTags = async (nextIds: number[]): Promise<boolean> => {
    if (busy) return false;
    setBusy(true);
    try {
      await api.setTranscriptTags(transcriptId, nextIds);
      onChanged();
      return true;
    } catch (e) {
      toast.error(`Couldn't update tags: ${(e as Error).message}`);
      return false;
    } finally {
      setBusy(false);
    }
  };

  const add = async (tagId: number) => {
    if (busy || assignedIds.has(tagId)) return;
    const ok = await setTags([...Array.from(assignedIds), tagId]);
    if (ok) setQuery("");
  };

  const remove = async (tagId: number) => {
    if (busy) return;
    const next = Array.from(assignedIds).filter((id) => id !== tagId);
    await setTags(next);
  };

  const createAndAdd = async () => {
    if (busy) return;
    const name = query.trim();
    if (!name) return;
    setBusy(true);
    try {
      const t = await api.createTag(name);
      const fresh = await api.listTags();
      setAllTags(fresh);
      await api.setTranscriptTags(transcriptId, [
        ...Array.from(assignedIds),
        t.id,
      ]);
      setQuery("");
      onChanged();
    } catch (e) {
      toast.error(`Couldn't create tag: ${(e as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div ref={wrapRef} className="relative flex items-center gap-1.5 flex-wrap">
      {tags.map((t) => (
        <TagPill
          key={t.id}
          name={t.name}
          onRemove={busy ? undefined : () => void remove(t.id)}
        />
      ))}
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="inline-flex items-center gap-1 h-6 px-2 text-[11px] text-fg-subtle rounded-full border border-dashed border-border-hairline hover:border-border-strong hover:text-fg transition-colors"
      >
        <Plus className="w-3 h-3" />
        {tags.length === 0 ? "Add tag" : "Add"}
      </button>
      {open && (
        <div className="absolute top-full left-0 mt-1 z-20 min-w-[240px] bg-bg-elevated-2 border border-border-hairline rounded-md overflow-hidden shadow-lg">
          <input
            autoFocus
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && query.trim()) {
                e.preventDefault();
                if (busy) return;
                if (exactMatch) void add(exactMatch.id);
                else void createAndAdd();
              }
              if (e.key === "Escape") setOpen(false);
            }}
            placeholder="Search or create..."
            className="w-full bg-bg-base border-0 border-b border-border-hairline px-3 py-2.5 text-[12px] text-fg placeholder:text-fg-subtle focus:outline-none"
          />
          <div className="max-h-[220px] overflow-y-auto py-1">
            {suggestions.length === 0 && query.trim() && !exactMatch && (
              <button
                onClick={() => void createAndAdd()}
                disabled={busy}
                className="w-full text-left px-3 py-2 text-[12px] text-fg hover:bg-[var(--surface-hover)] flex items-center gap-1.5"
              >
                <Plus className="w-3 h-3" />
                Create "{query.trim()}"
              </button>
            )}
            {suggestions.map((t) => (
              <button
                key={t.id}
                onClick={() => void add(t.id)}
                disabled={busy}
                className="w-full text-left px-3 py-2 text-[12px] text-fg hover:bg-[var(--surface-hover)] flex items-center justify-between gap-2"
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
