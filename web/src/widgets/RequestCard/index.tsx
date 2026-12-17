// A change request of the chat assistant in the studio's thread card (docs/ai-agents.md, agent 1):
// what the client asks, one line, then a table — what to do (the action, the element, how many, for
// which appliance) and where (the room, the client's words, the height, the point it is about) —
// and whether the client confirmed it. A request replaced by a newer one is only its line. Names
// come with the request (room_name, target_note); an unknown word of a newer server reads as it came.

import { useTranslation } from "react-i18next";
import { cx } from "@/shared/cx";
import i18n, { anyKey } from "@/shared/i18n";
import type { ChangeRequest, RequestedChange } from "@/shared/threads";
import { Button } from "@/ui/Button";
import { Text } from "@/ui/Text";
import css from "./RequestCard.module.scss";

interface Props {
  request: ChangeRequest;
  onAccept?: () => void;   // the studio may accept it: the client confirmed, the thread is open
}

export function RequestCard({ request: r, onAccept }: Props) {
  const { t } = useTranslation();
  const tr = anyKey(t);
  const word = (group: "action" | "element", v: string) =>
    (i18n.exists(`threads.request.${group}.${v}`) ? tr(`threads.request.${group}.${v}`) : v);
  const what = (c: RequestedChange) =>
    `${word("action", c.action)}: ${word("element", c.element)}${c.quantity && c.quantity > 1 ? ` × ${c.quantity}` : ""}${c.appliance ? ` (${c.appliance})` : ""}`;
  const where = (c: RequestedChange) => [
    c.room_name || c.room, c.location, c.height_mm !== null && t("threads.request.height", { n: c.height_mm }), c.detail,
    c.target && (c.target_note || t("threads.request.target", { id: c.target })),
  ].filter(Boolean).join(", ");
  return (
    <div className={cx(css.request, r.status === "confirmed" && css.confirmed, r.status === "superseded" && css.superseded)}>
      <div className={css.head}>
        <Text as="span" size="caps" tone="muted">{t("threads.request.title")}</Text>
        <span className={css.status}>{t(`threads.request.status.${r.status}`)}</span>
      </div>
      {r.summary && <div className={css.summary}>{r.summary}</div>}
      {r.status !== "superseded" && r.changes.length > 0 && (
        <table className={css.changes}>
          <thead><tr><th scope="col">{t("threads.request.what")}</th><th scope="col">{t("threads.request.where")}</th></tr></thead>
          <tbody>{r.changes.map((c, i) => <tr key={i}><td>{what(c)}</td><td>{where(c)}</td></tr>)}</tbody>
        </table>
      )}
      {onAccept && <div><Button size="sm" variant="primary" onClick={onAccept}>{t("notes.accept")}</Button></div>}
    </div>
  );
}
