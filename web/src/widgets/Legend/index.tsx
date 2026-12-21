// Legend: a drop-down in the top-left corner of the drawing (electrical, lighting and wiring sheets,
// page key legend): the button opens a list over the drawing, the icon is the same primitives as on
// the sheet (SVG from paths in sheet mm), and what it means. Point counts are in "Points", group
// colours in "Groups". Open or closed is remembered in the browser; closed by default.
// The legend is part of the drawing: its title is in the project language, like its rows.
// onBox reports where the button ends on the canvas (null when gone): the sheet fits the drawing
// beside or below the button. The list lies over the drawing and is not reported, so opening,
// closing or another row set never refits the drawing (engine/sheet/fit.ts).

import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { isGroupEntry, symbolBox, viewBoxOf } from "@/engine/sheet/legend";
import { cx } from "@/shared/cx";
import { refreshPalette, remember, remembered, screenColor, sheetColor as layerColor } from "@/shared/palette";
import { useView } from "@/shared/store";
import type { Corner } from "@/engine/sheet/fit";
import type { Item, LegendEntry } from "@/shared/types";
import css from "./Legend.module.scss";

const KEY = "legend";  // localStorage: open | closed
const STROKE_PX = 1.3;

interface Props {
  entries: LegendEntry[];
  language?: string;
  stage?: string;  // the tab: icons take the sheet colours of its layers (palette.ts, sheetColor)
  onBox?: (box: Corner | null) => void;
}

export function Legend({ entries, language, stage, onBox }: Props) {
  const { t } = useTranslation();
  const title = t("legend.title", { lng: language });
  const [open, setOpen] = useState(() => remembered(KEY) === "open");
  useView((s) => s.themeTick);  // the theme changed: recolour the icons
  const colored = useView((s) => s.cableColors);  // coloured lines: the point symbols keep their colours
  const node = useRef<HTMLButtonElement>(null);
  const report = useRef(onBox);
  report.current = onBox;
  const shown = entries.length > 0;
  useEffect(() => {
    const el = node.current;
    if (!el) return;
    // The button's edges on the canvas: its own offset plus the wrapper's
    const measure = () => {
      const wrap = el.offsetParent as HTMLElement | null;
      const x = el.offsetLeft + (wrap?.offsetLeft ?? 0), y = el.offsetTop + (wrap?.offsetTop ?? 0);
      report.current?.({ right: x + el.offsetWidth, bottom: y + el.offsetHeight });
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => { ro.disconnect(); report.current?.(null); };
  }, [shown]);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); remember(KEY, "closed"); } };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);
  if (!shown) return null;
  refreshPalette();
  const toggle = () => { setOpen(!open); remember(KEY, open ? "closed" : "open"); };
  return (
    <div className={cx(css.legend, open && css.open)} role="group" aria-label={title}>
      <button ref={node} type="button" className={css.head} aria-expanded={open} onClick={toggle}>
        <span className={css.chevron} aria-hidden="true">{open ? "▾" : "▸"}</span>
        {title}
      </button>
      {open && (
        <ul className={css.rows}>
          {entries.map((e) => (
            <li key={e.key}>
              <Symbol items={e.items} stage={stage} colored={colored} group={isGroupEntry(e.key)} />
              <span>{e.text}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// Icon from the sheet: lines get one width on screen, fills (text on the panel) stay as they are.
// A group row keeps its group colour (groupLegend), the rest take the sheet colour of their layer
function Symbol({ items, stage, colored, group }: { items: Item[]; stage?: string; colored?: boolean; group?: boolean }) {
  const sheetColor = (it: Item, stage?: string) => (group ? screenColor(it.c) : layerColor(it, stage, colored));
  return (
    <svg className={css.icon} viewBox={viewBoxOf(symbolBox(items))} preserveAspectRatio="xMidYMid meet" aria-hidden="true">
      {items.map((it, i) => it.k === "f"
        ? <path key={i} d={it.d} fill={sheetColor(it, stage)} />
        : <path key={i} d={it.d} fill="none" stroke={sheetColor(it, stage)} strokeWidth={STROKE_PX}
                vectorEffect="non-scaling-stroke" strokeLinecap="round" strokeLinejoin="round" />)}
    </svg>
  );
}
