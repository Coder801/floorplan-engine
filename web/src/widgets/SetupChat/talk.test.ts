import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { project, question, reserve, variants } from "@/shared/testData";
import type { Project } from "@/shared/types";
import { UNKNOWN, initialPicks, setupOf, wizardBody } from "@/widgets/Wizard/steps";
import { answer, answeredBefore, askedSteps, currentStep, decideRest, loadTalk, keep, markTalkDone, progressOf, reopen, saveTalk, settled, shownLog, talkDone, type Talk } from "./talk";

const panel = (id: string, over = {}) => question({ id, stage: "panel", answer: "choice", unit: undefined, ...over });
const questions = [
  panel("panel_phases", { assumption: 1 }),
  panel("panel_input", { answer: "value", assumption: 50, unit: "A" }),
  panel("panel_backup", { assumption: "inverter" }),
  panel("panel_battery", { assumption: 24 }),
  panel("panel_reserve", { answer: "groups", assumption: null }),
];
const setupWith = (over: Partial<Project> = {}, withVariants = false) =>
  setupOf(project({ report: { questions, issues: [] }, ...over }), withVariants ? variants() : null, withVariants ? 2700 : null, reserve());
const start = (setup = setupWith()): Talk => ({ picks: initialPicks(setup), log: [] });

beforeEach(() => {
  const kept = new Map<string, string>();
  vi.stubGlobal("localStorage", { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => { kept.set(k, v); } });
});
afterEach(() => vi.unstubAllGlobals());

describe("the talk of the first visit", () => {
  it("asks only what a client knows, in the order of the wizard; the rest is settled as typical", () => {
    const setup = setupWith({}, true);
    let talk = start(setup);
    expect(askedSteps(setup, talk.picks).map((s) => s.id)).toEqual(["ceiling", "rough", "phases", "standby"]);
    expect(currentStep(setup, talk)?.id).toBe("ceiling");
    talk = answer(talk, "ceiling", "2700");
    expect(currentStep(setup, talk)?.id).toBe("rough");
    expect(progressOf(setup, talk)).toEqual({ n: 2, total: 4 });
    talk = answer(answer(answer(talk, "rough", "no"), "phases", "3"), "standby", "no");
    expect(currentStep(setup, talk)).toBeNull();
    expect(wizardBody(setup, settled(setup, talk.picks)))
      .toEqual({ answers: { panel_phases: 3, panel_input: { accept: true }, panel_backup: "none" } });
  });

  it("with an inverter the technical questions keep the assumptions", () => {
    const setup = setupWith();
    const talk = answer(answer(answer(answer(start(), "phases", "1"), "standby", "yes"), "backup", "inverter"), "reserve", "QF1");
    expect(currentStep(setup, talk)).toBeNull();
    expect(wizardBody(setup, settled(setup, talk.picks)).answers)
      .toMatchObject({ panel_backup: "inverter", panel_battery: { accept: true }, panel_reserve: ["QF1"] });
  });

  it("the answers decide what is asked next; an answer without its question stays, marked", () => {
    const setup = setupWith();
    let talk = answer(start(), "phases", "3");
    expect(currentStep(setup, talk)?.id).toBe("standby");
    talk = answer(answer(talk, "standby", "yes"), "backup", "inverter");
    expect(currentStep(setup, talk)?.id).toBe("reserve");
    talk = answer(talk, "standby", "no");
    expect(currentStep(setup, talk)).toBeNull();
    expect(shownLog(setup, talk).map((e) => e.kind === "step" && `${e.id}=${e.value}:${e.state}`)).toEqual([
      "phases=3:live", "standby=yes:changed", "backup=inverter:gone", "standby=no:live",
    ]);
    expect(wizardBody(setup, talk.picks).answers).toEqual({ panel_phases: 3, panel_backup: "none" });
    // Back to "yes": the kind of backup is asked again, its old answer does not count
    expect(currentStep(setup, answer(talk, "standby", "yes"))?.id).toBe("backup");
  });

  it("a changed answer: the old one stays in place, the request and the new answer come below", () => {
    const setup = setupWith();
    const talk = reopen(answer(answer(start(), "phases", "3"), "standby", "no"), "phases");
    expect(currentStep(setup, talk)?.id).toBe("phases");
    expect(shownLog(setup, talk)).toEqual([
      { kind: "step", id: "phases", value: "3", state: "changed" }, { kind: "step", id: "standby", value: "no", state: "live" },
      { kind: "change", id: "phases" },
    ]);
    const after = answer(talk, "phases", "1");
    expect(after.reopened).toBeUndefined();
    expect(shownLog(setup, after).at(-1)).toEqual({ kind: "step", id: "phases", value: "1", state: "live" });
  });

  it("keep it as it was: the change is called off, the old answer stands again", () => {
    const setup = setupWith();
    const talk = keep(reopen(answer(start(), "phases", "3"), "phases"));
    expect(talk.reopened).toBeUndefined();
    expect(talk.picks.phases).toBe("3");
    expect(shownLog(setup, talk)).toEqual([
      { kind: "step", id: "phases", value: "3", state: "live" }, { kind: "change", id: "phases" }, { kind: "keep", id: "phases" },
    ]);
    expect(currentStep(setup, talk)?.id).toBe("standby");
  });

  it("a talk saved before keeps its answers: the value is taken from the picks", () => {
    const setup = setupWith();
    const talk: Talk = { picks: { ...start().picks, phases: "3" }, log: [{ kind: "step", id: "phases" }] };
    expect(shownLog(setup, talk)).toEqual([{ kind: "step", id: "phases", value: "3", state: "live" }]);
  });

  it("decide the rest for me: open questions keep the assumptions, the wiring stays", () => {
    const setup = setupWith({}, true);
    const talk = decideRest(setup, answer(start(setup), "phases", "3"));
    expect(currentStep(setup, talk)).toBeNull();
    const body = wizardBody(setup, talk.picks);
    expect(body.variant).toBeUndefined();
    expect(body.answers).toEqual({ panel_phases: 3, panel_input: { accept: true }, panel_backup: { accept: true } });
    // An answer changed after it asks only what it opened
    expect(currentStep(setup, answer(talk, "standby", "yes"))?.id).toBe("backup");
  });

  it("a question answered in the project is not asked; all answered — there was a first visit", () => {
    const setup = setupWith({ answers: { panel_phases: 3 } });
    expect(currentStep(setup, start(setup))?.id).toBe("standby");
    expect(answeredBefore(setup)).toBe(false);
    expect(answeredBefore(setupWith({ answers: { panel_phases: 3, panel_backup: "none" } }))).toBe(true);
    expect(answeredBefore(setupWith({ report: { questions: [], issues: [] } }, true))).toBe(false);
  });

  it("is kept in the browser; after a rebuild the group lists are asked again", () => {
    const setup = setupWith();
    const talk: Talk = { picks: { phases: "3", reserve: "QF1", standby: UNKNOWN }, log: [{ kind: "step", id: "phases" }, { kind: "note", text: "ещё розетку" }] };
    saveTalk({ id: "p1", built: 1 }, talk);
    expect(loadTalk({ id: "p1", built: 1 }, setup)).toMatchObject(talk);
    expect(loadTalk({ id: "p1", built: 2 }, setup).picks).toEqual({ phases: "3", standby: UNKNOWN });
    expect(talkDone("p1")).toBe(false);
    markTalkDone("p1");
    expect(talkDone("p1")).toBe(true);
    localStorage.setItem("sketch:p1", "{broken");
    expect(loadTalk({ id: "p1", built: 1 }, setup).log).toEqual([]);
  });
});
