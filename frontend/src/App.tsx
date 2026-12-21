import { useCallback, useEffect, useRef, useState } from "react";
import { Toaster, toast } from "sonner";
import { AppShell } from "@/components/AppShell";
import { TitleBar } from "@/components/TitleBar";
import { ShortcutHelpDialog } from "@/components/ShortcutHelpDialog";
import { UrlBar, type UrlBarHandle } from "@/components/UrlBar";
import { HistoryList } from "@/components/HistoryList";
import { Drawer } from "@/components/Drawer";
import { Detail } from "@/components/Detail";
import { DuplicateDialog } from "@/components/DuplicateDialog";
import { PlaylistImportDialog } from "@/components/PlaylistImportDialog";
import { SettingsDialog } from "@/components/SettingsDialog";
import { ModelLoadBanner } from "@/components/ModelLoadBanner";
import { MediaStudio } from "@/components/MediaStudio";
import { looksLikePlaylist } from "@/lib/api";
import type { Transcript } from "@/lib/types";
import { useTranscripts } from "@/hooks/useTranscripts";
import { useSelectedTranscript } from "@/hooks/useSelectedTranscript";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { useDrawer } from "@/hooks/useDrawer";
import { useSidebarWidth } from "@/hooks/useSidebarWidth";
import { useSidebarPinned } from "@/hooks/useSidebarPinned";
import { useWindowTitle } from "@/hooks/useWindowTitle";
import { useKeyboardShortcut } from "@/hooks/useKeyboard";
import { isMac } from "@/lib/platform";
import { useUpdater } from "@/hooks/useUpdater";
import { api } from "@/lib/api";

// Very loose URL match: the shortcut only fires when a non-input element is
// focused, so this rejects obvious non-URL clipboard text (random prose, file
// paths, etc.) before submitting.
const URL_PASTE_PATTERN = /^https?:\/\/\S+$/i;

export default function App() {
  const narrow = useMediaQuery("(max-width: 719px)");
  const medium = useMediaQuery("(min-width: 720px) and (max-width: 959px)");
  const { rows, refresh, pendingCount } = useTranscripts();
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const selectedListStatus =
    selectedId !== null ? rows.find((r) => r.id === selectedId)?.status ?? null : null;
  const { row: selected, refresh: refreshSelected } = useSelectedTranscript(
    selectedId,
    selectedListStatus
  );
  const { open: drawerOpen, setOpen: setDrawerOpen, openDrawer, closeDrawer } = useDrawer();
  const sidebar = useSidebarWidth();
  const sidebarPinned = useSidebarPinned();
  const updater = useUpdater();
  const lastUpdateErrorRef = useRef<string | null>(null);

  useEffect(() => {
    const err = updater.state.status === "error" && updater.state.isManual ? updater.state.error : null;
    if (err && err !== lastUpdateErrorRef.current) {
      lastUpdateErrorRef.current = err;
      toast.error(`Update failed: ${err}`, {
        action: {
          label: "Try again",
          onClick: () => updater.checkForUpdates(),
        },
        onDismiss: () => updater.dismissError(),
      });
    } else if (!err) {
      lastUpdateErrorRef.current = null;
    }
  }, [updater]);

  const [studioOpen, setStudioOpen] = useState(false);

  const toggleSidebar = useCallback(() => {
    // Studio hides the history sidebar, so toggling now would flip the saved
    // pin setting where nobody can see it.
    if (studioOpen) return;
    if (narrow) setDrawerOpen(!drawerOpen);
    else sidebarPinned.toggle();
  }, [studioOpen, narrow, drawerOpen, setDrawerOpen, sidebarPinned]);
  const urlBarRef = useRef<UrlBarHandle>(null);
  const filterRef = useRef<HTMLInputElement | null>(null);
  const [helpOpen, setHelpOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [dupDialog, setDupDialog] = useState<Transcript | null>(null);
  const [playlistUrl, setPlaylistUrl] = useState<string | null>(null);
  const [readingMode, setReadingMode] = useState(false);
  const [searchSeek, setSearchSeek] = useState<{
    id: number;
    query: string;
    token: number;
  } | null>(null);
  const [searchHighlight, setSearchHighlight] = useState<{
    id: number;
    query: string;
  } | null>(null);
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [lastClickedId, setLastClickedId] = useState<number | null>(null);
  const [visualMode, setVisualMode] = useState(false);

  // Every path that shows a transcript or the library goes through here, because
  // Studio hides the history sidebar and would otherwise swallow the result.
  const selectTranscript = useCallback((id: number) => {
    setSelectedId(id);
    setStudioOpen(false);
  }, []);

  useWindowTitle(selected?.title || null);

  const clearSelection = useCallback(() => {
    setSelectedIds(new Set());
    setLastClickedId(null);
  }, []);

  const handleToggleSelect = useCallback(
    (
      id: number,
      opts: { shift: boolean; mod: boolean },
      visibleOrderedIds: number[]
    ) => {
      setSelectedIds((prev) => {
        // Shift-range extends from last-clicked to this id across visible list.
        if (opts.shift && lastClickedId !== null && lastClickedId !== id) {
          const fromIdx = visibleOrderedIds.indexOf(lastClickedId);
          const toIdx = visibleOrderedIds.indexOf(id);
          if (fromIdx !== -1 && toIdx !== -1) {
            const [lo, hi] =
              fromIdx < toIdx ? [fromIdx, toIdx] : [toIdx, fromIdx];
            const next = new Set(prev);
            for (let i = lo; i <= hi; i++) next.add(visibleOrderedIds[i]);
            return next;
          }
        }
        // Mod-click or plain click in selection mode: toggle single row.
        const next = new Set(prev);
        if (next.has(id)) next.delete(id);
        else next.add(id);
        return next;
      });
      setLastClickedId(id);
    },
    [lastClickedId]
  );

  const handleSubmit = useCallback(
    async (urls: string[]): Promise<boolean> => {
      try {
        // If a single pasted URL looks like a playlist/channel, intercept
        // and show the playlist import flow instead of queueing as one item.
        if (urls.length === 1 && looksLikePlaylist(urls[0])) {
          setPlaylistUrl(urls[0]);
          return true;
        }

        let lastId: number | null = null;
        let queued = 0;
        let skipped = 0;
        const dupes: Transcript[] = [];

        for (const url of urls) {
          const res = await api.createTranscription(url, false, visualMode);
          if ("duplicate" in res && res.duplicate) {
            // Single-URL submit shows a modal for user to pick.
            // Batch submit collects duplicates, toasts summary, and skips them.
            dupes.push(res as Transcript);
            skipped += 1;
          } else {
            lastId = res.id;
            queued += 1;
          }
        }

        if (urls.length === 1 && dupes.length === 1) {
          setDupDialog(dupes[0]);
        } else {
          if (queued > 1) toast.success(`Queued ${queued} transcriptions`);
          if (skipped > 0)
            toast.info(
              `${skipped} already in your library, skipped (open one to re-transcribe)`
            );
          if (lastId !== null) selectTranscript(lastId);
          // For batch dupes, still surface the first one so the user can open it.
          if (lastId === null && dupes.length > 0) selectTranscript(dupes[0].id);
        }
        await refresh();
        return true;
      } catch (e) {
        toast.error(`Failed: ${(e as Error).message}`);
        return false;
      }
    },
    [refresh, visualMode, selectTranscript]
  );

  const handleDupOpen = useCallback(() => {
    if (dupDialog) selectTranscript(dupDialog.id);
    setDupDialog(null);
  }, [dupDialog]);

  const handleDupRetranscribe = useCallback(async () => {
    if (!dupDialog) return;
    const url = dupDialog.url;
    setDupDialog(null);
    try {
      const res = await api.createTranscription(url, true, visualMode);
      if (!("duplicate" in res) || !res.duplicate) {
        selectTranscript(res.id);
        await refresh();
        toast.success("Re-transcribing from scratch");
      }
    } catch (e) {
      toast.error(`Failed: ${(e as Error).message}`);
    }
  }, [dupDialog, refresh, visualMode]);

  const handleDeleteTranscripts = useCallback(
    async (ids: number[], options?: { clearAll?: boolean }) => {
      const uniqueIds = Array.from(new Set(ids));
      if (uniqueIds.length === 0) return;

      const count = uniqueIds.length;
      const prompt = options?.clearAll
        ? `Clear all ${count} transcript${count === 1 ? "" : "s"}? This cannot be undone. Imported source files stay on your computer.`
        : count === 1
          ? "Delete this transcript? This cannot be undone. Imported source files stay on your computer."
          : `Delete ${count} selected transcripts? This cannot be undone. Imported source files stay on your computer.`;
      if (!window.confirm(prompt)) return;

      const deletedIds = new Set<number>();
      const failures: Error[] = [];
      for (const id of uniqueIds) {
        try {
          // Keep deletes sequential so the local database only handles one write at a time.
          // eslint-disable-next-line no-await-in-loop
          await api.deleteTranscript(id);
          deletedIds.add(id);
        } catch (error) {
          failures.push(error as Error);
        }
      }

      if (deletedIds.size > 0) {
        setSelectedId((current) =>
          current !== null && deletedIds.has(current) ? null : current
        );
        setSelectedIds((current) => {
          const next = new Set(current);
          for (const id of deletedIds) next.delete(id);
          return next;
        });
        setLastClickedId((current) =>
          current !== null && deletedIds.has(current) ? null : current
        );
        await refresh();
      }

      if (failures.length > 0) {
        if (deletedIds.size > 0) {
          toast.error(
            `Deleted ${deletedIds.size}. Couldn't delete ${failures.length}: ${failures[0].message}`
          );
        } else {
          toast.error(`Delete failed: ${failures[0].message}`);
        }
        return;
      }

      toast.success(
        options?.clearAll
          ? `Cleared ${count} transcript${count === 1 ? "" : "s"}`
          : count === 1
            ? "Transcript deleted"
            : `Deleted ${count} transcripts`
      );
    },
    [refresh]
  );

  const handleDelete = useCallback(
    (id: number) => handleDeleteTranscripts([id]),
    [handleDeleteTranscripts]
  );

  const handleSelect = useCallback((id: number) => {
    selectTranscript(id);
    setSearchHighlight((prev) => (prev && prev.id !== id ? null : prev));
  }, []);

  const handleSnippetClick = useCallback(
    (id: number, matchedText: string) => {
      selectTranscript(id);
      setReadingMode(false);
      setSearchSeek({ id, query: matchedText, token: Date.now() });
      setSearchHighlight({ id, query: matchedText });
    },
    []
  );

  const handleActiveSearchQueryChange = useCallback((q: string | null) => {
    if (q === null) setSearchHighlight(null);
  }, []);

  const handleContextCopy = useCallback(async (id: number) => {
    try {
      const row = await api.getTranscript(id);
      if (row.status !== "done" || !row.text) {
        toast.error("Transcript not ready");
        return;
      }
      await navigator.clipboard.writeText(row.text);
      toast.success("Transcript copied");
    } catch (e) {
      toast.error(`Copy failed: ${(e as Error).message}`);
    }
  }, []);

  const handleQueueClick = useCallback(() => {
    const firstPending = rows.find((r) => r.status === "pending");
    if (firstPending) selectTranscript(firstPending.id);
    else setStudioOpen(false);
    if (narrow) openDrawer();
    else if (!sidebarPinned.pinned) sidebarPinned.setPinned(true);
  }, [rows, narrow, openDrawer, sidebarPinned]);

  useKeyboardShortcut(
    "mod+v",
    async (e) => {
      try {
        const text = (await navigator.clipboard.readText()).trim();
        if (!text || !URL_PASTE_PATTERN.test(text)) return;
        e.preventDefault();
        toast.success("Pasted URL, queuing transcription");
        // handleSubmit leaves Studio itself when it opens a transcript, so a
        // cancelled dialog or a failed submit keeps the person in Studio.
        await handleSubmit([text]);
      } catch {
        // clipboard read can fail (permission / no content): silently ignore
      }
    },
    { allowInInput: false }
  );

  // Studio unmounts the URL bar and hides the history sidebar, so leave it first
  // and focus once the library has rendered.
  const focusAfterLeavingStudio = (focus: () => void, delay = 0) => {
    setStudioOpen(false);
    setTimeout(focus, delay);
  };

  const openSettings = useCallback(() => setSettingsOpen(true), []);

  useEffect(() => {
    window.addEventListener("whisker:settings", openSettings);
    return () => window.removeEventListener("whisker:settings", openSettings);
  }, [openSettings]);

  // WKWebView can receive the key while a text field has focus.
  useKeyboardShortcut("mod+,", (e) => {
    if (!e.metaKey) return;
    e.preventDefault();
    openSettings();
  }, { enabled: isMac && updater.inDesktopHost, allowInInput: true });

  useKeyboardShortcut("mod+k", (e) => {
    e.preventDefault();
    focusAfterLeavingStudio(() => urlBarRef.current?.focus());
  }, { allowInInput: true });

  useKeyboardShortcut("mod+b", (e) => {
    e.preventDefault();
    toggleSidebar();
  }, { allowInInput: true });

  useKeyboardShortcut("slash", (e) => {
    e.preventDefault();
    if (narrow) {
      openDrawer();
      focusAfterLeavingStudio(() => filterRef.current?.focus(), 250);
    } else {
      if (!sidebarPinned.pinned) sidebarPinned.setPinned(true);
      focusAfterLeavingStudio(() => filterRef.current?.focus());
    }
  });

  useKeyboardShortcut("?", (e) => {
    e.preventDefault();
    setHelpOpen(true);
  });

  useKeyboardShortcut("mod+.", (e) => {
    e.preventDefault();
    // Like the History toggle: Studio hides the transcript, so reading mode
    // would flip where nobody can see it.
    if (studioOpen) return;
    setReadingMode((v) => !v);
  }, { allowInInput: true });

  const hasOpenDialog = () => Boolean(document.querySelector('[role="dialog"]'));

  useKeyboardShortcut("escape", () => {
    if (hasOpenDialog()) return;
    if (selectedIds.size > 0) {
      clearSelection();
      return;
    }
    if (readingMode) setReadingMode(false);
    if (drawerOpen) closeDrawer();
    if (helpOpen) setHelpOpen(false);
    (document.activeElement as HTMLElement)?.blur();
  }, { allowInInput: true });

  const listNav = (dir: 1 | -1) => {
    if (hasOpenDialog()) return;
    const idx = rows.findIndex((r) => r.id === selectedId);
    if (rows.length === 0) return;
    const nextIdx = idx < 0 ? 0 : Math.max(0, Math.min(rows.length - 1, idx + dir));
    selectTranscript(rows[nextIdx].id);
  };

  // Studio hides the history list, so j and k would close Studio and drop
  // whatever was in progress there.
  useKeyboardShortcut("j", () => listNav(1), { enabled: !studioOpen });
  useKeyboardShortcut("k", () => listNav(-1), { enabled: !studioOpen });

  useEffect(() => {
    if (narrow) {
      // drawer stays closed by default
    } else {
      closeDrawer();
    }
  }, [narrow, closeDrawer]);

  const refreshAll = useCallback(async () => {
    await Promise.all([refresh(), refreshSelected()]);
  }, [refresh, refreshSelected]);

  const header = (
    <>
      <TitleBar
        pendingCount={pendingCount}
        onToggleSidebar={studioOpen ? undefined : toggleSidebar}
        onQueueClick={handleQueueClick}
        onOpenHelp={() => setHelpOpen(true)}
        onOpenSettings={openSettings}
        onOpenStudio={() => setStudioOpen((open) => !open)}
        studioActive={studioOpen}
        updater={updater}
      />
      <ModelLoadBanner />
    </>
  );

  const urlBar = (
    <UrlBar
      ref={urlBarRef}
      onSubmit={handleSubmit}
      visualMode={visualMode}
      onVisualModeChange={setVisualMode}
    />
  );

  const sidebarEl = (
    <HistoryList
      rows={rows}
      selectedId={selectedId}
      onSelect={handleSelect}
      onDelete={handleDelete}
      onContextCopy={handleContextCopy}
      onSnippetClick={handleSnippetClick}
      onActiveSearchQueryChange={handleActiveSearchQueryChange}
      onRefresh={refreshAll}
      filterRef={filterRef}
      className="h-full"
      selectedIds={selectedIds}
      onToggleSelect={handleToggleSelect}
      onClearSelection={clearSelection}
      onDeleteTranscripts={handleDeleteTranscripts}
    />
  );

  const detailEl = studioOpen ? (
    <MediaStudio
      onTranscriptCreated={(id) => {
        selectTranscript(id);
        void refresh();
      }}
    />
  ) : (
    <Detail
      row={selected}
      onRefresh={refreshAll}
      readingMode={readingMode}
      onExitReadingMode={() => setReadingMode(false)}
      searchSeek={searchSeek}
      onSearchSeekConsumed={() => setSearchSeek(null)}
      searchHighlight={searchHighlight}
      onDelete={handleDelete}
    />
  );

  return (
    <>
      <AppShell
        header={header}
        urlBar={studioOpen ? null : urlBar}
        sidebar={sidebarEl}
        detail={detailEl}
        narrow={narrow}
        medium={medium}
        sidebarPinned={sidebarPinned.pinned && !readingMode && !studioOpen}
        sidebarWidth={sidebar.width}
        onSidebarWidthChange={sidebar.setWidth}
        onSidebarWidthCommit={sidebar.persist}
        onSidebarWidthReset={sidebar.reset}
        minWidth={sidebar.min}
        maxWidth={sidebar.max}
      />
      {narrow && (
        <Drawer
          open={drawerOpen}
          onOpenChange={setDrawerOpen}
          rows={rows}
          selectedId={selectedId}
          onSelect={handleSelect}
          onDelete={handleDelete}
          onContextCopy={handleContextCopy}
          onSnippetClick={handleSnippetClick}
          onActiveSearchQueryChange={handleActiveSearchQueryChange}
          onRefresh={refreshAll}
          filterRef={filterRef}
          selectedIds={selectedIds}
          onToggleSelect={handleToggleSelect}
          onClearSelection={clearSelection}
          onDeleteTranscripts={handleDeleteTranscripts}
        />
      )}
      <ShortcutHelpDialog open={helpOpen} onOpenChange={setHelpOpen} hideTrigger />
      <SettingsDialog open={settingsOpen} onOpenChange={setSettingsOpen} updater={updater} />
      <DuplicateDialog
        existing={dupDialog}
        onOpen={handleDupOpen}
        onReTranscribe={handleDupRetranscribe}
        onCancel={() => setDupDialog(null)}
      />
      <PlaylistImportDialog
        url={playlistUrl}
        visualMode={visualMode}
        onCancel={() => setPlaylistUrl(null)}
        onSubmitted={({ queued, skipped }) => {
          setPlaylistUrl(null);
          const parts: string[] = [];
          if (queued > 0) parts.push(`Queued ${queued}`);
          if (skipped > 0) parts.push(`${skipped} already in library (tagged)`);
          toast.success(parts.join(" · ") || "Done");
          refresh();
          window.dispatchEvent(new CustomEvent("whisker:tags-changed"));
        }}
      />

      <Toaster
        theme="dark"
        position="bottom-center"
        toastOptions={{
          style: {
            background: "var(--color-bg-elevated-2)",
            border: "1px solid var(--color-border-strong)",
            color: "var(--color-fg)",
          },
        }}
      />
    </>
  );
}
