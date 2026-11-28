// The feed of the task card (WorkCard)

import { useState } from "react";
import { useTranslation } from "react-i18next";
import { addWorkComment } from "@/shared/api";
import { cx } from "@/shared/cx";
import { locale } from "@/shared/i18n";
import { Button } from "@/ui/Button";
import { Text } from "@/ui/Text";
import { TextArea } from "@/ui/TextArea";
import type { WorkTask } from "@/shared/types";
import { behalfText, feedOf, moment, type WorkRun } from "@/shared/work";
import { WorkStatusBadge } from "@/widgets/WorkStatusBadge";
import css from "./WorkCard.module.scss";

// The feed: comments, status changes (a quiet line) and returns (marked, with the reason)
export function Feed({ task, run, busy, write }: { task: WorkTask; run: WorkRun; busy: boolean; write: boolean }) {
  const { t } = useTranslation();
  const [text, setText] = useState("");
  const loc = locale();
  const items = feedOf(task.comments);
  const submit = async (ev: React.FormEvent) => {
    ev.preventDefault();
    if (!text.trim()) return;
    if (await run((key) => addWorkComment(key, task.id, text.trim()))) setText("");
  };
  return (
    <div className={css.feed}>
      {items.length ? (
        <ol className={css.items}>
          {items.map((c) => (
            <li key={c.id} className={cx(css.entry, c.kind === "status" && css.change, c.kind === "return" && css.returned)}>
              <span className={css.who}>
                <b>{c.author || t("work.card.someone")}</b>
                {c.kind === "status" && c.status && <> {t("work.card.moved")} <WorkStatusBadge status={c.status} /></>}
                {c.kind === "return" && <> {t("work.card.returned")}</>}
                <time className="muted" dateTime={c.created_at ?? undefined}>{moment(c.created_at, loc)}</time>
              </span>
              {c.on_behalf && <span className={css.behalf}>{behalfText(c.on_behalf, "feed")}</span>}
              {c.text && <p>{c.text}</p>}
            </li>
          ))}
        </ol>
      ) : <Text size="small" tone="muted">{t("work.card.noFeed")}</Text>}
      {write && (
        <form className={css.comment} onSubmit={submit}>
          <TextArea value={text} onChange={(e) => setText(e.target.value)} rows={2} maxLength={4000}
                    placeholder={t("work.card.comment")} aria-label={t("work.card.comment")} />
          <Button type="submit" disabled={busy || !text.trim()}>{t("work.card.send")}</Button>
        </form>
      )}
    </div>
  );
}
