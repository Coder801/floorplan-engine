// The client's view of the "Tasks" tab (work_accept without work_do and work_manage; a view code
// too): a list in work order made for a phone — number, title, a big status, the sum and what is
// needed from them ("Approve the plan", "Accept the work", "Agree to the extra work"). A row
// opens the task card. A plan the studio has not sent yet is not shown (WorkStage: empty).

import { useTranslation } from "react-i18next";
import { cx } from "@/shared/cx";
import { locale } from "@/shared/i18n";
import { money } from "@/shared/money";
import { PRICES } from "@/shared/prices";
import type { WorkState } from "@/shared/types";
import { behalfText, modelChanged, ordered, planNeed, progressOf, splitText, taskNeed, type WorkRun } from "@/shared/work";
import { Card } from "@/ui/Card";
import { Heading } from "@/ui/Heading";
import { Text } from "@/ui/Text";
import { WorkPlanActions } from "@/widgets/WorkPlanActions";
import { WorkStatusBadge } from "@/widgets/WorkStatusBadge";
import css from "./WorkList.module.scss";

interface Props {
  state: WorkState;
  run: WorkRun;
  busy: boolean;
  open: string | null;
  onOpen: (task: string) => void;
}

export function WorkList({ state, run, busy, open, onOpen }: Props) {
  const { t } = useTranslation();
  const plan = state.plan!;
  const m = (v: number) => money(v, plan.currency, locale());
  const need = planNeed(state);
  const working = plan.state === "approved" || plan.state === "closed";
  const tasks = ordered(state.tasks);
  const p = progressOf(plan.totals);
  const asks = tasks.filter((task) => taskNeed(task, plan, state.can)).length;
  return (
    <div className={css.list}>
      <header className={css.head}>
        <Heading level={1}>{t("work.title")}</Heading>
        {modelChanged(state) && <Text size="small" tone="major">{t("work.modelChanged", { plan: plan.model_version, now: state.model_version })}</Text>}
        {/* The sums: on a wide screen they are in the side panel (WorkSummary), here only on a narrow one */}
        {(PRICES.shown || working) && (
          <dl className={css.sums}>
            {PRICES.shown && (
              <>
                <dt>{t("work.card.work")}</dt><dd>{m(plan.totals.work)}</dd>
                <dt>{t("work.card.materials")}</dt><dd>{m(plan.totals.material)}</dd>
                <dt>{t("work.card.total")}</dt><dd>{m(plan.totals.total)}</dd>
                {working && <><dt>{t("work.card.paid")}</dt><dd>{m(plan.totals.paid)}</dd></>}
              </>
            )}
            {working && <><dt>{t("work.accepted")}</dt><dd>{t("work.ofN", { n: p.accepted, m: p.tasks })}</dd></>}
          </dl>
        )}
        {plan.state === "closed" && <Text tone="muted">{t("work.plan.closed")}</Text>}
        {plan.approved_on_behalf && <p className={css.behalf}>{behalfText(plan.approved_on_behalf, "plan")}</p>}
        {need && (
          <Card padding="sm" className={css.ask}>
            <Heading level={2}>{t(`work.need.${need}`)}</Heading>
            <Text tone="muted">{t("work.approveLead")}</Text>
            <WorkPlanActions state={state} run={run} busy={busy} only={["approve"]} big />
          </Card>
        )}
        {asks > 0 && <Text weight="medium">{t("work.asksN", { n: asks })}</Text>}
      </header>
      <ol className={css.items}>
        {tasks.map((task, i) => {
          const ask = taskNeed(task, plan, state.can);
          return (
            <li key={task.id}>
              <Card as="button" type="button" padding="sm" interactive className={cx(css.item, ask && css.asked, task.id === open && css.open)}
                    aria-pressed={task.id === open} onClick={() => onOpen(task.id)}>
                <span className={css.num}>{i + 1}</span>
                <span className={css.body}>
                  <b className={css.name}>{task.title}{task.extra && <span className={css.extra}> · {t("work.extra")}</span>}</b>
                  <span className={css.row}>
                    {working ? <WorkStatusBadge status={task.status} big /> : <span />}
                    {PRICES.shown && <span className={css.sum}>{m(task.total)}</span>}
                  </span>
                  {PRICES.shown && <span className={css.split}>{splitText(task.work_total, task.material_total, plan.currency, task.materials_included)}</span>}
                  {ask && <span className={css.need}>{t(`work.need.${ask}`)} →</span>}
                  {PRICES.shown && !ask && task.settled && task.total > 0 && <span className={css.paid}>{t("work.paidMark")}</span>}
                </span>
              </Card>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
