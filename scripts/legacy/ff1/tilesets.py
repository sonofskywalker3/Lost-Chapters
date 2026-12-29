"""Map tilesets: art, tile arrangement, palettes and per-tile properties.

A tileset record holds nine pointers (dos-notes ``Data Tables``); the first five are read here:

* arrangement (LZ77): a typed block (see ``sprites``) that is a 64x64 grid of screen entries.
  A map tile is 16x16 pixels, two entries by two. Tile ``t`` sits in column ``t % 16`` and row
  ``t // 16``; each grid row holds the background halves of 16 tiles and then, 32 entries to
  the right, their foreground halves. That gives room for 512 map tiles.
* art (LZ77): typed block of 8x8 tiles; the high half of its count word is 1 for 8bpp art.
* palette and outside palette (stored raw): typed blocks of 128 colours.
* properties: one word per map tile (see ``TileProperty``).

How the 512 tiles are used depends on the type of the maps that use the tileset. World-style
maps (type 0) use ids 0-511 directly. Dungeon maps (type 1) store ids 0-255 and are drawn in two
ways: outside a room the game adds 256 to every id and uses the outside palette (pointer 4; rooms
show their roofs), inside a room it uses the id as stored and the main palette (pointer 3). Town
maps (type 2) use ids 0-255 with the main palette. Seen in palette RAM (BizHawk, 2026-12-01):
0x7B and 0xA9 hold pointer 4's colours in the outside view and pointer 3's inside a room; Crescent
Lake 0x2F holds pointer 3's.

The atlas written for a tileset is 32 tiles wide: cells 0-511 are the background halves of
tiles 0-511 and cells 512-1023 their foreground halves.

The door styles (pointer 8) lead to the shut door of each style (``door_pictures``): the game lays it
over the doorway, which the tile itself shows open.

Not read: the tile animation frames (pointer 5), the scrolling and palette cycling data
(pointers 6 and 7). The atlas shows the first animation frame.
"""

from __future__ import annotations

from dataclasses import dataclass

from PIL import Image

from legacy.common import gfx
from legacy.common.binary import Rom
from legacy.common.errors import FormatError

from . import layout
from .regions import where
from .sprites import (
    BLOCK_ARRANGEMENT,
    BLOCK_ART,
    BLOCK_PALETTE,
    COLOURS_PER_ROW,
    MIRROR_X,
    MIRROR_Y,
    PALETTE_SHIFT,
    TILE_MASK,
    read_block,
)

MAP_TILE_SIZE = 16
TILE_IDS = 512
# Ids a dungeon or town map can store; the outside view adds this.
DUNGEON_TILE_IDS = 256
ATLAS_COLUMNS = 32
ATLAS_CELLS = TILE_IDS * 2
FOREGROUND_FIRST_CELL = TILE_IDS
GRID_SIDE = 64  # the arrangement block is 64 entries wide and tall
TILES_PER_GRID_ROW = 16
FOREGROUND_COLUMN = 32  # foreground halves start 32 entries to the right
# Width, height and a word that follows the block header.
ARRANGEMENT_DIMENSION_BYTES = 4
DOOR_STYLES = 0x20  # pointer 8 of the tileset record
TILES_PER_DOOR = 4
DOOR_FRAME_OFFSETS = 12  # of the arrangement: halfword offsets, one a style
DOOR_OBJECT = (1, 0x00F8, 0x41F8)  # one unflipped 16x16 object at (-8, -8)
OBJECT_TILE_MASK = 0x3FF
EIGHT_BPP_FLAG = 0x10000  # high half of the art count word
COUNT_MASK = 0xFFFF
MAP_TYPE_WORLD = 0
MAP_TYPE_DUNGEON = 1
MAP_TYPE_TOWN = 2
# Property word (dos-notes ``Tileset-related structs``): low byte is a terrain id whose meaning
# depends on the map type, bit 8 marks a room tile on dungeon maps, bits 12-15 block an edge.
TERRAIN_MASK = 0x00FF
ROOM_FLAG = 0x0100
EDGE_SHIFT = 12
EDGE_NAMES: tuple[str, ...] = ("right", "left", "bottom", "top")
DUNGEON_ENCOUNTER_TERRAINS = range(0x02, 0x10)  # encounters are rolled on these ids
DUNGEON_DAMAGE_TERRAIN = 0x13


@dataclass(frozen=True)
class Tileset:
    """A decoded tileset: the 64x64 entry grid, 8x8 tiles, two palettes, property words."""

    tileset_id: int
    entries: tuple[int, ...]
    art: bytes
    tile_count: int
    eight_bpp: bool
    palette: tuple[gfx.Rgba, ...]
    outside_palette: tuple[gfx.Rgba, ...]
    properties: tuple[int, ...]

    def cell_entries(self, tile: int, foreground: bool) -> tuple[int, int, int, int]:
        """The four screen entries (top-left, top-right, bottom-left, bottom-right)."""
        column = tile % TILES_PER_GRID_ROW * 2 + (
            FOREGROUND_COLUMN if foreground else 0
        )
        row = tile // TILES_PER_GRID_ROW * 2
        first = row * GRID_SIDE + column
        return (
            self.entries[first],
            self.entries[first + 1],
            self.entries[first + GRID_SIDE],
            self.entries[first + GRID_SIDE + 1],
        )

    def has_foreground(self, tile: int) -> bool:
        return any(self.cell_entries(tile, True))


def _palette(rom: Rom, offset: int) -> tuple[gfx.Rgba, ...]:
    count, data = read_block(rom, offset, BLOCK_PALETTE)
    return tuple(gfx.read_palette(data, 0, count, transparent_index=None))


def read_tileset(rom: Rom, tileset_id: int) -> Tileset:
    if not 0 <= tileset_id < layout.TILESET_COUNT:
        raise FormatError(f"tileset {tileset_id} does not exist")
    base = where(rom).tileset_table + layout.TILESET_RECORD_SIZE * tileset_id
    cell_count, grid = read_block(rom, rom.gba_pointer(base), BLOCK_ARRANGEMENT)
    cell_count &= COUNT_MASK
    if cell_count != GRID_SIDE * GRID_SIDE or grid[0] != GRID_SIDE:
        raise FormatError(f"tileset {tileset_id}: arrangement is not 64x64")
    cells = Rom(grid)
    entries = tuple(
        cells.u16(ARRANGEMENT_DIMENSION_BYTES + 2 * index)
        for index in range(cell_count)
    )
    count_word, art = read_block(rom, rom.gba_pointer(base + 4), BLOCK_ART)
    eight_bpp = bool(count_word & EIGHT_BPP_FLAG)
    property_count = TILE_IDS if eight_bpp else DUNGEON_TILE_IDS
    property_base = rom.gba_pointer(base + 0x10)
    return Tileset(
        tileset_id=tileset_id,
        entries=entries,
        art=art,
        tile_count=count_word & COUNT_MASK,
        eight_bpp=eight_bpp,
        palette=_palette(rom, rom.gba_pointer(base + 8)),
        outside_palette=_palette(rom, rom.gba_pointer(base + 0x0C)),
        properties=tuple(
            rom.u16(property_base + 2 * tile) for tile in range(property_count)
        ),
    )


def door_pictures(rom: Rom, tileset: Tileset, map_type: int) -> Image.Image | None:
    """The shut door of each style, side by side (style s at 16 * s), or None without doors. The
    record: pointers to an arrangement (one object a style), the art (4bpp) and the palette rows the
    object's palette number picks from, and how many rows. Styles 1 and 2 of tileset 57 equal the
    emulator's frames of 0xC1 pixel by pixel (2026-12-21). A dungeon's shut door is seen from outside
    the room, in the outside palette."""
    dungeon = map_type == MAP_TYPE_DUNGEON
    palette = tileset.outside_palette if dungeon else tileset.palette
    base = where(rom).tileset_table + layout.TILESET_RECORD_SIZE * tileset.tileset_id
    if rom.u32(base + DOOR_STYLES) == 0:
        return None
    record = rom.gba_pointer(base + DOOR_STYLES)
    arrangement = rom.gba_pointer(record)
    count_word, art = read_block(rom, rom.gba_pointer(record + 4), BLOCK_ART)
    rows, row_count = rom.gba_pointer(record + 8), rom.u32(record + 12)
    if count_word & EIGHT_BPP_FLAG:
        raise FormatError(f"tileset {tileset.tileset_id}: 8bpp door art")
    styles = rom.u16(arrangement + 4)
    canvas = gfx.Canvas(styles * MAP_TILE_SIZE, MAP_TILE_SIZE)
    clear = (0, 0, 0, gfx.TRANSPARENT)
    for style in range(styles):
        at = arrangement + 2 * rom.u16(arrangement + DOOR_FRAME_OFFSETS + 2 * style)
        shape = tuple(rom.u16(at + 2 * n) for n in range(len(DOOR_OBJECT)))
        look = rom.u16(at + 2 * len(DOOR_OBJECT))
        if shape != DOOR_OBJECT or look >> 12 >= row_count:
            raise FormatError(
                f"tileset {tileset.tileset_id}: door style {style} is not one plain 16x16 object"
            )
        row = rom.u8(rows + (look >> 12)) * COLOURS_PER_ROW
        colours = palette[row : row + COLOURS_PER_ROW]
        for part in range(TILES_PER_DOOR):
            tile = (look & OBJECT_TILE_MASK) + part
            pixels = gfx.decode_tile_4bpp(art, tile * gfx.BYTES_PER_4BPP_TILE)
            canvas.put_tile(
                style * MAP_TILE_SIZE + part % 2 * gfx.TILE_SIZE,
                part // 2 * gfx.TILE_SIZE,
                list(range(len(pixels))),
                [clear if value == 0 else colours[value] for value in pixels],
            )
    return canvas.image


def _draw_entry(
    canvas: gfx.Canvas,
    tileset: Tileset,
    entry: int,
    x: int,
    y: int,
    palette: tuple[gfx.Rgba, ...],
    transparent: bool,
) -> None:
    tile = entry & TILE_MASK
    if tile >= tileset.tile_count:
        return  # entries of unused map tiles can point past the art
    if tileset.eight_bpp:
        pixels = gfx.decode_tile_8bpp(tileset.art, tile * gfx.BYTES_PER_8BPP_TILE)
        colours = [palette[value % len(palette)] for value in pixels]
    else:
        pixels = gfx.decode_tile_4bpp(tileset.art, tile * gfx.BYTES_PER_4BPP_TILE)
        row = (entry >> PALETTE_SHIFT) * COLOURS_PER_ROW
        colours = [palette[(row + value) % len(palette)] for value in pixels]
    if transparent:
        clear = (0, 0, 0, gfx.TRANSPARENT)
        colours = [
            clear if value == 0 else colour for value, colour in zip(pixels, colours)
        ]
    indices = gfx.flip_tile(
        list(range(len(pixels))), bool(entry & MIRROR_X), bool(entry & MIRROR_Y)
    )
    canvas.put_tile(x, y, indices, colours)


def build_atlas(
    tileset: Tileset, map_type: int, clear_backdrop: bool = False
) -> Image.Image:
    """Draw all 1024 cells. Dungeon tilesets get the outside palette on tiles 256-511. With
    ``clear_backdrop`` the background's colour-0 pixels (the GBA's see-through, where the backdrop
    or a layer behind shows: the sky floors' cloud sea, clouds.py) are left see-through too."""
    side = ATLAS_COLUMNS * MAP_TILE_SIZE
    canvas = gfx.Canvas(side, ATLAS_CELLS // ATLAS_COLUMNS * MAP_TILE_SIZE)
    for cell in range(ATLAS_CELLS):
        foreground = cell >= FOREGROUND_FIRST_CELL
        tile = cell % TILE_IDS
        outside = map_type == MAP_TYPE_DUNGEON and tile >= DUNGEON_TILE_IDS
        palette = tileset.outside_palette if outside else tileset.palette
        entries = tileset.cell_entries(tile, foreground)
        x = cell % ATLAS_COLUMNS * MAP_TILE_SIZE
        y = cell // ATLAS_COLUMNS * MAP_TILE_SIZE
        for index, entry in enumerate(entries):
            if foreground and entry == 0:
                continue
            _draw_entry(
                canvas,
                tileset,
                entry,
                x + index % 2 * gfx.TILE_SIZE,
                y + index // 2 * gfx.TILE_SIZE,
                palette,
                transparent=foreground or clear_backdrop,
            )
    return canvas.image


def cell_box(cell: int) -> tuple[int, int, int, int]:
    """Pixel rectangle of an atlas cell."""
    x = cell % ATLAS_COLUMNS * MAP_TILE_SIZE
    y = cell // ATLAS_COLUMNS * MAP_TILE_SIZE
    return (x, y, x + MAP_TILE_SIZE, y + MAP_TILE_SIZE)


def describe_property(word: int, map_type: int) -> dict[str, object]:
    """Decode one property word into named fields."""
    terrain = word & TERRAIN_MASK
    edges = word >> EDGE_SHIFT
    row: dict[str, object] = {
        "terrain": terrain,
        "blocked_edges": [
            name for bit, name in enumerate(EDGE_NAMES) if edges >> bit & 1
        ],
    }
    if map_type == MAP_TYPE_DUNGEON:
        row["room"] = bool(word & ROOM_FLAG)
        row["encounters"] = terrain in DUNGEON_ENCOUNTER_TERRAINS
        row["damage"] = terrain == DUNGEON_DAMAGE_TERRAIN
    known = TERRAIN_MASK | (0xF << EDGE_SHIFT)
    if map_type == MAP_TYPE_DUNGEON:
        known |= ROOM_FLAG
    other = word & ~known
    if other:
        row["unknown_bits"] = other
    return row


def tileset_json(tileset: Tileset, map_type: int) -> dict[str, object]:
    """The description written beside the atlas."""
    described = [
        {"tile": tile, **describe_property(word, map_type)}
        for tile, word in enumerate(tileset.properties)
    ]
    return {
        "id": tileset.tileset_id,
        "image": f"{tileset.tileset_id}.png",
        "tile_size": MAP_TILE_SIZE,
        "columns": ATLAS_COLUMNS,
        "cells": ATLAS_CELLS,
        "background_first_cell": 0,
        "foreground_first_cell": FOREGROUND_FIRST_CELL,
        "map_type": map_type,
        "outside_view_tile_offset": (
            DUNGEON_TILE_IDS if map_type == MAP_TYPE_DUNGEON else 0
        ),
        "bits_per_pixel": 8 if tileset.eight_bpp else 4,
        "added_by_extra_content": tileset.tileset_id >= layout.FIRST_EXTRA_TILESET,
        "tiles": described,
    }
