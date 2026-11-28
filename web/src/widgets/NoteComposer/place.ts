// Where the note field stands: right and below the click, moved back inside the drawing area

import type { NoteDraft } from "@/shared/notes";

export const WIDTH = 300;   // px, as in NoteComposer.module.scss
export const HEIGHT = 220;  // px, about the card with its hint

export function composerPlace(d: Pick<NoteDraft, "x" | "y">, w: number, h: number): { left: number; top: number } {
  const left = Math.max(8, Math.min(d.x + 12, w - WIDTH - 8));
  const top = Math.max(8, Math.min(d.y + 12, h - HEIGHT - 8));
  return { left, top };
}
