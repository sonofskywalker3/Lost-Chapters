"""Compare a built Soul of Chaos's people with the ROM's: how each looks, faces, walks and stands in the way.

    uv run python scripts/soc_people_cmp.py <mod> --gba <the ROM's extract> --rom <the ROM> --export <FF1 PR's export>

- **Everybody is there**, and nobody the ROM does not have.
- **Their looks** (``soc_people_looks``), **the way they face** and, once the start-up holds them in a
  pose, that pose.
- **Their walk.** A person of the ROM's with a speed walks: in the box or on the beat its floor's start-up gives,
  or all over the map. How long a step and the rest after it take is read from the ROM's code tables; the built
  person's comes from the map's speed and the plugin's list.
- **They stand in the way**: a boss's orb is solid.
- **Doors and locks on every floor of a map.** Where a map has an upper and a lower layer to walk on, a barred door
  has to be on both.
- **The way the party faces as it arrives**, at every point a way of the ROM's leads to.

Whether somebody is there at each moment is ``soc_startup_cmp``'s.

Exit 1 when one differs, or when there is nothing to compare.
"""

from __future__ import annotations

import struct
import sys
from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import soc_floor_cmp
import soc_sweep_maps as walked
import soc_tally
from legacy.common.binary import Rom
from legacy.ff1.regions import open_rom
from soc_people_looks import STATUES, Looks
from soc_startup import FIRST_FILE, SHIPS, UNSEEN, BuiltMap
from soc_startup_cmp import Floors
from soc_tally import Result, Tally, read

Cell = tuple[int, int]
Box = tuple[int, int, int, int]

POINT, DOOR, PERSON, BOSS, SHOP = 0, 5, 6, 10, 17
AREA, ROUTE = 13, 14
STILL, WANDERS, WALKS_ROUTE = 0, 2, 3  # move_type
TURNS = 1  # move_type of one who turns on the spot (the dancers)
TILE = 16
WALKED = ("GroundObject", "BottomObject", "UpperObject")  # the layers people walk on
LIGHT = 151  # FF1 PR's sunbeam, in its own chapel: no person
CHEST = 0xC7  # the ROM's chest that is a person: built as a chest (soc_startup_cmp)
MAP_IDS = 780  # FF1 PR's id of the ROM's map 0
BOX = 7  # npc_update's action: kept to a box
BEAT = "unknown_73"  # npc, way, box: walks to and fro in a row (2), a column (3), or round it
POSED = "set_npc_frame"
FRAMES_A_FACING = 2  # a posed person's frame: two of each facing
CHANGED_WAY = "unknown_77"  # x, y, the way it is now, the way it was (counted from 1)
# where the ROM keeps how long people rest and step: found by the rests of speeds 0 to 8, the steps come next
RESTS = (160, 120, 80, 40, 20, 10, 5, 2, 1)
GAME_FRAMES, PLAYER_STEP = 60, 16
FACES = (4, 1, 2, 8)  # the ROM's facings (down, up, right, left) as FF1 PR's bits
PR_STEP = (
    0.24  # seconds FF1 PR's player takes for a cell, where the ROM's takes 16 frames
)
SPEED_IDS = {1: 1, 2: 2, 4: 4, 8: 8}  # move_speed_id -> times as slow as the player
EVEN = 0.01
DOOR_TILES = range(2, 16)  # nobody wanders onto these (ROM 0x08057E3A)
# stairs, hidden ones too: nobody's here (the pack's own choice)
NEXT_FLOOR = "next_floor"
OBJECTS_STOP = (
    0x87  # from this map on, nor onto a thing of the map's list (ROM 0x08057E1E)
)
NAMED = 5  # cells named in a fault


@dataclass(frozen=True)
class Person:
    """One of the ROM's, in one of the places its map's start-up can put it."""

    cell: Cell
    sprite: int
    speed: int
    facing: int
    box: Box | None = None
    beat: int | None = None
    pose: int | None = None


def _box(c: dict[str, Any]) -> tuple[int, Box, int | None] | None:
    """npc, box, beat of a start-up command that keeps somebody somewhere."""
    if c["op"] == BEAT:
        npc, way, *box = c["bytes"][:6]
        return npc, tuple(box), way  # type: ignore[return-value]
    if c["op"] == "npc_update" and c["action"] == BOX and "box" in c:
        return c["npc"], tuple(c["box"]), None
    return None


def people(m: dict[str, Any], code: list[dict[str, Any]]) -> list[Person]:
    """Everybody the ROM has on a map, wherever its start-up can put them."""
    kept = {k[0]: k[1:] for c in code if (k := _box(c))}
    poses = {c["npc"]: c["frame"] for c in code if c["op"] == POSED}
    looks: dict[int, set[int]] = defaultdict(set)
    for c in code:
        if c["op"] == "change_npc_sprite":
            looks[c["event"]].add(c["sprite"])
    events = {p["event"] for p in m["npcs"]}
    # a look for whoever is dealt that event on a visit: any of those with no event of their own
    dealt = set().union(*(s for e, s in looks.items() if e not in events))
    out = []
    for n, p in enumerate(m["npcs"]):
        box, beat = kept.get(n, (None, None))
        cells = [((p["x"], p["y"]), p["facing"])]
        cells += [
            ((c["x"], c["y"]), c.get("direction") or p["facing"])
            for c in code
            if c["op"] == "place_npc" and c["npc"] == n
        ]
        others = looks[p["event"]] if p["event"] else dealt
        for sprite in (p["sprite"], *sorted(others - {p["sprite"]})):
            out += [
                Person(cell, sprite, p["speed"], faces, box, beat, poses.get(n))
                for cell, faces in cells
            ]
    return out


def dancers(code: list[dict[str, Any]]) -> list[tuple[Cell, int]]:
    return [
        ((c["x"], c["y"]), c["sprite"])
        for c in code
        if c["op"] == "add_npc" and c["sprite"] not in SHIPS
    ]


def pace_tables(rom: Rom) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """Frames of a step and of the rest after it, by speed."""
    rests = struct.pack(f"<{len(RESTS)}H", *RESTS)
    data = rom.bytes_at(0, len(rom))
    at = data.find(rests)
    if at < 0 or data.find(rests, at + 1) >= 0:
        raise ValueError("the ROM's walking times are not where they are looked for")
    steps = struct.unpack_from(f"<{len(RESTS)}H", data, at + len(rests))
    return steps, RESTS


@dataclass
class Built:
    """One built person: what it is, and the area or route it is tied to."""

    cell: Cell
    values: dict[str, Any]
    area: Any


def built_people(built: BuiltMap) -> Iterator[Built]:
    sets = {FIRST_FILE} | {
        c["operands"]["sValues"][0]
        for c in built.code
        if c["mnemonic"] == "SetEntities"
    }
    for name in sorted(sets & built.sets.keys()):
        things = built.sets[name]
        areas = {
            t.values.get("object_id"): t
            for t in things
            if t.values.get("object_type") in (AREA, ROUTE)
        }
        for t in things:
            v = t.values
            if (
                v.get("object_type") in (PERSON, BOSS, SHOP)
                and v.get("asset_id") not in (UNSEEN, LIGHT)
                and min(t.cell) >= 0
            ):
                yield Built(t.cell, v, areas.get(v.get("link_object_id")))


class Check:
    def __init__(self, mod: Path, gba: Path, rom: Path, export: Path) -> None:
        self.tally = Tally(
            *("people", "looks", "facings", "walks", "where they get to"),
            "bosses in the way",
            *("doors by layer", "arrivals"),
        )
        self.mod, self.floors = mod, Floors(mod, gba)
        self.looks = Looks(mod, gba, export)
        self.steps, self.rests = pace_tables(open_rom(rom))
        self.grounds: dict[int, dict[tuple[int, Path], Box]] = {}
        self.paces = soc_tally.told(mod, "walkers.json")
        self.walked = {m.id - MAP_IDS: m for m in walked.load_mod(mod)}

    def everybody(self, number: int) -> None:
        m, built = self.floors.maps[number], self.floors.built[number]
        code = soc_tally.commands(self.floors.gba, f"map_init_{number:02x}")
        theirs: dict[Cell, list[Person]] = defaultdict(list)
        for person in people(m, code):
            if person.sprite != CHEST:
                theirs[person.cell].append(person)
        added = dict(dancers(code))
        met, where = set(), f"map {number:02x} ({built.name})"
        for one in built_people(built):
            at = f"{where} {one.cell}"
            if one.cell in added:
                met.add(one.cell)
                fault = self.looks.fault(
                    added[one.cell], one.values["asset_id"], number
                )
                self.tally.hold("looks", at, fault, "", "the dancer")
            elif one.cell not in theirs:
                self.tally.wrong(at, "somebody the ROM does not have there")
            else:
                met.add(one.cell)
                self._person(at, number, one, theirs[one.cell])
        missing = sorted((theirs.keys() | added.keys()) - met)
        self.tally.hold("people", where, missing, [], "nobody at")

    def _person(self, at: str, number: int, one: Built, theirs: list[Person]) -> None:
        v, tally = one.values, self.tally
        faults = [
            self.looks.fault(p.sprite, v["asset_id"], number, p.pose) for p in theirs
        ]
        said = "" if "" in faults else faults[0]
        tally.hold("looks", at, said, "", f"its look, {v['asset_id']}")
        p = theirs[0]
        if v["object_type"] == BOSS:
            tally.hold("bosses in the way", at, v.get("collision"), True, "is solid")
            return
        pose = None if p.pose is None else p.pose // FRAMES_A_FACING
        if p.sprite not in STATUES and not self.looks.lies_still(p.sprite):
            ways = {FACES[q.facing if pose is None else pose] for q in theirs}
            if v.get("direction") not in ways:
                tally.wrong(at, f"faces {v.get('direction')}, not {sorted(ways)}")
            tally.compared["facings"] += 1
        if v["object_type"] == PERSON:
            self._walk(at, number, one, p)

    def _walk(self, at: str, number: int, one: Built, p: Person) -> None:
        v, tally = one.values, self.tally
        # one held in a pose until something frees it: its other self, built beside it, walks
        if not p.speed or (p.pose is not None and v["move_type"] == STILL):
            tally.hold("walks", at, v["move_type"], STILL, "stands still")
            return
        way = WANDERS if p.beat is None else WALKS_ROUTE
        if not tally.hold("walks", at, v["move_type"], way, "walks about"):
            return
        paces = self.paces.get(str(number + MAP_IDS), {}).get("npcs", {})
        slower, rest = paces.get(str(v["entity_id"]), (1.0, -1.0))
        frames = SPEED_IDS.get(v["move_speed_id"], 0) * slower * PLAYER_STEP
        tally.hold("walks", at, frames, self.steps[p.speed], "frames a step")
        resting = self.rests[p.speed] / PLAYER_STEP * PR_STEP
        tally.hold("walks", at, abs(rest - resting) < EVEN, True, f"rests {rest} s")
        if one.area is None:
            tally.wrong(at, "walks, and has no place to walk in")
        else:
            m = self.floors.maps[number]
            whole = (0, 0, m["width"] - 1, m["height"] - 1)
            box = self._ground(number, one)
            tally.hold("walks", at, box, _with(p.box or whole, p.cell), "keeps to")
            if way == WANDERS:
                self._reach(at, number, one, box)

    def _reach(self, at: str, number: int, one: Built, box: Box) -> None:
        """Every cell somebody who wanders can come to: over the ROM's edges, and over the built map's collision
        and the cells the plugin keeps people off (walkers.json)."""
        m, built = self.floors.maps[number], self.walked[number]
        told = self.paces.get(str(number + MAP_IDS), {})
        w = m["width"]
        doors = {(i % w, i // w) for i, t in enumerate(m["tiles"]) if t in DOOR_TILES}
        doors |= {(t["x"], t["y"]) for t in m["triggers"] if t["kind"] == NEXT_FLOOR}
        if number >= OBJECTS_STOP:
            doors |= {(t["x"], t["y"]) for t in m["triggers"] if t["type"] == "object"}
        kept = {tuple(c) for c in [*told.get("closed", []), *told.get("shut", [])]}
        layer = next(
            (t.layer for t in built.things if t.entity == one.values["entity_id"]), ""
        )

        def in_box(cell: Cell) -> bool:
            return box[0] <= cell[0] <= box[2] and box[1] <= cell[1] <= box[3]

        def rom(cell: Cell, side: str) -> bool:
            return soc_floor_cmp.rom_crosses(m, cell, side)

        def ours(cell: Cell, side: str) -> bool:
            return walked.can_cross(built, (layer, cell), side)

        want = _flood(one.cell, rom, lambda c: in_box(c) and c not in doors)
        got = _flood(one.cell, ours, lambda c: in_box(c) and c not in kept)
        self.tally.compared["where they get to"] += 1
        for cells, what in (
            (got - want, "comes to cells shut to them"),
            (want - got, "never comes to"),
        ):
            if cells:
                self.tally.wrong(at, f"{what}, {len(cells)}: {sorted(cells)[:NAMED]}")

    def _ground(self, number: int, one: Built) -> Box:
        """The cells an area or a route takes in."""
        return self.grounds[number][one.area.values["object_id"], one.area.path]

    def survey(self, number: int) -> None:
        """What only the files themselves say: areas' sizes, and the layers doors lie on."""
        built = self.floors.built[number]
        folder = next(p for p in self.mod.rglob(built.name) if p.is_dir())
        grounds = self.grounds[number] = {}
        for path in sorted(folder.glob("e*.json")):
            layers = read(path)["layers"]
            lying: dict[Cell, set[str]] = defaultdict(set)
            for layer in layers:
                for o in layer.get("objects", []):
                    v = {q["name"]: q["value"] for q in o.get("properties", [])}
                    kind = v.get("object_type")
                    if kind in (AREA, ROUTE):
                        grounds[v["object_id"], path] = _reach(o)
                    elif kind == DOOR:
                        row = o["y"] // TILE - ("gid" in o)
                        lying[o["x"] // TILE, row].add(layer["name"])
            names = {la["name"] for la in layers if la["name"] in WALKED}
            for cell, on in lying.items():
                where = f"map {number:02x} ({built.name}/{path.stem}) {cell}"
                self.tally.hold(
                    "doors by layer", where, sorted(names - on), [], "is not barred on"
                )

    def arrivals(self, number: int) -> None:
        """The points the ROM's ways lead to."""
        m, built = self.floors.maps[number], self.floors.built[number]
        faces: dict[Cell, set[int]] = defaultdict(set)
        for start in (m.get("floor") or {}).get("start_points") or []:
            faces[start["x"], start["y"]].add(self._named(start["facing"]))
        for other in self.floors.maps.values():
            for way in self._ways(other):
                if way["to_map"] == number:
                    faces[way["to_x"], way["to_y"]].add(self._named(way["facing"]))
        points: dict[Cell, set[int]] = defaultdict(set)
        for t in built.sets[FIRST_FILE]:
            if not t.values.get("object_type"):
                points[t.cell].add(t.values.get("direction") or 0)
        for cell, ways in sorted(faces.items()):
            where = f"map {number:02x} ({built.name}) {cell}"
            self.tally.hold(
                "arrivals",
                where,
                sorted(ways - points[cell]),
                [],
                "nobody arrives facing",
            )
            odd = sorted(points[cell] - ways)
            self.tally.hold("arrivals", where, odd, [], "arrives facing")

    def _ways(self, m: dict[str, Any]) -> list[dict[str, Any]]:
        """The records a way of this map uses: at first, or once its start-up has changed it (two have some
        that nothing leads through)."""
        used = {t["exit"] for t in m["triggers"] if t["kind"] == "exit"}
        for c in soc_tally.commands(self.floors.gba, f"map_init_{m['id']:02x}"):
            if c["op"] == CHANGED_WAY:
                used |= {n - 1 for n in c["bytes"][2:4]}
        return [way for n, way in enumerate(m["exit_records"]) if n in used]

    def _named(self, facing: str) -> int:
        return FACES[("down", "up", "right", "left").index(facing)]


def _flood(
    start: Cell, crosses: Callable[[Cell, str], bool], stands: Callable[[Cell], bool]
) -> set[Cell]:
    todo, been = [start], {start}
    while todo:
        cell = todo.pop()
        for side in walked.STEPS:
            new = soc_floor_cmp.near(cell, side)
            if new not in been and stands(new) and crosses(cell, side):
                been.add(new)
                todo.append(new)
    return been


def _with(box: Box, cell: Cell) -> Box:
    """A box and the cell its walker starts on (0xB0's second soul starts beside its box)."""
    (x1, y1, x2, y2), (x, y) = box, cell
    return min(x1, x), min(y1, y), max(x2, x), max(y2, y)


def _reach(o: dict[str, Any]) -> Box:
    line = o.get("polygon") or o.get("polyline")
    if line:
        xs, ys = [o["x"] + p["x"] for p in line], [o["y"] + p["y"] for p in line]
        return tuple(  # type: ignore[return-value]
            int(n) // TILE for n in (min(xs), min(ys), max(xs), max(ys))
        )
    x, y = o["x"] // TILE, o["y"] // TILE
    return x, y, x + o["width"] // TILE - 1, y + o["height"] // TILE - 1


def compare(mod: Path, gba: Path, rom: Path, export: Path) -> Result:
    check = Check(mod, gba, rom, export)
    for number in check.floors.built:
        check.survey(number)
        check.everybody(number)
        check.arrivals(number)
    return check.tally.result()


def main(argv: list[str] | None = None) -> int:
    return soc_tally.run(compare, __doc__, ("gba", "rom", "export"), argv)


if __name__ == "__main__":
    sys.exit(main())
