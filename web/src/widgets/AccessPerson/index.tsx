// One person in the studio team and access (widgets/StudioAccess, widgets/AccessProject): the
// name with the e-mail or phone, the role and term beside it, the row's own buttons, and
// "Remove" that asks first in the row itself (the question names the person). Below — a panel of
// the row (a new term) and the server refusal of its last action.

import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { personName } from "@/shared/access";
import type { AccessUser } from "@/shared/types";
import { Button } from "@/ui/Button";
import { Text } from "@/ui/Text";
import css from "./AccessPerson.module.scss";

interface Props {
  user: AccessUser;
  you?: boolean;
  meta: ReactNode;            // role and term tags
  actions?: ReactNode;        // the row's own buttons, before "Remove"
  onRemove?: () => void;      // after the person confirmed; none — the row cannot be removed
  busy?: boolean;
  error?: string | null;
  children?: ReactNode;       // an open panel of the row
}

export function AccessPerson({ user, you, meta, actions, onRemove, busy, error, children }: Props) {
  const { t } = useTranslation();
  const [asking, setAsking] = useState(false);
  const name = personName(user);
  const contact = [user.email, user.phone].filter((c) => c && c !== name).join(" · ");
  return (
    <li className={css.person}>
      <div className={css.who}>
        <Text as="span" weight="medium">{name}{you && <span className="muted"> · {t("access.you")}</span>}</Text>
        {contact && <Text as="span" size="small" tone="muted" className={css.contact}>{contact}</Text>}
      </div>
      <div className={css.meta}>{meta}</div>
      {(actions || onRemove) && !asking && (
        <div className={css.actions}>
          {actions}
          {onRemove && <Button variant="danger" className={css.btn} disabled={busy} onClick={() => setAsking(true)}>{t("access.remove")}</Button>}
        </div>
      )}
      {asking && (
        <div className={css.ask} role="group" aria-label={t("access.removeAsk", { name })}>
          <Text as="span">{t("access.removeAsk", { name })}</Text>
          <Button variant="danger" className={css.btn} disabled={busy} onClick={() => { setAsking(false); onRemove?.(); }}>{t("access.remove")}</Button>
          <Button className={css.btn} onClick={() => setAsking(false)}>{t("access.cancel")}</Button>
        </div>
      )}
      {children && <div className={css.panel}>{children}</div>}
      {error && <Text tone="critical" role="alert" className={css.panel}>{error}</Text>}
    </li>
  );
}
