// Cables lying one on another (they share a pad or a stretch of the route): a click on them opens
// the list to pick one, as an open place of sockets and switches lets you pick one symbol. Not on
// hover: on the way to the list the pointer passes other cables (SheetView). It opens at the
// click; a row lights its cable on the sheet, a click selects its line and pins its hint, as a
// click on the sheet does. It closes on a pick, on Esc and on a click elsewhere on the sheet
import { useLayoutEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { briefCard, type PageIndex } from "@/shared/page";
import { useView, view } from "@/shared/store";
import css from "./WirePick.module.scss";

interface Props {
  index: PageIndex;
  colors?: Record<string, string>;  // group colours of the drawing: the swatch of a row
}

const GAP = 12;  // from the pointer to the list, px

export function WirePick({ index, colors }: Props) {
  const { t } = useTranslation();
  const pick = useView((s) => s.wirePick);
  const cables = useView((s) => s.cables);
  const el = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null);

  useLayoutEffect(() => {
    const node = el.current;
    if (!node || !pick) { setPos(null); return; }
    const box = node.parentElement!.getBoundingClientRect();
    const w = node.offsetWidth, h = node.offsetHeight, { x, y } = pick;
    setPos({
      left: x + GAP + w > box.width ? Math.max(x - GAP - w, 4) : x + GAP,
      top: y + GAP + h > box.height ? Math.max(y - GAP - h, 4) : y + GAP,
    });
  }, [pick]);

  if (!pick) return null;
  const choose = (o: string) => {
    const chain = index.chainOf(o);
    view.set({ selected: chain, neighbors: index.neighborsOf(chain), pinned: o, tip: null, wirePick: null, hover: null });
  };
  return (
    <div ref={el} className={css.pick} role="menu" aria-label={t("wirePick.title")}
         style={{ left: pos?.left ?? -9999, top: pos?.top ?? -9999 }}
         onMouseLeave={() => view.set({ hover: null })}
         // The canvas keeps focus, so Esc on the sheet still closes the list
         onMouseDown={(ev) => ev.preventDefault()}>
      <b>{t("wirePick.title")}</b>
      {pick.keys.map((o) => {
        const full = index.card(o);
        const group = index.groupName.get(o);
        return (
          <button key={o} type="button" role="menuitem" className={css.row}
                  onMouseEnter={() => view.set({ hover: o })} onFocus={() => view.set({ hover: o })}
                  onClick={() => choose(o)}>
            <span className={css.swatch} style={{ background: (group && colors?.[group]) || "var(--text)" }} />
            <span>{(cables ? full : briefCard(o, full)).title}</span>
          </button>
        );
      })}
    </div>
  );
}
