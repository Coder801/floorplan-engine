// The field of a new note at the click (docs/notes-mode.md, «Просмотр»): opens where the notes
// mode clicked a point or a wall (store.noteDraft, set by the canvas), says what it pins, Enter
// sends (Shift+Enter — a new line), Esc or «Отмена» closes. Sent — POST /notes with the anchor
// (key, sheet, the click in model mm); the server answers with the note, the card opens
// (onCreated). A refusal (422: the element is not in the latest build) stays here with its text.

import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { notesApi, type Note, type NoteDraft, type NotesApi } from "@/shared/notes";
import { useView, view } from "@/shared/store";
import { Button } from "@/ui/Button";
import { TextArea } from "@/ui/TextArea";
import css from "./NoteComposer.module.scss";
import { composerPlace } from "./place";

const MAX = 2000;   // characters, as a thread message

interface Props {
  projectKey: string;
  titleOf: (key: string) => string;     // what the note is pinned on (anchorTitle)
  onCreated: (note: Note) => void;
  api?: NotesApi;
}

export function NoteComposer({ projectKey, titleOf, onCreated, api = notesApi }: Props) {
  const draft = useView((s) => s.noteDraft);
  return draft ? <Composer key={`${draft.key}|${draft.x}|${draft.y}`} draft={draft} projectKey={projectKey} titleOf={titleOf} onCreated={onCreated} api={api} /> : null;
}

function Composer({ draft, projectKey, titleOf, onCreated, api }: Required<Omit<Props, "api">> & { draft: NoteDraft; api: NotesApi }) {
  const { t } = useTranslation();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const box = useRef<HTMLFormElement>(null);
  const [area, setArea] = useState({ w: 1e4, h: 1e4 });
  useEffect(() => {
    const parent = box.current?.parentElement;
    if (parent && parent.clientWidth) setArea({ w: parent.clientWidth, h: parent.clientHeight });
  }, []);
  const close = () => view.set({ noteDraft: null });
  const send = async () => {
    const body = text.trim();
    if (!body || busy) return;
    setBusy(true); setError(null);
    try {
      const note = await api.create(projectKey, { anchor_key: draft.key, anchor_sheet: draft.sheet, anchor_at: draft.at, text: body });
      view.set({ noteDraft: null });
      onCreated(note);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };
  const place = composerPlace(draft, area.w, area.h);
  return (
    <form ref={box} className={css.composer} style={place} aria-label={t("notes.composer")}
          onSubmit={(ev) => { ev.preventDefault(); void send(); }}>
      <TextArea label={t("notes.composerFor", { what: titleOf(draft.key) })} value={text} maxLength={MAX} rows={3} autoFocus placeholder={t("notes.placeholder")}
                hint={t("notes.enterHint")} error={error ?? undefined}
                onChange={(ev) => setText(ev.target.value)}
                onKeyDown={(ev) => {
                  if (ev.key === "Escape") { ev.stopPropagation(); close(); }
                  if (ev.key === "Enter" && !ev.shiftKey && !ev.nativeEvent.isComposing) { ev.preventDefault(); void send(); }
                }} />
      <div className={css.actions}>
        <Button type="submit" variant="primary" size="sm" disabled={busy || !text.trim()}>{t("notes.send")}</Button>
        <Button variant="link" size="sm" onClick={close}>{t("notes.cancel")}</Button>
      </div>
    </form>
  );
}
