"""Turn decoded maps into the neutral JSON layout and PNG renders."""

from __future__ import annotations

from typing import Any

from PIL import Image

from legacy.common.binary import Rom

from . import layout, maps, tilesets
from .regions import where

Row = dict[str, Any]

EMPTY_CELL = -1
MAX_EXIT_RECORDS = 64  # no map has more; bounds the read for the last list in the ROM
BACKDROP = (0, 0, 0, 255)


def exit_list_sizes(rom: Rom) -> dict[int, int]:
    """Number of exit records of every map, from the distance to the next exit list."""
    starts: dict[int, int] = {}
    for map_id in range(layout.MAP_COUNT):
        base = where(rom).map_misc_table + layout.MAP_MISC_RECORD_SIZE * map_id
        if rom.is_gba_pointer(base):
            starts[map_id] = rom.gba_pointer(base)
    ordered = sorted(set(starts.values()))
    sizes = {}
    for map_id, start in starts.items():
        later = [other for other in ordered if other > start]
        gap = (later[0] - start) // maps.EXIT_RECORD_SIZE if later else 1
        sizes[map_id] = min(gap, MAX_EXIT_RECORDS)
    return sizes


def _layers(tileset: tilesets.Tileset, map_type: int, tiles: list[int]) -> list[Row]:
    """Atlas cell numbers for each drawn layer of a map."""

    def cells(offset: int, foreground: bool) -> list[int]:
        out = []
        for tile in tiles:
            tile = (tile + offset) % tilesets.TILE_IDS
            if not foreground:
                out.append(tile)
            elif tileset.has_foreground(tile):
                out.append(tile + tilesets.FOREGROUND_FIRST_CELL)
            else:
                out.append(EMPTY_CELL)
        return out

    if map_type != tilesets.MAP_TYPE_DUNGEON:
        return [
            {"name": "background", "tiles": cells(0, False)},
            {"name": "foreground", "tiles": cells(0, True)},
        ]
    outside = tilesets.DUNGEON_TILE_IDS
    return [
        {"name": "outside_background", "tiles": cells(outside, False)},
        {"name": "outside_foreground", "tiles": cells(outside, True)},
        {"name": "room_background", "tiles": cells(0, False)},
        {"name": "room_foreground", "tiles": cells(0, True)},
    ]


def render_layers(
    atlas: Image.Image, width: int, height: int, layers: list[list[int]]
) -> Image.Image:
    """Draw layers of atlas cell numbers, first layer at the bottom."""
    size = tilesets.MAP_TILE_SIZE
    image = Image.new("RGBA", (width * size, height * size), BACKDROP)
    cache: dict[int, Image.Image] = {}
    for layer in layers:
        for index, cell in enumerate(layer):
            if cell == EMPTY_CELL:
                continue
            tile = cache.get(cell)
            if tile is None:
                tile = cache[cell] = atlas.crop(tilesets.cell_box(cell))
            image.alpha_composite(tile, (index % width * size, index // width * size))
    return image


def build_map(
    rom: Rom, map_id: int, tileset: tilesets.Tileset, exit_records: int
) -> Row:
    """Decode one map into the neutral dictionary (see the ``maps`` module for the legend)."""
    header = maps.read_header(rom, map_id)
    width, height, tiles = maps.read_grid(rom, header.grid_offset)
    words = [tileset.properties[tile % len(tileset.properties)] for tile in tiles]
    features = maps.read_features(rom, map_id)
    # the list's size from the gap to the next list is capped; a feature naming a later record
    # (the world map's doors to the Soul of Chaos dungeons, records 71-73) proves it is there
    records = maps.read_exits(rom, map_id, max(exit_records, maps.exit_count(features)))
    exits = []
    for feature in features:
        if feature.get("kind") == "exit" and feature["exit"] < len(records):
            exits.append(
                {"x": feature["x"], "y": feature["y"], **records[feature["exit"]]}
            )
    misc = where(rom).map_misc_table + layout.MAP_MISC_RECORD_SIZE * map_id
    floor = maps.read_floor_record(rom, map_id)
    row: Row = {
        "id": map_id,
        "name": header.names[0],
        "title": header.names[1],
        "width": width,
        "height": height,
        "tile_size": tilesets.MAP_TILE_SIZE,
        "map_type": header.map_type,
        "tileset": f"tilesets/{header.tileset}.json",
        "tiles": tiles,
        "layers": _layers(tileset, header.map_type, tiles),
        "collision": [word >> tilesets.EDGE_SHIFT for word in words],
        "terrain": [word & tilesets.TERRAIN_MASK for word in words],
        "exits": exits,
        "exit_records": records,
        "chests": [f for f in features if f["type"] == "chest"],
        "npcs": [f for f in features if f["type"] == "npc"],
        "triggers": [f for f in features if f["type"] in ("trigger", "object")],
        "shops": [f for f in features if f["type"] == "shop"],
        "bounds": [f for f in features if f["type"] == "bounds"],
        "doors": maps.read_doors(rom, header),
        "init_event": f"events/map_init_{map_id:02x}.json",
        "encounters": "encounters.json",
        "music": rom.u16(misc + 4),
        "encounter_rate": rom.u16(misc + 6),
        "battle_background": rom.u8(where(rom).battle_background_table + map_id),
    }
    if header.map_type == tilesets.MAP_TYPE_DUNGEON:
        row["room"] = [int(bool(word & tilesets.ROOM_FLAG)) for word in words]
    if floor is not None:
        row["floor"] = floor
    return row


def render_map(row: Row, atlas: Image.Image) -> dict[str, Image.Image]:
    """Full renders of a map: the normal view, and the room view of a dungeon map."""
    by_name = {layer["name"]: layer["tiles"] for layer in row["layers"]}
    width, height = row["width"], row["height"]
    if "background" in by_name:
        order = [by_name["background"], by_name["foreground"]]
        return {"": render_layers(atlas, width, height, order)}
    return {
        "": render_layers(
            atlas,
            width,
            height,
            [by_name["outside_background"], by_name["outside_foreground"]],
        ),
        "_rooms": render_layers(
            atlas,
            width,
            height,
            [by_name["room_background"], by_name["room_foreground"]],
        ),
    }
