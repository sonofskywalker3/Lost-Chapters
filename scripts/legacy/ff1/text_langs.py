"""Dawn of Souls text in every language a ROM has: the tables the Soul of Chaos mod's text comes from.

Three dumps hold FF1's text: the USA ROM (English), the European ROM (English, German, French,
Italian, Spanish) and the Japanese ROM (Rev 1). The tables keep the USA ROM's indexes in all three,
so a line the mod takes from the USA ROM is found in the others by the same table and index.

Layouts (each address found by matching known lines and confirmed by decoding every index; the
proofs are in tests/test_legacy_ff1_text_langs.py):

- USA and Japan: one pointer per record field, straight to the string.
- Europe: each record field points to a block of five pointers, one per language, in the order
  English, German, French, Italian, Spanish (the dialogue has one table per language instead, listed
  at 0x20DEA8 in that order).

Text encodings:

- USA: English as full-width Shift-JIS letters (``text.decode_string`` folds them to ASCII).
- Europe: plain ASCII bytes; accented letters are two-byte codes 0x829F-0x834F that reuse kana
  codes (``EU_LETTERS``); other two-byte codes are Shift-JIS punctuation as in the USA ROM.
- Japan: Shift-JIS kept as it is (full-width letters and digits stay full-width, as FF1 PR's own
  Japanese writes them).

Menu icons (0x87xx) stay as ``{XXXX}`` codes in every language.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from legacy.common.binary import Rom
from legacy.common.errors import FormatError, UnsupportedRomError
from legacy.common.output import write_json

from .text import FIRST_TWO_BYTE_LEAD, MAX_STRING_BYTES, TERMINATOR, _decode_pair

US_SHA1 = "6472695d69661490f78245e2982e1e676c080be7"
EU_SHA1 = "200c4aaae84720f56c8140f7e8d0086292121c4b"
JP_SHA1 = "3d1c580b9b3007f6f910d80f4c7421f5d2e19dbe"

DIALOGUE_COUNT = 1280  # the event text table's entries (ids 0-0x4FF) in every dump
EU_LANGUAGE_ORDER = ("en", "de", "fr", "it", "es")
EU_DIALOGUE_LIST = 0x20DEA8  # five pointers: the language tables, in EU_LANGUAGE_ORDER

# The European font's accented letters, which take kana codes (read from the dialogue of all four
# languages: each code's words, e.g. 0x82B9 in "Gro?es", 0x8347 in "a?os", 0x829F in "?il").
EU_LETTERS: dict[int, str] = {
    0x829F: "Œ",
    0x82A0: "œ",
    0x82A1: "¡",
    0x82A2: "¿",
    **{0x82A3 + i: c for i, c in enumerate("ÀÁÂÄÇÈÉÊËÌÍÎÏÑÒÓÔÖÙÚÛÜßàáâäçè")},
    **{0x8340 + i: c for i, c in enumerate("éêëìíîïñòóôöùúûü")},
    0x81E1: "«",
    0x81E2: "»",
}


@dataclass(frozen=True)
class Table:
    """A table of records whose fields point at strings."""

    base: int  # file offset of the first record
    count: int
    stride: int
    fields: tuple[tuple[str, int], ...]  # (field name, byte offset in the record)


@dataclass(frozen=True)
class RomText:
    """Where one dump keeps the text the mod uses."""

    key: str
    encoding: str  # "us", "eu" or "jp"
    languages: tuple[str, ...]  # the order of a block's pointers (one entry: no blocks)
    dialogue: tuple[
        int, ...
    ]  # one event text table per language, in ``languages`` order
    tables: dict[str, Table]
    # the chest's gil word, which the chest routine appends to the amount for %0 of dialogue 0xF0:
    # strings at these addresses, then (Europe) the string of this language's pointer in the block
    gil: tuple[int, ...] = ()
    gil_block: int | None = None

    @property
    def blocks(self) -> bool:
        return len(self.languages) > 1


NAME = (("name", 0),)
GIL_TABLE = "chest_gil"  # one entry: the word after a chest's gil amount

ROMS: dict[str, RomText] = {
    US_SHA1: RomText(
        "ff12_gba_us",
        "us",
        ("en",),
        (0x211770,),
        {
            "monsters": Table(0x1DDD38, 195, 4, NAME),
            # key items, items, weapons, armour in one run of 12-byte records (name, name, text)
            "items": Table(0x19E650, 217, 12, (("name", 0), ("text", 8))),
            "spells": Table(0x1A1650, 116, 8, (("name", 0), ("text", 4))),
            "dungeons": Table(0x220D78, 4, 4, NAME),
        },
        gil=(0x212B78,),  # " gil": literal of the chest routine's gil branch 0x0805C99E
    ),
    EU_SHA1: RomText(
        "ff12_gba_eu",
        "eu",
        EU_LANGUAGE_ORDER,
        (0x220054, 0x236648, 0x24C3AC, 0x260F94, 0x275504),
        {
            "monsters": Table(0x1C8220, 195, 4, NAME),
            "items": Table(0x1AF1EC, 217, 8, (("name", 0), ("text", 4))),
            "spells": Table(0x1B69FC, 116, 8, (("name", 0), ("text", 4))),
            "dungeons": Table(0x2812E4, 4, 4, NAME),
        },
        gil=(0x27690C,),  # " ", then the language's word (gil branch 0x0805F172)
        gil_block=0x1B7FE0,
    ),
    JP_SHA1: RomText(
        "ff12_gba_jp",
        "jp",
        ("ja",),
        (0x2088A0,),
        {
            "monsters": Table(0x1D5018, 195, 4, NAME),
            "items": Table(0x199A80, 217, 12, (("name", 0), ("text", 8))),
            "spells": Table(0x19C478, 116, 8, (("name", 0), ("text", 4))),
            "dungeons": Table(0x2179C8, 4, 4, NAME),
        },
        gil=(0x209CA8,),  # "ギル" (gil branch 0x0805BD72)
    ),
}


def rom_text(sha1: str) -> RomText:
    """The layout of a supported dump; any other dump is refused, never guessed."""
    layout = ROMS.get(sha1)
    if layout is None:
        raise UnsupportedRomError(
            f"no text table addresses for the dump with SHA-1 {sha1}; supported: "
            + ", ".join(r.key for r in ROMS.values())
        )
    return layout


def _eu_pair(lead: int, trail: int) -> str:
    return EU_LETTERS.get(lead << 8 | trail) or _decode_pair(lead, trail)


def _jp_pair(lead: int, trail: int) -> str:
    try:
        return bytes((lead, trail)).decode("shift_jis")
    except UnicodeDecodeError:
        return f"{{{lead:02X}{trail:02X}}}"


def decode(rom: Rom, offset: int, encoding: str) -> str:
    """The string at ``offset`` in a dump of the given encoding."""
    pair = {"us": _decode_pair, "eu": _eu_pair, "jp": _jp_pair}[encoding]
    parts: list[str] = []
    pos = offset
    while True:
        if pos - offset > MAX_STRING_BYTES:
            raise FormatError(f"string at 0x{offset:X} has no terminator")
        byte = rom.u8(pos)
        if byte == TERMINATOR:
            return "".join(parts)
        if byte >= FIRST_TWO_BYTE_LEAD:
            parts.append(pair(byte, rom.u8(pos + 1)))
            pos += 2
        else:
            parts.append(chr(byte))
            pos += 1


def _string(rom: Rom, pointer: int, layout: RomText, lang: int) -> str | None:
    """The string a record field points at (through the language block in a blocked dump)."""
    if not rom.is_gba_pointer(pointer):
        return None
    target = rom.gba_pointer(pointer)
    if layout.blocks:
        if not rom.is_gba_pointer(target + 4 * lang):
            raise FormatError(f"language block at 0x{target:X} has no pointer {lang}")
        target = rom.gba_pointer(target + 4 * lang)
    return decode(rom, target, layout.encoding)


Strings = dict[str, list]


def read_language(rom: Rom, layout: RomText, lang: int) -> Strings:
    """Every table of one language: ``dialogue`` and each table's records, by index. A record of
    one field is its string; of several, a dict by field. A missing string is ``None``."""
    out: Strings = {}
    base = layout.dialogue[lang]
    out["dialogue"] = [
        decode(rom, rom.gba_pointer(base + 4 * i), layout.encoding)
        if rom.is_gba_pointer(base + 4 * i)
        else None
        for i in range(DIALOGUE_COUNT)
    ]
    for name, table in layout.tables.items():
        records: list = []
        for i in range(table.count):
            at = table.base + table.stride * i
            got = {f: _string(rom, at + off, layout, lang) for f, off in table.fields}
            records.append(got["name"] if len(got) == 1 else got)
        out[name] = records
    if layout.gil:
        word = "".join(decode(rom, at, layout.encoding) for at in layout.gil)
        if layout.gil_block is not None:
            word += decode(
                rom, rom.gba_pointer(layout.gil_block + 4 * lang), layout.encoding
            )
        out[GIL_TABLE] = [word]
    return out


def check_eu_list(rom: Rom, layout: RomText) -> None:
    """The European dialogue tables must be the ones its language list names."""
    listed = tuple(rom.gba_pointer(EU_DIALOGUE_LIST + 4 * i) for i in range(5))
    if listed != layout.dialogue:
        raise FormatError("the European dialogue list does not name the known tables")


def read_all(data: bytes, sha1: str) -> dict[str, Strings]:
    """Every language of a supported dump: ``{lang: {table: [...]}}``."""
    layout = rom_text(sha1)
    rom = Rom(data)
    if layout.encoding == "eu":
        check_eu_list(rom, layout)
    return {
        lang: read_language(rom, layout, i) for i, lang in enumerate(layout.languages)
    }


# FF1 PR's languages each dump gives (the European English is not used: the USA ROM's is the mod's)
WANTED = {
    "ff12_gba_us": ("en",),
    "ff12_gba_eu": ("de", "fr", "it", "es"),
    "ff12_gba_jp": ("ja",),
}
LANG_DIR = Path("text") / "lang"


def write_languages(data: bytes, sha1: str, out_dir: Path) -> dict[str, int]:
    """``<out_dir>/text/lang/<lang>.json`` for each FF1 PR language the dump has; the number of
    strings written per language."""
    layout = rom_text(sha1)
    counts = {}
    for lang, tables in read_all(data, sha1).items():
        if lang not in WANTED[layout.key]:
            continue
        write_json(out_dir / LANG_DIR / f"{lang}.json", tables)
        counts[f"text_{lang}"] = sum(
            sum(1 for v in (r.values() if isinstance(r, dict) else [r]) if v)
            for records in tables.values()
            for r in records
        )
    return counts
