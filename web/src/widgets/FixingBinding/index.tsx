// Where to shoot a fixing, in a pinned hint on a ceiling (floor) view of the elevations: a row (its
// axis from a wall, the first fixing, the step and the count), a spot (X and Y from the walls,
// what stands there, the cables split on the pads) or a wall drop (the wall, the heights, the
// clamps at each). Words from the fixing data of the card (binding.ts); a wall drop opens its
// wall elevation

import { useTranslation } from "react-i18next";
import type { FixingData } from "@/shared/types";
import { Button } from "@/ui/Button";
import { Heading } from "@/ui/Heading";
import { bindingLines, fixingKind } from "./binding";
import css from "./FixingBinding.module.scss";

interface Props {
  fixing: FixingData;
  onWall?: (key: string) => void;  // open the elevation of a wall drop
}

export function FixingBinding({ fixing, onWall }: Props) {
  const { t } = useTranslation();
  const lines = bindingLines(t, fixing);
  const wall = fixingKind(fixing) === "drop" && fixing.elevation && onWall ? fixing.elevation : null;
  return (
    <section className={css.binding} aria-label={t("tip.fixing.title")}>
      <Heading level={4} muted>{t("tip.fixing.title")}</Heading>
      <ul className={css.lines}>
        {lines.map((line, i) => <li key={i}>{line}</li>)}
      </ul>
      {wall && (
        <Button size="sm" block onClick={() => onWall!(wall)}>{t("tip.fixing.openWall", { wall: fixing.wall ?? "" })}</Button>
      )}
    </section>
  );
}
