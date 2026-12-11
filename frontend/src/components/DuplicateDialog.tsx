import { fmtTime, relativeTime } from "@/lib/format";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import type { Transcript } from "@/lib/types";

interface Props {
  existing: Transcript | null;
  onOpen: () => void;
  onReTranscribe: () => void;
  onCancel: () => void;
}

export function DuplicateDialog({
  existing,
  onOpen,
  onReTranscribe,
  onCancel,
}: Props) {
  const open = existing !== null;
  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        if (!v) onCancel();
      }}
    >
      <DialogContent className="bg-bg-elevated border-border-hairline max-w-[480px]">
        <DialogHeader>
          <DialogTitle className="text-fg">Already transcribed</DialogTitle>
          <DialogDescription className="text-[12px] text-fg-muted">
            This URL is already in your library. You can open the existing
            transcript or re-transcribe from scratch (clears the current
            result + cost).
          </DialogDescription>
        </DialogHeader>

        {existing && (
          <div className="bg-bg-elevated-2 border border-border-hairline rounded-md px-3 py-2 space-y-1">
            <div className="text-[13px] text-fg font-medium line-clamp-2">
              {existing.title || existing.url}
            </div>
            <div className="text-[11px] text-fg-muted flex items-center gap-2">
              <span>{existing.status}</span>
              {existing.duration != null && (
                <>
                  <span>·</span>
                  <span className="font-mono">{fmtTime(existing.duration)}</span>
                </>
              )}
              <span>·</span>
              <span>{relativeTime(existing.created_at)}</span>
              {existing.tags && existing.tags.length > 0 && (
                <>
                  <span>·</span>
                  <span>{existing.tags.map((t) => t.name).join(", ")}</span>
                </>
              )}
            </div>
          </div>
        )}

        <DialogFooter>
          <Button
            variant="outline"
            onClick={onCancel}
            className="bg-bg-elevated-2 border-border-hairline text-fg"
          >
            Cancel
          </Button>
          <Button
            variant="outline"
            onClick={onReTranscribe}
            className="bg-bg-elevated-2 border-border-hairline text-fg"
          >
            Re-transcribe
          </Button>
          <Button
            onClick={onOpen}
            className="bg-fg-brightest text-[#0a0a0a] hover:bg-fg-muted font-semibold"
          >
            Open existing
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
