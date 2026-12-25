from __future__ import annotations

import io
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from legacy.common.errors import FormatError
from legacy.ff1 import (
    psp,
    psp_archive,
    psp_iso,
    psp_labyrinth,
    psp_tables,
    psp_text,
)

ROM_PATH = (
    Path(__file__).resolve().parent.parent
    / "experiments"
    / "roms"
    / "Final Fantasy - 20th Anniversary Edition (USA) (En,Ja) (FW3.03).iso"
)
needs_rom = pytest.mark.skipif(not ROM_PATH.exists(), reason="PSP ISO not present")

SECTOR = psp_iso.SECTOR_BYTES


def _dir_record(name: bytes, sector: int, size: int, is_dir: bool) -> bytes:
    body = bytearray(33)
    struct.pack_into("<I", body, 2, sector)
    struct.pack_into("<I", body, 10, size)
    body[25] = psp_iso.FLAG_DIRECTORY if is_dir else 0
    body[32] = len(name)
    body += name
    if len(body) % 2:
        body.append(0)
    body[0] = len(body)
    return bytes(body)


def _iso(payload: bytes) -> bytes:
    """An image with /DIR/FILE.BIN;1: root at sector 18, DIR at 19, the file at 20."""
    image = bytearray(SECTOR * 21)
    image[16 * SECTOR] = psp_iso.DESCRIPTOR_PRIMARY
    image[16 * SECTOR + 1 : 16 * SECTOR + 6] = psp_iso.STANDARD_ID
    root = _dir_record(b"\x00", 18, SECTOR, True)
    image[16 * SECTOR + 156 : 16 * SECTOR + 156 + len(root)] = root
    root_dir = root + _dir_record(b"\x01", 18, SECTOR, True)
    root_dir += _dir_record(b"DIR", 19, SECTOR, True)
    image[18 * SECTOR : 18 * SECTOR + len(root_dir)] = root_dir
    sub = _dir_record(b"\x00", 19, SECTOR, True) + _dir_record(
        b"\x01", 18, SECTOR, True
    )
    sub += _dir_record(b"FILE.BIN;1", 20, len(payload), False)
    image[19 * SECTOR : 19 * SECTOR + len(sub)] = sub
    image[20 * SECTOR : 20 * SECTOR + len(payload)] = payload
    return bytes(image)


def test_iso_reads_file_by_path_and_walks() -> None:
    iso = psp_iso.IsoImage(io.BytesIO(_iso(b"payload")))
    assert iso.read_file("dir/file.bin") == b"payload"
    assert iso.walk() == ["DIR/FILE.BIN"]


def test_iso_rejects_missing_file_and_bad_image() -> None:
    iso = psp_iso.IsoImage(io.BytesIO(_iso(b"x")))
    with pytest.raises(FormatError):
        iso.read_file("DIR/NOPE.BIN")
    with pytest.raises(FormatError):
        psp_iso.IsoImage(io.BytesIO(bytes(SECTOR * 17)))


@pytest.mark.parametrize(
    ("offset", "value"),
    [
        (0, 200),  # record length runs past the directory extent
        (0, 10),  # record length shorter than its fixed fields
        (32, 40),  # name longer than the record
    ],
)
def test_iso_rejects_directory_record_outside_its_extent(
    offset: int, value: int
) -> None:
    image = bytearray(_iso(b"x"))
    record = 19 * SECTOR + 2 * len(_dir_record(b"\x00", 19, SECTOR, True))
    image[record + offset] = value
    # Make the directory extent end exactly where its last (unmodified) record ends.
    struct.pack_into("<I", image, 18 * SECTOR + 2 * 34 + 10, 112)
    with pytest.raises(FormatError):
        psp_iso.IsoImage(io.BytesIO(bytes(image))).read_file("DIR/FILE.BIN")


def _wp16(words: list[tuple[bool, int]], size: int) -> bytes:
    flags = sum(1 << bit for bit, (literal, _) in enumerate(words) if literal)
    body = b"".join(struct.pack("<H", word) for _, word in words)
    return psp_archive.WP16_MAGIC + struct.pack("<II", size, flags) + body


def test_wp16_literals_back_reference_and_limit() -> None:
    # Two literal words "abcd", then copy 2 words from 2 words back, then the end marker.
    reference = (2 << psp_archive.WP16_DISTANCE_SHIFT) | 0
    stream = _wp16([(True, 0x6261), (True, 0x6463), (False, reference), (False, 0)], 8)
    assert psp_archive.wp16_decompress(stream) == b"abcdabcd"
    assert psp_archive.wp16_decompress(stream, limit=3) == b"abc"
    assert psp_archive.wp16_decompress(b"raw data") == b"raw data"


def test_wp16_reference_before_start_reads_zeros_and_truncation_raises() -> None:
    reference = (4 << psp_archive.WP16_DISTANCE_SHIFT) | 0
    stream = _wp16([(True, 0x6261), (False, reference)], 6)
    assert psp_archive.wp16_decompress(stream) == b"ab\0\0\0\0"
    with pytest.raises(FormatError):
        psp_archive.wp16_decompress(_wp16([(True, 0x6261)], 8))


def test_wp16_early_terminator_is_rejected_but_limit_still_reads_a_prefix() -> None:
    stream = _wp16([(True, 0x6261), (True, 0x6463), (False, 0)], 8)
    with pytest.raises(FormatError):
        psp_archive.wp16_decompress(stream)
    assert psp_archive.wp16_decompress(stream, limit=4) == b"abcd"


def test_dpk_member_must_unpack_to_its_indexed_size() -> None:
    image = bytearray(_dpk({"X.BIN": b"abcd"}))
    record = psp_archive.DPK_HEADER_BYTES + psp_archive.DPK_NAME_BYTES
    struct.pack_into("<HIII", image, record, 7, len(image) - 4, 4, 9)
    with pytest.raises(FormatError):
        psp_archive.Dpk(bytes(image)).load("X.BIN")


def _pck(files: dict[str, bytes]) -> bytes:
    head = psp_archive.PCK_HEADER_BYTES + psp_archive.PCK_RECORD_BYTES * len(files)
    blob = bytearray(
        struct.pack("<I", len(files)).ljust(psp_archive.PCK_HEADER_BYTES, b"\0")
    )
    data = bytearray()
    for name, content in files.items():
        blob += name.encode().ljust(psp_archive.PCK_NAME_BYTES, b"\0")
        blob += struct.pack("<H", sum(name.encode()))
        blob += struct.pack("<III", head + len(data), len(content), len(content))
        data += content
    return bytes(blob + data)


def _dpk(members: dict[str, bytes]) -> bytes:
    head = psp_archive.DPK_HEADER_BYTES + psp_archive.DPK_RECORD_BYTES * len(members)
    records = bytearray()
    data = bytearray()
    for name, content in members.items():
        records += name.encode().ljust(psp_archive.DPK_NAME_BYTES, b"\0")
        records += struct.pack("<HIII", 7, head + len(data), len(content), len(content))
        data += content
    total = head + len(data)
    return struct.pack("<IIII", len(members), total, 0, 0) + bytes(records + data)


def test_dpk_index_and_inner_package() -> None:
    inner = _pck({"A.BIN": b"one", "B.GIM": b"three"})
    dpk = psp_archive.Dpk(_dpk({"X.PCK": inner, "Y.NPK": b"zz"}))
    assert dpk.names() == ["X.PCK", "Y.NPK"]
    assert dpk.load_pck("X.PCK") == {"A.BIN": b"one", "B.GIM": b"three"}
    assert dpk.list_pck("X.PCK") == ["A.BIN", "B.GIM"]
    with pytest.raises(FormatError):
        dpk.load("MISSING")
    with pytest.raises(FormatError):
        psp_archive.read_dpk_index(_dpk({"X": b"1"})[:-1])


def _fif(mapping: dict[int, int], terminator: int) -> bytes:
    table = [psp_text.FIF_UNMAPPED] * psp_text.FIF_CHARACTER_COUNT
    table[0] = terminator
    for code, glyph in mapping.items():
        table[code] = glyph
    return struct.pack("<HH", 12, len(mapping)) + struct.pack(f"<{len(table)}H", *table)


def _msg(strings: list[bytes]) -> bytes:
    start = psp_text.MSG_OFFSETS_OFFSET + 4 * len(strings)
    offsets, body = [], b""
    for text in strings:
        offsets.append(start + len(body))
        body += text
    header = (
        bytes(4) + psp_text.MSG_TAG + b"\x01" + struct.pack("<H", len(strings)) + b"\0"
    )
    header += struct.pack("<I", start + len(body))
    return header + struct.pack(f"<{len(strings)}I", *offsets) + body


def test_text_bank_decodes_through_its_font_table() -> None:
    fif = _fif({ord("H"): 1, ord("i"): 2}, terminator=3)
    # Second string starts with picture code 0x80 (stored as UTF-8) before two glyphs.
    msg = _msg([bytes([1, 2, 3]), "\x80".encode() + bytes([2, 1, 3])])
    banks = psp_text.read_package_text({"NAMES.MSG": msg, "_NAMES.FIF": fif})
    assert banks == {"NAMES": ["Hi", "{80}iH"]}
    assert psp_text.split_icon("{80}iH") == (0x80, "iH")
    assert psp_text.split_icon("Hi") == (None, "Hi")
    with pytest.raises(FormatError):
        psp_text.read_msg(b"\0" * 32, 3, {})


def _boot() -> bytearray:
    size = psp_tables.SPELL_TABLE + psp_tables.SPELL_ROW_BYTES * psp_tables.SPELL_COUNT
    boot = bytearray(size)
    boot[:4] = psp_tables.ELF_MAGIC
    return boot


def _names() -> psp_tables.Names:
    return psp_tables.Names(
        monsters=[f"m{i}" for i in range(psp_tables.MONSTER_COUNT)],
        spells=[f"{{86}}s{i}" for i in range(psp_tables.PLAYER_SPELL_COUNT)],
        abilities=[f"a{i}" for i in range(4)],
        weapons=[f"{{79}}w{i}" for i in range(70)],
        armor=[f"{{83}}r{i}" for i in range(80)],
    )


def test_monster_row_and_ai_row_decode() -> None:
    boot = _boot()
    monster = 0xC3
    row = struct.pack("<HHHBB8BHBBBBHHBBB", 1, 2, 30000, 255, 5, 10, 20, 3, 40, 50, 60, 70, 1,
                      4, 0, 0, 200, 0, 0x10, 0x3FFF, 2, 9, 100)  # fmt: skip
    start = psp_tables.MONSTER_TABLE + psp_tables.MONSTER_ROW_BYTES * monster
    boot[start : start + len(row)] = row
    struct.pack_into("<H", boot, psp_tables.WEAPON_NAME_IDS + 4 * 9, 66)
    boot[psp_tables.MONSTER_AI_ID_TABLE + monster] = 5
    ai = bytes(
        [
            48,
            32,
            1,
            5,
            0xFF,
            0xFF,
            0xFF,
            0xFF,
            0xFF,
            0xFF,
            0xFF,
            2,
            0xFF,
            0xFF,
            0xFF,
            0xFF,
        ]
    )
    ai_start = psp_tables.AI_TABLE + psp_tables.AI_ROW_BYTES * 5
    boot[ai_start : ai_start + 16] = ai
    decoded = psp_tables.read_monster(bytes(boot), _names(), monster)
    assert decoded["hp"] == 30000 and decoded["ai_id"] == 5 and decoded["attack"] == 50
    assert decoded["magic_defense"] == 200 and decoded["resist"] == 0x3FFF
    assert (decoded["drop_type"], decoded["drop_id"], decoded["drop_name"]) == (
        "weapon",
        9,
        "w66",
    )
    script = psp_tables.read_ai(bytes(boot), _names(), monster)
    assert (script["spell_chance"], script["ability_chance"]) == (48, 32)
    # Spell 1 is the first white spell, spell 5 the first black one (banked after 32 white).
    assert script["spells"] == [{"id": 1, "name": "s0"}, {"id": 5, "name": "s32"}]
    assert script["abilities"] == [{"id": 0x43, "name": "a2"}]
    with pytest.raises(FormatError):
        psp_tables.read_monster(bytes(boot), _names(), psp_tables.MONSTER_COUNT)


def test_equipment_rows_use_the_name_id_table() -> None:
    boot = _boot()
    weapon = struct.pack("<HHBBBBHB4bBBBHII", 3, 0x0909, 125, 20, 0, 0, 0, 0, 18, -2, 0, 0, 30,
                         0, 0, 0, 99900, 100)  # fmt: skip
    start = psp_tables.WEAPON_TABLE + psp_tables.EQUIPMENT_ROW_BYTES * 65
    boot[start : start + 28] = weapon
    struct.pack_into("<H", boot, psp_tables.WEAPON_NAME_IDS + 4 * 65, 64)
    armor = struct.pack("<HHBBBBH4bBBIII", 4, 0x0202, 19, 0, 30, 0, 0x3FFF, 0, 0, 1, -1, 0, 0,
                        0, 500, 250)  # fmt: skip
    start = psp_tables.ARMOR_TABLE + psp_tables.EQUIPMENT_ROW_BYTES * 45
    boot[start : start + 28] = armor
    struct.pack_into("<H", boot, psp_tables.ARMOR_NAME_IDS + 4 * 45, 70)
    data = bytes(boot)
    assert psp_tables.psp_only_weapon_ids(data) == [65]
    assert psp_tables.psp_only_armor_ids(data) == [45]
    decoded = psp_tables.read_weapon(data, _names(), 65)
    assert (decoded["name"], decoded["icon"], decoded["attack"]) == ("w64", 0x79, 125)
    assert (decoded["strength"], decoded["stamina"], decoded["price"]) == (
        18,
        -2,
        99900,
    )
    decoded = psp_tables.read_armor(data, _names(), 45)
    assert (decoded["name"], decoded["defense"], decoded["evasion"]) == ("r70", 19, 30)
    assert (decoded["resist"], decoded["intellect"], decoded["sell_price"]) == (
        0x3FFF,
        -1,
        250,
    )


def test_spell_row_and_formation_row_decode() -> None:
    boot = _boot()
    start = psp_tables.SPELL_TABLE + psp_tables.SPELL_ROW_BYTES * 0x42
    boot[start : start + 14] = struct.pack(
        "<BBHHBBBBHH", 2, 1, 100, 0x20, 1, 31, 107, 0, 0, 0
    )
    spell = psp_tables.read_spell(bytes(boot), _names(), 0x42)
    assert (spell["name"], spell["power"], spell["element"]) == ("a1", 100, 0x20)
    assert (spell["effect_type"], spell["animation"], spell["accuracy"]) == (1, 31, 107)
    start = psp_tables.FORMATION_TABLE + psp_tables.FORMATION_ROW_BYTES * 0x260
    boot[start : start + 15] = bytes(
        [3, 1, 4, 0xC3, 1, 1, 7, 0, 0, 0xFF, 0, 0, 0xFF, 0, 0]
    )
    formation = psp_tables.read_formation(bytes(boot), _names(), 0x260)
    assert (formation["config"], formation["cannot_run"]) == (3, True)
    assert formation["groups"] == [
        {"monster_id": 0xC3, "name": "m195", "min": 1, "max": 1}
    ]
    with pytest.raises(FormatError):
        psp_tables.check_executable(b"MZ" + bytes(64))


def test_labyrinth_grids_are_found_from_package_directories() -> None:
    package = _pck(
        {"EX_MAP004_2_AMD.BIN": b"", "MAP_01_00_00_AMD.BIN": b"", "EX_MAP004.GIM": b""}
    )
    dpk = psp_archive.Dpk(_dpk({"MAP_01_00.PCK": package, "MS_00.PCK": _pck({})}))
    assert psp_labyrinth.find_labyrinth_grids(dpk) == {"EX_MAP004_2": "MAP_01_00.PCK"}


@needs_rom
@pytest.mark.rom
def test_rom_extraction_counts(tmp_path: Path) -> None:
    kinds = frozenset(
        {psp.KIND_MONSTERS, psp.KIND_EQUIPMENT, psp.KIND_LABYRINTH, psp.KIND_TEXT}
    )
    counts = psp.extract_psp(ROM_PATH, tmp_path, kinds)
    assert counts["psp_monsters"] == 8 and counts["psp_ai"] == 8
    assert (counts["psp_weapons"], counts["psp_armor"]) == (3, 5)
    assert counts["psp_map_records"] == 48 and counts["psp_formations"] == 104
    assert counts["psp_text_bundles"] == 34
    assert (tmp_path / "psp" / "monsters.json").exists()
