import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { QuestionsMemory } from "@/shared/questions";
import { view } from "@/shared/store";
import { project } from "@/shared/testData";
import { ThreadError, type ThreadsApi } from "@/shared/threads";
import type { Project } from "@/shared/types";
import { ask, thread } from "@/widgets/Threads/mock";
import { ClientFeed } from "./index";
import {
  ANSWERED, answeredThread, CHAT, chatThread, CLIENT_GENERAL, CLIENT_NOTES, CLIENT_THREADS, clientThreadsApi, forwardThread, PROPOSED, requestThread, TALK,
  thinkingThread, UNDERSTOOD,
} from "./mock";

const CLIENT = project({ id: "p1", work: true, can: { choose_variant: true, answer: true, review: false, note: true } });

type Props = Parameters<typeof ClientFeed>[0];

function Host(props: Props) {
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  return <ClientFeed {...props} drafts={drafts} onDraft={(k, v) => setDrafts((d) => ({ ...d, [k]: v }))} />;
}

function setup(over: Partial<Props> = {}, p: Project = CLIENT) {
  const api = over.api ?? clientThreadsApi(CLIENT_THREADS, { delay: 0 });
  const props: Props = {
    project: p, notes: CLIENT_NOTES, titleOf: () => "Розетка у кровати", stages: ["plan", "electrical"],
    onShowQuestion: vi.fn(), onShowNote: vi.fn(), onNotesChanged: vi.fn(), drafts: {}, onDraft: vi.fn(),
    memory: { current: { drafts: {} } as QuestionsMemory }, onUnavailable: vi.fn(), onSettled: vi.fn(), ...over, api,
  };
  return { ...props, ...render(<Host {...props} />) };
}

const GREET = "По вашему проекту у студии 2 вопроса, это меньше минуты. Начнём?";
const HEIGHT = /на какой высоте от пола розетка/;
const SINK = /Тумба под умывальник/;

describe("ClientFeed", () => {
  afterEach(() => view.set({ hover: null, lit: null, pinned: null }));

  it("opens with the recent lines and a greeting; older ones behind «Показать раньше»; the questions to come are not shown", async () => {
    const user = userEvent.setup();
    setup();
    expect(await screen.findByText(GREET)).toBeInTheDocument();
    // Recent: the window sill answer and its status, the note, the answer sent to the studio (no status), one thanks
    expect(screen.getByText("850 мм")).toBeInTheDocument();
    expect(screen.getByText(/^учтено в чертеже/)).toBeInTheDocument();
    expect(screen.getByText("Нужна вторая розетка у кровати слева, как справа.")).toBeInTheDocument();
    expect(screen.getByText(/^появится после перерисовки/)).toBeInTheDocument();
    expect(screen.queryByText(/^передано студии/)).toBeNull();  // only under «Да» to a request
    expect(screen.getAllByText("Спасибо!")).toHaveLength(1);
    // Older: behind one button
    expect(screen.queryByText(/Вы ответили: «как в ванной»/)).toBeNull();
    await user.click(screen.getByRole("button", { name: "Показать раньше" }));
    expect(screen.getByText(/Вы ответили: «как в ванной» — этого не хватило/)).toBeInTheDocument();
    expect(screen.getByText(/^нужно уточнить/)).toBeInTheDocument();
    expect(screen.getByText(/^студия проверяет/)).toBeInTheDocument();
    // Not yet asked; no tags or ids anywhere
    expect(screen.queryByText(HEIGHT)).toBeNull();
    expect(screen.queryByText(SINK)).toBeNull();
    expect(screen.queryByText("важно")).toBeNull();
    expect(screen.getByRole("button", { name: "Начать" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Позже" })).toBeInTheDocument();
    // No current question: the input writes to the studio without a question
    expect(screen.getByRole("textbox", { name: "Сообщение студии" })).toBeInTheDocument();
  });

  it("asks one question at a time; the input is the number, chips answer in one tap", async () => {
    const api = clientThreadsApi(CLIENT_THREADS, { delay: 0 });
    const send = vi.spyOn(api, "send");
    const user = userEvent.setup();
    setup({ api });
    await user.click(await screen.findByRole("button", { name: "Начать" }));
    expect(screen.getByText("Начнём")).toBeInTheDocument();
    expect(screen.getByText(HEIGHT)).toBeInTheDocument();
    expect(screen.getByText("В чертеже сейчас: 2200 мм")).toBeInTheDocument();
    expect(screen.getByText("1 из 2")).toBeInTheDocument();
    expect(screen.queryByText(SINK)).toBeNull();
    expect(screen.getByRole("button", { name: "Оставить 2200 мм" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Спрошу позже" })).toBeInTheDocument();

    await user.type(screen.getByRole("textbox", { name: "Ваш ответ, мм" }), "1 800");
    await user.click(screen.getByRole("button", { name: "Отправить" }));
    expect(send).toHaveBeenCalledWith("p1", "c5", "1800 мм");
    expect(await screen.findByText(SINK)).toBeInTheDocument();
    expect(screen.getByText("1800 мм")).toBeInTheDocument();
    expect(screen.getByText("2 из 2")).toBeInTheDocument();
    // The studio's words on the current thread are relayed by the assistant
    expect(screen.getByText("Уточню: Если не знаете модель — выберите, как вам удобнее мыть пол.")).toBeInTheDocument();
    // A choice question: the input is text again
    expect(screen.getByRole("textbox", { name: "Ваш ответ" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Подвесная" }));
    expect(send).toHaveBeenLastCalledWith("p1", "c6", "Подвесная");
    expect(await screen.findByText("Все вопросы отвечены. Напишу, когда студия ответит.")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Сообщение студии" })).toBeInTheDocument();
  });

  it("words in the number input go as they are", async () => {
    const api = clientThreadsApi(CLIENT_THREADS, { delay: 0 });
    const send = vi.spyOn(api, "send");
    const user = userEvent.setup();
    setup({ api });
    await user.click(await screen.findByRole("button", { name: "Начать" }));
    await user.type(screen.getByRole("textbox", { name: "Ваш ответ, мм" }), "как у соседей{Enter}");
    expect(send).toHaveBeenCalledWith("p1", "c5", "как у соседей");
  });

  it("«Спрошу позже» puts the question at the end; Enter sends the answer to the current question", async () => {
    const api = clientThreadsApi(CLIENT_THREADS, { delay: 0 });
    const send = vi.spyOn(api, "send");
    const user = userEvent.setup();
    setup({ api });
    await user.click(await screen.findByRole("button", { name: "Начать" }));
    await user.click(screen.getByRole("button", { name: "Спрошу позже" }));
    expect(screen.getByText(SINK)).toBeInTheDocument();
    expect(screen.queryByText(HEIGHT)).toBeNull();
    await user.type(screen.getByRole("textbox", { name: "Ваш ответ" }), "Подвесная, как в проекте дизайнера{Enter}");
    expect(send).toHaveBeenCalledWith("p1", "c6", "Подвесная, как в проекте дизайнера");
    expect(await screen.findByText(HEIGHT)).toBeInTheDocument();
  });

  it("«Позже»: the assistant waits, «Начать» stays", async () => {
    const user = userEvent.setup();
    setup();
    await user.click(await screen.findByRole("button", { name: "Позже" }));
    expect(screen.getByText("Хорошо, вопросы подождут. Нажмите «Начать», когда будет удобно.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Позже" })).toBeNull();
    expect(screen.getByRole("button", { name: "Начать" })).toBeInTheDocument();
  });

  it("the session outlives the panel: reopened, the dialog goes on where it was", async () => {
    const user = userEvent.setup();
    const memory = { current: { drafts: {} } as QuestionsMemory };
    const { unmount } = setup({ memory });
    await user.click(await screen.findByRole("button", { name: "Начать" }));
    unmount();
    setup({ memory });
    expect(await screen.findByText(HEIGHT)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Начать" })).toBeNull();
  });

  it("the assistant «types» before its next line", async () => {
    const user = userEvent.setup();
    setup({ typingMs: 50 });
    await user.click(await screen.findByRole("button", { name: "Начать" }));
    expect(screen.getByRole("status", { name: "Ассистент печатает…" })).toBeInTheDocument();
    expect(screen.queryByText(HEIGHT)).toBeNull();
    expect(await screen.findByText(HEIGHT)).toBeInTheDocument();
    expect(screen.queryByRole("status", { name: "Ассистент печатает…" })).toBeNull();
  });

  it("linked lines show their element: a note — its pin; the asked question — the object of its target; hover lights it", async () => {
    const linked = thread({ id: "x", created_at: "2026-12-01T08:00:00Z", waiting_for: "client",
                            question: ask({ id: "q9", kind: "value", unit: "mm", stage: "electrical", target: "points.living_socket_14.height", text: "Высота розетки?" }) });
    const user = userEvent.setup();
    const { onShowNote, onShowQuestion } = setup({ api: clientThreadsApi([...CLIENT_THREADS, linked], { delay: 0 }) });
    // The note's bubble has the link inside
    await user.click(await screen.findByRole("button", { name: "Показать на чертеже" }));
    expect(onShowNote).toHaveBeenCalledWith(CLIENT_NOTES[0]);
    await user.click(screen.getByRole("button", { name: "Начать" }));
    // The oldest waiting is the linked one: asked — shown on the sheet; hovering its bubble lights it
    expect(onShowQuestion).toHaveBeenCalledWith({ stage: "electrical", key: "point:living_socket_14" });
    await user.hover(screen.getByText("Высота розетки?"));
    expect(view.get().hover).toBe("point:living_socket_14");
  });

  it("no current question: a message to the studio, the reply relayed; a refusal says why", async () => {
    const api = clientThreadsApi([...CLIENT_THREADS.filter((d) => !d.waiting_for_you), ...CLIENT_GENERAL], { delay: 0 });
    const general = vi.spyOn(api, "general");
    const user = userEvent.setup();
    setup({ api });
    expect(await screen.findByText("Можно ли перенести розетку в спальне ближе к окну?")).toBeInTheDocument();
    expect(screen.getByText("Студия ответила: «Можно, на 300 мм. Подтвердите — и поправим.»")).toBeInTheDocument();
    // The studio's reply waits for the client: it is the newest line, no "all answered" after it
    expect(screen.queryByText("Все вопросы отвечены. Напишу, когда студия ответит.")).toBeNull();
    await user.type(screen.getByRole("textbox", { name: "Сообщение студии" }), "Да, переносите");
    await user.click(screen.getByRole("button", { name: "Отправить" }));
    expect(general).toHaveBeenCalledWith("p1", "Да, переносите");
    expect(await screen.findByText("Да, переносите")).toBeInTheDocument();
    expect(screen.getByText("Спасибо!")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Сообщение студии" })).toHaveValue("");
    // The general thread is checked: the server refuses, its words are shown
    general.mockRejectedValueOnce(new ThreadError(409, "ваше сообщение студии на проверке: дождитесь её"));
    await user.type(screen.getByRole("textbox", { name: "Сообщение студии" }), "И ещё одно");
    await user.click(screen.getByRole("button", { name: "Отправить" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("ваше сообщение студии на проверке: дождитесь её");
  });

  it("the object selected on the drawing goes with a message to the assistant; × drops it; none while a question is asked", async () => {
    const base = clientThreadsApi([...CLIENT_THREADS.filter((d) => !d.waiting_for_you), ...CLIENT_GENERAL], { delay: 0 });
    const api: ThreadsApi = { ...base, list: async (key, kind) => ({ ...(await base.list(key, kind)), assistant: { on: true } }) };
    const general = vi.spyOn(api, "general");
    const user = userEvent.setup();
    view.set({ pinned: "point:bed_s1" });
    setup({ api, titleOf: (key) => (key === "point:bed_s1" ? "Розетка у кровати" : key) });
    expect(await screen.findByText("Вопрос о: Розетка у кровати")).toBeInTheDocument();
    await user.type(screen.getByRole("textbox", { name: "Сообщение студии" }), "Какая высота?");
    await user.click(screen.getByRole("button", { name: "Отправить" }));
    expect(general).toHaveBeenLastCalledWith("p1", "Какая высота?", "point:bed_s1");
    // No card title: the chip names no key
    act(() => view.set({ pinned: "lane:w3@kitchen" }));
    expect(await screen.findByText("Вопрос о выбранном на чертеже")).toBeInTheDocument();
    // × drops the object: the message goes without it, until another one is selected
    await user.click(screen.getByRole("button", { name: "Не привязывать вопрос к объекту" }));
    expect(screen.queryByText("Вопрос о выбранном на чертеже")).toBeNull();
    await user.type(screen.getByRole("textbox", { name: "Сообщение студии" }), "Почему так?");
    await user.click(screen.getByRole("button", { name: "Отправить" }));
    await waitFor(() => expect(general).toHaveBeenLastCalledWith("p1", "Почему так?"));
    act(() => view.set({ pinned: "point:bed_s1" }));
    expect(await screen.findByText("Вопрос о: Розетка у кровати")).toBeInTheDocument();
    // Nothing selected — no chip
    act(() => view.set({ pinned: null }));
    expect(screen.queryByText(/^Вопрос о/)).toBeNull();
  });

  it("«Спросить ассистента»: the object goes with the message even while a question is asked; the input gets the focus", async () => {
    const base = clientThreadsApi(CLIENT_THREADS, { delay: 0 });
    const api: ThreadsApi = { ...base, list: async (key, kind) => ({ ...(await base.list(key, kind)), assistant: { on: true } }) };
    const general = vi.spyOn(api, "general");
    const user = userEvent.setup();
    view.set({ pinned: "point:bed_s1" });
    const memory = { current: { drafts: {}, dialog: { started: "yes" } } as QuestionsMemory };
    const { onShowQuestion } = setup({ api, memory, ask: { key: "point:bed_s1", n: 1 }, titleOf: (key) => (key === "point:bed_s1" ? "Розетка у кровати" : key) });
    expect(await screen.findByText("Вопрос о: Розетка у кровати")).toBeInTheDocument();
    // The question being asked steps aside, the drawing stays on the object
    const input = screen.getByRole("textbox", { name: "Сообщение студии" });
    await waitFor(() => expect(input).toHaveFocus());
    expect(screen.getByRole("button", { name: "Вернуться к вопросу" })).toBeInTheDocument();
    expect(onShowQuestion).not.toHaveBeenCalled();
    // Unpinned (the hint closed, a sheet opened): the object stays the subject
    act(() => view.set({ pinned: null }));
    expect(screen.getByText("Вопрос о: Розетка у кровати")).toBeInTheDocument();
    await user.type(input, "Что это?");
    await user.click(screen.getByRole("button", { name: "Отправить" }));
    await waitFor(() => expect(general).toHaveBeenLastCalledWith("p1", "Что это?", "point:bed_s1"));
    // Sent: back to the question being asked
    expect(await screen.findByText(HEIGHT)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Вернуться к вопросу" })).toBeNull();
  });

  it("«Спросить ассистента»: another object pinned afterwards is the subject", async () => {
    const base = clientThreadsApi([...CLIENT_THREADS.filter((d) => !d.waiting_for_you), ...CLIENT_GENERAL], { delay: 0 });
    const api: ThreadsApi = { ...base, list: async (key, kind) => ({ ...(await base.list(key, kind)), assistant: { on: true } }) };
    view.set({ pinned: "point:bed_s1" });
    setup({ api, ask: { key: "point:bed_s1", n: 1 }, titleOf: (key) => (key === "point:bed_s1" ? "Розетка у кровати" : key) });
    expect(await screen.findByText("Вопрос о: Розетка у кровати")).toBeInTheDocument();
    act(() => view.set({ pinned: "lane:w3@kitchen" }));
    expect(await screen.findByText("Вопрос о выбранном на чертеже")).toBeInTheDocument();
  });

  it("no assistant, or a question being asked: the selection does not go with the message", async () => {
    view.set({ pinned: "point:bed_s1" });
    const on = setup({ api: clientThreadsApi([...CLIENT_THREADS.filter((d) => !d.waiting_for_you), ...CLIENT_GENERAL], { delay: 0 }) });
    expect(await screen.findByRole("textbox", { name: "Сообщение студии" })).toBeInTheDocument();
    expect(screen.queryByText(/^Вопрос о/)).toBeNull();
    on.unmount();
    const base = clientThreadsApi(CLIENT_THREADS, { delay: 0 });
    const api: ThreadsApi = { ...base, list: async (key, kind) => ({ ...(await base.list(key, kind)), assistant: { on: true } }) };
    const send = vi.spyOn(api, "send");
    const user = userEvent.setup();
    setup({ api });
    await user.click(await screen.findByRole("button", { name: "Начать" }));
    expect(screen.getByText(HEIGHT)).toBeInTheDocument();
    expect(screen.queryByText(/^Вопрос о/)).toBeNull();
    await user.click(screen.getByRole("button", { name: "Оставить 2200 мм" }));
    expect(send).toHaveBeenCalledWith("p1", expect.any(String), "2200 мм");
    expect(send.mock.calls[0]).toHaveLength(3);
  });

  it("the assistant understood a message: «Да» confirms the request", async () => {
    const api = clientThreadsApi([requestThread()], { delay: 0 });
    const confirm = vi.spyOn(api, "confirm");
    const user = userEvent.setup();
    setup({ api, notes: [] });
    expect(await screen.findByText(UNDERSTOOD)).toBeInTheDocument();
    expect(screen.queryByText(/Студия ответила/)).toBeNull();
    expect(screen.queryByText("Спасибо!")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Да" }));
    expect(confirm).toHaveBeenCalledWith("p1", "r1", "rm2");
    expect(await screen.findByText("Да, верно.")).toBeInTheDocument();
    expect(screen.getByText(/^передано студии/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Да" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Исправить" })).toBeNull();
  });

  it("«Исправить» turns the input to the studio's message while a question is being asked", async () => {
    const api = clientThreadsApi([...CLIENT_THREADS, requestThread()], { delay: 0 });
    const general = vi.spyOn(api, "general");
    const send = vi.spyOn(api, "send");
    const user = userEvent.setup();
    setup({ api });
    await user.click(await screen.findByRole("button", { name: "Начать" }));
    expect(screen.getByRole("textbox", { name: "Ваш ответ, мм" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Исправить" }));
    const input = screen.getByRole("textbox", { name: "Что исправить?" });
    expect(input).toHaveFocus();
    await user.click(screen.getByRole("button", { name: "Не исправлять" }));
    expect(screen.getByRole("textbox", { name: "Ваш ответ, мм" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Исправить" }));
    await user.type(screen.getByRole("textbox", { name: "Что исправить?" }), "Три розетки{Enter}");
    expect(general).toHaveBeenCalledWith("p1", "Три розетки");
    expect(send).not.toHaveBeenCalled();
    // The question goes on
    expect(await screen.findByRole("textbox", { name: "Ваш ответ, мм" })).toBeInTheDocument();
  });

  it("the assistant is answering: «печатает», no thanks; a refused «Да» says why and reads the chat again", async () => {
    const off = setup({ api: clientThreadsApi([thinkingThread()], { delay: 0 }), notes: [] });
    expect(await screen.findByRole("status", { name: "Ассистент печатает…" })).toBeInTheDocument();
    expect(screen.queryByText("Спасибо!")).toBeNull();
    expect(screen.queryByText(/Все вопросы отвечены/)).toBeNull();
    off.unmount();
    const api = clientThreadsApi([requestThread()], { delay: 0 });
    vi.spyOn(api, "confirm").mockRejectedValueOnce(new ThreadError(409, "подтвердить можно только последнюю заявку ассистента"));
    const list = vi.spyOn(api, "list");
    const user = userEvent.setup();
    setup({ api, notes: [] });
    await user.click(await screen.findByRole("button", { name: "Да" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("только последнюю заявку");
    await vi.waitFor(() => expect(list).toHaveBeenCalledTimes(4));
  });

  it("a view code (no right note) has no field for the studio", async () => {
    setup({}, { ...CLIENT, can: { choose_variant: false, answer: true, review: false, note: false } });
    await screen.findByText(GREET);
    expect(screen.queryByRole("textbox", { name: "Сообщение студии" })).toBeNull();
  });

  it("a question's element (question.object) is linked only when it is on the drawing of the page", async () => {
    const linked = thread({ id: "x", created_at: "2026-12-01T08:00:00Z", waiting_for: "client",
                            question: ask({ id: "q9", kind: "value", unit: "mm", stage: "electrical", object: "wall:living.w3", text: "Высота розетки?" }) });
    const user = userEvent.setup();
    const off = setup({ api: clientThreadsApi([...CLIENT_THREADS, linked], { delay: 0 }), present: () => false });
    await user.click(await screen.findByRole("button", { name: "Начать" }));
    expect(screen.getByText("Высота розетки?")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Показать на чертеже" })).toHaveLength(1);  // the note's only
    expect(off.onShowQuestion).not.toHaveBeenCalled();
    off.unmount();
    const on = setup({ api: clientThreadsApi([...CLIENT_THREADS, linked], { delay: 0 }), present: (k) => k === "wall:living.w3" });
    await user.click(await screen.findByRole("button", { name: "Начать" }));
    expect(on.onShowQuestion).toHaveBeenCalledWith({ stage: "electrical", key: "wall:living.w3" });
    expect(screen.getAllByRole("button", { name: "Показать на чертеже" })).toHaveLength(2);  // the note's and the question's
  });

  it("an assistant's answer about objects: one link, the first on its sheet, the rest with it; hover lights them all", async () => {
    const stageOf = (k: string) => (k.startsWith("point:") ? "electrical" : "wiring");
    const user = userEvent.setup();
    const { onShowQuestion } = setup({ api: clientThreadsApi([answeredThread()], { delay: 0 }), notes: [], stageOf, present: (k) => k !== "box:box_6" });
    expect(await screen.findByText(ANSWERED)).toBeInTheDocument();
    const link = screen.getByRole("button", { name: "Показать на чертеже" });
    await user.hover(link);
    expect(view.get().lit).toEqual(new Set(["point:k_sock_5", "wire:wire_12"]));
    await user.click(link);
    expect(onShowQuestion).toHaveBeenCalledWith({ stage: "electrical", key: "point:k_sock_5", also: ["wire:wire_12"] });
    await user.unhover(link);
    expect(view.get().lit).toBeNull();
  });

  it("an answer with no refs, or none on the drawing, has no link; a reply by code shows the object asked about", async () => {
    const stageOf = () => "electrical";
    const user = userEvent.setup();
    const none = setup({ api: clientThreadsApi([answeredThread({ topic: "mounting", refs: [] })], { delay: 0 }), notes: [], stageOf, present: () => true });
    expect(await screen.findByText(ANSWERED)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Показать на чертеже" })).toBeNull();
    none.unmount();
    const gone = setup({ api: clientThreadsApi([answeredThread()], { delay: 0 }), notes: [], stageOf, present: () => false });
    expect(await screen.findByText(ANSWERED)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Показать на чертеже" })).toBeNull();
    gone.unmount();
    const code = setup({ api: clientThreadsApi([answeredThread({ by: "code", about: "point:k_sock_5" })], { delay: 0 }), notes: [], stageOf, present: () => true });
    await user.hover(await screen.findByRole("button", { name: "Показать на чертеже" }));
    expect(view.get().hover).toBe("point:k_sock_5");
    await user.click(screen.getByRole("button", { name: "Показать на чертеже" }));
    expect(code.onShowQuestion).toHaveBeenCalledWith({ stage: "electrical", key: "point:k_sock_5", also: [] });
  });

  it("read only: the history, no greeting, no replies", async () => {
    setup({}, { ...CLIENT, can: { choose_variant: false, answer: false, review: false, note: false } });
    expect(await screen.findByText("850 мм")).toBeInTheDocument();
    expect(screen.getByText("Только просмотр.")).toBeInTheDocument();
    expect(screen.queryByText(GREET)).toBeNull();
    expect(screen.queryByRole("button", { name: "Начать" })).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("earlier messages of a long thread are read on request", async () => {
    const api = clientThreadsApi(CLIENT_THREADS, { delay: 0 });
    const get = vi.spyOn(api, "get");
    const user = userEvent.setup();
    setup({ api: { ...api, list: async (k, kind) => { const l = await api.list(k, kind); return { ...l, threads: l.threads.map((x) => (x.id === "c4" ? { ...x, messages_count: 5 } : x)) }; } } });
    await user.click(await screen.findByRole("button", { name: "Показать раньше: 4" }));
    expect(get).toHaveBeenCalledWith("p1", "c4");
    expect(screen.queryByRole("button", { name: "Показать раньше: 4" })).toBeNull();
  });

  it("no threads on this server — back to answers.yaml; another failure — retry", async () => {
    const gone: ThreadsApi = { ...clientThreadsApi([]), list: async () => { throw new ThreadError(404, "нет"); } };
    const { onUnavailable } = setup({ api: gone });
    await vi.waitFor(() => expect(onUnavailable).toHaveBeenCalled());
  });

  it("a server error shows a retry", async () => {
    setup({ api: { ...clientThreadsApi([]), list: async () => { throw new Error("500: Internal Server Error"); } } });
    expect(await screen.findByRole("alert")).toHaveTextContent("500: Internal Server Error");
    expect(screen.getByRole("button", { name: "Повторить" })).toBeInTheDocument();
  });

  const INVITE = /^Напишите, что изменить в проекте/;
  it("invites to write: instead of «вопросов нет», and before the greeting; not a view-only person", async () => {
    const empty = { api: clientThreadsApi([], { delay: 0 }), notes: [] };
    const first = setup(empty);
    expect(await screen.findByText(INVITE)).toBeInTheDocument();
    expect(screen.queryByText(/Вопросов от студии пока нет/)).toBeNull();
    first.unmount();
    const second = setup(empty, project({ ...CLIENT, can: { choose_variant: false, answer: false, review: false, note: false } }));
    expect(await screen.findByText(/Вопросов от студии пока нет/)).toBeInTheDocument();
    expect(screen.queryByText(INVITE)).toBeNull();
    second.unmount();
    setup();
    const invite = await screen.findByText(INVITE);
    expect(invite.compareDocumentPosition(screen.getByText(GREET)) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("the heading is the assistant, on or off; the count goes to the button", async () => {
    const onWaiting = vi.fn();
    const base = clientThreadsApi(CLIENT_THREADS, { delay: 0 });
    const api: ThreadsApi = { ...base, list: async (key, kind) => ({ ...(await base.list(key, kind)), assistant: { on: true } }) };
    const on = setup({ api, onWaiting }, project({ ...CLIENT, side: "client" }));
    expect(await screen.findByText("Ассистент", { selector: "span" })).toBeInTheDocument();
    await waitFor(() => expect(onWaiting).toHaveBeenLastCalledWith(2));  // told by an effect after the draw
    on.unmount();
    setup({}, project({ ...CLIENT, side: "client" }));
    expect(await screen.findByText("Ассистент", { selector: "span" })).toBeInTheDocument();
    expect(screen.queryByText(/Чат со студией/)).toBeNull();
  });

  it("the setup chat is the start of the history: read only, before the questions, the same bubbles", async () => {
    const user = userEvent.setup();
    const setup_talk = [
      { who: "assistant" as const, text: "Сколько фаз на вводе?", at: "2026-12-01T10:00:00Z" },
      { who: "client" as const, text: "Три фазы, 400 В", at: "2026-12-01T10:00:00Z" },
    ];
    const { container } = setup({}, project({ ...CLIENT, side: "client", setup_talk }));
    await user.click(await screen.findByRole("button", { name: "Показать раньше" }));
    const phases = screen.getByText("Сколько фаз на вводе?");
    const answer = screen.getByText("Три фазы, 400 В");
    // First of all, before the oldest question («850 мм»), with a day divider after it
    expect(phases.compareDocumentPosition(answer) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(answer.compareDocumentPosition(screen.getByText("850 мм")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByText("10 декабря")).toBeInTheDocument();
    expect(phases.closest("div")?.querySelector("button")).toBeNull();
    expect(container).toHaveTextContent("Сколько фаз на вводе?");
  });

  it("no setup chat: nothing before the questions", async () => {
    const user = userEvent.setup();
    setup({}, project({ ...CLIENT, side: "client", setup_talk: null }));
    await user.click(await screen.findByRole("button", { name: "Показать раньше" }));
    expect(screen.queryByText("Сколько фаз на вводе?")).toBeNull();
  });

  it("«Написать своё» writes to the studio while a question is asked, then back to the question", async () => {
    const user = userEvent.setup();
    const api = clientThreadsApi(CLIENT_THREADS, { delay: 0 });
    const general = vi.spyOn(api, "general");
    const send = vi.spyOn(api, "send");
    setup({ api });
    await user.click(await screen.findByRole("button", { name: "Начать" }));
    await user.click(screen.getByRole("button", { name: "Написать своё" }));
    await user.click(screen.getByRole("button", { name: "Вернуться к вопросу" }));
    expect(screen.getByRole("textbox", { name: "Ваш ответ, мм" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Написать своё" }));
    const input = screen.getByRole("textbox", { name: "Сообщение студии" });
    expect(input).toHaveFocus();
    await user.type(input, "Добавьте розетку на балконе{Enter}");
    expect(general).toHaveBeenCalledWith("p1", "Добавьте розетку на балконе");
    expect(send).not.toHaveBeenCalled();
    expect(await screen.findByRole("textbox", { name: "Ваш ответ, мм" })).toBeInTheDocument();
  });

  it("the assistant proposes a question for the studio: «Отправить» sends it, the card becomes «Отправлено студии»", async () => {
    const api = clientThreadsApi([forwardThread({ earlier: true })], { delay: 0 });
    const forward = vi.spyOn(api, "forward");
    const user = userEvent.setup();
    setup({ api, notes: [] });
    expect(await screen.findByText(TALK)).toBeInTheDocument();
    expect(screen.queryByText(/Уточню|Передал/)).toBeNull();
    // The older open proposal is only its words; the latest has the buttons
    const cards = screen.getAllByRole("group", { name: "Отправить ли вопрос студии" });
    expect(cards).toHaveLength(2);
    expect(within(cards[0]).queryByRole("button")).toBeNull();
    await user.click(within(cards[1]).getByRole("button", { name: "Отправить" }));
    expect(forward).toHaveBeenCalledWith("p1", "f1", "fm2", undefined);
    expect(await screen.findByText("Отправлено студии")).toBeInTheDocument();
    expect(screen.getByText(PROPOSED)).toBeInTheDocument();  // the client's message with the question
    expect(screen.queryByText("Спасибо!")).toBeNull();
  });

  it("«изменить текст» sends the edited question; «Не надо» takes the card away", async () => {
    const api = clientThreadsApi([forwardThread()], { delay: 0 });
    const forward = vi.spyOn(api, "forward");
    const user = userEvent.setup();
    const first = setup({ api, notes: [] });
    const card = await screen.findByRole("group", { name: "Отправить ли вопрос студии" });
    await user.click(within(card).getByRole("button", { name: "изменить текст" }));
    const field = within(card).getByRole("textbox", { name: "Вопрос студии" });
    await user.clear(field);
    await user.type(field, "Когда начнёте электрику?");
    await user.click(within(card).getByRole("button", { name: "Отправить" }));
    expect(forward).toHaveBeenCalledWith("p1", "f1", "fm2", "Когда начнёте электрику?");
    expect(await screen.findByText("Когда начнёте электрику?")).toBeInTheDocument();
    first.unmount();
    const other = clientThreadsApi([forwardThread()], { delay: 0 });
    const dismiss = vi.spyOn(other, "dismissForward");
    setup({ api: other, notes: [] });
    await user.click(within(await screen.findByRole("group", { name: "Отправить ли вопрос студии" })).getByRole("button", { name: "Не надо" }));
    expect(dismiss).toHaveBeenCalledWith("p1", "f1", "fm2");
    await waitFor(() => expect(screen.queryByRole("group", { name: "Отправить ли вопрос студии" })).toBeNull());
    expect(screen.getByText(TALK)).toBeInTheDocument();
  });

  it("a refused «Отправить» says why and reads the chat again; sent and dismissed proposals come back as they were", async () => {
    const api = clientThreadsApi([forwardThread()], { delay: 0 });
    vi.spyOn(api, "forward").mockRejectedValueOnce(new ThreadError(409, "этот вопрос уже отправлен"));
    const list = vi.spyOn(api, "list");
    const user = userEvent.setup();
    const first = setup({ api, notes: [] });
    await user.click(within(await screen.findByRole("group", { name: "Отправить ли вопрос студии" })).getByRole("button", { name: "Отправить" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("уже отправлен");
    await vi.waitFor(() => expect(list).toHaveBeenCalledTimes(4));
    first.unmount();
    const sent = setup({ api: clientThreadsApi([forwardThread({ status: "sent" })], { delay: 0 }), notes: [] });
    expect(await screen.findByText("Отправлено студии")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Отправить ли вопрос студии" })).toBeNull();
    sent.unmount();
    setup({ api: clientThreadsApi([forwardThread({ status: "dismissed" })], { delay: 0 }), notes: [] });
    expect(await screen.findByText(TALK)).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Отправить ли вопрос студии" })).toBeNull();
    expect(screen.queryByText("Отправлено студии")).toBeNull();
  });

  it("a plain conversational reply is an ordinary bubble: no proposal, no «передал»", async () => {
    setup({ api: clientThreadsApi([chatThread()], { delay: 0 }), notes: [] });
    expect(await screen.findByText(CHAT)).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: /Отправить ли вопрос/ })).toBeNull();
    expect(screen.queryByText(/Уточню|Передал|передано/)).toBeNull();
  });

  it("«Мой ремонт»: a proposal for the specialist", async () => {
    const user = userEvent.setup();
    const { container } = setup({ api: clientThreadsApi([forwardThread()], { delay: 0 }), notes: [] }, project({ ...CLIENT, side: "client", personal: true }));
    const card = await screen.findByRole("group", { name: "Отправить ли вопрос специалисту" });
    expect(within(card).getByText("Отправить специалисту вопрос:")).toBeInTheDocument();
    await user.click(within(card).getByRole("button", { name: "Отправить" }));
    expect(await screen.findByText("Отправлено специалисту")).toBeInTheDocument();
    // The assistant's own words are the model's; none of the interface says the studio
    expect((container.textContent ?? "").replace(TALK, "")).not.toMatch(/студи/i);
  });

  it("a view code (no right note) sees the proposal without buttons", async () => {
    setup({ api: clientThreadsApi([forwardThread()], { delay: 0 }), notes: [] }, { ...CLIENT, can: { choose_variant: false, answer: true, review: false, note: false } });
    const card = await screen.findByRole("group", { name: "Отправить ли вопрос студии" });
    expect(within(card).queryByRole("button")).toBeNull();
  });

  it("«Мой ремонт»: the specialist everywhere, never the studio", async () => {
    const { container } = setup({}, project({ ...CLIENT, side: "client", personal: true }));
    expect(await screen.findByText("Ассистент", { selector: "span" })).toBeInTheDocument();
    expect(screen.getByText(/у специалиста 2 вопроса/)).toBeInTheDocument();
    expect(screen.queryByText(/^передано/)).toBeNull();  // only under «Да» to a request
    expect(screen.getByText(/передам специалисту/)).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Сообщение специалисту" })).toBeInTheDocument();
    expect(container).not.toHaveTextContent(/студи/i);
  });
});
