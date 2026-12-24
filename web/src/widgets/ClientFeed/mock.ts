// The client's threads for stories and tests (no API), in the shapes of docs/service-api.md
// («Просмотр: вопросы и треды»), with questions of the kind a real intake.yaml asks the client:
// a resolved value, a superseded answer and its follow-up with options, an answer sent to the
// studio, two questions waiting (a number with an assumption, a choice), a note and a general
// message to the studio with its reply (CLIENT_GENERAL). The fake API
// is the one of the thread list (widgets/Threads/mock.ts); an answered thread turns to the studio.

import type { Note } from "@/shared/notes";
import { note, noteMessage } from "@/shared/testData";
import type { ChangeRequest, ThreadMessage, ThreadsApi } from "@/shared/threads";
import type { SetupLine } from "@/shared/types";
import { ask, fakeThreadsApi, message, thread, summaryOf } from "@/widgets/Threads/mock";

const mine = (id: string, text: string, at: string, accepted = false) =>
  message({ id, text, created_at: at, mine: true, accepted, author_label: "Иван", role: "client" });
const analyzer = (id: string, reason: string, verdict: "satisfied" | "unsatisfied", at: string) =>
  message({ id, author: "analyzer", author_label: "", role: "", text: "", created_at: at, mine: false, meta: { verdict, reason } });

const stand = thread({
  id: "c2", state: "superseded", created_at: "2026-12-10T09:05:00Z", closed_at: "2026-12-10T11:00:00Z",
  accepted_message_id: "m21", waiting_for: null, waiting_for_you: false,
  question: ask({ id: "q14", stage: "furniture", severity: "minor", kind: "text", in_intake: false,
                  text: "ТВ-тумба 2200×400 под TV-блоком в зале: стоит на полу (цоколь) или подвесная? Сейчас — на полу, тёплый пол под ней не кладётся." }),
  messages: [mine("m21", "как в ванной", "2026-12-10T10:50:00Z", true),
             analyzer("m22", "тумба в санузле тоже не задана — ответ не даёт, как ставить", "unsatisfied", "2026-12-10T11:00:00Z")],
});

const OPTIONS = { options: ["floor", "wall"], option_labels: { floor: "На полу (цоколь)", wall: "Подвесная" } };

export const CLIENT_THREADS = [
  thread({
    id: "c1", state: "resolved", created_at: "2026-12-10T09:00:00Z", closed_at: "2026-12-10T12:00:00Z",
    accepted_message_id: "m11", result_version: 7, waiting_for: null, waiting_for_you: false,
    question: ask({ id: "q1", stage: "plan", kind: "value", unit: "mm", assumption: null, in_intake: false,
                    text: "Окно 2400 в гостиной: высота подоконника не указана. Сколько от пола до подоконника, мм?" }),
    messages: [mine("m11", "850 мм", "2026-12-10T10:42:00Z", true), analyzer("m12", "высота подоконника дана числом", "satisfied", "2026-12-10T12:00:00Z")],
  }),
  stand,
  thread({
    id: "c3", state: "checking", created_at: "2026-12-10T11:00:00Z", previous_thread_id: "c2", chain: 2,
    accepted_message_id: "m32", waiting_for: null, waiting_for_you: false,
    question: ask({ id: "q18", stage: "furniture", severity: "minor", kind: "choice", ...OPTIONS,
                    text: "Тумба в санузле тоже пока не задана. Как ставим ТВ-тумбу в зале?" }),
    messages: [message({ id: "m31", author: "system", author_label: "", role: "", text: "Прошлый ответ: «как в ванной»", mine: false,
                         created_at: "2026-12-10T11:00:00Z", meta: { quote: "как в ванной", previous_thread_id: "c2" } }),
               mine("m32", "Подвесная", "2026-12-10T11:05:00Z", true)],
    previous: [summaryOf(stand)],
  }),
  thread({
    id: "c4", created_at: "2026-12-14T08:00:00Z", waiting_for: "studio", waiting_for_you: false,
    question: ask({ id: "q4", stage: "electrical", kind: "value", unit: "mm", assumption: 400,
                    text: "Кондиционер в зале, нижняя стена, справа окно: сколько мм от правого угла (у окна) до середины розетки кондиционера?" }),
    messages: [mine("m41", "400 мм, как у соседей", "2026-12-14T09:14:00Z")],
  }),
  thread({
    id: "c5", created_at: "2026-12-14T08:01:00Z", waiting_for: "client", waiting_for_you: true,
    question: ask({ id: "q5", stage: "electrical", kind: "value", unit: "mm", assumption: 2200,
                    text: "Кондиционер в зале: на какой высоте от пола розетка или вывод кабеля?" }),
    messages: [], messages_count: 0,
  }),
  thread({
    id: "c6", created_at: "2026-12-14T08:02:00Z", waiting_for: "client", waiting_for_you: true,
    question: ask({ id: "q15", stage: "furniture", severity: "minor", kind: "choice", ...OPTIONS,
                    text: "Тумба под умывальник в санузле 450×1000: на полу или подвесная? Сейчас — на полу, тёплый пол под ней не кладётся." }),
    messages: [message({ id: "m61", author_label: "Олег", role: "designer", text: "Если не знаете модель — выберите, как вам удобнее мыть пол.",
                         created_at: "2026-12-14T08:30:00Z" })],
  }),
];

// A message to the studio without a question (kind general) and the studio's reply waiting for the client
export const CLIENT_GENERAL = [
  thread({
    id: "g1", kind: "general", question: null, audience: "client", anchor: null, mine: true,
    created_at: "2026-12-12T19:00:00Z", waiting_for: "client", waiting_for_you: true, messages_count: 2,
    messages: [mine("gm1", "Можно ли перенести розетку в спальне ближе к окну?", "2026-12-12T19:00:00Z"),
               message({ id: "gm2", author_label: "Олег", role: "designer", text: "Можно, на 300 мм. Подтвердите — и поправим.",
                         created_at: "2026-12-13T09:00:00Z" })],
  }),
];

// What the chat assistant understood from a message (docs/ai-agents.md), waiting for the client's «Да»
export const REQUEST: ChangeRequest = {
  version: 1, status: "proposed", kind: "modification", clarify: [],
  summary: "Кухня: добавить 2 розетки у рабочей поверхности; холодильник — на отдельную линию.",
  changes: [
    { action: "add", element: "socket", room: "kitchen", room_name: "Кухня", target: null, target_note: "", quantity: 2,
      location: "у рабочей поверхности", appliance: null, height_mm: 1100, detail: "" },
    { action: "separate_circuit", element: "socket", room: "kitchen", room_name: "Кухня", target: "k_sock_5", target_note: "", quantity: 1,
      location: "", appliance: "холодильник", height_mm: null, detail: "" },
  ],
};
export const UNDERSTOOD = "Понял так: на кухне добавить две розетки у рабочей поверхности, а холодильник подключить отдельной линией. Верно?";
export const requestThread = (request: ChangeRequest = REQUEST) => thread({
  id: "r1", kind: "general", question: null, audience: "client", anchor: null, mine: true, assistant: { thinking: false },
  created_at: "2026-12-16T19:00:00Z", waiting_for: "client", waiting_for_you: true, messages_count: 2,
  messages: [{ ...mine("rm1", "Хочу ещё две розетки на кухне и холодильник отдельно", "2026-12-16T19:00:00Z"), meta: { assistant: "done" } },
             message({ id: "rm2", author: "analyzer", author_label: "", role: "", text: UNDERSTOOD, created_at: "2026-12-16T19:00:05Z", meta: { request } })],
});
// The assistant answered a question about the drawing itself (docs/assistant-answers.md): refs — the
// objects of the answer (meta.refs); a reply by code (by: "code") may carry only the object asked about
export const ANSWERED = "Линия к розетке у холодильника идёт по потолку через коробку в коридоре: так короче и без штроб в плитке.";
export const answeredThread = (meta: ThreadMessage["meta"] = { topic: "drawing", refs: ["point:k_sock_5", "wire:wire_12", "box:box_6"] }) => thread({
  id: "a1", kind: "general", question: null, audience: "client", anchor: null, mine: true, assistant: { thinking: false },
  created_at: "2026-12-16T19:00:00Z", waiting_for: "studio", waiting_for_you: false, messages_count: 2,
  messages: [{ ...mine("am1", "Почему кабель к холодильнику идёт через коридор?", "2026-12-16T19:00:00Z"), meta: { assistant: "done" } },
             message({ id: "am2", author: "analyzer", author_label: "", role: "", text: ANSWERED, created_at: "2026-12-16T19:00:05Z",
                       meta: { assistant: "answered", reply_to: "am1", ...meta } })],
});
// The assistant talked and proposed a question only the studio decides (meta.forward,
// docs/assistant-conversation.md): open — «Отправить» / «Не надо»; earlier — an older open
// proposal before it (shown without buttons); status — sent or dismissed
export const TALK = "Сроки зависят от бригады и от того, когда закончат черновые работы. Это решает студия.";
export const PROPOSED = "Когда бригада сможет начать электромонтаж?";
export const forwardThread = (opts: { status?: "sent" | "dismissed"; earlier?: boolean } = {}) => {
  const older = opts.earlier ? [
    { ...mine("fm0", "Сколько будет стоить?", "2026-12-16T18:00:00Z"), meta: { assistant: "done" as const } },
    message({ id: "fm00", author: "analyzer", author_label: "", role: "", text: "Цены пока скрыты: их называет студия.", created_at: "2026-12-16T18:00:05Z",
              meta: { assistant: "answered", topic: "other", reply_to: "fm0", forward: { text: "Сколько будет стоить электрика?" } } }),
  ] : [];
  const sent = opts.status === "sent"
    ? [message({ id: "fm3", author_label: "Иван", role: "client", text: PROPOSED, created_at: "2026-12-16T19:01:00Z", mine: true, meta: { forwarded_from: "fm2" } })]
    : [];
  const messages = [
    ...older,
    { ...mine("fm1", "Когда начнёте?", "2026-12-16T19:00:00Z"), meta: { assistant: "done" as const } },
    message({ id: "fm2", author: "analyzer", author_label: "", role: "", text: TALK, created_at: "2026-12-16T19:00:05Z",
              meta: { assistant: "answered", topic: "other", reply_to: "fm1", forward: { text: PROPOSED, ...(opts.status ? { status: opts.status } : {}) } } }),
    ...sent,
  ];
  return thread({
    id: "f1", kind: "general", question: null, audience: "client", anchor: null, mine: true, assistant: { thinking: false },
    created_at: older[0]?.created_at ?? "2026-12-16T19:00:00Z", waiting_for: sent.length ? "studio" : null, waiting_for_you: false,
    messages_count: messages.length, messages,
  });
};
// A plain conversational reply: no proposal, an ordinary bubble of the assistant
export const CHAT = "Пожалуйста! Если появятся вопросы по проекту — пишите.";
export const chatThread = () => thread({
  id: "h1", kind: "general", question: null, audience: "client", anchor: null, mine: true, assistant: { thinking: false },
  created_at: "2026-12-16T19:00:00Z", waiting_for: null, waiting_for_you: false, messages_count: 2,
  messages: [{ ...mine("hm1", "Спасибо!", "2026-12-16T19:00:00Z"), meta: { assistant: "done" } },
             message({ id: "hm2", author: "analyzer", author_label: "", role: "", text: CHAT, created_at: "2026-12-16T19:00:05Z",
                       meta: { assistant: "answered", topic: "other", reply_to: "hm1" } })],
});
// The assistant is still answering
export const thinkingThread = () => {
  const t = requestThread();
  return { ...t, assistant: { thinking: true }, waiting_for: "studio" as const, waiting_for_you: false, messages_count: 1,
           messages: [{ ...t.messages[0], meta: { assistant: "pending" as const } }] };
};

export const CLIENT_NOTES: Note[] = [
  note({
    id: "n1", number: 1, state: "applied", created_at: "2026-12-12T18:00:00Z", waiting_for: null,
    anchor: { key: "point:bedroom_socket_2", sheet: "electrical", at: { plan: [4200, 1300] }, present: true },
    messages: [noteMessage({ id: "nm1", text: "Нужна вторая розетка у кровати слева, как справа.", created_at: "2026-12-12T18:00:00Z" })],
  }),
];

// The fake server of the stories: a message turns the thread to the studio
export function clientThreadsApi(start = CLIENT_THREADS, opts?: { delay?: number; checkMs?: number }): ThreadsApi {
  const api = fakeThreadsApi(start, opts);
  const answered = new Set<string>();
  const turned = <T extends { id: string; waiting_for: unknown; waiting_for_you: boolean }>(t: T): T =>
    answered.has(t.id) && (t as { state?: string }).state === "open" ? { ...t, waiting_for: "studio", waiting_for_you: false } : t;
  return {
    ...api,
    async list(key, kind) {
      const l = await api.list(key, kind);
      const threads = l.threads.map(turned);
      return { threads, waiting_for_you: threads.filter((x) => x.waiting_for_you).length };
    },
    async get(key, id) { return turned(await api.get(key, id)); },
    async send(key, id, text) {
      const t = await api.send(key, id, text);
      answered.add(id);
      return turned({ ...t, messages: t.messages.map((m) => (m.mine ? { ...m, author_label: "Иван", role: "client" } : m)) });
    },
    async confirm(key, id, messageId) {
      const t = await api.confirm(key, id, messageId);
      answered.add(id);
      return turned(t);
    },
    async forward(key, id, messageId, text) {
      const t = await api.forward(key, id, messageId, text);
      answered.add(id);
      return turned(t);
    },
    async general(key, text, about) {
      const t = await api.general(key, text, about);
      answered.add(t.id);
      return turned(t);
    },
  };
}

// The setup chat of the first visit as the server keeps it (Project.setup_talk): the start of the history
const SETUP_AT = "2026-12-08T18:30:00Z";
export const SETUP_TALK: SetupLine[] = [
  { who: "assistant", text: "Это предварительный скетч электрики по вашему проекту. Ответьте на несколько вопросов, и я соберу проект: технические детали возьмём типовыми." },
  { who: "assistant", text: "Какая высота потолка?" }, { who: "client", text: "2700 мм" },
  { who: "assistant", text: "Сколько фаз на вводе?" }, { who: "client", text: "Три фазы, 400 В" },
  { who: "client", text: "Хочу кондиционер в спальне" }, { who: "assistant", text: "Записал и передал студии." },
  { who: "client", text: "Дальше решите сами." },
  { who: "assistant", text: "Спасибо, это всё. Соберу проект по вашим ответам: это займёт несколько минут." },
  { who: "client", text: "Собрать проект" },
].map((l) => ({ ...l, at: SETUP_AT }) as SetupLine);
