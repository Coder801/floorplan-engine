// Junction boxes in 3D: a box → the lines that start or end in it. All boxes share one layer, so a
// view of one system (lighting, sockets) shows a box by its lines, as on the sheet (views.objectVisible)
import type { Scene } from "@/shared/types";

export function boxLines(scene: Pick<Scene, "wires" | "boxes">): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  for (const [id, w] of Object.entries(scene.wires)) {
    for (const end of new Set([w.from, w.to])) {
      if (end in scene.boxes) (out[`box:${end}`] ??= []).push(`wire:${id}`);
    }
  }
  return out;
}
