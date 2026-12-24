"""An object card for hints in the viewer (ObjectInfo): a title and "what: value" rows, with the
card texts in the project language and the number formats the cards share.

Cards are built by objects.py (rooms, walls, openings, elevations, ceilings, floor heating,
furniture) and electrical_cards.py (points, lines, boxes, boards, panel devices).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from floorplan_engine.model.texts import Language

TEXT: dict[str, dict[str, str]] = {
    "group": {"ru": "Автомат (группа)", "uk": "Автомат (група)"},
    "cable": {"ru": "Кабель", "uk": "Кабель"},
    "assumed": {"ru": "{mark} — допущение", "uk": "{mark} — припущення"},
    "from": {"ru": "Откуда", "uk": "Звідки"},
    "to": {"ru": "Куда", "uk": "Куди"},
    "route": {"ru": "Трасса", "uk": "Траса"},
    "ceiling": {"ru": "по потолку", "uk": "по стелі"},
    "floor": {"ru": "по полу, в стяжке", "uk": "по підлозі, у стяжці"},
    "length": {"ru": "Длина", "uk": "Довжина"},
    # How a line is fixed: by surface, as the rows and the estimate count
    "fixing": {"ru": "Крепление", "uk": "Кріплення"},
    "fix_plan_ceiling": {"ru": "потолок", "uk": "стеля"},
    "fix_plan_floor": {"ru": "пол", "uk": "підлога"},
    "fix_wall": {"ru": "спуски по стенам", "uk": "спуски по стінах"},
    "fix_clip": {
        "ru": "{where}: в гофре — клипса по диаметру гофры, шаг {step} мм",
        "uk": "{where}: у гофрі — кліпса за діаметром гофри, крок {step} мм",
    },
    "fix_pad": {
        "ru": "{where}: без гофры — площадка с дюбель-гвоздём и стяжкой, шаг {step} мм",
        "uk": "{where}: без гофри — площадка з дюбель-цвяхом і стяжкою, крок {step} мм",
    },
    "fix_clamp": {
        "ru": "{where}: без гофры — дюбель-хомут, шаг {step} мм",
        "uk": "{where}: без гофри — дюбель-хомут, крок {step} мм",
    },
    "fix_offset": {
        "ru": "первое крепление — {o} мм от поворота, коробки и щита",
        "uk": "перше кріплення — {o} мм від повороту, коробки й щита",
    },
    "size": {"ru": "Размер", "uk": "Розмір"},
    "ceiling_lines": {"ru": "Линий через помещение", "uk": "Ліній через приміщення"},
    "in_room": {"ru": "В этом помещении", "uk": "У цьому приміщенні"},
    "from_wall": {"ru": "от стены {wall}", "uk": "від стіни {wall}"},
    "from_edge_x": {"ru": "от левого края помещения", "uk": "від лівого краю приміщення"},
    "from_edge_y": {"ru": "от нижнего края помещения", "uk": "від нижнього краю приміщення"},
    "dim_spots": {"ru": "Мест на этом размере", "uk": "Місць на цьому розмірі"},
    "parts": {
        "ru": "{total} м: по плану {plan}, вертикаль {vert}, выпуски {ends}",
        "uk": "{total} м: по плану {plan}, вертикаль {vert}, випуски {ends}",
    },
    "with_reserve": {"ru": "С запасом {pct} %", "uk": "З запасом {pct} %"},
    "box": {"ru": "Коробка {label}", "uk": "Коробка {label}"},
    "box_where": {"ru": "коробка {label}, {room}", "uk": "коробка {label}, {room}"},
    "room": {"ru": "Помещение", "uk": "Приміщення"},
    "lines": {"ru": "Линий", "uk": "Ліній"},
    "box_lines": {"ru": "{n}: 1 от щита, {k} к точкам", "uk": "{n}: 1 від щита, {k} до точок"},
    "box_height": {"ru": "Высота", "uk": "Висота"},
    "box_size": {"ru": "Типоразмер", "uk": "Типорозмір"},
    "below_ceiling": {"ru": "{mm} мм ниже потолка", "uk": "{mm} мм нижче стелі"},
    "on_ceiling": {
        "ru": "на потолке, к центру помещения",
        "uk": "на стелі, ближче до центру приміщення",
    },
    "above_floor": {"ru": "{mm} мм от пола", "uk": "{mm} мм від підлоги"},
    "wet": {"ru": "Влажное помещение", "uk": "Вологе приміщення"},
    "ip44": {"ru": "коробка IP44", "uk": "коробка IP44"},
    "wall": {"ru": "Стена", "uk": "Стіна"},
    "offset": {"ru": "От начала стены", "uk": "Від початку стіни"},
    "height": {"ru": "Высота", "uk": "Висота"},
    "ceiling_point": {"ru": "на потолке", "uk": "на стелі"},
    "posts": {"ru": "Постов", "uk": "Постів"},
    "note": {"ru": "Примечание", "uk": "Примітка"},
    "feed": {"ru": "Питание", "uk": "Живлення"},
    "from_board": {"ru": "от щита {board}", "uk": "від щита {board}"},
    "no_group": {
        "ru": "группы нет — в расчёт проводки не входит",
        "uk": "групи немає — до розрахунку проводки не входить",
    },
    "groups": {"ru": "Автоматы", "uk": "Автомати"},
    "board_lines": {"ru": "Линий от щита", "uk": "Ліній від щита"},
    "area": {"ru": "Площадь", "uk": "Площа"},
    "ceiling_height": {"ru": "Высота потолка", "uk": "Висота стелі"},
    "default": {"ru": "{h} мм (допущение)", "uk": "{h} мм (припущення)"},
    "thickness": {"ru": "Толщина", "uk": "Товщина"},
    "kind": {"ru": "Тип", "uk": "Тип"},
    "bearing": {"ru": "несущая", "uk": "несуча"},
    "partition": {"ru": "перегородка", "uk": "перегородка"},
    "width": {"ru": "Ширина", "uk": "Ширина"},
    "sill": {"ru": "Подоконник", "uk": "Підвіконня"},
    "door": {"ru": "Дверь", "uk": "Двері"},
    "window": {"ru": "Окно", "uk": "Вікно"},
    "opening": {"ru": "Проём", "uk": "Проріз"},
    "dimension": {"ru": "Размеры стены {wall}", "uk": "Розміри стіни {wall}"},
    "about": {"ru": "Описание", "uk": "Опис"},
    "points": {"ru": "Точки", "uk": "Точки"},
    "splice": {"ru": "Соединение", "uk": "З'єднання"},
    "label": {"ru": "Подпись точек", "uk": "Підпис точок"},
    "led": {"ru": "LED-подсветка", "uk": "LED-підсвітка"},
    "strip": {"ru": "Лента", "uk": "Стрічка"},
    "strip_class": {"ru": "{tech} {v} В, {w} Вт/м", "uk": "{tech} {v} В, {w} Вт/м"},
    "strip_class_assumed": {
        "ru": "{tech} {v} В, {w} Вт/м (допущение)",
        "uk": "{tech} {v} В, {w} Вт/м (припущення)",
    },
    "strip_load": {"ru": "Длина / мощность / ток", "uk": "Довжина / потужність / струм"},
    "strip_load_value": {"ru": "{m} м · {w} Вт · {a} А", "uk": "{m} м · {w} Вт · {a} А"},
    "strip_output": {"ru": "вывод № {n}", "uk": "вивід № {n}"},
    "strip_group": {"ru": "группа {g}", "uk": "група {g}"},
    "strip_switch": {"ru": "выключатель № {n}", "uk": "вимикач № {n}"},
    "strip_no_output": {
        "ru": "вывода LED в помещении нет — блок не считается",
        "uk": "виводу LED у приміщенні немає — блок не рахується",
    },
    "psu": {"ru": "Блок питания", "uk": "Блок живлення"},
    "psu_value": {
        "ru": "{w} Вт, {v} В · {where} · загрузка {pct} %",
        "uk": "{w} Вт, {v} В · {where} · навантаження {pct} %",
    },
    "psu_board": {"ru": "в щите блоков LED", "uk": "у щиті блоків LED"},
    "psu_room": {
        "ru": "у ленты (в мебели, нише или люке)",
        "uk": "біля стрічки (у меблях, ніші або люку)",
    },
    "psu_over": {
        "ru": "{w} Вт, {v} В — лента больше блока, нужны участки со своим блоком",
        "uk": "{w} Вт, {v} В — стрічка більша за блок, потрібні ділянки зі своїм блоком",
    },
    "strip_cable": {"ru": "Кабель к ленте", "uk": "Кабель до стрічки"},
    "strip_cable_value": {"ru": "2×{s} · {l} м", "uk": "2×{s} · {l} м"},
    "strip_cable_at": {"ru": "2×{s} · блок у самой ленты", "uk": "2×{s} · блок біля самої стрічки"},
    "strip_feed": {"ru": "Подача", "uk": "Подача"},
    "feed_one": {
        "ru": "с одного конца — ближнего к выводу ({end})",
        "uk": "з одного кінця — ближчого до виводу ({end})",
    },
    "feed_both": {
        "ru": "с двух концов: второй провод вдоль ленты",
        "uk": "з двох кінців: другий провід уздовж стрічки",
    },
    "feed_split": {
        "ru": "кусками: {n}, каждый с двух концов, своей линией от блока",
        "uk": "шматками: {n}, кожен з двох кінців, своєю лінією від блока",
    },
    "end_start": {"ru": "у начала стены", "uk": "біля початку стіни"},
    "end_end": {"ru": "у конца стены", "uk": "біля кінця стіни"},
    "strip_drop": {"ru": "Падение напряжения", "uk": "Спад напруги"},
    "strip_drop_value": {
        "ru": "{t} % из {max} %: кабель {c} %, лента {s} %",
        "uk": "{t} % з {max} %: кабель {c} %, стрічка {s} %",
    },
    "strip_drop_over": {
        "ru": "{t} % — больше {max} %: кабель {c} %, лента {s} %",
        "uk": "{t} % — більше {max} %: кабель {c} %, стрічка {s} %",
    },
    "profile": {"ru": "Профиль", "uk": "Профіль"},
    "profile_value": {"ru": "алюминиевый, {m} м", "uk": "алюмінієвий, {m} м"},
    "board": {"ru": "Щит {name}", "uk": "Щит {name}"},
    "media": {"ru": "Слаботочный щит {name}", "uk": "Слабкострумовий щит {name}"},
    "media_lines": {"ru": "Линий от щита", "uk": "Ліній від щита"},
    "device": {"ru": "Аппарат", "uk": "Апарат"},
    "load": {"ru": "Нагрузка", "uk": "Навантаження"},
    "load_value": {"ru": "{p} кВт, {i} А", "uk": "{p} кВт, {i} А"},
    "load_assumed": {
        "ru": "{p} кВт, {i} А (мощность типовая — допущение)",
        "uk": "{p} кВт, {i} А (потужність типова — припущення)",
    },
    "consumer": {"ru": "{title} ×{n}, {room}", "uk": "{title} ×{n}, {room}"},
    "consumer_one": {"ru": "{title}, {room}", "uk": "{title}, {room}"},
    "watts": {"ru": "{w} Вт", "uk": "{w} Вт"},
    "more": {"ru": "ещё {n}", "uk": "ще {n}"},
    "warning": {"ru": "Внимание", "uk": "Увага"},
    "behind": {"ru": "За стеной", "uk": "За стіною"},
    "points_on_wall": {"ru": "Точек", "uk": "Точок"},
    "water_on_wall": {"ru": "Подводов воды и выпусков", "uk": "Підводів води і випусків"},
    # Cable passes through walls (pass_card)
    "pass": {"ru": "Кабельная проходка", "uk": "Кабельний прохід"},
    "pass_power": {"ru": "силовые кабели 230 В", "uk": "силові кабелі 230 В"},
    "pass_low": {
        "ru": "слаботочные кабели: интернет, ТВ",
        "uk": "слабкострумові кабелі: інтернет, ТБ",
    },
    "default_wall": {"ru": "{t} (допущение)", "uk": "{t} (припущення)"},
    "pass_at": {"ru": "Положение", "uk": "Положення"},
    "pass_offset": {
        "ru": "{a} мм от начала стены {wall}, {b} мм до её конца",
        "uk": "{a} мм від початку стіни {wall}, {b} мм до її кінця",
    },
    "pass_plane": {"ru": "Высота", "uk": "Висота"},
    "pass_ceiling": {"ru": "под потолком", "uk": "під стелею"},
    "pass_floor": {"ru": "у пола, в стяжке", "uk": "біля підлоги, у стяжці"},
    "pass_door": {"ru": "под потолком, над дверью {id}", "uk": "під стелею, над дверима {id}"},
    "pass_opening": {"ru": "под потолком, над проёмом {id}", "uk": "під стелею, над прорізом {id}"},
    "sleeves": {"ru": "Гильзы ПВХ", "uk": "Гільзи ПВХ"},
    "sleeves_value": {"ru": "{listed}; длина {length} мм", "uk": "{listed}; довжина {length} мм"},
    "pass_cables": {"ru": "Кабелей через проходку", "uk": "Кабелів через прохід"},
    "in_sleeve": {"ru": "гильза {n}", "uk": "гільза {n}"},
}


def text(key: str, language: Language, **values: object) -> str:
    return TEXT[key][language].format(**values)


@dataclass(frozen=True)
class ObjectInfo:
    title: str
    rows: tuple[tuple[str, str], ...]
    block: dict[str, object] | None = None  # socket block: its scheme and wall in a pinned hint
    # Short card: where a line runs, without group, cable and lengths (wiring lines and
    # boxes); the viewer takes its title as the row name in the pick list
    brief: ObjectInfo | None = None
    # Junction box: where its cables come from and go to (box_card)
    box: dict[str, object] | None = None
    # Flush box of a chain point: its joints (box_card.splice_card)
    splice: dict[str, object] | None = None
    # A fixing row, spot or wall drop on a ceiling view: its binding as data (fixing_cards)
    fixing: dict[str, Any] | None = None
    # A cable pass: its sleeves and the cables in each, for the drawing of the sleeves (pass_card)
    sleeves: dict[str, object] | None = None

    def as_dict(self) -> dict[str, object]:
        out: dict[str, object] = {"title": self.title, "rows": [list(r) for r in self.rows]}
        if self.block is not None:
            out["block"] = self.block
        if self.box is not None:
            out["box"] = self.box
        if self.splice is not None:
            out["splice"] = self.splice
        if self.fixing is not None:
            out["fixing"] = self.fixing
        if self.sleeves is not None:
            out["sleeves"] = self.sleeves
        if self.brief is not None:
            out["brief"] = self.brief.as_dict()
        return out


def mm(value: float) -> str:
    """A size on a card: "1450 мм"."""
    return f"{value:g} мм"


def metres(length_mm: float) -> str:
    """A length on a card, metres with one decimal and a comma: "12,5"."""
    return f"{length_mm / 1000:.1f}".replace(".", ",")
