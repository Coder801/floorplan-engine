// "Reset settings" from the overview (decision 2026-12-17): a dialog that says what goes (the wiring
// variant with its mounting settings, the panel answers, the routes and the estimate made by them)
// and what stays (the plan, the points, answers about the flat). The server rebuilds the project as
// drawn; the page shows RebuildModal over the dialog meanwhile, then the chat with the setup
// questions opens (pages/Sketch). onReset gives false when there was nothing to reset and nothing
// to ask: the dialog says so. A refusal stays here, nothing is changed then.

import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "@/ui/Button";
import { Heading } from "@/ui/Heading";
import { Modal } from "@/ui/Modal";
import { Stack } from "@/ui/Stack";
import { Text } from "@/ui/Text";
import css from "./ResetSetup.module.scss";

interface Props {
  onReset: () => Promise<boolean>;
  onClose: () => void;
}

export function ResetSetup({ onReset, onClose }: Props) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [nothing, setNothing] = useState(false);

  const reset = async () => {
    setBusy(true);
    setError(null);
    try {
      if (await onReset()) { onClose(); return; }
      setNothing(true);
    } catch (e) {
      setError(t("resetSetup.failed", { message: (e as Error).message }));
    }
    setBusy(false);
  };

  return (
    <Modal size="md" role="alertdialog" busy={busy} onClose={busy ? undefined : onClose} labelledBy="reset-setup-title" describedBy="reset-setup-lead">
      <Heading level={2} id="reset-setup-title">{t("resetSetup.title")}</Heading>
      {nothing ? <Text id="reset-setup-lead" role="status">{t("resetSetup.nothing")}</Text> : (
        <Stack gap={2} id="reset-setup-lead">
          <Text>{t("resetSetup.goes")}</Text>
          <Text tone="muted">{t("resetSetup.stays")}</Text>
          <Text tone="muted">{t("resetSetup.again")}</Text>
        </Stack>
      )}
      {error && <Text tone="critical" role="alert">{error}</Text>}
      <Stack direction="row" gap={2} className={css.buttons}>
        {nothing ? <Button onClick={onClose}>{t("resetSetup.close")}</Button> : (
          <>
            <Button variant="danger" disabled={busy} onClick={() => void reset()}>{t("resetSetup.submit")}</Button>
            <Button disabled={busy} onClick={onClose}>{t("resetSetup.cancel")}</Button>
          </>
        )}
      </Stack>
    </Modal>
  );
}
