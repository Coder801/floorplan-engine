import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { buildingPoll } from "@/shared/rebuild";
import { resetSelection, view } from "@/shared/store";
import { fail, stubApi } from "@/shared/testApi";
import { note, overview, page, pricePage, project, question, revision, revisionList, summary, variants } from "@/shared/testData";
import type { ManifestPage, Page, SideTable } from "@/shared/types";
import { FORMAT_VERSION } from "@/shared/version";
import { CLIENT_THREADS } from "@/widgets/ClientFeed/mock";
import { pace } from "@/widgets/SetupChat/typed";
import { Viewer, unresolved } from "./index";

pace.instant = true;  // the sketch chat does not type here: its questions are there at once

// The drawing areas draw in canvas and WebGL (engine/): jsdom has neither, so the page is tested
// with stand-ins that only say which page they got. The engines are tested on their own
vi.mock("@/widgets/SheetStage", () => ({
  LIGHT_MODES: ["wiring", "links"],
  SheetStage: ({ page: pg, onAsk }: { page: Page; onAsk?: (key: string) => void }) => (
    <div data-testid="drawing">Чертёж: {pg.name}{onAsk && <button onClick={() => onAsk("point:s1")}>Спросить ассистента</button>}</div>
  ),
}));
vi.mock("@/widgets/SketchPlan", () => ({ SketchPlan: ({ page: pg }: { page: Page }) => <div data-testid="sketch">Эскиз: {pg.name}</div> }));
vi.mock("@/widgets/PanelStage", () => ({ PanelStage: ({ page: pg }: { page: Page }) => <div data-testid="drawing">Щит: {pg.name}</div> }));
vi.mock("@/widgets/ElevationStage", () => ({ ElevationStage: () => <div data-testid="drawing">Развёртка</div> }));
vi.mock("@/widgets/WallMap", () => ({ WallMap: () => null }));

const P = "/api/projects/p1";
const sheets: ManifestPage[] = [
  { index: 0, name: "План", format: "A3", size: [420, 297], file: "01-plan", stage: "plan" },
  { index: 1, name: "Проводка", format: "A3", size: [420, 297], file: "04-wiring", stage: "wiring" },
];
const estimate: SideTable = {
  title: "Смета электрики", columns: ["№", "Позиция", "Сумма"], align: ["left", "left", "right"],
  rows: [{ cells: ["1", "Штроба", "100"] }], total: ["", "Итого", "100"],
};
const manifest = (over = {}) => ({ version: FORMAT_VERSION, pages: sheets, overview: overview(), variants: variants(), ...over });

// A built project with one question and its two sheets
function serve(routes: Record<string, unknown> = {}) {
  return stubApi({
    "GET /api/projects": [summary(), summary({ id: "p2", name: "dacha", title: "Дача" })],
    [`GET ${P}`]: project({ report: { questions: [question()], issues: [] }, files: ["estimate.xlsx"] }),
    [`GET ${P}/sheets`]: manifest(),
    [`GET ${P}/sheets/0`]: page({ name: "План" }),
    [`GET ${P}/sheets/1`]: page({ name: "Проводка", stage: "wiring", estimate }),
    ...routes,
  });
}

const go = (hash: string) => act(() => { location.hash = hash; window.dispatchEvent(new HashChangeEvent("hashchange")); });

beforeEach(() => {
  resetSelection();
  view.set({ hidden: new Set(), extra: new Set(), filter3d: { groups: null, room: null } });
  localStorage.setItem("notice:alpha", "seen");  // the stage notice is tested on its own
});

describe("Viewer", () => {
  it("without a project it lists the projects; a card opens one on its overview", async () => {
    serve();
    render(<Viewer />);
    const welcome = await screen.findByRole("dialog", { name: /Shtroba/ });
    await userEvent.click(within(welcome).getByRole("button", { name: /Квартира 42/ }));
    expect(location.hash).toBe("#p1");
    await go("#p1");
    expect(await screen.findByRole("heading", { level: 1, name: "Общие сведения" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Квартира 42/ })).toBeInTheDocument();  // the project switch in the header
    expect(document.title).toMatch(/^Квартира 42 · Общие сведения — Shtroba/);
  });

  it("the header tabs open the plan, the electrical section and the estimate; the place is remembered", async () => {
    const user = userEvent.setup();
    serve();
    location.hash = "#p1";
    render(<Viewer />);
    const tabs = await screen.findByRole("navigation", { name: "Листы" });
    expect(within(tabs).getByRole("button", { name: "Общие сведения" })).toHaveAttribute("aria-current", "page");
    await user.click(within(tabs).getByRole("button", { name: "План" }));
    expect(await screen.findByText("Чертёж: План")).toBeInTheDocument();
    expect(within(tabs).getByRole("button", { name: "План" })).toHaveAttribute("aria-current", "page");
    await user.click(within(tabs).getByRole("button", { name: "Электрика" }));
    expect(await screen.findByText("Чертёж: Проводка")).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem("place:p1")!)).toMatchObject({ sheet: 1, info: false });
    await user.click(within(tabs).getByRole("button", { name: "Смета" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Смета электрики" })).toBeInTheDocument();
    // The electrical estimate: Excel and PDF open the section choice (ReportDialog), not a file link
    expect(screen.getByRole("button", { name: "Excel электрики" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Скачать PDF" })).toBeInTheDocument();
  });

  it("a switched-off service drops its section and estimate; a place left on its sheet goes back to the plan", async () => {
    localStorage.setItem("place:p1", JSON.stringify({ sheet: 1, estimate: false, info: false, work: false }));
    serve({ [`GET ${P}`]: project({ services: ["plumbing"], files: ["estimate.xlsx"] }) });
    location.hash = "#p1";
    render(<Viewer />);
    expect(await screen.findByText("Чертёж: План")).toBeInTheDocument();
    const tabs = screen.getByRole("navigation", { name: "Листы" });
    expect(within(tabs).getByRole("button", { name: "План" })).toHaveAttribute("aria-current", "page");
    expect(within(tabs).queryByRole("button", { name: "Электрика" })).toBeNull();
    expect(within(tabs).queryByRole("button", { name: "Смета" })).toBeNull();
  });

  it("with no sheet of the switched-on services only the overview stays", async () => {
    serve({
      [`GET ${P}`]: project({ services: [] }),
      [`GET ${P}/sheets`]: manifest({ pages: [sheets[1]] }),
    });
    location.hash = "#p1";
    render(<Viewer />);
    expect(await screen.findByRole("heading", { level: 1, name: "Общие сведения" })).toBeInTheDocument();
    const tabs = screen.getByRole("navigation", { name: "Листы" });
    expect(within(tabs).getAllByRole("button").map((b) => b.textContent)).toEqual(["Общие сведения"]);
  });

  it("the manifest with only the chosen variant: the comparison is read apart, a quiet line meanwhile", async () => {
    let answer: (v: unknown) => void = () => {};
    const partial = variants({ items: [variants().items[0]], complete: false });
    const sent = serve({
      [`GET ${P}/sheets`]: manifest({ variants: partial }),
      [`GET ${P}/variants`]: () => new Promise((resolve) => { answer = resolve; }),
    });
    location.hash = "#p1";
    render(<Viewer />);
    await waitFor(() => expect(screen.getByText(/Считаем сравнение/)).toHaveAttribute("role", "status"));
    expect(screen.queryByRole("heading", { name: "Что если поменять один пункт" })).toBeNull();
    expect(sent.some((r) => r.path === `${P}/variants`)).toBe(true);
    await act(async () => answer(variants({ complete: true })));
    await waitFor(() => expect(screen.getByRole("heading", { name: "Что если поменять один пункт" })).toBeInTheDocument());
    expect(screen.queryByText(/Считаем сравнение/)).toBeNull();
  });

  it("an older manifest (no complete key) is the whole comparison: nothing more is read", async () => {
    const sent = serve();
    location.hash = "#p1";
    render(<Viewer />);
    await waitFor(() => expect(screen.getByRole("heading", { name: "Что если поменять один пункт" })).toBeInTheDocument());
    expect(sent.some((r) => r.path.includes("/variants"))).toBe(false);
  });

  it("a failed comparison leaves the chosen variant on screen and ends the wait", async () => {
    const sent = serve({
      [`GET ${P}/sheets`]: manifest({ variants: variants({ items: [variants().items[0]], complete: false }) }),
      [`GET ${P}/variants`]: fail(500, "упало"),
    });
    location.hash = "#p1";
    render(<Viewer />);
    await waitFor(() => expect(screen.getByRole("heading", { level: 2, name: "Вариант проводки" })).toBeInTheDocument());
    await waitFor(() => expect(sent.some((r) => r.path === `${P}/variants`)).toBe(true));
    await waitFor(() => expect(screen.queryByText(/Считаем сравнение/)).toBeNull());
    expect(screen.queryByRole("heading", { name: "Что если поменять один пункт" })).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("a question is answered from the header panel and the project is read again", async () => {
    const user = userEvent.setup();
    const sent = serve({ [`POST ${P}/answers`]: { built: true, rebuilt: false } });
    location.hash = "#p1";
    render(<Viewer />);
    await user.click(await screen.findByRole("radio", { name: "Вопросы: открытых 1" }));
    const drawer = screen.getByRole("dialog", { name: "Вопросы" });
    await user.type(within(drawer).getByRole("textbox", { name: "Ваш ответ" }), "2650");
    await user.click(within(drawer).getByRole("button", { name: "Сохранить" }));
    expect(sent.find((r) => r.method === "POST")?.body).toEqual({ id: "q1", answer: 2650 });
    await waitFor(() => expect(sent.filter((r) => r.path === P)).toHaveLength(2));
  });

  it("the setup wizard opens from the overview and applies everything with one rebuild", async () => {
    const user = userEvent.setup();
    const sent = serve({ [`POST ${P}/wizard`]: { built: true, rebuilt: true } });
    location.hash = "#p1";
    render(<Viewer />);
    // The overview remounts once the sheet under it is loaded (its Boundary appears): wait for it
    await waitFor(() => expect(sent.some((r) => r.path === `${P}/sheets/0`)).toBe(true));
    await act(() => new Promise((r) => setTimeout(r, 0)));
    await user.click(screen.getAllByRole("button", { name: "Изменить" })[0]);  // every step is decided in the fixture
    const wizard = await screen.findByRole("dialog", { name: "Настройка проекта" });
    await user.click(within(wizard).getByRole("radio", { name: /По полу/ }));
    await user.click(within(wizard).getByRole("button", { name: "Итог" }));
    await user.click(within(wizard).getByRole("button", { name: "Пересчитать" }));
    expect(sent.find((r) => r.path === `${P}/wizard`)?.body).toMatchObject({ variant: { route: "floor" } });
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Настройка проекта" })).toBeNull());
    await waitFor(() => expect(sent.filter((r) => r.path === `${P}/sheets`).length).toBeGreaterThan(1));
  });

  it("the settings are reset after a confirmation; the project is read again", async () => {
    const user = userEvent.setup();
    localStorage.setItem("sketch:p1", "done");
    const sent = serve({ [`POST ${P}/wizard/reset`]: { built: true, rebuilt: true } });
    location.hash = "#p1";
    render(<Viewer />);
    await waitFor(() => expect(sent.some((r) => r.path === `${P}/sheets/0`)).toBe(true));
    await act(() => new Promise((r) => setTimeout(r, 0)));
    await user.click(screen.getAllByRole("button", { name: "Сбросить настройки" })[0]);
    const dialog = screen.getByRole("alertdialog", { name: "Сбросить настройки проекта?" });
    expect(sent.some((r) => r.method === "POST")).toBe(false);
    await user.click(within(dialog).getByRole("button", { name: "Сбросить и пересчитать" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(sent.filter((r) => r.path === `${P}/wizard/reset`)).toHaveLength(1);
    expect(localStorage.getItem("sketch:p1")).toBe("done");  // no electrical sheet to sketch: no chat
    await waitFor(() => expect(sent.filter((r) => r.path === `${P}/sheets`).length).toBeGreaterThan(1));
  });

  it("says when the sheets are of another format, or not built yet", async () => {
    serve({ [`GET ${P}/sheets`]: manifest({ version: FORMAT_VERSION + 1 }) });
    location.hash = "#p1";
    const { unmount } = render(<Viewer />);
    expect(await screen.findByRole("alert")).toHaveTextContent(`Листы в формате версии ${FORMAT_VERSION + 1}`);
    unmount();
    serve({ [`GET ${P}`]: project({ artifact: false, report: null }) });
    render(<Viewer />);
    expect(await screen.findByText("Нет out/project.epd — листы появятся после build")).toBeInTheDocument();
    expect(screen.getByText("Проект не собран: uv run floorplan-engine build projects/kv42")).toBeInTheDocument();
  });

  it("a failed project load shows the server's reason", async () => {
    serve({ [`GET ${P}`]: fail(404, "Нет такого проекта") });
    location.hash = "#p1";
    render(<Viewer />);
    expect(await screen.findByRole("alert")).toHaveTextContent("404: Нет такого проекта");
  });

  it("the project switch in the header opens the project menu", async () => {
    const user = userEvent.setup();
    serve();
    location.hash = "#p1";
    render(<Viewer />);
    await screen.findByRole("heading", { level: 1, name: "Общие сведения" });
    await user.click(screen.getByRole("button", { name: /Квартира 42/ }));
    const menu = screen.getByRole("navigation", { name: "Проекты" });
    await user.click(within(menu).getByRole("button", { name: /Дача/ }));
    expect(location.hash).toBe("#p2");
  });

  it("the studio settings open from the address and go back where they were opened", async () => {
    serve({ "GET /api/prices": pricePage() });
    location.hash = "#@studio/prices";
    render(<Viewer />);
    expect(await screen.findByRole("dialog", { name: "Настройки студии" })).toBeInTheDocument();
    expect(await screen.findByRole("textbox", { name: /Цена:/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Назад" }));
    expect(location.hash).toBe("");
  });

  it("the tasks tab of a project in the database", async () => {
    const user = userEvent.setup();
    const { workState } = await import("@/widgets/WorkStage/mock");
    serve({ [`GET ${P}`]: project({ work: true }), [`GET ${P}/work`]: workState() });
    location.hash = "#p1";
    render(<Viewer />);
    await user.click(await screen.findByRole("button", { name: "Задачи" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Работы по плану" })).toBeInTheDocument();
    await user.click(within(screen.getByRole("region", { name: "На приёмке" })).getByRole("button", { name: /Сверление и установка подрозетников/ }));
    expect(screen.getByRole("dialog", { name: "Сверление и установка подрозетников" })).toBeInTheDocument();
  });

  it("an older revision from the address: its sheets, read only, back to the current state", async () => {
    const user = userEvent.setup();
    const list = revisionList({ revisions: [revision(), revision({ number: 2, name: "v2", label: "Правки заказчика", current: true })], fixed: true });
    const sent = serve({
      [`GET ${P}`]: project({ work: true, report: { questions: [question()], issues: [] } }),
      [`GET ${P}/revisions`]: list,
      [`GET ${P}/sheets?revision=1`]: manifest(),
      [`GET ${P}/sheets/0?revision=1`]: page({ name: "План v1" }),
      [`GET ${P}/threads?kind=note`]: fail(404, "нет"),
    });
    window.history.replaceState(null, "", "/?revision=1#p1");
    render(<Viewer />);
    expect(await screen.findByText("Вы смотрите редакцию v1 — только просмотр.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Редакция: v1" })).toBeInTheDocument();
    // Nothing that writes: no questions panel, no tasks tab
    expect(screen.queryByRole("radio", { name: /Вопросы/ })).toBeNull();
    const tabs = screen.getByRole("navigation", { name: "Листы" });
    expect(within(tabs).queryByRole("button", { name: "Задачи" })).toBeNull();
    await user.click(within(tabs).getByRole("button", { name: "План" }));
    expect(await screen.findByText("Чертёж: План v1")).toBeInTheDocument();
    expect(sent.some((r) => r.path === `${P}/sheets/0`)).toBe(false);
    // «К текущей»: the address loses the revision, the current sheets are read
    await user.click(screen.getByRole("button", { name: "К текущей" }));
    expect(await screen.findByText("Чертёж: План")).toBeInTheDocument();
    expect(location.search).toBe("");
    expect(screen.queryByText(/только просмотр/)).toBeNull();
    expect(screen.getByRole("radio", { name: "Вопросы: открытых 1" })).toBeInTheDocument();
  });

  it("an older revision without a build: the studio rebuilds it", async () => {
    const user = userEvent.setup();
    let built = false;
    const v1 = () => revision({ built, artifact: built });
    const sent = serve({
      [`GET ${P}/revisions`]: () => revisionList({ revisions: [v1()] }),
      [`POST ${P}/revisions/1/build`]: () => { built = true; return v1(); },
      [`GET ${P}/sheets?revision=1`]: manifest(),
      [`GET ${P}/sheets/0?revision=1`]: page({ name: "План v1" }),
    });
    localStorage.setItem("place:p1", JSON.stringify({ sheet: 0, estimate: false, info: false, work: false }));
    window.history.replaceState(null, "", "/?revision=1#p1");
    render(<Viewer />);
    expect(await screen.findByText("У редакции v1 нет сборки — листы появятся после пересборки.")).toBeInTheDocument();
    expect(sent.some((r) => r.path.startsWith(`${P}/sheets`))).toBe(false);
    await user.click(screen.getByRole("button", { name: "Пересобрать" }));
    expect(await screen.findByText("Чертёж: План v1")).toBeInTheDocument();
    expect(sent.some((r) => r.method === "POST" && r.path === `${P}/revisions/1/build`)).toBe(true);
  });

  it("the folder viewer has no revisions: no list, the parameter is ignored", async () => {
    const sent = serve({ [`GET ${P}/revisions`]: fail(404, "Not Found") });
    window.history.replaceState(null, "", "/?revision=1#p1");
    render(<Viewer />);
    // The overview is drawn again once the sheets are read (the Boundary key): wait for the sheets
    await waitFor(() => expect(sent.some((r) => r.path === `${P}/sheets`)).toBe(true));
    await waitFor(() => expect(screen.getByRole("heading", { level: 1, name: "Общие сведения" })).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: /Редакция/ })).toBeNull();
    expect(screen.queryByText(/только просмотр/)).toBeNull();
    expect(sent.some((r) => r.path.includes("revision=1"))).toBe(false);
  });

  it("counts the unresolved questions", () => {
    expect(unresolved(null)).toBe(0);
    expect(unresolved(project({ report: { questions: [question(), question({ id: "q2", state: "answered" }), question({ id: "q3", state: "text" })], issues: [] } }))).toBe(2);
  });
});

// The client's chat button (widgets/ChatButton) in place of the questions tab
describe("Viewer: the client's chat", () => {
  const can = { choose_variant: true, answer: true, review: false, note: true };
  const threads = (over: Record<string, unknown> = {}) => ({
    [`GET ${P}/threads`]: { threads: CLIENT_THREADS, waiting_for_you: 2 },
    [`GET ${P}/threads?kind=general`]: { threads: [], waiting_for_you: 0, assistant: { on: true } },
    [`GET ${P}/threads?kind=note`]: { threads: [], waiting_for_you: 0 }, ...over,
  });
  beforeEach(() => localStorage.setItem("tour:client", "seen"));
  afterEach(() => vi.unstubAllGlobals());

  it("in the header with the count; opens and closes the chat with its input", async () => {
    const user = userEvent.setup();
    serve({ [`GET ${P}`]: project({ side: "client", work: true, can }), ...threads() });
    location.hash = "#p1";
    render(<Viewer />);
    const button = await screen.findByRole("button", { name: "Чат: ждут ответа 2" });
    expect(screen.getByRole("main")).not.toContainElement(button);
    expect(screen.queryByRole("radio", { name: /Вопросы/ })).toBeNull();
    await user.click(button);
    const chat = screen.getByRole("dialog", { name: "Чат" });
    expect(await within(chat).findByText("Ассистент", { selector: "span" })).toBeInTheDocument();
    expect(within(chat).getByRole("textbox", { name: "Сообщение студии" })).toBeInTheDocument();
    expect(button).toHaveAttribute("aria-expanded", "true");
    await user.click(button);
    expect(button).toHaveAttribute("aria-expanded", "false");
  });

  it("on a phone it floats over the drawing, not in the header", async () => {
    vi.stubGlobal("innerWidth", 400);
    serve({ [`GET ${P}`]: project({ side: "client", work: true, can }), ...threads() });
    location.hash = "#p1";
    render(<Viewer />);
    const button = await screen.findByRole("button", { name: /^Чат/ });
    expect(screen.getByRole("main")).toContainElement(button);
  });

  // The stand-in of the sheet has the hint's button when the page gives onAsk (widgets/Tip)
  const plan = async () => {
    location.hash = "#p1";
    render(<Viewer />);
    const tabs = await screen.findByRole("navigation", { name: "Листы" });
    await userEvent.click(within(tabs).getByRole("button", { name: "План" }));
    await screen.findByText(/^Чертёж: План/);
  };

  it("«Спросить ассистента» in the pinned hint opens the chat about the object, the input focused", async () => {
    serve({ [`GET ${P}`]: project({ side: "client", work: true, can }), ...threads() });
    await plan();
    act(() => view.set({ pinned: "point:s1" }));
    await userEvent.click(await screen.findByRole("button", { name: "Спросить ассистента" }));
    const chat = screen.getByRole("dialog", { name: "Чат" });
    expect(await within(chat).findByText(/^Вопрос о/)).toBeInTheDocument();
    await waitFor(() => expect(within(chat).getByRole("textbox", { name: "Сообщение студии" })).toHaveFocus());
    expect(view.get().pinned).toBe("point:s1");  // opening the chat keeps the selection
  });

  it("no «Спросить ассистента» when the assistant is off", async () => {
    const off = threads({ [`GET ${P}/threads?kind=general`]: { threads: [], waiting_for_you: 0, assistant: { on: false } } });
    serve({ [`GET ${P}`]: project({ side: "client", work: true, can }), ...off });
    await plan();
    expect(screen.queryByRole("button", { name: "Спросить ассистента" })).toBeNull();
  });

  it("no «Спросить ассистента» for a view code (no note right)", async () => {
    serve({ [`GET ${P}`]: project({ side: "client", work: true, can: { ...can, note: false } }), ...threads() });
    await plan();
    expect(screen.queryByRole("button", { name: "Спросить ассистента" })).toBeNull();
  });

  it("the installer keeps the questions tab, no «Спросить ассистента»", async () => {
    serve({ [`GET ${P}`]: project({ side: "installer", work: true, can, report: { questions: [question()], issues: [] } }), ...threads() });
    location.hash = "#p1";
    render(<Viewer />);
    expect(await screen.findByRole("radio", { name: "Вопросы: открытых 1" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Чат/ })).toBeNull();
    const tabs = screen.getByRole("navigation", { name: "Листы" });
    await userEvent.click(within(tabs).getByRole("button", { name: "План" }));
    await screen.findByText(/^Чертёж: План/);
    expect(screen.queryByRole("button", { name: "Спросить ассистента" })).toBeNull();
  });

  it("an older revision has no chat", async () => {
    serve({
      [`GET ${P}`]: project({ side: "client", work: true, can }), ...threads(),
      [`GET ${P}/revisions`]: revisionList({ revisions: [revision(), revision({ number: 2, name: "v2", current: true })], fixed: true }),
      [`GET ${P}/sheets?revision=1`]: manifest(),
      [`GET ${P}/sheets/0?revision=1`]: page({ name: "План v1" }),
    });
    window.history.replaceState(null, "", "/?revision=1#p1");
    render(<Viewer />);
    await screen.findByText("Вы смотрите редакцию v1 — только просмотр.");
    expect(screen.queryByRole("button", { name: /^Чат/ })).toBeNull();
  });
});

// The client tour (widgets/Tour): only the client side, once per browser, after the stage notice
describe("Viewer: the client tour", () => {
  const client = (can = { choose_variant: true, answer: true, review: false }) =>
    project({ can, report: { questions: [question()], issues: [] } });
  // jsdom has no layout: every element gets a box, so the tour finds its anchors
  beforeEach(() => {
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue(
      { left: 100, top: 10, width: 120, height: 36, right: 220, bottom: 46, x: 100, y: 10, toJSON: () => ({}) } as DOMRect);
  });
  afterEach(() => vi.restoreAllMocks());

  it("starts by itself for a client on the overview; Esc closes it for good", async () => {
    const user = userEvent.setup();
    serve({ [`GET ${P}`]: client() });
    location.hash = "#p1";
    render(<Viewer />);
    expect(await screen.findByRole("dialog", { name: "Это ваш проект" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Как пользоваться" })).toHaveAttribute("aria-pressed", "true");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Это ваш проект" })).toBeNull());
    expect(localStorage.getItem("tour:client")).toBe("seen");
    expect(screen.getByRole("button", { name: "Как пользоваться" })).toHaveAttribute("aria-pressed", "false");
  });

  it("drops the questions and setup steps without the rights", async () => {
    serve({ [`GET ${P}`]: client({ choose_variant: false, answer: false, review: false }) });
    location.hash = "#p1";
    render(<Viewer />);
    await screen.findByRole("dialog", { name: "Это ваш проект" });
    expect(screen.getByText("1 из 3")).toBeInTheDocument();
  });

  it("waits for the stage notice to close", async () => {
    const user = userEvent.setup();
    localStorage.removeItem("notice:alpha");
    const sent = serve({ [`GET ${P}`]: client() });
    location.hash = "#p1";
    render(<Viewer />);
    await waitFor(() => expect(sent.some((r) => r.path === `${P}/sheets/0`)).toBe(true));
    await act(() => new Promise((r) => setTimeout(r, 50)));
    expect(screen.queryByRole("dialog", { name: "Это ваш проект" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Понятно, продолжить" }));
    expect(await screen.findByRole("dialog", { name: "Это ваш проект" })).toBeInTheDocument();
  });

  it("once seen it does not start again; «?» replays it from step 1 and closes it", async () => {
    const user = userEvent.setup();
    localStorage.setItem("tour:client", "seen");
    serve({ [`GET ${P}`]: client() });
    location.hash = "#p1";
    render(<Viewer />);
    const help = await screen.findByRole("button", { name: "Как пользоваться" });
    await screen.findByRole("heading", { level: 1, name: "Общие сведения" });
    expect(screen.queryByRole("dialog", { name: "Это ваш проект" })).toBeNull();
    await user.click(help);
    expect(screen.getByRole("dialog", { name: "Это ваш проект" })).toBeInTheDocument();
    expect(help).toHaveAttribute("aria-pressed", "true");
    await user.click(help);
    expect(screen.queryByRole("dialog", { name: "Это ваш проект" })).toBeNull();
  });

  it("the studio gets no tour and no «?»", async () => {
    serve();
    location.hash = "#p1";
    render(<Viewer />);
    await screen.findByRole("heading", { level: 1, name: "Общие сведения" });
    await act(() => new Promise((r) => setTimeout(r, 50)));
    expect(screen.queryByRole("dialog", { name: "Это ваш проект" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Как пользоваться" })).toBeNull();
  });

  it("«?tour» in the address starts it for the studio too, even when seen, and leaves the address", async () => {
    localStorage.setItem("tour:client", "seen");
    window.history.replaceState(null, "", "/?tour#p1");
    serve();
    render(<Viewer />);
    expect(await screen.findByRole("dialog", { name: "Это ваш проект" })).toBeInTheDocument();
    expect(window.location.search).toBe("");
    expect(window.location.hash).toBe("#p1");
  });

  it("notes on sheets (database): the panel tab with its count, a pin click opens the card, the studio redraws", async () => {
    const user = userEvent.setup();
    const n = note({ id: "n1", waiting_for_you: true });
    const sent = serve({
      [`GET ${P}`]: project({ work: true, notes_applied: 2, can: { choose_variant: true, answer: true, review: true, note: true } }),
      [`GET ${P}/threads?kind=note`]: { threads: [n], waiting_for_you: 1 },
      [`GET ${P}/threads/n1`]: { ...n, previous: [] },
      [`POST ${P}/notes/redraw`]: fail(409, "дождитесь проверки заметок: ИИ ещё правит модель"),
    });
    location.hash = "#p1";
    render(<Viewer />);
    const tab = await screen.findByRole("radio", { name: "Заметки: открытых 1" });
    expect(view.get().notes.map((x) => x.id)).toEqual(["n1"]);
    // A pin on the canvas sets the open note: the panel opens on it
    act(() => view.set({ noteOpen: "n1" }));
    const drawer = await screen.findByRole("dialog", { name: "Заметки" });
    expect(tab).toBeChecked();
    expect(await within(drawer).findByText("Сдвиньте розетку на 200 вправо", { selector: "div" })).toBeInTheDocument();
    // The studio's band: what waits for the redraw, a refusal in its text
    expect(screen.getByText("Правок ждут перерисовки: 2")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Перерисовать чертёж" }));
    expect(await screen.findByText(/дождитесь проверки заметок/)).toBeInTheDocument();
    expect(sent.some((r) => r.method === "POST" && r.path === `${P}/notes/redraw`)).toBe(true);
    act(() => view.set({ noteOpen: null }));
  });
});

// "Мой ремонт" before the viewer (pages/Intake): the upload form with no project, the waiting
// screen while the operator parses it — the sheets are not asked for (they answer 409 intake_pending)
describe("Viewer: «Мой ремонт» intake", () => {
  const owner = { name: "ira@example.com", plan: "client" as const, personal: true, email: "ira@example.com", visitor: false, logout: () => {} };

  it("an owner with no project gets the upload form instead of the empty list", async () => {
    serve({ "GET /api/projects": [] });
    render(<Viewer account={owner} />);
    expect(await screen.findByRole("heading", { level: 1, name: "Загрузите дизайн-проект" })).toBeInTheDocument();
    expect(screen.queryByText(/Нет проектов в projects/)).not.toBeInTheDocument();
  });

  it("a studio with no project keeps the welcome screen", async () => {
    serve({ "GET /api/projects": [] });
    render(<Viewer account={{ ...owner, plan: "pro", personal: false }} />);
    expect(await screen.findByText(/Нет проектов в projects/)).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Загрузите дизайн-проект" })).not.toBeInTheDocument();
  });

  it("a queued project shows the waiting screen and asks for no sheets", async () => {
    const sent = serve({
      "GET /api/projects": [summary({ intake_status: "queued" })],
      [`GET ${P}`]: project({ intake_status: "queued", artifact: false, built: null }),
      [`GET ${P}/revisions`]: fail(409, { code: "intake_pending" }),
    });
    location.hash = "#p1";
    render(<Viewer account={owner} />);
    expect(await screen.findByRole("heading", { level: 1, name: "Проект принят" })).toBeInTheDocument();
    expect(screen.getByText(/пришлём письмо на ira@example.com/)).toBeInTheDocument();
    expect(sent.some((r) => r.path.startsWith(`${P}/sheets`))).toBe(false);
  });

  it("the only project opens by itself, replacing the address (Back does not bounce to the list)", async () => {
    serve({
      "GET /api/projects": [summary({ intake_status: "queued" })],
      [`GET ${P}`]: project({ intake_status: "queued", artifact: false, built: null }),
    });
    const before = history.length;
    render(<Viewer account={owner} />);
    expect(await screen.findByRole("heading", { level: 1, name: "Проект принят" })).toBeInTheDocument();
    expect(location.hash).toBe("#p1");
    expect(history.length).toBe(before);
    expect(sessionStorage.getItem("intake:opened")).toBe("1");
  });

  it("a ready only project opens in the viewer", async () => {
    serve({ "GET /api/projects": [summary({ intake_status: "ready" })], [`GET ${P}`]: project({ intake_status: "ready" }) });
    render(<Viewer account={owner} />);
    await waitFor(() => expect(location.hash).toBe("#p1"));
    expect(await screen.findByRole("navigation", { name: "Листы" })).toBeInTheDocument();
  });

  it("back on the list in the same session, the list stays", async () => {
    sessionStorage.setItem("intake:opened", "1");
    serve({ "GET /api/projects": [summary()] });
    render(<Viewer account={owner} />);
    expect(await screen.findByRole("button", { name: /Квартира 42/ })).toBeInTheDocument();
    expect(location.hash).toBe("");
  });

  it("studios, the operator and two projects keep the list", async () => {
    for (const [account, list] of [
      [{ ...owner, plan: "pro" as const, personal: false }, [summary()]],
      [{ ...owner, superuser: true }, [summary()]],
      [owner, [summary(), summary({ id: "p2", name: "dacha", title: "Дача" })]],
    ] as const) {
      serve({ "GET /api/projects": list });
      const { unmount } = render(<Viewer account={account} />);
      expect(await screen.findByRole("button", { name: /Квартира 42/ })).toBeInTheDocument();
      expect(location.hash).toBe("");
      unmount();
    }
  });

  it("the operator opens a waiting project as usual", async () => {
    const sent = serve({ [`GET ${P}`]: project({ intake_status: "in_progress" }) });
    location.hash = "#p1";
    render(<Viewer account={{ ...owner, superuser: true }} />);
    await waitFor(() => expect(sent.some((r) => r.path === `${P}/sheets`)).toBe(true));
    expect(screen.queryByRole("heading", { name: "Разбираем ваш проект" })).not.toBeInTheDocument();
  });
});

// The first visit of a client (pages/Sketch): the sketch and the chat instead of the project page
describe("Viewer: the first visit", () => {
  const can = { choose_variant: true, answer: true, review: false };
  const phases = question({ id: "panel_phases", stage: "panel", answer: "choice", options: ["1", "3"], assumption: 1, unit: undefined });
  const electrical: ManifestPage = { index: 2, name: "Электрика", format: "A3", size: [420, 297], file: "02-electrical", stage: "electrical" };
  const first = (over: Parameters<typeof project>[0] = {}, routes: Record<string, unknown> = {}) => serve({
    [`GET ${P}`]: project({ can, report: { questions: [phases], issues: [] }, ...over }),
    [`GET ${P}/sheets`]: manifest({ pages: [...sheets, electrical], variants: undefined }),
    [`GET ${P}/sheets/0`]: page({ name: "План", model: [1, 0, 0] }),
    [`GET ${P}/sheets/1`]: page({ name: "Проводка", stage: "wiring", estimate, model: [1, 0, 0] }),
    [`GET ${P}/sheets/2`]: page({ name: "Электрика", stage: "electrical", model: [1, 0, 0] }),
    ...routes,
  });
  beforeEach(() => { localStorage.setItem("tour:client", "seen"); location.hash = "#p1"; });

  it("a client sees the sketch and the questions, no tabs or estimate; the answers build and open the project", async () => {
    const user = userEvent.setup();
    const sent = first({}, { [`POST ${P}/wizard`]: { built: true, rebuilt: true } });
    render(<Viewer />);
    expect(await screen.findByText("Эскиз: Электрика")).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Листы" })).toBeNull();
    expect(screen.queryByText(/Смета/)).toBeNull();
    await user.click(await screen.findByRole("button", { name: /^Три фазы/ }));
    await user.click(screen.getByRole("button", { name: "Собрать проект" }));
    expect(await screen.findByRole("navigation", { name: "Листы" })).toBeInTheDocument();
    expect(sent.find((r) => r.path === `${P}/wizard`)?.body).toEqual({ answers: { panel_phases: 3 }, talk: expect.arrayContaining([{ who: "client", text: "Собрать проект" }]) });
    expect(localStorage.getItem("sketch:p1")).toBe("done");
  });

  it("a refusal stays in the chat and lets the project open without the answers", async () => {
    const user = userEvent.setup();
    first({}, { [`POST ${P}/wizard`]: fail(409, "проект уже собирается") });
    render(<Viewer />);
    await user.click(await screen.findByRole("button", { name: /^Одна фаза/ }));
    await user.click(screen.getByRole("button", { name: "Собрать проект" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/проект уже собирается/);
    await user.click(screen.getByRole("button", { name: "Открыть проект без этих ответов" }));
    expect(await screen.findByRole("navigation", { name: "Листы" })).toBeInTheDocument();
  });

  it("«?sketch» shows it to the studio; nothing is saved, the address is cleaned", async () => {
    const user = userEvent.setup();
    window.history.replaceState(null, "", "/?sketch#p1");
    const sent = first({ can: { ...can, review: true } });
    render(<Viewer />);
    expect(await screen.findByText("Просмотр: ответы не сохраняются")).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: /^Три фазы/ }));
    await user.click(screen.getByRole("button", { name: "Собрать проект" }));
    expect(await screen.findByRole("navigation", { name: "Листы" })).toBeInTheDocument();
    expect(sent.some((r) => r.method === "POST")).toBe(false);
    expect(window.location.search).toBe("");
    expect(localStorage.getItem("sketch:p1")).toBeNull();
  });

  it("after a reset the chat opens for the studio too, survives a reload, and its answers build the project", async () => {
    const user = userEvent.setup();
    const studio = { can: { ...can, review: true } };
    const sent = first({ ...studio, answers: { panel_phases: 1 } }, {
      [`POST ${P}/wizard/reset`]: () => { first2 = true; return { built: true, rebuilt: true }; },
      [`POST ${P}/wizard`]: { built: true, rebuilt: true },
      [`GET ${P}`]: () => project({ ...studio, answers: first2 ? {} : { panel_phases: 1 }, report: { questions: [phases], issues: [] } }),
    });
    let first2 = false;  // the answers are gone once the server has reset them
    const { unmount } = render(<Viewer />);
    await screen.findAllByRole("button", { name: "Сбросить настройки" });
    await act(() => new Promise((r) => setTimeout(r, 0)));
    await user.click(screen.getAllByRole("button", { name: "Сбросить настройки" })[0]);
    await user.click(screen.getByRole("button", { name: "Сбросить и пересчитать" }));
    expect(await screen.findByText("Эскиз: Электрика")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: /^Три фазы/ })).toBeInTheDocument();
    unmount();
    render(<Viewer />);
    await user.click(await screen.findByRole("button", { name: /^Три фазы/ }));
    await user.click(screen.getByRole("button", { name: "Собрать проект" }));
    expect(await screen.findByRole("navigation", { name: "Листы" })).toBeInTheDocument();
    expect(sent.find((r) => r.path === `${P}/wizard`)?.body).toEqual({ answers: { panel_phases: 3 }, talk: expect.arrayContaining([{ who: "client", text: "Собрать проект" }]) });
  });

  it("nothing to reset: the chat opens all the same, and may be left for the project", async () => {
    const user = userEvent.setup();
    const sent = first({ can: { ...can, review: true } }, { [`POST ${P}/wizard/reset`]: { built: false, rebuilt: false } });
    render(<Viewer />);
    await screen.findAllByRole("button", { name: "Сбросить настройки" });
    await act(() => new Promise((r) => setTimeout(r, 0)));
    await user.click(screen.getAllByRole("button", { name: "Сбросить настройки" })[0]);
    await user.click(screen.getByRole("button", { name: "Сбросить и пересчитать" }));
    await user.click(await screen.findByRole("button", { name: "К проекту" }));
    expect(await screen.findByRole("navigation", { name: "Листы" })).toBeInTheDocument();
    expect(screen.queryByTestId("sketch")).toBeNull();
    expect(sent.some((r) => r.path === `${P}/wizard`)).toBe(false);
  });

  it.each([
    ["the studio", { can: { ...can, review: true } }, null],
    ["a view code", { can: { choose_variant: false, answer: false, review: false } }, null],
    ["a client who answered before", { answers: { panel_phases: 3 } }, null],
    ["a client who finished the talk here", {}, "done"],
  ])("%s opens the project page as before", async (_who, over, mark) => {
    if (mark) localStorage.setItem("sketch:p1", mark);
    first(over);
    render(<Viewer />);
    expect(await screen.findByRole("button", { name: "Общие сведения" })).toBeInTheDocument();
    expect(screen.queryByTestId("sketch")).toBeNull();
  });
});

describe("Viewer: the rebuild in the background", () => {
  const BUILT = summary().built!;
  const card = (over = {}) => project({ report: { questions: [question()], issues: [] }, files: ["estimate.xlsx"], ...over });
  // GET of the card answers from a list: each read takes the next one, the last one stays
  const cards = (...list: ReturnType<typeof card>[]) => () => (list.length > 1 ? list.shift() : list[0]);
  const band = () => screen.queryByText(/Пересчитываем проект/);
  const reads = (sent: { path: string }[], path: string) => sent.filter((r) => r.path === path).length;

  beforeEach(() => { buildingPoll.every = 20; localStorage.setItem("sketch:p1", "done"); });
  afterEach(() => { buildingPoll.every = 2_500; });

  async function answer() {
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: "Вопросы: открытых 1" }));
    const drawer = screen.getByRole("dialog", { name: "Вопросы" });
    await user.type(within(drawer).getByRole("textbox", { name: "Ваш ответ" }), "2650");
    await user.click(within(drawer).getByRole("button", { name: "Сохранить" }));
  }

  it("queued: the band says the project is recalculated, the sheets stay; a new build reads them again", async () => {
    let done = false;
    const sent = serve({
      [`POST ${P}/answers`]: { built: false, rebuilt: true, queued: true },
      [`GET ${P}`]: () => card(done ? { built: BUILT + 60 } : { building: true }),
    });
    location.hash = "#p1";
    render(<Viewer />);
    await waitFor(() => expect(reads(sent, `${P}/sheets`)).toBe(1));
    await answer();
    await waitFor(() => expect(band()).toHaveAttribute("role", "status"));
    // Several reads of the card while it builds; the sheets are not read again yet
    await waitFor(() => expect(reads(sent, P)).toBeGreaterThan(4));
    expect(reads(sent, `${P}/sheets`)).toBe(1);
    expect(screen.getByRole("heading", { level: 1, name: "Общие сведения" })).toBeInTheDocument();
    done = true;
    await waitFor(() => expect(reads(sent, `${P}/sheets`)).toBe(2));
    await waitFor(() => expect(band()).toBeNull());
  });

  it("a project opened while it builds waits for it the same way", async () => {
    const sent = serve({ [`GET ${P}`]: cards(card({ building: true }), card({ building: true }), card({ building: true }), card({ built: BUILT + 60 })) });
    location.hash = "#p1";
    render(<Viewer />);
    await waitFor(() => expect(band()).toBeInTheDocument());
    await waitFor(() => expect(reads(sent, `${P}/sheets`)).toBe(2));
    await waitFor(() => expect(band()).toBeNull());
  });

  it("the build ended without a new build: the band goes, the sheets stay as they were", async () => {
    const sent = serve({ [`GET ${P}`]: cards(card({ building: true }), card({ building: true }), card()) });
    location.hash = "#p1";
    render(<Viewer />);
    await waitFor(() => expect(band()).toBeInTheDocument());
    await waitFor(() => expect(band()).toBeNull());
    expect(reads(sent, `${P}/sheets`)).toBe(1);
  });

  it("an answer without queued is built already: no band, no frequent reads", async () => {
    const sent = serve({ [`POST ${P}/answers`]: { built: true, rebuilt: false } });
    location.hash = "#p1";
    render(<Viewer />);
    await answer();
    await waitFor(() => expect(reads(sent, P)).toBe(2));
    await act(() => new Promise((r) => setTimeout(r, 150)));
    expect(reads(sent, P)).toBe(2);
    expect(band()).toBeNull();
  });

  it("network errors only miss a read; leaving the page stops the reads", async () => {
    let fails = true;
    const sent = serve({ [`GET ${P}`]: () => (sent.filter((r) => r.path === P).length > 1 && fails ? fail(502, "нет") : card({ building: true })) });
    location.hash = "#p1";
    const view = render(<Viewer />);
    await waitFor(() => expect(band()).toBeInTheDocument());
    await waitFor(() => expect(reads(sent, P)).toBeGreaterThan(3));
    expect(screen.queryByRole("alert")).toBeNull();
    fails = false;
    await waitFor(() => expect(reads(sent, P)).toBeGreaterThan(6));
    expect(band()).toBeInTheDocument();
    view.unmount();
    const before = reads(sent, P);
    await act(() => new Promise((r) => setTimeout(r, 150)));
    expect(reads(sent, P)).toBe(before);
  });

  it("another project stops the wait of the first one", async () => {
    const sent = serve({
      [`GET ${P}`]: card({ building: true }),
      "GET /api/projects/p2": project({ id: "p2", name: "dacha", title: "Дача" }),
      "GET /api/projects/p2/sheets": manifest(),
      "GET /api/projects/p2/sheets/0": page({ name: "План" }),
      "GET /api/projects/p2/sheets/1": page({ name: "Проводка", stage: "wiring", estimate }),
    });
    location.hash = "#p1";
    render(<Viewer />);
    await waitFor(() => expect(band()).toBeInTheDocument());
    await go("#p2");
    await waitFor(() => expect(band()).toBeNull());
    const before = reads(sent, P);
    await act(() => new Promise((r) => setTimeout(r, 150)));
    expect(reads(sent, P)).toBe(before);
  });
});
