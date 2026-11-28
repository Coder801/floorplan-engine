// Team and access of a studio (widgets/StudioAccess): the terms to choose, a term as words, a
// date in the interface language, and one action with its own busy state and server refusal

import { useCallback, useState } from "react";
import i18n from "@/shared/i18n";
import type { AccessDays, AccessUser, StudioAccess } from "./types";

// How long a person keeps access after accepting (null — open-ended); codes have no open term
export const ACCESS_TERMS: AccessDays[] = [7, 30, 90, null];
export const CODE_TERMS: (7 | 30 | 90)[] = [7, 30, 90];
export const termKey = (d: AccessDays) => (d === null ? "none" : (String(d) as "7" | "30" | "90"));
// Another number of days (an older invite) is said as "N days"
export const termLabel = (d: number | null) =>
  d === null || d === 7 || d === 30 || d === 90 ? i18n.t(`access.days.${termKey(d)}`) : i18n.t("access.days.n", { n: d });

export function shortDate(iso: string, lng: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString(lng, { day: "2-digit", month: "2-digit", year: "numeric" });
}

export const personName = (u: AccessUser) => u.name || u.email || u.phone || u.id;

// "до 12.12.2026" / "бессрочно" / "истёк"
export function termText(expires: string | null, state: string, lng: string): string {
  if (state === "expired") return i18n.t("access.expired");
  return expires === null ? i18n.t("access.forever") : i18n.t("access.until", { date: shortDate(expires, lng) });
}

// One action: busy while it runs, the server text on refusal; a payload answer replaces the page's
export function useAccessAction(apply: (a: StudioAccess) => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback((f: () => Promise<StudioAccess>, then?: () => void) => {
    setBusy(true); setError(null);
    f().then((a) => { apply(a); then?.(); })
      .catch((e: Error) => setError(e.message))
      .finally(() => setBusy(false));
  }, [apply]);
  return { busy, error, run, setError };
}
