"""Holds the numbers the mod and its checks both go by to the two games' own tables.

    uv run python scripts/soc_numbers_cmp.py <the built mod> --gba <the ROM's extract> --rom <the ROM> \\
        --export <FF1 PR's export>

The other checks say "content 20121 is weapon 48" by the same lists the build goes by (``soc_names``, ``soc_ids``,
``soc_languages_wires``), so a wrong number there would be wrong on both sides of them. Here each is held to what
neither list knows:

- **things**: the row a weapon, a piece of armour, an item or a monster of the ROM's is said to be has the ROM's own
  numbers for it (attack, price, HP, experience and so on), FF1 PR's own rows and the mod's alike; a spell that is
  sold, its price and level;
- **story flags**: the ROM's event that sets the flag, looked for among all its events, and FF1 PR's script that sets
  the one it is said to be are won against the same monster, or take the same thing.

Things of one kind that the ROM gives the same numbers (all the items sold for 1 gil, say) could still be changed
over among themselves: the last line says how many there are.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import soc_languages_keys as keys
import soc_languages_wires as wires
import soc_names
from legacy.common.binary import Rom
from legacy.ff1 import events
from legacy.ff1.regions import open_rom
from soc_content import MASTER_DIR
from soc_deeds_mod import STORY_FLAGS
from soc_flags import GBA_MAIN_0
from soc_things_cmp import Contents

LOG = logging.getLogger("soc_numbers_cmp")
Fault = tuple[str, str]
Row = dict[str, Any]

WORN = {
    "evasion": "evasion_rate",
    "price": "buy",
    "sell_price": "sell",
    "strength": "strength",
    "stamina": "vitality",
    "agility": "agility",
    "intellect": "intelligence",
}
# kind -> the ROM's records, the game's table, and what is equal in the two: the ROM's name of it, the game's
KINDS: dict[str, tuple[str, str, dict[str, str]]] = {
    soc_names.WEAPON: (
        "weapons.json",
        "weapon",
        WORN
        | {
            "attack": "attack",
            "accuracy": "accuracy_rate",
            "crit_rate": "critical_rate",
        },
    ),
    soc_names.ARMOR: (
        "armor.json",
        "armor",
        WORN | {"defense": "defense", "weight": "weight"},
    ),
    soc_names.ITEM: ("items.json", "item", {"price": "buy", "sell_price": "sell"}),
    soc_names.SPELL: (
        "spells.json",
        "ability",
        {"price": "buy", "level": "ability_lv"},
    ),
    soc_names.MONSTER: (
        "monsters.json",
        "monster",
        {
            "hp": "hp",
            "exp": "exp",
            "gil": "gill",
            "attack": "attack",
            "hits": "attack_count",
            "accuracy": "accuracy_rate",
            "defense": "defense",
            "evasion": "evasion_rate",
            "magic_defense": "magic_evasion_rate",
            "agility": "agility",
            "intellect": "intelligence",
        },
    ),
}
# a content row's type_id: the table its type_value is a row of
CONTENT_TYPES = {
    soc_names.ITEM: "1",
    soc_names.WEAPON: "2",
    soc_names.ARMOR: "3",
    soc_names.SPELL: "4",
}
KEY_ITEM = "key_item"
CONTENT_TABLE, PARTY_TABLE = "content.csv", "monster_party.csv"
STORY = "ScenarioFlag1"
FIGHTS = frozenset({"Encount", "EncountBoss"})
SETS = b'"SetFlag"'


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


class Tables:
    """The game's tables with the mod's rows in them."""

    def __init__(self, mod: Path, export: Path) -> None:
        self.mod, self.master = mod, export / MASTER_DIR
        self._read: dict[str, dict[int, Row]] = {}

    def __getitem__(self, name: str) -> dict[int, Row]:
        if name not in self._read:
            rows = keys.rows(self.master, name)
            if next(self.mod.rglob(name), None):
                rows = [*rows, *keys.rows(self.mod, name)]
            self._read[name] = {int(r["id"]): r for r in rows}
        return self._read[name]


def _records(path: Path) -> list[Row]:
    data = _read(path)
    return (
        data
        if isinstance(data, list)
        else next(v for v in data.values() if isinstance(v, list))
    )


def rows_of(kind: str, number: int, contents: Contents, tables: Tables) -> list[Row]:
    """The game's rows that a thing of the ROM's is said to be: a monster of the game's own can have one of the
    mod's beside it, for the dungeons."""
    row = row_of(kind, number, contents, tables)
    beside = None
    if kind == soc_names.MONSTER:
        beside = tables[f"{KINDS[kind][1]}.csv"].get(wires.ADDED + number)
    return [r for r in (row, beside if beside is not row else None) if r]


def row_of(kind: str, number: int, contents: Contents, tables: Tables) -> Row | None:
    """The first of them."""
    table = tables[f"{KINDS[kind][1]}.csv"]
    if kind == soc_names.MONSTER:
        own = soc_names.pr_number(kind, number)
        return table.get(wires.ADDED + number if own is None else own)
    content = contents.of({"type": kind, "id": number})
    row = tables[CONTENT_TABLE].get(content[0]) if content else None
    if row is None or row["type_id"] != CONTENT_TYPES[kind]:
        return None
    return table.get(int(row["type_value"]))


def fought(gba: Path) -> set[int]:
    """The monsters of the dungeons' floors and of every event's battle."""
    drawn = _read(gba / "encounters.json")
    used = {f for tiers in drawn["tables"].values() for tier in tiers for f in tier}
    used |= {r["formation"] for r in drawn["event_battles"]}
    return {
        g["monster"]
        for f in _records(gba / "formations.json")
        if f["id"] in used
        for g in f["groups"]
    }


def thing_faults(gba: Path, tables: Tables, alike: Counter[str]) -> Iterator[Fault]:
    contents, met = Contents(gba), fought(gba)
    for kind, (file, _, equal) in KINDS.items():
        seen: Counter[tuple[str, ...]] = Counter()
        for r in _records(gba / file):
            number = r["id"]
            if kind == soc_names.SPELL and not r["price"]:
                continue  # a monster's, or what an item casts: nobody is sold it
            rows = rows_of(kind, number, contents, tables)
            want = {name: str(r[name]) for name in equal}
            if rows:
                seen[tuple(want.values())] += 1
            elif kind != soc_names.MONSTER or number in met:
                yield f"{kind} {number}", "is nothing in the game"
            for row in rows:
                got = {name: row[column] for name, column in equal.items()}
                if off := [name for name in equal if want[name] != got[name]]:
                    yield (
                        f"{kind} {number}",
                        f"is said to be row {row['id']}, whose "
                        + ", ".join(
                            f"{name} is {got[name]}, not {want[name]}" for name in off
                        ),
                    )
        alike[kind] += sum(n for n in seen.values() if n > 1)
    for one in _read(gba / "event_items.json")["event_items"]:
        content = contents.of(
            one
        )  # a key item has no numbers: that it is an item at all
        row = tables[CONTENT_TABLE].get(content[0]) if content else None
        if row is None or row["type_id"] not in CONTENT_TYPES.values():
            yield f"event item {one}", "is nothing in the game"
        elif (
            one["type"] == KEY_ITEM and row["type_id"] != CONTENT_TYPES[soc_names.ITEM]
        ):
            yield f"event item {one}", f"is said to be {row}, which is no item"


def rom_setters(rom: Rom, flags: set[int]) -> dict[int, list[Row]]:
    """The ROM's event that sets each of these story flags; of all its events, the first that does."""
    out: dict[int, list[Row]] = {}
    for first, last, _ in events.event_tables(rom):
        for number in range(first, last + 1):
            at = events.event_offset(rom, number)
            if at is None:
                continue
            commands = events.decode_script(rom, at)
            for c in commands:
                sets = (c["op"], c.get("bank"), c.get("mode")) == (
                    "set_flag",
                    "main",
                    0,
                )
                if sets and c["flag"] in flags:
                    out.setdefault(c["flag"], commands)
    return out


def _marks(command: Row) -> int | None:
    o = command.get("operands") or {}
    if command["mnemonic"] == "SetFlag" and o["sValues"][0] == STORY:
        return o["iValues"][0]
    return None


def game_setters(export: Path, flags: set[int]) -> dict[int, list[Row]]:
    """FF1 PR's script that sets each of these flags, with the one that leads to it by a battle."""
    scripts = {
        path.stem: _read(path)["Mnemonics"]
        for path in export.rglob("sc_*.json")
        if SETS in (raw := path.read_bytes()) or b'"Encount' in raw
    }
    out = {}
    for name, code in scripts.items():
        for flag in {_marks(c) for c in code} & flags:
            before = [
                c
                for other in scripts.values()
                for c in other
                if c["mnemonic"] in FIGHTS and name in c["operands"]["sValues"]
            ]
            out[flag] = before + code
    return out


def story_faults(rom: Rom, gba: Path, tables: Tables, export: Path) -> Iterator[Fault]:
    said = {theirs: own for theirs, own in STORY_FLAGS.items() if own != GBA_MAIN_0}
    theirs, ours = (
        rom_setters(rom, set(STORY_FLAGS)),
        game_setters(export, set(said.values())),
    )
    formations = {f["id"]: f for f in _records(gba / "formations.json")}
    battles = {
        r["battle"]: r["formation"]
        for r in _read(gba / "encounters.json")["event_battles"]
    }
    contents, items = Contents(gba), _read(gba / "event_items.json")["event_items"]
    for flag in STORY_FLAGS.keys() - said.keys():
        if flag in theirs:
            yield (
                f"story flag {flag}",
                "is set by an event of the ROM's, and is the mod's own here",
            )
    for flag, own in said.items():
        want, got = set(), set()
        for c in theirs.get(flag, []):
            if c["op"] == "battle":
                groups = formations[battles[c["battle"]]]["groups"]
                want |= {
                    ("fights", soc_names.pr_number(soc_names.MONSTER, g["monster"]))
                    for g in groups
                }
            elif c["op"] == "take_item":
                want.add(("takes", (contents.of(items[c["index"]]) or [None])[0]))
        for c in ours.get(own, []):
            values = (c.get("operands") or {}).get("iValues", [])
            if c["mnemonic"] in FIGHTS:
                party = tables[PARTY_TABLE][values[0]]
                got |= {
                    ("fights", int(party[f"monster{n}"]))
                    for n in range(1, 10)
                    if party[f"monster{n}"] != "0"
                }
            elif c["mnemonic"] == "UseItem":
                got.add(("takes", values[0]))
        if not want or want != got:
            yield (
                f"story flag {flag}",
                f"comes of {sorted(got)} as FF1 PR's {own}, of {sorted(want)} in the ROM",
            )


def compare(
    mod: Path, gba: Path, rom_path: Path, export: Path
) -> tuple[list[Fault], str]:
    tables, alike = Tables(mod, export), Counter[str]()
    rom = open_rom(rom_path)
    faults = [
        *thing_faults(gba, tables, alike),
        *story_faults(rom, gba, tables, export),
    ]
    told = ", ".join(f"{n} {kind}s" for kind, n in alike.items() if n)
    return faults, f"with another's numbers: {told or 'none'}"


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("mod", type=Path)
    for name in ("--gba", "--rom", "--export"):
        p.add_argument(name, type=Path, required=True)
    a = p.parse_args(argv)
    faults, said = compare(a.mod, a.gba, a.rom, a.export)
    for where, what in faults:
        LOG.error("%s %s", where, what)
    LOG.info("%s: %d faults", said, len(faults))
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main())
