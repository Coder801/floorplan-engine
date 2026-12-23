import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { PageIndex } from "@/shared/page";
import { resetSelection, view } from "@/shared/store";
import { page } from "@/shared/testData";
import { boxData } from "@/widgets/BoxScheme/mock";
import { routeCards } from "@/widgets/CableRoute/mock";
import { drop, spot } from "@/widgets/FixingBinding/mock";
import { hallSwitch } from "@/widgets/SpliceScheme/mock";
import { Tip, withDots } from "./index";

const index = new PageIndex(page({
  stage: "wiring",
  objects: {
    "point:s1": { title: "Розетка 3", rows: [["Группа", "QF4"]], block: { posts: 1, x: 400, y: 300, wall: "elevation:k.w1" } },
    "box:b1": { title: "Коробка К1", rows: [["Типоразмер", "100×100"]], box: boxData(), brief: { title: "Коробка К1", rows: [] } },
    "box:b2": { title: "Коробка К2", rows: [["Типоразмер", "100×100"]] },
    "point:p3": { title: "Вимикач", rows: [] },
    "point:sw": { title: "Вимикач · № 59", rows: [["З'єднання", "Wago 3×413, глиб. ≥60"]], splice: hallSwitch() },
    "fix:k.ceiling.Р3.2": { title: "Кріплення Р3.2 — Кухня, стеля", rows: [["Де", "X 800 від 1.A, Y 1450 від 1.B"]], fixing: spot() },
    "clamp:k.w3.1200": { title: "Спуск по стіні 1.C — Кухня", rows: [], fixing: drop() },
    "led_strip:L1": { title: "LED · L1", rows: [["Блок питания", "60 Вт, 24 В, в щите, загрузка 70 %"]] },
    "wire:w1": { title: "Линия QF4", rows: [["Кабель", "3×2,5"], ["Длина", "12 м"]], brief: { title: "Линия QF4", rows: [["Откуда", "щит"]] } },
  },
}));

beforeEach(() => { resetSelection(); });

describe("Tip", () => {
  it("follows the cursor with the card of the object under it", () => {
    const { container } = render(<div><Tip index={index} /></div>);
    expect(container.firstElementChild).toBeEmptyDOMElement();
    act(() => view.set({ tip: { key: "wire:w1", x: 20, y: 30 } }));
    expect(screen.getByText("Линия QF4")).toBeInTheDocument();
    expect(screen.getByText("3×2,5")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("hovered point: its frame on the wall too, no buttons", () => {
    view.set({ tip: { key: "point:s1", x: 0, y: 0 } });
    render(<div><Tip index={index} /></div>);
    expect(screen.getByRole("img", { name: "Рамка на стене: постов 1, 86 × 86 мм, 400 мм от начала стены, 300 мм от пола" })).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("«Спросить ассистента»: only pinned and only with onAsk; the click gives the pinned key", async () => {
    const onAsk = vi.fn();
    view.set({ tip: { key: "wire:w1", x: 0, y: 0 } });
    const { rerender } = render(<Tip index={index} onAsk={onAsk} />);
    expect(screen.queryByRole("button", { name: "Спросить ассистента" })).toBeNull();  // at the cursor: no
    act(() => view.set({ tip: null, pinned: "wire:w1" }));
    await userEvent.click(screen.getByRole("button", { name: "Спросить ассистента" }));
    expect(onAsk).toHaveBeenCalledWith("wire:w1");
    expect(view.get().pinned).toBe("wire:w1");  // the object stays pinned
    rerender(<Tip index={index} />);  // the studio, the installer, the assistant off
    expect(screen.queryByRole("button", { name: "Спросить ассистента" })).toBeNull();
  });

  it("pinned: the socket frame and a way to its wall; × and Esc unpin", async () => {
    const onWall = vi.fn();
    view.set({ pinned: "point:s1", selected: new Set(["point:s1"]) });
    render(<Tip index={index} onWall={onWall} />);
    expect(screen.getByRole("img", { name: /Рамка на стене: постов 1/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Развёртка стены" }));
    expect(onWall).toHaveBeenCalledWith("elevation:k.w1");
    await userEvent.click(screen.getByRole("button", { name: "Закрыть подсказку" }));
    expect(view.get()).toMatchObject({ pinned: null, selected: null });
    act(() => view.set({ pinned: "point:s1" }));
    await userEvent.keyboard("{Escape}");
    expect(view.get().pinned).toBeNull();
  });

  it("rough-in: hovered — the card of the build, pinned — also where to shoot; a wall drop opens its wall", async () => {
    view.set({ tip: { key: "fix:k.ceiling.Р3.2", x: 0, y: 0 } });
    const { unmount } = render(<Tip index={index} />);
    expect(screen.getByText("X 800 від 1.A, Y 1450 від 1.B")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Как крепить" })).toBeNull();
    act(() => view.set({ pinned: "fix:k.ceiling.Р3.2", tip: null }));
    expect(screen.getByText("Площадок: 2, кабелей на них: 3 + 2")).toBeInTheDocument();
    unmount();
    const onWall = vi.fn();
    view.set({ pinned: "clamp:k.w3.1200" });
    render(<Tip index={index} onWall={onWall} />);
    await userEvent.click(screen.getByRole("button", { name: "Развёртка стены 1.C" }));
    expect(onWall).toHaveBeenCalledWith("elevation:kitchen.w3");
  });

  it("pinned box: the scheme of its cables, a row opens its target; hovered — only the card", async () => {
    view.set({ tip: { key: "box:b1", x: 0, y: 0 } });
    render(<Tip index={index} />);
    expect(screen.getByText("Коробка К1")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: /Схема коробки/ })).toBeNull();
    act(() => view.set({ pinned: "box:b1" }));
    expect(screen.getByRole("group", { name: "Схема коробки К1: кабелей из неё — 4" })).toBeInTheDocument();
    expect(screen.getByText("3×1,5 · 1,6 м")).toBeInTheDocument();
    // The point is on this sheet, the next box К2 is not
    expect(screen.queryByRole("button", { name: /К2/ })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /Вимикач, Коридор/ }));
    expect(view.get().pinned).toBe("point:p3");
    expect(view.get().selected).toEqual(new Set(["point:p3"]));
  });

  it("a point with joints: the flush box scheme pinned, at the cursor only where asked", async () => {
    view.set({ tip: { key: "point:sw", x: 0, y: 0 } });
    const { rerender } = render(<Tip index={index} />);
    expect(screen.getByText("Wago 3×413, глиб. ≥60")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: /Схема подрозетника/ })).toBeNull();
    rerender(<Tip index={index} hoverSplice />);
    expect(screen.getByRole("group", { name: "Схема подрозетника: соединений — 3" })).toBeInTheDocument();
    act(() => view.set({ pinned: "point:sw", tip: null }));
    rerender(<Tip index={index} canOpen={(o) => o === "wire:w1" || o === "wire:wire_39"} />);
    // A row opens its line, as a click on it on the sheet
    await userEvent.click(screen.getByRole("button", { name: /Світильник точковий/ }));
    expect(view.get().pinned).toBe("wire:wire_39");
  });

  it("a box of an older build: the card as before, no scheme", () => {
    view.set({ pinned: "box:b2" });
    render(<Tip index={index} />);
    expect(screen.getByText("100×100")).toBeInTheDocument();
    expect(screen.queryByRole("group")).toBeNull();
  });

  it("an LED strip: rows as paragraphs, label above its value; other cards stay in two columns", () => {
    view.set({ tip: { key: "led_strip:L1", x: 0, y: 0 } });
    const { container, rerender } = render(<Tip index={index} />);
    expect(screen.getByText("60 Вт, 24 В, в щите, загрузка 70 %")).toBeInTheDocument();
    expect(container.querySelector("dl")?.className).toMatch(/paragraphs/);
    act(() => view.set({ tip: { key: "wire:w1", x: 0, y: 0 } }));
    rerender(<Tip index={index} />);
    expect(container.querySelector("dl")?.className ?? "").not.toMatch(/paragraphs/);
  });

  it("group names in the values get a dot of their colour, whole words only", () => {
    expect(withDots("QF4", {})).toBe("QF4");
    const { container } = render(<p>{withDots("группа QF4 · QF41 · QF1", { QF4: "#f00", QF1: "#0f0" })}</p>);
    const dots = [...container.querySelectorAll("i")].map((d) => (d as HTMLElement).style.background);
    expect(dots).toEqual(["rgb(255, 0, 0)", "rgb(0, 255, 0)"]);
    expect(container.textContent).toBe("группа QF4 · QF41 · QF1");
  });

  it("an unknown object gets its kind and id", () => {
    view.set({ tip: { key: "box:K3", x: 0, y: 0 } });
    render(<Tip index={index} />);
    expect(screen.getByText(/· K3/)).toBeInTheDocument();
  });

  it("a pinned line the boxes reach: Route from the panel opens the dialog; a line with no box — no button", async () => {
    const user = userEvent.setup();
    const routes = new PageIndex(page({ stage: "wiring", objects: routeCards() }));
    view.set({ pinned: "wire:wire_12" });
    render(<Tip index={routes} />);
    await user.click(screen.getByRole("button", { name: "Маршрут от щита" }));
    const dialog = screen.getByRole("dialog", { name: "Маршрут: ЩР → Розетка, Балкон" });
    expect(within(dialog).getByText("К2")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Закрыть" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    act(() => view.set({ pinned: "wire:wire_20" }));
    expect(screen.queryByRole("button", { name: "Маршрут от щита" })).toBeNull();
  });
});
