// Ceiling height edited in the viewer (mm): 2 to 4 m, the same limits as in the variant.yaml
// schema (model/schema.py: CEILING_MIN, CEILING_MAX)

export const CEILING_MIN = 2000;
export const CEILING_MAX = 4000;

// Field text → mm, or null if it is not a number from 2000 to 4000 (a comma works as a decimal point)
export function parseCeiling(text: string): number | null {
  const n = Number(text.trim().replace(",", "."));
  return text.trim() && Number.isFinite(n) && n >= CEILING_MIN && n <= CEILING_MAX ? n : null;
}

// A height typed in the chat as a person says it → mm as text, or null: "2900", "2900 мм",
// "2 900", "290 см", "2,9 м", "2.9" (no unit: below 10 is metres, 100 to 400 is centimetres).
// The units are of all three languages (мм/см/м, mm/cm/m)
const SAID = /^(\d+(?:[.,]\d+)?)\s*(мм|mm|см|cm|м|m)?\.?$/i;
const SCALE: Record<string, number> = { мм: 1, mm: 1, см: 10, cm: 10, м: 1000, m: 1000 };

export function typedCeiling(text: string): string | null {
  const said = SAID.exec(text.trim().replace(/(\d)\s+(?=\d{3}\b)/g, "$1"));
  if (!said) return null;
  const n = Number(said[1]!.replace(",", "."));
  const unit = said[2]?.toLowerCase();
  const scale = unit ? SCALE[unit]! : n < 10 ? 1000 : n >= 100 && n <= 400 ? 10 : 1;
  const mm = Math.round(n * scale);
  return parseCeiling(String(mm)) === null ? null : String(mm);
}
