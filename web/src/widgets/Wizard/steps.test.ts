import { describe, expect, it } from "vitest";
import type { OverviewMaster, Question, Variants, VariantSummary } from "@/shared/types";
import { ART } from "@/widgets/WizardArt";
import { UNKNOWN, applyPick, chasesKept, initialPicks, invalid, isDeclined, isRequired, missingSteps, optionKey, otherQuestions, setupProgress, variantOf, wizardBody, wizardSteps, type Picks, type Setup, type Step } from "./steps";

const q = (id: string, assumption: unknown, state = "open"): Question =>
  ({ id, stage: "panel", severity: "major", state, text: id, answer: "choice", assumption });

const item = (mode: string, route: string) =>
  ({ key: `${mode}-${route}-boxes`, mode, route, distribution: "boxes" }) as VariantSummary;
const variants: Variants = {
  active: "standard-ceiling-boxes", default: "standard-ceiling-boxes",
  items: ["economy", "standard", "proper"].flatMap((m) => [item(m, "ceiling"), item(m, "floor")]),
};
const dc = [q("panel_inverter", "hybrid"), q("panel_battery", 48), q("panel_pv", 0), q("panel_npe", "yes")];

function setup(over: Partial<Setup> = {}): Setup {
  return {
    questions: [q("panel_input", 63), q("panel_backup", "inverter"), ...dc],
    answers: {}, variants, ceiling: 2700, reserve: null, master: null, canChoose: true, canAnswer: true, ...over,
  };
}
const ids = (s: Setup, picks = initialPicks(s)) => wizardSteps(s, picks).map((x) => x.id);
const WIRING = ["route", "distribution", "lights", "path", "conduit", "plaster", "ceiling", "rough"];
const EXTRA = ["labels", "insulation", "protection"];  // extra options: last, only with the right to choose
const yes = (picks: Picks): Picks => ({ ...picks, standby: "yes" });

describe("шаги мастера", () => {
  it("уровня проводки нет: каждый пункт — свой шаг; про резерв — только закладка", () => {
    expect(ids(setup())).toEqual([...WIRING, "input", "breakers", "standby", ...EXTRA]);
  });
  it("блоки питания LED — шаг после гофры, только если в проекте есть выводы LED", () => {
    const led = setup({ variants: { ...variants, led: true } });
    expect(ids(led).slice(0, 6)).toEqual(["route", "distribution", "lights", "path", "conduit", "led"]);
    expect(initialPicks(led).led).toBe("room");  // an older build: at the strip
    expect(wizardBody(led, { ...initialPicks(led), led: "board" }).variant?.led_supply).toBe("board");
    expect(wizardBody(led, initialPicks(led))).toEqual({});
    expect(ids(setup())).not.toContain("led");
    expect(ART["led-room"]).toBeDefined();
    expect(ART["led-board"]).toBeDefined();
  });
  it("шлейф в гофре — шаг после гофры, только у шлейфа со спусками в гофре", () => {
    const s = setup();
    const loop = (over: Picks) => ids(s, { ...initialPicks(s), distribution: "loop", ...over });
    expect(loop({ conduit: "walls" })).toContain("loopConduit");
    expect(loop({ conduit: "walls" }).indexOf("loopConduit")).toBe(loop({ conduit: "walls" }).indexOf("conduit") + 1);
    expect(loop({ conduit: "none", route: "floor" })).toContain("loopConduit");  // the floor is always in conduit
    expect(loop({ conduit: "ceiling" })).not.toContain("loopConduit");  // drops without conduit
    expect(ids(s, { ...initialPicks(s), conduit: "walls" })).not.toContain("loopConduit");  // through boxes
    expect(wizardBody(s, { ...initialPicks(s), distribution: "loop", conduit: "walls", loopConduit: "shared" }).variant?.loop_conduit).toBe("shared");
    expect(ART["loopConduit-separate"]).toBeDefined();
    expect(ART["loopConduit-shared"]).toBeDefined();
  });
  it("свет — через коробки или последовательно, сразу после розеток", () => {
    const s = setup();
    expect(initialPicks(s).lights).toBe("boxes");  // an older build: through boxes
    expect(wizardBody(s, { ...initialPicks(s), lights: "chain" }).variant?.light_wiring).toBe("chain");
    expect(ART["lights-boxes"]).toBeDefined();
    expect(ART["lights-chain"]).toBeDefined();
  });
  it("закладка «да» открывает резерв, «нет» и без ответа — закрывает", () => {
    const s = setup();
    expect(ids(s, yes({}))).toEqual([...WIRING, "input", "breakers", "standby", "backup", "inverter", "battery", "pv", "npe", ...EXTRA]);
    expect(ids(s, { standby: "no", backup: "none" })).not.toContain("backup");
    expect(ids(s, {})).not.toContain("inverter");
  });
  it("щит и резерв — разные разделы: в резерве закладка и всё, что она открывает", () => {
    const steps = wizardSteps(setup(), yes({}));
    const of = (group: Step["group"]) => steps.filter((x) => x.group === group).map((x) => x.id);
    expect(of("panel")).toEqual(["input", "breakers"]);
    // a home supply is 40 A and more; another rating goes in the field
    expect(wizardSteps(setup(), {}).find((x) => x.id === "input")?.options).toEqual(["40", "50", "63", "80"]);
    expect(of("reserve")).toEqual(["standby", "backup", "inverter", "battery", "pv", "npe"]);
  });
  it("фазы на вводе — первым шагом щита, ответ — число", () => {
    const s = setup({ questions: [q("panel_phases", 1), q("panel_input", 63)] });
    expect(ids(s, {}).slice(WIRING.length, WIRING.length + 2)).toEqual(["phases", "input"]);
    const step = wizardSteps(s, {}).find((x) => x.id === "phases");
    expect(step?.group).toBe("panel");
    expect(step?.options).toEqual(["1", "3", UNKNOWN]);
    expect(wizardBody(s, { ...initialPicks(s), phases: "3" }).answers).toEqual({ panel_phases: 3 });
  });
  it("без инвертора его шагов нет, с инвертором — появляются", () => {
    const s = setup();
    expect(ids(s, yes({ backup: "plug" }))).not.toContain("battery");
    expect(ids(s, yes({ backup: "inverter" }))).toContain("battery");
  });
  it("в выборе резерва нет «без резерва»: это ответ на закладку", () => {
    const steps = wizardSteps(setup(), yes({}));
    expect(steps.find((x) => x.id === "backup")?.options).toEqual(["inverter", "plug", "station", UNKNOWN]);
    expect(steps.find((x) => x.id === "standby")?.options).toEqual(["no", "later", "yes"]);
  });
  it("резерв «нет» в ответах: вопросов инвертора нет в отчёте, но выбор их открывает", () => {
    const s = setup({ questions: [q("panel_backup", "inverter", "answered")], answers: { panel_backup: "none" } });
    expect(ids(s)).not.toContain("inverter");
    const steps = wizardSteps(s, yes({ backup: "inverter" }));
    expect(steps.find((x) => x.id === "inverter")?.question).toBeUndefined();
    expect(steps.map((x) => x.id)).toEqual(expect.arrayContaining(["inverter", "battery", "pv", "npe"]));
  });
  it("поле задано в YAML — шага нет", () => {
    const s = setup({ questions: [q("panel_backup", "inverter"), q("panel_inverter", "hybrid")] });
    expect(ids(s, yes({}))).toEqual([...WIRING, "breakers", "standby", "backup", "inverter", ...EXTRA]);
  });
  it("резерв задан в YAML: шаги инвертора — по отчёту", () => {
    expect(ids(setup({ questions: dc }), {})).toEqual([...WIRING, "breakers", "inverter", "battery", "pv", "npe", ...EXTRA]);
    expect(ids(setup({ questions: [] }), {})).toEqual([...WIRING, "breakers", ...EXTRA]);
  });
  it("мощность резерва: шаг с любым резервом, в кВт с дробью, уходит вместе с резервом", () => {
    const power = q("panel_backup_power", 5);
    const s = setup({ questions: [q("panel_backup", "inverter"), power] });
    expect(ids(s, yes({ backup: "plug" }))).toContain("power");
    expect(ids(s, yes({}))).toEqual([...WIRING, "breakers", "standby", "backup", "power", ...EXTRA]);
    expect(ids(s, { standby: "no", backup: "none" })).not.toContain("power");
    const step = wizardSteps(s, yes({})).find((x) => x.id === "power")!;
    expect(step.kind).toBe("number");
    expect(step.question).toBe(power);
    expect(invalid(step, "3,6")).toBe(false);
    expect(invalid(step, "0")).toBe(true);
    expect(wizardBody(s, yes({ ...initialPicks(s), power: "3.6" })).answers).toEqual({ panel_backup_power: 3.6 });
    const answered = setup({ questions: [q("panel_backup", "inverter", "answered"), power], answers: { panel_backup: "inverter", panel_backup_power: 8 } });
    expect(wizardBody(answered, { standby: "no", backup: "none" }).answers).toEqual({ panel_backup: "none", panel_backup_power: null });
  });
  it("резерва в модели нет: шаг мощности появляется с выбором резерва", () => {
    const s = setup({ questions: [q("panel_backup", "inverter", "answered")], answers: { panel_backup: "none" } });
    expect(ids(s)).not.toContain("power");
    expect(wizardSteps(s, yes({ backup: "station" })).find((x) => x.id === "power")?.question).toBeUndefined();
    expect(ids(s, yes({ backup: "station" }))).toContain("power");
  });
  it("одна трасса в проекте — не спрашиваем", () => {
    const one = { ...variants, items: variants.items.filter((i) => i.route === "ceiling") };
    expect(ids(setup({ variants: one }))).not.toContain("route");
  });
  it("права: клиент студии только отвечает, монтажник только выбирает вариант", () => {
    expect(ids(setup({ canChoose: false }))[0]).toBe("input");
    expect(ids(setup({ canAnswer: false }))).toEqual([...WIRING, "breakers", ...EXTRA]);
  });
  it("у каждой карточки есть иллюстрация", () => {
    const steps = wizardSteps(setup(), yes({ backup: "inverter" }));
    const names = steps.flatMap((s: Step) => (s.kind === "cards" ? s.options.map((o) => (o === UNKNOWN ? o : `${s.id}-${o}`)) : s.kind === "number" ? [s.id] : []));
    expect(names.filter((n) => !(n in ART))).toEqual([]);
  });
});

describe("шаг резерва", () => {
  const reserve = { limit_kw: 5, limit_assumed: true, items: [
    { id: "QF1", purpose: "Свет", power: 400, on: true }, { id: "QF2", purpose: "Розетки", power: 900, on: false },
  ] };
  const withQuestion = (over: Partial<Setup> = {}) =>
    setup({ questions: [...setup().questions, q("panel_reserve", undefined)], reserve, ...over });

  it("есть шина и вопрос — шаг в конце щита, группы из сборки", () => {
    const s = withQuestion();
    const steps = wizardSteps(s, yes(initialPicks(s)));
    expect(steps[steps.length - 1 - EXTRA.length]).toMatchObject({ id: "reserve", options: ["QF1", "QF2"] });
  });
  it("нет шины в сборке, вопроса или выбрано «без резерва» — шага нет", () => {
    expect(ids(setup({ reserve }))).not.toContain("reserve");
    const none = withQuestion({ reserve: null });
    expect(ids(none, yes({ backup: "inverter" }))).not.toContain("reserve");
    expect(ids(withQuestion(), { standby: "no", backup: "none" })).not.toContain("reserve");
    expect(ids(withQuestion(), yes({ backup: "plug" }))).toContain("reserve");
  });
  it("выбор — списком, не открытый вопрос — не отправляется", () => {
    const s = withQuestion();
    expect(wizardBody(s, initialPicks(s))).toEqual({});
    expect(wizardBody(s, yes({ ...initialPicks(s), reserve: "QF1,QF2" })).answers).toEqual({ panel_reserve: ["QF1", "QF2"] });
  });
  it("прежний ответ читается и не уходит без изменений", () => {
    const s = withQuestion({ answers: { panel_reserve: ["QF2"] } });
    expect(initialPicks(s).reserve).toBe("QF2");
    expect(wizardBody(s, initialPicks(s))).toEqual({});
  });
  it("«без резерва» снимает ответ про шину, генератор — нет", () => {
    const s = withQuestion({ answers: { panel_reserve: ["QF2"] } });
    expect(wizardBody(s, applyPick(initialPicks(s), "standby", "no")).answers).toEqual({ panel_backup: "none", panel_reserve: null });
    expect(wizardBody(s, yes({ ...initialPicks(s), backup: "plug" })).answers).toEqual({ panel_backup: "plug" });
  });
});

describe("начальный выбор", () => {
  it("вариант, потолок и ответы; открытый вопрос не выбран за человека", () => {
    const s = setup({ answers: { panel_input: 40, panel_battery: { accept: true } } });
    expect(initialPicks(s)).toEqual({
      route: "ceiling", distribution: "boxes", lights: "boxes", path: "axes", conduit: "none", led: "room", plaster: "after", rough: "no", loopConduit: "separate", breakers: "groups",
      labels: "yes", insulation: "yes", protection: "no", ceiling: "2700", input: "40", battery: UNKNOWN,
    });
  });
  it("набор из активного варианта; старая сборка без опций — по режиму", () => {
    const own = { ...item("standard", "floor"), key: "standard-floor-loop-shortest-conduit", distribution: "loop", path: "shortest", conduit: "ceiling" } as VariantSummary;
    const s = setup({ variants: { ...variants, active: own.key, items: [...variants.items, own] } });
    expect(initialPicks(s)).toMatchObject({ route: "floor", distribution: "loop", path: "shortest", conduit: "ceiling", breakers: "groups" });
    const old = setup({ variants: { ...variants, active: "economy-ceiling-boxes" } });
    expect(initialPicks(old)).toMatchObject({ path: "shortest", conduit: "none", breakers: "simple" });
    const premium = setup({ variants: { ...variants, active: "proper-ceiling-boxes" } });
    expect(initialPicks(premium)).toMatchObject({ path: "axes", conduit: "ceiling", breakers: "lines" });
    // conduit not chosen: "don't know", and the mode decides what it leaves
    const unknown = setup({ variants: { ...variants, active: "proper-ceiling-boxes", conduit: null } });
    expect(initialPicks(unknown).conduit).toBe(UNKNOWN);
    expect(wizardSteps(unknown, initialPicks(unknown)).find((x) => x.id === "conduit")?.assumed).toBe("ceiling");
  });
  it("закладка — из ответа про резерв, открытый вопрос без ответа", () => {
    expect(initialPicks(setup()).standby).toBeUndefined();
    expect(initialPicks(setup({ answers: { panel_backup: "none" } })).standby).toBe("no");
    expect(initialPicks(setup({ answers: { panel_backup: "plug" } })).standby).toBe("yes");
    expect(initialPicks(setup({ answers: { panel_backup: { accept: true } } })).standby).toBe("later");
  });
});

describe("что уходит на сервер", () => {
  it("ничего не поменяли — пусто", () => {
    const s = setup({ answers: { panel_input: 40 } });
    expect(wizardBody(s, initialPicks(s))).toEqual({});
  });
  it("вариант целиком, высота — только если менялась", () => {
    const s = setup();
    expect(wizardBody(s, { ...initialPicks(s), route: "floor" }).variant)
      .toEqual({ mode: "standard", route: "floor", distribution: "boxes", path: "axes", conduit: "none", light_wiring: "boxes", led_supply: "room", plaster: "after", rough_light: false, panel_labels: true, insulation_test: true, protection_test: false, loop_conduit: "separate" });
    expect(wizardBody(s, { ...initialPicks(s), ceiling: "3000" }).variant)
      .toEqual({ mode: "standard", route: "ceiling", distribution: "boxes", path: "axes", conduit: "none", light_wiring: "boxes", led_supply: "room", plaster: "after", rough_light: false, panel_labels: true, insulation_test: true, protection_test: false, loop_conduit: "separate", ceiling_height: 3000 });
  });
  it("каждый пункт меняет вариант", () => {
    const s = setup();
    const with_ = (id: "distribution" | "path" | "conduit", value: string) => wizardBody(s, { ...initialPicks(s), [id]: value }).variant;
    expect(with_("distribution", "loop")?.distribution).toBe("loop");
    expect(with_("path", "shortest")?.path).toBe("shortest");
    expect(with_("path", "right")?.path).toBe("right");
    expect(with_("path", "axes")).toBeUndefined();  // the default of the mode: nothing changes
    expect(with_("conduit", "walls")?.conduit).toBe("walls");
    expect(with_("conduit", UNKNOWN)?.conduit).toBeNull();
    const job = (id: "plaster" | "rough", value: string) => wizardBody(s, { ...initialPicks(s), [id]: value }).variant;
    expect(job("plaster", "before")?.plaster).toBe("before");
    expect(job("rough", "yes")?.rough_light).toBe(true);
  });
  it("автоматы: «как в премиуме» — режим премиум, обратно — стандарт, эконом остаётся экономом", () => {
    const s = setup();
    expect(wizardBody(s, { ...initialPicks(s), breakers: "lines" }).variant?.mode).toBe("proper");
    const premium = setup({ variants: { ...variants, active: "proper-ceiling-boxes" } });
    expect(wizardBody(premium, { ...initialPicks(premium), breakers: "groups" }).variant?.mode).toBe("standard");
    const economy = setup({ variants: { ...variants, active: "economy-ceiling-boxes" } });
    expect(variantOf(economy, initialPicks(economy)).mode).toBe("economy");
    expect(wizardBody(s, { ...initialPicks(s), breakers: "simple" }).variant?.mode).toBe("economy");
    expect(wizardBody(economy, { ...initialPicks(economy), breakers: "groups" }).variant?.mode).toBe("standard");
  });
  it("числа — числами, выбор — строкой", () => {
    const s = setup();
    const picks = yes({ ...initialPicks(s), input: "40", backup: "inverter", battery: "24", pv: "2", npe: "no" });
    expect(wizardBody(s, picks).answers).toEqual({
      panel_input: 40, panel_backup: "inverter", panel_battery: 24, panel_pv: 2, panel_npe: "no",
    });
  });
  it("ушли от инвертора — его ответы снимаются вместе с ним", () => {
    const s = setup({ answers: { panel_backup: "inverter", panel_battery: 24 } });
    expect(wizardBody(s, applyPick(initialPicks(s), "standby", "no")).answers)
      .toEqual({ panel_backup: "none", panel_battery: null });
  });
  it("закладка «нет» — ответ «без резерва», «да» после него снимает ответ", () => {
    const s = setup();
    const no = applyPick(initialPicks(s), "standby", "no");
    expect(no).toMatchObject({ standby: "no", backup: "none" });
    expect(wizardBody(s, no).answers).toEqual({ panel_backup: "none" });
    const was = setup({ answers: { panel_backup: "none" } });
    const back = applyPick(initialPicks(was), "standby", "yes");
    expect(back.backup).toBeUndefined();
    expect(wizardBody(was, back).answers).toEqual({ panel_backup: null });
    expect(wizardBody(was, { ...back, backup: "plug" }).answers).toEqual({ panel_backup: "plug" });
  });
  it("«заложить и пропустить» — резерв по допущению модели, шагов резерва нет", () => {
    const s = setup();
    const later = applyPick(initialPicks(s), "standby", "later");
    expect(later).toMatchObject({ standby: "later", backup: UNKNOWN });
    const shown = ids(s, later);
    expect(shown).toContain("standby");
    expect(shown.some((id) => ["backup", "power", "inverter", "battery", "pv", "npe", "reserve"].includes(id))).toBe(false);
    expect(wizardBody(s, later).answers).toEqual({ panel_backup: { accept: true } });
    expect(missingSteps(wizardSteps(s, later), later).map((x) => x.id)).not.toContain("standby");
    expect(otherQuestions(s, wizardSteps(s, later))).toBe(0);
    // Already answered so: nothing to write; ответы шагов резерва не снимаются
    const was = setup({ answers: { panel_backup: { accept: true }, panel_battery: 24 } });
    expect(initialPicks(was).standby).toBe("later");
    expect(wizardBody(was, initialPicks(was)).answers).toBeUndefined();
    // «Просчитать сейчас» после него: вид резерва выбирается заново, шаги открываются
    const now = applyPick(initialPicks(was), "standby", "yes");
    expect(now.backup).toBeUndefined();
    expect(ids(was, now)).toContain("backup");
    expect(wizardBody(was, { ...now, backup: "plug" }).answers).toMatchObject({ panel_backup: "plug" });
  });
  it("«да» не сбрасывает уже выбранный резерв", () => {
    expect(applyPick({ backup: "plug" }, "standby", "yes")).toEqual({ standby: "yes", backup: "plug" });
  });
  it("без права на вариант вариант не уходит", () => {
    const s = setup({ canChoose: false });
    expect(wizardBody(s, { ...initialPicks(s), path: "shortest" }).variant).toBeUndefined();
  });
});

describe("не знаю", () => {
  it("есть на каждой карточке вопроса, но не у варианта проводки", () => {
    const s = setup();
    const steps = wizardSteps(s, yes(initialPicks(s)));
    expect(steps.find((x) => x.id === "battery")?.options).toContain(UNKNOWN);
    expect(steps.find((x) => x.id === "path")?.options).toEqual(["right", "shortest", "axes"]);  // no UNKNOWN
    expect(steps.find((x) => x.id === "standby")?.options).not.toContain(UNKNOWN);
  });
  it("уходит как «оставить» и закрывает шаг", () => {
    const s = setup();
    const picks = yes({ ...initialPicks(s), input: UNKNOWN, battery: UNKNOWN });
    expect(wizardBody(s, picks).answers).toEqual({ panel_input: { accept: true }, panel_battery: { accept: true } });
    expect(invalid({ id: "input", kind: "number" } as Step, UNKNOWN)).toBe(false);
    const answers = { panel_input: { accept: true }, panel_backup: "none" };
    expect(setupProgress(setup({ answers })).open).toEqual([]);
  });
  it("«не знаю» про резерв — допущение: шаги инвертора остаются, сохранённый ответ не дублируется", () => {
    const s = setup({ answers: { panel_backup: { accept: true } } });
    expect(initialPicks(s).backup).toBe(UNKNOWN);
    // Saved so, the wizard opens on "provide and skip"; with "calculate now" the steps are back
    expect(ids(s)).not.toContain("battery");
    expect(ids(s, { ...initialPicks(s), standby: "yes" })).toContain("battery");
    expect(wizardBody(s, initialPicks(s))).toEqual({});
    expect(wizardBody(s, { ...initialPicks(s), standby: "yes" })).toEqual({});
  });
  it("«не знаю» после «без резерва» возвращает шаги инвертора", () => {
    const s = setup({ questions: [q("panel_backup", "inverter", "answered")], answers: { panel_backup: "none" } });
    expect(ids(s, yes({ backup: UNKNOWN }))).toContain("inverter");
  });
  it("станция — как генератор: шагов инвертора нет, его ответы снимаются", () => {
    const s = setup({ answers: { panel_backup: "inverter", panel_battery: 24 } });
    expect(ids(s, yes({ backup: "station" }))).not.toContain("battery");
    expect(wizardBody(s, yes({ ...initialPicks(s), backup: "station" })).answers).toEqual({ panel_backup: "station", panel_battery: null });
  });
});

describe("штробы при монтаже до штукатурки", () => {
  it("с гофрой на потолке — все, по полу — линии пола, без гофры и после штукатурки — ничего", () => {
    expect(chasesKept({ plaster: "before", conduit: "walls", route: "ceiling" })).toBe("all");
    expect(chasesKept({ plaster: "before", conduit: "walls", route: "floor" })).toBe("all");
    expect(chasesKept({ plaster: "before", conduit: "ceiling", route: "ceiling" })).toBeNull();  // the drops go under the plaster
    expect(chasesKept({ plaster: "before", conduit: "none", route: "floor" })).toBe("floor");
    expect(chasesKept({ plaster: "before", conduit: UNKNOWN, route: "ceiling" })).toBeNull();
    expect(chasesKept({ plaster: "after", conduit: "walls", route: "floor" })).toBeNull();
  });
});

describe("дополнительные опции", () => {
  it("маркировка щита и замер изоляции: в своём разделе, в конце, по умолчанию — да", () => {
    const s = setup();
    const steps = wizardSteps(s, initialPicks(s));
    expect(steps.filter((x) => x.group === "extra").map((x) => x.id)).toEqual(EXTRA);
    expect(initialPicks(s)).toMatchObject({ labels: "yes", insulation: "yes" });
    expect(ART["labels-yes"]).toBeDefined();
    expect(ART["insulation-no"]).toBeDefined();
  });
  it("проверка защиты прибором: по умолчанию — нет, «да» уходит в вариант", () => {
    const s = setup();
    expect(initialPicks(s)).toMatchObject({ protection: "no" });
    expect(wizardBody(s, { ...initialPicks(s), protection: "yes" }).variant).toMatchObject({ protection_test: true });
    expect(ART["protection-yes"]).toBeDefined();
    expect(ART["protection-no"]).toBeDefined();
  });
  it("«нет» уходит в вариант; без права выбора шагов нет", () => {
    const s = setup();
    const body = wizardBody(s, { ...initialPicks(s), labels: "no", insulation: "no" });
    expect(body.variant).toMatchObject({ panel_labels: false, insulation_test: false });
    expect(wizardBody(s, initialPicks(s)).variant).toBeUndefined();
    expect(ids(setup({ canChoose: false }))).not.toContain("labels");
  });
});

describe("сколько осталось решить", () => {
  it("открытые вопросы; вариант и потолок уже со значением", () => {
    const progress = setupProgress(setup());
    expect(progress).toMatchObject({ total: 14, open: ["input", "standby"] });
    expect(progress.steps).toHaveLength(14);
    expect(progress.steps).toEqual(expect.arrayContaining(progress.open));
  });
  it("ответ, «оставить» и резерв без инвертора закрывают шаги", () => {
    const answers = { panel_input: 40, panel_backup: "none" };
    expect(setupProgress(setup({ answers })).open).toEqual([]);
    expect(setupProgress(setup({ answers: { ...answers, panel_input: { accept: true } } })).open).toEqual([]);
  });
  it("шаги с ответом «не будет» — отдельным списком", () => {
    expect(setupProgress(setup()).declined).not.toContain("standby");
    expect(setupProgress(setup({ answers: { panel_input: 40, panel_backup: "none" } })).declined).toContain("standby");
  });
});

describe("проверки", () => {
  const ceiling = { id: "ceiling", kind: "number" } as Step;
  const input = { id: "input", kind: "number" } as Step;
  it("высота и автомат", () => {
    expect(invalid(ceiling, "1500")).toBe(true);
    expect(invalid(ceiling, "2700")).toBe(false);
    expect(invalid(input, "16,5")).toBe(true);
    expect(invalid(input, "0")).toBe(true);
    expect(invalid(input, "40")).toBe(false);
    expect(invalid(input, "")).toBe(false);
  });
  it("другие вопросы: открытые, которых нет среди шагов", () => {
    const s = setup({ questions: [...setup().questions, q("q1", null), q("q2", null, "answered")] });
    expect(otherQuestions(s, wizardSteps(s, initialPicks(s)))).toBe(1);
  });
  it("вопросы за закрытой закладкой — не «другие», за открытой — шаги", () => {
    const s = setup();
    expect(otherQuestions(s, wizardSteps(s, { standby: "no", backup: "none" }))).toBe(0);
    expect(otherQuestions(s, wizardSteps(s, yes({})))).toBe(0);
  });
});

describe("мастер-выключатель", () => {
  const master: OverviewMaster = {
    active: false,
    items: [
      { id: "QF1", purpose: "Освещение", power: 300, kind: "light", on: true, keep: false },
      { id: "QF2", purpose: "Розетки кухни", power: 2000, kind: "sockets", on: false, keep: true },
    ],
  };
  const withMaster = (over: Partial<Setup> = {}) =>
    setup({ questions: [q("panel_input", 63), q("panel_master", "no")], master, ...over });

  it("шаг — в разделе «Щит» после автоматов; что отключает — только после «да»", () => {
    const s = withMaster();
    expect(ids(s)).toEqual([...WIRING, "input", "breakers", "master", ...EXTRA]);
    expect(ids(s, { master: "yes" })).toEqual([...WIRING, "input", "breakers", "master", "masterOff", ...EXTRA]);
    expect(wizardSteps(s, { master: "yes" }).find((x) => x.id === "masterOff")?.options).toEqual(["QF1", "QF2"]);
    expect(wizardSteps(s, { master: "yes" }).filter((x) => x.group === "panel").map((x) => x.id))
      .toEqual(["input", "breakers", "master", "masterOff"]);
  });
  it("«не знаю» оставляет допущение: «да» из источника открывает выбор групп", () => {
    expect(ids(withMaster(), { master: UNKNOWN })).not.toContain("masterOff");
    const fromSource = withMaster({ questions: [q("panel_master", "yes"), q("panel_master_off", null)] });
    expect(ids(fromSource, { master: UNKNOWN })).toContain("masterOff");
  });
  it("без сборки с группами выбора групп нет", () => {
    expect(ids(withMaster({ master: null }), { master: "yes" })).not.toContain("masterOff");
  });
  it("ответы: мастер и группы вместе; «нет» снимает сохранённые группы", () => {
    const s = withMaster();
    expect(wizardBody(s, { ...initialPicks(s), master: "yes", masterOff: "QF1" }).answers)
      .toEqual({ panel_master: "yes", panel_master_off: ["QF1"] });
    const on = withMaster({
      questions: [q("panel_master", "no", "answered"), q("panel_master_off", null)],
      answers: { panel_master: "yes", panel_master_off: ["QF1"] },
      master: { ...master, active: true },
    });
    expect(wizardBody(on, { ...initialPicks(on), master: "no" }).answers)
      .toEqual({ panel_master: "no", panel_master_off: null });
  });
});

describe("название карточки", () => {
  it("трасса — как у варианта, остальные шаги — свои варианты", () => {
    expect(optionKey("route", "floor")).toBe("variant.routes.floor");
    expect(optionKey("breakers", "lines")).toBe("wizard.steps.breakers.options.lines.name");
  });
});

describe("шаг с ответом «не будет»", () => {
  it("отказ от самой вещи — да; другой ответ, «не знаю» и пустой шаг — нет", () => {
    expect(isDeclined("rough", "no")).toBe(true);
    expect(isDeclined("conduit", "none")).toBe(true);
    expect(isDeclined("pv", "0")).toBe(true);
    expect(isDeclined("master", "no")).toBe(true);
    expect(isDeclined("rough", "yes")).toBe(false);
    expect(isDeclined("conduit", UNKNOWN)).toBe(false);
    expect(isDeclined("standby", undefined)).toBe(false);
  });
  it("«нет» про связь N–PE — факт об инверторе, а не отказ", () => {
    expect(isDeclined("npe", "no")).toBe(false);
  });
});

describe("обязательные шаги", () => {
  const missing = (s: Setup, picks = initialPicks(s)) => missingSteps(wizardSteps(s, picks), picks).map((x) => x.id);
  it("обязателен каждый шаг, который меняет цену; списки групп щита — нет", () => {
    expect(["route", "ceiling", "input", "standby", "battery", "master", "labels"].every((id) => isRequired(id as Step["id"]))).toBe(true);
    expect(isRequired("reserve")).toBe(false);
    expect(isRequired("masterOff")).toBe(false);
  });
  it("без ответа — открытые вопросы щита; у пунктов проводки значение есть всегда", () => {
    expect(missing(setup())).toEqual(["input", "standby"]);
  });
  it("ответ и «не знаю» закрывают шаг, стёртое число — открывает", () => {
    const s = setup();
    const picks = { ...initialPicks(s), input: UNKNOWN, standby: "no" };
    expect(missing(s, picks)).toEqual([]);
    expect(missing(s, { ...picks, ceiling: "" })).toEqual(["ceiling"]);
  });
  it("закладка под резерв без вида резерва — нет ответа на вид и на шаги за ним", () => {
    const s = setup();
    const open = missing(s, { ...initialPicks(s), input: "40", standby: "yes" });
    expect(open).toContain("backup");
    expect(open).not.toContain("standby");
  });
});
