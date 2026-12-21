// The "Tasks" tab (docs/work-tasks.md): installation by tasks in place of the drawing. The studio
// and installers (work_manage or work_do) get the board (widgets/WorkBoard), the client and a view
// code — the list in work order (widgets/WorkList). No plan yet: "Create tasks from the estimate"
// for the studio, "The studio is still preparing the plan" for the others. The data and writes are
// the page's (useWork.ts): every write replaces the whole state; the card is in the side panel.
// With a plan, a switch on top: "Tasks | Purchase" (docs/purchasing.md); purchase is the list
// (widgets/PurchaseStage) the page hands in.

import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { WorkState, WorkStatus } from "@/shared/types";
import { emptyOf, layoutOf, type WorkRun } from "@/shared/work";
import { Card } from "@/ui/Card";
import { ErrorState } from "@/ui/ErrorState";
import { Heading } from "@/ui/Heading";
import { MarkLoader } from "@/ui/MarkLoader";
import { SegmentedControl } from "@/ui/SegmentedControl";
import { Text } from "@/ui/Text";
import { WorkBoard } from "@/widgets/WorkBoard";
import { WorkList } from "@/widgets/WorkList";
import { WorkPlanActions } from "@/widgets/WorkPlanActions";
import css from "./WorkStage.module.scss";

interface Props {
  state: WorkState | null;
  error: string | null;
  busy: boolean;
  run: WorkRun;
  open: string | null;
  onOpen: (task: string, intent?: WorkStatus) => void;   // intent: a drop on the board the card finishes
  view?: WorkView;
  onView?: (view: WorkView) => void;   // none: no switch, the tasks alone
  purchase?: ReactNode;                // the purchase list, shown in the "purchase" view
}

export type WorkView = "tasks" | "purchase";
const VIEWS: WorkView[] = ["tasks", "purchase"];

export function WorkStage({ state, error, busy, run, open, onOpen, view = "tasks", onView, purchase }: Props) {
  const { t } = useTranslation();
  if (!state) {
    return error ? <ErrorState>{error}</ErrorState> : (
      <div className={css.loading} role="status"><MarkLoader /><Text as="span" size="small" tone="muted">{t("work.loading")}</Text></div>
    );
  }
  const empty = emptyOf(state);
  // A refusal without an open card (plan buttons, the add form) is said over the board
  const shownError = error && !open ? <div className={css.error} role="alert">{error}</div> : null;
  if (empty) {
    return (
      <div className={css.empty}>
        <Card padding="md" className={css.emptyCard}>
          <Heading level={1}>{t("work.title")}</Heading>
          <Text tone="muted">{t(`work.empty.${empty}`)}</Text>
          {empty === "create" && <WorkPlanActions state={state} run={run} busy={busy} />}
          {shownError}
        </Card>
      </div>
    );
  }
  const layout = layoutOf(state.can);
  const tasks = layout === "board"
    ? <WorkBoard state={state} run={run} busy={busy} open={open} onOpen={onOpen} />
    : <WorkList state={state} run={run} busy={busy} open={open} onOpen={onOpen} />;
  if (!onView) {
    return <>{tasks}{shownError && <div className={css.toast}>{shownError}</div>}</>;
  }
  const shown = view === "purchase" && purchase ? "purchase" : "tasks";
  return (
    <div className={css.frame}>
      <div className={css.switch}>
        <SegmentedControl label={t("purchase.switch")} value={shown} onChange={onView}
                          options={VIEWS.map((v) => ({ value: v, label: t(v === "tasks" ? "work.tab" : "purchase.tab") }))} />
      </div>
      <div className={css.body}>{shown === "purchase" ? purchase : tasks}</div>
      {shownError && shown === "tasks" && <div className={css.toast}>{shownError}</div>}
    </div>
  );
}
