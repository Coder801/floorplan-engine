// The band under the header while an older revision is open (shared/revisions.ts): «Вы смотрите
// редакцию v1 — только просмотр» and «К текущей». A revision without a build (the backfilled v1, a
// build in an outdated .epd format: the server answers 409; the stage says so) gets «Пересобрать»
// for the studio:
// POST /revisions/N/build rebuilds it with today's code, RebuildModal covers the page meanwhile, and
// the current state of the project does not change.

import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "@/ui/Button";
import { Text } from "@/ui/Text";
import { RebuildModal } from "@/widgets/RebuildModal";
import css from "./RevisionBanner.module.scss";

interface Props {
  name: string;                       // "v1"
  onCurrent: () => void;              // back to the current state
  onBuild?: () => Promise<void>;      // the studio rebuilds it; missing — no button
}

export function RevisionBanner({ name, onCurrent, onBuild }: Props) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const build = async () => {
    if (!onBuild) return;
    setBusy(true);
    setError(null);
    try {
      await onBuild();
    } catch (e) {
      setError(t("revisions.failed", { error: (e as Error).message }));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className={css.band} role="status">
      {busy && <RebuildModal title={t("revisions.rebuilding", { name })} note={t("revisions.rebuildingNote")} />}
      <span>{t("revisions.readOnly", { name })}</span>
      {onBuild && (
        <Button size="sm" variant="primary" disabled={busy} onClick={() => void build()}>{t("revisions.rebuild")}</Button>
      )}
      <Button size="sm" disabled={busy} onClick={onCurrent}>{t("revisions.toCurrent")}</Button>
      {error && <Text as="span" size="small" tone="critical" role="alert">{error}</Text>}
    </div>
  );
}
