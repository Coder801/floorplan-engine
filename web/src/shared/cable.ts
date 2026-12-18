// Cable marks as people read them, as on the sheets (drawing/wiring_marks.cable_text): "3x1.5" →
// "3×1,5"; a line of several cables (marks joined by "+", decision 2026-12-18) — the same ones
// "2×(2×1,5)", different ones "3×1,5 + 2×1,5". A mark without sizes stays as it is

const JOIN = "+";
const SECTION = /(\d+)\s*[xх×]\s*(\d+(?:[.,]\d+)?)/g;

// The cables of a line by its mark: "3x1.5" → ["3x1.5"], "2x1.5+2x1.5" → two
export const cableParts = (mark: string): string[] =>
  (mark.includes(JOIN) ? mark.split(JOIN).map((p) => p.trim()) : [mark]);

export function cableMark(mark: string): string {
  const parts = cableParts(mark);
  if (parts.length > 1) {
    const texts = parts.map(cableMark);
    return texts.every((x) => x === texts[0]) ? `${texts.length}×(${texts[0]})` : texts.join(" + ");
  }
  return mark.replace(SECTION, (_, n: string, s: string) => `${n}×${s.replace(".", ",")}`);
}
