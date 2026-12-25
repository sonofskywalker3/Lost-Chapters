"""What a Soul of Chaos map's cells do when the party steps on them, as on Dawn of Souls.

- **Damage floors**: terrain 0x13 on tilesets 13 and 22 (Hellfire's and Whisperwind's lava and ice), and every
  cell but the bricks on Hellfire's heat floor 0x90,
  takes 1 HP from each member a step and never kills (seen on Dawn of Souls (USA) in BizHawk,
  2026-11-30: three lava steps on 0xB1 left 1 HP at 1 and took 2 HP to 1). FF1 PR has the same thing
  in its own maps (Mount Gulg): a ``damage`` layer (group ``DamageGroup``, tile layer
  ``UpperDamage``) whose value is a ``tile_damage.csv`` row; row 1 is 1 HP with the damage sound.
  The same terrain id on tileset 46 (Whisperwind 0x7B) is canoe water and does nothing.
- **Which steps can start a battle** (ROM 0x0805B76C): on a dungeon-style map only cells whose terrain
  is 2-15, at the map's own step rate; on a world-style map (0x95, 0xC6, 0xD2, 0xD3; ROM
  0x0805B678) cells of terrain 2-15, each at its terrain class's rate (0x217020 -> 0x216F88), from the
  map's land table (0x95, 0xD2, 0xD3) or its depth table (0xC6).
- **Forced battles**: on Hellfire 0x8E stepping onto tile 9-14 starts a battle for certain, from the
  map's own table (0x217CF4; ROM 0x080568CC). No other step there starts one: the step handler skips
  the encounter roll on that map (ROM 0x08056AE8-0x08056B04).
- **Canoe floors**: on Whisperwind's entrance 0x7B (terrain 0x13), on 0xAE (tile ids 0x01,
  0x12, 0x13) and everywhere on Lifespring's 0xA1 the party is drawn in the canoe (ROM: map set-up 0x0805A0A0,
  steps 0x080568CC, in-canoe steps 0x08057B0C-0x08057BC8). No canoe-owned test, no song, the floor's own edges:
  the canoe there opens and closes no cell. ``canoe_entry`` gives the plugin (``CanoeFloors.cs``) one
  character a cell.

The plugin (``Battles.cs``) reads ``cells`` from visits.json: per PR map, its width, one character a
cell (``.`` cannot start a battle; ``a``, ``b``... a kind) and the kinds (rate row, table, forced).
"""

from __future__ import annotations

from typing import Any

DAMAGE_TERRAIN = 0x13
DAMAGE_TILESETS = frozenset({13, 22})
TILE_DAMAGE_ID = 1  # tile_damage.csv: 1 HP, field sound 5 (FF1 PR 1.2.1.0)
DAMAGE_GROUP, DAMAGE_LAYER = "DamageGroup", "UpperDamage"
# Hellfire's Scalding Bats floor 0x90: Dawn of Souls takes 1 HP from each member every 90 frames while the
# party is off the brick tile 0xBB, never below 1 (ROM 0x08055930-0x080559D2); built as FF1 PR's damage
# layer, 1 HP a step, on every cell but the bricks
HEAT_MAPS = {0x90: 0xBB}  # GBA map -> the tile that does not hurt
OUTSIDE_TILE = 0
BATTLE_TERRAIN = range(2, 16)  # terrain 2-15 can start a battle
NO_BATTLE = "."
KIND_LETTERS = "abcdefghijklmnopqrstuvwxyz"
WORLD_MAP_TYPE = 0
# Hellfire's small worlds' sea: Dawn of Souls meets the sea table there while sailing
SEA_TERRAIN = 15
FORCED_MAPS = {
    0x8E: range(9, 15)
}  # Hellfire Trespassers: tile ids (the map's own table)


# GBA map -> (field, values) whose cells are canoe cells; None: every cell (0xA1)
CANOE_FLOORS: dict[int, tuple[str, frozenset[int]] | None] = {
    0x7B: (
        "terrain",
        frozenset({0x13}),
    ),  # 0x0805A0F4, 0x080568EE: the tile's terrain byte
    0xAE: (
        "tiles",
        frozenset({0x01, 0x12, 0x13}),
    ),  # 0x0805A14C-0x0805A15A: the tile id
    0xA1: None,  # 0x0805A104-0x0805A11C: no tile test
}
CANOE_CELL = "c"
NOT_CANOE = "."


def canoe_cells(gba: dict[str, Any]) -> str | None:
    """One character a cell (``c`` canoe, ``.`` on foot), row by row, or None off the canoe floors."""
    if gba.get("id") not in CANOE_FLOORS:
        return None
    rule = CANOE_FLOORS[gba["id"]]
    size = gba["width"] * gba["height"]
    if rule is None:
        return CANOE_CELL * size
    field, values = rule
    cells = gba[field]
    if len(cells) != size:
        raise ValueError(
            f"map {gba['id']:02x}: {field} has {len(cells)} cells, not {size}"
        )
    return "".join(CANOE_CELL if v in values else NOT_CANOE for v in cells)


def canoe_entry(gba: dict[str, Any]) -> dict[str, Any] | None:
    """The map's ``canoe_floors`` entry for visits.json, or None."""
    cells = canoe_cells(gba)
    if cells is None:
        return None
    return {"width": gba["width"], "cells": cells}


def tileset_number(gba: dict[str, Any]) -> int | None:
    name = str(gba.get("tileset", "")).rsplit("/", 1)[-1].removesuffix(".json")
    return int(name) if name.isdigit() else None


def damage_cells(gba: dict[str, Any]) -> list[int]:
    """1 on each cell that takes HP, 0 elsewhere (row-major), or [] if the map has none."""
    safe_tile = HEAT_MAPS.get(gba.get("id", -1))
    if safe_tile is not None:
        cells = [
            0 if t in (safe_tile, OUTSIDE_TILE) else 1 for t in gba.get("tiles", [])
        ]
        return cells if any(cells) else []
    if tileset_number(gba) not in DAMAGE_TILESETS:
        return []
    cells = [1 if t == DAMAGE_TERRAIN else 0 for t in gba.get("terrain", [])]
    return cells if any(cells) else []


def damage_layer(gba: dict[str, Any]) -> dict[str, Any] | None:
    """The map's ``damage`` asset in FF1 PR's own shape (as Mount Gulg's), or None."""
    cells = damage_cells(gba)
    if not cells:
        return None
    w, h = gba["width"], gba["height"]
    return {
        "id": 1,
        "name": DAMAGE_GROUP,
        "type": "group",
        "opacity": 1,
        "visible": False,
        "x": 0,
        "y": 0,
        "layers": [
            {
                "id": 2,
                "name": DAMAGE_LAYER,
                "type": "tilelayer",
                "opacity": 1,
                "visible": True,
                "x": 0,
                "y": 0,
                "width": w,
                "height": h,
                "data": [TILE_DAMAGE_ID if c else 0 for c in cells],
            }
        ],
    }


def battle_kinds(
    gba: dict[str, Any],
    map_rate: list[int] | None,
    terrain_classes: dict[str, int],
    terrain_rates: dict[str, list[int]],
    land_table: str | dict[int, str] | None,
    sea_table: str | None = None,
    corridor_table: str | None = None,
) -> tuple[str, list[dict[str, Any]]] | None:
    """The map's cells as kinds (see the module docstring), or None when every cell is alike (the
    plugin then rolls every step at the map's rate). ``land_table``: a world-style map's own table
    key (``table@background``), or one per terrain id (its background by terrain), None to keep the
    map's depth table. ``sea_table``: a world-style map's table for its sea cells (terrain 15),
    which the party sails (Dawn of Souls meets the sea table there), None for the land's.
    ``corridor_table``: a dungeon's table outside its rooms (0xAE's own background there)."""
    terrain = gba.get("terrain", [])
    tiles = gba.get("tiles", [])
    room = gba.get("room", [])
    kinds: list[dict[str, Any]] = []
    index: dict[tuple, int] = {}

    def kind(rate: list[int], table: str | None, forced: bool) -> str:
        key = (tuple(rate), table, forced)
        if key not in index:
            index[key] = len(kinds)
            kinds.append({"rate": rate, "table": table, "forced": forced})
        return KIND_LETTERS[index[key]]

    forced = FORCED_MAPS.get(gba["id"])
    world = gba.get("map_type") == WORLD_MAP_TYPE
    out = []
    for i, t in enumerate(terrain):
        if forced is not None and i < len(tiles) and tiles[i] in forced:
            out.append(kind(map_rate or [], None, True))
        elif forced is not None or t not in BATTLE_TERRAIN:
            out.append(NO_BATTLE)
        elif world:
            c = terrain_classes.get(str(t))
            rate = terrain_rates.get(str(c)) if c is not None else None
            table = land_table.get(t) if isinstance(land_table, dict) else land_table
            if t == SEA_TERRAIN and sea_table:
                table = sea_table
            out.append(kind(rate, table, False) if rate else NO_BATTLE)
        elif map_rate:
            outside = corridor_table is not None and not room[i]
            out.append(kind(map_rate, corridor_table if outside else None, False))
        else:
            out.append(NO_BATTLE)
    if len(kinds) == 1 and NO_BATTLE not in out and not kinds[0]["forced"]:
        return None
    return "".join(out), kinds
