"""Dawn of Souls' releases (legacy.ff1.regions, eu_maps) and their text (text_langs): synthetic images, plus
the real ROMs when present (the proof of each table address)."""

from __future__ import annotations

import hashlib
import json
import struct
import sys
from dataclasses import fields, replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from legacy.common.binary import GBA_ROM_BASE, Rom
from legacy.common.errors import FormatError, UnsupportedRomError
from legacy.ff1 import eu_maps, layout, regions, tables, text
from legacy.ff1 import text_langs as tl

ROOT = Path(__file__).resolve().parent.parent
GIT_FILE_PREFIX = "gitdir:"


def roms_dir() -> Path:
    """experiments/roms of this checkout, or of the main checkout when this is a git worktree
    (a worktree has no experiments/ of its own: it is local-only)."""
    git = ROOT / ".git"
    if git.is_file() and not (ROOT / "experiments" / "roms").is_dir():
        gitdir = Path(
            git.read_text(encoding="utf-8").removeprefix(GIT_FILE_PREFIX).strip()
        )
        return (
            gitdir.parents[2] / "experiments" / "roms"
        )  # <main>/.git/worktrees/<name>
    return ROOT / "experiments" / "roms"


ROMS = roms_dir()
EU_ROM = ROMS / "Final Fantasy I & II - Dawn of Souls (Europe) (En,Fr,De,Es,It).gba"
JP_ROM = ROMS / "Final Fantasy I, II Advance (Japan) (Rev 1).gba"
US_ROM = ROMS / "Final Fantasy I & II - Dawn of Souls (USA).gba"
REAL_ROMS = {regions.USA: US_ROM, regions.EUROPE: EU_ROM, regions.JAPAN_REV_1: JP_ROM}
SIZE = 0x9000
DIALOGUE_AT = 0x100
MONSTERS_AT, NAMES_AT, FREE = 0x2000, 0x3000, 0x8000
CHOICE_AT, CHOICE_BLOCKS = 0x7F00, (0x7F20, 0x7F40)


class Image:
    def __init__(self) -> None:
        self.data = bytearray(SIZE)
        self.free = FREE
        self.data[CHOICE_AT : CHOICE_AT + 4] = b"R\nL\0"
        for block in CHOICE_BLOCKS:
            for lang in range(len(regions.EUROPE.languages)):
                self.pointer(block + 4 * lang, CHOICE_AT)

    def pointer(self, at: int, target: int) -> None:
        self.data[at : at + 4] = struct.pack("<I", GBA_ROM_BASE + target)

    def store(self, raw: bytes) -> int:
        at = self.free
        self.data[at : at + len(raw)] = raw
        self.free += (len(raw) + 4) & ~3
        return at

    def rom(self, like: regions.Region) -> Rom:
        """The image as a release stored like ``like``, with its text tables where this file puts them."""
        at = replace(
            like.at,
            dialogue=(DIALOGUE_AT,) * len(like.languages),
            monster_name_table=MONSTERS_AT,
            name_table=NAMES_AT,
            spell_name_table=NAMES_AT + 0x2000,
            dungeon_name_table=NAMES_AT + 0x4000,
            gil_word=NAMES_AT + 0x4100,
            gil_word_block=None,
            dialogue_list=None,
            right_left=None if like.at.right_left is None else CHOICE_AT,
            right_left_blocks=like.at.right_left_blocks and CHOICE_BLOCKS,
        )
        return regions.RegionRom(bytes(self.data), replace(like, at=at))


def test_european_text_reads_accents_from_kana_codes_and_keeps_icons() -> None:
    image = Image()
    # "{874F}Grüße ¡sí!": icon, ü = 0x834F, ß = 0x82B9, ¡ = 0x82A1, í = 0x8344
    raw = b"\x87\x4fGr\x83\x4f\x82\xb9e \x82\xa1s\x83\x44!\x00"
    at = image.store(raw)
    assert text.decode_string(image.rom(regions.EUROPE), at) == "{874F}Grüße ¡sí!"


def test_japanese_text_keeps_full_width_letters() -> None:
    image = Image()
    at = image.store("ＨＰ　ゆきだるま\n".encode("shift_jis") + b"\x00")
    kept = text.decode_string(image.rom(regions.JAPAN_REV_1), at)
    assert kept == "ＨＰ　ゆきだるま\n"
    assert text.decode_string(image.rom(regions.USA), at) == "HP ゆきだるま\n"


def test_a_european_record_points_at_one_string_per_language() -> None:
    image = Image()
    names = [image.store(n.encode() + b"\x00") for n in ("One", "", "", "", "Uno")]
    block = image.store(b"\x00" * 20)
    for i, at in enumerate(names):
        image.pointer(block + 4 * i, at)
    image.pointer(MONSTERS_AT, block)  # record 1 has no pointer: no string
    image.pointer(NAMES_AT + 8 + 4, block)  # item record 1: 8 bytes, its text the last
    image.pointer(DIALOGUE_AT, image.store(b"Hi\x00"))
    rom = image.rom(regions.EUROPE)
    english, spanish = tl.read_language(rom, 0), tl.read_language(rom, 4)
    assert english["monsters"][:2] == ["One", None]
    assert spanish["monsters"][:2] == ["Uno", None]
    assert spanish["items"][1] == {"name": None, "text": "Uno"}
    assert english["dialogue"][:2] == ["Hi", None]


@pytest.mark.parametrize(
    ("region", "name"), [(regions.USA, "あめ"), (regions.JAPAN_REV_1, "飴")]
)
def test_a_japanese_name_record_gives_the_name_with_kanji(
    region: regions.Region, name: str
) -> None:
    """A record holds the kana name, the kanji name and the text; the USA's holds one name twice."""
    image = Image()
    number = layout.FIRST_NAME["key_item"] + 2
    for i, word in enumerate(("あめ", "飴", "せつめい")):
        at = image.store(word.encode("shift_jis") + b"\x00")
        image.pointer(NAMES_AT + 12 * number + 4 * i, at)
    rom = image.rom(region)
    assert tables.content_name(rom, "key_item", 2) == name
    items = tl.read_language(rom, 0)["items"]
    assert items[number] == {"name": name, "text": "せつめい"}


def test_the_right_left_choice_is_one_string_of_two_rows_or_a_string_each() -> None:
    image = Image()
    for block, words in zip(
        CHOICE_BLOCKS, (("Right", "Rechts"), ("Left", "Links")), strict=True
    ):
        for i, word in enumerate(words):
            image.pointer(block + 4 * i, image.store(word.encode() + b"\x00"))
    assert tl.right_left(image.rom(regions.EUROPE), 1) == ["Rechts", "Links"]
    assert tl.right_left(image.rom(regions.USA), 0) == ["R", "L"]
    image.data[CHOICE_AT : CHOICE_AT + 3] = b"RL\0"
    with pytest.raises(FormatError):  # one row is no choice
        tl.right_left(image.rom(regions.USA), 0)


def test_an_unknown_dump_is_refused() -> None:
    with pytest.raises(UnsupportedRomError):
        regions.by_sha1("0" * 40)


def test_write_languages_writes_every_language_the_rom_has(tmp_path: Path) -> None:
    image = Image()
    image.pointer(MONSTERS_AT, image.store("ゴブリン".encode("shift_jis") + b"\x00"))
    counts = tl.write_languages(image.rom(regions.JAPAN_REV_1), tmp_path)
    files = {p.name: p for p in (tmp_path / tl.LANG_DIR).iterdir()}
    assert counts == {
        "text_ja": 3
    }  # and the two words of the choice and list(files) == ["ja.json"]
    written = json.loads(files["ja.json"].read_text(encoding="utf-8"))
    assert written["monsters"][:2] == ["ゴブリン", None]


def _map_routine(*code: int) -> Rom:
    """The start-up routine: ``code``, then the address of the two records it writes, and a record to copy."""
    raw = bytearray(0x80)
    struct.pack_into(f"<{len(code)}H", raw, 0, *code)
    struct.pack_into("<2I", raw, 0x20, 0x02001720, GBA_ROM_BASE + 0x30)
    struct.pack_into("<7I", raw, 0x30, *range(1, 8))
    return Rom(bytes(raw))


COPY_A_RECORD = (
    0xB530,  # push {r4, r5, lr}
    0x4C07,  # ldr r4, [pc, #28]: the records
    0x4807,  # ldr r0, [pc, #28]: the record to copy
    0xC82E,  # ldm r0!, {r1, r2, r3, r5}
    0xC42E,  # stm r4!, {r1, r2, r3, r5}
    0xC80E,  # ldm r0!, {r1, r2, r3}
    0xC40E,  # stm r4!, {r1, r2, r3}
)


def test_the_european_map_records_are_what_its_routine_writes() -> None:
    # the second record: only its type and door count are set
    second = (0x2009, 0x60A0, 0x3001, 0x61A0, 0xBC30)  # movs, str, adds, str, pop
    rom = _map_routine(*COPY_A_RECORD, *second)
    first, other = eu_maps.map_records(rom, (0, 0), 2)
    assert struct.unpack("<7I", first) == (1, 2, 3, 4, 5, 6, 7)
    assert struct.unpack("<7I", other) == (0, 0, 9, 0, 0, 0, 10)
    with pytest.raises(FormatError):  # an instruction it does not know is never skipped
        eu_maps.map_records(_map_routine(*COPY_A_RECORD, 0xDF05), (0, 0), 1)


def _sum(line: str) -> str:
    """A line's checksum: the game's words are not repeated here."""
    return hashlib.sha1(line.encode("utf-8")).hexdigest()[:12]


def real_rom(region: regions.Region) -> Rom:
    path = REAL_ROMS[region]
    if not path.exists():
        pytest.skip(f"no {path.name}")
    return regions.RegionRom(path.read_bytes(), region)


@pytest.mark.rom
@pytest.mark.parametrize("region", regions.REGIONS, ids=lambda r: r.key)
def test_every_table_of_a_release_lies_in_its_rom(region: regions.Region) -> None:
    rom = real_rom(region)
    assert hashlib.sha1(rom.data).hexdigest() == region.sha1
    for f in fields(region.at):
        value = getattr(region.at, f.name)
        for at in value if isinstance(value, tuple) else (value,):
            assert at is None or 0 < at < len(rom), f.name


@pytest.mark.rom
def test_real_tables_hold_the_usa_lines_at_the_same_index() -> None:
    """The proof of each address: known lines at the USA ROM's index, same icons and fields."""
    us, eu, jp = (tl.read_all(real_rom(r)) for r in regions.REGIONS)
    us, jp = us["en"], jp["ja"]
    line = 0x280  # what map 0x78's dwarf says
    firsts = [
        *(eu[c]["dialogue"][line] for c in ("de", "fr", "it", "es")),
        jp["dialogue"][line],
    ]
    names = [eu["fr"]["dungeons"][0], eu["fr"]["dungeons"][1], jp["dungeons"][3]]
    assert [_sum(s) for s in firsts + names] == [
        "6dd4b3737798",
        "5571ca76e30a",
        "599ff0d4dcd4",
        "b4b85c702c20",
        "2154e9cc8386",
        "4b4c45853097",
        "236cbc773c28",
        "abb17bd55424",
    ]
    assert eu["en"]["monsters"][128] == us["monsters"][128] == "Echidna"
    assert jp["monsters"][0] == "ゴブリン"
    # the chest's gil word each chest routine appends to the amount (dialogue 0xF0's %0)
    assert us["chest_gil"] == [" gil"] and jp["chest_gil"] == ["ギル"]
    eu_gil = [eu[c]["chest_gil"][0] for c in ("en", "de", "fr", "it", "es")]
    assert eu_gil == [" gil", " Gil", " gil", " guil", " guiles"]
    # every item and spell keeps the USA record's menu icon in every language
    for lang in (eu["de"], eu["es"], jp):
        for table in ("items", "spells"):
            for mine, theirs in zip(lang[table], us[table], strict=True):
                assert (mine["name"] or "")[:6].startswith("{87") == (
                    theirs["name"] or ""
                )[:6].startswith("{87")
