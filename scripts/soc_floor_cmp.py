"""Hold every built Soul of Chaos floor to the ROM's map: where the party can walk, what hurts, and how it is drawn.

- **Steps**: from every place the built map puts the party down, each step it can take, cell and direction. The
  ROM's are walked over its cells' edges (``collision``), closed where a feature that runs no event stands (its
  gravestones, domes and barred doors); the mod's over FF1 PR's collision layers, changing layer where the map
  says so. A wall gone or a floor cell shut is a step more or less. Each layer the party can be on
  at a cell must let it take all of the ROM's steps from there: a layer switch gone leaves it stuck on one.
- **A world's ground**: the small worlds have no walls; FF1 PR asks each cell's attribute whom it lets pass, so
  foot, canoe and ship are held to the ROM's walls and terrain cell by cell.
- **Ground that hurts**: the ``damage`` layer beside the ROM's lava and ice (terrain 0x13 on tilesets 13 and 22)
  and Hellfire's heat floor 0x90, where every cell but the bricks hurts.
- **Pictures**: a ROM tile is drawn by one stack of FF1 PR's tiles wherever it lies on a map (water beds: one a
  place in their 3 by 2 pattern), so a cell drawn unlike its tile's other cells is a fault. Cells whose picture is
  not the tile's own (a chest, a door, a way out) are left out, and a tile with no picture it has three times or
  more is not held: those cells are counted. This cannot tell a tile drawn wrong in all its places; the map
  renders are for that.

Decided differences: 0xC2's wall is whole where the ROM's has a hole into the void. On 0xA9 a step into the
void or onto a falling tile ends the way: the party falls.
"""

from __future__ import annotations

import csv
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable
from pathlib import Path
from typing import Any

import soc_languages_keys as keys
import soc_sweep_maps as built
import soc_tally
from soc_sweep_maps import BACK, STEPS, Cell, Spot
from soc_tally import Result, Tally

SOC_MAPS = range(0x78, 0xD4)
WORLDS = frozenset({0x95, 0xC6, 0xD2, 0xD3})  # laid out as worlds
SHUT = 15  # no side of the cell can be crossed
SIDE_BIT = {"right": 1, "left": 2, "down": 4, "up": 8}
VOID_TILE = 0
WALLED_VOID = 0xC2  # A13
FALL_MAP, FALL_TILES = 0xA9, frozenset({VOID_TILE, 0x1D, 0xDD, 0xED})
# features the party was seen to walk through on Dawn of Souls: the beavers' doorways
SEEN_OPEN = {0xC8: frozenset({(10, 20), (43, 20)})}
LOCKED = range(
    0x78, 0x7C
)  # the entrances: solid features there are the lock the fiend's flag opens
# terrain. A waterfall's lower cell has no walls, but no cell beside it is walked: FF1 PR's own world gives it to
# the canoe alone, as Map_10010 (47,21)
SEA, RIVERS, WATERFALL = 15, range(9, 12), 10
FOOT, CANOE, SHIP = "1", "2", "4"  # transportation_group.csv
HURTS, HURTING_TILESETS = 0x13, ("13.json", "22.json")
HEAT, BRICKS = 0x90, 0xBB
CHEST_FIGURE = 199  # the sprite of a chest an event puts down
WATER, WATER_PATTERN = "Water", (3, 2)
EMPTY_TILES = (0, 1)
USUAL = 3  # a picture drawn this often is its tile's own
WAYS, SOLID_KIND = frozenset({"exit", "next_floor"}), "block"
OWN_PICTURE = WAYS | {SOLID_KIND}
NAMED = 5  # cells named in a fault

Step = tuple[Cell, str]
Stack = tuple[tuple[str, int], ...]


def near(cell: Cell, side: str) -> Cell:
    return cell[0] + STEPS[side][0], cell[1] + STEPS[side][1]


def steps_of(
    seeds: Iterable[Any],
    go: Callable[[Any, str], Any | None],
    cell_of: Callable[[Any], Cell],
    ends: frozenset[Cell],
) -> set[Step]:
    """Every step that can be taken from ``seeds``; a way out is entered and not left (but for one the
    party is put down on, as the Japanese ROM's 0x7C)."""
    todo = list(seeds)
    been, steps = set(todo), set()
    first = frozenset(todo)
    while todo:
        spot = todo.pop()
        if cell_of(spot) in ends and spot not in first:
            continue
        for side in STEPS:
            new = go(spot, side)
            if new is None:
                continue
            steps.add((cell_of(spot), side))
            if new not in been:
                been.add(new)
                todo.append(new)
    return steps


def rom_closed(m: dict[str, Any]) -> set[Cell]:
    """The cells the ROM's edges leave open and the party does not enter."""
    out = set()
    if m["id"] not in LOCKED:
        out = {(t["x"], t["y"]) for t in m["triggers"] if t["kind"] == SOLID_KIND}
        out -= SEEN_OPEN.get(m["id"], frozenset())
    return out | (drawn_with(m, {VOID_TILE}) if m["id"] == WALLED_VOID else set())


def drawn_with(m: dict[str, Any], tiles: Collection[int]) -> set[Cell]:
    w = m["width"]
    return {(i % w, i // w) for i, t in enumerate(m["tiles"]) if t in tiles}


def ways_out(m: dict[str, Any]) -> frozenset[Cell]:
    """The cells that take the party elsewhere."""
    ways = [*m["exits"], *(t for t in m["triggers"] if t["kind"] in WAYS)]
    falls = drawn_with(m, FALL_TILES) if m["id"] == FALL_MAP else set()
    return frozenset({(t["x"], t["y"]) for t in ways} | falls)


def rom_steps(
    m: dict[str, Any], seeds: Iterable[Cell], closed: set[Cell], ends: frozenset[Cell]
) -> set[Step]:
    w, h, walls = m["width"], m["height"], m["collision"]

    def go(cell: Cell, side: str) -> Cell | None:
        x, y = new = near(cell, side)
        if not (0 <= x < w and 0 <= y < h) or new in closed:
            return None
        here, there = walls[cell[1] * w + cell[0]], walls[y * w + x]
        if SHUT in (here, there):
            return None
        shut = here & SIDE_BIT[side] or there & SIDE_BIT[BACK[side]]
        return None if shut else new

    return steps_of(seeds, go, lambda c: c, ends)


def built_steps(
    m: built.Map,
    seeds: Iterable[Spot],
    ends: frozenset[Cell],
    at: dict[Spot, set[str]] | None = None,
) -> set[Step]:
    """The built map's steps by cell; ``at`` takes them by layer and cell."""
    switch = {
        (t.layer, c): t.to_layer
        for t in m.things
        if t.kind == built.SWITCH and t.to_layer
        for c in t.cells()
    }

    def go(spot: Spot, side: str) -> Spot | None:
        sides = at.setdefault(spot, set()) if at is not None else set()
        if not built.can_cross(m, spot, side):
            return None
        sides.add(side)
        new = near(spot[1], side)
        return switch.get((spot[0], new), spot[0]), new

    return steps_of(seeds, go, lambda s: s[1], ends)


def layers_of(folder: Path, name: str) -> dict[str, list[int]]:
    """The tile layers of a map's asset by name, those inside groups too."""
    path = folder / name
    out: dict[str, list[int]] = {}
    todo = list(soc_tally.read(path).get("layers", [])) if path.is_file() else []
    while todo:
        layer = todo.pop()
        todo += layer.get("layers", [])
        if "data" in layer:
            out[layer["name"]] = layer["data"]
    return out


def hurting(m: dict[str, Any]) -> list[int]:
    if m["id"] == HEAT:
        return [int(t not in (BRICKS, VOID_TILE)) for t in m["tiles"]]
    lava = str(m["tileset"]).rsplit("/", 1)[-1] in HURTING_TILESETS
    return [int(lava and t == HURTS) for t in m["terrain"]]


def own_pictures(m: dict[str, Any]) -> set[Cell]:
    """The cells drawn as something else than their tile."""
    things = [
        *(m.get("doors") or []),
        *(m.get("exits") or []),
        *(m.get("chests") or []),
        *(m.get("floor") or {}).get("chest_slots", []),
        *(t for t in m["triggers"] if t["kind"] in OWN_PICTURE),
        *(n for n in m["npcs"] if n["sprite"] == CHEST_FIGURE),
    ]
    return {(t["x"], t["y"]) for t in things}


def groups(export: Path) -> dict[str, list[bool]]:
    """Whom FF1 PR lets pass which attribute: group -> attribute - 1 -> yes."""
    path = export / built.MASTER / "transportation_group.csv"
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {
            r["id"]: [v == "1" for k, v in r.items() if k != "id"]
            for r in csv.DictReader(f)
        }


class Floors:
    def __init__(self, mod: Path, gba: Path, export: Path) -> None:
        self.gba, self.groups = gba, groups(export)
        self.folders = {p.parent.name: p.parent for p in mod.glob(built.MAP_FILES)}
        self.maps = {
            m.id - keys.MAPS_FROM: m
            for m in built.load_mod(mod)
            if m.id - keys.MAPS_FROM in SOC_MAPS
        }
        self.tally = Tally(
            *("floors' steps", "places by layer"),
            "worlds' cells",
            "floors' ground that hurts",
            "cells' pictures",
        )
        self.unheld = self.steps = 0

    def floor(self, number: int) -> None:
        path = self.gba / "maps" / f"{number:02x}.json"
        m, b = soc_tally.read(path), self.maps[number]
        where = f"map {number:02x} ({b.name})"
        folder = self.folders[b.name]
        if number in WORLDS:
            self.world(m, layers_of(folder, "attribute.json"), where)
        elif (b.width, b.height) != (m["width"], m["height"]):
            self.tally.wrong(where, f"{b.width} by {b.height} cells")
            return
        else:
            self.walk(m, b, where)
        hurt = next(iter(layers_of(folder, "damage.json").values()), None)
        want = hurting(m)
        got = [int(bool(v)) for v in hurt or [0] * len(want)]
        self.cells("floors' ground that hurts", m, where, got, want, "hurts")
        self.pictures(m, layers_of(folder, "tilemap.json"), where)

    def cells(
        self, kind: str, m: dict[str, Any], where: str, got: Any, want: Any, what: str
    ) -> None:
        w = m["width"]
        wrong = [i for i, (g, r) in enumerate(zip(got, want, strict=True)) if g != r]
        self.tally.compared[kind] += 1
        if wrong:
            named = [(i % w, i // w) for i in wrong[:NAMED]]
            self.tally.wrong(where, f"{what} otherwise on {len(wrong)} cells: {named}")

    def world(
        self, m: dict[str, Any], layers: dict[str, list[int]], where: str
    ) -> None:
        ground = next(iter(layers.values()), [])
        if len(ground) != len(m["terrain"]):
            self.tally.wrong(where, "no attribute for every cell")
            return
        terrain = m["terrain"]
        open_ = [
            c != SHUT and t != WATERFALL
            for c, t in zip(m["collision"], terrain, strict=True)
        ]
        canoe = [o or t in RIVERS for o, t in zip(open_, terrain, strict=True)]
        for group, want, what in (
            (FOOT, open_, "is walked"),
            (CANOE, canoe, "is walked or paddled"),
            (SHIP, [t == SEA for t in terrain], "is sailed"),
        ):
            passes = self.groups[group]
            foot = self.groups[FOOT] if group == CANOE else passes
            got = [passes[a - 1] or foot[a - 1] for a in ground]
            self.cells("worlds' cells", m, where, got, want, what)

    def walk(self, m: dict[str, Any], b: built.Map, where: str) -> None:
        ends = ways_out(m)
        seeds = [(a.layer, a.cell) for a in b.arrivals()]
        seeds = [s for s in seeds if b.value(s) != built.SOLID]
        starts = (m.get("floor") or {}).get("start_points", [])
        rom_seeds = {c for _, c in seeds} | {(s["x"], s["y"]) for s in starts}
        want = rom_steps(m, rom_seeds, rom_closed(m), ends)
        at: dict[Spot, set[str]] = {}
        got = built_steps(b, seeds, ends, at)
        self.tally.compared["floors' steps"] += 1
        self.steps += len(want)
        if not want:
            self.tally.wrong(where, "no step was walked")
        self.tally.compared["places by layer"] += len(at)
        stuck = {
            (spot[1], f"{side} on {spot[0]}")
            for spot, sides in at.items()
            for side in STEPS
            if side not in sides and (spot[1], side) in want & got
        }
        for which, more in (
            ("cannot", want - got | stuck),
            ("can", got - want),
        ):
            if more:
                named = ", ".join(f"{c} {s}" for c, s in sorted(more)[:NAMED])
                self.tally.wrong(
                    where, f"the party {which} take {len(more)} steps: {named}"
                )

    def pictures(
        self, m: dict[str, Any], layers: dict[str, list[int]], where: str
    ) -> None:
        """Each ROM tile's cells beside each other."""
        w, own = m["width"], own_pictures(m)
        size = w * m["height"]
        if not layers or any(len(d) != size for d in layers.values()):
            self.tally.wrong(where, "its tile layers are not the floor's size")
            return
        drawn: dict[Any, dict[Stack, list[Cell]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for i in range(size):
            cell = i % w, i // w
            if cell in own:
                continue
            stack = tuple(
                (name, d[i]) for name, d in layers.items() if d[i] not in EMPTY_TILES
            )
            tile = tuple(layer["tiles"][i] for layer in m["layers"])
            wet = any(WATER in name for name, _ in stack)
            place = (cell[0] % WATER_PATTERN[0], cell[1] % WATER_PATTERN[1])
            drawn[tile, place if wet else None][stack].append(cell)
        for (tile, _), stacks in drawn.items():
            count = Counter({s: len(c) for s, c in stacks.items()})
            usual, times = count.most_common(1)[0]
            if times < USUAL:
                self.unheld += count.total()
                continue
            self.tally.compared["cells' pictures"] += count.total()
            for stack, cells in stacks.items():
                if stack != usual:
                    self.tally.wrong(
                        where,
                        f"ROM tile {tile[0]} is drawn {dict(stack)} at {cells[:NAMED]}, "
                        f"{dict(usual)} on its other {count[usual]} cells",
                    )


def compare(mod: Path, gba: Path, export: Path) -> Result:
    floors = Floors(mod, gba, export)
    for number in sorted(floors.maps):
        floors.floor(number)
    faults, said = floors.tally.result()
    return (
        faults,
        f"{said} ({floors.steps} steps; {floors.unheld} cells of seldom tiles)",
    )


def main(argv: list[str] | None = None) -> int:
    return soc_tally.run(compare, __doc__, ("gba", "export"), argv)


if __name__ == "__main__":
    sys.exit(main())
