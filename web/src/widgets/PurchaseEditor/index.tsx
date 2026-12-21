// The opened row of the purchase list (docs/purchasing.md): the task breakdown, where the product
// comes from, and the form of what this side may change (shared/purchase.rightsOf): the product,
// the buyer and reserve (studio), the status, how much is bought, the note; for an extra material
// also its name, quantity and unit. One "Save" sends only the changed fields; the server's refusal
// (Russian, with the field path) is shown by the list. "Remember in the studio catalog" moves the
// project's own product into the catalog for all the studio's projects.

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { deletePurchaseExtra, editPurchaseExtra, editPurchaseRow, purchaseToCatalog, type ExtraEdit } from "@/shared/api";
import { locale } from "@/shared/i18n";
import {
  BUYERS, PRODUCT_FIELDS, PURCHASE_STATUSES, parseQty, parseReserve, productBody, productDraft, qtyText, reservePercent, rightsOf,
  type ProductDraft, type PurchaseRun,
} from "@/shared/purchase";
import type { PurchaseBuyer, PurchaseExtra, PurchaseRow, PurchaseSide, PurchaseStatus } from "@/shared/types";
import { Button } from "@/ui/Button";
import { Heading } from "@/ui/Heading";
import { SegmentedControl } from "@/ui/SegmentedControl";
import { Stack } from "@/ui/Stack";
import { Text } from "@/ui/Text";
import { TextArea } from "@/ui/TextArea";
import { TextField } from "@/ui/TextField";
import css from "./PurchaseEditor.module.scss";

export type PurchaseItemRef = { kind: "row"; row: PurchaseRow } | { kind: "extra"; extra: PurchaseExtra };

interface Props {
  item: PurchaseItemRef;
  side: PurchaseSide;
  busy: boolean;
  run: PurchaseRun;
  onClose: () => void;
}

interface Draft {
  product: ProductDraft;
  buyer: PurchaseBuyer;
  reserve: string;
  status: PurchaseStatus;
  bought: string;
  note: string;
  title: string;
  qty: string;
  unit: string;
}

function draftOf(item: PurchaseItemRef): Draft {
  const it = item.kind === "row" ? item.row : item.extra;
  return {
    product: productDraft(it.product),
    buyer: it.buyer,
    reserve: item.kind === "row" ? reservePercent(item.row.reserve) : "",
    status: it.status,
    bought: it.bought_qty == null ? "" : String(it.bought_qty),
    note: it.note ?? "",
    title: it.title,
    qty: item.kind === "extra" ? String(item.extra.qty) : "",
    unit: it.unit,
  };
}

// The changed fields as the request body; null — a field typed wrong (nothing is sent)
function editBody(item: PurchaseItemRef, side: PurchaseSide, d: Draft): ExtraEdit | null {
  const extra = item.kind === "extra";
  const it = item.kind === "row" ? item.row : item.extra;
  const can = rightsOf(side, { ...it, key: item.kind === "row" ? item.row.key : undefined }, extra);
  const before = draftOf(item);
  const body: ExtraEdit = {};
  if (can.product) {
    const now = productBody(d.product);
    if (JSON.stringify(now) !== JSON.stringify(productBody(before.product))) body.product = now;
  }
  if (can.buyer && d.buyer !== before.buyer) body.buyer = d.buyer;
  if (can.reserve && d.reserve.trim() !== before.reserve) {
    const v = parseReserve(d.reserve);
    if (v === undefined) return null;
    body.reserve = v;
  }
  if (can.statuses.includes(d.status) && d.status !== before.status) body.status = d.status;
  if (can.bought && d.bought.trim() !== before.bought) {
    const v = parseQty(d.bought);
    if (v === undefined) return null;
    body.bought_qty = v;
  }
  if (can.note && d.note !== before.note) body.note = d.note;
  if (can.extraFields) {
    if (d.title.trim() !== before.title) { if (!d.title.trim()) return null; body.title = d.title.trim(); }
    if (d.unit.trim() !== before.unit) body.unit = d.unit.trim();
    if (d.qty.trim() !== before.qty) {
      const v = parseQty(d.qty);
      if (v == null) return null;
      body.qty = v;
    }
  }
  return body;
}

export function PurchaseEditor({ item, side, busy, run, onClose }: Props) {
  const { t } = useTranslation();
  const extra = item.kind === "extra";
  const it = item.kind === "row" ? item.row : item.extra;
  const can = rightsOf(side, { ...it, key: item.kind === "row" ? item.row.key : undefined }, extra);
  const [d, setD] = useState<Draft>(() => draftOf(item));
  const [sure, setSure] = useState(false);   // the delete asked once
  // A fresh list after a write: the form shows what the server keeps
  useEffect(() => { setD(draftOf(item)); setSure(false); }, [item]);

  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setD((o) => ({ ...o, [k]: v }));
  const body = editBody(item, side, d);
  const changed = !!body && Object.keys(body).length > 0;
  const send = (edit: ExtraEdit) => run((key) => (item.kind === "row"
    ? editPurchaseRow(key, item.row.key, edit) : editPurchaseExtra(key, item.extra.id, edit)));
  const n = (v: number) => qtyText(v, locale());

  return (
    <Stack gap={4} className={css.editor}>
      {item.kind === "row" && item.row.by_task.length > 0 && (
        <Stack gap={1} as="section">
          <Heading level={4} size="caps">{t("purchase.byTask")}</Heading>
          <ul className={css.shares}>
            {item.row.by_task.map((s) => (
              <li key={s.task_id}><span>{s.title}</span><span className={css.num}>{n(s.qty)} {item.row.unit}</span></li>
            ))}
          </ul>
          {item.row.mixed && <Text size="small" tone="major">{t("purchase.mixed")}</Text>}
        </Stack>
      )}
      <Text size="small" tone="muted">{t(`purchase.source.${it.product_source}`)}</Text>

      {can.extraFields && (
        <div className={css.grid}>
          <TextField label={t("purchase.fields.title")} value={d.title} onChange={(e) => set("title", e.target.value)} />
          <TextField label={t("purchase.fields.qty")} inputMode="decimal" value={d.qty} onChange={(e) => set("qty", e.target.value)} />
          <TextField label={t("purchase.fields.unit")} value={d.unit} onChange={(e) => set("unit", e.target.value)} />
        </div>
      )}

      {can.product && (
        <Stack gap={2} as="fieldset" className={css.fieldset}>
          <Heading level={4} size="caps">{t("purchase.productTitle")}</Heading>
          <div className={css.grid}>
            {PRODUCT_FIELDS.map((f) => (
              <TextField key={f} label={t(`purchase.product.${f}`)} value={d.product[f]}
                         inputMode={f === "pack_qty" ? "numeric" : f === "url" ? "url" : undefined}
                         placeholder={f === "url" ? "https://…" : f === "pack_label" ? t("purchase.packLabelHint") : undefined}
                         onChange={(e) => set("product", { ...d.product, [f]: e.target.value })} />
            ))}
          </div>
        </Stack>
      )}

      {(can.buyer || can.reserve) && (
        <div className={css.grid}>
          {can.buyer && (
            <Stack gap={1}>
              <Text size="small" tone="muted">{t("purchase.fields.buyer")}</Text>
              <SegmentedControl label={t("purchase.fields.buyer")} value={d.buyer} onChange={(v) => set("buyer", v)}
                                options={BUYERS.map((b) => ({ value: b, label: t(`purchase.buyer.${b}`) }))} />
            </Stack>
          )}
          {can.reserve && (
            <TextField label={t("purchase.fields.reserve")} inputMode="decimal" value={d.reserve}
                       onChange={(e) => set("reserve", e.target.value)}
                       error={d.reserve.trim() && parseReserve(d.reserve) === undefined ? t("purchase.invalidReserve") : undefined}
                       hint={t("purchase.reserveHint")} />
          )}
        </div>
      )}

      {can.statuses.length > 0 && (
        <Stack gap={1}>
          <Text size="small" tone="muted">{t("purchase.fields.status")}</Text>
          <SegmentedControl label={t("purchase.fields.status")} value={d.status} onChange={(v) => set("status", v)}
                            options={PURCHASE_STATUSES.map((s) => ({ value: s, label: t(`purchase.status.${s}`), disabled: !can.statuses.includes(s) }))} />
        </Stack>
      )}

      {can.bought && (
        <TextField className={css.short} label={t("purchase.fields.bought", { unit: it.unit })} inputMode="decimal" value={d.bought}
                   onChange={(e) => set("bought", e.target.value)}
                   error={d.bought.trim() && parseQty(d.bought) === undefined ? t("purchase.invalidNumber") : undefined} />
      )}

      {can.note ? (
        <TextArea label={t("purchase.fields.note")} rows={2} value={d.note} maxLength={1000} onChange={(e) => set("note", e.target.value)} />
      ) : it.note ? <Text size="small">{it.note}</Text> : null}

      <Stack direction="row" gap={2}>
        {can.edit && (
          <Button variant="primary" disabled={busy || !changed} onClick={() => { if (body) void send(body); }}>{t("purchase.save")}</Button>
        )}
        {can.product && it.product_source === "project" && (
          <Button disabled={busy} onClick={() => void send({ product: null })}>{t("purchase.reset")}</Button>
        )}
        {can.toCatalog && item.kind === "row" && (
          <Button disabled={busy} title={t("purchase.toCatalogHint")}
                  onClick={() => void run((key) => purchaseToCatalog(key, item.row.key))}>{t("purchase.toCatalog")}</Button>
        )}
        {can.remove && item.kind === "extra" && (
          <Button variant="danger" disabled={busy}
                  onClick={() => (sure ? void run((key) => deletePurchaseExtra(key, item.extra.id)) : setSure(true))}>
            {sure ? t("purchase.extra.removeSure") : t("purchase.extra.remove")}
          </Button>
        )}
        <Button variant="bare" onClick={onClose}>{t("purchase.close")}</Button>
      </Stack>
    </Stack>
  );
}
