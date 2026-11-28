// The revisions of the project next to its name in the header (decision 2026-11-28,
// shared/revisions.ts): "v2 ▾" opens the list, newest first — "Current" while the latest state is
// not fixed, then v2 «Правки заказчика 28.11», v1 «Після генерації»… (labels are in the project
// language, written by the server). Picking an older one opens it read only (the page puts
// ?revision=N into the address); the current one goes back to the live page. The studio (can_fix)
// fixes the current state as the next revision, with an optional label: the server may build it
// first, so RebuildModal covers the page meanwhile. details (the engineering mode) adds who fixed
// a revision and its model version.

import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { locale } from "@/shared/i18n";
import { usePopover } from "@/shared/popover";
import { currentRevision, newestFirst } from "@/shared/revisions";
import type { Revision, RevisionList } from "@/shared/types";
import { Button } from "@/ui/Button";
import { Menu } from "@/ui/Menu";
import { MenuItem } from "@/ui/MenuItem";
import { Text } from "@/ui/Text";
import { TextField } from "@/ui/TextField";
import { RebuildModal } from "@/widgets/RebuildModal";
import css from "./RevisionMenu.module.scss";

export const LABEL_MAX = 120;  // the server refuses a longer label (422)

interface Props {
  list: RevisionList;
  shown: number | null;                        // the revision from the address; null — the current state
  onPick: (revision: number | null) => void;   // null — back to the current state
  onFix?: (label: string) => Promise<void>;    // the studio fixes the current state; missing — no button
  details?: boolean;                           // the engineering mode: author and model version
}

const day = (iso: string | null) => {
  const d = iso ? new Date(iso) : null;
  return d && !Number.isNaN(d.getTime()) ? d.toLocaleDateString(locale(), { day: "2-digit", month: "2-digit", year: "numeric" }) : "";
};

export function RevisionMenu({ list, shown, onPick, onFix, details = false }: Props) {
  const { t } = useTranslation();
  const { open, closing, setOpen, toggle, ref } = usePopover<HTMLDivElement>();
  const [form, setForm] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const live = currentRevision(list);
  const opened = shown === null ? null : list.revisions.find((r) => r.number === shown) ?? null;
  const name = shown === null ? live?.name ?? t("revisions.current") : opened?.name ?? `v${shown}`;
  const canFix = !!onFix && list.can_fix && !list.fixed;
  const pick = (r: Revision | null) => {
    setOpen(false);
    setForm(false);
    onPick(r && !r.current ? r.number : null);
  };
  const fix = async (ev: FormEvent) => {
    ev.preventDefault();
    if (!onFix || busy) return;
    setBusy(true);
    setError(null);
    try {
      await onFix(text);
      setText("");
      setForm(false);
      setOpen(false);
    } catch (e) {
      setError(t("revisions.failed", { error: (e as Error).message }));
      setForm(true);
      setOpen(true);  // a click on the modal's veil may have closed the menu: the refusal is seen
    } finally {
      setBusy(false);
    }
  };
  const who = (r: Revision) => r.author.name || t(`revisions.author.${r.author.kind}`);
  return (
    <div ref={ref} className={css.revisions}>
      {busy && <RebuildModal title={t("revisions.fixing")} note={t("revisions.fixingNote")} />}
      <Button size="sm" className={css.button} aria-haspopup="menu" aria-expanded={open}
              aria-label={t("revisions.button", { name })} title={opened?.label ?? live?.label ?? t("revisions.menu")}
              onClick={() => { setForm(false); toggle(); }}>
        <span className="mono">{name}</span> <span aria-hidden="true">▾</span>
      </Button>
      {open && (
        <Menu closing={closing} align="left" minWidth={340} label={t("revisions.menu")} role={form ? "dialog" : "menu"}>
          {form ? (
            <form className={css.form} onSubmit={(ev) => void fix(ev)}>
              <TextField label={t("revisions.fixLabel")} placeholder={t("revisions.fixPlaceholder")} value={text}
                         maxLength={LABEL_MAX} autoFocus disabled={busy} onChange={(ev) => setText(ev.target.value)} />
              {error && <Text size="small" tone="critical" role="alert">{error}</Text>}
              <div className={css.actions}>
                <Button type="submit" size="sm" variant="primary" disabled={busy}>{t("revisions.fixSave")}</Button>
                <Button type="button" size="sm" disabled={busy} onClick={() => { setForm(false); setError(null); }}>{t("revisions.fixCancel")}</Button>
              </div>
            </form>
          ) : (
            <>
              {!list.fixed && (
                <MenuItem role="menuitemradio" selected={shown === null} note={t("revisions.currentNote")} onClick={() => pick(null)}>
                  {t("revisions.current")}
                </MenuItem>
              )}
              {newestFirst(list).map((r) => (
                <MenuItem key={r.number} role="menuitemradio" selected={shown === null ? r.current : shown === r.number}
                          icon={<span className={css.name}>{r.name}</span>}
                          note={r.built ? day(r.built_at ?? r.created_at) : t("revisions.notBuilt")} onClick={() => pick(r)}>
                  <span className={css.entry}>
                    {r.label && <span className={css.label}>{r.label}</span>}
                    {details && (
                      <Text as="span" size="small" tone="muted">
                        {[who(r), t("revisions.version", { n: r.version })].join(" · ")}
                      </Text>
                    )}
                  </span>
                </MenuItem>
              ))}
              {canFix && (
                <div className={css.fix}>
                  <Button size="sm" block onClick={() => setForm(true)}>{t("revisions.fix")}</Button>
                </div>
              )}
            </>
          )}
        </Menu>
      )}
    </div>
  );
}
