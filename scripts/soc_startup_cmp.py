"""Compare what stands on each of a built Soul of Chaos's floors as the party comes in with the ROM's.

    uv run python scripts/soc_startup_cmp.py <mod> --gba <the ROM's extract>

Every map of the ROM has a start-up: from the floor's flags and its task's stage it takes people and events away, puts
a person elsewhere, bars a door. FF1 PR does it in the map's own script. Both are run here on the same flags, all of
them together where there are few and each one alone where there are many, and what is left on the map has to be the
same: the people by their cells, the events by their numbers and cells, the barred doors.

A floor's flags are the party's visit to that floor: every one of them is cleared on the way in from another floor, and
none when the party is on that floor already (back from a room of it, or from a battle).

Not looked at here: which of a room's people the plugin picks for a visit (``soc_told_cmp``), where a door leads
(``soc_deeds_cmp``), how somebody is posed.

Exit 1 when one differs, or when there is nothing to compare.
"""

from __future__ import annotations

import itertools
import sys
from collections.abc import Iterator
from pathlib import Path

import soc_flags
import soc_languages_keys as keys
import soc_tally
from soc_deeds_mod import FLAGS
from soc_languages_events import Original
from soc_startup import (
    DANCE_SETS,
    DANCES,
    FIRST_FILE,
    ROLLS,
    SHIPS,
    STORY,
    BuiltMap,
    Command,
    Facts,
    Stand,
    Var,
    rom_names,
    rom_stands,
)
from soc_tally import Result, Tally, read

SIDE_MAPS = range(
    0x7C, 0x87
)  # rooms of a floor (ROM 0x08065298 sets them apart): its flags are kept there
GONE_WITH = {  # people whose own flag the ROM's start-up asks for, where the mod asks whether they are gone
    (0xAC, 0): ("soc", 0),
    (0xB7, 0): ("soc", 0),
}
ONE_VISIT = ("soc", "stage", "gone", "right", "stairs", "quota", "match", "rolled")
BEAVERS = 31  # flags for them
# all of them together up to this many, else each alone
TOGETHER = 6


def floor_flags() -> frozenset[int]:
    """The mod's flags that are one visit's to a floor."""
    own = {
        n
        for n, var in FLAGS.items()
        if var[0] in ONE_VISIT and (var[0] != "right" or var[1] < BEAVERS)
    }
    return frozenset(own | set(soc_flags.PATTERN_FLAGS))


def cases(names: list[Var]) -> Iterator[Facts]:
    """The flags told to both: every way they can be, or, of many people, none, all, all but
    one, one alone and any two."""
    many = [v for v in names if v[0] == "gone"]
    few = [v for v in names if v not in many]
    if len(names) <= TOGETHER:
        few, many = names, []
    lots: list[Facts] = [{}]
    if many:
        lots = [dict.fromkeys(many, n) for n in (0, 1)]
        lots += [
            {v: int((v == one) == n) for v in many} for one in many for n in (1, 0)
        ]
        lots += [
            {v: int(v in two) for v in many} for two in itertools.combinations(many, 2)
        ]
    for told in itertools.product((0, 1), repeat=len(few)):
        facts = dict(zip(few, told, strict=True))
        if facts.get(("stage", 2)) and not facts.get(("stage", 1), 1):
            continue  # 2 comes after 1
        for lot in lots:
            yield facts | lot


# both


class Floors:
    """The two games' maps, and what the mod's flags stand for in the ROM's words."""

    def __init__(self, mod: Path, gba: Path) -> None:
        self.gba, self.original = gba, Original(gba)
        self.maps = {m["id"]: m for m in self.original.maps()}
        self.places = self.original.places()
        rows = keys.rows(mod, "script.csv")
        names = {int(r["id"]): r["script_name"] for r in rows}
        numbers = {r["map_name"]: int(r["id"]) for r in keys.rows(mod, keys.MAP_TABLE)}
        waits = {
            c["chest_flag"]: c["stage"]
            for d in soc_tally.told(mod, "visits.json").get("dungeons", [])
            for c in d.get("event_chests") or []
        }
        self.built = {
            numbers[p.parent.name] - keys.MAPS_FROM: BuiltMap(p.parent, names, waits)
            for p in mod.rglob(f"{FIRST_FILE}.json")
            if numbers.get(p.parent.name, 0) - keys.MAPS_FROM in self.maps
        }
        self.bosses = {
            soc_flags.BOSS_FIRST + n: self._marks(event)
            for n, (_, event) in enumerate(self.original.boss_places())
        }

    def _marks(self, event: int) -> Var:
        """The flag of its floor a boss's event sets."""
        own = [
            c["flag"]
            for c in soc_tally.commands(self.gba, f"{event:04x}")
            if c["op"] == "set_flag" and c["bank"] == "soul_of_chaos"
        ]
        return ("soc", own[0]) if own else ("boss", event)

    def var(self, number: int, flag: int) -> Var | None:
        var = self.bosses.get(flag) or FLAGS.get(flag)
        return GONE_WITH.get((number, var[1]), var) if var and var[0] == "gone" else var


def mark(number: int) -> dict[int, int]:
    """The flags that say which floor the party is on."""
    return {
        soc_flags.FLOOR_MARK_FIRST + n: number >> n & 1
        for n in range(soc_flags.FLOOR_MARK_BITS)
    }


def stands_faults(floors: Floors, number: int, tally: Tally) -> None:
    """Who and what is there, on every way the flags can be."""
    m, built = floors.maps[number], floors.built[number]
    code = soc_tally.commands(floors.gba, f"map_init_{number:02x}")
    where = f"map {number:02x} ({built.name})"
    asked = {
        n: floors.var(number, n)
        for n in built.flags() - mark(number).keys() - ROLLS.keys()
    }
    if strange := sorted(n for n, v in asked.items() if v is None):
        tally.wrong(where, f"its script asks for flags {strange}, which no floor has")
        return
    names = rom_names(code, len(m["npcs"])) | set(asked.values())
    whole: tuple[set[Stand], set[Stand]] = (set(), set())
    added = any(c["op"] == "add_npc" and c["sprite"] not in SHIPS for c in code)
    for facts in cases(sorted(names, key=repr)):
        ran = rom_stands(m, code, facts)
        if ran is None:
            continue
        theirs, writes = ran
        told = mark(number) | {n: facts[v] for n, v in asked.items()}
        ours, after = built.run(told)
        if (
            added
        ):  # rooms with their own people each, one at a time there and all at once here
            whole = whole[0] | theirs, whole[1] | ours
        else:
            _hold(tally, where, facts, ours, theirs, built)
        dungeon, floor = floors.places.get(number, (0, None))
        if floor == 0:  # its entrance: the dungeon has been seen
            told[soc_flags.VISITED_FLAGS[dungeon]] = 1
        want = {
            n: next(
                (v for k, v in writes.items() if floors.var(number, n) == k),
                told.get(n, 0),
            )
            for n in after
        }
        wrong = {n: v for n, v in after.items() if v != want.get(n, 0)}
        tally.hold("floors kept", where, wrong, {}, "on the floor already, changes")
    if added:
        _hold(tally, where, {}, *whole[::-1], built)
    if built.flags() & ROLLS.keys():
        _rolled(floors, number, code, tally)


def _hold(
    tally: Tally,
    where: str,
    facts: Facts,
    ours: set[Stand],
    theirs: set[Stand],
    built: BuiltMap,
) -> None:
    # a solid thing the ROM never takes away is a wall of the built map
    theirs = {
        s for s in theirs if s in ours or s[0] != "barred" or not built.walled(s[1])
    }
    said = " ".join(f"{' '.join(map(str, v))}={n}" for v, n in facts.items() if n)
    for kind, deed in (("person", "people"), ("event", "events"), ("barred", "doors")):
        got, want = ({s[1:] for s in side if s[0] == kind} for side in (ours, theirs))
        tally.compared["looks at the " + deed] += 1
        if got != want:
            tally.wrong(
                f"{where}, {said or 'no flag set'}",
                f"{deed}: has {sorted(got - want)} too many, lacks {sorted(want - got)}",
            )


def _rolled(floors: Floors, number: int, code: list[Command], tally: Tally) -> None:
    """The stage a visit starts with: rolled by the plugin just before."""
    m, built = floors.maps[number], floors.built[number]
    for stage in range(3):
        rolled = {n: int(stage >= at) for n, at in ROLLS.items()}
        facts = dict.fromkeys(rom_names(code, len(m["npcs"])), 0)
        facts |= {("stage", n): int(stage >= n) for n in (1, 2)}
        ours, _ = built.run(mark(number) | rolled)
        where = f"map {number:02x} ({built.name}), rolled stage {stage}"
        theirs, _ = rom_stands(m, code, facts) or (set(), {})
        _hold(tally, where, {}, ours, theirs, built)


def reset_faults(floors: Floors, number: int, tally: Tally) -> None:
    """The flags of a visit: all cleared on the way in from any other floor, and the floor marked."""
    built, own = floors.built[number], floor_flags()
    where = f"map {number:02x} ({built.name})"
    marked = bool(built.flags() & mark(number).keys())
    if not tally.hold(
        "floors marked", where, marked, number not in SIDE_MAPS, "marks its floor"
    ):
        return
    if not marked:
        return
    fresh = dict.fromkeys(own, 0)
    if any(
        c["op"] == DANCES
        for c in soc_tally.commands(floors.gba, f"map_init_{number:02x}")
    ):
        fresh |= {n: DANCE_SETS[v] for n, v in FLAGS.items() if v in DANCE_SETS}
    for other in [number ^ 1 << n for n in range(soc_flags.FLOOR_MARK_BITS)]:
        _, after = built.run(mark(other) | dict.fromkeys(own, 1))
        left = {n: after.get(n) for n in own if after.get(n) != fresh[n]}
        tally.hold("ways in", f"{where} from floor {other:02x}", left, {}, "leaves set")
        now = {n: after[n] for n in mark(number)}
        tally.hold("ways in", where, now, mark(number), "marks the floor as")


def gone_faults(mod: Path, tally: Tally) -> None:
    """Where the mod asks whether somebody is gone and the ROM for a flag: the same events set both."""
    for (number, person), (_, flag) in GONE_WITH.items():
        both = {soc_flags.GONE_FIRST + person, soc_flags.SOC_FIRST + flag}
        for path in mod.rglob(f"sc_soc_*_{number:02x}*.json"):
            sets = {
                c["operands"]["iValues"][0]
                for c in read(path)["Mnemonics"]
                if c["mnemonic"] == "SetFlag" and c["operands"]["sValues"][0] == STORY
            } & both
            if sets:
                tally.hold("flags set as one", path.stem, sets, both, "sets")


def compare(mod: Path, gba: Path) -> Result:
    tally = Tally(
        *("looks at the people", "looks at the events", "looks at the doors"),
        *("floors kept", "floors marked", "ways in", "flags set as one"),
    )
    floors = Floors(mod, gba)
    for number in floors.maps:
        if number not in floors.built:
            tally.wrong(f"map {number:02x}", "is not built")
            continue
        stands_faults(floors, number, tally)
        reset_faults(floors, number, tally)
    gone_faults(mod, tally)
    return tally.result()


def main(argv: list[str] | None = None) -> int:
    return soc_tally.run(compare, __doc__, ("gba",), argv)


if __name__ == "__main__":
    sys.exit(main())
