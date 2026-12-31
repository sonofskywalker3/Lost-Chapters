"""Compare what a built Soul of Chaos tells its plugin about the dungeons with the ROM.

    uv run python scripts/soc_told_cmp.py <mod> --gba <the ROM's extract> --rom <the ROM>

The plugin does what FF1 PR's scripts cannot: it rolls the floors, empties and fills the flags of a visit, hides
stairs, sails the ship. Which flag, cell, map or number it works with stands in the mod's own files (``visits.json``,
``wipeout.json``, ``afterbattle.json``, ``reveals.json``), and a wrong one there is seen by no other check. Here:

- **The bosses' flags and chests** are those of the bosses and chests on the ROM's boss floors of that dungeon.
- **The entrance's flag** is the one its map's start-up sets, and its mark on the world map waits for that flag.
- **A party that falls** wakes on the ROM's cell in front of its dungeon.
- **After a battle**: every script a battle leads to is on the list of those a lost battle must not run.
- **Every chest has a second flag** (the player has ever opened it), and no two have the same.
- **What a floor rolls**: the ROM's own table for the trial, how many beavers a room is asked for at most, the maps
  whose start-up picks one of three, the two ways of the dancers' floor.
- **What a task or a flag shows** (``soc_told_tasks_cmp.py``): its stairs, its chest, the faeries' looks.
- **The ship**: the door in the sea, and where it lies in each small world.

Exit 1 when one differs, or when there is nothing to compare.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from functools import cached_property
from itertools import pairwise
from pathlib import Path
from typing import Any

import soc_flags
import soc_languages_keys as keys
import soc_tally
from legacy.ff1.regions import open_rom
from soc_deeds_tables import ModTables, RomTables
from soc_startup import CHEST, FIRST_FILE, OWN_SCRIPT, STORY
from soc_startup_cmp import Floors
from soc_tally import Result, Tally, read
from soc_told_tasks_cmp import Tasks

Cell = tuple[int, int]
Command = dict[str, Any]

WORLD, WORLD_NAME = 0, "the world"
SHIP, AIRSHIP = 164, 172  # the sprites a small world's start-up puts them down as
PICKS = frozenset({"unknown_ac", "unknown_a4"})  # one of three, rolled as the map loads
CHILDREN = {
    0x83: 0xD1
}  # the picked child is rolled for the town and holds in its house
STAGE_ROLL = "unknown_a0"
# The sage of 0xC8 asks for 1 to 10 beavers a room (the start-up's handler, 0x08062084 in the USA ROM)
MOST_BEAVERS = 10
BEAVERS, TRIAL, DANCERS, FAERIES = 0xC8, 0xA4, 0x99, 0xBC
WAYS = 4  # the dancers' floor: the way is a number of two bits, which its warps ask for
DRAINS = {2: "hp_to_1", 3: "mp_to_0"}  # party_status 4: what it does to the party
HURTS = 4
BOSS_SCRIPT = "sc_soc_boss_"


class Told:
    def __init__(self, mod: Path, gba: Path, rom: Path) -> None:
        self.mod, self.gba = mod, gba
        self.floors = Floors(mod, gba)
        self.visits = soc_tally.told(mod, "visits.json")
        self.dungeons = read(gba / "dungeons.json")
        self.tables = ModTables(mod, RomTables(gba, open_rom(rom)))
        self.tally = Tally(
            *("bosses' flags", "bosses' chests", "entrances", "wake-ups"),
            *("battles' scripts", "chests' flags", "rolls", "ways"),
            *("drains", "ships", *Tasks.KINDS),
        )

    def start(self, number: int) -> list[Command]:
        return soc_tally.commands(self.gba, f"map_init_{number:02x}")

    def map(self, number: int) -> str:
        return f"map {number:02x}"

    # the dungeons

    def dungeons_told(self) -> None:
        places = self.floors.original.boss_places()
        for want, got in zip(
            self.dungeons["dungeons"], self.visits["dungeons"], strict=True
        ):
            name = want["label"]
            maps = {b["map"] for b in want["boss_floors"]}
            flags = [
                soc_flags.BOSS_FIRST + n
                for n, (g, _) in enumerate(places)
                if self.floors.places[g][0] == got["index"]
            ]
            self.tally.hold("bosses' flags", name, sorted(got["boss_flags"]), flags)
            chests = sorted(
                flag
                for g in maps
                for flag in self.chests(g)
                if flag not in soc_flags.EVENT_CHEST_FLAGS.values()
            )
            self.tally.hold(
                "bosses' chests", name, sorted(got["boss_chest_flags"]), chests
            )
            self.tally.hold(
                "bosses' chests", name, len(chests), self.rom_chests(maps), "chests"
            )
            self.entrance(name, want, got)

    def chests(self, number: int) -> list[int]:
        return [
            t.values["flag_id"]
            for t in self.floors.built[number].sets[FIRST_FILE]
            if t.values.get("object_type") == CHEST
        ]

    def rom_chests(self, maps: set[int]) -> int:
        return sum(len(self.floors.maps[g]["chests"]) for g in maps)

    def entrance(self, name: str, want: dict[str, Any], got: dict[str, Any]) -> None:
        number = want["entrance_map"]
        sets = [
            c["operands"]["iValues"][0]
            for c in self.floors.built[number].code
            if c["mnemonic"] == "SetFlag" and c["operands"]["sValues"][0] == STORY
        ]
        marks = [f for f in sets if f in soc_flags.VISITED_FLAGS]
        self.tally.hold(
            "entrances", name, [got["visited_flag"]], marks, "the flag it sets"
        )
        row = self.visits["map_places"].get(str(got["index"]))
        rows = {int(r["id"]): r for r in keys.rows(self.mod, "gps_point.csv")}
        flag = int(rows.get(row, {}).get("map_flag", 0))
        self.tally.hold("entrances", name, [flag], marks, "its mark's flag")
        fall = want["wipeout"]
        for g in self.floors.maps:
            if self.floors.places.get(g, (None,))[0] != got["index"] or g == number:
                continue
            told = self.wakes.get(str(g + keys.MAPS_FROM), [0, 0])
            where = (told[0] - keys.MAPS_FROM, self.tables.point(*told))
            self.tally.hold(
                *("wake-ups", self.map(g), where),
                (fall["map"], (fall["x"], fall["y"])),
            )

    @cached_property
    def wakes(self) -> dict[str, list[int]]:
        return soc_tally.told(self.mod, "wipeout.json")

    # lists

    def after_battles(self) -> None:
        after = set()
        for path in self.mod.rglob("sc_*.json"):
            for c in read(path).get("Mnemonics") or []:
                if c["mnemonic"] == "Encount" and c["operands"]["sValues"][0]:
                    after.add(c["operands"]["sValues"][0])
        told = soc_tally.told(self.mod, "afterbattle.json").get("scripts", [])
        # the bosses' own are told by their names (WipeOut.cs)
        after = {name for name in after if not name.startswith(BOSS_SCRIPT)}
        for name in sorted(after | set(told)):
            self.tally.hold(
                *("battles' scripts", name, name in told, name in after),
                "a lost battle must not run it",
            )

    def opened(self) -> None:
        told = self.visits["chest_opened_flags"]
        second = dict(told)
        standing = {flag for g in self.floors.built for flag in self.chests(g)} - {0}
        for flag in sorted(standing):
            others = [a for a, b in told if b == second.get(flag) and a != flag]
            self.tally.hold(
                *("chests' flags", f"chest {flag}", (flag in second, others)),
                (True, []),
                "has its own second flag, and shares it with",
            )

    # what is rolled

    def rolls(self) -> None:
        trial, want = self.visits["trial"], self.dungeons["dragon_trial"]
        for key in ("kind_rows", "count_rows"):
            self.tally.hold("rolls", f"the trial's {key}", trial[key], want[key])
        beavers = self.visits["beavers"]
        self.tally.hold(
            "rolls", "the sage's beavers", beavers["most"], MOST_BEAVERS, "at most"
        )
        self.tally.hold(
            *("rolls", "the beavers' and dragons' maps"),
            (beavers["map"], trial["map"]),
            (BEAVERS + keys.MAPS_FROM, TRIAL + keys.MAPS_FROM),
        )
        picks = {p["map"] - keys.MAPS_FROM: p["flags"] for p in self.visits["picks"]}
        rolled = {
            g
            for g in self.floors.built
            if any(c["op"] in PICKS for c in self.start(g)) or g in CHILDREN
        }
        self.tally.hold(
            "rolls", "maps that pick one of three", sorted(picks), sorted(rolled)
        )
        for g, flags in picks.items():
            asked = set().union(
                *(self.asked(o) for o, f in picks.items() if f == flags)
            )
            self.tally.hold(
                *("rolls", self.map(g), (len(set(flags)), set(flags) <= asked)),
                (3, True),
                "the flags its scripts ask for",
            )
        stages = [r["map"] - keys.MAPS_FROM for r in self.visits["stage_rolls"]]
        want_stages = [
            g
            for g in self.floors.built
            if STAGE_ROLL in {c["op"] for c in self.start(g)}
        ]
        self.tally.hold("rolls", "maps that roll their stage", stages, want_stages)

    def asked(self, number: int) -> set[int]:
        """The story flags the scripts of a map ask for."""
        folder = next(self.mod.rglob(self.floors.built[number].name))
        return {
            c["operands"]["iValues"][0]
            for path in folder.glob("sc_*.json")
            for c in read(path).get("Mnemonics") or []
            if c["mnemonic"] == "Branch" and c["operands"]["sValues"][0] == STORY
        }

    def ways(self) -> None:
        """The dancers' warps: where each leads at first, and where when its bit of the way is set."""
        want: dict[int, tuple[Any, Any]] = {}
        for number in {
            c["event"] for m in self.floors.maps.values() for c in _events(m)
        }:
            code = soc_tally.commands(self.gba, f"{number:04x}")
            if len(cells := _by_way(code)) == WAYS:
                for flag, bit in zip(soc_flags.ROUTE_FLAGS, (2, 1), strict=True):
                    if cells[0] != cells[bit]:
                        want[flag] = (cells[0], cells[bit])
        for roll in self.visits["route_rolls"]:
            for swap in roll["swaps"]:
                got = tuple(
                    self.tables.point(roll["map"], swap[end]) for end in ("from", "to")
                )
                self.tally.hold(
                    *("ways", f"{self.map(DANCERS)} way {swap['flag']}", got),
                    want.pop(swap["flag"], None),
                )
        self.tally.hold("ways", self.map(DANCERS), sorted(want), [], "never rolled")

    def drains(self) -> None:
        """The flag that tells the plugin to take the party's HP or MP: the event's own script sets it."""
        for path in sorted((self.gba / "events").glob("2*.json")):
            for c in read(path)["commands"]:
                if (c["op"], c.get("action")) == ("party_status", HURTS) and c[
                    "value"
                ] in DRAINS:
                    flag = self.visits["drains"][DRAINS[c["value"]]]
                    others = set(self.visits["drains"].values()) - {flag}
                    sets = self.sets(path.stem)
                    self.tally.hold(
                        *("drains", path.stem, (flag in sets, bool(others & sets))),
                        (True, False),
                        f"sets flag {flag}, and not the other",
                    )

    def sets(self, event: str) -> set[int]:
        return {
            c["operands"]["iValues"][0]
            for path in self.mod.rglob(f"{OWN_SCRIPT}{event}_*.json")
            for c in read(path)["Mnemonics"]
            if c["mnemonic"] == "SetFlag"
        }

    # the ship

    def ships(self) -> None:
        worlds = {
            w["map"] - keys.MAPS_FROM: w for w in self.visits["small_worlds"]["maps"]
        }
        want = {}
        for g in self.floors.built:
            lie = {
                c["sprite"]: [c["x"], c["y"]]
                for c in self.start(g)
                if c["op"] == "add_npc" and c["sprite"] in (SHIP, AIRSHIP)
            }
            if lie:
                want[g] = lie
        self.tally.hold("ships", "the small worlds", sorted(worlds), sorted(want))
        for g in worlds.keys() & want.keys():
            for key, sprite in (("ship", SHIP), ("airship", AIRSHIP)):
                self.tally.hold(
                    *("ships", self.map(g), worlds[g][key], want[g].get(sprite)),
                    f"the {key} lies at",
                )
        doors = {
            tuple(d["door"]): d["map"] - keys.MAPS_FROM
            for d in self.visits["ship_doors"]
        }
        world = read(self.gba / "maps" / f"{WORLD:02x}.json")
        entrances = {d["entrance_map"] for d in self.dungeons["dungeons"]}
        by_sea = {
            (e["x"], e["y"]): e["to_map"]
            for e in world["exits"]
            if e["to_map"] in entrances and _at_sea(world, e["x"], e["y"])
        }
        self.tally.hold("ships", WORLD_NAME, doors, by_sea, "doors in the sea")


SEA = 15  # a cell's kind of ground


def _at_sea(world: dict[str, Any], x: int, y: int) -> bool:
    return world["terrain"][y * world["width"] + x] == SEA


def _events(m: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield from (t for t in m["triggers"] if t["kind"] == "event")


def _by_way(code: list[Command]) -> dict[int, Cell]:
    """Where an event's warp leads by the number it asks for."""
    goes = [(c["at"], (c["x"], c["y"])) for c in code if c["op"] == "load_map"]
    out = {}
    for ask, then in pairwise(code):
        if ask["op"] == "check_flag" and then["op"] == "jump":
            after = [cell for at, cell in goes if at >= then["to"]]
            if after:
                out[ask["flag"]] = after[0]
    return out


def compare(mod: Path, gba: Path, rom: Path) -> Result:
    told = Told(mod, gba, rom)
    told.dungeons_told()
    told.after_battles()
    told.opened()
    told.rolls()
    told.ways()
    Tasks(mod, gba, told.floors, told.visits, told.tally).hold_all()
    told.drains()
    told.ships()
    return told.tally.result()


def main(argv: list[str] | None = None) -> int:
    return soc_tally.run(compare, __doc__, ("gba", "rom"), argv)


if __name__ == "__main__":
    sys.exit(main())
