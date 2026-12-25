"""Palettes, tiles and images shared by the GBA and DS extractors."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from .errors import FormatError

TILE_SIZE = 8
BYTES_PER_4BPP_TILE = 32
BYTES_PER_8BPP_TILE = 64
PLANAR_HIGH_PLANES_OFFSET = 16
OPAQUE = 255
TRANSPARENT = 0
FIVE_BIT_MAX = 31
FIVE_BIT_MASK = 0x1F

Rgba = tuple[int, int, int, int]


def bgr555_to_rgba(value: int, alpha: int = OPAQUE) -> Rgba:
    """Convert one 15-bit BGR colour (GBA, DS and SNES palettes) to 8-bit RGBA."""

    def widen(channel: int) -> int:
        return (channel * OPAQUE + FIVE_BIT_MAX // 2) // FIVE_BIT_MAX

    red = widen(value & FIVE_BIT_MASK)
    green = widen((value >> 5) & FIVE_BIT_MASK)
    blue = widen((value >> 10) & FIVE_BIT_MASK)
    return (red, green, blue, alpha)


def read_palette(
    data: bytes, offset: int, count: int, transparent_index: int | None = 0
) -> list[Rgba]:
    """Read ``count`` BGR555 colours. ``transparent_index`` gets alpha 0 (None: all opaque)."""
    if offset < 0 or count < 0 or offset + count * 2 > len(data):
        raise FormatError(
            f"palette of {count} colours at 0x{offset:X} is outside the data"
        )
    colours = []
    for index in range(count):
        value = int.from_bytes(
            data[offset + index * 2 : offset + index * 2 + 2], "little"
        )
        colours.append(
            bgr555_to_rgba(value, TRANSPARENT if index == transparent_index else OPAQUE)
        )
    return colours


def _tile_bytes(data: bytes, offset: int, length: int, kind: str) -> bytes:
    """Return one tile's bytes, refusing a negative offset or a tile that runs off the end."""
    if offset < 0 or offset + length > len(data):
        raise FormatError(f"{kind} tile at offset {offset} is outside the data")
    return data[offset : offset + length]


def decode_tile_4bpp(data: bytes, offset: int = 0) -> list[int]:
    """Decode one GBA/DS 4bpp tile (low nibble is the left pixel) to 64 palette indices."""
    raw = _tile_bytes(data, offset, BYTES_PER_4BPP_TILE, "4bpp")
    pixels = []
    for byte in raw:
        pixels.append(byte & 0x0F)
        pixels.append(byte >> 4)
    return pixels


def decode_tile_8bpp(data: bytes, offset: int = 0) -> list[int]:
    """Decode one 8bpp tile to 64 palette indices."""
    raw = _tile_bytes(data, offset, BYTES_PER_8BPP_TILE, "8bpp")
    return list(raw)


def decode_tile_4bpp_planar(data: bytes, offset: int = 0) -> list[int]:
    """Decode one SNES 4bpp planar tile (planes 0/1 interleaved, then 2/3) to 64 indices."""
    raw = _tile_bytes(data, offset, BYTES_PER_4BPP_TILE, "planar")
    pixels = []
    for row in range(TILE_SIZE):
        high = PLANAR_HIGH_PLANES_OFFSET + row * 2
        planes = (raw[row * 2], raw[row * 2 + 1], raw[high], raw[high + 1])
        for column in range(TILE_SIZE):
            mask = 0x80 >> column
            pixels.append(
                sum(1 << plane for plane in range(len(planes)) if planes[plane] & mask)
            )
    return pixels


def flip_tile(pixels: list[int], horizontal: bool, vertical: bool) -> list[int]:
    """Mirror a decoded 8x8 tile."""
    rows = [pixels[row * TILE_SIZE : (row + 1) * TILE_SIZE] for row in range(TILE_SIZE)]
    if horizontal:
        rows = [row[::-1] for row in rows]
    if vertical:
        rows = rows[::-1]
    return [value for row in rows for value in row]


class Canvas:
    """An RGBA image built tile by tile."""

    def __init__(self, width: int, height: int) -> None:
        self.image = Image.new("RGBA", (width, height), (0, 0, 0, TRANSPARENT))

    def put_tile(
        self,
        x: int,
        y: int,
        pixels: list[int],
        palette: list[Rgba],
        *,
        skip_transparent: bool = True,
    ) -> None:
        """Draw one decoded 8x8 tile with its top-left corner at (x, y)."""
        width, height = self.image.size
        for index, value in enumerate(pixels):
            colour = palette[value]
            if skip_transparent and colour[3] == TRANSPARENT:
                continue
            px, py = x + index % TILE_SIZE, y + index // TILE_SIZE
            if 0 <= px < width and 0 <= py < height:
                self.image.putpixel((px, py), colour)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.image.save(path, format="PNG")
