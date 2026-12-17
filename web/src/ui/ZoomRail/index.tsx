// Zoom buttons on the right of the drawing: "+" on top, "−" below it, "fit" at the bottom; no scale
// of steps and no percentages (the steps are in shared/zoom.ts; the wheel, pinch and double click
// go through the same steps). Moving to a step is smooth (Glide in the canvas).

import { useTranslation } from "react-i18next";
import { LAST_STEP, type Zoom } from "@/shared/zoom";
import css from "./ZoomRail.module.scss";

interface Props {
  zoom: Zoom;
  onStep: (step: number) => void;  // the step to go to (the canvas will not go past the ends)
  onFit: () => void;
  fitLabel: string;
}

export function ZoomRail({ zoom, onStep, onFit, fitLabel }: Props) {
  const { t } = useTranslation();
  return (
    <div className={css.rail} role="group" aria-label={t("zoom.label")}>
      <button aria-label={t("zoom.in")} disabled={zoom.step >= LAST_STEP} onClick={() => onStep(zoom.step + 1)}>+</button>
      <button aria-label={t("zoom.out")} disabled={zoom.step <= 0} onClick={() => onStep(zoom.step - 1)}>−</button>
      <button className={css.fit} aria-label={fitLabel} title={fitLabel} onClick={onFit}>
        <FitIcon />
      </button>
    </div>
  );
}

function FitIcon() {
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor"
         strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      <path d="M2 6V2h4M10 2h4v4M14 10v4h-4M6 14H2v-4" />
    </svg>
  );
}
