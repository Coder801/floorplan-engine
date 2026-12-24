// The question for the studio the chat assistant proposes under its reply (meta.forward;
// docs/assistant-conversation.md, decision 3): «Отправить студии вопрос: „…“» with «Отправить» /
// «Не надо» and «изменить текст», which turns the quote into a field — «Отправить» sends the edited
// words. Only the latest open proposal has buttons (live); an older open one is only its words. Sent —
// one small mark «Отправлено студии»; dismissed — nothing. "Мой ремонт" (personal) — the specialist
// instead of the studio. The request itself is the caller's (ClientFeed: busy, errors).

import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { ForwardState } from "@/shared/feed";
import { Button } from "@/ui/Button";
import { Text } from "@/ui/Text";
import { TextArea } from "@/ui/TextArea";
import { MAX } from "@/widgets/ChatInput";
import css from "./ForwardCard.module.scss";

interface Props {
  text: string;                         // the question as the assistant put it
  state: ForwardState;
  live: boolean;                        // the client may send it now: the latest open proposal
  busy?: boolean;                       // a request is on its way: the buttons wait
  personal?: boolean;                   // "Мой ремонт": the specialist instead of the studio
  onSend?: (text?: string) => void;     // text — only when the client changed the words
  onDismiss?: () => void;
}

export function ForwardCard({ text, state, live, busy = false, personal = false, onSend, onDismiss }: Props) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(text);
  const context = personal ? "personal" : undefined;
  if (state === "dismissed") return null;
  if (state === "sent") return <Text size="small" tone="muted" className={css.sent}>{t("feed.forward.sent", { context })}</Text>;
  const actionable = live && !!onSend && !!onDismiss;
  const words = draft.trim();
  const send = () => onSend?.(editing && words !== text ? words : undefined);
  return (
    <div className={css.card} role="group" aria-label={t("feed.forward.group", { context })}>
      <Text size="small" tone="muted">{t("feed.forward.ask", { context })}</Text>
      {editing && actionable ? (
        <TextArea rows={2} maxLength={MAX} aria-label={t("feed.forward.text", { context })} value={draft} disabled={busy}
                  autoFocus onChange={(ev) => setDraft(ev.target.value)} />
      ) : (
        <span className={css.quote}>{t("feed.forward.quote", { text })}</span>
      )}
      {actionable && (
        <div className={css.actions}>
          <Button variant="primary" size="sm" disabled={busy || !words} onClick={send}>{t("feed.forward.send")}</Button>
          <Button size="sm" disabled={busy} onClick={onDismiss}>{t("feed.forward.dismiss")}</Button>
          {!editing && (
            <Button variant="link" size="sm" className={css.edit} disabled={busy} onClick={() => setEditing(true)}>{t("feed.forward.edit")}</Button>
          )}
        </div>
      )}
    </div>
  );
}
