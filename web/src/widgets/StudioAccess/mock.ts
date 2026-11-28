// A studio access payload for tests and stories: the owner (you), a designer and an installer;
// a project with a client until a date, an outside installer whose term expired and two codes
// (an active one with its text, a revoked one); a project with nobody; four invites of each state
import type { StudioAccess } from "@/shared/types";

const day = (d: string) => `${d}T12:00:00+00:00`;

export const accessPage = (over: Partial<StudioAccess> = {}): StudioAccess => ({
  studio: { id: "s1", name: "Искра" },
  me: { id: "u1", role: "owner" },
  members: [
    { user: { id: "u1", name: "Иван", email: "ivan@example.com", phone: null }, role: "owner", since: day("2026-10-01") },
    { user: { id: "u2", name: "Олег", email: "oleg@example.com", phone: null }, role: "designer", since: day("2026-11-02") },
    { user: { id: "u3", name: "", email: null, phone: "+380501112233" }, role: "installer", since: day("2026-11-10") },
  ],
  invites: [
    { id: "i1", role: "installer", email: "new@example.com", project: null, access_days: null, created: day("2026-11-27"), expires: day("2026-12-04"), by: "Иван", state: "active" },
    { id: "i2", role: "client", email: null, project: { id: "p1", name: "Квартира на Подоле" }, access_days: 30, created: day("2026-11-20"), expires: day("2026-11-27"), by: "Олег", state: "accepted" },
    { id: "i3", role: "designer", email: null, project: null, access_days: null, created: day("2026-11-01"), expires: day("2026-11-08"), by: null, state: "revoked" },
    { id: "i4", role: "installer", email: null, project: { id: "p1", name: "Квартира на Подоле" }, access_days: 7, created: day("2026-10-01"), expires: day("2026-10-08"), by: "Иван", state: "expired" },
  ],
  projects: [
    {
      id: "p1", name: "Квартира на Подоле", slug: "podil",
      members: [
        { user: { id: "c1", name: "Мария", email: "maria@example.com", phone: null }, role: "client", since: day("2026-11-20"), expires: day("2026-12-12"), state: "active" },
        { user: { id: "m1", name: "Пётр", email: null, phone: "+380671234567" }, role: "installer", since: day("2026-10-01"), expires: day("2026-11-01"), state: "expired" },
      ],
      codes: [
        { id: "k1", label: "Прораб", role: "viewer", created: day("2026-11-25"), expires: day("2026-12-25"), state: "active", code: "K7Q2-M9XA" },
        { id: "k2", label: "Старый", role: "client_code", created: day("2026-09-01"), expires: day("2026-09-08"), state: "revoked", code: null },
      ],
    },
    { id: "p2", name: "Дача", slug: "dacha", members: [], codes: [] },
  ],
  ...over,
});
