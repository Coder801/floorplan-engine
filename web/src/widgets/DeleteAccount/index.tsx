// "Delete account" from the settings (docs/my-renovation-launch.md, «Личные данные»): a dialog that
// says what goes (the account, projects, files, drawings — for good) and asks to type the own
// e-mail, or the phone without one (confirm.ts); "Delete for good" is on only when it matches.
// DELETE /api/auth/me: 204 — the server deleted the account and ended the session, onDeleted takes
// the page back to the login; 422 — the text does not match (said in our words); 409 and others —
// the server's detail (a firm owner with members or projects is told why). Esc and Cancel close it.

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { AuthError, deleteAccount } from "@/shared/auth";
import { Button } from "@/ui/Button";
import { Heading } from "@/ui/Heading";
import { Modal } from "@/ui/Modal";
import { Stack } from "@/ui/Stack";
import { Text } from "@/ui/Text";
import { TextField } from "@/ui/TextField";
import { confirmTarget, confirms } from "./confirm";
import css from "./DeleteAccount.module.scss";

interface Props {
  email: string | null;
  phone: string | null;
  onClose: () => void;
  onDeleted: () => void;
  remove?: (confirm: string) => Promise<void>;  // the request; for stories and tests
}

export function DeleteAccount({ email, phone, onClose, onDeleted, remove = deleteAccount }: Props) {
  const { t } = useTranslation();
  const target = confirmTarget(email, phone);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ok = confirms(typed, target);
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => { field.current?.focus({ preventScroll: true }); }, []);  // after the Modal took the focus

  const submit = async (ev: FormEvent) => {
    ev.preventDefault();
    if (!ok || busy) return;
    setBusy(true);
    setError(null);
    try {
      await remove(typed.trim());
      onDeleted();
    } catch (e) {
      const status = e instanceof AuthError ? e.status : 0;
      setError(status === 422 ? t("deleteAccount.mismatch") : (e as Error).message || t("deleteAccount.failed"));
      setBusy(false);
    }
  };

  return (
    <Modal as="form" size="sm" role="alertdialog" onClose={busy ? undefined : onClose} closeOnVeil={!typed && !busy}
           labelledBy="delete-account-title" describedBy="delete-account-lead" onSubmit={(e) => void submit(e)}>
      <Heading level={2} id="delete-account-title">{t("deleteAccount.title")}</Heading>
      <Text id="delete-account-lead">{t("deleteAccount.lead")}</Text>
      {target && (
        <TextField ref={field} label={t(target.kind === "email" ? "deleteAccount.confirmEmail" : "deleteAccount.confirmPhone", { value: target.value })}
                   value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" spellCheck={false} size="lg"
                   inputMode={target.kind === "email" ? "email" : "tel"} />
      )}
      {error && <Text tone="critical" role="alert">{error}</Text>}
      <Stack direction="row" gap={2} className={css.buttons}>
        <Button type="submit" variant="danger" disabled={!ok || busy}>{busy ? t("deleteAccount.deleting") : t("deleteAccount.submit")}</Button>
        <Button onClick={onClose} disabled={busy}>{t("deleteAccount.cancel")}</Button>
      </Stack>
    </Modal>
  );
}
