// Notes on sheets in the viewer (the database viewer, docs/notes-mode.md): the list for the pins
// and the panel, a clicked pin opens the notes panel, from the list to its sheet and pin, what a
// note is pinned on; a new draft moves the header panel away. An older revision only reads: no notes, no pins (they are on the latest build)

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { stageOfObject, type Drawing } from "@/engine/sheet/drawing";
import type { WallPage } from "@/engine/sheet/walls";
import { isWallStage, NARROW_PX } from "@/shared/consts";
import { anchorTitle, wallOf, type Note } from "@/shared/notes";
import { useView, view } from "@/shared/store";
import type { ManifestPage, Project } from "@/shared/types";
import { useNotes } from "@/widgets/Notes/useNotes";

type ViewerNotes = {
  readOnly: boolean;
  settleThreads: () => Promise<void>;   // the AI check of a note ended: the project is read again
  openNotes: () => void;                // the notes panel in the header
  pages: ManifestPage[];
  openSheet: (index: number) => boolean;
  setWallKey: (key: string) => void;
  closeDrawer: () => void;
  sheetDrawing: Drawing | null;
  walls: WallPage[];
};

export function useViewerNotes(current: string | null, project: Project | null, a: ViewerNotes) {
  const { readOnly, settleThreads, openNotes, pages, openSheet, setWallKey, closeDrawer, sheetDrawing, walls } = a;
  // The AI check of a note ended — the project is read again (notes_applied of the band)
  const notes = useNotes(current, !!project?.work && !readOnly, () => void settleThreads());
  const notesOn = !!project?.work && !notes.unavailable && !readOnly;
  const canNote = notesOn && project?.can?.note === true;
  const [noteDrafts, setNoteDrafts] = useState<Record<string, string>>({});
  // A pin was clicked (or a note made): its card opens in the notes panel
  // A note shown from the client's feed (revealNote) lights its pin but keeps the questions panel
  const noteOpen = useView((s) => s.noteOpen);
  const quiet = useRef<string | null>(null);
  useEffect(() => {
    if (noteOpen && notesOn && noteOpen !== quiet.current) openNotes();
    if (noteOpen !== quiet.current) quiet.current = null;
  }, [noteOpen, notesOn]);  // eslint-disable-line react-hooks/exhaustive-deps
  // A new note draft: its panel takes the place of the header panel (a pin clicked while writing
  // opens the header panel over it again)
  const drafting = useView((s) => s.noteDraft !== null);
  useEffect(() => {
    if (drafting) closeDrawer();
  }, [drafting]);  // eslint-disable-line react-hooks/exhaustive-deps

  // From the notes list to its sheet and pin: an elevation note — to its wall
  const showNote = (n: Note) => {
    const index = pages.find((pg) => pg.stage === n.anchor.sheet)?.index;
    if (index === undefined) return;
    const wallName = isWallStage(n.anchor.sheet) ? ("wall" in n.anchor.at ? n.anchor.at.wall : wallOf(n.anchor.key)) : null;
    if (openSheet(index) && wallName) setWallKey(`elevation:${wallName}`);
    view.set({ noteGoto: n.id, noteOpen: n.id });
    if (window.innerWidth <= NARROW_PX) closeDrawer();
  };
  // The same from the client's feed (widgets/ClientFeed): the pin lights, the notes panel does not open
  const revealNote = (n: Note) => {
    quiet.current = n.id;
    showNote(n);
  };
  // What a note is pinned on: the cards of the drawing, the points and walls of the elevations
  const noteCards = useMemo(() => {
    const cards: Record<string, { title: string }> = { ...(sheetDrawing?.objects ?? {}) };
    for (const w of walls) {
      const name = wallOf(w.key);
      if (name && !cards[`wall:${name}`]) cards[`wall:${name}`] = { title: w.title };
      for (const p of w.data?.points ?? []) if (!cards[p.key]) cards[p.key] = { title: p.name };
    }
    return cards;
  }, [sheetDrawing, walls]);
  const titleOf = useCallback((key: string) => anchorTitle(key, noteCards), [noteCards]);
  // Is an element (point:<id>, wall:<room>.<wall>) on the drawing of the page: a question's element
  // is linked only then (the server does not say it for questions, as anchor.present for notes)
  const present = useCallback((key: string) => key in noteCards, [noteCards]);
  // The sheet an object of an assistant's answer is on (its link opens it there)
  const stageOf = useCallback((key: string) => (sheetDrawing ? stageOfObject(sheetDrawing, key) : null), [sheetDrawing]);

  return { notes, notesOn, canNote, noteDrafts, setNoteDrafts, showNote, revealNote, titleOf, present, stageOf };
}
