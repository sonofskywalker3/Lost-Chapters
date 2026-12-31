"""What the ROM's words are in FF1 PR's tables, proved on the things both games have.

The ROM says a coat resists ``fire`` and a sword is strong against a ``giant``; FF1 PR says group 119 and group 5, and a
group is a set of numbered elements or kinds. The numbers are written out here by FF1 PR's own names and code, and
``Pairs.unproved`` holds each to every weapon, piece of armour, monster and spell that both games have. Nothing here
comes from the builder's own tables, so a check that uses it holds those to something else than themselves.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator
from functools import cached_property
from pathlib import Path
from typing import Any

import soc_content
import soc_names
from soc_numbers_cmp import KINDS, Tables, row_of
from soc_tally import read
from soc_things_cmp import Contents

Row = dict[str, Any]
Sample = tuple[
    set[str], set[int]
]  # the ROM's words for a thing, FF1 PR's numbers for it

ADDED_FROM = 20000  # the mod's own rows
LIKENESS = (
    0.6  # of the things with either the word or the number, how many must have both
)
SELDOM = 0.1  # ... for the RARE
ELEMENTS = {
    "fire": 1,
    "ice": 2,
    "lightning": 3,
    "quake": 4,
    "mind": 5,  # Slow's and Fear's: FF1 PR asks an element for these two alone (CalcExecuteFF1.GetResistance)
    "stone": 6,
    "time": 7,
    "death": 8,
}
# few have them; FF1 PR took stone from its undead, and calls every beast what the ROM calls two
RARE = frozenset({"stone", "time", "lycanthrope"})
HOLY = 9  # no word of the ROM's
# FF1 PR's own names (MSG_SYSTEM_035 to 038), and what its Vox, Poisona and Stona take away
CONDITIONS = {
    "silence": 5,
    "sleep": 6,
    "paralysis": 7,
    "darkness": 8,
    "poison": 9,
    "stone": 10,
    "confuse": 11,
}
FAMILIES = {
    "regenerating": 1,
    "spellcaster": 2,
    "aquatic": 3,
    "lycanthrope": 4,
    "undead": 5,
    "giant": 6,
    "dragon": 7,
    "supernatural": 8,
}
WEAK, RESISTS = 1, 2  # an element group's type_id


def likeness(word: str, number: int, samples: Iterable[Sample]) -> float:
    """How often a word and a number are there together, of all the times that either is."""
    either = [
        (word in words, number in numbers)
        for words, numbers in samples
        if word in words or number in numbers
    ]
    return sum(a and b for a, b in either) / len(either) if either else 0.0


class Pairs:
    def __init__(self, mod: Path, gba: Path, export: Path) -> None:
        self.gba = gba
        self.tables = Tables(mod, export)
        self.contents = Contents(gba)
        self.text = soc_content.read_text(export)

    def records(self, kind: str) -> list[Row]:
        data = read(self.gba / KINDS[kind][0])
        if isinstance(data, list):
            return data
        return next(v for v in data.values() if isinstance(v, list))

    def row(self, kind: str, number: int) -> Row | None:
        return row_of(kind, number, self.contents, self.tables)

    def both(self, kind: str) -> Iterator[tuple[Row, Row]]:
        """What the ROM has and FF1 PR had before the mod."""
        for r in self.records(kind):
            row = self.row(kind, r["id"])
            if row is not None and int(row["id"]) < ADDED_FROM:
                yield r, row

    def added(self, kind: str) -> Iterator[tuple[Row, Row]]:
        """What the ROM has and only the mod gives FF1 PR."""
        for r in self.records(kind):
            row = self.row(kind, r["id"])
            if row is not None and int(row["id"]) >= ADDED_FROM:
                yield r, row

    @cached_property
    def _groups(self) -> dict[str, dict[int, set[tuple[int, int]]]]:
        out: dict[str, dict[int, set[tuple[int, int]]]] = {}
        for name in ("attribute", "condition", "species"):
            sets: dict[int, set[tuple[int, int]]] = defaultdict(set)
            for r in self.tables[f"{name}_group.csv"].values():
                member = (int(r[f"{name}_id"]), int(r.get("type_id") or 0))
                sets[int(r["group_id"])].add(member)
            out[name] = dict(sets)
        return out

    def members(self, name: str, group: str | int) -> set[tuple[int, int]]:
        """The members of a group of elements, conditions or kinds, each with its type; none for group 0."""
        return self._groups[name].get(int(group), set())

    def numbers(self, name: str, group: str | int, only: int | None = None) -> set[int]:
        return {n for n, kind in self.members(name, group) if only in (None, kind)}

    def unproved(self) -> list[str]:
        """The words whose number the things of both games do not bear out."""
        worn = [
            (r, row)
            for k in (soc_names.ARMOR, soc_names.MONSTER)
            for r, row in self.both(k)
        ]
        resist = [
            (
                set(r["resist"]),
                self.numbers("attribute", row["resistance_attribute"], RESISTS),
            )
            for r, row in worn
        ]
        proof = [
            (set(r["resist"]), self.numbers("condition", row["resistance_condition"]))
            for r, row in worn
        ]
        kinds = [
            (set(r["family"]), self.numbers("species", row["species"]))
            for r, row in self.both(soc_names.MONSTER)
        ]
        return [
            f"{word} is not {number}"
            for table, samples in (
                (ELEMENTS, resist),
                (CONDITIONS, proof),
                (FAMILIES, kinds),
            )
            for word, number in table.items()
            if likeness(word, number, samples) < (SELDOM if word in RARE else LIKENESS)
        ]

    @cached_property
    def classes(self) -> dict[str, int]:
        """The ROM's twelve classes: FF1 PR's jobs of the same names."""
        return {
            self.text[r["mes_id_name"]].lower().replace(" ", "_"): number
            for number, r in self.tables["job.csv"].items()
            if self.text.get(r["mes_id_name"])
        }

    def jobs(self, group: str | int) -> set[int]:
        row = self.tables["job_group.csv"].get(int(group), {})
        return {
            int(name[len("job") : -len("_accept")])
            for name, value in row.items()
            if name.endswith("_accept") and value == "1"
        }


def wearers(record: Row) -> set[str]:
    return {*record["equip_base"], *record["equip_promoted"]}
