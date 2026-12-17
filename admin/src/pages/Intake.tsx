// The "Мой ремонт" queue (docs/my-renovation-launch.md, steps 3–4), full width: projects queued,
// being parsed and waiting for data, the oldest first (GET /api/admin/intake). A row: the project
// (a link to its card), who uploaded it (a link to the person), files, status (the reason of
// "needs data" in the title), how long it waits — over a day in red; actions: copy the pull
// command, "In progress", "Needs data" (asks for the reason the person gets by mail), "Publish"
// (ready: the person gets "Проект готов"; without a successful build the server answers 409 and
// its reason stays above the table). Every change reloads the list and the count next to the section.
import { useState } from "react";
import * as api from "@/shared/api";
import { contact, waited } from "@/shared/format";
import { href } from "@/shared/route";
import { INTAKE, word } from "@/shared/text";
import type { IntakeRow } from "@/shared/types";
import { Confirm, CopyButton, IconButton } from "@/components/buttons";
import { Cols, Dialog, ErrorLine, W, css, cx, useAction, useLoad } from "@/components/ui";

// How many projects wait for the operator (queued or being parsed): the count next to the section.
// "Needs data" waits for the person, not for us
export const waitingCount = (rows: readonly IntakeRow[]) => rows.filter((r) => r.intake_status !== "needs_input").length;

export function Intake({ version, onChanged }: { version: number; onChanged: () => void }) {
  const list = useLoad(api.intake, [version]);
  const action = useAction();
  const [asking, setAsking] = useState<IntakeRow | null>(null);
  const done = onChanged;  // the version goes up: the list and the count reload
  const rows = list.data ?? [];
  return (
    <>
      <h1 className={css.title}>Очередь «Моего ремонта»</h1>
      <div className={css.meta}>
        <span>старые сверху · больше суток — красным</span>
        {list.data && <span>{rows.length} в очереди, ждут нас {waitingCount(rows)}</span>}
      </div>
      <ErrorLine error={list.error ?? action.error} />
      {list.data && !rows.length && <div className={css.empty}>Очередь пуста</div>}
      {rows.length > 0 && (
        <table>
          <Cols w={[null, null, W.num, W.status, W.day, 156]} />
          <thead><tr><th>Проект</th><th>Кто</th><th>Файлов</th><th>Статус</th><th>Ждёт</th><th /></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td title={`${r.name} · ${r.slug ?? ""}`}>
                  <a className={css.link} href={href("projects", r.id)}>{r.name}</a> <span className={cx(css.mono, css.muted)}>{r.slug}</span>
                </td>
                <td className={css.muted} title={r.owner ? contact(r.owner) : r.contact_email ?? undefined}>
                  {r.owner ? <a className={css.link} href={href("users", r.owner.id)}>{contact(r.owner)}</a> : r.contact_email ? `${r.contact_email} · по коду` : "—"}
                </td>
                <td className={css.mono} title={r.files.map((f) => f.name).join("\n") || undefined}>{r.file_count}</td>
                <td title={r.intake_reason ?? undefined}>{word(INTAKE, r.intake_status)}</td>
                <td className={cx(css.mono, r.late && css.danger)} title={r.late ? "ждёт больше суток" : undefined}>
                  {waited(r.waiting_seconds)}{r.late ? " !" : ""}
                </td>
                <td className={css.actions}>
                  <CopyButton value={r.pull} label="Скопировать команду pull" />
                  {r.intake_status === "queued" && (
                    <IconButton icon="tool" label="В работу" disabled={action.busy}
                                onClick={() => void action.run(() => api.setIntake(r.id, "in_progress"), done)} />
                  )}
                  <IconButton icon="help" label="Нужны данные" disabled={action.busy} aria-haspopup="dialog" onClick={() => setAsking(r)} />
                  <Confirm label="Опубликовать" icon="send" disabled={action.busy}
                           question={`Опубликовать «${r.name}»? Человеку уйдёт письмо «Проект готов».`}
                           onYes={() => void action.run(() => api.setIntake(r.id, "ready"), done)} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {asking && <NeedsInput row={asking} onClose={() => setAsking(null)} onDone={() => { setAsking(null); done(); }} />}
    </>
  );
}

// "Needs data": the reason goes to the person by mail (in the project language) and to the
// waiting screen; the server refuses an empty one (422) — the reason stays in the dialog
function NeedsInput({ row, onClose, onDone }: { row: IntakeRow; onClose: () => void; onDone: () => void }) {
  const [reason, setReason] = useState(row.intake_reason ?? "");
  const action = useAction();
  return (
    <Dialog title={`Нужны данные: ${row.name}`} onClose={onClose}>
      <textarea autoFocus rows={4} aria-label="Что прислать" placeholder="Например: пришлите чертёж в PDF — на фото нет размеров стен"
                value={reason} onChange={(e) => setReason(e.target.value)} />
      <div className={css.muted}>Причину человек получит письмом и увидит на экране ожидания; догрузит файлы — проект снова в очереди.</div>
      <ErrorLine error={action.error} />
      <div className={css.actions}>
        <button onClick={onClose}>Отмена</button>
        <button className={css.primary} disabled={action.busy || !reason.trim()}
                onClick={() => void action.run(() => api.setIntake(row.id, "needs_input", reason.trim()), onDone)}>Отправить</button>
      </div>
    </Dialog>
  );
}
