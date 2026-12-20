import { beforeAll, describe, expect, it } from "vitest";
import i18n from "@/shared/i18n";
import { bindingLines, fixingKind, fromText, itemName, itemsText, rowAlong } from "./binding";
import { clipSpot, drop, row, spot } from "./mock";

const t = i18n.t.bind(i18n);

beforeAll(async () => { await i18n.changeLanguage("uk"); });

describe("привязка креплений словами", () => {
  it("вид объекта — по данным: спуск по стене, место ряда, ряд", () => {
    expect(fixingKind(row())).toBe("row");
    expect(fixingKind(spot())).toBe("spot");
    expect(fixingKind(drop())).toBe("drop");
  });

  it("ось ряда: h и x — вдоль X, v и y — вдоль Y, иначе наклонный", () => {
    expect([rowAlong("h"), rowAlong("x"), rowAlong("v"), rowAlong("y"), rowAlong(null), rowAlong(undefined)])
      .toEqual(["x", "x", "y", "y", null, null]);
  });

  it("ряд вдоль X: ось Y от нижней стены, первое X от левой, шаг и число", () => {
    expect(bindingLines(t, row())).toEqual([
      "Вісь ряду Р3: Y 1450 мм від стіни 1.B",
      "Перше кріплення: X 300 мм від стіни 1.A",
      "Крок 500 мм · 8 шт.",
    ]);
  });

  it("ряд вдоль Y: ось X от левой стены, первое Y от нижней; без стены — от края", () => {
    expect(bindingLines(t, row({ axis: "v", offset: 900.4, first: 250, x_from: null }))).toEqual([
      "Вісь ряду Р3: X 900 мм від краю приміщення",
      "Перше кріплення: Y 250 мм від стіни 1.B",
      "Крок 500 мм · 8 шт.",
    ]);
  });

  it("наклонный ряд из одного места", () => {
    expect(bindingLines(t, row({ axis: null, step: null, count: 1 }))).toEqual([
      "Ряд Р3 похилий: місця — за координатами",
      "У ряду одне місце",
    ]);
  });

  it("место: где, ряд, площадки и раскладка кабелей 3 + 2", () => {
    expect(bindingLines(t, spot())).toEqual([
      "Стеля: X 800 мм від стіни 1.A · Y 1450 мм від стіни 1.B",
      "Ряд Р3: крок 500 мм · 8 шт.",
      "2 × площадка під пістолет",
      "Площадок: 2, кабелів на них: 3 + 2",
    ]);
  });

  it("одна площадка — без раскладки, только число линий", () => {
    expect(bindingLines(t, spot({ items: ["cable_pad"], lines: ["wire_1"], stacks: [["wire_1"]] })).slice(2))
      .toEqual(["площадка під пістолет", "Ліній у місці: 1"]);
  });

  it("место с клипсами гофры: диаметры и число линий; на полу", () => {
    expect(bindingLines(t, clipSpot({ surface: "floor", step: null }))).toEqual([
      "Підлога (у стяжці): X 800 мм від стіни 1.A · Y 1450 мм від стіни 1.B",
      "2 × кліпса для гофри Ø20 + кліпса для гофри Ø25",
      "Ліній у місці: 3",
    ]);
  });

  it("спуск по стене: стена, высоты, хомуты на каждой высоте", () => {
    expect(bindingLines(t, drop())).toEqual([
      "Стіна 1.C: 1200 мм від початку стіни",
      "Висоти від підлоги: 2700, 2200, 1700 мм",
      "2 × дюбель-хомут на кожній висоті, усього 6",
    ]);
    expect(bindingLines(t, drop({ item: "conduit_clip", count: 1, heights: [2400] }))[2])
      .toBe("1 × кліпса для гофри на кожній висоті, усього 1");
  });

  it("названия позиций; незнакомая — своим ключом", () => {
    expect(itemName(t, "cable_pad")).toBe("площадка під пістолет");
    expect(itemName(t, "conduit_clip.16")).toBe("кліпса для гофри Ø16");
    expect(itemName(t, "mystery")).toBe("mystery");
    expect(itemsText(t, ["dowel_clamp"])).toBe("дюбель-хомут");
    expect(fromText(t, "2.B")).toBe("від стіни 2.B");
  });

  it("на русском и английском — те же числа", async () => {
    await i18n.changeLanguage("ru");
    expect(bindingLines(t, row())[0]).toBe("Ось ряда Р3: Y 1450 мм от стены 1.B");
    await i18n.changeLanguage("en");
    expect(bindingLines(t, spot())[3]).toBe("Pads: 2, cables on them: 3 + 2");
    await i18n.changeLanguage("uk");
  });
});
