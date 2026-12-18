"""What the sections of the estimate report share (report.py): the parts and orientations, the
report texts in the project language, the page font and HTML escaping."""

from __future__ import annotations

import html
from typing import Any, Literal, cast, get_args

from floorplan_engine.electrical.estimate.items import Section
from floorplan_engine.model.texts import Language

Orientation = Literal["portrait", "landscape"]
ORIENTATIONS: tuple[Orientation, ...] = get_args(Orientation)
Part = Literal["plan", "material_rough", "material_finish", "work_rough", "work_finish", "panel"]
PARTS: tuple[Part, ...] = get_args(Part)
ESTIMATE_PARTS: dict[Part, tuple[Section, ...]] = {
    "material_rough": ("material_rough", "material"),
    "material_finish": ("material_finish", "material"),
    "work_rough": ("rough",),
    "work_finish": ("finish",),
}
WORK_SECTIONS: tuple[Section, ...] = ("rough", "finish")

TEXT: dict[str, dict[Language, str]] = {
    "estimate": {"ru": "Смета электрики", "uk": "Кошторис електрики"},
    "plan": {"ru": "План электрики", "uk": "План електрики"},
    "plan_note": {
        "ru": "Трассы кабелей, коробки, точки и щит — как на листе проводки",
        "uk": "Траси кабелів, коробки, точки і щит — як на аркуші проводки",
    },
    "legend_power": {
        "ru": "Линии розеток, техники и слабого тока",
        "uk": "Лінії розеток, техніки і слабкого струму",
    },
    "legend_light": {"ru": "Линии освещения", "uk": "Лінії освітлення"},
    "legend_box": {"ru": "Распаечная коробка", "uk": "Розподільча коробка"},
    "no_plan": {
        "ru": "В сборке нет листа проводки",
        "uk": "У збірці немає аркуша проводки",
    },
    "volumes": {"ru": "Ведомость объёмов электрики", "uk": "Відомість обсягів електрики"},
    "no_estimate": {
        "ru": "В сборке нет объёмов по электрике",
        "uk": "У збірці немає обсягів з електрики",
    },
    "no_section": {
        "ru": "В проекте нет этого раздела",
        "uk": "У проєкті немає цього розділу",
    },
    "panel": {"ru": "Однолинейная схема щита", "uk": "Однолінійна схема щита"},
    "panel_note": {
        "ru": "Аппараты щита и линии групп; мощность — установленная",
        "uk": "Апарати щита і лінії груп; потужність — встановлена",
    },
    "no_panel": {"ru": "В сборке нет щита", "uk": "У збірці немає щита"},
    "panel_warnings": {"ru": "Замечания расчёта", "uk": "Зауваження розрахунку"},
    "assumed_note": {
        "ru": "* — допущение: уточняется по техусловиям или у заказчика",
        "uk": "* — припущення: уточнюється за техумовами або у замовника",
    },
    "col_group": {"ru": "Группа", "uk": "Група"},
    "col_device": {"ru": "Аппарат", "uk": "Апарат"},
    "col_cable": {"ru": "Кабель", "uk": "Кабель"},
    "col_power": {"ru": "Мощность, Вт", "uk": "Потужність, Вт"},
    "col_current": {"ru": "Ток, А", "uk": "Струм, А"},
    "col_purpose": {"ru": "Назначение", "uk": "Призначення"},
    "summary": {"ru": "Разделы", "uk": "Розділи"},
    "page": {"ru": "Страница", "uk": "Сторінка"},
    "of": {"ru": "из", "uk": "з"},
    "includes": {"ru": "Входит", "uk": "Входить"},
    "appendix": {"ru": "Приложение. Что входит в работы", "uk": "Додаток. Що входить у роботи"},
    "appendix_lead": {
        "ru": "По каждой работе: что в неё входит и какой результат принимается "
        "при сдаче. Номера — как в таблицах работ.",
        "uk": "Для кожної роботи: що до неї входить і який результат приймається при "
        "здачі. Номери — як у таблицях робіт.",
    },
    "appendix_ref": {
        "ru": "Что входит в каждую работу и результат при сдаче — "
        "в приложении «Что входит в работы»",
        "uk": "Що входить у кожну роботу і результат при здачі — у додатку «Що входить у роботи»",
    },
    "result": {"ru": "Результат", "uk": "Результат"},
}

FONT = '"Shtroba Report Sans", "IBM Plex Sans", Arial, Helvetica, sans-serif'


def text(key: str, language: Language) -> str:
    return TEXT[key][language]


def report_language(manifest: dict[str, Any]) -> Language:
    value = (manifest.get("project") or {}).get("language")
    return cast(Language, value) if value in get_args(Language) else "ru"


def escape(value: object) -> str:
    """A value as HTML text or an attribute value."""
    return html.escape(str(value), quote=True)
