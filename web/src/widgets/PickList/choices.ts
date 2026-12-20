// A row of the chooser (PickList): what the build says about the line. Nothing is worked out here,
// only looked up, in this order:
// - a cable of a junction box (the "box" of a box card: its feed or one of its cables out) — as a
//   row of the box scheme (BoxScheme): the point number on a plate of the group colour, "К1 → where",
//   group, cable and length;
// - a lane of a ceiling view (the "ceilings" lines of the page) — "from → to" with the point
//   numbers, its group, colour, cable and length;
// - anything else — the card title (its short one when the build gives it) and the group from the
//   "groups" key of the page, with the colour of its "Groups" table row.

import { briefCard, type PageIndex } from "@/shared/page";
import type { BoxBranch, Page } from "@/shared/types";

export interface Choice {
  key: string;
  name: string;               // what the line runs between
  title: string;              // the full title of its card (a tooltip of the row)
  group: string | null;
  mark: string | null;        // cable, as in the estimate
  length: number | null;      // m
  color: string | null;       // group colour
  branch: BoxBranch | null;   // the badge of its target: a point number or a box
}

// The group of a line on the wiring sheet: the "groups" key of the page
function groupOf(page: Page, key: string): string | null {
  for (const [g, keys] of Object.entries(page.groups ?? {})) if (keys.includes(key)) return g;
  return null;
}

// The cable as a junction box knows it: one of its cables out, or its feed (the target is the box)
// (a cable from box to box is both: the box it leaves names it, as on that box's scheme)
function boxCable(index: PageIndex, key: string): { name: string; branch: BoxBranch } | null {
  const boxes = Object.entries(index.objects ?? {}).flatMap(([k, card]) => (card.box ? [[k, card.box] as const] : []));
  for (const [, box] of boxes) {
    const out = box.out.find((c) => c.key === key);
    if (out) return { name: `${box.label} → ${out.to}`, branch: out };
  }
  for (const [boxKey, box] of boxes) {
    const feed = box.in;
    if (feed?.key === key) {
      const branch: BoxBranch = { key, group: feed.group, mark: feed.mark, length_m: feed.length_m,
                                  to: box.label, to_key: boxKey, kind: "box", point_type: null, number: null };
      return { name: `${feed.from} → ${box.label}`, branch };
    }
  }
  return null;
}

export function choiceOf(key: string, index: PageIndex, page: Page, colors: Record<string, string>, cables: boolean): Choice {
  const full = index.card(key);
  const title = full.title;
  const cable = boxCable(index, key);
  if (cable) {
    const { branch } = cable;
    return { key, name: cable.name, title, group: branch.group, mark: branch.mark, length: branch.length_m, color: colors[branch.group] ?? null, branch };
  }
  const lane = page.ceilings?.flatMap((c) => c.lines).find((l) => l.key === key);
  if (lane) {
    return { key, name: `${lane.from} → ${lane.to}`, title, group: lane.group, mark: lane.mark, length: lane.length / 1000,
             color: lane.color ?? colors[lane.group] ?? null, branch: null };
  }
  const short = cables ? full.brief ?? full : briefCard(key, full);
  const group = groupOf(page, key);
  return { key, name: short.title, title, group, mark: null, length: null, color: group ? colors[group] ?? null : null, branch: null };
}
