// The «+ Note» toggle (an action, not the header «Notes» drawer) on the options row of a sheet or an elevation (docs/notes-mode.md, «Просмотр»)
// and its key C: in the mode a click on a point or a wall opens the composer panel (the canvases,
// engine/sheet and engine/elevation; store.noteMode). Esc first closes the composer (the panel
// takes it itself, widgets/NoteComposer), then leaves the mode. Typing in a field does not count.
// Shown only with the right note (Project.can.note).

import { useEffect } from "react";
import { useTranslation } from "react-i18next";
import { closeNoteDraft, setNoteMode, useView, view } from "@/shared/store";
import { ButtonGroup, GroupButton } from "@/ui/ButtonGroup";
import { Icon } from "@/ui/Icon";

const typing = (t: EventTarget | null) => t instanceof HTMLElement && !!t.closest("input, textarea, select, [contenteditable='true']");

// compact — the icon only (the elevation: the wall pager stands at the top centre next to it)
export function NoteMode({ compact = false }: { compact?: boolean }) {
  const { t } = useTranslation();
  const on = useView((s) => s.noteMode);
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      if (typing(ev.target) || ev.ctrlKey || ev.metaKey || ev.altKey) return;
      if (ev.code === "KeyC" || ev.key === "c" || ev.key === "C") { ev.preventDefault(); setNoteMode(!view.get().noteMode); return; }
      if (ev.key !== "Escape") return;
      if (view.get().noteDraft) closeNoteDraft();
      else if (view.get().noteMode) setNoteMode(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return (
    <ButtonGroup>
      <GroupButton pressed={on} title={t("notes.modeTitle")} aria-keyshortcuts="C" aria-label={compact ? t("notes.addLabel") : undefined}
                   onClick={() => setNoteMode(!on)}>
        {compact ? <Icon name="note" /> : t("notes.add")}
      </GroupButton>
    </ButtonGroup>
  );
}
