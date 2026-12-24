// The client's questions as a chat with the assistant (the database viewer, a person without the
// review right): questions stay "in memory" — nothing of a question is on
// screen until the assistant asks it. The assistant greets, says how many questions the studio has
// and how long it takes ("Начать" / "Позже"), then asks one at a time. Plain bubbles: the
// assistant on the left on a soft fill with one small avatar per group, the client on the right on
// the accent fill; the time — a small grey label on the last bubble of a group, a divider when the
// day changes. Under the client's latest answer of a thread — one grey status line, as a
// messenger's "delivered" ("передано студии", "учтено в чертеже", "нужно уточнить"). By default
// only the current conversation shows (the greeting or the current question and about RECENT lines
// before it); older lines are behind "Показать раньше".
// The dock at the bottom: pill chips above the input, like bot keyboard buttons — the options of a
// choice (option_labels), "Оставить <assumption>", "Не знаю, решите вы", "Спрошу позже" (to the end
// of the queue for this session), "Начать" / "Позже"; the input is one line that grows, with a send
// button; for a value question it is a number with the unit as a suffix (words are sent as they
// are). With no current question it writes to the studio without a question (POST /threads, a
// general thread, the right note; a view code has no input). After an answer the assistant
// "types" (none with reduced motion and in tests), thanks and asks the next. Every reply is only a
// message to the studio: nothing goes into the model until the studio accepts it. Lines are
// derived from the threads (shared/feed.ts, dialog), after the setup chat of the first visit
// (project.setup_talk: read only, first in the history): a reload rebuilds the same chat; the session
// (started, "ask later", answered) lives in QuestionsMemory. A line linked to the drawing (a note's
// pin; a question's element, question.object, else its target — only when it is on the drawing of
// the page, present) has a small "Показать на чертеже" link and lights the element on hover; the
// question being asked is shown on the sheet on a wide screen. An answer of the assistant about
// objects of the drawing (meta.refs; a reply by code — the object asked about) has the same link:
// the first object opens on its sheet (stageOf) selected with its hint, the rest join the
// selection; on hover all of them light. Objects not on the drawing are skipped, none — no link.
// The chat assistant of the server (docs/ai-agents.md, agent 1) answers a message to the studio in
// its own words: "typing" while the thread says thinking (useFeedList polls), then «Понял так…
// Верно?» with «Да» (POST …/request/confirm) and «Исправить» under the bubble. «Исправить» turns the
// input to the studio's message even while a question is being asked; that message makes the
// assistant propose anew. A reply may propose a question for the studio (meta.forward,
// docs/assistant-conversation.md): a card under it (widgets/ForwardCard) — «Отправить» (POST
// …/messages/{id}/forward, the edited words if changed) or «Не надо» (…/forward/dismiss); only the
// latest open one has buttons, a sent one is the mark «Отправлено студии». Without the assistant on
// the server the chat is as before.
// The object selected on the drawing (store.pinned: point:…, wire:…, lane:…, box:…, wall:…) goes
// with a message to the assistant as about: a plain question about it («какая высота?») is answered
// by code (docs/assistant-answers.md, «Ответ без ИИ»). A chip above the input says which object
// («Вопрос о: Розетка у холодильника»), × drops it until another object is selected. Only while
// the assistant answers and the input writes the general message; never in a question or note thread.
// "Ask the assistant" in the pinned hint (widgets/Tip, ask from the Viewer page) opens the chat on
// that object: the chip names it until another object is pinned (showing a question on the sheet or
// unpinning does not take it away), the question being asked steps aside as by «Написать своё», the
// input gets the focus, and the question of the dialog is not shown on the sheet while it is so.

import { useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { NARROW_PX, REDUCED_MOTION } from "@/shared/consts";
import { cx } from "@/shared/cx";
import i18n, { locale } from "@/shared/i18n";
import {
  dialog, feedItems, linkOf, optionText, refsLink, sayText, valueText, type Dialog, type DialogSession, type FeedItem, type FeedLink, type Line,
} from "@/shared/feed";
import type { Note } from "@/shared/notes";
import { parseNumber, type QuestionsMemory } from "@/shared/questions";
import { useView, view } from "@/shared/store";
import { rightsOf } from "@/shared/threadList";
import { threadsApi, type Thread, type ThreadMessage, type ThreadsApi } from "@/shared/threads";
import type { Project } from "@/shared/types";
import { Button } from "@/ui/Button";
import { IconButton } from "@/ui/IconButton";
import { Tag } from "@/ui/Tag";
import { Text } from "@/ui/Text";
import { TextField } from "@/ui/TextField";
import { Grow, SendButton } from "@/widgets/ChatInput";
import { ForwardCard } from "@/widgets/ForwardCard";
import css from "./ClientFeed.module.scss";
import { useFeedList } from "./useFeedList";

// The assistant "types" before its next line, ms: none with reduced motion and in tests
const TYPING_MS = REDUCED_MOTION || import.meta.env.MODE === "test" ? 0 : 600;

interface Props {
  project: Project;
  notes?: Note[];                                       // the notes of the page (useViewerNotes): in the same chat
  titleOf?: (key: string) => string;                    // what a note is pinned on
  stages: string[];                                     // the sheets: where a question can be shown
  present?: (key: string) => boolean;                   // the element is on the drawing of the page (no link if not)
  stageOf?: (key: string) => string | null;             // the sheet an object of an answer is shown on (none — no link)
  onShowQuestion: (to: { stage: string; key: string; also?: string[] }) => void;
  onShowNote?: (note: Note) => void;
  onNotesChanged?: () => void;                          // a reply to a note: the page reads its notes again
  onWaiting?: (n: number) => void;                      // how many threads wait for the client: the chat button's count
  drafts: Record<string, string>;                       // the input under "thread:<id>" or "general"
  onDraft: (key: string, text: string) => void;
  memory: React.MutableRefObject<QuestionsMemory>;      // the dialog session outlives the panel
  onUnavailable: () => void;
  onSettled: () => void;
  api?: ThreadsApi;
  typingMs?: number;
  ask?: AskAbout | null;                                // "Ask the assistant": the chat about this object
}

// "Ask the assistant" from the pinned hint: the object, n — every click anew
export interface AskAbout { key: string; n: number }

const GENERAL = "general";  // the draft of a message to the studio without a question
const wide = () => window.innerWidth > NARROW_PX;
const unitOf = (unit: string | null) => (unit === "mm" ? i18n.t("units.mm") : unit);
const dateOf = (iso?: string) => {
  const d = iso ? new Date(iso) : null;
  return d && !Number.isNaN(d.getTime()) ? d : null;
};
const time = (iso?: string) => dateOf(iso)?.toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" }) ?? "";
const day = (iso?: string) => dateOf(iso)?.toLocaleDateString(locale(), { day: "numeric", month: "long" }) ?? "";

// Where the chat pauses for "typing" after an action: before the current question (or the last line)
function cutBeforeNext(d: Dialog): string | null {
  const i = d.current ? d.lines.findIndex((l) => l.id === `${d.current?.thread.id}:ask`) : d.lines.length - 1;
  return i > 0 ? d.lines[i - 1].id : null;
}

// The chat in runs of one side, with a divider where the day changes (forward)
type Run = { kind: "day"; id: string; text: string } | { kind: "assistant" | "client" | "earlier"; id: string; lines: Line[] };

function runsOf(lines: Line[]): Run[] {
  const runs: Run[] = [];
  let lastDay = "";
  for (const l of lines) {
    // A divider only when the day moves forward: a studio reply waiting for the client is the last
    // line even when it is older than the answers before it
    const at = "at" in l ? dateOf(l.at) : null;
    const key = at ? at.toISOString().slice(0, 10) : "";
    if (key && key > lastDay) {
      if (lastDay || runs.length) runs.push({ kind: "day", id: `day:${l.id}`, text: day(at?.toISOString()) });
      lastDay = key;
    }
    const prev = runs.at(-1);
    if (prev && prev.kind === l.kind && l.kind !== "earlier") prev.lines.push(l);
    else runs.push({ kind: l.kind, id: l.id, lines: [l] });
  }
  return runs;
}

export function ClientFeed({
  project: p, notes, titleOf, stages, present, stageOf, onShowQuestion, onShowNote, onNotesChanged, onWaiting, drafts, onDraft, memory, onUnavailable,
  onSettled, api = threadsApi, typingMs = TYPING_MS, ask = null,
}: Props) {
  const { t } = useTranslation();
  const { list, error, reload } = useFeedList(api, p, onUnavailable, onSettled);
  const [session, setSession] = useState<DialogSession>(memory.current.dialog ?? {});
  memory.current.dialog = session;
  const [full, setFull] = useState<Record<string, ThreadMessage[]>>({});  // threads read whole ("earlier")
  const [older, setOlder] = useState(false);                              // "Показать раньше" pressed
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [typing, setTyping] = useState<string | null>(null);   // the chat shows up to this line, then "typing"
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const end = useRef<HTMLDivElement | null>(null);
  const dock = useRef<HTMLDivElement | null>(null);
  // The input writes to the studio while a question is being asked: «Исправить» corrects the
  // assistant's request, «Написать своё» is the client's own message
  const [aside, setAside] = useState<"fix" | "own" | null>(null);
  const answers = p.can?.answer === true;
  const pinned = useView((s) => s.pinned);
  const [dropped, setDropped] = useState<string | null>(null);  // the selection × took off the message
  const [asked, setAsked] = useState<string | null>(null);      // the object of "Ask the assistant"
  const handled = useRef<number | null>(null);                  // the click of "Ask the assistant" taken
  const [focus, setFocus] = useState(0);                         // the input gets the focus anew

  const items = list ? feedItems(list.threads, notes) : [];
  const d = dialog(items, answers ? session : {}, full, p.setup_talk);
  const currentId = d.current?.thread.id ?? null;

  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);
  // Another object selected: the dropped one may go with a message again when selected anew
  useEffect(() => {
    setDropped((d) => (d === pinned ? d : null));
    setAsked((a) => (pinned && pinned !== a ? null : a));
  }, [pinned]);
  // "Ask the assistant": once the list is here, the object goes with the message and the input
  // writes to the studio (the question being asked steps aside)
  const ready = list !== null;
  useEffect(() => {
    if (!ask || !ready || handled.current === ask.n) return;
    handled.current = ask.n;
    setAsked(ask.key);
    setDropped(null);
    if (currentId) setAside("own");
    setFocus((n) => n + 1);
  }, [ask, ready]);  // eslint-disable-line react-hooks/exhaustive-deps
  // The newest line in view
  const count = d.lines.length;
  useEffect(() => { if (!older) end.current?.scrollIntoView?.({ block: "end" }); }, [count, typing, currentId, older, d.thinking]);
  // «Исправить», «Написать своё»: straight to the input
  useEffect(() => { if (aside || focus) dock.current?.querySelector("textarea")?.focus(); }, [aside, focus]);
  const waitingFor = list?.waiting_for_you;
  useEffect(() => { if (waitingFor !== undefined) onWaiting?.(waitingFor); }, [waitingFor, onWaiting]);
  // The question being asked shows its element on the sheet (a wide screen: on a phone the panel
  // covers it)
  useEffect(() => {
    const link = d.current && linkOf(d.current, stages, present);
    if (link && wide() && !typing && !ask) show(link);  // not while the chat is about the pinned object
  }, [currentId, typing === null]);  // eslint-disable-line react-hooks/exhaustive-deps

  if (error && !list) {
    return (
      <div className={css.failed} role="alert">
        <Text tone="critical">{t("threads.failed", { message: error })}</Text>
        <Button onClick={() => void reload()}>{t("threads.retry")}</Button>
      </div>
    );
  }
  if (!list) return <Text tone="muted">{t("threads.loading")}</Text>;

  const canWrite = p.can?.note === true;
  // The selected object of the drawing for the assistant (about): a key with its kind, not dropped
  const subject = asked ?? pinned;
  const about = list.assistant?.on === true && canWrite && subject?.includes(":") && subject !== dropped ? subject : null;

  function show(link: FeedLink) {
    if (link.kind === "note") onShowNote?.(link.note);
    else if (link.kind === "objects") onShowQuestion({ stage: link.stage, key: link.key, also: link.also });
    else onShowQuestion({ stage: link.stage, key: link.key });
  }
  const pause = (after: string | null) => {
    if (!typingMs || !after) return;
    setTyping(after);
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setTyping(null), typingMs);
  };
  const go = (next: DialogSession, after: (d: Dialog) => string | null) => {
    setSession(next);
    pause(after(dialog(items, next, full, p.setup_talk)));
  };

  // A reply goes out (to a thread, or as a general message); then the list is read again and the
  // chat pauses right after the client's words: the thanks and the next question come after it
  const write = async (out: () => Promise<Thread>, clear: string, x: FeedItem | null) => {
    if (busy) return;
    setBusy(true);
    setFailure(null);
    try {
      const sent = await out();
      if (clear) onDraft(clear, "");
      if (!x) setAside(null);
      setFull(({ [sent.id]: _, ...rest }) => rest);
      if (x?.note) onNotesChanged?.();
      const id = sent.id;
      const next: DialogSession = x
        ? { ...session, answered: session.answered?.includes(id) ? session.answered : [...(session.answered ?? []), id], later: session.later?.filter((k) => k !== id) }
        : session;
      const fresh = await reload();
      setSession(next);
      const lines = dialog(feedItems(fresh?.threads ?? list.threads, notes), next, {}, p.setup_talk).lines;
      pause(lines.filter((l) => l.kind === "client" && l.thread === id).at(-1)?.id ?? null);
    } catch (e) {
      setFailure((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const reply = (x: FeedItem, text: string, clear: string) => {
    if (text.trim()) void write(() => api.send(p.id, x.thread.id, text.trim()), clear, x);
  };
  const general = (text: string) => {
    // about only when an object is selected: the body has no key without it
    if (text.trim()) void write(() => (about ? api.general(p.id, text.trim(), about) : api.general(p.id, text.trim())), GENERAL, null);
  };
  const confirm = (thread: string, message: string) => {
    setAside(null);
    // A refusal (a newer message, another tab): the chat is read again, its buttons with it
    void write(() => api.confirm(p.id, thread, message).catch((e: unknown) => { void reload(); throw e; }), "", null);
  };
  // «Отправить» / «Не надо» under the assistant's proposed question; a refusal reads the chat again
  const forward = (thread: string, message: string, text?: string) => {
    void write(() => api.forward(p.id, thread, message, text).catch((e: unknown) => { void reload(); throw e; }), "", null);
  };
  const dismiss = (thread: string, message: string) => {
    void write(() => api.dismissForward(p.id, thread, message).catch((e: unknown) => { void reload(); throw e; }), "", null);
  };
  const earlier = async (id: string) => {
    try {
      const got = await api.get(p.id, id);
      setFull((all) => ({ ...all, [id]: got.messages }));
    } catch (e) {
      setFailure((e as Error).message);
    }
  };

  const cut = typing ? d.lines.findIndex((l) => l.id === typing) : -1;
  const shown = (cut >= 0 ? d.lines.slice(0, cut + 1) : d.lines).slice(older ? 0 : d.from)
    .filter((l) => answers || (l.id !== "greet" && l.id !== "later"))
    // The first words of the chat for one who may write: what to write here
    .flatMap((l): Line[] => {
      if (!canWrite || l.kind !== "assistant") return [l];
      if (l.say.key === "none") return [{ ...l, say: { key: "invite" } }];
      return l.id === "greet" ? [{ id: "invite", kind: "assistant", say: { key: "invite" } }, l] : [l];
    });
  // Correcting a request: the question being asked waits, the input writes to the studio
  const proposed = d.lines.some((l) => l.kind === "assistant" && l.confirm);
  const correcting = aside === "fix" && proposed && canWrite;
  const own = aside === "own" && d.current !== null && canWrite;
  const current = correcting || own ? null : d.current;
  const writable = answers && current !== null && rightsOf(current.thread, p.can).write;
  const waiting = typing !== null;
  const q = current?.thread.question ?? null;
  const unit = unitOf(q?.unit ?? null);
  const draftKey = current && writable ? `thread:${current.thread.id}` : GENERAL;
  const draft = drafts[draftKey] ?? "";
  const send = () => {
    if (current && writable) {
      const n = q?.kind === "value" ? parseNumber(draft) : null;
      reply(current, n !== null ? valueText(n, unit) : draft, draftKey);
    } else general(draft);
  };
  const input = (current && writable) || (!current && canWrite);
  // The chip of the selected object: only above the input of the general message
  const aboutShown = about !== null && !current && canWrite;
  const aboutName = about && titleOf ? titleOf(about) : about;
  const itemOf = (id?: string) => items.find((x) => x.thread.id === id);

  // Pill chips above the input: what the client may answer with one tap
  const chips: { key: string; label: string; primary?: boolean; on: () => void }[] = [];
  if (correcting) chips.push({ key: "cancelFix", label: t("feed.cancelFix"), on: () => setAside(null) });
  else if (own) chips.push({ key: "backToQuestion", label: t("feed.backToQuestion"), on: () => setAside(null) });
  else if (answers && !waiting && (d.stage === "greet" || d.stage === "later")) {
    chips.push({ key: "start", label: t("feed.start"), primary: true, on: () => go({ ...session, started: "yes" }, () => "start") });
    if (d.stage === "greet") chips.push({ key: "later", label: t("feed.postpone"), on: () => go({ ...session, started: "later" }, () => "greet") });
  }
  if (writable && current && !waiting) {
    if (q?.kind === "choice") for (const v of q.options) chips.push({ key: `o:${v}`, label: optionText(v, q.option_labels), on: () => reply(current, optionText(v, q.option_labels), draftKey) });
    if (q?.kind === "value" && q.assumption !== null && q.assumption !== undefined) {
      const kept = valueText(q.assumption, unit);
      chips.push({ key: "keep", label: t("feed.keep", { value: kept }), on: () => reply(current, kept, draftKey) });
    }
    if (q) chips.push({ key: "dontKnow", label: t("feed.dontKnow"), on: () => reply(current, t("feed.dontKnow"), draftKey) });
    if (d.queue.length > 1) {
      chips.push({ key: "askLater", label: t("feed.askLater"), on: () => go(
        { ...session, later: [...(session.later ?? []).filter((k) => k !== current.thread.id), current.thread.id] }, cutBeforeNext) });
    }
    if (canWrite) chips.push({ key: "own", label: t("feed.own"), on: () => setAside("own") });
  }

  const context = p.personal ? "personal" : undefined;
  // The chat is the assistant's for everyone: a person answers only when it cannot
  const title = t("feed.assistant");
  return (
    <div className={css.chat}>
      <div className={css.head}>
        <span className={css.title}>{title}</span>
        {d.progress && <span className={cx(css.progress, "mono")}>{t("feed.progress", d.progress)}</span>}
        {!answers && <span className={css.progress}>{t("threads.readOnly")}</span>}
      </div>
      {!older && d.from > 0 && (
        <Button variant="link" size="sm" className={css.older} onClick={() => setOlder(true)}>{t("feed.showEarlier")}</Button>
      )}
      <div className={css.log} aria-live="polite">
        {runsOf(shown).map((r) => {
          if (r.kind === "day") return <div key={r.id} className={css.day}>{r.text}</div>;
          if (r.kind === "earlier") {
            const l = r.lines[0];
            return l.kind === "earlier" && (
              <Button key={r.id} variant="link" size="sm" className={css.older} onClick={() => void earlier(l.thread)}>{t("feed.earlier", { n: l.hidden })}</Button>
            );
          }
          return (
            <Group key={r.id} side={r.kind}>
              {r.lines.map((l, i) => (
                <Bubble key={l.id} line={l} last={i === r.lines.length - 1} item={itemOf("thread" in l ? l.thread : undefined)}
                        stages={stages} present={present} stageOf={stageOf} titleOf={titleOf} onShow={show} personal={p.personal === true}
                        busy={busy} onConfirm={canWrite && !correcting ? confirm : undefined}
                        onFix={() => setAside("fix")} onForward={canWrite ? forward : undefined} onDismiss={canWrite ? dismiss : undefined} />
              ))}
            </Group>
          );
        })}
        {(waiting || d.thinking) && (
          <Group side="assistant">
            <div className={cx(css.bubble, css.dots)} role="status" aria-label={t("feed.typing")}><i /><i /><i /></div>
          </Group>
        )}
      </div>
      {(chips.length > 0 || input || failure) && (
        <div className={css.dock} ref={dock}>
          {chips.length > 0 && (
            <div className={css.chips} role="group" aria-label={t("feed.options")}>
              {chips.map((c) => (
                <Button key={c.key} variant="bare" className={css.chip} disabled={busy} onClick={c.on}>
                  <span className={cx(css.pill, c.primary && css.primary)}>{c.label}</span>
                </Button>
              ))}
            </div>
          )}
          {failure && <Text size="small" tone="critical" role="alert">{failure}</Text>}
          {aboutShown && (
            <div className={css.about}>
              <Tag tone="default" className={css.aboutTag} title={about}>
                {aboutName && aboutName !== about ? t("feed.about", { name: aboutName }) : t("feed.aboutSelected")}
              </Tag>
              <IconButton variant="close" size="sm" label={t("feed.aboutClear")} onClick={() => setDropped(about)} />
            </div>
          )}
          {input && (
            <form className={css.input} onSubmit={(ev) => { ev.preventDefault(); send(); }}>
              {q?.kind === "value" && writable ? (
                <div className={css.number}>
                  <TextField mono inputMode="decimal" autoComplete="off" value={draft} disabled={waiting}
                             aria-label={unit ? t("feed.value", { unit }) : t("feed.message")} placeholder={t("feed.message")}
                             onChange={(ev) => onDraft(draftKey, ev.target.value)} />
                  {unit && <span className={css.unit} aria-hidden="true">{unit}</span>}
                </div>
              ) : (
                <Grow label={t(correcting ? "feed.fixMessage" : current && writable ? "feed.message" : "feed.generalMessage", { context })} value={draft} disabled={waiting}
                      onChange={(v) => onDraft(draftKey, v)} onEnter={send} />
              )}
              <SendButton label={t("feed.send")} disabled={busy || waiting || !draft.trim()} />
            </form>
          )}
        </div>
      )}
      {/* The very bottom (under the dock): scrolled to, the newest line stands right above the dock */}
      <div ref={end} />
    </div>
  );
}

// A run of one side: the assistant's with one avatar, the client's on the right
function Group({ side, children }: { side: "assistant" | "client"; children: ReactNode }) {
  const { t } = useTranslation();
  return (
    <div className={cx(css.group, side === "client" ? css.right : css.left)}>
      {side === "assistant" && <span className={css.avatar} aria-hidden="true">{t("feed.assistant").slice(0, 1)}</span>}
      <div className={css.stack}>{children}</div>
    </div>
  );
}

interface BubbleProps {
  line: Line;
  last: boolean;                  // the last of its run: the time goes under it
  item?: FeedItem;
  stages: string[];
  present?: (key: string) => boolean;
  stageOf?: (key: string) => string | null;
  titleOf?: (key: string) => string;
  onShow: (link: FeedLink) => void;
  busy: boolean;
  onConfirm?: (thread: string, message: string) => void;  // none — the person may not confirm, or is correcting
  onFix: () => void;
  onForward?: (thread: string, message: string, text?: string) => void;  // none — the person may not write
  onDismiss?: (thread: string, message: string) => void;
  personal: boolean;              // "Мой ремонт": the specialist instead of the studio
}

// A bubble: the assistant's words (a question with its assumption), the client's (a note with its
// pin); the link to the drawing inside, the status of the latest answer and the time under it, the
// buttons of a request that waits for the client
function Bubble({ line: l, last, item, stages, present, stageOf, titleOf, onShow, busy, onConfirm, onFix, onForward, onDismiss, personal }: BubbleProps) {
  const { t } = useTranslation();
  if (l.kind === "earlier") return null;
  const linked = l.kind === "assistant" && l.refs ? refsLink(l.refs, stageOf, present)
    : item && ((l.kind === "assistant" && l.ask) || (l.kind === "client" && l.note)) ? linkOf(item, stages, present) : null;
  // Several objects of an answer light together (store.lit, as a table row), one — as under the cursor
  const many = linked?.kind === "objects" && linked.also.length > 0 ? new Set([linked.key, ...linked.also]) : null;
  const hover = linked ? {
    onPointerEnter: () => view.set(many ? { lit: many } : { hover: linked.key }),
    onPointerLeave: () => view.set(many ? { lit: null } : { hover: null }),
  } : {};
  const link = linked && (
    <Button variant="link" size="sm" className={css.show} onClick={() => onShow(linked)}>{t("feed.show")}</Button>
  );
  const q = item?.thread.question;
  const at = last ? time(l.at) : "";
  // "передано студии" only under «Да» to a request (2026-12-23): it waits for the studio's «Принять».
  // Under an answered question or a message it repeated the assistant's own line, or was untrue
  // when the assistant answered itself; the later statuses (checking, in the drawing…) stay
  const shownStatus = l.kind === "client" && l.status && (l.status !== "sent" || l.yes) ? l.status : null;
  return (
    <>
      {l.kind === "assistant" ? (
        <div className={css.bubble} {...hover}>
          <span>{sayText(l.say, personal)}</span>
          {l.now !== undefined && l.now !== null && (
            <span className={css.sub}>{t("feed.now", { value: valueText(l.now, unitOf(q?.unit ?? null)) })}</span>
          )}
          {link}
        </div>
      ) : (
        <div className={cx(css.bubble, css.mine)} {...hover}>
          {l.note && (
            <span className={css.sub}>
              <span className={css.pin} aria-hidden="true">{l.note.number}</span>
              {[t("feed.note", { n: l.note.number }), titleOf?.(l.note.anchor.key)].filter(Boolean).join(" · ")}
            </span>
          )}
          <span>{l.start ? t("feed.startSay") : l.yes ? t("feed.confirmSay") : l.text}</span>
          {link}
        </div>
      )}
      {(at || shownStatus) && (
        <span className={css.meta}>
          {[shownStatus ? t(`feed.status.${shownStatus}`, { context: personal ? "personal" : undefined }) : "", at].filter(Boolean).join(" · ")}
        </span>
      )}
      {l.kind === "assistant" && l.confirm && l.thread && onConfirm && (
        <div className={css.chips} role="group" aria-label={t("feed.confirmGroup")}>
          <Button variant="bare" className={css.chip} disabled={busy} onClick={() => onConfirm(l.thread ?? "", l.confirm ?? "")}>
            <span className={cx(css.pill, css.primary)}>{t("feed.confirm")}</span>
          </Button>
          <Button variant="bare" className={css.chip} disabled={busy} onClick={onFix}><span className={css.pill}>{t("feed.fix")}</span></Button>
        </div>
      )}
      {l.kind === "assistant" && l.forward && (
        <ForwardCard text={l.forward.text} state={l.forward.state} live={l.forward.live && !!l.thread} busy={busy} personal={personal}
                     onSend={onForward && l.thread ? (text) => onForward(l.thread ?? "", l.id, text) : undefined}
                     onDismiss={onDismiss && l.thread ? () => onDismiss(l.thread ?? "", l.id) : undefined} />
      )}
    </>
  );
}
