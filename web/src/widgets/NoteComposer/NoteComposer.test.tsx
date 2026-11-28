import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { view } from "@/shared/store";
import { fail, stubApi } from "@/shared/testApi";
import { note } from "@/shared/testData";
import { NoteComposer } from "./index";
import { composerPlace } from "./place";

const draft = { key: "point:p1", sheet: "electrical", at: { plan: [1000, 2000] as [number, number] }, x: 40, y: 50 };

beforeEach(() => { view.set({ noteDraft: null }); });

describe("NoteComposer", () => {
  it("nothing until the notes mode clicks an element", () => {
    const { container } = render(<NoteComposer projectKey="p1" titleOf={() => "Розетка"} onCreated={() => {}} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("Enter sends the note with its anchor; the card opens and the field goes", async () => {
    const user = userEvent.setup();
    const sent = stubApi({ "POST /api/projects/p1/notes": note({ id: "n9" }) });
    const onCreated = vi.fn();
    view.set({ noteDraft: draft });
    render(<NoteComposer projectKey="p1" titleOf={() => "Розетка · Кухня"} onCreated={onCreated} />);
    const field = screen.getByLabelText("Заметка — Розетка · Кухня");
    expect(field).toHaveFocus();
    await user.type(field, "Сдвинуть на 200 вправо{Enter}");
    expect(sent).toEqual([{ method: "POST", path: "/api/projects/p1/notes",
      body: { anchor_key: "point:p1", anchor_sheet: "electrical", anchor_at: { plan: [1000, 2000] }, text: "Сдвинуть на 200 вправо" } }]);
    expect(onCreated).toHaveBeenCalledWith(expect.objectContaining({ id: "n9" }));
    expect(view.get().noteDraft).toBeNull();
  });

  it("Shift+Enter is a new line; a refusal stays with the server's text; Esc closes", async () => {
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
    await user.type(field, "{Escape}");
    expect(view.get().noteDraft).toBeNull();
  });

  it("stands right and below the click, inside the area", () => {
    expect(composerPlace({ x: 40, y: 50 }, 1000, 800)).toEqual({ left: 52, top: 62 });
    expect(composerPlace({ x: 990, y: 790 }, 1000, 800)).toEqual({ left: 692, top: 572 });
  });
});
