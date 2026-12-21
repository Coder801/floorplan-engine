// "Purchase" — the second view of the "Tasks" tab (docs/purchasing.md): what to buy for the
// installation, how much (with the reserve, up to whole packs), which product and what is already
// bought. The numbers are the server's (GET …/purchase); the page only shows them, filters by the
// buyer and groups the rows (a list, by task in the plan's order, by shop). A row opens the editor
// (widgets/PurchaseEditor) with what the caller's side may change (side of the answer). Below —
// extra materials typed by hand. The shop list downloads as XLSX or CSV (the client — its rows).

import { Fragment, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { addPurchaseExtra, purchaseFile } from "@/shared/api";
import { cx } from "@/shared/cx";
import { locale } from "@/shared/i18n";
import {
  BUYER_FILTERS, GROUPINGS, buyParts, byBuyer, canAddExtra, clientFirst, downloadBuyer, extraLeft, groupsOf, parseQty, partial,
  purchaseEmpty, rightsOf, type BuyerFilter, type PurchaseGrouping,
} from "@/shared/purchase";
import type { Product, PurchaseExtra, PurchaseRow, PurchaseStatus } from "@/shared/types";
import { Button } from "@/ui/Button";
import { Card } from "@/ui/Card";
import { ErrorState } from "@/ui/ErrorState";
import { Heading } from "@/ui/Heading";
import { MarkLoader } from "@/ui/MarkLoader";
import { SegmentedControl } from "@/ui/SegmentedControl";
import { Stack } from "@/ui/Stack";
import { Tag } from "@/ui/Tag";
import { Text } from "@/ui/Text";
import { TextField } from "@/ui/TextField";
import { PurchaseEditor, type PurchaseItemRef } from "@/widgets/PurchaseEditor";
import type { PurchaseControl } from "./usePurchase";
import css from "./PurchaseStage.module.scss";

interface Props {
  projectKey: string;
  control: PurchaseControl;
  simple?: boolean;               // the simple interface mode: the client's rows first
  taskOrder?: readonly string[];  // task ids in plan order, for "by task"
}

const TONE: Record<PurchaseStatus, "muted" | "major" | "ok" | "accent"> = { needed: "muted", ordered: "major", bought: "ok", on_site: "accent" };

export function PurchaseStage({ projectKey, control, simple = false, taskOrder = [] }: Props) {
  const { t } = useTranslation();
  const { state, error, busy, run } = control;
  const [filter, setFilter] = useState<BuyerFilter>("all");
  const [grouping, setGrouping] = useState<PurchaseGrouping>("list");
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [extraDraft, setExtraDraft] = useState({ title: "", qty: "", unit: "" });

  const side = state?.side ?? null;
  const rows = useMemo(() => {
    const list = byBuyer(state?.rows ?? [], filter);
    return simple ? clientFirst(list) : list;
  }, [state, filter, simple]);
  const extras = useMemo(() => {
    const list = byBuyer(state?.extra ?? [], filter);
    return simple ? clientFirst(list) : list;
  }, [state, filter, simple]);
  const groups = useMemo(() => groupsOf(rows, grouping, taskOrder), [rows, grouping, taskOrder]);

  if (!state) {
    return error ? <ErrorState>{error}</ErrorState> : (
      <div className={css.center} role="status"><MarkLoader /><Text as="span" size="small" tone="muted">{t("purchase.loading")}</Text></div>
    );
  }
  if (purchaseEmpty(state)) {
    return (
      <div className={css.center}>
        <Card padding="md" className={css.emptyCard}>
          <Heading level={1}>{t("purchase.title")}</Heading>
          <Text tone="muted">{t("purchase.empty")}</Text>
        </Card>
      </div>
    );
  }

  const n = (v: number) => new Intl.NumberFormat(locale(), { maximumFractionDigits: 2 }).format(v);
  const buyer = downloadBuyer(side, filter);
  const toggle = (id: string) => setOpen((o) => (o === id ? null : id));
  const qty = parseQty(extraDraft.qty);
  const addExtra = async () => {
    if (!extraDraft.title.trim() || qty == null) return;
    const ok = await run((key) => addPurchaseExtra(key, { title: extraDraft.title.trim(), qty, unit: extraDraft.unit.trim() }));
    if (ok) { setExtraDraft({ title: "", qty: "", unit: "" }); setAdding(false); }
  };

  const productCell = (p: Product, editable: boolean, id: string) => {
    if (!p.title && !p.brand && !p.article && !p.url) {
      return editable
        ? <Button variant="link" size="sm" onClick={() => setOpen(id)}>{t("purchase.addProduct")}</Button>
        : <span className="muted">—</span>;
    }
    const name = [p.brand, p.title].filter(Boolean).join(" ") || p.url;
    return (
      <div className={css.product}>
        {p.url ? <a href={p.url} target="_blank" rel="noopener noreferrer">{name} ↗</a> : <span>{name}</span>}
        {(p.article || p.shop) && (
          <Text as="span" size="small" tone="muted">
            {[p.article && t("purchase.article", { article: p.article }), p.shop].filter(Boolean).join(" · ")}
          </Text>
        )}
      </div>
    );
  };

  const statusCell = (status: PurchaseStatus, part: boolean) => (
    <Stack direction="row" gap={1} align="center">
      <Tag tone={TONE[status]}>{t(`purchase.status.${status}`)}</Tag>
      {part && <Text as="span" size="small" tone="major">{t("purchase.partial")}</Text>}
    </Stack>
  );

  // One line of the table and, opened, its editor under it
  const line = (id: string, item: PurchaseItemRef, cells: { need: string; toBuy: string; bought: string; left: string | null; part: boolean }) => {
    const it = item.kind === "row" ? item.row : item.extra;
    const can = rightsOf(side, { ...it, key: item.kind === "row" ? item.row.key : undefined }, item.kind === "extra");
    const shown = open === id;
    return (
      <Fragment key={id}>
        <tr className={cx(shown && css.opened)}>
          <td>
            <button type="button" className={css.name} aria-expanded={shown} onClick={() => toggle(id)}>
              <span className={css.chevron} aria-hidden="true">{shown ? "▾" : "▸"}</span>
              <span>{it.title}</span>
            </button>
            <Text as="div" size="small" tone="muted" className={css.who}>{t(`purchase.buys.${it.buyer}`)}</Text>
          </td>
          <td className={css.num}>{cells.need}</td>
          <td className={css.num}>{cells.toBuy}</td>
          <td className={css.num}>
            {cells.bought}
            {cells.left && <Text as="div" size="small" tone="muted">{cells.left}</Text>}
          </td>
          <td>{statusCell(it.status, cells.part)}</td>
          <td>{productCell(it.product, can.product, id)}</td>
        </tr>
        {shown && (
          <tr className={css.editorRow}>
            <td colSpan={6}>
              <PurchaseEditor item={item} side={side} busy={busy} run={run} onClose={() => setOpen(null)} />
            </td>
          </tr>
        )}
      </Fragment>
    );
  };

  const rowLine = (row: PurchaseRow, share: number | null, group: string) => {
    const parts = buyParts(row);
    const total = `${n(parts.total)} ${parts.unit}`;
    const toBuy = parts.packs != null
      ? t("purchase.packs", { packs: n(parts.packs), label: parts.packLabel ?? t("purchase.pack"), total })
      : total;
    const part = partial(row);
    return line(`${group}|row|${row.key}`, { kind: "row", row }, {
      need: `${n(share ?? row.need)} ${row.unit}`,
      toBuy,
      bought: row.bought_qty != null ? `${n(row.bought_qty)} / ${n(row.to_buy)}` : "—",
      left: part ? t("purchase.left", { qty: n(row.left), unit: row.unit }) : null,
      part,
    });
  };

  const extraLine = (e: PurchaseExtra) => {
    const left = extraLeft(e);
    const part = (e.bought_qty ?? 0) > 0 && left > 0 && e.status !== "bought" && e.status !== "on_site";
    return line(`extra|${e.id}`, { kind: "extra", extra: e }, {
      need: `${n(e.qty)} ${e.unit}`,
      toBuy: `${n(e.qty)} ${e.unit}`,
      bought: e.bought_qty != null ? `${n(e.bought_qty)} / ${n(e.qty)}` : "—",
      left: part ? t("purchase.left", { qty: n(left), unit: e.unit }) : null,
      part,
    });
  };

  const head = (needLabel: string) => (
    <thead>
      <tr>
        <th>{t("purchase.col.material")}</th>
        <th className={css.num}>{needLabel}</th>
        <th className={css.num}>{t("purchase.col.toBuy")}</th>
        <th className={css.num}>{t("purchase.col.bought")}</th>
        <th>{t("purchase.col.status")}</th>
        <th>{t("purchase.col.product")}</th>
      </tr>
    </thead>
  );

  return (
    <div className={css.stage}>
      <Stack gap={5} className={css.inner}>
        <header className={css.head}>
          <Heading level={1}>{t("purchase.title")}</Heading>
          <Stack direction="row" gap={2} align="center">
            <Button size="sm" href={purchaseFile(projectKey, "xlsx", buyer)} download>{t("purchase.download.xlsx")}</Button>
            <Button size="sm" href={purchaseFile(projectKey, "csv", buyer)} download>{t("purchase.download.csv")}</Button>
          </Stack>
        </header>
        <div className={css.tools}>
          <Stack direction="row" gap={2} align="center">
            <Text as="span" size="small" tone="muted">{t("purchase.filter")}</Text>
            <SegmentedControl label={t("purchase.filter")} value={filter} onChange={setFilter}
                              options={BUYER_FILTERS.map((f) => ({ value: f, label: t(`purchase.buyerFilter.${f}`) }))} />
          </Stack>
          <SegmentedControl label={t("purchase.grouping.label")} value={grouping} onChange={setGrouping}
                            options={GROUPINGS.map((g) => ({ value: g, label: t(`purchase.grouping.${g}`) }))} />
        </div>
        {error && <div className={css.error} role="alert">{error}</div>}

        <div className={css.scroll}>
          <table className={css.table}>
            {head(grouping === "tasks" ? t("purchase.col.inTask") : t("purchase.col.need"))}
            {groups.map((g) => (
              <tbody key={g.key || "-"}>
                {grouping !== "list" && (
                  <tr className={css.group}>
                    <th colSpan={6} scope="colgroup">
                      {g.title ?? (grouping === "tasks" ? t("purchase.noTask") : t("purchase.noShop"))}
                    </th>
                  </tr>
                )}
                {g.rows.map(({ row, qty: share }) => rowLine(row, share, g.key))}
              </tbody>
            ))}
            {!rows.length && (
              <tbody><tr><td colSpan={6} className="muted">{t("purchase.none")}</td></tr></tbody>
            )}
          </table>
        </div>

        <Stack as="section" gap={3} aria-labelledby="purchase-extra">
          <div className={css.head}>
            <Stack gap={1}>
              <Heading level={2} id="purchase-extra">{t("purchase.extra.title")}</Heading>
              <Text size="small" tone="muted">{t("purchase.extra.hint")}</Text>
            </Stack>
            {canAddExtra(side) && !adding && <Button size="sm" onClick={() => setAdding(true)}>{t("purchase.extra.add")}</Button>}
          </div>
          {adding && (
            <form className={css.addForm} onSubmit={(e) => { e.preventDefault(); void addExtra(); }}>
              <TextField label={t("purchase.fields.title")} value={extraDraft.title} autoFocus
                         onChange={(e) => setExtraDraft((d) => ({ ...d, title: e.target.value }))} />
              <TextField label={t("purchase.fields.qty")} inputMode="decimal" value={extraDraft.qty}
                         error={extraDraft.qty.trim() && qty === undefined ? t("purchase.invalidNumber") : undefined}
                         onChange={(e) => setExtraDraft((d) => ({ ...d, qty: e.target.value }))} />
              <TextField label={t("purchase.fields.unit")} value={extraDraft.unit} placeholder={t("purchase.unitHint")}
                         onChange={(e) => setExtraDraft((d) => ({ ...d, unit: e.target.value }))} />
              <Stack direction="row" gap={2} align="end" className={css.addButtons}>
                <Button type="submit" variant="primary" disabled={busy || !extraDraft.title.trim() || qty == null}>{t("purchase.extra.save")}</Button>
                <Button variant="bare" onClick={() => setAdding(false)}>{t("purchase.close")}</Button>
              </Stack>
            </form>
          )}
          {extras.length ? (
            <div className={css.scroll}>
              <table className={css.table}>
                {head(t("purchase.col.need"))}
                <tbody>{extras.map(extraLine)}</tbody>
              </table>
            </div>
          ) : !adding && <Text size="small" tone="muted">{t("purchase.extra.empty")}</Text>}
        </Stack>
      </Stack>
    </div>
  );
}
