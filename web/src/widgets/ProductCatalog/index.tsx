// Studio product catalog, a section of the studio settings (#@studio/catalog; docs/purchasing.md):
// for a material of the estimate — the product to buy (brand, name, article, link, shop, pack) and
// the reserve. It goes into every project of the studio; a project may replace it. Like the price
// list (decision 2026-12-05), a studio keeps only its own rows over the core studio's (base, shown
// as placeholders); "Reset" drops the own row back to the base. Edits are kept as a draft and saved
// at once (POST /api/catalog, all or nothing: the server's refusal names the field). A material not
// in the list yet is added by its estimate key (cable.3x2.5). Material names come from the server
// page when it is at hand; otherwise the key is shown.

import { Fragment, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { getCatalog, saveCatalog } from "@/shared/api";
import { cx } from "@/shared/cx";
import {
  PRODUCT_FIELDS, catalogItems, parseReserve, productBody, productDraft, reservePercent, type CatalogDraft, type CatalogDrafts,
} from "@/shared/purchase";
import type { CatalogEntry, CatalogPage, CatalogRow, Product } from "@/shared/types";
import { Button } from "@/ui/Button";
import { EmptyState } from "@/ui/EmptyState";
import { ErrorState } from "@/ui/ErrorState";
import { Heading } from "@/ui/Heading";
import { Stack } from "@/ui/Stack";
import { Text } from "@/ui/Text";
import { TextField } from "@/ui/TextField";
import css from "./ProductCatalog.module.scss";

const draftOf = (e: CatalogEntry | null): CatalogDraft => ({ product: productDraft(e), reserve: reservePercent(e?.reserve) });

const summary = (p: Product | null | undefined) =>
  (p ? [[p.brand, p.title].filter(Boolean).join(" "), p.article, p.shop].filter(Boolean).join(" · ") : "");

export function ProductCatalog({ onDirty }: { onDirty?: (dirty: boolean) => void }) {
  const { t, i18n } = useTranslation();
  const [data, setData] = useState<CatalogPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [drafts, setDrafts] = useState<CatalogDrafts>({});
  const [open, setOpen] = useState<string | null>(null);
  const [added, setAdded] = useState<string[]>([]);    // keys typed by hand, not saved yet
  const [newKey, setNewKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    getCatalog().then(setData).catch((e: Error) => setError(e.message));
  }, []);
  // The material's estimate name (GET /api/catalog names): Ukrainian for uk, Russian otherwise;
  // a key typed by hand and an older server have none — the key stays
  const nameOf = (r: CatalogRow): string => (i18n.language === "uk" ? r.names?.uk : r.names?.ru) || r.key;
  const dirty = Object.keys(drafts).length > 0;
  useEffect(() => { onDirty?.(dirty); }, [dirty, onDirty]);

  const rows = useMemo<CatalogRow[]>(() => {
    const have = data?.rows ?? [];
    const known = new Set(have.map((r) => r.key));
    return [...have, ...added.filter((k) => !known.has(k)).map((key) => ({ key, unit: "", own: null, base: null }))];
  }, [data, added]);
  const items = catalogItems(drafts);
  const editable = !!data?.editable;

  const draft = (r: CatalogRow): CatalogDraft | null => (r.key in drafts ? drafts[r.key] : draftOf(r.own));
  const setDraft = (key: string, d: CatalogDraft | null) => { setSaved(false); setDrafts((o) => ({ ...o, [key]: d })); };
  const undo = (key: string) => {
    setDrafts(({ [key]: _, ...rest }) => rest);
    setAdded((a) => a.filter((k) => k !== key));
  };
  const save = () => {
    if (!items) return;
    setBusy(true); setError(null);
    saveCatalog(items)
      .then((d) => { setData(d); setDrafts({}); setAdded([]); setOpen(null); setSaved(true); })
      .catch((e: Error) => setError(e.message))
      .finally(() => setBusy(false));
  };
  const addKey = () => {
    const key = newKey.trim();
    if (!key) return;
    if (!rows.some((r) => r.key === key)) setAdded((a) => [...a, key]);
    setDraft(key, draftOf(null));
    setOpen(key); setNewKey("");
  };

  return (
    <section className={css.catalog} aria-labelledby="catalog-title">
      <Stack gap={4}>
        <Stack gap={1}>
          <Heading level={2} size="title" id="catalog-title">{t("catalog.title")}</Heading>
          <Text tone="muted">{data?.core ? t("catalog.coreLead") : t("catalog.lead")}</Text>
          {data && !editable && <Text size="small" tone="muted">{t("catalog.readOnly")}</Text>}
        </Stack>
        {error && <ErrorState>{error}</ErrorState>}
        {!data && !error && <EmptyState>{t("common.loading")}</EmptyState>}
        {data && (
          <>
            {rows.length ? (
              <div className={css.scroll}>
                <table className={css.table}>
                  <thead>
                    <tr>
                      <th>{t("catalog.col.material")}</th>
                      <th>{t("catalog.col.product")}</th>
                      <th className={css.num}>{t("catalog.col.pack")}</th>
                      <th className={css.num}>{t("catalog.col.reserve")}</th>
                      {editable && <th aria-label={t("catalog.col.actions")} />}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => {
                      const d = draft(r);
                      const dropped = d === null;
                      const now = dropped ? null : { ...productBody(d.product), reserve: parseReserve(d.reserve) ?? null };
                      const shownOwn = dropped ? null : r.key in drafts ? now : r.own;
                      const own = !!shownOwn && (summary(shownOwn) !== "" || shownOwn.pack_qty != null || shownOwn.reserve != null);
                      const p = own ? shownOwn : r.base;
                      const shown = open === r.key && editable;
                      return (
                        <Fragment key={r.key}>
                          <tr className={cx(r.key in drafts && css.changed)}>
                            <td>
                              <div>{nameOf(r)}</div>
                              <Text as="div" size="small" tone="muted" mono>{r.key}{r.unit ? ` · ${r.unit}` : ""}</Text>
                            </td>
                            <td>
                              <div className={cx(!own && "muted")}>
                                {summary(p) || "—"}
                                {p?.url && <> <a href={p.url} target="_blank" rel="noopener noreferrer" aria-label={t("catalog.link")}>↗</a></>}
                              </div>
                              {!own && r.base && <Text as="div" size="small" tone="muted">{t("catalog.inherited")}</Text>}
                            </td>
                            <td className={cx(css.num, !own && "muted")}>
                              {p?.pack_qty != null ? `${p.pack_qty}${p.pack_label ? ` · ${p.pack_label}` : ""}` : "—"}
                            </td>
                            <td className={cx(css.num, !own && "muted")}>{p?.reserve != null ? `${reservePercent(p.reserve)} %` : "—"}</td>
                            {editable && (
                              <td className={css.actions}>
                                <Button size="sm" variant="bare" aria-expanded={shown}
                                        onClick={() => setOpen(shown ? null : r.key)}>{shown ? t("catalog.close") : t("catalog.edit")}</Button>
                                {r.own && !dropped ? (
                                  <Button size="sm" variant="bare" onClick={() => setDraft(r.key, null)}
                                          title={t("catalog.resetHint")}>{t("catalog.reset")}</Button>
                                ) : r.key in drafts && (
                                  <Button size="sm" variant="bare" onClick={() => undo(r.key)}>{t("catalog.undo")}</Button>
                                )}
                              </td>
                            )}
                          </tr>
                          {shown && (
                            <tr className={css.formRow}>
                              <td colSpan={5}>
                                <div className={css.grid}>
                                  {PRODUCT_FIELDS.map((f) => (
                                    <TextField key={f} label={t(`purchase.product.${f}`)} value={d?.product[f] ?? ""}
                                               placeholder={r.base?.[f] != null ? String(r.base[f]) : undefined}
                                               inputMode={f === "pack_qty" ? "numeric" : f === "url" ? "url" : undefined}
                                               onChange={(e) => setDraft(r.key, { ...(d ?? draftOf(null)), product: { ...(d ?? draftOf(null)).product, [f]: e.target.value } })} />
                                  ))}
                                  <TextField label={t("purchase.fields.reserve")} inputMode="decimal" value={d?.reserve ?? ""}
                                             placeholder={r.base?.reserve != null ? reservePercent(r.base.reserve) : undefined}
                                             error={d && d.reserve.trim() && parseReserve(d.reserve) === undefined ? t("purchase.invalidReserve") : undefined}
                                             hint={t("purchase.reserveHint")}
                                             onChange={(e) => setDraft(r.key, { ...(d ?? draftOf(null)), reserve: e.target.value })} />
                                </div>
                              </td>
                            </tr>
                          )}
                        </Fragment>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : <Text tone="muted">{t("catalog.empty")}</Text>}

            {editable && (
              <form className={css.add} onSubmit={(e) => { e.preventDefault(); addKey(); }}>
                <TextField label={t("catalog.addKey")} hint={t("catalog.addKeyHint")} mono value={newKey}
                           onChange={(e) => setNewKey(e.target.value)} />
                <Button type="submit" disabled={!newKey.trim()}>{t("catalog.add")}</Button>
              </form>
            )}

            {editable && (
              <Stack direction="row" gap={3} align="center">
                <Button variant="primary" disabled={busy || !dirty || !items} onClick={save}>{t("catalog.save")}</Button>
                {saved && !dirty && <Text size="small" tone="ok">{t("catalog.saved")}</Text>}
              </Stack>
            )}
          </>
        )}
      </Stack>
    </section>
  );
}
