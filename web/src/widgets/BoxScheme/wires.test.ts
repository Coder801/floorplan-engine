import { describe, expect, it } from "vitest";
import { boxData, lightBox, manyWires, socketBox, twoGangBox } from "./mock";
import { readWires, spareCables } from "./wires";

describe("readWires", () => {
  it("no wires key or null: nothing to show", () => {
    expect(readWires(boxData())).toBeNull();
    expect(readWires(lightBox({ wires: null }))).toBeNull();
  });

  it("ties the ends to the feed and the cables out, the switch of a key to its cable", () => {
    const list = readWires(lightBox())!;
    expect(list.nodes.map((n) => n.role)).toEqual(["L", "N", "PE", "SW"]);
    const [l, , pe, sw] = list.nodes;
    expect(l.ends[0]).toMatchObject({ cable: "wire:wire_1", color: "brown", feed: true, branch: null, remark: null });
    expect(l.ends[1].branch?.number).toBe(3);
    expect(l.ends[2].branch?.kind).toBe("box");
    expect(pe.cables).toEqual(["wire:wire_1", "wire:wire_2", "wire:wire_3", "wire:wire_9"]);
    expect(sw).toMatchObject({ key: 1, keys: 1, assumed: false, switchKey: "point:p3" });
    expect(sw.switchBranch?.number).toBe(3);
    // The blue core to the switch carries the switched phase: brown heat shrink, listed once
    expect(sw.ends[0].remark).toBe("brown");
    expect(list.marked).toEqual([sw.ends[0]]);
    expect(list.spare).toEqual([]);
  });

  it("a two-gang switch: two keys, assumed; a spare core and a warning about a switch elsewhere", () => {
    const list = readWires(twoGangBox())!;
    const keys = list.nodes.filter((n) => n.role === "SW");
    expect(keys.map((n) => [n.key, n.keys, n.assumed])).toEqual([[1, 2, true], [2, 2, true]]);
    expect(list.marked).toEqual([]);
    expect(list.spare).toMatchObject([{ cable: "wire:wire_6", color: "yellow_green" }]);
    expect(spareCables(list)).toEqual(["wire:wire_6"]);
    // The pass switch №8 is not a cable of this box
    expect(list.warnings).toEqual([{ code: "switched_elsewhere", switch: "point:p8", branch: null }]);
  });

  it("a socket box: phase, neutral and earth of every cable; ten cables: every end found", () => {
    expect(readWires(socketBox())!.nodes.map((n) => n.ends.length)).toEqual([4, 4, 4]);
    const many = readWires(manyWires())!;
    expect(many.nodes.flatMap((n) => n.ends).every((e) => e.feed || e.branch)).toBe(true);
    expect(new Set(many.nodes.map((n) => n.id)).size).toBe(many.nodes.length);
    // Every cable its own point, every joint of two ends or more, each mark once
    const targets = manyWires().out.map((c) => c.to_key);
    expect(new Set(targets).size).toBe(targets.length);
    expect(many.nodes.every((n) => n.ends.length > 1)).toBe(true);
    expect(new Set(many.marked.map((e) => e.cable)).size).toBe(many.marked.length);
  });
});
