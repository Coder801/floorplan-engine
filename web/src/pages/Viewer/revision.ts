// The revision open in the viewer (shared/revisions.ts, the database viewer only): an older one
// is read only — nothing that writes is shown. art is the build on screen: artifact, dxf and files
// of the revision, else of the project. The menu picks one into the address, the studio fixes the
// current state as a revision or builds an older one without a build.

import { base, buildRevision, enc, fixRevision, getRevisions, withRevision } from "@/shared/api";
import { openedRevision, withRevisionParam } from "@/shared/revisions";
import type { Project, RevisionList } from "@/shared/types";

type Revisions = {
  revisions: RevisionList | null;
  setRevisions: (list: RevisionList | null) => void;
  revisionParam: number | null;
  setRevisionParam: (n: number | null) => void;
  project: Project | null;
  rebuilt: () => void;   // the project was rebuilt: the sheets are read again
};

export function revisionOf(current: string | null, a: Revisions) {
  const { revisions, setRevisions, revisionParam, setRevisionParam, project, rebuilt } = a;
  const revision = openedRevision(revisions, revisionParam);
  const readOnly = revision !== null;
  const revisionOpen = revision === null ? null : revisions?.revisions.find((r) => r.number === revision) ?? null;
  const art = revisionOpen ?? project;
  const outUrl = (f: string) => withRevision(`${base(current ?? "")}/out/${enc(f)}`, revision);
  // A revision from the menu goes into the address (a link opens the same one); null — the current state
  const pickRevision = (n: number | null) => {
    if (n === revisionParam) return;
    window.history.pushState(window.history.state, "", withRevisionParam(location.href, n));
    setRevisionParam(n);
  };
  const fixCurrent = async (labelText: string) => {
    if (!current) return;
    await fixRevision(current, labelText);
    setRevisions(await getRevisions(current));
  };
  const rebuildRevision = async () => {
    if (!current || revision === null) return;
    await buildRevision(current, revision);
    rebuilt();
  };
  return { revision, readOnly, revisionOpen, art, outUrl, pickRevision, fixCurrent, rebuildRevision };
}
