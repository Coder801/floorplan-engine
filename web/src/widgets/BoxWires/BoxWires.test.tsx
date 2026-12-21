import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { COLORS, crossBox, lightBox, manyWires, twoGangBox } from "@/widgets/BoxScheme/mock";
import { routeCards } from "@/widgets/CableRoute/mock";
import { BoxWires } from "./index";

const open = (box = lightBox(), onClose = () => {}) =>
  render(<BoxWires start={{ kind: "box", box }} colors={COLORS} onClose={onClose} />);

describe("BoxWires", () => {
  it("draws the box, a sheath per cable with where it goes, a numbered sleeve per joint", () => {
    open();
    const dialog = screen.getByRole("dialog", { name: "Коробка К1: соединение жил" });
    const art = within(dialog).getByRole("img", { name: "Схема соединения жил в коробке К1" });
    expect(art.querySelectorAll("[data-cable]")).toHaveLength(4);
    expect(within(art).getByText("ввод · ЩР")).toBeInTheDocument();
    expect(within(art).getByText("№3")).toBeInTheDocument();
    expect(within(art).getByText("К2")).toBeInTheDocument();
    expect(within(art).getByText("1 · L")).toBeInTheDocument();
    expect(within(art).getByText("4 · кл. 1")).toBeInTheDocument();
    // A core per listed core: 3 + 3 + 3 + 3
    expect(art.querySelectorAll("[data-core]")).toHaveLength(12);
  });

  it("the steps: mark first, then a sleeve each, then what to insulate", () => {
    open(twoGangBox());
    const steps = screen.getAllByRole("listitem").map((li) => li.textContent);
    expect(steps).toContain("Фаза. Коричневый ввода + коричневый к №3 — в одну гильзу, опрессовать");
    expect(steps).toContain("Клавиша 1 — выключатель №3*. Чёрный к №3 + коричневый к №4 — в одну гильзу, опрессовать");
    // Many ends of one colour: the colour once, then the places
    expect(steps).toContain("Ноль. Синие: ввод, №4, №7 — в одну гильзу, опрессовать");
    expect(steps).toContain("жёлто-зелёный к №7 — заизолировать");
    expect(screen.queryByText("Сначала пометьте")).toBeNull();
  });

  it("a switch on two cables: a sheath per cable with its number and mark; the steps name the cable", () => {
    open(crossBox());
    const art = screen.getByRole("img", { name: "Схема соединения жил в коробке К1" });
    // The feed, the light and three switches of two cables each
    expect(art.querySelectorAll("[data-cable]")).toHaveLength(8);
    expect(within(art).getAllByText("кабель 2 · 2×1,5")).toHaveLength(3);
    expect(within(art).getAllByText("кабель 1 · 2×1,5")).toHaveLength(3);
    expect(within(art).getAllByText("3×1,5")).toHaveLength(2);
    expect(within(art).getByText("1 · L")).toBeInTheDocument();
    expect(within(art).getAllByText(/T1'/).length).toBeGreaterThan(0);
    const steps = screen.getAllByRole("listitem").map((li) => li.textContent);
    expect(steps).toContain("Перекидной 1 за перекрёстным — выключатель №3. Коричневый к №5, кабель 2 + коричневый к №8, кабель 2 — в одну гильзу, опрессовать");
    expect(steps).toContain("синий к №3, кабель 1 — заизолировать");
  });

  it("ten cables: every cable and sleeve drawn; Close closes", async () => {
    const onClose = vi.fn();
    const box = manyWires();
    open(box, onClose);
    const art = screen.getByRole("img", { name: /Схема соединения/ });
    expect(art.querySelectorAll("[data-cable]")).toHaveLength(11);
    expect(art.querySelectorAll("[data-node]")).toHaveLength(box.wires!.joints.length);
    await userEvent.setup().click(screen.getByRole("button", { name: "Закрыть" }));
    expect(onClose).toHaveBeenCalled();
  });

  it("without the cards of the page the cables are not buttons", () => {
    open();
    expect(screen.queryByRole("button", { name: /^Маршрут/ })).toBeNull();
    expect(screen.getByRole("img", { name: /Схема соединения/ })).toBeInTheDocument();
  });

  it("a cable opens its route from the panel in the same dialog; a box there — its joints; Back returns", async () => {
    const user = userEvent.setup();
    render(<BoxWires start={{ kind: "box", box: lightBox() }} colors={COLORS} cards={routeCards()} onClose={() => {}} />);
    await user.click(screen.getByRole("button", { name: "Маршрут: К2" }));
    const dialog = screen.getByRole("dialog", { name: "Маршрут: ЩР → К2" });
    const route = within(dialog).getByRole("list", { name: "Маршрут кабеля от ЩР до К2" });
    expect(route.querySelectorAll("[data-cable]")).toHaveLength(2);
    expect(within(route).getByText("QF1 · 3×1,5 · 3,9 м")).toBeInTheDocument();
    // К2 at the end keeps its cables out: a fork opens its route
    await user.click(within(dialog).getByRole("button", { name: "Маршрут к: К3" }));
    expect(screen.getByRole("dialog", { name: "Маршрут: ЩР → К3" })).toBeInTheDocument();
    // К1 on the way has joints
    await user.click(screen.getByRole("button", { name: "Соединения" }));
    expect(screen.getByRole("dialog", { name: "Коробка К1: соединение жил" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Назад" }));
    await user.click(screen.getByRole("button", { name: "Назад" }));
    expect(screen.getByRole("dialog", { name: "Маршрут: ЩР → К2" })).toBeInTheDocument();
  });

  it("opens on a route: the cables with their lengths and the total", () => {
    render(<BoxWires start={{ kind: "route", key: "point:p10" }} cards={routeCards()} onClose={() => {}} />);
    const route = screen.getByRole("list", { name: "Маршрут кабеля от ЩР до Розетка, Балкон" });
    expect(within(route).getByText("№10 Розетка, Балкон")).toBeInTheDocument();
    expect(within(route).getAllByText(/3×1,5/).length).toBeGreaterThan(0);
    expect(screen.getByText(/Кабеля по маршруту/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Назад" })).toBeNull();
  });
});
