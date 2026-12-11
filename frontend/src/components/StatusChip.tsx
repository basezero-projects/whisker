import { cn } from "@/lib/utils";
import type { Status } from "@/lib/types";

interface Props {
  status: Status;
  className?: string;
}

export function StatusChip({ status, className }: Props) {
  return (
    <span
      className={cn(
        "inline-flex items-center h-[18px] px-2 text-[10px] font-medium uppercase tracking-[0.08em] rounded-full border",
        status === "done" && "text-fg border-border-strong",
        status === "pending" && "text-fg-muted border-border-hairline status-chip-shimmer",
        status === "error" && "text-danger border-danger/40",
        className
      )}
    >
      {status}
    </span>
  );
}
