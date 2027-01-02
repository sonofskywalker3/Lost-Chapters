"""What the plugin needs to roll a Dawn of Souls visit in FF1 Pixel Remaster (``visits.json``).

Dawn of Souls rolls a new order of a dungeon's normal maps every time the party takes an
entrance's stairs, with a start point and chest positions per floor (decoded in
``scripts/legacy/ff1/dungeons.py``; the plugin's port is ``plugins/SoulOfChaos/Core``). The
builder makes every map with all its start points and chest positions; this file tells the
plugin, per dungeon: its entrance, floors and boss floors, each normal map's PR id, asset, start
points (as arrival point ids), chest positions (as treasure flags) and chest counts per floor,
and each floor number's chest contents (position i gives entry i).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import soc_content
import soc_flags
import soc_floor
import soc_mends

VISITS_FILE = "visits.json"  # read by plugins/SoulOfChaos/Visits.cs


def map_entry(p: Any) -> dict[str, Any]:
    return {"map": p.spec.map_id, "group": p.spec.group, "asset": p.spec.name}


def alternate(the_plan: Any, record: dict[str, Any], pool: list[int]) -> dict[str, Any]:
    """The pool map a roll replaces and its stand-ins, as PR map ids (0: not built)."""
    import soc_dungeon

    def pr(g: int) -> int:
        p = the_plan.maps.get(g)
        return soc_dungeon.pr_map_id(g) if p is not None and p.spec is not None else 0

    if record["map"] not in pool:
        return {}
    return {
        "alternate_map": pr(record["map"]),
        "alternates": [pr(g) for g in record["replaced_by_one_of"]],
    }


def boss_chests(
    the_plan: Any, dungeon: int, chests: dict[int, list[soc_floor.Chest]]
) -> list[int]:
    """The flags of a dungeon's chests that stand in their maps' own tiles: no roll moves them."""
    return sorted(
        c.flag
        for g, p in the_plan.maps.items()
        if p.dungeon.index == dungeon and p.spec is not None
        for c in chests.get(g, [])
        if c.in_tiles
    )


def visits(
    the_plan: Any,
    dungeons: tuple[Any, ...],
    data: dict[str, Any],
    chests: dict[int, list[soc_floor.Chest]],
    contents: soc_content.Contents,
    stairs_point: int,
    gba_dir: Path,
    encounters: dict[str, Any] | None = None,
    battles: Any = None,
    monsters: dict[int, int] | None = None,
) -> dict[str, Any]:
    """``data`` is games/ff1-gba ``dungeons.json``; ``encounters`` the parties per GBA table and
    tier (``soc_encounters.depth_sets``); ``monsters`` GBA monster id -> PR monster id."""
    enc = json.loads((gba_dir / "encounters.json").read_text(encoding="utf-8"))
    table_of = {m["map"]: m.get("table") for m in enc["maps"]}
    import soc_dungeon

    out = []
    for d in dungeons:
        table = data["dungeons"][d.index]
        seq = the_plan.sequence[d.index]
        entrance = the_plan.maps[seq[0]]
        if entrance.spec is None:
            continue
        maps = {}
        for p in the_plan.maps.values():
            if p.dungeon.index == d.index and p.spec is not None:
                maps[str(p.spec.map_id)] = map_entry(p)

        def entry_of(g: int) -> dict[str, Any]:
            p = the_plan.maps.get(g)
            gba = (
                p.gba
                if p
                else json.loads((gba_dir / "maps" / f"{g:02x}.json").read_text())
            )
            floor = gba["floor"]
            slots = floor.get("chest_slots", [])
            counts = data["groups"][floor["group"]]["chests_by_floor_index"]
            entry: dict[str, Any] = {
                "map": 0,  # not built: the plugin skips the floor it lands on
                "starts": [0] * len(floor["start_points"]),
                "slots": len(slots),
                "chest_flags": [0] * len(slots),
                # the gids under each slot's chest on its animated layers: the plugin shows
                # them where a visit rolls no chest
                "chest_floors": [[] for _ in slots],
                "chest_counts": counts or [],
                "table": battles.depth_of.get(g) if battles else table_of.get(g),
            }
            if p is not None and p.spec is not None:
                by_cell = {(c.x, c.y): c.flag for c in chests.get(g, [])}
                entry.update(
                    map_entry(p),
                    starts=[
                        p.points.index((s["x"], s["y"])) + 1
                        for s in floor["start_points"]
                    ],
                    chest_flags=[by_cell.get((s["x"], s["y"]), 0) for s in slots],
                    chest_floors=[
                        p.chest_floors.get((s["x"], s["y"]), []) for s in slots
                    ],
                )
            return entry

        pool = [entry_of(g) for g in table["normal_maps"]]
        # the maps a roll puts in place of a pool map: looked up, never shuffled themselves
        alternate_entries = [
            entry_of(g)
            for m in table["normal_maps"]
            for g in getattr(the_plan, "alternates", {}).get(m, ())
            if the_plan.maps.get(g) is not None and the_plan.maps[g].spec is not None
        ]
        bosses = {
            str(b["floor"]): soc_dungeon.pr_map_id(b["map"])
            for b in table["boss_floors"]
            if the_plan.maps.get(b["map"]) and the_plan.maps[b["map"]].spec is not None
        }
        floor_contents = []
        for entry in table["chest_contents_by_floor"]:
            row = []
            for c in entry["contents"] or []:
                got = contents.lookup(c)
                row.append(list(got) if got else None)
            floor_contents.append(row)
        out.append(
            {
                "index": d.index,
                "name": d.name,
                "entrance": entrance.spec.map_id,
                "floors": table["floors"],
                "boss_floors": bosses,
                "pool": pool,
                "alternate_entries": alternate_entries,
                "contents": floor_contents,
                # Hellfire's small world (0x95) is replaced by one of 0x95/0xD2/0xD3 at each
                # roll: the draw must happen, built or not, for the later rolls to match
                **alternate(the_plan, data["alternate_map"], table["normal_maps"]),
                "boss_flags": sorted(
                    b.flag
                    for p in the_plan.maps.values()
                    if p.dungeon.index == d.index
                    for b in p.bosses
                ),
                # the chests no visit fills again (the bosses')
                "boss_chest_flags": boss_chests(the_plan, d.index, chests),
                # set by the entrance's script (soc_dungeon), named by its gps_point row (soc_places)
                "visited_flag": soc_flags.VISITED_FLAGS[d.index],
                # chests that run an event: there in one task stage only (the floor under them in
                # the others), shut again on a new visit, silent once open
                "event_chests": [
                    {
                        "map": p.spec.map_id,
                        "chest_flag": flag,
                        "stage": soc_flags.EVENT_CHEST_STAGE[g],
                        "floor": p.chest_floors.get(p.chest_art[0], []),
                    }
                    for g, flag in soc_flags.EVENT_CHEST_FLAGS.items()
                    if (p := the_plan.maps.get(g)) is not None
                    and p.dungeon.index == d.index
                    and p.spec is not None
                    and p.chest_art
                ],
                "maps": maps,
                # the orders in which two floors change maps, a mend of the original's (soc_mends)
                "order_swaps": soc_mends.order_swaps(d.index),
            }
        )
    return {
        "stairs_point": stairs_point,
        "dungeons": out,
        # each chest's second flag: the player has ever opened it (Core/PlaceLogic.cs)
        "chest_opened_flags": [list(pair) for pair in soc_flags.OPENED_FLAGS.items()],
        "encounters": encounters or {},
        "floors_per_tier": enc["floors_per_tier"],
        "title_prefix": soc_dungeon.map_floor_key(0)[:-1],
        # the maps whose battles follow their own cells (the plugin's
        # Battles.cs; ``battles`` is the soc_encounters.Builder)
        "step_rates": {
            str(soc_dungeon.pr_map_id(g)): row
            for g, row in (battles.step_rates.items() if battles else [])
        },
        # which cells can start a battle and how (soc_cells; the plugin's Battles.cs)
        "cells": {
            str(soc_dungeon.pr_map_id(g)): {
                "width": the_plan.maps[g].gba["width"],
                "cells": cells,
                "kinds": kinds,
            }
            for g, (cells, kinds) in (battles.cells.items() if battles else [])
            if g in the_plan.maps
        },
    }
