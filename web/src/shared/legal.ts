// Site documents (docs/my-renovation-launch.md, «Личные данные»): the privacy policy and the terms
// of use live at their own paths, /privacy and /terms, not in the hash — the server serves the same
// page there, and main.tsx shows the document instead of the login and the viewer. Drafts until a
// lawyer reads them: the page says so at the top.

export const LEGAL_DOCS = ["privacy", "terms"] as const;
export type LegalDoc = (typeof LEGAL_DOCS)[number];

// The address of a document: the links of the consent, the login and the settings
export const legalHref = (doc: LegalDoc) => `/${doc}`;

// Which document the path opens: "/privacy", "/terms/" — the document; anything else — none
export function legalDoc(pathname: string): LegalDoc | null {
  const name = pathname.replace(/\/+$/, "").replace(/^\/+/, "");
  return (LEGAL_DOCS as readonly string[]).includes(name) ? (name as LegalDoc) : null;
}

// Sections of each document, in order (keys of legal.<doc>.sections in the dictionaries)
export const LEGAL_SECTIONS: Record<LegalDoc, readonly string[]> = {
  privacy: ["data", "why", "files", "design", "storage", "access", "delete", "contact"],
  terms: ["service", "free", "time", "drawing", "files", "changes"],
};
