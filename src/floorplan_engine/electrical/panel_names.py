"""Panel names (panel.py): devices for purchase and for people outside the trade, what a device
does, the purpose of a shared RCD, the scheme, panel and supply titles and the group colour.
"""

from __future__ import annotations

from floorplan_engine.electrical.panel_parts import BoardPanel, Device
from floorplan_engine.electrical.panel_text import ABOUT, FULL_NAME, KIND_NAME, SHORT_NAME, text
from floorplan_engine.model.panel_catalog import DeviceKind
from floorplan_engine.model.texts import Language


def device_name(d: Device, language: Language, short: bool = False) -> str:
    """Device for purchase: "Автомат 1P C16", "Вводной автомат, C63 2P"; the same in the estimate
    and in the purchase device table. Short, for the panel device table: "АВ 1P C16"."""
    names = SHORT_NAME if short else KIND_NAME
    kind = names.get((d.kind, d.poles)) or names.get(d.kind)
    if kind is None:
        return f"{d.title}, {d.label}"
    return f"{kind[language]} {d.label.removesuffix(f' {d.poles}P')}"


def device_full_name(d: Device, language: Language) -> str:
    """Name without abbreviations, with poles and without the rating, for people outside the
    trade: "Автоматический выключатель 1P", "УЗО (устройство защитного отключения) 2P"."""
    return (FULL_NAME.get((d.kind, d.poles)) or FULL_NAME[d.kind])[language]


def device_about(d: Device, language: Language) -> str:
    """What the device does, one phrase: "отключает линию при перегрузке и коротком замыкании"."""
    return ABOUT[d.kind][language]


def rcd_purpose(d: Device, language: Language) -> str:
    """Purpose of a shared RCD in the device table: its title and the groups it protects
    ("УЗО розеток: спальная зона — защищает QF8, QF9, QF12"); any other device — its title."""
    if d.kind is not DeviceKind.RCD or not d.feeds:
        return d.title
    return text("rcd_feeds", language, title=d.title, groups=", ".join(d.feeds))


def scheme_title(panel: BoardPanel, language: Language) -> str:
    """Scheme label such as "автомат на кожну лінію, резерв: інвертор*": scheme and backup, "*"
    marks an assumption."""
    out = text(panel.scheme, language)
    if panel.backup is not None:
        out += ", " + text(f"with_{panel.backup}", language) + ("*" if panel.backup_assumed else "")
    return out


def panel_title(panel: BoardPanel, name: str, language: Language) -> str:
    """Panel title such as "Щит ЩР: 3 фазы, 400 В — автомат на каждую линию": supply and scheme."""
    supply = text(f"supply_{panel.phases}", language)
    return text("title", language, name=name, supply=supply, scheme=scheme_title(panel, language))


def grid_text(panel: BoardPanel, language: Language) -> str:
    """The supply label at the input: "Ввод от сети 400 В"."""
    return text("grid", language, v=400 if panel.phases == 3 else 230)


def color_of(group: str | None, colors: dict[str, int]) -> int | None:
    """Group colour; a line of a split group (QF8.2) uses the colour of the group (QF8)."""
    if group is None:
        return None
    return colors.get(group, colors.get(group.split(".")[0]))
