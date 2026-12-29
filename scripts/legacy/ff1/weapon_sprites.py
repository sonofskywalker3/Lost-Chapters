"""The weapons' pictures in battle: what a party member swings, and which hit a blow shows.

A table of three pointers by weapon id (``where(rom).weapon_graphics_table``): tile art, palette, object
list. Art and palette are blocks of the monsters' kind (``sprites.read_block``). The object list is
u16 words: a type word (4), the number of pictures (5), then for each picture the word its objects
start at; there a count and, for each object, the GBA's own three object words (y and shape, x with
mirror flags and size, tile). Pictures 0 to 3 are the weapon drawn back, raised, swung and struck
(the last three with the swing's trail); picture 4 is picture 0 mirrored.

Weapons that differ only in colour share the art block, so ``art`` tells a weapon's shape. The hit a
blow shows on the enemy (its shape, colours and sound) is one number a weapon (``where(rom).weapon_hit_table``).
Read in Dawn of Souls (USA); FF1 PR's own weapon pictures are these, pixel for pixel (seen 2026-12-24).
"""

from __future__ import annotations

from dataclasses import dataclass

from PIL import Image

from legacy.common import gfx
from legacy.common.binary import Rom
from legacy.common.errors import FormatError

from . import layout, sprites
from .regions import where

OBJECTS_TYPE = 4
PICTURES = 4  # the fifth is the first, mirrored
LIST_HEAD_WORDS = 6
MIRROR_X, MIRROR_Y = 0x1000, 0x2000
TILE_MASK = 0x03FF
# object size in tiles by [shape][size], as the GBA has them
OBJECT_TILES = (
    ((1, 1), (2, 2), (4, 4), (8, 8)),
    ((2, 1), (4, 1), (4, 2), (8, 4)),
    ((1, 2), (1, 4), (2, 4), (4, 8)),
)
Pixels = dict[tuple[int, int], gfx.Rgba]


@dataclass(frozen=True)
class WeaponLook:
    art: int  # the art block's offset: the same for weapons that differ only in colour
    palette: int
    objects: int
    hit: int


def read_look(rom: Rom, weapon_id: int) -> WeaponLook:
    base = (
        where(rom).weapon_graphics_table
        + layout.WEAPON_GRAPHICS_RECORD_SIZE * weapon_id
    )
    return WeaponLook(
        rom.gba_pointer(base),
        rom.gba_pointer(base + 4),
        rom.gba_pointer(base + 8),
        rom.u8(where(rom).weapon_hit_table + weapon_id),
    )


def _signed(value: int, bits: int) -> int:
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >> (bits - 1) else value


def _picture(
    rom: Rom, objects: int, start: int, art: bytes, colours: list[gfx.Rgba]
) -> Pixels:
    """One picture's visible pixels, by their place in the object list's own coordinates."""
    out: Pixels = {}
    at = objects + 2 * start
    for n in range(rom.u16(at)):
        y_word, x_word, tile_word = (rom.u16(at + 2 + 6 * n + 2 * k) for k in range(3))
        shape = y_word >> 14
        if shape >= len(OBJECT_TILES):
            raise FormatError(f"object list at 0x{objects:X}: shape {shape}")
        width, height = OBJECT_TILES[shape][x_word >> 14]
        x0, y0 = _signed(x_word, 9), _signed(y_word, 8)
        for t in range(width * height):
            offset = ((tile_word & TILE_MASK) + t) * gfx.BYTES_PER_4BPP_TILE
            for i, colour in enumerate(gfx.decode_tile_4bpp(art, offset)):
                x = t % width * gfx.TILE_SIZE + i % gfx.TILE_SIZE
                y = t // width * gfx.TILE_SIZE + i // gfx.TILE_SIZE
                if x_word & MIRROR_X:
                    x = width * gfx.TILE_SIZE - 1 - x
                if x_word & MIRROR_Y:
                    y = height * gfx.TILE_SIZE - 1 - y
                if colour:
                    out.setdefault((x0 + x, y0 + y), colours[colour])
    return out


def read_pictures(rom: Rom, look: WeaponLook) -> list[Image.Image]:
    """The four pictures, each cut to what it shows, on nothing."""
    _, art = sprites.read_block(rom, look.art, sprites.BLOCK_ART)
    _, palette = sprites.read_block(rom, look.palette, sprites.BLOCK_PALETTE)
    colours = gfx.read_palette(palette, 0, sprites.COLOURS_PER_ROW)
    count = rom.u16(look.objects + 4)
    if rom.u16(look.objects) != OBJECTS_TYPE or count < PICTURES:
        raise FormatError(f"no weapon object list at 0x{look.objects:X}")
    pictures = []
    for n in range(PICTURES):
        start = rom.u16(look.objects + 2 * (LIST_HEAD_WORDS + n))
        pixels = _picture(rom, look.objects, start, art, colours)
        if not pixels:
            raise FormatError(f"weapon picture {n} at 0x{look.objects:X} is empty")
        left, top = min(x for x, _ in pixels), min(y for _, y in pixels)
        right, bottom = max(x for x, _ in pixels) + 1, max(y for _, y in pixels) + 1
        image = Image.new("RGBA", (right - left, bottom - top))
        for (x, y), colour in pixels.items():
            image.putpixel((x - left, y - top), tuple(colour))
        pictures.append(image)
    return pictures
