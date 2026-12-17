// Login requests (service/api/auth.py): who is logged in, Telegram (phone number), e-mail code,
// project access code, account type, debug guest, invites

import type { Plan } from "./types";

export interface User {
  id: string;
  name: string;
  email: string | null;
  phone: string | null;     // "+380…": Telegram login
  account_type: "client" | "pro" | null;
  superuser: boolean;
  prices?: boolean;         // the studio price list (GET /api/prices): owner and designer of a firm, a superuser
  access?: boolean;         // the studio team and access (GET /api/studio/access): owner and designer of a firm
  space: Space | null;      // own workspace: a firm or "Мой ремонт"
}

// Firm kind at registration (access.FIRM_KINDS)
export const FIRM_KINDS = ["design", "electric", "construction", "master"] as const;
export type FirmKind = (typeof FIRM_KINDS)[number];

export interface Space {
  kind: "studio" | "personal";
  name: string;
  business: FirmKind | null;
  city: string;
}

// auth: false means login is off on the server (local viewing), nothing else comes
// Logged in by an access code: one project (folder and name), no account, view only
// email — where the letters of an upload without an account go (client code only)
export interface CodeAccess { project: string | null; name: string; email?: string | null }

export interface Me {
  auth: boolean;
  user?: User | null;
  visitor?: boolean;
  code?: CodeAccess | null;
  code_revoked?: boolean;   // the session's access code was revoked by the studio (said once)
  google?: boolean;
  email?: boolean;          // e-mail code login is configured
  telegram?: boolean;       // Telegram bot for phone login is configured
  dev?: boolean;            // "Log in for development" (locally, SHTROBA_DEV_LOGIN)
  visitor_allowed?: boolean;
  feedback?: boolean;       // "Leave feedback" is open (POST /api/feedback); never in the folder viewer
  upload?: boolean;         // the page /upload takes a project without an account (POST /api/intake)
  plan?: Plan | null;       // plan of the user's own space (docs/free-plan.md); missing on an old server
  // Who registers (docs/my-renovation-launch.md, decision 1): personal — every new user is made a
  // "Мой ремонт" client by the server, the "who are you" choice is not shown; any (or missing) — as before
  signup?: "personal" | "any";
}

export interface Invite { role: string; project: string | null }

// A refusal of the server with its status: the message is the server's detail (Russian) or the status text
export class AuthError extends Error {
  constructor(readonly status: number, message: string) { super(message); }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, init);
  if (!r.ok) {
    let msg = r.statusText;
    try {
      const d: unknown = (await r.json()).detail;
      if (typeof d === "string" && d) msg = d;
    } catch { /* not JSON */ }
    throw new AuthError(r.status, msg);
  }
  return (r.status === 204 ? undefined : await r.json()) as T;
}

const post = <T>(path: string, body?: unknown) => call<T>(path, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

export const getMe = () => call<Me>("/api/auth/me");
export const enterAsVisitor = () => post<{ visitor: boolean }>("/api/auth/visitor");
export const devLogin = () => post<{ ok: boolean }>("/api/auth/dev");
export const logout = () => post<{ ok: boolean }>("/api/auth/logout");
// Delete the own account with its projects and files (docs/my-renovation-launch.md, «Личные
// данные»): confirm is the own e-mail (or the phone without one) exactly. 204 — deleted and logged
// out; 422 — confirm does not match; 409 — a firm owner with members or projects (detail says why)
export const deleteAccount = (confirm: string) => call<void>("/api/auth/me", {
  method: "DELETE",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ confirm }),
});
// "Мой ремонт" is the personal workspace; a firm comes through registration (registerFirm)
export const chooseAccountType = (type: "client") => post<User>("/api/auth/account-type", { type });
export const registerFirm = (firm: { name: string; business: FirmKind; city: string; phone: string }) =>
  post<User>("/api/auth/firm", firm);
export const getInvite = (token: string) => call<Invite>(`/api/invites/${encodeURIComponent(token)}`);
export const acceptInvite = (token: string) =>
  post<{ role: string; project: string | null }>(`/api/invites/${encodeURIComponent(token)}/accept`);
// Project access code from the studio (access code): login to this project without an account
export const loginByCode = (code: string) => post<{ ok: boolean; project: string | null }>("/api/auth/code", { code });
export const startEmailLogin = (email: string, lang: string) =>
  post<{ sent: boolean; resend_in: number }>("/api/auth/email/start", { email, lang });
export const verifyEmailLogin = (email: string, code: string) =>
  post<{ ok: boolean; invite_error: string | null }>("/api/auth/email/verify", { email, code });

// Telegram: a ticket and the bot link; then poll the ticket until the bot gets the number
export interface TelegramTicket { token: string; url: string; expires_in: number }
export const startTelegramLogin = (lang: string) => post<TelegramTicket>("/api/auth/telegram/start", { lang });
export const telegramLoginStatus = (token: string, invite?: string | null) => {
  const q = new URLSearchParams({ token });
  if (invite) q.set("invite", invite);
  return call<{ status: "pending" | "done"; invite_error?: string | null }>(`/api/auth/telegram/status?${q}`);
};
