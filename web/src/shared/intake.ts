// "Мой ремонт" intake without React (docs/my-renovation-launch.md, steps 2–4б): the limits of an
// upload, which picked files are taken, when "Send" is on, and which screen a client sees — the
// upload form (no project yet), the waiting screen by intake_status, or the viewer as before.

import type { IntakeStatus, ProjectSummary } from "./types";

export const CONSENT_VERSION = "2026-12-05";       // the consent text the user agreed to (the audit log keeps it)
export const FILE_MAX = 100 * 1024 * 1024;         // bytes per file (decision 10); more — 413 on the server too
export const FILES_MAX = 20;                       // files in one upload
export const GUEST_TOTAL_MAX = 500 * 1024 * 1024;  // bytes per upload without an account, all files together
export const NAME_MAX = 200;                       // project name, characters
export const FILE_EXTENSIONS = [".pdf", ".jpg", ".jpeg", ".png"];
export const ACCEPT = [...FILE_EXTENSIONS, "application/pdf", "image/jpeg", "image/png"].join(",");
export const POLL_MS = 60_000;                     // the waiting screen asks for the card this often (visible tab)

// Statuses that hold the project back from the viewer (sheets answer 409 intake_pending)
export type PendingStatus = Exclude<IntakeStatus, "ready">;
const PENDING: readonly PendingStatus[] = ["queued", "in_progress", "needs_input"];
export const pendingOf = (p: Pick<ProjectSummary, "intake_status"> | null | undefined): PendingStatus | null =>
  (p?.intake_status && (PENDING as readonly string[]).includes(p.intake_status) ? p.intake_status as PendingStatus : null);

// A file by its extension: a drop or some systems give no MIME type, the name is always there
export const fileTypeOk = (f: { name: string }) => FILE_EXTENSIONS.some((ext) => f.name.toLowerCase().endsWith(ext));

export type FileRefusal = "type" | "size" | "count";
export interface FilePick { files: File[]; refused: { name: string; reason: FileRefusal }[] }

// Picked files on top of those already in the list: a wrong type, a file over the limit and anything
// past FILES_MAX are refused by name; the same file twice (name and size) is taken once
export function addFiles(current: File[], picked: File[]): FilePick {
  const files = [...current];
  const refused: FilePick["refused"] = [];
  for (const f of picked) {
    if (files.some((g) => g.name === f.name && g.size === f.size)) continue;
    if (!fileTypeOk(f)) refused.push({ name: f.name, reason: "type" });
    else if (f.size > FILE_MAX) refused.push({ name: f.name, reason: "size" });
    else if (files.length >= FILES_MAX) refused.push({ name: f.name, reason: "count" });
    else files.push(f);
  }
  return { files, refused };
}

export const nameOk = (name: string) => {
  const n = name.trim().length;
  return n > 0 && n <= NAME_MAX;
};

// "Send" is on with the consent ticked, at least one file and, for a new project, a name
export const canSend = ({ name, files, consent, needName }: { name: string; files: File[]; consent: boolean; needName: boolean }) =>
  consent && files.length > 0 && files.length <= FILES_MAX && (!needName || nameOk(name));

// Upload without an account (pages/Upload): its own path, like the documents (shared/legal.ts)
export const UPLOAD_PATH = "/upload";
export const isUploadPath = (pathname: string) => pathname.replace(/\/+$/, "") === UPLOAD_PATH;

// The server's rule (db/email_codes.py): something@domain.zone, no spaces
export const emailOk = (email: string) => /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.trim());
export const totalOk = (files: readonly { size: number }[]) => files.reduce((sum, f) => sum + f.size, 0) <= GUEST_TOTAL_MAX;

// Megabytes for the file list: one decimal, never 0 for a non-empty file
export const megabytes = (bytes: number) => (bytes <= 0 ? 0 : Math.max(0.1, Math.round(bytes / 1024 / 1024 * 10) / 10));

// A refused upload in words (an i18n key under intake.errors) when the server gave no detail
export type UploadFailure = "network" | "tooBig" | "exists" | "type" | "auth" | "failed";
export function failureOf(status: number): UploadFailure {
  if (status === 0) return "network";
  if (status === 413) return "tooBig";
  if (status === 409) return "exists";
  if (status === 415 || status === 422) return "type";
  if (status === 401 || status === 403) return "auth";
  return "failed";
}

// Where the promise "we will write to you" goes: e-mail if there is one, else Telegram (a phone login)
export type Reach = "email" | "telegram" | "none";
export const reachOf = (contact: { email?: string | null; phone?: string | null }): Reach =>
  (contact.email ? "email" : contact.phone ? "telegram" : "none");

// A "Мой ремонт" owner with exactly one project who came without #project (the "project ready"
// letter links the site) goes straight into it: the waiting screen or the viewer. Once per tab
// session (opened): back on the list after that, the list stays. Studios and the operator — never
export function autoOpenOf(s: {
  current: string | null; studio: boolean; personal: boolean; operator: boolean; listed: boolean;
  list: Pick<ProjectSummary, "id">[]; opened: boolean;
}): string | null {
  if (s.current || s.studio || !s.personal || s.operator || !s.listed || s.opened || s.list.length !== 1) return null;
  return s.list[0].id;
}

const OPENED_KEY = "intake:opened";
export const autoOpened = () => {
  try { return sessionStorage.getItem(OPENED_KEY) === "1"; } catch { return false; }
};
export const markAutoOpened = () => {
  try { sessionStorage.setItem(OPENED_KEY, "1"); } catch { /* private mode: it may open again */ }
};

// What the page shows instead of the viewer: the upload form (a "Мой ремонт" owner with no project
// yet, once the list is loaded), the waiting screen of a pending project, or null — the viewer as
// before. The operator (superuser) checks a pushed project before publishing: no waiting screen
export type IntakeScreen = "upload" | PendingStatus | null;
export function intakeScreen(s: {
  current: string | null; personal: boolean; operator: boolean; listed: boolean; count: number;
  project: Pick<ProjectSummary, "intake_status"> | null;
}): IntakeScreen {
  if (s.operator) return null;
  if (!s.current) return s.personal && s.listed && s.count === 0 ? "upload" : null;
  return pendingOf(s.project);
}
