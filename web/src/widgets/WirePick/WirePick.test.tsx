import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { resetSelection, view } from "@/shared/store";
import { WirePick } from "./index";
import { COLORS, KEYS, stackIndex } from "./mock";

const index = stackIndex();

beforeEach(() => { resetSelection(); view.set({ cables: true }); });

describe("WirePick", () => {
  it("lists the cables under the cursor with their group colour", () => {
    const { container } = render(<div><WirePick index={index} colors={COLORS} /></div>);
    expect(container.firstElementChild).toBeEmptyDOMElement();
    act(() => view.set({ wirePick: { keys: KEYS, x: 20, y: 30 } }));
    const rows = screen.getAllByRole("menuitem");
    expect(rows.map((r) => r.textContent)).toEqual([
      "QF1: К1 → Светильник, Кухня", "QF1: К1 → Бра, Кухня", "QF4: К2 → Розетка, Кухня",
    ]);
    expect((rows[2].firstElementChild as HTMLElement).style.background).toBe("rgb(43, 123, 217)");
  });

  it("lights a cable on hover and selects its whole line on click", async () => {
    render(<WirePick index={index} colors={COLORS} />);
    act(() => view.set({ wirePick: { keys: KEYS, x: 20, y: 30 } }));
    await userEvent.hover(screen.getByText("QF1: К1 → Бра, Кухня"));
    expect(view.get().hover).toBe("wire:w2");
    await userEvent.click(screen.getByText("QF4: К2 → Розетка, Кухня"));
    const s = view.get();
    expect(s.pinned).toBe("wire:w3");
    expect([...s.selected!]).toEqual(["wire:w3", "point:s1", "box:b2", "wire:w9"]);
    expect(s.neighbors?.has("wire:w9")).toBe(true);
    expect(s.wirePick).toBeNull();
  });

  it("stays open when the pointer leaves it, only the cable dims", async () => {
    render(<WirePick index={index} />);
    act(() => view.set({ wirePick: { keys: KEYS, x: 20, y: 30 } }));
    await userEvent.hover(screen.getByText("QF1: К1 → Бра, Кухня"));
    await userEvent.unhover(screen.getByRole("menu"));
    expect(view.get().hover).toBeNull();
    expect(screen.getByRole("menu")).toBeInTheDocument();
  });

  it("shows short titles in the simple mode", () => {
    view.set({ cables: false });
    render(<WirePick index={index} />);
    act(() => view.set({ wirePick: { keys: KEYS, x: 20, y: 30 } }));
    expect(screen.getAllByRole("menuitem")[0].textContent).toBe("Кухня: к светильнику");
  });
});
