// Money of the task card (WorkCard): its lines with plan, fact and price, the studio's own line and
// the payments. While prices are off (shared/prices.ts) a line is name | plan | fact

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { addWorkLine, addWorkPayment, deleteWorkPayment, editWorkLine, moveWorkLines } from "@/shared/api";
import { cx } from "@/shared/cx";
import { locale } from "@/shared/i18n";
import { amountText, cents, money, parseAmount, parseMoney, tidyAmount } from "@/shared/money";
import { PRICES } from "@/shared/prices";
import { Button } from "@/ui/Button";
import { Checkbox } from "@/ui/Checkbox";
import { IconButton } from "@/ui/IconButton";
import { Text } from "@/ui/Text";
import { TextField } from "@/ui/TextField";
import type { WorkLine, WorkState, WorkTask } from "@/shared/types";
import { day, numberOf, qty, today, type WorkRun } from "@/shared/work";
import { Select } from "@/ui/Select";
import css from "./WorkCard.module.scss";

// Lines: name | plan | fact | price | sum. Fact is typed by the installer (empty — as planned),
// price by the studio while the client has not agreed (empty — no price). While the money of this
// task and others is open, the studio ticks lines and moves them to another task (move — targets)
export function Lines({ task, state, currency, run, busy, fact, price, move }: {
  task: WorkTask; state: WorkState; currency: string; run: WorkRun; busy: boolean; fact: boolean; price: boolean; move: WorkTask[];
}) {
  const { t } = useTranslation();
  const loc = locale();
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());
  const [to, setTo] = useState("");
  const ids = task.lines.map((l) => l.id).join(",");
  useEffect(() => setPicked(new Set()), [ids]);  // the lines changed (moved away, merged): nothing is picked
  if (!task.lines.length) return <Text size="small" tone="muted">{t("work.card.noLines")}</Text>;
  const save = (line: WorkLine, edit: { fact_qty?: number | null; price?: number | null }) =>
    run((key) => editWorkLine(key, task.id, line.id, edit));
  const selectable = move.length > 0;
  const cols = (PRICES.shown ? 5 : 3) + (selectable ? 1 : 0);
  const toggle = (id: string) => setPicked((prev) => {
    const next = new Set(prev);
    if (!next.delete(id)) next.add(id);
    return next;
  });
  const target = move.find((x) => x.id === to) ?? move[0];
  const send = () => {
    const lineIds = task.lines.filter((l) => picked.has(l.id)).map((l) => l.id);
    if (target && lineIds.length) void run((key) => moveWorkLines(key, task.id, lineIds, target.id));
  };
  return (
    <>
      <div className={css.scroll}>
        <table className={css.lines}>
          <thead>
            <tr>
              {selectable && <th aria-hidden="true" />}
              <th>{t("work.card.col.name")}</th>
              <th className={css.num}>{t("work.card.col.plan")}</th>
              <th className={css.num}>{t("work.card.col.fact")}</th>
              {PRICES.shown && <th className={css.num}>{t("work.card.col.price")}</th>}
              {PRICES.shown && <th className={css.num}>{t("work.card.col.sum")}</th>}
            </tr>
          </thead>
          <tbody>
            {(["work", "material"] as const).map((kind) => {
              const rows = task.lines.filter((l) => l.kind === kind);
              if (!rows.length) return null;
              return [
                <tr key={kind} className={css.section}><td colSpan={cols}>{t(`work.card.kind.${kind}`)}</td></tr>,
                ...rows.map((l) => (
                  <tr key={l.id} className={cx(PRICES.shown && l.price === null && css.unpriced, picked.has(l.id) && css.picked)}>
                    {selectable && (
                      <td className={css.pick}>
                        <Checkbox checked={picked.has(l.id)} onChange={() => toggle(l.id)}
                                  aria-label={t("work.card.selectLine", { name: l.title })} />
                      </td>
                    )}
                    <td>{l.title}</td>
                    <td className={css.num}>{qty(l.plan_qty, loc)}&nbsp;{l.unit}</td>
                    <td className={css.num}>
                      {fact ? (
                        <NumberCell value={l.fact_qty} placeholder={qty(l.plan_qty, loc)} label={t("work.card.factOf", { name: l.title })}
                                    disabled={busy} onSave={(v) => save(l, { fact_qty: v })} />
                      ) : l.fact_qty === null ? <span className="muted">—</span> : qty(l.fact_qty, loc)}
                    </td>
                    {PRICES.shown && <td className={css.num}>
                      {price ? (
                        <NumberCell money value={l.price} placeholder="—" label={t("work.card.priceOf", { name: l.title })}
                                    disabled={busy} onSave={(v) => save(l, { price: v })} />
                      ) : l.price === null ? <span className="muted">{t("work.card.noPrice")}</span> : money(l.price, currency, loc)}
                    </td>}
                    {PRICES.shown && <td className={css.num}>{l.sum === null ? <span className="muted">—</span> : money(l.sum, currency, loc)}</td>}
                  </tr>
                )),
              ];
            })}
          </tbody>
        </table>
      </div>
      {selectable && picked.size > 0 && (
        <div className={css.moveBar}>
          <span>{t("work.card.selected", { n: picked.size })}</span>
          <span className={css.label}>{t("work.card.moveTo")}</span>
          <Select label={t("work.card.moveTo")} value={target?.id ?? ""} onChange={setTo}
                  options={move.map((x) => ({ value: x.id, label: `${numberOf(x, state.tasks)}. ${x.title}` }))} />
          <Button variant="primary" disabled={busy || !target} onClick={send}>{t("work.card.moveGo")}</Button>
        </div>
      )}
    </>
  );
}

// A number field saved when it loses focus or on Enter, only if it changed; a wrong number stays
// red and is not sent. A money field (a price) shows two decimals and rounds what is typed to kopecks
export function NumberCell({ value, placeholder, label, disabled, onSave, money: isMoney = false }: {
  value: number | null; placeholder: string; label: string; disabled: boolean; onSave: (v: number | null) => Promise<boolean>; money?: boolean;
}) {
  const loc = locale();
  const shown = isMoney ? amountText(value, loc) : value === null ? "" : String(value);
  const [text, setText] = useState(shown);
  useEffect(() => setText(shown), [shown]);
  const parsed = isMoney ? parseMoney(text) : parseAmount(text);
  const commit = () => {
    if (isMoney) setText(tidyAmount(text, loc));
    if (parsed === undefined || parsed === value) return;
    void onSave(parsed).then((ok) => { if (!ok) setText(shown); });
  };
  return (
    <input className={cx(css.cell, parsed === undefined && css.bad)} inputMode="decimal" value={text} placeholder={placeholder}
           aria-label={label} aria-invalid={parsed === undefined} disabled={disabled}
           onChange={(e) => setText(e.target.value)} onBlur={commit}
           onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
  );
}

// The studio's own line while the sum is not agreed
export function LineForm({ task, run, busy }: { task: WorkTask; run: WorkRun; busy: boolean }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState<"work" | "material">("work");
  const [unit, setUnit] = useState("");
  const [amount, setAmount] = useState("1");
  const [price, setPrice] = useState("");
  const n = parseAmount(amount), p = parseMoney(price);
  const valid = !!title.trim() && typeof n === "number" && p !== undefined;
  if (!open) return <Button variant="link" className={css.link} onClick={() => setOpen(true)}>+ {t("work.card.addLine")}</Button>;
  const submit = async (ev: React.FormEvent) => {
    ev.preventDefault();
    if (!valid) return;
    const ok = await run((key) => addWorkLine(key, task.id, { title: title.trim(), kind, unit: unit.trim(), qty: n as number, price: p }));
    if (ok) { setOpen(false); setTitle(""); setUnit(""); setAmount("1"); setPrice(""); }
  };
  return (
    <form className={css.lineForm} onSubmit={submit}>
      <TextField className={css.wide} label={t("work.form.name")} value={title} onChange={(e) => setTitle(e.target.value)} required autoFocus />
      <label><span>{t("work.card.lineKind")}</span>
        <select value={kind} onChange={(e) => setKind(e.target.value as "work" | "material")}>
          <option value="work">{t("work.card.kind.work")}</option>
          <option value="material">{t("work.card.kind.material")}</option>
        </select></label>
      <TextField label={t("work.card.lineUnit")} value={unit} onChange={(e) => setUnit(e.target.value)} maxLength={20} />
      <TextField label={t("work.card.col.plan")} inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)}
                 aria-invalid={typeof n !== "number"} />
      {PRICES.shown && (
        <TextField label={t("work.card.col.price")} inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)}
                   onBlur={() => setPrice(tidyAmount(price, locale()))} aria-invalid={p === undefined} />
      )}
      <div className={cx(css.row, css.wide)}>
        <Button type="submit" variant="primary" disabled={busy || !valid}>{t("work.card.lineAdd")}</Button>
        <Button onClick={() => setOpen(false)}>{t("work.form.cancel")}</Button>
      </div>
    </form>
  );
}

// Payments: date, sum, note; the studio adds (an advance is a payment before acceptance) and deletes
export function Payments({ task, currency, run, busy, add, remove }: { task: WorkTask; currency: string; run: WorkRun; busy: boolean; add: boolean; remove: boolean }) {
  const { t } = useTranslation();
  const loc = locale();
  const left = Math.max(0, cents(task.total - task.paid));
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(today);
  const [note, setNote] = useState("");
  const n = parseMoney(amount);
  const submit = async (ev: React.FormEvent) => {
    ev.preventDefault();
    if (typeof n !== "number" || n <= 0 || !date) return;
    if (await run((key) => addWorkPayment(key, task.id, { amount: n, paid_on: date, note: note.trim() || undefined }))) {
      setAmount(""); setNote("");
    }
  };
  const unpay = (id: string, sum: number) => {
    if (confirm(t("work.card.unpayAsk", { amount: money(sum, currency, loc) }))) void run((key) => deleteWorkPayment(key, id));
  };
  return (
    <div className={css.payments}>
      {task.payments.length ? (
        <ul className={css.paid}>
          {task.payments.map((p) => (
            <li key={p.id}>
              <span>{day(p.paid_on, loc)}</span>
              <b>{money(p.amount, currency, loc)}</b>
              <span className="muted">{p.note}</span>
              {remove && (
                <IconButton variant="round" size="sm" disabled={busy} label={t("work.card.unpay")}
                            onClick={() => unpay(p.id, p.amount)}>×</IconButton>
              )}
            </li>
          ))}
        </ul>
      ) : <Text size="small" tone="muted">{t("work.card.noPayments")}</Text>}
      {add && (
        <form className={css.payForm} onSubmit={submit}>
          <TextField label={t("work.card.amount")} inputMode="decimal" value={amount} placeholder={left > 0 ? amountText(left, loc) : ""}
                     onChange={(e) => setAmount(e.target.value)} onBlur={() => setAmount(tidyAmount(amount, loc))} aria-invalid={n === undefined} />
          <TextField label={t("work.card.date")} type="date" value={date} onChange={(e) => setDate(e.target.value)} required />
          <TextField className={css.wide} label={t("work.card.note")} value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} />
          <div className={cx(css.row, css.wide)}>
            <Button type="submit" variant="primary" disabled={busy || typeof n !== "number" || n <= 0}>{t("work.card.pay")}</Button>
            {left > 0 && <Button onClick={() => setAmount(amountText(left, loc))}>{t("work.card.payRest", { amount: money(left, currency, loc) })}</Button>}
          </div>
        </form>
      )}
    </div>
  );
}
