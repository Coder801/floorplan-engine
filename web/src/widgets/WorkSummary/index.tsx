// Side panel of the "Tasks" tab: the plan in numbers — state, who approved and when, model
// version, work / materials / total / paid, accepted tasks, lines without a price. The only place
// of the sums on a wide screen (none while prices are off, shared/prices.ts); "the model changed after the plan" is the banner over the tasks

import { useTranslation } from "react-i18next";
import { locale } from "@/shared/i18n";
import { money } from "@/shared/money";
import { PRICES } from "@/shared/prices";
import type { WorkState } from "@/shared/types";
import { behalfText, day } from "@/shared/work";
import { Text } from "@/ui/Text";
import css from "./WorkSummary.module.scss";

export function WorkSummary({ state }: { state: WorkState | null }) {
  const { t } = useTranslation();
  const plan = state?.plan;
  if (!state || !plan || (plan.state === "draft" && !state.can.work_manage && !state.can.work_do)) {
    return <Text tone="muted">{t("work.summary.none")}</Text>;
  }
  const loc = locale();
  const m = (v: number) => money(v, plan.currency, loc);
  const tt = plan.totals;
  return (
    <div className={css.summary}>
      <dl className={css.pairs}>
        <dt>{t("work.summary.state")}</dt><dd>{t(`work.plan.${plan.state}`)}</dd>
        {plan.approved_at && (
          <>
            <dt>{t("work.summary.approved")}</dt>
            <dd>
              {day(plan.approved_at, loc)}{plan.approved_by ? ` · ${plan.approved_by}` : ""}
              {plan.approved_on_behalf && <span className={css.behalf}>{behalfText(plan.approved_on_behalf, "plan")}</span>}
            </dd>
          </>
        )}
        {plan.closed_at && <><dt>{t("work.summary.closed")}</dt><dd>{day(plan.closed_at, loc)}</dd></>}
        {plan.model_version !== null && <><dt>{t("work.summary.version")}</dt><dd>{plan.model_version}</dd></>}
        <dt>{t("work.accepted")}</dt><dd>{t("work.ofN", { n: tt.accepted, m: tt.tasks })}</dd>
      </dl>
      {PRICES.shown && (
        <>
          <dl className={css.totals}>
            <dt>{t("work.card.work")}</dt><dd>{m(tt.work)}</dd>
            <dt>{t("work.card.materials")}</dt><dd>{m(tt.material)}</dd>
            <dt className={css.grand}>{t("work.card.total")}</dt><dd className={css.grand}>{m(tt.total)}</dd>
            <dt>{t("work.card.paid")}</dt><dd>{m(tt.paid)}</dd>
            <dt>{t("work.summary.left")}</dt><dd>{m(Math.max(0, tt.total - tt.paid))}</dd>
          </dl>
          {tt.unpriced > 0 && <Text size="small" tone="major">{t("work.card.unpricedNote", { n: tt.unpriced })}</Text>}
          <Text size="small" tone="muted">{t("work.summary.lead")}</Text>
        </>
      )}
    </div>
  );
}
