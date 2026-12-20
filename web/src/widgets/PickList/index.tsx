// Chooser of the lines under the cursor (store.pick): where cables lie side by side or on top of
// each other — a stack on a pad, a shared conduit, a bundle of lanes on a ceiling view — the sheet
// offers all of them, closest first, instead of the first one's hint (engine/sheet/hits.ts).
// At the cursor it only shows them (the first one lit) and says a click chooses; a click or a tap
// holds it at that spot: the pointer can go to it, a row under the cursor or picked with ↑/↓ lights
// its line on the sheet (store.hover), a click or Enter pins that line's hint (onPick, as a click
// on the sheet), Esc or a click outside closes it. Up to MAX_ROWS rows, the rest behind "N more"

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { cableMark } from "@/shared/cable";
import { cx } from "@/shared/cx";
import type { PageIndex } from "@/shared/page";
import { useView, view } from "@/shared/store";
import type { Page } from "@/shared/types";
import { Button } from "@/ui/Button";
import { Dot } from "@/ui/Dot";
import { Text } from "@/ui/Text";
import { CableBadge } from "@/widgets/CableBadge";
import { CableLine } from "@/widgets/CableLine";
import { choiceOf } from "./choices";
import css from "./PickList.module.scss";

export const MAX_ROWS = 6;

interface Props {
  index: PageIndex;
  page: Page;
  colors?: Record<string, string>;  // group colours of the drawing
  onPick: (key: string) => void;     // pin the hint of this object, as a click on it
}

const close = () => view.set({ pick: null, hover: null });

export function PickList({ index, page, colors = {}, onPick }: Props) {
  const { t, i18n } = useTranslation();
  const pick = useView((s) => s.pick);
  const pinned = useView((s) => s.pinned);
  const cables = useView((s) => s.cables);
  const el = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null);
  const [active, setActive] = useState(0);
  const [all, setAll] = useState(false);
  const shown = pick && !pinned ? pick : null;
  const held = !!shown?.held;
  const keys = shown ? (all ? shown.keys : shown.keys.slice(0, MAX_ROWS)) : [];

  // A new spot: the closest line first, the list folded
  useEffect(() => { setActive(0); setAll(false); }, [pick]);
  // A hint pinned from elsewhere (a table row, 3D) ends the choice: it must not come back on ×
  useEffect(() => { if (pinned && pick) view.set({ pick: null }); }, [pinned, pick]);

  const light = (i: number) => {
    setActive(i);
    if (view.get().hover !== keys[i]) view.set({ hover: keys[i] });
  };

  // Held: ↑/↓ go through the rows, Enter pins the lit one, Esc closes; a press outside closes
  useEffect(() => {
    if (!held) return;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") { close(); return; }
      if (ev.key === "Enter") {
        // a focused row button takes Enter itself
        if (el.current?.contains(ev.target as Node)) return;
        ev.preventDefault();
        onPick(keys[active]);
        return;
      }
      if (ev.key !== "ArrowDown" && ev.key !== "ArrowUp") return;
      ev.preventDefault();
      const n = keys.length;
      light((active + (ev.key === "ArrowDown" ? 1 : n - 1)) % n);
    };
    const onDown = (ev: PointerEvent) => { if (!el.current?.contains(ev.target as Node)) close(); };
    window.addEventListener("keydown", onKey);
    window.addEventListener("pointerdown", onDown, true);
    return () => { window.removeEventListener("keydown", onKey); window.removeEventListener("pointerdown", onDown, true); };
  });

  // Right and below the cursor; where it does not fit, on the other side
  useLayoutEffect(() => {
    const node = el.current;
    if (!node || !shown) { setPos(null); return; }
    const box = node.parentElement!.getBoundingClientRect();
    const tw = node.offsetWidth, th = node.offsetHeight, { x, y } = shown;
    setPos({
      left: x + 16 + tw > box.width ? Math.max(x - 16 - tw, 4) : x + 16,
      top: y + 16 + th > box.height ? Math.max(y - 16 - th, 4) : y + 16,
    });
  }, [shown, all]);

  if (!shown) return null;
  const metres = (v: number) => t("tip.box.m", { v: new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 1 }).format(v) });
  const more = shown.keys.length - keys.length;
  return (
    <div ref={el} className={cx(css.pick, held && css.held)} role="group" aria-label={t("pick.aria")}
         style={{ left: pos?.left ?? -9999, top: pos?.top ?? -9999 }}
         // The canvas keeps focus, so Esc and the arrows still reach the sheet after a click here
         onMouseDown={(ev) => ev.preventDefault()}>
      <Text size="caps" tone="muted">{t("pick.title", { count: shown.keys.length })}</Text>
      <ul className={cx(css.rows, !cables && css.brief)}>
        {keys.map((k, i) => {
          const c = choiceOf(k, index, page, colors, cables);
          const meta = cables ? [c.group, c.mark && cableMark(c.mark), c.length != null && metres(c.length)].filter(Boolean).join(" · ") : "";
          const badge = c.branch ? <CableBadge branch={c.branch} color={c.color} /> : <Dot color={c.color ?? undefined} />;
          return (
            <li key={k}>
              <CableLine name={c.name} meta={meta || null} brief={!cables} badge={badge}
                         lit={i === active} onLight={(on) => on && held && light(i)}
                         open={held ? () => onPick(k) : null} label={c.title} />
            </li>
          );
        })}
      </ul>
      {more > 0 && (held
        ? <Button variant="link" size="sm" onClick={() => setAll(true)}>{t("pick.more", { n: more })}</Button>
        : <Text size="small" tone="muted">{t("pick.more", { n: more })}</Text>)}
      {!held && <Text size="small" tone="muted">{t("pick.hint")}</Text>}
    </div>
  );
}
