// Opening a tab of the viewer: a sheet, or "Estimate", "Overview", "Tasks", which are not sheets

import { resetSelection, view } from "@/shared/store";
import type { Page } from "@/shared/types";

type Flag = (on: boolean) => void;

type Tabs = {
  source: string | null; setSource: (file: string | null) => void;
  setEstimate: Flag; setInfo: Flag; setWorkTab: Flag;
  page: Page | null;
  sheet: number | null; setSheet: (index: number) => void;
  drawingSheets: number[];
  estimateSheet: number | undefined;  // the page with the estimate: wiring, else plumbing
};

export function tabOpeners(a: Tabs) {
  const { source, setSource, setEstimate, setInfo, setWorkTab, page, sheet, setSheet, drawingSheets, estimateSheet } = a;
  // Another sheet: drop the hint and 3D right away, without waiting for the page to load
  const openSheet = (index: number): boolean => {
    setEstimate(false); setInfo(false); setWorkTab(false);
    if (source) { setSource(null); resetSelection(); setSheet(index); return true; }
    if (page && index === sheet) {  // the sheet is already open: leave 3D for the sheet
      if (view.get().show3d) view.set({ show3d: false, pinned: null, selected: null, neighbors: null, tip: null });
      return true;
    }
    const sameDrawing = sheet !== null && drawingSheets.includes(sheet) && drawingSheets.includes(index);
    resetSelection(sameDrawing);
    setSheet(index);
    return true;
  };
  // "Estimate" is not a sheet: it is the wiring page (which has the estimate key) without the
  // drawing; the plumbing estimate comes from the "Plumbing" page, which is part of the same
  // drawing and already loaded (drawn)
  const openEstimate = estimateSheet === undefined ? undefined : () => {
    openSheet(estimateSheet);
    setEstimate(true);
  };
  // "Overview" is not a sheet: a page from the manifest; the sheet under it stays loaded
  const openInfo = () => {
    setSource(null); setEstimate(false); setInfo(true); setWorkTab(false);
  };
  // "Tasks" is not a sheet either: the work plan from the API (useWork), the card in the side panel
  const openWork = () => {
    setSource(null); setEstimate(false); setInfo(false); setWorkTab(true);
  };
  return { openSheet, openEstimate, openInfo, openWork };
}
