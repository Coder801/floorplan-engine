// Whether the first visit of a client is open (pages/Sketch): the client side who may set the
// project up, an electrical sheet to show, and the questions not answered yet — here (talk.ts keeps
// the mark in the browser) or before (the answers are in the project). After "Reset settings" it
// opens for whoever pressed it, the studio too (talkReopened). "?sketch" in the address
// shows it to anyone, seen or not, as "?tour" does the tour: a preview that saves nothing
// (http://127.0.0.1:5173/?sketch#project). "loading" — the project is
// not read far enough to tell: its page must not flash before the sketch.

import { useCallback, useState } from "react";
import { serviceOn } from "@/shared/domains";
import type { ManifestPage, Project } from "@/shared/types";
import { answeredBefore, askedSteps, markTalkDone, talkDone, talkReopened } from "@/widgets/SetupChat/talk";
import { initialPicks, type Setup } from "@/widgets/Wizard/steps";

interface Args {
  current: string | null;
  project: Project | null;
  pages: ManifestPage[];
  setup: Setup | null;
  client: boolean;     // the client side: no right to review
  hold: boolean;       // something else is on screen: an older revision, an error, the studio settings, intake
  preview: boolean;    // "?sketch": whoever looks
  refreshing: boolean; // the project is being read again after a rebuild: the old questions are still here
  noSheets: boolean;   // the manifest is read and has no sheets to show
}

export type SketchState = "loading" | "open" | null;

export function sketchState({ current, project, pages, setup, client, hold, preview, refreshing, noSheets }: Args): SketchState {
  const again = !!project && !preview && talkReopened(project.id);
  if (!current || !project || hold || !(client || preview || again) || !project.artifact || !serviceOn(project.services, "electrical")) return null;
  if (!preview && !project.can?.choose_variant && !project.can?.answer) return null;
  if (!preview && talkDone(project.id)) return null;
  if (again && refreshing) return "loading";
  if (!pages.length) return noSheets ? null : "loading";
  if (!setup || !pages.some((pg) => pg.stage === "electrical")) return null;
  return askedSteps(setup, initialPicks(setup)).length > 0 && (preview || again || !answeredBefore(setup)) ? "open" : null;
}

const PARAM = "sketch";

export function useSketch(args: Omit<Args, "preview">) {
  const [, redraw] = useState(0);
  const [preview, setPreview] = useState(() => new URLSearchParams(window.location.search).has(PARAM));
  const id = args.project?.id;
  const finish = useCallback(() => {
    if (preview) {
      const url = new URL(window.location.href);
      url.searchParams.delete(PARAM);
      window.history.replaceState(window.history.state, "", url);
      setPreview(false);
    } else if (id) markTalkDone(id);
    redraw((n) => n + 1);
  }, [id, preview]);
  return { sketch: sketchState({ ...args, preview }), finish, preview, reopened: !preview && !!id && talkReopened(id) };
}
