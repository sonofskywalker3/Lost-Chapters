"""Holds where every stair and door leads, where it comes out, and what every shop sells to the ROM.

    uv run python scripts/soc_ways_cmp.py <the built mod> --gba <the ROM's extract> --rom <the ROM> \\
        --export <FF1 PR's export>

- **ways out**: each door object of the mod's maps, and each of the mod's on the world map, leads to the map and
  cell of the ROM's trigger in the same place; one that goes to the next floor leads to a map of that floor of that
  dungeon. The ROM's triggers have a door, or a script of the event that stands there (``soc_deeds_cmp`` runs it);
- **falls**: a door where the ROM has no trigger is one of the cells its code drops the party from, and leads to
  the floor's start;
- **ways in**: the points a visit starts a floor at are the ROM's start points; a visit's boss floors and
  entrances are the ROM's;
- **shops**: whoever keeps a shop in the ROM keeps one here, with the ROM's goods in the ROM's order at the goods'
  own price (``soc_numbers_cmp`` holds that to the ROM), at each depth.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import soc_floor
import soc_languages_keys as keys
import soc_mends
from legacy.ff1.regions import open_rom
from soc_deeds_tables import (
    BUILT_WORLD,
    STAIRS_POINT,
    WORLD,
    WORLD_NAME,
    ModTables,
    RomTables,
    read,
)
from soc_languages_walk import Thing, objects_of

LOG = logging.getLogger("soc_ways_cmp")
Fault = tuple[str, str]
Cell = tuple[int, int]

# an object's type
POINT, STEPPED_ON, DOOR, RELAY, KEEPER, ARRIVAL = 0, 2, 3, 16, 17, 20
WORLD_FILE = "entity_default.json"
SCRIPT_TABLE = "script.csv"
LEADS_ON = frozenset(
    {"exit", "next_floor"}
)  # the ROM's triggers that take the party elsewhere
# Lifespring's Shimmering Walkways: the ROM's code drops the party off them, by the tile it steps on (seen in the
# original); no table of the ROM's says so
FALL_MAP, VOID = 0xA9, soc_floor.OUTSIDE_TILE
FALL_TILES = frozenset({0x1D, 0xDD, 0xED})
STRAIGHT = ((0, -1), (1, 0), (0, 1), (-1, 0))
# the shop an unset record opens: 40, and one more for each ten floors (the ROM's code, 0x0805B410)
UNSET, FIRST_BY_DEPTH, FLOORS_EACH = 0xFFFF, 40, 10
SHOP_OF_EVENT = "unknown_a9"
MAGIC = {"unknown_90": "white_magic_shops", "unknown_91": "black_magic_shops"}
OWN_PRICE = "0"  # a product's coefficient


def built_map(number: int) -> int:
    return BUILT_WORLD if number == WORLD else number + keys.MAPS_FROM


def falls(rom: RomTables) -> tuple[set[Cell], frozenset[Cell]]:
    """The cells the party falls from (a tile that drops it, and the void beside where it can walk), and all of
    the void: a door further out in it is never come to."""
    m = rom.maps.get(FALL_MAP)
    if m is None:
        return set(), frozenset()
    wide, high = m["width"], m["height"]
    tile = {
        (n % wide, n // wide): t for n, t in enumerate(m["tiles"]) if n < wide * high
    }
    # the void is open to walk on in the ROM's map too: what is under the party's feet is asked first
    void = frozenset(c for c, t in tile.items() if t == VOID)
    starts = [(p["x"], p["y"]) for p in m["floor"]["start_points"]]
    walked = soc_floor.reachable(m, starts, void)
    edge = {(x + dx, y + dy) for x, y in walked for dx, dy in STRAIGHT}
    return (edge & void) | {c for c, t in tile.items() if t in FALL_TILES}, void


def door_faults(rom: RomTables, mod: ModTables) -> Iterator[Fault]:
    maps = {t.map for t in mod.things}
    doors: dict[tuple[int, Cell], list[Thing]] = {}
    for t in mod.of_type(DOOR):
        if t.map != BUILT_WORLD:
            doors.setdefault((t.map - keys.MAPS_FROM, t.cell), []).append(t)
        elif t.values["map_id"] > keys.MAPS_FROM:  # FF1 PR's own doors stay its own
            doors.setdefault((WORLD, t.cell), []).append(t)
    drops, void = falls(rom)
    for (number, cell), here in doors.items():
        want = [way.leads for way in rom.ways(number, cell)]
        if not want and number == FALL_MAP and cell in drops | void:
            start = rom.maps[number]["floor"]["start_points"][0]
            want = [("map", number, start["x"], start["y"])]
        for t in here:
            got = mod.arrival(t.values["map_id"], t.values["point_id"])
            if [got] != want:
                yield t.where, f"leads to {_told(got)}, the ROM's to {_told(*want)}"
    for cell in sorted(drops - {c for n, c in doors if n == FALL_MAP}):
        yield f"map {FALL_MAP:02x} {cell}", "the party does not fall here"
    scripts = {
        int(r["id"]): keys.SCRIPT.match(r["script_name"])
        for r in keys.rows(mod.mod, SCRIPT_TABLE)
    }
    started = {
        (t.map, t.cell)
        for t in mod.of_type(STEPPED_ON)
        if scripts.get(t.values.get("script_id"))
    }
    for number, m in rom.with_world.items():
        for t in m["triggers"]:
            cell = (t["x"], t["y"])
            if t["kind"] not in LEADS_ON or (number, cell) in doors:
                continue
            if (
                number == WORLD
                and m["exit_records"][t["exit"]]["to_map"] not in rom.maps
            ):
                continue
            if built_map(number) not in maps:
                yield f"map {number:02x}", "is not in the mod"
            elif (built_map(number), cell) not in started:
                yield f"map {number:02x} {cell}", "nothing leads away here"


def _told(*leads: Any) -> str:
    return ", or ".join(" ".join(map(str, one)) for one in leads) or "nowhere"


def start_faults(rom: RomTables, mod: ModTables) -> Iterator[Fault]:
    """The points a visit starts its floors at, and its entrances and boss floors."""
    for number, (got, want) in enumerate(
        zip(mod.visits["dungeons"], rom.dungeons["dungeons"], strict=True)
    ):
        fixed = {
            "entrance": (got["entrance"], built_map(want["entrance_map"])),
            "floors": (got["floors"], want["floors"]),
            "boss_floors": (
                {int(floor): one for floor, one in got["boss_floors"].items()},
                {b["floor"]: built_map(b["map"]) for b in want["boss_floors"]},
            ),
        }
        for name, (ours, theirs) in fixed.items():
            if ours != theirs:
                yield f"dungeon {number}", f"its {name}: {ours}, the ROM's {theirs}"
        for fault in soc_mends.order_faults(want, got["order_swaps"]):
            yield f"dungeon {number}", fault
        for entry in got["pool"] + got["alternate_entries"]:
            floor = rom.maps[entry["map"] - keys.MAPS_FROM]["floor"]
            theirs = [(p["x"], p["y"]) for p in floor["start_points"]]
            ours = [mod.point(entry["map"], n) for n in entry["starts"]]
            if ours != theirs:
                yield (
                    f"map {entry['map']}",
                    f"starts the party at {ours}, the ROM's {theirs}",
                )


def stairs_faults(rom: RomTables, mod: ModTables) -> Iterator[Fault]:
    """A floor's stairs lead to one point of whichever map the visit has next: where the ROM's starts the party."""
    for number, m in rom.maps.items():
        starts = m.get("floor", {}).get("start_points")
        got = mod.point(built_map(number), STAIRS_POINT)
        if starts and got != (starts[0]["x"], starts[0]["y"]):
            yield f"map {number:02x}", f"is come to at {got}, the ROM's at {starts[0]}"


def rom_shops(rom: RomTables, number: int) -> Iterator[tuple[Cell, int]]:
    """Where a map of the ROM's has a shop, and its number."""
    m = rom.maps[number]
    for record in m["shops"]:
        yield (record["x"], record["y"]), record["shop"]
    for npc, one in enumerate(m["npcs"]):
        event = rom.event(one["event"]) if one["event"] else None
        for c in (event or {}).get("commands", []):
            if c["op"] == SHOP_OF_EVENT:
                yield (one["x"], one["y"]), c["bytes"][0]
            elif c["op"] in MAGIC:
                # the pupil's place among the map's people picks the shop
                yield (
                    (one["x"], one["y"]),
                    rom.shops[MAGIC[c["op"]]][npc - c["bytes"][0]],
                )


def world_faults(mod: ModTables, export: Path) -> Iterator[Fault]:
    """FF1 PR's own world map keeps every door, shop and other object it had, and gains only the mod's ways in."""
    data = read(next(export.rglob(f"{WORLD_NAME}/{WORLD_FILE}")))
    now = [t for t in mod.things if t.map == BUILT_WORLD and t.path.name == WORLD_FILE]
    left = Counter((t.cell, repr(sorted(t.values.items()))) for t in now)
    for t in objects_of(Path(WORLD_NAME, WORLD_FILE), data, BUILT_WORLD):
        same = t.cell, repr(sorted(t.values.items()))
        if left[same]:
            left[same] -= 1
        else:
            yield t.where, "the game's own object is gone or changed"
    for t in now:
        if left[t.cell, repr(sorted(t.values.items()))] and t.values.get(
            "object_type"
        ) not in (POINT, DOOR, ARRIVAL):
            yield t.where, "is new on the game's world map, and no way in"


def _keepers(mod: ModTables) -> dict[tuple[int | None, Cell], Thing]:
    """Each keeper by where the party speaks to him: his own cell, or that of the counter he is behind."""
    linked = {
        (t.map, t.values.get("link_object_id")): t
        for t in mod.of_type(KEEPER)
        if t.values.get("link_object_id")
    }
    out = {(t.map, t.cell): t for t in mod.of_type(KEEPER)}
    for relay in mod.of_type(RELAY):
        keeper = linked.pop((relay.map, relay.values.get("object_id")), None)
        if keeper:
            del out[keeper.map, keeper.cell]
            out[relay.map, relay.cell] = keeper
    return out


def shop_faults(rom: RomTables, mod: ModTables) -> Iterator[Fault]:
    shops = {s["index"]: s for s in rom.shops["shops"]}
    keepers = _keepers(mod)
    by_depth = mod.visits.get("depth_shops", {})
    deepest = max(d["floors"] for d in rom.dungeons["dungeons"])
    for number in rom.maps:
        for cell, shop in rom_shops(rom, number):
            keeper = keepers.pop((built_map(number), cell), None)
            where = f"map {number:02x} {cell}"
            if keeper is None:
                yield where, f"nobody keeps shop {shop}"
                continue
            groups, numbers = [keeper.values.get("product_group_id", 0)], [shop]
            if shop == UNSET:
                depth = by_depth.get(str(groups[0]), {})
                groups = depth.get("groups", [])
                numbers = [FIRST_BY_DEPTH + n for n in range(deepest // FLOORS_EACH)]
                if depth.get("floors_each") != FLOORS_EACH or groups[:1] != [
                    keeper.values.get("product_group_id", 0)
                ]:
                    yield where, f"sells by depth: {depth}"
            if len(groups) != len(numbers):
                yield where, f"has shops {groups}, the ROM's {numbers}"
            for group, one in zip(groups, numbers):
                yield from _goods(rom, mod, where, group, shops[one])
    for t in keepers.values():
        if t.map != BUILT_WORLD:
            yield t.where, "keeps a shop the ROM does not have"


def _goods(
    rom: RomTables, mod: ModTables, where: str, group: int, shop: dict[str, Any]
) -> Iterator[Fault]:
    rows = mod.products(group)
    got = [int(r["content_id"]) for r in rows]
    want = [(rom.contents.of(g) or [None])[0] for g in shop["goods"]]
    if got != want:
        yield where, f"shop {group} sells {got}, the ROM's {shop['index']} {want}"
    for r in rows:
        if r["coefficient"] != OWN_PRICE or r["purchase_limit"] != OWN_PRICE:
            yield where, f"shop {group} has a price or a limit of its own: {r}"


def compare(
    mod_dir: Path, gba: Path, rom_path: Path, export: Path
) -> tuple[list[Fault], str]:
    rom = RomTables(gba, open_rom(rom_path))
    mod = ModTables(mod_dir, rom)
    faults = [
        *door_faults(rom, mod),
        *start_faults(rom, mod),
        *stairs_faults(rom, mod),
        *shop_faults(rom, mod),
        *world_faults(mod, export),
    ]
    kinds = Counter(t.values.get("object_type") for t in mod.things)
    said = f"{kinds[DOOR]} doors, {kinds[KEEPER]} shopkeepers"
    if not kinds[DOOR] or not kinds[KEEPER]:
        faults.append(("the mod", f"has {said}: there is nothing to compare"))
    return faults, said


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("mod", type=Path)
    p.add_argument("--gba", type=Path, required=True)
    p.add_argument("--rom", type=Path, required=True)
    p.add_argument("--export", type=Path, required=True)
    a = p.parse_args(argv)
    faults, said = compare(a.mod, a.gba, a.rom, a.export)
    for where, what in faults:
        LOG.error("%s: %s", where, what)
    LOG.info("%s: %d faults", said, len(faults))
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main())
