import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { clientSpoke, dialog, feedItems, feedWord, forwardOf, linkOf, openForward, optionText, queueOf, quoteOf, RECENT, refsLink, refsOf, sayText, setupLines, valueText, type Line } from "./feed";
import i18n from "./i18n";
import { note, noteMessage } from "./testData";
import type { Thread, ThreadMessage, ThreadQuestion } from "./threads";

const message = (over: Partial<ThreadMessage> = {}): ThreadMessage => ({
  id: "m", author: "user", author_label: "", role: "client", text: "т", meta: {}, created_at: "2026-11-28T10:00:00Z",
  mine: true, accepted: false, ...over,
});
const question = (over: Partial<ThreadQuestion> = {}): ThreadQuestion => ({
  id: "q1", text: "?", stage: "electrical", audience: "client", kind: "value", severity: "major", assumption: 2200, target: null,
  unit: "mm", options: [], option_labels: {}, source: "analyzer", in_intake: true, ...over,
});
const thread = (over: Partial<Thread> = {}): Thread => ({
  id: "t", state: "open", question: question(), created_at: "2026-11-28T09:00:00Z", closed_at: null, previous_thread_id: null,
  chain: 1, accepted_message_id: null, result_version: null, messages_count: 0, messages: [], waiting_for: "client",
  waiting_for_you: true, ...over,
});

const ids = (lines: Line[]) => lines.map((l) => l.id);
const said = (lines: Line[]) => lines.flatMap((l) => (l.kind === "assistant" ? [`${l.say.key}:${l.say.params?.text ?? l.say.params?.count ?? ""}`] : []));

// A resolved answer, a superseded one and its follow-up, an answer sent to the studio with the
// studio's reply waiting, three questions waiting, a note
const resolved = thread({ id: "r", state: "resolved", waiting_for: null, waiting_for_you: false, created_at: "2026-12-10T09:00:00Z",
                          closed_at: "2026-12-10T12:00:00Z", question: question({ text: "Подоконник?" }), messages_count: 2,
                          messages: [message({ id: "r1", text: "850 мм", created_at: "2026-12-10T10:00:00Z" }),
                                     message({ id: "r2", author: "analyzer", text: "", mine: false, created_at: "2026-12-10T12:00:00Z", meta: { reason: "ок" } })] });
const old = thread({ id: "a", state: "superseded", waiting_for: null, waiting_for_you: false, created_at: "2026-12-10T09:01:00Z",
                     accepted_message_id: "a1", question: question({ text: "Тумба?" }), messages_count: 1,
                     messages: [message({ id: "a1", text: "как в ванной", accepted: true, created_at: "2026-12-10T10:30:00Z" })] });
const follow = thread({ id: "b", created_at: "2026-12-10T11:00:00Z", previous_thread_id: "a", chain: 2, question: question({ text: "Как ставим?" }),
                        messages_count: 1, messages: [message({ id: "s", author: "system", mine: false, text: "Прошлый ответ", meta: { quote: "из сервера" } })] });
const sent = thread({ id: "c", created_at: "2026-12-14T08:00:00Z", waiting_for: "studio", waiting_for_you: false, question: question({ text: "Отступ?" }),
                      messages_count: 1, messages: [message({ id: "c1", text: "400 мм", created_at: "2026-12-14T09:00:00Z" })] });
const asked = thread({ id: "d", created_at: "2026-12-14T08:01:00Z", question: question({ text: "Высота?" }), messages_count: 2,
                       messages: [message({ id: "d1", text: "не помню", created_at: "2026-12-14T08:10:00Z" }),
                                  message({ id: "d2", author_label: "Олег", role: "designer", mine: false, text: "Посмотрите на фото", created_at: "2026-12-14T08:20:00Z" })] });
const last = thread({ id: "e", created_at: "2026-12-14T08:02:00Z", question: question({ text: "Тумба в санузле?", kind: "choice" }) });
const pin = note({ id: "n", created_at: "2026-12-12T18:00:00Z", state: "applied", waiting_for: null,
                   messages: [noteMessage({ id: "n1", text: "Вторая розетка у кровати", created_at: "2026-12-12T18:00:00Z" })] });
const items = feedItems([resolved, old, follow, sent, asked, last], [pin]);

describe("слово состояния для заказчика", () => {
  it("открытый тред ждёт заказчика или ушёл студии, остальные — как есть", () => {
    expect(feedWord({ state: "open", waiting_for_you: true })).toBe("waitingYou");
    expect(feedWord({ state: "open", waiting_for_you: false })).toBe("sent");
    for (const s of ["checking", "applied", "resolved", "superseded", "closed"] as const) expect(feedWord({ state: s, waiting_for_you: false })).toBe(s);
  });
});

describe("очередь вопросов", () => {
  it("ждущие заказчика — старые первыми, «спрошу позже» — в конец в своём порядке", () => {
    expect(queueOf(items).map((x) => x.thread.id)).toEqual(["b", "d", "e"]);
    expect(queueOf(items, ["b", "x"]).map((x) => x.thread.id)).toEqual(["d", "e", "b"]);
  });
  it("цитата продолжения — принятый ответ прошлого треда, иначе цитата сервера", () => {
    expect(items.find((x) => x.thread.id === "b")?.quote).toBe("как в ванной");
    expect(quoteOf(follow, new Map())).toBe("из сервера");
  });
});

describe("диалог", () => {
  const status = (lines: Line[], id: string) => { const l = lines.find((x) => x.id === id); return l?.kind === "client" ? l.status : undefined; };

  it("до начала: история по времени последнего движения, приветствие с числом вопросов, будущих вопросов нет", () => {
    const d = dialog(items);
    expect(d.stage).toBe("greet");
    expect(d.current).toBeNull();
    expect(ids(d.lines)).toEqual(["a:ask", "a1", "r:ask", "r1", "n:note", "c:ask", "c1", "c1:ack", "greet"]);
    expect(said(d.lines).at(-1)).toBe("greet:3");
    // The status — under the latest answer of each thread; one thanks — after the newest answer with the studio
    expect(status(d.lines, "a1")).toBe("superseded");
    expect(status(d.lines, "r1")).toBe("resolved");
    expect(status(d.lines, "n:note")).toBe("applied");
    expect(status(d.lines, "c1")).toBe("sent");
    expect(d.lines.some((l) => l.id.startsWith("b:") || l.id.startsWith("d:") || l.id.startsWith("e:"))).toBe(false);
    // Shown by default: the greeting and RECENT lines before it
    expect(d.from).toBe(9 - 1 - RECENT);
  });

  it("начато: «Начнём», один текущий вопрос — продолжение с цитатой, прогресс", () => {
    const d = dialog(items, { started: "yes" });
    expect(d.stage).toBe("asking");
    expect(d.current?.thread.id).toBe("b");
    expect(ids(d.lines).slice(-3)).toEqual(["greet", "start", "b:ask"]);
    expect(d.lines.at(-1)).toMatchObject({ say: { key: "askAgain", params: { quote: "как в ванной", text: "Как ставим?" } }, now: 2200, ask: true });
    expect(d.progress).toEqual({ n: 1, total: 3 });
    expect(d.from).toBe(d.lines.length - 1 - RECENT);
  });

  it("слова студии пересказывает ассистент; у текущего треда — без статуса", () => {
    const d = dialog(items, { started: "yes", later: ["b"] });
    expect(d.current?.thread.id).toBe("d");
    expect(ids(d.lines).slice(-4)).toEqual(["start", "d:ask", "d1", "d2"]);
    expect(d.lines.at(-1)).toMatchObject({ kind: "assistant", say: { key: "relay", params: { text: "Посмотрите на фото" } } });
    expect(status(d.lines, "d1")).toBeUndefined();
  });

  it("ответы этой сессии идут после «Начнём» в своём порядке, «спасибо» — только после последнего, затем следующий вопрос", () => {
    const answered = { ...asked, waiting_for: "studio" as const, waiting_for_you: false,
                       messages: [...asked.messages, message({ id: "d3", text: "2100 мм", created_at: "2026-12-14T10:00:00Z" })] };
    const d = dialog(feedItems([resolved, old, follow, sent, answered, last], [pin]), { started: "yes", later: ["b"], answered: ["d"] });
    expect(ids(d.lines).slice(ids(d.lines).indexOf("start"))).toEqual(["start", "d:ask", "d1", "d2", "d3", "d3:ack", "e:ask"]);
    expect(ids(d.lines)).not.toContain("c1:ack");
    expect(status(d.lines, "d3")).toBe("sent");
    expect(status(d.lines, "d1")).toBeUndefined();
    expect(d.progress).toEqual({ n: 2, total: 3 });
  });

  it("всё отвечено — «напишу, когда студия ответит»; ничего не было — «вопросов пока нет»", () => {
    expect(dialog(feedItems([resolved])).lines.at(-1)).toMatchObject({ id: "done", say: { key: "done" } });
    expect(dialog([]).lines).toEqual([{ id: "done", kind: "assistant", say: { key: "none" } }]);
    expect(dialog([]).from).toBe(0);
  });

  it("«Позже»: приветствие и обещание подождать, вопроса нет", () => {
    const d = dialog(items, { started: "later" });
    expect(d.stage).toBe("later");
    expect(ids(d.lines).slice(-2)).toEqual(["greet", "later"]);
  });

  it("строится заново из тех же тредов одинаково", () => {
    expect(dialog(feedItems([resolved, old, follow, sent, asked, last], [pin]), { started: "yes" })).toEqual(dialog(items, { started: "yes" }));
  });

  it("длинный тред: «показать раньше», прочитанный целиком — без неё", () => {
    const long = { ...sent, messages_count: 5 };
    expect(dialog(feedItems([long])).lines.map((l) => l.kind)).toContain("earlier");
    expect(dialog(feedItems([long]), {}, { c: sent.messages }).lines.map((l) => l.kind)).not.toContain("earlier");
  });
});

describe("история заказчика", () => {
  // Closed by the studio with no word of the client; answered by the studio's form; with a client's word
  const stale = thread({ id: "s1", state: "closed", waiting_for: null, waiting_for_you: false, created_at: "2026-12-09T09:00:00Z",
                         closed_at: "2026-12-11T09:00:00Z", messages_count: 0, messages: [] });
  const byForm = thread({ id: "s2", state: "resolved", waiting_for: null, waiting_for_you: false, created_at: "2026-12-09T09:00:00Z",
                          closed_at: "2026-12-11T09:00:00Z", messages_count: 1,
                          messages: [message({ id: "s21", author_label: "Олег", role: "designer", mine: false, text: "1800 мм" })] });
  const byCode = thread({ id: "s3", state: "resolved", waiting_for: null, waiting_for_you: false, created_at: "2026-12-09T09:00:00Z",
                          closed_at: "2026-12-11T09:00:00Z", messages_count: 1,
                          messages: [message({ id: "s31", role: "client_code", mine: false, text: "2700" })] });
  const unread = thread({ ...stale, id: "s4", messages_count: 4 });

  it("вопрос, в котором заказчик не сказал ни слова, в историю не идёт; ждущие и общие — как были", () => {
    const d = dialog(feedItems([stale, byForm, byCode, unread, ...[resolved, old, follow, sent, asked, last]], [pin]));
    const threads = new Set(d.lines.flatMap((l) => ("thread" in l && l.thread ? [l.thread] : [])));
    expect(threads.has("s1")).toBe(false);
    expect(threads.has("s2")).toBe(false);
    expect(threads.has("s3")).toBe(true);   // another client's word (a code) counts
    expect(threads.has("s4")).toBe(true);   // not all messages read: cannot tell, kept
    expect(d.queue.map((x) => x.thread.id)).toEqual(["b", "d", "e"]);
  });

  it("начинается со стартового чата: строки ассистента и заказчика, пустые — мимо; нет его — ничего", () => {
    const setup = [
      { who: "assistant" as const, text: "Сколько фаз?", at: "2026-12-01T10:00:00Z" },
      { who: "client" as const, text: "Три фазы", at: "2026-12-01T10:00:00Z" },
      { who: "client" as const, text: " " },
    ];
    expect(setupLines(setup)).toEqual([
      { id: "setup:0", kind: "assistant", say: { key: "ask", text: "Сколько фаз?" }, at: "2026-12-01T10:00:00Z" },
      { id: "setup:1", kind: "client", text: "Три фазы", at: "2026-12-01T10:00:00Z" },
    ]);
    const d = dialog(items, {}, {}, setup);
    expect(ids(d.lines).slice(0, 3)).toEqual(["setup:0", "setup:1", "a:ask"]);
    expect(sayText((d.lines[0] as Extract<Line, { kind: "assistant" }>).say)).toBe("Сколько фаз?");
    expect(ids(dialog(items, {}, {}, null).lines)).toEqual(ids(dialog(items).lines));
  });

  it("заказчик сказал своё — тред его; только студия — нет", () => {
    expect(clientSpoke(stale, [])).toBe(false);
    expect(clientSpoke(byForm, byForm.messages)).toBe(false);
    expect(clientSpoke(resolved, resolved.messages)).toBe(true);
  });
});

describe("слова ассистента", () => {
  const before = i18n.language;
  beforeAll(async () => { await i18n.changeLanguage("ru"); });
  afterAll(async () => { await i18n.changeLanguage(before); });
  it("шаблон с числом и временем; свой текст (будущий шаг ИИ) — вместо шаблона", () => {
    expect(sayText({ key: "greet", params: { count: 4 } })).toBe("По вашему проекту у студии 4 вопроса, это пара минут. Начнём?");
    expect(sayText({ key: "greet", params: { count: 1 } })).toBe("По вашему проекту у студии 1 вопрос, это меньше минуты. Начнём?");
    expect(sayText({ key: "greet", params: { count: 9 } })).toBe("По вашему проекту у студии 9 вопросов, это минут пять. Начнём?");
    expect(sayText({ key: "ack" })).toBe("Спасибо!");
    expect(sayText({ key: "ack", text: "Понял так: 1800 мм." })).toBe("Понял так: 1800 мм.");
  });
});

describe("общие сообщения студии", () => {
  const general = thread({
    id: "g", kind: "general", question: null, audience: "client", created_at: "2026-12-12T19:00:00Z", messages_count: 2,
    messages: [message({ id: "g1", text: "Можно перенести розетку?", created_at: "2026-12-12T19:00:00Z" }),
               message({ id: "g2", mine: false, role: "designer", text: "Можно, на 300", created_at: "2026-12-14T08:30:00Z" })],
  });
  const all = feedItems([resolved, sent, general, last], [pin]);

  it("сообщение за сообщением по времени; ответ студии, ждущий заказчика, — последней строкой истории; в очередь не идёт", () => {
    const d = dialog(all);
    expect(queueOf(all).map((x) => x.thread.id)).toEqual(["e"]);
    expect(ids(d.lines)).toEqual(["r:ask", "r1", "n:note", "g1", "c:ask", "c1", "c1:ack", "g2", "greet"]);
    expect(d.lines.find((l) => l.id === "g2")).toMatchObject({ kind: "assistant", say: { key: "relayGeneral", params: { text: "Можно, на 300" } } });
    // Nothing to ask: the studio's reply is the newest line, no "all answered" after it
    expect(ids(dialog(feedItems([general])).lines)).toEqual(["g1", "g2"]);
  });

  it("ушло студии: статус и «спасибо» после последнего сообщения", () => {
    const out = { ...general, waiting_for: "studio" as const, waiting_for_you: false, messages_count: 3,
                  messages: [...general.messages, message({ id: "g3", text: "Да, переносите", created_at: "2026-12-14T09:00:00Z" })] };
    const d = dialog(feedItems([out]));
    expect(ids(d.lines)).toEqual(["g1", "g2", "g3", "g3:ack", "done"]);
    expect(d.lines.find((l) => l.id === "g3")).toMatchObject({ status: "sent" });
  });

  it("написанное после ответов этой сессии идёт после них", () => {
    const answered = { ...last, waiting_for: "studio" as const, waiting_for_you: false,
                       messages: [message({ id: "e1", text: "На полу", created_at: "2026-12-14T09:00:00Z" })] };
    const later = { ...general, waiting_for: "studio" as const, waiting_for_you: false, messages_count: 3,
                    messages: [...general.messages, message({ id: "g3", text: "Ещё вопрос", created_at: "2026-12-14T10:00:00Z" })] };
    const d = dialog(feedItems([answered, later]), { started: "yes", answered: ["e"] });
    expect(ids(d.lines)).toEqual(["g1", "g2", "greet", "start", "e:ask", "e1", "g3", "g3:ack", "done"]);
  });
});

describe("что строка показывает на листе", () => {
  const stages = ["plan", "electrical"];
  const general = thread({ id: "g", kind: "general", question: null });
  it("заметка — свой пин; вопрос — объект цели на листе этапа; без цели — ничего", () => {
    expect(linkOf({ thread: pin, note: pin, quote: null }, stages)).toEqual({ kind: "note", note: pin, key: "point:p1" });
    const t = thread({ question: question({ target: "points.living_socket_14.height" }) });
    expect(linkOf({ thread: t, note: null, quote: null }, stages)).toEqual({ kind: "question", stage: "electrical", key: "point:living_socket_14" });
    expect(linkOf({ thread: thread(), note: null, quote: null }, stages)).toBeNull();
    expect(linkOf({ thread: thread({ question: question({ stage: "plumbing", target: "points.x.h" }) }), note: null, quote: null }, stages)).toBeNull();
  });
  it("элемент вопроса (question.object) — вместо цели; нет его на чертеже страницы — ссылки нет", () => {
    const t = thread({ question: question({ object: "wall:living.w3", target: "points.x.height" }) });
    const item = { thread: t, note: null, quote: null };
    expect(linkOf(item, stages)).toEqual({ kind: "question", stage: "electrical", key: "wall:living.w3" });
    expect(linkOf(item, stages, (k) => k === "wall:living.w3")).toEqual({ kind: "question", stage: "electrical", key: "wall:living.w3" });
    expect(linkOf(item, stages, () => false)).toBeNull();
    expect(linkOf({ ...item, thread: general }, stages)).toBeNull();
  });
});

describe("ответ ассистента об объектах чертежа", () => {
  const answer = (meta: ThreadMessage["meta"]) => message({ id: "a1", author: "analyzer", mine: false, role: "", text: "Линия идёт по потолку",
                                                            created_at: "2026-12-14T08:31:00Z", meta: { assistant: "answered", ...meta } });
  const general = (m: ThreadMessage) => thread({
    id: "g", kind: "general", question: null, waiting_for: "studio", waiting_for_you: false, messages_count: 2,
    messages: [message({ id: "g1", text: "Почему так?", created_at: "2026-12-14T08:30:00Z" }), m],
  });
  const lineOf = (m: ThreadMessage) => dialog(feedItems([general(m)])).lines.find((l) => l.id === "a1");

  it("refs ответа — на строке ассистента; пустые refs — строки без них", () => {
    expect(lineOf(answer({ topic: "drawing", refs: ["wire:w1", "box:b1", "wire:w1"] }))).toMatchObject({ kind: "assistant", own: true, refs: ["wire:w1", "box:b1"] });
    expect(lineOf(answer({ topic: "mounting", refs: [] }))).not.toHaveProperty("refs");
  });

  it("ответ кодом без refs — объект, о котором спросили; у модели и у «передал студии» — нет", () => {
    expect(refsOf(answer({ by: "code", about: "point:s1" }))).toEqual(["point:s1"]);
    expect(refsOf(answer({ refs: [], about: "point:s1" }))).toEqual([]);
    expect(refsOf(answer({ assistant: "forwarded", about: "point:s1" }))).toEqual([]);
  });

  it("ссылка: только объекты на чертеже, лист — первого", () => {
    const stageOf = (k: string) => (k.startsWith("wire:") || k.startsWith("box:") ? "wiring" : k.startsWith("point:") ? "electrical" : null);
    const present = (k: string) => k !== "box:gone";
    expect(refsLink(["point:s1", "box:gone", "wire:w1", "room:x"], stageOf, present)).toEqual({ kind: "objects", stage: "electrical", key: "point:s1", also: ["wire:w1"] });
    expect(refsLink(["box:gone"], stageOf, present)).toBeNull();
    expect(refsLink([], stageOf, present)).toBeNull();
    expect(refsLink(["point:s1"], undefined, present)).toBeNull();
  });
});

describe("вопрос студии, который предлагает ассистент", () => {
  const reply = (id: string, forward: ThreadMessage["meta"]["forward"], at = "2026-12-14T08:31:00Z") =>
    message({ id, author: "analyzer", mine: false, role: "", text: "Сроки решает студия.", created_at: at,
              meta: { assistant: "answered", topic: "other", ...(forward ? { forward } : {}) } });
  const client = (id: string, at: string, meta: ThreadMessage["meta"] = {}) => message({ id, text: "Когда начнёте?", created_at: at, meta });
  const general = (messages: ThreadMessage[], over: Partial<Thread> = {}) => thread({
    id: "g", kind: "general", question: null, waiting_for: null, waiting_for_you: false, messages_count: messages.length, messages, ...over,
  });

  it("состояние: открыт, отправлен (отметкой или сообщением заказчика), отклонён; без текста — предложения нет", () => {
    expect(forwardOf(reply("a", { text: " Когда начнёте? " }))).toEqual({ text: "Когда начнёте?", state: "open" });
    expect(forwardOf(reply("a", { text: "?", status: "sent" }))).toEqual({ text: "?", state: "sent" });
    expect(forwardOf(reply("a", { text: "?", status: "dismissed" }))).toEqual({ text: "?", state: "dismissed" });
    expect(forwardOf(reply("a", { text: "?" }), [client("c", "2026-12-14T09:00:00Z", { forwarded_from: "a" })])).toMatchObject({ state: "sent" });
    expect(forwardOf(reply("a", { text: "  " }))).toBeNull();
    expect(forwardOf(reply("a", undefined))).toBeNull();
    expect(forwardOf(message({ meta: { forward: { text: "?" } } }))).toBeNull();  // only the assistant proposes
  });

  it("действует только последнее открытое предложение, пока тред открыт и ассистент не отвечает", () => {
    const msgs = [client("c1", "2026-12-14T08:00:00Z"), reply("a1", { text: "Сколько стоит?" }, "2026-12-14T08:01:00Z"),
                  client("c2", "2026-12-14T08:30:00Z"), reply("a2", { text: "Когда начнёте?" })];
    expect(openForward(general(msgs), msgs)).toBe("a2");
    expect(openForward(general(msgs, { assistant: { thinking: true } }), msgs)).toBeNull();
    expect(openForward(general(msgs, { state: "closed" }), msgs)).toBeNull();
    const done = [...msgs.slice(0, 3), reply("a2", { text: "Когда начнёте?", status: "dismissed" })];
    expect(openForward(general(done), done)).toBeNull();  // the latest is dismissed: the older one is not revived
    const lines = dialog(feedItems([general(msgs)])).lines;
    expect(lines.find((l) => l.id === "a1")).toMatchObject({ kind: "assistant", own: true, forward: { text: "Сколько стоит?", state: "open", live: false } });
    expect(lines.find((l) => l.id === "a2")).toMatchObject({ forward: { text: "Когда начнёте?", state: "open", live: true } });
  });

  it("обычная реплика — пузырь ассистента без предложения; после «Отправить» — сообщение заказчика без «спасибо»", () => {
    const chat = [client("c1", "2026-12-14T08:00:00Z"), reply("a1", undefined)];
    expect(dialog(feedItems([general(chat)])).lines.find((l) => l.id === "a1")).toMatchObject({ kind: "assistant", own: true, say: { text: "Сроки решает студия." } });
    expect(dialog(feedItems([general(chat)])).lines.find((l) => l.id === "a1")).not.toHaveProperty("forward");
    const sent = [client("c1", "2026-12-14T08:00:00Z"), reply("a1", { text: "Когда начнёте?", status: "sent" }),
                  client("c2", "2026-12-14T09:00:00Z", { forwarded_from: "a1" })];
    const d = dialog(feedItems([general(sent, { waiting_for: "studio" })]));
    expect(ids(d.lines)).toEqual(["c1", "a1", "c2", "done"]);
    expect(d.lines.find((l) => l.id === "c2")).toMatchObject({ kind: "client", forwarded: true, status: "sent" });
  });

  it("открытое предложение не прячется за «Показать раньше»", () => {
    const many = Array.from({ length: RECENT + 4 }, (_, i) => client(`c${i}`, `2026-12-14T08:${String(10 + i).padStart(2, "0")}:00Z`));
    const msgs = [client("c", "2026-12-14T08:00:00Z"), reply("a1", { text: "?" }, "2026-12-14T08:01:00Z"), ...many];
    const d = dialog(feedItems([general(msgs)]));
    expect(d.from).toBeLessThanOrEqual(d.lines.findIndex((l) => l.id === "a1"));
  });
});

it("текст быстрого ответа", () => {
  expect(valueText(1800, "мм")).toBe("1800 мм");
  expect(valueText(2200.0, null)).toBe("2200");
  expect(optionText("wall", { wall: "Подвесная" })).toBe("Подвесная");
  expect(optionText("floor", {})).toBe("floor");
});
