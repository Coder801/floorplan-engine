// The client's dialog with the assistant (widgets/ClientFeed): the question threads and notes of
// the database viewer told as a conversation. The assistant asks one question at a time; what was
// asked and answered before is the history. The history starts with the setup chat of the first
// visit, kept by the server as the client saw it (Project.setup_talk, widgets/SetupChat/transcript.ts);
// every other line is derived from the threads (docs/question-threads.md,
// docs/notes-mode.md), so a reload rebuilds the same dialog. A question the client never spoke in
// (the studio closed it or answered it by form) is not part of the client's conversation and stays
// out of the history. Only the session's choices come from outside (DialogSession: started, "ask
// later"). The assistant's lines are templates (Say: an i18n key under feed.say and its
// parameters); a later
// LLM step may give a line its own text (Say.text) without changing the layout. Pure functions;
// the data — shared/threads.ts, shared/notes.ts.

import i18n from "./i18n";
import { isNote, type Note } from "./notes";
import { objectOf, plainNumber } from "./questions";
import { acceptedIn, byAssistant, isThinking, latestRequest } from "./threadList";
import type { Thread, ThreadMessage } from "./threads";
import type { SetupLine } from "./types";

// The state of a thread as the client reads it (i18n feed.state.*): an open thread waits for the
// client or has gone to the studio; checking — the studio accepted the answer and it is checked;
// applied — a note is in the model and shows after the redraw; resolved — in the drawing;
// superseded — not enough, a follow-up asks again; closed — closed by the studio
export type FeedWord = "waitingYou" | "sent" | "checking" | "applied" | "resolved" | "superseded" | "closed";

export function feedWord(t: Pick<Thread, "state" | "waiting_for_you">): FeedWord {
  if (t.state === "open") return t.waiting_for_you ? "waitingYou" : "sent";
  return t.state;
}

export interface FeedItem {
  thread: Thread;
  note: Note | null;      // a note (a pin on the sheet); null — a question
  quote: string | null;   // a follow-up: the answer that did not close the previous thread
}

// The answer a follow-up quotes: the accepted message of the previous thread, when the client sees
// it, else the quote the server put into the first (system) message of the follow-up
export function quoteOf(t: Thread, byId: Map<string, Thread>): string | null {
  if (!t.previous_thread_id) return null;
  const accepted = acceptedIn(byId.get(t.previous_thread_id));
  if (accepted) return accepted.text;
  return t.messages.find((m) => m.author === "system" && m.meta.quote)?.meta.quote ?? null;
}

// A message to the studio without a question or a pin (kind general, POST /threads)
export const isGeneral = (t: Pick<Thread, "kind">) => t.kind === "general";

// Questions, general threads and notes, oldest first
export function feedItems(threads: Thread[], notes: Note[] = []): FeedItem[] {
  const all = [...threads.filter((t) => !isNote(t)), ...notes];
  const byId = new Map(all.map((t) => [t.id, t]));
  return all
    .map((t) => ({ thread: t, note: isNote(t) ? t : null, quote: quoteOf(t, byId) }))
    .sort((a, b) => a.thread.created_at.localeCompare(b.thread.created_at) || a.thread.id.localeCompare(b.thread.id));
}

// What a line shows on the sheet: a note — its pin; a question — its element (question.object:
// point:<id> | wall:<room>.<wall>; an older server — the object of its target) on the sheet of its
// stage. present — is the element on the drawing the page has (the server does not say it for a
// question): an element that is not — no link. A general thread has none
// objects — an assistant's answer: the first object is shown (on its sheet), the rest (also) with it
export type FeedLink =
  | { kind: "note"; note: Note; key: string }
  | { kind: "question"; stage: string; key: string }
  | { kind: "objects"; stage: string; key: string; also: string[] };

export function linkOf(item: FeedItem, stages: string[], present?: (key: string) => boolean): FeedLink | null {
  if (item.note) return { kind: "note", note: item.note, key: item.note.anchor.key };
  const q = item.thread.question;
  if (!q || !stages.includes(q.stage)) return null;
  const key = q.object || objectOf(q.target ?? undefined);
  if (key && present && !present(key)) return null;
  return key ? { kind: "question", stage: q.stage, key } : null;
}

// The objects an answer of the chat assistant is about (meta.refs, keys of the last build's
// objects); a reply by code may have none — then the object it was asked about (meta.about).
// Other messages — none
export function refsOf(m: ThreadMessage): string[] {
  if (m.meta.assistant !== "answered") return [];
  const refs = m.meta.refs ?? [];
  if (refs.length) return [...new Set(refs)];
  return m.meta.by === "code" && m.meta.about ? [m.meta.about] : [];
}

// «Показать на чертеже» under an answer: only the objects on the drawing of the page (present) that
// some sheet shows (stageOf); none left — no link. The sheet is the first object's
export function refsLink(refs: string[] | undefined, stageOf?: (key: string) => string | null, present?: (key: string) => boolean): FeedLink | null {
  if (!refs?.length || !stageOf) return null;
  const keys = refs.filter((k) => (!present || present(k)) && stageOf(k) !== null);
  const stage = keys.length ? stageOf(keys[0]) : null;
  return stage ? { kind: "objects", stage, key: keys[0], also: keys.slice(1) } : null;
}

// A question for the studio the assistant proposed under its reply (meta.forward; docs/assistant-
// conversation.md, decision 3): open — waits for «Отправить» / «Не надо»; sent — the client sent
// it (the status on the reply, or a client's message forwarded from it); dismissed — «Не надо».
// No text — no proposal
export type ForwardState = "open" | "sent" | "dismissed";
export interface Forward { text: string; state: ForwardState }

export function forwardOf(m: ThreadMessage, messages: ThreadMessage[] = []): Forward | null {
  const f = m.meta.forward;
  const text = f?.text?.trim() ?? "";
  if (m.author !== "analyzer" || !f || !text) return null;
  const sent = f.status === "sent" || messages.some((x) => x.author === "user" && x.meta.forwarded_from === m.id);
  return { text, state: sent ? "sent" : f.status === "dismissed" ? "dismissed" : "open" };
}

// The proposal the client may act on: the thread's latest one, while it is open (an older open one
// is only shown); none while the thread is closed or the assistant is answering
export function openForward(t: Pick<Thread, "state" | "assistant">, messages: ThreadMessage[]): string | null {
  if (t.state !== "open" || isThinking(t)) return null;
  const latest = [...messages].reverse().find((m) => forwardOf(m) !== null);
  return latest && forwardOf(latest, messages)?.state === "open" ? latest.id : null;
}

// The messages of a thread the dialog tells: the quote of a follow-up is said by the assistant, so
// the system message that only carries it goes; the AI check's verdict is the studio's (the client
// reads the state word); empty messages go. What the chat assistant answered stays
export function shownMessages(messages: ThreadMessage[]): ThreadMessage[] {
  return messages.filter((m) => (m.author === "user" || byAssistant(m)) && m.text.trim() !== "");
}

// The text a quick reply sends: a number with its unit ("1800 мм"), an option as a person reads it
export const valueText = (n: unknown, unit: string | null) => `${plainNumber(n)}${unit ? ` ${unit}` : ""}`;
export const optionText = (v: string, labels: Record<string, string>) => labels[v] ?? v;

// --- The dialog --------------------------------------------------------------------------------

// An assistant line: the template (feed.say.<key>) and its parameters; text — a line written by
// someone else (a later LLM step), shown instead of the template
export interface Say { key: SayKey; params?: Record<string, string | number>; text?: string }
export type SayKey = "greet" | "later" | "ask" | "askAgain" | "ack" | "relay" | "relayNote" | "relayGeneral" | "done" | "none" | "invite";

// What became of the client's answer, a grey line under its bubble (i18n feed.status.*), as a
// messenger's "delivered": only on the latest answer of a thread, none while the thread waits for
// the client (the studio's reply under it says more)
export type AnswerStatus = Exclude<FeedWord, "waitingYou">;

export type Line =
  // ask — the question of a thread (its element can be shown); now — the assumption of a value question
  // own — the chat assistant's own words (not a template, not the studio's); confirm — the message
  // whose request waits for the client's «Да»; refs — the objects its answer is about (refsOf);
  // forward — the question for the studio it proposes (forwardOf), live — the one the client may send
  | { id: string; kind: "assistant"; say: Say; thread?: string; at?: string; ask?: boolean; now?: unknown; own?: boolean; confirm?: string; refs?: string[];
      forward?: Forward & { live: boolean } }
  // start — "Начнём" of the client; note — the client's note (its pin); status — under the latest answer
  // yes — the client's «Да» to a request; forwarded — the question the client sent by «Отправить»
  | { id: string; kind: "client"; text: string; thread?: string; at?: string; start?: boolean; yes?: boolean; forwarded?: boolean; note?: Note; status?: AnswerStatus }
  | { id: string; kind: "earlier"; thread: string; hidden: number };

// The session: the client pressed "Начать" or "Позже" (nothing — not yet), the threads put off by
// "Спрошу позже" in their order, the threads answered in this session (the progress "2 из 4")
export interface DialogSession { started?: "yes" | "later"; later?: string[]; answered?: string[] }

export interface Dialog {
  lines: Line[];
  current: FeedItem | null;   // the one question being asked (only once started)
  queue: FeedItem[];          // what waits for the client, in the order it will be asked
  stage: "greet" | "later" | "asking" | "done";
  progress: { n: number; total: number } | null;
  thinking: boolean;          // the chat assistant is answering the client's message
  from: number;               // the lines shown by default: the current conversation, the rest behind "Показать раньше"
}

// How many lines before the greeting or the current question are shown by default
export const RECENT = 6;

// Waits for the client: an open thread whose turn is the client's
const waits = (t: Thread) => t.state === "open" && t.waiting_for_you;
// When a thread last moved: its last message, else its closing, else its start
const movedAt = (t: Thread) => t.messages.at(-1)?.created_at ?? t.closed_at ?? t.created_at;

// The threads waiting for the client in the order they are asked: oldest first, "later" ones last.
// A general thread is not asked: the studio's reply in it is the newest line of the history
export function queueOf(items: FeedItem[], later: string[] = []): FeedItem[] {
  const waiting = items.filter((x) => waits(x.thread) && !isGeneral(x.thread));
  const late = (x: FeedItem) => later.indexOf(x.thread.id);
  return [...waiting.filter((x) => late(x) < 0), ...later.flatMap((id) => waiting.filter((x) => x.thread.id === id))];
}

// The status under the latest client line of a thread's lines (none while it waits for the client)
function markLatest(lines: Line[], t: Thread): Line[] {
  if (waits(t)) return lines;
  const i = lines.map((l) => l.kind === "client").lastIndexOf(true);
  if (i < 0) return lines;
  const word = feedWord(t);
  return lines.map((l, k) => (k === i && l.kind === "client" && word !== "waitingYou" ? { ...l, status: word } : l));
}

// The lines of one thread: the assistant asks (a follow-up quotes the earlier answer) or the
// client's note opens it; then the people's messages — the client's on the right, the studio's
// relayed by the assistant; the status under the client's latest answer (not for the thread being
// asked). messages — all the thread's messages read so far
function threadLines(x: FeedItem, messages: ThreadMessage[], asking: boolean, whole = false): Line[] {
  const t = x.thread;
  const out: Line[] = [];
  const said = shownMessages(messages);
  const hidden = whole ? 0 : t.messages_count - messages.length;
  if (x.note) {
    const first = said.shift();
    if (hidden > 0) out.push({ id: `${t.id}:earlier`, kind: "earlier", thread: t.id, hidden });
    out.push({ id: `${t.id}:note`, kind: "client", note: x.note, thread: t.id, text: first?.text ?? "", at: first?.created_at ?? t.created_at });
  } else {
    const q = t.question;
    const say: Say = x.quote ? { key: "askAgain", params: { quote: x.quote, text: q?.text ?? "" } } : { key: "ask", params: { text: q?.text ?? "" } };
    const now = q?.kind === "value" && waits(t) ? q.assumption : undefined;
    out.push({ id: `${t.id}:ask`, kind: "assistant", say, thread: t.id, at: t.created_at, ask: true, now: now ?? undefined });
    if (hidden > 0) out.push({ id: `${t.id}:earlier`, kind: "earlier", thread: t.id, hidden });
  }
  for (const m of said) {
    out.push(m.mine ? { id: m.id, kind: "client", text: m.text, thread: t.id, at: m.created_at }
      : { id: m.id, kind: "assistant", thread: t.id, at: m.created_at,
          say: x.note ? { key: "relayNote", params: { n: x.note.number, text: m.text } } : { key: "relay", params: { text: m.text } } });
  }
  return asking ? out : markLatest(out, t);
}

// The client side of a question thread spoke in it: a message of the reader or of a client. When
// some messages are not read yet (the list carries the last ones) it cannot be told: kept
const CLIENT_ROLES: ReadonlySet<string> = new Set(["client", "client_code"]);
export function clientSpoke(t: Thread, messages: ThreadMessage[]): boolean {
  if (t.messages_count > messages.length) return true;
  return messages.some((m) => m.author === "user" && (m.mine || CLIENT_ROLES.has(m.role)));
}

// The setup chat as the first lines of the history: the assistant's words and the client's, read
// only (no thread behind them); empty lines go
export function setupLines(talk: SetupLine[] | null | undefined): Line[] {
  return (talk ?? []).filter((l) => l.text.trim() !== "").map((l, i): Line => (l.who === "client"
    ? { id: `setup:${i}`, kind: "client", text: l.text, at: l.at }
    : { id: `setup:${i}`, kind: "assistant", say: { key: "ask", text: l.text }, at: l.at }));
}

// A block of the history: lines that go together, at the time they belong to
interface Block { at: string; id: string; lines: Line[]; waiting?: boolean }

// A general thread is told message by message, each at its own time among the questions: the
// client's words on the right, the assistant's own answer as it is («Понял так… Верно?» with the
// buttons while its request is the latest and waits for the client; the question for the studio it
// proposes, with «Отправить» / «Не надо» while it is the latest and open), the studio's reply relayed
// ("Студия ответила"), the status under the client's latest words
function generalBlocks(x: FeedItem, messages: ThreadMessage[], whole: boolean): Block[] {
  const t = x.thread;
  const said = shownMessages(messages);
  const hidden = whole ? 0 : t.messages_count - messages.length;
  const asked = t.state === "open" && !isThinking(t) ? latestRequest(messages) : null;
  const open = asked?.meta.request?.status === "proposed" ? asked.id : undefined;
  const live = openForward(t, messages);
  const lines = markLatest(said.map((m): Line => {
    const at = { id: m.id, thread: t.id, at: m.created_at };
    if (m.mine) return { ...at, kind: "client", text: m.text, yes: m.meta.assistant === "confirm", ...(m.meta.forwarded_from ? { forwarded: true } : {}) };
    if (byAssistant(m)) {
      const refs = refsOf(m);
      const f = forwardOf(m, messages);
      return { ...at, kind: "assistant", own: true, say: { key: "relay", text: m.text }, confirm: m.id === open ? m.id : undefined,
               ...(refs.length ? { refs } : {}), ...(f ? { forward: { ...f, live: m.id === live } } : {}) };
    }
    return { ...at, kind: "assistant", say: { key: "relayGeneral", params: { text: m.text } } };
  }), t);
  return lines.map((l, i) => ({
    at: said[i].created_at, id: l.id, waiting: waits(t) && i === lines.length - 1,
    lines: i === 0 && hidden > 0 ? [{ id: `${t.id}:earlier`, kind: "earlier", thread: t.id, hidden }, l] : [l],
  }));
}

const byTime = (a: Block, b: Block) => a.at.localeCompare(b.at) || a.id.localeCompare(b.id);

// One short thanks after the client's newest answer while it is with the studio (the status says
// where it went; older thanks would only repeat it), unless the assistant has answered it or is about to;
// none after a question sent by «Отправить» (its card says it went)
function thank(lines: Line[], thinking: boolean): Line[] {
  const i = lines.map((l) => l.kind === "client" && !l.start).lastIndexOf(true);
  const l = lines[i];
  if (i < 0 || l.kind !== "client" || l.status !== "sent" || l.forwarded) return lines;
  if (thinking || lines.slice(i + 1).some((x) => x.kind === "assistant" && x.own && x.thread === l.thread)) return lines;
  return [...lines.slice(0, i + 1), { id: `${l.id}:ack`, kind: "assistant", thread: l.thread, say: { key: "ack" } }, ...lines.slice(i + 1)];
}

// The whole dialog: the history (every thread not waiting for the client, by when it last moved;
// the general threads message by message, by time; a studio reply waiting for the client last),
// then the greeting with the number of questions; once started — "Начнём", the threads answered in
// this session in their order, the general messages newer than them, and the one current
// question, or "all answered" at the end. full — threads read whole ("show earlier"); setup — the
// setup chat (Project.setup_talk), the very first lines. A question thread not waiting for the
// client and with no word of the client (clientSpoke) is left out
export function dialog(
  items: FeedItem[], session: DialogSession = {}, full: Record<string, ThreadMessage[]> = {}, setup: SetupLine[] | null = null,
): Dialog {
  const queue = queueOf(items, session.later);
  const started = session.started === "yes";
  const byId = new Map(items.map((x) => [x.thread.id, x]));
  const read = (x: FeedItem) => full[x.thread.id] ?? x.thread.messages;
  const ofSession = started ? (session.answered ?? []).flatMap((id) => {
    const x = byId.get(id);
    return x && !waits(x.thread) && !isGeneral(x.thread) ? [x] : [];
  }) : [];
  const told = new Set(ofSession.map((x) => x.thread.id));
  // The general messages after the client's last answer of this session come after the session
  const mark = ofSession.flatMap((x) => read(x).filter((m) => m.mine).map((m) => m.created_at)).sort().at(-1) ?? null;
  const general = items.filter((x) => isGeneral(x.thread)).flatMap((x) => generalBlocks(x, read(x), !!full[x.thread.id]));
  const after = general.filter((b) => mark && b.at > mark).sort(byTime);
  const past = general.filter((b) => !(mark && b.at > mark));
  const history: Block[] = [
    ...items.filter((x) => !waits(x.thread) && !isGeneral(x.thread) && !told.has(x.thread.id) && (x.note || clientSpoke(x.thread, read(x))))
      .map((x): Block => ({ at: movedAt(x.thread), id: x.thread.id, lines: threadLines(x, read(x), false, !!full[x.thread.id]) })),
    ...past,
  ].sort((a, b) => Number(!!a.waiting) - Number(!!b.waiting) || byTime(a, b));
  const replyWaits = general.some((b) => b.waiting);
  let lines: Line[] = [...setupLines(setup), ...history.flatMap((b) => b.lines)];
  const total = ofSession.length + queue.length;
  const told1 = history.length || ofSession.length || after.length;
  const thinking = items.some((x) => x.thread.state === "open" && isThinking(x.thread));
  // "All answered" — unless something of the general thread is the newest word
  const finish = () => {
    const newest = lines.at(-1);
    if (!replyWaits && !thinking && !(newest?.kind === "assistant" && newest.own)) lines.push({ id: "done", kind: "assistant", say: { key: told1 ? "done" : "none" } });
  };
  const result = (stage: Dialog["stage"], current: FeedItem | null, anchor: string | null): Dialog => {
    lines = thank(lines, thinking);
    const k = anchor ? lines.findIndex((l) => l.id === anchor) : lines.length - 1;
    const progress = stage === "asking" ? { n: ofSession.length + 1, total } : null;
    const recent = Math.max(0, (k < 0 ? lines.length - 1 : k) - RECENT);
    // A request to confirm, a question to send are never behind "Показать раньше"
    const c = lines.findIndex((l) => l.kind === "assistant" && (l.confirm || l.forward?.live));
    return { lines, current, queue, stage, progress, thinking, from: c < 0 ? recent : Math.min(recent, c) };
  };
  if (!total) {
    lines.push(...after.flatMap((b) => b.lines));
    finish();
    return result("done", null, null);
  }
  lines.push({ id: "greet", kind: "assistant", say: { key: "greet", params: { count: total } } });
  if (session.started === "later") {
    lines.push({ id: "later", kind: "assistant", say: { key: "later" } });
    return result("later", null, "greet");
  }
  if (!started) return result("greet", null, "greet");
  lines.push({ id: "start", kind: "client", text: "", start: true });
  lines.push(...ofSession.flatMap((x) => threadLines(x, read(x), false, !!full[x.thread.id])));
  lines.push(...after.flatMap((b) => b.lines));
  const current = queue[0] ?? null;
  if (!current) {
    finish();
    return result("done", null, null);
  }
  lines.push(...threadLines(current, read(current), true, !!full[current.thread.id]));
  return result("asking", current, `${current.thread.id}:ask`);
}

// An assistant line as words: its own text (a later LLM step), else the template
// personal — "Мой ремонт": the specialist instead of the studio (the _personal strings)
export function sayText(say: Say, personal = false): string {
  const context = personal ? "personal" : undefined;
  if (say.text) return say.text;
  if (say.key === "greet") {
    const count = Number(say.params?.count ?? 0);
    const time = i18n.t(count <= 2 ? "feed.timeShort" : count <= 6 ? "feed.timeFew" : "feed.timeLong");
    return i18n.t("feed.say.greet", { context, questions: i18n.t("feed.questions", { count }), time });
  }
  return i18n.t(`feed.say.${say.key}`, { ...say.params, context });
}
