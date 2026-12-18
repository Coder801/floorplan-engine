// Words of the core joints (the list of BoxScheme, the steps of BoxWires): an end — "brown to #3",
// a node — "Key 1 — switch #3", a warning. Interface strings (shared/i18n); the names of points
// and boxes come from the build in the project language

import type { TFunction } from "i18next";
import type { BoxBranch, BoxData } from "@/shared/types";
import type { WireEnd, WireNode, WireList } from "./wires";

// Where a cable goes, short: the point number, the box label, otherwise the point name
export const targetText = (t: TFunction, b: BoxBranch): string =>
  (b.kind === "point" && b.number != null ? t("tip.wires.toN", { n: b.number }) : b.to);

// An end of a line of several cables names its cable: "blue to #5, cable 2"
const withPart = (t: TFunction, e: WireEnd, text: string): string =>
  (e.part == null ? text : t("tip.wires.withPart", { end: text, n: e.part }));

// "brown of the feed", "blue to #3", "brown of the cable to «Socket, Balcony»" (a point without a
// number: its name does not decline); a cable the box does not list — by its key
export const endText = (t: TFunction, e: WireEnd): string => {
  const color = t(`tip.wires.color.${e.color}`);
  if (e.feed) return withPart(t, e, t("tip.wires.endFeed", { color }));
  const b = e.branch;
  if (b?.kind === "point" && b.number == null) return withPart(t, e, t("tip.wires.endNamed", { color, name: t("tip.wires.quoted", { name: b.to }) }));
  return withPart(t, e, t("tip.wires.endTo", { color, to: b ? targetText(t, b) : e.cable.replace(/^wire:/, "") }));
};

// An end in a list of one colour: "feed", "#3", "К2", "cable to «Socket, Balcony»"
const placeText = (t: TFunction, e: WireEnd): string => {
  if (e.feed) return withPart(t, e, t("tip.wires.in"));
  const b = e.branch;
  if (!b) return withPart(t, e, e.cable.replace(/^wire:/, ""));
  return withPart(t, e, b.kind === "point" && b.number == null ? t("tip.wires.toNamed", { name: t("tip.wires.quoted", { name: b.to }) }) : targetText(t, b));
};

// Ends of one colour from this many on are listed by place after the colour once
const SAME_FROM = 3;

// The switch of a key: "switch #3", the point name, or just "switch" when it is not off this box
export const switchText = (t: TFunction, b: BoxBranch | null): string => {
  if (!b) return t("tip.wires.switchAny");
  if (b.kind === "box") return t("tip.wires.switchBox", { box: b.to });
  return b.number != null ? t("tip.wires.switchN", { n: b.number }) : b.to;
};

const isTraveller = (n: WireNode) => n.role !== "L" && n.role !== "N" && n.role !== "PE" && n.role !== "SW";

// Name of a node: "phase" for L, N, PE; "Key 1 — switch #3", "Traveller 1 — switch #8"; a
// traveller with two intermediate switches and more names its pair: "Traveller 1, pair 2"
export function nodeText(t: TFunction, n: WireNode): string {
  if (n.role === "L" || n.role === "N" || n.role === "PE") return t(`tip.wires.role.${n.role}`);
  let what = n.role === "SW"
    ? (n.keys > 1 && n.key != null ? t("tip.wires.key", { key: n.key }) : t("tip.wires.keyOne"))
    : t(n.role.endsWith("'") ? "tip.wires.travelOut" : "tip.wires.travel", { n: n.role.startsWith("T1") ? 1 : 2 });
  if (isTraveller(n) && n.key != null) what = t("tip.wires.pair", { what, key: n.key });
  return n.switchKey ? t("tip.wires.of", { what, switch: switchText(t, n.switchBranch) }) : what;
}

// The short label of a sleeve on the illustration: "L", "key 1", "T1", "T1' (2)" for a pair
export const shortText = (t: TFunction, n: WireNode): string => {
  if (n.role === "SW") return t("tip.wires.short.SW", { key: n.key ?? 1 });
  const role = t(`tip.wires.short.${n.role}`);
  return isTraveller(n) && n.key != null ? t("tip.wires.short.pair", { role, key: n.key }) : role;
};

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

// A point a warning is about: "#7", its name, or "a point not off this box"
const pointText = (t: TFunction, b: BoxBranch | null): string =>
  (!b ? t("tip.wires.pointAny") : b.number != null ? t("tip.wires.toN", { n: b.number }) : t("tip.wires.quoted", { name: b.to }));

// A warning of the build: a known code in words, an unknown one by its code
export function warningText(t: TFunction, w: WireList["warnings"][number]): string {
  switch (w.code) {
    case "switched_elsewhere":
      return w.branch ? cap(t("tip.wires.warn.switched_elsewhere", { switch: switchText(t, w.branch) })) : t("tip.wires.warn.switched_elsewhere_any");
    case "no_light":
    case "cross_needed":
      return cap(t(`tip.wires.warn.${w.code}`, { switch: switchText(t, w.branch) }));
    case "spare_key":
      return cap(t("tip.wires.warn.spare_key", { switch: switchText(t, w.branch), key: w.key ?? 1 }));
    case "unswitched":
    case "many_switches":
    case "too_few_cores":
      return cap(t(`tip.wires.warn.${w.code}`, { point: pointText(t, w.branch) }));
    default:
      return t("tip.wires.warn.other", { code: w.code });
  }
}

// "the heat shrink: brown" — the hint of a marked end
export const markText = (t: TFunction, e: WireEnd): string | null =>
  (e.remark ? t("tip.wires.markHint", { color: t(`tip.wires.color.${e.remark}`) }) : null);

// One sleeve in words: "brown: feed, #3, #5, К2 — into one sleeve" when the ends are many and of
// one colour, otherwise end by end: "black to #3 + brown to #4 — into one sleeve"
export function jointText(t: TFunction, n: WireNode): string {
  const color = n.ends[0]?.color;
  if (n.ends.length >= SAME_FROM && n.ends.every((e) => e.color === color)) {
    return t("tip.wires.stepSame", { color: t(`tip.wires.colorMany.${color}`), ends: n.ends.map((e) => placeText(t, e)).join(", ") });
  }
  return t("tip.wires.step", { ends: n.ends.map((e) => endText(t, e)).join(" + ") });
}

// The steps in words: first the marks, then one step per sleeve, then what to insulate
export function stepsText(t: TFunction, list: WireList) {
  return {
    marks: list.marked.map((e) => t("tip.wires.mark", { end: endText(t, e), color: t(`tip.wires.shrink.${e.remark!}`) })),
    joints: list.nodes.map((n) => ({ node: n, text: jointText(t, n) })),
    spare: list.spare.map((e) => t("tip.wires.insulate", { end: endText(t, e) })),
  };
}

// The cable label on the illustration: where it goes and its cable mark
export function cableText(t: TFunction, box: BoxData, cable: string): { name: string; mark: string } {
  if (box.in?.key === cable) return { name: `${t("tip.wires.in")} · ${box.in.from}`, mark: box.in.mark };
  const b = box.out.find((c) => c.key === cable);
  if (!b) return { name: cable.replace(/^wire:/, ""), mark: "" };
  return { name: targetText(t, b), mark: b.mark };
}
