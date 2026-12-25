from __future__ import annotations

import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from legacy.common.errors import FormatError
from legacy.ff1 import (
    psp,
    psp_archive,
    psp_gfx,
    psp_iso,
    psp_labyrinth,
    psp_tables,
)

ROM_PATH = (
    Path(__file__).resolve().parent.parent
    / "experiments"
    / "roms"
    / "Final Fantasy - 20th Anniversary Edition (USA) (En,Ja) (FW3.03).iso"
)
needs_rom = pytest.mark.skipif(not ROM_PATH.exists(), reason="PSP ISO not present")


def _gim_plane(block_id: int, fmt: int, order: int, width: int, height: int, bits: int,
               pixels: bytes) -> bytes:  # fmt: skip
    header = bytearray(0x30)
    rows = 1 if block_id == psp_gfx.BLOCK_PALETTE else psp_gfx.SWIZZLE_BLOCK_ROWS
    struct.pack_into("<7H", header, 4, fmt, order, width, height, bits, 16, rows)
    struct.pack_into("<I", header, 0x1C, 0x30)
    body = bytes(header) + pixels
    size = psp_gfx.BLOCK_HEADER_BYTES + len(body)
    return (
        struct.pack("<HHIII", block_id, 0, size, size, psp_gfx.BLOCK_HEADER_BYTES)
        + body
    )


def _gim(image: bytes, palette: bytes) -> bytes:
    inner = image + palette
    picture = struct.pack(
        "<HHIII", psp_gfx.BLOCK_PICTURE, 0, 16 + len(inner), 16 + len(inner), 16
    ) + inner  # fmt: skip
    root = struct.pack(
        "<HHIII", psp_gfx.BLOCK_FILE, 0, 16 + len(picture), 16 + len(picture), 16
    ) + picture  # fmt: skip
    return psp_gfx.GIM_SIGNATURE.ljust(psp_gfx.GIM_SIGNATURE_BYTES, b"\0") + root


def test_gim_index8_swizzled_decodes_and_crops() -> None:
    # 32x8 stored (two 16-byte blocks); the second block is all colour 1. Declared 20x3.
    pixels = bytes(16 * 8) + bytes([1]) * (16 * 8)
    palette = _gim_plane(psp_gfx.BLOCK_PALETTE, psp_gfx.FORMAT_RGBA8888, 0, 16, 1, 32,
                         bytes([9, 9, 9, 0, 10, 20, 30, 255]) + bytes(56))  # fmt: skip
    image = _gim_plane(psp_gfx.BLOCK_IMAGE, psp_gfx.FORMAT_INDEX8, 1, 20, 3, 8, pixels)
    decoded = psp_gfx.decode_gim(_gim(image, palette))
    assert decoded.size == (20, 3)
    assert decoded.getpixel((15, 2)) == (9, 9, 9, 0)
    assert decoded.getpixel((16, 0)) == (10, 20, 30, 255)


def _gim_block(block_id: int, size: int, data_offset: int, body: bytes = b"") -> bytes:
    return struct.pack("<HHIII", block_id, 0, size, size, data_offset) + body


@pytest.mark.parametrize(
    "root",
    [
        _gim_block(psp_gfx.BLOCK_FILE, 16, 0),  # container whose data is itself
        _gim_block(psp_gfx.BLOCK_FILE, 64, 16),  # block larger than the file
        _gim_block(psp_gfx.BLOCK_FILE, 32, 48, bytes(16)),  # data past the block end
        _gim_block(  # child larger than its container
            psp_gfx.BLOCK_FILE, 32, 16, _gim_block(psp_gfx.BLOCK_IMAGE, 64, 16)
        ),
        _gim_block(psp_gfx.BLOCK_IMAGE, 8, 16),  # block smaller than its header
    ],
)
def test_gim_block_must_lie_inside_its_parent_and_move_forward(root: bytes) -> None:
    data = psp_gfx.GIM_SIGNATURE.ljust(psp_gfx.GIM_SIGNATURE_BYTES, b"\0") + root
    with pytest.raises(FormatError):
        psp_gfx.decode_gim(data)


def test_gim_rejects_bad_signature_and_bad_palette_index() -> None:
    with pytest.raises(FormatError):
        psp_gfx.decode_gim(b"not a gim picture at all")
    palette = _gim_plane(
        psp_gfx.BLOCK_PALETTE, psp_gfx.FORMAT_RGBA8888, 0, 1, 1, 32, bytes(64)
    )
    image = _gim_plane(
        psp_gfx.BLOCK_IMAGE, psp_gfx.FORMAT_INDEX8, 0, 16, 8, 8, bytes([200]) * 128
    )
    with pytest.raises(FormatError):
        psp_gfx.decode_gim(_gim(image, palette))


@pytest.mark.parametrize(
    ("package", "expected"),
    [
        ("MS_05.PCK", 0x05),
        ("MS_80.PCK", 0x91),
        ("MS_B9.PCK", 0xCA),
        ("BOSS_00.PCK", 0x80),
        ("BOSS_10.PCK", 0x90),
        ("BOSS_11.PCK", None),
        ("MS2_000.PCK", None),
    ],
)
def test_monster_id_for_picture_package(package: str, expected: int | None) -> None:
    assert psp_gfx.monster_id_for(package) == expected


def test_map_record_resolves_names_through_the_elf_segment() -> None:
    base, file_offset = 0x08804000, 0x54
    table_end = psp_labyrinth.MAP_TABLE + psp_labyrinth.MAP_RECORD_BYTES * 2
    boot = bytearray(table_end + 64)
    boot[:4] = psp_tables.ELF_MAGIC
    struct.pack_into("<I", boot, psp_labyrinth.ELF_PHOFF_OFFSET, 0x34)
    struct.pack_into("<H", boot, psp_labyrinth.ELF_PHNUM_OFFSET, 1)
    struct.pack_into(
        "<5I", boot, 0x34, 1, file_offset, base, base, len(boot) - file_offset
    )
    boot[table_end : table_end + 11] = b"grid_a.bin\0"
    boot[table_end + 16 : table_end + 22] = b"new01\0"

    def address(pos: int) -> int:
        return pos - file_offset + base

    record = (
        address(table_end),
        30,
        1,
        76,
        0,
        0,
        address(table_end + 16),
        0,
        0x000D0002,
        1,
        0,
        0,
    )
    struct.pack_into(
        "<12I", boot, psp_labyrinth.MAP_TABLE + psp_labyrinth.MAP_RECORD_BYTES, *record
    )
    decoded = psp_labyrinth.read_map_record(
        psp_labyrinth.ElfImage.parse(bytes(boot)), 1
    )
    assert (decoded["grid_file"], decoded["message_bundle"]) == ("grid_a.bin", "new01")
    assert (decoded["tileset_id"], decoded["group_id"], decoded["name"]) == (
        30,
        76,
        None,
    )
    assert (decoded["unknown_32_low"], decoded["unknown_32_high"]) == (2, 13)


def _grid(width: int, height: int, values: list[int]) -> bytes:
    return struct.pack("<IHH", 0, width, height) + struct.pack(
        f"<{len(values)}H", *values
    )


def test_floor_is_built_from_grid_overlay_and_properties() -> None:
    properties = [0] * psp_labyrinth.PROPERTY_COUNT
    properties[2] = 0xF000
    files = {
        "EX_MAP001_AMD.BIN": _grid(2, 2, [1, 2, 2, 1]) + b"\0\0",
        "EX_MAP001_OUT.ACD": _grid(2, 2, [0, 5, 0, 0]),
        "MAP_01_00_ATT.BIN": struct.pack("<256H", *properties),
    }
    floor = psp_labyrinth.build_map("EX_MAP001", "MAP_01_00.PCK", files, {"id": 212,
                                    "tileset_id": 1, "message_bundle": "new01"})  # fmt: skip
    assert (floor["id"], floor["width"], floor["height"], floor["tileset"]) == (
        212,
        2,
        2,
        "MAP_01_00",
    )
    assert floor["layers"] == [
        {"name": "base", "tiles": [1, 2, 2, 1]},
        {"name": "objects_out_acd", "tiles": [0, 5, 0, 0]},
    ]
    assert floor["collision"] == [0, 0xF000, 0xF000, 0]
    with pytest.raises(FormatError):
        psp_labyrinth.read_grid(_grid(4, 4, [0]))


@needs_rom
@pytest.mark.rom
def test_rom_pictures_and_floors() -> None:
    with psp_iso.IsoImage.open(ROM_PATH) as iso:
        dpk = psp_archive.Dpk(iso.read_file(psp.ARCHIVE_PATH))
    ids = {psp_gfx.monster_id_for(name) for name in dpk.names()} - {None}
    assert ids == set(range(psp_tables.MONSTER_COUNT))
    assert len(psp_labyrinth.find_labyrinth_grids(dpk)) == 48
    picture = psp_gfx.decode_gim(dpk.load_pck("BOSS_0A.PCK")["BOSS_0A.GIM"])
    assert picture.size == (224, 224) and picture.getchannel("A").getbbox() is not None
