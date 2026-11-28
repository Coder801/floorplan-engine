// The route of a cable from its source to the chosen object, by the cards of the page: a junction
// box (key box) and a flush box that joins wires (key splice) list the cable that comes in and
// the cables out. From the chosen cable the walk goes back — the box that sends it, the cable
// that feeds that box, the box before it — up to the panel or to a source with no card (another
// sheet, a low-current cabinet). Each box on the way keeps its other cables out as forks. A
// point is reached by the cable to it, a box by its feed. A cable no card lists (straight from
// the panel to a point) has no route here: it is all on the sheet.

import type { BoxBranch, BoxCable, BoxData, ObjectCard } from "@/shared/types";

export type RouteKind = "board" | "box" | "point" | "other";

export interface RouteNode {
  key: string | null;      // board, box:<id>, point:<id>; null — the source is unknown
  name: string;            // "ЩР", "К1", "Розетка, Кухня"
  kind: RouteKind;
  number: number | null;   // point number on the electrical sheet
  size: string | null;     // box size ("100×100")
  box: BoxData | null;     // the box card: its joints open from the route
  forks: BoxBranch[];      // the other cables out of this node
}

// nodes[i] and nodes[i + 1] are joined by cables[i]; nodes[0] is the source, the last — the target
export interface Route {
  nodes: RouteNode[];
  cables: BoxCable[];
  total_m: number;         // the cables of the route together, m
  fed: boolean;            // the route starts at a known source (the panel or a named one)
}

interface Holder {
  key: string;
  card: ObjectCard;
  in: BoxData["in"];
  out: BoxBranch[];
}

const holders = (cards: Record<string, ObjectCard>): Holder[] =>
  Object.entries(cards).flatMap(([key, card]) => {
    const own = card.box ?? card.splice;
    return own && /^(box|point):/.test(key) ? [{ key, card, in: own.in, out: own.out }] : [];
  });

const kindOf = (key: string | null): RouteKind =>
  key === "board" ? "board" : key?.startsWith("box:") ? "box" : key?.startsWith("point:") ? "point" : "other";

function holderNode(h: Holder, without: string | null): RouteNode {
  const box = h.card.box ?? null;
  return {
    key: h.key, name: box ? box.label : h.card.title, kind: box ? "box" : "point", number: null,
    size: box?.size ?? null, box, forks: h.out.filter((c) => c.key !== without),
  };
}

const branchNode = (b: BoxBranch, target: Holder | undefined): RouteNode => ({
  key: b.to_key, name: b.to, kind: b.kind, number: b.number,
  size: target?.card.box?.size ?? null, box: target?.card.box ?? null, forks: target?.out ?? [],
});

const sourceNode = (name: string, key: string | null): RouteNode => ({
  key, name, kind: kindOf(key), number: null, size: null, box: null, forks: [],
});

// The route to a cable (wire:<id>), a point or a box (box:<id>); null — no card lists it
export function cableRoute(cards: Record<string, ObjectCard>, key: string): Route | null {
  const all = holders(cards);
  const byKey = new Map(all.map((h) => [h.key, h]));
  const outOf = new Map<string, [Holder, BoxBranch]>();
  const inOf = new Map<string, Holder>();
  for (const h of all) {
    for (const b of h.out) if (!outOf.has(b.key)) outOf.set(b.key, [h, b]);
    if (h.in && !inOf.has(h.in.key)) inOf.set(h.in.key, h);
  }

  // The target and the cable that reaches it
  const nodes: RouteNode[] = [];
  const cables: BoxCable[] = [];
  let cable: string | null;
  const self = byKey.get(key);
  if (key.startsWith("wire:")) {
    cable = key;
    const sent = outOf.get(key);
    const fed = inOf.get(key);
    if (sent) nodes.push(branchNode(sent[1], byKey.get(sent[1].to_key)));
    else if (fed) nodes.push(holderNode(fed, null));
    else return null;
  } else if (self?.card.box) {
    // A box: the route to it; its cables out are its forks
    nodes.push(holderNode(self, null));
    cable = self.in?.key ?? null;
  } else {
    const to = [...outOf.values()].find(([, b]) => b.to_key === key);
    if (!to) return null;
    cable = to[1].key;
    nodes.push(branchNode(to[1], self));
  }

  // Back to the source
  let fed = false;
  const seen = new Set<string>();
  while (cable && !seen.has(cable)) {
    seen.add(cable);
    const sent = outOf.get(cable);
    if (sent) {
      const [h, b] = sent;
      cables.push(b);
      nodes.push(holderNode(h, b.key));
      cable = h.in?.key ?? null;
      continue;
    }
    const feed = inOf.get(cable)?.in;
    if (feed) {
      cables.push(feed);
      nodes.push(sourceNode(feed.from, feed.from_key));
      fed = feed.from_key != null || feed.from !== "";
    }
    cable = null;
  }
  if (cables.length === 0) return null;
  nodes.reverse();
  cables.reverse();
  const total = cables.reduce((s, c) => s + c.length_m, 0);
  return { nodes, cables, total_m: Math.round(total * 10) / 10, fed };
}
