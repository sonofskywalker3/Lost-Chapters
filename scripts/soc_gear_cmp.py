"""Compare what the weapons, armour and items of a built Soul of Chaos do with the ROM.

    uv run python scripts/soc_gear_cmp.py <mod> --gba <the ROM's extract> --export <FF1 PR's export>

``soc_numbers_cmp`` holds their numbers (attack, price, stats). Here is what those numbers do not say, for everything
the mod adds:

- **who wears it**: the classes of the ROM's record, by FF1 PR's jobs of the same names;
- **what a weapon casts** when used in battle, whom it is made to slay, its element; it gives no ailment and its blow
  has no other effect, for the ROM's has none;
- **what a piece of armour holds off**: elements and ailments;
- **what an item does**: to whom, where, with which function, how much. FF1 PR's own item of the same effect gives the
  function; one that casts a spell has the function, strength, element and targets of FF1 PR's spell, and its target is
  looked for on the side the ROM's spell is for;
- **that a shop buys it**, when the ROM's does.

FF1 PR counts charges where Dawn of Souls has MP. A Turbo Ether gives three times an Ether's, as in the ROM; the
Faerie Tonic, which raises max MP for a battle, fills all nine (decided).

Exit 1 when one differs, or when there is nothing to compare.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import soc_names
import soc_tally
from soc_pairs import CONDITIONS, ELEMENTS, FAMILIES, RESISTS, Pairs, wearers
from soc_tally import Result, Tally

Row = dict[str, Any]
GEAR = (soc_names.WEAPON, soc_names.ARMOR)
ITEM, SPELL = soc_names.ITEM, soc_names.SPELL

MENU, BATTLE = "menu_function_group_id", "battle_function_group_id"
AMOUNT = "standard_value"
ONE_ALLY, ALL_ALLIES = "1", "2"
RANGES = ("renge_id", "menu_renge_id", "battle_renge_id")
RAISES = "_up"  # what raises a stat for good: the plugin does it (soc_told_gear_cmp)
CAST, TONIC = "cast_spell", "faerie_tonic"
LIKE = {TONIC: "restore_mp"}
FULL = 9
USED = {"anytime": (True, True), "battle": (False, True), "field": (True, False)}
CARRIED = ("attribute_id", AMOUNT, *RANGES)  # from a spell to the item that casts it
AIM, AT_PARTY = "system_id", {1, 2, 4}  # FF1 PR points at the party first (else foes)
PLAIN = (
    "attribute_group_id",
    "additional_condition_group_id",
    "wear_function_group_id",
)
NOT_SOLD = "sales_not_possible"


class Gear:
    def __init__(self, mod: Path, gba: Path, export: Path) -> None:
        self.pairs = Pairs(mod, gba, export)
        self.spells = {r["id"]: r for r in self.pairs.records(SPELL)}
        self.tally = Tally(
            *(
                "wearers",
                "casts",
                "slays",
                "weapons' elements",
                "weapons' other effects",
            ),
            *(
                "resistances",
                "items' functions",
                "items' amounts",
                "items' targets",
                "sales",
            ),
        )

    def worn(self) -> None:
        for kind in GEAR:
            for r, row in self.pairs.added(kind):
                where = f"{r['name']} ({kind} {row['id']})"
                classes = self.pairs.classes
                want = {classes[name] for name in wearers(r)}
                got = self.pairs.jobs(row["equip_job_group_id"])
                self.tally.hold("wearers", where, sorted(got), sorted(want))
                self.casts(where, r, row)
                if kind == soc_names.WEAPON:
                    self.blow(where, r, row)
                else:
                    self.resists(where, r, row)

    def casts(self, where: str, r: Row, row: Row) -> None:
        spell = self.pairs.row(SPELL, r["cast_spell"]) if r["cast_spell"] else {"id": 0}
        want = int(spell["id"]) if spell else "a spell FF1 PR has"
        self.tally.hold("casts", where, int(row["trigger_ability_id"]), want)

    def blow(self, where: str, r: Row, row: Row) -> None:
        got = self.pairs.numbers("species", row["effective_species"])
        want = {FAMILIES[name] for name in r["strong_against"]}
        self.tally.hold("slays", where, sorted(got), sorted(want))
        elements = {ELEMENTS[e] for e in r["element"] if e in ELEMENTS} or {0}
        self.tally.hold(
            "weapons' elements", where, {int(row["attribute_id"])}, elements
        )
        self.tally.hold(
            *("weapons' other effects", where, [n for n in PLAIN if int(row[n])], [])
        )

    def resists(self, where: str, r: Row, row: Row) -> None:
        for name, table, column in (
            ("attribute", ELEMENTS, "resistance_attribute"),
            ("condition", CONDITIONS, "resistance_condition"),
        ):
            got = self.pairs.members(name, row[column])
            kind = RESISTS if name == "attribute" else 1
            want = {(table[e], kind) for e in r["resist"] if e in table}
            self.tally.hold("resistances", where, sorted(got), sorted(want), f"{name}s")

    # items

    def items(self) -> None:
        like = {}
        for r, row in self.pairs.both(ITEM):
            like.setdefault(r["field_effect"], (r, row))
        for r, row in self.pairs.added(ITEM):
            where = f"{r['name']} (item {row['id']})"
            effect = r["field_effect"]
            if effect.endswith(RAISES):
                self.used(where, r, row, None)
                self.tally.hold(
                    *("items' targets", where, [row[c] for c in RANGES]),
                    [ONE_ALLY] * len(RANGES),
                )
            elif effect == CAST:
                self.cast(where, r, row)
            elif (own := like.get(LIKE.get(effect, effect))) is None:
                self.tally.wrong(where, f"nothing of FF1 PR's does {effect}")
            else:
                self.used(where, r, row, own[1])
                self.amount(where, r, row, own)

    def used(self, where: str, r: Row, row: Row, own: Row | None) -> None:
        """Where it can be used, and the function there: its fellow's, or any (the plugin's items)."""
        may = USED[r["usage"][0]]
        for column, there in zip((MENU, BATTLE), may, strict=True):
            got = int(row[column])
            want = int(own[column] or own[MENU]) if own and there else 0
            if own is None:
                got, want = bool(got), there
            self.tally.hold("items' functions", where, got, want, column)

    def amount(self, where: str, r: Row, row: Row, own: tuple[Row, Row]) -> None:
        fellow, fellow_row = own
        want = int(fellow_row[AMOUNT])
        if r["field_effect"] == TONIC:
            want = FULL
        elif fellow["power"]:
            want = round(want * r["power"] / fellow["power"])
        self.tally.hold("items' amounts", where, int(row[AMOUNT]), want)
        target = ALL_ALLIES if r["target"] == ["all_allies"] else ONE_ALLY
        self.tally.hold(
            *("items' targets", where, [row[c] for c in RANGES], [target] * len(RANGES))
        )

    def cast(self, where: str, r: Row, row: Row) -> None:
        battle = r["battle_spell"]
        number = r["field_spell"] if battle is None else battle
        spell = self.pairs.row(SPELL, number)
        if spell is None:
            self.tally.wrong(where, f"FF1 PR has no spell {number}")
            return
        self.used(where, r, row, spell)
        self.tally.hold(
            "items' amounts",
            where,
            int(row[AMOUNT]),
            self.spells[number]["power"] if self.hurts(number) else int(spell[AMOUNT]),
        )
        self.tally.hold(
            "items' targets",
            where,
            [row[c] for c in CARRIED],
            [spell[c] for c in CARRIED],
        )
        if battle is not None:
            foes = any("enem" in t for t in self.spells[number]["target"])
            self.tally.hold(
                *("items' targets", where, int(row[AIM]) not in AT_PARTY, foes),
                "points at the foes first",
            )

    def hurts(self, number: int) -> bool:
        return self.spells[number]["type"] == "damage"

    def sales(self) -> None:
        for kind in (*GEAR, ITEM):
            for r, row in self.pairs.added(kind):
                self.tally.hold(
                    *("sales", f"{r['name']} ({kind} {row['id']})"),
                    *(row[NOT_SOLD] == "0", r["sell_price"] > 0, "a shop buys it"),
                )


def compare(mod: Path, gba: Path, export: Path) -> Result:
    gear = Gear(mod, gba, export)
    gear.worn()
    gear.items()
    gear.sales()
    for word in gear.pairs.unproved():
        gear.tally.wrong("the ROM's words", word)
    return gear.tally.result()


def main(argv: list[str] | None = None) -> int:
    return soc_tally.run(compare, __doc__, ("gba", "export"), argv)


if __name__ == "__main__":
    sys.exit(main())
