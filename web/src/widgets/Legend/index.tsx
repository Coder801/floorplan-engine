// Legend: a collapsible badge in the top-left corner of the drawing (electrical, lighting and
// wiring sheets, page key legend): the icon is the same primitives as on the sheet (SVG from paths in
// sheet mm), and what it means. Point counts are in "Points", group colours in "Groups".
// Collapsed or expanded is remembered in the browser; on a narrow screen it is collapsed by default.
// The legend is part of the drawing: its title is in the project language, like its rows.
// onBox reports where it ends on the canvas (folded too, null when gone): the sheet fits the
// drawing beside or below it instead of under it (engine/sheet/fit.ts).

import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { symbolBox, viewBoxOf } from "@/engine/sheet/legend";
import { NARROW_PX } from "@/shared/consts";
import { cx } from "@/shared/cx";
import { refreshPalette, remember, remembered, sheetColor } from "@/shared/palette";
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
  const [open, setOpen] = useState(() => (remembered(KEY) ?? (window.innerWidth > NARROW_PX ? "open" : "closed")) === "open");
  useView((s) => s.themeTick);  // the theme changed: recolour the icons
  const node = useRef<HTMLDivElement>(null);
  const report = useRef(onBox);
  report.current = onBox;
  const shown = entries.length > 0;
  useEffect(() => {
    const el = node.current;
    if (!el) return;
    const measure = () => report.current?.({ right: el.offsetLeft + el.offsetWidth, bottom: el.offsetTop + el.offsetHeight });
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => { ro.disconnect(); report.current?.(null); };
  }, [shown]);
  if (!shown) return null;
  refreshPalette();
  const toggle = () => { setOpen(!open); remember(KEY, open ? "closed" : "open"); };
  return (
    <div ref={node} className={cx(css.legend, open && css.open)} role="group" aria-label={title}>
      <button type="button" className={css.head} aria-expanded={open} onClick={toggle}>
        <span className={css.chevron} aria-hidden="true">{open ? "▾" : "▸"}</span>
        {title}
      </button>
      {open && (
        <ul className={css.rows}>
          {entries.map((e) => (
            <li key={e.key}>
              <Symbol items={e.items} stage={stage} />
              <span>{e.text}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// Icon from the sheet: lines get one width on screen, fills (text on the panel) stay as they are
function Symbol({ items, stage }: { items: Item[]; stage?: string }) {
  return (
    <svg className={css.icon} viewBox={viewBoxOf(symbolBox(items))} preserveAspectRatio="xMidYMid meet" aria-hidden="true">
      {items.map((it, i) => it.k === "f"
        ? <path key={i} d={it.d} fill={sheetColor(it, stage)} />
        : <path key={i} d={it.d} fill="none" stroke={sheetColor(it, stage)} strokeWidth={STROKE_PX}
                vectorEffect="non-scaling-stroke" strokeLinecap="round" strokeLinejoin="round" />)}
    </svg>
  );
}
