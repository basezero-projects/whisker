import { useEffect, useRef, useState } from "react";
import { ChevronDown, Plus, X } from "lucide-react";
import { cn } from "@/lib/utils";

interface TagOption {
  id: number;
  name: string;
  transcript_count: number;
}

interface Props {
  value: number | null;
  onChange: (tagId: number | null) => void;
  onCreateNew: (name: string) => Promise<{ id: number; name: string }>;
  tags: TagOption[];
  disabled?: boolean;
  placeholder?: string;
}

/**
 * Single-select combobox mirroring TagPicker's visual + keyboard behavior.
 * Renders a search-input + autocomplete list + "Create new" row.
 * Used in RulesManagerDialog's Add-rule form.
 */
export function TagCombobox({
  value,
  onChange,
  onCreateNew,
  tags,
  disabled,
  placeholder = "Pick or create a tag…",
}: Props) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const wrapRef = useRef<HTMLDivElement>(null);

  const selected = value != null ? tags.find((t) => t.id === value) || null : null;

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) {
        setOpen(false);
        setQuery("");
      }
    };
    window.addEventListener("mousedown", onDown);
    return () => window.removeEventListener("mousedown", onDown);
  }, [open]);

  const q = query.trim().toLowerCase();
  const suggestions = tags.filter((t) => !q || t.name.toLowerCase().includes(q));
  const exactMatch = tags.find((t) => t.name.toLowerCase() === q);

  const pick = (id: number) => {
    onChange(id);
    setOpen(false);
    setQuery("");
  };

  const createAndPick = async () => {
    const name = query.trim();
    if (!name || busy) return;
    setBusy(true);
    try {
      const created = await onCreateNew(name);
      onChange(created.id);
      setOpen(false);
      setQuery("");
    } finally {
      setBusy(false);
    }
  };

  const clearSelection = (e: React.MouseEvent) => {
    e.stopPropagation();
    onChange(null);
  };

  return (
    <div ref={wrapRef} className="relative">
      <button
        type="button"
        onClick={() => {
          if (disabled) return;
          setOpen((o) => !o);
        }}
        disabled={disabled}
        className={cn(
          "flex items-center justify-between gap-2 w-full h-8 px-2.5 rounded-md",
          "bg-bg-elevated-2 border border-border-hairline",
          "text-[12px] text-fg",
          "hover:border-border-strong focus:outline-none focus:border-border-strong",
          "disabled:opacity-60 disabled:cursor-not-allowed"
        )}
      >
        {selected ? (
          <span className="flex items-center gap-1.5 min-w-0">
            <span className="truncate">{selected.name}</span>
            {!disabled && (
              <span
                role="button"
                aria-label="Clear tag"
                onClick={clearSelection}
                className="inline-flex items-center justify-center w-4 h-4 rounded text-fg-subtle hover:text-fg"
              >
                <X className="w-3 h-3" />
              </span>
            )}
          </span>
        ) : (
          <span className="text-fg-subtle truncate">{placeholder}</span>
        )}
        <ChevronDown
          className={cn(
            "w-3.5 h-3.5 text-fg-subtle flex-shrink-0 transition-transform",
            open && "rotate-180"
          )}
        />
      </button>
      {open && (
        <div className="absolute top-full left-0 right-0 mt-1 z-30 bg-bg-elevated-2 border border-border-hairline rounded-md overflow-hidden shadow-lg">
          <input
            autoFocus
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && query.trim()) {
                e.preventDefault();
                if (exactMatch) pick(exactMatch.id);
                else createAndPick();
              }
              if (e.key === "Escape") {
                setOpen(false);
                setQuery("");
              }
            }}
            placeholder="Search or create…"
            className="w-full bg-bg-base border-0 border-b border-border-hairline px-3 py-2.5 text-[12px] text-fg placeholder:text-fg-subtle focus:outline-none"
          />
          <div className="max-h-[220px] overflow-y-auto py-1">
            {query.trim() && !exactMatch && (
              <button
                type="button"
                onClick={createAndPick}
                disabled={busy}
                className="w-full text-left px-3 py-2 text-[12px] text-fg hover:bg-[var(--surface-hover)] flex items-center gap-1.5"
              >
                <Plus className="w-3 h-3" />
                Create "{query.trim()}" as new tag
              </button>
            )}
            {suggestions.map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => pick(t.id)}
                disabled={busy}
                className={cn(
                  "w-full text-left px-3 py-2 text-[12px] text-fg hover:bg-[var(--surface-hover)] flex items-center justify-between gap-2",
                  value === t.id && "bg-[var(--surface-active)]"
                )}
              >
                <span className="truncate">{t.name}</span>
                <span className="text-[10px] text-fg-subtle tabular-nums">
                  {t.transcript_count}
                </span>
              </button>
            ))}
            {suggestions.length === 0 && !query.trim() && tags.length === 0 && (
              <div className="px-3 py-2 text-[12px] text-fg-subtle">
                No tags yet. Type a name to create one.
              </div>
            )}
            {suggestions.length === 0 && query.trim() && exactMatch && (
              // exact match already shown above in the list
              <></>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
