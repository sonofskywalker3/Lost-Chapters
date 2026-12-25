"""PSP GIM images, and the monster and boss battle art of the PSP release.

GIM (``MIG.00.1PSP``) is the PSP's standard picture container: a 16-byte signature, then nested
blocks. Each block has a 16-byte header (u16 id, u16 unused, u32 block size, u32 offset of the
next block, u32 offset of the block's data). Block 2 (file) holds block 3 (picture), which holds
block 4 (image) and block 5 (palette). Image and palette data start with a 0x30-byte header:

* +0x04 u16 pixel format (0 RGB565, 1 RGBA5551, 2 RGBA4444, 3 RGBA8888, 4 index4, 5 index8);
* +0x06 u16 pixel order (1 = "swizzled": stored as blocks 16 bytes wide and 8 rows high);
* +0x08 u16 width, +0x0A u16 height, +0x0C u16 bits per pixel;
* +0x0E u16 row alignment in pixels, +0x10 u16 height alignment;
* +0x1C u32 offset of the pixels, from the start of this header.

Every picture this game ships is indexed (format 4 or 5) with an RGBA8888 palette; the decoder
also handles the direct-colour formats so it fails loudly only on something truly unexpected.

Battle art: ``MS_<hh>.PCK`` holds ``MS_<hh>.GIM`` (regular monsters, 186 pictures) and
``BOSS_<hh>.PCK`` holds ``BOSS_<hh>.GIM`` (the 17 Soul of Chaos bosses). Pictures are drawn at
twice the Game Boy Advance sprite scale. The number in the name is not the monster id directly;
see ``monster_id_for``.
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass

from PIL import Image

from legacy.common.errors import FormatError

GIM_SIGNATURE = b"MIG.00.1PSP\0"
GIM_SIGNATURE_BYTES = 16
BLOCK_HEADER_BYTES = 16
BLOCK_FILE = 2
BLOCK_PICTURE = 3
BLOCK_IMAGE = 4
BLOCK_PALETTE = 5
CONTAINER_BLOCKS = frozenset({BLOCK_FILE, BLOCK_PICTURE})
PLANE_BLOCKS = frozenset({BLOCK_IMAGE, BLOCK_PALETTE})
KNOWN_BLOCKS = CONTAINER_BLOCKS | PLANE_BLOCKS
FORMAT_RGB565 = 0
FORMAT_RGBA5551 = 1
FORMAT_RGBA4444 = 2
FORMAT_RGBA8888 = 3
FORMAT_INDEX4 = 4
FORMAT_INDEX8 = 5
ORDER_SWIZZLED = 1
SWIZZLE_BLOCK_BYTES = 16
SWIZZLE_BLOCK_ROWS = 8
IMAGE_FIELDS_OFFSET = 0x04
IMAGE_PIXELS_POINTER = 0x1C

# Art scale relative to the Game Boy Advance sprites (a small monster is 64x64 here, 32x32 there;
# measured on the decoded pictures).
PSP_ART_SCALE = 2
# Monster ids 0x80-0x90 are the 17 bosses that use BOSS_00-BOSS_10; the MS_ pictures skip them,
# so a monster above that range uses MS_(id - 17). Checked by viewing the pictures on both sides
# of the gap and the last eight (ids 0xC3-0xCA, the PSP-only superboss rows).
FIRST_BOSS_MONSTER = 0x80
BOSS_PICTURE_COUNT = 17
MONSTER_PICTURE_NAME = re.compile(r"^(MS|BOSS)_([0-9A-F]{2})\.PCK$")

Rgba = tuple[int, int, int, int]


@dataclass(frozen=True)
class _Plane:
    pixel_format: int
    order: int
    width: int
    height: int
    stored_width: int
    stored_height: int
    bits: int
    data: bytes


def _find_blocks(data: bytes) -> dict[int, int]:
    """Return {block id: offset of its data} for the first image and palette blocks."""
    found: dict[int, int] = {}
    pending = [(GIM_SIGNATURE_BYTES, len(data))]
    while pending:
        pos, end = pending.pop()
        while pos + BLOCK_HEADER_BYTES <= end:
            block_id, _unused, size, _next, data_offset = struct.unpack_from(
                "<HHIII", data, pos
            )
            if size < BLOCK_HEADER_BYTES or pos + size > end:
                raise FormatError(
                    f"GIM block at 0x{pos:X} has size {size}, outside its parent"
                )
            # The data must start after this header (so that a container can never queue
            # itself: every child range is strictly inside its parent) and inside the block.
            if (
                block_id in KNOWN_BLOCKS
                and not BLOCK_HEADER_BYTES <= data_offset <= size
            ):
                raise FormatError(
                    f"GIM block at 0x{pos:X} has data offset {data_offset}"
                )
            if block_id in CONTAINER_BLOCKS:
                pending.append((pos + data_offset, pos + size))
            elif block_id in PLANE_BLOCKS:
                found.setdefault(block_id, pos + data_offset)
            pos += size
    return found


def _align(value: int, step: int) -> int:
    return (value + step - 1) // step * step if step else value


def _read_plane(data: bytes, pos: int) -> _Plane:
    if pos + IMAGE_PIXELS_POINTER + 4 > len(data):
        raise FormatError("GIM image header is cut short")
    pixel_format, order, width, height, bits, row_align, height_align = (
        struct.unpack_from("<7H", data, pos + IMAGE_FIELDS_OFFSET)
    )
    start = pos + struct.unpack_from("<I", data, pos + IMAGE_PIXELS_POINTER)[0]
    stored_width = _align(width, row_align)
    stored_height = _align(height, height_align)
    if order == ORDER_SWIZZLED:
        # Swizzled planes are padded to whole 16-byte by 8-row blocks whatever the header says.
        block_pixels = SWIZZLE_BLOCK_BYTES * 8 // bits
        stored_width = _align(stored_width, block_pixels)
        stored_height = _align(stored_height, SWIZZLE_BLOCK_ROWS)
    length = stored_width * stored_height * bits // 8
    if start + length > len(data):
        raise FormatError("GIM pixel data runs past the end of the file")
    return _Plane(
        pixel_format,
        order,
        width,
        height,
        stored_width,
        stored_height,
        bits,
        data[start : start + length],
    )


def unswizzle(data: bytes, row_bytes: int, rows: int) -> bytes:
    """Put a swizzled plane (16-byte by 8-row blocks, left to right, top to bottom) in row order."""
    if row_bytes % SWIZZLE_BLOCK_BYTES or rows % SWIZZLE_BLOCK_ROWS:
        raise FormatError("swizzled GIM plane is not a whole number of blocks")
    out = bytearray(len(data))
    source = 0
    for block_y in range(rows // SWIZZLE_BLOCK_ROWS):
        for block_x in range(row_bytes // SWIZZLE_BLOCK_BYTES):
            for row in range(SWIZZLE_BLOCK_ROWS):
                dest = (
                    block_y * SWIZZLE_BLOCK_ROWS + row
                ) * row_bytes + block_x * SWIZZLE_BLOCK_BYTES
                out[dest : dest + SWIZZLE_BLOCK_BYTES] = data[
                    source : source + SWIZZLE_BLOCK_BYTES
                ]
                source += SWIZZLE_BLOCK_BYTES
    return bytes(out)


def _direct_colours(pixel_format: int, data: bytes) -> list[Rgba]:
    if pixel_format == FORMAT_RGBA8888:
        return [
            (data[i], data[i + 1], data[i + 2], data[i + 3])
            for i in range(0, len(data) - 3, 4)
        ]
    values = struct.unpack_from(f"<{len(data) // 2}H", data)
    if pixel_format == FORMAT_RGBA5551:
        return [
            (
                (v & 31) * 255 // 31,
                (v >> 5 & 31) * 255 // 31,
                (v >> 10 & 31) * 255 // 31,
                255 if v >> 15 else 0,
            )
            for v in values
        ]
    if pixel_format == FORMAT_RGBA4444:
        return [
            ((v & 15) * 17, (v >> 4 & 15) * 17, (v >> 8 & 15) * 17, (v >> 12) * 17)
            for v in values
        ]
    if pixel_format == FORMAT_RGB565:
        return [
            (
                (v & 31) * 255 // 31,
                (v >> 5 & 63) * 255 // 63,
                (v >> 11) * 255 // 31,
                255,
            )
            for v in values
        ]
    raise FormatError(f"GIM colour format {pixel_format} is not a direct-colour format")


def decode_gim(data: bytes) -> Image.Image:
    """Decode a GIM picture to an RGBA image of its declared width and height."""
    if data[: len(GIM_SIGNATURE)] != GIM_SIGNATURE:
        raise FormatError("not a GIM picture (bad signature)")
    blocks = _find_blocks(data)
    if BLOCK_IMAGE not in blocks:
        raise FormatError("GIM picture has no image block")
    plane = _read_plane(data, blocks[BLOCK_IMAGE])
    pixels = plane.data
    if plane.order == ORDER_SWIZZLED:
        pixels = unswizzle(
            pixels, plane.stored_width * plane.bits // 8, plane.stored_height
        )
    if plane.pixel_format in (FORMAT_INDEX4, FORMAT_INDEX8):
        if BLOCK_PALETTE not in blocks:
            raise FormatError("indexed GIM picture has no palette block")
        palette_plane = _read_plane(data, blocks[BLOCK_PALETTE])
        palette = _direct_colours(palette_plane.pixel_format, palette_plane.data)
        if plane.pixel_format == FORMAT_INDEX4:
            indices = [n for byte in pixels for n in (byte & 0x0F, byte >> 4)]
        else:
            indices = list(pixels)
        if indices and max(indices) >= len(palette):
            raise FormatError("GIM pixel uses a colour outside its palette")
        colours = [palette[index] for index in indices]
    else:
        colours = _direct_colours(plane.pixel_format, pixels)
    image = Image.new("RGBA", (plane.stored_width, plane.stored_height))
    image.putdata(colours)
    return image.crop((0, 0, plane.width, plane.height))


def monster_id_for(package_name: str) -> int | None:
    """Return the monster id a ``MS_hh.PCK`` or ``BOSS_hh.PCK`` picture belongs to."""
    match = MONSTER_PICTURE_NAME.match(package_name)
    if match is None:
        return None
    number = int(match.group(2), 16)
    if match.group(1) == "BOSS":
        return FIRST_BOSS_MONSTER + number if number < BOSS_PICTURE_COUNT else None
    return number if number < FIRST_BOSS_MONSTER else number + BOSS_PICTURE_COUNT


def trim_transparent(image: Image.Image) -> tuple[Image.Image, tuple[int, int]]:
    """Crop away fully transparent borders; return the image and the offset of the crop."""
    box = image.getchannel("A").getbbox()
    if box is None:
        return image, (0, 0)
    return image.crop(box), (box[0], box[1])
