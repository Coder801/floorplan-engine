// Drawing of a cable pass (key sleeves of a pass card), in its pinned hint: the sleeves face-on,
// to scale by their Ø (layout.PX_MM), each with its number and Ø and the cables inside as glyphs
// of the group colour (flat power, round low voltage, to no scale: the card carries no cable
// sizes), the gap filled with foam; below — the cut through the wall: the sleeve through the
// wall, sticking out out_mm on each side, with the wall thickness and the sleeve length. A cable
// under the cursor lights its line on the sheet, as the rows of BoxScheme do

import { useTranslation } from "react-i18next";
import { cableMark } from "@/shared/cable";
import { cx } from "@/shared/cx";
import type { PassSleeves } from "@/shared/types";
import { Text } from "@/ui/Text";
import { useCableLight } from "@/widgets/CableLine/light";
import { CUT_H, type Glyph, sleeveFace, wallCut } from "./layout";
import css from "./PassScheme.module.scss";

interface Props {
  sleeves: PassSleeves;
  colors?: Record<string, string>;   // group → colour (shared/page.ts, groupColors)
}

const CUT_W = 240;  // px: width of the cut through the wall
const SLEEVE_H = 18;  // px: the sleeve in the cut, not to scale across

// A dimension line with ticks at its ends
const dim = (x0: number, x1: number, y: number) => (
  <path className={css.dim} d={`M${x0} ${y}H${x1}M${x0} ${y - 3}v6M${x1} ${y - 3}v6`} />
);

export function PassScheme({ sleeves, colors = {} }: Props) {
  const { t } = useTranslation();
  const { light, on } = useCableLight();
  const faces = sleeves.items.map(sleeveFace);
  const cut = wallCut(sleeves, CUT_W);
  const length = sleeves.wall_mm + 2 * sleeves.out_mm;
  const glyph = (g: Glyph, i: number, mark: string) => {
    const lit = on(g.key);
    const style = { fill: colors[g.group] ?? undefined };
    const common = {
      className: cx(css.cable, sleeves.circuit === "low" && css.low, lit && css.on), style,
      onPointerEnter: () => light([g.key]), onPointerLeave: () => light(null),
    };
    return (
      <g key={i}>
        <title>{`${g.group} · ${cableMark(mark)}`}</title>
        {g.shape === "flat"
          ? <rect {...common} x={g.x - g.w / 2} y={g.y - g.h / 2} width={g.w} height={g.h} rx={g.h / 2} />
          : <circle {...common} cx={g.x} cy={g.y} r={g.w / 2} />}
      </g>
    );
  };
  const marks = new Map(sleeves.items.flatMap((s) => s.cables.map((c) => [c.key, c.mark] as const)));

  return (
    <div className={css.scheme} role="group" aria-label={t("tip.pass.aria", { n: sleeves.items.length })}>
      <Text size="caps" tone="muted">{t("tip.pass.front")}</Text>
      <ul className={css.faces}>
        {sleeves.items.map((s, k) => {
          const f = faces[k], box = 2 * f.r + 2;
          return (
            <li key={k} className={css.face}>
              <svg width={box} height={box} viewBox={`${-box / 2} ${-box / 2} ${box} ${box}`}>
                <circle className={css.pipe} r={f.r} />
                <circle className={css.foam} r={f.ri} />
                {f.glyphs.map((g, i) => glyph(g, i, marks.get(g.key) ?? ""))}
              </svg>
              <span className={css.caption}>{t("tip.pass.sleeve", { n: k + 1, d: s.d })}</span>
            </li>
          );
        })}
      </ul>
      {cut && (
        <>
          <Text size="caps" tone="muted">{t("tip.pass.side")}</Text>
          <svg className={css.cut} width={CUT_W} height={CUT_H + 34} viewBox={`0 -16 ${CUT_W} ${CUT_H + 34}`}
               role="img" aria-label={t("tip.pass.cutAria", { wall: sleeves.wall_mm, length })}>
            <defs>
              <pattern id="pass-hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                <line className={css.hatch} x1="0" y1="0" x2="0" y2="6" />
              </pattern>
            </defs>
            <rect className={css.wall} x={cut.wall[0]} y={0} width={cut.wall[1] - cut.wall[0]} height={CUT_H} fill="url(#pass-hatch)" />
            <rect className={css.tube} x={cut.sleeve[0]} y={(CUT_H - SLEEVE_H) / 2} width={cut.sleeve[1] - cut.sleeve[0]} height={SLEEVE_H} />
            <rect className={css.foam} x={cut.wall[0]} y={(CUT_H - SLEEVE_H) / 2 + 3} width={cut.wall[1] - cut.wall[0]} height={SLEEVE_H - 6} />
            {/* wall thickness above, sleeve length below */}
            {dim(cut.wall[0], cut.wall[1], -8)}
            <text className={css.num} x={(cut.wall[0] + cut.wall[1]) / 2} y={-11}>
              {t(sleeves.wall_assumed ? "tip.pass.wallAssumed" : "tip.pass.wall", { mm: sleeves.wall_mm })}
            </text>
            {dim(cut.sleeve[0], cut.sleeve[1], CUT_H + 8)}
            <text className={css.num} x={CUT_W / 2} y={CUT_H + 19}>{t("tip.pass.length", { mm: length })}</text>
          </svg>
        </>
      )}
      <Text size="small" tone="muted">
        {[t("tip.pass.out", { mm: sleeves.out_mm }), t("tip.pass.foam"), t("tip.pass.scale")].join(" · ")}
      </Text>
    </div>
  );
}
