// Scheme of a junction box in a pinned hint: the box square with its label, the feed coming down
// from the source on the left and the cables out of it fanning to the right, one row each — point
// number (or a box mark), where it goes, cable and length; a cable of another group shows its
// group. Lines take the group colours of the sheet. A row under the cursor lights its cable and
// target on the sheet (store.lit), a click opens the target (the next box, the point). The simple
// interface mode shows only where the cables go: no group, cable or length. Not to scale: the
// route is on the sheet. Under the fan — the core joints (key wires, wires.ts): a row per sleeve
// with its role and the ends by core colour and point number (a row under the cursor lights its
// cables), the spare cores to insulate and the warnings of the build; "Details" opens the
// illustration (BoxWires; with the cards of the page a cable there shows its route from the
// panel). The simple mode keeps only the count, the warnings and "Details"

import { useState } from "react";
import { useTranslation } from "react-i18next";
import { cableMark } from "@/shared/cable";
import { cx } from "@/shared/cx";
import type { BoxCable, BoxData, CoreRole, ObjectCard } from "@/shared/types";
import { Button } from "@/ui/Button";
import { Text } from "@/ui/Text";
import { BoxWires } from "@/widgets/BoxWires";
import { CableBadge } from "@/widgets/CableBadge";
import { CableLine } from "@/widgets/CableLine";
import { useCableLight } from "@/widgets/CableLine/light";
import { BOX, BOX_L, FAN_MID, fanLayout, IN_X, ROW, ROW_BRIEF, W } from "./fan";
import { readWires, spareCables, type WireEnd, type WireList } from "./wires";
import { endText, markText, nodeText, warningText } from "./words";
import css from "./BoxScheme.module.scss";

interface Props {
  box: BoxData;
  colors?: Record<string, string>;   // group → colour (shared/page.ts, groupColors)
  brief?: boolean;                   // the simple interface mode
  onOpen?: (key: string) => void;    // open the target object (pin its hint)
  canOpen?: (key: string) => boolean;
  cards?: Record<string, ObjectCard>;  // the cards of the page: the routes in "Details"
}

export function BoxScheme({ box, colors = {}, brief = false, onOpen, canOpen, cards }: Props) {
  const { t, i18n } = useTranslation();
  const { light, on } = useCableLight();

  const row = brief ? ROW_BRIEF : ROW;
  const { h, cy, ys } = fanLayout(box.out.length, row);
  const base = box.in?.group ?? box.out[0]?.group ?? null;
  const metres = (v: number) => t("tip.box.m", { v: new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 1 }).format(v) });
  const meta = (c: BoxCable) => [c.group !== base ? c.group : null, cableMark(c.mark), metres(c.length_m)].filter(Boolean).join(" · ");
  const color = (g: string) => colors[g] ?? null;
  // A row lights its cable and target; a click opens the target, if it can be opened
  const lighter = (c: BoxCable, target: string | null) => (yes: boolean) =>
    light(yes ? [c.key, ...(target ? [target] : [])] : null);
  const open = (key: string | null) => (key && onOpen && (canOpen?.(key) ?? true) ? () => {
    light(null);
    onOpen(key);
  } : null);

  const wires = readWires(box);
  const feed = box.in;
  const source = feed && (
    <CableLine source brief={brief} name={feed.from} lit={on(feed.key, feed.from_key)} onLight={lighter(feed, feed.from_key)}
               meta={brief ? null : [feed.group, cableMark(feed.mark), metres(feed.length_m)].join(" · ")}
               open={open(feed.from_key)} label={t("tip.box.open", { name: feed.from })} />
  );

  return (
    <div className={cx(css.scheme, brief && css.brief)} role="group"
         aria-label={t("tip.box.aria", { label: box.label, n: box.out.length })}>
      {source || <span className={css.none}>{t("tip.box.noFeed")}</span>}
      <div className={css.fan} style={{ height: h }}>
        <svg className={css.wires} width={W} height={h} viewBox={`0 0 ${W} ${h}`} aria-hidden="true">
          {feed && (
            <path className={cx(css.wire, on(feed.key, feed.from_key) && css.on)} style={{ stroke: color(feed.group) ?? undefined }}
                  d={`M${IN_X} 0V${cy}H${BOX_L}`} />
          )}
          {box.out.map((c, i) => (
            <path key={c.key} className={cx(css.wire, on(c.key, c.to_key) && css.on)} style={{ stroke: color(c.group) ?? undefined }}
                  d={`M${BOX_L + BOX} ${cy}C${FAN_MID} ${cy} ${FAN_MID} ${ys[i]} ${W} ${ys[i]}`} />
          ))}
          <rect className={css.box} x={BOX_L} y={cy - BOX / 2} width={BOX} height={BOX} />
          <text className={css.label} x={BOX_L + BOX / 2} y={cy}>{box.label}</text>
        </svg>
        <ul className={css.outs}>
          {box.out.map((c) => (
            <li key={c.key}>
              <CableLine brief={brief} name={c.to} meta={brief ? null : meta(c)} badge={<CableBadge branch={c} color={color(c.group)} />}
                         lit={on(c.key, c.to_key)} onLight={lighter(c, c.to_key)}
                         open={open(c.to_key)} label={t("tip.box.open", { name: c.to })} />
            </li>
          ))}
        </ul>
      </div>
      {wires && <Joints box={box} list={wires} colors={colors} brief={brief} light={light} cards={cards} />}
    </div>
  );
}

const ROLE_CLASS: Record<CoreRole, string> = { L: css.l, N: css.n, PE: css.pe, SW: css.sw, T1: css.sw, T2: css.sw, "T1'": css.sw, "T2'": css.sw };
const CORE_CLASS = { brown: css.brown, blue: css.blue, yellow_green: css.yellowGreen, black: css.black, grey: css.grey } as const;
// Heat shrink of this colour on the end: a ring round the core dot
const RING_CLASS = { brown: css.rBrown, blue: css.rBlue, yellow_green: css.rYellowGreen, black: css.rBlack, grey: css.rGrey } as const;

interface JointsProps {
  box: BoxData;
  list: WireList;
  colors: Record<string, string>;
  brief: boolean;
  light: (keys: string[] | null) => void;
  cards?: Record<string, ObjectCard>;
}

// The core joints of the box: a row per sleeve, the spare cores, the warnings and "Details"
function Joints({ box, list, colors, brief, light, cards }: JointsProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const color = (g: string) => colors[g] ?? null;
  // An end: the core colour (with the heat-shrink ring) and where its cable goes
  const end = (e: WireEnd, i: number) => {
    const hint = [endText(t, e), markText(t, e)].filter(Boolean).join(" · ");
    return (
      <span key={i} className={css.end} title={hint} aria-label={hint} role="img">
        <span className={cx(css.core, CORE_CLASS[e.color], e.remark && RING_CLASS[e.remark])} aria-hidden="true" />
        {e.branch ? <CableBadge branch={e.branch} color={color(e.branch.group)} small />
          : <span className={css.feed} aria-hidden="true">{e.feed ? t("tip.wires.in") : e.cable.replace(/^wire:/, "")}</span>}
        {e.part != null && <span className={css.partNo} aria-hidden="true">{e.part}</span>}
      </span>
    );
  };
  const spare = spareCables(list);
  return (
    <div className={css.joints}>
      <Text size="caps" tone="muted">{t("tip.wires.title")}</Text>
      {brief ? <Text size="small" tone="muted">{t("tip.wires.count", { n: list.nodes.length })}</Text> : (
        <ul className={css.nodes}>
          {list.nodes.map((n) => (
            <li key={n.id} className={css.node} onPointerEnter={() => light(n.cables)} onPointerLeave={() => light(null)}>
              <abbr className={cx(css.role, ROLE_CLASS[n.role])} title={t(`tip.wires.role.${n.role}`)}>{n.role}</abbr>
              <span className={css.parts}>
                {n.role !== "L" && n.role !== "N" && n.role !== "PE" && (
                  <span className={css.what}>
                    {nodeText(t, n)}
                    {n.assumed && <abbr className={css.assumed} title={t("tip.wires.assumed")}>*</abbr>}
                  </span>
                )}
                {n.ends.map(end)}
              </span>
            </li>
          ))}
          {list.spare.length > 0 && (
            <li className={css.node} title={t("tip.wires.spareHint")}
                onPointerEnter={() => light(spare)} onPointerLeave={() => light(null)}>
              <span className={css.cap} aria-hidden="true" />
              <span className={css.parts}>
                <span className={css.what}>{t("tip.wires.spare")}</span>
                {list.spare.map(end)}
              </span>
            </li>
          )}
        </ul>
      )}
      {list.warnings.length > 0 && (
        <ul className={css.warnings}>
          {list.warnings.map((w, i) => <li key={i}><Text as="span" size="small" tone="major">{warningText(t, w)}</Text></li>)}
        </ul>
      )}
      <Button size="sm" onClick={() => setOpen(true)}>{t("tip.wires.more")}</Button>
      {open && <BoxWires start={{ kind: "box", box }} colors={colors} cards={cards} brief={brief} onClose={() => setOpen(false)} />}
    </div>
  );
}
