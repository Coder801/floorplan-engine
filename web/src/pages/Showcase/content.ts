// What the landing screenshots show, kept in git: changes over the fixture of a built project
// (scripts/showcase.py). An empty change shows the build as it is. The Storybook Controls panel
// tries a change on the fly; what should stay goes here, and `npm run shots` shoots these values.
// Prices are the core studio's price list (docs/free-plan.md, "Prices are not made up"): change
// one only to match that list.

import type { EstimateLine } from "./edit";

export interface ShowcaseContent {
  // Rooms by their key on the plan (room:bedroom, zone:living.1): the name and the area, m²
  rooms: Record<string, { name?: string; area?: string }>;
  estimate: {
    title?: string;
    // Lines by their name in the build: a new name, quantity or price ("—" — no price yet)
    lines: Record<string, Partial<Pick<EstimateLine, "name" | "qty" | "price">>>;
    sections: string[] | null;  // the sections shown; null — all
    pricedOnly: boolean;        // only lines with a price
    notes: boolean;             // the notes under the estimate
    expandable: boolean;        // work lines unfold to their scope (a chevron at the name)
    buttons: boolean;           // Excel and PDF buttons (Excel is the paid plan on the landing)
  };
}

export const CONTENT: ShowcaseContent = {
  rooms: {},
  estimate: {
    lines: {},
    sections: ["Чорнові роботи", "Чистові роботи"],
    pricedOnly: false,
    notes: false,
    expandable: true,
    buttons: false,
  },
};
