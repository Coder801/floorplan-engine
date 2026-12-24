// Requests to the viewer server (service/viewer.py)

import i18n from "@/shared/i18n";
import { CONSENT_VERSION } from "./intake";
import type { Answer } from "./questions";
import type {
  AccessCodeRole, AccessDays, CatalogEntry, CatalogPage, FeedbackBody, Manifest, Page, PricePage, Project, ProjectGuestRole, ProjectSummary, Revision, RevisionList, SpliceMethod,
  Product, PurchaseBuyer, PurchaseExtra, PurchaseRow, PurchaseState, PurchaseStatus,
  SetupLine, StudioAccess, Variants, WorkDomain, WorkOnBehalf, WorkPhotoRule, WorkState, WorkStatus,
} from "./types";
import { upload, type UploadOptions } from "./upload";
import { FORMAT_VERSION } from "./version";

async function get<T>(path: string): Promise<T> {
  const r = await fetch(path);
  if (!r.ok) throw new Error(`${r.status}: ${await detail(r)}`);
  return (await r.json()) as T;
}

async function detail(r: Response): Promise<string> {
  try { return (await r.json()).detail; } catch { return r.statusText; }
}

export const enc = (path: string) => path.split("/").map(encodeURIComponent).join("/");
export const base = (key: string) => `/api/projects/${encodeURIComponent(key)}`;
// The key from the address may be the id or an old link by name (invites, access codes): both open
export const isProject = (p: { id: string; name: string }, key: string | null) =>
  key !== null && (p.id === key || p.name === key);

// An older revision is read at the same addresses with ?revision=N (read only); null — the current build
export const withRevision = (url: string, revision: number | null | undefined) =>
  (revision == null ? url : `${url}${url.includes("?") ? "&" : "?"}revision=${revision}`);

export const listProjects = () => get<ProjectSummary[]>("/api/projects");
export const getProject = (name: string) => get<Project>(base(name));

// --- "Мой ремонт" intake (docs/my-renovation-launch.md, steps 2 and 4б) -------------------------
// Multipart with progress (shared/upload.ts). A new project: name, files and the consent with its
// text version; more files to a project that waits for them (needs_input). Both answer the card;
// a refusal is UploadError with the server's detail (413 — a file over the limit, 409 — the space
// already has its project), the user's cancel — UploadAborted

export function createProject(name: string, files: File[], opts?: UploadOptions): Promise<ProjectSummary> {
  const form = new FormData();
  form.append("name", name.trim());
  for (const f of files) form.append("files", f);
  form.append("consent", "true");
  form.append("consent_version", CONSENT_VERSION);
  form.append("lang", i18n.language); // language of the "accepted" / "ready" messages
  return upload<ProjectSummary>("/api/projects", form, opts);
}

// Without an account (docs/my-renovation-launch.md, «Загрузка без входа»): the answer is the project
// access code, and the browser is already logged in by it. mailed: false — the server sends no letters
export interface GuestUpload { project: string; code: string; email: string; mailed: boolean }

export function createGuestProject(name: string, email: string, files: File[], opts?: UploadOptions): Promise<GuestUpload> {
  const form = new FormData();
  form.append("name", name.trim());
  form.append("email", email.trim());
  for (const f of files) form.append("files", f);
  form.append("consent", "true");
  form.append("consent_version", CONSENT_VERSION);
  form.append("lang", i18n.language);
  return upload<GuestUpload>("/api/intake", form, opts);
}

export function addSources(key: string, files: File[], opts?: UploadOptions): Promise<ProjectSummary> {
  const form = new FormData();
  for (const f of files) form.append("files", f);
  form.append("consent", "true");
  form.append("consent_version", CONSENT_VERSION);
  return upload<ProjectSummary>(`${base(key)}/sources`, form, opts);
}
// This page would draw sheets of another format version wrongly, so say so right away
export async function getManifest(name: string, revision: number | null = null): Promise<Manifest> {
  const m = await get<Manifest>(withRevision(`${base(name)}/sheets`, revision));
  if (m.version !== FORMAT_VERSION) {
    throw new Error(i18n.t("api.format", { version: m.version, supported: FORMAT_VERSION }));
  }
  return m;
}
// The full wiring variant comparison (the chosen set and its neighbours): the manifest carries
// only the chosen one (variants.complete false), the server builds the rest on first request and
// keeps it. No comparison (404): null; any other failure throws
export async function getVariants(name: string, revision: number | null = null): Promise<Variants | null> {
  const r = await fetch(withRevision(`${base(name)}/variants`, revision));
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(`${r.status}: ${await detail(r)}`);
  return (await r.json()) as Variants;
}
export const getPage = (name: string, index: number, revision: number | null = null) =>
  get<Page>(withRevision(`${base(name)}/sheets/${index}`, revision));

// --- Revisions (docs/service-api.md, «Просмотр: редакции»): the database viewer only ---------
// The folder viewer has no such address (404): null, and the page shows no revision list. Any
// other failure is null too — the list is a convenience, the project opens without it

export async function getRevisions(name: string): Promise<RevisionList | null> {
  try {
    const r = await fetch(`${base(name)}/revisions`);
    return r.ok ? ((await r.json()) as RevisionList) : null;
  } catch {
    return null;
  }
}

async function revisionCall(path: string, body: unknown): Promise<Revision> {
  const r = await fetch(path, json("POST", body));
  if (!r.ok) throw new Error(`${r.status}: ${await detail(r)}`);
  return (await r.json()) as Revision;
}
// The studio fixes the latest model version as the next revision (it may build it first)
export const fixRevision = (name: string, label: string) =>
  revisionCall(`${base(name)}/revisions`, label.trim() ? { label: label.trim() } : {});
// The studio rebuilds an older revision with today's code: no new model version
export const buildRevision = (name: string, revision: number) =>
  revisionCall(`${base(name)}/revisions/${revision}/build`, undefined);

export async function getText(path: string): Promise<string> {
  const r = await fetch(path);
  if (!r.ok) throw new Error(`${r.status}: ${await detail(r)}`);
  return r.text();
}

// queued: the edit is saved and the rebuild runs in the background (the database service): the
// sheets are read again once GET /api/projects/{key} says building false with a new built. Without
// it (the folder viewer) the build is already over when the answer comes
export interface AnswerResult { built: boolean; rebuilt: boolean; queued?: boolean }
export interface RefusedIssue { file: string; path: string; message: string }

// The check refused an answer (422): nothing changed. blockedBy: answered questions in its way
export class AnswerRefused extends Error {
  constructor(readonly issues: RefusedIssue[], readonly blockedBy: { id: string; text: string }[]) {
    super(issues.map((i) => i.message).join("; "));
  }
}

// One answer → answers.yaml and a rebuild (not for a text answer); null removes it
export async function saveAnswer(name: string, id: string, answer: Answer | null): Promise<AnswerResult> {
  const r = await fetch(`${base(name)}/answers`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id, answer }),
  });
  return answerResult(r);
}

// The studio reviews a client answer: taken into account (a rebuild) or sent back with a comment
export type ReviewOutcome = "resolve" | "return";

export async function reviewAnswer(name: string, id: string, outcome: ReviewOutcome, comment?: string): Promise<AnswerResult> {
  const r = await fetch(`${base(name)}/answers/review`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id, outcome, comment }),
  });
  return answerResult(r);
}

// What the setup wizard writes: everything or nothing, with one rebuild
export interface WizardBody {
  variant?: { mode: string; route: string; distribution: string; path: string; conduit: string | null; light_wiring: string; led_supply: string; plaster: string; rough_light: boolean; panel_labels: boolean; insulation_test: boolean; protection_test: boolean; loop_conduit: string; ceiling_height?: number };
  answers?: Record<string, Answer | null>;
  // The setup chat as the client saw it (widgets/SetupChat/transcript.ts): kept as the start of the chat history
  talk?: SetupLine[];
}

export async function saveWizard(name: string, body: WizardBody): Promise<AnswerResult> {
  const r = await fetch(`${base(name)}/wizard`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  return answerResult(r);
}

// The setup back to the project as drawn: no chosen variant, panel answers or manual routes;
// rebuilt false — there was nothing to reset
export async function resetSetup(name: string): Promise<AnswerResult> {
  return answerResult(await fetch(`${base(name)}/wizard/reset`, { method: "POST" }));
}

async function answerResult(r: Response): Promise<AnswerResult> {
  if (r.status === 422) {
    const found = (await r.json()).detail as string | { issues: RefusedIssue[]; blocked_by: { id: string; text: string }[] };
    if (typeof found === "string") throw new Error(`422: ${found}`);
    throw new AnswerRefused(found.issues, found.blocked_by);
  }
  if (!r.ok) throw new Error(`${r.status}: ${await detail(r)}`);
  return (await r.json()) as AnswerResult;
}

// Studio price page: works, own price and the market (pipeline.price_page)
export const getPrices = () => get<PricePage>("/api/prices");

// Studio price edits → the studio price list in the database; null removes the price. splice — the
// joint method of switch flush boxes, sent only when it changed (no items then — only it)
export async function savePrices(items: Record<string, number | null>, splice?: SpliceMethod): Promise<PricePage> {
  const body = { ...(Object.keys(items).length || !splice ? { items } : {}), ...(splice ? { splice } : {}) };
  const r = await fetch("/api/prices", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`${r.status}: ${await detail(r)}`);
  return (await r.json()) as PricePage;
}

// --- Installation by tasks (docs/service-api.md, "Просмотр: монтаж по задачам") ---------------
// Every write answers with the whole work state, as GET /work does: the page replaces its own.
// A broken rule is WorkError with the HTTP status and the server text (in Russian)

export class WorkError extends Error {
  constructor(readonly status: number, message: string) { super(message); }
}

async function workCall(path: string, init?: RequestInit): Promise<WorkState> {
  const r = await fetch(path, init);
  if (!r.ok) throw new WorkError(r.status, await detail(r));
  return (await r.json()) as WorkState;
}
const json = (method: string, body?: unknown): RequestInit => ({
  method, headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body),
});
const work = (key: string) => `${base(key)}/work`;
const id = encodeURIComponent;

export type WorkPlanAction = "propose" | "approve" | "close" | "discard";
export interface NewWorkLine { title: string; kind: "work" | "material"; unit?: string; qty: number; price?: number | null }
export interface NewWorkTask { title: string; description?: string; domain?: WorkDomain; photo?: WorkPhotoRule; lines?: NewWorkLine[] }
export interface WorkTaskEdit {
  title?: string; description?: string; position?: number; assignee_id?: string | null;
  materials_included?: boolean; photo?: WorkPhotoRule; after?: string[];
}

// The studio acting for the client sends how the client confirmed: {on_behalf, note?}; the client
// sends nothing (docs/service-api.md, "За заказчика")
export const behalfBody = (ob?: WorkOnBehalf | null) =>
  (ob ? { on_behalf: ob.channel, ...(ob.note.trim() ? { note: ob.note.trim() } : {}) } : {});

export const getWork = (key: string) => workCall(work(key));
export const createWorkPlan = (key: string) => workCall(`${work(key)}/plan`, json("POST"));
export const workPlanAction = (key: string, action: WorkPlanAction, onBehalf?: WorkOnBehalf | null) =>
  workCall(`${work(key)}/plan/${action}`, json("POST", onBehalf ? behalfBody(onBehalf) : undefined));
export const addWorkTask = (key: string, task: NewWorkTask) => workCall(`${work(key)}/tasks`, json("POST", task));
export const editWorkTask = (key: string, task: string, edit: WorkTaskEdit) => workCall(`${work(key)}/tasks/${id(task)}`, json("PATCH", edit));
export const deleteWorkTask = (key: string, task: string) => workCall(`${work(key)}/tasks/${id(task)}`, json("DELETE"));
export const setWorkStatus = (key: string, task: string, to: WorkStatus, comment?: string, onBehalf?: WorkOnBehalf | null) =>
  workCall(`${work(key)}/tasks/${id(task)}/status`, json("POST", { to, ...(comment ? { comment } : {}), ...behalfBody(onBehalf) }));
export const setWorkCheck = (key: string, task: string, index: number, checked: boolean) =>
  workCall(`${work(key)}/tasks/${id(task)}/checks`, json("PATCH", { index, checked }));
export const mergeWorkTask = (key: string, task: string, into: string) =>
  workCall(`${work(key)}/tasks/${id(task)}/merge`, json("POST", { into }));
export const moveWorkLines = (key: string, task: string, lineIds: string[], toTask: string) =>
  workCall(`${work(key)}/tasks/${id(task)}/lines/move`, json("POST", { line_ids: lineIds, to_task: toTask }));
export const editWorkLine = (key: string, task: string, line: string, edit: { fact_qty?: number | null; price?: number | null }) =>
  workCall(`${work(key)}/tasks/${id(task)}/lines/${id(line)}`, json("PATCH", edit));
export const addWorkLine = (key: string, task: string, line: NewWorkLine) => workCall(`${work(key)}/tasks/${id(task)}/lines`, json("POST", line));
export const addWorkComment = (key: string, task: string, text: string) => workCall(`${work(key)}/tasks/${id(task)}/comments`, json("POST", { text }));
export const addWorkPayment = (key: string, task: string, payment: { amount: number; paid_on: string; note?: string }) =>
  workCall(`${work(key)}/tasks/${id(task)}/payments`, json("POST", payment));
export const deleteWorkPayment = (key: string, payment: string) => workCall(`${work(key)}/payments/${id(payment)}`, json("DELETE"));
export const deleteWorkPhoto = (key: string, photo: string) => workCall(`${work(key)}/photos/${id(photo)}`, json("DELETE"));

// A photo or a PDF report: multipart, one file per request (the server takes one)
export function uploadWorkPhoto(key: string, task: string, file: File, caption = ""): Promise<WorkState> {
  const form = new FormData();
  form.append("file", file);
  if (caption) form.append("caption", caption);
  return workCall(`${work(key)}/tasks/${id(task)}/photos`, { method: "POST", body: form });
}

// --- Material purchase (docs/service-api.md, "Просмотр: закупка материалов") -------------------
// A write answers with its row; the page reads the whole state again (to buy and the status
// depend on the catalog and the other rows). A refusal is WorkError with the server text (Russian)

async function purchaseCall<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, init);
  if (!r.ok) throw new WorkError(r.status, await detail(r));
  return (await r.json()) as T;
}
const purchase = (key: string) => `${base(key)}/purchase`;

export interface PurchaseEdit {
  product?: Product | null;   // null: the product from the catalog again
  buyer?: PurchaseBuyer; reserve?: number | null; status?: PurchaseStatus;
  bought_qty?: number | null; bought_price?: number | null; note?: string;
}
export interface ExtraEdit extends PurchaseEdit { title?: string; unit?: string; qty?: number }

export const getPurchase = (key: string) => purchaseCall<PurchaseState>(purchase(key));
export const editPurchaseRow = (key: string, item: string, edit: PurchaseEdit) =>
  purchaseCall<PurchaseRow>(`${purchase(key)}/items/${id(item)}`, json("PATCH", edit));
export const purchaseToCatalog = (key: string, item: string) =>
  purchaseCall<PurchaseRow>(`${purchase(key)}/to-catalog`, json("POST", { key: item }));
export const addPurchaseExtra = (key: string, extra: ExtraEdit & { title: string; qty: number }) =>
  purchaseCall<PurchaseExtra>(`${purchase(key)}/extra`, json("POST", extra));
export const editPurchaseExtra = (key: string, extra: string, edit: ExtraEdit) =>
  purchaseCall<PurchaseExtra>(`${purchase(key)}/extra/${id(extra)}`, json("PATCH", edit));
export const deletePurchaseExtra = (key: string, extra: string) =>
  purchaseCall<{ deleted: boolean }>(`${purchase(key)}/extra/${id(extra)}`, json("DELETE"));
// The shop list: only the rows one side buys with buyer
export const purchaseFile = (key: string, kind: "xlsx" | "csv", buyer?: PurchaseBuyer | null) =>
  `${purchase(key)}.${kind}${buyer ? `?buyer=${buyer}` : ""}`;

// Studio product catalog: own products over the core studio's; null removes the own row
export const getCatalog = () => purchaseCall<CatalogPage>("/api/catalog");
export const saveCatalog = (items: Record<string, CatalogEntry | null>) =>
  purchaseCall<CatalogPage>("/api/catalog", json("POST", { items }));

// --- Product feedback (docs/service-api.md, POST /api/feedback) ---------------------------------
// About the service itself (a bug, an idea): multipart with the context as a JSON string and up to
// three screenshots. 401 — not signed in, 429 — too often (the server text, in Russian, is shown)

export class FeedbackError extends Error {
  constructor(readonly status: number, message: string) { super(message); }
}

export async function sendFeedback(body: FeedbackBody): Promise<{ id: string }> {
  const form = new FormData();
  form.append("kind", body.kind);
  form.append("text", body.text);
  form.append("context", JSON.stringify(body.context));
  if (body.project) form.append("project", body.project);
  for (const photo of body.photos ?? []) form.append("photos", photo);
  const r = await fetch("/api/feedback", { method: "POST", body: form });
  if (!r.ok) {
    const d: unknown = await detail(r);  // a 422 list is not a sentence: the status text instead
    throw new FeedbackError(r.status, typeof d === "string" && d ? d : r.statusText);
  }
  return (await r.json()) as { id: string };
}

// --- Team and access of a studio (docs/service-api.md, "Команда и доступ") -------------------
// Every change answers with the whole access payload, as GET does; an invite answers with its
// link and a code with its text. A refusal (403, 409, 422) throws the server text as is; a 403 with
// code plan_required (an invite from a free space, docs/my-renovation-launch.md, decision 8) — the
// free-plan words of the interface

async function accessCall<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`/api/studio${path}`, init);
  if (!r.ok) {
    let body: { detail?: unknown; code?: unknown } = {};
    try { body = (await r.json()) as typeof body; } catch { /* not JSON */ }
    if (r.status === 403 && body.code === "plan_required") throw new Error(i18n.t("access.planRequired"));
    const d = body.detail;
    throw new Error(typeof d === "string" && d ? d : `${r.status}: ${r.statusText}`);
  }
  return (await r.json()) as T;
}
const pid = (project: string) => `/projects/${encodeURIComponent(project)}`;

export const getStudioAccess = () => accessCall<StudioAccess>("/access");
export const inviteToStudio = (role: "designer" | "installer", email?: string) =>
  accessCall<{ url: string }>("/invites", json("POST", { role, ...(email ? { email } : {}) }));
export const setStudioRole = (user: string, role: "designer" | "installer") =>
  accessCall<StudioAccess>(`/members/${id(user)}`, json("PATCH", { role }));
export const removeStudioMember = (user: string) => accessCall<StudioAccess>(`/members/${id(user)}`, json("DELETE"));
export const inviteToProject = (project: string, role: ProjectGuestRole, accessDays: AccessDays, email?: string) =>
  accessCall<{ url: string }>(`${pid(project)}/invites`, json("POST", { role, access_days: accessDays, ...(email ? { email } : {}) }));
export const setGuestTerm = (project: string, user: string, accessDays: AccessDays) =>
  accessCall<StudioAccess>(`${pid(project)}/members/${id(user)}`, json("PATCH", { access_days: accessDays }));
export const removeGuest = (project: string, user: string) =>
  accessCall<StudioAccess>(`${pid(project)}/members/${id(user)}`, json("DELETE"));
export const createAccessCode = (project: string, label: string, role: AccessCodeRole, days: 7 | 30 | 90) =>
  accessCall<{ code: string }>(`${pid(project)}/codes`, json("POST", { label, role, days }));
export const revokeAccessCode = (project: string, code: string) =>
  accessCall<StudioAccess>(`${pid(project)}/codes/${id(code)}`, json("DELETE"));
export const revokeInvite = (invite: string) => accessCall<StudioAccess>(`/invites/${id(invite)}`, json("DELETE"));
