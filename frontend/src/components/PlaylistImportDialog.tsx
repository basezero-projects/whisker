import { useEffect, useMemo, useState } from "react";
import { Check, Loader2 } from "lucide-react";
import { toast } from "sonner";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { fmtTime } from "@/lib/format";
import type { PlaylistPreview } from "@/lib/types";

interface Props {
  url: string | null; // non-null means "expand this URL as a playlist"
  visualMode: boolean;
  onCancel: () => void;
  onSubmitted: (result: { queued: number; skipped: number }) => void;
}

export function PlaylistImportDialog({ url, visualMode, onCancel, onSubmitted }: Props) {
  const [preview, setPreview] = useState<PlaylistPreview | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [tagName, setTagName] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!url) {
      setPreview(null);
      setError(null);
      setSelected(new Set());
      setTagName("");
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    api
      .previewPlaylist(url)
      .then((p) => {
        if (cancelled) return;
        setPreview(p);
        // Default-select everything not already in the library
        setSelected(
          new Set(p.items.filter((i) => !i.existing_id).map((i) => i.url))
        );
        if (p.title) setTagName(p.title.slice(0, 48));
      })
      .catch((e) => !cancelled && setError((e as Error).message))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [url]);

  const newCount = useMemo(
    () => preview?.items.filter((i) => !i.existing_id).length ?? 0,
    [preview]
  );
  const selectedCount = selected.size;

  const toggle = (u: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(u)) next.delete(u);
      else next.add(u);
      return next;
    });
  };

  const selectAll = () => {
    if (!preview) return;
    setSelected(
      new Set(preview.items.filter((i) => !i.existing_id).map((i) => i.url))
    );
  };

  const selectNone = () => setSelected(new Set());

  const submit = async () => {
    if (!preview || selected.size === 0) return;
    setSubmitting(true);
    try {
      const urls = preview.items
        .filter((i) => selected.has(i.url))
        .map((i) => i.url);
      const result = await api.submitPlaylist(
        urls,
        tagName.trim() || undefined,
        visualMode
      );
      onSubmitted({ queued: result.queued, skipped: result.skipped });
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog open={url !== null} onOpenChange={(v) => !v && onCancel()}>
      <DialogContent className="bg-bg-elevated border-border-hairline max-w-[640px]">
        <DialogHeader>
          <DialogTitle className="text-fg">Import playlist</DialogTitle>
          <DialogDescription className="text-[12px] text-fg-muted">
            {loading
              ? "Expanding URL…"
              : preview
              ? `${preview.count} video${preview.count === 1 ? "" : "s"} found · ${newCount} new`
              : error
              ? "Couldn't expand this as a playlist."
              : ""}
          </DialogDescription>
        </DialogHeader>

        {loading && (
          <div className="flex items-center gap-2 text-[12px] text-fg-muted py-4">
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
            Fetching playlist metadata via yt-dlp…
          </div>
        )}

        {error && (
          <div className="text-[12px] text-danger border border-danger/40 rounded-md px-3 py-2">
            {error}
          </div>
        )}

        {preview && !loading && (
          <>
            <div className="flex items-center gap-2 text-[11px]">
              <button
                type="button"
                onClick={selectAll}
                className="text-fg-muted hover:text-fg"
              >
                Select all new
              </button>
              <span className="text-fg-subtle">·</span>
              <button
                type="button"
                onClick={selectNone}
                className="text-fg-muted hover:text-fg"
              >
                None
              </button>
              <div className="flex-1" />
              <span className="text-fg-subtle">
                {selectedCount} selected
              </span>
            </div>

            <div className="max-h-[300px] overflow-y-auto space-y-0.5 border border-border-hairline rounded-md p-1">
              {preview.items.map((item) => {
                const isExisting = item.existing_id !== null;
                const isSelected = selected.has(item.url);
                return (
                  <button
                    key={item.url}
                    type="button"
                    onClick={() => !isExisting && toggle(item.url)}
                    disabled={isExisting}
                    className="w-full flex items-center gap-2 px-2 py-1.5 rounded text-left text-[12px] hover:bg-[var(--surface-hover)] disabled:opacity-60 disabled:cursor-default"
                  >
                    <span
                      className={`shrink-0 w-4 h-4 rounded border inline-flex items-center justify-center ${
                        isExisting
                          ? "bg-bg-elevated-2 border-border-hairline"
                          : isSelected
                          ? "bg-fg-brightest border-fg-brightest"
                          : "border-border-strong"
                      }`}
                    >
                      {(isExisting || isSelected) && (
                        <Check className={`w-2.5 h-2.5 ${isExisting ? "text-fg-subtle" : "text-[#0a0a0a]"}`} />
                      )}
                    </span>
                    <span className="truncate flex-1 text-fg">{item.title}</span>
                    {item.duration != null && (
                      <span className="text-fg-subtle font-mono text-[11px]">
                        {fmtTime(item.duration)}
                      </span>
                    )}
                    {isExisting && (
                      <span className="text-[10px] text-fg-subtle uppercase tracking-[0.06em]">
                        in library
                      </span>
                    )}
                  </button>
                );
              })}
            </div>

            <div className="flex items-center gap-2">
              <label className="text-[11px] uppercase tracking-[0.08em] text-fg-subtle">
                Tag
              </label>
              <Input
                value={tagName}
                onChange={(e) => setTagName(e.target.value)}
                placeholder="optional — tag all queued videos"
                className="h-8 bg-bg-elevated-2 border-border-hairline text-[12px] flex-1"
                disabled={submitting}
              />
            </div>
            {visualMode && (
              <div className="rounded-md border border-border-hairline bg-bg-elevated-2 px-3 py-2 text-[11px] text-fg-muted">
                Visual transcripts will be generated after each transcription.
              </div>
            )}
          </>
        )}

        <DialogFooter>
          <Button
            variant="outline"
            onClick={onCancel}
            disabled={submitting}
            className="bg-bg-elevated-2 border-border-hairline text-fg"
          >
            Cancel
          </Button>
          <Button
            onClick={submit}
            disabled={submitting || !preview || selectedCount === 0}
            className="bg-fg-brightest text-[#0a0a0a] hover:bg-fg-muted font-semibold"
          >
            {submitting
              ? "Queueing…"
              : `Queue ${selectedCount} video${selectedCount === 1 ? "" : "s"}`}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
