// The chat assistant's spend of a project or a studio: spent this month, the limit, and a form
// for another sum. An empty field — the default limit.
import { useEffect, useState } from "react";
import { usd } from "@/shared/format";
import type { AssistantSpend } from "@/shared/types";
import { Button } from "./buttons";
import { css } from "./ui";

interface Props { spend: AssistantSpend; busy: boolean; onSave: (limit: number | null) => void }

export function AssistantLimit({ spend: s, busy, onSave }: Props) {
  const saved = s.limit_usd === null ? "" : String(s.limit_usd);
  const [text, setText] = useState(saved);
  useEffect(() => setText(saved), [saved]);
  const limit = text.trim() === "" ? null : Number(text);
  const bad = limit !== null && !(limit >= 0 && limit <= 10_000);
  return (
    <>
      <div>Потрачено за месяц: <span className={css.mono}>{usd(s.month_usd)}</span> из <span className={css.mono}>{usd(s.limit_usd ?? s.default_usd)}</span></div>
      <form className={css.checks} onSubmit={(e) => { e.preventDefault(); if (!bad) onSave(limit); }}>
        <label className={css.check}>
          Лимит в месяц, $
          <input type="number" min={0} max={10000} step="0.01" value={text} disabled={busy}
            placeholder={`${s.default_usd} — обычный`} onChange={(e) => setText(e.target.value)} />
        </label>
        <Button type="submit" disabled={busy || bad || text.trim() === saved}>Сохранить</Button>
      </form>
    </>
  );
}
