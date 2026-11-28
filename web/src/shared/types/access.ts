// --- Team and access of a studio (GET /api/studio/access, docs/service-api.md) ---------------
// Times are ISO strings. A project member's expires is null for an open-ended term

export type StudioRole = "owner" | "designer" | "installer";
export type ProjectGuestRole = "client" | "installer";
export type AccessCodeRole = "viewer" | "client_code";
export type InviteState = "active" | "accepted" | "revoked" | "expired";
export type AccessDays = 7 | 30 | 90 | null;   // null — open-ended

export interface AccessUser { id: string; name: string; email: string | null; phone: string | null }
export interface StudioMember { user: AccessUser; role: StudioRole; since: string }
export interface StudioInvite {
  id: string;
  role: StudioRole | ProjectGuestRole;
  email: string | null;
  project: { id: string; name: string } | null;   // null — an invite to the studio
  access_days: number | null;                     // the term after accepting; null — open-ended
  created: string;
  expires: string;                                // the link itself
  by: string | null;
  state: InviteState;
}
export interface ProjectGuest { user: AccessUser; role: ProjectGuestRole; since: string; expires: string | null; state: "active" | "expired" }
export interface ProjectCode {
  id: string; label: string; role: AccessCodeRole; created: string; expires: string;
  state: "active" | "revoked" | "expired";
  code: string | null;                            // the code text while active
}
export interface AccessProject { id: string; name: string; slug: string; members: ProjectGuest[]; codes: ProjectCode[] }
export interface StudioAccess {
  studio: { id: string; name: string };
  me: { id: string; role: StudioRole };
  members: StudioMember[];
  invites: StudioInvite[];
  projects: AccessProject[];
}
