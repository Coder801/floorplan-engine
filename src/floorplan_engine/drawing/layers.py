"""Document styling: layers, colours, line types, text and dimension styles, and text in the
project style (`add_text`).

The model is 1:1 in mm. Text heights and symbol sizes are given "on sheet" and multiplied
by the sheet scale: at 1:50, 2.5 mm on the sheet is 125 mm in the model. The scale is a
build parameter (drawing_scale); the whole set is drawn at one scale.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from pathlib import Path

from ezdxf.colors import int2rgb
from ezdxf.document import Drawing
from ezdxf.entities.insert import Insert
from ezdxf.entities.mtext import MText
from ezdxf.entities.text import Text
from ezdxf.enums import TextEntityAlignment
from ezdxf.filemanagement import new as new_dxf
from ezdxf.fonts import fonts
from ezdxf.layouts.base import BaseLayout

from floorplan_engine.drawing.callouts import readable_angle
from floorplan_engine.drawing.ids import register_app
from floorplan_engine.model.geometry import Vec
from floorplan_engine.model.scale import sheet_scale

DXF_VERSION = "R2018"
INSUNITS_MM = 4

TEXT_STYLE = "OSIFONT"
# osifont (ISO 3098 lettering, LGPL-3 with the font exception, decision 2026-11-28) ships inside
# the package: the preview and the .epd take it from there, while CAD needs the font installed,
# otherwise the program substitutes another one. Text height is the cap height: ezdxf scales a
# TTF so that its capitals are exactly that tall, so sizes in mm keep their look after the
# switch from IBM Plex Sans Light (both have cap height = height; osifont is ~15 % narrower)
TEXT_FONT = "osifont-lgpl3fe.ttf"
TEXT_FONT_FAMILY = "osifont"
# Characters the sheet font lacks, drawn as a stand-in (osifont has no U+2026): applied to the
# finished document (sheet_texts) and to every width measurement (text_width), so both agree.
# The model, estimate and tables keep the original text
SHEET_TEXT_SUBS = {"…": "..."}
FONT_DIR = Path(__file__).resolve().parent / "fonts"
DIM_STYLE = "PLAN"


@cache
def register_fonts() -> None:
    """Register the package fonts (osifont; IBM Plex Sans Condensed of the panel stickers) with
    the ezdxf font manager, once per process."""
    fonts.font_manager.scan_folder(FONT_DIR)


def sheet_text(text: str) -> str:
    """Text as the sheet font draws it: characters it lacks replaced (SHEET_TEXT_SUBS)."""
    for char, stand_in in SHEET_TEXT_SUBS.items():
        text = text.replace(char, stand_in)
    return text


def sheet_texts(doc: Drawing) -> None:
    """Replace the characters the sheet font lacks in every text of the document: TEXT, MTEXT,
    block attributes and attribute definitions in all layouts and blocks (dimension blocks too)."""
    for space in doc.blocks:  # model space and sheets are blocks too
        for e in space:
            if isinstance(e, MText):
                e.text = sheet_text(e.text)
            elif isinstance(e, Text):  # Attrib and AttDef are Text
                e.dxf.text = sheet_text(e.dxf.text)
            elif isinstance(e, Insert):
                for attrib in e.attribs:
                    attrib.dxf.text = sheet_text(attrib.dxf.text)


def text_width(text: str, height: float = 1.0) -> float:
    """Width of one line of text in TEXT_STYLE, mm: from font metrics, not an estimate."""
    register_fonts()
    return float(fonts.make_font(TEXT_FONT, height).text_width(sheet_text(text)))


def wrap(text: str, width: float, height: float) -> list[str]:
    """A string split by words into lines no wider than width (sheet mm, by font metrics); a
    longer word keeps its own line."""
    out: list[str] = []
    for word in text.split():
        if out and text_width(f"{out[-1]} {word}", height) <= width:
            out[-1] = f"{out[-1]} {word}"
        else:
            out.append(word)
    return out or [""]


def add_text(
    msp: BaseLayout,
    text: str,
    at: Vec,
    height_mm: float,
    layer: str,
    angle: float = 0.0,
    align: TextEntityAlignment = TextEntityAlignment.MIDDLE_CENTER,
    color: int | None = None,
    scale: float | None = None,
) -> None:
    """Text in the project style; color is a true color (0xRRGGBB) instead of the layer colour.

    height_mm is the height on the sheet; scale is how many drawing units per sheet mm:
    None means model space (current sheet scale), 1 means on the sheet itself.
    """
    if scale is None:
        scale = sheet_scale()
    attribs: dict[str, object] = {"layer": layer, "style": TEXT_STYLE}
    if color is not None:
        attribs["true_color"] = color
    msp.add_text(
        text,
        height=height_mm * scale,
        rotation=readable_angle(angle),
        dxfattribs=attribs,
    ).set_placement(at.as_tuple(), align=align)


def text_descender(height: float = 1.0) -> float:
    """How far text in TEXT_STYLE goes below its baseline, mm: centred text ("M" alignment) is
    centred on the cap height, so its real extents reach this much lower than height / 2."""
    register_fonts()
    return float(fonts.make_font(TEXT_FONT, height).measurements.descender_height)


CABLE_LINETYPE = "E_CABLE_DASH"
LED_LINETYPE = "E_LED_DASH"
FLOOR_LINETYPE = "W_FLOOR_DASHDOT"
SURFACE_LINETYPE = "P_SURFACE_DASH"  # sewer along the wall above the floor (in a box)
LOW_LINETYPE = "W_LOW_DASH"  # low-voltage cable on the wiring sheet (decision 2026-12-10)
LED_WIRE_LINETYPE = "W_LED_DASHDOTDOT"  # 12 V line from an LED supply in the panel (2026-12-10)
ROW_LINETYPE = "R_ROW_DASH"  # the axis of a row of fixings on the rough-in sheet (2026-12-20)
CUT_LINETYPE = "R_CUT_DASHDOT"  # the cut line of a room fragment on the rough-in (2026-12-20)
# Line type patterns, sheet mm: dash, -gap, ... (a dot is a short dash). Sheet mm, not model mm
# (2026-12-10): a viewport scales a model line type by its scale (AutoCAD with $PSLTSCALE = 1
# and the ezdxf drawing engine of the preview and the .epd alike), so a pattern given in model
# mm came out 25 times longer, metres of dash, and every dashed line read as solid
LINETYPES: dict[str, tuple[str, tuple[float, ...]]] = {
    CABLE_LINETYPE: ("Трасса __ __ __", (6.0, -3.0)),
    LED_LINETYPE: ("LED - - - -", (2.0, -1.0)),
    SURFACE_LINETYPE: ("Над полом у стены — — —", (3.0, -1.2)),
    FLOOR_LINETYPE: ("По полу __ . __ . __", (6.0, -1.5, 0.5, -1.5)),
    LOW_LINETYPE: ("Слаботочка - - - -", (2.0, -1.0)),
    LED_WIRE_LINETYPE: ("LED 12 В __ . . __ . .", (4.0, -1.0, 0.5, -1.0, 0.5, -1.0)),
    ROW_LINETYPE: ("Ось ряда креплений - - -", (1.5, -1.0)),
    CUT_LINETYPE: ("Линия разрыва __ . __ . __", (8.0, -1.5, 0.5, -1.5)),
}

TEXT_DIM_MM = 1.8  # dimensions (GOST 2.304 minimum)
TEXT_SMALL_MM = 1.8  # electrical labels, areas (GOST 2.304 minimum)
TEXT_ROOM_MM = 2.5  # room names, total area: one GOST size above the rest
# Plan dimension style, sheet mm: the plan places labels against these lines (drawing/dimensions.py)
DIM_TICK_MM = 1.25  # tick instead of an arrow
DIM_EXO_MM = 1.5  # extension line offset from the object
DIM_EXE_MM = 1.25  # extension line overshoot past the dimension line
DIM_DLE_MM = 1.25  # dimension line overshoot past the extension lines
DIM_GAP_MM = 0.8  # text above the dimension line
MIN_TEXT_MM = 1.8  # GOST 2.304: smaller text does not print on the sheet (checked in printing.py)
# Junction box name inside its square, in the box colour (decision 2026-11-18); 0.9 mm was too
# small to read, now the GOST minimum: "К123" still fits in the BOX_SIZE_MM square (2026-11-28)
BOX_TEXT_MM = MIN_TEXT_MM


@dataclass(frozen=True)
class LayerSpec:
    name: str
    color: int
    description: str
    linetype: str = "Continuous"
    plot: bool = True
    rgb: int | None = None  # true color (0xRRGGBB) over the ACI colour, for CAD


A_WALL = LayerSpec(
    "A-WALL", 7, "Стены: оранжевая штриховка, несущие — накрест, перегородки — диагональ"
)
A_DOOR = LayerSpec("A-DOOR", 3, "Двери с дугой открывания")
A_WIND = LayerSpec("A-WIND", 4, "Окна")
# Dimensions in technical blue (ACI 152, #0052A5; feedback 2026-11-17: yellow read poorly)
A_DIMS = LayerSpec("A-DIMS", 152, "Размеры")
A_TEXT = LayerSpec("A-TEXT", 7, "Названия и площади помещений")
# Sill height inside the window on a white background: its own layer, only on the plan sheet
# (other sheets take windows, not sills); not *-TEXT, so the viewer does not enlarge it out of
# its background
A_SILL = LayerSpec("A-SILL", 4, "Высота подоконника в проёме окна")
# Room outline for area fields: not printed and not visible on sheets; delete it and the
# area fields show "####"
A_AREA = LayerSpec("A-AREA", 8, "Контуры площади помещений (не печатается)", plot=False)
# Point symbols in the "Families" palette (decision 2026-12-21): each system one muted tone,
# shared with its groups (electrical/colors.FAMILIES), one lightness, at least 3:1 on white;
# red-orange is left to the viewer's selection. The ACI colour stays the nearest fallback for CAD
# that ignores true color; the viewer's dark themes lighten the same tones (web palette.ts)
SOCKET_INK = 0x2F63AD  # sockets: blue, as the socket groups
SWITCH_INK = 0x1F7A72  # switches and switch links: teal
LIGHT_INK = 0xA06A12  # lights: ochre, as the lighting groups
LED_INK = 0xA3478C  # LED strips and their feeds: plum
DATA_INK = 0x6A52B0  # comms: violet, as the low-voltage groups
BOARD_INK = 0x34465A  # the panel: graphite, the ink of the cables it feeds (WIRE_INK)
E_SOCKET = LayerSpec("E-SOCKET", 5, "Розетки", rgb=SOCKET_INK)
E_SWITCH = LayerSpec("E-SWITCH", 4, "Выключатели", rgb=SWITCH_INK)
E_LIGHT = LayerSpec("E-LIGHT", 42, "Светильники", rgb=LIGHT_INK)
E_BOARD = LayerSpec("E-BOARD", 250, "Электрощит", rgb=BOARD_INK)
# Labels are dark (7); only symbols and groups are coloured on sheets (feedback 2026-10-28:
# red labels blended into red sockets)
E_TEXT = LayerSpec("E-TEXT", 7, "Группы, высоты, сечения")
E_DATA = LayerSpec("E-DATA", 190, "Связь: интернет и TV", rgb=DATA_INK)
E_LED = LayerSpec("E-LED", 221, "LED-подсветка и выводы под неё", LED_LINETYPE, rgb=LED_INK)
# Wiring sheet in one ink, "Graphite" (decision 2026-12-10): cables, boxes and their labels; the
# kind of a line is told by its weight and pattern (drawing/wire_style.py), a group by its mark
WIRE_INK = BOARD_INK
W_BOX = LayerSpec("W-BOX", 7, "Распаечные коробки (проводка через коробки)", rgb=WIRE_INK)
# Cables: a layer per line purpose, protection (-RCD: RCBO or RCD) and route (-FLOOR: in the screed)
CABLE_PURPOSES = {"light": "свет", "socket": "розетки", "device": "приборы", "low": "связь"}


def _cable_spec(purpose: str, rcd: bool, floor: bool) -> LayerSpec:
    """On the ceiling solid (2026-12-10), low voltage a short dash, in the screed dash-dot."""
    name = f"W-CABLE-{purpose.upper()}{'-RCD' if rcd else ''}{'-FLOOR' if floor else ''}"
    note = f"Кабели: {CABLE_PURPOSES[purpose]}{', с дифом/УЗО' if rcd else ''}"
    note += ", по полу (в стяжке)" if floor else ""
    linetype = "Continuous"
    if floor:
        linetype = FLOOR_LINETYPE
    elif purpose == "low":
        linetype = LOW_LINETYPE
    return LayerSpec(name, 7, note, linetype, rgb=WIRE_INK)


W_CABLES = {
    (purpose, rcd, floor): _cable_spec(purpose, rcd, floor)
    for purpose in CABLE_PURPOSES
    for rcd in (False, True)
    for floor in (False, True)
    if not (purpose == "low" and rcd)  # low-voltage lines are not in the panel
}
W_TEXT = LayerSpec("W-TEXT", 7, "Подписи коробок")
E_PANEL = LayerSpec("E-PANEL", 7, "Щит в лицо: корпус, рейки, аппараты, подписи")
E_PANEL_WIRE = LayerSpec("E-PANEL-WIRE", 1, "Щит в лицо: провода групп к автоматам")
A_SHEET = LayerSpec("A-SHEET", 7, "Рамка листа и основная надпись")
A_VPORT = LayerSpec("A-VPORT", 8, "Рамки видовых экранов на листах (не печатается)", plot=False)

PLAN_LAYERS = (A_WALL, A_DOOR, A_WIND, A_SILL, A_DIMS, A_TEXT, A_AREA, A_SHEET)
ELECTRICAL_LAYERS = (
    E_SOCKET,
    E_SWITCH,
    E_LIGHT,
    E_DATA,
    E_LED,
    E_BOARD,
    E_TEXT,
    A_SHEET,
)
WIRING_LAYERS = (W_BOX, *W_CABLES.values(), W_TEXT, A_SHEET)
PANEL_LAYERS = (E_PANEL, E_PANEL_WIRE, A_SHEET)
M_FIX = LayerSpec("M-FIX", 7, "Монтаж: места креплений кабеля и гофры")
MOUNTING_LAYERS = (M_FIX, A_SHEET)
# The rough-in sheet (decision 2026-12-20): the row axes, the fixing marks, the row bindings
R_ROW = LayerSpec("R-ROW", 8, "Разметка: оси рядов креплений", ROW_LINETYPE, rgb=0x8A9099)
R_FIX = LayerSpec("R-FIX", 7, "Разметка: места креплений и спуски по стенам", rgb=WIRE_INK)
R_MARK = LayerSpec("R-MARK", 7, "Разметка: номера рядов креплений, подписи и выноски", rgb=WIRE_INK)
# The cut line of a room fragment on its sheet, dash-dot (2026-12-20)
R_CUT = LayerSpec("R-CUT", 7, "Разметка: линия разрыва помещения", CUT_LINETYPE)
# The coordinates on their own layer, to switch off (2026-12-20): the row binding without its
# number, the wall rulers of the row axes, the chain to every spot along a row
R_COORD = LayerSpec("R-COORD", 7, "Разметка: координаты рядов и линейки", rgb=WIRE_INK)
ROUGH_LAYERS = (R_ROW, R_FIX, R_MARK, R_CUT, R_COORD)
E_LINK = LayerSpec(
    "E-LINK", 4, "Освещение: что чем включает выключатель", CABLE_LINETYPE, rgb=SWITCH_INK
)
L_TEXT = LayerSpec("L-TEXT", 7, "Освещение: номера светильников и выключателей")
LW_LINK = 18  # switch link line weight, 1/100 mm
# LED on the lighting sheet (decision 2026-12-21): feed points, strip class, supply at the strip
L_LED = LayerSpec(
    "L-LED", 221, "Освещение: подача на LED-ленту, класс ленты, блок питания у ленты", rgb=LED_INK
)
LIGHTING_LAYERS = (E_LINK, L_TEXT, L_LED)
E_ELEV = LayerSpec("E-ELEV", 7, "Развёртки стен: стена, проёмы, точки, коробки, штробы, размеры")
P_COLD = LayerSpec("P-COLD", 5, "Холодная вода (В1)")
P_HOT = LayerSpec("P-HOT", 1, "Горячая вода (Т3)")
P_SEWER = LayerSpec("P-SEWER", 34, "Канализация (К1)")
P_FIXT = LayerSpec("P-FIXT", 7, "Сантехприборы: номера и водорозетки")
P_RISER = LayerSpec("P-RISER", 7, "Стояки, узел ввода, коллекторы")
P_OBST = LayerSpec("P-OBST", 8, "Препятствия: инсталляция, ванна, поддон, короб")
P_SYMB = LayerSpec("P-SYMB", 8, "Сантехприборы контуром: ванна, душ, унитаз… (типовой размер)")
P_TEXT = LayerSpec("P-TEXT", 7, "Подписи сантехники: диаметры, уклоны")
PLUMBING_LAYERS = (P_COLD, P_HOT, P_SEWER, P_FIXT, P_RISER, P_OBST, P_SYMB, P_TEXT, A_SHEET)
# Floor heating (decision 2026-11-14): its own sheet; the controller symbol is on E-SOCKET as well.
# Colours (decision 2026-11-17): the heating cable red, the cold lead blue (as cold water on the
# plumbing sheet: the installer tells it from the cable at a glance), the sensor conduit magenta
# (green would merge with the door swings of the backdrop)
H_CABLE = LayerSpec("E-FLOORHEAT", 1, "Тёплый пол: нагревательный кабель змейкой")
H_LEAD = LayerSpec(
    "E-FLOORHEAT-LEAD", 5, "Тёплый пол: холодный конец до регулятора (синий)", CABLE_LINETYPE
)
H_SENSOR = LayerSpec("E-FLOORHEAT-SENSOR", 6, "Тёплый пол: гофра датчика пола и датчик")
H_ZONE = LayerSpec("E-FLOORHEAT-ZONE", 8, "Тёплый пол: граница обогрева, где кабеля нет")
H_TEXT = LayerSpec("E-FLOORHEAT-TEXT", 7, "Тёплый пол: регулятор, шаг, подписи")
LW_HEAT = 25  # heating cable line weight, 1/100 mm
FLOOR_HEATING_LAYERS = (H_CABLE, H_LEAD, H_SENSOR, H_ZONE, H_TEXT, A_SHEET)
F_FURN = LayerSpec(
    "F-FURN", 8, "Мебель с плана мебели: глухая — сплошной контур, на ножках — пунктир"
)
ALL_LAYERS = tuple(
    dict.fromkeys(
        PLAN_LAYERS
        + ELECTRICAL_LAYERS
        + LIGHTING_LAYERS
        + WIRING_LAYERS
        + PANEL_LAYERS
        + MOUNTING_LAYERS
        + ROUGH_LAYERS
        + (E_ELEV,)
        + PLUMBING_LAYERS
        + FLOOR_HEATING_LAYERS
        + (F_FURN,)
    )
)


def new_document(layers: tuple[LayerSpec, ...] = ALL_LAYERS) -> Drawing:
    """New DXF R2018 in mm with the project styles and layers."""
    doc = new_dxf(DXF_VERSION, setup=False, units=INSUNITS_MM)
    doc.header["$INSUNITS"] = INSUNITS_MM
    doc.header["$MEASUREMENT"] = 1  # metric
    doc.header["$LUNITS"] = 2  # decimal
    doc.header["$LTSCALE"] = 1.0
    doc.header["$PSLTSCALE"] = 1  # line types in viewports in sheet mm (LINETYPES)
    register_app(doc)
    _add_linetypes(doc)
    _add_text_style(doc)
    _add_dim_style(doc)
    for spec in layers:
        layer = doc.layers.add(spec.name, color=spec.color, linetype=spec.linetype)
        layer.description = spec.description
        if spec.rgb is not None:
            layer.rgb = int2rgb(spec.rgb)
        if not spec.plot:
            layer.dxf.plot = 0
    return doc


def _add_linetypes(doc: Drawing) -> None:
    for name, (description, body) in LINETYPES.items():
        if name not in doc.linetypes:
            pattern = [sum(abs(x) for x in body), *body]
            doc.linetypes.add(name, pattern=pattern, description=description)


def _add_text_style(doc: Drawing) -> None:
    if TEXT_STYLE not in doc.styles:
        style = doc.styles.add(TEXT_STYLE, font=TEXT_FONT)
        # Font family in XDATA: this is how AutoCAD/BricsCAD find the TTF by name
        style.set_extended_font_data(family=TEXT_FONT_FAMILY, italic=False, bold=False)


def _add_dim_style(doc: Drawing) -> None:
    if DIM_STYLE in doc.dimstyles:
        return
    doc.dimstyles.add(
        DIM_STYLE,
        dxfattribs={
            "dimscale": sheet_scale(),
            "dimtxsty": TEXT_STYLE,
            "dimtxt": TEXT_DIM_MM,
            "dimasz": 2.5,
            "dimtsz": DIM_TICK_MM,  # ticks instead of arrows
            "dimexo": DIM_EXO_MM,
            "dimexe": DIM_EXE_MM,
            "dimdle": DIM_DLE_MM,
            "dimgap": DIM_GAP_MM,
            "dimtad": 1,  # text above the dimension line
            "dimtih": 0,  # text parallel to the dimension line
            "dimtoh": 0,
            "dimdec": 0,
            "dimlunit": 2,
            "dimzin": 8,
            # Explicit colour for layer A-DIMS: ezdxf puts dimension block lines on layer 0,
            # and the ezdxf.addons.drawing preview does not understand BYBLOCK
            "dimclrd": A_DIMS.color,
            "dimclre": A_DIMS.color,
            "dimclrt": A_DIMS.color,
        },
    )
