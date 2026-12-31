"""Weaknesses and resistances as FF1 Pixel Remaster attribute and condition groups.

A PR monster or armour names an attribute group (elements: type 1 weak, 2 resists) and a
condition group (statuses it resists). Read from the base game's rows against Dawn of Souls'
(FF1 PR 1.2.1.0 export): the GBA's elements are attributes 1-8, its status resistances conditions.
Paralysis is a condition and the mind element 5: FF1 PR asks a condition group for every ailment
(CalcExecuteFF1.AddConditionExection), an element only for Slow and Fear; resisting stone also resists the stone status, and undead are weak to attribute 9
(holy) and never resist the stone element. Checked on the base rows: the 40 armours all agree;
of 127 monsters, 123 status groups and 112 element groups agree (the others are the PR's own
changes to a few fiends).
"""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import soc_ids
from soc_build import MASTER_DIR, ModWriter, add_rows

ATTRIBUTES = {
    "fire": 1,
    "ice": 2,
    "lightning": 3,
    "quake": 4,
    "mind": 5,  # Slow and Fear; no other ailment asks for an element in FF1 PR
    "stone": 6,
    "time": 7,
    "death": 8,
}
CONDITIONS = {
    "silence": 5,
    "sleep": 6,
    "paralysis": 7,  # what Hold does
    "darkness": 8,
    "poison": 9,
    "confuse": 11,
}
STONE_STATUS = 10  # resisted with the stone element
HOLY = 9
UNDEAD = "undead"
WEAK, RESIST = 1, 2
CONDITION_TYPE = 1
NONE_GROUP = "0"

Group = frozenset[tuple[int, int]]


def attribute_set(weak: list[str], resist: list[str], family: list[str] = ()) -> Group:
    out = {(ATTRIBUTES[e], WEAK) for e in weak if e in ATTRIBUTES}
    out |= {(ATTRIBUTES[e], RESIST) for e in resist if e in ATTRIBUTES}
    if UNDEAD in family:
        # the PR's undead are weak to holy and none resists the stone element (every base one)
        out.add((HOLY, WEAK))
        out.discard((ATTRIBUTES["stone"], RESIST))
    return frozenset(out)


def condition_set(resist: list[str]) -> Group:
    out = {(CONDITIONS[s], CONDITION_TYPE) for s in resist if s in CONDITIONS}
    if "stone" in resist:
        out.add((STONE_STATUS, CONDITION_TYPE))
    return frozenset(out)


@dataclass
class Groups:
    """The game's groups of one table, and those the build adds."""

    table: str
    key: str  # the member column: attribute_id or condition_id
    header: list[str]
    by_set: dict[Group, str]
    next_row: int
    next_group: int
    added: list[list[str]] = field(default_factory=list)

    def id_for(self, members: Group) -> str:
        if not members:
            return NONE_GROUP
        if members not in self.by_set:
            gid = str(self.next_group)
            self.next_group += 1
            for member, kind in sorted(members):
                row = {
                    "id": str(self.next_row),
                    "group_id": gid,
                    self.key: str(member),
                    "type_id": str(kind),
                }
                row.setdefault("mes_id_name", "None")
                row.setdefault("invocation_rate", "0")
                self.added.append([row.get(h, "0") for h in self.header])
                self.next_row += 1
            self.by_set[members] = gid
        return self.by_set[members]


def load(export: Path, table: str, key: str) -> Groups:
    with (export / MASTER_DIR / f"{table}.csv").open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        header = list(reader.fieldnames or [])
    sets: dict[str, set[tuple[int, int]]] = defaultdict(set)
    for r in rows:
        sets[r["group_id"]].add((int(r[key]), int(r["type_id"])))
    by_set: dict[Group, str] = {}
    for gid, members in sorted(sets.items(), key=lambda kv: int(kv[0])):
        by_set.setdefault(frozenset(members), gid)
    return Groups(
        table,
        key,
        header,
        by_set,
        soc_ids.first(table),
        soc_ids.first(f"{table}.group_id"),
    )


@dataclass
class Resist:
    attributes: Groups
    conditions: Groups

    def ids(
        self, weak: list[str], resist: list[str], family: list[str] = ()
    ) -> tuple[str, str]:
        return (
            self.attributes.id_for(attribute_set(weak, resist, family)),
            self.conditions.id_for(condition_set(resist)),
        )

    def write(self, export: Path, mod: ModWriter) -> None:
        for g in (self.attributes, self.conditions):
            if g.added:
                add_rows(mod, export, g.table, g.added)


def open_tables(export: Path) -> Resist:
    return Resist(
        load(export, "attribute_group", "attribute_id"),
        load(export, "condition_group", "condition_id"),
    )
