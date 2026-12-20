// An opened question thread (docs/question-threads.md, "Просмотр"): at the top a follow-up thread
// links to the previous one and quotes the answer accepted there; then what the questions panel
// adds (the form of a value, choice or groups question, "show on the drawing"); the state; the
// message feed, oldest first — an AI check message with its reason and what it changed in the
// model; the reply field — a choice asked of the client or the installer offers its options as
// buttons that fill it. The studio (review) accepts a person's message as the answer — the thread
// goes to checking, the card shows it and polls until the check ends (useThread) — or closes the
// thread, with an optional comment. A thread that is not open only reads (decision 2026-11-28).
// A note (kind note, docs/notes-mode.md) is the same card: accepting it makes the AI edit the
// model; applied — the edit is in the model and waits for the redraw (the studio is told so, the
// author — that it will show after the redraw); its own words for the check and the hints.
// In a client's general thread the chat assistant answers first (docs/ai-agents.md): its message
// carries the change request (widgets/RequestCard), «Принять» of a confirmed one accepts the
// client's «Да»; while the assistant is answering nothing can be accepted (the server — 409).
// The chat look (chat, the notes panel): the same thread as a messenger — the caller's messages on
// the right on the accent fill, other people's on the left with the name over the first of a run,
// the AI check and the system in the middle on a raised fill; the time under a bubble; the feed
// scrolls inside the card and stands at the newest message; the state band under the feed; the
// input at the bottom is one growing line with the send button (widgets/ChatInput: Enter sends).

import { useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { cx } from "@/shared/cx";
import i18n, { anyKey, locale } from "@/shared/i18n";
import { acceptable, acceptedIn, byAssistant, isThinking, latestRequest, rightsOf } from "@/shared/threadList";
import { threadsApi, type Thread, type ThreadMessage, type ThreadsApi } from "@/shared/threads";
import type { Project } from "@/shared/types";
import { Button } from "@/ui/Button";
import { Text } from "@/ui/Text";
import { TextArea } from "@/ui/TextArea";
import { Grow, SendButton } from "@/widgets/ChatInput";
import { RequestCard } from "@/widgets/RequestCard";
import css from "./ThreadCard.module.scss";
import { useThread } from "./useThread";

const MAX = 2000;  // characters of a message

interface Props {
  projectKey: string;
  summary: Thread;              // the row of the list: shown until the thread itself is read
  can: Project["can"];
  extra?: ReactNode;            // from the questions panel: the answer form, "show on the drawing"
  draft: string;
  onDraft: (text: string) => void;
  onChanged: () => void;        // written or checked: the list reads its rows again
  onOpen: (id: string) => void; // the previous thread of the chain
  chat?: boolean;               // the chat look (the notes panel)
  api?: ThreadsApi;
}

const when = (iso: string) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleString(locale(), { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
};

export function ThreadCard({ projectKey, summary, can, extra, draft, onDraft, onChanged, onOpen, chat = false, api = threadsApi }: Props) {
  const { t } = useTranslation();
  const th = useThread(api, projectKey, summary.id, onChanged);
  const [closing, setClosing] = useState(false);
  const [comment, setComment] = useState("");
  const d = th.detail;
  const state = d?.state ?? summary.state;
  const rights = rightsOf(d ?? summary, can);
  const previous = d?.previous[0];
  const quoted = acceptedIn(previous);
  const accepted = d?.accepted_message_id ?? summary.accepted_message_id;
  const q = d?.question ?? summary.question;
  // A clarifying choice: the options fill the reply, it is still sent as a message
  const options = q && q.kind === "choice" && q.audience !== "studio" ? q.options : [];
  const studio = can?.review === true;
  // A general thread (a message to the studio without a question) goes as a note without an anchor
  const kind = d?.kind ?? summary.kind;
  const note = kind === "note" || kind === "general";

  const thinking = d !== null && isThinking(d);
  // The confirmed request is accepted from its card: that is the client's «Да», the last message
  const request = d ? latestRequest(d.messages) : null;
  const yes = request?.meta.request?.status === "confirmed" ? d?.messages.findLast((m) => m.meta.assistant === "confirm") : undefined;
  const accept = (m: ThreadMessage) => (rights.accept && acceptable(m) && !th.busy && !thinking
    ? () => void th.run(() => api.accept(projectKey, summary.id, m.id)) : undefined);

  const send = async () => {
    const text = draft.trim();
    if (!text) return;
    if (await th.run(() => api.send(projectKey, summary.id, text))) onDraft("");
  };
  const hint = t(note ? (studio ? "notes.replyHintStudio" : "notes.replyHint") : studio ? "threads.replyHintStudio" : "threads.replyHint");
  const onAccept = (m: ThreadMessage) => (m === request && yes ? accept(yes) : m === yes ? undefined : accept(m));
  const close = async () => {
    if (await th.run(() => api.close(projectKey, summary.id, comment.trim() || undefined))) { setClosing(false); setComment(""); }
  };

  return (
    <div className={css.card}>
      {previous && (
        <div className={css.chain}>
          <Button variant="link" className={css.quiet} onClick={() => onOpen(previous.id)}>{`← ${t("threads.previous")}`}</Button>
          {quoted && (
            <blockquote className={css.quote}>
              <Text as="span" size="caps" tone="muted">{t("threads.quote")}</Text>
              <span>{`«${quoted.text}»`}</span>
            </blockquote>
          )}
        </div>
      )}
      {extra}
      {!chat && <StateBand state={state} note={note} studio={studio} />}
      {!chat && <Text as="h4" size="caps" tone="muted">{t("threads.feed")}</Text>}
      {!d && !th.error && <Text size="small" tone="muted">{t("threads.loadingThread")}</Text>}
      {d && chat && <ChatLog messages={d.messages} accepted={accepted} note={note} onAccept={onAccept} />}
      {chat && <StateBand state={state} note={note} studio={studio} />}
      {d && !chat && (d.messages.length === 0
        ? <Text size="small" tone="muted">{t("threads.noMessages")}</Text>
        : (
          <ol className={css.feed}>
            {d.messages.map((m) => (
              <Message key={m.id} m={m} accepted={m.accepted || m.id === accepted} note={note}
                       onAccept={onAccept(m)} />
            ))}
          </ol>
        ))}
      {thinking && studio && <Text size="small" tone="muted" role="status">{t("threads.thinking")}</Text>}
      {rights.write && d && chat && (
        <form className={css.dock} onSubmit={(ev) => { ev.preventDefault(); void send(); }}>
          {options.length > 0 && (
            <div className={css.options} role="group" aria-label={t("threads.options")}>
              {options.map((v) => (
                <Button key={v} size="sm" onClick={() => onDraft(q?.option_labels[v] ?? v)}>{q?.option_labels[v] ?? v}</Button>
              ))}
            </div>
          )}
          <div className={css.input}>
            <Grow label={t("threads.message")} value={draft} onChange={onDraft} onEnter={() => void send()} />
            <SendButton label={t("threads.send")} disabled={th.busy || !draft.trim()} />
          </div>
          <Text size="small" tone="muted">{hint}</Text>
        </form>
      )}
      {rights.write && d && !chat && (
        <form className={css.reply} onSubmit={(ev) => { ev.preventDefault(); void send(); }}>
          {options.length > 0 && (
            <div className={css.options} role="group" aria-label={t("threads.options")}>
              {options.map((v) => (
                <Button key={v} size="sm" onClick={() => onDraft(q?.option_labels[v] ?? v)}>{q?.option_labels[v] ?? v}</Button>
              ))}
            </div>
          )}
          <TextArea label={t("threads.message")} value={draft} maxLength={MAX} rows={3}
                    hint={hint}
                    onChange={(ev) => onDraft(ev.target.value)} />
          <div className={css.actions}>
            <Button type="submit" variant="primary" disabled={th.busy || !draft.trim()}>{t("threads.send")}</Button>
          </div>
        </form>
      )}
      {rights.close && d && (closing ? (
        <form className={css.reply} onSubmit={(ev) => { ev.preventDefault(); void close(); }}>
          <TextArea label={t("threads.closeComment")} value={comment} maxLength={MAX} rows={2} hint={t("threads.closeHint")}
                    onChange={(ev) => setComment(ev.target.value)} />
          <div className={css.actions}>
            <Button type="submit" variant="danger" disabled={th.busy}>{t("threads.closeYes")}</Button>
            <Button variant="link" className={css.quiet} onClick={() => setClosing(false)}>{t("threads.cancel")}</Button>
          </div>
        </form>
      ) : (
        <div className={css.actions}>
          <Button variant="link" className={css.quiet} disabled={th.busy} onClick={() => setClosing(true)}>{t("threads.close")}</Button>
        </div>
      ))}
      {th.error && <Text size="small" tone="critical" role="alert" className={css.failure}>{th.error}</Text>}
    </div>
  );
}

// What happens with the thread: the check in progress, or how it ended
function StateBand({ state, note, studio }: { state: Thread["state"]; note: boolean; studio: boolean }) {
  const { t } = useTranslation();
  if (state === "open") return null;
  if (state === "checking") {
    return (
      <div className={css.band} role="status">
        <span className={css.ring} />
        <span>
          <b>{t(note ? "notes.checking" : "threads.checking")}</b>
          <Text as="span" size="small" tone="muted" className={css.block}>{t("threads.checkingHint")}</Text>
        </span>
      </div>
    );
  }
  const text = state === "applied" ? t(studio ? "notes.applied" : "notes.appliedAuthor")
    : note && state === "resolved" ? t("notes.resolved") : note && state === "closed" ? t("notes.closed") : t(`threads.${state}`);
  return <div className={cx(css.band, css[state])} role="status"><span>{text}</span></div>;
}

// Who wrote a message: a person with the role (and «вы»), the assistant, the AI check or the system
function useWho() {
  const { t } = useTranslation();
  const tr = anyKey(t);
  return (m: ThreadMessage, you = true) => {
    // An unknown role reads as it came
    const role = m.role && (i18n.exists(`threads.roles.${m.role}`) ? tr(`threads.roles.${m.role}`) : m.role);
    return m.author === "user" ? [m.author_label, role, you && m.mine && t("threads.you")].filter(Boolean).join(" · ")
      : byAssistant(m) ? t("threads.assistant") : t(`threads.author.${m.author}`);
  };
}

// What the AI check adds under its words: the verdict, the reason, the changes, the change request
function Analysis({ m, onAccept }: { m: ThreadMessage; onAccept?: () => void }) {
  const { t } = useTranslation();
  const meta = m.author === "analyzer" ? m.meta : null;
  if (!meta) return null;
  const request = meta.request && meta.request.kind !== "other" ? meta.request : null;
  return (
    <>
      {meta.verdict && <div className={cx(css.verdict, css[meta.verdict])}>{t(`threads.verdict.${meta.verdict}`)}</div>}
      {meta.reason && <div className={css.text}>{meta.reason}</div>}
      {meta.changes && meta.changes.length > 0 && (
        <div>
          <Text as="span" size="caps" tone="muted">{t("threads.changes")}</Text>
          <ul className={css.changes}>{meta.changes.map((c) => <li key={c}>{c}</li>)}</ul>
        </div>
      )}
      {request && <RequestCard request={request} onAccept={onAccept} />}
    </>
  );
}

const hasRequest = (m: ThreadMessage) => m.author === "analyzer" && !!m.meta.request && m.meta.request.kind !== "other";
const sameRun = (a: ThreadMessage | undefined, b: ThreadMessage) =>
  !!a && a.author === b.author && a.mine === b.mine && a.author_label === b.author_label;

// The chat look of the feed: scrolls inside the card, opened and on a new message — at the newest
function ChatLog({ messages, accepted, note, onAccept }: {
  messages: ThreadMessage[]; accepted: string | null | undefined; note: boolean; onAccept: (m: ThreadMessage) => (() => void) | undefined;
}) {
  const { t } = useTranslation();
  const who = useWho();
  const box = useRef<HTMLOListElement | null>(null);
  useEffect(() => { const el = box.current; if (el) el.scrollTop = el.scrollHeight; }, [messages.length]);
  if (messages.length === 0) return <Text size="small" tone="muted">{t("threads.noMessages")}</Text>;
  return (
    <ol className={css.chat} ref={box} aria-label={t("threads.feed")}>
      {messages.map((m, i) => {
        const side = m.author !== "user" ? "machine" : m.mine ? "mine" : "other";
        const ok = m.accepted || m.id === accepted;
        const take = onAccept(m);
        // The name over the first message of a run; the caller's own — without it
        const named = side === "machine" || (side === "other" && !sameRun(messages[i - 1], m));
        return (
          <li key={m.id} className={cx(css.line, side !== "other" && css[side], sameRun(messages[i - 1], m) && css.run)}>
            {named && <span className={css.name}>{who(m, false)}</span>}
            <div className={cx(css.bubble, ok && css.accepted)}>
              {m.text && <div className={css.text}>{m.text}</div>}
              <Analysis m={m} onAccept={take} />
            </div>
            <span className={css.stamp}>
              <span>{when(m.created_at)}</span>
              {ok && <span className={css.acceptedMark}>{`✓ ${t(note ? "notes.accepted" : "threads.accepted")}`}</span>}
            </span>
            {take && !ok && !hasRequest(m) && (
              <Button variant="link" size="sm" className={css.take} onClick={take}>{t(note ? "notes.accept" : "threads.accept")}</Button>
            )}
          </li>
        );
      })}
    </ol>
  );
}

function Message({ m, accepted, note, onAccept }: { m: ThreadMessage; accepted: boolean; note: boolean; onAccept?: () => void }) {
  const { t } = useTranslation();
  const who = useWho()(m);
  const request = hasRequest(m);
  return (
    <li className={cx(css.message, m.author !== "user" && css.machine, accepted && css.accepted)}>
      <div className={css.who}>
        <span>{who}</span>
        <span className="muted">{when(m.created_at)}</span>
      </div>
      {m.text && <div className={css.text}>{m.text}</div>}
      <Analysis m={m} onAccept={onAccept} />
      {accepted && <div className={css.acceptedMark}>{`✓ ${t(note ? "notes.accepted" : "threads.accepted")}`}</div>}
      {onAccept && !accepted && !request && (
        <div className={css.actions}>
          <Button size="sm" onClick={onAccept}>{t(note ? "notes.accept" : "threads.accept")}</Button>
        </div>
      )}
    </li>
  );
}
