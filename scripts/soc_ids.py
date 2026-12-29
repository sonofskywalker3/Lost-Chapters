"""The one place that hands out the ids of Soul of Chaos's new master-table rows.

A mod that numbers its rows "one more than the table's highest" shares its ids with every other mod
that does the same, and Magicite keeps one row per id. So every Lost Chapters pack has a block of its
own, ``BLOCK_SIZE`` ids in each table of its game, far above the game's ids and every range found in
other projects, and below 32768.

A row that stands for one thing of Dawn of Souls has that thing's own number in its id (``own``), so its
id never changes when the mod grows: a save keeps content, condition and monster ids. The other tables
count up from a part's first id (``first``).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import NamedTuple

FIRST_BLOCK, BLOCK_SIZE, BLOCKS = 20000, 4000, 3
SOUL_OF_CHAOS = 0  # this pack's block among FF1's: 20000-23999
BLOCK = range(
    FIRST_BLOCK + SOUL_OF_CHAOS * BLOCK_SIZE,
    FIRST_BLOCK + (SOUL_OF_CHAOS + 1) * BLOCK_SIZE,
)


class Part(NamedTuple):
    """Some of a table's rows: where they start in the block, and the room they have."""

    offset: int
    size: int


ALL = "all"
ITEM, WEAPON, ARMOR, EVENT_ITEM, ABILITY = (
    "item",
    "weapon",
    "armor",
    "event item",
    "ability",
)
WHOLE = {ALL: Part(0, BLOCK_SIZE)}
# table, or table.column for the number several rows share -> its parts. A thing and its content row have
# the same number: weapons and armour count by Dawn of Souls' list order, which FF1 PR's lists break ties by
THINGS = {
    ITEM: Part(0, 100),
    WEAPON: Part(100, 100),
    ARMOR: Part(200, 100),
    EVENT_ITEM: Part(300, 100),
    ABILITY: Part(400, 200),
}
PARTS: dict[str, dict[str, Part]] = {
    "content": THINGS,
    "item": {k: THINGS[k] for k in (ITEM, EVENT_ITEM)},
    "weapon": {WEAPON: THINGS[WEAPON]},
    "armor": {ARMOR: THINGS[ARMOR]},
    "ability": {ABILITY: THINGS[ABILITY]},
    "battle_equipment_asset": WHOLE,  # + the weapon's number
    "battle_effect_asset": WHOLE,
    "battle_background_asset": WHOLE,  # + the background's number
    "condition": WHOLE,
    "condition_group": WHOLE,
    "condition_group.group_id": WHOLE,
    "attribute_group": WHOLE,
    "attribute_group.group_id": WHOLE,
    "species_group": WHOLE,
    "species_group.group_id": WHOLE,
    "job_group": WHOLE,
    # + the monster's number: 128 on are Soul of Chaos's own, below are copies of the main game's
    "monster": WHOLE,
    "monster_asset": WHOLE,
    "monster_ai_script": WHOLE,
    "monster_party": WHOLE,
    "monster_set": WHOLE,
    "picture_book": WHOLE,
    "picture_book_group": WHOLE,
    "habitat_point": WHOLE,
    "habitat_point_group": WHOLE,
    "gps_point": WHOLE,
    "mapobject": {
        "statue": Part(0, 10),
        "clear": Part(10, 1),
        "flame": Part(11, 1),
        "sprite": Part(100, 900),
    },
    "product": WHOLE,
    # a product's group is a shop's, or an inn's price, which has no product_group row
    "product_group": {"shop": Part(0, 100), "price": Part(100, 100)},
    "script": {"boss": Part(0, 100), "event": Part(100, BLOCK_SIZE - 100)},
}
# Ids that stay where 0.1.0 put them: the game's own maps end at 802, map scripts at 172 and areas far
# below 900, so no mod that counts on from them comes near. A save names its map in several places, one of
# them packed into a variable, and other tools know these maps by their numbers.
KEPT = {
    "map": range(899, 1000),
    "map_script": range(899, 1000),
    "area": range(900, 1000),
}


def first(table: str, part: str = ALL) -> int:
    """The first id of a part of a table (or of a ``table.column``)."""
    return BLOCK.start + PARTS[table][part].offset


def own(table: str, number: int, part: str = ALL) -> int:
    """The id of the row for the thing Dawn of Souls numbers ``number``."""
    if not 0 <= number < PARTS[table][part].size:
        raise ValueError(f"{table} has no room for {part} {number}")
    return first(table, part) + number


def outside(table: str, ids: Iterable[int]) -> list[int]:
    """The ids that are in none of the ranges the table's new rows may have."""
    if table in KEPT:
        return [i for i in ids if i not in KEPT[table]]
    parts = [(first(table, p), size) for p, (_, size) in PARTS.get(table, {}).items()]
    return [i for i in ids if not any(at <= i < at + n for at, n in parts)]
