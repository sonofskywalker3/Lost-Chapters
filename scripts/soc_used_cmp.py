"""Hold everything a built Soul of Chaos adds to a battle to the list of what has been used in one, in the game.

    uv run python scripts/soc_used_cmp.py <mod> --export <FF1 PR's export>

The tables can be right to the last number and the battle still stop for good: the Fangs' rows were the ROM's, and FF1
PR had no spell to give them. Only using the thing shows it. ``soc_used_in_battle.tsv`` names each thing that was used
in a battle in the game with the next turn seen after it, and what it did then. The row whose verdict shows it is in
a list of its own, kept with the records (``ROWS``).
Here everything of these kinds in the build must be on that list, doing what it did when it was seen:

- **item**: what a battle's item list can use;
- **weapon**: every weapon the mod adds, for its swing alone (``hits.json`` has the colours of one);
- **armour**, and what else a weapon does: casts a spell when it is used, slays a kind, gives an ailment or an element,
  puts its wearer in a condition, or has a rule of its own in the plugin (``items.json``);
- **ability**: every ability the mod adds, with what the plugin changes in its picture (``hits.json``);
- **borrowed**: an ability of FF1 PR's own that none of its monsters use and one of the mod's does;
- **touch**: a monster whose blow gives an ailment or has an element;
- **hook**: each place where the plugin steps into a battle, by the things that go through it (``soc_battle_hooks.py``).
  The tables do not show these: a new one that is on no list is refused.

What a thing only withstands is not here: ``soc_gear_cmp.py`` and ``soc_monsters_cmp.py`` hold that to the ROM. An
entry the build no longer has is a fault too, and so is one without a row, or whose row or verdict is not in the
records (``soc_records.py``). Exit 1 when one differs, or when there is nothing to compare.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path

import soc_battle_hooks
import soc_records
import soc_tally
from soc_battle_hooks import BATTLES_TOO, EVERY, NONE, Hook, Line
from soc_monsters_cmp import AI_DIR
from soc_numbers_cmp import Row, Tables
from soc_pairs import ADDED_FROM
from soc_tally import Result, Tally

LIST = Path(__file__).with_name("soc_used_in_battle.tsv")
ROWS = Path(__file__).with_name("soc_used_rows.tsv")
ITEM, WEAPON, ARMOUR, ABILITY = "item", "weapon", "armour", "ability"
BORROWED, TOUCH, HOOK = "borrowed", "touch", "hook"
KINDS = (ITEM, WEAPON, ARMOUR, ABILITY, BORROWED, TOUCH)
NOTHING = frozenset({"", "0", "None"})
# What a row says of what a thing does in battle: the list's word for it, and the column
USED = {
    "function": "battle_function_group_id",
    "power": "standard_value",
    "reach": "battle_renge_id",
    "condition": "condition_group_id",
    "element": "attribute_id",
}
SHOWN = {"picture": "attle_effect_asset_id"}  # FF1 PR's own spelling, for an item
CAST = {
    "type": "type_id",
    **USED,
    "hit": "adding_hit_rate",
    "picture": "battle_effect_asset_id",
    "program": "process_prog",
}
GEAR = {
    "casts": "trigger_ability_id",
    "slays": "effective_species",
    "element": "attribute_id",
    "elements": "attribute_group_id",
    "gives": "additional_condition_group_id",
    "wears": "wear_condition_group_id",
    "program": "process_prog",
}
# the rules of the plugin that ask one more number of items.json, for every piece at once
ASKS = {
    "drain_quarter": "undead_species",
    "holy_half_more": "holy_ability",
    "fire_immune": "fire_attribute",
}
SWING = PICTURE = "battle_effect_asset_id"  # a weapon's hit; an ability's
BLOW = {"gives": "attack_plus", "group": "attack_plus_group", "by": "attack_attribute"}

Key = tuple[str, int]  # the kind, and its number in FF1 PR
Things = dict[Key, str]  # what each does


def said(row: Row, columns: dict[str, str]) -> list[str]:
    return [
        f"{word} {row[column]}"
        for word, column in columns.items()
        if row.get(column, "") not in NOTHING
    ]


def added(rows: dict[int, Row]) -> Iterator[tuple[int, Row]]:
    return ((n, r) for n, r in sorted(rows.items()) if n >= ADDED_FROM)


class Built:
    """What the build adds to a battle."""

    def __init__(self, mod: Path, export: Path) -> None:
        self.tables = Tables(mod, export)
        self.scripts = (mod / "monster_ai" / AI_DIR, export / "monster_ai" / AI_DIR)
        self.told = soc_tally.told(mod, "items.json")
        self.hits = soc_tally.told(mod, "hits.json")
        self.plugins: set[Key] = set()  # what the plugin makes them do
        self.unread: dict[int, None] = {}  # monsters whose script is not there
        self.fixed = soc_tally.told(mod, "abilities.json").get("fixed_damage", {})

    def things(self) -> Things:
        found = [*self.items(), *self.gear(), *self.abilities()]
        found += [*self.borrowed(), *self.touches()]
        return {(kind, n): ", ".join(does) for kind, n, does in found if does}

    def items(self) -> Iterator[tuple[str, int, list[str]]]:
        casts = self.told.get("casts", {})
        for n, row in added(self.tables["item.csv"]):
            spell = [f"casts {casts[str(n)]}"] if str(n) in casts else []
            if spell:
                self.plugins.add((ITEM, n))
            if spell or row[USED["function"]] not in NOTHING:
                yield ITEM, n, [*said(row, USED | SHOWN), *spell]

    def gear(self) -> Iterator[tuple[str, int, list[str]]]:
        rules: defaultdict[int, list[str]] = defaultdict(list)
        told = self.told.get("gear", {})
        for name, numbers in sorted(told.items()):
            asked = f" of {told.get(ASKS[name])}" if name in ASKS else ""
            for n in numbers if isinstance(numbers, list) else ():
                rules[n].append(f"{name}{asked}")
        for kind, table in ((WEAPON, "weapon.csv"), (ARMOUR, "armor.csv")):
            for n, row in added(self.tables[table]):
                own = rules.pop(n, [])
                swing, coloured = self.swing(row) if kind == WEAPON else ([], False)
                if own or coloured:
                    self.plugins.add((kind, n))
                yield kind, n, [*said(row, GEAR), *own, *swing]
        for n, names in rules.items():  # one of FF1 PR's own
            self.plugins.add((WEAPON, n))
            yield WEAPON, n, names

    def swing(self, row: Row) -> tuple[list[str], bool]:
        """The picture of a weapon's hit, none too, with the colours the plugin gives it; and whether it gives any."""
        picture = row.get(SWING) or "0"
        colours = self.hits.get(picture, {}).get("colours")
        own = f" in {json.dumps(colours, sort_keys=True)}" if colours else ""
        return [f"swing {picture}{own}"], bool(colours)

    def abilities(self) -> Iterator[tuple[str, int, list[str]]]:
        for n, row in added(self.tables["ability.csv"]):
            fixed = [f"always {self.fixed[str(n)]}"] if str(n) in self.fixed else []
            changed = self.changed(row.get(PICTURE, ""))
            if fixed or changed:
                self.plugins.add((ABILITY, n))
            yield ABILITY, n, [*said(row, CAST), *changed, *fixed]

    def changed(self, picture: str) -> list[str]:
        """What the plugin changes in an ability's picture: which kinds of change, and a sum that no other values have."""
        if (change := self.hits.get(picture)) is None:
            return []
        told = json.dumps(change, sort_keys=True).encode()
        return [
            f"changed: {' '.join(sorted(change))} {hashlib.sha256(told).hexdigest()[:8]}"
        ]

    def acts(self, monster: Row) -> set[int]:
        row = self.tables["monster_ai_script.csv"].get(int(monster["script_id"]))
        name = f"{row['script_name']}.json" if row else ""
        path = next((p for d in self.scripts if (p := d / name).is_file()), None)
        if path is None:
            self.unread[int(monster["id"])] = None
            return set()
        return {
            ability
            for m in soc_tally.read(path)["Mnemonics"]
            if m["mnemonic"] == "Act"
            for ability in m["operands"]["iValues"]
        }

    def borrowed(self) -> Iterator[tuple[str, int, list[str]]]:
        own: set[int] = set()
        by: defaultdict[int, list[int]] = defaultdict(list)
        for n, row in sorted(self.tables["monster.csv"].items()):
            if n < ADDED_FROM:
                own |= self.acts(row)
            else:
                for ability in self.acts(row):
                    by[ability].append(n)
        if not own:
            yield BORROWED, 0, ["FF1 PR's own monsters' scripts are not in the export"]
        for ability in sorted(by.keys() - own):
            if ability < ADDED_FROM:
                yield BORROWED, ability, [f"by {n}" for n in by[ability]]

    def touches(self) -> Iterator[tuple[str, int, list[str]]]:
        for n, row in added(self.tables["monster.csv"]):
            yield TOUCH, n, said(row, BLOW)


def seen(path: Path) -> Things:
    """The list: what each thing did when it was used."""
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    out = {(r["kind"], int(r["id"])): r["does"] for r in rows}
    if len(out) != len(rows):
        raise ValueError(f"{path.name} names a thing twice")
    return out


def shown(path: Path) -> dict[str, str]:
    """The row that shows each thing of the two lists, by the name a fault gives it; none where the list is not there."""
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    out = {r["what"]: r["row"].strip() for r in rows}
    if len(out) != len(rows):
        raise ValueError(f"{path.name} names a thing twice")
    return out


def held(built: Things, listed: Things) -> Result:
    tally = Tally(*KINDS)
    for kind, n in sorted(built.keys() | listed.keys()):
        where, does = f"{kind} {n}", built.get((kind, n))
        did = listed.get((kind, n))
        if did is None:
            tally.wrong(where, f"never seen used in a battle in the game ({does})")
        if does is None:
            tally.wrong(where, "listed, and not in the build")
        elif did is not None:
            tally.hold(kind, where, does, did, "since it was seen used it does")
    return tally.result()


def named(hook: Hook) -> str:
    return f"plugin {hook.owner}, {hook.target}"


def hooked(
    hooks: list[Hook], lines: dict[Hook, Line], things: Things, plugins: set[Key]
) -> Result:
    """Where the plugin steps into a battle, by the used things that go through it; and each thing the plugin makes do
    what it does (``plugins``), by where it goes through."""
    tally = Tally(HOOK)
    known = {f"{kind} {n}" for kind, n in things}
    for hook in sorted({*hooks, *lines}):
        where, line = named(hook), lines.get(hook)
        if line is None:
            tally.wrong(where, "steps into a battle, and is on no list")
        elif hook not in hooks:
            tally.wrong(where, "listed, and not in the plugin")
        elif line.acts_on == (NONE,) and hook.target in BATTLES_TOO:
            tally.wrong(where, "runs in battles too, and is listed as in none")
        elif line.acts_on in ((EVERY,), (NONE,)):
            tally.hold(HOOK, where, bool(line.what), True, "says why")
        elif not line.acts_on:
            tally.wrong(where, "listed without what goes through it")
        else:
            unknown = [x for x in line.acts_on if x not in known]
            tally.hold(HOOK, where, unknown, [], "not in the build")
    told = {x for hook in hooks if hook in lines for x in lines[hook].acts_on}
    for kind, n in sorted(plugins):
        if f"{kind} {n}" not in told:
            tally.wrong(f"{kind} {n}", "is the plugin's work, and on no hook's line")
    return tally.result()


def rows_named(
    listed: Things, lines: dict[Hook, Line], rows: dict[str, str]
) -> tuple[dict[str, str], list[soc_tally.Fault]]:
    """What must have a row that shows it, each with its row; and the rows given for what is on no list."""
    must = {f"{kind} {n}" for kind, n in listed}
    must |= {named(h) for h, x in lines.items() if x.acts_on != (NONE,)}
    known = must | {named(h) for h in lines}
    by = {
        what: rows.get(what, "")
        for what in sorted(known)
        if what in must or what in rows
    }
    return by, [
        (what, "has a row, and is on no list") for what in rows if what not in known
    ]


def compare(mod: Path, export: Path, plugin: Path = soc_battle_hooks.PLUGIN) -> Result:
    built = Built(mod, export)
    things, listed = built.things(), seen(LIST)
    unread = [
        (f"monster {n}", "has no script to read what it does in a battle from")
        for n in built.unread
    ]
    lines = soc_battle_hooks.listed()
    faults, said = held(things, listed)
    more, also = hooked(
        soc_battle_hooks.in_battle(plugin), lines, things, built.plugins
    )
    by, stray = rows_named(listed, lines, shown(ROWS))
    rows = soc_records.unshown(soc_records.root(), by)
    return [*unread, *faults, *more, *stray, *rows], f"{said}, {also}"


def main(argv: list[str] | None = None) -> int:
    return soc_tally.run(compare, __doc__, ("export",), argv)


if __name__ == "__main__":
    sys.exit(main())
