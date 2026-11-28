// The address of the viewer: #<project> — a project; #@studio[/<section>] — the studio settings
// (project names never start with @); the old #@prices — its price list

import { useEffect, useRef, useState } from "react";
import { STUDIO_SECTIONS, type StudioSection } from "@/pages/Studio";
import { revisionFromUrl, withRevisionParam } from "@/shared/revisions";

const hashValue = () => decodeURIComponent(location.hash.slice(1));
const fromHash = () => (hashValue().startsWith("@") ? null : hashValue() || null);
function studioFromHash(): StudioSection | null {
  const v = hashValue();
  if (v === "@prices") return "prices";
  if (v !== "@studio" && !v.startsWith("@studio/")) return null;
  const s = v.slice("@studio/".length) as StudioSection;
  return STUDIO_SECTIONS.includes(s) ? s : "profile";
}
export const studioHash = (s: StudioSection) => (s === "profile" ? "@studio" : `@studio/${s}`);

// The open project, the open studio settings section and where the settings were opened from;
// the revision from the address (?revision=N, shared/revisions.ts, the database viewer only)
export function useRoute() {
  const [current, setCurrent] = useState<string | null>(fromHash);
  const [studio, setStudio] = useState(studioFromHash);  // the open studio settings section
  const outside = useRef(studioFromHash() ? "" : location.hash.slice(1));  // where the settings were opened from
  const [revisionParam, setRevisionParam] = useState(() => revisionFromUrl(location.search));
  const currentRef = useRef(current);
  currentRef.current = current;

  useEffect(() => {
    const onHash = () => {
      // Another project: the revision of the previous one does not apply
      if (fromHash() !== currentRef.current && revisionFromUrl(location.search) !== null) {
        window.history.replaceState(window.history.state, "", withRevisionParam(location.href, null));
        setRevisionParam(null);
      }
      setCurrent(fromHash());
      setStudio(studioFromHash());
      if (!studioFromHash()) outside.current = location.hash.slice(1);
    };
    // Back and forward between revisions (pickRevision pushes the address)
    const onPop = () => setRevisionParam(revisionFromUrl(location.search));
    window.addEventListener("hashchange", onHash);
    window.addEventListener("popstate", onPop);
    return () => { window.removeEventListener("hashchange", onHash); window.removeEventListener("popstate", onPop); };
  }, []);

  return { current, studio, outside, revisionParam, setRevisionParam };
}
