import { Sheet, SheetContent } from "@/components/ui/sheet";
import { HistoryList } from "./HistoryList";
import type { TranscriptRow } from "@/lib/types";

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  rows: TranscriptRow[];
  selectedId: number | null;
  onSelect: (id: number) => void;
  onDelete: (id: number) => void;
  onContextCopy?: (id: number) => void;
  onSnippetClick?: (id: number, matchedText: string) => void;
  onDeleteTranscripts: (
    ids: number[],
    options?: { clearAll?: boolean }
  ) => Promise<void> | void;
}

export function Drawer({
  open,
  onOpenChange,
  rows,
  selectedId,
  onSelect,
  onDelete,
  onContextCopy,
  onSnippetClick,
  onDeleteTranscripts,
}: Props) {
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        side="left"
        className="w-[85vw] max-w-[360px] bg-bg-base border-r border-border-hairline p-4"
      >
        <HistoryList
          rows={rows}
          selectedId={selectedId}
          onSelect={(id) => {
            onSelect(id);
            onOpenChange(false);
          }}
          onDelete={onDelete}
          onDeleteTranscripts={onDeleteTranscripts}
          onContextCopy={onContextCopy}
          onSnippetClick={
            onSnippetClick
              ? (id, text) => {
                  onSnippetClick(id, text);
                  onOpenChange(false);
                }
              : undefined
          }
          className="h-full border-0 bg-transparent p-0"
        />
      </SheetContent>
    </Sheet>
  );
}
