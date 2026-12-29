"""Maps: tile grid, features (exits, triggers, NPCs, chests, shops), doors and floor records.

Layouts are those described in dos-notes (``Map Data``, ``Map Exits Data``, ``Door Data``) and
were confirmed by rendering the maps and by the stair and chest routines (0x5B460, 0x5C834).

* map record (32 bytes): pointer to the LZ77 grid, tileset id, map type, three name pointers,
  door list pointer, door count (Europe's are written by its code: ``eu_maps``);
* grid: 8-byte header with the width at +4 and the height at +6, then one word per tile;
* feature list: records that start with a type word, ended by 0xFFFF (see ``_FEATURE_SIZES``);
* exit list: 20-byte records, picked by the trigger number of a tile feature;
* floor record (12 bytes, Soul of Chaos floors only): group, number of start points, number of
  chest positions, pointer to the start points (12 bytes each), pointer to the chest positions
  (4 bytes each).

Collision legend (``collision`` in the JSON, one value per tile): bit 0 the right edge cannot be
crossed, bit 1 the left edge, bit 2 the bottom edge, bit 3 the top edge; 15 is a solid tile.
``terrain`` is the low byte of the same property word (dungeon maps: 2-15 roll random
encounters, 19 is a damage floor) and ``room`` marks tiles that belong to a room.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from legacy.common.binary import Rom, gba_offset
from legacy.common.errors import FormatError
from legacy.common.lz import lz77_decompress

from . import eu_maps, fields, layout, tilesets
from .regions import where
from .text import block_string, string_at_pointer

Row = dict[str, Any]

GRID_HEADER_BYTES = 8
FEATURE_END = 0xFFFF
FEATURE_BOUNDS = 0
FEATURE_TILE = 1
FEATURE_NPC = 2
FEATURE_CHEST = 3
FEATURE_OBJECT = 4
FEATURE_SHOP = 5
_FEATURE_SIZES = {
    FEATURE_BOUNDS: 10,
    FEATURE_TILE: 8,
    FEATURE_NPC: 16,
    FEATURE_CHEST: 8,
    FEATURE_OBJECT: 8,
    FEATURE_SHOP: 8,
}
MAX_FEATURES = 256  # the game keeps at most 64; this only stops a runaway read
EXIT_RECORD_SIZE = 20
START_RECORD_SIZE = 12
CHEST_SLOT_SIZE = 4
DOOR_RECORD_SIZE = 4
SAME_FLOOR = 0x7FFF  # floor change value of a warp within the floor
PIXELS_PER_TILE = tilesets.MAP_TILE_SIZE
# Trigger numbers of a tile feature (dos-notes ``Map Data``; 0xF9E confirmed at 0x5B460).
TRIGGER_BLOCK = 0
TRIGGER_LAST_EXIT = 0xF9D
TRIGGER_NEXT_FLOOR = 0xF9E
TRIGGER_FIRST_BATTLE = 0x1194
TRIGGER_FIRST_EVENT = 0x1388
TRIGGER_FIRST_SPECIAL_EVENT = 0xFA0
TRIGGER_LAST_SPECIAL_EVENT = 0xFAE


@dataclass(frozen=True)
class MapHeader:
    map_id: int
    grid_offset: int
    tileset: int
    map_type: int
    names: tuple[str, str, str]
    door_offset: int | None
    door_count: int


def read_header(rom: Rom, map_id: int) -> MapHeader:
    if not 0 <= map_id < layout.MAP_COUNT:
        raise FormatError(f"map 0x{map_id:X} does not exist")
    at = where(rom)
    if at.map_record_routine is not None:
        return _written_header(rom, map_id, at.map_record_routine)
    base = at.map_table + layout.MAP_RECORD_SIZE * map_id
    return MapHeader(
        map_id=map_id,
        grid_offset=rom.gba_pointer(base),
        tileset=rom.u32(base + 4),
        map_type=rom.u32(base + 8),
        names=(
            string_at_pointer(rom, base + 12),
            string_at_pointer(rom, base + 16),
            string_at_pointer(rom, base + 20),
        ),
        door_offset=rom.gba_pointer(base + 24)
        if rom.is_gba_pointer(base + 24)
        else None,
        door_count=rom.u32(base + 28),
    )


def _written_header(rom: Rom, map_id: int, routine: tuple[int, int]) -> MapHeader:
    """The same from a record the release's own code writes (eu_maps): two names, each in every language."""
    row = Rom(eu_maps.map_records(rom, routine, layout.MAP_COUNT)[map_id])
    name, title = (block_string(rom, row.u32(at)) for at in (12, 16))
    doors = row.u32(20)
    return MapHeader(
        map_id=map_id,
        grid_offset=gba_offset(row.u32(0)),
        tileset=row.u32(4),
        map_type=row.u32(8),
        names=(name, title, title),
        door_offset=gba_offset(doors) if doors else None,
        door_count=row.u32(24),
    )


def read_grid(rom: Rom, offset: int) -> tuple[int, int, list[int]]:
    """Decompress a tile grid. Returns (width, height, tile ids row by row)."""
    data, _ = lz77_decompress(rom.data, offset)
    grid = Rom(data)
    width, height = grid.u16(4), grid.u16(6)
    if width == 0 or height == 0:
        raise FormatError(f"map grid at 0x{offset:X} is {width}x{height}")
    tiles = [grid.u16(GRID_HEADER_BYTES + 2 * index) for index in range(width * height)]
    return width, height, tiles


def trigger_kind(number: int) -> Row:
    """Classify the trigger number of a tile or object feature."""
    if number == TRIGGER_BLOCK:
        return {"kind": "block"}
    if number <= TRIGGER_LAST_EXIT:
        return {"kind": "exit", "exit": number - 1}
    if number == TRIGGER_NEXT_FLOOR:
        return {"kind": "next_floor"}
    if TRIGGER_FIRST_SPECIAL_EVENT <= number <= TRIGGER_LAST_SPECIAL_EVENT:
        return {"kind": "event", "event": number}
    if TRIGGER_FIRST_BATTLE <= number < TRIGGER_FIRST_EVENT:
        return {"kind": "battle", "formation": number - TRIGGER_FIRST_BATTLE}
    if number >= TRIGGER_FIRST_EVENT:
        return {"kind": "event", "event": number}
    return {"kind": "unknown", "value": number}


def read_features(rom: Rom, map_id: int) -> list[Row]:
    """Decode a map's feature list in stored order (scripts refer to features by position)."""
    offset = rom.gba_pointer(where(rom).map_feature_table + 4 * map_id)
    features: list[Row] = []
    while (kind := rom.u16(offset)) != FEATURE_END:
        if kind not in _FEATURE_SIZES or len(features) >= MAX_FEATURES:
            raise FormatError(
                f"map 0x{map_id:X}: bad feature type {kind} at 0x{offset:X}"
            )
        a, b, c = rom.u16(offset + 2), rom.u16(offset + 4), rom.u16(offset + 6)
        row: Row = {"index": len(features)}
        if kind == FEATURE_BOUNDS:
            row.update(
                type="bounds", left=a, top=b, right=c, bottom=rom.u16(offset + 8)
            )
        elif kind == FEATURE_TILE:
            row.update(type="trigger", x=b, y=c, number=a, **trigger_kind(a))
        elif kind == FEATURE_OBJECT:
            row.update(type="object", x=b, y=c, number=a, **trigger_kind(a))
        elif kind == FEATURE_NPC:
            row.update(
                type="npc",
                x=b,
                y=c,
                event=a,
                sprite=rom.u16(offset + 8),
                speed=rom.u16(offset + 10),
                facing=rom.u16(offset + 12),
                in_room=bool(rom.u16(offset + 14)),
            )
        elif kind == FEATURE_CHEST:
            row.update(type="chest", x=b, y=c, chest=a)
        else:
            row.update(type="shop", x=b, y=c, shop=a)
        features.append(row)
        offset += _FEATURE_SIZES[kind]
    return features


def read_exit(rom: Rom, offset: int) -> Row:
    """Decode one 20-byte exit record. Arrival coordinates are stored in pixels."""
    change = rom.s16(offset + 16)
    return {
        "to_map": rom.u32(offset),
        "to_outside": bool(rom.u32(offset + 4)),
        "to_x": rom.u16(offset + 8) // PIXELS_PER_TILE,
        "to_y": rom.u16(offset + 10) // PIXELS_PER_TILE,
        "to_x_pixels": rom.u16(offset + 8),
        "to_y_pixels": rom.u16(offset + 10),
        "facing": fields.id_name(rom.u32(offset + 12), fields.FACINGS),
        "floor_change": None if change == SAME_FLOOR else change,
    }


def read_exits(rom: Rom, map_id: int, count: int) -> list[Row]:
    base = where(rom).map_misc_table + layout.MAP_MISC_RECORD_SIZE * map_id
    if count == 0 or not rom.is_gba_pointer(base):
        return []
    first = rom.gba_pointer(base)
    return [read_exit(rom, first + EXIT_RECORD_SIZE * index) for index in range(count)]


def read_floor_record(rom: Rom, map_id: int) -> Row | None:
    """Group, start points and chest positions of a Soul of Chaos floor map."""
    if map_id < layout.FIRST_FLOOR_MAP:
        return None
    base = where(rom).floor_map_table + layout.FLOOR_MAP_RECORD_SIZE * map_id
    start_count, slot_count = rom.u8(base + 1), rom.u16(base + 2)
    starts = []
    if start_count:
        first = rom.gba_pointer(base + 4)
        for index in range(start_count):
            offset = first + START_RECORD_SIZE * index
            starts.append(
                {
                    "outside": bool(rom.u32(offset)),
                    "x": rom.u16(offset + 4) // PIXELS_PER_TILE,
                    "y": rom.u16(offset + 6) // PIXELS_PER_TILE,
                    "x_pixels": rom.u16(offset + 4),
                    "y_pixels": rom.u16(offset + 6),
                    "facing": fields.id_name(rom.u32(offset + 8), fields.FACINGS),
                }
            )
    slots = []
    if slot_count:
        first = rom.gba_pointer(base + 8)
        for index in range(slot_count):
            offset = first + CHEST_SLOT_SIZE * index
            slots.append(
                {
                    "slot": index,
                    "x": rom.u8(offset),
                    "y": rom.u8(offset + 1),
                    "in_room": bool(rom.u16(offset + 2)),
                }
            )
    return {"group": rom.u8(base), "start_points": starts, "chest_slots": slots}


def read_doors(rom: Rom, header: MapHeader) -> list[Row]:
    if header.door_offset is None:
        return []
    return [
        {
            "x": rom.u8(header.door_offset + DOOR_RECORD_SIZE * index),
            "y": rom.u8(header.door_offset + DOOR_RECORD_SIZE * index + 1),
            "style": rom.u8(header.door_offset + DOOR_RECORD_SIZE * index + 2),
        }
        for index in range(header.door_count)
    ]


def exit_count(features: list[Row]) -> int:
    """Exit records a map has: one more than the highest exit its features refer to."""
    used = [feature["exit"] for feature in features if feature.get("kind") == "exit"]
    return max(used) + 1 if used else 0
