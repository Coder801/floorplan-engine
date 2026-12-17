// One project in the studio team and access (widgets/StudioAccess): a row that opens, then its
// people (the client, an outside installer) with their access term — a new term (extending an
// expired one too) or "Remove" — and its access codes (view or client code) with the code text
// while active, "Copy" and "Revoke"; under them "Invite to the project" and "Access code" open
// an inline form (widgets/AccessInvite). Every change answers with the whole access payload.
// In a free space (invite false) there is no "Invite to the project": the server refuses it with
// 403 plan_required (docs/my-renovation-launch.md, decision 8); a line says it is in the paid version.

import { useState } from "react";
import { useTranslation } from "react-i18next";
import { ACCESS_TERMS, CODE_TERMS, personName, shortDate, termKey, termLabel, termText, useAccessAction } from "@/shared/access";
import { createAccessCode, inviteToProject, removeGuest, revokeAccessCode, setGuestTerm } from "@/shared/api";
import type { AccessCodeRole, AccessProject as Project, ProjectCode, ProjectGuest, ProjectGuestRole, StudioAccess } from "@/shared/types";
import { Button } from "@/ui/Button";
import { Heading } from "@/ui/Heading";
import { SegmentedControl } from "@/ui/SegmentedControl";
import { Stack } from "@/ui/Stack";
import { Tag } from "@/ui/Tag";
import { Text } from "@/ui/Text";
import { AccessInvite } from "@/widgets/AccessInvite";
import { AccessPerson } from "@/widgets/AccessPerson";
import css from "./AccessProject.module.scss";

interface Props {
  project: Project;
  open: boolean;
  onToggle: () => void;
  apply: (a: StudioAccess) => void;   // a change answered with the payload
  refresh: () => void;                // an invite or a code answered with its link: fetch the lists again
  invite?: boolean;                   // may invite people (false — a free space); codes are given anyway
}

const STATE_TONE = { active: "ok", accepted: "default", revoked: "muted", expired: "major" } as const;

export function AccessProject({ project, open, onToggle, apply, refresh, invite = true }: Props) {
  const { t } = useTranslation();
  const [form, setForm] = useState<"invite" | "code" | null>(null);
  const body = `access-project-${project.id}`;
  const codes = project.codes.filter((c) => c.state === "active").length;
  return (
    <li className={css.project}>
      <button type="button" className={css.toggle} aria-expanded={open} aria-controls={body} onClick={onToggle}>
        <span className={css.arrow} aria-hidden="true">{open ? "▾" : "▸"}</span>
        <Text as="span" weight="medium" className={css.name}>{project.name}</Text>
        <Text as="span" size="small" tone="muted" mono>{t("access.summary", { people: project.members.length, codes })}</Text>
      </button>
      {open && (
        <Stack id={body} gap={4} className={css.body}>
          <Stack gap={1}>
            <Heading level={4}>{t("access.people")}</Heading>
            {project.members.length ? (
              <ul className={css.list}>{project.members.map((m) => <GuestRow key={m.user.id} project={project.id} guest={m} apply={apply} />)}</ul>
            ) : <Text size="small" tone="muted">{t("access.noPeople")}</Text>}
          </Stack>
          <Stack gap={1}>
            <Heading level={4}>{t("access.codes")}</Heading>
            {project.codes.length ? (
              <ul className={css.list}>{project.codes.map((c) => <CodeRow key={c.id} project={project.id} code={c} apply={apply} />)}</ul>
            ) : <Text size="small" tone="muted">{t("access.noCodes")}</Text>}
          </Stack>
          {form === "invite" ? (
            <AccessInvite<ProjectGuestRole> kind="link" title={t("access.inviteProject")} email terms={ACCESS_TERMS} onClose={() => setForm(null)}
                          roles={(["client", "installer"] as const).map((r) => ({ value: r, label: t(`access.roles.${r}`) }))}
                          onCreate={async (v) => { const r = await inviteToProject(project.id, v.role, v.days, v.email || undefined); refresh(); return r.url; }} />
          ) : form === "code" ? (
            <AccessInvite<AccessCodeRole> kind="code" title={t("access.newCode")} label terms={CODE_TERMS} onClose={() => setForm(null)}
                          roles={(["viewer", "client_code"] as const).map((r) => ({ value: r, label: t(`access.codeRoles.${r}`) }))}
                          onCreate={async (v) => {
                            const r = await createAccessCode(project.id, v.label, v.role, (v.days ?? 7) as 7 | 30 | 90);
                            refresh(); return r.code;
                          }} />
          ) : (
            <Stack gap={2}>
              <Stack direction="row" gap={2}>
                {invite && <Button className={css.btn} onClick={() => setForm("invite")}>{t("access.inviteProject")}</Button>}
                <Button className={css.btn} onClick={() => setForm("code")}>{t("access.newCode")}</Button>
              </Stack>
              {!invite && <Text size="small" tone="muted">{t("access.planRequiredHint")}</Text>}
            </Stack>
          )}
        </Stack>
      )}
    </li>
  );
}

// A client or an outside installer: the term as words; "Term" (or "Extend" when expired) opens
// the terms in the row, a pick sends it at once
function GuestRow({ project, guest, apply }: { project: string; guest: ProjectGuest; apply: (a: StudioAccess) => void }) {
  const { t, i18n } = useTranslation();
  const { busy, error, run } = useAccessAction(apply);
  const [terms, setTerms] = useState(false);
  const expired = guest.state === "expired";
  const name = personName(guest.user);
  return (
    <AccessPerson user={guest.user} busy={busy} error={error}
                  meta={<>
                    <Tag>{t(`access.roles.${guest.role}`)}</Tag>
                    <Tag tone={expired ? "critical" : "default"} title={guest.expires ? shortDate(guest.expires, i18n.language) : undefined}>
                      {termText(guest.expires, guest.state, i18n.language)}
                    </Tag>
                  </>}
                  actions={<Button className={css.btn} pressed={terms} disabled={busy} onClick={() => setTerms(!terms)}>
                    {t(expired ? "access.extend" : "access.changeTerm")}
                  </Button>}
                  onRemove={() => run(() => removeGuest(project, guest.user.id))}>
      {terms && (
        <Stack gap={1} className={css.terms}>
          <Text as="span" size="small" tone="muted">{t("access.newTerm", { name })}</Text>
          <SegmentedControl label={t("access.newTerm", { name })} value={null} size="lg"
                            onChange={(k) => run(() => setGuestTerm(project, guest.user.id, ACCESS_TERMS.find((d) => termKey(d) === k) ?? null), () => setTerms(false))}
                            options={ACCESS_TERMS.map((d) => ({ value: termKey(d), label: termLabel(d), disabled: busy }))} />
        </Stack>
      )}
    </AccessPerson>
  );
}

// An access code: its label, kind, the code text while active (with "Copy"), the term and state
function CodeRow({ project, code, apply }: { project: string; code: ProjectCode; apply: (a: StudioAccess) => void }) {
  const { t, i18n } = useTranslation();
  const { busy, error, run } = useAccessAction(apply);
  const [copied, setCopied] = useState(false);
  const active = code.state === "active";
  const copy = () => { if (code.code) void navigator.clipboard?.writeText(code.code).then(() => setCopied(true)); };
  return (
    <li className={css.code}>
      <div className={css.codeWho}>
        <Text as="span" weight="medium">{code.label}</Text>
        {active && code.code && <Text as="span" mono className={css.codeText}>{code.code}</Text>}
      </div>
      <div className={css.meta}>
        <Tag>{t(`access.codeRoles.${code.role}`)}</Tag>
        {active && <Tag tone="default">{t("access.until", { date: shortDate(code.expires, i18n.language) })}</Tag>}
        <Tag tone={STATE_TONE[code.state]}>{t(`access.codeStates.${code.state}`)}</Tag>
      </div>
      {active && (
        <div className={css.actions}>
          {code.code && <Button className={css.btn} onClick={copy}>{copied ? t("access.copied") : t("access.copy")}</Button>}
          <Button variant="danger" className={css.btn} disabled={busy} onClick={() => run(() => revokeAccessCode(project, code.id))}>{t("access.revoke")}</Button>
        </div>
      )}
      {error && <Text tone="critical" role="alert" className={css.wide}>{error}</Text>}
    </li>
  );
}
