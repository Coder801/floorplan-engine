// An inline form under "Invite…" or "Access code" in the studio team and access
// (widgets/StudioAccess): the role, the term, an e-mail or a label, then the made link or code —
// shown once with "Copy" (the server keeps only its hash for links); "Done" closes it for good.
// A refusal of the server (403, 409, 422: the text in Russian) stays under the button.

import { useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { termKey, termLabel } from "@/shared/access";
import type { AccessDays } from "@/shared/types";
import { Button } from "@/ui/Button";
import { Heading } from "@/ui/Heading";
import { SegmentedControl } from "@/ui/SegmentedControl";
import { Stack } from "@/ui/Stack";
import { Text } from "@/ui/Text";
import { TextField } from "@/ui/TextField";
import css from "./AccessInvite.module.scss";

export interface InviteValues<R extends string> { role: R; days: AccessDays; email: string; label: string }

interface Props<R extends string> {
  title: string;
  kind: "link" | "code";                 // what comes back
  roles: { value: R; label: string }[];
  terms: AccessDays[];                   // the first one is chosen at start
  email?: boolean;                       // an optional e-mail of the person
  label?: boolean;                       // a required label (access codes)
  onCreate: (v: InviteValues<R>) => Promise<string>;
  onClose: () => void;
}

export function AccessInvite<R extends string>({ title, kind, roles, terms, email, label, onCreate, onClose }: Props<R>) {
  const { t } = useTranslation();
  const [role, setRole] = useState<R>(roles[0].value);
  const [days, setDays] = useState<AccessDays>(terms[0]);
  const [mail, setMail] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [made, setMade] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const field = useRef<HTMLInputElement>(null);

  const submit = (ev: FormEvent) => {
    ev.preventDefault();
    if (label && !name.trim()) return;
    setBusy(true); setError(null);
    onCreate({ role, days, email: mail.trim(), label: name.trim() })
      .then(setMade)
      .catch((e: Error) => setError(e.message))
      .finally(() => setBusy(false));
  };
  const copy = () => {
    if (made === null) return;
    const done = () => setCopied(true);
    if (navigator.clipboard) navigator.clipboard.writeText(made).then(done, () => field.current?.select());
    else field.current?.select();
  };

  if (made !== null) {
    return (
      <Stack as="section" gap={3} className={css.box} aria-label={title}>
        <Heading level={4}>{t(kind === "link" ? "access.link" : "access.code")}</Heading>
        <div className={css.copyRow}>
          <TextField ref={field} mono readOnly value={made} aria-label={t(kind === "link" ? "access.link" : "access.code")}
                     onFocus={(e) => e.currentTarget.select()} />
          <Button variant="primary" className={css.btn} onClick={copy}>{copied ? t("access.copied") : t("access.copy")}</Button>
        </div>
        <Text size="small" tone="muted">{t(kind === "link" ? "access.linkOnce" : "access.codeOnce")}</Text>
        <Stack direction="row" gap={2}><Button className={css.btn} onClick={onClose}>{t("access.done")}</Button></Stack>
      </Stack>
    );
  }

  return (
    <Stack as="form" gap={3} className={css.box} aria-label={title} onSubmit={submit}>
      <Heading level={4}>{title}</Heading>
      {roles.length > 1 && (
        <div className={css.pick}>
          <Text as="span" size="small" tone="muted">{t("access.role")}</Text>
          <SegmentedControl label={t("access.role")} value={role} onChange={setRole} size="lg" options={roles} />
        </div>
      )}
      {terms.length > 1 && (
        <div className={css.pick}>
          <Text as="span" size="small" tone="muted">{t(kind === "code" ? "access.codeTerm" : "access.term")}</Text>
          <SegmentedControl label={t(kind === "code" ? "access.codeTerm" : "access.term")} value={termKey(days)} size="lg"
                            onChange={(k) => setDays(terms.find((d) => termKey(d) === k) ?? null)}
                            options={terms.map((d) => ({ value: termKey(d), label: termLabel(d) }))} />
        </div>
      )}
      {label && <TextField label={t("access.label")} hint={t("access.labelHint")} value={name} required size="lg"
                           onChange={(e) => setName(e.target.value)} />}
      {email && <TextField label={t("access.email")} type="email" value={mail} size="lg" autoComplete="off"
                           onChange={(e) => setMail(e.target.value)} />}
      {error && <Text tone="critical" role="alert">{error}</Text>}
      <Stack direction="row" gap={2}>
        <Button type="submit" variant="primary" size="lg" disabled={busy || (label && !name.trim())}>
          {busy ? t("access.creating") : t(kind === "link" ? "access.create" : "access.createCode")}
        </Button>
        <Button size="lg" onClick={onClose}>{t("access.cancel")}</Button>
      </Stack>
    </Stack>
  );
}
