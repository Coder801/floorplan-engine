// Box places as the build writes them (epd/box_card.box_places), for the tests and the stories

import type { BoxPlace } from "@/shared/types";

export const place = (over: Partial<BoxPlace> = {}): BoxPlace => ({
  room: "Кухня", surface: "ceiling", wall: null, x: 3750, y: 1350, x_from: "1.A", y_from: "1.D",
  outline: [[0, 0], [0, 3000], [4000, 3000], [4000, 0]], side: 100, ...over,
});

// An L-shaped room, long along Y
export const lPlace = (over: Partial<BoxPlace> = {}): BoxPlace => place({
  room: "Коридор", x: 600, y: 4200, x_from: "3.A", y_from: "3.F",
  outline: [[0, 0], [0, 5200], [1200, 5200], [1200, 1800], [2600, 1800], [2600, 0]], ...over,
});
