// The chat beside the preliminary sketch (pages/Sketch): the questions of the setup wizard a client
// can answer, asked by the assistant one at a time (talk.ts); the rest is settled as typical. Options are cards under the question, a number and the
// client's own words go through the input (a height with its unit too: "2900 мм", "2,9 м"); words that are no answer go to the studio as a general
// message (POST /threads, the right note, only with the database) and the question stays. Any
// answer can be changed until the end. Nothing is written before "Build the project": then all
// the answers go together, with one rebuild (as in widgets/Wizard). No prices here: the summary
// of variants is not read for them. A new message rises with a fade (decision 2026-12-18): the
// answer first, then the next question and its options one after another. It reads as a chat: a
// frame, the assistant with its mark in the head and beside its messages, and the dots of typing
// before each of its messages (typed.ts): the options come with the question, a click on the dots
// ends the wait.

import { useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { WizardBody } from "@/shared/api";
import { cx } from "@/shared/cx";
import { anyKey } from "@/shared/i18n";
import { plainNumber } from "@/shared/questions";
import { threadsApi, type ThreadsApi } from "@/shared/threads";
import type { Project } from "@/shared/types";
import { Button } from "@/ui/Button";
import { Heading } from "@/ui/Heading";
import { IconButton } from "@/ui/IconButton";
import { Logo } from "@/ui/Logo";
import { Tag } from "@/ui/Tag";
import { Text } from "@/ui/Text";
import { TextField } from "@/ui/TextField";
import { ReserveList } from "@/widgets/ReserveList";
import { reserveOn } from "@/widgets/ReserveList/reserve";
import { CEILING_MAX, CEILING_MIN, typedCeiling } from "@/widgets/Wizard/ceiling";
import { UNKNOWN, initialPicks, invalid, isPicked, optionKey, wizardBody, type Setup, type Step, type StepId } from "@/widgets/Wizard/steps";
import { answer, askedSteps, currentStep, decideRest, keep, loadTalk, newTalk, progressOf, reopen, saveTalk, settled, shownLog, type Talk } from "./talk";
import { useTyping } from "./typed";
import css from "./SetupChat.module.scss";

const MAX = 2000;  // characters of a message
// How an answer of the history is named: a step gone from the wizard is no longer at hand
const NUMBERS: ReadonlySet<StepId> = new Set(["ceiling", "input", "power"]);
const LISTS: ReadonlySet<StepId> = new Set(["reserve", "masterOff"]);
const kindOf = (id: StepId): Step["kind"] => (LISTS.has(id) ? "groups" : NUMBERS.has(id) ? "number" : "cards");

interface Props {
  project: Project;
  setup: Setup;
  onBuild: (body: WizardBody) => Promise<void>;  // saves the answers and opens the project; a refusal rejects
  onAsIs: () => void;                            // opens the project without the answers (after a refusal)
  api?: Pick<ThreadsApi, "general">;
  preview?: boolean;                             // shown to the studio (?sketch): nothing is kept or sent
}

export function SetupChat({ project: p, setup, onBuild, onAsIs, api = threadsApi, preview = false }: Props) {
  const { t } = useTranslation();
  const say = anyKey(t);
  const [talk, setTalk] = useState<Talk>(() => (preview ? newTalk(setup) : loadTalk(p, setup)));
  const [draft, setDraft] = useState("");
  const [groups, setGroups] = useState<string | null>(null);  // ticks of a list before "Done"
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);  // under the input: a wrong number, a message not sent
  const [refused, setRefused] = useState<string | null>(null);  // the build was refused
  const [asked, setAsked] = useState<string | null>(null);      // the question that is said: its options are shown
  const log = useRef<HTMLDivElement>(null);
  const latest = useRef<HTMLDivElement>(null);
  useEffect(() => { if (!preview) saveTalk(p, talk); }, [p, talk, preview]);

  const step = currentStep(setup, talk);
  const steps = askedSteps(setup, talk.picks);
  const before = initialPicks(setup);
  const shown = shownLog(setup, talk);
  // A talk that is continued (a reload) starts with the greeting already said
  const greeted = useRef(shown.length > 0);
  const [hello, setHello] = useState(greeted.current);
  const at = step?.id ?? "done";
  // The question being asked starts at the top of the chat: its options may be taller than it
  useEffect(() => {
    const box = log.current, el = latest.current;
    if (box && el && shown.length) box.scrollTop = el.offsetTop;
  }, [at, shown.length]);

  const change = (next: Talk) => { setTalk(next); setDraft(""); setGroups(null); setProblem(null); setRefused(null); };
  const choose = (id: StepId, value: string) => change(answer(talk, id, value));

  const optionName = (s: Step, value: string): string => {
    if (value === UNKNOWN) return t("wizard.unknown");
    if (s.kind === "groups") return t("sketch.groups", { n: value ? value.split(",").length : 0 });
    if (s.kind === "number") return `${plainNumber(value)} ${t("units.mm")}`;
    return say(optionKey(s.id, value));
  };
  const assumed = (s: Step) => s.question?.assumption ?? s.assumed;
  const unknownNote = (s: Step) => {
    const value = assumed(s);
    if (s.kind === "groups") return t("wizard.unknownGroups");
    return value === undefined || value === null ? t("wizard.unknownNote") : t("wizard.unknownValue", { value: optionName(s, plainNumber(value)) });
  };
  // The value the model holds now is only marked, not chosen for the person
  const inModel = (s: Step): string | undefined => {
    const held = before[s.id] === UNKNOWN ? undefined : before[s.id];
    const value = held ?? assumed(s);
    return value === undefined || value === null ? undefined : plainNumber(value);
  };
  const presets = (s: Step) => {
    const now = inModel(s);
    return [...new Set([...(now ? [now] : []), ...s.options]), ...(s.question ? [UNKNOWN] : [])];
  };

  const canNote = preview || (p.can?.note === true && p.work === true);
  const input = canNote || step?.kind === "number";
  const send = () => {
    const text = draft.trim();
    if (!text || busy) return;
    // A height as a person writes it ("2900 мм", "2,9 м") is an answer, not a message to the studio
    const number = step?.kind === "number" ? (step.id === "ceiling" ? typedCeiling(text) : text) : null;
    if (step && number && !invalid(step, number)) { choose(step.id, number); return; }
    const named = step?.kind === "cards" ? step.options.find((v) => optionName(step, v).toLowerCase() === text.toLowerCase()) : undefined;
    if (step && named) { choose(step.id, named); return; }
    // A number out of its limits is a mistake, not a message
    if (step?.kind === "number" && (!canNote || /^[\d\s.,]+(мм|mm|см|cm|м|m)?\.?$/i.test(text))) {
      setProblem(t("overview.ceilingRange", { min: CEILING_MIN, max: CEILING_MAX }));
      return;
    }
    setBusy(true);
    setProblem(null);
    (preview ? Promise.resolve() : api.general(p.id, text)).then(
      () => { setTalk((was) => ({ ...was, log: [...was.log, { kind: "note", text }] })); setDraft(""); },
      (e: Error) => setProblem(e.message),
    ).finally(() => setBusy(false));
  };
  const build = () => {
    setBusy(true);
    setRefused(null);
    onBuild(wizardBody(setup, settled(setup, talk.picks))).catch((e: Error) => setRefused(e.message)).finally(() => setBusy(false));
  };

  const progress = progressOf(setup, talk);
  return (
    <section className={css.chat} aria-label={t("sketch.chat")}>
      <header className={css.head}>
        <Avatar big />
        <div className={css.who}>
          <Heading level={2} size="subheading">{t("feed.assistant")}</Heading>
          <span className={css.progress}>
            {t("sketch.chat")}{step && " · "}{step && <span className="mono">{t("sketch.progress", progress)}</span>}
          </span>
        </div>
        {step && <Button variant="link" size="sm" className={css.rest} onClick={() => change(decideRest(setup, talk))}>{t("sketch.rest")}</Button>}
      </header>
      <div ref={log} className={css.log} role="log" aria-live="polite">
        {greeted.current ? <Bubble still>{t("sketch.greet")}</Bubble> : <Typed text={t("sketch.greet")} onDone={() => setHello(true)} />}
        {shown.map((e, i) => {
          if (e.kind === "rest") return <Bubble key={`rest${i}`} mine>{t("sketch.restSay")}</Bubble>;
          if (e.kind === "keep") return <Bubble key={`keep${i}`} mine>{t("sketch.keepSay")}</Bubble>;
          if (e.kind === "change") return <Bubble key={`change${i}`} mine>{t("sketch.change", { what: t(`wizard.steps.${e.id}.short`) })}</Bubble>;
          if (e.kind === "note") {
            return [
              <Bubble key={`note${i}`} mine>{e.text}</Bubble>,
              <Typed key={`noted${i}`} after text={t("sketch.noted", { context: p.personal ? "personal" : undefined })} />,
            ];
          }
          const s = steps.find((x) => x.id === e.id) ?? ({ id: e.id, kind: kindOf(e.id), options: [] } as unknown as Step);
          return [
            <Bubble key={`q${i}`} still>{say(`wizard.steps.${s.id}.title`)}</Bubble>,
            <Bubble key={`a${i}`} mine old={e.state !== "live"}>
              <span className={css.value}>{optionName(s, e.value)}</span>
              {e.state === "live" && !talk.reopened ? (
                <Button variant="link" size="sm" className={css.edit} disabled={busy}
                        aria-label={`${t("sketch.edit")}: ${t(`wizard.steps.${s.id}.short`)}`}
                        onClick={() => change(reopen(talk, s.id))}>{t("sketch.edit")}</Button>
              ) : e.state !== "live" && <span className={css.mark}>{t(`sketch.${e.state}`)}</span>}
            </Bubble>,
          ];
        })}
        <div key={at} ref={latest} className={css.now}>
          {step ? (
            <>
              <Typed hold={!hello} lead={say(`wizard.steps.${step.id}.title`)} text={say(`wizard.steps.${step.id}.why`)} onDone={() => setAsked(at)} />
              {asked === at && step.kind === "cards" && (
                <div className={css.options} role="group" aria-label={say(`wizard.steps.${step.id}.title`)}>
                  {step.options.map((v) => (
                    <button type="button" key={v} className={cx(css.option, talk.reopened === step.id && talk.picks[step.id] === v && css.on)}
                            onClick={() => choose(step.id, v)}>
                      <b>{optionName(step, v)}</b>
                      <Text as="span" size="small" tone="muted">{v === UNKNOWN ? unknownNote(step) : say(`wizard.steps.${step.id}.options.${v}.note`)}</Text>
                      {v !== UNKNOWN && inModel(step) === v && <Tag variant="outline">{t("wizard.current")}</Tag>}
                    </button>
                  ))}
                </div>
              )}
              {asked === at && step.kind === "number" && (
                <div className={css.presets} role="group" aria-label={say(`wizard.steps.${step.id}.title`)}>
                  {presets(step).map((v) => <Button key={v} size="lg" onClick={() => choose(step.id, v)}>{optionName(step, v)}</Button>)}
                </div>
              )}
              {asked === at && step.kind === "groups" && <Groups setup={setup} value={groups ?? talk.picks[step.id]} note={unknownNote(step)}
                                                 onChange={setGroups} onDone={(v) => choose(step.id, v)} />}
              {asked === at && talk.reopened === step.id && (
                <div className={css.presets}>
                  <Button size="lg" onClick={() => change(keep(talk))}>
                    {t("sketch.keep", { value: optionName(step, talk.picks[step.id]!) })}
                  </Button>
                </div>
              )}
            </>
          ) : (
            <>
              <Typed hold={!hello} text={t("sketch.done")} onDone={() => setAsked(at)} />
              {refused && <Text tone="major" role="alert">{t("sketch.failed", { message: refused })}</Text>}
              {asked === at && (
                <div className={css.presets}>
                  <Button variant="primary" size="lg" disabled={busy} onClick={build}>{t("sketch.build")}</Button>
                  {refused && <Button size="lg" disabled={busy} onClick={onAsIs}>{t("sketch.asIs")}</Button>}
                </div>
              )}
            </>
          )}
        </div>
      </div>
      {input && (
        <form className={css.dock} onSubmit={(ev) => { ev.preventDefault(); send(); }}>
          <TextField size="lg" autoComplete="off" maxLength={MAX} value={draft} disabled={busy} error={problem}
                     inputMode={step?.kind === "number" && !canNote ? "decimal" : undefined}
                     aria-label={step?.kind === "number" ? t("sketch.number", { unit: t("units.mm") }) : t("sketch.input")}
                     placeholder={step?.kind === "number" ? t("sketch.number", { unit: t("units.mm") }) : t("sketch.input")}
                     onChange={(ev) => { setDraft(ev.target.value); setProblem(null); }} />
          <IconButton type="submit" variant="framed" size="lg" label={t("sketch.send")} disabled={busy || !draft.trim()}>
            <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
              <path d="M9 15V3M4 8l5-5 5 5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="square" />
            </svg>
          </IconButton>
        </form>
      )}
    </section>
  );
}

// still: a question already answered takes the place of the one just asked, so it does not rise
// again; after: a reply that comes right behind the client's message
function Bubble({ mine = false, still = false, after = false, old = false, onClick, children }: {
  mine?: boolean; still?: boolean; after?: boolean; old?: boolean; onClick?: () => void; children: ReactNode;
}) {
  return (
    <div className={cx(css.row, mine && css.mine, still && css.still, after && css.after, old && css.old)} onClick={onClick}>
      {!mine && <Avatar />}
      <div className={css.bubble}>{children}</div>
    </div>
  );
}

// A message of the assistant: the dots of typing for a random while (typed.ts), then the message
// whole — the lead in bold, then the text. hold: not yet, an earlier message is still on its way
function Typed({ lead, text, after, hold, onDone }: { lead?: string; text: string; after?: boolean; hold?: boolean; onDone?: () => void }) {
  const { t } = useTranslation();
  const [said, finish] = useTyping((lead?.length ?? 0) + text.length, onDone, hold);
  if (hold) return null;
  if (!said) {
    return (
      <Bubble key="dots" after={after} onClick={finish}>
        <span className={css.dots} role="img" aria-label={t("feed.typing")}><i /><i /><i /></span>
      </Bubble>
    );
  }
  return <Bubble key="said">{lead && <b>{lead}</b>}<span>{text}</span></Bubble>;
}

// The assistant: the mark of Shtroba in a soft square
function Avatar({ big = false }: { big?: boolean }) {
  return <span className={cx(css.avatar, big && css.big)} aria-hidden="true"><Logo size={big ? 20 : 14} /></span>;
}

// A list of panel groups: the set of the project is ticked until it is changed; "Done" agrees with it
function Groups({ setup, value, note, onChange, onDone }: {
  setup: Setup; value: string | undefined; note: string; onChange: (v: string) => void; onDone: (v: string) => void;
}) {
  const { t } = useTranslation();
  const set = isPicked(value) && value !== UNKNOWN ? value!.split(",") : reserveOn(setup.reserve!);
  return (
    <div className={css.groups}>
      <ReserveList reserve={setup.reserve!} value={set} onChange={(g) => onChange(g.join())} />
      <div className={css.presets}>
        <Button variant="primary" size="lg" disabled={!set.length} onClick={() => onDone(set.join())}>{t("sketch.ready")}</Button>
        <Button size="lg" title={note} onClick={() => onDone(UNKNOWN)}>{t("wizard.unknown")}</Button>
      </div>
    </div>
  );
}
