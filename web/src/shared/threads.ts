// Question threads of the database viewer (docs/service-api.md, «Просмотр: вопросы и треды»;
// service/api/viewer_threads.py): every request and response type of /api/projects/{key}/threads…
// lives here. The folder viewer (`floorplan-engine view`) has no threads: GET /threads answers
// 404 there, and the questions panel keeps answers.yaml (widgets/Questions).

import { base } from "./api";
import type { NoteAnchor } from "./notes";
import type { Audience, Question } from "./types";

// applied — a note only: the AI edit is in the latest model version, the drawing waits for the redraw
export type ThreadState = "open" | "checking" | "applied" | "resolved" | "superseded" | "closed";
export type MessageAuthor = "user" | "analyzer" | "system";

// meta of a message: the AI check (analyzer) — verdict, reason, changes; the quote opening a
// follow-up thread (system) — quote, previous_thread_id
export interface MessageMeta {
  verdict?: "satisfied" | "unsatisfied";
  reason?: string;
  changes?: string[];  // "room.yaml: w2.length 4000 → 4100"
  quote?: string;
  previous_thread_id?: string;
  // The chat assistant (docs/ai-agents.md, agent 1): of the client's message — pending (not answered
  // yet), done, confirm (their «Да»); of the assistant's — forwarded (sent to the studio as it is),
  // answered (a plain question about the selected object answered by code, docs/assistant-answers.md)
  assistant?: "pending" | "done" | "confirm" | "forwarded" | "answered";
  request?: ChangeRequest;  // the assistant's message: what it understood
  by?: "code";              // answered by code without the model (an accepted answer, a note, a plain question)
  about?: string;           // a general thread: the drawing object the message is about (point:…, wire:…)
  reply_to?: string;        // the assistant's answer: the id of the client's message
  // The assistant's answer (answered, docs/assistant-answers.md): what it is about and the objects
  // of the last build it speaks of (keys of objects: point:…, wire:…, box:…; may be []), for
  // «Показать на чертеже»
  topic?: "drawing" | "estimate" | "mounting" | "other";
  refs?: string[];
  // The assistant's reply: a question it proposes to send to the studio (docs/assistant-conversation.md,
  // decision 3); the client sends it (POST …/forward) or not (…/forward/dismiss) — status, none — open
  forward?: AssistantForward;
  // The client's message sent by «Отправить»: the id of the assistant's reply that proposed it
  forwarded_from?: string;
}

// A question for the studio the assistant proposes: text — its words; status — sent (the client
// sent it), dismissed («Не надо»), none — waits for the client
export interface AssistantForward {
  text: string;
  status?: "sent" | "dismissed";
}

export type ChangeAction = "add" | "remove" | "move" | "change" | "separate_circuit" | "connect";

export interface RequestedChange {
  action: ChangeAction;
  element: string;             // a point type (socket, switch…) or group
  room: string | null;         // ids of the model; room_name, target_note — what a person reads
  room_name?: string;
  target: string | null;
  target_note?: string;
  quantity: number | null;
  location: string;            // the client's words
  appliance: string | null;
  height_mm: number | null;
  detail: string;
}

// What the client asks to change, as the assistant understood it. proposed — waits for the client's
// «Да»; superseded — replaced by a newer one; noted — nothing to confirm (a question to the client,
// or not about a change)
export interface ChangeRequest {
  version: number;
  status: "proposed" | "confirmed" | "superseded" | "noted";
  kind: "modification" | "clarification" | "other";
  summary: string;
  changes: RequestedChange[];
  clarify: string[];
  confirmed_at?: string;
  confirmed_by?: string;
}

export interface ThreadMessage {
  id: string;
  author: MessageAuthor;
  author_label: string;  // a name or «код: Иван»; empty for the analyzer and the system
  role: string;          // the author's project role when written (owner, designer, client…), "" — not known
  text: string;
  meta: MessageMeta;
  created_at: string;    // ISO
  mine: boolean;         // written by the caller
  accepted: boolean;     // the message the studio accepted as the answer
}

// The question of a thread as the server keeps it: a superseded one has left intake.yaml
export interface ThreadQuestion {
  id: string;            // qid, as in intake.yaml (q12) and report.questions
  text: string;
  stage: string;
  audience: Audience;
  kind: Question["answer"];  // value | choice | text | groups
  severity: string;
  assumption: unknown;
  target: string | null;
  object?: string | null;  // the element it is about: point:<id> | wall:<room>.<wall>; missing on an older server
  unit: string | null;
  options: string[];
  option_labels: Record<string, string>;
  source: string;        // analyzer, studio, code…
  in_intake: boolean;    // in intake.yaml now: not removed, not superseded, not a code question
}

export interface Thread {
  id: string;
  // missing on an older server: a question; general — a message to the studio with neither a
  // question nor an anchor (POST /threads {text}, GET /threads?kind=general; docs/service-api.md)
  kind?: "question" | "note" | "general";
  state: ThreadState;
  question: ThreadQuestion | null;  // null — a note (shared/notes.ts) or a general thread
  // A note (null at a question): its number in the project, the side of its author, the anchor and
  // the model version it was left on (shared/notes.ts); a general thread has audience and
  // model_version, no number and no anchor
  number?: number | null;
  audience?: Audience | null;
  anchor?: NoteAnchor | null;
  model_version?: number | null;
  created_at: string;
  closed_at: string | null;
  previous_thread_id: string | null;
  chain: number;                    // the chain length with this thread: 3 — «3-й тред по вопросу»
  accepted_message_id: string | null;
  result_version: number | null;    // the model version the accepted answer made
  messages_count: number;
  messages: ThreadMessage[];        // in the list — the last 3, in a thread — all; oldest first
  waiting_for: Audience | null;     // who acts next in an open thread
  waiting_for_you: boolean;         // that is the caller's side
  mine?: boolean;                   // the caller started it (a note: its author); missing on an older server
  // The chat assistant in a client's general thread: thinking — it is answering; null or missing —
  // it does not listen here
  assistant?: { thinking: boolean } | null;
}

// A thread read alone: all its messages and the earlier threads of its chain the caller sees
export interface ThreadDetail extends Thread {
  previous: Thread[];  // newest first
}

export interface ThreadList {
  threads: Thread[];      // oldest first
  waiting_for_you: number;
  // ?kind=general: for the studio — the spend, while the chat assistant is on at the server; for the
  // client — only whether the assistant answers in the chat
  assistant?: AssistantSpend | { on: boolean };
}

// The chat assistant of the project for the studio (the client sees only on): its spend this
// month in dollars, limit_usd — set by the admin (null — default_usd), over — whose limit of the month is used up
export interface AssistantSpend {
  on: boolean; limit_usd: number | null; default_usd: number; month_usd: number; over: "studio" | "project" | null;
}

// A refusal of the server: 403 — no right, 404 — no such thread (or no threads here), 409 — the
// thread is not in a state for this, 422 — a bad body; message — the server's text (in Russian)
export class ThreadError extends Error {
  constructor(readonly status: number, message: string) { super(message); }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, init);
  if (!r.ok) {
    let d: unknown = null;
    try { d = ((await r.json()) as { detail?: unknown }).detail; } catch { /* not JSON */ }
    throw new ThreadError(r.status, typeof d === "string" && d ? d : `${r.status}: ${r.statusText}`);
  }
  return (await r.json()) as T;
}

const post = (body?: unknown): RequestInit => ({
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}),
});
const threads = (key: string) => `${base(key)}/threads`;
const one = (key: string, id: string) => `${threads(key)}/${encodeURIComponent(id)}`;
const forwardPath = (key: string, id: string, messageId: string) => `${one(key, id)}/messages/${encodeURIComponent(messageId)}/forward`;

// What the widgets call: the real API by default, a fake one in stories. Every write answers with
// the thread (all its messages; previous — not sent, the card keeps what it read)
export interface ThreadsApi {
  // kind: question (the default) or general — the messages to the studio without a question
  list: (key: string, kind?: "question" | "general") => Promise<ThreadList>;
  get: (key: string, id: string) => Promise<ThreadDetail>;
  // about — a general thread only: the key of the object selected on the drawing (meta.about; in a
  // question or note thread the server answers 422)
  send: (key: string, id: string, text: string, about?: string) => Promise<Thread>;
  accept: (key: string, id: string, messageId: string) => Promise<Thread>;
  close: (key: string, id: string, comment?: string) => Promise<Thread>;
  // A message to the studio without a question or an anchor (right note): a new general thread, or
  // the person's live one with the message added; 409 while it is checked. about — the object
  // selected on the drawing: a plain question about it («какая высота?») the assistant answers by code
  general: (key: string, text: string, about?: string) => Promise<Thread>;
  // The client's «Да» to the assistant's latest proposed request; 409 — no longer the latest
  confirm: (key: string, id: string, messageId: string) => Promise<Thread>;
  // «Отправить» under the assistant's proposed question (meta.forward): the client's message to the
  // studio with its text, or the edited text; «Не надо» — dismissForward, only a mark on the reply
  forward: (key: string, id: string, messageId: string, text?: string) => Promise<Thread>;
  dismissForward: (key: string, id: string, messageId: string) => Promise<Thread>;
}

export const threadsApi: ThreadsApi = {
  list: (key, kind) => call<ThreadList>(kind && kind !== "question" ? `${threads(key)}?kind=${kind}` : threads(key)),
  get: (key, id) => call<ThreadDetail>(one(key, id)),
  send: (key, id, text, about) => call<Thread>(`${one(key, id)}/messages`, post(about ? { text, about } : { text })),
  accept: (key, id, messageId) => call<Thread>(`${one(key, id)}/accept`, post({ message_id: messageId })),
  close: (key, id, comment) => call<Thread>(`${one(key, id)}/close`, post(comment ? { comment } : undefined)),
  general: (key, text, about) => call<Thread>(threads(key), post(about ? { text, about } : { text })),
  confirm: (key, id, messageId) => call<Thread>(`${one(key, id)}/request/confirm`, post({ message_id: messageId })),
  forward: (key, id, messageId, text) => call<Thread>(forwardPath(key, id, messageId), post(text === undefined ? undefined : { text })),
  dismissForward: (key, id, messageId) => call<Thread>(`${forwardPath(key, id, messageId)}/dismiss`, post()),
};
