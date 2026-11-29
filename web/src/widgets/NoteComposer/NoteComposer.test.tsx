import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { view } from "@/shared/store";
import { fail, stubApi } from "@/shared/testApi";
import { note } from "@/shared/testData";
import { NoteComposer } from "./index";

const draft = { key: "point:p1", sheet: "electrical", at: { plan: [1000, 2000] as [number, number] }, x: 40, y: 50 };

beforeEach(() => { view.set({ noteDraft: null, noteMode: false, pinned: null, selected: null }); });

// jsdom has no AnimationEvent but has WebkitAnimation styles: React listens to the prefixed event
const slidOut = (el: Element) => fireEvent(el, new Event("webkitAnimationEnd", { bubbles: true }));

describe("NoteComposer", () => {
  it("nothing until the notes mode clicks an element", () => {
    const { container } = render(<NoteComposer projectKey="p1" titleOf={() => "Розетка"} onCreated={() => {}} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("a panel of its own: what the note is on; Enter sends with the anchor, the card opens, the panel slides out", async () => {
    const user = userEvent.setup();
    const sent = stubApi({ "POST /api/projects/p1/notes": note({ id: "n9" }) });
    const onCreated = vi.fn();
    view.set({ noteDraft: draft });
    render(<NoteComposer projectKey="p1" titleOf={() => "Розетка · Кухня"} onCreated={onCreated} />);
    const panel = screen.getByRole("dialog", { name: "Новая заметка" });
    expect(panel).toHaveTextContent("Заметка к");
    expect(panel).toHaveTextContent("Розетка · Кухня");
    const field = screen.getByLabelText("Текст заметки");
    expect(field).toHaveFocus();
    await user.type(field, "Сдвинуть на 200 вправо{Enter}");
    expect(sent).toEqual([{ method: "POST", path: "/api/projects/p1/notes",
      body: { anchor_key: "point:p1", anchor_sheet: "electrical", anchor_at: { plan: [1000, 2000] }, text: "Сдвинуть на 200 вправо" } }]);
    expect(onCreated).toHaveBeenCalledWith(expect.objectContaining({ id: "n9" }));
    expect(view.get().noteDraft).toBeNull();
    // Sliding out it takes no input; gone at the end of the animation
    expect(panel).toHaveAttribute("inert");
    slidOut(panel);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("Shift+Enter is a new line; a refusal stays with the server's text; Esc is «Отмена»", async () => {
    const user = userEvent.setup();
    stubApi({ "POST /api/projects/p1/notes": fail(422, "anchor_key: элемента «point:p1» нет на чертеже последней сборки") });
    view.set({ noteDraft: draft });
    render(<NoteComposer projectKey="p1" titleOf={() => "Розетка"} onCreated={() => {}} />);
    const field = screen.getByRole("textbox");
    await user.type(field, "раз{Shift>}{Enter}{/Shift}два");
    expect(field).toHaveValue("раз\nдва");
    await user.click(screen.getByRole("button", { name: "Отправить" }));
    expect(await screen.findByText(/нет на чертеже последней сборки/)).toBeInTheDocument();
    expect(view.get().noteDraft).not.toBeNull();
    // Esc anywhere, the canvas too: only the draft closes, the card at the object does not see it
    const other = vi.fn();
    window.addEventListener("keydown", other);
    fireEvent.keyDown(document.body, { key: "Escape" });
    window.removeEventListener("keydown", other);
    expect(other).not.toHaveBeenCalled();
    expect(view.get().noteDraft).toBeNull();
  });

  it("the anchor is locked: the selection while writing keeps the draft and the text; × frees it", async () => {
    const user = userEvent.setup();
    view.set({ noteMode: true, noteDraft: draft });
    render(<NoteComposer projectKey="p1" titleOf={(k) => k} onCreated={() => {}} />);
    await user.type(screen.getByRole("textbox"), "сдвинуть");
    // What the canvas does on a click while the panel is open: selects and pins a card
    act(() => view.set({ pinned: "wall:kitchen.w1", selected: new Set(["wall:kitchen.w1"]) }));
    expect(view.get().noteDraft).toBe(draft);
    expect(screen.getByRole("textbox")).toHaveValue("сдвинуть");
    expect(screen.getByRole("dialog")).toHaveTextContent("point:p1");
    await user.click(screen.getByRole("button", { name: "Закрыть" }));
    // Freed: what was selected while writing goes, the next click picks a new element
    expect(view.get()).toMatchObject({ noteMode: true, noteDraft: null, pinned: null, selected: null });
  });

  it("«Отмена» closes it; a new draft while sliding out opens a clean panel", async () => {
    const user = userEvent.setup();
    view.set({ noteDraft: draft });
    render(<NoteComposer projectKey="p1" titleOf={(k) => k} onCreated={() => {}} />);
    await user.type(screen.getByRole("textbox"), "текст");
    await user.click(screen.getByRole("button", { name: "Отмена" }));
    expect(view.get().noteDraft).toBeNull();
    act(() => view.set({ noteDraft: { ...draft, key: "wall:kitchen.w2", x: 90 } }));
    const panel = screen.getByRole("dialog");
    expect(panel).not.toHaveAttribute("inert");
    expect(panel).toHaveTextContent("wall:kitchen.w2");
    expect(screen.getByRole("textbox")).toHaveValue("");
  });
});
