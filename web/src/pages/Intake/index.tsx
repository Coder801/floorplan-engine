// "Мой ремонт" before the viewer (docs/my-renovation-launch.md): the screen over the whole page
// while a client has nothing to view yet. upload — no project yet: the upload form; queued and
// in_progress — the promise to answer within a business day (by e-mail, or in Telegram after a
// phone login); needs_input — what the operator asks for and the same form for more files. Which
// screen — shared/intake.ts, intakeScreen. While the project waits, its card is asked for every
// POLL_MS with the tab visible: a new status (ready — the viewer) comes without a reload.

import { useEffect, useId, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { getProject } from "@/shared/api";
import { locale } from "@/shared/i18n";
import { POLL_MS, reachOf, type IntakeScreen } from "@/shared/intake";
import type { ProjectSummary } from "@/shared/types";
import { BRAND, STAGE } from "@/shared/version";
import { Card } from "@/ui/Card";
import { Heading } from "@/ui/Heading";
import { Logo } from "@/ui/Logo";
import { MarkLoader } from "@/ui/MarkLoader";
import { Stack } from "@/ui/Stack";
import { Text } from "@/ui/Text";
import { IntakeUpload, type IntakeSend } from "@/widgets/IntakeUpload";
import css from "./Intake.module.scss";

interface Props {
  screen: Exclude<IntakeScreen, null>;
  project: ProjectSummary | null;       // the waiting project; null on upload
  contact: { email?: string | null; phone?: string | null };  // where the promise says we write
  settings?: ReactNode;                 // the gear from the header: theme, language, sign out
  onCreated: (card: ProjectSummary) => void;   // the new project: open it
  onChanged: (card: ProjectSummary) => void;   // its card changed: more files sent, a new status
  load?: (key: string) => Promise<ProjectSummary>;  // the poll; tests and Storybook pass their own
  send?: IntakeSend;                    // Storybook: the upload without the API
  pollMs?: number;
}

const when = (iso: string | null | undefined) => {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null
    : d.toLocaleString(locale(), { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
};

export function Intake({ screen, project, contact, settings, onCreated, onChanged, load = getProject, send, pollMs = POLL_MS }: Props) {
  const { t } = useTranslation();
  const title = useId();
  const key = project?.id ?? null;
  const status = project?.intake_status ?? null;

  // The card while the project waits: on a timer and when the tab comes back; a failure waits for the next time
  useEffect(() => {
    if (!key || screen === "upload") return;
    let done = false;
    const check = async () => {
      if (done || document.hidden) return;
      let card: ProjectSummary;
      try { card = await load(key); } catch { return; }
      if (!done && card.intake_status !== status) { done = true; onChanged(card); }
    };
    const timer = setInterval(() => void check(), pollMs);
    const onVisible = () => void check();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      done = true;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [key, status, screen, pollMs]);

  const reach = reachOf(contact);
  const promise = t(`intake.promise.${reach}`, { email: contact.email ?? "" });
  const since = when(project?.intake_since);

  return (
    <div className={css.intake} role="dialog" aria-modal="true" aria-labelledby={title}>
      <div className={css.inner}>
        <header className={css.head}>
          <Logo size={32} />
          <span className={css.brand}><b>{BRAND}</b> <i>{t(`app.stages.${STAGE}`)}</i></span>
          {settings && <div className={css.settings}>{settings}</div>}
        </header>
        <Card as="main" padding="lg" className={css.card}>
          {screen === "upload" ? (
            <Stack gap={6}>
              <Stack gap={2} as="header">
                <Heading level={1} id={title}>{t("intake.title")}</Heading>
                <Text tone="muted">{t("intake.lead")}</Text>
              </Stack>
              <IntakeUpload onDone={onCreated} send={send} />
            </Stack>
          ) : (
            <Stack gap={6}>
              <Stack gap={2} as="header">
                {project && <Text size="small" tone="muted">{project.title}</Text>}
                <Heading level={1} id={title}>{t(`intake.${screen}`)}</Heading>
                {screen !== "needs_input" && <Text>{promise}</Text>}
                {since && <Text size="small" tone="muted">{t("intake.since", { date: since })}</Text>}
              </Stack>
              {screen === "needs_input" ? (
                <>
                  <Card variant="panel" padding="sm" className={css.reason}>
                    <Stack gap={1}>
                      <Heading level={2} size="caps">{t("intake.reason")}</Heading>
                      <Text>{project?.intake_reason || t("intake.noReason")}</Text>
                    </Stack>
                  </Card>
                  <Text tone="muted">{t("intake.more")}</Text>
                  {key && <IntakeUpload project={key} onDone={onChanged} send={send} />}
                </>
              ) : (
                <Stack direction="row" gap={3} align="center" wrap={false}>
                  {screen === "in_progress" && <MarkLoader size={32} />}
                  <Text size="small" tone="muted">{t("intake.opens")}</Text>
                </Stack>
              )}
            </Stack>
          )}
        </Card>
      </div>
    </div>
  );
}
