import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { view } from "@/shared/store";
import { NoteMode } from "./index";

beforeEach(() => { view.set({ noteMode: false, noteDraft: null, pinned: null }); });

describe("NoteMode", () => {
  it("the toggle and the key C turn the mode on and off; the pinned hint goes", async () => {
    const user = userEvent.setup();
    view.set({ pinned: "wire:wire_1" });
    render(<NoteMode />);
    const button = screen.getByRole("button", { name: "+ Заметка" });
    await user.click(button);
    expect(button).toHaveAttribute("aria-pressed", "true");
    expect(view.get()).toMatchObject({ noteMode: true, pinned: null });
    await user.keyboard("c");
    expect(view.get().noteMode).toBe(false);
    await user.keyboard("C");
    expect(view.get().noteMode).toBe(true);
  });

  it("Esc closes the composer first, then leaves the mode; typing in a field is not C", async () => {
    const user = userEvent.setup();
    render(<><NoteMode /><input aria-label="поле" /></>);
    view.set({ noteMode: true, noteDraft: { key: "point:p1", sheet: "plan", at: { plan: [0, 0] }, x: 0, y: 0 } });
    await user.keyboard("{Escape}");
    expect(view.get()).toMatchObject({ noteMode: true, noteDraft: null });
    await user.keyboard("{Escape}");
    expect(view.get().noteMode).toBe(false);
    await user.type(screen.getByLabelText("поле"), "c");
    expect(view.get().noteMode).toBe(false);
  });
});
