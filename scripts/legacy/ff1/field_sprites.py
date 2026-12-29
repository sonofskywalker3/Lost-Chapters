"""Field (map) character sprites of Final Fantasy I & II: Dawn of Souls (GBA).

Read from the ROM (tables from the HMS Jayne notes, checked by rendering, 2026-11-30):

- settings, 12 bytes a sprite id: three 32-bit ids (arrangement, graphics, palette);
- resources: one pointer each; tile graphics by id, palettes from PALETTE_FIRST on. A resource is
  LZ77 (first byte 0x10) or raw; either way its data has an 8-byte header (palette: colour count at
  +4) before the tiles or colours;
- arrangements: one pointer each to frame data: frame count at +4, the frame list's offset in
  halfwords at +8; a frame is a count of OAM objects and attr0, attr1, attr2 for each.

A person's frames are 0-1 facing down, 2-3 up, 4-5 right, 6-7 left (seen 2026-12-01 on the giant 0x66
and the robot 0x2B: frame 4's face is on the right). Each sprite's states (+0xA of its arrangement: count,
then frame and length pairs) say which frames a facing shows: 0 down, 1 up, 2 right, 3 left, as the map's
facings; Toy Town's child 0x7F orders its frames otherwise (state 0 is frames 4-5).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from legacy.common.binary import FormatError, Rom
from legacy.common.gfx import TILE_SIZE, bgr555_to_rgba, decode_tile_4bpp, flip_tile
from legacy.common.lz import lz77_decompress

from .regions import where

log = logging.getLogger("legacy.ff1.field_sprites")

SETTINGS_SIZE = 12
PALETTE_FIRST = 0x7A  # resource index of palette 0
SPRITE_COUNT = 0xC8
RESOURCE_HEADER = 8
TILE_BYTES = 32
LZ77_MARK = 0x10
RAW_READ = (
    0x4000  # an uncompressed resource is read this far (it has no size of its own)
)
PALETTE_COUNT_AT = 4
CELL = 16  # a map cell's width
FEET = (
    8  # a person's two 16x8 objects span y -8..8: the cell's bottom edge is origin + 8
)
H_FLIP, V_FLIP = 0x1000, 0x2000
TILE_INDEX_MASK = 0x3FF
PALETTE_BANK_SHIFT = 12
BANK_COLOURS = 16
# OAM shape (attr0 >> 14) and size (attr1 >> 14) -> width, height
OBJ_SIZES = {
    (0, 0): (8, 8), (0, 1): (16, 16), (0, 2): (32, 32), (0, 3): (64, 64),
    (1, 0): (16, 8), (1, 1): (32, 8), (1, 2): (32, 16), (1, 3): (64, 32),
    (2, 0): (8, 16), (2, 1): (8, 32), (2, 2): (16, 32), (2, 3): (32, 64),
}  # fmt: skip


@dataclass(frozen=True)
class Obj:
    x: int
    y: int
    width: int
    height: int
    tile: int
    h_flip: bool
    v_flip: bool
    bank: int = 0  # attr2's palette bank: the colours bank * 16 on


@dataclass(frozen=True)
class Sprite:
    sprite_id: int
    arrangement: int
    graphics: int
    palette: int
    frames: tuple[tuple[Obj, ...], ...]


def _resource(rom: Rom, pointer: int) -> bytes:
    offset = pointer - 0x08000000
    if rom.u8(offset) == LZ77_MARK:
        data, _ = lz77_decompress(rom.data, offset)
        return data
    return rom.data[offset : offset + RAW_READ]


def _signed(value: int, bits: int) -> int:
    return value - (1 << bits) if value >= 1 << (bits - 1) else value


def read_sprite(rom: Rom, sprite_id: int) -> Sprite:
    at = where(rom).sprite_settings_table + SETTINGS_SIZE * sprite_id
    arrangement, graphics, palette = (rom.u32(at + 4 * k) for k in range(3))
    data = _resource(
        rom, rom.u32(where(rom).sprite_arrangement_table + 4 * arrangement)
    )

    def u16(o: int) -> int:
        return int.from_bytes(data[o : o + 2], "little")

    count, first = u16(4), u16(8) * 2
    frames = []
    for f in range(count):
        o = u16(first + 2 * f) * 2
        objs = []
        for _ in range(u16(o)):
            o += 2
            a0, a1, a2 = u16(o), u16(o + 2), u16(o + 4)
            o += 4
            shape = (a0 >> 14, a1 >> 14)
            if shape not in OBJ_SIZES:
                raise FormatError(f"sprite {sprite_id:#x}: object shape {shape}")
            w, h = OBJ_SIZES[shape]
            objs.append(
                Obj(
                    _signed(a1 & 0x1FF, 9),
                    _signed(a0 & 0xFF, 8),
                    w,
                    h,
                    a2 & TILE_INDEX_MASK,
                    bool(a1 & H_FLIP),
                    bool(a1 & V_FLIP),
                    a2 >> PALETTE_BANK_SHIFT,
                )
            )
        frames.append(tuple(objs))
    return Sprite(sprite_id, arrangement, graphics, palette, tuple(frames))


STATE_TABLE_AT = 0xA  # the arrangement's halfword pointing to its state table
STATE_COUNT_AT = 4  # in a state: its frame count, then (frame, length) pairs from +6
FACING_STATES = 4  # states 0-3: down, up, right, left


def read_states(rom: Rom, sprite_id: int) -> list[list[int]]:
    """The frames states 0-3 show (the facings' animations, read by 0x08014750). Most people show
    two frames a facing (0-1 down, 2-3 up...); some sprites show one picture a state (the scrap
    robot 0x85: nine wreck poses, not facings) or the same frames for every state."""
    arrangement = rom.u32(where(rom).sprite_settings_table + SETTINGS_SIZE * sprite_id)
    data = _resource(
        rom, rom.u32(where(rom).sprite_arrangement_table + 4 * arrangement)
    )

    def u16(o: int) -> int:
        return int.from_bytes(data[o : o + 2], "little")

    table = u16(STATE_TABLE_AT) * 2
    out = []
    for state in range(FACING_STATES):
        at = u16(table + 2 * state) * 2
        count = u16(at + STATE_COUNT_AT)
        out.append([u16(at + 6 + 4 * k) for k in range(count)])
    return out


def box(sprite: Sprite) -> tuple[int, int, int, int]:
    """The frames' union box relative to the origin: left, top, right, bottom."""
    objs = [o for f in sprite.frames for o in f]
    if not objs:
        return (-CELL // 2, -FEET, CELL // 2, FEET)
    return (
        min(o.x for o in objs),
        min(o.y for o in objs),
        max(o.x + o.width for o in objs),
        max(o.y + o.height for o in objs),
    )


def palette(rom: Rom, palette_id: int) -> list[tuple[int, int, int, int]]:
    """A sprite palette's colours (every 16th see-through)."""
    pal = _resource(
        rom,
        rom.u32(where(rom).sprite_resource_table + 4 * (PALETTE_FIRST + palette_id)),
    )
    return [
        bgr555_to_rgba(
            int.from_bytes(
                pal[RESOURCE_HEADER + 2 * k : RESOURCE_HEADER + 2 * k + 2], "little"
            ),
            0 if k % 16 == 0 else 255,
        )
        for k in range(
            int.from_bytes(pal[PALETTE_COUNT_AT : PALETTE_COUNT_AT + 4], "little")
        )
    ]


def render(rom: Rom, sprite: Sprite) -> list[Image.Image]:
    """Each frame as an RGBA image of the sprite's union box (colour 0 transparent)."""
    tiles = _resource(
        rom, rom.u32(where(rom).sprite_resource_table + 4 * sprite.graphics)
    )
    colours = palette(rom, sprite.palette)
    left, top, right, bottom = box(sprite)
    out = []
    for objs in sprite.frames:
        img = Image.new("RGBA", (right - left, bottom - top), (0, 0, 0, 0))
        for o in objs:
            cols = o.width // TILE_SIZE
            for ty in range(o.height // TILE_SIZE):
                for tx in range(cols):
                    at = RESOURCE_HEADER + TILE_BYTES * (o.tile + ty * cols + tx)
                    pixels = flip_tile(decode_tile_4bpp(tiles, at), o.h_flip, o.v_flip)
                    # where this tile lands once the object is flipped
                    dx = (cols - 1 - tx) if o.h_flip else tx
                    dy = (o.height // TILE_SIZE - 1 - ty) if o.v_flip else ty
                    for i, v in enumerate(pixels):
                        if v == 0:
                            continue
                        px = o.x - left + dx * TILE_SIZE + i % TILE_SIZE
                        py = o.y - top + dy * TILE_SIZE + i // TILE_SIZE
                        img.putpixel(
                            (px, py),
                            colours[(o.bank * BANK_COLOURS + v) % len(colours)],
                        )
        out.append(img)
    return out


def write_field_sprites(rom: Rom, out_dir: Path, _everything: bool) -> dict[str, int]:
    """sprites/field/<id>_<frame>.png for every sprite id, and sprites/field/index.json."""
    import json

    folder = out_dir / "sprites" / "field"
    folder.mkdir(parents=True, exist_ok=True)
    index = []
    for sid in range(SPRITE_COUNT):
        try:
            sprite = read_sprite(rom, sid)
            frames = render(rom, sprite)
        except (FormatError, IndexError, ValueError) as e:
            log.info("field sprite %#x not written: %s", sid, e)
            continue
        for n, img in enumerate(frames):
            img.save(folder / f"{sid:02x}_{n}.png")
        left, top, right, bottom = box(sprite)
        index.append(
            {
                "id": sid,
                "frames": len(frames),
                "width": right - left,
                "height": bottom - top,
                # where the cell's bottom-centre point falls in the image, from its left and bottom
                "pivot_x": -left,
                "pivot_y": bottom - FEET,
                "graphics": sprite.graphics,
                "palette": sprite.palette,
                "arrangement": sprite.arrangement,
                # its first 16 colours: a palette swap is recoloured from these (soc_fieldsprites)
                "colours": [list(c[:3]) for c in palette(rom, sprite.palette)[:16]],
                # the frames states 0-3 show (soc_poses: is a held frame a facing?)
                "states": read_states(rom, sid),
            }
        )
    (folder / "index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    log.info("wrote %d field sprites", len(index))
    return {"field_sprites": len(index)}
