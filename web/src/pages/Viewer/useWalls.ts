// Elevations in the viewer: pages of the elevations tab are walls, not sheets. The open wall,
// the "All walls" overview, the wall layers of the open section and the jumps to a wall and back.

import { useCallback, useEffect, useState } from "react";
import type { WallPage } from "@/engine/sheet/walls";
import { wallLayersOf, wallLayersOn } from "@/shared/domains";
import { resetSelection, view } from "@/shared/store";
import type { Project } from "@/shared/types";

type Walls = {
  walls: WallPage[];
  wall: WallPage | null;
  wallKey: string | null;
  setWallKey: (key: string) => void;
  sheet: number | null;
  setSheet: (index: number) => void;
  elevSheets: number[];
  sheetStage: string | undefined;
  services: Project["services"] | undefined;
  onWalls: boolean;  // an elevations sheet is open, not another tab over it
  openSheet: (index: number) => boolean;
  pointWallSheet: number | undefined;  // the electrical elevations: a hint jumps there from a point
};

export function useWalls(a: Walls) {
  const { walls, wall, wallKey, setWallKey, sheet, setSheet, elevSheets, sheetStage, onWalls, openSheet, pointWallSheet } = a;
  const wallAt = wall ? walls.indexOf(wall) : -1;
  // The "All walls" overview over the elevation: the elevations tab opens on it (a wall is picked
  // there); a jump to one wall (a hint, the pager) goes straight to it
  const [allWalls, setAllWalls] = useState(false);
  const closeAllWalls = useCallback(() => setAllWalls(false), []);
  useEffect(() => { if (!onWalls) setAllWalls(false); }, [onWalls]);
  // One wall engine for every section: the elevations sheet picks the layers
  // (a layer of a switched-off service stays off: wallLayersOn)
  const wallsHave = wallLayersOn(a.services);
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
  // "Back" (decision 2026-12-22) returns to the sheet the hint was on, right at its object, pinned
  // again; any other way off the elevations (another tab) forgets it
  const [from, setFrom] = useState<{ sheet: number; stage: string | undefined; key: string | null } | null>(null);
  const toWall = pointWallSheet !== undefined ? (key: string) => {
    const back = sheet !== null && !elevSheets.includes(sheet) ? { sheet, stage: sheetStage, key: view.get().pinned } : null;
    if (openSheet(pointWallSheet)) { setWallKey(key); setFrom(back); }
  } : undefined;
  useEffect(() => { if (sheet === null || !elevSheets.includes(sheet)) setFrom(null); }, [sheet, elevSheets]);
  const backFromWall = from ? () => {
    setFrom(null);
    if (openSheet(from.sheet) && from.key && from.stage) view.set({ goto: { key: from.key, stage: from.stage } });
  } : undefined;
  useEffect(() => {
    const target = walls.find((w) => w.key === wallKey);
    if (target && elevSheets.includes(sheet ?? -1) && target.sheet !== sheet) setSheet(target.sheet);
  }, [walls, wallKey, sheet, elevSheets]);

  return { wallAt, allWalls, setAllWalls, closeAllWalls, wallsHave, openWall, toWall, backFromWall };
}
