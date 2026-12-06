"""Fixture of the Storybook showcase (web/src/pages/Showcase): sheets of a built project for the
landing screenshots, without the database, the API and the title block.

    uv run python scripts/showcase.py projects/vavilovykh-11

Reads out/project.epd and writes web/src/pages/Showcase/fixture/:

- plan.json — the plan sheet without the title block and frame (A-SHEET: the address is there)
  and the room labels: per room its name, area and where each line of its label stands;
- wiring.json — the wiring sheet for 3D and the estimate: the scene, the groups, the estimate
  table and the primitives of its objects (their layers), without labels;
- glyphs.json — outlines of the sheet font (osifont) at cap height 1, so the showcase draws an
  edited room name or area with the same letters as the build.

Text on a sheet is curves (docs/epd-format.md), so the showcase cannot change a string in a
path: it hides the label of an edited room and lays out the new one from these glyphs. A label
line is a TEXT/MTEXT centred on its point (drawing/plan.draw_room_label); its baseline and cap
height are measured here from the build's own outline of the original string.
"""

from __future__ import annotations

import argparse
import json
import re
import string
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ezdxf.fonts import fonts
from ezdxf.npshapes import NumpyPath2d
from ezdxf.path import Curve3To, LineTo, MoveTo

from floorplan_engine.drawing.layers import TEXT_FONT, TEXT_FONT_FAMILY, register_fonts
from floorplan_engine.epd.artifact import read_artifact

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web" / "src" / "pages" / "Showcase" / "fixture"

SHEET_ONLY = {"A-SHEET", "A-VPORT"}  # title block and viewport frame: web/src/shared/consts.ts
AREA_SUFFIX = " м²"  # drawing/plan.draw_room_label
# Every letter a room name or an area may need: Ukrainian, Russian, Latin, digits, signs
CHARSET = "".join(
    sorted(
        set(
            "абвгґдеєжзиіїйклмнопрстуфхцчшщьюяёъыэ"
            + "АБВГҐДЕЄЖЗИІЇЙКЛМНОПРСТУФХЦЧШЩЬЮЯЁЪЫЭ"
            + string.ascii_letters
            + string.digits
            + " ,.-–—:;()/%№²³×+'’«»\"!?&*"
        )
    )
)
TOLERANCE = 0.02  # measured width against the font's, as a share: more — the label is not ours
_TOKEN = re.compile(r"[MLQCZ]|-?\d+(?:\.\d+)?")


@dataclass(frozen=True)
class Box:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0


def _num(v: float) -> str:
    return f"{v:.4f}".rstrip("0").rstrip(".") or "0"


def glyph_path(path: NumpyPath2d) -> str:
    """Outline as an SVG path, Y axis down (as the sheets), at cap height 1."""
    if len(path) == 0:
        return ""

    def xy(v: Any) -> str:
        return f"{_num(v.x)} {_num(-v.y)}"

    parts: list[str] = []
    for sub in path.sub_paths():
        parts.append(f"M{xy(sub.start)}")
        for cmd in sub.commands():
            if isinstance(cmd, MoveTo):
                parts.append(f"M{xy(cmd.end)}")
            elif isinstance(cmd, LineTo):
                parts.append(f"L{xy(cmd.end)}")
            elif isinstance(cmd, Curve3To):
                parts.append(f"Q{xy(cmd.ctrl)} {xy(cmd.end)}")
            else:
                parts.append(f"C{xy(cmd.ctrl1)} {xy(cmd.ctrl2)} {xy(cmd.end)}")
        parts.append("Z")
    return "".join(parts)


def sheet_font() -> Any:
    """The sheet font at cap height 1: the package fonts first, or ezdxf quietly takes another."""
    register_fonts()
    return fonts.make_font(TEXT_FONT, 1.0)


def glyphs() -> dict[str, Any]:
    """Advance and outline of every character of CHARSET; a string is laid out by advances."""
    font = sheet_font()
    base = font.text_width("x")
    out: dict[str, dict[str, Any]] = {}
    for ch in CHARSET:
        out[ch] = {
            "a": round(font.text_width("x" + ch) - base, 5),
            "d": glyph_path(font.text_path(ch)),
        }
    return {"font": TEXT_FONT_FAMILY, "glyphs": out}


def subpaths(d: str) -> list[Box]:
    """Bounding box of each subpath of a fill: control points are close enough for glyphs."""
    boxes: list[Box] = []
    nums: list[float] = []

    def close() -> None:
        if nums:
            xs, ys = nums[0::2], nums[1::2]
            boxes.append(Box(min(xs), min(ys), max(xs), max(ys)))
            nums.clear()

    for tok in _TOKEN.findall(d):
        if tok == "M":
            close()
        elif tok not in "LQCZ":
            nums.append(float(tok))
    close()
    return boxes


def union(boxes: list[Box]) -> Box:
    return Box(
        min(b.x0 for b in boxes),
        min(b.y0 for b in boxes),
        max(b.x1 for b in boxes),
        max(b.y1 for b in boxes),
    )


def split_lines(boxes: list[Box]) -> list[Box]:
    """Two lines of a room label (name above, area below): split at the widest vertical gap."""
    order = sorted(boxes, key=lambda b: (b.y0 + b.y1) / 2)
    gaps = [(order[i + 1].y0 - max(b.y1 for b in order[: i + 1]), i) for i in range(len(order) - 1)]
    _, at = max(gaps)
    return [union(order[: at + 1]), union(order[at + 1 :])]


def place_line(ink: Box, text: str) -> dict[str, float] | None:
    """Where the line stands: centre x, baseline y (sheet, Y down) and cap height, from the ink
    of the build against the ink of the same string at cap height 1. None — it does not match."""
    font = sheet_font()
    unit = font.text_path(text).bbox()
    h = ink.height / (unit.extmax.y - unit.extmin.y)
    if abs(ink.width - h * (unit.extmax.x - unit.extmin.x)) > TOLERANCE * ink.width:
        return None
    left = ink.x0 - h * unit.extmin.x
    return {
        "x": round(left + h * font.text_width(text) / 2, 4),
        "y": round(ink.y0 + h * unit.extmax.y, 4),
        "h": round(h, 5),
    }


def room_labels(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """Rooms of the explication table and their labels on the plan."""
    table = next((t for t in plan.get("tables", []) if any(_room_key(r) for r in t["rows"])), None)
    if table is None:
        return []
    items = {it.get("o"): it for it in plan["items"] if it["l"] == "A-TEXT" and it.get("o")}
    out: list[dict[str, Any]] = []
    for row in table["rows"]:
        key = _room_key(row)
        if key is None or key not in items:
            continue
        name, area = row["cells"][1], row["cells"][2]
        lines = split_lines(subpaths(items[key]["d"]))
        placed = [place_line(lines[0], name), place_line(lines[1], area + AREA_SUFFIX)]
        if None in placed:
            print(
                f"{key}: подпись не совпала со шрифтом — в витрине её не поменять", file=sys.stderr
            )
            continue
        out.append({"key": key, "name": name, "area": area, "lines": placed})
    return out


def _room_key(row: dict[str, Any]) -> str | None:
    return next((k for k in row.get("keys", []) if k.startswith(("room:", "zone:"))), None)


def plan_sheet(page: dict[str, Any]) -> dict[str, Any]:
    keep = ("name", "format", "size", "background", "view", "model", "stage", "tables", "floors")
    sheet = {k: page[k] for k in keep if k in page}
    sheet["items"] = [it for it in page["items"] if it["l"] not in SHEET_ONLY]
    sheet["objects"] = {}
    sheet["labels"] = room_labels(page)
    return sheet


def wiring_sheet(page: dict[str, Any]) -> dict[str, Any]:
    """3D takes the layer of every line, box and point from its primitives on the sheet
    (engine/sheet/drawing.objectLayers): those stay, the labels and the unowned lines go."""
    keep = (
        "name",
        "format",
        "size",
        "background",
        "view",
        "model",
        "stage",
        "estimate",
        "scene",
        "groups",
        "chains",
    )
    sheet = {k: page[k] for k in keep if k in page}
    sheet["items"] = [it for it in page["items"] if it.get("o") and not it["l"].endswith("-TEXT")]
    sheet["objects"] = {}
    return sheet


def export(project: Path, out: Path) -> None:
    epd = project / "out" / "project.epd"
    if not epd.exists():
        sys.exit(f"{epd}: нет артефакта — сначала floorplan-engine build {project}")
    _, pages = read_artifact(epd)
    by_stage = {p.get("stage"): p for p in pages}
    if "plan" not in by_stage or "wiring" not in by_stage:
        sys.exit(f"{project}: нужны листы плана и проводки")
    out.mkdir(parents=True, exist_ok=True)
    files = {
        "plan.json": plan_sheet(by_stage["plan"]),
        "wiring.json": wiring_sheet(by_stage["wiring"]),
        "glyphs.json": glyphs(),
    }
    for name, data in files.items():
        (out / name).write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
        )
    labels = len(files["plan.json"]["labels"])
    where = out.relative_to(ROOT) if out.is_relative_to(ROOT) else out
    print(f"{where}: листы плана и проводки, подписей комнат {labels}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("project", type=Path, help="папка собранного проекта")
    parser.add_argument("--out", type=Path, default=OUT, help="куда писать фикстуру")
    args = parser.parse_args()
    export(args.project, args.out)


if __name__ == "__main__":
    main()
