// The login screen: one card with two tabs (decision 2026-12-17). "I'm new here" — upload a project
// without an account (pages/Upload); "I have a project" — its access code and, quieter, an account by
// Telegram, Google or an e-mail code (the e-mail form opens on demand). The first login also creates
// an account: "Create an account" of the first tab leads there. Both panels stay mounted, so a typed
// code and a started login survive a switch. The first tab is open at the start, later the last one
// used in this browser (lastTab.ts); after a revoked code or a failed login, the second. No tabs when there is nothing to choose, the account goes first: an
// invite (?invite=…) is accepted only by an account, so the upload does not distract; without
// Me.upload the server takes no uploads.

import { type ReactNode, useId, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { useTranslation } from "react-i18next";
import type { Invite, Me } from "@/shared/auth";
import { cx } from "@/shared/cx";
import { UPLOAD_PATH } from "@/shared/intake";
import { legalHref } from "@/shared/legal";
import { Button } from "@/ui/Button";
import { Card } from "@/ui/Card";
import { GoogleButton } from "@/ui/GoogleButton";
import { Heading } from "@/ui/Heading";
import { HelpTip } from "@/ui/HelpTip";
import { Tabs } from "@/ui/Tabs";
import { Text } from "@/ui/Text";
import { CodeLogin } from "@/widgets/CodeLogin";
import { EmailLogin } from "@/widgets/EmailLogin";
import { TelegramLogin } from "@/widgets/TelegramLogin";
import { lastTab, type LoginTab, rememberTab } from "./lastTab";
import css from "./Gate.module.scss";

const ROLES = ["client", "installer", "designer"] as const;
const isRole = (r: string): r is (typeof ROLES)[number] => (ROLES as readonly string[]).includes(r);

interface Props {
  me: Me;
  token: string | null;      // ?invite=… of the address
  invite: Invite | null;     // who invited; null while loading or if the link is dead
  error: string | null;
  busy: boolean;
  brand: ReactNode;
  onDone: () => void;        // logged in by an account
  onCode: (project: string | null) => void;
  onDev: () => void;
  onVisitor: () => void;
}

export function LoginScreen({ me, token, invite, error, busy, brand, onDone, onCode, onDev, onVisitor }: Props) {
  const { t } = useTranslation();
  const id = useId();
  const accountRef = useRef<HTMLElement>(null);
  const tabbed = !!me.upload && !token;
  const [tab, setTab] = useState<LoginTab>(() => (me.code_revoked || error ? "project" : lastTab()));
  const [byEmail, setByEmail] = useState(false);  // the e-mail form was asked for
  const ways = [me.telegram, me.google, me.email].filter(Boolean).length;
  const google = `/api/auth/google/login${token ? `?invite=${encodeURIComponent(token)}` : ""}`;

  const open = (next: LoginTab) => { setTab(next); rememberTab(next); };
  // The panel has to be shown before the focus can go into it
  const toAccount = () => {
    flushSync(() => open("project"));
    accountRef.current?.focus();
  };

  const code = (
    <section className={css.way} aria-label={t("gate.byCode")}>
      {!tabbed && <Heading level={2} size="subheading">{t("gate.byCode")}</Heading>}
      {me.code_revoked && <Text tone="critical" role="alert">{t("gate.codeRevoked")}</Text>}
      <CodeLogin onDone={onCode} />
    </section>
  );
  const account = (
    <section ref={accountRef} tabIndex={-1} className={css.way} aria-labelledby={`${id}-account`}>
      <div className={css.titleRow}>
        <Heading level={2} size="subheading" id={`${id}-account`}>{t("gate.byAccount")}</Heading>
        {ways > 0 && <HelpTip label={t("gate.whyNoPasswords")} text={t("gate.noPasswords")} />}
      </div>
      {ways > 0 ? <Text size="small" tone="muted">{t("gate.firstSignIn")}</Text> : <Text tone="muted">{t("gate.loginOff")}</Text>}
      {me.telegram && <TelegramLogin invite={token} onDone={onDone} quiet={tabbed} />}
      {me.google && <GoogleButton href={google} label={t("gate.google")} />}
      {me.email && (tabbed && !byEmail ? (
        <Button size="lg" block onClick={() => setByEmail(true)}>{t("gate.byEmail")}</Button>
      ) : (
        <>
          {ways > 1 && <span className={css.or}>{t("gate.or")}</span>}
          <EmailLogin onDone={onDone} autoFocus={tabbed} />
        </>
      ))}
    </section>
  );
  const fresh = (
    <div className={css.ways}>
      <div className={css.intro}>
        <Text size="lead">{t("gate.freshNote")}</Text>
        <Button href={UPLOAD_PATH} variant="primary" size="lg" block>{t("gate.uploadLink")}</Button>
        <Text size="small" tone="muted">{t("gate.freshFiles")}</Text>
      </div>
      {ways > 0 && (
        <div className={css.noFiles}>
          <Text as="span">{t("gate.noFiles")}</Text>
          <Button size="lg" onClick={toAccount}>{t("gate.createAccount")}</Button>
        </div>
      )}
    </div>
  );

  return (
    <div className={cx(css.gate, tabbed && css.hung)}>
      <main className={css.screen}>
        {brand}
        <header className={css.head}>
          <Heading level={1} size="display">{tabbed ? t("gate.start") : t("gate.title")}</Heading>
          {!tabbed && !token && <Text tone="muted">{t("gate.subtitle")}</Text>}
        </header>
        {invite && (
          <p className={css.invite}>
            {t("gate.invited", {
              project: invite.project ?? t("gate.studioProject"),
              role: isRole(invite.role) ? t(`gate.role.${invite.role}`) : invite.role,
            })}{" "}
            {t("gate.acceptInvite")}
          </p>
        )}
        {error && <Text tone="critical" role="alert">{error}</Text>}
        {tabbed ? (
          <Card padding="none" className={cx(css.window, css.tabbed)}>
            <Tabs size="lg" label={t("gate.start")} value={tab} onChange={open} panelClassName={css.panel}
                  tabs={[{ value: "new", label: t("gate.fresh") }, { value: "project", label: t("gate.existing") }]}
                  panels={{ new: fresh, project: <div className={css.ways}>{code}{account}</div> }} />
          </Card>
        ) : (
          <Card padding="lg" className={css.window}><div className={css.ways}>{account}{code}</div></Card>
        )}
        {(me.dev || me.visitor_allowed) && (
          <div className={css.debug}>
            {me.dev && <Button size="lg" className={css.dev} disabled={busy} onClick={onDev}>{t("gate.dev")}</Button>}
            {me.visitor_allowed && <Button size="lg" disabled={busy} onClick={onVisitor}>{t("gate.visitor")}</Button>}
          </div>
        )}
        <nav className={css.docs} aria-label={t("gate.docs")}>
          <a href={legalHref("privacy")} target="_blank" rel="noopener">{t("gate.privacy")}</a>
          <a href={legalHref("terms")} target="_blank" rel="noopener">{t("gate.terms")}</a>
        </nav>
      </main>
    </div>
  );
}
