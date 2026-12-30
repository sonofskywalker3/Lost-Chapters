"""Dawn of Souls text in every language a ROM has: the tables the Soul of Chaos mod's text comes from.

The USA release is in English, the European one in English, German, French, Italian and Spanish, the
Japanese ones in Japanese. The tables keep the same indexes in all of them, so a line the mod takes from
one language is found in the others by the same table and index. Where they are and how each release
stores its strings: ``regions`` and ``text``.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from legacy.common.binary import GBA_ROM_BASE, Rom
from legacy.common.errors import FormatError
from legacy.common.output import write_json

from . import layout
from .regions import region_of
from .text import block_string, decode_string, name_at_pointer

DIALOGUE_COUNT = 1280  # the event text table's entries (ids 0-0x4FF) in every dump
DUNGEON_NAMES = 4
GIL_TABLE = "chest_gil"  # one entry: the word after a chest's gil amount
CHOICE_TABLE = "choice"  # the words of the Right / Left choice, right first
LANG_DIR = Path("text") / "lang"

Strings = dict[str, list]


def _optional(rom: Rom, pointer: int, read: Callable[[], str]) -> str | None:
    return read() if rom.is_gba_pointer(pointer) else None


def right_left(rom: Rom, lang: int) -> list[str | None]:
    """The words of the Right / Left choice in one language."""
    at = region_of(rom).at
    if at.right_left_blocks is not None:
        blocks = at.right_left_blocks
        return [block_string(rom, GBA_ROM_BASE + b, lang) for b in blocks]
    if at.right_left is None:
        return [None, None]
    words = decode_string(rom, at.right_left).split("\n")
    if len(words) != 2:
        raise FormatError(f"the Right / Left choice has {len(words)} rows")
    return list(words)


def read_language(rom: Rom, lang: int) -> Strings:
    """Every table of one language, by index: ``dialogue``, ``monsters``, ``dungeons``, and ``items`` (key
    items, items, weapons, armour in one run) and ``spells``, whose records are a name and a text. A missing
    string is ``None``."""
    region = region_of(rom)
    at = region.at

    def name(pointer: int) -> str | None:
        return _optional(rom, pointer, lambda: name_at_pointer(rom, pointer, lang))

    def line(index: int) -> str | None:
        pointer = at.dialogue[lang] + 4 * index
        return _optional(
            rom, pointer, lambda: decode_string(rom, rom.gba_pointer(pointer))
        )

    def records(
        table: int, count: int, size: int, name_at: int = 0
    ) -> list[dict[str, str | None]]:
        return [
            {
                "name": name(table + size * i + name_at),
                "text": name(table + size * (i + 1) - 4),
            }
            for i in range(count)
        ]

    word = decode_string(rom, at.gil_word)
    if at.gil_word_block is not None:
        word += block_string(rom, GBA_ROM_BASE + at.gil_word_block, lang)
    return {
        "dialogue": [line(i) for i in range(DIALOGUE_COUNT)],
        "monsters": [
            name(at.monster_name_table + 4 * i) for i in range(layout.MONSTER_COUNT)
        ],
        "items": records(
            at.name_table, layout.NAME_COUNT, region.name_record_size, region.name_at
        ),
        "spells": records(
            at.spell_name_table, layout.SPELL_COUNT, layout.SPELL_NAME_RECORD_SIZE
        ),
        "dungeons": [name(at.dungeon_name_table + 4 * i) for i in range(DUNGEON_NAMES)],
        GIL_TABLE: [word],
        CHOICE_TABLE: right_left(rom, lang),
    }


def check_dialogue_list(rom: Rom) -> None:
    """The dialogue tables must be the ones the release's own list of them names (Europe has one)."""
    at = region_of(rom).at
    if at.dialogue_list is None:
        return
    listed = tuple(
        rom.gba_pointer(at.dialogue_list + 4 * i) for i in range(len(at.dialogue))
    )
    if listed != at.dialogue:
        raise FormatError("the dialogue list does not name the known tables")


def read_all(rom: Rom) -> dict[str, Strings]:
    """Every language of a ROM: ``{lang: {table: [...]}}``."""
    check_dialogue_list(rom)
    return {
        lang: read_language(rom, i) for i, lang in enumerate(region_of(rom).languages)
    }


def write_languages(rom: Rom, out_dir: Path) -> dict[str, int]:
    """``<out_dir>/text/lang/<lang>.json`` for each language the ROM has; the number of strings
    written per language."""
    counts = {}
    for lang, tables in read_all(rom).items():
        write_json(out_dir / LANG_DIR / f"{lang}.json", tables)
        counts[f"text_{lang}"] = sum(
            sum(1 for v in (r.values() if isinstance(r, dict) else [r]) if v)
            for records in tables.values()
            for r in records
        )
    return counts
