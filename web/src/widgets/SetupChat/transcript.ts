// The talk of the first visit as plain text (decision 2026-12-22): what the client saw in the chat,
// line by line, in the language of the page. It goes with "Собрать проект" (POST …/wizard, talk) and
// the server keeps it as the start of the client's chat history (Project.setup_talk, shown first in
// widgets/ClientFeed). The same words as the chat: the greeting, each question asked and its answer
// (an option as named, a number with its unit), the client's own words and the reply to them,
// "decide the rest for me", "change this answer", "keep it as it was", the closing words and the
// button pressed. Pure functions: t comes from the caller.

import type { TFunction } from "i18next";
import { anyKey } from "@/shared/i18n";
import { plainNumber } from "@/shared/questions";
import type { SetupLine } from "@/shared/types";
import { UNKNOWN, optionKey, type Setup, type Step, type StepId } from "@/widgets/Wizard/steps";
import { askedSteps, shownLog, type Talk } from "./talk";

export const TALK_LINES = 300;   // lines the server keeps at most
export const TALK_CHARS = 2000;  // characters of a line

// How an answer of the history is named: a step gone from the wizard is no longer at hand
const NUMBERS: ReadonlySet<StepId> = new Set(["ceiling", "input", "power"]);
const LISTS: ReadonlySet<StepId> = new Set(["reserve", "masterOff"]);
const kindOf = (id: StepId): Step["kind"] => (LISTS.has(id) ? "groups" : NUMBERS.has(id) ? "number" : "cards");

// The step of a line: from the wizard, else a bare one of its kind
export const stepOf = (steps: Step[], id: StepId): Step =>
  steps.find((x) => x.id === id) ?? ({ id, kind: kindOf(id), options: [] } as unknown as Step);

// An answer as the client reads it: an option by its name, a number with its unit, a list by its count
export function answerName(s: Pick<Step, "id" | "kind">, value: string, t: TFunction): string {
  if (value === UNKNOWN) return t("wizard.unknown");
  if (s.kind === "groups") return t("sketch.groups", { n: value ? value.split(",").length : 0 });
  if (s.kind === "number") return `${plainNumber(value)} ${t("units.mm")}`;
  return anyKey(t)(optionKey(s.id, value));
}

const cut = (text: string) => (text.length > TALK_CHARS ? `${text.slice(0, TALK_CHARS - 1)}…` : text);

// The whole talk once it is done (no question left): personal — "Мой ремонт" (the specialist)
export function transcript(setup: Setup, talk: Talk, t: TFunction, personal = false): SetupLine[] {
  const say = anyKey(t);
  const steps = askedSteps(setup, talk.picks);
  const out: SetupLine[] = [{ who: "assistant", text: t("sketch.greet") }];
  const me = (text: string) => out.push({ who: "client", text });
  for (const e of shownLog(setup, talk)) {
    if (e.kind === "rest") me(t("sketch.restSay"));
    else if (e.kind === "keep") me(t("sketch.keepSay"));
    else if (e.kind === "change") me(t("sketch.change", { what: say(`wizard.steps.${e.id}.short`) }));
    else if (e.kind === "note") {
      me(e.text);
      out.push({ who: "assistant", text: t("sketch.noted", { context: personal ? "personal" : undefined }) });
    } else {
      out.push({ who: "assistant", text: say(`wizard.steps.${e.id}.title`) });
      me(answerName(stepOf(steps, e.id), e.value, t));
    }
  }
  out.push({ who: "assistant", text: t("sketch.done") }, { who: "client", text: t("sketch.build") });
  // The newest lines matter most when there are too many: the greeting stays, the oldest go
  const kept = out.length > TALK_LINES ? [out[0], ...out.slice(out.length - TALK_LINES + 1)] : out;
  return kept.map((l) => ({ who: l.who, text: cut(l.text) }));
}
