import { X } from "lucide-react";
import { cn } from "@/lib/utils";

interface Props {
  name: string;
  onRemove?: () => void;
  onClick?: () => void;
  active?: boolean;
  size?: "sm" | "md";
  className?: string;
}

export function TagPill({ name, onRemove, onClick, active, size = "md", className }: Props) {
  const interactive = Boolean(onClick);
  const base =
    size === "sm"
      ? "h-[18px] px-1.5 text-[10px]"
      : "h-6 px-2 text-[11px]";
  return (
    <span
      onClick={
        onClick
          ? (e) => {
              e.stopPropagation();
              onClick();
            }
          : undefined
      }
      className={cn(
        "inline-flex items-center gap-1 rounded-full border transition-colors",
        base,
        active
          ? "bg-[var(--surface-active)] border-border-hard text-fg-brightest"
          : "bg-bg-elevated-2 border-border-hairline text-fg-muted",
        interactive && "cursor-pointer hover:border-border-strong hover:text-fg",
        className
      )}
    >
      <span className="truncate max-w-[160px]">{name}</span>
      {onRemove && (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            onRemove();
          }}
          className="inline-flex items-center justify-center -mr-0.5 rounded text-fg-subtle hover:text-fg"
          aria-label={`Remove tag ${name}`}
        >
          <X className="w-2.5 h-2.5" />
        </button>
      )}
    </span>
  );
}
