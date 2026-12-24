// Viewer of built projects: the project from the address (#name), .epd sheets, side panel.
// Data comes from the viewer API (service/viewer.py); the only write is wiring edits.
// The address — useRoute.ts, the data — useProjectData.ts, writes — useAnswers.ts, the header
// menu — useNavigation.ts, revisions — revision.ts, notes — useViewerNotes.ts, the drawing area
// and the download menu — stage.tsx

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { buildDrawing } from "@/engine/sheet/drawing";
import { wallPages, wallSheet } from "@/engine/sheet/walls";
import { Intake } from "@/pages/Intake";
import { Sketch } from "@/pages/Sketch";
import { Studio } from "@/pages/Studio";
import { Welcome } from "@/pages/Welcome";
import { isProject } from "@/shared/api";
import { CEILING_TABS, drawerTabsOf, NARROW_PX, SIDE_TABS, type DrawerTab, type PanelMode, type SideTab } from "@/shared/consts";
import { cx } from "@/shared/cx";
import { serviceOn } from "@/shared/domains";
import { label, pageTitle } from "@/shared/i18n";
import { remember, remembered } from "@/shared/palette";
import { useUnderline } from "@/shared/underline";
import { view } from "@/shared/store";
import ui from "@/shared/styles/ui.module.scss";
import type { Project, ProjectSummary, WorkStatus } from "@/shared/types";
import { autoOpened, autoOpenOf, intakeScreen, markAutoOpened, pendingOf } from "@/shared/intake";
import { wallOf } from "@/shared/notes";
import { RESERVE_KEY, type QuestionsMemory } from "@/shared/questions";
import { RELEASES } from "@/shared/changelog";
import { revisionsShown } from "@/shared/revisions";
import { pageSubject } from "@/shared/tabs";
import { BRAND, STAGE, watchBuild } from "@/shared/version";
import { Button } from "@/ui/Button";
import { ButtonGroup, GroupButton } from "@/ui/ButtonGroup";
import { IconButton } from "@/ui/IconButton";
import { Logo } from "@/ui/Logo";
import { MarkLoader } from "@/ui/MarkLoader";
import { SegmentedControl } from "@/ui/SegmentedControl";
import { Text } from "@/ui/Text";
import { AlphaNotice } from "@/widgets/AlphaNotice";
import { noticeSeen } from "@/widgets/AlphaNotice/seen";
import { Drawer } from "@/widgets/Drawer";
import { NoteComposer } from "@/widgets/NoteComposer";
import { Notes } from "@/widgets/Notes";
import { RedrawBanner } from "@/widgets/RedrawBanner";
import { Changelog } from "@/widgets/Changelog";
import { ChatButton } from "@/widgets/ChatButton";
import { Feedback } from "@/widgets/Feedback";
import { OverviewSummary } from "@/widgets/OverviewStage";
import { RebuildModal } from "@/widgets/RebuildModal";
import { ResetSetup } from "@/widgets/ResetSetup";
import { RevisionBanner } from "@/widgets/RevisionBanner";
import { RevisionMenu } from "@/widgets/RevisionMenu";
import { activeSummary, breakersOf, parseKey } from "@/widgets/VariantInfo/variants";
import { ProjectsMenu } from "@/widgets/ProjectsMenu";
import { type Account, Settings } from "@/widgets/Settings";
import { askedSteps, reopenTalk } from "@/widgets/SetupChat/talk";
import { SidePanel } from "@/widgets/SidePanel";
import { Tour } from "@/widgets/Tour";
import { WallMap } from "@/widgets/WallMap";
import { WallGrid } from "@/widgets/WallGrid";
import { useCurtain } from "@/shared/curtain";
import { WallPager } from "@/widgets/WallPager";
import { Wizard } from "@/widgets/Wizard";
import { clearDraft } from "@/widgets/Wizard/draft";
import { initialPicks, setupOf, setupProgress, type StepId } from "@/widgets/Wizard/steps";
import { WorkCard } from "@/widgets/WorkCard";
import { usePurchase } from "@/widgets/PurchaseStage/usePurchase";
import type { WorkView } from "@/widgets/WorkStage";
import { useWork } from "@/widgets/WorkStage/useWork";
import { WorkSummary } from "@/widgets/WorkSummary";
import { useAnswers } from "./useAnswers";
import { useNavigation } from "./useNavigation";
import { useSketch } from "./useSketch";
import { usePageKeys } from "./usePageKeys";
import { useProjectData } from "./useProjectData";
import { revisionOf } from "./revision";
import { studioHash, useRoute } from "./useRoute";
import { useTheme } from "./useTheme";
import { tabOpeners } from "./openers";
import { feedbackOf, tabTitle } from "./titles";
import { useChat } from "./useChat";
import { useDrawer } from "./useDrawer";
import { useTour } from "./useTour";
import { useViewerNotes } from "./useViewerNotes";
import { useWalls } from "./useWalls";
import { downloadMenu, mainStage } from "./stage";
import css from "./Viewer.module.scss";

// Unresolved questions: without an answer, or with a text answer not handled yet
const UNRESOLVED = new Set(["open", "text"]);
export const unresolved = (p: Project | null) =>
  (p?.report ? p.report.questions.filter((q) => UNRESOLVED.has(q.state)).length : 0);

// account is who is logged in (Gate, for settings); null if login is off
const QUESTION_AROUND = 0.4;  // a question's object is seen in its room, not alone at the largest zoom

export function Viewer({ account = null }: { account?: Account | null }) {
  const { t, i18n } = useTranslation();
  const { current, studio, outside, revisionParam, setRevisionParam } = useRoute();
  const [wallKey, setWallKey] = useState<string | null>(null);  // the open elevation
  const [side, setSide] = useState<SideTab>(() => {
    const saved = remembered("side");
    return ([...SIDE_TABS, ...CEILING_TABS] as readonly string[]).includes(saved ?? "") ? (saved as SideTab) : "tables";
  });
  const { drawer, setDrawer, closing, setClosing, toggleDrawer, closeDrawer, drawerClosed } = useDrawer();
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
  const [wizard, setWizard] = useState(false);  // the setup wizard is open
  const [resetting, setResetting] = useState(false);  // "Reset settings" asks to confirm
  const [wizardStart, setWizardStart] = useState<StepId | undefined>();  // the step it opens on
  const [panelMode, setPanelMode] = useState<PanelMode>("front");  // what the "Panel" page shows
  const questionsMemory = useRef<QuestionsMemory>({ drafts: {} });
  const [outdated, setOutdated] = useState(false);  // a new version was deployed after the tab was opened
  const [notice, setNotice] = useState(() => !noticeSeen(STAGE));  // the stage notice is open (AlphaNotice)

  useEffect(() => watchBuild(() => setOutdated(true)), []);

  const [theme, setTheme] = useTheme(!!account?.superuser);

  // Another project starts at the first wall; the same project reloaded stays on the same wall
  useEffect(() => setWallKey(null), [current]);

  const {
    list, listed, project, setProject, pages, sheet, setSheet, page, loaded, drawn, elevs, scene, error,
    overview, variants, comparing, revisions, setRevisions, refreshing, setRefreshing, setReloads, building, setBuilding, shown, drawingSheets, sheetStage, elevSheets,
  } = useProjectData(current, revisionParam, {
    estimate, info, workTab, wizard, setEstimate, setInfo, setWorkTab,
    reset: (sameProject) => {
      setSource(null); setEstimate(false); setInfo(false); setWorkTab(false); setTask(null);
      setWizard(false); setPanelMode("front"); setHasLow(false);
      if (!sameProject) questionsMemory.current = { drafts: {} };
    },
  }, !account?.superuser);
  // "Мой ремонт" before the viewer (pages/Intake): the upload form with no project yet, the
  // waiting screen while the operator parses it; null — the viewer as before
  const intake = studio ? null : intakeScreen({
    current, personal: !!account?.personal, operator: !!account?.superuser, listed, count: list.length, project,
  });
  // The only project of "Мой ремонт" opens by itself (shared/intake.ts, autoOpenOf), replacing the
  // address so Back does not land on the list and bounce. A project seen in this tab session —
  // opened by itself or by hand — means the list, if the user comes back to it, stays the list
  const personal = !!account?.personal;
  const only = autoOpenOf({
    current, studio: !!studio, personal, operator: !!account?.superuser, listed, list, opened: autoOpened(),
  });
  useEffect(() => {
    if (current && personal) { markAutoOpened(); return; }
    if (!only) return;
    markAutoOpened();
    history.replaceState(history.state, "", `${location.pathname}${location.search}#${encodeURIComponent(only)}`);
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  }, [current, personal, only]);
  // The waiting card changed: still waiting — the new card in place, ready — the whole project is read
  const intakeChanged = (card: ProjectSummary) => {
    if (pendingOf(card)) setProject((p) => (p ? { ...p, ...card } : p));
    else setReloads((n) => n + 1);
  };
  // A hint jumps from a point to its wall: the electrical elevations
  const pointWallSheet = pages.find((pg) => pg.stage === "elevations")?.index;
  // The wiring sheet (with the electrical estimate); the scene comes from it even with electrical
  // switched off (sceneSheet: the mini map of the plumbing elevations, the wizard)
  const wiringSheet = pages.find((pg) => pg.stage === "wiring")?.index;
  // The plumbing estimate is on the "Plumbing" page; without wiring the "Estimate" tab opens it
  const estimateSheet = wiringSheet ?? pages.find((pg) => pg.stage === "plumbing")?.index;

  const sheetDrawing = useMemo(() => (drawn.length ? buildDrawing(drawn) : null), [drawn]);
  // Wall elevation: the same sheet, the viewport is its bounding box
  const walls = useMemo(() => wallPages(elevs), [elevs]);
  const wall = walls.find((w) => w.key === wallKey && w.sheet === sheet) ?? walls.find((w) => w.sheet === sheet) ?? null;
  const wallPage = useMemo(() => (wall && page && elevSheets.includes(loaded ?? -1) ? wallSheet(page, wall) : null),
    [wall, page, elevSheets, loaded]);
  const wallDrawing = useMemo(() => (wallPage ? buildDrawing([wallPage]) : null), [wallPage]);
  const drawing = wallDrawing ?? sheetDrawing;

  const { openSheet, openEstimate, openInfo, openWork } = tabOpeners({
    source, setSource, setEstimate, setInfo, setWorkTab, page, sheet, setSheet, drawingSheets, estimateSheet,
  });
  // From an elevation to the wiring sheet, straight to the line of a point or box (store.goto)
  const toWiring = wiringSheet === undefined ? undefined : (key: string) => {
    if (openSheet(wiringSheet)) view.set({ goto: { key, stage: "wiring" } });
  };
  // From a question to its object, or to the "Panel" tab; on a narrow screen the panel covers
  // the drawing, so it closes (what was typed stays in questionsMemory)
  // also — more objects selected with it (an assistant's answer about several)
  const showQuestion = ({ stage, key, also }: { stage: string; key: string | null; also?: string[] }) => {
    const index = pages.find((pg) => pg.stage === stage)?.index;
    if (index === undefined || !openSheet(index)) return;
    if (key === RESERVE_KEY) setPanelMode("reserve");
    else if (key) view.set({ goto: { key, stage, around: QUESTION_AROUND, ...(also?.length ? { also } : {}) } });
    if (window.innerWidth <= NARROW_PX) closeDrawer();
  };
  const work = useWork(current, workTab && !!project?.work);
  const [workView, setWorkView] = useState<WorkView>("tasks");  // "Tasks | Purchase" in the tasks tab
  const purchase = usePurchase(current, workTab && !!project?.work && workView === "purchase");
  const shownTask = workTab ? work.state?.tasks.find((tk) => tk.id === task) ?? null : null;
  const openTask = useCallback((id: string, to?: WorkStatus) => { setTask(id); setIntent(to ?? null); }, []);
  const closeTask = useCallback(() => { setTask(null); setIntent(null); }, []);
  const intentUsed = useCallback(() => setIntent(null), []);
  const showSide = (tab: SideTab) => { setSide(tab); remember("side", tab); };
  const closeMenu = useCallback(() => setMenu((m) => (m ? "closing" : m)), []);
  const menuClosed = useCallback(() => setMenu(null), []);
  const showSource = (file: string) => setSource(file);
  // The project was rebuilt after an answer or the wizard: the sheets are read again
  const rebuilt = () => {
    setRefreshing(true);
    setReloads((n) => n + 1);
  };
  const { answering, choosing, answerQuestion, reviewQuestion, settleThreads, applyWizard, startOver } =
    useAnswers(current, { setProject, rebuilt, queued: () => setBuilding(true), closeWizard: () => setWizard(false) });
  // An older revision is open (revision.ts): read only — nothing that writes is shown
  const { revision, readOnly, revisionOpen, art, outUrl, pickRevision, fixCurrent, rebuildRevision } =
    revisionOf(current, { revisions, setRevisions, revisionParam, setRevisionParam, project, rebuilt });
  // Notes on sheets (useViewerNotes.ts): the list for the pins and the panel
  const { notes, notesOn, canNote, noteDrafts, setNoteDrafts, showNote, revealNote, titleOf, present, stageOf } = useViewerNotes(current, project, {
    readOnly, settleThreads, openNotes: () => { setDrawer("notes"); setClosing(false); }, pages, openSheet, setWallKey,
    closeDrawer, sheetDrawing, walls,
  });
  const openWizard = (step?: StepId) => { setWizardStart(step); setWizard(true); };
  // Services of the project: the wizard and the wiring variants are electrical
  const electricalOn = serviceOn(project?.services, "electrical");
  const choices = useMemo(() => {
    if (!project || !serviceOn(project.services, "electrical")) return null;
    return setupOf(project, variants, overview?.ceiling.height ?? null, overview?.panel?.reserve ?? null, overview?.panel?.master ?? null);
  }, [project, variants, overview]);
  const setup = useMemo(() => (choices ? setupProgress(choices) : null), [choices]);
  // The first visit of a client, and the setup after a reset: the sketch and the chat instead of the project page
  const client = !!project?.can && !project.can.review;
  const { sketch, finish: finishSketch, preview, reopened } = useSketch({
    current, project, pages, setup: choices, client, hold: readOnly || !!error || !!studio || !!intake, refreshing, noSheets: info,
  });
  // The reset drops the variant and the panel answers: both rights, as on the server
  const canReset = !!setup?.total && !readOnly && !!project?.can?.choose_variant && !!project.can.answer;
  const openReset = canReset ? () => setResetting(true) : undefined;
  // The sketch is drawn from the electrical sheet: a remembered place off the plan goes to it
  const sketchSheet = sketch === "open" && sheet !== null && !drawingSheets.includes(sheet)
    ? pages.find((pg) => pg.stage === "electrical")?.index : undefined;
  useEffect(() => { if (sketchSheet !== undefined) setSheet(sketchSheet); }, [sketchSheet, setSheet]);

  // Low voltage is seen on the drawing, and its view stays in the menu on the other sheets of the section
  const lowDrawn = sheet !== null && drawingSheets.includes(sheet) && sheetDrawing
    ? sheetDrawing.items.some((it) => it.l === "E-DATA" || it.l.startsWith("W-CABLE-LOW")) : null;
  useEffect(() => { if (lowDrawn !== null) setHasLow(lowDrawn); }, [lowDrawn]);
  const { tab, navSections, section, shownView, lightSwitch, at, tabLabel, openSection, subItems } = useNavigation({
    pages, sheet, hasLow, source, estimate, info, workTab, openSheet,
    go: (change) => curtain.go(change), onAllWalls: () => setAllWalls(true),
  });
  // An older revision has no questions: answers and threads write into the current state
  const drawerTabs = drawerTabsOf(notesOn).filter((k) => !readOnly || k !== "questions");
  // The client's questions are behind the chat button, not a tab
  const { chat, waiting, setWaiting, phone, assistant } = useChat(project, readOnly);
  // "Ask the assistant" in the pinned hint (widgets/Tip): the chat opens with the object as the
  // subject of the message. The key goes to the chat explicitly (n — every click anew), so showing
  // a question on the sheet does not take it away; gone with the chat
  const [ask, setAsk] = useState<{ key: string; n: number } | null>(null);
  useEffect(() => { if (drawer !== "questions") setAsk(null); }, [drawer]);
  const onAsk = assistant && project?.can?.note === true
    ? (key: string) => { setAsk((a) => ({ key, n: (a?.n ?? 0) + 1 })); setDrawer("questions"); setClosing(false); }
    : undefined;
  const headerTabs = drawerTabs.filter((k) => !chat || k !== "questions");
  useEffect(() => {  // a header panel the page no longer offers closes
    if (drawer && (!drawerTabsOf(notesOn).includes(drawer) || (readOnly && drawer === "questions"))) drawerClosed();
  }, [drawer, notesOn, readOnly, drawerClosed]);
  // A header panel opened from "Overview": only one the header offers (an older revision has no questions)
  const openDrawer = (k: DrawerTab) => { if (drawerTabs.includes(k)) { setDrawer(k); setClosing(false); } };
  const onWalls = sheet !== null && elevSheets.includes(sheet) && !info && !estimate && !workTab && !source;
  const { wallAt, allWalls, setAllWalls, closeAllWalls, wallsHave, openWall, toWall, backFromWall } = useWalls({
    walls, wall, wallKey, setWallKey, sheet, setSheet, elevSheets, sheetStage, services: project?.services, onWalls,
    openSheet, pointWallSheet,
  });
  const turn = (step: number) => {
    if (wallAt >= 0) { openWall(wallAt + step); return; }
    if (tab && at >= 0) {
      const next = tab.pages[at + step];
      if (next !== undefined) curtain.go(() => openSheet(next));
    }
  };
  usePageKeys(turn);
  const pagerTitle = tab && !tab.views && at >= 0
    ? pageSubject(tab.pages.map((i) => pages.find((pg) => pg.index === i)?.name ?? ""), at) : null;

  const openQs = unresolved(project);
  const tabBar = useUnderline<HTMLElement>(`${info ? "info" : estimate ? "estimate" : workTab ? "work" : section?.key ?? "-"}|${navSections.length}|${t("overview.tab")}|${!!openEstimate}|${!!project?.work}|${!!sketch}`);
  const subBar = useUnderline<HTMLElement>(`${subItems.findIndex((it) => it.current)}|${subItems.map((it) => it.label).join("|")}|${!!sketch}`);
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
  const sheetTitle = tabTitle(t, { source, info, estimate, workTab }, tab?.views ? label("views", shownView) : tab ? tabLabel(tab) : null);
  useEffect(() => {
    document.title = studio ? pageTitle(t("studio.title")) : current ? pageTitle(projectTitle, sheetTitle) : pageTitle(t("app.projects"));
  }, [studio, current, projectTitle, sheetTitle, i18n.language]);

  // While a project or sheet is loading: a preloader over the drawing (the previous sheet shows under it)
  const loading = !!current && !error && !source && (!project || (!!art?.artifact && loaded !== sheet));
  // Between drawings: fade to the loading mark and back (shared/curtain.ts)
  const curtain = useCurtain(loading);

  const { tour, setTour, closeTour } = useTour(client, !notice && !loading && info && curtain.phase === "idle"
    && !feedback && !changes && !wizard && !choosing && !studio && !menu && !sketch);

  const download = downloadMenu({ project, current, estimate, info, workTab, revision, art, outUrl, page, source, loading, electricalOn });
  const { main, inStage: downloadInStage } = mainStage({
    t, current, error, project, source, workTab, info, estimate, page, drawn, loaded, shown, overview, variants, comparing,
    electricalOn, openQs, refreshing, choosing, answering, setup, work, shownTask, panelMode, wall, wallPage,
    elevSheets, scene, drawing, lightSwitch, download, openTask, openEstimate, openWizard, openReset, setPanelMode,
    answerQuestion, toWall, onAsk,
    workView, setWorkView: (v: WorkView) => { setWorkView(v); if (v === "purchase") closeTask(); }, purchase,
    revision, readOnly, revisionOpen, art, outUrl, canNote, onSourceBack: () => setSource(null), onDrawer: openDrawer,
  });

  // The studio settings are the studio's: login off, a firm account or the debug guest (reads)
  const openStudio = account === null || account.plan === "pro" || account.visitor
    ? () => { location.hash = studioHash("profile"); }
    : undefined;
  // "Leave feedback": only when the server takes it (Me.feedback; never in the folder viewer). The
  // open project and tab go with the message by themselves (titles.ts)
  const openFeedback = account?.feedback ? () => setFeedback(true) : undefined;
  const { feedbackProject, feedbackSheet, feedbackSheetTitle } = feedbackOf(t, current, project, { source, info, estimate, workTab },
    pages.find((pg) => pg.index === sheet)?.name ?? null, wall, tab);
  const settings = <Settings account={account} theme={theme} onTheme={(th) => { remember("theme", th); setTheme(th); }}
                             onStudio={openStudio} onFeedback={openFeedback}
                             onChanges={RELEASES.length ? () => setChanges(true) : undefined} />;

  const chatButton = <ChatButton waiting={waiting} open={drawer === "questions" && !closing} floating={phone} raised={info && !source}
                                 onToggle={() => toggleDrawer("questions")} />;

  const dialogs = (
    <>
      <AlphaNotice onFeedback={openFeedback} onClose={() => setNotice(false)} />
      {feedback && (
        <Feedback project={feedbackProject} sheet={feedbackSheet} sheetTitle={feedbackSheetTitle} onClose={() => setFeedback(false)} />
      )}
      {changes && <Changelog onClose={() => setChanges(false)} />}
    </>
  );

  // The project page is not even rendered under the sketch: no prices, works or routes yet
  if (sketch && project) {
    const openProject = () => { finishSketch(); setSource(null); setEstimate(false); setWorkTab(false); setInfo(true); };
    return (
      <>
        {dialogs}
        {choosing && <RebuildModal title={t("sketch.building")} note={t("sketch.buildingNote")} />}
        <Sketch preview={preview} project={project} setup={sketch === "open" ? choices : null} settings={settings}
                page={drawn.find((pg) => pg.stage === "electrical") ?? null} drawing={sheetDrawing}
                onProjects={list.length > 1 ? () => { location.hash = ""; } : undefined} onAsIs={openProject} onLeave={reopened ? openProject : undefined}
                onBuild={async (body) => {
                  // Everything left as it is in the project: only the talk is kept (the server does not rebuild for it)
                  if (!preview && (body.variant || body.answers || body.talk?.length)) await applyWizard(body);
                  openProject();
                }} />
      </>
    );
  }

  return (
    <div className={css.app}>
      {dialogs}
      {resetting && project && (
        <ResetSetup onClose={() => setResetting(false)}
                    onReset={async () => {
                      const asks = !!choices && pages.some((pg) => pg.stage === "electrical")
                        && askedSteps(choices, initialPicks(choices)).length > 0;
                      const done = await startOver();
                      if (done) clearDraft(project.id);
                      // The questions come right after, also when there was nothing to take back
                      if (asks) reopenTalk(project.id);
                      return done || asks;
                    }} />
      )}
      {choosing && <RebuildModal />}
      {tour && (
        <Tour onClose={closeTour}
              facts={{ sheets: navSections.length > 0, canAnswer: project?.can?.answer === true, openQuestions: openQs, chat, personal: project?.personal,
                       canChoose: project?.can?.choose_variant === true, setupTotal: setup?.total ?? 0,
                       notes: canNote, work: !!project?.work && !readOnly }} />
      )}
      {wizard && project && (
        <Wizard key={current} start={wizardStart} project={project} variants={variants} comparing={comparing} ceiling={overview?.ceiling ?? null} scene={scene}
                reserve={overview?.panel?.reserve ?? null} master={overview?.panel?.master ?? null} onApply={applyWizard} onClose={() => setWizard(false)}
                onQuestions={() => { setWizard(false); setDrawer("questions"); setClosing(false); }} />
      )}
      {studio && (
        <Studio account={account} section={studio} onSection={(s) => { location.hash = studioHash(s); }}
                onBack={() => { location.hash = outside.current; }} />
      )}
      {intake && (
        <Intake screen={intake} project={intake === "upload" ? null : project} settings={settings}
                contact={{ email: account?.email, phone: account?.phone }}
                onCreated={(card) => { location.hash = encodeURIComponent(card.id); }} onChanged={intakeChanged} />
      )}
      {!current && !studio && !intake && !only && <Welcome list={list} onOpen={(name) => { location.hash = encodeURIComponent(name); }} settings={settings} />}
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
                          onPick={pickRevision}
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
            <button aria-current={workTab ? "page" : undefined} data-label={t("work.tab")} data-tour="work" onClick={() => { if (!workTab) curtain.go(openWork); }}>{t("work.tab")}</button>
          )}
          <span key={tabBar.cut} className={css.underline} style={tabBar.style} aria-hidden="true" />
        </nav>
        {headerTabs.length > 0 && (
          <IconButton variant="framed" className={css.more} label={t("app.more")} aria-expanded={more} data-tour="questions-menu"
                      onClick={() => setMore(!more)}>⋯</IconButton>
        )}
        {/* On a phone: the "⋯" menu; choosing an action closes it */}
        <div className={cx(css.actions, more && css.open)} onClick={() => setMore(false)}>
          {chat && !phone && chatButton}
          {project && headerTabs.length > 0 && (
            <SegmentedControl label={t("app.project")} value={drawer && !closing ? drawer : null} onChange={toggleDrawer}
              options={headerTabs.map((k) => {
                const n = k === "questions" ? openQs : k === "notes" ? notes.list?.waiting_for_you ?? 0 : 0;
                return {
                  value: k,
                  buttonProps: k === "questions" || k === "notes" ? { "data-tour": k } : undefined,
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
        {/* The server rebuilds in the background: the sheets on screen are the previous build, edits go on */}
        {building && revision === null && (
          <div className={cx(css.banner, css.building)} role="status" aria-live="polite">
            <span className={css.ring} aria-hidden="true" />{t("app.building")}
          </div>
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
        {/* Not built, YAML changed: a terminal command for the engineer */}
        {warn && <div className={css.banner}>{warn}</div>}
      </div>
      <main id="stage" className={cx(css.stage, chat && phone && css.floats)}>
        {main}
        {chat && phone && chatButton}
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
                <WallPager walls={walls} at={wallAt} onTurn={turn} onPick={openWall} onAll={() => setAllWalls(true)} onBack={backFromWall} />
                {scene && <WallMap scene={scene} elevation={wall.key} title={wall.title} face={wall.data?.face} />}
              </>
            )}
          </>
        ) : tab && !tab.views && tab.pages.length > 1 && page && (
          <ButtonGroup className={css.pager} label={t("app.sheetPages")}>
            <GroupButton aria-label={t("app.prevPage")} title="PageUp" disabled={at <= 0} onClick={() => turn(-1)}>‹</GroupButton>
            {/* A page per room: its room before the number (pageSubject) */}
            <span className="mono">{pagerTitle ? `${pagerTitle} · ` : ""}{at + 1} / {tab.pages.length}</span>
            <GroupButton aria-label={t("app.nextPage")} title="PageDown" disabled={at >= tab.pages.length - 1}
                    onClick={() => turn(1)}>›</GroupButton>
          </ButtonGroup>
        )}
      </main>
      <SidePanel tab={side} onTab={showSide} page={source ? null : page} drawing={source ? null : drawing}
                 estimate={estimate && !source ? page?.estimate ?? null : null}
                 wall={!source && !loading ? wall?.data ?? null : null} wallHas={wallsHave} onWiring={toWiring}
                 ceiling={!source && !loading ? wall?.ceiling ?? null : null}
                 variant={variantLabel ? { label: variantLabel, onOpen: openInfo } : null}
                 summaryTitle={workTab && !source ? t("work.side") : undefined}
                 summary={workTab && !source ? <WorkSummary state={work.state} /> : info && !source ? <OverviewSummary setup={setup} questions={project?.report?.questions ?? []} refreshing={refreshing || choosing}
                                                             onWizard={setup?.total && !readOnly ? openWizard : undefined} onReset={openReset} /> : undefined}>
        {shownTask && work.state && (
          <WorkCard key={shownTask.id} task={shownTask} state={work.state} run={work.run} busy={work.busy} error={work.error}
                    onError={work.clearError} me={account?.id ?? null} onClose={closeTask} onOpen={openTask}
                    intent={intent} onIntent={intentUsed} />
        )}
        {/* The panel of a new note: over the side panel, under the header panel (a pin's card opens over it) */}
        {canNote && project && (
          <NoteComposer projectKey={project.id} titleOf={titleOf}
                        onCreated={(n) => { void notes.reload(); view.set({ noteOpen: n.id }); }} />
        )}
        {drawer && project && (
          <Drawer tab={drawer} project={project} shownSource={source} onSource={showSource}
                  busy={answering || refreshing} onAnswer={answerQuestion} onReview={reviewQuestion}
                  stages={pages.flatMap((pg) => pg.stage ?? [])} onShow={showQuestion} memory={questionsMemory}
                  onSettled={() => void settleThreads()}
                  notes={notesOn ? (
                    <Notes project={project} list={notes.list} error={notes.error} onReload={() => void notes.reload()}
                           place={{ stage: sheetStage ?? null, wall: onWalls && wall ? wallOf(wall.key) : null }}
                           titleOf={titleOf} onShow={showNote}
                           drafts={noteDrafts} onDraft={(k, v) => setNoteDrafts((d) => ({ ...d, [k]: v }))} />
                  ) : undefined}
                  feed={notesOn ? { notes: notes.list?.notes, titleOf, present, stageOf, onShowNote: revealNote, onNotesChanged: () => void notes.reload() } : undefined}
                  chat={chat ? { onWaiting: setWaiting, ask } : undefined}
                  closing={closing} onClose={closeDrawer} onClosed={drawerClosed} />
        )}
      </SidePanel>
    </div>
  );
}

