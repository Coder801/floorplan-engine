"""Cable mounting for the installer: fixing norms and fixing spots along each line (decision
2026-11-11, the "Mounting" sheet).

Fixings are shot with a mounting gun: conduit gets a clip by conduit diameter, cable without
conduit a pad with a nail and a tie. Each straight stretch of a route gets a fixing `offset` from
its ends (a bend, a box, a flush box, the panel) and between them evenly, no closer together than
the step of its surface (ceiling, wall, floor; decision 2026-11-17: fixings closer than 500 mm
crowd the sheet and the ceiling). The estimate counts the same spots the sheet
draws, plus a reserve for misfires.

The norms are a profile (MountingNorms): the studio practice based on DBN, values from the
studio; a strict "by DBN" profile is added only with clause references from the document — no
value is made up.

The norms are in mounting_norms.py, conduit sizes and shared conduits in mounting_conduits.py,
fixing spots and counts in mounting_fixings.py; here the bend radii and the installer notes.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from floorplan_engine.electrical.bundles import STACK_MAX
from floorplan_engine.electrical.mounting_conduits import (
    CONDUIT_CABLES,
    CONDUIT_FILL,
    CONDUIT_INNER,
    FLAT_CABLE,
    cable_section,
    conduit_diameter,
    conduit_of,
)
from floorplan_engine.electrical.mounting_fixings import (
    CLAMP,
    PAD,
    PlanFixing,
    fixing_counts,
    fixing_order,
    fixing_spans,
    plan_fixings,
)
from floorplan_engine.electrical.mounting_norms import PRACTICE, SURFACES, MountingNorms, Surface
from floorplan_engine.electrical.route_grid import APART
from floorplan_engine.electrical.route_search import PANEL_FREE
from floorplan_engine.electrical.wiring_model import cable_parts
from floorplan_engine.model.schema import Electrical, PointType
from floorplan_engine.model.texts import Language

# Re-exported: drawing/ and epd/ import them from here
__all__ = [
    "PRACTICE",
    "MountingNorms",
    "PlanFixing",
    "fixing_counts",
    "fixing_spans",
    "plan_fixings",
]

# Smallest bend radius of a conduit, mm: 3–4 outer diameters (IEK, DKC, Ruvinil), the upper bound
CONDUIT_BEND: dict[int, float] = {16: 65.0, 20: 80.0, 25: 100.0, 32: 130.0}
# Practical radius on the conduit axis by the cable inside, mm (studio, 2026-11-11)
CABLE_IN_CONDUIT_BEND: dict[float, float] = {1.5: 80.0, 2.5: 90.0, 4.0: 100.0, 6.0: 100.0}


@dataclass(frozen=True)
class BendSize:
    """How a line takes a turn: lane width across the bundle and its own smallest radius, mm."""

    width: float
    radius: float


def bend_size(mark: str, in_conduit: bool, norms: MountingNorms = PRACTICE) -> BendSize | None:
    """Conduit: its diameter, the radius of the conduit or of the cable inside, whichever is
    larger. Flat cable lying flat (studio practice): its width, the standard bare_bend or
    bend_factor thicknesses, whichever is larger. None for a cable without sizes (low voltage, LED):
    the radius is the manufacturer's."""
    section = cable_section(mark)
    if in_conduit:
        d = conduit_of([mark])  # a line of several cables: one conduit for them
        inside = CABLE_IN_CONDUIT_BEND.get(section, 0.0) if section is not None else 0.0
        return BendSize(float(d), max(CONDUIT_BEND[d], inside))
    if section is None or section not in FLAT_CABLE:
        return None
    thickness, width = FLAT_CABLE[section]
    return BendSize(width, max(norms.bare_bend, norms.bend_factor * thickness))


def lane_size(
    marks: Sequence[str], in_conduit: bool, norms: MountingNorms = PRACTICE
) -> BendSize | None:
    """How the cables of one lane take a turn, as one: a shared conduit with its own diameter, at
    its radius or the largest of the cables inside (decision 2026-12-15); a stack as wide as its
    widest cable, at the largest of their radii. None when none of them has sizes."""
    sizes = [s for m in marks if (s := bend_size(m, in_conduit, norms)) is not None]
    if not sizes:
        return None
    width, radius = max(s.width for s in sizes), max(s.radius for s in sizes)
    if in_conduit and sum(len(cable_parts(m)) for m in marks) > 1:
        d = conduit_of(marks)
        width, radius = float(d), max(CONDUIT_BEND[d], radius)
    return BendSize(width, radius)


def bundle_radii(lines: Sequence[BendSize]) -> list[float]:
    """Radii of a bundle turn, inner line first (studio rule, 2026-11-17 without the reserve
    lanes): the inner line is the reference and turns at its own radius, each next line goes out
    by half its width and half the previous one (axis to axis); a line never gets less than its
    own smallest radius."""
    out: list[float] = []
    r = 0.0
    for k, line in enumerate(lines):
        r = line.radius if k == 0 else r + (lines[k - 1].width + line.width) / 2
        r = max(r, line.radius)
        out.append(r)
    return out


TEXT: dict[str, dict[str, str]] = {
    "title": {"ru": "Памятка монтажника", "uk": "Пам'ятка монтажника"},
    "gun": {
        "ru": "Крепление монтажным пистолетом: гофра — клипсой по диаметру гофры, кабель без "
        "гофры по потолку — площадкой с дюбель-гвоздём и стяжкой, на спусках по стенам — "
        "дюбель-хомутом.",
        "uk": "Кріплення монтажним пістолетом: гофра — кліпсою за діаметром гофри, кабель без "
        "гофри по стелі — площадкою з дюбель-цвяхом і стяжкою, на спусках по стінах — "
        "дюбель-хомутом.",
    },
    "steps": {
        "ru": "Шаг креплений — не меньше, мм: кабель без гофры — по потолку {c}, по стене {w}; "
        "гофра — по потолку {cc}, по стене {cw}, по полу {f}.",
        "uk": "Крок кріплень — не менше, мм: кабель без гофри — по стелі {c}, по стіні {w}; "
        "гофра — по стелі {cc}, по стіні {cw}, по підлозі {f}.",
    },
    "offset": {
        "ru": "Ближайшее крепление — {o} мм от поворота, распаечной коробки, подрозетника и щита.",
        "uk": "Найближче кріплення — {o} мм від повороту, розподільчої коробки, підрозетника і "
        "щита.",
    },
    "bend": {
        "ru": "Плоский кабель на повороте гнётся плашмя, плавно, без заломов: радиус — {r} мм, "
        "у толстого — не меньше {k} толщин кабеля; гофра — не меньше радиуса из таблицы.",
        "uk": "Плоский кабель на повороті гнеться плазом, плавно, без зламів: радіус — {r} мм, "
        "у товстого — не менше {k} товщин кабелю; гофра — не менше радіуса з таблиці.",
    },
    "bundle": {
        "ru": "Поворот косы: внутренний кабель (стопка) — опорный, гнётся по своему радиусу, "
        "каждый следующий наружу — дальше на свою ширину (гофра — на свой диаметр); стопка "
        "гнётся целиком, одним радиусом. У поворота косы на виде — радиусы внутреннего и "
        "внешнего, «R70–95».",
        "uk": "Поворот коси: внутрішній кабель (стос) — опорний, гнеться по своєму радіусу, "
        "кожен наступний назовні — далі на свою ширину (гофра — на свій діаметр); стос гнеться "
        "цілком, одним радіусом. Біля повороту коси на вигляді — радіуси внутрішнього і "
        "зовнішнього, «R70–95».",
    },
    "bends": {"ru": "Наименьший радиус изгиба, мм", "uk": "Найменший радіус вигину, мм"},
    "cable": {"ru": "Кабель", "uk": "Кабель"},
    "bare": {"ru": "Без гофры", "uk": "Без гофри"},
    "conduit": {"ru": "Гофра", "uk": "Гофра"},
    "in_conduit": {"ru": "В гофре", "uk": "У гофрі"},
    "conduit_none": {
        "ru": "Гофра — только по полу; по потолку кабель без гофры на площадках, по стенам — "
        "на дюбель-хомутах.",
        "uk": "Гофра — лише по підлозі; по стелі кабель без гофри на площадках, по стінах — "
        "на дюбель-хомутах.",
    },
    "conduit_ceiling": {
        "ru": "Гофра — по потолку и по полу; спуски по стенам — без гофры, на дюбель-хомутах.",
        "uk": "Гофра — по стелі й по підлозі; спуски по стінах — без гофри, на дюбель-хомутах.",
    },
    "conduit_walls": {
        "ru": "Гофра — на всей трассе: по потолку, в спусках по стенам и по полу.",
        "uk": "Гофра — на всій трасі: по стелі, у спусках по стінах і по підлозі.",
    },
    "one_line": {
        "ru": "Крепления косы — в одну линию: клипсы гофры соединяются пазом, по клипсе на "
        "гофру; плоский кабель без гофры (свет и розетки) кладётся плашмя стопкой до {n} "
        "кабелей на одну площадку со стяжкой, следующая стопка — на площадке рядом. Мощные "
        "линии, интернет и ТВ в стопку не идут — по площадке на кабель.",
        "uk": "Кріплення коси — в одну лінію: кліпси гофри з'єднуються пазом, по кліпсі на "
        "гофру; плоский кабель без гофри (світло й розетки) кладеться плазом стосом до {n} "
        "кабелів на одну площадку зі стяжкою, наступний стос — на площадці поруч. Потужні "
        "лінії, інтернет і ТБ у стос не йдуть — по площадці на кабель.",
    },
    "shared": {
        "ru": "Общая гофра: кабели света и розеток, которые идут рядом, — до {n} в одной гофре, "
        "заполнение не больше {pct} % внутреннего сечения (до Ø{d}); мощные линии, интернет и "
        "ТВ — каждая в своей. Гофры лежат рядом, друг на друга не кладутся; на виде гофра — "
        "одна линия.",
        "uk": "Спільна гофра: кабелі світла й розеток, що йдуть поруч, — до {n} в одній гофрі, "
        "заповнення не більше {pct} % внутрішнього перерізу (до Ø{d}); потужні лінії, інтернет "
        "і ТБ — кожна у своїй. Гофри лежать поруч, одна на одну не кладуться; на вигляді гофра "
        "— одна лінія.",
    },
    "apart": {
        "ru": "Интернет и ТВ — не ближе {mm} мм от силового кабеля, пересечение — под 90°; "
        "в {near} мм от щита — как удобно.",
        "uk": "Інтернет і ТБ — не ближче {mm} мм від силового кабелю, перетин — під 90°; "
        "за {near} мм від щита — як зручно.",
    },
    "sheet": {
        "ru": "На развёртке: линия поперёк косы — место крепления, на потолке и на спусках по "
        "стенам, рядом — сколько креплений в линию, «×5»; у конца линии на потолке кружок с "
        "точкой — спуск по стене, кружок с крестом — точка на потолке.",
        "uk": "На розгортці: лінія поперек коси — місце кріплення, на стелі й на спусках по "
        "стінах, поруч — скільки кріплень у лінію, «×5»; біля кінця лінії на стелі кружечок із "
        "крапкою — спуск по стіні, кружечок із хрестиком — точка на стелі.",
    },
    "view_title": {
        "ru": "{room} — {plane}, {w} × {h} мм, М 1:{scale}",
        "uk": "{room} — {plane}, {w} × {h} мм, М 1:{scale}",
    },
    "plane_ceiling": {"ru": "потолок", "uk": "стеля", "en": "ceiling"},
    "plane_floor": {
        "ru": "пол (в стяжке)",
        "uk": "підлога (у стяжці)",
        "en": "floor (in the screed)",
    },
    "view_side": {
        "ru": "вид сверху · размеры от стен {left} (слева) и {bottom} (снизу)",
        "uk": "вигляд згори · розміри від стін {left} (ліворуч) і {bottom} (знизу)",
    },
    "view_side_corner": {
        "ru": "вид сверху · размеры от крайних точек помещения",
        "uk": "вигляд згори · розміри від крайніх точок приміщення",
    },
    "source": {"ru": "Значения: {s}.", "uk": "Значення: {s}."},
    "table": {"ru": "Крепления по чертежу", "uk": "Кріплення за кресленням"},
    "item": {"ru": "Крепление", "uk": "Кріплення"},
    "ceiling": {"ru": "Потолок", "uk": "Стеля"},
    "wall": {"ru": "Стены", "uk": "Стіни"},
    "floor": {"ru": "Пол", "uk": "Підлога"},
    "total": {"ru": "Всего", "uk": "Усього"},
    "pad": {"ru": "Площадка, кабель", "uk": "Площадка, кабель", "en": "Pad, cable"},
    "clamp": {
        "ru": "Дюбель-хомут, кабель",
        "uk": "Дюбель-хомут, кабель",
        "en": "Dowel clamp, cable",
    },
    "clip": {
        "ru": "Клипса, гофра {n} мм",
        "uk": "Кліпса, гофра {n} мм",
        "en": "Clip, conduit {n} mm",
    },
    # The rough-in sheets, one per room (decisions 2026-12-20, fixing_layout.py); "en" is ready
    # for when the core speaks English (model.texts.Language is ru / uk for now)
    "row_step": {"ru": "шаг {step}", "uk": "крок {step}", "en": "step {step}"},
    "row_from": {"ru": "от {wall}", "uk": "від {wall}", "en": "from {wall}"},
    "row_from_edge": {"ru": "от края", "uk": "від краю", "en": "from the edge"},
    "row_floor": {"ru": "пол", "uk": "підлога", "en": "floor"},
    "rough_title": {
        "ru": "Разметка: коробки и крепления",
        "uk": "Розмітка: коробки і кріплення",
        "en": "Rough-in: boxes and fixings",
    },
    "rough_image": {
        "ru": "Разметка: {room} М 1:{scale}",
        "uk": "Розмітка: {room} М 1:{scale}",
        "en": "Rough-in: {room} 1:{scale}",
    },
    "rough_view": {
        "ru": "{room} — разметка, {w} × {h} мм, М 1:{scale}",
        "uk": "{room} — розмітка, {w} × {h} мм, М 1:{scale}",
        "en": "{room} — rough-in, {w} × {h} mm, 1:{scale}",
    },
    "rough_side": {
        "ru": "вид сверху · X — от стены {left}, Y — от стены {bottom}",
        "uk": "вигляд згори · X — від стіни {left}, Y — від стіни {bottom}",
        "en": "seen from above · X from wall {left}, Y from wall {bottom}",
    },
    "rough_side_corner": {
        "ru": "вид сверху · X и Y — от крайних точек помещения",
        "uk": "вигляд згори · X і Y — від крайніх точок приміщення",
        "en": "seen from above · X and Y from the room's outermost points",
    },
    # A room in fragments (2026-12-20, fixing_parts.py): the part, the match line, the tab
    "rough_part": {
        "ru": " · часть {i} из {n}",
        "uk": " · частина {i} з {n}",
        "en": " · part {i} of {n}",
    },
    "rough_part_image": {
        "ru": "Разметка: {room}, часть {i} из {n} М 1:{scale}",
        "uk": "Розмітка: {room}, частина {i} з {n} М 1:{scale}",
        "en": "Rough-in: {room}, part {i} of {n} 1:{scale}",
    },
    "rough_part_tab": {
        "ru": "{room}, часть {i} из {n}",
        "uk": "{room}, частина {i} з {n}",
        "en": "{room}, part {i} of {n}",
    },
    "rough_cut": {
        "ru": "линия разрыва — продолжение на л. {sheet}",
        "uk": "лінія розриву — продовження на арк. {sheet}",
        "en": "match line — continued on sheet {sheet}",
    },
    "rough_rows": {"ru": "Ряды креплений", "uk": "Ряди кріплень", "en": "Fixing rows"},
    "rough_row": {"ru": "Ряд", "uk": "Ряд", "en": "Row"},
    "rough_room": {"ru": "Помещение", "uk": "Приміщення", "en": "Room"},
    "rough_binding": {"ru": "Привязка", "uk": "Прив'язка", "en": "Binding"},
    "rough_spots": {"ru": "Мест", "uk": "Місць", "en": "Spots"},
    "rough_items": {"ru": "Креплений", "uk": "Кріплень", "en": "Fixings"},
    "rough_drops": {"ru": "Спуски по стенам", "uk": "Спуски по стінах", "en": "Wall drops"},
    "rough_wall": {"ru": "Стена", "uk": "Стіна", "en": "Wall"},
    "rough_drop_x": {"ru": "От начала, мм", "uk": "Від початку, мм", "en": "From start, mm"},
    "rough_heights": {"ru": "Высоты, мм", "uk": "Висоти, мм", "en": "Heights, mm"},
    "rough_order": {
        "ru": "Порядок: отметить и закрепить распаечные коробки и все крепления по этому листу, "
        "затем тянуть кабель. Ряд «Р3» — места креплений на одной оси: ось — от стены (Y — от "
        "нижней, X — от левой стены помещения, как на видах потолков), первое крепление — от "
        "другой стены, дальше с шагом; «×2» — две площадки (клипсы) рядом поперёк оси.",
        "uk": "Порядок: відмітити й закріпити розподільчі коробки та всі кріплення за цим "
        "аркушем, потім тягнути кабель. Ряд «Р3» — місця кріплень на одній осі: вісь — від стіни "
        "(Y — від нижньої, X — від лівої стіни приміщення, як на виглядах стель), перше "
        "кріплення — від іншої стіни, далі з кроком; «×2» — дві площадки (кліпси) поруч "
        "поперек осі.",
        "en": "Order: mark out and fix the junction boxes and every fixing by this sheet, then "
        'pull the cable. Row "Р3" — fixing spots on one axis: the axis from a wall (Y from '
        "the bottom, X from the left wall of the room, as on the ceiling views), the first "
        'fixing from the other wall, then at the step; "×2" — two pads (clips) side by side '
        "across the axis.",
    },
    "legend_pad": {
        "ru": "Площадка под пистолет со стяжкой: стопка плоских кабелей",
        "uk": "Площадка під пістолет зі стяжкою: стос плоских кабелів",
        "en": "Gun pad with a tie: a stack of flat cables",
    },
    "legend_clip": {"ru": "Клипса на гофру", "uk": "Кліпса на гофру", "en": "Conduit clip"},
    "legend_drop": {
        "ru": "Спуск по стене: число — дюбель-хомуты (клипсы, Ø гофры), высоты — на развёртке",
        "uk": "Спуск по стіні: число — дюбель-хомути (кліпси, Ø гофри), висоти — на розгортці",
        "en": "Wall drop: the number of dowel clamps (clips, conduit Ø), heights on the elevation",
    },
    "legend_row": {
        "ru": "Ось ряда креплений «Р3», привязка: «Y 1450 от 1.B · X 300 от 1.A · шаг 500 · ×8»",
        "uk": "Вісь ряду кріплень «Р3», прив'язка: "
        "«Y 1450 від 1.B · X 300 від 1.A · крок 500 · ×8»",
        "en": 'Fixing row axis "Р3", binding: "Y 1450 from 1.B · X 300 from 1.A · step 500 · ×8"',
    },
    "legend_ruler": {
        "ru": "Линейки, мм: у стен — оси рядов от стены «1650 · Р3», вдоль ряда — до каждого "
        "крепления (слой координат, его можно скрыть)",
        "uk": "Лінійки, мм: біля стін — осі рядів від стіни «1650 · Р3», уздовж ряду — до кожного "
        "кріплення (шар координат, його можна сховати)",
        "en": 'Rulers, mm: by the walls — the row axes from the wall "1650 · Р3", along a row — '
        "to every fixing (the coordinates layer, can be hidden)",
    },
    "legend_box": {
        "ru": "Распаечная коробка",
        "uk": "Розподільча коробка",
        "en": "Junction box",
    },
    "rough_rulers": {
        "ru": "Линейки: слева — оси рядов «Р» вдоль X от нижней стены (Y), снизу — оси рядов "
        "вдоль Y от левой стены (X); вдоль ряда — цепочка от стены до первого крепления и между "
        "креплениями. Привязка и линейки — на слое координат R-COORD: его можно скрыть, номера "
        "рядов останутся.",
        "uk": "Лінійки: ліворуч — осі рядів «Р» уздовж X від нижньої стіни (Y), знизу — осі рядів "
        "уздовж Y від лівої стіни (X); уздовж ряду — ланцюжок від стіни до першого кріплення і "
        "між кріпленнями. Прив'язка й лінійки — на шарі координат R-COORD: його можна сховати, "
        "номери рядів залишаться.",
        "en": "Rulers: on the left — the axes of the rows along X from the bottom wall (Y), at the "
        "bottom — the axes of the rows along Y from the left wall (X); along a row — a chain "
        "from the wall to the first fixing and between fixings. The binding and the rulers are "
        "on the coordinates layer R-COORD: it can be hidden, the row numbers stay.",
    },
    "rough_csv": {
        "ru": "Координаты каждого крепления — в файле fixings.csv и в подсказке просмотра.",
        "uk": "Координати кожного кріплення — у файлі fixings.csv і в підказці перегляду.",
        "en": "Every fixing's coordinates are in fixings.csv and in the viewer hint.",
    },
    "reserve": {
        "ru": "В объёме — на {pct} % больше: запас на осечки.",
        "uk": "В обсязі — на {pct} % більше: запас на осічки.",
    },
}


def text(key: str, language: Language, **values: object) -> str:
    return TEXT[key][language].format(**values)


def mounting_notes(
    elec: Electrical, language: Language, norms: MountingNorms = PRACTICE
) -> list[str]:
    """Installer notes for this project: how to fix, steps, offsets, bends, where conduit goes."""
    s, g = norms.steps, norms.conduit_steps
    return [
        text("gun", language),
        text("one_line", language, n=STACK_MAX),
        text(
            "steps",
            language,
            c=f"{s['ceiling']:g}",
            w=f"{s['wall']:g}",
            cc=f"{g['ceiling']:g}",
            cw=f"{g['wall']:g}",
            f=f"{g['floor']:g}",
        ),
        text("offset", language, o=f"{norms.offset:g}"),
        text("bend", language, r=f"{norms.bare_bend:g}", k=f"{norms.bend_factor:g}"),
        text("bundle", language),
        text(f"conduit_{elec.conduit_level}", language),
        text(
            "shared",
            language,
            n=CONDUIT_CABLES,
            pct=f"{CONDUIT_FILL * 100:g}",
            d=max(CONDUIT_INNER),
        ),
        *(
            [text("apart", language, mm=f"{APART:g}", near=f"{PANEL_FREE:g}")]
            if any(p.type in (PointType.DATA, PointType.TV) for p in elec.points)
            else []
        ),
        text("sheet", language),
        text("source", language, s=norms.source[language]),
    ]


def fixing_rows(
    counts: Mapping[tuple[str, Surface], int], language: Language
) -> list[tuple[str, list[int]]]:
    """Summary rows: item name and counts by SURFACES plus the total; clips by diameter, then
    pads, then dowel clamps."""
    rows: list[tuple[str, list[int]]] = []
    for key in fixing_order(k for k, _ in counts):
        name = fixing_name(key, language)
        by = [counts.get((key, s), 0) for s in SURFACES]
        rows.append((name, [*by, sum(by)]))
    return rows


def fixing_name(key: str, language: Language) -> str:
    """An estimate item of a fixing in words: "Клипса, гофра 20 мм", "Площадка, кабель"."""
    if key == PAD:
        return text("pad", language)
    if key == CLAMP:
        return text("clamp", language)
    if "." not in key:  # a clip without its diameter (a wall drop: in the estimate by Ø)
        return text("legend_clip", language)
    return text("clip", language, n=key.partition(".")[2])


def surface_titles(language: Language) -> Sequence[str]:
    return [text(s, language) for s in SURFACES]


def bend_rows(
    marks: Sequence[str], norms: MountingNorms = PRACTICE
) -> list[tuple[str, str, str, str]]:
    """Smallest radius by cable type: (type, without conduit, conduit Ø, in conduit), mm; types
    without sizes are left out."""
    rows: list[tuple[str, str, str, str]] = []
    parts = {p for m in marks for p in cable_parts(m)}  # a line of several cables: each type
    for mark in sorted(parts, key=lambda m: (cable_section(m) or 0.0, m)):
        bare, inside = bend_size(mark, False, norms), bend_size(mark, True, norms)
        if bare is None or inside is None:
            continue
        d = conduit_diameter(mark)
        rows.append((mark, f"{bare.radius:g}", f"{d}", f"{inside.radius:g}"))
    return rows
