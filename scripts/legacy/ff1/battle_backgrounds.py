"""Battle backgrounds of Final Fantasy I & II: Dawn of Souls (GBA), rendered from the ROM.

Table at 0x08222604: 39 entries of 12 bytes (tiles, palette, tile map pointers; Kea's "Battle BG Resources",
HMS Jayne docs/graphics/formats.md). Tiles and maps are LZ77 GBA resources (8-byte header), 4 bits a pixel; the
palette holds 6 banks of 16 colours; the map is a count, a width and a height byte, then 16-bit entries (tile,
h-flip bit 10, v-flip bit 11, bank from bit 12). Each background is 256x160 with about 240x136 of art.
Dawn of Souls' own backgrounds 0x1F-0x26 share their tiles and map with an older entry and differ only in
palette (checked by script, 2026-11-30); the builder uses each pair to recolour FF1 PR's painting
(scripts/soc_backgrounds.py).
"""

from __future__ import annotations

import logging
import struct
from pathlib import Path

from PIL import Image

from legacy.common.binary import Rom
from legacy.common.gfx import bgr555_to_rgba
from legacy.common.lz import lz77_decompress

from .regions import where

log = logging.getLogger("legacy.ff1.battle_backgrounds")

ENTRY = 12
COUNT = 39
RAW_READ = 0x10000
HEADER = 8
TILE_BYTES = 32
TILE = 8
TILE_MASK, H_FLIP_BIT, V_FLIP_BIT, BANK_SHIFT = 0x3FF, 10, 11, 12
BANK = 16


def _resource(rom: Rom, pointer: int) -> bytes:
    offset = pointer - 0x08000000
    if rom.data[offset] == 0x10:
        return lz77_decompress(rom.data, offset)[0]
    return rom.data[offset : offset + RAW_READ]


def render(rom: Rom, index: int) -> Image.Image:
    tiles_p, pal_p, map_p = struct.unpack_from(
        "<III", rom.data, where(rom).background_table + ENTRY * index
    )
    tiles = _resource(rom, tiles_p)[HEADER:]
    pal = _resource(rom, pal_p)
    colours = [
        bgr555_to_rgba(struct.unpack_from("<H", pal, HEADER + 2 * k)[0])
        for k in range(struct.unpack_from("<I", pal, 4)[0])
    ]
    tm = _resource(rom, map_p)
    _, w, h = struct.unpack_from("<IBB", tm, 4)
    img = Image.new("RGBA", (w * TILE, h * TILE))
    px = img.load()
    for e in range(w * h):
        v = struct.unpack_from("<H", tm, 12 + 2 * e)[0]
        ti, hf, vf, bank = (
            v & TILE_MASK,
            (v >> H_FLIP_BIT) & 1,
            (v >> V_FLIP_BIT) & 1,
            v >> BANK_SHIFT,
        )
        tx, ty = (e % w) * TILE, (e // w) * TILE
        for y in range(TILE):
            for x in range(TILE):
                at = ti * TILE_BYTES + y * 4 + x // 2
                if at >= len(tiles):
                    continue
                q = tiles[at] & 15 if x % 2 == 0 else tiles[at] >> 4
                ci = bank * BANK + q
                if ci < len(colours):
                    px[tx + (7 - x if hf else x), ty + (7 - y if vf else y)] = colours[
                        ci
                    ]
    return img


def write_battle_backgrounds(
    rom: Rom, out_dir: Path, _everything: bool
) -> dict[str, int]:
    """backgrounds/<id>.png for every entry."""
    folder = out_dir / "backgrounds"
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(COUNT):
        render(rom, i).save(folder / f"{i:02x}.png")
    log.info("wrote %d battle backgrounds", COUNT)
    return {"battle_backgrounds": COUNT}
