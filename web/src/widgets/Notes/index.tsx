// Notes on sheets in the header panel (docs/notes-mode.md, «Просмотр»): the count of what waits
// for this person (the studio — its decision), filters — this sheet or all, only open, only mine,
// show closed (the pins too: store.notesClosed); a row — the pin number in the colour of the
// author's side, what it is pinned on, the sheet, the state, «ждёт вас», the last words. The open
// row (store.noteOpen: a pin click opens it too) is the thread card (widgets/ThreadCard) in the
// chat look — bubbles and one growing input, as a messenger — with
// «Показать на чертеже» — to the sheet and the pin (onShow) — and «элемента больше нет» when the
// latest build no longer has it (anchor.present of the server).

import { useState } from "react";
import { useTranslation } from "react-i18next";
import { cx } from "@/shared/cx";
import { label } from "@/shared/i18n";
import { filterNotes, gone, noteLive, noteOrder, type Note, type NoteFilter, type NoteList, type SheetPlace } from "@/shared/notes";
import { useView, view } from "@/shared/store";
import { lastWords } from "@/shared/threadList";
import { threadsApi, type ThreadsApi } from "@/shared/threads";
import type { Project } from "@/shared/types";
import { Button } from "@/ui/Button";
import { Checkbox } from "@/ui/Checkbox";
import { SegmentedControl } from "@/ui/SegmentedControl";
import { Tag } from "@/ui/Tag";
import { Text } from "@/ui/Text";
import { ThreadCard } from "@/widgets/ThreadCard";
import css from "./Notes.module.scss";

interface Props {
  project: Project;
  list: NoteList | null;
  error: string | null;
  onReload: () => void;
  place: SheetPlace;                     // the open sheet: the "this sheet" filter
  titleOf: (key: string) => string;      // what a note is pinned on
  onShow: (note: Note) => void;          // to the sheet and the pin
  drafts: Record<string, string>;        // replies under "note:<id>"
  onDraft: (key: string, text: string) => void;
  api?: ThreadsApi;
}

const draftKey = (id: string) => `note:${id}`;

export function Notes({ project: p, list, error, onReload, place, titleOf, onShow, drafts, onDraft, api = threadsApi }: Props) {
  const { t } = useTranslation();
  const studio = p.can?.review === true;
  const open = useView((s) => s.noteOpen);
  const closed = useView((s) => s.notesClosed);
  const [filter, setFilter] = useState<NoteFilter>({ here: false, open: false, mine: false });

  if (error && !list) {
    return (
      <div className={css.failed} role="alert">
        <Text tone="critical">{t("notes.failed", { message: error })}</Text>
        <Button onClick={onReload}>{t("notes.retry")}</Button>
      </div>
    );
  }
  if (!list) return <Text tone="muted">{t("notes.loading")}</Text>;

  // Closed and resolved ones show only when asked (the pins as well); the open card stays
  const shown = noteOrder(filterNotes(list.notes, filter, place).filter((n) => closed || noteLive(n) || n.id === open));
  const waiting = list.waiting_for_you;
  // "Waiting for you" tells rows apart: only when the live ones shown hold both kinds (as in Threads)
  const live = shown.filter(noteLive);
  const marked = live.some((n) => n.waiting_for_you) && live.some((n) => !n.waiting_for_you);
  const toggle = (id: string) => view.set({ noteOpen: open === id ? null : id });

  return (
    <>
      <div className={css.strip}>
        <div className={css.counts}>
          {waiting
            ? <span><b>{waiting}</b> {t(studio ? "notes.waitingDecision" : "notes.waitingMine")}</span>
            : <span>{t("notes.waitingNone")}</span>}
        </div>
        {!p.can?.note && !studio && <div className={css.readOnly}>{t("notes.readOnly")}</div>}
        <SegmentedControl label={t("notes.scope")} value={filter.here ? "here" : "all"}
                          onChange={(v) => setFilter({ ...filter, here: v === "here" })}
                          options={[{ value: "all", label: t("notes.all") }, { value: "here", label: t("notes.here") }]} />
        <div className={css.checks}>
          <Checkbox checked={filter.open} onChange={(v) => setFilter({ ...filter, open: v })} label={t("notes.open")} />
          <Checkbox checked={filter.mine} onChange={(v) => setFilter({ ...filter, mine: v })} label={t("notes.mine")} />
          <Checkbox checked={closed} onChange={(v) => view.set({ notesClosed: v })} label={t("notes.showClosed")} />
        </div>
        {error && <Text size="small" tone="critical" role="alert">{error}</Text>}
      </div>
      {!shown.length && <Text tone="muted" className={css.empty}>{t(list.notes.length ? "notes.emptyFilter" : "notes.empty")}</Text>}
      {shown.map((n) => (
        <Row key={n.id} note={n} title={titleOf(n.anchor.key)} gone={gone(n)} marked={marked} open={open === n.id} onToggle={() => toggle(n.id)}>
          <ThreadCard projectKey={p.id} summary={n} can={p.can} api={api}
                      extra={(
                        <div className={css.extra}>
                          <Button size="sm" onClick={() => onShow(n)}>{t("notes.show")}</Button>
                          {gone(n) && <Text as="span" size="small" tone="muted">{t("notes.gone")}</Text>}
                        </div>
                      )}
                      draft={drafts[draftKey(n.id)] ?? ""} onDraft={(text) => onDraft(draftKey(n.id), text)}
                      onChanged={onReload} onOpen={(id) => view.set({ noteOpen: id })} chat />
        </Row>
      ))}
    </>
  );
}

function Row({ note: n, title, gone, marked, open, onToggle, children }: {
  note: Note; title: string; gone: boolean; marked: boolean; open: boolean; onToggle: () => void; children: React.ReactNode;
}) {
  const { t } = useTranslation();
  const last = lastWords(n);
  return (
    <div className={cx(css.row, !noteLive(n) && css.done, open && css.expanded)}>
      <button type="button" className={css.head} aria-expanded={open} onClick={onToggle}>
        <span className={cx(css.pin, gone ? css.gone : css[n.audience])} title={t("notes.number", { n: n.number })}>{n.number}</span>
        <span className={css.meta}>
          <span className={css.what}>{title}</span>
          <span className={css.marks}>
            {n.state !== "open" && <span className={cx(css.word, css[n.state])}>{t(`notes.state.${n.state}`)}</span>}
            {n.waiting_for_you && marked && <Tag tone="accent">{t("notes.waitingYou")}</Tag>}
          </span>
          <span className={css.where}>
            {[label("stage", n.anchor.sheet), t(`notes.audience.${n.audience}`), gone && t("notes.gone")].filter(Boolean).join(" · ")}
          </span>
        </span>
        <span className={css.chevron} aria-hidden="true">{open ? "▴" : "▾"}</span>
        {!open && last && <span className={cx(css.summary, "muted")}>{last.text}</span>}
      </button>
      {open && children}
    </div>
  );
}
