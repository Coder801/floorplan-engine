import { describe, expect, it, vi } from "vitest";
import type { Elevation, ElevWall } from "@/shared/types";
import { ElevationCanvas } from "./canvas";

type Cables = NonNullable<ElevWall["cables"]>;

// The turns of the bundle are protected: a stand-in opens them
class Probe extends ElevationCanvas {
  bends(cables: Cables) {
    const lanes = new Map(cables.filter((c) => c.x1 === undefined).map((c) => [`${c.key}@${c.x}`, 0]));
    return this.turns(cables, lanes);
  }
}

describe("ElevationCanvas turns", () => {
  it("bends the turn past an opening, not the 45° entry into a sconce (decision 2026-12-14)", () => {
    vi.stubGlobal("document", { body: {} });
    vi.stubGlobal("getComputedStyle", () => ({ fontFamily: "" }));
    const canvas = { getContext: () => null } as unknown as HTMLCanvasElement;
    const probe = new Probe(canvas, {} as Elevation);
    vi.unstubAllGlobals();
    const cables: Cables = [
      { key: "wire:w1", x: 700, y0: 300, y1: 2700, color: null },
      { key: "wire:w1", x: 700, y0: 300, y1: 300, x1: 1000, r: 80, color: null },  // past a window
      { key: "wire:w2", x: 2060, y0: 1360, y1: 2700, color: null },
      { key: "wire:w2", x: 2060, y0: 1360, y1: 1300, x1: 2000, color: null },  // into a sconce
    ];
    const turns = probe.bends(cables);
    expect([...turns.keys()]).toEqual(["wire:w1@700"]);
  });
});
