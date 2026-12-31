"""Compare what a task or a flag shows on a floor, as the plugin is told it, with the ROM (``soc_told_cmp.py``).

- **Stairs that a task hides**: the flags are the task's own, all of them, and what is drawn in their place is the
  floor beside them.
- **The chest that runs an event** (Gilgamesh's): it stands in the stage of the task in which the ROM's start-up
  leaves its event on the map, and the floor under it is the floor beside it.
- **The faeries that change their looks**, each at the flag the ROM's start-up asks for.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import soc_flags
import soc_languages_keys as keys
import soc_tally
from soc_deeds_mod import FLAGS
from soc_startup import OWN_SCRIPT
from soc_startup_cmp import Floors
from soc_tally import Tally, read

Cell = tuple[int, int]
Command = dict[str, Any]

FAERIES, SOULS = 0xBC, 0xB0
# the commands that draw a task's stairs once it is done, but for the lost souls', whose start-up asks for all
DRAW_STAIRS = frozenset({"unknown_75", "unknown_87", "unknown_a8"})
LAST_STAGE = ("stage", 2)
SOUL_EVENTS = range(0x233E, 0x2341)
BY_STAGE = "unknown_a2"  # goes on at one of its targets, by the stage the floor rolled
CHEST_FIGURE = 199  # the sprite of a chest that stands as a person does
WATER = "Water"
EMPTY = 1  # the last of the tiles that draw nothing
BESIDE = ((0, 1), (-1, 0), (1, 0), (0, -1))


class Tasks:
    KINDS = ("tasks", "events' chests", "looks")

    def __init__(
        self, mod: Path, gba: Path, floors: Floors, visits: Any, tally: Tally
    ) -> None:
        self.mod, self.gba, self.floors = mod, gba, floors
        self.visits, self.tally = visits, tally

    def hold_all(self) -> None:
        self.tasks()
        self.event_chests()
        self.looks()

    def start(self, number: int) -> list[Command]:
        return soc_tally.commands(self.gba, f"map_init_{number:02x}")

    def event_chests(self) -> None:
        """A chest that runs an event: the stages in which its event stays, and the floor under it."""
        want = {}
        for g, m in self.floors.maps.items():
            for person in m["npcs"]:
                stages = _stages_kept(self.start(g), person["event"])
                if person["sprite"] == CHEST_FIGURE and stages:
                    want[g] = stages, (person["x"], person["y"])
        got = {
            c["map"] - keys.MAPS_FROM: c
            for d in self.visits["dungeons"]
            for c in d.get("event_chests") or []
        }
        what = self.KINDS[1]
        self.tally.hold(what, "maps with one", sorted(got), sorted(want))
        for g in got.keys() & want.keys():
            stages, cell = want[g]
            self.tally.hold(what, _map(g), [got[g]["stage"]], stages, "stands in stage")
            flag = soc_flags.EVENT_CHEST_FLAGS.get(g)
            self.tally.hold(what, _map(g), got[g]["chest_flag"], flag, "its flag")
            self.tally.hold(
                *(what, _map(g), got[g]["floor"] in self.beside(g, [cell]), True),
                f"{got[g]['floor']} is the floor beside it",
            )

    def tasks(self) -> None:
        told = {t["map"] - keys.MAPS_FROM: t for t in self.visits["task_stairs"]}
        want = self.drawn()
        self.tally.hold("tasks", "maps with hidden stairs", sorted(told), sorted(want))
        for g in told.keys() & want.keys():
            got = {_var(f) for f in told[g]["flags"]}
            self.tally.hold(
                *("tasks", _map(g), sorted(map(str, got ^ want[g]))),
                [],
                "its stairs wait for other things",
            )
            self.tally.hold(
                *("tasks", _map(g)),
                *(told[g]["floor"] in self.beside(g, self.stairs(g)), True),
                f"{told[g]['floor']} is the floor beside its stairs",
            )

    def drawn(self) -> dict[int, set[Any]]:
        """The maps where an event draws the stairs, and what is so once it has: the flag it sets, the floor's
        last stage, or, on the lost souls' floor, every one of them gone."""
        out: dict[int, set[Any]] = {}
        for path in sorted((self.gba / "events").glob("2*.json")):
            code = read(path)["commands"]
            if not any(c["op"] in DRAW_STAIRS for c in code):
                continue
            marks = {
                ("soc", c["flag"])
                for c in code
                if c["op"] == "set_flag" and c["bank"] == "soul_of_chaos"
            }
            for built in self.mod.rglob(f"{OWN_SCRIPT}{path.stem}_*.json"):
                g = int(built.stem.split("_")[4], 16)
                out[g] = marks & self.asked_on_stairs(g) if marks else {LAST_STAGE}
        people = self.floors.maps[SOULS]["npcs"]
        souls = {n for n, p in enumerate(people) if p["event"] in SOUL_EVENTS}
        return out | {SOULS: {("gone", n) for n in souls} | {("stairs",)}}

    def asked_on_stairs(self, number: int) -> set[Any]:
        """The flags the events on a map's stairs ask for before they let the party down."""
        triggers = self.floors.maps[number]["triggers"]
        stairs = {(t["x"], t["y"]) for t in triggers if t["kind"] == "next_floor"}
        return {
            ("soc", c["flag"])
            for t in triggers
            if t["kind"] == "event" and (t["x"], t["y"]) in stairs
            for c in soc_tally.commands(self.gba, f"{t['event']:04x}")
            if c["op"] == "check_flag" and c["bank"] == "soul_of_chaos"
        }

    def stairs(self, number: int) -> list[Cell]:
        triggers = self.floors.maps[number]["triggers"]
        return [
            (t["x"], t["y"]) for t in triggers if t["kind"] in ("next_floor", "exit")
        ]

    def beside(self, number: int, cells: list[Cell]) -> list[list[int]]:
        """What the build draws on each cell next to ``cells``, lowest layer first."""
        built = self.floors.built[number]
        folder = next(p for p in self.mod.rglob(built.name) if p.is_dir())
        drawn = read(folder / "tilemap.json")
        layers = [la for la in _layers(drawn["layers"]) if WATER not in la["name"]]
        wide = drawn["width"]
        return [
            [n for la in layers if (n := la["data"][(y + dy) * wide + x + dx]) > EMPTY]
            for x, y in cells
            for dx, dy in BESIDE
        ]

    def looks(self) -> None:
        """Who changes its looks once a flag is set."""
        told = soc_tally.told(self.mod, "reveals.json").get(
            str(FAERIES + keys.MAPS_FROM), {}
        )
        want = {}
        flag = None
        for c in self.start(FAERIES):
            if c["op"] == "check_flag":
                flag = c["flag"]
            elif c["op"] == "change_npc_sprite":
                want[f"{OWN_SCRIPT}{c['event']:04x}_{FAERIES:02x}"] = ("soc", flag)
        got = {r["script"]: _var(r["flag"]) for r in told.get("reveals", [])}
        for script in sorted(want | got):
            self.tally.hold(
                "looks", script, got.get(script), want.get(script), "changes at"
            )


def _map(number: int) -> str:
    return f"map {number:02x}"


def _var(flag: int) -> Any:
    return FLAGS.get(flag, flag)


def _stages_kept(code: list[Command], event: int) -> list[int]:
    """The stages whose part of a start-up never takes the event away."""
    for c in code:
        if c["op"] == BY_STAGE:
            starts = c["targets"]
            taken = [
                d["at"]
                for d in code
                if d["op"] == "remove_trigger" and d["event"] == event
            ]
            ends = [*starts[1:], float("inf")]
            return [
                n
                for n, (a, b) in enumerate(zip(starts, ends, strict=True))
                if not any(a <= at < b for at in taken)
            ]
    return []


def _layers(layers: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for la in layers:
        if "layers" in la:
            yield from _layers(la["layers"])
        elif isinstance(la.get("data"), list):
            yield la
