// Where a junction box stands, at the top of its pinned hint (BoxScheme): a line with the surface
// and the room ("On the ceiling · Kitchen"), a line with the binding as of the fixing rows
// ("X 1450 mm from wall 1.A · Y 300 mm from wall 1.B") and a sketch of the room — its outline, the
// box and the two dimension lines from those walls. Not to scale with the sheet: the room is
// fitted into the hint (place.ts). Data — key place of the box card (docs/epd-format.md)

import { useTranslation } from "react-i18next";
import { cx } from "@/shared/cx";
import type { BoxPlace as Place } from "@/shared/types";
import { fromText } from "@/widgets/FixingBinding/binding";
import { sketch } from "./place";
import css from "./BoxPlace.module.scss";

interface Props {
  place: Place;
  label: string;  // "К1"
}

export function BoxPlace({ place, label }: Props) {
  const { t } = useTranslation();
  const surface = t(`tip.box.place.surface.${place.surface}`, { wall: place.wall ?? "" });
  const head = t("tip.box.place.head", { surface, room: place.room });
  const at = t("tip.box.place.at", {
    x: Math.round(place.x), fx: fromText(t, place.x_from), y: Math.round(place.y), fy: fromText(t, place.y_from),
  });
  const g = sketch(place);
  const { centre: c } = g;
  return (
    <section className={css.place} aria-label={t("tip.box.place.aria", { label, text: `${head}. ${at}` })}>
      <p className={css.head}>{head}</p>
      <p className={css.at}>{at}</p>
      <svg className={css.sketch} width={g.w} height={g.h} viewBox={`0 0 ${g.w} ${g.h}`} aria-hidden="true">
        <polygon className={css.room} points={g.outline} />
        <path className={css.dim} d={`M${g.left} ${c.y}H${c.x}M${c.x} ${g.bottom}V${c.y}`} />
        <text className={css.num} x={g.xNum.x} y={g.xNum.y} textAnchor={g.xNum.anchor} dominantBaseline={g.xNum.base}>{Math.round(place.x)}</text>
        <text className={css.num} x={g.yNum.x} y={g.yNum.y} textAnchor={g.yNum.anchor} dominantBaseline={g.yNum.base}>{Math.round(place.y)}</text>
        {place.x_from && <text className={css.code} x={g.left - 4} y={c.y}>{place.x_from}</text>}
        {place.y_from && <text className={cx(css.code, css.below)} x={c.x} y={g.bottom + 4}>{place.y_from}</text>}
        <rect className={css.box} x={g.box.x} y={g.box.y} width={g.box.s} height={g.box.s} />
      </svg>
    </section>
  );
}
