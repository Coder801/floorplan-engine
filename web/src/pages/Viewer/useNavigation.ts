// The header menu of the viewer: sections (the first level), the tabs and views of the open
// section (the second level), the "Wiring | Links" switch of lighting and the sheet a tab opens on

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { isWallStage } from "@/shared/consts";
import { heldBack, placeAmongViews, sectionOf, sections, withComingSoon, type Section } from "@/shared/domains";
import { label } from "@/shared/i18n";
import { modeTabs, stageShown, type UiMode } from "@/shared/mode";
import { remember, remembered } from "@/shared/palette";
import { useView, view } from "@/shared/store";
import { ELECTRICAL_VIEW, sheetTabs, shownView as viewShown, tabOf, tabViews, viewSheet, type SheetTab, type TabView } from "@/shared/tabs";
import type { ManifestPage } from "@/shared/types";
import type { LightMode } from "@/widgets/SheetStage";

type Navigation = {
  pages: ManifestPage[];
  sheet: number | null;
  mode: UiMode;
  hasLow: boolean;
  // The open tab that is not a sheet: a source file, "Estimate", "Overview", "Tasks"
  source: string | null; estimate: boolean; info: boolean; workTab: boolean;
  openSheet: (index: number) => boolean;
  go: (change: () => void) => void;   // a switch under the curtain (shared/curtain.ts)
  onAllWalls: () => void;             // an elevations tab opens on "All walls"
};

// The second level: the sheets of the open domain, a tab with views — view by view
type SubItem = { key: string; label: string; current: boolean; onClick: () => void; view?: string; stage?: string; soon?: boolean };

export function useNavigation({ pages, sheet, mode, hasLow, source, estimate, info, workTab, openSheet, go: curtainGo, onAllWalls }: Navigation) {
  const { t } = useTranslation();
  // Continuations (elevations) are one tab with pages inside the drawing; electrical, lighting
  // and wiring are one tab, the view is picked with the switch on the right (SidePanel)
  // The simple mode drops the engineering sheets from the tabs (shared/mode.ts)
  const tabs = modeTabs(sheetTabs(pages), (i) => pages.find((pg) => pg.index === i)?.stage, mode);
  const electricalView = useView((s) => s.electricalView);
  const tab = source || estimate || info || workTab ? null : tabOf(tabs, sheet);
  const stageOf = (i: number) => pages.find((pg) => pg.index === i)?.stage ?? "";
  // The "Electrical" tab by system: lighting, sockets, low voltage (if the project has it) and wiring
  // with everything (shared/tabs.ts). Lighting is its lines or its links, remembered; the simple
  // mode has no lines on the point views, so its lighting is the links
  // Sections are the first menu level: a domain with its tabs, or a tab of its own (shared/domains.ts)
  const navSections = sections(tabs);
  const section = sectionOf(navSections, tab);
  const [lightMode, setLightMode] = useState<LightMode>(() => (remembered("light-mode") === "links" ? "links" : "wiring"));
  const links = lightMode === "links" || mode !== "engineering";
  const viewsOf = (tb: SheetTab): TabView[] =>
    tabViews(tb, stageOf, hasLow, links).map((v) => ({ ...v, label: label("views", v.key) }));
  // A view from the second menu level; from another tab of the section it is another drawing
  const pickView = (v: TabView) => {
    const go = () => {
      const ev = ELECTRICAL_VIEW[v.key];
      view.set({ ...(ev ? { electricalView: ev } : {}), selected: null, neighbors: null, pinned: null, tip: null });
      if (v.index !== sheet) openSheet(v.index);  // another view of the same sheet keeps 3D
    };
    if (tab?.views) go(); else curtainGo(go);
  };
  const shownView = viewShown(stageOf(sheet ?? -1), electricalView);
  // "Wiring | Links" over the drawing: only where lighting has both sheets
  const lightSwitch = tab?.views && shownView === "lighting" && mode === "engineering"
    && tab.pages.some((i) => stageOf(i) === "electrical") && tab.pages.some((i) => stageOf(i) === "lighting")
    ? {
        mode: (stageOf(sheet ?? -1) === "lighting" ? "links" : "wiring") as LightMode,
        onMode: (m: LightMode) => {
          setLightMode(m); remember("light-mode", m);
          const i = viewSheet(tab, stageOf, "lighting", m === "links");
          if (m === "wiring") view.set({ electricalView: "light" });
          if (i !== undefined) openSheet(i);
        },
      }
    : null;
  // A tab with views opens on the last chosen view (an older choice is a sheet topic, also a view key)
  const [lastView, setLastView] = useState(() => remembered("view") || "electrical");
  useEffect(() => {
    const ev = ELECTRICAL_VIEW[lastView];
    if (ev) view.set({ electricalView: ev });
  }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (tab?.views && shownView) { setLastView(shownView); remember("view", shownView); }
  }, [tab, shownView]);
  const tabTarget = (tb: (typeof tabs)[number]) =>
    (tb === tab && sheet !== null ? sheet : tb.views ? viewSheet(tb, stageOf, lastView, links) ?? tb.pages[0] : tb.pages[0]);
  const at = tab && sheet !== null ? tab.pages.indexOf(sheet) : -1;
  const tabLabel = (tb: SheetTab) => (tb.stage ? label("stage", tb.stage) : tb.name);
  // A tab of a section; an elevations tab opens on "All walls"
  const openTab = (tb: SheetTab) => {
    const onWall = isWallStage(tb.stage);
    const go = () => {
      if (!openSheet(tabTarget(tb))) return;
      if (onWall) onAllWalls();
    };
    if (tb === tab && !info && !estimate) go(); else curtainGo(go);
  };
  // A section opens where it was left (the open tab), else on its first tab
  const openSection = (s: Section) => openTab(s === section && tab ? tab : s.tabs[0]);
  // (floor heating stands among the views, before "Wiring": shared/domains.ts BEFORE_VIEW; until
  // its release it is greyed out and inert: COMING_SOON; the simple interface does not show it)
  const subItems = !section?.domain ? [] : placeAmongViews(withComingSoon(section.tabs.flatMap((tb): SubItem[] => (tb.views
    ? viewsOf(tb).map((v) => ({ key: `view:${v.key}`, view: v.key, label: v.label, current: tb === tab && shownView === v.key, onClick: () => pickView(v) }))
    : [{
        key: `tab:${tb.pages[0]}`, stage: tb.stage, current: tb === tab, onClick: () => openTab(tb),
        label: tb.stage === section.key ? t("app.domainSheet") : tabLabel(tb),
      }])), section.key, (stage) => ({ key: `soon:${stage}`, stage, soon: true, current: false, onClick: () => {}, label: label("stage", stage) }), mode === "engineering"));
  // The simple mode was switched on over a sheet it hides (wiring, panel), or a link opened a sheet
  // held back until the next release (an old build's floor heating): to the first tab it shows
  const hidden = !source && !estimate && !info && !workTab && sheet !== null
    && (!stageShown(mode, stageOf(sheet)) || heldBack(stageOf(sheet)));
  useEffect(() => {
    if (hidden && tabs[0]) openSheet(tabTarget(tabs[0]));
  }, [hidden]);

  return { tab, navSections, section, shownView, lightSwitch, at, tabLabel, openSection, subItems };
}
