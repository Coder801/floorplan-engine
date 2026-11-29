// The panel of a new note (docs/notes-mode.md, «Просмотр»): slides in from the right over the side
// panel, like the header panel (widgets/Drawer), but on its own. It opens when the notes mode
// clicked a point or a wall (store.noteDraft, set by the canvas) and says what the note is pinned
// on. While it is open the anchor is locked (store.notePicking): clicks on the drawing select and
// show cards as out of the mode, the draft and the text stay. Enter sends (Shift+Enter — a new
// line); «Отмена», × and Esc close it and free the anchor. Sent — POST /notes with the anchor
// (key, sheet, the click in model mm); the server answers with the note, the card opens
// (onCreated). A refusal (422: the element is not in the latest build) stays here with its text.

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { REDUCED_MOTION } from "@/shared/consts";
import { cx } from "@/shared/cx";
import { notesApi, type Note, type NoteDraft, type NotesApi } from "@/shared/notes";
import { closeNoteDraft, useView } from "@/shared/store";
import ui from "@/shared/styles/ui.module.scss";
import { Button } from "@/ui/Button";
import { IconButton } from "@/ui/IconButton";
import { PanelHeader } from "@/ui/PanelHeader";
import { Stack } from "@/ui/Stack";
import { Text } from "@/ui/Text";
import { TextArea } from "@/ui/TextArea";
import css from "./NoteComposer.module.scss";

const MAX = 2000;   // characters, as a thread message

interface Props {
  projectKey: string;
  titleOf: (key: string) => string;     // what the note is pinned on (anchorTitle)
  onCreated: (note: Note) => void;
  api?: NotesApi;
}

export function NoteComposer({ projectKey, titleOf, onCreated, api = notesApi }: Props) {
  const draft = useView((s) => s.noteDraft);
  // The panel slides out after the draft is gone: the last draft stays on screen until then
  const [shown, setShown] = useState<NoteDraft | null>(draft);
  if (draft && draft !== shown) setShown(draft);
  const closing = !draft && !!shown;
  useEffect(() => { if (closing && REDUCED_MOTION) setShown(null); }, [closing]);
  if (!shown) return null;
  return <Composer key={`${shown.key}|${shown.x}|${shown.y}`} draft={shown} closing={closing} onClosed={() => setShown(null)}
                   projectKey={projectKey} titleOf={titleOf} onCreated={onCreated} api={api} />;
}

interface ComposerProps extends Required<Props> {
  draft: NoteDraft;
  closing: boolean;       // the draft is gone: the panel slides out
  onClosed: () => void;   // slid out: remove
}

function Composer({ draft, closing, onClosed, projectKey, titleOf, onCreated, api }: ComposerProps) {
  const { t } = useTranslation();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Esc anywhere is «Отмена» while the panel is open: taken before the canvas, the card at the
  // object and the header panel (capture on window), so one press closes only the draft
  useEffect(() => {
    if (closing) return;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key !== "Escape" || ev.isComposing) return;
      ev.stopPropagation();
      closeNoteDraft();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [closing]);
  const send = async () => {
    const body = text.trim();
    if (!body || busy) return;
    setBusy(true); setError(null);
    try {
      const note = await api.create(projectKey, { anchor_key: draft.key, anchor_sheet: draft.sheet, anchor_at: draft.at, text: body });
      closeNoteDraft();
      onCreated(note);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };
  return (
    <section className={cx(css.panel, closing && css.out)} role="dialog" aria-label={t("notes.composer")} inert={closing}
             onAnimationEnd={(ev) => { if (closing && ev.target === ev.currentTarget) onClosed(); }}>
      <PanelHeader title={t("notes.composer")}>
        <IconButton variant="close" label={t("common.close")} title={t("common.closeEsc")} onClick={closeNoteDraft} />
      </PanelHeader>
      <form className={ui.panelBody} onSubmit={(ev) => { ev.preventDefault(); void send(); }}>
        <Stack gap={4}>
          <Stack gap={1}>
            <Text size="caps" tone="muted">{t("notes.anchor")}</Text>
            <Text weight="medium">{titleOf(draft.key)}</Text>
          </Stack>
          <TextArea label={t("notes.text")} value={text} maxLength={MAX} rows={5} autoFocus placeholder={t("notes.placeholder")}
                    hint={t("notes.enterHint")} error={error ?? undefined}
                    onChange={(ev) => setText(ev.target.value)}
                    onKeyDown={(ev) => {
                      if (ev.key === "Enter" && !ev.shiftKey && !ev.nativeEvent.isComposing) { ev.preventDefault(); void send(); }
                    }} />
          <Stack direction="row" gap={2} align="center">
            <Button type="submit" variant="primary" size="sm" disabled={busy || !text.trim()}>{t("notes.send")}</Button>
            <Button variant="link" size="sm" onClick={closeNoteDraft}>{t("notes.cancel")}</Button>
          </Stack>
          <Text size="small" tone="muted">{t("notes.locked")}</Text>
        </Stack>
      </form>
    </section>
  );
}
