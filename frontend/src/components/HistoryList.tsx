import { useMemo, useRef, useState, useEffect } from "react";
import { AlertTriangle, ChevronDown, ChevronRight, Settings2, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Input } from "@/components/ui/input";
import { HistoryItem } from "./HistoryItem";
import { TagPill } from "./TagPill";
import { RulesManagerDialog } from "./RulesManagerDialog";
import { BulkActionBar } from "./BulkActionBar";
import { SortMenu, type SortKey } from "./SortMenu";
import { api } from "@/lib/api";
import { parseUtcTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { SearchHit, TagWithCount, TranscriptRow } from "@/lib/types";

const FTS_MIN = 3;
const FTS_DEBOUNCE_MS = 300;

const SORT_STORAGE_KEY = "whisker:history-sort";
const DEFAULT_SORT: SortKey = "date-desc";

function readSort(): SortKey {
  try {
    const v = localStorage.getItem(SORT_STORAGE_KEY);
    if (
      v === "date-desc" ||
      v === "date-asc" ||
      v === "duration-desc" ||
      v === "duration-asc" ||
      v === "title-asc" ||
      v === "title-desc"
    ) {
      return v;
    }
  } catch {
    // ignore
  }
  return DEFAULT_SORT;
}

interface Props {
  rows: TranscriptRow[];
  selectedId: number | null;
  onSelect: (id: number) => void;
  onDelete: (id: number) => void;
  onContextCopy?: (id: number) => void;
  onSnippetClick?: (id: number, matchedText: string) => void;
  onActiveSearchQueryChange?: (q: string | null) => void;
  onRefresh?: () => Promise<unknown> | unknown;
  filterRef?: React.MutableRefObject<HTMLInputElement | null>;
  className?: string;
  // Multi-select (optional: when omitted, selection mode is disabled entirely)
  selectedIds?: Set<number>;
  onToggleSelect?: (
    id: number,
    opts: { shift: boolean; mod: boolean },
    visibleOrderedIds: number[]
  ) => void;
  onClearSelection?: () => void;
  onDeleteTranscripts?: (
    ids: number[],
    options?: { clearAll?: boolean }
  ) => Promise<void> | void;
}

export function HistoryList({
  rows,
  selectedId,
  onSelect,
  onDelete,
  onContextCopy,
  onSnippetClick,
  onActiveSearchQueryChange,
  onRefresh,
  filterRef,
  className,
  selectedIds,
  onToggleSelect,
  onClearSelection,
  onDeleteTranscripts,
}: Props) {
  const [filter, setFilter] = useState("");
  const [activeTagIds, setActiveTagIds] = useState<Set<number>>(new Set());
  const [allTags, setAllTags] = useState<TagWithCount[]>([]);
  const [rulesOpen, setRulesOpen] = useState(false);
  const [searchHits, setSearchHits] = useState<SearchHit[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [tagsExpanded, setTagsExpanded] = useState<boolean>(() => {
    try {
      return localStorage.getItem("whisker:tag-filter-expanded") === "1";
    } catch {
      return false;
    }
  });
  const [sortKey, setSortKey] = useState<SortKey>(() => readSort());
  const internalRef = useRef<HTMLInputElement | null>(null);

  const multiSelectEnabled = !!selectedIds && !!onToggleSelect;
  const selectionCount = selectedIds?.size ?? 0;
  const selectionMode = multiSelectEnabled && selectionCount > 0;

  const toggleTagsExpanded = () => {
    setTagsExpanded((v) => {
      const next = !v;
      try {
        localStorage.setItem("whisker:tag-filter-expanded", next ? "1" : "0");
      } catch {
        // ignore
      }
      return next;
    });
  };

  const handleSortChange = (k: SortKey) => {
    setSortKey(k);
    try {
      localStorage.setItem(SORT_STORAGE_KEY, k);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    if (filterRef) filterRef.current = internalRef.current;
  }, [filterRef]);

  useEffect(() => {
    const load = () => api.listTags().then(setAllTags).catch(() => {});
    load();
    const onTagsChanged = () => load();
    window.addEventListener("whisker:tags-changed", onTagsChanged);
    return () => window.removeEventListener("whisker:tags-changed", onTagsChanged);
  }, []);

  // Debounced full-text search: only kicks in for queries >= 3 chars.
  useEffect(() => {
    const q = filter.trim();
    if (q.length < FTS_MIN) {
      setSearchHits(null);
      setSearching(false);
      onActiveSearchQueryChange?.(null);
      return;
    }
    const controller = new AbortController();
    setSearching(true);
    const h = window.setTimeout(async () => {
      try {
        const hits = await api.searchTranscripts(q, 40, { signal: controller.signal });
        if (controller.signal.aborted) return;
        setSearchHits(hits);
        onActiveSearchQueryChange?.(q);
      } catch {
        if (controller.signal.aborted) return;
        setSearchHits(null);
        onActiveSearchQueryChange?.(null);
      } finally {
        if (!controller.signal.aborted) setSearching(false);
      }
    }, FTS_DEBOUNCE_MS);
    return () => {
      window.clearTimeout(h);
      controller.abort();
    };
  }, [filter, onActiveSearchQueryChange]);

  const toggleTag = (id: number) => {
    setActiveTagIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const filtered = useMemo(() => {
    const q = filter.trim().toLowerCase();
    const useFts = searchHits !== null && q.length >= FTS_MIN;
    // Source rows: either the FTS hits (ranked) or the full list.
    const source: (TranscriptRow | SearchHit)[] = useFts ? searchHits : rows;
    const matched = source.filter((r) => {
      if (activeTagIds.size > 0) {
        const rowTagIds = new Set((r.tags || []).map((t) => t.id));
        for (const id of activeTagIds) if (!rowTagIds.has(id)) return false;
      }
      if (!useFts && q) {
        if (
          !(r.title || "").toLowerCase().includes(q) &&
          !(r.url || "").toLowerCase().includes(q)
        )
          return false;
      }
      return true;
    });

    // When FTS is active and the user hasn't changed the default sort,
    // preserve FTS relevance ranking.
    if (useFts && sortKey === DEFAULT_SORT) return matched;

    // Stable sort using the matched array's existing order as the tiebreaker.
    const indexed = matched.map((r, i) => ({ r, i }));
    const cmpDate = (a: TranscriptRow, b: TranscriptRow) => {
      const at = parseUtcTime(a.created_at);
      const bt = parseUtcTime(b.created_at);
      return (Number.isFinite(bt) ? bt : 0) - (Number.isFinite(at) ? at : 0);
    };
    const cmpDur = (a: TranscriptRow, b: TranscriptRow) => {
      const av = a.duration ?? -1;
      const bv = b.duration ?? -1;
      return bv - av;
    };
    const cmpTitle = (a: TranscriptRow, b: TranscriptRow) => {
      const av = (a.title || a.url || "").toLowerCase();
      const bv = (b.title || b.url || "").toLowerCase();
      return av.localeCompare(bv);
    };

    indexed.sort((x, y) => {
      let c = 0;
      switch (sortKey) {
        case "date-desc":
          c = cmpDate(x.r, y.r);
          break;
        case "date-asc":
          c = -cmpDate(x.r, y.r);
          break;
        case "duration-desc":
          c = cmpDur(x.r, y.r);
          break;
        case "duration-asc":
          c = -cmpDur(x.r, y.r);
          break;
        case "title-asc":
          c = cmpTitle(x.r, y.r);
          break;
        case "title-desc":
          c = -cmpTitle(x.r, y.r);
          break;
      }
      if (c !== 0) return c;
      // Tiebreaker: created_at desc, then original order for stability.
      const tb = cmpDate(x.r, y.r);
      if (tb !== 0) return tb;
      return x.i - y.i;
    });

    return indexed.map((o) => o.r);
  }, [rows, filter, activeTagIds, searchHits, sortKey]);

  const visibleOrderedIds = useMemo(() => filtered.map((r) => r.id), [filtered]);

  const tagsInUse = allTags.filter((t) => t.transcript_count > 0);
  const ftsActive = searchHits !== null && filter.trim().length >= FTS_MIN;
  const snippetById = useMemo(() => {
    const m = new Map<number, string>();
    if (ftsActive) for (const h of searchHits!) m.set(h.id, h.snippet);
    return m;
  }, [ftsActive, searchHits]);

  const selectedVisibleIds = useMemo(() => {
    if (!selectedIds) return [] as number[];
    return filtered.map((r) => r.id).filter((id) => selectedIds.has(id));
  }, [filtered, selectedIds]);

  const runBulkDelete = async () => {
    if (!multiSelectEnabled || selectionCount === 0 || !onDeleteTranscripts) return;
    const ids = selectedVisibleIds.length > 0 ? selectedVisibleIds : Array.from(selectedIds!);
    await onDeleteTranscripts(ids);
  };

  const runBulkRetranscribe = async () => {
    if (!multiSelectEnabled || selectionCount === 0) return;
    const ids = selectedVisibleIds.length > 0 ? selectedVisibleIds : Array.from(selectedIds!);
    const ok = window.confirm(
      `Re-transcribe ${ids.length} transcript${
        ids.length === 1 ? "" : "s"
      }? Existing text will be replaced.`
    );
    if (!ok) return;
    try {
      for (const id of ids) {
        // eslint-disable-next-line no-await-in-loop
        await api.retranscribe(id);
      }
      toast.success(`Re-queued ${ids.length} transcript${ids.length === 1 ? "" : "s"}`);
      onClearSelection?.();
      await onRefresh?.();
    } catch (e) {
      toast.error(`Bulk re-transcribe failed: ${(e as Error).message}`);
    }
  };

  const runBulkTag = async (tagId: number) => {
    if (!multiSelectEnabled || selectionCount === 0) return;
    const ids = selectedVisibleIds.length > 0 ? selectedVisibleIds : Array.from(selectedIds!);
    try {
      // Need each row's current tags to avoid clobbering.
      const byId = new Map<number, TranscriptRow>();
      for (const r of rows) byId.set(r.id, r);
      let applied = 0;
      for (const id of ids) {
        const row = byId.get(id);
        if (!row) continue;
        const existing = (row.tags || []).map((t) => t.id);
        if (existing.includes(tagId)) continue;
        const next = [...existing, tagId];
        // eslint-disable-next-line no-await-in-loop
        await api.setTranscriptTags(id, next);
        applied += 1;
      }
      toast.success(
        applied === 0
          ? "Tag already applied to all selected"
          : `Tagged ${applied} transcript${applied === 1 ? "" : "s"}`
      );
      window.dispatchEvent(new CustomEvent("whisker:tags-changed"));
      onClearSelection?.();
      await onRefresh?.();
    } catch (e) {
      toast.error(`Bulk tag failed: ${(e as Error).message}`);
    }
  };

  return (
    <aside
      className={cn(
        "bg-bg-elevated border border-border-hairline rounded-[var(--radius-md)] p-4 flex flex-col min-h-0",
        className
      )}
    >
      <div className="flex items-center justify-between mb-2">
        <h2 className="m-0 text-[11px] uppercase tracking-[0.08em] font-medium text-fg-subtle">
          History
        </h2>
        <div className="flex items-center gap-0.5">
          {onDeleteTranscripts && (
            <button
              type="button"
              onClick={() =>
                onDeleteTranscripts(
                  rows.map((row) => row.id),
                  { clearAll: true }
                )
              }
              disabled={rows.length === 0}
              className="inline-flex items-center justify-center w-6 h-6 rounded text-fg-subtle hover:text-danger hover:bg-danger/10 transition-colors disabled:opacity-30 disabled:pointer-events-none"
              title="Clear history"
              aria-label={`Clear history${
                rows.length > 0
                  ? ` (${rows.length} transcript${rows.length === 1 ? "" : "s"})`
                  : ""
              }`}
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          )}
          <button
            type="button"
            onClick={() => setRulesOpen(true)}
            className="inline-flex items-center justify-center w-6 h-6 rounded text-fg-subtle hover:text-fg hover:bg-[var(--surface-hover)] transition-colors"
            title="Auto-tag rules"
            aria-label="Auto-tag rules"
          >
            <Settings2 className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
      <RulesManagerDialog
        open={rulesOpen}
        onOpenChange={setRulesOpen}
        onChanged={() => window.dispatchEvent(new CustomEvent("whisker:tags-changed"))}
      />
      <Input
        ref={internalRef}
        type="search"
        placeholder="Search title + body…"
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
        className="h-8 mb-2 bg-bg-elevated-2 border-border-hairline text-[12px]"
      />
      {selectionMode && (
        <BulkActionBar
          count={selectionCount}
          onDelete={runBulkDelete}
          onRetranscribe={runBulkRetranscribe}
          onTag={runBulkTag}
          onCancel={() => onClearSelection?.()}
        />
      )}
      {!selectionMode && (
        <div className="flex items-center mb-2">
          <SortMenu value={sortKey} onChange={handleSortChange} />
        </div>
      )}
      {searching && (
        <div className="text-[10px] text-fg-subtle mb-2 -mt-1">searching…</div>
      )}
      {(() => {
        const errored = rows.filter((r) => r.status === "error");
        if (errored.length === 0) return null;
        return (
          <div className="mb-3 flex items-center gap-2 px-2 py-1.5 rounded-md border border-danger/40 bg-danger/5 text-[11px] text-fg-muted">
            <AlertTriangle className="w-3 h-3 text-danger shrink-0" />
            <span>
              <span className="text-fg">{errored.length}</span> failed
            </span>
            <button
              type="button"
              onClick={async () => {
                try {
                  const res = await api.retranscribeAllErrored();
                  toast.success(`Re-queued ${res.queued} transcript${res.queued === 1 ? "" : "s"}`);
                  await onRefresh?.();
                } catch (e) {
                  toast.error((e as Error).message);
                }
              }}
              className="ml-auto text-fg hover:text-fg-brightest underline underline-offset-2"
            >
              Retry all
            </button>
          </div>
        );
      })()}
      {tagsInUse.length > 0 && (
        <div className="mb-3">
          <button
            type="button"
            onClick={toggleTagsExpanded}
            className="w-full inline-flex items-center gap-1.5 text-[11px] text-fg-subtle hover:text-fg transition-colors py-0.5"
          >
            {tagsExpanded ? (
              <ChevronDown className="w-3 h-3" />
            ) : (
              <ChevronRight className="w-3 h-3" />
            )}
            <span>Filter by tag</span>
            {activeTagIds.size > 0 && (
              <span className="text-fg font-medium">· {activeTagIds.size} selected</span>
            )}
            {activeTagIds.size > 0 && (
              <span
                role="button"
                tabIndex={0}
                onClick={(e) => {
                  e.stopPropagation();
                  setActiveTagIds(new Set());
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    e.stopPropagation();
                    setActiveTagIds(new Set());
                  }
                }}
                className="ml-auto text-[10px] text-fg-subtle hover:text-fg underline underline-offset-2 cursor-pointer"
              >
                clear
              </span>
            )}
          </button>
          {tagsExpanded && (
            <div className="flex flex-wrap gap-1 mt-2">
              {tagsInUse.map((t) => (
                <TagPill
                  key={t.id}
                  name={t.name}
                  size="sm"
                  active={activeTagIds.has(t.id)}
                  onClick={() => toggleTag(t.id)}
                />
              ))}
            </div>
          )}
        </div>
      )}
      <ul className="list-none p-0 m-0 overflow-y-auto flex-1 min-h-0 space-y-1">
        {filtered.length === 0 && (
          <li className="px-2 py-2 text-[12px] text-fg-subtle">
            {filter ? "No matches" : "No transcripts yet"}
          </li>
        )}
        {filtered.map((r) => (
          <HistoryItem
            key={r.id}
            row={r}
            active={r.id === selectedId}
            selected={selectedIds?.has(r.id) ?? false}
            selectionMode={selectionMode}
            onSelect={() => onSelect(r.id)}
            onToggleSelect={
              onToggleSelect
                ? (opts) => onToggleSelect(r.id, opts, visibleOrderedIds)
                : undefined
            }
            onDelete={() => onDelete(r.id)}
            onContextCopy={onContextCopy ? () => onContextCopy(r.id) : undefined}
            snippet={snippetById.get(r.id)}
            onSnippetClick={
              onSnippetClick ? (text) => onSnippetClick(r.id, text) : undefined
            }
          />
        ))}
      </ul>
    </aside>
  );
}
