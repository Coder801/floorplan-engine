// "Team and access", a section of the studio settings (#@studio/access), for the owner and
// designers of a firm (Account.access, decision 2026-11-28): one page of three blocks, top to
// bottom — the studio team (role designer ↔ installer, remove with a question, invite to the
// studio), the projects (a row each that opens: people with their term, access codes, invites to
// the project — widgets/AccessProject) and the recent invites with their state (revoke an active
// one). One hint on top explains the two terms: the link lives 7 days, the term is how long the
// person keeps access after accepting. A server refusal stays next to its action.

import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { shortDate, termLabel, useAccessAction } from "@/shared/access";
import { getStudioAccess, inviteToStudio, removeStudioMember, revokeInvite, setStudioRole } from "@/shared/api";
import type { StudioAccess as Access, StudioInvite, StudioMember } from "@/shared/types";
import { Button } from "@/ui/Button";
import { EmptyState } from "@/ui/EmptyState";
import { ErrorState } from "@/ui/ErrorState";
import { Heading } from "@/ui/Heading";
import { Stack } from "@/ui/Stack";
import { Tag } from "@/ui/Tag";
import { Text } from "@/ui/Text";
import { AccessInvite } from "@/widgets/AccessInvite";
import { AccessPerson } from "@/widgets/AccessPerson";
import { AccessProject } from "@/widgets/AccessProject";
import css from "./StudioAccess.module.scss";

const STATE_TONE = { active: "ok", accepted: "default", revoked: "muted", expired: "major" } as const;

// invite false — a free space: no "Invite to the project" (403 plan_required on the server)
export function StudioAccess({ invite = true }: { invite?: boolean }) {
  const { t } = useTranslation();
  const [data, setData] = useState<Access | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<Set<string> | null>(null);   // opened projects; null — not chosen yet
  const [inviting, setInviting] = useState(false);

  const refresh = useCallback(() => {
    getStudioAccess().then((a) => { setData(a); setError(null); }).catch((e: Error) => setError(e.message));
  }, []);
  useEffect(refresh, [refresh]);

  // A single project opens at once: nothing to choose from
  const opened = open ?? new Set(data?.projects.length === 1 ? [data.projects[0].id] : []);
  const toggle = (id: string) => {
    const next = new Set(opened);
    if (next.has(id)) next.delete(id); else next.add(id);
    setOpen(next);
  };

  return (
    <Stack as="section" gap={6} className={css.access} aria-labelledby="access-title">
      <Stack as="header" gap={1}>
        <Heading level={2} size="title" id="access-title">{t("access.title")}</Heading>
        <Text tone="muted">{t("access.hint")}</Text>
      </Stack>
      {error && !data && <ErrorState>{error}</ErrorState>}
      {!data && !error && <EmptyState>{t("common.loading")}</EmptyState>}
      {data && (
        <>
          <Stack as="section" gap={2} aria-labelledby="access-team">
            <Heading level={3} size="heading" id="access-team">{t("access.team")}</Heading>
            <ul className={css.list}>
              {data.members.map((m) => <MemberRow key={m.user.id} member={m} me={data.me.id} apply={setData} />)}
            </ul>
            {inviting ? (
              <AccessInvite<"designer" | "installer"> kind="link" title={t("access.inviteStudio")} email terms={[null]}
                            roles={(["designer", "installer"] as const).map((r) => ({ value: r, label: t(`access.roles.${r}`) }))}
                            onCreate={async (v) => { const r = await inviteToStudio(v.role, v.email || undefined); refresh(); return r.url; }}
                            onClose={() => setInviting(false)} />
            ) : (
              <div><Button className={css.btn} onClick={() => setInviting(true)}>{t("access.inviteStudio")}</Button></div>
            )}
          </Stack>

          <Stack as="section" gap={2} aria-labelledby="access-projects">
            <Heading level={3} size="heading" id="access-projects">{t("access.projects")}</Heading>
            {data.projects.length ? (
              <ul className={css.list}>
                {data.projects.map((p) => (
                  <AccessProject key={p.id} project={p} open={opened.has(p.id)} onToggle={() => toggle(p.id)} apply={setData} refresh={refresh}
                                 invite={invite} />
                ))}
              </ul>
            ) : <Text tone="muted">{t("access.noProjects")}</Text>}
          </Stack>

          <Stack as="section" gap={2} aria-labelledby="access-invites">
            <Heading level={3} size="heading" id="access-invites">{t("access.invites")}</Heading>
            {data.invites.length ? (
              <ul className={css.list}>{data.invites.map((i) => <InviteRow key={i.id} invite={i} apply={setData} />)}</ul>
            ) : <Text tone="muted">{t("access.noInvites")}</Text>}
          </Stack>
        </>
      )}
    </Stack>
  );
}

// A studio member: the owner and you are shown without buttons; others switch designer ↔
// installer in one tap and are removed after a question
function MemberRow({ member, me, apply }: { member: StudioMember; me: string; apply: (a: Access) => void }) {
  const { t, i18n } = useTranslation();
  const { busy, error, run } = useAccessAction(apply);
  const you = member.user.id === me;
  const editable = member.role !== "owner" && !you;
  const other = member.role === "designer" ? "installer" : "designer";
  return (
    <AccessPerson user={member.user} you={you} busy={busy} error={error}
                  meta={<>
                    <Tag tone={member.role === "owner" ? "accent" : "default"}>{t(`access.roles.${member.role}`)}</Tag>
                    <Text as="span" size="small" tone="muted" mono>{t("access.since", { date: shortDate(member.since, i18n.language) })}</Text>
                  </>}
                  actions={editable && (
                    <Button className={css.btn} disabled={busy} onClick={() => run(() => setStudioRole(member.user.id, other))}>
                      {t(other === "installer" ? "access.makeInstaller" : "access.makeDesigner")}
                    </Button>
                  )}
                  onRemove={editable ? () => run(() => removeStudioMember(member.user.id)) : undefined} />
  );
}

// An invite: whom (role, e-mail), where (the studio or a project), until when the link lives, the
// access term after accepting (project invites), who sent it, its state; an active one is revoked
function InviteRow({ invite, apply }: { invite: StudioInvite; apply: (a: Access) => void }) {
  const { t, i18n } = useTranslation();
  const { busy, error, run } = useAccessAction(apply);
  const lng = i18n.language;
  const facts = [
    t("access.linkUntil", { date: shortDate(invite.expires, lng) }),
    invite.project ? t("access.accessFor", { term: termLabel(invite.access_days) }) : null,
    invite.by ? t("access.by", { name: invite.by }) : null,
  ].filter(Boolean).join(" · ");
  return (
    <li className={css.invite}>
      <div className={css.what}>
        <Text as="span" weight="medium">
          {t(`access.roles.${invite.role}`)} {invite.project ? `· ${invite.project.name}` : t("access.toStudio")}
        </Text>
        {invite.email && <Text as="span" size="small" tone="muted" mono className={css.email}>{invite.email}</Text>}
        <Text as="span" size="small" tone="muted">{facts}</Text>
      </div>
      <div className={css.meta}><Tag tone={STATE_TONE[invite.state]}>{t(`access.states.${invite.state}`)}</Tag></div>
      {invite.state === "active" && (
        <div className={css.actions}>
          <Button variant="danger" className={css.btn} disabled={busy} onClick={() => run(() => revokeInvite(invite.id))}>{t("access.revoke")}</Button>
        </div>
      )}
      {error && <Text tone="critical" role="alert" className={css.wide}>{error}</Text>}
    </li>
  );
}
