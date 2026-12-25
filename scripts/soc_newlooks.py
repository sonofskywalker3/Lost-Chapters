"""New tilesets' tiles whose look match drew another thing, set by hand after it.

A tileset only Soul of Chaos uses is drawn in the look-alike tiles of an FF1 PR place
(``soc_newtiles.nearest``). Where that place's atlas keeps the GBA order, the tile's own cell often
holds PR's repaint of the very tile, though no map of FF1 PR's uses it. The tiles below were looked
at one by one beside the ROM's (2026-12-22, FF1 PR 1.2.1.0). The cells half an atlas on, which some
of FF1 PR's own maps repeat a tile from, hold other pictures in these atlases and are never used.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import soc_floor
from PIL import Image
from soc_layout import CEIL, FIRST_GID, GBA_ROW, GROUND, TILE_PX, UPPER, cell_of

log = logging.getLogger("soc_newlooks")

# the layers of a tile that stand over its water
OVER_WATER = frozenset({GROUND, UPPER, CEIL})
WATER = "BottomWater"


@dataclass(frozen=True)
class Looks:
    """How to draw the tiles of one new tileset the look match got wrong."""

    # drawn from the own cell alone, with the upper cell where the original draws a foreground
    own: frozenset[int] = frozenset()
    # the own upper cell over the layers the look match gave below it
    top: frozenset[int] = frozenset()
    # the ground layer emptied: the look-alike has a second shore there
    no_ground: frozenset[int] = frozenset()
    # drawn as another tile of the tileset
    like: Mapping[int, int] = field(default_factory=dict)
    # drawn from one cell of the atlas alone (its number in the tilemap)
    piece: Mapping[int, int] = field(default_factory=dict)
    # the ground layer's piece: a cell of the atlas (its number in the tilemap)
    ground: Mapping[int, int] = field(default_factory=dict)
    # open water of the tileset below the tile's own ground and upper layers, moving as it does
    water: Mapping[int, int] = field(default_factory=dict)
    # the bed of a canal and the shape of the water over it: two cells of the atlas
    bed: Mapping[int, tuple[int, int]] = field(default_factory=dict)


NEW_LOOKS: dict[int, Looks] = {
    # 0xAC in the ruined town's tiles: the paved paths, the stone disc and the ends of the paving (all
    # bare earth or grass before), island tops with the water's edge, two roof corners; the
    # rubble 0x63 as loose stones, the bank 0xF2 as the straight bank 0xFC (a corner before)
    52: Looks(
        own=frozenset(
            {0x56, 0x5D, 0x5E, 0x5F, 0x6E, 0x6F}
            | {0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0xB0, 0xB1, 0xB5, 0xB8}
            | {0xCA, 0xCB, 0xE9, 0xEA}
        ),
        like={0xF2: 0xFC},
        # light stones beside the dark ones 0xA0; the wall without a window (one was in it before)
        piece={0x63: 73, 0x7F: 386},
        # the island tops' shores cut out, two cells on in the atlas, over the open water
        ground={0xCA: 397, 0xCB: 398},
        water={0xCA: 0xF1, 0xCB: 0xF1},
    ),
    # 0xB0, a lake: 0x79 had a second shore below it, a dash in the open water; 0xBE a second tree
    # behind its own; the land's edge 0xBB was plain grass, the flowers 0xC0 a corner of the shore
    54: Looks(
        top=frozenset({0xBE}),
        no_ground=frozenset({0x79}),
        # 0x84: a whole river bed under its island top (ISLAND_TOPS), as 0x85 has
        like={0xBB: 0x75, 0xC0: 0xC1, 0x84: 0x85},
        # a fir at the lake's edge (on grass before)
        water={0x5F: 0xDD},
    ),
    # 0xB6: one cell of paving in the shade
    55: Looks(own=frozenset({0x47})),
    # 0x83 in Cornelia's tiles: the houses' shade on the street and the street's edge (grass before), a
    # roof (a brick wall before), a window, and the street's stones as the original lays them; the
    # quay's edge above each canal (open water before), from the cells Map_20040 draws these tiles with
    59: Looks(
        own=frozenset(
            {0x1E, 0x2C, 0x2F, 0x3A, 0x3B, 0x40, 0x41, 0x50, 0x56, 0x59, 0x5C}
            | {0x66, 0x67, 0x6A, 0x96, 0x9C, 0x9E, 0xA0, 0xB5, 0xBD, 0xC4, 0xCA}
            | {0xCB, 0xD0, 0xD2, 0xD4, 0xD6, 0xEF, 0xFF}
        ),
        bed={0xB0: (843, 691), 0xB1: (839, 691), 0xB3: (842, 721)},
    ),
}


def apply(
    table: soc_floor.TileTable,
    tileset_id: int,
    columns: int,
    foreground: Callable[[int], bool],
) -> list[int]:
    """``NEW_LOOKS`` for one new tileset, on the table its look match gave; the collision stays the
    look match's. Returns the tiles changed."""
    looks = NEW_LOOKS.get(tileset_id)
    if looks is None:
        return []
    names = table.schema.tiles
    n = len(names)
    before = dict(table.stacks)

    def put(tile: int, layers: Mapping[str, int]) -> None:
        old = table.stacks[tile]
        tiles = [layers.get(name, old[k]) for k, name in enumerate(names)]
        table.stacks[tile] = (*tiles, *old[n:])

    for tile in sorted(looks.own & set(before)):
        cell = cell_of(tile, columns) + FIRST_GID
        layers = {name: FIRST_GID for name in names}
        layers[names[0]] = cell
        if foreground(tile):
            layers[UPPER] = cell + GBA_ROW
        put(tile, layers)
    for tile, gid in looks.piece.items():
        if tile in before:
            put(tile, {**dict.fromkeys(names, FIRST_GID), names[0]: gid})
    for tile in sorted(looks.top & set(before)):
        cell = cell_of(tile, columns) + FIRST_GID
        put(tile, {UPPER: cell + GBA_ROW, CEIL: FIRST_GID})
    for tile in sorted(looks.no_ground & set(before)):
        put(tile, {GROUND: 0})
    for tile, other in looks.like.items():
        if tile in before and other in table.stacks:
            put(tile, dict(zip(names, table.stacks[other][:n])))
    for tile, gid in looks.ground.items():
        if tile in before:
            put(tile, {GROUND: gid})
    for tile, other in looks.water.items():
        if tile in before and other in table.stacks:
            open_water = dict(zip(names, table.stacks[other][:n]))
            put(tile, {k: v for k, v in open_water.items() if k not in OVER_WATER})
    for tile, (bed, water) in looks.bed.items():
        if tile in before:
            put(tile, {names[0]: bed, WATER: water})
    return sorted(t for t in before if table.stacks[t] != before[t])


# The flat tops of 0xB0's islands: no atlas of FF1 PR's has grass with open water above it, only the
# rounded corner (the look match drew that one on every cell, a row of saw teeth). GBA map -> the
# tiles; each is FF1 PR's own grass cut along the original tile's shore.
ISLAND_TOPS: dict[int, frozenset[int]] = {0xB0: frozenset({0x84, 0x85, 0x86})}


def is_land(rgba: tuple[int, int, int, int]) -> bool:
    """A pixel of the original's grass: not the water's blues, nor its grey-white glints."""
    r, g, b, _ = rgba
    return g >= b and g > r


def cut_top(grass: Image.Image, original: Image.Image) -> Image.Image:
    """``grass`` below the shore of the ``original`` tile: in each column from the first pixel of
    land down; the rest see-through, for the water layer below."""
    out = Image.new("RGBA", (TILE_PX, TILE_PX), (0, 0, 0, 0))
    for x in range(TILE_PX):
        top = next(
            (y for y in range(TILE_PX) if is_land(original.getpixel((x, y)))), TILE_PX
        )
        if top < TILE_PX:
            strip = (x, top, x + 1, TILE_PX)
            out.paste(grass.crop(strip), strip[:2])
    return out


def island_tops(
    tiles: list[int],
    wanted: frozenset[int],
    ground: dict[str, Any],
    original: Callable[[int], Image.Image],
    grass: Image.Image,
    first_gid: int,
) -> Image.Image:
    """Puts the island tops on the ``ground`` layer, numbered from ``first_gid`` in the returned
    one-row sheet; ``tiles`` are the floor's GBA tiles."""
    order = sorted(wanted)
    sheet = Image.new("RGBA", (TILE_PX * len(order), TILE_PX), (0, 0, 0, 0))
    for k, tile in enumerate(order):
        sheet.paste(cut_top(grass, original(tile)), (k * TILE_PX, 0))
    ground["data"] = [
        first_gid + order.index(t) if t in wanted else g
        for t, g in zip(tiles, ground["data"], strict=True)
    ]
    return sheet
