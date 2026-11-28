// --- Revisions of a project (GET /api/projects/{key}/revisions, docs/service-api.md, «Просмотр:
// редакции»): named points the studio fixes; the database viewer only (the folder one answers 404)

export interface Revision {
  number: number;
  name: string;                  // "v2"
  label: string | null;          // in the project language, written by the server: not translated
  created_at: string;
  author: { kind: "system" | "user" | "operator"; name: string };
  version: number;               // model version
  current: boolean;              // it is the latest model version: nothing changed since
  built: boolean;                // it has a build with sheets
  built_at: string | null;
  artifact: boolean;             // as Project.artifact, dxf and files, but of that build
  dxf: string | null;
  files: string[];
}

export interface RevisionList {
  revisions: Revision[];         // v1 first
  latest_version: number | null;
  fixed: boolean;                // the latest model version is a revision already
  can_fix: boolean;              // the caller has the right review
}
