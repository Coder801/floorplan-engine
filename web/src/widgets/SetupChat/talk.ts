// The conversation of the first visit without React: the steps of the setup wizard
// (widgets/Wizard/steps.ts) asked one at a time. What is asked depends on the answers, so the
// current question is always derived: the first step with no answer in the talk. The talk lives in
// the browser by project until the project is built from it; then only the mark "done" stays.

import { forget, remember, remembered } from "@/shared/palette";
import type { Project } from "@/shared/types";
import {
  LATER, UNKNOWN, applyPick, initialPicks, isPicked, isRequired, wizardSteps, type Picks, type Setup, type Step, type StepId,
} from "@/widgets/Wizard/steps";

// The talk is a chat: it only grows, nothing in it moves or goes away (decision 2026-12-18). step —
// an answered question with its answer (value: missing in talks saved before), note — the client's
// own words sent to the studio, rest — "decide the rest for me", change — "I want to change this
// answer": the question is asked anew at the bottom and the old answer stays, marked as changed;
// keep — "keep it as it was": the change is called off, the old answer stands again
export type Entry =
  | { kind: "step"; id: StepId; value?: string } | { kind: "note"; text: string } | { kind: "rest" }
  | { kind: "change"; id: StepId } | { kind: "keep"; id: StepId };
export interface Talk { picks: Picks; log: Entry[]; reopened?: StepId }  // reopened: an answer being changed

// What a client is asked (decision 2026-12-17): only what a person knows about their own home. The
// rest of the wizard is for the studio: the wiring stays as the project has it, the open panel
// questions keep the assumptions of the model (typical)
const ASKED: ReadonlySet<StepId> = new Set(["ceiling", "rough", "phases", "standby", "backup", "reserve", "master"]);
export const askedSteps = (setup: Setup, picks: Picks): Step[] => wizardSteps(setup, picks).filter((s) => ASKED.has(s.id));

const inLog = (talk: Talk, id: StepId) => talk.log.some((e) => e.kind === "step" && e.id === id);

// Questions of the panel answered before the talk (in the project): not asked again
const known = (setup: Setup, s: Step) => !!s.question && isPicked(initialPicks(setup)[s.id]);

export function currentStep(setup: Setup, talk: Talk): Step | null {
  const steps = askedSteps(setup, talk.picks);
  const again = steps.find((s) => s.id === talk.reopened);
  if (again) return again;
  const open = (s: Step) => !isPicked(talk.picks[s.id]);
  // After "decide the rest for me" only what a changed answer opened is asked
  if (talk.log.some((e) => e.kind === "rest")) return steps.find((s) => isRequired(s.id) && s.question && open(s)) ?? null;
  return steps.find((s) => open(s) || !(inLog(talk, s.id) || known(setup, s))) ?? null;
}

// "3 of 22": the question being asked among those of the talk
export function progressOf(setup: Setup, talk: Talk): { n: number; total: number } {
  const steps = askedSteps(setup, talk.picks).filter((s) => inLog(talk, s.id) || !known(setup, s));
  const answered = steps.filter((s) => inLog(talk, s.id) && isPicked(talk.picks[s.id]) && s.id !== talk.reopened).length;
  return { n: Math.min(answered + 1, steps.length), total: steps.length };
}

// An answer: a new line at the end of the talk; an earlier answer to the question stays where it was
export function answer(talk: Talk, id: StepId, value: string): Talk {
  return { picks: applyPick(talk.picks, id, value), log: [...talk.log, { kind: "step", id, value }] };
}

// "Change": the client asks to change an answer, the question is asked again under it
export const reopen = (talk: Talk, id: StepId): Talk => ({ ...talk, reopened: id, log: [...talk.log, { kind: "change", id }] });

// "Keep it as it was": the question being changed is closed with the answer it had
export const keep = (talk: Talk): Talk =>
  (talk.reopened ? { picks: talk.picks, log: [...talk.log, { kind: "keep", id: talk.reopened }] } : talk);

// The choices with the typical answers in place of those not given: the open questions keep the
// assumptions of the model (as "don't know"), the wiring stays as it is. A step with no question
// behind it yet has no assumption to keep: it stays open. This goes to the server
export function settled(setup: Setup, given: Picks): Picks {
  let picks = given;
  for (;;) {
    const step = wizardSteps(setup, picks).find((s) => isRequired(s.id) && s.question && !isPicked(picks[s.id]));
    if (!step) return picks;
    picks = applyPick(picks, step.id, step.id === "standby" ? LATER : UNKNOWN);
  }
}

// "Decide the rest for me"
export const decideRest = (setup: Setup, talk: Talk): Talk =>
  ({ picks: settled(setup, talk.picks), log: [...talk.log.filter((e) => e.kind !== "rest"), { kind: "rest" }] });

// A line of the talk as shown. An answer is live (it can be changed), changed (a later answer stands
// under it, or it is being changed now) or gone (the question is not asked any more after another answer)
export type Shown =
  | { kind: "step"; id: StepId; value: string; state: "live" | "changed" | "gone" }
  | { kind: "note"; text: string } | { kind: "rest" } | { kind: "change"; id: StepId } | { kind: "keep"; id: StepId };

// Every line of the talk, in its order; answers to steps of another wizard (a rebuild) are left out
export function shownLog(setup: Setup, talk: Talk): Shown[] {
  const asked = new Set(askedSteps(setup, talk.picks).map((s) => s.id));
  const all = new Set(wizardSteps(setup, talk.picks).map((s) => s.id));
  const out: Shown[] = [];
  talk.log.forEach((e, i) => {
    if (e.kind !== "step") { if ((e.kind !== "change" && e.kind !== "keep") || all.has(e.id)) out.push(e); return; }
    const value = e.value ?? talk.picks[e.id];
    if (!all.has(e.id) && !ASKED.has(e.id)) return;
    if (value === undefined) return;
    const later = talk.log.slice(i + 1).some((x) => x.kind === "step" && x.id === e.id) || talk.reopened === e.id;
    const state = later ? "changed" : !asked.has(e.id) || !isPicked(talk.picks[e.id]) ? "gone" : "live";
    out.push({ kind: "step", id: e.id, value, state });
  });
  return out;
}

// The setup was answered before, perhaps in another browser: every required question of the panel
// the client is asked has an answer. With no such questions only the mark of this browser tells
export function answeredBefore(setup: Setup): boolean {
  const picks = initialPicks(setup);
  const asked = askedSteps(setup, picks).filter((s) => s.question && isRequired(s.id));
  return asked.length > 0 && asked.every((s) => isPicked(picks[s.id]));
}

const keyOf = (project: string) => `sketch:${project}`;
const DONE = "done";
export const talkDone = (project: string) => remembered(keyOf(project)) === DONE;
// The setup was reset: whoever did it, the studio too, gets the questions anew, until this talk ends
const againKey = (project: string) => `sketch-again:${project}`;
export const talkReopened = (project: string) => remembered(againKey(project)) === "1";
export const reopenTalk = (project: string) => { forget(keyOf(project)); remember(againKey(project), "1"); };
export const markTalkDone = (project: string) => { remember(keyOf(project), DONE); forget(againKey(project)); };
export const saveTalk = (p: Pick<Project, "id" | "built">, talk: Talk) => remember(keyOf(p.id), JSON.stringify({ ...talk, built: p.built }));

type Saved = Talk & { built: number | null };
function savedTalk(project: string): Saved | null {
  try { return JSON.parse(remembered(keyOf(project)) ?? "null") as Saved | null; } catch { return null; }
}

export const newTalk = (setup: Setup): Talk => ({ picks: initialPicks(setup), log: [] });

export function loadTalk(p: Pick<Project, "id" | "built">, setup: Setup): Talk {
  const before = initialPicks(setup);
  const saved = savedTalk(p.id);
  if (!saved?.picks || !Array.isArray(saved.log)) return newTalk(setup);
  const picks = { ...before, ...saved.picks };
  // Rebuilt since: the panel groups may be other ones, their lists are asked again
  if (saved.built !== p.built) for (const id of ["reserve", "masterOff"] as const) {
    if (before[id] === undefined) delete picks[id]; else picks[id] = before[id];
  }
  return { picks, log: saved.log, reopened: saved.reopened };
}
