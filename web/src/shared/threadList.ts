// Question threads on the page (widgets/Threads, widgets/ThreadCard): the tabs by audience, the
// order of the list, what a person may do in a thread. Pure functions; the data and whose turn it
// is (waiting_for, waiting_for_you) — the server, shared/threads.ts; the rules —
// docs/question-threads.md and docs/service-api.md, «Просмотр: вопросы и треды».

import type { Thread, ThreadList, ThreadMessage, ThreadState } from "./threads";
import type { Audience, Question } from "./types";

// How often an open card asks for its thread while the AI checks the accepted answer, ms
export const POLL_MS = 3000;

export const AUDIENCES: Audience[] = ["client", "installer", "studio"];

// A free thread (no question) is the studio's
// A general thread (kind general) is of its author's side, as a note
export const audienceOf = (t: Thread): Audience => t.question?.audience ?? (t.kind === "general" ? t.audience ?? "studio" : "studio");
export const isLive = (state: ThreadState) => state === "open" || state === "checking" || state === "applied";

const SEVERITY: Record<string, number> = { critical: 0, major: 1, minor: 2 };

// Live first, waiting for this person first among them, then by weight, then oldest first;
// finished ones — the newest first
export function threadOrder(threads: Thread[]): Thread[] {
  const rank = (t: Thread) => (!isLive(t.state) ? 2 : t.waiting_for_you ? 0 : 1);
  return [...threads].sort((a, b) => rank(a) - rank(b)
    || (rank(a) === 2 ? (b.closed_at ?? b.created_at).localeCompare(a.closed_at ?? a.created_at) : 0)
    || (SEVERITY[a.question?.severity ?? ""] ?? 9) - (SEVERITY[b.question?.severity ?? ""] ?? 9)
    || a.created_at.localeCompare(b.created_at));
}

export interface TabCount { audience: Audience; live: number; waiting: number; total: number }

// The studio's tabs: every audience, how many threads are live and wait for it
export function tabCounts(threads: Thread[]): TabCount[] {
  return AUDIENCES.map((audience) => {
    const own = threads.filter((t) => audienceOf(t) === audience);
    return {
      audience, total: own.length,
      live: own.filter((t) => isLive(t.state)).length,
      waiting: own.filter((t) => t.waiting_for_you).length,
    };
  });
}

// The tab the studio opens on: what waits for it, else what is live, else the client's
export function firstTab(counts: TabCount[]): Audience {
  return (counts.find((c) => c.waiting) ?? counts.find((c) => c.live) ?? counts[0]).audience;
}

// A question answered by a form (decision 5 of the plan): a value, a choice, groups of the panel
// (code questions panel_…, heating_… are such) asked of the studio. A question to the client or the
// installer only clarifies, of any kind: answered by a message, accepted by the studio
export const answeredByForm = (kind: Question["answer"] | undefined, audience: Question["audience"] | undefined): boolean =>
  kind !== undefined && kind !== "text" && (audience ?? "studio") === "studio";

// A question answered only by the form: groups of the panel asked of the studio. The server does not
// accept a message of it as the answer (409); a message under a studio value or choice question
// may be accepted — a plain «1800 мм» or an option is read by code, the rest by the AI
// (docs/question-threads.md, «Ответ без ИИ»)
export const formOnly = (kind: Question["answer"] | undefined, audience: Question["audience"] | undefined): boolean =>
  kind === "groups" && (audience ?? "studio") === "studio";

// What a person may do in a thread (docs/service-api.md: a thread that is not
// open only reads): write — with the right answer or review; accept a message as the answer — the
// studio (review), not in a studio groups question (formOnly); close — the studio. All only in an
// open thread
export interface ThreadRights { write: boolean; accept: boolean; close: boolean }
// A note and a general thread are written with the right note (docs/notes-mode.md), a question —
// with answer
export function rightsOf(t: Pick<Thread, "state" | "question" | "kind">, can: { answer?: boolean; review?: boolean; note?: boolean } | undefined): ThreadRights {
  const open = t.state === "open";
  const review = can?.review === true;
  const writes = t.kind === "note" || t.kind === "general" ? can?.note === true : can?.answer === true;
  return {
    write: open && (review || writes),
    accept: open && review && !formOnly(t.question?.kind, t.question?.audience),
    close: open && review,
  };
}

export const acceptable = (m: ThreadMessage) => m.author === "user" && m.text.trim() !== "";

// The chat assistant (docs/ai-agents.md, agent 1) is answering a message of the thread
export const isThinking = (t: Pick<Thread, "assistant">) => t.assistant?.thinking === true;
// Something happens to the thread without a person: the page asks for it again every POLL_MS
export const isMoving = (t: Pick<Thread, "state" | "assistant">) => t.state === "checking" || isThinking(t);
// A message of the chat assistant, not of the AI check of an accepted answer: a request, «передал
// студии», or a plain question about the selected object answered by code (answered, by: code), or a
// reply that proposes a question for the studio (forward)
export const byAssistant = (m: ThreadMessage) =>
  m.author === "analyzer" && (!!m.meta.request || !!m.meta.forward || m.meta.assistant === "forwarded" || m.meta.assistant === "answered");
// The thread's latest request — the only one the client may confirm
export const latestRequest = (messages: ThreadMessage[]): ThreadMessage | null =>
  [...messages].reverse().find((m) => m.author === "analyzer" && m.meta.request) ?? null;

// The last message that says something, for a folded row
export function lastWords(t: Thread): ThreadMessage | null {
  return [...t.messages].reverse().find((m) => m.text.trim() !== "") ?? null;
}

// The answer accepted in the previous thread of the chain: quoted at the top of a follow-up
export function acceptedIn(t: Thread | undefined): ThreadMessage | null {
  if (!t) return null;
  return t.messages.find((m) => m.accepted || m.id === t.accepted_message_id) ?? null;
}

// The questions and the general threads in one list (only threads of kind general are taken from
// the second answer: an older server ignores ?kind and repeats the questions)
export function mergeGeneral(questions: ThreadList, general: ThreadList | null): ThreadList {
  const own = (general?.threads ?? []).filter((t) => t.kind === "general" && !questions.threads.some((q) => q.id === t.id));
  return {
    threads: [...questions.threads, ...own], waiting_for_you: questions.waiting_for_you + own.filter((t) => t.waiting_for_you).length,
    assistant: general?.assistant,
  };
}
