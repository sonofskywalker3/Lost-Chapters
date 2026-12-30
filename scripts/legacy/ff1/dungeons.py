"""The four Soul of Chaos dungeons: floor pools, boss floors, chest lists, the floor generator.

Everything here was read from the generator routine at 0x64DDC and the stair and chest code at
0x5B460 and 0x5C834.

A dungeon record (12 bytes) holds: number of boss floors, first boss map, number of normal
maps, first normal map, a pointer to the boss floor numbers (1-based, one byte each) and a
pointer to one chest-contents list per floor.

When the party takes the stairs on an entrance map (ids 0x78-0x7B) the generator fills one
8-byte record per floor: map id, start point, a 16-bit mask of the chest positions that hold a
chest, a 16-bit mask of the chests already opened. ``generate_floors`` reproduces it:

* every normal map is used exactly once, in an order drawn by ``shuffle``;
* a boss floor uses the next boss map, start point 0, no chests;
* map 0x95 is replaced by one of three ids;
* the start point is a random one of the map's start points;
* the number of chests is the smaller of the map's chest positions and a per-group, per-floor
  count; which positions get one is drawn by ``shuffle`` again.

Chest ``i`` of a floor (bit ``i`` of the mask, position ``i`` of the map) gives entry ``i`` of
the contents list of that floor *number*, whichever map landed there.

The random number generator is ``state = state * 0x6C078965 + 7`` (32 bits); a call returns the
new state.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from legacy.common.binary import Rom
from legacy.common.errors import FormatError

from . import fields, layout
from .regions import where
from .tables import content_name

Row = dict[str, Any]

RNG_MULTIPLIER = 0x6C078965  # routine 0x696AC
RNG_INCREMENT = 7
RNG_MASK = 0xFFFFFFFF
SHUFFLE_MULTIPLIER = 13  # the generator's ``x = x * 13 + seed``
FLOOR_SHUFFLE_MODULUS = 256
CHEST_SHUFFLE_MODULUS = 16
ALTERNATE_SHIFT = 16  # the alternate map uses the high half of the random number
TILE_PIXELS = 16
MAX_FLOORS = 64  # the save file has room for fewer; this only guards the reads
CONTENT_TYPE_MASK = 0xFF
CONTENT_ID_SHIFT = 8
CONTENT_ID_MASK = 0xFFFF
GIL_MASK = 0x7FFFFFFF
EVENT_ITEM_COUNT = 37  # then two bytes of zeros up to the next table (USA 0x218400)
TRADE_RECORDS = (
    10  # the trade list's records; the ones after these are a different table
)
DUNGEON_LABELS: tuple[str, ...] = ("earthgift", "hellfire", "lifespring", "whisperwind")


def next_random(state: int) -> int:
    """Advance the game's random number generator by one call."""
    return (state * RNG_MULTIPLIER + RNG_INCREMENT) & RNG_MASK


def shuffle(
    seed: int, modulus: int, limit: int, wanted: int | None = None
) -> list[int]:
    """The generator's permutation: zero-based values below ``limit``, in drawing order.

    ``seed`` must be odd and below ``modulus``. The sequence ``x = (x * 13 + seed) % modulus``
    visits every residue once in ``modulus`` steps; values from 1 to ``limit`` are kept.
    """
    values: list[int] = []
    x = 0
    for _ in range(modulus):
        x = (x * SHUFFLE_MULTIPLIER + seed) % modulus
        if 0 < x <= limit:
            values.append(x - 1)
            if wanted is not None and len(values) == wanted:
                break
    return values


def decode_content(rom: Rom, word: int) -> Row:
    """Decode a chest-contents word: an item reference when bit 31 is set, else gil."""
    if not word & layout.CHEST_ITEM_FLAG:
        return {"type": "gil", "amount": word & GIL_MASK}
    kind = fields.id_name(word & CONTENT_TYPE_MASK, fields.CONTENT_TYPES)
    index = word >> CONTENT_ID_SHIFT & CONTENT_ID_MASK
    row: Row = {"type": kind, "id": index}
    if kind in fields.CONTENT_TYPES:
        row["name"] = content_name(rom, kind, index)
    return row


def read_chest_table(rom: Rom) -> list[Row]:
    """The fixed chests' contents, by the chest number a map's chest feature names."""
    return [
        {"chest": n, **decode_content(rom, rom.u32(where(rom).chest_table + 4 * n))}
        for n in range(layout.CHEST_TABLE_COUNT)
    ]


def read_event_items(rom: Rom) -> list[Row]:
    """What the item command gives, takes or checks: a type byte and an id byte per index."""
    rows = []
    for index in range(EVENT_ITEM_COUNT):
        offset = where(rom).event_item_table + 2 * index
        kind = fields.id_name(rom.u8(offset), fields.CONTENT_TYPES)
        row: Row = {"index": index, "type": kind, "id": rom.u8(offset + 1)}
        if kind in fields.CONTENT_TYPES:
            row["name"] = content_name(rom, kind, row["id"])
        rows.append(row)
    return rows


TRIAL_ROW = 3  # entries per row (three kinds, or their three counts)
WORD = 4


def read_dragon_trial(rom: Rom) -> Row:
    """Dark Bahamut's trial on 0xA4: on a fresh entry it rolls a row of kinds and a row of
    counts; dragon NPC n is kind n // 3, fought as that kind's formation; the texts are printf
    templates ("%s: %d" per kind)."""
    from .events import dialogue

    def rows(at: int) -> list[list[int]]:
        return [
            [rom.u32(at + WORD * (TRIAL_ROW * r + k)) for k in range(TRIAL_ROW)]
            for r in range(layout.TRIAL_ROWS)
        ]

    return {
        "kind_rows": rows(where(rom).trial_kind_rows),
        "count_rows": rows(where(rom).trial_count_rows),
        "dragon_formations": [
            rom.u32(where(rom).trial_dragon_formations + WORD * k)
            for k in range(layout.TRIAL_KINDS)
        ],
        "texts": {k: dialogue(rom, t) for k, t in layout.TRIAL_TEXTS.items()},
    }


def read_beaver_task(rom: Rom) -> Row:
    """Whisperwind 0xC8's sage: his two lines (printf: "%2d" for R, then L) and the most a room
    is asked for."""
    from .events import dialogue

    return {
        "texts": {k: dialogue(rom, t) for k, t in layout.BEAVER_TEXTS.items()},
        "most": layout.BEAVER_MOST,
    }


def read_npc_deals(rom: Rom) -> Row:
    """NpcRandInit's tables: the events it shuffles to the event-less NPCs of Feyhome (index 0)
    and 0xB7 (index 1), and the robots' events and slots (index 2, with the trade records)."""
    tables = []
    for index in range(layout.NPC_DEAL_SHUFFLED):
        record = where(rom).npc_deal_table + layout.NPC_DEAL_RECORD_SIZE * index
        first, count = rom.gba_pointer(record), rom.u32(record + 4)
        tables.append([rom.u16(first + 2 * i) for i in range(count)])
    return {
        "shuffled": tables,
        "robot_events": [
            rom.u16(where(rom).robot_events + 2 * i)
            for i in range(layout.ROBOT_EVENT_COUNT)
        ],
        "robot_slots": list(
            rom.bytes_at(where(rom).robot_slots, layout.ROBOT_SLOT_COUNT)
        ),
    }


def read_trade_records(rom: Rom) -> list[Row]:
    """The trading-quest records. The last two bytes are event item indices; the first two
    are kept as found because their meaning has not been worked out."""
    rows = []
    for index in range(TRADE_RECORDS):
        offset = where(rom).trade_table + 4 * index
        rows.append(
            {
                "index": index,
                "unknown_00": rom.u8(offset),
                "unknown_01": rom.u8(offset + 1),
                "event_item_a": rom.u8(offset + 2),
                "event_item_b": rom.u8(offset + 3),
            }
        )
    return rows


def _floor_record(rom: Rom, map_id: int) -> tuple[int, int, int]:
    """(group, start point count, chest position count) of a floor map."""
    base = where(rom).floor_map_table + layout.FLOOR_MAP_RECORD_SIZE * map_id
    return rom.u8(base), rom.u8(base + 1), rom.u16(base + 2)


def chests_per_floor(rom: Rom, group: int, floors: int) -> list[int] | None:
    """The bytes the generator reads as chest counts for a map of ``group``, one per floor.

    None when the group never has chests. The stored lists are 5, 10, 20 or 40 bytes long, but
    some groups have maps in a longer dungeon than their list (group 3 and 4 lists have 10
    entries and maps in the 20- and 40-floor dungeons). The game indexes past the end without
    a check, so the bytes that follow in the ROM are returned here as the game reads them; the
    count is capped by the map's chest positions either way.
    """
    pointer = where(rom).chest_count_table + 4 * group
    if not rom.is_gba_pointer(pointer):
        return None
    return list(rom.bytes_at(rom.gba_pointer(pointer), floors))


def read_dungeon(rom: Rom, index: int) -> Row:
    if not 0 <= index < layout.DUNGEON_COUNT:
        raise FormatError(f"dungeon {index} does not exist")
    base = where(rom).dungeon_table + layout.DUNGEON_RECORD_SIZE * index
    boss_count, first_boss = rom.u8(base), rom.u8(base + 1)
    normal_count, first_normal = rom.u8(base + 2), rom.u8(base + 3)
    floors = boss_count + normal_count
    if not 0 < floors <= MAX_FLOORS:
        raise FormatError(f"dungeon {index} has {floors} floors")
    boss_floors = list(rom.bytes_at(rom.gba_pointer(base + 4), boss_count))
    pool = list(range(first_normal, first_normal + normal_count))
    slots = max(_floor_record(rom, map_id)[2] for map_id in pool)
    lists = rom.gba_pointer(base + 8)
    contents: list[list[Row] | None] = []
    for floor in range(floors):
        if not rom.is_gba_pointer(lists + 4 * floor):
            contents.append(None)
            continue
        first = rom.gba_pointer(lists + 4 * floor)
        contents.append(
            [decode_content(rom, rom.u32(first + 4 * slot)) for slot in range(slots)]
        )
    wipe = where(rom).wipeout_table + layout.WIPEOUT_RECORD_SIZE * index
    return {
        "index": index,
        "label": DUNGEON_LABELS[index],
        "entrance_map": layout.FIRST_EXTRA_MAP + index,
        # a wipe-out revives the party here: one step below the entrance's stairs
        "wipeout": {
            "map": rom.u32(wipe),
            "x": rom.u16(wipe + 8) // TILE_PIXELS,
            "y": rom.u16(wipe + 10) // TILE_PIXELS,
            "facing": fields.id_name(rom.u32(wipe + 12), fields.FACINGS),
        },
        "floors": floors,
        "boss_floors": [
            {"floor": floor, "map": first_boss + order}
            for order, floor in enumerate(boss_floors)
        ],
        "normal_maps": pool,
        "chest_entries_per_floor": slots,
        "chest_contents_by_floor": [
            {"floor": floor + 1, "contents": entry}
            for floor, entry in enumerate(contents)
        ],
    }


def read_alternates(rom: Rom) -> Row:
    return {
        "map": layout.ALTERNATE_MAP,
        "replaced_by_one_of": list(
            rom.bytes_at(where(rom).alternate_table, layout.ALTERNATE_COUNT)
        ),
    }


def read_groups(rom: Rom) -> list[Row]:
    """Chest counts per floor for every map group that has them."""
    longest = max(
        read_dungeon(rom, index)["floors"] for index in range(layout.DUNGEON_COUNT)
    )
    groups = []
    for group in range(layout.GROUP_COUNT):
        counts = chests_per_floor(rom, group, longest)
        groups.append({"group": group, "chests_by_floor_index": counts})
    return groups


def generate_floors(rom: Rom, index: int, random: Callable[[], int]) -> list[Row]:
    """Run the game's floor generator for one visit. ``random`` returns 32-bit numbers."""
    dungeon = read_dungeon(rom, index)
    boss_map = {entry["floor"]: entry["map"] for entry in dungeon["boss_floors"]}
    pool = dungeon["normal_maps"]
    order = shuffle((random() & 0xFF) | 1, FLOOR_SHUFFLE_MODULUS, len(pool))
    alternates = read_alternates(rom)["replaced_by_one_of"]
    floors: list[Row] = []
    used = 0
    for floor_index in range(dungeon["floors"]):
        if floor_index + 1 in boss_map:
            floors.append(
                {"map": boss_map[floor_index + 1], "start_point": 0, "chest_mask": 0}
            )
            continue
        map_id = pool[0] + order[used]
        used += 1
        group, starts, slots = _floor_record(rom, map_id)
        if map_id == layout.ALTERNATE_MAP:
            map_id = alternates[(random() >> ALTERNATE_SHIFT) % len(alternates)]
        start = random() % starts
        mask = 0
        counts = chests_per_floor(rom, group, dungeon["floors"])
        wanted = min(counts[floor_index], slots) if counts else 0
        if wanted:
            seed = (random() & (CHEST_SHUFFLE_MODULUS - 1)) | 1
            for slot in shuffle(seed, CHEST_SHUFFLE_MODULUS, slots, wanted):
                mask |= 1 << slot
        floors.append({"map": map_id, "start_point": start, "chest_mask": mask})
    return floors


def rule_description() -> Row:
    """The constants of the generator, for a later stage that re-implements it."""
    return {
        "random": {
            "next_state": "state * multiplier + increment (mod 2**32)",
            "multiplier": RNG_MULTIPLIER,
            "increment": RNG_INCREMENT,
        },
        "shuffle": {
            "next_value": "x = (x * multiplier + seed) % modulus, starting from x = 0",
            "multiplier": SHUFFLE_MULTIPLIER,
            "keep": "values 1..limit, minus one, in the order met",
        },
        "floor_order": {
            "seed": "(random & 0xFF) | 1",
            "modulus": FLOOR_SHUFFLE_MODULUS,
            "limit": "number of normal maps",
        },
        "alternate_map": "replaced_by_one_of[(random >> 16) % 3]",
        "start_point": "random % number of start points of the map",
        "chests": {
            "count": "min(chest positions of the map, chests_by_floor_index[floor - 1])",
            "seed": "(random & 0xF) | 1",
            "modulus": CHEST_SHUFFLE_MODULUS,
            "limit": "chest positions of the map",
            "contents": "chest position i takes entry i of the floor's contents list",
        },
        "calls_in_order": [
            "floor_order (once)",
            "per normal floor: alternate_map (that map only), start_point, chests (if any)",
        ],
        "floor_counter": "0 on the first floor, +1 per staircase; tier = counter // 10",
    }
