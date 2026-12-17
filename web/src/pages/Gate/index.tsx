// Login (service/api/auth.py): until logged in, the login screen (LoginScreen.tsx: "I'm new here"
// and "I have a project"); on first login, "who are you" in a card — unless the server registers
// everyone as "Мой ремонт" (Me.signup "personal", docs/my-renovation-launch.md, decision 1): then
// the type is set without asking, and the viewer opens on the upload screen. An invite link
// (?invite=…) is accepted after login. A session whose access code the studio revoked comes back
// with code_revoked: the login screen says so by the code field. With login off on the server
// ({"auth": false}, locally) the page is open, as before.

import { type ReactNode, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { acceptInvite, chooseAccountType, devLogin, enterAsVisitor, getInvite, getMe, logout, type Invite, type Me } from "@/shared/auth";
import { cx } from "@/shared/cx";
import { hideSplash } from "@/shared/splash";
import { BRAND, STAGE } from "@/shared/version";
import { Button } from "@/ui/Button";
import { Card } from "@/ui/Card";
import { EmptyState } from "@/ui/EmptyState";
import { Heading } from "@/ui/Heading";
import { Logo } from "@/ui/Logo";
import { Text } from "@/ui/Text";
import { FirmForm } from "@/widgets/FirmForm";
import type { Account } from "@/widgets/Settings";
import { rememberTab } from "./lastTab";
import { LoginScreen } from "./LoginScreen";
import css from "./Gate.module.scss";

const params = () => new URLSearchParams(location.search);

// Remove ?invite and ?auth_error from the address, keeping #project
function cleanUrl() {
  history.replaceState(null, "", `${location.pathname}${location.hash}`);
}

// children receive who is logged in (settings in the header); null if login is off
export function Gate({ children }: { children: (account: Account | null) => ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [invite, setInvite] = useState<Invite | null>(null);
  const [error, setError] = useState<string | null>(() => params().get("auth_error"));
  const [busy, setBusy] = useState(false);
  const [firm, setFirm] = useState(false);  // first login: the firm registration step
  const { t } = useTranslation();
  const token = params().get("invite");
  const typeless = !!me?.user && !me.user.account_type && !token;
  // Registration is "Мой ремонт" only: no choice to show. The server already makes new users
  // clients; an account left without a type (made before) gets it here, once
  const personal = typeless && me?.signup === "personal";

  const refresh = () => getMe().then(setMe).catch((e: Error) => setError(e.message));
  useEffect(() => { void refresh(); }, []);
  useEffect(() => {
    if (!token) return;
    getInvite(token).then(setInvite).catch((e: Error) => setError(e.message));
  }, [token]);
  // Logged in and the address has an invite: accept it
  useEffect(() => {
    if (!token || !me?.user) return;
    acceptInvite(token)
      .then((r) => { cleanUrl(); if (r.project) location.hash = encodeURIComponent(r.project); void refresh(); })
      .catch((e: Error) => { setError(e.message); cleanUrl(); });
  }, [token, me?.user?.id]);
  const typed = useRef(false);  // asked once (StrictMode runs effects twice)
  useEffect(() => {
    if (!personal || typed.current) return;
    typed.current = true;
    chooseAccountType("client").then(refresh).catch((e: Error) => setError(e.message));
  }, [personal]);

  // Logged in by an account or a code: the next login opens the project tab
  const known = !!(me?.user || me?.code);
  useEffect(() => { if (known) rememberTab("project"); }, [known]);

  // The splash leaves when Gate shows its own screen (login, account type, an error); the viewer
  // removes it itself once the projects are loaded
  const own = me === null ? !!error : me.auth && !(me.user || me.visitor || me.code) || typeless;
  useEffect(() => { if (own) hideSplash(); }, [own]);

  // Product mark and name above the form
  const brand = <span className={css.brand}><Logo size={32} /><b>{BRAND}</b><i>{t(`app.stages.${STAGE}`)}</i></span>;

  if (me === null) return <EmptyState>{error ?? t("common.loading")}</EmptyState>;
  if (!me.auth) return <>{children(null)}</>;

  const run = (f: () => Promise<unknown>) => {
    setBusy(true);
    f().then(refresh).catch((e: Error) => setError(e.message)).finally(() => setBusy(false));
  };
  const account: Account = {
    id: me.user?.id ?? null,
    name: me.user?.name || me.user?.email || me.user?.phone || me.code?.name || (me.visitor ? t("gate.guest") : ""),
    plan: me.user?.account_type ?? null,
    space: me.user?.space?.kind === "studio" ? me.user.space.name : null,
    personal: me.user?.space?.kind === "personal",
    email: me.user?.email ?? me.code?.email ?? null,
    phone: me.user?.phone ?? null,
    firm: me.user?.space?.kind === "studio" ? me.user.space : null,
    prices: !!me.user?.prices,
    access: !!me.user?.access,
    superuser: !!me.user?.superuser,
    visitor: !me.user && !!me.visitor,
    code: !me.user && !!me.code,
    feedback: !!me.feedback,
    spacePlan: me.plan ?? null,
    logout: () => run(async () => { await logout(); cleanUrl(); }),
    // The account is deleted and the session ended by the server: back to the login, no project open
    deleted: () => { history.replaceState(null, "", location.pathname); setError(null); void refresh(); },
  };

  if (personal) {
    return (
      <div className={css.gate}>
        <Card padding="lg" className={css.card}>
          {brand}
          {error ? <Text tone="critical" role="alert">{error}</Text> : <Text tone="muted" role="status">{t("gate.preparing")}</Text>}
          <span className={css.account}>
            <Text as="span" size="small" tone="muted">{account.name}</Text>
            <Button size="sm" onClick={account.logout}>{t("common.logout")}</Button>
          </span>
        </Card>
      </div>
    );
  }
  if (typeless) {
    return (
      <div className={css.gate}>
       <Card padding="lg" className={cx(css.card, css.wide)}>
        {brand}
        {firm ? (
          <>
            <header className={css.head}>
              <Heading level={1}>{t("firm.title")}</Heading>
              <Text tone="muted">{t("firm.note")}</Text>
            </header>
            <FirmForm onBack={() => setFirm(false)} onDone={() => void refresh()} />
          </>
        ) : (
          <>
            <header className={css.head}>
              <Heading level={1}>{t("gate.who")}</Heading>
              <Text tone="muted">{t("gate.whoNote")}</Text>
            </header>
            <div className={css.choice}>
              <Card as="button" type="button" padding="sm" interactive className={css.option} disabled={busy}
                    onClick={() => run(() => chooseAccountType("client"))}>
                <Heading level={2} size="subheading">{t("gate.owner")}</Heading>
                <Text size="small" tone="muted" as="span">{t("gate.ownerNote")}</Text>
              </Card>
              <Card as="button" type="button" padding="sm" interactive className={css.option} disabled={busy}
                    onClick={() => { setError(null); setFirm(true); }}>
                <Heading level={2} size="subheading">{t("gate.studio")}</Heading>
                <Text size="small" tone="muted" as="span">{t("gate.studioNote")}</Text>
              </Card>
            </div>
            {error && <Text tone="critical" role="alert">{error}</Text>}
          </>
        )}
        <span className={css.account}>
          <Text as="span" size="small" tone="muted">{account.name}</Text>
          <Button size="sm" onClick={account.logout}>{t("common.logout")}</Button>
        </span>
       </Card>
      </div>
    );
  }
  if (me.user || me.visitor || me.code) return <>{children(account)}</>;

  return (
    <LoginScreen me={me} token={token} invite={invite} error={error} busy={busy} brand={brand}
                 onDone={() => void refresh()}
                 onCode={(project) => {
                   if (project) location.hash = encodeURIComponent(project);  // straight into the code's project
                   void refresh();
                 }}
                 onDev={() => run(devLogin)} onVisitor={() => run(enterAsVisitor)} />
  );
}
