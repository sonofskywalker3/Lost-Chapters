from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from legacy.common import gfx, lz, output, rom
from legacy.common.binary import Rom, gba_offset
from legacy.common.errors import FormatError, UnsupportedRomError


def _lz77(literal: bytes, repeat: int) -> bytes:
    """A type 0x10 stream: three literal bytes, then one match copying ``repeat`` more bytes."""
    size = len(literal) + repeat
    pair = ((repeat - lz.MIN_MATCH) << 12) | (len(literal) - 1)
    header = bytes([lz.LZ77_TYPE]) + size.to_bytes(3, "little")
    return header + bytes([0b00010000]) + literal + pair.to_bytes(2, "big")


def test_lz77_decompress_literals_and_overlapping_match() -> None:
    data, used = lz.lz77_decompress(b"\xff" + _lz77(b"abc", 6), offset=1)
    assert data == b"abcabcabc"
    assert used == 10


def test_lz77_rejects_match_before_output_start() -> None:
    stream = bytes([lz.LZ77_TYPE, 4, 0, 0, 0b10000000, 0x10, 0x05])
    with pytest.raises(FormatError):
        lz.lz77_decompress(stream)


def test_lz77_rejects_truncated_stream() -> None:
    with pytest.raises(FormatError):
        lz.lz77_decompress(bytes([lz.LZ77_TYPE, 8, 0, 0, 0, 1]))


def test_rom_reads_and_bounds() -> None:
    image = Rom(bytes([0x34, 0x12, 0x00, 0x08, 0xFF]))
    assert image.u16(0) == 0x1234
    assert image.gba_pointer(0) == 0x1234
    assert image.s8(4) == -1
    with pytest.raises(FormatError):
        image.u32(2)
    with pytest.raises(FormatError):
        gba_offset(0x02000000)


def test_identify_refuses_unknown_file_and_names_supported(tmp_path: Path) -> None:
    path = tmp_path / "unknown.gba"
    path.write_bytes(b"not a rom")
    with pytest.raises(UnsupportedRomError) as caught:
        rom.identify(path)
    assert rom.SUPPORTED[0].title in str(caught.value)


def test_palette_and_tile_decoders() -> None:
    palette = gfx.read_palette(bytes([0x1F, 0x00, 0xE0, 0x03]), 0, 2)
    assert palette == [(255, 0, 0, 0), (0, 255, 0, 255)]
    linear = gfx.decode_tile_4bpp(bytes([0x21] * gfx.BYTES_PER_4BPP_TILE))
    assert linear[:2] == [1, 2]
    planar = gfx.decode_tile_4bpp_planar(
        bytes([0x80, 0x00] + [0] * 14 + [0x00, 0x80] + [0] * 14)
    )
    assert planar[0] == 0b1001
    assert sum(planar) == 0b1001
    assert gfx.flip_tile(linear, horizontal=True, vertical=False)[:2] == [2, 1]


def test_canvas_and_manifest_written(tmp_path: Path) -> None:
    canvas = gfx.Canvas(8, 8)
    canvas.put_tile(0, 0, [1] * 64, [(0, 0, 0, 0), (1, 2, 3, 255)])
    canvas.save(tmp_path / "out" / "tile.png")
    assert canvas.image.getpixel((7, 7)) == (1, 2, 3, 255)
    output.write_manifest(tmp_path, rom.SUPPORTED[0], "ff1", {"maps": 2})
    first = (tmp_path / output.MANIFEST_NAME).read_bytes()
    output.write_manifest(tmp_path, rom.SUPPORTED[0], "ff1", {"maps": 2})
    assert first == (tmp_path / output.MANIFEST_NAME).read_bytes()
    assert b'"maps": 2' in first


def test_tile_and_palette_readers_refuse_negative_offsets() -> None:
    data = bytes(96)
    for decode in (
        gfx.decode_tile_4bpp,
        gfx.decode_tile_8bpp,
        gfx.decode_tile_4bpp_planar,
    ):
        with pytest.raises(FormatError):
            decode(data, -64)
    with pytest.raises(FormatError):
        gfx.read_palette(data, 0, -1)
