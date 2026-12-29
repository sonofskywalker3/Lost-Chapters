"""Monster battle sprites.

The battle loader (0x75074, table address in its literal pool at 0x75208) indexes a table of
three pointers by monster id: tile art, palette, tile arrangement. Each block starts with a
type word (1 art, 2 arrangement, 3 palette) and may be stored raw or as a BIOS LZ77 stream; a
stream starts with the byte 0x10, which no type word does.

* art: type, tile count, then 4bpp tiles;
* palette: type, colour count, then BGR555 colours in rows of 16 (index 0 of a row is clear);
* arrangement: type, cell count, width and height in tiles (one byte each), two unused bytes,
  then one screen entry per cell, left to right and top to bottom (tile in bits 0-9, mirror
  flags in bits 10 and 11, palette row in bits 12-15).

Small monsters are 4x4 tiles, large ones 6x6, the Fiends 14x12 and the guest bosses 14x15.
Monsters that differ only in colour share the art and arrangement blocks.

The shadow on the ground is drawn into the tiles as colour 1 of a palette row, which every monster keeps
for it. FF1 PR, which keeps the shadow in a picture of its own, shows as much: where it did not redraw a monster
(the goblins, Bigeyes, Evil Eye, the minotaurs, weretigers, air elementals and horses) its picture is this
one without colour 1, pixel for pixel. Three drawings use colour 1 for a few pixels of the body as well; FF1 PR
shows those too, and ``BODY_DOTS`` has them.
"""

from __future__ import annotations

from dataclasses import dataclass

from legacy.common import gfx
from legacy.common.binary import Rom
from legacy.common.errors import FormatError
from legacy.common.lz import LZ77_TYPE, lz77_decompress

from . import layout
from .regions import where

BLOCK_ART = 1
BLOCK_ARRANGEMENT = 2
BLOCK_PALETTE = 3
BLOCK_HEADER_BYTES = 8  # type word and count word
# The block header, then width, height and two unused bytes.
ARRANGEMENT_HEADER_BYTES = 12
COLOURS_PER_ROW = 16
TILE_MASK = 0x03FF
MIRROR_X = 0x0400
MIRROR_Y = 0x0800
PALETTE_SHIFT = 12
MAX_TILES_PER_SIDE = 32  # nothing in the game is larger than 14x15
CLEAR, SHADOW = 0, 1  # colours of every palette row
# a drawing's first monster -> pixels (x, y) of colour 1 that are its body
BODY_DOTS: dict[int, frozenset[tuple[int, int]]] = {
    2: frozenset({(11, 4), (8, 5)}),  # the wolves' tail
    17: frozenset(
        {(17, 17), (19, 19), (20, 19), (23, 20), (24, 20), (27, 21)}
    ),  # the sharks' mouth
    33: frozenset({(22, 19)}),  # the scorpions' claw
}


@dataclass(frozen=True)
class SpriteBlocks:
    """File offsets of the three blocks of one monster."""

    art: int
    palette: int
    arrangement: int


def sprite_blocks(rom: Rom, monster_id: int) -> SpriteBlocks:
    base = (
        where(rom).monster_graphics_table
        + layout.MONSTER_GRAPHICS_RECORD_SIZE * monster_id
    )
    return SpriteBlocks(
        rom.gba_pointer(base), rom.gba_pointer(base + 4), rom.gba_pointer(base + 8)
    )


def read_block(rom: Rom, offset: int, expected_type: int) -> tuple[int, bytes]:
    """Return (count, payload) of a block, decompressing it when it is stored as LZ77."""
    if rom.u8(offset) == LZ77_TYPE:
        data, _ = lz77_decompress(rom.data, offset)
        if len(data) < BLOCK_HEADER_BYTES:
            raise FormatError(f"graphics block at 0x{offset:X} is cut short")
        block = Rom(data)
        start = 0
    else:
        block = rom
        start = offset
    if block.u32(start) != expected_type:
        raise FormatError(
            f"block at 0x{offset:X} has type {block.u32(start)}, expected {expected_type}"
        )
    count = block.u32(start + 4)
    return count, block.data[start + BLOCK_HEADER_BYTES :]


def body_dots(rom: Rom, blocks: SpriteBlocks) -> frozenset[tuple[int, int]]:
    """``BODY_DOTS`` of the drawing these blocks show."""
    return next(
        (d for m, d in BODY_DOTS.items() if sprite_blocks(rom, m).art == blocks.art),
        frozenset(),
    )


def render_sprite(
    rom: Rom, blocks: SpriteBlocks, keep: frozenset[tuple[int, int]] | None = None
) -> gfx.Canvas:
    """Draw one monster at native size with a transparent background; with ``keep``, without its
    shadow, but for those pixels."""
    tile_count, art = read_block(rom, blocks.art, BLOCK_ART)
    colour_count, palette_data = read_block(rom, blocks.palette, BLOCK_PALETTE)
    cell_count, arrangement = read_block(rom, blocks.arrangement, BLOCK_ARRANGEMENT)
    if colour_count == 0 or colour_count % COLOURS_PER_ROW:
        raise FormatError(f"palette at 0x{blocks.palette:X} has {colour_count} colours")
    width, height = arrangement[0], arrangement[1]
    if not 0 < width <= MAX_TILES_PER_SIDE or not 0 < height <= MAX_TILES_PER_SIDE:
        raise FormatError(f"sprite at 0x{blocks.arrangement:X} is {width}x{height}")
    if cell_count != width * height:
        raise FormatError(
            f"arrangement at 0x{blocks.arrangement:X}: {cell_count} cells for "
            f"{width}x{height}"
        )
    rows = [
        gfx.read_palette(palette_data, row * COLOURS_PER_ROW * 2, COLOURS_PER_ROW)
        for row in range(colour_count // COLOURS_PER_ROW)
    ]
    cells = Rom(arrangement)
    cell_base = ARRANGEMENT_HEADER_BYTES - BLOCK_HEADER_BYTES
    canvas = gfx.Canvas(width * gfx.TILE_SIZE, height * gfx.TILE_SIZE)
    for index in range(cell_count):
        entry = cells.u16(cell_base + 2 * index)
        tile = entry & TILE_MASK
        row = entry >> PALETTE_SHIFT
        if tile >= tile_count or row >= len(rows):
            raise FormatError(
                f"arrangement at 0x{blocks.arrangement:X} cell {index}: entry 0x{entry:04X} "
                f"is outside {tile_count} tiles / {len(rows)} palette rows"
            )
        pixels = gfx.decode_tile_4bpp(art, tile * gfx.BYTES_PER_4BPP_TILE)
        pixels = gfx.flip_tile(pixels, bool(entry & MIRROR_X), bool(entry & MIRROR_Y))
        left, top = index % width * gfx.TILE_SIZE, index // width * gfx.TILE_SIZE
        if keep is not None:
            pixels = [
                CLEAR
                if colour == SHADOW
                and (left + n % gfx.TILE_SIZE, top + n // gfx.TILE_SIZE) not in keep
                else colour
                for n, colour in enumerate(pixels)
            ]
        canvas.put_tile(
            left,
            top,
            pixels,
            rows[row],
        )
    return canvas
