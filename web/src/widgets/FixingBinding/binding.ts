// Words of a fixing binding (key fixing of a card on the rough-in sheet, docs/epd-format.md):
// where to shoot a row, a spot or the clamps of a wall drop, in the interface language. Only the
// numbers and wall codes of the build are put together, nothing is computed from the sheet;
// the card rows of the build (project language) stay as they are

import type { TFunction } from "i18next";
import type { FixingData } from "@/shared/types";

export type FixingKind = "row" | "spot" | "drop";

export const fixingKind = (f: FixingData): FixingKind =>
  (f.surface === "wall" ? "drop" : f.spot ? "spot" : "row");

// The axis a row runs along: "h" (the format also says "x") is along X, "v" ("y") along Y;
// anything else is a slanted piece
export function rowAlong(axis: string | null | undefined): "x" | "y" | null {
  if (axis === "h" || axis === "x") return "x";
  if (axis === "v" || axis === "y") return "y";
  return null;
}

const mm = (v: number | undefined) => String(Math.round(v ?? 0));

// "from wall 1.A", or from the room's edge when the build found no wall there
export const fromText = (t: TFunction, code: string | null | undefined): string =>
  (code ? t("tip.fixing.fromWall", { wall: code }) : t("tip.fixing.fromEdge"));

// An estimate item of a fixing: "gun pad", "conduit clip Ø20", "dowel clamp"; unknown — its key
export function itemName(t: TFunction, key: string): string {
  const [base, d] = key.split(".");
  if (base === "conduit_clip" && d) return t("tip.fixing.item.conduit_clip_d", { d });
  const k = `tip.fixing.item.${base}`;
  return t(k, { defaultValue: key });
}

// The items of a spot, repeats counted: "2 × gun pad", "conduit clip Ø20 + conduit clip Ø25"
export function itemsText(t: TFunction, keys: readonly string[]): string {
  const counts = new Map<string, number>();
  for (const k of keys) counts.set(k, (counts.get(k) ?? 0) + 1);
  return [...counts].map(([k, n]) => (n > 1 ? `${n} × ${itemName(t, k)}` : itemName(t, k))).join(" + ");
}

// The row itself: its axis from a wall, the first fixing, the step and the count
function rowLines(t: TFunction, f: FixingData): string[] {
  const along = rowAlong(f.axis);
  const row = f.row ?? "";
  const out: string[] = [];
  if (along) {
    const across = along === "x" ? "Y" : "X";
    out.push(t("tip.fixing.axis", { row, coord: across, v: mm(f.offset), from: fromText(t, along === "x" ? f.y_from : f.x_from) }));
    out.push(t("tip.fixing.first", { coord: along.toUpperCase(), v: mm(f.first), from: fromText(t, along === "x" ? f.x_from : f.y_from) }));
  } else out.push(t("tip.fixing.slanted", { row }));
  out.push(f.step != null ? t("tip.fixing.step", { v: mm(f.step), n: f.count ?? 0 }) : t("tip.fixing.single"));
  return out;
}

// One spot: where it is, its row, what stands there and how the cables are split on the pads
function spotLines(t: TFunction, f: FixingData): string[] {
  const out = [t("tip.fixing.at", {
    surface: t(`tip.fixing.surface.${f.surface}`), x: mm(f.x), fx: fromText(t, f.x_from), y: mm(f.y), fy: fromText(t, f.y_from),
  })];
  if (f.step != null) out.push(t("tip.fixing.row", { row: f.row ?? "", step: mm(f.step), n: f.count ?? 0 }));
  if (f.items?.length) out.push(itemsText(t, f.items));
  // One pad says nothing new: the items line already has it
  const stacks = f.stacks ?? [];
  if (stacks.length > 1) out.push(t("tip.fixing.pads", { n: stacks.length, split: stacks.map((s) => s.length).join(" + ") }));
  else if (f.lines?.length) out.push(t("tip.fixing.lines", { n: f.lines.length }));
  return out;
}

// A wall drop: the wall, where along it, the heights, the clamps or clips at each height
function dropLines(t: TFunction, f: FixingData): string[] {
  const heights = f.heights ?? [];
  const count = f.count ?? 0;
  const out = [t("tip.fixing.wall", { wall: f.wall ?? "", x: mm(f.x) })];
  if (heights.length) out.push(t("tip.fixing.heights", { list: heights.map(mm).join(", ") }));
  if (f.item && count) out.push(t("tip.fixing.perHeight", { n: count, item: itemName(t, f.item), total: count * heights.length }));
  return out;
}

// The binding of a row, a spot or a wall drop, line by line
export function bindingLines(t: TFunction, f: FixingData): string[] {
  const kind = fixingKind(f);
  return kind === "drop" ? dropLines(t, f) : kind === "spot" ? spotLines(t, f) : rowLines(t, f);
}
