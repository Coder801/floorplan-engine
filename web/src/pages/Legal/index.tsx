// A site document over the whole page — the privacy policy (/privacy) or the terms of use (/terms)
// (docs/my-renovation-launch.md, «Личные данные»): main.tsx shows it instead of the login and the
// viewer when the path is a document (shared/legal.ts), so it opens without logging in. At the top —
// a visible "draft" note: the texts go to a lawyer before publishing. The text is in the interface
// language (ru, uk, en; switched on the page), sections come from the dictionary in their order.

import { useEffect } from "react";
import { useTranslation } from "react-i18next";
import { LANGUAGES, pageTitle, setLanguage, type UiLanguage } from "@/shared/i18n";
import { legalHref, type LegalDoc } from "@/shared/legal";
import { hideSplash } from "@/shared/splash";
import { BRAND } from "@/shared/version";
import { Heading } from "@/ui/Heading";
import { Logo } from "@/ui/Logo";
import { SegmentedControl } from "@/ui/SegmentedControl";
import { Stack } from "@/ui/Stack";
import { Text } from "@/ui/Text";
import css from "./Legal.module.scss";

interface Section { title: string; body: string[] }

export function Legal({ doc }: { doc: LegalDoc }) {
  const { t, i18n } = useTranslation();
  const other: LegalDoc = doc === "privacy" ? "terms" : "privacy";
  const title = t(`legal.${doc}.title`);
  const sections = Object.entries(t(`legal.${doc}.sections`, { returnObjects: true }) as Record<string, Section>);

  useEffect(() => { hideSplash(); }, []);
  useEffect(() => { document.title = pageTitle(title); }, [title]);

  return (
    <div className={css.legal}>
      <Stack as="article" gap={6} className={css.inner} aria-labelledby="legal-title">
        <header className={css.head}>
          <a className={css.brand} href="/"><Logo size={28} /><b>{BRAND}</b></a>
          <SegmentedControl<UiLanguage> label={t("legal.language")} value={i18n.language as UiLanguage} onChange={setLanguage}
                                        options={LANGUAGES.map((l) => ({ value: l.code, label: l.code.toUpperCase(), title: l.name }))} />
        </header>
        <p className={css.draft} role="note">{t("legal.draft")}</p>
        <Stack gap={2}>
          <Heading level={1} id="legal-title">{title}</Heading>
          <Text size="small" tone="muted">{t("legal.updated")}</Text>
          <Text size="lead">{t(`legal.${doc}.lead`)}</Text>
        </Stack>
        {sections.map(([key, s]) => (
          <Stack as="section" key={key} gap={2} aria-labelledby={`legal-${key}`}>
            <Heading level={2} id={`legal-${key}`}>{s.title}</Heading>
            {s.body.map((p) => <Text key={p}>{p}</Text>)}
          </Stack>
        ))}
        <footer className={css.foot}>
          <a href="/">{t("legal.back")}</a>
          <a href={legalHref(other)}>{t(`legal.other.${other}`)}</a>
        </footer>
      </Stack>
    </div>
  );
}
