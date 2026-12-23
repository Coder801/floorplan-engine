// The drawing area of the viewer picked by the open tab: a source file, "Tasks", "Overview",
// "Estimate", the panel, a wall elevation or a sheet; with data on screen it goes in a Boundary
// keyed by the data, so a new build or another sheet starts it afresh

import type { ReactNode } from "react";
import type { TFunction } from "i18next";
import type { Drawing } from "@/engine/sheet/drawing";
import type { WallPage } from "@/engine/sheet/walls";
import { downloadSheetPng } from "@/engine/sheet/paint";
import { base, withRevision } from "@/shared/api";
import { stickersPdf, type PanelMode } from "@/shared/consts";
import { serviceOverview } from "@/shared/domains";
import type { Answer } from "@/shared/questions";
import type { Overview, Page, Project, Revision, Scene, Variants, WorkStatus, WorkTask } from "@/shared/types";
import { Boundary } from "@/ui/Boundary";
import { EmptyState } from "@/ui/EmptyState";
import { ErrorState } from "@/ui/ErrorState";
import { DownloadMenu } from "@/widgets/DownloadMenu";
import { ElevationStage } from "@/widgets/ElevationStage";
import { EstimateStage, type EstimateItem } from "@/widgets/EstimateStage";
import { OverviewStage } from "@/widgets/OverviewStage";
import { PanelStage } from "@/widgets/PanelStage";
import { SheetStage, type LightMode } from "@/widgets/SheetStage";
import { SourceView } from "@/widgets/SourceView";
import type { SetupProgress } from "@/widgets/Wizard/steps";
import { PurchaseStage } from "@/widgets/PurchaseStage";
import type { PurchaseControl } from "@/widgets/PurchaseStage/usePurchase";
import { WorkStage, type WorkView } from "@/widgets/WorkStage";
import type { WorkControl } from "@/widgets/WorkStage/useWork";

export interface StageArgs {
  t: TFunction;
  current: string | null;
  error: string | null;
  project: Project | null;
  // the revision open (revision.ts): read only when older; art — the build on screen
  revision: number | null; readOnly: boolean; revisionOpen: Revision | null; art: Project | Revision | null;
  outUrl: (file: string) => string;
  canNote: boolean;
  // the open tab
  source: string | null; workTab: boolean; info: boolean; estimate: boolean;
  page: Page | null;
  drawn: Page[];
  loaded: number | null;
  shown: number;
  overview: Overview | null;
  variants: Variants | null;
  comparing: boolean;  // the comparison of the variants is still being read (useProjectData)
  electricalOn: boolean;
  openQs: number;
  refreshing: boolean;
  choosing: boolean;
  answering: boolean;
  setup: SetupProgress | null;
  work: WorkControl;
  shownTask: WorkTask | null;
  // "Tasks | Purchase" in the tasks tab
  workView: WorkView; setWorkView: (view: WorkView) => void; purchase: PurchaseControl;
  panelMode: PanelMode;
  wall: WallPage | null;
  wallPage: Page | null;
  elevSheets: number[];
  scene: Scene | null;
  drawing: Drawing | null;
  lightSwitch: { mode: LightMode; onMode: (mode: LightMode) => void } | null;
  download: ReactNode;
  onSourceBack: () => void;
  openTask: (id: string, to?: WorkStatus) => void;
  openEstimate: (() => void) | undefined;
  onDrawer: (tab: "questions" | "sources") => void;
  openWizard: () => void;
  openReset: (() => void) | undefined;  // none: no right to reset the setup
  setPanelMode: (mode: PanelMode) => void;
  answerQuestion: (id: string, answer: Answer | null) => Promise<unknown>;
  toWall: ((key: string) => void) | undefined;
  onAsk: ((key: string) => void) | undefined;  // "Ask the assistant" in the pinned hint; none — not the client's chat with the assistant
}

// main — the area, inStage — it shows the download menu itself
export function mainStage(a: StageArgs): { main: ReactNode; inStage: boolean } {
  const {
    t, current, error, project, revision, readOnly, revisionOpen, art, outUrl, canNote, source, workTab, info, estimate, page, drawn, loaded, shown, overview, variants, comparing,
    electricalOn, openQs, refreshing, choosing, answering, setup, work, shownTask, panelMode, wall, wallPage,
    elevSheets, scene, drawing, lightSwitch, download, openTask, openEstimate, onDrawer, openWizard, openReset,
    setPanelMode, answerQuestion, toWall, workView, setWorkView, purchase, onAsk,
  } = a;
  let downloadInStage = false;
  let main: ReactNode;
  if (!current) main = <EmptyState>{t("app.chooseProject")}</EmptyState>;
  else if (error) main = <ErrorState>{error}</ErrorState>;
  else if (source && project) main = <SourceView project={project} file={source} onBack={a.onSourceBack} />;
  else if (workTab && project) {
    const order = [...(work.state?.tasks ?? [])].sort((x, y) => x.position - y.position).map((tk) => tk.id);
    main = <WorkStage state={work.state} error={work.error} busy={work.busy} run={work.run} open={shownTask?.id ?? null} onOpen={openTask}
                      view={workView} onView={setWorkView}
                      purchase={<PurchaseStage projectKey={current ?? project.id} control={purchase} taskOrder={order} />} />;
  }
  else if (project && !art?.artifact) {
    main = <EmptyState>{revision !== null ? t("revisions.noBuild", { name: revisionOpen?.name ?? `v${revision}` }) : t("app.noArtifact")}</EmptyState>;
  }
  else if (info && project) {
    main = <OverviewStage overview={overview && serviceOverview(overview, project.services)}
                          variants={electricalOn ? variants : null} comparing={comparing} project={project} openQuestions={openQs}
                          canChoose={!readOnly && (project.can?.choose_variant ?? true)} refreshing={refreshing || choosing}
                          onEstimate={openEstimate} onDrawer={onDrawer}
                          onWizard={setup?.total && !readOnly ? () => openWizard() : undefined} setup={setup ?? undefined}
                          onReset={openReset} />;
  }
  else if (estimate && page && project) {
    const xlsx = (f: string) => (art?.files.includes(f) ? outUrl(f) : null);
    const items: EstimateItem[] = [];
    const wiring = [page, ...drawn].find((p) => p.stage === "wiring" && p.estimate);
    const water = [page, ...drawn].find((p) => p.stage === "plumbing" && p.estimate);
    if (wiring?.estimate) items.push({ table: wiring.estimate, xlsx: xlsx("estimate.xlsx"), report: electricalOn ? current : null, revision, kind: "electrical" });
    if (water?.estimate) items.push({ table: water.estimate, xlsx: withRevision(`${base(current)}/result.xlsx?stage=plumbing`, revision), kind: "plumbing" });
    main = items.length ? <EstimateStage items={items} /> : <EmptyState>{t("estimate.none")}</EmptyState>;
  }
  else if (page && project && page.panel) {
    const built = (f: string) => (art?.files.includes(f) ? outUrl(f) : null);
    main = <PanelStage page={page} panel={page.panel} language={overview?.language}
                       stickersPdf={(colored, short) => built(stickersPdf(colored, short))}
                       mode={panelMode} onMode={setPanelMode} reserve={overview?.panel?.reserve}
                       reserveEditable={!readOnly && project.can?.answer === true && !!project.report?.questions.some((q) => q.id === "panel_reserve")}
                       busy={answering || refreshing}
                       onReserve={async (groups) => { await answerQuestion("panel_reserve", groups); }} />;
  } else if (page && project && !page.items?.length) {
    main = <ErrorState>{t("app.nothingToDraw", { name: page.name })}</ErrorState>;
  } else if (page && project && wall?.data && elevSheets.includes(loaded ?? -1)) {
    main = <ElevationStage elevation={wall.data} withMap={!!scene} download={download} page={page} canNote={canNote} onAsk={onAsk} />;
    downloadInStage = true;
  } else if (page && project && drawing) {
    main = <SheetStage lightMode={lightSwitch} page={wallPage ?? page} drawing={drawing} language={overview?.language}
                       download={download} onWall={toWall} canNote={canNote} onAsk={onAsk} />;
    downloadInStage = true;
  }
  if (page && project && main) main = <Boundary key={`${current}/${drawn.length > 1 ? "drawing" : loaded}/${shown}`}>{main}</Boundary>;
  return { main, inStage: downloadInStage };
}

// Download: sheet PNG (the whole sheet, at most A3 150 dpi), the project DXF, the DXF per room (rooms.zip) and the estimate for
// print (electrical service only, widgets/ReportDialog). A drawing with
// options puts it in their first row, any other screen gets a row of its own
// (an older revision without a build has nothing to download)
export function downloadMenu(a: {
  project: Project | null; current: string | null; estimate: boolean; info: boolean; workTab: boolean;
  revision: number | null; art: Project | Revision | null; outUrl: (file: string) => string;
  page: Page | null; source: string | null; loading: boolean; electricalOn: boolean;
}): ReactNode {
  const { project, current, estimate, info, workTab, revision, art, outUrl, page, source, loading, electricalOn } = a;
  return project && current && !estimate && !info && !workTab && (revision === null || !!art?.artifact) && (
    <DownloadMenu
      onPng={page && !source && !loading ? () => downloadSheetPng(page, `${project.name}-${page.name}.png`) : null}
      dxf={art?.dxf ? { href: outUrl(art.dxf), name: art.dxf } : null}
      rooms={art?.files.includes("rooms.zip") ? { href: outUrl("rooms.zip"), name: `${project.name}-rooms.zip` } : null}
      report={electricalOn ? (art?.artifact ? current : null) : undefined} revision={revision} />
  );
}
