// The sheet canvas of the preliminary sketch (widgets/SketchPlan): the same drawing, zoom and pan,
// its own layers — points without lines, whatever view the electrical tab is on (views.ts).

import { SheetView } from "./SheetView";
import { sketchLayers } from "./views";

export class SketchView extends SheetView {
  protected override layers() { return sketchLayers(this.drawing, this.page); }
}
