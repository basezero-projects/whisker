import { useCallback, useEffect, useRef, useState } from "react";
import {
  studioApi,
  type AddStudioNoteInput,
  type AddStudioTurnInput,
  type CreateStudioSessionInput,
  type StudioNote,
  type StudioSession,
  type StudioSessionSummary,
  type StudioTurn,
  type UpdateStudioSessionInput,
} from "@/lib/studio";

export function useStudioLibrary() {
  const [sessions, setSessions] = useState<StudioSessionSummary[]>([]);
  const [activeSession, setActiveSession] = useState<StudioSession | null>(null);
  const [turns, setTurns] = useState<StudioTurn[]>([]);
  const [notes, setNotes] = useState<StudioNote[]>([]);
  const [localMediaAvailable, setLocalMediaAvailable] = useState<boolean | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [mediaCheckError, setMediaCheckError] = useState<string | null>(null);
  const selectionRef = useRef(0);
  // The session the latest selectSession asked for, so a delete can tell
  // whether it has to cancel that load.
  const requestedSessionIdRef = useRef<number | null>(null);
  const activeSessionIdRef = useRef<number | null>(null);
  const localMediaAvailableRef = useRef<boolean | null>(null);

  useEffect(() => {
    activeSessionIdRef.current = activeSession?.id ?? null;
  }, [activeSession]);

  useEffect(() => {
    localMediaAvailableRef.current = localMediaAvailable;
  }, [localMediaAvailable]);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const rows = await studioApi.listSessions();
      setSessions(rows);
      const activeId = activeSessionIdRef.current;
      if (activeId !== null && !rows.some((row) => row.id === activeId)) {
        activeSessionIdRef.current = null;
        setActiveSession(null);
        setTurns([]);
        setNotes([]);
        setLocalMediaAvailable(null);
        setMediaCheckError(null);
      }
      return rows;
    } catch (caught) {
      setError((caught as Error).message);
      throw caught;
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh().catch(() => {});
  }, [refresh]);

  const selectSession = useCallback(async (sessionId: number | null) => {
    const request = ++selectionRef.current;
    requestedSessionIdRef.current = sessionId;
    if (sessionId === null) {
      activeSessionIdRef.current = null;
      setActiveSession(null);
      setTurns([]);
      setNotes([]);
      setLocalMediaAvailable(null);
      setMediaCheckError(null);
      setLoading(false);
      return null;
    }
    setLoading(true);
    setError(null);
    const sameSession = activeSessionIdRef.current === sessionId;
    try {
      const detail = await studioApi.getSession(sessionId);
      if (request === selectionRef.current) {
        setMediaCheckError(null);
        activeSessionIdRef.current = detail.session.id;
        setActiveSession(detail.session);
        setTurns(detail.turns);
        setNotes(detail.notes);
        if (detail.session.source_type !== "file") {
          setLocalMediaAvailable(null);
        } else if (!sameSession || localMediaAvailableRef.current === null) {
          // A null result means the last check failed or never finished, so
          // selecting the session again has to ask the engine again.
          setLocalMediaAvailable(null);
          try {
            const available = await studioApi.hasLocalFile(detail.session.id);
            if (request === selectionRef.current) setLocalMediaAvailable(available);
          } catch (caught) {
            if (request === selectionRef.current) setMediaCheckError((caught as Error).message);
          }
        } else {
          setLocalMediaAvailable(localMediaAvailableRef.current);
        }
      }
      return detail;
    } catch (caught) {
      if (request === selectionRef.current) {
        const message = (caught as Error).message;
        setError(message);
        // Reloading the open session failed before its media check could run
        // again. With no result and no error the media area would spin forever,
        // so show the failure where its Retry button is.
        if (sameSession && localMediaAvailableRef.current === null) setMediaCheckError(message);
      }
      throw caught;
    } finally {
      if (request === selectionRef.current) setLoading(false);
    }
  }, []);

  const replaceSummary = useCallback((session: StudioSession) => {
    setSessions((rows) => [session, ...rows.filter((row) => row.id !== session.id)]);
  }, []);

  const touchSession = useCallback((sessionId: number) => {
    const updatedAt = new Date().toISOString();
    setSessions((rows) => {
      const current = rows.find((row) => row.id === sessionId);
      return current
        ? [{ ...current, updated_at: updatedAt }, ...rows.filter((row) => row.id !== sessionId)]
        : rows;
    });
    setActiveSession((current) => current?.id === sessionId
      ? { ...current, updated_at: updatedAt }
      : current);
  }, []);

  const createSession = useCallback(async (input: CreateStudioSessionInput, localFile?: File) => {
    const request = ++selectionRef.current;
    setLoading(false);
    const session = await studioApi.createSession(input);
    if (session.source_type === "file" && localFile) {
      try {
        await studioApi.attachLocalFile(session.id, localFile);
      } catch (caught) {
        await studioApi.deleteSession(session.id).catch(() => {});
        throw caught;
      }
    }
    replaceSummary(session);
    // Something else was opened while the create was in flight: keep the new
    // session in the list but leave the person where they went.
    if (request !== selectionRef.current) return session;
    activeSessionIdRef.current = session.id;
    setActiveSession(session);
    setTurns([]);
    setNotes([]);
    setMediaCheckError(null);
    setLocalMediaAvailable(session.source_type === "file" ? Boolean(localFile) : null);
    return session;
  }, [replaceSummary]);

  const updateSession = useCallback(async (input: UpdateStudioSessionInput) => {
    if (!activeSession) throw new Error("Open a Studio session first.");
    const sessionId = activeSession.id;
    const session = await studioApi.updateSession(sessionId, input);
    replaceSummary(session);
    if (activeSessionIdRef.current === sessionId) setActiveSession(session);
    return session;
  }, [activeSession, replaceSummary]);

  const deleteSession = useCallback(async (sessionId: number) => {
    // Cancel only a load of this session. Bumping for any delete would also stop
    // a create in flight from opening the session it just made.
    if (sessionId === activeSessionIdRef.current || sessionId === requestedSessionIdRef.current) {
      selectionRef.current += 1;
      requestedSessionIdRef.current = null;
      setLoading(false);
    }
    await studioApi.deleteSession(sessionId);
    setSessions((rows) => rows.filter((row) => row.id !== sessionId));
    if (activeSessionIdRef.current === sessionId) {
      activeSessionIdRef.current = null;
      setActiveSession(null);
      setTurns([]);
      setNotes([]);
      setLocalMediaAvailable(null);
      setMediaCheckError(null);
    }
  }, []);

  const addTurn = useCallback(async (input: AddStudioTurnInput) => {
    if (!activeSession) throw new Error("Open a Studio session first.");
    const sessionId = activeSession.id;
    const turn = await studioApi.addTurn(sessionId, input);
    if (activeSessionIdRef.current === sessionId) setTurns((rows) => [...rows, turn]);
    touchSession(sessionId);
    return turn;
  }, [activeSession, touchSession]);

  const addNote = useCallback(async (input: AddStudioNoteInput) => {
    if (!activeSession) throw new Error("Open a Studio session first.");
    const sessionId = activeSession.id;
    const note = await studioApi.addNote(sessionId, input);
    if (activeSessionIdRef.current === sessionId) setNotes((rows) => [...rows, note]);
    touchSession(sessionId);
    return note;
  }, [activeSession, touchSession]);

  const updateNote = useCallback(async (noteId: number, input: Partial<AddStudioNoteInput>) => {
    if (!activeSession) throw new Error("Open a Studio session first.");
    const sessionId = activeSession.id;
    const note = await studioApi.updateNote(sessionId, noteId, input);
    if (activeSessionIdRef.current === sessionId) {
      setNotes((rows) => rows.map((item) => item.id === note.id ? note : item));
    }
    touchSession(sessionId);
    return note;
  }, [activeSession, touchSession]);

  const deleteNote = useCallback(async (noteId: number) => {
    if (!activeSession) throw new Error("Open a Studio session first.");
    const sessionId = activeSession.id;
    await studioApi.deleteNote(sessionId, noteId);
    if (activeSessionIdRef.current === sessionId) {
      setNotes((rows) => rows.filter((item) => item.id !== noteId));
    }
    touchSession(sessionId);
  }, [activeSession, touchSession]);

  const attachLocalFile = useCallback(async (file: File, signal?: AbortSignal) => {
    if (!activeSession) throw new Error("Open a Studio session first.");
    const sessionId = activeSession.id;
    const result = await studioApi.attachLocalFile(sessionId, file, signal);
    if (activeSessionIdRef.current === sessionId) setLocalMediaAvailable(true);
    return result;
  }, [activeSession]);

  const getLocalFile = useCallback(() => {
    if (activeSession?.source_type !== "file" || localMediaAvailable === false) return null;
    return studioApi.mediaUrl(activeSession.id);
  }, [activeSession, localMediaAvailable]);

  return {
    sessions,
    activeSession,
    turns,
    notes,
    loading,
    error,
    localMediaAvailable,
    mediaCheckError,
    selectSession,
    createSession,
    updateSession,
    deleteSession,
    addTurn,
    addNote,
    updateNote,
    deleteNote,
    attachLocalFile,
    getLocalFile,
    refresh,
  };
}

export type StudioLibraryController = ReturnType<typeof useStudioLibrary>;
export type { StudioNote };
