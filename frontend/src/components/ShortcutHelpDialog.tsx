import { HelpCircle } from "lucide-react";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";

import { isMac, modKey, shiftKey } from "@/lib/platform";

const SHORTCUTS: Array<{ keys: string; label: string }> = [
  { keys: `${modKey}K`, label: "Focus URL bar" },
  { keys: "Enter (URL bar)", label: "Submit URL" },
  { keys: `${modKey}B`, label: "Toggle history sidebar" },
  { keys: "/", label: "Focus history filter" },
  { keys: "J / K", label: "Next / previous history item" },
  { keys: "Enter", label: "Open focused item" },
  { keys: `${modKey}${shiftKey}C`, label: "Copy transcript" },
  { keys: `${modKey}V`, label: "Transcribe clipboard URL" },
  { keys: "Right-click history row", label: "Copy that transcript" },
  { keys: `${modKey}.`, label: "Toggle reading mode" },
  { keys: "Space", label: "Play / pause audio" },
  { keys: "← / →", label: "Seek ±5s" },
  { keys: isMac ? "⇧← / ⇧→" : "Shift+← / Shift+→", label: "Seek ±30s" },
  { keys: "Esc", label: "Close drawer / cancel edit / exit reading" },
  { keys: "?", label: "Show this help" },
];

interface Props {
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  hideTrigger?: boolean;
}

export function ShortcutHelpDialog({ open, onOpenChange, hideTrigger }: Props) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      {!hideTrigger && (
        <DialogTrigger asChild>
          <Button
            variant="ghost"
            size="icon"
            className="h-8 w-8 text-fg-muted hover:text-fg"
            aria-label="Keyboard shortcuts"
          >
            <HelpCircle className="w-4 h-4" />
          </Button>
        </DialogTrigger>
      )}
      <DialogContent className="bg-bg-elevated border-border-hairline">
        <DialogHeader>
          <DialogTitle className="text-fg">Keyboard shortcuts</DialogTitle>
        </DialogHeader>
        <div className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-[13px]">
          {SHORTCUTS.map((s) => (
            <div key={s.keys} className="contents">
              <kbd className="font-mono text-fg-muted">{s.keys}</kbd>
              <span className="text-fg">{s.label}</span>
            </div>
          ))}
        </div>
      </DialogContent>
    </Dialog>
  );
}
