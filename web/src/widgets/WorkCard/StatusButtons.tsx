// Status buttons of the task card (WorkCard)

import { useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { setWorkStatus } from "@/shared/api";
import { cx } from "@/shared/cx";
import { Button } from "@/ui/Button";
import { Text } from "@/ui/Text";
import { TextArea } from "@/ui/TextArea";
import type { WorkOnBehalf, WorkStatus, WorkTask } from "@/shared/types";
import { checksLeft, type StatusButton, type WorkRun } from "@/shared/work";
import { WorkConfirm } from "@/widgets/WorkConfirm";
import css from "./WorkCard.module.scss";

// Status buttons: the first is the main one; "Return" opens a comment field first; a blocked one
// is disabled and says why. The studio doing the client's step (agree, accept, return) is asked
// the client's channel before sending (WorkConfirm); the dialog closes after the answer either way —
// a refusal is said in the card. An intent (the tile dropped on a column of the board) presses the
// button of that status once; a blocked one is not pressed — the hint under the buttons says why
export function StatusButtons({ task, buttons, run, busy, intent, onIntent }: {
  task: WorkTask; buttons: StatusButton[]; run: WorkRun; busy: boolean; intent: WorkStatus | null; onIntent?: () => void;
}) {
  const { t } = useTranslation();
  const [returning, setReturning] = useState(false);
  const [comment, setComment] = useState("");
  const [asking, setAsking] = useState<{ button: StatusButton; comment?: string } | null>(null);
  const hintId = useId();
  const used = useRef<WorkStatus | null>(null);
  useEffect(() => { setReturning(false); setComment(""); setAsking(null); }, [task.id, task.status]);
  const send = (b: StatusButton, text?: string, onBehalf?: WorkOnBehalf) => run((key) => setWorkStatus(key, task.id, b.to, text, onBehalf));
  const press = (b: StatusButton) => {
    if (b.comment) { setReturning(true); return; }
    if (b.behalf) { setAsking({ button: b }); return; }
    void send(b);
  };
  useEffect(() => {
    if (!intent || used.current === intent) return;
    used.current = intent;
    const b = buttons.find((x) => x.to === intent);
    if (b && !b.blocked && !busy) press(b);
    onIntent?.();
  });  // every render: the intent is consumed once (used), the rest is read fresh
  if (!buttons.length) return null;
  const blocked = buttons.find((b) => b.blocked);
  const sendBack = async (ev: React.FormEvent) => {
    ev.preventDefault();
    if (!comment.trim()) return;
    const ret = buttons.find((b) => b.comment)!;
    if (ret.behalf) { setAsking({ button: ret, comment: comment.trim() }); return; }
    if (await send(ret, comment.trim())) setReturning(false);
  };
  const confirmed = async (onBehalf: WorkOnBehalf) => {
    if (!asking) return;
    const ok = await send(asking.button, asking.comment, onBehalf);
    setAsking(null);
    if (ok && asking.comment !== undefined) setReturning(false);
  };
  return (
    <div className={css.status}>
      <div className={css.row}>
        {buttons.map((b) => (
          <Button key={b.to} variant={b.primary ? "primary" : "default"} className={cx(b.comment && returning && css.pressed)}
                  disabled={busy || !!b.blocked} aria-describedby={b.blocked ? hintId : undefined} onClick={() => press(b)}>
            {t(`work.btn.${b.action}`)}
          </Button>
        ))}
      </div>
      {blocked && (
        <Text id={hintId} size="small" tone="major">
          {blocked.blocked === "photo" ? t("work.card.blockedPhoto")
            : blocked.blocked === "checks" ? t("work.card.blockedChecks", { n: checksLeft(task), m: task.result.length })
            : t("work.card.blockedWaiting", { list: task.waiting.map((w) => w.title).join(", ") })}
        </Text>
      )}
      {returning && (
        <form className={css.returnForm} onSubmit={sendBack}>
          <TextArea label={t("work.card.returnComment")} value={comment} onChange={(e) => setComment(e.target.value)} rows={3} maxLength={4000} required autoFocus />
          <div className={css.row}>
            <Button type="submit" variant="primary" disabled={busy || !comment.trim()}>{t("work.card.returnSend")}</Button>
            <Button onClick={() => setReturning(false)}>{t("work.form.cancel")}</Button>
          </div>
        </form>
      )}
      {asking && (
        <WorkConfirm action={t(`work.btn.${asking.button.action}`)} detail={task.title} busy={busy}
                     onCancel={() => setAsking(null)} onConfirm={(ob) => void confirmed(ob)} />
      )}
    </div>
  );
}
