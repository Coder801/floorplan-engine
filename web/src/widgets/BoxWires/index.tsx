// Core joints of a junction box, in a Modal ("Details" in BoxScheme): an illustration — the box in
// the proportions of the real one (every box square-cornered) with its label and size,
// cables coming in from its edges as grey sheath bands labelled with where they go and their
// cable, cores in their colours (yellow-green striped, heat shrink a cuff of its colour) meeting
// in crimp sleeves with a numbered role, spare cores a short tail with a cap (layout.ts, not to
// scale) — and below it the same in steps: what to mark, what to join into each sleeve, what to
// insulate. The data is the build's (key wires of the box, BoxScheme/wires.ts). With the cards of
// the page (cards) a cable of the illustration is a button: it shows the route of that cable
// from the panel (CableRoute) in the same dialog, and a box on the route — its joints; "Back"
// returns. The dialog opens on a box (from BoxScheme) or on a route (route: the "Route from the
// panel" of a pinned line, point or box in Tip)

import { useId, useState, type KeyboardEvent, type MouseEvent } from "react";
import { useTranslation } from "react-i18next";
import { cableMark, cableParts } from "@/shared/cable";
import { cx } from "@/shared/cx";
import type { BoxData, CoreColor, ObjectCard } from "@/shared/types";
import { Button } from "@/ui/Button";
import { Heading } from "@/ui/Heading";
import { Modal } from "@/ui/Modal";
import { Stack } from "@/ui/Stack";
import { Text } from "@/ui/Text";
import { readWires, type WireList } from "@/widgets/BoxScheme/wires";
import { cableText, nodeText, shortText, stepsText } from "@/widgets/BoxScheme/words";
import { CableRoute } from "@/widgets/CableRoute";
import { cableRoute } from "@/widgets/CableRoute/route";
import { wiresLayout, type CoreGeom } from "./layout";
import css from "./BoxWires.module.scss";

// What the dialog shows: the joints of a box or the route to an object (wire:, point:, box:)
export type WiresView = { kind: "box"; box: BoxData } | { kind: "route"; key: string };

interface Props {
  start: WiresView;
  colors?: Record<string, string>;  // group → colour: the stripe of the group on a sheath
  cards?: Record<string, ObjectCard>;  // the cards of the page: the routes; none — no routes
  brief?: boolean;                  // the simple interface mode: the route without cables and lengths
  onClose: () => void;
}

const CORE_CLASS: Record<CoreColor, string> = {
  brown: css.brown, blue: css.blue, yellow_green: css.yellowGreen, black: css.black, grey: css.grey,
};
const NAME_MAX = 22;  // characters of a label: a long point name is cut
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const clip = (s: string) => (s.length > NAME_MAX ? `${s.slice(0, NAME_MAX - 1)}…` : s);
// The Tip under the dialog keeps the focus on the sheet by cancelling mousedown: not in here
const keep = (ev: MouseEvent) => ev.stopPropagation();

export function BoxWires({ start, colors = {}, cards, brief = false, onClose }: Props) {
  const { t } = useTranslation();
  const title = useId();
  const [stack, setStack] = useState<WiresView[]>([start]);
  const at = stack[stack.length - 1];
  const push = (v: WiresView) => setStack((s) => [...s, v]);
  const route = at.kind === "route" && cards ? cableRoute(cards, at.key) : null;
  const list = at.kind === "box" ? readWires(at.box) : null;
  // A cable of the illustration opens its route, if the page has one
  const routeOf = (cable: string) => (cards && cableRoute(cards, cable) ? () => push({ kind: "route", key: cable }) : null);

  return (
    <Modal size="lg" labelledBy={title} onClose={onClose}>
      <div className={css.body} onMouseDown={keep}>
        {route ? (
          <>
            <Heading level={2} id={title}>
              {t("tip.route.title", { from: route.nodes[0].name, to: route.nodes[route.nodes.length - 1].name })}
            </Heading>
            <Text size="small" tone="muted">{t("tip.route.lead")}</Text>
            <CableRoute route={route} colors={colors} brief={brief}
                        onPick={(cable) => push({ kind: "route", key: cable })}
                        onBox={(box) => push({ kind: "box", box })} />
          </>
        ) : at.kind === "box" && list ? (
          <Joints box={at.box} list={list} colors={colors} title={title} routeOf={routeOf} />
        ) : (
          <Heading level={2} id={title}>{t("tip.route.none")}</Heading>
        )}
        <Stack direction="row" gap={2}>
          <Button variant="primary" onClick={onClose}>{t("tip.wires.dialog.close")}</Button>
          {stack.length > 1 && <Button onClick={() => setStack((s) => s.slice(0, -1))}>{t("tip.route.back")}</Button>}
        </Stack>
      </div>
    </Modal>
  );
}

interface JointsProps {
  box: BoxData;
  list: WireList;
  colors: Record<string, string>;
  title: string;
  routeOf: (cable: string) => (() => void) | null;
}

// The joints of one box: the illustration and the steps
function Joints({ box, list, colors, title, routeOf }: JointsProps) {
  const { t } = useTranslation();
  const g = wiresLayout(box, list);
  const steps = stepsText(t, list);
  const group = (cable: string) => (box.in?.key === cable ? box.in.group : box.out.find((c) => c.key === cable)?.group);
  const linked = g.cables.some((c) => routeOf(c.line));

  const core = (c: CoreGeom, i: number) => (
    <g key={`${c.cable}|${c.color}|${i}`} data-core={`${c.cable}|${c.color}`}>
      <path className={cx(css.edge, c.color === "black" && css.dark)} d={c.d} />
      <path className={cx(css.core, CORE_CLASS[c.color])} d={c.d} />
      {c.color === "yellow_green" && <path className={css.stripes} d={c.d} />}
      {c.cuff && <path className={cx(css.cuff, CORE_CLASS[c.remark!])} d={`M${c.cuff[0]} ${c.cuff[2]}H${c.cuff[1]}`} />}
      {c.node == null && <circle className={cx(css.cap, !c.spare && css.loose)} cx={c.end[0]} cy={c.end[1]} r={4} />}
    </g>
  );

  return (
    <>
      <Heading level={2} id={title}>{t("tip.wires.dialog.title", { label: box.label })}</Heading>
      <Text size="small" tone="muted">{t("tip.wires.dialog.lead")}{linked && ` ${t("tip.route.hint")}`}</Text>
      {/* With cables to press the picture is a group: an img hides its children from a screen reader */}
      <svg className={css.art} viewBox={`0 0 ${g.w} ${g.h}`} role={linked ? "group" : "img"}
           aria-label={t("tip.wires.dialog.aria", { label: box.label })}>
        <rect className={css.box} x={g.box.x} y={g.box.y} width={g.box.w} height={g.box.h} />
        <text className={css.boxLabel} x={g.boxLabel.x} y={g.boxLabel.y} textAnchor={g.boxLabel.anchor}>{`${box.label} · ${box.size}`}</text>
        {g.cables.map((c) => c.cores.map(core))}
        {g.cables.map((c) => {
          const { name, mark: line } = cableText(t, box, c.line);
          // A cable of a line of several: its number and its own mark ("cable 2 · 2×1,5")
          const mark = !line || c.part == null ? cableMark(line)
            : t("tip.wires.partMark", { n: c.part, mark: cableMark(cableParts(line)[c.part - 1] ?? line) });
          const stripe = colors[group(c.line) ?? ""];
          const go = routeOf(c.line);
          const press = go ? {
            role: "button", tabIndex: 0, className: css.link, "aria-label": t("tip.route.show", { name }),
            onClick: go, onKeyDown: (ev: KeyboardEvent) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); go(); } },
          } : {};
          return (
            <g key={c.cable} data-cable={c.cable} {...press}>
              {go && <title>{t("tip.route.show", { name })}</title>}
              <rect className={css.sheath} x={c.sheath.x} y={c.sheath.y} width={c.sheath.w} height={c.sheath.h} />
              {stripe && <rect x={c.side === "left" ? c.sheath.x : c.sheath.x + c.sheath.w - 3} y={c.sheath.y} width={3} height={c.sheath.h} style={{ fill: stripe }} />}
              <text className={css.name} x={c.label.x} y={c.label.y - 2} textAnchor={c.label.anchor}>{clip(name)}</text>
              {mark && <text className={css.mark} x={c.label.x} y={c.label.y + 12} textAnchor={c.label.anchor}>{mark}</text>}
            </g>
          );
        })}
        {g.nodes.map((n, i) => (
          <g key={list.nodes[i].id} data-node={i + 1}>
            <rect className={css.sleeve} x={n.rect.x} y={n.rect.y} width={n.rect.w} height={n.rect.h} />
            <text className={css.role} x={n.label.x} y={n.label.y}>{`${i + 1} · ${shortText(t, list.nodes[i])}`}</text>
          </g>
        ))}
      </svg>
      <div className={css.steps}>
        {steps.marks.length > 0 && (
          <section className={css.part}>
            <Heading level={3} size="caps">{t("tip.wires.dialog.marks")}</Heading>
            <ul className={css.list}>{steps.marks.map((m, i) => <li key={i}>{m}</li>)}</ul>
          </section>
        )}
        <section className={css.part}>
          <Heading level={3} size="caps">{t("tip.wires.dialog.steps")}</Heading>
          <ol className={css.list}>
            {steps.joints.map(({ node, text }) => (
              <li key={node.id}>
                <b>{cap(nodeText(t, node))}</b>{node.assumed && <abbr className={css.assumed} title={t("tip.wires.assumed")}>*</abbr>}. {cap(text)}
              </li>
            ))}
          </ol>
        </section>
        {steps.spare.length > 0 && (
          <section className={css.part}>
            <Heading level={3} size="caps">{t("tip.wires.dialog.spare")}</Heading>
            <ul className={css.list}>{steps.spare.map((m, i) => <li key={i}>{m}</li>)}</ul>
          </section>
        )}
        <Text size="small" tone="muted">{t("tip.wires.sleeve")}</Text>
      </div>
    </>
  );
}
