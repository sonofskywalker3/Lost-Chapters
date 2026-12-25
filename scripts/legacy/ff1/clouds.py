"""Dawn of Souls' sky: the cloud sea behind the floors of the sky maps and the six drifting cloud
sprites over it.

Read from the USA ROM's code, checked against emulator frames:

* The map load 0x08057F24 sets the clouds flag (MapMem+0x7C0D) when the map's tileset word
  (0x0821F274 + map x 32 + 4) is 0x21, or the map is 0xA9 or 0xC6 (0x0805813E).
* With the flag on, 0x08058678 loads background layer BG1: a 32 x 32 tilemap resource (u32 type 2,
  u32 entry count, u8 width, u8 height (read at 0x080586A4), two bytes unused, then u16 entries), LZ77 tiles (after decompression: u32 1,
  u32 tile count, then 4 bpp tiles), a palette resource (u32 3, u32 colour count, BGR555 colours;
  0xC6 has its sunset palette). The map is copied with tile base 0x380 and palette 9 (0x080154F9).
  Every pixel of its tiles is a colour 1..15: the layer is opaque and fills the screen.
* Each frame (0x080599AA) the x accumulator MapMem+0x7BFC grows by 0x21 and BG1HOFS is it >> 8:
  0x21/256 px a frame to the left, fixed to the screen. BG1VOFS is the y accumulator >> 8, which the
  map load never sets (its phase is whatever RAM held).
* Six sprites (MapMem+0x7B6C, 0x18 bytes each, x and y 8.8 at +0x10, +0x14): picture per sprite
  0x082160A0, speed per sprite 0x082160A8 (u32, 1/256 px a frame, leftward); below x -40 a sprite
  goes back to x 384 at a new y, random 0..159 (0x080599E2). Sprite 0xC3 on 0xC6, 0xC2 elsewhere.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from PIL import Image

from legacy.common import gfx
from legacy.common.binary import Rom
from legacy.common.lz import lz77_decompress

log = logging.getLogger(__name__)

ROM_BASE = 0x08000000
TILEMAP = 0x08493AA4
TILES = 0x084942B0
PALETTES = {"blue": 0x08494EB4, "sunset": 0x08494EDC}
SUNSET_MAP = 0xC6
OWN_MAPS = (0xA9, 0xC6)
TILESET_WORDS = 0x0821F274
TILESET_RECORD = 32
TILESET_FIELD = 4
CLOUD_TILESET = 0x21
SPRITE_PICTURES = 0x082160A0
SPRITE_SPEEDS = 0x082160A8
SPRITE_COUNT = 6
SPRITE_IDS = {"blue": 0xC2, "sunset": 0xC3}
SCROLL_STEP = 0x21  # 1/256 px a frame (immediate at 0x080599B0)
SCROLL_STEP_AT = 0x080599B0
FIXED_ONE = 256
FRAMES_PER_SECOND = 60
WRAP_BELOW_X = -40  # px, 0xFFFFD800 >> 8 (0x080599E2)
WRAP_TO_X = 384  # px, 0xC0 << 9 >> 8
RANDOM_HEIGHT = 160  # y = random % 0xA0
MAP_COUNT = 0xD0

TILEMAP_TYPE = 2
TILES_TYPE = 1
PALETTE_TYPE = 3
HEADER = 8
TILEMAP_HEADER = 12
TILE = 8
TILE_BYTES = 32
INDEX_MASK = 0x3FF
HFLIP = 0x400
VFLIP = 0x800
THUMB_MOVS_ADDS_IMM = 0x30  # high byte of "adds r0, #imm"


class CloudError(ValueError):
    """The ROM does not hold the cloud layer where the USA ROM has it."""


def _off(address: int) -> int:
    return address - ROM_BASE


def _check_type(rom: Rom, address: int, kind: int) -> None:
    if rom.u32(_off(address)) != kind:
        raise CloudError(f"no resource of type {kind} at 0x{address:08X}")


def cloud_tiles(rom: Rom) -> list[list[int]]:
    """The layer's 8x8 tiles, as colour indices."""
    data, _ = lz77_decompress(rom.data, _off(TILES))
    if int.from_bytes(data[0:4], "little") != TILES_TYPE:
        raise CloudError("the cloud tiles' header is not type 1")
    count = int.from_bytes(data[4:8], "little")
    return [gfx.decode_tile_4bpp(data, HEADER + i * TILE_BYTES) for i in range(count)]


def cloud_palette(rom: Rom, name: str) -> list[gfx.Rgba]:
    address = PALETTES[name]
    _check_type(rom, address, PALETTE_TYPE)
    count = rom.u32(_off(address) + 4)
    raw = rom.bytes_at(_off(address) + HEADER, count * 2)
    return gfx.read_palette(raw, 0, count, transparent_index=0)


def cloud_picture(rom: Rom, palette: str) -> Image.Image:
    """The whole BG1 layer (256 x 256), in one of its two palettes."""
    _check_type(rom, TILEMAP, TILEMAP_TYPE)
    width = rom.u8(_off(TILEMAP) + 8)
    height = rom.u8(_off(TILEMAP) + 9)
    tiles = cloud_tiles(rom)
    colours = cloud_palette(rom, palette)
    img = Image.new("RGBA", (width * TILE, height * TILE))
    px = img.load()
    for cell in range(width * height):
        entry = rom.u16(_off(TILEMAP) + TILEMAP_HEADER + cell * 2)
        pixels = gfx.flip_tile(
            tiles[entry & INDEX_MASK], bool(entry & HFLIP), bool(entry & VFLIP)
        )
        ox, oy = (cell % width) * TILE, (cell // width) * TILE
        for i, v in enumerate(pixels):
            px[ox + i % TILE, oy + i // TILE] = colours[v]
    return img


def cloud_maps(rom: Rom) -> list[int]:
    """Every map the clouds are on: tileset 0x21, plus 0xA9 and 0xC6 by id."""
    found = {
        m
        for m in range(MAP_COUNT)
        if rom.u32(_off(TILESET_WORDS) + m * TILESET_RECORD + TILESET_FIELD)
        == CLOUD_TILESET
    }
    return sorted(found | set(OWN_MAPS))


def motion(rom: Rom) -> dict[str, object]:
    """The numbers the per-frame code moves the layer and the sprites by."""
    step = rom.u16(_off(SCROLL_STEP_AT))
    if step >> 8 != THUMB_MOVS_ADDS_IMM or step & 0xFF != SCROLL_STEP:
        raise CloudError(
            f"the scroll step at 0x{SCROLL_STEP_AT:08X} is not adds r0, #0x21"
        )
    return {
        "layer_px_per_frame": SCROLL_STEP / FIXED_ONE,
        "layer_px_per_second": SCROLL_STEP * FRAMES_PER_SECOND / FIXED_ONE,
        "sprites": [
            {
                "picture": rom.u8(_off(SPRITE_PICTURES) + i),
                "px_per_frame_256": rom.u32(_off(SPRITE_SPEEDS) + i * 4),
            }
            for i in range(SPRITE_COUNT)
        ],
        "wrap_below_x": WRAP_BELOW_X,
        "wrap_to_x": WRAP_TO_X,
        "random_height": RANDOM_HEIGHT,
        "sprite_ids": SPRITE_IDS,
        "sunset_map": SUNSET_MAP,
        "maps": cloud_maps(rom),
    }


def write_clouds(rom: Rom, out_dir: Path, _everything: bool) -> dict[str, int]:
    """sky/clouds_<palette>.png and sky/clouds.json."""
    folder = out_dir / "sky"
    folder.mkdir(parents=True, exist_ok=True)
    for name in PALETTES:
        cloud_picture(rom, name).save(folder / f"clouds_{name}.png")
    (folder / "clouds.json").write_text(
        json.dumps(motion(rom), indent=1), encoding="utf-8"
    )
    log.info("wrote the cloud layer in %d palettes", len(PALETTES))
    return {"cloud_layers": len(PALETTES)}
