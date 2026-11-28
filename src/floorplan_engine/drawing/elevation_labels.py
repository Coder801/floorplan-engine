"""Labels on a wall elevation (elevations.py): a label next to its symbol wherever it is free,
else further out ring by ring with a dashed leader; boxes in sheet mm that labels keep off."""

from __future__ import annotations

from collections.abc import Callable

from floorplan_engine.drawing.layers import MIN_TEXT_MM, TEXT_SMALL_MM, text_width
from floorplan_engine.model.geometry import Vec

Box = tuple[float, float, float, float]  # x0, y0, x1, y1 in sheet mm
ORD_TEXT = TEXT_SMALL_MM  # dimension labels
LABEL_RINGS = 6  # how far a label may go from its symbol, in label heights


def place_label(
    s: str,
    c: Vec,
    half: float,
    taken: list[Box],
    text: Callable[..., None],
    color: int,
    lead: Callable[[Vec, Vec], None] | None = None,
    bounds: Box | None = None,
) -> None:
    """Label next to a symbol: right, left, above or below, wherever is free; if none is, further
    out ring by ring (also the corners), with a dashed leader to the symbol. With bounds (the
    wall) a moved label stays within them."""
    tw, th = text_width(s, ORD_TEXT), max(ORD_TEXT, MIN_TEXT_MM)
    gap = 0.6

    def ring(d: float) -> list[Box]:
        r = half + d
        return [
            (c.x + r, c.y - th / 2, c.x + r + tw, c.y + th / 2),
            (c.x - r - tw, c.y - th / 2, c.x - r, c.y + th / 2),
            (c.x - tw / 2, c.y + r, c.x + tw / 2, c.y + r + th),
            (c.x - tw / 2, c.y - r - th, c.x + tw / 2, c.y - r),
            (c.x + r, c.y + r, c.x + r + tw, c.y + r + th),
            (c.x - r - tw, c.y + r, c.x - r, c.y + r + th),
            (c.x + r, c.y - r - th, c.x + r + tw, c.y - r),
            (c.x - r - tw, c.y - r - th, c.x - r, c.y - r),
        ]

    def free(b: Box) -> bool:
        return not any(_hit(b, t) for t in taken)

    def inside(b: Box) -> bool:
        return bounds is None or (
            b[0] >= bounds[0] and b[1] >= bounds[1] and b[2] <= bounds[2] and b[3] <= bounds[3]
        )

    near = ring(gap)[:4]
    choice = next((b for b in near if free(b) and inside(b)), None)
    if choice is None:
        far = (b for k in range(1, LABEL_RINGS + 1) for b in ring(gap + k * th))
        choice = next((b for b in far if free(b) and inside(b)), None)
        if choice is not None and lead is not None:
            # From the nearest point of the label box to the symbol's edge
            px = min(max(c.x, choice[0]), choice[2])
            py = min(max(c.y, choice[1]), choice[3])
            to = Vec(px, py) - c
            if to.length() > half:
                lead(Vec(px, py), c + to * (half / to.length()))
    if choice is None:
        choice = near[0]
    taken.append(choice)
    text(s, Vec(choice[0], (choice[1] + choice[3]) / 2), color=color)


def _hit(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
