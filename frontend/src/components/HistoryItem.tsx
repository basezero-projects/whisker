import { Check, Trash2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { fmtTime, relativeTime } from "@/lib/format";
import { StatusChip } from "./StatusChip";
import { TagPill } from "./TagPill";
import type { TranscriptRow } from "@/lib/types";

interface Props {
  row: TranscriptRow;
  active: boolean;
  selected?: boolean;
  selectionMode?: boolean;
  onSelect: () => void;
  onToggleSelect?: (opts: { shift: boolean; mod: boolean }) => void;
  onDelete: () => void;
  onContextCopy?: () => void;
  snippet?: string;
  onSnippetClick?: (matchedText: string) => void;
}

// Renders an FTS5 snippet containing <mark>...</mark> tags without innerHTML.
function renderSnippet(raw: string): React.ReactNode {
  const parts = raw.split(/(<mark>[\s\S]*?<\/mark>)/gi);
  return (
    <span className="text-[11px] text-fg-muted">
      {parts.map((part, i) => {
        const match = /^<mark>([\s\S]*?)<\/mark>$/i.exec(part);
        if (match) {
          return (
            <mark
              key={i}
              className="bg-[var(--surface-active)] text-fg-brightest px-0.5 rounded-sm"
            >
              {match[1]}
            </mark>
          );
        }
        return part ? <span key={i}>{part}</span> : null;
      })}
    </span>
  );
}

function extractFirstMark(raw: string): string | null {
  const m = /<mark>([\s\S]*?)<\/mark>/i.exec(raw);
  return m ? m[1] : null;
}

export function HistoryItem({
  row,
  active,
  selected = false,
  selectionMode = false,
  onSelect,
  onToggleSelect,
  onDelete,
  onContextCopy,
  snippet,
  onSnippetClick,
}: Props) {
  const handleClick = (e: React.MouseEvent) => {
    const mod = e.metaKey || e.ctrlKey;
    const shift = e.shiftKey;
    if (onToggleSelect && (selectionMode || shift || mod)) {
      onToggleSelect({ shift, mod });
      return;
    }
    onSelect();
  };

  return (
    <li
      role="button"
      tabIndex={0}
      onClick={handleClick}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onSelect();
        }
      }}
      onContextMenu={(e) => {
        if (!onContextCopy || row.status !== "done") return;
        e.preventDefault();
        onContextCopy();
      }}
      className={cn(
        "group relative cursor-pointer rounded-md px-3 py-2.5 transition-colors duration-150",
        "hover:bg-[var(--surface-hover)]",
        active && !selected && "bg-[var(--surface-active)] border-l-2 border-l-border-hard pl-[10px]",
        selected && "bg-[var(--surface-active)]"
      )}
    >
      {selected && (
        <div
          className="absolute top-1.5 left-1.5 flex items-center justify-center w-4 h-4 rounded-full bg-fg-brightest text-bg-base shadow-sm"
          aria-label="Selected"
        >
          <Check className="w-2.5 h-2.5" strokeWidth={3} />
        </div>
      )}
      {!selectionMode && (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            onDelete();
          }}
          className={cn(
            "absolute top-1.5 right-1.5 flex items-center justify-center w-5 h-5 rounded text-fg-subtle hover:bg-danger hover:text-danger-fg transition-all",
            "opacity-0 group-hover:opacity-100 group-focus-within:opacity-100",
            active && "opacity-100"
          )}
          aria-label="Delete transcript"
          title="Delete transcript"
        >
          <Trash2 className="w-3 h-3" />
        </button>
      )}
      <div
        className={cn(
          "pr-6 line-clamp-2 leading-snug",
          selected && "pl-5",
          active ? "text-fg-brightest font-semibold" : "text-fg"
        )}
      >
        {row.title || row.url}
      </div>
      <div className="flex items-center gap-2 mt-1.5 text-[11px] text-fg-muted">
        <StatusChip status={row.status} />
        {row.duration != null && (
          <span className="font-mono">{fmtTime(row.duration)}</span>
        )}
        <span>·</span>
        <span>{relativeTime(row.created_at)}</span>
      </div>
      {snippet &&
        (onSnippetClick ? (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              const mark = extractFirstMark(snippet);
              onSelect();
              if (mark) onSnippetClick(mark);
            }}
            className="mt-1.5 pr-6 line-clamp-2 leading-snug w-full text-left rounded-sm hover:bg-[var(--surface-hover)] transition-colors cursor-pointer"
            title="Jump to this moment in the audio"
          >
            {renderSnippet(snippet)}
          </button>
        ) : (
          <div className="mt-1.5 pr-6 line-clamp-2 leading-snug">
            {renderSnippet(snippet)}
          </div>
        ))}
      {row.tags && row.tags.length > 0 && (
        <div className="flex flex-wrap gap-1 mt-1.5 pr-6">
          {row.tags.slice(0, 3).map((t) => (
            <TagPill key={t.id} name={t.name} size="sm" />
          ))}
          {row.tags.length > 3 && (
            <span className="text-[10px] text-fg-subtle self-center">
              +{row.tags.length - 3}
            </span>
          )}
        </div>
      )}
    </li>
  );
}
