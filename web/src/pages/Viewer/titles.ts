// What the open screen of the viewer is called: in the browser tab title and in "Leave feedback"
// (the open project and tab go with the message by themselves)

import type { TFunction } from "i18next";
import type { WallPage } from "@/engine/sheet/walls";
import { label } from "@/shared/i18n";
import type { SheetTab } from "@/shared/tabs";
import type { Project } from "@/shared/types";
import { sheetOf } from "@/widgets/Feedback/feedback";

// The open tab that is not a sheet: a source file, "Estimate", "Overview", "Tasks"
type Open = { source: string | null; info: boolean; estimate: boolean; workTab: boolean };

// The title of the open tab: a source file, "Overview", "Estimate", "Tasks", else the sheet's
export const tabTitle = (t: TFunction, o: Open, sheet: string | null) =>
  o.source ?? (o.info ? t("overview.tab") : o.estimate ? t("estimate.tab") : o.workTab ? t("work.tab") : sheet);

// What goes with a feedback message: the project, the sheet (by name) and its title on screen
export function feedbackOf(t: TFunction, current: string | null, project: Project | null, o: Open,
                           sheetName: string | null, wall: WallPage | null, tab: SheetTab | null) {
  const feedbackProject = current && project ? { key: project.id || current, title: project.title || project.name } : null;
  const feedbackSheet = feedbackProject
    ? sheetOf({ info: o.info, estimate: o.estimate, work: o.workTab, source: o.source, sheet: sheetName, wall: wall?.key ?? null })
    : null;
  const feedbackSheetTitle = !feedbackProject ? null
    : tabTitle(t, o, tab ? [tab.stage ? label("stage", tab.stage) : tab.name, wall?.title].filter(Boolean).join(" · ") : null);
  return { feedbackProject, feedbackSheet, feedbackSheetTitle };
}
