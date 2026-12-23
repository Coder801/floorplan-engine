// "Overview" tab, the first project tab (manifest keys overview and variants of the .epd):
// object and rooms, what is planned (points by kind, panel), plumbing (fixtures, water, sewer,
// estimate), the wiring variant and a comparison with its neighbours (one wizard step answered
// otherwise), source data and questions, and
// the project total: electrical of the chosen variant + plumbing. While prices are off
// (shared/prices.ts) there is no total and the comparison is in metres and devices. Read only:
// every choice, the ceiling height too, is made in the setup wizard.
// Everything is computed by code at build time (epd/overview.py, pipeline.variant_block); this only
// displays it.

import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { cx } from "@/shared/cx";
import { anyKey, locale } from "@/shared/i18n";
import { cents, money as moneyText } from "@/shared/money";
import { PRICES } from "@/shared/prices";
import type { Overview, Project, Question, Variants, VariantSummary } from "@/shared/types";
import { Button } from "@/ui/Button";
import { Card } from "@/ui/Card";
import { Heading } from "@/ui/Heading";
import { StepMark } from "@/ui/StepMark";
import { Tag } from "@/ui/Tag";
import { Text } from "@/ui/Text";
import { useTooltip } from "@/ui/Tooltip";
import { VariantInfo } from "@/widgets/VariantInfo";
import { optionKey, type SetupProgress, type StepId } from "@/widgets/Wizard/steps";
import { activeSummary, breakersOfScheme, neighbours } from "@/widgets/VariantInfo/variants";
import { SEVERITIES, questionCounts } from "./questions";
import { projectTotal } from "./total";
import css from "./OverviewStage.module.scss";

// A name inside a sentence: "По полу" → "по полу"; "N–PE link" keeps its capitals
const lowerFirst = (s: string) => (/^.\p{Ll}/u.test(s) ? s[0].toLocaleLowerCase() + s.slice(1) : s);

interface Props {
  overview: Overview | null;
  variants: Variants | null;
  comparing?: boolean;  // the neighbours of the chosen set are still being read: a quiet line instead of the comparison
  project: Project;
  openQuestions: number;
  canChoose: boolean;
  refreshing?: boolean;  // a rebuild is in progress: values hidden by placeholders, blocks in place
  onEstimate?: () => void;
  onDrawer: (tab: "questions" | "sources") => void;
  onWizard?: () => void;  // the setup wizard; none if there is nothing to ask in the project
  onReset?: () => void;  // "Reset settings" (widgets/ResetSetup); none: no right to it
  setup?: SetupProgress;  // decisions left in the wizard
}

const SETUP_NAMES = 3;  // decisions named in the note; the rest are a number

// What is left to decide: the estimate rests on assumptions until the wizard is done
function SetupNote({ total, open }: { total: number; open: StepId[] }) {
  const { t } = useTranslation();
  const say = anyKey(t);  // a key built from a step, as in Wizard
  const names = open.slice(0, SETUP_NAMES).map((id) => lowerFirst(say(`wizard.steps.${id}.short`))).join(", ");
  const rest = open.length - SETUP_NAMES;
  return (
    <p className={css.setupNote}>
      <b>{t("wizard.notice.title")}</b>{" "}
      {t("wizard.notice.body", { n: open.length, total, list: names })}
      {rest > 0 && ` ${t("wizard.notice.more", { n: rest })}`}.
    </p>
  );
}

const kw = (w: number) => (w / 1000).toLocaleString(undefined, { maximumFractionDigits: 2 });

export function OverviewStage({ overview, variants, comparing = false, project, openQuestions, canChoose, refreshing = false, onEstimate, onDrawer, onWizard, onReset, setup }: Props) {
  const { t, i18n } = useTranslation();
  const { on, tip } = useTooltip();
  const num = (n: number, digits = 2) => n.toLocaleString(i18n.language, { maximumFractionDigits: digits });
  const cash = (n: number, currency: string) => moneyText(n, currency, locale());
  const money = (s: VariantSummary) => cash(s.total, s.currency);
  if (!overview) return <div className={css.stage}><Text tone="muted">{t("overview.noData")}</Text></div>;
  const o = overview.object;
  const facts: [string, string][] = [
    [t("overview.object"), o.object],
    [t("overview.building"), o.building],
    [t("overview.code"), o.code],
    [t("overview.stage"), o.stage],
    [t("overview.organization"), o.organization],
  ];
  const current = variants ? activeSummary(variants) : undefined;
  const grand = PRICES.shown ? projectTotal(current, overview.plumbing?.estimate) : null;
  // Both estimates explain the total: electrical of the chosen variant and plumbing
  const parts = grand && grand.electrical !== undefined && grand.plumbing !== undefined
    ? t("overview.totalParts", { electrical: cash(grand.electrical, grand.currency), plumbing: cash(grand.plumbing, grand.currency) })
    : null;
  // The comparison: the chosen set, then the same set with one wizard step answered otherwise,
  // and how much that changes the estimate
  const delta = (s: VariantSummary, base: VariantSummary) => {
    const d = cents(s.total - base.total);
    return d === 0 ? cash(0, "") : `${d > 0 ? "+" : "−"}${cash(Math.abs(d), s.currency)}`;
  };
  // Less than the chosen set is good (green), more is bad (red): cost, cable, chases and devices alike
  const trend = (d: number) => (cents(d) < 0 ? css.better : cents(d) > 0 ? css.worse : undefined);
  // Without prices: the quantities of a set, beside each how much it differs from the chosen one; a
  // neighbour that changes none of them says nothing here and is left out
  const QUANTITIES = [(s: VariantSummary) => s.cable_m, (s: VariantSummary) => s.chases_m, (s: VariantSummary) => s.devices];
  const gap = (of: (s: VariantSummary) => number, s: VariantSummary, base: VariantSummary) => Math.round(of(s)) - Math.round(of(base));
  const others = !variants || !current ? []
    : neighbours(variants).filter((n) => PRICES.shown || QUANTITIES.some((of) => gap(of, n.summary, current) !== 0));
  // Each quantity takes two columns, the value and its difference, so the numbers line up
  const quantities = (s: VariantSummary, base: VariantSummary | null) => QUANTITIES.map((of, i) => {
    const d = base ? gap(of, s, base) : 0;
    return [
      <td key={`v${i}`} className={css.num}>{num(of(s), 0)}</td>,
      <td key={`d${i}`} className={cx(css.num, css.diff, trend(d))}>{d !== 0 && `${d > 0 ? "+" : "−"}${num(Math.abs(d), 0)}`}</td>,
    ];
  });
  const say = anyKey(t);  // a key built from a step, as in Wizard
  const compareRow = (s: VariantSummary, name: ReactNode, base: VariantSummary | null, key: string) => (
    <tr key={key} className={cx(!base && css.on)}>
      <td tabIndex={0} {...on(t("overview.rowTip", { cable: num(s.cable_m, 0), devices: s.devices, chases: num(s.chases_m, 0) }))}>{name}{s.key === variants?.default && !base && <Tag variant="outline" className={css.tag}>{t("variant.asProject")}</Tag>}</td>
      {PRICES.shown ? (
        <>
          <td className={cx(css.num, base && trend(s.total - base.total))}>{base ? delta(s, base) : ""}</td>
          <td className={css.num}>{s.material === undefined ? "—" : cash(s.material, s.currency)}</td>
          <td className={css.num}>{s.work === undefined ? "—" : cash(s.work, s.currency)}</td>
          <td className={css.num}>{money(s)}</td>
        </>
      ) : quantities(s, base)}
    </tr>
  );
  return (
    // data-tour: the anchors of the client tour (widgets/Tour/steps.ts)
    <div className={cx(css.stage, refreshing && css.skeleton)} aria-busy={refreshing} data-tour="overview">
      <div className={css.body}>
      <article className={css.page}>
        <header className={css.head}>
          <div>
            <Heading level={1}>{t("overview.title")}</Heading>
            <Text tone="muted">{o.name}</Text>
          </div>
          {onWizard && (
            // On a wide screen the side panel lists what is left and opens the wizard (OverviewSummary)
            <div className={cx(css.setup, css.narrowOnly)}>
              {setup && setup.open.length > 0 && <SetupNote {...setup} />}
              {setup && setup.total > 0 && setup.open.length === 0
                ? <Button onClick={onWizard} data-tour="setup-page">{t("overview.progress.edit")}</Button>
                : <Button variant="primary" className={css.primary} onClick={onWizard} data-tour="setup-page">{t("wizard.open")}</Button>}
              {onReset && <Button variant="link" onClick={onReset}>{t("resetSetup.open")}</Button>}
            </div>
          )}
        </header>

        <Card as="section" className={css.card}>
          <Heading level={2}>{t("overview.object")}</Heading>
          <dl className={css.pairs}>
            {facts.filter(([, v]) => v).map(([k, v]) => [<dt key={`k${k}`}>{k}</dt>, <dd key={`v${k}`}>{v}</dd>])}
            <dt>{t("overview.area")}</dt><dd>{num(overview.area)} м²</dd>
            <dt>{t("overview.ceiling")}</dt>
            <dd>
              {num(overview.ceiling.height, 0)} мм
              {overview.ceiling.assumed && <span className="muted"> · {t("overview.assumed")}</span>}
            </dd>
          </dl>
          <table className={css.table}>
            <thead><tr><th>№</th><th>{t("overview.room")}</th><th className={css.num}>{t("overview.area")}, м²</th></tr></thead>
            <tbody>
              {overview.rooms.map((r, i) => (
                <tr key={r.id}>
                  <td className="muted">{i + 1}</td>
                  <td>{r.name}{r.wet && <Tag variant="outline" className={css.tag}>{t("overview.wet")}</Tag>}</td>
                  <td className={css.num}>{num(r.area)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>

        {(overview.points || overview.panel) && (
          <Card as="section" className={css.card}>
            <Heading level={2}>{t("overview.planned")}</Heading>
            {overview.points && (
              <table className={css.table}>
                <thead><tr><th>{t("overview.points")}</th><th className={css.num}>{t("overview.qty")}</th></tr></thead>
                <tbody>
                  {overview.points.map((p) => (
                    <tr key={p.key}><td>{p.text}</td><td className={css.num}>{num(p.count)} {p.unit}</td></tr>
                  ))}
                </tbody>
              </table>
            )}
            {overview.panel && (
              <p className={css.line}>
                <b>{t("overview.panel")}:</b>{" "}
                {t("overview.panelLine", {
                  scheme: lowerFirst(t(`wizard.steps.breakers.options.${breakersOfScheme(overview.panel.scheme)}.name`)), input: overview.panel.input,
                  supply: t(overview.panel.phases === 3 ? "overview.supply3" : "overview.supply1"),
                  devices: overview.panel.devices, groups: overview.panel.groups,
                })}
                <br />
                <span className="muted">{t("overview.load", { installed: kw(overview.panel.installed_w), calculated: kw(overview.panel.calculated_w) })}</span>
              </p>
            )}
          </Card>
        )}

        {overview.plumbing && (() => {
          const pl = overview.plumbing;
          const sewerPipes = pl.sewer.pipes.map((p) => `Ø${p.d} — ${num(p.m, 1)} м`).join(", ");
          return (
            <Card as="section" className={css.card}>
              <Heading level={2}>{t("overview.plumbing")}</Heading>
              {pl.fixtures.length > 0 && (
                <table className={css.table}>
                  <thead><tr><th>{t("overview.fixtures")}</th><th className={css.num}>{t("overview.qty")}</th></tr></thead>
                  <tbody>
                    {pl.fixtures.map((f) => (
                      <tr key={f.type}><td>{f.text}</td><td className={css.num}>{f.count} шт</td></tr>
                    ))}
                  </tbody>
                </table>
              )}
              <p className={css.line}>
                <b>{t("overview.water")}:</b>{" "}
                {t("overview.waterLine", {
                  distribution: t(`overview.distributions.${pl.water.distribution}`),
                  hot: t(`overview.hotFrom.${pl.water.hot ?? "none"}`),
                  cold: num(pl.water.cold_m, 1), hotM: num(pl.water.hot_m, 1), outlets: pl.water.outlets,
                })}
                <br /><span className="muted">{t("overview.waterBrand")}</span>
              </p>
              <p className={css.line}>
                <b>{t("overview.sewer")}:</b>{" "}
                {sewerPipes && <>{sewerPipes}; </>}
                {t("overview.sewerLine", { risers: pl.sewer.risers, bends: pl.sewer.bends, tees: pl.sewer.tees })}
                {pl.sewer.errors > 0 && <span className={css.error}> · {t("overview.sewerErrors", { n: pl.sewer.errors })}</span>}
              </p>
              {PRICES.shown && pl.estimate && (
                <p className={css.line}>
                  <b>{t("overview.plumbingEstimate")}:</b> {cash(pl.estimate.total, pl.estimate.currency)}
                  {pl.estimate.unpriced > 0 && <span className="muted"> · {t("overview.unpriced", { n: pl.estimate.unpriced })}</span>}
                </p>
              )}
              {pl.weak > 0 && <Text size="small" tone="muted">{t("overview.weak", { n: pl.weak })}</Text>}
            </Card>
          );
        })()}

        {variants && (
          <Card as="section" className={css.card}>
            <Heading level={2}>{t("overview.variant")}</Heading>
            <VariantInfo variants={variants} canChoose={canChoose} onEdit={onWizard} />
            {comparing && others.length === 0 && <Text size="small" tone="muted" role="status">{t("overview.comparing")}</Text>}
            {current && others.length > 0 && (
              <>
                <Heading level={3}>{t("overview.compare")}</Heading>
                <Text size="small" tone="muted">{t("overview.compareNote")}</Text>
                <div className={css.scroll}>
                  <table className={css.table}>
                    <thead>
                      <tr>
                        <th>{t("overview.col.change")}</th>
                        {PRICES.shown ? (
                          <>
                            <th className={css.num}>{t("overview.col.delta")}</th>
                            <th className={css.num}>{t("overview.col.material")}</th><th className={css.num}>{t("overview.col.work")}</th>
                            <th className={css.num}>{t("overview.col.total")}</th>
                          </>
                        ) : (
                          <>
                            <th className={css.num} colSpan={2}>{t("overview.qtyCol.cable")}</th>
                            <th className={css.num} colSpan={2}>{t("overview.qtyCol.chases")}</th>
                            <th className={css.num} colSpan={2}>{t("overview.qtyCol.devices")}</th>
                          </>
                        )}
                      </tr>
                    </thead>
                    <tbody>
                      {compareRow(current, t("overview.yourSet"), null, "current")}
                      {others.map((n) => compareRow(
                        n.summary,
                        <><span className="muted">{say(`wizard.steps.${n.step}.short`)}:</span> {lowerFirst(say(optionKey(n.step, n.value)))}</>,
                        current, `${n.step}-${n.value}`,
                      ))}
                    </tbody>
                  </table>
                  {tip}
                </div>
              </>
            )}
          </Card>
        )}

        {/* On a wide screen the side panel holds the questions and sources (OverviewSummary) */}
        <Card as="section" className={cx(css.card, css.narrowOnly)}>
          <Heading level={2}>{t("overview.sources")}</Heading>
          <p className={css.line}>
            {t("overview.sourcesLine", { n: project.sources.length, parsed: project.parsed?.length ?? 0 })}{" "}
            {t("overview.questions", { n: openQuestions })}
          </p>
          <div className={css.actions}>
            <Button onClick={() => onDrawer("questions")}>{t("overview.openQuestions")}</Button>
            <Button onClick={() => onDrawer("sources")}>{t("overview.openSources")}</Button>
          </div>
        </Card>

      </article>
      </div>
      {grand && (
        // The total is pinned to the bottom of the area: it does not scroll away
        <footer className={css.dock}>
          <section className={css.total}>
            <Text as="h2" size="small" tone="muted" weight="medium" className={css.totalTitle}>{t("overview.total")}{parts && <> · {parts}</>}</Text>
            <p className={css.sum}>{cash(grand.total, grand.currency)}</p>
            {grand.work !== undefined && grand.material !== undefined && (
              // Work and materials apart: material prices are not market prices yet
              <dl className={css.split}>
                <div><dt>{t("overview.work")}</dt><dd>{cash(grand.work, grand.currency)}</dd></div>
                <div><dt>{t("overview.materials")}</dt><dd>{cash(grand.material, grand.currency)}</dd></div>
              </dl>
            )}
            <Button variant="primary" className={css.primary} disabled={!onEstimate} onClick={onEstimate}>{t("overview.openEstimate")}</Button>
          </section>
        </footer>
      )}
    </div>
  );
}

// Tab side panel: what is left to do, always in sight while the page
// scrolls: the setup progress (wizard steps, an open one opens the wizard on it) and the
// unresolved questions by weight (the drawer opens from the header tabs). When every step is
// decided, the list folds into one line with a secondary "Change"; the
// yellow "Set up the project" is there only while steps are open. Below the narrow breakpoint
// the panel folds under the drawing, so the page keeps its own note and "Source data" card there
interface SummaryProps {
  setup: SetupProgress | null;
  questions: Question[];
  onWizard?: (step?: StepId) => void;  // none: no right to choose, the list is read only
  onReset?: () => void;
  refreshing?: boolean;
}

export function OverviewSummary({ setup, questions, onWizard, onReset, refreshing = false }: SummaryProps) {
  const { t } = useTranslation();
  const say = anyKey(t);  // a key built from a step, as in Wizard
  const counts = questionCounts(questions);
  const open = SEVERITIES.reduce((n, s) => n + counts[s], 0);
  const done = setup ? setup.total - setup.open.length : 0;
  const settled = !!setup && setup.open.length === 0;
  return (
    <div className={cx(css.sideBody, refreshing && css.skeleton)}>
      {setup && setup.total > 0 && (
        <section className={css.block}>
          <Heading level={3}>{t("overview.progress.title")}</Heading>
          {settled ? (
            <div className={css.settled}>
              <StepMark done label={t("overview.progress.decided")} />
              <Text size="small">{t("overview.progress.done", { done, total: setup.total })}</Text>
              {onWizard && <Button onClick={() => onWizard()} data-tour="setup">{t("overview.progress.edit")}</Button>}
            </div>
          ) : (
            <>
              <ul className={css.steps}>
                {setup.steps.map((id) => {
                  const todo = setup.open.includes(id);
                  const name = say(`wizard.steps.${id}.short`);
                  return (
                    <li key={id} className={cx(todo && css.todo)}>
                      <StepMark done={!todo} label={t(todo ? "overview.progress.open" : "overview.progress.decided")} />
                      {todo && onWizard
                        ? <Button variant="link" className={css.stepLink} onClick={() => onWizard(id)}>{name}</Button>
                        // Decided as "there will be none": the word, not a strike-through
                        : <span>{name}{setup.declined.includes(id) && <> — {t("overview.progress.no")}</>}</span>}
                    </li>
                  );
                })}
              </ul>
              <Text size="small" tone="muted">{t("overview.progress.done", { done, total: setup.total })}</Text>
              {onWizard && (
                <Button variant="primary" size="lg" block className={css.wizardOpen} onClick={() => onWizard()} data-tour="setup">{t("wizard.open")}</Button>
              )}
            </>
          )}
          {onReset && <Button variant="link" className={css.reset} onClick={onReset}>{t("resetSetup.open")}</Button>}
        </section>
      )}
      <section className={css.block}>
        <Heading level={3}>{t("overview.openQuestions")}</Heading>
        {open === 0 ? <Text size="small" tone="muted">{t("overview.progress.noQuestions")}</Text> : (
          <dl className={css.side}>
            {SEVERITIES.filter((s) => counts[s] > 0).map((s) => [
              <dt key={`k${s}`}><span className={`sev-${s}`} aria-hidden="true">●</span> {t(`severity.${s}`)}</dt>,
              <dd key={`v${s}`}>{counts[s]}</dd>,
            ])}
          </dl>
        )}
      </section>
    </div>
  );
}
