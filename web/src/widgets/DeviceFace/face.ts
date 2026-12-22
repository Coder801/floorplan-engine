// Sizes of a frame drawn from the front, mm. The post pitch and the back box are the mounting
// standard (docs/mounting.md, «Рамка»: 71 mm between post centres; a back box Ø68). The frame
// itself is typical: series differ by a few mm

import type { FramePost } from "./posts";

export const PITCH = 71;
export const FRAME = 86;
export const BOX = 68;

export interface Face {
  width: number;   // frame outside, mm
  height: number;
  centers: number[];  // post centres from the left edge of the frame, mm
}

export function frameFace(posts: FramePost[]): Face {
  const n = Math.max(1, posts.length);
  return {
    width: FRAME + PITCH * (n - 1),
    height: FRAME,
    centers: Array.from({ length: n }, (_, k) => FRAME / 2 + PITCH * k),
  };
}
