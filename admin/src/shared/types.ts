// Answers of the admin API (service/db/admin.py): keep in step with the views there

export type State = "active" | "accepted" | "revoked" | "expired";
export type StudioKind = "studio" | "personal" | "unowned";
// Plan of a space (docs/free-plan.md): free — sheets with the mark, no DXF and Excel, no invites
export type Plan = "free" | "pro";
// "Мой ремонт" intake (docs/my-renovation-launch.md): null — not in the queue (a studio project)
export type IntakeStatus = "queued" | "in_progress" | "ready" | "needs_input";

export interface Me {
  auth: boolean;
  user: { id: string; name: string; email: string | null; phone: string | null; superuser: boolean } | null;
}

export interface UserBrief {
  id: string;
  name: string;
  email: string | null;
  phone: string | null;
  account_type: "client" | "pro" | null;
  superuser: boolean;
  active: boolean;
  last_login: string | null;
  created: string | null;
}

export interface StudioBrief {
  id: string;
  name: string;
  kind: StudioKind;
  business: string | null;
  city: string;
  phone: string;
  folder: string;
  plan?: Plan;  // an old server sends none
  created: string | null;
}

export interface ProjectBrief {
  id: string;
  name: string;
  slug: string | null;
  studio: { id: string; name: string };
  state: string;
  created: string | null;
  // Services switched on for the project (SERVICES keys); an old server may send none
  services?: string[];
  // Services switched off in code (db/services.off): the tick is greyed out; an old server sends none
  services_off?: string[];
  // "Мой ремонт" intake (db/intake_queue.card): the status, what the operator asked for, since when
  intake_status?: IntakeStatus | null;
  intake_reason?: string | null;
  intake_since?: string | null;
}

export interface Summary {
  studios: number; personal: number; users: number; projects: number; sessions: number;
  clients?: number;  // people on the client side (ClientRow); an old server sends none
  // The chat assistant's spend over the platform, $; an old server sends none
  assistant_today_usd?: number; assistant_month_usd?: number;
}

// The chat assistant's spend per month (service/db/assistant_limits.py): limit_usd — the sum set
// here, null — the default one
export interface AssistantSpend { limit_usd: number | null; default_usd: number; month_usd: number }
// Of a project: on — answers the client by itself; over — whose limit of the month is used up
export interface ProjectAssistant extends AssistantSpend { on: boolean; over: "studio" | "project" | null }

// A client (GET /api/admin/clients): a person on the client side and how they come to a project.
// personal — leads their own project in "Мой ремонт", studio — a client of a studio project,
// none — no project yet
export type ClientKind = "personal" | "studio" | "none";
export interface ClientRow {
  user: UserBrief;
  kind: ClientKind;
  project: ProjectBrief | null;
  studio: { id: string; name: string } | null;
}

export interface Member { user: UserBrief; role: string; since: string | null }
// A project member (client, outside installer) with the access term: expires — when it ends,
// null — no term. Studio employees have no term
export interface ProjectMember extends Member { expires: string | null }

export interface InviteRow {
  id: string;
  role: string;
  email: string | null;
  state: State;
  created: string | null;
  expires: string | null;  // of the link itself
  access_days: number | null;  // the member's term after accepting; null — no term or a studio invite
  accepted_by: UserBrief | null;
}

export interface StudioRow extends StudioBrief { members: number; projects: number }
export interface StudioDetail extends StudioBrief {
  members: Member[];
  projects: ProjectBrief[];
  invites: InviteRow[];
  // Read only: the studio price list (YAML as stored, text null — none) and its profile
  // (organization, stage, signatures — stamp data for the sheets; null — none); an old server sends
  // neither
  prices?: { text: string | null; updated: string | null };
  profile?: StudioProfile | null;
  assistant?: AssistantSpend;  // an old server sends none
}
export interface StudioProfile { organization?: unknown; stage?: unknown; signatures?: unknown }

export interface UserRow extends UserBrief { space: StudioBrief | null }
export interface UserDetail extends UserBrief {
  space: (StudioBrief & { role: string | null }) | null;
  projects: (ProjectBrief & { role: string; expires: string | null })[];  // expires — access term
  providers: string[];
  sessions: { id: string; agent: string; created: string | null; seen: string | null }[];
}

export interface ProjectRow extends ProjectBrief { members: number }
export interface CodeRow {
  id: string;
  label: string;
  role: string;  // viewer | client_code
  state: State;
  code?: string | null;  // "XXXX-XXXX" to copy, only while active; none for codes issued before 2026-11-23
  uses: number;
  created: string | null;
  expires: string | null;
  last_used: string | null;
}
export interface SupportRow { user: UserBrief; reason: string; state: State; expires: string | null }
export interface ProjectDetail extends ProjectBrief {
  members: ProjectMember[];
  codes: CodeRow[];
  invites: InviteRow[];
  support: SupportRow[];
  assistant?: ProjectAssistant;  // an old server sends none
}

export interface EventRow {
  id: string;
  action: string;
  at: string | null;
  user: UserBrief | null;
  subject: UserBrief | null;
  studio: { id: string; name: string } | null;
  project: string | null;
  payload: Record<string, unknown>;
}

// Product feedback from the viewer ("Оставить отзыв"): about the service,
// not about a work task. GET /api/admin/feedback, PATCH /api/admin/feedback/{id}
export type FeedbackKind = "bug" | "idea" | "other";
export type FeedbackStatus = "new" | "seen" | "done";
export interface FeedbackItem {
  id: string;
  created_at: string | null;
  kind: FeedbackKind;
  text: string;
  status: FeedbackStatus;
  admin_note: string | null;
  // What the page attached: sheet, path, version, viewport, user_agent (web: FeedbackContext)
  context: Record<string, unknown> | null;
  author: { email?: string | null; name?: string | null; code_label?: string | null } | null;
  project: { key: string; name: string } | null;
  photos: string[];  // addresses of the screenshots
}
export interface FeedbackPage {
  items: FeedbackItem[];
  total: number;  // under the filter
  counts: Record<FeedbackStatus, number>;  // by status, over all feedback
}

// The "Мой ремонт" queue (GET /api/admin/intake, db/intake_queue.queue): queued, in progress and
// waiting for data, the oldest first; late — waits in this status for more than a day
export interface IntakeRow {
  id: string;
  name: string;
  slug: string | null;
  intake_status: IntakeStatus;
  intake_reason: string | null;
  intake_since: string | null;
  created: string | null;
  owner: { id: string; email: string | null; phone: string | null; lang: string } | null;
  contact_email?: string | null;  // uploaded without an account (/upload): no owner, letters go here
  files: { name: string; kind: string }[];
  file_count: number;
  waiting_seconds: number;
  late: boolean;
  pull: string;  // "uv run floorplan-engine project pull <slug>" to copy
}

// The project's chat in full (GET /api/admin/projects/{id}/chat, service/db/admin/chat.py):
// hidden — the client's talk with the assistant, the studio does not see it
export type ChatKind = "message" | "offer" | "forwarded" | "request";
export interface ChatMessage {
  id: string;
  author: "user" | "analyzer" | "system";
  label: string;
  role: string;
  text: string;
  created: string;
  hidden: boolean;
  kind: ChatKind;
  status?: string | null;  // offer: sent | dismissed | null; request: proposed | confirmed …
  offer?: string;          // offer: the question the assistant offered to send
}
export interface ChatThread { id: string; audience: string | null; state: string; created: string; messages: ChatMessage[] }
