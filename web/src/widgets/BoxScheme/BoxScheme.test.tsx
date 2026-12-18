import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { resetSelection, view } from "@/shared/store";
import { BoxScheme } from "./index";
import { boxData, COLORS, crossBox, lightBox, manyOuts, twoGangBox } from "./mock";

beforeEach(() => resetSelection());

describe("BoxScheme", () => {
  it("draws the feed and a row per cable out: number, where, cable, length; another group shows it", () => {
    const { container } = render(<BoxScheme box={boxData()} colors={COLORS} />);
    const scheme = screen.getByRole("group", { name: "Схема коробки К1: кабелей из неё — 4" });
    expect(within(scheme).getByText("ЩР")).toBeInTheDocument();
    expect(within(scheme).getByText("QF1 · 3×1,5 · 3,9 м")).toBeInTheDocument();
    expect(within(scheme).getByText("Вимикач, Коридор")).toBeInTheDocument();
    expect(within(scheme).getByText("3")).toBeInTheDocument();
    expect(within(scheme).getByText("3×1,5 · 1,6 м")).toBeInTheDocument();
    expect(within(scheme).getByText("QF5 · 3×2,5 · 3 м")).toBeInTheDocument();
    expect(within(scheme).getByText("К2")).toBeInTheDocument();
    expect(container.querySelector("svg text")).toHaveTextContent("К1");
    // The feed and four cables out, in the group colours
    const paths = [...container.querySelectorAll("path")];
    expect(paths).toHaveLength(5);
    expect(paths[0]).toHaveStyle({ stroke: COLORS.QF1 });
    expect(paths[4]).toHaveStyle({ stroke: COLORS.QF5 });
  });

  it("without a feed: says so and draws only the cables out", () => {
    const { container } = render(<BoxScheme box={boxData({ in: null })} />);
    expect(screen.getByText("откуда питание — не указано")).toBeInTheDocument();
    expect(container.querySelectorAll("path")).toHaveLength(4);
    // The box group is then the first cable's: the cable of another group still shows it
    expect(screen.getByText("QF5 · 3×2,5 · 3 м")).toBeInTheDocument();
  });

  it("ten cables out: a row each, a point without a number gets no number", () => {
    render(<BoxScheme box={manyOuts()} />);
    const rows = screen.getAllByRole("listitem");
    expect(rows).toHaveLength(10);
    expect(rows[7].textContent).toBe("Розетка, Балкон3×1,5 · 6,5 м");
    expect(within(rows[9]).getByText("14")).toBeInTheDocument();
  });

  it("the simple mode: where the cables go, without groups, cables and lengths", () => {
    render(<BoxScheme box={boxData()} brief />);
    expect(screen.getByText("Розетка, Зал")).toBeInTheDocument();
    expect(screen.queryByText(/3×1,5/)).toBeNull();
    expect(screen.queryByText(/QF/)).toBeNull();
  });

  it("a row under the cursor lights its cable and target, a click opens the target", async () => {
    const onOpen = vi.fn();
    const canOpen = (k: string) => k !== "board";
    const { unmount } = render(<BoxScheme box={boxData()} onOpen={onOpen} canOpen={canOpen} />);
    // The panel cannot be opened: the feed is not a button
    expect(screen.queryByRole("button", { name: /ЩР/ })).toBeNull();
    const next = screen.getByRole("button", { name: /К2/ });
    const user = userEvent.setup();
    await user.hover(next);
    expect(view.get().lit).toEqual(new Set(["wire:wire_9", "box:box_2"]));
    await user.unhover(next);
    expect(view.get().lit).toBeNull();
    await user.click(next);
    expect(onOpen).toHaveBeenCalledWith("box:box_2");
    expect(view.get().lit).toBeNull();
    await user.hover(screen.getByRole("button", { name: /Розетка, Зал/ }));
    unmount();
    expect(view.get().lit).toBeNull();
  });

  it("the core joints: a row per sleeve, the ends by colour and number; a row lights its cables", async () => {
    render(<BoxScheme box={lightBox()} colors={COLORS} />);
    expect(screen.getByText("Соединения жил")).toBeInTheDocument();
    expect(screen.getByTitle("фаза")).toHaveTextContent("L");
    expect(screen.getAllByRole("img", { name: "коричневый ввода" })).toHaveLength(1);
    expect(screen.getByRole("img", { name: "коричневый к К2" })).toBeInTheDocument();
    // The blue core to the switch is its switched phase: brown heat shrink
    expect(screen.getByRole("img", { name: "синий к №3 · термоусадка: коричневый" })).toBeInTheDocument();
    // A one-gang switch: no key number
    expect(screen.getByText("Клавиша — выключатель №3")).toBeInTheDocument();
    const user = userEvent.setup();
    await user.hover(screen.getByText("Клавиша — выключатель №3"));
    expect(view.get().lit).toEqual(new Set(["wire:wire_2", "wire:wire_3"]));
    await user.unhover(screen.getByText("Клавиша — выключатель №3"));
    expect(view.get().lit).toBeNull();
  });

  it("two keys, assumed; the spare cores to insulate and the warnings", () => {
    render(<BoxScheme box={twoGangBox()} />);
    expect(screen.getByText("Клавиша 1 — выключатель №3")).toBeInTheDocument();
    expect(screen.getByText("Клавиша 2 — выключатель №3")).toBeInTheDocument();
    expect(screen.getAllByTitle(/допущение/)).toHaveLength(2);
    expect(screen.getByText("Изолировать")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "жёлто-зелёный к №7" })).toBeInTheDocument();
    expect(screen.getByText("Выключатель с этой линии и его свет — в разных коробках: отходящую фазу здесь не развести")).toBeInTheDocument();
  });

  it("light from three places: each switch on two cables, the travellers into the intermediate switch and out of it", async () => {
    render(<BoxScheme box={crossBox()} />);
    expect(screen.getByText("Вимикач перехресний, Зал")).toBeInTheDocument();
    expect(screen.getByText("2×(2×1,5) · 3 м")).toBeInTheDocument();
    expect(screen.getByTitle("перекидной 1")).toHaveTextContent("T1");
    expect(screen.getByTitle("перекидной 2 за перекрёстным")).toHaveTextContent("T2'");
    expect(screen.getByText("Перекидной 1 — выключатель №3")).toBeInTheDocument();
    expect(screen.getByText("Перекидной 1 за перекрёстным — выключатель №3")).toBeInTheDocument();
    // The ends name the cable of the line; a blue core as a traveller gets brown heat shrink
    expect(screen.getByRole("img", { name: "коричневый к №5, кабель 1" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "синий к №5, кабель 2 · термоусадка: коричневый" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "синий к №3, кабель 1" })).toBeInTheDocument();
    // A row lights the line once, whichever of its cables
    const user = userEvent.setup();
    await user.hover(screen.getByText("Перекидной 1 за перекрёстным — выключатель №3"));
    expect(view.get().lit).toEqual(new Set(["wire:wire_4", "wire:wire_7"]));
  });

  it("a traveller with two intermediate switches names its pair", () => {
    const box = crossBox();
    const joints = box.wires!.joints.map((j) => (j.role.startsWith("T") ? { ...j, key: 2 } : j));
    render(<BoxScheme box={{ ...box, wires: { ...box.wires!, joints } }} />);
    expect(screen.getByText("Перекидной 2 за перекрёстным, пара 2 — выключатель №3")).toBeInTheDocument();
  });

  it("the warnings of the build in words: of a switch, of a point, an unknown code", () => {
    render(<BoxScheme box={lightBox({ wires: { ...lightBox().wires!, warnings: [
      { code: "spare_key", switch: "point:p3", key: 2 }, { code: "unswitched", point: "point:p4" },
      { code: "too_few_cores", point: "point:p99" }, { code: "new_code" },
    ] } })} />);
    expect(screen.getByText("Выключатель №3: клавиша 2 без света")).toBeInTheDocument();
    expect(screen.getByText("№4: свет без выключателя")).toBeInTheDocument();
    expect(screen.getByText("Точка не из этой коробки: в кабеле жил меньше, чем нужно")).toBeInTheDocument();
    expect(screen.getByText("Предупреждение сборки: new_code")).toBeInTheDocument();
  });

  it("without wires: no joints and no details; the simple mode: the count and the details", () => {
    const { unmount } = render(<BoxScheme box={lightBox({ wires: null })} />);
    expect(screen.queryByText("Соединения жил")).toBeNull();
    expect(screen.queryByRole("button", { name: "Детальнее" })).toBeNull();
    unmount();
    render(<BoxScheme box={lightBox()} brief />);
    expect(screen.getByText("соединений: 4, все — гильзы")).toBeInTheDocument();
    expect(screen.queryByTitle("фаза")).toBeNull();
    expect(screen.getByRole("button", { name: "Детальнее" })).toBeInTheDocument();
  });

  it("Details opens the illustration with the steps, Esc closes it", async () => {
    render(<BoxScheme box={lightBox()} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Детальнее" }));
    const dialog = screen.getByRole("dialog", { name: "Коробка К1: соединение жил" });
    expect(within(dialog).getByRole("img", { name: "Схема соединения жил в коробке К1" })).toBeInTheDocument();
    expect(within(dialog).getByText("синий к №3 — пометьте коричневой термоусадкой")).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
