// The route of a cable from the panel to the chosen point (route.ts), in the dialog of the box
// joints (BoxWires): a column from the source down — the panel, the cable (group, cable, length)
// on a rail of the group colour, the box with its size, its other cables out as faded forks, the
// next cable, … the target in bold, and the cable of the whole route. Not to scale. A fork opens
// its own route, "Joints" at a box — its joints illustration; the simple interface mode shows only
// where the route runs: no group, cable and lengths

import { useTranslation } from "react-i18next";
import { cableMark } from "@/shared/cable";
import { cx } from "@/shared/cx";
import type { BoxCable, BoxData } from "@/shared/types";
import { Button } from "@/ui/Button";
import { Text } from "@/ui/Text";
import { CableBadge } from "@/widgets/CableBadge";
import type { Route, RouteKind, RouteNode } from "./route";
import css from "./CableRoute.module.scss";

const KIND_CLASS: Record<RouteKind, string | undefined> = { board: css.board, box: undefined, point: css.point, other: css.other };

interface Props {
  route: Route;
  colors?: Record<string, string>;     // group → colour (shared/page.ts, groupColors)
  brief?: boolean;                     // the simple interface mode
  onPick?: (cable: string) => void;    // a fork: show its route
  onBox?: (box: BoxData) => void;      // a box: show its joints (only boxes with them)
}

export function CableRoute({ route, colors = {}, brief = false, onPick, onBox }: Props) {
  const { t, i18n } = useTranslation();
  const metres = (v: number) => t("tip.box.m", { v: new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 1 }).format(v) });
  const last = route.nodes.length - 1;

  const node = (n: RouteNode, i: number) => {
    const name = n.number != null ? `№${n.number} ${n.name}` : n.name;
    return (
      <li key={`n${i}`} className={cx(css.node, KIND_CLASS[n.kind], i === last && css.target)} data-node={n.key ?? ""}>
        <span className={css.marker} aria-hidden="true" />
        <span className={css.head}>
          <span className={css.name}>{name}</span>
          {n.size && <span className={css.size}>{n.size}</span>}
          {n.box?.wires && onBox && (
            <Button size="sm" variant="link" onClick={() => onBox(n.box!)}>{t("tip.route.joints")}</Button>
          )}
        </span>
        {n.forks.length > 0 && (
          <ul className={css.forks} aria-label={t("tip.route.forks", { name: n.name })}>
            {n.forks.map((f) => {
              const body = <><CableBadge branch={f} color={colors[f.group] ?? null} small /><span>{f.to}</span></>;
              return (
                <li key={f.key}>
                  {onPick
                    ? <button type="button" className={css.fork} title={t("tip.route.pick", { name: f.to })} aria-label={t("tip.route.pick", { name: f.to })} onClick={() => onPick(f.key)}>{body}</button>
                    : <span className={css.fork}>{body}</span>}
                </li>
              );
            })}
          </ul>
        )}
      </li>
    );
  };
  const cable = (c: BoxCable, i: number) => (
    <li key={`c${i}`} className={css.cable} style={colors[c.group] ? { ["--rail" as string]: colors[c.group] } : undefined}
        data-cable={c.key}>
      <span className={css.rail} aria-hidden="true" />
      {!brief && <span className={css.meta}>{[c.group, cableMark(c.mark), metres(c.length_m)].join(" · ")}</span>}
    </li>
  );

  return (
    <div className={css.route}>
      <ol className={css.chain} aria-label={t("tip.route.aria", { from: route.nodes[0].name, to: route.nodes[last].name })}>
        {!route.fed && <li className={css.unknown}><Text size="small" tone="muted">{t("tip.route.unknown")}</Text></li>}
        {route.nodes.flatMap((n, i) => (i < last ? [node(n, i), cable(route.cables[i], i)] : [node(n, i)]))}
      </ol>
      {!brief && <Text size="small" tone="muted">{t("tip.route.total", { m: metres(route.total_m), n: route.cables.length })}</Text>}
    </div>
  );
}
