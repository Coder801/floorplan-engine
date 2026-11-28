// Viewer of built projects: the project from the address (#name), .epd sheets, side panel.
// Data comes from the viewer API (service/viewer.py); the only write is wiring edits.

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { buildDrawing, DRAWING_STAGES } from "@/engine/sheet/drawing";
import { downloadSheetPng } from "@/engine/sheet/paint";
import { wallPages, wallSheet } from "@/engine/sheet/walls";
import { STUDIO_SECTIONS, Studio, type StudioSection } from "@/pages/Studio";
import { Welcome } from "@/pages/Welcome";
import {
  base, buildRevision, enc, fixRevision, getManifest, getPage, getProject, getRevisions, isProject, listProjects, reviewAnswer, saveAnswer, saveWizard,
  withRevision, type ReviewOutcome, type WizardBody,
} from "@/shared/api";
import { CEILING_TABS, isWallStage, NARROW_PX, SIDE_TABS, stickersPdf, type DrawerTab, type PanelMode, type SideTab, type Theme } from "@/shared/consts";
import { cx } from "@/shared/cx";
import {
  heldBack, placeAmongViews, sectionOf, sections, serviceOn, serviceOverview, servicePages, wallLayersOf, wallLayersOn, withComingSoon, type Section,
} from "@/shared/domains";
import { label, pageTitle } from "@/shared/i18n";
import { modeDrawerTabs, modeTabs, rememberMode, savedMode, stageShown, type UiMode } from "@/shared/mode";
import { applyTheme, remember, remembered, savedTheme } from "@/shared/palette";
import { hideSplash, SPLASH_OUT_MS } from "@/shared/splash";
import { useUnderline } from "@/shared/underline";
import { resetSelection, useView, view } from "@/shared/store";
import ui from "@/shared/styles/ui.module.scss";
import { ELECTRICAL_VIEW, sheetTabs, shownView as viewShown, tabOf, tabViews, viewSheet, type SheetTab, type TabView } from "@/shared/tabs";
import type { ManifestPage, Overview, Page, Project, ProjectSummary, RevisionList, Scene, Variants, WorkStatus } from "@/shared/types";
import { anchorTitle, wallOf, type Note } from "@/shared/notes";
import { RESERVE_KEY, type Answer, type QuestionsMemory } from "@/shared/questions";
import { RELEASES } from "@/shared/changelog";
import { watchRebuild } from "@/shared/rebuild";
import { openedRevision, revisionFromUrl, revisionsShown, withRevisionParam } from "@/shared/revisions";
import { BRAND, STAGE, watchBuild } from "@/shared/version";
import { Boundary } from "@/ui/Boundary";
import { Button } from "@/ui/Button";
import { ButtonGroup, GroupButton } from "@/ui/ButtonGroup";
import { EmptyState } from "@/ui/EmptyState";
import { ErrorState } from "@/ui/ErrorState";
import { IconButton } from "@/ui/IconButton";
import { Logo } from "@/ui/Logo";
import { MarkLoader } from "@/ui/MarkLoader";
import { SegmentedControl } from "@/ui/SegmentedControl";
import { Text } from "@/ui/Text";
import { AlphaNotice } from "@/widgets/AlphaNotice";
import { noticeSeen } from "@/widgets/AlphaNotice/seen";
import { DownloadMenu } from "@/widgets/DownloadMenu";
import { Drawer } from "@/widgets/Drawer";
import { ElevationStage } from "@/widgets/ElevationStage";
import { NoteComposer } from "@/widgets/NoteComposer";
import { Notes } from "@/widgets/Notes";
import { useNotes } from "@/widgets/Notes/useNotes";
import { RedrawBanner } from "@/widgets/RedrawBanner";
import { Changelog } from "@/widgets/Changelog";
import { Feedback } from "@/widgets/Feedback";
import { sheetOf } from "@/widgets/Feedback/feedback";
import { EstimateStage, type EstimateItem } from "@/widgets/EstimateStage";
import { OverviewStage, OverviewSummary } from "@/widgets/OverviewStage";
import { RebuildModal } from "@/widgets/RebuildModal";
import { RevisionBanner } from "@/widgets/RevisionBanner";
import { RevisionMenu } from "@/widgets/RevisionMenu";
import { activeSummary, breakersOf, parseKey } from "@/widgets/VariantInfo/variants";
import { PanelStage } from "@/widgets/PanelStage";
import { ProjectsMenu } from "@/widgets/ProjectsMenu";
import { type Account, Settings } from "@/widgets/Settings";
import { SheetStage, type LightMode } from "@/widgets/SheetStage";
import { SidePanel } from "@/widgets/SidePanel";
import { SourceView } from "@/widgets/SourceView";
import { Tour } from "@/widgets/Tour";
import { markTourSeen, tourForced, tourSeen, withoutTourParam } from "@/widgets/Tour/seen";
import { WallMap } from "@/widgets/WallMap";
import { WallGrid } from "@/widgets/WallGrid";
import { useCurtain } from "@/shared/curtain";
import { WallPager } from "@/widgets/WallPager";
import { Wizard } from "@/widgets/Wizard";
import { setupOf, setupProgress, type StepId } from "@/widgets/Wizard/steps";
import { WorkCard } from "@/widgets/WorkCard";
import { WorkStage } from "@/widgets/WorkStage";
import { useWork } from "@/widgets/WorkStage/useWork";
import { WorkSummary } from "@/widgets/WorkSummary";
import css from "./Viewer.module.scss";

// #<project> — a project; #@studio[/<section>] — the studio settings (project names never start
// with @); the old #@prices — its price list
const hashValue = () => decodeURIComponent(location.hash.slice(1));
const fromHash = () => (hashValue().startsWith("@") ? null : hashValue() || null);
function studioFromHash(): StudioSection | null {
  const v = hashValue();
  if (v === "@prices") return "prices";
  if (v !== "@studio" && !v.startsWith("@studio/")) return null;
  const s = v.slice("@studio/".length) as StudioSection;
  return STUDIO_SECTIONS.includes(s) ? s : "profile";
}
const studioHash = (s: StudioSection) => (s === "profile" ? "@studio" : `@studio/${s}`);

// Unresolved questions: without an answer, or with a text answer not handled yet
const UNRESOLVED = new Set(["open", "text"]);
export const unresolved = (p: Project | null) =>
  (p?.report ? p.report.questions.filter((q) => UNRESOLVED.has(q.state)).length : 0);

// account is who is logged in (Gate, for settings); null if login is off
const QUESTION_AROUND = 0.4;  // a question's object is seen in its room, not alone at the largest zoom

// A project page, loaded once into the cache; a failed load leaves it so it can be tried again.
// revision: an older revision the sheets are read of (?revision=N); the cache is per revision
function cachedPage(cache: { current: Map<number, Promise<Page>> }, project: string, index: number, revision: number | null = null): Promise<Page> {
  let p = cache.current.get(index);
  if (!p) {
    p = getPage(project, index, revision);
    cache.current.set(index, p);
    p.catch(() => cache.current.delete(index));
  }
  return p;
}

export function Viewer({ account = null }: { account?: Account | null }) {
  const { t, i18n } = useTranslation();
  const [list, setList] = useState<ProjectSummary[]>([]);
  const [current, setCurrent] = useState<string | null>(fromHash);
  const [studio, setStudio] = useState(studioFromHash);  // the open studio settings section
  const outside = useRef(studioFromHash() ? "" : location.hash.slice(1));  // where the settings were opened from
  const [project, setProject] = useState<Project | null>(null);
  const [pages, setPages] = useState<ManifestPage[]>([]);  // sheets of the switched-on services (shared/domains.ts)
  const [sceneSheet, setSceneSheet] = useState<number | undefined>();  // the wiring page: the 3D scene, whatever the services
  const [sheet, setSheet] = useState<number | null>(null);
  const [page, setPage] = useState<Page | null>(null);
  const [loaded, setLoaded] = useState<number | null>(null);  // the sheet whose page is currently in page
  const [drawn, setDrawn] = useState<Page[]>([]);  // sheets of the drawing page belongs to
  const [elevs, setElevs] = useState<{ index: number; page: Page }[]>([]);  // elevation sheets
  const [scene, setScene] = useState<Scene | null>(null);  // 3D scene, for the elevation mini map
  const [wallKey, setWallKey] = useState<string | null>(null);  // the open elevation
  const cache = useRef(new Map<number, Promise<Page>>());  // project pages, once
  const [error, setError] = useState<string | null>(null);
  const [side, setSide] = useState<SideTab>(() => {
    const saved = remembered("side");
    return ([...SIDE_TABS, ...CEILING_TABS] as readonly string[]).includes(saved ?? "") ? (saved as SideTab) : "tables";
  });
  const [drawer, setDrawer] = useState<DrawerTab | null>(null);  // questions, sources, project
  const [closing, setClosing] = useState(false);                // the panel slides away
  const [menu, setMenu] = useState<"open" | "closing" | null>(null);  // project menu on the left
  const [more, setMore] = useState(false);  // phone: header actions in the "⋯" menu
  const [source, setSource] = useState<string | null>(null);  // a source/ file opened instead of a sheet
  const [estimate, setEstimate] = useState(false);  // "Estimate" tab (wiring page, key estimate)
  const [info, setInfo] = useState(false);  // "Overview" tab (manifest: overview, variants)
  const [workTab, setWorkTab] = useState(false);  // "Tasks" tab: installation by tasks (database mode, project.work)
  const [hasLow, setHasLow] = useState(false);  // the project has low voltage: known once its drawing is loaded
  const [task, setTask] = useState<string | null>(null);  // the task whose card is open
  const [intent, setIntent] = useState<WorkStatus | null>(null);  // a drop on the board the card finishes (comment, channel)
  const [feedback, setFeedback] = useState(false);  // "Leave feedback" is open (widgets/Feedback)
  const [changes, setChanges] = useState(false);    // "What's new" is open (widgets/Changelog)
  const [overview, setOverview] = useState<Overview | null>(null);
  const [theme, setTheme] = useState<Theme>(savedTheme);
  const [mode, setMode] = useState<UiMode>(() => savedMode(account));  // simple or engineering interface (shared/mode.ts)
  const [reloads, setReloads] = useState(0);
  // Rebuilding the same project: the previous data stays on screen under placeholders until the new data arrives
  const [refreshing, setRefreshing] = useState(false);
  const [shown, setShown] = useState(0);  // the reloads the drawing was drawn with: the Boundary key changes with the data
  const reloadsRef = useRef(0);
  reloadsRef.current = reloads;
  const prevProject = useRef<string | null>(null);
  const [variants, setVariants] = useState<Variants | null>(null);  // wiring variants (manifest)
  const [choosing, setChoosing] = useState(false);  // the variant is being saved and the project rebuilt
  const [wizard, setWizard] = useState(false);  // the setup wizard is open
  const [wizardStart, setWizardStart] = useState<StepId | undefined>();  // the step it opens on
  const [panelMode, setPanelMode] = useState<PanelMode>("front");  // what the "Panel" page shows
  const questionsMemory = useRef<QuestionsMemory>({ drafts: {} });
  const [answering, setAnswering] = useState(false);  // an answer from a question card is being saved
  const [outdated, setOutdated] = useState(false);  // a new version was deployed after the tab was opened
  const [notice, setNotice] = useState(() => !noticeSeen(STAGE));  // the stage notice is open (AlphaNotice)
  const [tour, setTour] = useState(false);  // the client tour is open (widgets/Tour)
  // Revisions (shared/revisions.ts, the database viewer only): the one from the address
  // (?revision=N) and the list; read is the revision the sheets were read of (cachedPage)
  const [revisionParam, setRevisionParam] = useState(() => revisionFromUrl(location.search));
  const [revisions, setRevisions] = useState<RevisionList | null>(null);
  const read = useRef<number | null>(null);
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

  useEffect(() => watchBuild(() => setOutdated(true)), []);

  // Theme: system → light → dark; canvas and 3D are recoloured
  useEffect(() => {
    applyTheme(theme);
    view.set({ themeTick: view.get().themeTick + 1 });
  }, [theme]);
  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const bump = () => view.set({ themeTick: view.get().themeTick + 1 });
    mq.addEventListener("change", bump);
    return () => mq.removeEventListener("change", bump);
  }, []);

  // Another project starts at the first wall; the same project reloaded stays on the same wall
  useEffect(() => setWallKey(null), [current]);

  // The project was rebuilt while the tab is open: reload the sheets (reloads)
  const built = project?.built;
  useEffect(() => {
    if (!current || built === undefined) return;
    return watchRebuild(() => getProject(current).then((p) => p.built), built, () => setReloads((n) => n + 1));
  }, [current, built]);

  // The open project tab (a sheet or "Estimate") is kept in the browser, so after a page reload
  // or a rebuild it is the same. It is written only once the project is open in its place (placed)
  const placed = useRef<string | null>(null);
  useEffect(() => {
    if (!current || sheet === null || placed.current !== current) return;
    remember(`place:${current}`, JSON.stringify({ sheet, estimate, info, work: workTab }));
  }, [current, sheet, estimate, info, workTab]);

  // Project: list, report, sheets; reloads re-reads after a rebuild. Another revision is another
  // set of sheets: everything is reset, the saved place brings the same tab back
  const prevRevision = useRef(revisionParam);
  useEffect(() => {
    let alive = true;
    const sameProject = !!current && prevProject.current === current;
    const again = sameProject && prevRevision.current === revisionParam && placed.current === current;
    prevProject.current = current;
    prevRevision.current = revisionParam;
    if (again) {
      setRefreshing(true);  // the same project: reset nothing so blocks do not disappear
      setError(null);       // only an old failure, for example sheets read in the middle of a rebuild
    } else {
      placed.current = null;
      setProject(null); setPages([]); setSceneSheet(undefined); setPage(null); setLoaded(null); setDrawn([]); setElevs([]); setScene(null);
      setError(null); setSource(null); setEstimate(false); setInfo(false); setOverview(null); setWorkTab(false); setTask(null);
      setRefreshing(false); setShown(reloadsRef.current); setWizard(false); setPanelMode("front"); setHasLow(false);
      if (!sameProject) { questionsMemory.current = { drafts: {} }; setRevisions(null); }
    }
    cache.current = new Map();
    listProjects().then((l) => alive && setList(l)).catch(() => {}).finally(hideSplash);
    if (!current) return;
    (async () => {
      try {
        const [p, revs] = await Promise.all([getProject(current), getRevisions(current)]);
        if (!alive) return;
        setProject(p);
        setRevisions(revs);
        // An older revision: its own build (a number the list does not know — the server says so)
        const rev = openedRevision(revs, revisionParam);
        read.current = rev;
        const art = rev === null ? p : revs?.revisions.find((r) => r.number === rev);
        // The tab exists only with the database, and not in an older revision (read only)
        if (!again) setWorkTab(!!p.work && rev === null && !!savedPlace(current)?.work);
        if (art && !art.artifact) { setRefreshing(false); return; }
        const m = await getManifest(current, rev);
        if (!alive) return;
        // The point schedule is for print; in the viewer it is in the side panel of the electrical sheet.
        // Sheets of a switched-off service are not there at all (decision 2026-11-23)
        const shown = servicePages(m.pages.filter((pg) => pg.stage !== "points"), p.services);
        setPages(shown);
        setSceneSheet(m.pages.find((pg) => pg.stage === "wiring")?.index);
        setVariants(m.variants ?? null);
        setOverview(m.overview ?? null);
        const saved = savedPlace(current);
        const has = (i: unknown) => shown.some((pg) => pg.index === i);
        setSheet((s) => (has(saved?.sheet) ? saved!.sheet : has(s) ? s : shown[0]?.index ?? null));
        setEstimate(!!saved?.estimate && shown.some((pg) => (pg.stage === "wiring" || pg.stage === "plumbing") && pg.index === saved.sheet));
        // The first visit to a project opens "Overview"; after that, where you were; with no sheet
        // of the switched-on services, "Overview" is all there is
        setInfo(saved === null || saved.info || shown.length === 0);
        placed.current = current;
      } catch (e) {
        if (alive) { setError((e as Error).message); setRefreshing(false); }
      }
    })();
    return () => { alive = false; };
  }, [current, reloads, revisionParam]);

  // Sheets with a plan (plan, electrical, lighting, wiring) are one drawing: they load together,
  // and a tab between them is a different set of layers of the same drawing (sheet/drawing.ts)
  const drawingSheets = useMemo(
    () => pages.filter((pg) => pg.stage && DRAWING_STAGES.has(pg.stage)).map((pg) => pg.index), [pages]);
  // Elevations go wall by wall: the tab's sheets load together, and with them the sheet with the
  // scene. Each section has its own elevations (electrical, plumbing): only the open one's walls
  const sheetStage = pages.find((pg) => pg.index === sheet)?.stage;
  const elevSheets = useMemo(() => (isWallStage(sheetStage) ? pages.filter((pg) => pg.stage === sheetStage).map((pg) => pg.index) : []),
    [pages, sheetStage]);
  // A hint jumps from a point to its wall: the electrical elevations
  const pointWallSheet = pages.find((pg) => pg.stage === "elevations")?.index;
  // The wiring sheet (with the electrical estimate); the scene comes from it even with electrical
  // switched off (sceneSheet: the mini map of the plumbing elevations, the wizard)
  const wiringSheet = pages.find((pg) => pg.stage === "wiring")?.index;
  // The plumbing estimate is on the "Plumbing" page; without wiring the "Estimate" tab opens it
  const estimateSheet = wiringSheet ?? pages.find((pg) => pg.stage === "plumbing")?.index;

  // The setup wizard shows the flat in 3D on the ceiling step: the scene loads when it opens
  useEffect(() => {
    if (!wizard || scene || !current || sceneSheet === undefined) return;
    let alive = true;
    cachedPage(cache, current, sceneSheet, read.current).then((pg) => alive && setScene(pg.scene ?? null), () => {});
    return () => { alive = false; };
  }, [wizard, scene, current, sceneSheet]);

  useEffect(() => {
    if (!current || sheet === null || !pages.length) return;
    let alive = true;
    const load = (i: number) => cachedPage(cache, current, i, read.current);
    const walls = elevSheets.includes(sheet);
    const want = drawingSheets.includes(sheet) ? drawingSheets : walls ? elevSheets : [sheet];
    // The mini map scene is optional: if it fails to load, elevations go without the map
    if (walls && sceneSheet !== undefined) {
      load(sceneSheet).then((pg) => alive && setScene(pg.scene ?? null), () => {});
    }
    Promise.all(want.map(load)).then((pgs) => {
      if (!alive) return;
      if (walls) setElevs(want.map((index, i) => ({ index, page: pgs[i] })));
      // A tab of the same drawing keeps 3D (only layers change); another sheet starts with the plan
      const was = drawnRef.current;
      resetSelection(pgs.length > 1 && was.length === pgs.length && was.every((p, i) => p === pgs[i]));
      setPage(pgs[want.indexOf(sheet)]);
      setLoaded(sheet);
      setShown(reloadsRef.current); setRefreshing(false);
      // The same pages mean the same drawing: canvas, zoom and pan stay
      const own = walls ? [pgs[want.indexOf(sheet)]] : pgs;
      setDrawn((prev) => (prev.length === own.length && prev.every((p, i) => p === own[i]) ? prev : own));
    }, (e) => alive && (setError((e as Error).message), setRefreshing(false)));
    return () => { alive = false; };
  }, [current, sheet, pages, drawingSheets, elevSheets, sceneSheet]);

  const sheetDrawing = useMemo(() => (drawn.length ? buildDrawing(drawn) : null), [drawn]);
  // Wall elevation: the same sheet, the viewport is its bounding box
  const walls = useMemo(() => wallPages(elevs), [elevs]);
  const wall = walls.find((w) => w.key === wallKey && w.sheet === sheet) ?? walls.find((w) => w.sheet === sheet) ?? null;
  const wallPage = useMemo(() => (wall && page && elevSheets.includes(loaded ?? -1) ? wallSheet(page, wall) : null),
    [wall, page, elevSheets, loaded]);
  const wallDrawing = useMemo(() => (wallPage ? buildDrawing([wallPage]) : null), [wallPage]);
  const drawing = wallDrawing ?? sheetDrawing;
  const drawnRef = useRef(drawn);
  drawnRef.current = drawn;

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
  // From an elevation to the wiring sheet, straight to the line of a point or box (store.goto)
  const toWiring = wiringSheet === undefined ? undefined : (key: string) => {
    if (openSheet(wiringSheet)) view.set({ goto: { key, stage: "wiring" } });
  };
  // From a question to its object, or to the "Panel" tab; on a narrow screen the panel covers
  // the drawing, so it closes (what was typed stays in questionsMemory)
  const showQuestion = ({ stage, key }: { stage: string; key: string | null }) => {
    const index = pages.find((pg) => pg.stage === stage)?.index;
    if (index === undefined || !openSheet(index)) return;
    if (key === RESERVE_KEY) setPanelMode("reserve");
    else if (key) view.set({ goto: { key, stage, around: QUESTION_AROUND } });
    if (window.innerWidth <= NARROW_PX) closeDrawer();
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
  const work = useWork(current, workTab && !!project?.work);
  const shownTask = workTab ? work.state?.tasks.find((tk) => tk.id === task) ?? null : null;
  const openTask = useCallback((id: string, to?: WorkStatus) => { setTask(id); setIntent(to ?? null); }, []);
  const closeTask = useCallback(() => { setTask(null); setIntent(null); }, []);
  const intentUsed = useCallback(() => setIntent(null), []);
  const showSide = (tab: SideTab) => { setSide(tab); remember("side", tab); };
  // The same button closes (the panel slides away), another one opens its panel
  const toggleDrawer = (tab: DrawerTab) => {
    if (drawer === tab && !closing) setClosing(true);
    else { setDrawer(tab); setClosing(false); }
  };
  const closeDrawer = useCallback(() => setClosing(true), []);
  const closeMenu = useCallback(() => setMenu((m) => (m ? "closing" : m)), []);
  const menuClosed = useCallback(() => setMenu(null), []);
  const drawerClosed = useCallback(() => {
    setDrawer(null); setClosing(false);
    if (view.get().noteOpen) view.set({ noteOpen: null });  // no card, no lit pin
  }, []);
  const showSource = (file: string) => setSource(file);
  // The project was rebuilt after an answer or the wizard: the sheets are read again
  const rebuilt = () => {
    setRefreshing(true);
    setReloads((n) => n + 1);
  };

  // An answer from the question card: no modal, the panel stays usable during the rebuild.
  // A text answer changes no sheet, so only the project is read again
  const answerQuestion = async (id: string, answer: Answer | null) => {
    if (!current) return null;
    setAnswering(true);
    try {
      const result = await saveAnswer(current, id, answer);
      if (result.rebuilt) rebuilt();
      else setProject(await getProject(current));
      return result;
    } finally {
      setAnswering(false);
    }
  };

  // The studio reviews a client answer: taken into account rebuilds, sent back only saves
  const reviewQuestion = async (id: string, outcome: ReviewOutcome, comment?: string) => {
    if (!current) return null;
    setAnswering(true);
    try {
      const result = await reviewAnswer(current, id, outcome, comment);
      if (result.rebuilt) rebuilt();
      else setProject(await getProject(current));
      return result;
    } finally {
      setAnswering(false);
    }
  };

  // Threads (the database viewer): the AI check of an accepted answer ended — the questions and the
  // answers are read again; a new model version is built by the server, shared/rebuild.ts sees it
  const settleThreads = async () => {
    if (!current) return;
    try { setProject(await getProject(current)); } catch { /* the next rebuild check reads it */ }
  };

  // An older revision is open (shared/revisions.ts): read only — nothing that writes is shown. art
  // is the build on screen: artifact, dxf and files of the revision, else of the project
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

  // Notes on sheets (the database viewer, docs/notes-mode.md): the list for the pins and the
  // panel; the AI check of a note ended — the project is read again (notes_applied of the band)
  // An older revision only reads: no notes, no pins (they are on the latest build)
  const notes = useNotes(current, !!project?.work && !readOnly, () => void settleThreads());
  const notesOn = !!project?.work && !notes.unavailable && !readOnly;
  const canNote = notesOn && project?.can?.note === true;
  const [noteDrafts, setNoteDrafts] = useState<Record<string, string>>({});
  // A pin was clicked (or a note made): its card opens in the notes panel
  const noteOpen = useView((s) => s.noteOpen);
  useEffect(() => {
    if (noteOpen && notesOn) { setDrawer("notes"); setClosing(false); }
  }, [noteOpen, notesOn]);

  // The setup wizard: all choices at once, one rebuild; a refusal stays in the wizard
  const applyWizard = async (body: WizardBody) => {
    if (!current) return false;
    setChoosing(true);
    try {
      const result = await saveWizard(current, body);
      if (result.rebuilt) rebuilt();
      else setProject(await getProject(current));
      setWizard(false);
      return true;
    } finally {
      setChoosing(false);
    }
  };
  const openWizard = (step?: StepId) => { setWizardStart(step); setWizard(true); };
  // Services of the project: the wizard and the wiring variants are electrical
  const electricalOn = serviceOn(project?.services, "electrical");
  const setup = useMemo(() => {
    if (!project || !serviceOn(project.services, "electrical")) return null;
    return setupProgress(setupOf(project, variants, overview?.ceiling.height ?? null, overview?.panel?.reserve ?? null,
                                 overview?.panel?.master ?? null));
  }, [project, variants, overview]);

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
  // Low voltage is seen on the drawing, and its view stays in the menu on the other sheets of the section
  const lowDrawn = sheet !== null && drawingSheets.includes(sheet) && sheetDrawing
    ? sheetDrawing.items.some((it) => it.l === "E-DATA" || it.l.startsWith("W-CABLE-LOW")) : null;
  useEffect(() => { if (lowDrawn !== null) setHasLow(lowDrawn); }, [lowDrawn]);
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
    if (tab?.views) go(); else curtain.go(go);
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
      if (onWall) setAllWalls(true);
    };
    if (tb === tab && !info && !estimate) go(); else curtain.go(go);
  };
  // A section opens where it was left (the open tab), else on its first tab
  const openSection = (s: Section) => openTab(s === section && tab ? tab : s.tabs[0]);
  // The second level: the sheets of the open domain, a tab with views — view by view
  type SubItem = { key: string; label: string; current: boolean; onClick: () => void; view?: string; stage?: string; soon?: boolean };
  // (floor heating stands among the views, before "Wiring": shared/domains.ts BEFORE_VIEW; until
  // its release it is greyed out and inert: COMING_SOON)
  const subItems = !section?.domain ? [] : placeAmongViews(withComingSoon(section.tabs.flatMap((tb): SubItem[] => (tb.views
    ? viewsOf(tb).map((v) => ({ key: `view:${v.key}`, view: v.key, label: v.label, current: tb === tab && shownView === v.key, onClick: () => pickView(v) }))
    : [{
        key: `tab:${tb.pages[0]}`, stage: tb.stage, current: tb === tab, onClick: () => openTab(tb),
        label: tb.stage === section.key ? t("app.domainSheet") : tabLabel(tb),
      }])), section.key, (stage) => ({ key: `soon:${stage}`, stage, soon: true, current: false, onClick: () => {}, label: label("stage", stage) })));
  // The simple mode was switched on over a sheet it hides (wiring, panel), or a link opened a sheet
  // held back until the next release (an old build's floor heating): to the first tab it shows
  const hidden = !source && !estimate && !info && !workTab && sheet !== null
    && (!stageShown(mode, stageOf(sheet)) || heldBack(stageOf(sheet)));
  useEffect(() => {
    if (hidden && tabs[0]) openSheet(tabTarget(tabs[0]));
  }, [hidden]);
  // An older revision has no questions: answers and threads write into the current state
  const drawerTabs = modeDrawerTabs(mode, notesOn).filter((k) => !readOnly || k !== "questions");
  // The simple mode: brief wiring
  useEffect(() => { view.set({ cables: mode === "engineering" }); }, [mode]);
  useEffect(() => {  // a header panel the mode hides closes
    if (drawer && (!modeDrawerTabs(mode, notesOn).includes(drawer) || (readOnly && drawer === "questions"))) drawerClosed();
  }, [drawer, mode, notesOn, readOnly, drawerClosed]);
  // A header panel opened from "Overview": only one the header offers (an older revision has no questions)
  const openDrawer = (k: DrawerTab) => { if (drawerTabs.includes(k)) { setDrawer(k); setClosing(false); } };
  // Pages of the elevations tab are walls, not sheets
  const wallAt = wall ? walls.indexOf(wall) : -1;
  // The "All walls" overview over the elevation: the elevations tab opens on it (a wall is picked
  // there); a jump to one wall (a hint, the pager) goes straight to it
  const [allWalls, setAllWalls] = useState(false);
  const closeAllWalls = useCallback(() => setAllWalls(false), []);
  const onWalls = sheet !== null && elevSheets.includes(sheet) && !info && !estimate && !workTab && !source;
  useEffect(() => { if (!onWalls) setAllWalls(false); }, [onWalls]);
  // One wall engine for every section: the elevations sheet picks the layers
  // (a layer of a switched-off service stays off: wallLayersOn)
  const wallsHave = wallLayersOn(project?.services);
  const ofSheet = onWalls ? wallLayersOf(sheetStage) : null;
  const wallLayers = ofSheet && { electrical: ofSheet.electrical && wallsHave.electrical, water: ofSheet.water && wallsHave.water };
  const wallLayersKey = wallLayers ? `${sheetStage}|${wallsHave.electrical}|${wallsHave.water}` : null;
  useEffect(() => { if (wallLayers) view.set({ wallLayers }); }, [wallLayersKey]);  // eslint-disable-line react-hooks/exhaustive-deps
  const openWall = (index: number) => {
    const next = walls[index];
    if (!next) return;
    setWallKey(next.key);
    if (next.sheet !== sheet) openSheet(next.sheet);
    else resetSelection();
  };
  // From a hint to a wall elevation. Elevation pages load on the way, so the wall's own sheet is
  // known only then: the effect below moves there
  const toWall = pointWallSheet !== undefined ? (key: string) => { if (openSheet(pointWallSheet)) setWallKey(key); } : undefined;
  useEffect(() => {
    const target = walls.find((w) => w.key === wallKey);
    if (target && elevSheets.includes(sheet ?? -1) && target.sheet !== sheet) setSheet(target.sheet);
  }, [walls, wallKey, sheet, elevSheets]);
  const turn = (step: number) => {
    if (wallAt >= 0) { openWall(wallAt + step); return; }
    if (tab && at >= 0) {
      const next = tab.pages[at + step];
      if (next !== undefined) curtain.go(() => openSheet(next));
    }
  };

  // PageUp / PageDown go to the neighbouring page if the sheet has several
  const turnRef = useRef(turn);
  turnRef.current = turn;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLElement && e.target.closest("input, textarea, select")) return;
      if (e.key === "PageDown") { e.preventDefault(); turnRef.current(1); }
      if (e.key === "PageUp") { e.preventDefault(); turnRef.current(-1); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // From the notes list to its sheet and pin: an elevation note — to its wall
  const showNote = (n: Note) => {
    const index = pages.find((pg) => pg.stage === n.anchor.sheet)?.index;
    if (index === undefined) return;
    const wallName = isWallStage(n.anchor.sheet) ? ("wall" in n.anchor.at ? n.anchor.at.wall : wallOf(n.anchor.key)) : null;
    if (openSheet(index) && wallName) setWallKey(`elevation:${wallName}`);
    view.set({ noteGoto: n.id, noteOpen: n.id });
    if (window.innerWidth <= NARROW_PX) closeDrawer();
  };
  // What a note is pinned on: the cards of the drawing, the points and walls of the elevations
  const noteCards = useMemo(() => {
    const cards: Record<string, { title: string }> = { ...(sheetDrawing?.objects ?? {}) };
    for (const w of walls) {
      const name = wallOf(w.key);
      if (name && !cards[`wall:${name}`]) cards[`wall:${name}`] = { title: w.title };
      for (const p of w.data?.points ?? []) if (!cards[p.key]) cards[p.key] = { title: p.name };
    }
    return cards;
  }, [sheetDrawing, walls]);
  const titleOf = useCallback((key: string) => anchorTitle(key, noteCards), [noteCards]);

  const openQs = unresolved(project);
  const tabBar = useUnderline<HTMLElement>(`${info ? "info" : estimate ? "estimate" : workTab ? "work" : section?.key ?? "-"}|${navSections.length}|${t("overview.tab")}|${!!openEstimate}|${!!project?.work}`);
  const subBar = useUnderline<HTMLElement>(`${subItems.findIndex((it) => it.current)}|${subItems.map((it) => it.label).join("|")}`);
  // Wiring variant as a line in the sheet side panel: "По группам проекта · По потолку · Через коробки"
  const activeVariant = variants && electricalOn ? parseKey(variants.active) : null;
  const variantLabel = activeVariant
    ? [t(`wizard.steps.breakers.options.${breakersOf(activeVariant.mode)}.name`), t(`variant.routes.${activeVariant.route}`), t(`variant.distributions.${activeSummary(variants!)?.distribution ?? "boxes"}`)].join(" · ")
    : null;
  const warn = readOnly ? null : project?.stale
    ? t("app.stale", { name: project.name })
    : project && !project.report ? t("app.notBuilt", { name: project.name }) : null;

  // Tab title follows the open page: studio settings, or project · sheet (shared/i18n pageTitle)
  const projectTitle = list.find((p) => isProject(p, current))?.title ?? project?.title ?? current;
  const sheetTitle = source ?? (info ? t("overview.tab") : estimate ? t("estimate.tab") : workTab ? t("work.tab")
    : tab?.views ? label("views", shownView) : tab ? tabLabel(tab) : null);
  useEffect(() => {
    document.title = studio ? pageTitle(t("studio.title")) : current ? pageTitle(projectTitle, sheetTitle) : pageTitle(t("app.projects"));
  }, [studio, current, projectTitle, sheetTitle, i18n.language]);

  // While a project or sheet is loading: a preloader over the drawing (the previous sheet shows under it)
  const loading = !!current && !error && !source && (!project || (!!art?.artifact && loaded !== sheet));
  // Between drawings: fade to the loading mark and back (shared/curtain.ts)
  const curtain = useCurtain(loading);

  // The client tour (decision 2026-11-22): only the client side (no right to review, the studio
  // has it). It starts by itself once per browser, after the stage notice, once the project is
  // loaded and "Overview" is open (the first visit opens it); "?" in the header replays it.
  // "?tour" in the address starts it once for anyone, seen or not (widgets/Tour/seen.ts)
  const [forced, setForced] = useState(() => tourForced(window.location.search));
  const client = !!project?.can && !project.can.review;
  const tourReady = (client || forced) && !notice && !loading && info && curtain.phase === "idle"
    && !feedback && !changes && !wizard && !choosing && !studio && !menu;
  useEffect(() => {
    if (!tourReady || (!forced && tourSeen())) return;
    // The splash is still leaving over everything (shared/splash.ts): the tour comes after it
    const wait = setTimeout(() => {
      setTour(true);
      if (forced) {
        setForced(false);
        window.history.replaceState(window.history.state, "", withoutTourParam(window.location.href));
      }
    }, document.getElementById("splash") ? SPLASH_OUT_MS : 0);
    return () => clearTimeout(wait);
  }, [tourReady, forced]);
  const closeTour = useCallback(() => { markTourSeen(); setTour(false); }, []);

  // Download: sheet PNG (the whole sheet, at most A3 150 dpi), the project DXF and the estimate for
  // print (electrical service only, widgets/ReportDialog). A drawing with
  // options puts it in their first row, any other screen gets a row of its own
  // (an older revision without a build has nothing to download)
  const download = project && current && !estimate && !info && !workTab && (revision === null || !!art?.artifact) && (
    <DownloadMenu
      onPng={page && !source && !loading ? () => downloadSheetPng(page, `${project.name}-${page.name}.png`) : null}
      dxf={art?.dxf ? { href: outUrl(art.dxf), name: art.dxf } : null}
      withDxf={mode === "engineering"}
      report={electricalOn ? (art?.artifact ? current : null) : undefined} revision={revision} />
  );
  let downloadInStage = false;
  let main: React.ReactNode;
  if (!current) main = <EmptyState>{t("app.chooseProject")}</EmptyState>;
  else if (error) main = <ErrorState>{error}</ErrorState>;
  else if (source && project) main = <SourceView project={project} file={source} onBack={() => setSource(null)} />;
  else if (workTab && project) {
    main = <WorkStage state={work.state} error={work.error} busy={work.busy} run={work.run} open={shownTask?.id ?? null} onOpen={openTask} />;
  }
  else if (project && !art?.artifact) {
    main = <EmptyState>{revision !== null ? t("revisions.noBuild", { name: revisionOpen?.name ?? `v${revision}` }) : t("app.noArtifact")}</EmptyState>;
  }
  else if (info && project) {
    main = <OverviewStage overview={overview && serviceOverview(overview, project.services)}
                          variants={electricalOn ? variants : null} project={project} openQuestions={openQs}
                          canChoose={!readOnly && (project.can?.choose_variant ?? true)} refreshing={refreshing || choosing}
                          onEstimate={openEstimate} onDrawer={openDrawer}
                          onWizard={setup?.total && !readOnly ? () => openWizard() : undefined} setup={setup ?? undefined} />;
  }
  else if (estimate && page && project) {
    const xlsx = (f: string) => (art?.files.includes(f) ? outUrl(f) : null);
    const items: EstimateItem[] = [];
    const wiring = [page, ...drawn].find((p) => p.stage === "wiring" && p.estimate);
    const water = [page, ...drawn].find((p) => p.stage === "plumbing" && p.estimate);
    if (wiring?.estimate) items.push({ table: wiring.estimate, xlsx: xlsx("estimate.xlsx"), report: electricalOn ? current : null, revision });
    if (water?.estimate) items.push({ table: water.estimate, xlsx: withRevision(`${base(current)}/result.xlsx?stage=plumbing`, revision) });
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
    main = <ElevationStage elevation={wall.data} withMap={!!scene} download={download} page={page} canNote={canNote} />;
    downloadInStage = true;
  } else if (page && project && drawing) {
    main = <SheetStage lightMode={lightSwitch} page={wallPage ?? page} drawing={drawing} language={overview?.language}
                       download={download} onWall={toWall} canNote={canNote} />;
    downloadInStage = true;
  }
  if (page && project && main) main = <Boundary key={`${current}/${drawn.length > 1 ? "drawing" : loaded}/${shown}`}>{main}</Boundary>;

  // The studio settings are the studio's: login off, a firm account or the debug guest (reads)
  const openStudio = account === null || account.plan === "pro" || account.visitor
    ? () => { location.hash = studioHash("profile"); }
    : undefined;
  // "Leave feedback": only when the server takes it (Me.feedback; never in the folder viewer). The
  // open project and tab go with the message by themselves
  const openFeedback = account?.feedback ? () => setFeedback(true) : undefined;
  const feedbackProject = current && project ? { key: project.id || current, title: project.title || project.name } : null;
  const feedbackSheet = feedbackProject
    ? sheetOf({ info, estimate, work: workTab, source, sheet: pages.find((pg) => pg.index === sheet)?.name ?? null, wall: wall?.key ?? null })
    : null;
  const feedbackSheetTitle = !feedbackProject ? null
    : source ?? (info ? t("overview.tab") : estimate ? t("estimate.tab") : workTab ? t("work.tab")
      : tab ? [tab.stage ? label("stage", tab.stage) : tab.name, wall?.title].filter(Boolean).join(" · ") : null);
  const settings = <Settings account={account} theme={theme} onTheme={(th) => { remember("theme", th); setTheme(th); }}
                             mode={mode} onMode={(m) => { rememberMode(m); setMode(m); }} onStudio={openStudio} onFeedback={openFeedback}
                             onChanges={RELEASES.length ? () => setChanges(true) : undefined} />;

  return (
    <div className={css.app}>
      <AlphaNotice onFeedback={openFeedback} onClose={() => setNotice(false)} />
      {feedback && (
        <Feedback project={feedbackProject} sheet={feedbackSheet} sheetTitle={feedbackSheetTitle} onClose={() => setFeedback(false)} />
      )}
      {changes && <Changelog onClose={() => setChanges(false)} />}
      {choosing && <RebuildModal />}
      {tour && (
        <Tour onClose={closeTour}
              facts={{ sheets: navSections.length > 0, canAnswer: project?.can?.answer === true, openQuestions: openQs,
                       canChoose: project?.can?.choose_variant === true, setupTotal: setup?.total ?? 0 }} />
      )}
      {wizard && project && (
        <Wizard key={current} start={wizardStart} project={project} variants={variants} ceiling={overview?.ceiling ?? null} scene={scene}
                reserve={overview?.panel?.reserve ?? null} master={overview?.panel?.master ?? null} onApply={applyWizard} onClose={() => setWizard(false)}
                onQuestions={() => { setWizard(false); setDrawer("questions"); setClosing(false); }} />
      )}
      {studio && (
        <Studio account={account} section={studio} onSection={(s) => { location.hash = studioHash(s); }}
                onBack={() => { location.hash = outside.current; }} />
      )}
      {!current && !studio && <Welcome list={list} onOpen={(name) => { location.hash = encodeURIComponent(name); }} settings={settings} />}
      {menu && (
        <ProjectsMenu list={list} current={current} closing={menu === "closing"}
                      onOpen={(name) => { location.hash = encodeURIComponent(name); setMenu("closing"); }}
                      onClose={closeMenu} onClosed={menuClosed} />
      )}
      <header className={css.header}>
        <Logo />
        {/* The project name and, in the database viewer, its revisions (widgets/RevisionMenu) */}
        <div className={css.project}>
          <Button className={css.projectSwitch} aria-expanded={menu === "open"} aria-haspopup="dialog"
                  title={t("app.projects")} onClick={() => setMenu(menu === "open" ? "closing" : "open")}>
            <span className={css.arrow} aria-hidden="true">›</span>
            <span className={css.projectName}>
              {list.find((p) => isProject(p, current))?.title ?? current ?? t("app.projects")}
            </span>
          </Button>
          {current && revisionsShown(revisions) && (
            <RevisionMenu list={revisions} shown={revision}
                          onPick={pickRevision} details={mode === "engineering"}
                          onFix={revisions.can_fix && !revisions.fixed ? fixCurrent : undefined} />
          )}
        </div>
        {/* Sheet tabs: the active one is underlined, the line is cut in under it (shared/underline.ts) */}
        <nav ref={tabBar.ref} className={css.sheets} aria-label={t("app.sheets")} data-tour="sheets">
          {/* Every built project has this tab: a build without the overview (old code) shows a hint to rebuild */}
          {art?.artifact && (pages.length > 0 || info) && (
            <button aria-current={info ? "page" : undefined} data-label={t("overview.tab")} onClick={() => { if (!info) curtain.go(openInfo); }}>{t("overview.tab")}</button>
          )}
          {navSections.map((s) => {
            const name = s.domain ? label("stage", s.key) : tabLabel(s.tabs[0]);
            const only = s.domain ? null : s.tabs[0];
            return (
              <button key={s.key} aria-current={s === section ? "page" : undefined} data-label={name}
                      title={only && only.pages.length > 1 ? t("app.pages", { n: only.pages.length }) : undefined}
                      onClick={() => openSection(s)}>{name}</button>
            );
          })}
          {openEstimate && (
            <button aria-current={estimate ? "page" : undefined} data-label={t("estimate.tab")} onClick={() => { if (!estimate) curtain.go(openEstimate); }}>{t("estimate.tab")}</button>
          )}
          {/* Installation by tasks: only in the database mode (project.work) */}
          {project?.work && !readOnly && (
            <button aria-current={workTab ? "page" : undefined} data-label={t("work.tab")} onClick={() => { if (!workTab) curtain.go(openWork); }}>{t("work.tab")}</button>
          )}
          <span key={tabBar.cut} className={css.underline} style={tabBar.style} aria-hidden="true" />
        </nav>
        <IconButton variant="framed" className={css.more} label={t("app.more")} aria-expanded={more} data-tour="questions-menu"
                    onClick={() => setMore(!more)}>⋯</IconButton>
        {/* On a phone: the "⋯" menu; choosing an action closes it */}
        <div className={cx(css.actions, more && css.open)} onClick={() => setMore(false)}>
          {project && (
            <SegmentedControl label={t("app.project")} value={drawer && !closing ? drawer : null} onChange={toggleDrawer}
              options={drawerTabs.map((k) => {
                const n = k === "questions" ? openQs : k === "notes" ? notes.list?.waiting_for_you ?? 0 : 0;
                return {
                  value: k,
                  buttonProps: k === "questions" ? { "data-tour": "questions" } : undefined,
                  ariaLabel: n ? t("app.openCount", { name: t(`drawer.${k}`), n }) : undefined,
                  label: <span className={css.tabName}>{t(`drawer.${k}`)}{n > 0 && <span className={css.count} aria-hidden="true">{n}</span>}</span>,
                };
              })} />
          )}
        </div>
        {/* Without a project the welcome screen covers the header and has its own gear; "?" before
            it replays the client tour, pressed while the tour is open (a second press closes it) */}
        {current && (
          <div className={css.tools}>
            {client && (
              <IconButton variant="framed" className={css.help} label={t("tour.help")} pressed={tour} data-tour="help"
                          onClick={() => (tour ? closeTour() : setTour(true))}>?</IconButton>
            )}
            {settings}
          </div>
        )}
      </header>
      {/* The second menu level: the sheets of the open section (shared/domains.ts) */}
      {subItems.length > 1 && (
        <nav ref={subBar.ref} className={css.sub} aria-label={t("app.sectionSheets", { name: label("stage", section!.key) })}>
          {subItems.map((it) => (
            it.soon
              // aria-disabled, not disabled: a disabled button gets no hover, and the hint is the point
              ? <button key={it.key} className={css.soon} aria-disabled="true" data-label={it.label} title={t("app.comingSoon")}>{it.label}</button>
              : <button key={it.key} aria-current={it.current ? "page" : undefined} data-label={it.label} onClick={it.onClick}>{it.label}</button>
          ))}
          <span key={subBar.cut} className={css.underline} style={subBar.style} aria-hidden="true" />
        </nav>
      )}
      <div className={css.banners}>
        {/* An older revision: read only, back to the current one; the studio rebuilds one without a build */}
        {revision !== null && (
          <RevisionBanner name={revisionOpen?.name ?? `v${revision}`} onCurrent={() => pickRevision(null)}
                          onBuild={revisions?.can_fix && revisionOpen && (!revisionOpen.artifact || !!error) ? rebuildRevision : undefined} />
        )}
        {outdated && (
          <div className={css.banner}>
            {t("app.newVersion", { brand: BRAND })}{" "}
            <button type="button" className={css.pill} onClick={() => location.reload()}>{t("common.refresh")}</button>
          </div>
        )}
        {/* Accepted notes wait for the redraw: the studio's band with the button */}
        {notesOn && project?.can?.review && (
          <RedrawBanner projectKey={project.id} applied={project.notes_applied ?? 0}
                        onDone={() => { void notes.reload(); rebuilt(); }} onFailed={() => { void notes.reload(); void settleThreads(); }} />
        )}
        {/* Not built, YAML changed: a terminal command for the engineer, not for the simple mode */}
        {warn && mode === "engineering" && <div className={css.banner}>{warn}</div>}
      </div>
      <main id="stage" className={css.stage}>
        {main}
        {canNote && project && (
          <NoteComposer projectKey={project.id} titleOf={titleOf}
                        onCreated={(n) => { void notes.reload(); view.set({ noteOpen: n.id }); }} />
        )}
        {download && !downloadInStage && <div className={ui.options}><div className={ui.optionsRow}>{download}</div></div>}
        {curtain.phase !== "idle" && (
          <div className={css.curtain} data-phase={curtain.phase} role="status" aria-live="polite">
            <MarkLoader />
          </div>
        )}
        {loading && !info && !workTab && curtain.phase === "idle" && (
          <div className={css.loader} role="status" aria-live="polite">
            <MarkLoader />
            <Text as="span" size="small" tone="muted">{project ? t("app.loadingSheet") : t("app.loadingProject")}</Text>
          </div>
        )}
        {wall && page && !loading && !info && !estimate && !workTab && !source ? (
          <>
            {/* Elevations: one page is one wall, the name opens a list of all walls; bottom left shows where it is in the flat */}
            {allWalls ? (
              <WallGrid walls={walls} pages={elevs} at={wallAt} onClose={closeAllWalls}
                        onPick={(index) => { setAllWalls(false); openWall(index); }} />
            ) : (
              <>
                <WallPager walls={walls} at={wallAt} onTurn={turn} onPick={openWall} onAll={() => setAllWalls(true)} />
                {scene && <WallMap scene={scene} elevation={wall.key} title={wall.title} face={wall.data?.face} />}
              </>
            )}
          </>
        ) : tab && !tab.views && tab.pages.length > 1 && page && (
          <ButtonGroup className={css.pager} label={t("app.sheetPages")}>
            <GroupButton aria-label={t("app.prevPage")} title="PageUp" disabled={at <= 0} onClick={() => turn(-1)}>‹</GroupButton>
            <span className="mono">{at + 1} / {tab.pages.length}</span>
            <GroupButton aria-label={t("app.nextPage")} title="PageDown" disabled={at >= tab.pages.length - 1}
                    onClick={() => turn(1)}>›</GroupButton>
          </ButtonGroup>
        )}
      </main>
      <SidePanel tab={side} onTab={showSide} page={source ? null : page} drawing={source ? null : drawing}
                 estimate={estimate && !source ? page?.estimate ?? null : null}
                 wall={!source && !loading ? wall?.data ?? null : null} wallHas={wallsHave} onWiring={toWiring}
                 ceiling={!source && !loading ? wall?.ceiling ?? null : null}
                 layers={mode === "engineering"}
                 variant={variantLabel ? { label: variantLabel, onOpen: openInfo } : null}
                 summaryTitle={workTab && !source ? t("work.side") : undefined}
                 summary={workTab && !source ? <WorkSummary state={work.state} /> : info && !source ? <OverviewSummary setup={setup} questions={project?.report?.questions ?? []} refreshing={refreshing || choosing}
                                                             onWizard={setup?.total && !readOnly ? openWizard : undefined}
                                                             onDrawer={openDrawer} /> : undefined}>
        {shownTask && work.state && (
          <WorkCard key={shownTask.id} task={shownTask} state={work.state} run={work.run} busy={work.busy} error={work.error}
                    onError={work.clearError} me={account?.id ?? null} onClose={closeTask} onOpen={openTask}
                    intent={intent} onIntent={intentUsed} />
        )}
        {drawer && project && (
          <Drawer tab={drawer} project={project} shownSource={source} onSource={showSource}
                  busy={answering || refreshing} onAnswer={answerQuestion} onReview={reviewQuestion}
                  stages={pages.flatMap((pg) => pg.stage ?? []).filter((st) => stageShown(mode, st))} onShow={showQuestion} memory={questionsMemory}
                  onSettled={() => void settleThreads()}
                  notes={notesOn ? (
                    <Notes project={project} list={notes.list} error={notes.error} onReload={() => void notes.reload()}
                           place={{ stage: sheetStage ?? null, wall: onWalls && wall ? wallOf(wall.key) : null }}
                           titleOf={titleOf} onShow={showNote}
                           drafts={noteDrafts} onDraft={(k, v) => setNoteDrafts((d) => ({ ...d, [k]: v }))} />
                  ) : undefined}
                  closing={closing} onClose={closeDrawer} onClosed={drawerClosed} />
        )}
      </SidePanel>
    </div>
  );
}

// Where the project was open in this browser: a sheet, the "Estimate", "Overview" or "Tasks" tab (place:<project>)
function savedPlace(name: string): { sheet: number; estimate: boolean; info: boolean; work: boolean } | null {
  try {
    const v = JSON.parse(remembered(`place:${name}`) || "null") as { sheet?: unknown; estimate?: unknown; info?: unknown; work?: unknown } | null;
    return v && typeof v.sheet === "number"
      ? { sheet: v.sheet, estimate: v.estimate === true, info: v.info === true, work: v.work === true }
      : null;
  } catch {
    return null;
  }
}
