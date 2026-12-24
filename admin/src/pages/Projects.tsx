// Projects: list; detail with services (ticks; the viewer hides the sections of those off), the chat in full (shown on request), members (client, outside installer) with their access terms, access codes (the code stays in the list to copy while it works),
// invite links and support access. Every section has its own add button. A "Мой ремонт" project
// shows its place in the queue (status, reason, since when; the actions — in "Очередь"); any
// project may have its uploaded sources deleted (a question first: re-parsing becomes impossible,
// the model and the builds stay), the answer says how many files went.
import { useMemo, useState } from "react";
import * as api from "@/shared/api";
import { accessDays, ago, contact, date, who } from "@/shared/format";
import { href } from "@/shared/route";
import { CODE_ROLES, INTAKE, PROJECT_ROLES, ROLE, SERVICES, word } from "@/shared/text";
import type { ProjectDetail } from "@/shared/types";
import { IssueForm, OneTime, PersonPicker } from "@/components/dialogs";
import { AssistantLimit } from "@/components/assistant";
import { ProjectChat } from "@/components/chat";
import { Button, Confirm, CopyButton } from "@/components/buttons";
import { Cols, ErrorLine, Section, Status, Term, W, css, cx, useAction, useLoad } from "@/components/ui";

export function ProjectList({ id, version }: { id: string | null; version: number }) {
  const list = useLoad(api.projects, [version]);
  const [q, setQ] = useState("");
  const rows = useMemo(() => {
    const s = q.toLowerCase();
    return (list.data ?? []).filter((p) =>
      [p.slug ?? "", p.name, p.studio.name].some((t) => t.toLowerCase().includes(s)));
  }, [list.data, q]);
  return (
    <>
      <div className={css.listHead}>
        <input placeholder="Папка, название или студия" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <div className={css.listBody}>
        <ErrorLine error={list.error} />
        {rows.map((p) => (
          <a key={p.id} href={href("projects", p.id)} className={cx(css.row, p.id === id && css.on)}>
            <div className={css.rowTop}><span className={css.mono}>{p.slug}</span><span className={css.muted}>{p.members} уч.</span></div>
            <div className={css.rowSub}>{p.name} · «{p.studio.name}»</div>
            {p.services && <div className={css.rowSub}>{serviceNames(p.services)}</div>}
          </a>
        ))}
      </div>
    </>
  );
}

// Switched-on services in short, in catalogue order
const serviceNames = (on: readonly string[]) =>
  SERVICES.filter((s) => on.includes(s.key)).map((s) => s.label).join(", ") || "без сервисов";

type Dialogs = "member" | "code" | "invite" | "support" | null;

export function ProjectView({ id, onChanged }: { id: string; onChanged: () => void }) {
  const detail = useLoad(() => api.project(id), [id]);
  const action = useAction();
  const [open, setOpen] = useState<Dialogs>(null);
  const [secret, setSecret] = useState<{ title: string; value: string } | null>(null);
  const [deleted, setDeleted] = useState<number | null>(null);  // sources deleted just now
  const p = detail.data;
  if (detail.error) return <ErrorLine error={detail.error} />;
  if (!p) return <div className={css.muted}>Загрузка…</div>;
  const update = (d: ProjectDetail) => { detail.set(d); onChanged(); };
  // An old server sends no services: every service is on
  const on = p.services ?? SERVICES.map((s) => s.key);
  // Switched off in code (plumbing for now): cannot be ticked
  const off = p.services_off ?? [];
  const issued = (title: string) => (v: string | null) => {
    setOpen(null);
    if (v) { setSecret({ title, value: v }); detail.reload(); }
  };
  return (
    <>
      <a className={css.back} href={href("projects")}>← К списку</a>
      <h1 className={css.title}><span className={css.mono}>{p.slug}</span> · {p.name}</h1>
      <div className={css.meta}>
        <a className={css.link} href={href("studios", p.studio.id)}>«{p.studio.name}»</a>
        <span>с {date(p.created, false)}</span>
        <a className={css.link} href={href("events", null, { project: p.id })}>журнал</a>
        <a className={css.link} href={`/#${encodeURIComponent(p.id)}`} target="_blank" rel="noreferrer">открыть в просмотре ↗</a>
      </div>
      {p.intake_status && (
        <div className={css.meta}>
          <span>«Мой ремонт»: <b>{word(INTAKE, p.intake_status)}</b>{p.intake_since ? ` с ${date(p.intake_since)}` : ""}</span>
          {p.intake_reason && <span title={p.intake_reason}>«{p.intake_reason}»</span>}
          {p.intake_status !== "ready" && <a className={css.link} href={href("intake")}>в очереди</a>}
        </div>
      )}
      <ErrorLine error={action.error} />

      <Section title="Сервисы">
        <div className={css.checks}>
          {SERVICES.map((s) => (
            <label key={s.key} className={css.check}>
              <input type="checkbox" checked={on.includes(s.key)} disabled={action.busy || off.includes(s.key)}
                onChange={(e) => action.run(() => api.setProjectServices(id,
                  e.target.checked ? SERVICES.map((x) => x.key).filter((k) => k === s.key || on.includes(k)) : on.filter((k) => k !== s.key)), update)} />
              {s.label}
              {s.soon && <span className={css.muted}>(скоро: пока не строится)</span>}
              {off.includes(s.key) && <span className={css.muted}>(пока выключена)</span>}
            </label>
          ))}
        </div>
      </Section>

      {p.assistant && (
        <Section title="Ассистент в чате">
          <label className={css.check}>
            <input type="checkbox" checked={p.assistant.on} disabled={action.busy}
              onChange={(e) => action.run(() => api.setProjectAssistant(id, e.target.checked, p.assistant?.limit_usd ?? null), update)} />
            Отвечает заказчику сам
          </label>
          <AssistantLimit spend={p.assistant} busy={action.busy}
            onSave={(limit) => action.run(() => api.setProjectAssistant(id, p.assistant?.on ?? true, limit), update)} />
          {p.assistant.over && (
            <div className={css.hint}>{p.assistant.over === "studio" ? "Исчерпан лимит студии" : "Лимит проекта исчерпан"}: до конца месяца сообщения заказчика ждут студию.</div>
          )}
        </Section>
      )}

      <ProjectChat id={id} />

      <Section title={`Участники (${p.members.length})`}
        action={<Button icon="plus" variant="primary" aria-haspopup="dialog" onClick={() => setOpen("member")}>Добавить</Button>}>
        {p.members.length === 0 && <div className={css.empty}>Только студия проекта</div>}
        <table><Cols w={[null, null, W.role, W.day, W.day, W.act]} /><tbody>
          {p.members.map((m) => (
            <tr key={m.user.id}>
              <td title={who(m.user)}><a className={css.link} href={href("users", m.user.id)}>{who(m.user)}</a></td>
              <td className={css.muted} title={contact(m.user)}>{contact(m.user)}</td>
              <td>{word(ROLE, m.role)}</td>
              <td className={css.mono}>с {date(m.since, false)}</td>
              <td><Term expires={m.expires} /></td>
              <td className={css.actions}>
                <Confirm label="Убрать" icon="userMinus" question={`Убрать ${who(m.user)}?`}
                  onYes={() => action.run(() => api.removeProjectMember(id, m.user.id), update)} />
              </td>
            </tr>
          ))}
        </tbody></table>
        {p.members.some((m) => m.role === "client") && (
          <div className={css.hint}>Клиент с истёкшим сроком занимает свой один проект, пока его не уберут.</div>
        )}
      </Section>

      <Section title={`Коды доступа (${p.codes.length})`}
        action={<Button icon="plus" aria-haspopup="dialog" onClick={() => setOpen("code")}>Выдать</Button>}>
        {p.codes.length === 0 && <div className={css.empty}>Кодов нет</div>}
        {p.codes.length > 0 && (
          <table>
            <Cols w={[null, 150, 104, W.status, W.num, 96, 96, 96, W.act]} />
            <thead><tr><th>Кому</th><th>Код</th><th>Вид</th><th>Статус</th><th>Входов</th><th>Выдан</th><th>До</th><th>Последний вход</th><th /></tr></thead>
            <tbody>
              {p.codes.map((c) => (
                <tr key={c.id}>
                  <td title={c.label || undefined}>{c.label || "—"}</td>
                  <td className={css.mono}>
                    {c.code ? <span className={css.copy}><span title={c.code}>{c.code}</span><CopyButton value={c.code} label={`Скопировать код ${c.code}`} /></span> : "—"}
                  </td>
                  <td>{word(ROLE, c.role)}</td><td><Status state={c.state} /></td>
                  <td className={css.mono}>{c.uses}</td>
                  <td className={css.mono}>{date(c.created, false)}</td>
                  <td className={css.mono}>{date(c.expires, false)}</td>
                  <td className={css.mono}>{ago(c.last_used)}</td>
                  <td className={css.actions}>
                    {c.state === "active" && <Confirm label="Отозвать" icon="ban" question="Отозвать код?"
                      onYes={() => action.run(() => api.revokeCode(id, c.id), update)} />}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Section>

      <Section title={`Приглашения (${p.invites.length})`}
        action={<Button icon="link" aria-haspopup="dialog" onClick={() => setOpen("invite")}>Ссылка</Button>}>
        {p.invites.length === 0 && <div className={css.empty}>Приглашений нет</div>}
        <table><Cols w={[W.role, null, 200, W.term, W.day, W.act]} /><tbody>
          {p.invites.map((i) => (
            <tr key={i.id}>
              <td>{word(ROLE, i.role)}</td>
              <td className={css.muted} title={i.email ?? undefined}>{i.email ?? "—"}</td>
              <td><Status state={i.state} label={i.state === "accepted" ? `принял ${who(i.accepted_by)}` : undefined} /></td>
              <td title="Срок доступа участника после принятия">{accessDays(i.access_days)}</td>
              <td className={css.mono} title="Сама ссылка действует до">до {date(i.expires, false)}</td>
              <td className={css.actions}>
                {i.state === "active" && <Confirm label="Отозвать" question="Отозвать ссылку?"
                  onYes={() => action.run(() => api.revokeInvite(i.id), () => detail.reload())} />}
              </td>
            </tr>
          ))}
        </tbody></table>
      </Section>

      <Section title={`Поддержка (${p.support.length})`}
        action={<Button icon="plus" aria-haspopup="dialog" onClick={() => setOpen("support")}>Открыть доступ</Button>}>
        {p.support.length === 0 && <div className={css.empty}>Доступа поддержки нет</div>}
        <table><Cols w={[null, null, W.status, W.time, W.act]} /><tbody>
          {p.support.map((g, n) => (
            <tr key={`${g.user.id}-${n}`}>
              <td title={who(g.user)}><a className={css.link} href={href("users", g.user.id)}>{who(g.user)}</a></td>
              <td className={css.muted} title={g.reason}>«{g.reason}»</td>
              <td><Status state={g.state} /></td>
              <td className={css.mono}>до {date(g.expires)}</td>
              <td className={css.actions}>
                {g.state === "active" && <Confirm label="Снять доступ" question="Снять доступ поддержки?"
                  onYes={() => action.run(() => api.revokeSupport(id, g.user.id), update)} />}
              </td>
            </tr>
          ))}
        </tbody></table>
      </Section>

      <Section title="Исходники" action={
        <Confirm text label="Удалить исходники" icon="trash" disabled={action.busy}
                 question="Удалить загруженные файлы проекта? Это необратимо: переразобрать проект будет нельзя. Модель и сборки останутся, пересобрать можно."
                 onYes={() => void action.run(() => api.deleteSources(id), (r) => { setDeleted(r.deleted); onChanged(); })} />
      }>
        {deleted === null
          ? <div className={css.muted}>Файлы, загруженные для разбора. Модель и сборки не трогаются.</div>
          : <div role="status">Удалено файлов: {deleted}</div>}
      </Section>

      {open === "member" && (
        <PersonPicker title={`Участник проекта ${p.slug}`} roles={PROJECT_ROLES}
          unfit={(u) => p.members.some((m) => m.user.id === u.id) ? "уже здесь"
            : u.space?.id === p.studio.id ? "в студии проекта" : null}
          onPick={(u, role) => api.addProjectMember(id, u.id, role).then(update)}
          onInvite={() => setOpen("invite")}
          onClose={() => setOpen(null)} />
      )}
      {open === "support" && (
        <PersonPicker title="Доступ поддержки на 72 часа" roles={["support"]}
          extra={{ label: "Причина", placeholder: "Причина: что чинить" }}
          onPick={(u, _role, reason) => api.grantSupport(id, u.id, reason, 72).then(update)}
          onClose={() => setOpen(null)} />
      )}
      {open === "code" && (
        <IssueForm title="Код доступа к проекту" roles={CODE_ROLES} textLabel="Кому (подпись в списке)" days={30}
          onIssue={(role, label, days) => api.issueCode(id, role, label, days).then((r) => r.code)}
          onClose={issued("Код доступа")} />
      )}
      {open === "invite" && (
        <IssueForm title="Ссылка-приглашение в проект" roles={PROJECT_ROLES} textLabel="Почта (для списка)" days={7}
          onIssue={(role, email, days) => api.projectInvite(id, role, email || null, days).then((r) => r.url)}
          onClose={issued("Ссылка-приглашение")} />
      )}
      {secret && <OneTime title={secret.title} value={secret.value} onClose={() => setSecret(null)} />}
    </>
  );
}
