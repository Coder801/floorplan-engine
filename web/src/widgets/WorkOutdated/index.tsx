// "The plan is from an older build" (decision 2026-12-21, docs/work-tasks.md, "Черновик после
// пересборки"): the server remakes an untouched draft by itself on every build; a draft the studio
// edited and any proposed plan stay and come with plan.outdated. The studio (work_manage) sees a
// band over the board with "Remake the plan": a dialog says the plan edits are lost, then
// POST /work/plan/discard and POST /work/plan — the plan is made again from the latest draft.
// The others never see it (shared/work.ts, showOutdated).

import { useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { createWorkPlan, workPlanAction } from "@/shared/api";
import type { WorkState } from "@/shared/types";
import { showOutdated, type WorkRun } from "@/shared/work";
import { Button } from "@/ui/Button";
import { Heading } from "@/ui/Heading";
import { Modal } from "@/ui/Modal";
import { Stack } from "@/ui/Stack";
import { Text } from "@/ui/Text";
import css from "./WorkOutdated.module.scss";

interface Props {
  state: WorkState;
  run: WorkRun;
  busy: boolean;
}

export function WorkOutdated({ state, run, busy }: Props) {
  const { t } = useTranslation();
  const [asking, setAsking] = useState(false);
  const title = useId();
  const lead = useId();
  if (!showOutdated(state)) return null;
  // Discard, then create: one write for the page, the answer of the second is the new state
  const remake = () => void run(async (key) => {
    await workPlanAction(key, "discard");
    return createWorkPlan(key);
  }).then(() => setAsking(false));
  return (
    <div className={css.band} role="status">
      <Text as="span" size="small">{t("work.outdated.text")}</Text>
      <Button size="sm" variant="primary" disabled={busy} onClick={() => setAsking(true)}>{t("work.outdated.remake")}</Button>
      {asking && (
        <Modal size="sm" role="alertdialog" busy={busy} onClose={busy ? undefined : () => setAsking(false)} labelledBy={title} describedBy={lead}>
          <Heading level={2} id={title}>{t("work.outdated.title")}</Heading>
          <Text id={lead}>{t("work.outdated.lead")}</Text>
          <Stack direction="row" gap={2} className={css.buttons}>
            <Button variant="danger" disabled={busy} onClick={remake}>{t("work.outdated.ok")}</Button>
            <Button disabled={busy} onClick={() => setAsking(false)}>{t("work.outdated.cancel")}</Button>
          </Stack>
        </Modal>
      )}
    </div>
  );
}
