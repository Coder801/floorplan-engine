// What the person types to delete their account (DELETE /api/auth/me, { confirm }): the own e-mail,
// or the phone when there is no e-mail (a Telegram login). The server compares it exactly; the
// page only lets "Delete" go when the typed text (without the spaces around it) is the same.

export interface ConfirmTarget { kind: "email" | "phone"; value: string }

export function confirmTarget(email: string | null, phone: string | null): ConfirmTarget | null {
  if (email) return { kind: "email", value: email };
  if (phone) return { kind: "phone", value: phone };
  return null;
}

export const confirms = (typed: string, target: ConfirmTarget | null) =>
  target !== null && typed.trim() === target.value;
