import { describe, expect, it } from "vitest";
import { lightBox } from "@/widgets/BoxScheme/mock";
import { routeCards } from "./mock";
import { cableRoute } from "./route";

describe("cableRoute", () => {
  it("a point: from the panel through every box on the way, the forks of each box", () => {
    const r = cableRoute(routeCards(), "point:p10")!;
    expect(r.nodes.map((n) => n.name)).toEqual(["ЩР", "К1", "К2", "К3", "Розетка, Балкон"]);
    expect(r.nodes.map((n) => n.kind)).toEqual(["board", "box", "box", "box", "point"]);
    expect(r.cables.map((c) => c.key)).toEqual(["wire:wire_1", "wire:wire_9", "wire:wire_11", "wire:wire_12"]);
    expect(r.total_m).toBe(10.2);
    expect(r.fed).toBe(true);
    // К1 keeps the switch and the light, К2 the socket №5, the route cable is not a fork
    expect(r.nodes[1].forks.map((f) => f.key)).toEqual(["wire:wire_2", "wire:wire_3"]);
    expect(r.nodes[2].forks.map((f) => f.number)).toEqual([5]);
    expect(r.nodes[3].forks).toEqual([]);
    expect(r.nodes[4].number).toBe(10);
    // The boxes carry their cards: К1 has joints, К3 none
    expect(r.nodes[1].box?.wires).toBeTruthy();
    expect(r.nodes[3].box?.wires).toBeNull();
  });

  it("a line gives the same route as its point; a box — the route to it, its cables out as forks", () => {
    const cards = routeCards();
    expect(cableRoute(cards, "wire:wire_12")).toEqual(cableRoute(cards, "point:p10"));
    const r = cableRoute(cards, "box:box_2")!;
    expect(r.nodes.map((n) => n.name)).toEqual(["ЩР", "К1", "К2"]);
    expect(r.nodes[2].forks.map((f) => f.key)).toEqual(["wire:wire_11", "wire:wire_10"]);
    // The feed of the first box: the panel and К1
    expect(cableRoute(cards, "wire:wire_1")!.nodes.map((n) => n.name)).toEqual(["ЩР", "К1"]);
  });

  it("a line no box card lists has no route; a feed with no source keeps the route, not fed", () => {
    expect(cableRoute(routeCards(), "wire:wire_20")).toBeNull();
    expect(cableRoute(routeCards(), "point:nowhere")).toBeNull();
    const cards = { "box:box_1": { title: "К1", rows: [], box: lightBox({ in: null }) } };
    const r = cableRoute(cards, "wire:wire_2")!;
    expect(r.nodes.map((n) => n.name)).toEqual(["К1", "Вимикач, Коридор"]);
    expect(r.fed).toBe(false);
  });

  it("a loop of boxes does not hang", () => {
    const loop = routeCards();
    loop["box:box_1"] = { ...loop["box:box_1"], box: lightBox({ in: { key: "wire:wire_11", from: "К2", from_key: "box:box_2", group: "QF1", mark: "3x1.5", length_m: 1 } }) };
    expect(cableRoute(loop, "point:p10")).not.toBeNull();
  });
});
