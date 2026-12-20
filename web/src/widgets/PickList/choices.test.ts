import { describe, expect, it } from "vitest";
import { PageIndex } from "@/shared/page";
import { choiceOf } from "./choices";
import { ceilingPage, COLORS, FEED, wiringPage } from "./mock";

const wiring = wiringPage();
const windex = new PageIndex(wiring);

describe("choiceOf", () => {
  it("a cable out of a junction box: as a row of its scheme — the point number, group, cable, length", () => {
    expect(choiceOf("wire:w12", windex, wiring, COLORS, true)).toMatchObject({
      name: "К3 → Розетка, Кухня", title: "QF4: К3 → Розетка 12, Кухня", group: "QF4", mark: "3x2.5", length: 4.2,
      color: "#f28e2b", branch: { number: 12, kind: "point" },
    });
  });

  it("the feed of a box: from where into the box, the box badge", () => {
    expect(choiceOf(FEED, windex, wiring, COLORS, true)).toMatchObject({
      name: "ЩР → К3", group: "QF4", length: 9.6, branch: { kind: "box", to_key: "box:b3", number: null },
    });
  });

  it("a lane of a ceiling view: from and to with the numbers, its group, colour, cable and length", () => {
    const page = ceilingPage(), index = new PageIndex(page);
    expect(choiceOf("lane:k.ceiling.wire_68", index, page, {}, true)).toMatchObject({
      name: "4 · Выключатель → 5 · Вывод для подсветки", group: "QF6", mark: "3x1.5+2x1.5", length: 2.519, color: "#59a14f", branch: null,
    });
    expect(choiceOf("lane:k.ceiling.wire_70", index, page, { QF13: "#123456" }, true).color).toBe("#123456");
  });

  it("another cable: the short title of its card and the group of the page", () => {
    expect(choiceOf("wire:w7", windex, wiring, COLORS, true)).toMatchObject({
      name: "Выключатель 4 → Светильник 9, Коридор", group: "QF3", mark: null, length: null, color: "#4e79a7", branch: null,
    });
  });

  it("an object without a card or a group: its kind and id, no colour", () => {
    const c = choiceOf("pipe:cold_1", windex, wiring, COLORS, true);
    expect(c).toMatchObject({ group: null, color: null, branch: null });
    expect(c.name).toContain("cold_1");
  });
});
