import { describe, expect, it } from "vitest";
import { objectVisible } from "@/engine/sheet/views";
import type { Scene } from "@/shared/types";
import { boxLines } from "./boxes";

const wire = (from: string, to: string) => ({ group: "QF1", color: "#000000", route: "ceiling" as const, from, to, pts: [] });
const box = { pos: [0, 0, 2700], inward: null, label: "", group: "QF1" };
const scene = {
  wires: { a: wire("board", "box_1"), b: wire("box_1", "lamp"), c: wire("board", "box_2"), d: wire("board", "s1") },
  boxes: { box_1: box, box_2: box },
} as unknown as Scene;

describe("boxLines", () => {
  it("линии коробки — те, что в неё входят и из неё выходят", () => {
    expect(boxLines(scene)).toEqual({ "box:box_1": ["wire:a", "wire:b"], "box:box_2": ["wire:c"] });
  });

  it("коробка видна только на виде своей системы", () => {
    const layerOf = new Map([["wire:a", "W-CABLE-LIGHT"], ["wire:b", "W-CABLE-LIGHT"], ["wire:c", "W-CABLE-SOCKET-RCD"]]);
    const on = (view: string) => Object.keys(scene.boxes)
      .filter((id) => objectVisible(`box:${id}`, (l) => l.startsWith(view), layerOf, boxLines(scene)));
    expect(on("W-CABLE-LIGHT")).toEqual(["box_1"]);
    expect(on("W-CABLE-SOCKET")).toEqual(["box_2"]);
  });
});
