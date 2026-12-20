import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { PageIndex } from "@/shared/page";
import { resetSelection, view } from "@/shared/store";
import { COLORS, stackKeys, wiringPage } from "./mock";
import { MAX_ROWS, PickList } from "./index";

const page = wiringPage();
const index = new PageIndex(page);

const show = (n: number, held: boolean) => act(() => view.set({ hover: stackKeys(n)[0], pick: { keys: stackKeys(n), x: 10, y: 10, held } }));

beforeEach(() => { resetSelection(); view.set({ cables: true }); });

describe("PickList", () => {
  it("at the cursor: the lines closest first, the first lit, a click chooses", () => {
    render(<div><PickList index={index} page={page} colors={COLORS} onPick={vi.fn()} /></div>);
    expect(screen.queryByRole("group")).toBeNull();
    show(4, false);
    expect(screen.getByText("Здесь 4 линии")).toBeInTheDocument();
    expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "12К3 → Розетка, КухняQF4 · 3×2,5 · 4,2 м", "13К3 → Розетка, КухняQF4 · 3×2,5 · 5,8 м",
      "Выключатель 4 → Светильник 9, КоридорQF3", "Щит → Варочная панель, КухняQF8",
    ]);
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText("Нажмите, чтобы выбрать")).toBeInTheDocument();
  });

  it("a hint pinned from elsewhere ends the choice: it does not come back on ×", () => {
    view.set({ pinned: "wire:w12" });
    render(<PickList index={index} page={page} onPick={vi.fn()} />);
    show(4, true);
    expect(screen.queryByRole("group")).toBeNull();
    expect(view.get().pick).toBeNull();
    act(() => view.set({ pinned: null }));
    expect(screen.queryByRole("group")).toBeNull();
  });

  it("held: a row under the cursor lights its line, a click pins it", async () => {
    const onPick = vi.fn();
    render(<PickList index={index} page={page} colors={COLORS} onPick={onPick} />);
    show(4, true);
    const row = screen.getByRole("button", { name: /Светильник 9/ });
    expect(screen.getAllByRole("button")).toHaveLength(4);
    await userEvent.hover(row);
    expect(view.get().hover).toBe("wire:w7");
    await userEvent.click(row);
    expect(onPick).toHaveBeenCalledWith("wire:w7");
  });

  it("held: arrows go through the rows round the end, Enter pins, Esc closes", async () => {
    const onPick = vi.fn();
    render(<PickList index={index} page={page} onPick={onPick} />);
    show(3, true);
    await userEvent.keyboard("{ArrowDown}");
    expect(view.get().hover).toBe("wire:w13");
    await userEvent.keyboard("{ArrowUp}{ArrowUp}");
    expect(view.get().hover).toBe("wire:w7");
    await userEvent.keyboard("{Enter}");
    expect(onPick).toHaveBeenCalledWith("wire:w7");
    await userEvent.keyboard("{Escape}");
    expect(view.get()).toMatchObject({ pick: null, hover: null });
  });

  it("held: a press outside closes it", async () => {
    render(<div><button type="button">рядом</button><PickList index={index} page={page} onPick={vi.fn()} /></div>);
    show(2, true);
    await userEvent.click(screen.getByText("Здесь 2 линии"));
    expect(view.get().pick).not.toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "рядом" }));
    expect(view.get().pick).toBeNull();
  });

  it(`more than ${MAX_ROWS}: the rest behind "N more"`, async () => {
    render(<PickList index={index} page={page} onPick={vi.fn()} />);
    show(8, true);
    expect(screen.getAllByRole("listitem")).toHaveLength(MAX_ROWS);
    await userEvent.click(screen.getByRole("button", { name: "ещё 2" }));
    expect(screen.getAllByRole("listitem")).toHaveLength(8);
  });

  it("the simple mode: names only", () => {
    view.set({ cables: false });
    render(<PickList index={index} page={page} onPick={vi.fn()} />);
    show(2, false);
    expect(screen.queryByText(/QF4/)).toBeNull();
    expect(screen.getAllByText("К3 → Розетка, Кухня")).toHaveLength(2);
  });
});
