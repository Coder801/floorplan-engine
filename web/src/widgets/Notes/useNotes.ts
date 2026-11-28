// The project's notes (database viewer): read when the project opens and when asked, put into the
// shared state for the pins (store.notes). While a note is checked by the AI, read again every
// POLL_MS; a check that ended (applied, or back to open with a question) — onSettled: the project
// is read again for its notes_applied. GET /threads?kind=note answering 404 (a server without
// notes) — unavailable: the page has no notes tab and no pins.

import { useCallback, useEffect, useRef, useState } from "react";
import { notesApi, type NoteList, type NotesApi } from "@/shared/notes";
import { view } from "@/shared/store";
import { POLL_MS } from "@/shared/threadList";
import { ThreadError } from "@/shared/threads";

export interface NotesHandle {
  list: NoteList | null;
  error: string | null;
  unavailable: boolean;
  reload: () => Promise<void>;
}

export function useNotes(key: string | null, enabled: boolean, onSettled: () => void, api: NotesApi = notesApi): NotesHandle {
  const [list, setList] = useState<NoteList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [unavailable, setUnavailable] = useState(false);
  const checking = useRef<Set<string>>(new Set());
  const settled = useRef(onSettled);
  settled.current = onSettled;
  const live = useRef(key);
  live.current = key;

  const reload = useCallback(async () => {
    if (!key || !enabled) return;
    try {
      const l = await api.list(key);
      if (live.current !== key) return;
      const now = new Set(l.notes.filter((n) => n.state === "checking").map((n) => n.id));
      const ended = [...checking.current].some((id) => !now.has(id));
      checking.current = now;
      setList(l); setError(null);
      view.set({ notes: l.notes });
      if (ended) settled.current();
    } catch (e) {
      if (live.current !== key) return;
      if (e instanceof ThreadError && e.status === 404) { setUnavailable(true); view.set({ notes: [] }); }
      else setError((e as Error).message);
    }
  }, [api, key, enabled]);

  // Another project: nothing of the previous one stays, the mode is off
  useEffect(() => {
    setList(null); setError(null); setUnavailable(false); checking.current = new Set();
    view.set({ notes: [], noteMode: false, noteOpen: null, noteDraft: null, noteGoto: null });
    void reload();
  }, [reload]);

  const busy = list?.notes.some((n) => n.state === "checking") ?? false;
  useEffect(() => {
    if (!busy) return;
    const timer = setTimeout(() => void reload(), POLL_MS);
    return () => clearTimeout(timer);
  }, [busy, list, reload]);

  return { list, error, unavailable, reload };
}
