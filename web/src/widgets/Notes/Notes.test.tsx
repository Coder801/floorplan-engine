import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { view } from "@/shared/store";
import { stubApi } from "@/shared/testApi";
import { project } from "@/shared/testData";
import { Notes } from "./index";
import { note, noteMessage } from "@/shared/testData";
import { NOTES, noteList } from "./mock";

const titles: Record<string, string> = { "point:p1": "Розетка · Кухня", "wall:kitchen.w1": "Кухня — стена 1" };
const studio = project({ id: "p1", can: { choose_variant: true, answer: true, review: true, note: true } });

function panel(over: Partial<Parameters<typeof Notes>[0]> = {}) {
  const props = {
    project: studio, list: noteList(), error: null, onReload: vi.fn(), place: { stage: "electrical", wall: null },
    titleOf: (k: string) => titles[k] ?? k, onShow: vi.fn(),
    drafts: {}, onDraft: vi.fn(), ...over,
  };
  return { ...props, ...render(<Notes {...props} />) };
}

const rows = () => screen.getAllByRole("button", { expanded: false }).filter((b) => /^\d/.test(b.textContent ?? ""));

beforeEach(() => { view.set({ noteOpen: null, notesClosed: false }); });

describe("Notes", () => {
  it("live notes by number, waiting first; closed hidden until asked; the count of what waits", async () => {
    const user = userEvent.setup();
    panel();
    expect(screen.getByText(/ждут вашего решения/)).toHaveTextContent("1 ждут вашего решения");
    expect(rows().map((r) => r.textContent?.match(/^\d+/)?.[0])).toEqual(["1", "2", "3", "5"]);
    expect(rows()[3]).toHaveTextContent("элемента больше нет");
    expect(rows()[2]).toHaveTextContent("ждёт перерисовки");
    expect(rows()[0]).toHaveTextContent("ждёт вас");  // waiting and not waiting mixed: the badge tells them apart
    await user.click(screen.getByLabelText("Показать закрытые"));
    expect(view.get().notesClosed).toBe(true);
    expect(rows()).toHaveLength(5);
  });

  it("no «ждёт вас» when every live note waits for you: it would tell nothing apart", () => {
    const all = NOTES.filter((n) => n.id === "n1" || n.id === "n4");
    panel({ list: noteList(all) });
    expect(rows()[0]).not.toHaveTextContent("ждёт вас");
  });

  it("filters: this sheet, open, mine", async () => {
    const user = userEvent.setup();
    panel();
    await user.click(screen.getByRole("radio", { name: "Этот лист" }));
    expect(rows().map((r) => r.textContent?.match(/^\d+/)?.[0])).toEqual(["1", "5"]);
    await user.click(screen.getByRole("radio", { name: "Все" }));
    await user.click(screen.getByLabelText("Мои"));
    expect(rows().map((r) => r.textContent?.match(/^\d+/)?.[0])).toEqual(["1", "2", "5"]);
  });

  it("a row opens the note card (a pin click too); «Показать на чертеже» goes to the pin", async () => {
    const user = userEvent.setup();
    stubApi({ "GET /api/projects/p1/threads/n3": { ...NOTES[2], previous: [] } });
    const { onShow } = panel();
    await user.click(rows()[2]);
    expect(view.get().noteOpen).toBe("n3");
    const card = screen.getByRole("button", { expanded: true }).parentElement!;
    expect(await within(card).findByText("Правка уже в модели — на чертеже появится после перерисовки.")).toBeInTheDocument();
    expect(within(card).getByText("electrical.yaml: points.p1.height 300 → 900")).toBeInTheDocument();
    expect(within(card).queryByRole("textbox")).not.toBeInTheDocument();  // applied only reads
    await user.click(within(card).getByRole("button", { name: "Показать на чертеже" }));
    expect(onShow).toHaveBeenCalledWith(expect.objectContaining({ id: "n3" }));
  });

  it("the author sees their applied note as accepted, waiting for the redraw", async () => {
    stubApi({ "GET /api/projects/p1/threads/n3": { ...NOTES[2], previous: [] } });
    view.set({ noteOpen: "n3" });
    panel({ project: project({ id: "p1", can: { choose_variant: false, answer: true, review: false, note: true } }) });
    expect(await screen.findByText("Заметка принята — появится на чертеже после перерисовки.")).toBeInTheDocument();
  });

  it("the studio accepts a note — the AI edits", async () => {
    const user = userEvent.setup();
    const sent = stubApi({
      "GET /api/projects/p1/threads/n1": { ...NOTES[0], previous: [] },
      "POST /api/projects/p1/threads/n1/accept": { ...NOTES[0], state: "checking" },
    });
    view.set({ noteOpen: "n1" });
    panel();
    await user.click(await screen.findByRole("button", { name: "Внести в проект" }));
    expect(sent.at(-1)).toMatchObject({ method: "POST", path: "/api/projects/p1/threads/n1/accept", body: { message_id: "nm1" } });
    expect(await screen.findByText("ИИ правит модель по заметке…")).toBeInTheDocument();
  });

  it("an open note reads as a chat: others on the left with a name, mine on the right; Enter sends", async () => {
    const user = userEvent.setup();
    const talk = note({ messages: [
      noteMessage({ id: "a", author_label: "Иван", role: "client", text: "Сдвиньте розетку на 200 вправо", mine: false }),
      noteMessage({ id: "b", author_label: "Олег", role: "designer", text: "А высоту оставить?", mine: true }),
    ] });
    const sent = stubApi({
      "GET /api/projects/p1/threads/n1": { ...talk, previous: [] },
      "POST /api/projects/p1/threads/n1/messages": talk,
    });
    view.set({ noteOpen: "n1" });
    const { onDraft } = panel({ list: noteList([talk]), drafts: { "note:n1": "Да, 300" } });
    const feed = await screen.findByRole("list", { name: "Обсуждение" });
    const [theirs, mine] = within(feed).getAllByRole("listitem");
    expect(theirs).toHaveTextContent("Иван · заказчик");
    expect(mine).not.toHaveTextContent("Олег");
    expect(mine.className).toMatch(/mine/);
    await user.type(screen.getByRole("textbox", { name: "Сообщение" }), "{Enter}");
    expect(sent.at(-1)).toMatchObject({ method: "POST", path: "/api/projects/p1/threads/n1/messages", body: { text: "Да, 300" } });
    expect(onDraft).toHaveBeenLastCalledWith("note:n1", "");
  });

  it("loading, a failed read with retry, no notes yet", async () => {
    const user = userEvent.setup();
    const { rerender, onReload } = panel({ list: null });
    expect(screen.getByText("Загружаю заметки…")).toBeInTheDocument();
    const props = { project: studio, onReload, place: { stage: null, wall: null }, titleOf: String, onShow: vi.fn(), drafts: {}, onDraft: vi.fn() };
    rerender(<Notes {...props} list={null} error="500: ошибка" />);
    await user.click(screen.getByRole("button", { name: "Повторить" }));
    expect(onReload).toHaveBeenCalled();
    rerender(<Notes {...props} list={noteList([])} error={null} />);
    expect(screen.getByText(/Заметок пока нет/)).toBeInTheDocument();
  });
});
