"""Which Dawn of Souls item, weapon, armour piece, spell, event item or monster is which of FF1 PR's.

By number, never by the ROM's name: the USA, European and Japanese ROMs number them alike and name them
differently. ``read`` gives an extract's records with ``name`` set to the name the build knows a thing by
in every release: FF1 PR's own English name (from the player's export) for a thing both games have, and
``LABELS`` for a new thing the build's rules name. ``own_name`` stays the ROM's name, the one players see.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import soc_content

ITEM, WEAPON, ARMOR, SPELL = "item", "weapon", "armor", "spell"
MONSTER, KEY_ITEM = "monster", "key_item"
FILE_KINDS = {
    "items.json": ITEM,
    "weapons.json": WEAPON,
    "armor.json": ARMOR,
    "spells.json": SPELL,
    "monsters.json": MONSTER,
}
EVENT_ITEMS_FILE = "event_items.json"

# (first, last, add): Dawn of Souls numbers first..last are FF1 PR content rows number + add (monsters:
# monster rows). FF1 PR 1.2.1.0. What is in no run is not in FF1 PR.
Run = tuple[int, int, int]
RUNS: dict[str, tuple[Run, ...]] = {
    ITEM: (
        *((1, 4, 1), (6, 7, 1), (9, 9, 1), (10, 10, 5), (11, 11, 0), (12, 12, 2)),
        *((13, 14, -1), (16, 18, 1), (31, 31, 1), (33, 35, 1)),
    ),
    KEY_ITEM: ((1, 17, 44),),
    ARMOR: (
        *((1, 1, 133), (2, 3, 143), (4, 4, 144), (5, 5, 146), (6, 6, 141)),
        *((7, 7, 143), (8, 8, 141), (9, 10, 144), (11, 13, 145), (14, 14, 146)),
        *((15, 16, 121), (28, 28, 133), (29, 30, 134), (31, 31, 135), (32, 32, 133)),
        *((33, 33, 135), (34, 34, 136), (35, 35, 127), (36, 36, 137), (42, 42, 133)),
        *((43, 44, 141), (45, 46, 142), (47, 47, 139), (48, 48, 135), (58, 60, 133)),
        *((61, 61, 136), (62, 63, 132), (64, 64, 134), (65, 65, 137)),
    ),
    # two of the added monster abilities (91, 100) share a base one's name, not its row
    SPELL: (
        *((68, 68, 211), (64, 67, 212), (69, 69, 212), (70, 70, 208), (71, 71, 212)),
        *((72, 72, 207), (73, 73, 206), (74, 74, 205), (75, 76, 202), (77, 77, 201)),
        *((78, 78, 200), (79, 87, 212), (88, 88, 191), (89, 90, 212), (91, 91, 129)),
        (100, 100, 196),
    ),
    MONSTER: ((0, 117, 1), (119, 127, 1)),
}
# FF1 PR lists the weapons in another order: the content row of weapon 1, 2, ...
WEAPON_CONTENT = (
    *(104, 63, 118, 71, 114, 73, 106, 96, 105, 64, 122, 72, 78, 107, 97, 65, 81),
    *(115, 109, 83, 86, 76, 79, 89, 77, 74, 75, 120, 110, 119, 121, 87, 123, 82),
    *(67, 116, 80, 100, 92, 103),
)
# the spells of level n: white 4n+1..4n+4 (n from 0), black 32 more, in FF1 PR's order of each four
SPELLS_A_LEVEL, SPELL_LEVELS, BLACK_FIRST = 4, 8, 33
SPELL_ADDS_WHITE = (
    *(212, 213, 211, 212, 218, 216, 217, 213, 220, 221, 219, 220, 224, 225, 223, 224),
    *(228, 229, 227, 228, 232, 233, 231, 232, 236, 237, 235, 236, 240, 241, 239, 240),
)
BLACK_ADDS = (184, 185, 183, 184)  # level 1; four more a level

# new things (not in FF1 PR) that the build's rules name: their Dawn of Souls numbers
LABELS: dict[tuple[str, int], str] = {
    (ITEM, 8): "Megalixir",
    (WEAPON, 41): "Ultima Weapon",
    (WEAPON, 44): "Lightbringer",
    (WEAPON, 53): "Viking Axe",
    (WEAPON, 54): "Rune Axe",
    (WEAPON, 61): "Orichalcum",
    (WEAPON, 64): "Sage's Staff",
    (ARMOR, 22): "Red Jacket",
    (ARMOR, 40): "Zephyr Cape",
    (ARMOR, 41): "Elven Cloak",
    (ARMOR, 55): "Red Cap",
    (ARMOR, 57): "Sage's Mitre",
    (ARMOR, 69): "Angel's Ring",
}


def _spell_runs() -> tuple[Run, ...]:
    white = [(n, n, add) for n, add in enumerate(SPELL_ADDS_WHITE, 1)]
    black = [
        (n, n, BLACK_ADDS[(n - BLACK_FIRST) % 4] + (n - BLACK_FIRST) // 4 * 4)
        for n in range(BLACK_FIRST, BLACK_FIRST + SPELLS_A_LEVEL * SPELL_LEVELS)
    ]
    return (*white, *black)


def pr_number(kind: str, number: int) -> int | None:
    """The FF1 PR content row (a monster's: monster row) of a Dawn of Souls thing; None: it has none."""
    if kind == WEAPON:
        listed = 1 <= number <= len(WEAPON_CONTENT)
        return WEAPON_CONTENT[number - 1] if listed else None
    runs = RUNS.get(kind, ()) + (_spell_runs() if kind == SPELL else ())
    return next((number + add for a, b, add in runs if a <= number <= b), None)


@dataclass(frozen=True)
class Names:
    """FF1 PR's English names, by content row and by monster row."""

    contents: dict[int, str]
    monsters: dict[int, str]

    def known_as(self, kind: str, number: int) -> str | None:
        """What the build calls a Dawn of Souls thing; None: it is new and no rule names it."""
        row = pr_number(kind, number)
        if row is None:
            return LABELS.get((kind, number))
        return (self.monsters if kind == MONSTER else self.contents)[row]


def _table(export: Path, name: str, text: dict[str, str]) -> dict[int, str]:
    path = export / soc_content.MASTER_DIR / f"{name}.csv"
    with path.open(encoding="utf-8", newline="") as f:
        return {
            int(r["id"]): soc_content.MARKUP.sub("", text.get(r["mes_id_name"], ""))
            for r in csv.DictReader(f)
        }


@lru_cache(maxsize=2)
def names(export: Path) -> Names:
    text = soc_content.read_text(export)
    return Names(_table(export, "content", text), _table(export, "monster", text))


def keyed(
    records: list[dict[str, Any]], known: Names, kind: str | None = None
) -> list[dict[str, Any]]:
    """The records, of ``kind`` or each of its own ``type``, with ``name`` the build's name and
    ``own_name`` the ROM's. A new thing no rule names
    keeps the ROM's name, which must not be taken for one of FF1 PR's."""
    named = [known.known_as(kind or r["type"], r["id"]) for r in records]
    taken = {soc_content.norm(n) for n in named if n}
    out = []
    for r, name in zip(records, named, strict=True):
        own = r["name"]
        if name is None and own and soc_content.norm(own) in taken:
            raise ValueError(f"{kind} {r['id']}: new, but named like FF1 PR's {own}")
        out.append({**r, "name": name or own, "own_name": own})
    return out


def read(gba_dir: Path, file: str, export: Path) -> Any:
    """A list of the extract (``FILE_KINDS``, or the event items), its records named as the build
    names them."""
    data = json.loads((gba_dir / file).read_text(encoding="utf-8"))
    known = names(export)
    if file == EVENT_ITEMS_FILE:
        return keyed(data["event_items"], known)
    return keyed(data, known, FILE_KINDS[file])
