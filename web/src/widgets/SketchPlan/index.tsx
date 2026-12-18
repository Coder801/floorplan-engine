// The preliminary sketch of the electrics on the first visit (pages/Sketch): the flat with the
// points and the panel, with zoom; no legend (decision 2026-12-18). Only to look at: no cards, cables, 3D or downloads —
// a card of a point says how it is wired.

import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { Drawing } from "@/engine/sheet/drawing";
import { SketchView } from "@/engine/sheet/SketchView";
import { PageIndex } from "@/shared/page";
import type { Page } from "@/shared/types";
import type { Zoom } from "@/shared/zoom";
import { ZoomRail } from "@/ui/ZoomRail";
import css from "./SketchPlan.module.scss";

interface Props {
  page: Page;         // the electrical sheet
  drawing: Drawing;
}

export function SketchPlan({ page, drawing }: Props) {
  const { t } = useTranslation();
  const canvas = useRef<HTMLCanvasElement>(null);
  const sheet = useRef<SketchView | null>(null);
  const [zoom, setZoom] = useState<Zoom>({ step: 0, label: "100%", pxPerMm: null });
  // No objects and no chains: nothing on the sketch is hovered or selected
  const index = useMemo(() => new PageIndex({ ...page, objects: {}, chains: {}, groups: {}, areas: {}, floors: {} }), [page]);

  useEffect(() => {
    const sv = new SketchView(canvas.current!, canvas.current!.parentElement!, drawing, page, index);
    sv.onZoom = (z) => setZoom((p) => (p.step === z.step && p.pxPerMm === z.pxPerMm ? p : z));
    sheet.current = sv;
    return () => { sv.destroy(); sheet.current = null; };
  }, [drawing, page, index]);

  return (
    <div className={css.plan}>
      <canvas ref={canvas} tabIndex={0} aria-label={t("sketch.canvas")} />
      <ZoomRail zoom={zoom} onFit={() => sheet.current?.fit()} fitLabel={t("sheet.fit")} onStep={(s) => sheet.current?.zoomTo(s)} />
    </div>
  );
}
