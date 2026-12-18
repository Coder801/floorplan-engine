// Task card of the "Tasks" tab: over the side panel, like the header drawer; on a narrow screen —
// the whole screen. The top is always in view: status, title and description, the buttons of the
// role and status (shared/work.ts, statusButtons: "Return" asks for a comment, "Hand in" waits for
// a photo when one is required, "Accept" — for every point of the criterion ticked), what it waits
// for, the assignee. Under it — tabs (ui/Tabs): "Work" — the acceptance criterion as a checklist
// (ticks are kept) and photos with upload; "Lines" — plan / fact / price / sum (the studio moves
// selected lines to another task), totals, payments; "Feed" — comments (with the client's channel
// when the studio acted for the client); "Settings" (the studio) — the photo rule, order and "after"
// (widgets/WorkOrder), "Merge with…" (widgets/WorkMerge), delete. The client's actions by the
// studio ask "how did the client confirm?" first (widgets/WorkConfirm). A drop of the tile on the
// board opens the card with an intent — the status button it stands for is pressed at once. Every
// write goes through run and the whole state comes back (shared/api.ts). Titles, lines and
// criteria are in the project language. While prices are off (shared/prices.ts) the "Lines" tab has
// quantities only: no price and sum, totals or payments.

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { deleteWorkTask, editWorkTask, setWorkCheck } from "@/shared/api";
import { cx } from "@/shared/cx";
import { locale } from "@/shared/i18n";
import { money } from "@/shared/money";
import { PRICES } from "@/shared/prices";
import ui from "@/shared/styles/ui.module.scss";
import { Button } from "@/ui/Button";
import { Checkbox } from "@/ui/Checkbox";
import { Heading as Title } from "@/ui/Heading";
import { IconButton } from "@/ui/IconButton";
import { PanelHeader } from "@/ui/PanelHeader";
import { Tag } from "@/ui/Tag";
import { Text } from "@/ui/Text";
import { TextArea } from "@/ui/TextArea";
import { TextField } from "@/ui/TextField";
import type { WorkPhotoRule, WorkState, WorkStatus, WorkTask } from "@/shared/types";
import { canMoveLines, cardRights, checksLeft, mergeTargets, statusButtons, taskNeed, ticked, type WorkRun } from "@/shared/work";
import { Select } from "@/ui/Select";
import { Tabs, type Tab } from "@/ui/Tabs";
import { WorkMerge } from "@/widgets/WorkMerge";
import { WorkOrder } from "@/widgets/WorkOrder";
import { WorkStatusBadge } from "@/widgets/WorkStatusBadge";
import { Feed } from "./Feed";
import { LineForm, Lines, Payments } from "./Lines";
import { Photos } from "./Photos";
import { StatusButtons } from "./StatusButtons";
import css from "./WorkCard.module.scss";

interface Props {
  task: WorkTask;
  state: WorkState;
  run: WorkRun;
  busy: boolean;
  error: string | null;       // the last refusal of the server
  onError: () => void;        // the error was read: hide it
  me: string | null;          // the logged-in user id: own photos are deleted by their author
  onClose: () => void;
  onOpen?: (task: string) => void;  // open another task: the target after a merge
  intent?: WorkStatus | null;       // start the transition to this status (a drop on the board)
  onIntent?: () => void;            // the intent was consumed: the page forgets it
}

// The tabs under the top; "settings" only for the studio
type CardTab = "work" | "lines" | "feed" | "settings";

export function WorkCard({ task, state, run, busy, error, onError, me, onClose, onOpen, intent = null, onIntent }: Props) {
  const { t } = useTranslation();
  const plan = state.plan;
  const rights = cardRights(task, plan, state.can);
  const need = taskNeed(task, plan, state.can);
  const targets = mergeTargets(task, state);
  const cur = plan?.currency ?? "";
  const m = (v: number) => money(v, cur, locale());
  const [picked, setPicked] = useState<CardTab>("work");

  // The "Work" tab asks for attention: a required photo is missing, or the task is on review
  // with points of the criterion not ticked
  const attention = (task.photo === "required" && !task.photos.length && task.status !== "accepted")
    || (task.status === "review" && checksLeft(task) > 0);
  const settings = rights.manage || rights.remove || rights.money;
  const tabs: Tab<CardTab>[] = [
    { value: "work", label: t("work.card.tab.work"), mark: attention,
      ariaLabel: attention ? `${t("work.card.tab.work")} — ${t("work.card.attention")}` : undefined },
    { value: "lines", label: t("work.card.tab.lines"), count: PRICES.shown ? m(task.total) : task.lines.length || undefined },
    { value: "feed", label: t("work.card.tab.feed"), count: task.comments.length || undefined },
    ...(settings ? [{ value: "settings" as const, label: t("work.card.tab.settings") }] : []),
  ];
  const tab = tabs.some((x) => x.value === picked) ? picked : "work";

  // Esc closes the card, unless a field is being typed in
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || (e.target instanceof HTMLElement && e.target.closest("input, textarea, select, [role=listbox]"))) return;
      onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const remove = () => {
    if (confirm(t("work.card.removeAsk", { title: task.title }))) void run((key) => deleteWorkTask(key, task.id)).then((ok) => ok && onClose());
  };

  return (
    <section className={css.card} role="dialog" aria-label={task.title}>
      <PanelHeader title={t("work.card.heading")}>
        <IconButton variant="close" onClick={onClose} label={t("common.closeEsc")} />
      </PanelHeader>
      <div className={cx(ui.panelBody, css.body)}>
        <div className={css.top}>
          <WorkStatusBadge status={task.status} />
          <Tag>{t(`work.domain.${task.domain}`)}</Tag>
          {task.extra && <Tag tone="major">{t("work.extra")}</Tag>}
        </div>
        <Heading task={task} run={run} busy={busy} editable={rights.manage} />

        {error && (
          <div className={css.error} role="alert">
            <span>{error}</span>
            <IconButton variant="close" size="sm" className={css.errorClose} onClick={onError} label={t("common.close")} />
          </div>
        )}
        {need && <Text weight="bold">{t(`work.need.${need}`)}</Text>}
        <StatusButtons task={task} buttons={statusButtons(task, plan, state.can)} run={run} busy={busy} intent={intent} onIntent={onIntent} />
        {task.waiting.length > 0 && task.status !== "accepted" && (
          <Text tone="major">{t("work.waiting", { list: task.waiting.map((w) => w.title).join(", ") })}</Text>
        )}
        <div className={css.assignee}>
          <span className={css.label}>{t("work.assignee")}</span>
          {rights.manage && state.assignees.length > 0 ? (
            <Select label={t("work.assignee")} value={task.assignee?.id ?? ""}
                    options={[{ value: "", label: t("work.nobody") },
                              ...state.assignees.map((a) => ({ value: a.id, label: a.name }))]}
                    onChange={(v) => { if (!busy) void run((key) => editWorkTask(key, task.id, { assignee_id: v || null })); }} />
          ) : <span>{task.assignee?.name ?? <span className="muted">{t("work.nobody")}</span>}</span>}
        </div>

        <Tabs tabs={tabs} value={tab} onChange={setPicked} label={t("work.card.tabs")} panelClassName={css.pane}>
          {tab === "work" && (
            <>
              {task.result.length > 0 && (
                <>
                  <Title level={3} size="caps">{t("work.card.result")}</Title>
                  <Checklist key={task.id} task={task} run={run} busy={busy} editable={rights.tick}
                             later={!rights.tick && (plan?.state === "draft" || plan?.state === "proposed") && (state.can.work_do || state.can.work_accept)} />
                </>
              )}
              <Title level={3} size="caps">{t("work.card.photos")}</Title>
              <Photos task={task} state={state} run={run} busy={busy} me={me} upload={rights.photos} onError={onError} />
            </>
          )}
          {tab === "lines" && (
            <>
              <Title level={3} size="caps">{t("work.card.lines")}</Title>
              <Lines task={task} state={state} currency={cur} run={run} busy={busy} fact={rights.fact} price={rights.money}
                     move={rights.money && canMoveLines(task, targets) ? targets : []} />
              {rights.money && <LineForm task={task} run={run} busy={busy} />}
              {PRICES.shown && (
                <>
                  <dl className={css.totals}>
                    <dt>{t("work.card.work")}</dt><dd>{m(task.work_total)}</dd>
                    <dt>
                      {t("work.card.materials")}
                      {!task.materials_included && <span className="muted"> · {t("work.card.notIncluded")}</span>}
                    </dt>
                    <dd className={cx(!task.materials_included && "muted")}>
                      {m(task.material_total)}
                    </dd>
                    <dt className={css.grand}>{t("work.card.total")}</dt><dd className={css.grand}>{m(task.total)}</dd>
                    {(task.paid > 0 || rights.payments) && (
                      <>
                        <dt>{t("work.card.paid")}</dt>
                        <dd className={cx(task.settled && task.total > 0 && css.ok)}>{m(task.paid)}</dd>
                      </>
                    )}
                  </dl>
                  {task.unpriced > 0 && <Text size="small" tone="major">{t("work.card.unpricedNote", { n: task.unpriced })}</Text>}
                  {rights.money && (
                    <Checkbox checked={task.materials_included} disabled={busy} label={t("work.card.materialsIncluded")}
                              onChange={(on) => void run((key) => editWorkTask(key, task.id, { materials_included: on }))} />
                  )}
                  {(task.payments.length > 0 || rights.payments) && (
                    <>
                      <Title level={3} size="caps">{t("work.card.payments")}</Title>
                      <Payments task={task} currency={cur} run={run} busy={busy} add={rights.payments} remove={rights.unpay} />
                    </>
                  )}
                </>
              )}
            </>
          )}
          {tab === "feed" && <Feed task={task} run={run} busy={busy} write={rights.comment} />}
          {tab === "settings" && (
            <>
              <dl className={css.pairs}>
                <dt>{t("work.card.photoRuleLabel")}</dt>
                <dd>
                  {rights.manage ? (
                    <select className={css.inline} value={task.photo} disabled={busy}
                            onChange={(e) => void run((key) => editWorkTask(key, task.id, { photo: e.target.value as WorkPhotoRule }))}>
                      {(["required", "optional", "none"] as const).map((p) => <option key={p} value={p}>{t(`work.photoRule.${p}`)}</option>)}
                    </select>
                  ) : t(`work.photoRule.${task.photo}`)}
                </dd>
              </dl>
              <WorkOrder task={task} state={state} run={run} busy={busy} editable={rights.manage} />
              {rights.money && <WorkMerge task={task} state={state} run={run} busy={busy} onMerged={(into) => (onOpen ? onOpen(into) : onClose())} />}
              {rights.remove && (
                <Button variant="danger" className={css.danger} disabled={busy} onClick={remove}>{t("work.card.remove")}</Button>
              )}
            </>
          )}
        </Tabs>
      </div>
    </section>
  );
}

// Title and description; the studio edits them in place
function Heading({ task, run, busy, editable }: { task: WorkTask; run: WorkRun; busy: boolean; editable: boolean }) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(task.title);
  const [description, setDescription] = useState(task.description);
  useEffect(() => { setEditing(false); }, [task.id]);
  const start = () => { setTitle(task.title); setDescription(task.description); setEditing(true); };
  const save = async (ev: React.FormEvent) => {
    ev.preventDefault();
    if (!title.trim()) return;
    const ok = await run((key) => editWorkTask(key, task.id, { title: title.trim(), description: description.trim() }));
    if (ok) setEditing(false);
  };
  if (editing) {
    return (
      <form className={css.edit} onSubmit={save}>
        <TextField label={t("work.form.name")} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} required autoFocus />
        <TextArea label={t("work.form.description")} value={description} onChange={(e) => setDescription(e.target.value)} rows={3} maxLength={4000} />
        <div className={css.row}>
          <Button type="submit" variant="primary" disabled={busy || !title.trim()}>{t("work.card.save")}</Button>
          <Button onClick={() => setEditing(false)}>{t("work.form.cancel")}</Button>
        </div>
      </form>
    );
  }
  return (
    <div className={css.heading}>
      <Title level={1} size="heading">{task.title}</Title>
      {task.description && <Text className={css.description}>{task.description}</Text>}
      {editable && <Button variant="link" className={css.link} onClick={start}>{t("work.card.edit")}</Button>}
    </div>
  );
}

// The acceptance criterion as checkboxes, kept on the server (PATCH …/checks): the installer and the
// client tick it in an approved plan, otherwise it is read-only. A tick shows at once and is then
// replaced by the answer (a refusal brings the old state back)
function Checklist({ task, run, busy, editable, later }: { task: WorkTask; run: WorkRun; busy: boolean; editable: boolean; later: boolean }) {
  const { t } = useTranslation();
  const saved = task.checked.join(",");
  const [shown, setShown] = useState<number[]>(task.checked);
  useEffect(() => setShown(task.checked), [saved]);  // the answer replaces the optimistic ticks
  const toggle = async (i: number, on: boolean) => {
    setShown((prev) => ticked(prev, i, on));
    if (!(await run((key) => setWorkCheck(key, task.id, i, on)))) setShown(task.checked);
  };
  return (
    <>
      <ul className={css.checklist}>
        {task.result.map((x, i) => {
          const on = shown.includes(i);
          return (
            <li key={i}>
              <Checkbox className={cx(on && css.ticked, !editable && css.readonly)} checked={on} disabled={!editable || busy}
                        onChange={(v) => void toggle(i, v)} label={x} />
            </li>
          );
        })}
      </ul>
      {later && <Text size="small" tone="muted">{t("work.card.checksLater")}</Text>}
    </>
  );
}
