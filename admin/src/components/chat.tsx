// The project's chat in full (service/db/admin/chat.py): every general thread with every
// message, the client's talk with the assistant included. What the studio does not see is
// marked «скрыто от студии»; a question the client sent with «Отправить» and the assistant's
// offer to send one are labelled. Loaded on request: the project page does not fetch it each time.
import { useState } from "react";
import * as api from "@/shared/api";
import { date } from "@/shared/format";
import { ROLE, word } from "@/shared/text";
import type { ChatMessage, ChatThread } from "@/shared/types";
import { Button } from "./buttons";
import { ErrorLine, Section, css, cx } from "./ui";

const SIDE: Record<string, string> = { client: "заказчик", installer: "монтажник", studio: "студия" };
const THREAD_STATE: Record<string, string> = {
  open: "открыт", checking: "на проверке", applied: "применён", resolved: "закрыт", closed: "закрыт",
};
const OFFER: Record<string, string> = { sent: "отправлено", dismissed: "«Не надо»" };
const REQUEST: Record<string, string> = { proposed: "ждёт «Да»", confirmed: "подтверждена" };

function author(m: ChatMessage): string {
  if (m.author === "analyzer") return "Ассистент";
  if (m.author === "system") return "Система";
  const role = m.role ? word(ROLE, m.role) : "";
  return [m.label || "без имени", role].filter(Boolean).join(", ");
}

// What the message is in the talk, in a few words; null — a plain message
function mark(m: ChatMessage): string | null {
  if (m.kind === "forwarded") return "вопрос студии";
  if (m.kind === "offer") return `предложил отправить: ${m.status ? word(OFFER, m.status) : "без ответа"}`;
  if (m.kind === "request") return `заявка: ${m.status ? word(REQUEST, m.status) : "—"}`;
  return null;
}

function Message({ m }: { m: ChatMessage }) {
  const label = mark(m);
  return (
    <div className={cx(css.msg, m.author === "analyzer" && css.msgBot, m.hidden && css.msgHidden)}>
      <div className={css.msgHead}>
        <b>{author(m)}</b>
        <span>{date(m.created)}</span>
        {label && <span className={css.msgMark}>{label}</span>}
        {m.hidden && <span className={css.msgMark}>скрыто от студии</span>}
      </div>
      <div className={css.msgText}>{m.text}</div>
      {m.kind === "offer" && m.offer && <div className={css.hint}>Вопрос: «{m.offer}»</div>}
    </div>
  );
}

export function ProjectChat({ id }: { id: string }) {
  const [threads, setThreads] = useState<ChatThread[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const load = () => {
    setBusy(true);
    setError(null);
    api.projectChat(id)
      .then(setThreads, (e: unknown) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setBusy(false));
  };
  return (
    <Section title="Чат" action={
      <Button disabled={busy} onClick={load}>{threads ? "Обновить" : "Показать"}</Button>
    }>
      <ErrorLine error={error} />
      {!threads && <div className={css.muted}>Вся переписка в чате проекта, и та, что студия не видит.</div>}
      {threads?.length === 0 && <div className={css.empty}>Сообщений нет</div>}
      {threads?.map((t) => (
        <div key={t.id} className={css.chatThread}>
          <div className={css.hint}>
            {t.audience ? word(SIDE, t.audience) : "—"} · {word(THREAD_STATE, t.state)} · с {date(t.created)}
          </div>
          {t.messages.map((m) => <Message key={m.id} m={m} />)}
        </div>
      ))}
    </Section>
  );
}
