// A project without an account (docs/my-renovation-launch.md, «Загрузка без входа»): the page
// /upload, open to everyone — main.tsx shows it instead of the login. The same form as in "Мой
// ремонт" (widgets/IntakeUpload) with an e-mail, then the project access code, big, with "copy".
// The browser is logged in by that code already: "Open project" leads to the waiting screen. With an
// account the project goes into the own space, so the page only points to the main one.

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { GuestUpload } from "@/shared/api";
import { getMe, type Me } from "@/shared/auth";
import { LANGUAGES, pageTitle, setLanguage, type UiLanguage } from "@/shared/i18n";
import { hideSplash } from "@/shared/splash";
import { BRAND } from "@/shared/version";
import { Button } from "@/ui/Button";
import { Card } from "@/ui/Card";
import { Heading } from "@/ui/Heading";
import { Logo } from "@/ui/Logo";
import { SegmentedControl } from "@/ui/SegmentedControl";
import { Stack } from "@/ui/Stack";
import { Text } from "@/ui/Text";
import { IntakeUpload } from "@/widgets/IntakeUpload";
import css from "./Upload.module.scss";

export function Upload({ initial = null }: { initial?: GuestUpload | null }) {
  const { t, i18n } = useTranslation();
  const [me, setMe] = useState<Me | null>(null);
  const [made, setMade] = useState<GuestUpload | null>(initial);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const title = made ? t("uploadPage.done") : t("intake.title");

  useEffect(() => { hideSplash(); }, []);
  useEffect(() => { document.title = pageTitle(title); }, [title]);
  useEffect(() => { getMe().then(setMe).catch((e: Error) => setError(e.message)); }, []);

  const copy = () => { if (made) void navigator.clipboard?.writeText(made.code).then(() => setCopied(true), () => undefined); };

  const form = () => {
    if (error) return <Text tone="critical" role="alert">{error}</Text>;
    if (!me) return <Text tone="muted" role="status">{t("common.loading")}</Text>;
    if (!me.upload) return <Text>{t("uploadPage.off")}</Text>;
    if (me.user) return <Text>{t("uploadPage.signedIn")} <a href="/">{t("uploadPage.home")}</a></Text>;
    return (
      <>
        <IntakeUpload onGuest={setMade} />
        <a href="/">{t("uploadPage.haveCode")}</a>
      </>
    );
  };

  return (
    <div className={css.upload}>
      <div className={css.inner}>
        <header className={css.head}>
          <a className={css.brand} href="/"><Logo size={28} /><b>{BRAND}</b></a>
          <SegmentedControl<UiLanguage> label={t("legal.language")} value={i18n.language as UiLanguage} onChange={setLanguage}
                                        options={LANGUAGES.map((l) => ({ value: l.code, label: l.code.toUpperCase(), title: l.name }))} />
        </header>
        <Card as="main" padding="lg" className={css.card}>
          {made ? (
            <Stack gap={5}>
              <Heading level={1}>{title}</Heading>
              <Stack gap={2}>
                <Text tone="muted" id="upload-code">{t("uploadPage.codeLabel")}</Text>
                <output className={css.code} aria-labelledby="upload-code">{made.code}</output>
                <Text>{t("uploadPage.keep")}</Text>
              </Stack>
              <Text tone="muted">{made.mailed ? t("uploadPage.mailed", { email: made.email }) : t("uploadPage.notMailed")}</Text>
              <Stack direction="row" gap={3}>
                <Button size="lg" onClick={copy}>{copied ? t("uploadPage.copied") : t("uploadPage.copy")}</Button>
                <Button size="lg" variant="primary" onClick={() => { location.assign(`/#${encodeURIComponent(made.project)}`); }}>
                  {t("uploadPage.open")}
                </Button>
              </Stack>
            </Stack>
          ) : (
            <Stack gap={6}>
              <Stack gap={2} as="header">
                <Heading level={1}>{title}</Heading>
                <Text tone="muted">{t("intake.lead")} {t("uploadPage.lead")}</Text>
              </Stack>
              {form()}
            </Stack>
          )}
        </Card>
      </div>
    </div>
  );
}
