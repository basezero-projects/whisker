import { cn } from "@/lib/utils";

interface Props {
  count: number;
  onClick?: () => void;
  className?: string;
}

export function QueueBadge({ count, onClick, className }: Props) {
  if (count <= 0) return null;
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "inline-flex items-center gap-1.5 h-6 px-2.5 text-[11px] text-fg-muted rounded-full border border-border-hairline hover:border-border-strong hover:text-fg transition-colors",
        className
      )}
    >
      <span className="relative flex h-1.5 w-1.5">
        <span className="absolute inline-flex h-full w-full rounded-full bg-fg opacity-60 animate-ping" />
        <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-fg" />
      </span>
      {count} processing
    </button>
  );
}
