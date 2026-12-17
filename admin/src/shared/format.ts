// Dates and people for tables: short and in the reader's time zone.
import type { UserBrief } from "./types";

const two = (n: number) => String(n).padStart(2, "0");

/** "03.11.2026 14:05"; without the time — "03.11.2026"; no date — "—". */
export function date(iso: string | null | undefined, time = true): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  const day = `${two(d.getDate())}.${two(d.getMonth() + 1)}.${d.getFullYear()}`;
  return time ? `${day} ${two(d.getHours())}:${two(d.getMinutes())}` : day;
}

/** "5 мин", "3 ч", "2 дн" назад; older than a month — the date. */
export function ago(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "—";
  const s = (now - new Date(iso).getTime()) / 1000;
  if (Number.isNaN(s)) return "—";
  if (s < 60) return "сейчас";
  if (s < 3600) return `${Math.floor(s / 60)} мин`;
  if (s < 86400) return `${Math.floor(s / 3600)} ч`;
  if (s < 30 * 86400) return `${Math.floor(s / 86400)} дн`;
  return date(iso, false);
}

/** How long a project waits in the queue: "12 мин", "3 ч 20 мин", "2 дн 4 ч". */
export function waited(seconds: number): string {
  const m = Math.max(0, Math.floor(seconds / 60));
  if (m < 60) return `${m} мин`;
  const h = Math.floor(m / 60);
  if (h < 24) return m % 60 ? `${h} ч ${m % 60} мин` : `${h} ч`;
  return h % 24 ? `${Math.floor(h / 24)} дн ${h % 24} ч` : `${Math.floor(h / 24)} дн`;
}

/** Access term of a project member: "до 03.11.2026", "бессрочно" (null) or "истёк" once past. */
export function term(iso: string | null | undefined, now = Date.now()): { text: string; expired: boolean } {
  if (!iso) return { text: "бессрочно", expired: false };
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return { text: "—", expired: false };
  return t <= now ? { text: "истёк", expired: true } : { text: `до ${date(iso, false)}`, expired: false };
}

/** Term an invite gives the member on accepting: "доступ 30 дн." or "бессрочно". */
export const accessDays = (days: number | null | undefined) =>
  days == null ? "бессрочно" : `доступ ${days} дн.`;

/** Who this is: the name, else the e-mail, else the phone. */
export const who = (u: Pick<UserBrief, "name" | "email" | "phone"> | null | undefined) =>
  !u ? "—" : u.name || u.email || u.phone || "без имени";

/** How to reach them: the e-mail and/or the phone. */
export const contact = (u: Pick<UserBrief, "email" | "phone">) =>
  [u.email, u.phone].filter(Boolean).join(" · ") || "—";

/** Dollars of the assistant's spend: "$0.25"; a sum under a cent — "< $0.01". */
export const usd = (value: number) => (value > 0 && value < 0.01 ? "< $0.01" : `$${value.toFixed(2)}`);
