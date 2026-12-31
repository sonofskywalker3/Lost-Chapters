"""Compare what a built Soul of Chaos tells its plugin about items, gear and abilities with the ROM.

    uv run python scripts/soc_told_gear_cmp.py <mod> --gba <the ROM's extract> --export <FF1 PR's export>

FF1 PR has no item that raises a stat for good, no sword that hits as hard as its bearer is well, no attack of exactly
1 damage, and no spell for an item that is not worn. The plugin does those, by ``items.json`` and ``abilities.json``.
Here:

- **what raises a stat**: every item of the ROM's that does, the stat, and by how much;
- **what casts a spell in battle**: every added item that does, and FF1 PR's number for the spell. An item with an
  effect in battle that none of FF1 PR's own items has must be among them: the game finds nothing to work with and the
  battle stops. For a game that does not take the spell from the plugin there is a second table (``without-casts``):
  those of them that do damage, each as it is but for its effect in battle, which is none;
- **gear with an effect of its own**: the thing named is the ROM's, and its attack is the ROM's;
- **the constants** the plugin works with (Holy, the undead, fire) are FF1 PR's numbers for those;
- **fixed damage**: the abilities of the ROM's that do it, and how much.

Exit 1 when one differs, or when there is nothing to compare.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import soc_languages_keys as keys
import soc_names
import soc_tally
from soc_numbers_cmp import CONTENT_TABLE, CONTENT_TYPES
from soc_pairs import ADDED_FROM, ELEMENTS, FAMILIES, Pairs, Row
from soc_tally import Result, Tally

STATS = {
    "max_hp_up": "max_hp",
    "max_mp_up": "charges",
    "strength_up": "power",
    "stamina_up": "vitality",
    "intellect_up": "intelligence",
    "agility_up": "agility",
    "luck_up": "luck",
}
PLUS = 0x103  # the ROM's power for +1 to +3
CHARGES = 1  # the Soma Drop's, for the ROM's 5 MP: FF1 PR has charges (decided)
# What the ROM's code does for one weapon or piece of armour alone, and the plugin after it
EFFECTS = {
    "drain_quarter": (soc_names.WEAPON, 61),  # Orichalcum
    "power_from_hp": (soc_names.WEAPON, 41),  # Ultima Weapon
    "sure_critical": (soc_names.WEAPON, 54),  # Rune Axe
    "holy_half_more": (soc_names.WEAPON, 64),  # Sage's Staff
    "fire_immune": (soc_names.ARMOR, 22),  # Red Jacket
    "cancel_third": (soc_names.ARMOR, 41),  # Elven Cloak
}
# ... and what its records say: the field, the plugin's name for it
BOOSTS = {"hp_boost_percent": "max_hp", "mp_boost_percent": "charges"}
ATTACK = "attack_"
CASTS = "cast_spell"
BATTLE, NOTHING, POWER = "battle_function_group_id", 0, "standard_value"
HOLY_SPELL = 30
FIXED, ADDED_ABILITIES = "fixed_damage", 20400


def without_casts(mod: Path) -> dict[int, Row]:
    """The rows of the table for a game that does not take the spell from the plugin."""
    found = sorted((mod / keys.WITHOUT_CASTS).rglob("item.csv"))
    out: dict[int, Row] = {}
    for path in found:
        with path.open(encoding="utf-8", newline="") as f:
            out |= {int(r["id"]): r for r in csv.DictReader(f)}
    return out


class ToldGear:
    def __init__(self, mod: Path, gba: Path, export: Path) -> None:
        self.pairs = Pairs(mod, gba, export)
        self.items = soc_tally.told(mod, "items.json")
        self.abilities = soc_tally.told(mod, "abilities.json")
        self.tally = Tally(
            *("raisers", "casts", "without casts"),
            *("gear", "attacks", "constants", "fixed damage"),
        )
        self.without = without_casts(mod)

    def raisers(self) -> None:
        want = {}
        for r in self.pairs.records(soc_names.ITEM):
            if stat := STATS.get(r["field_effect"]):
                row = self.pairs.row(soc_names.ITEM, r["id"]) or {"id": "no item"}
                amount = "plus" if r["power"] == PLUS else r["power"]
                if stat == "charges":
                    amount = CHARGES
                want[row["id"]] = {"stat": stat, "amount": amount}
        got = self.items.get("raisers", {})
        for number in sorted(want.keys() | got.keys()):
            self.tally.hold(
                *("raisers", f"item {number}", got.get(number), want.get(number))
            )

    def casts(self) -> None:
        want = {}
        for r, row in self.pairs.added(soc_names.ITEM):
            if r["field_effect"] == CASTS and r["battle_spell"] is not None:
                want[row["id"]] = self.row(soc_names.SPELL, r["battle_spell"])[1]
        got = self.items.get("casts", {})
        for number in sorted(want.keys() | got.keys()):
            self.tally.hold(
                *("casts", f"item {number}", got.get(number), want.get(number))
            )
        rows = self.pairs.tables["item.csv"]
        own = {int(r[BATTLE]) for n, r in rows.items() if n < ADDED_FROM} | {NOTHING}
        for n, r in rows.items():
            if n >= ADDED_FROM and int(r[BATTLE]) not in own and str(n) not in got:
                self.tally.wrong(f"item {n}", "the plugin is not told what it casts")
        # a damage spell the game cannot find stops the battle for good
        kept = {
            n: {**r, BATTLE: str(NOTHING)}
            for n, r in rows.items()
            if str(n) in want and int(r[POWER])
        }
        for n in sorted(kept.keys() | self.without.keys()):
            self.tally.hold(
                *("without casts", f"item {n}", self.without.get(n), kept.get(n))
            )

    def gear(self) -> None:
        want = dict(EFFECTS)
        for kind in (soc_names.WEAPON, soc_names.ARMOR):
            for r in self.pairs.records(kind):
                for field, name in BOOSTS.items():
                    if r[field]:
                        want[f"{name}_{r[field]}"] = (kind, r["id"])
        told = self.items.get("gear", {})
        lists = {name: v for name, v in told.items() if isinstance(v, list)}
        for name in sorted(want.keys() | lists.keys()):
            things = [self.thing(content) for content in lists.get(name, [])]
            wanted = [self.row(*want[name])] if name in want else []
            self.tally.hold("gear", name, things, wanted)
        attacks = {k: v for k, v in told.items() if k.startswith(ATTACK)}
        weapons = {
            c for v in lists.values() for c in v if self.thing(c)[0] == soc_names.WEAPON
        }
        self.tally.hold(
            *("attacks", "the weapons told of", sorted(attacks)),
            sorted(f"{ATTACK}{c}" for c in weapons),
        )
        by_row = {
            self.row(soc_names.WEAPON, r["id"]): r["attack"]
            for r in self.pairs.records(soc_names.WEAPON)
        }
        for key, attack in attacks.items():
            thing = self.thing(int(key.removeprefix(ATTACK)))
            self.tally.hold("attacks", key, attack, by_row.get(thing))

    def thing(self, content: int) -> tuple[str, int]:
        """What a content number is: its kind, and its row."""
        row = self.pairs.tables[CONTENT_TABLE].get(content, {})
        kinds = {number: kind for kind, number in CONTENT_TYPES.items()}
        return kinds.get(row.get("type_id"), "nothing"), int(row.get("type_value", 0))

    def row(self, kind: str, number: int) -> tuple[str, int]:
        row = self.pairs.row(kind, number)
        return kind, int(row["id"]) if row else 0

    def constants(self) -> None:
        told = self.items.get("gear", {})
        holy = self.row(soc_names.SPELL, HOLY_SPELL)[1]
        for name, want in (
            ("holy_ability", holy),
            ("undead_species", FAMILIES["undead"]),
            ("fire_attribute", ELEMENTS["fire"]),
        ):
            self.tally.hold("constants", name, told.get(name), want)

    def fixed_damage(self) -> None:
        want = {
            str(ADDED_ABILITIES + r["id"]): r["power"]
            for r in self.pairs.records(soc_names.SPELL)
            if r["type"] == FIXED
        }
        self.tally.hold("fixed damage", "abilities", self.abilities.get(FIXED), want)


def compare(mod: Path, gba: Path, export: Path) -> Result:
    told = ToldGear(mod, gba, export)
    told.raisers()
    told.casts()
    told.gear()
    told.constants()
    told.fixed_damage()
    for word in told.pairs.unproved():
        told.tally.wrong("the ROM's words", word)
    return told.tally.result()


def main(argv: list[str] | None = None) -> int:
    return soc_tally.run(compare, __doc__, ("gba", "export"), argv)


if __name__ == "__main__":
    sys.exit(main())
