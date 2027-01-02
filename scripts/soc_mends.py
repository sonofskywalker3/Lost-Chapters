"""Bugs of the original that the mod mends in its data (catalogue rows say so one by one).

**The Angel's Ring.** Dawn of Souls orders a dungeon's normal maps with a shuffle that has only 128 outcomes
(ROM routine 0x08064DDC, ``legacy.ff1.dungeons.shuffle``). Whisperwind Cove has 36 normal maps for 36 floors: 1,296
pairs, of which 36 never come up, by arithmetic alone. Two of those are its only map with ten chest positions (0xAE)
on B18 and on B33, so what the two floors keep in chests 7 to 10 cannot be met; the Angel's Ring (chest 10) is
nowhere else in the game.

The mend: in 19 of the 128 orders two floors change maps, so that 0xAE lands on B33 in 16 (one visit in 8: rare, but
met in ordinary play) and on B18 in three (a map lands on a floor in 3.6 of 128 on average). They were chosen among the
orders in which neither map that moves is in its last order on the floor it leaves, mostly from the floors 0xAE lands on
most often (B34 and B8 8 times, B15 and B21 7 times), so that no floor loses it and no other map loses a floor.
``tests/test_soc.py`` holds that for every number ``ORDERS_ON_B33`` can be set to. The other orders are untouched, and
a visit begun before the mend keeps its floors, but for a seed that has the mark by chance (one in 65,536, and then only
in a mended order; plugins/SoulOfChaos/Core/OrderMend.cs).

**Wrong tiles on Hellfire Chasm's small worlds** (``TILE_MENDS``; the first was found by gvdn). Cells drawn with a
tile that does not meet its neighbours: the inside of a mountain range where its top belongs, a marsh or a desert cut
off in a straight line, a shore that is missing. Each is drawn with the tile whose
edges fit its neighbours best, going by how Dawn of Souls joins tiles on its world map, these three maps and 0xC6.
Only the picture changes: the ground, the walls and the encounters are the original's.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from legacy.ff1.dungeons import FLOOR_SHUFFLE_MODULUS, shuffle

WHISPERWIND = 3  # its index in dungeons.json
TEN_CHESTS = 0xAE
UNMET_FLOORS = (18, 33)

# map -> cell -> (the original's tile, the one drawn in its place)
TILE_MENDS: dict[int, dict[tuple[int, int], tuple[int, int]]] = {
    0x95: {
        (62, 24): (247, 87),  # a wood's straight edge
        (27, 20): (164, 180),  # a strip of grass across a marsh
        (16, 32): (244, 196),  # a marsh's straight edge above the mountains
        (17, 32): (245, 196),
        (39, 51): (236, 423),  # a desert's straight edge
        (19, 58): (160, 501),  # mountains with grass behind them where a river is
        (81, 71): (0, 54),  # open sea against the grass: no shore
    },
    0xD2: {
        (71, 10): (146, 68),  # a mountain range cut off flat: its top (gvdn's)
        (45, 35): (424, 408),  # a desert's straight edges
        (44, 36): (424, 423),
        (30, 58): (424, 408),
    },
    0xD3: {
        (84, 8): (180, 164),  # a marsh's straight edge under the shore
        (80, 12): (504, 395),  # mountains cut off flat over a river
        (66, 23): (84, 68),  # a mountain range cut off flat
        (94, 23): (198, 182),  # the end of a marsh
    },
}

# In how many of the 128 orders the ten-chest map lands on B33: the one number to change for the ring to be met
# more or less often (1 to len(TO_B33)). Never fewer than a released build had: a visit begun under that one keeps
# its floors only while its order is still among these. (With more, a visit whose seed has the mark by chance, one in
# 65,536, and one of the orders that are new would change too.)
ORDERS_ON_B33 = 16

# the orders that can give B33 the ten-chest map, in the turn they are taken, each with the floor that has it there:
# after the first three, of those that cost no map its last order on a floor, one from the floor that has it most often
TO_B33: tuple[tuple[int, int], ...] = (
    (67, 15),
    (193, 34),
    (197, 34),
    (33, 8),
    (9, 12),
    (23, 21),
    (29, 26),
    (39, 8),
    (43, 38),
    (93, 34),
    (31, 26),
    (57, 21),
    (61, 31),
    (69, 12),
    (71, 8),
    (87, 28),
    (95, 34),
    (97, 15),
    (169, 38),
    (1, 1),
    (7, 2),
    (19, 6),
    (21, 24),
    (27, 35),
    (45, 9),
    (55, 26),
    (79, 8),
    (89, 28),
    (99, 21),
    (111, 15),
    (123, 12),
    (153, 34),
)
TO_B18: tuple[tuple[int, int], ...] = ((101, 15), (131, 21), (233, 8))


def with_mended_tiles(m: dict[str, Any]) -> dict[str, Any]:
    """A map of the ROM's with ``TILE_MENDS`` drawn in: each of its lists of tiles, and nothing else."""
    mends = TILE_MENDS.get(m["id"])
    if not mends:
        return m
    layers = [layer | {"tiles": list(layer["tiles"])} for layer in m["layers"]]
    out = m | {"tiles": list(m["tiles"]), "layers": layers}
    for (x, y), (theirs, ours) in mends.items():
        i = y * m["width"] + x
        if m["tiles"][i] != theirs:
            raise ValueError(
                f"map {m['id']:02x} ({x},{y}) has tile {m['tiles'][i]}, not {theirs}: not the ROM the mend was made for"
            )
        for tiles in (out["tiles"], *(layer["tiles"] for layer in layers)):
            tiles[i] += (
                ours - theirs
            )  # a layer's tiles are the map's and a fixed step on
    return out


def ten_chest_swaps(on_b33: int) -> dict[int, tuple[int, int]]:
    """The shuffle's seed -> the two floors that change maps in that order."""
    if not 1 <= on_b33 <= len(TO_B33):
        raise ValueError(
            f"B33 can have the ten-chest map in 1 to {len(TO_B33)} orders, not {on_b33}"
        )
    low, high = UNMET_FLOORS
    swaps = {seed: (floor, low) for seed, floor in TO_B18}
    swaps |= {seed: (floor, high) for seed, floor in TO_B33[:on_b33]}
    return dict(sorted(swaps.items()))


# dungeon -> its swaps
ORDER_SWAPS: dict[int, dict[int, tuple[int, int]]] = {
    WHISPERWIND: ten_chest_swaps(ORDERS_ON_B33)
}


def order_swaps(dungeon: int) -> dict[str, list[int]]:
    """``ORDER_SWAPS`` of one dungeon as visits.json has it."""
    return {
        str(seed): list(floors) for seed, floors in ORDER_SWAPS.get(dungeon, {}).items()
    }


def landings(
    pool: list[int], floors: list[int], swaps: dict[int, tuple[int, int]]
) -> Counter[tuple[int, int]]:
    """(map, floor) -> in how many of the 128 orders it lands there; ``floors`` are the normal ones."""
    met: Counter[tuple[int, int]] = Counter()
    for seed in range(1, FLOOR_SHUFFLE_MODULUS, 2):
        order = shuffle(seed, FLOOR_SHUFFLE_MODULUS, len(pool))
        at = {floor: pool[place] for floor, place in zip(floors, order, strict=True)}
        if seed in swaps:
            first, second = swaps[seed]
            at[first], at[second] = at[second], at[first]
        met.update((number, floor) for floor, number in at.items())
    return met


def order_faults(
    dungeon: dict[str, Any],
    built: dict[str, list[int]],
    on_b33: int = ORDERS_ON_B33,
) -> list[str]:
    """What a built dungeon's swaps do wrong: ``dungeon`` is the ROM's (dungeons.json), ``built`` visits.json's.
    ``on_b33``: in how many orders the ten-chest map is meant to land on B33."""
    bosses = {b["floor"] for b in dungeon["boss_floors"]}
    floors = [f for f in range(1, dungeon["floors"] + 1) if f not in bosses]
    pool = dungeon["normal_maps"]
    swaps = {int(seed): (a, b) for seed, (a, b) in built.items()}
    before, after = landings(pool, floors, {}), landings(pool, floors, swaps)
    faults = [
        f"map {m:02x} no longer lands on B{f}" for m, f in before if (m, f) not in after
    ]
    if TEN_CHESTS not in pool:
        return faults + [
            f"order {seed} changes B{a} and B{b}: this dungeon's orders are the ROM's"
            for seed, (a, b) in swaps.items()
        ]
    low, high = UNMET_FLOORS
    meant = {low: len(TO_B18), high: on_b33}
    faults += [
        f"map {TEN_CHESTS:02x} lands on B{f} in {after[TEN_CHESTS, f]} orders, not {want}"
        for f, want in meant.items()
        if after[TEN_CHESTS, f] != want
    ]
    return faults + [
        f"map {TEN_CHESTS:02x} lands on B{f} in 0 orders: the floor's chests 7 to 10 are never met"
        for f in floors
        if f not in meant and not after[TEN_CHESTS, f]
    ]
