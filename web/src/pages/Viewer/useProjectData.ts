// The open project's data for the viewer: the project list, the project, its manifest and the
// pages of the open sheet (a drawing loads all its sheets, elevations — the sheets of their tab).
// A rebuild re-reads everything (reloads) and keeps the previous data on screen meanwhile.

import { useEffect, useMemo, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { DRAWING_STAGES } from "@/engine/sheet/drawing";
import { getManifest, getPage, getProject, getRevisions, getVariants, listProjects } from "@/shared/api";
import { isWallStage } from "@/shared/consts";
import { pendingOf } from "@/shared/intake";
import { servicePages } from "@/shared/domains";
import { remember, remembered } from "@/shared/palette";
import { buildingPoll, watchBuilding, watchRebuild } from "@/shared/rebuild";
import { openedRevision } from "@/shared/revisions";
import { hideSplash } from "@/shared/splash";
import { resetSelection } from "@/shared/store";
import type { ManifestPage, Overview, Page, Project, ProjectSummary, RevisionList, Scene, Variants } from "@/shared/types";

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

// Where the project was open in this browser: a sheet, the "Estimate", "Overview" or "Tasks" tab
// (place:<project>)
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

type Flag = Dispatch<SetStateAction<boolean>>;

// The tabs of the viewer the data restores and resets: "Estimate", "Overview", "Tasks"; reset
// clears the rest of the screen when another project or revision opens (sameProject: a revision)
export type ProjectTabs = {
  estimate: boolean; info: boolean; workTab: boolean; wizard: boolean;
  setEstimate: Flag; setInfo: Flag; setWorkTab: Flag;
  reset: (sameProject: boolean) => void;
};

// holdPending: a "Мой ремонт" project still in intake (shared/intake.ts) is read as a card only —
// its sheets answer 409 intake_pending, the page shows the waiting screen; the operator reads it all
export function useProjectData(current: string | null, revisionParam: number | null, ui: ProjectTabs, holdPending = true) {
  const { estimate, info, workTab, wizard, setEstimate, setInfo, setWorkTab } = ui;
  const [list, setList] = useState<ProjectSummary[]>([]);
  const [listed, setListed] = useState(false);  // the list has come once: an empty one means "no projects"
  const [project, setProject] = useState<Project | null>(null);
  const [pages, setPages] = useState<ManifestPage[]>([]);  // sheets of the switched-on services (shared/domains.ts)
  const [sceneSheet, setSceneSheet] = useState<number | undefined>();  // the wiring page: the 3D scene, whatever the services
  const [sheet, setSheet] = useState<number | null>(null);
  const [page, setPage] = useState<Page | null>(null);
  const [loaded, setLoaded] = useState<number | null>(null);  // the sheet whose page is currently in page
  const [drawn, setDrawn] = useState<Page[]>([]);  // sheets of the drawing page belongs to
  const [elevs, setElevs] = useState<{ index: number; page: Page }[]>([]);  // elevation sheets
  const [scene, setScene] = useState<Scene | null>(null);  // 3D scene, for the elevation mini map
  const cache = useRef(new Map<number, Promise<Page>>());  // project pages, once
  const [error, setError] = useState<string | null>(null);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [reloads, setReloads] = useState(0);
  // Rebuilding the same project: the previous data stays on screen under placeholders until the new
  // data arrives
  const [refreshing, setRefreshing] = useState(false);
  const [shown, setShown] = useState(0);  // the reloads the drawing was drawn with: the Boundary key changes with the data
  const reloadsRef = useRef(0);
  reloadsRef.current = reloads;
  const prevProject = useRef<string | null>(null);
  const [variants, setVariants] = useState<Variants | null>(null);  // wiring variants (manifest, then GET …/variants)
  // The manifest holds only the chosen variant (complete false): the comparison with its
  // neighbours is being read. A failure or 404 leaves the chosen one alone and ends the wait
  const [comparing, setComparing] = useState(false);
  const drawnRef = useRef(drawn);
  drawnRef.current = drawn;
  // Revisions (shared/revisions.ts, the database viewer only): the list; read is the revision the
  // sheets were read of (cachedPage)
  const [revisions, setRevisions] = useState<RevisionList | null>(null);
  const read = useRef<number | null>(null);

  // A rebuild the server runs in the background (an edit answered queued, or the project opened
  // with building): the sheets on screen are the previous build, a quiet band says they are being
  // updated, edits go on. One wait whatever the number of edits (shared/rebuild.ts, watchBuilding)
  const [building, setBuilding] = useState(false);
  // The build time the sheets on screen were read with: an edit during the wait re-reads the card,
  // whose built may be a build in between — the wait is for a build newer than the sheets
  const readBuilt = useRef<number | null>(null);

  // The project was rebuilt while the tab is open: reload the sheets (reloads). While a queued
  // rebuild is waited for, the frequent check below does it
  const built = project?.built;
  useEffect(() => {
    if (!current || built === undefined || building) return;
    return watchRebuild(() => getProject(current).then((p) => p.built), built, () => setReloads((n) => n + 1));
  }, [current, built, building]);

  // The queued rebuild: the card every few seconds until it is over. A new build — the sheets are
  // read again under placeholders, as after a build that answered at once; none (it failed) —
  // only the card, so the page shows what the server says
  useEffect(() => {
    if (!current || !building) return;
    return watchBuilding(() => getProject(current), readBuilt.current, (rebuilt, now) => {
      setBuilding(false);
      if (rebuilt) { setRefreshing(true); setReloads((n) => n + 1); }
      else setProject(now);
    }, buildingPoll.every);
  }, [current, building]);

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
    setComparing(false);  // a comparison still being read belongs to the data read before
    if (again) {
      setRefreshing(true);  // the same project: reset nothing so blocks do not disappear
      setError(null);       // only an old failure, for example sheets read in the middle of a rebuild
    } else {
      placed.current = null;
      setProject(null); setPages([]); setSceneSheet(undefined); setPage(null); setLoaded(null); setDrawn([]); setElevs([]); setScene(null);
      setError(null); setOverview(null);
      setRefreshing(false); setShown(reloadsRef.current); setBuilding(false);
      ui.reset(sameProject);
      if (!sameProject) setRevisions(null);
    }
    cache.current = new Map();
    listProjects().then((l) => { if (alive) { setList(l); setListed(true); } }).catch(() => {}).finally(hideSplash);
    if (!current) return;
    (async () => {
      try {
        const [p, revs] = await Promise.all([getProject(current), getRevisions(current)]);
        if (!alive) return;
        setProject(p);
        readBuilt.current = p.built;
        setRevisions(revs);
        if (holdPending && pendingOf(p)) { setRefreshing(false); return; }
        // An older revision: its own build (a number the list does not know — the server says so)
        const rev = openedRevision(revs, revisionParam);
        read.current = rev;
        const art = rev === null ? p : revs?.revisions.find((r) => r.number === rev);
        // Someone's edit is being built (or the tab was reloaded meanwhile): wait for it too
        if (rev === null && p.building) setBuilding(true);
        // The tab exists only with the database, and not in an older revision (read only)
        if (!again) setWorkTab(!!p.work && rev === null && !!savedPlace(current)?.work);
        if (art && !art.artifact) { setRefreshing(false); return; }
        const m = await getManifest(current, rev);
        if (!alive) return;
        // The point schedule is for print; in the viewer it is in the side panel of the electrical
        // sheet. Sheets of a switched-off service are not there at all
        const shown = servicePages(m.pages.filter((pg) => pg.stage !== "points"), p.services);
        setPages(shown);
        setSceneSheet(m.pages.find((pg) => pg.stage === "wiring")?.index);
        setVariants(m.variants ?? null);
        // The neighbours are counted on request (seconds after a build): the chosen set works now.
        // alive drops an answer of another project, revision or build
        const partial = m.variants?.complete === false;
        setComparing(partial);
        if (partial) {
          getVariants(current, rev).then(
            (full) => { if (alive) { if (full) setVariants(full); setComparing(false); } },
            () => { if (alive) setComparing(false); });
        }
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

  return {
    list, listed, project, setProject, pages, sheet, setSheet, page, loaded, drawn, elevs, scene, error,
    overview, variants, comparing, revisions, setRevisions, refreshing, setRefreshing, setReloads, building, setBuilding, shown, drawingSheets, sheetStage, elevSheets,
  };
}
