"""Compare how the monsters of a built Soul of Chaos fight with the ROM.

    uv run python scripts/soc_monsters_cmp.py <mod> --gba <the ROM's extract> --export <FF1 PR's export>

``soc_numbers_cmp`` holds their numbers (HP, attack, reward). Here is the rest, for every monster the mod adds and
every copy it makes of one that both games have:

- **what it leaves**, and how often: the ROM drops nothing at chance 0, else when a roll of 0 to 99 is not above it
  (0x0807CAC0), so chance + 1 in a hundred;
- **what it is weak to and holds off**, what kind it is, how often it hits hard, the ailment and the element of its
  blow. The undead are FF1 PR's here: weak to holy too, and stone's element is not held off (decided);
- **what it does in its turn**: the chances of the ROM's lists of spells and skills. The ROM goes through a list in
  order; here each entry has its share of the chance;
- **the abilities the mod adds**: strength, accuracy, element, targets, what they do (damage, or which ailment), and
  their picture: FF1 PR's own of the base ability the ROM draws in exactly the same way (script, sheet and colours),
  the one ``LOOKS`` names, with why, for each the ROM draws in a way of its own; and never one that does not end or
  leaves its target unseen.

Exit 1 when one differs, or when there is nothing to compare.
"""

from __future__ import annotations

import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from functools import cached_property
from pathlib import Path
from typing import Any

import soc_ids
import soc_names
import soc_tally
from soc_numbers_cmp import CONTENT_TABLE, CONTENT_TYPES
from soc_pairs import (
    ADDED_FROM,
    CONDITIONS,
    ELEMENTS,
    FAMILIES,
    HOLY,
    RESISTS,
    WEAK,
    Pairs,
)
from soc_tally import Result, Tally

Row = dict[str, Any]
MONSTER, SPELL = soc_names.MONSTER, soc_names.SPELL
AI_DIR = "Assets/GameAssets/Serial/Res/Battle/MonsterAI"

NO_DROP, ALWAYS = "none", 100
UNDEAD = "undead"
DEATH = 4  # the condition of a blow that kills
AILMENTS = {
    "death": DEATH,
    "blind": CONDITIONS["darkness"],
    "stun": CONDITIONS["paralysis"],
    "confusion": CONDITIONS["confuse"],
    **CONDITIONS,
}
ATTACK = 1  # FF1 PR's plain attack
# the ROM's skills that FF1 PR has too, and how far on they are there
SKILLS, SKILL_ON = range(65, 91), 4
ABILITIES_FROM = 20400
NEAR = 0.02  # a chance is written with two decimals
TARGETS = {"one_enemy": "3", "all_enemies": "4"}
RANGES = ("renge_id", "menu_renge_id", "battle_renge_id")
FUNCTION, DAMAGE = "battle_function_group_id", "damage"
PICTURE = "battle_effect_asset_id"
EFFECTS = "battle_effect_asset.csv"
DRAWN_BY = (
    "mode",
    "script_offset",
    "art_offset",
    "palette_offset",
)  # all of how the ROM draws a spell
# effects no attack may have. An ailment's own (a row of condition.csv names it, or its name says so) goes round for
# good, and the battle with it (87 seen); Teleport's and Banish's leave one who lives through them unseen (50 and 58,
# both seen), unless the mod has put a walk in the place of what they do to their target
AILMENT_S = "_stat"
HIDES = frozenset({"ef_ff0_teleport", "ef_ff0_banish"})
WALK = "walk"
# The effect each of the ROM's added skills must have, what the plugin must change in it (hits.json), and why: what
# the ROM draws, seen in the emulator, and what was seen of FF1 PR's. Changing one is a decision about looks: compare
# the two games' frames first. Kept apart from the builder's own tables, so that a wrong picture there is refused here.
LOOKS: dict[int, tuple[str, frozenset[str], str]] = {
    91: (
        "ef_ff0_thunder",
        frozenset(),
        "Thunder: drawn just as the spell is, a bolt on one",
    ),
    92: (
        "ef_ff0_fire",
        frozenset({"colours", "field", "sizes", "with"}),
        "Scorch: small bursts of fire come and go on one, before a red field",
    ),
    93: (
        "ef_ff0_gazestone",
        frozenset({"colours", "field", "with"}),
        "Ray: a gaze before a dark field, and three pillars of light on one",
    ),
    94: ("ef_ff0_hitslashllwhite", frozenset(), "Excalipur: one long white slash"),
    95: ("ef_ff1_hitwindslash", frozenset(), "Wind Slash: white crescents of wind"),
    96: ("ef_ff1_hitbeam", frozenset(), "Wave Cannon: a beam at each in turn"),
    97: ("ef_ff0_tsunami", frozenset(), "Tidal Wave: a sea that rolls over the party"),
    98: (
        "ef_ff0_banish",
        frozenset({"without", WALK}),
        "Wormhole: no picture; its target is drawn to the monster and dropped",
    ),
    99: ("ef_ff0_firaga", frozenset(), "Comet: balls of fire that burst on one"),
    100: ("ef_ff1_snort", frozenset(), "Snort: a puff, and the target blown away"),
    101: (
        "ef_ff0_scourge",
        frozenset({"colours", "field", "sizes", "with", "without"}),
        "Acid Rain: drops fall before a pale field, a blue splash on each in turn",
    ),
}
# FF1 PR's skills that give an ailment carry the mind's element, or stone's for poison (all it shares with the ROM)
SKILL_ELEMENTS = {
    **dict.fromkeys(CONDITIONS, ELEMENTS["mind"]),
    **ELEMENTS,
    "poison": ELEMENTS["stone"],
}


class Monsters:
    def __init__(self, mod: Path, gba: Path, export: Path) -> None:
        self.mod, self.gba = mod, gba
        self.pairs = Pairs(mod, gba, export)
        self.tables = self.pairs.tables
        self.hits = soc_tally.told(mod, "hits.json")
        self.spells = {r["id"]: r for r in self.pairs.records(SPELL)}
        self.scripts = {
            int(r["id"]): r["script_name"]
            for r in soc_tally.table(mod, "monster_ai_script.csv")
        }
        self.tally = Tally(
            *("drops", "drops' chances", "elements", "ailments held off", "kinds"),
            *("critical hits", "blows' ailments", "turns", "abilities", "pictures"),
        )

    def rows(self) -> Iterator[tuple[str, Row, Row]]:
        for r in self.pairs.records(MONSTER):
            if row := self.tables["monster.csv"].get(ADDED_FROM + r["id"]):
                yield f"{r['name']} (monster {row['id']})", r, row

    def compare(self) -> None:
        blows = self.blows()
        for where, r, row in self.rows():
            self.drop(where, r, row)
            self.nature(where, r, row)
            hold = self.tally.hold
            hold("critical hits", where, row["critical_rate"], str(r["crit_rate"]))
            got = int(row["attack_plus"]), row["attack_attribute"]
            ailment = next(iter(r["status_attack_ailment"]), None)
            want = AILMENTS[ailment] if ailment else 0, blows.get(touch(r), "0")
            hold("blows' ailments", where, got, want)
            self.turn(where, r, row)
        for r in self.spells.values():
            if row := self.tables["ability.csv"].get(ABILITIES_FROM + r["id"]):
                self.ability(f"{r['name']} (ability {row['id']})", r, row)

    # what it leaves

    def drop(self, where: str, r: Row, row: Row) -> None:
        want: tuple[str, int] = "nothing", 0
        if r["drop_type"] != NO_DROP:
            own = self.pairs.row(r["drop_type"], r["drop_id"])
            want = r["drop_type"], int(own["id"]) if own else 0
        number, count = int(row["drop_content_id1"]), row["drop_content_id1_value"]
        content = self.tables[CONTENT_TABLE].get(number, {})
        kinds = {n: kind for kind, n in CONTENT_TYPES.items()}
        kind = kinds.get(content.get("type_id"), "nothing")
        got = kind, int(content.get("type_value", 0))
        self.tally.hold("drops", where, (*got, count), (*want, str(int(want[1] > 0))))
        if r["drop_type"] != NO_DROP:
            chance = r["drop_chance"]
            rate = min(ALWAYS, chance + 1) if chance > 0 else 0
            self.tally.hold("drops' chances", where, row["drop_rate"], str(rate))

    # what it is

    def nature(self, where: str, r: Row, row: Row) -> None:
        held = {e for e in r["resist"] if not (e == "stone" and UNDEAD in r["family"])}
        want = {(ELEMENTS[e], WEAK) for e in r["weak"] if e in ELEMENTS}
        want |= {(ELEMENTS[e], RESISTS) for e in held if e in ELEMENTS}
        if UNDEAD in r["family"]:
            want.add((HOLY, WEAK))
        got = self.pairs.members("attribute", row["resistance_attribute"])
        self.tally.hold("elements", where, sorted(got), sorted(want))
        off = self.pairs.numbers("condition", row["resistance_condition"])
        ails = {CONDITIONS[e] for e in r["resist"] if e in CONDITIONS}
        self.tally.hold("ailments held off", where, sorted(off), sorted(ails))
        kinds = self.pairs.numbers("species", row["species"])
        self.tally.hold(
            *("kinds", where, sorted(kinds), sorted(FAMILIES[f] for f in r["family"]))
        )

    def blows(self) -> dict[tuple[str, ...], str]:
        """FF1 PR's element group for the element of a blow, by the monsters both games have."""
        seen: dict[tuple[str, ...], Counter[str]] = defaultdict(Counter)
        for r, row in self.pairs.both(MONSTER):
            seen[touch(r)][row["attack_attribute"]] += 1
        return {t: n.most_common(1)[0][0] for t, n in seen.items() if t}

    # its turn

    def turn(self, where: str, r: Row, row: Row) -> None:
        name = self.scripts.get(int(row["script_id"]))
        path = self.mod / "monster_ai" / AI_DIR / f"{name}.json"
        if name is None or not path.is_file():
            self.tally.wrong(
                where, f"has no turn of its own (script {row['script_id']})"
            )
            return
        acts = [
            c["operands"]
            for c in soc_tally.read(path)["Mnemonics"]
            if c["mnemonic"] == "Act"
        ]
        got: Counter[int] = Counter()
        for act in acts:
            for ability, rate in zip(act["iValues"], act["rValues"], strict=True):
                got[ability] += rate
        want = self.chances(r["id"])
        same = len(acts) == 1 and all(
            abs(got[n] - want[n]) <= NEAR for n in got.keys() | want.keys()
        )
        self.tally.hold(
            "turns",
            where,
            "the same" if same else shown(got),
            "the same" if same else shown(want),
        )

    def chances(self, monster: int) -> Counter[int]:
        ai = soc_tally.read(self.gba / "ai" / f"{monster:02x}.json")
        out: Counter[int] = Counter()
        left = 100.0
        for op in ai["operations"]:
            queue = op.get("queue")
            if op["op"] == "attack" or not queue:
                continue
            chance = min(1.0, op["chance"] / op["out_of"])
            for spell in queue:
                out[self.ability_of(spell)] += left * chance / len(queue)
            left *= 1 - chance
        out[ATTACK] += left
        return +out

    def ability_of(self, spell: int) -> int:
        """The mod's own row when it has one (Orthros' Ink), else FF1 PR's."""
        if ABILITIES_FROM + spell in self.tables["ability.csv"]:
            return ABILITIES_FROM + spell
        if spell in SKILLS:
            return spell + SKILL_ON
        row = self.pairs.row(SPELL, spell)
        return int(row["id"]) if row else -spell  # no ability is negative: a fault

    # the abilities the mod adds

    @cached_property
    def functions(self) -> dict[str, str]:
        """What FF1 PR's skills run for each ailment, and for damage, by those the ROM has too."""
        seen: dict[str, Counter[str]] = defaultdict(Counter)
        for number in SKILLS:
            row = self.tables["ability.csv"][number + SKILL_ON]
            seen[does(self.spells[number])][row[FUNCTION]] += 1
        return {what: n.most_common(1)[0][0] for what, n in seen.items()}

    def ability(self, where: str, r: Row, row: Row) -> None:
        elements = [SKILL_ELEMENTS[e] for e in r["element"]]
        for what, got, want in (
            ("strength", row["standard_value"], str(0 if ails(r) else r["power"])),
            ("accuracy", row["adding_hit_rate"], str(r["accuracy"])),
            ("element", [int(row["attribute_id"])], elements or [0]),
            ("targets", [row[c] for c in RANGES], [TARGETS[r["target"][0]]] * 3),
            ("function", row[FUNCTION], self.functions.get(does(r))),
        ):
            self.tally.hold("abilities", where, got, want, what)
        self.picture(where, r, row)

    def picture(self, where: str, r: Row, row: Row) -> None:
        picture = row[PICTURE]
        name = self.tables[EFFECTS].get(int(picture), {}).get("asset_name", "")
        change = self.hits.get(picture, {})
        never = self.ailment_s(picture, name) or (name in HIDES and WALK not in change)
        self.tally.hold("pictures", where, never, False, "no attack's effect")
        if change and int(picture) < soc_ids.first(EFFECTS.removesuffix(".csv")):
            self.tally.wrong(where, f"changes FF1 PR's own picture {picture}")
        if look := LOOKS.get(r["id"]):
            effect, changed, why = look
            self.tally.hold("pictures", where, name, effect, why)
            self.tally.hold("pictures", where, sorted(change), sorted(changed), why)
        elif r.get("added_by_extra_content"):
            self.tally.wrong(where, "has no line in LOOKS: how does the ROM draw it?")
        elif own := self.tables["ability.csv"].get(r["id"] + SKILL_ON):
            self.tally.hold("pictures", where, picture, own[PICTURE], "FF1 PR's own")
        # a look of the mod's own is nearer to the ROM than what FF1 PR draws for the like skill (Ray and Gaze)
        if not change and (want := self.drawn_like(r)) is not None:
            self.tally.hold("pictures", where, row[PICTURE], want)

    def ailment_s(self, picture: str, name: str) -> bool:
        return AILMENT_S in name or picture in {
            row[PICTURE] for row in self.tables["condition.csv"].values()
        }

    def drawn_like(self, r: Row) -> str | None:
        """The picture of FF1 PR's ability for the first of the ROM's own that it draws in exactly the same way."""
        want = [r["animation"].get(k) for k in DRAWN_BY]
        for other in self.spells.values():
            if other["id"] == r["id"] or other.get("added_by_extra_content"):
                continue
            if [other["animation"].get(k) for k in DRAWN_BY] == want:
                row = self.tables["ability.csv"].get(self.ability_of(other["id"]))
                if row:
                    return row[PICTURE]
        return None


def ails(r: Row) -> str | None:
    """The ailment a skill gives, if that is what it does."""
    return next(iter(r.get("status") or []), None)


def does(r: Row) -> str:
    return ails(r) or DAMAGE


def touch(r: Row) -> tuple[str, ...]:
    return tuple(sorted(r["status_attack_element"]))


def shown(chances: Counter[int]) -> str:
    return ", ".join(f"{n}: {v:g}%" for n, v in sorted(chances.items()))


def compare(mod: Path, gba: Path, export: Path) -> Result:
    monsters = Monsters(mod, gba, export)
    monsters.compare()
    for word in monsters.pairs.unproved():
        monsters.tally.wrong("the ROM's words", word)
    return monsters.tally.result()


def main(argv: list[str] | None = None) -> int:
    return soc_tally.run(compare, __doc__, ("gba", "export"), argv)


if __name__ == "__main__":
    sys.exit(main())
