import { describe, expect, it } from "vitest";
import { candidates, isRoute, rankHits, type Hit } from "./hits";

const hit = (o: string, tier: number, area: number, order: number): Hit => ({ o, tier, area, order });

describe("rankHits", () => {
  it("keeps one hit per object, its best", () => {
    const out = rankHits([hit("wire:a", 2, 10, 0), hit("wire:a", 0, 50, 5), hit("wire:b", 1, 10, 1)]);
    expect(out.map((h) => [h.o, h.tier])).toEqual([["wire:a", 0], ["wire:b", 1]]);
  });

  it("closest first, then smaller, then in drawing order", () => {
    const out = rankHits([hit("wire:c", 1, 5, 0), hit("wire:b", 0, 9, 3), hit("wire:a", 0, 9, 1), hit("wire:d", 0, 4, 7)]);
    expect(out.map((h) => h.o)).toEqual(["wire:d", "wire:a", "wire:b", "wire:c"]);
  });

  it("is stable for equal hits", () => {
    const hits = [hit("wire:x", 0, 1, 2), hit("wire:y", 0, 1, 0), hit("wire:z", 0, 1, 1)];
    expect(rankHits(hits).map((h) => h.o)).toEqual(["wire:y", "wire:z", "wire:x"]);
    expect(rankHits([...hits].reverse()).map((h) => h.o)).toEqual(["wire:y", "wire:z", "wire:x"]);
  });
});

describe("candidates", () => {
  it("nothing under the pointer", () => {
    expect(candidates([])).toEqual([]);
  });

  it("one line: as before", () => {
    expect(candidates([hit("wire:a", 1, 30, 0), hit("wire:a", 0, 4, 3)])).toEqual(["wire:a"]);
  });

  it("a symbol keeps the pointer to itself, cables end at it", () => {
    const out = candidates([hit("wire:a", 0, 40, 0), hit("point:s1", 0, 9, 1), hit("wire:b", 0, 30, 2)]);
    expect(out).toEqual(["point:s1"]);
  });

  it("lines side by side: all of them, closest first, without other objects", () => {
    const out = candidates([
      hit("room:hall", 0, 900, 0), hit("wire:far", 2, 20, 1), hit("wire:near", 0, 60, 2), hit("wire:mid", 1, 10, 3),
    ]);
    expect(out).toEqual(["wire:near", "wire:mid", "wire:far"]);
  });

  it("the smallest object decides, as before", () => {
    expect(candidates([hit("lane:k.ceiling.w1", 0, 10, 0), hit("box:b1", 0, 12, 1)])).toEqual(["lane:k.ceiling.w1"]);
    expect(candidates([hit("box:b1", 0, 12, 0), hit("lane:k.ceiling.w1", 0, 12, 1)])).toEqual(["box:b1"]);
  });
});

it("routes are cables, lanes and pipes", () => {
  expect(["wire:w1", "lane:k.ceiling.wire_1", "pipe:cold_1"].every(isRoute)).toBe(true);
  expect(["point:s1", "box:b1", "vbox:k.ceiling.box_1", "label:a"].some(isRoute)).toBe(false);
});

describe("candidates: one line of a bundle", () => {
  const line = (o: string, tier: number, dist: number, order: number): Hit => ({ o, tier, area: 50, order, dist });

  it("a stack drawn as one line: its cables, not the lanes beside it", () => {
    const out = candidates([
      line("wire:s1", 0, 0.3, 0), line("wire:s2", 0, 0.3, 1), line("wire:s3", 0, 0.3, 2),
      line("wire:next", 1, 1.2, 3), line("wire:far", 2, 2.7, 4),
    ]);
    expect(out).toEqual(["wire:s1", "wire:s2", "wire:s3"]);
  });

  it("a lone lane: only itself", () => {
    expect(candidates([line("wire:a", 0, 0.1, 0), line("wire:b", 1, 1.6, 1)])).toEqual(["wire:a"]);
  });

  it("lines without a distance are all offered, as before", () => {
    expect(candidates([hit("wire:a", 0, 50, 0), line("wire:b", 1, 1.6, 1)])).toEqual(["wire:a", "wire:b"]);
  });
});
