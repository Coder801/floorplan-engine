// Showcase for the landing screenshots (Storybook only, docs: web/README.md "Showcase"): the real
// widgets of the viewer over a fixture of a built project (scripts/showcase.py) with the edits of
// content.ts and the Controls panel. A shot is a frame of a fixed width ([data-shot]); once the
// widget has drawn, the frame gets data-shot="ready" and `npm run shots` takes it. Without
// chrome the frame shows only the drawing: the options, zoom, hint and legend of the sheet are
// hidden, the canvas (2D or 3D) stays.

import { useEffect, useLayoutEffect, useMemo, useState, type ReactNode } from "react";
import { buildDrawing } from "@/engine/sheet/drawing";
import type { WallMode } from "@/shared/consts";
import { cx } from "@/shared/cx";
import { view } from "@/shared/store";
import { EstimateStage } from "@/widgets/EstimateStage";
import { SheetStage } from "@/widgets/SheetStage";
import { CONTENT } from "./content";
import { editEstimate, editPlan, linesOf, roomsOf, sectionsOf, type EstimateLine, type RoomEdit } from "./edit";
import { glyphs, plan, wiring } from "./fixture";
import css from "./Showcase.module.scss";

interface FrameProps { width: number; height?: number; chrome?: boolean; wait: number; deps: unknown[]; className?: string; children: ReactNode }

// The frame of one shot: ready a moment after the last change, so the canvas has drawn
function Shot({ width, height, chrome = false, wait, deps, className, children }: FrameProps) {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    setReady(false);
    const t = setTimeout(() => setReady(true), wait);
    return () => clearTimeout(t);
  }, deps);  // the caller lists what redraws the shot
  return (
    <div className={cx(css.shot, !chrome && css.bare, className)} style={{ width, height }} data-shot={ready ? "ready" : "wait"}>
      {children}
    </div>
  );
}

// --- Plan ------------------------------------------------------------------------------------

// The rooms of the fixture with the changes of content.ts: the default of the Controls panel
export const planRooms = (): RoomEdit[] =>
  roomsOf(plan).map((r) => ({ ...r, ...CONTENT.rooms[r.key] }));

export interface PlanShotProps { rooms: RoomEdit[]; width: number; height: number; chrome?: boolean }

export function PlanShot({ rooms, width, height, chrome }: PlanShotProps) {
  const edited = useMemo(() => editPlan(plan, rooms, glyphs), [rooms]);
  const drawing = useMemo(() => buildDrawing([edited.page]), [edited]);
  useLayoutEffect(() => { view.set({ show3d: false }); }, []);
  return (
    <>
      <Shot width={width} height={height} chrome={chrome} wait={800} deps={[drawing, width, height]}>
        <div className={css.stage}><SheetStage page={edited.page} drawing={drawing} /></div>
      </Shot>
      {edited.missing.length > 0 && <p className={css.warn}>Нет в шрифте листа: {edited.missing.join(" ")}</p>}
    </>
  );
}

// --- 3D --------------------------------------------------------------------------------------

export interface WiringShotProps { walls: WallMode; width: number; height: number; chrome?: boolean }

export function WiringShot({ walls, width, height, chrome }: WiringShotProps) {
  const drawing = useMemo(() => buildDrawing([wiring]), []);
  useLayoutEffect(() => { view.set({ show3d: true, wallMode: walls }); }, [walls]);
  return (
    <Shot width={width} height={height} chrome={chrome} wait={2500} deps={[walls, width, height]}>
      <div className={css.stage}><SheetStage page={wiring} drawing={drawing} /></div>
    </Shot>
  );
}

// --- Estimate --------------------------------------------------------------------------------

const estimate = wiring.estimate!;

export const estimateSections = (): string[] => sectionsOf(estimate);

// The lines of the fixture with the changes of content.ts: the default of the Controls panel
export const estimateLines = (): EstimateLine[] =>
  linesOf(estimate).map((l) => ({ ...l, ...CONTENT.estimate.lines[l.name] }));

export interface EstimateShotProps {
  title?: string;
  lines: EstimateLine[];
  sections: string[] | null;
  pricedOnly: boolean;
  notes: boolean;
  expandable: boolean;
  buttons: boolean;
  width: number;
}

export function EstimateShot({ title, lines, sections, pricedOnly, notes, expandable, buttons, width }: EstimateShotProps) {
  const table = useMemo(() => editEstimate(estimate, { title, lines, sections, pricedOnly, notes, expandable }),
    [title, lines, sections, pricedOnly, notes, expandable]);
  return (
    <Shot width={width} chrome wait={300} deps={[table, buttons, width]} className={css.estimate}>
      <EstimateStage items={[{ table, xlsx: buttons ? "#" : null, report: buttons ? "showcase" : null }]} />
    </Shot>
  );
}
