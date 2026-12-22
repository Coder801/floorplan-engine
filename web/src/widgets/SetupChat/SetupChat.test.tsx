import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { project, question, reserve, variants } from "@/shared/testData";
import type { Project } from "@/shared/types";
import { setupOf } from "@/widgets/Wizard/steps";
import { SetupChat } from "./index";
import { pace, typingMs } from "./typed";

const questions = [
  question({ id: "panel_phases", stage: "panel", answer: "choice", options: ["1", "3"], assumption: 1, unit: undefined }),
  question({ id: "panel_input", stage: "panel", answer: "value", assumption: 63, unit: "A" }),
  question({ id: "panel_master", stage: "panel", answer: "choice", options: ["yes", "no"], assumption: "no", unit: undefined }),
];
const MASTER = "Нужен ли мастер-выключатель у входа?";
const client = (over: Partial<Project> = {}) => project({
  work: true, can: { choose_variant: true, answer: true, review: false, note: true }, report: { questions, issues: [] }, ...over,
});

function open(p = client(), setup = setupOf(p, null, null, null)) {
  const props = { project: p, setup, onBuild: vi.fn().mockResolvedValue(undefined), onAsIs: vi.fn(), api: { general: vi.fn().mockResolvedValue({ id: "t1" }) } };
  return { ...props, ...render(<SetupChat {...props} />) };
}

describe("SetupChat", () => {
  beforeEach(() => { pace.instant = true; });
  afterEach(() => { pace.instant = false; vi.useRealTimers(); });

  it("the assistant types before it speaks: dots, then the message; the options come with the question", () => {
    pace.instant = false;
    vi.useFakeTimers();
    open();
    expect(screen.getByRole("img", { name: "Ассистент печатает…" })).toBeInTheDocument();
    expect(screen.queryByText("Сколько фаз на вводе?")).toBeNull();
    act(() => { vi.advanceTimersByTime(3000); });  // the greeting is said, the question is being typed
    expect(screen.getByRole("img", { name: "Ассистент печатает…" })).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Сколько фаз на вводе?" })).toBeNull();
    act(() => { screen.getByRole("img", { name: "Ассистент печатает…" }).click(); });  // a click ends the wait
    expect(screen.getByText("Сколько фаз на вводе?")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Сколько фаз на вводе?" })).toBeInTheDocument();
    expect(screen.queryByRole("img", { name: "Ассистент печатает…" })).toBeNull();
  });

  it("the wait is random and grows with the message, within limits", () => {
    expect(typingMs(0, 0)).toBeLessThan(typingMs(0, 1));
    expect(typingMs(20, 0.5)).toBeLessThan(typingMs(120, 0.5));
    expect(typingMs(10_000, 1)).toBeLessThanOrEqual(2200);
  });

  it("asks one question at a time; everything goes at the end, what was not asked as typical", async () => {
    const user = userEvent.setup();
    const { onBuild } = open();
    expect(screen.getByText("1 из 2")).toBeInTheDocument();
    expect(screen.queryByText(MASTER)).toBeNull();
    const options = screen.getByRole("group", { name: "Сколько фаз на вводе?" });
    expect(within(options).getByRole("button", { name: /Одна фаза.*сейчас в проекте/ })).toBeInTheDocument();
    await user.click(within(options).getByRole("button", { name: /^Три фазы/ }));
    expect(screen.queryByText("Какой вводной автомат?")).toBeNull();
    expect(onBuild).not.toHaveBeenCalled();
    await user.click(within(screen.getByRole("group", { name: MASTER })).getByRole("button", { name: /^Не нужен/ }));
    await user.click(screen.getByRole("button", { name: "Собрать проект" }));
    expect(onBuild).toHaveBeenCalledWith({ answers: { panel_phases: 3, panel_input: { accept: true }, panel_master: "no" }, talk: expect.any(Array) });
    // The talk goes along as the client saw it: the start of the chat history
    const talk = (onBuild.mock.calls[0][0] as { talk: { who: string; text: string }[] }).talk;
    expect(talk.map((l) => `${l.who}: ${l.text}`).slice(1, 5)).toEqual([
      "assistant: Сколько фаз на вводе?", "client: Три фазы, 400 В", `assistant: ${MASTER}`, "client: Не нужен",
    ]);
    expect(talk.at(-1)).toEqual({ who: "client", text: "Собрать проект" });
  });

  it("the ceiling height: a typed number within the limits", async () => {
    const user = userEvent.setup();
    const p = client();
    open(p, setupOf(p, variants(), 2700, null));
    const field = screen.getByRole("textbox", { name: "Ваш ответ, мм" });
    await user.type(field, "900{Enter}");
    expect(screen.getByRole("alert")).toHaveTextContent(/2000/);
    await user.clear(field);
    await user.type(field, "2850{Enter}");
    expect(screen.getByText("2850 мм")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Нужен черновой свет?" })).toBeInTheDocument();
  });

  it("the ceiling height with its unit is an answer, not a message to the studio", async () => {
    const user = userEvent.setup();
    const p = client();
    const { api } = open(p, setupOf(p, variants(), 2700, null));
    await user.type(screen.getByRole("textbox", { name: "Ваш ответ, мм" }), "2,9 м{Enter}");
    expect(screen.getByText("2900 мм")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Нужен черновой свет?" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Изменить/ }));
    await user.type(screen.getByRole("textbox"), "5 м{Enter}");
    expect(screen.getByRole("alert")).toHaveTextContent(/2000/);
    expect(api.general).not.toHaveBeenCalled();
  });

  it("the studio's preview keeps and sends nothing", async () => {
    const user = userEvent.setup();
    const p = client(), api = { general: vi.fn() }, onBuild = vi.fn().mockResolvedValue(undefined);
    render(<SetupChat project={p} setup={setupOf(p, null, null, null)} onBuild={onBuild} onAsIs={vi.fn()} api={api} preview />);
    await user.type(screen.getByRole("textbox"), "Добавьте розетку{Enter}");
    expect(await screen.findByText("Записал и передал студии.")).toBeInTheDocument();
    expect(api.general).not.toHaveBeenCalled();
    expect(localStorage.getItem("sketch:p1")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Дальше решите сами" }));
    await user.click(screen.getByRole("button", { name: "Собрать проект" }));
    expect(onBuild).toHaveBeenCalledWith({ answers: expect.anything() });  // no talk: the studio's preview
  });

  it("an option may be typed; other words go to the studio and the question stays", async () => {
    const user = userEvent.setup();
    const { api } = open();
    await user.type(screen.getByRole("textbox"), "Добавьте розетку у кровати{Enter}");
    expect(api.general).toHaveBeenCalledWith("p1", "Добавьте розетку у кровати");
    expect(await screen.findByText("Записал и передал студии.")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Сколько фаз на вводе?" })).toBeInTheDocument();
    await user.type(screen.getByRole("textbox"), "три фазы, 400 В{Enter}");
    expect(api.general).toHaveBeenCalledOnce();
    expect(screen.getByRole("group", { name: MASTER })).toBeInTheDocument();
  });

  it("a message not sent stays in the input with the reason", async () => {
    const user = userEvent.setup();
    const { api } = open();
    api.general.mockRejectedValue(new Error("нет связи"));
    await user.type(screen.getByRole("textbox"), "Привет{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("нет связи");
    expect(screen.getByRole("textbox")).toHaveValue("Привет");
  });

  it("without the right to write the input is only for numbers", async () => {
    const user = userEvent.setup();
    const p = client({ can: { choose_variant: true, answer: true, review: false, note: false } });
    open(p, setupOf(p, variants(), 2700, null));
    expect(screen.getByRole("textbox", { name: "Ваш ответ, мм" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "2700 мм" }));
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("an answer can be changed; the talk survives a reload", async () => {
    const user = userEvent.setup();
    const { unmount } = open();
    await user.click(screen.getByRole("button", { name: /^Три фазы/ }));
    unmount();
    open();
    expect(screen.getByText("2 из 2")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Изменить: Фазы на вводе" }));
    // A new message under the talk, the old answer stays in its place, crossed out
    expect(screen.getByText("Хочу изменить ответ: Фазы на вводе")).toBeInTheDocument();
    expect(screen.getByText("изменено")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Изменить:/ })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Оставить как было: Три фазы, 400 В" }));
    expect(screen.getByText("Оставлю как было.")).toBeInTheDocument();
    expect(screen.queryByText("изменено")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Изменить: Фазы на вводе" }));
    await user.click(screen.getByRole("button", { name: /^Одна фаза/ }));
    expect(screen.getByText("изменено")).toBeInTheDocument();
    expect(screen.getByText("Три фазы, 400 В")).toBeInTheDocument();  // the old answer, crossed out
    expect(screen.getByText("Одна фаза, 230 В")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: MASTER })).toBeInTheDocument();
  });

  it("«Дальше решите сами» closes the rest; a refusal offers the project as it is", async () => {
    const user = userEvent.setup();
    const { onBuild, onAsIs } = open();
    onBuild.mockRejectedValue(new Error("занято"));
    await user.click(screen.getByRole("button", { name: "Дальше решите сами" }));
    await user.click(screen.getByRole("button", { name: "Собрать проект" }));
    expect(onBuild).toHaveBeenCalledWith({ answers: { panel_phases: { accept: true }, panel_input: { accept: true }, panel_master: { accept: true } }, talk: expect.any(Array) });
    expect(await screen.findByRole("alert")).toHaveTextContent("Не сохранено — занято");
    await user.click(screen.getByRole("button", { name: "Открыть проект без этих ответов" }));
    expect(onAsIs).toHaveBeenCalledOnce();
  });

  it("shows no prices although the variants have them", () => {
    const p = client();
    const { container } = open(p, setupOf(p, variants(), 2700, null));
    expect(screen.getByRole("group", { name: "Какая высота потолка?" })).toBeInTheDocument();
    expect(container).not.toHaveTextContent(/грн|50\s?000|47\s?000/);
  });

  it("the groups on the backup: the set of the project is agreed with «Готово»", async () => {
    const user = userEvent.setup();
    const p = client({ report: { questions: [
      question({ id: "panel_backup", stage: "panel", answer: "choice", assumption: "plug", unit: undefined }),
      question({ id: "panel_reserve", stage: "panel", answer: "groups", assumption: null, unit: undefined }),
    ], issues: [] } });
    const { onBuild } = open(p, setupOf(p, null, null, reserve()));
    await user.click(screen.getByRole("button", { name: /^Просчитать резерв сейчас/ }));
    await user.click(screen.getByRole("button", { name: /^Генератор/ }));
    await user.click(screen.getByRole("button", { name: "Готово" }));
    expect(screen.getByText("Отмечено групп: 1")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Собрать проект" }));
    await waitFor(() => expect(onBuild).toHaveBeenCalledWith({ answers: { panel_backup: "plug", panel_reserve: ["QF1"] }, talk: expect.any(Array) }));
  });
});
