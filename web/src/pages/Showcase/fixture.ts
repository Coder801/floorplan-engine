// The fixture of the showcase: sheets of a built project written by scripts/showcase.py (plan
// without the title block, wiring with the 3D scene and the estimate, outlines of the sheet
// font). Raw text parsed here: TypeScript does not infer a type for half a megabyte of JSON.

import type { Glyphs, ShowcasePage } from "./edit";
import glyphsRaw from "./fixture/glyphs.json?raw";
import planRaw from "./fixture/plan.json?raw";
import wiringRaw from "./fixture/wiring.json?raw";

export const plan = JSON.parse(planRaw) as ShowcasePage;
export const wiring = JSON.parse(wiringRaw) as ShowcasePage;
export const glyphs = JSON.parse(glyphsRaw) as Glyphs;
