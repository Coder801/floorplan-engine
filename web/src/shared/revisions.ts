// Revisions of a project in the viewer (decision 2026-11-28, docs/service-api.md, «Просмотр:
// редакции»): the list v1, v2… the studio fixes, and which one the page shows. The chosen revision
// lives in the address (?revision=N), so a link opens the same one; no parameter — the current
// state, as before. An older revision is read only: the sheets, the estimate and the files of its
// build, and nothing that writes (answers, the variant, notes, threads, the wizard, tasks).
// The folder viewer has no revisions (GET /revisions is 404): the parameter is ignored there.

import type { Revision, RevisionList } from "./types";

export const REVISION_PARAM = "revision";

// ?revision=N from the address: a positive whole number, anything else — none
export function revisionFromUrl(search: string): number | null {
  const v = new URLSearchParams(search).get(REVISION_PARAM);
  if (!v || !/^\d+$/.test(v)) return null;
  const n = Number(v);
  return n > 0 ? n : null;
}

// The same address with ?revision=N set, or removed (null); the hash (the project) stays
export function withRevisionParam(href: string, revision: number | null): string {
  const url = new URL(href);
  if (revision === null) url.searchParams.delete(REVISION_PARAM);
  else url.searchParams.set(REVISION_PARAM, String(revision));
  return url.toString();
}

// The revision the page reads with ?revision=N: the one from the address, unless it is the current
// state anyway (current: nothing changed since it was fixed — then it is the live page, with its
// writes). No list (the folder viewer, the list failed) — none. A number the list does not know
// stays: the server answers 404 and the band offers the current state
export function openedRevision(list: RevisionList | null, param: number | null): number | null {
  if (!list || param === null) return null;
  return list.revisions.find((r) => r.number === param)?.current ? null : param;
}

// The menu, newest first
export const newestFirst = (list: RevisionList): Revision[] => [...list.revisions].reverse();

// The revision the current state is (fixed: the latest model version is a revision), else null
export const currentRevision = (list: RevisionList): Revision | null =>
  (list.fixed ? list.revisions.find((r) => r.current) ?? null : null);

// The list is worth showing: something to choose from, or the studio can fix the current state
export const revisionsShown = (list: RevisionList | null): list is RevisionList =>
  !!list && (list.revisions.length > (list.fixed ? 1 : 0) || (list.can_fix && !list.fixed));
