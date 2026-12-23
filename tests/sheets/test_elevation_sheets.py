"""Elevations sheets (sheets/elevation_sheets.py): a wall as its view, table and legend, its scale
on a tab of its own; a ceiling's scale and parts on the tabs of a room file."""

from __future__ import annotations

from collections.abc import Callable

from floorplan_engine.drawing.titleblock import format_candidates
from floorplan_engine.drawing.wall_table import wall_links
from floorplan_engine.electrical.elevation_views import electrical_walls
from floorplan_engine.electrical.elevations import wall_elevations
from floorplan_engine.electrical.wiring import box_wiring
from floorplan_engine.model.scale import DEFAULT_SCALE, drawing_scale
from floorplan_engine.sheets.elevation_sheets import (
    CEILING_SCALE,
    MAX_PARTS,
    WALL_SCALES,
    CeilingKit,
    cable_looks,
    ceiling_fit,
    ceiling_kit,
    electrical_elevations_spec,
    page_size,
    view_blocks,
    wall_blocks,
    wall_fit,
)
from floorplan_engine.sheets.layout import Panel, paginate
from floorplan_engine.sheets.room_files import wall_papers
from floorplan_engine.validation.plan import validate_plan
from tests.conftest import make_plan
from tests.electrical.test_elevations import DOOR, WALLS, _elec

A3 = ("A3", 420.0, 297.0)
A3P = ("A3", 297.0, 420.0)
A2 = ("A2", 594.0, 420.0)
A2P = ("A2", 420.0, 594.0)


def _wall(length: float, height: float = 2700) -> Callable[[float], list[Panel]]:
    def blocks(scale: float) -> list[Panel]:
        return [
            Panel(length / scale, height / scale, lambda psp, at: None),
            Panel(90, 60, lambda psp, at: None),
        ]

    return blocks


def test_a_wall_gets_the_largest_scale_that_fits_one_page() -> None:
    width, height = page_size(A3)
    assert 340 < width < 420 and 150 < height < 297
    assert wall_fit(_wall(1500, 1500), [A3]) == (10, A3)  # a low short wall: 150×150 + the table
    assert wall_fit(_wall(3000), [A3]) == (20, A3)  # 2,7 m high does not fit 1:10 on A3
    assert wall_fit(_wall(6500), [A3]) == (25, A3)  # 260 + 90 > the page at 1:20
    assert wall_fit(_wall(12000), [A3]) == (WALL_SCALES[-1], A3)  # none fits: the smallest
    assert wall_fit(_wall(6500), [A2]) == (20, A2)  # larger paper, larger wall


def test_a_wall_takes_the_smallest_paper_of_its_largest_scale() -> None:
    """The bug of 2026-12-23: a room file on A2 (a big ceiling) had a 2,95 m wall at 1:20 in a
    quarter of the sheet — at 1:10 it is taller than the strip above the title block on A2
    landscape. Now its tab turns to A2 portrait at 1:10; a wall 1:10 fits nowhere takes the
    smallest paper at 1:20, not the file's large one."""
    papers = wall_papers(format_candidates("auto"), A2)
    assert papers == [A3, A3P, A2, A2P]
    tall = 3200  # 320 mm at 1:10, as 2,95 m with the title and the chains
    assert page_size(A2)[1] < tall / 10 < page_size(A2P)[1]
    assert wall_fit(_wall(2300, tall), papers) == (10, A2P)
    assert wall_fit(_wall(4000, tall), papers) == (20, A3)  # 1:10 is wider than A2 portrait
    assert wall_fit(_wall(1500, 1500), papers) == (10, A3)
    assert wall_fit(_wall(12000), papers) == (25, A2)  # 1:25 on A2 landscape only
    assert wall_fit(_wall(20000), papers) == (25, A2P)  # fits nowhere: the larger paper


def test_the_wall_papers_go_from_the_smallest_landscape_to_the_files() -> None:
    auto = format_candidates("auto")
    assert wall_papers(auto, A3) == [A3, A3P]
    assert wall_papers(auto, A2P) == [A3, A3P, A2, A2P]
    assert wall_papers(format_candidates("A2"), A2) == [A2, A2P]
    assert wall_papers(format_candidates("A4"), ("A4", 210.0, 297.0)) == [("A4", 210.0, 297.0)]


def test_a_wall_is_its_view_its_table_and_its_legend() -> None:
    plan = make_plan(WALLS, [DOOR])
    _, contours = validate_plan(plan)
    wall = {"room": "r", "wall": "w2"}
    elec = _elec(
        [
            {**wall, "id": "s1", "type": "socket", "offset": 1000, "height": 300, "group": "QF2"},
            {**wall, "id": "k1", "type": "switch", "offset": 2000, "height": 900, "group": "QF1"},
        ]
    )
    with drawing_scale(DEFAULT_SCALE):
        wiring = box_wiring(plan, contours, elec)
        assert wiring is not None
        walls = electrical_walls(wall_elevations(plan, contours, elec, wiring))
        (e,) = [x for x in walls if x.wall == "w2"]
        looks, layers = cable_looks(plan, elec, wiring)
        links = wall_links(elec, wiring, "ru")
        blocks = wall_blocks(e, 20, "ru", looks, layers, links)
        assert len(blocks) == 3  # the view, the table of its two points, the legend
        assert blocks[0].width > blocks[2].width
        assert blocks[1].split is not None  # a table splits by rows
        spec = electrical_elevations_spec(plan, contours, elec, wiring, walls)
    assert spec is not None


def _kit() -> CeilingKit:
    """The ceiling of the WALLS room of tests/electrical/test_ceilings.py (4 × 3 m, a few lines)."""
    from tests.electrical.test_ceilings import DOOR as ROOM_DOOR
    from tests.electrical.test_ceilings import WALLS as ROOM_WALLS
    from tests.electrical.test_ceilings import _elec as room_elec
    from tests.electrical.test_ceilings import _points

    plan = make_plan(ROOM_WALLS, [ROOM_DOOR])
    _, contours = validate_plan(plan)
    elec = room_elec(_points())
    wiring = box_wiring(plan, contours, elec)
    assert wiring is not None
    _, layers = cable_looks(plan, elec, wiring)
    return ceiling_kit(plan, contours, elec, wiring, layers)


def test_a_ceiling_is_whole_at_1_20_then_whole_at_the_sets_then_in_parts() -> None:
    """The ceiling of a room file: whole at 1:20 on the smallest paper it fits one page of; else
    whole at the set's scale (1:25); else, if the drawing alone does not fit a page at 1:20, in
    the fewest parts at 1:20, every part on one page of the same paper; else — None."""
    with drawing_scale(DEFAULT_SCALE):
        kit = _kit()
        [view] = kit.views
        papers = format_candidates("auto")
        fit = ceiling_fit(kit, view, papers)
        assert fit is not None
        scale, paper, tabs = fit
        assert (scale, len(tabs)) == (CEILING_SCALE, 1) and paper == A3P  # 232 mm wide at 1:20
        assert tabs[0][0].width == view_blocks(kit, view, CEILING_SCALE)[0].width
        # On A3 landscape 1:20 is too tall beside the legend, 1:25 fits whole
        fit = ceiling_fit(kit, view, [A3])
        assert fit is not None and fit[0] == DEFAULT_SCALE and len(fit[2]) == 1
        # Low: the drawing alone is taller than the page at 1:20 and too wide with its legend at
        # 1:25; the parts at 1:20 fit
        low = ("T", 430.0, 245.0)
        fit = ceiling_fit(kit, view, [low])
        assert fit is not None
        scale, paper, tabs = fit
        assert scale == CEILING_SCALE and paper == low and 2 <= len(tabs) <= MAX_PARTS
        for blocks in tabs:
            pages = paginate(blocks, *page_size(low))
            assert pages is not None and len(pages) == 1
        # The drawing fits a page at 1:20, only its legend does not: no parts, page by page
        assert ceiling_fit(kit, view, [("T", 305.0, 305.0)]) is None
        # Too small for any number of parts
        assert ceiling_fit(kit, view, [("A5", 210.0, 148.0)]) is None
