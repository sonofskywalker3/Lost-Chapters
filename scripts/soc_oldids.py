"""The ids Soul of Chaos 0.1.0 and 0.1.1 gave the rows a save can name, and what the plugin does with them.

Those releases numbered new rows on from FF1 PR 1.2.1.0's own. ``plan`` is what ``ids.json`` tells the plugin
(plugins/SoulOfChaos/Core/IdMigration.cs): old id, new id, and the name the new row must have in the running
game for a save to be changed. These numbers are history: they never change again.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import soc_flags
import soc_ids

FILE = "ids.json"
VISIT_VARIABLE = (
    13  # Visits.cs VarDungeon: 1-4 from the first stairs a party takes in a dungeon on
)

# consumables: the content was the item's own number + 1
ITEMS = (5, 8, 15, *range(19, 31), 32, *range(36, 44))
OLD_ITEM_SHIFT = 1
# gear: one after another in Dawn of Souls' list order (these numbers), the weapons first
WEAPONS = (3, 5, 6, 7, 21, 22, 25, 27, 28, 30, 31, 32, 35, 36, 38, 39, 45, 48, 49, 50, 54, 61, 62, 63)  # fmt: skip
ARMOR = (1, 4, 5, 6, 7, 8, 9, 10, 18, 21, 25, 33, 35, 37, 38, 40, 42, 43, 44, 45, 46, 47, 48, 55, 56, 62, 65, 66, 67, 69)  # fmt: skip
FIRST_OLD_GEAR = 311
EVENT_ITEMS = range(18, 37)
OLD_EVENT_SHIFT = 900
# monster spells: no one can own one, but their contents moved too
SPELLS = (*range(91, 102), 86)
FIRST_OLD_SPELL = 938
OLD_CONDITION = 34
# monsters: Soul of Chaos's own (128 on), then the copies of the main game's, by their numbers there
OWN_MONSTERS = range(128, 195)
OLD_MONSTER_SHIFT = 2
COPIES = (60, 66, 67, 68, 84, 106, 107, 113)
FIRST_OLD_COPY = 197


def contents() -> dict[int, int]:
    """Old content id -> new."""

    def new(part: str, number: int) -> int:
        return soc_ids.own("content", number, part)

    out = {n + OLD_ITEM_SHIFT: new(soc_ids.ITEM, n) for n in ITEMS}
    gear = [(soc_ids.WEAPON, n) for n in WEAPONS] + [(soc_ids.ARMOR, n) for n in ARMOR]
    out |= {FIRST_OLD_GEAR + i: new(*g) for i, g in enumerate(gear)}
    out |= {n + OLD_EVENT_SHIFT: new(soc_ids.EVENT_ITEM, n) for n in EVENT_ITEMS}
    out |= {FIRST_OLD_SPELL + i: new(soc_ids.ABILITY, n) for i, n in enumerate(SPELLS)}
    return out


def monsters() -> dict[int, int]:
    """Old monster id -> new."""
    out = {n + OLD_MONSTER_SHIFT: soc_ids.own("monster", n) for n in OWN_MONSTERS}
    copies = {FIRST_OLD_COPY + i: soc_ids.own("monster", n) for i, n in enumerate(COPIES)}  # fmt: skip
    return out | copies


def conditions() -> dict[int, int]:
    return {OLD_CONDITION: soc_ids.first("condition")}


def _named(moved: dict[int, int], names: dict[int, str], what: str) -> list[list[Any]]:
    if gone := sorted(set(moved.values()) - names.keys()):
        raise ValueError(f"saves of 0.1.x hold {what} this build has no row for: {gone}")  # fmt: skip
    return [[old, new, names[new]] for old, new in moved.items()]


def plan(
    content_rows: Iterable[list[str]], monster_rows: Iterable[list[str]]
) -> dict[str, Any]:
    """``ids.json``, from the build's new rows (each starts with its id and its name's key)."""
    names, kinds = ({int(r[0]): r[1] for r in t} for t in (content_rows, monster_rows))
    return {
        "layout_flag": soc_flags.LAYOUT_FLAG,
        "moved_flag": soc_flags.IDS_FLAG,
        "visit_variable": VISIT_VARIABLE,
        "contents": _named(contents(), names, "items"),
        "conditions": [list(pair) for pair in conditions().items()],
        "monsters": _named(monsters(), kinds, "monsters"),
    }
