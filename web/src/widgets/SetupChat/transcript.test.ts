import { beforeAll, describe, expect, it } from "vitest";
import i18n from "@/shared/i18n";
import { project, question } from "@/shared/testData";
import { setupOf } from "@/widgets/Wizard/steps";
import { answer, decideRest, keep, reopen, type Talk } from "./talk";
import { TALK_CHARS, TALK_LINES, transcript } from "./transcript";

const panel = (id: string, over = {}) => question({ id, stage: "panel", answer: "choice", unit: undefined, ...over });
const p = project({ report: { questions: [
  panel("panel_phases", { options: ["1", "3"], assumption: 1 }),
  panel("panel_master", { options: ["yes", "no"], assumption: "no" }),
], issues: [] } });
const setup = setupOf(p, null, null, null);
const start: Talk = { picks: {}, log: [] };
const t = i18n.t.bind(i18n);
const lines = (talk: Talk, personal = false) => transcript(setup, talk, t, personal).map((l) => `${l.who}: ${l.text}`);

describe("transcript: the setup chat as text", () => {
  beforeAll(async () => { await i18n.changeLanguage("ru"); });

  it("the greeting, each question and its answer by name, the closing words and the button", () => {
    const talk = answer(answer(start, "phases", "3"), "master", "no");
    expect(lines(talk)).toEqual([
      `assistant: ${t("sketch.greet")}`,
      "assistant: Сколько фаз на вводе?", "client: Три фазы, 400 В",
      "assistant: Нужен ли мастер-выключатель у входа?", "client: Не нужен",
      `assistant: ${t("sketch.done")}`, "client: Собрать проект",
    ]);
  });

  it("a changed answer stays with the change and the new one; «keep», «the rest», own words with the reply", () => {
    let talk = answer(start, "phases", "3");
    talk = keep(reopen(talk, "phases"));
    talk = { ...talk, log: [...talk.log, { kind: "note", text: "Добавьте розетку на балконе" }] };
    talk = decideRest(setup, talk);
    expect(lines(talk).slice(1, -2)).toEqual([
      "assistant: Сколько фаз на вводе?", "client: Три фазы, 400 В",
      "client: Хочу изменить ответ: Фазы на вводе", "client: Оставлю как было.",
      "client: Добавьте розетку на балконе", "assistant: Записал и передал студии.",
      "client: Дальше решите сами.",
    ]);
    expect(lines(talk, true)).toContain("assistant: Записал и передал специалисту.");
  });

  it("long words are cut, too many lines keep the greeting and the newest", () => {
    const note = (text: string) => ({ kind: "note" as const, text });
    const long = transcript(setup, { ...start, log: [note("я".repeat(5000))] }, t);
    expect(long[1].text).toHaveLength(TALK_CHARS);
    const many = transcript(setup, { ...start, log: Array.from({ length: 400 }, (_, i) => note(`n${i}`)) }, t);
    expect(many).toHaveLength(TALK_LINES);
    expect(many[0].text).toBe(t("sketch.greet"));
    expect(many.at(-1)?.text).toBe("Собрать проект");
  });
});
