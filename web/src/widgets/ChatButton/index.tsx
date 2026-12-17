// The client's entry to the chat (decision 2026-12-17): «Чат» with how many threads wait for the
// client's answer. One entry instead of the "Questions" tab, and it must be seen at once: in the
// header on a wide screen, floating over the drawing at the bottom right on a phone, where the
// header actions hide in the "⋯" menu. It opens the questions panel (widgets/ClientFeed). The
// studio and the installer keep the tab. data-tour: the client tour points at it.

import { useTranslation } from "react-i18next";
import { cx } from "@/shared/cx";
import { Button } from "@/ui/Button";
import { Icon } from "@/ui/Icon";
import css from "./ChatButton.module.scss";

interface Props {
  waiting: number;     // threads waiting for the client
  open: boolean;       // the chat is on screen
  floating?: boolean;  // over the drawing (a phone)
  raised?: boolean;    // floating above the total of the overview, which does not scroll
  onToggle: () => void;
}

export function ChatButton({ waiting, open, floating = false, raised = false, onToggle }: Props) {
  const { t } = useTranslation();
  return (
    <Button variant="primary" size={floating ? "lg" : "md"} icon={<Icon name="note" />} data-tour="questions"
            className={cx(css.chat, floating && css.floating, floating && raised && css.raised)} aria-expanded={open} aria-haspopup="dialog"
            aria-label={waiting ? t("app.chatWaiting", { n: waiting }) : undefined} onClick={onToggle}>
      {t("app.chat")}
      {waiting > 0 && <span className={css.count} aria-hidden="true">{waiting}</span>}
    </Button>
  );
}
