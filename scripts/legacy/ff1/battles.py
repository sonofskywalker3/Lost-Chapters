"""Formations and the random-encounter tables of the Soul of Chaos floors.

Formation records (20 bytes) follow dos-notes ``Data Tables``.

Encounters on a floor map are chosen by the routine at 0x5B85C, which was disassembled:

1. ``tier = floor_counter // 10`` where the counter is 0 on the first floor of a dungeon and
   goes up by one per staircase (so floors 1-10 are tier 0, 11-20 tier 1, and so on);
2. six maps have a table of their own (a compare chain at the top of the routine);
3. every other map uses the table of its group (first byte of its floor record), through a
   jump table with one entry per group; groups whose entry does not load a table have no
   random encounters;
4. a table is 4 tiers of 8 formation ids (words). The slot is picked with a roll of 0..63
   looked up in a 64-byte table shared with the rest of the game.

The table addresses live in literal pools inside that routine, so they are read from the code
itself rather than repeated here.
"""

from __future__ import annotations

from typing import Any

from legacy.common.binary import Rom
from legacy.common.errors import FormatError

from . import fields, layout
from .tables import monster_name

Row = dict[str, Any]

FORMATION_GROUPS = 4
THUMB_LOAD_LITERAL = 0b01001  # top five bits of ``ldr rN, [pc, #imm]``
THUMB_OPCODE_SHIFT = 11
THUMB_LITERAL_MASK = 0xFF
# Literal-pool slots of the per-map tables, in the order of the compare chain at 0x5B86E:
# (map id, file offset of the word holding the table address).
MAP_TABLE_LITERALS: tuple[tuple[int, int], ...] = (
    (0x90, 0x5B8A0),
    (0xC8, 0x5B8A8),
    (0x8A, 0x5B8B0),
    (0x8B, 0x5B8B8),
    (0xB0, 0x5B8C0),
    (0xBC, 0x5B8C8),
)
# Literal of the battle command handler 0x5DE9C; 4-byte records.
EVENT_BATTLE_TABLE = 0x216FB8
EVENT_BATTLE_RECORD_SIZE = 4
EVENT_BATTLE_COUNT = 26  # the records after these are zero
# 8 formation bytes per map, for maps below the floor maps.
BASE_ENCOUNTER_TABLE = 0x2177CC
# Pointers to rate rows, indexed by a map's rate index minus 1.
RATE_POINTER_TABLE = 0x216F70
# A rate row is 16 chances out of 1024, one per step since the last battle.
RATE_STEPS = 16
RATE_DENOMINATOR = 1024


def read_formation(rom: Rom, formation_id: int) -> Row:
    if not 0 <= formation_id < layout.FORMATION_COUNT:
        raise FormatError(f"formation 0x{formation_id:X} does not exist")
    base = layout.FORMATION_TABLE + layout.FORMATION_RECORD_SIZE * formation_id
    groups = []
    for index in range(FORMATION_GROUPS):
        offset = base + 4 + 4 * index
        monster, low, high = rom.u8(offset), rom.u8(offset + 1), rom.u8(offset + 2)
        if high:
            groups.append(
                {
                    "monster": monster,
                    "name": monster_name(rom, monster),
                    "min": low,
                    "max": high,
                }
            )
    return {
        "id": formation_id,
        "layout": fields.id_name(rom.u8(base), fields.FORMATION_LAYOUTS),
        "can_run": not rom.u8(base + 1),
        "surprise_chance": rom.u16(base + 2),
        "groups": groups,
    }


def read_encounter_table(rom: Rom, offset: int) -> list[list[int]]:
    """Four tiers of eight formation ids."""
    return [
        [
            rom.u16(offset + 2 * (tier * layout.ENCOUNTER_SLOTS + slot))
            for slot in range(layout.ENCOUNTER_SLOTS)
        ]
        for tier in range(layout.ENCOUNTER_TIERS)
    ]


def read_one_tier_table(rom: Rom, offset: int) -> list[list[int]]:
    """A table without depth tiers: eight formation ids, as one tier."""
    return [[rom.u16(offset + 2 * slot) for slot in range(layout.ENCOUNTER_SLOTS)]]


def _table_address(rom: Rom, word_offset: int) -> int | None:
    """File offset stored in a literal word, if it points into the encounter table region."""
    if not rom.is_gba_pointer(word_offset):
        return None
    target = rom.gba_pointer(word_offset)
    first, end = layout.ENCOUNTER_TABLE_REGION
    return target if first <= target < end else None


def group_tables(rom: Rom) -> dict[int, int | None]:
    """Table offset for each map group, read from the routine's jump table."""
    tables: dict[int, int | None] = {}
    for group in range(layout.GROUP_COUNT):
        target = rom.gba_pointer(layout.ENCOUNTER_ROUTINE_GROUP_JUMPS + 4 * group)
        if not layout.ENCOUNTER_ROUTINE_START <= target <= layout.ENCOUNTER_ROUTINE_END:
            raise FormatError(f"encounter jump for group {group} leaves the routine")
        instruction = rom.u16(target)
        tables[group] = None
        if instruction >> THUMB_OPCODE_SHIFT == THUMB_LOAD_LITERAL:
            literal = ((target + 4) & ~3) + (instruction & THUMB_LITERAL_MASK) * 4
            tables[group] = _table_address(rom, literal)
    return tables


def map_tables(rom: Rom) -> dict[int, int]:
    """Table offset for the maps that the routine singles out."""
    tables = {}
    for map_id, literal in MAP_TABLE_LITERALS:
        table = _table_address(rom, literal)
        if table is None:
            raise FormatError(f"no encounter table address at 0x{literal:X}")
        tables[map_id] = table
    return tables


def slot_odds(rom: Rom) -> list[int]:
    """How many of the 64 rolls select each of the eight slots."""
    rolls = rom.bytes_at(layout.SLOT_ODDS_TABLE, layout.SLOT_ODDS_ROLLS)
    if max(rolls) >= layout.ENCOUNTER_SLOTS:
        raise FormatError("slot table holds a slot number above 7")
    return [rolls.count(slot) for slot in range(layout.ENCOUNTER_SLOTS)]


def read_event_battles(rom: Rom) -> list[Row]:
    """The fights a script can start: formation and battle background per battle number."""
    return [
        {
            "battle": index,
            "formation": rom.u16(EVENT_BATTLE_TABLE + EVENT_BATTLE_RECORD_SIZE * index),
            "battle_background": rom.u8(
                EVENT_BATTLE_TABLE + EVENT_BATTLE_RECORD_SIZE * index + 2
            ),
        }
        for index in range(EVENT_BATTLE_COUNT)
    ]


def read_rate(rom: Rom, rate_index: int) -> list[int] | None:
    """Chances out of 1024 for each of the first 16 steps; index 0 means no encounters."""
    if rate_index == 0:
        return None
    pointer = RATE_POINTER_TABLE + 4 * (rate_index - 1)
    if not rom.is_gba_pointer(pointer):
        raise FormatError(f"encounter rate {rate_index} has no row")
    row = rom.gba_pointer(pointer)
    return [rom.u16(row + 2 * step) for step in range(RATE_STEPS)]


# World-style Soul of Chaos maps roll battles by terrain, as the world map does (code
# 0x0805B678-0x0805B74C): any cell of terrain 2-15 can start one, the step chance coming from the
# terrain's class (one byte per terrain at 0x217020, four bytes apart; class -> a rate row through
# the pointers at 0x216F88), the formations from a table of the map's own: Whisperwind 0xC6's has
# four depth tiers, picked by the floor number / 10 as the dungeons' tables are. Hellfire's small
# worlds 0x95/0xD2/0xD3 use a land table and a sea table of one tier each (0x0805B6CE-0x0805B70A).
TERRAIN_MAP_TABLES = {0xC6: 0x217C94}
WORLD_LAND_TABLE, WORLD_SEA_TABLE = 0x217CD4, 0x217CE4
WORLD_TABLE_MAPS = (0x95, 0xD2, 0xD3)
# Hellfire 0x8E: stepping onto tile 9-14 starts a battle for certain from this table, which is the
# map's own random-battle table
# (0x080568CC-0x08056936)
FORCED_TABLE = 0x217CF4
FORCED_MAP = 0x8E
ONE_TIER_TABLES = (WORLD_LAND_TABLE, WORLD_SEA_TABLE)
TERRAIN_CLASS_TABLE = 0x217020
TERRAIN_CLASS_STRIDE = 4
TERRAIN_RATE_POINTERS = 0x216F88
TERRAIN_FIRST, TERRAIN_LAST = 2, 15


def terrain_classes(rom: Rom) -> dict[int, int]:
    """The rate class of each terrain that can start a battle."""
    return {
        t: rom.u8(TERRAIN_CLASS_TABLE + TERRAIN_CLASS_STRIDE * t)
        for t in range(TERRAIN_FIRST, TERRAIN_LAST + 1)
    }


def terrain_rate(rom: Rom, rate_class: int) -> list[int]:
    """A terrain class's chances out of 1024 for each of the first 16 steps."""
    row = rom.gba_pointer(TERRAIN_RATE_POINTERS + 4 * rate_class)
    return [rom.u16(row + 2 * step) for step in range(RATE_STEPS)]


def read_base_encounters(rom: Rom, map_id: int) -> list[int]:
    """The eight formation ids of a map that is not a generated floor."""
    return list(rom.bytes_at(BASE_ENCOUNTER_TABLE + 8 * map_id, layout.ENCOUNTER_SLOTS))
