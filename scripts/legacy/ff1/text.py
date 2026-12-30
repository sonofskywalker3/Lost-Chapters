"""Dawn of Souls text: zero-terminated strings of ASCII bytes and two-byte Shift-JIS codes.

By release (``Region.encoding``):

- "us": English as full-width Shift-JIS letters, which are folded to ASCII here.
- "eu": plain ASCII bytes; accented letters are two-byte codes 0x829F-0x834F that reuse kana codes
  (``EU_LETTERS``); other two-byte codes are Shift-JIS punctuation as in the USA ROM. A name's pointer
  leads to a block of one pointer per language (``Region.languages``) instead of to the string.
- "jp": Shift-JIS kept as it is (full-width letters and digits stay full-width, as FF1 PR's own
  Japanese writes them).

Codes that are not Shift-JIS characters (menu icons, glyphs added by the game) are kept as
``{XXXX}`` so that nothing is lost. A ``%`` introduces a run-time substitution and is left as is.
"""

from __future__ import annotations

from legacy.common.binary import GBA_ROM_BASE, Rom, gba_offset
from legacy.common.errors import FormatError

from .regions import region_of

TERMINATOR = 0x00
FIRST_TWO_BYTE_LEAD = 0x80  # every byte from here up starts a two-byte code
FULLWIDTH_FIRST = 0xFF01  # Unicode full-width forms map onto ASCII by a fixed distance
FULLWIDTH_LAST = 0xFF5E
FULLWIDTH_TO_ASCII = 0xFEE0
IDEOGRAPHIC_SPACE = 0x3000
# Longer than any string in the game; guards against a bad pointer.
MAX_STRING_BYTES = 4096
# Shift-JIS punctuation by the mark the game draws for it.
_PUNCTUATION = {
    0x2019: "'",
    0x2018: "'",
    0x201C: '"',
    0x201D: '"',
    0x2212: "-",
    0x2015: "-",
    # 0x815D: a hyphen by its code; the game's font draws a long dash, which FF1 PR writes too
    0x2010: "—",
    0xFFE5: "\\",
}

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


def _decode_pair(lead: int, trail: int) -> str:
    try:
        char = bytes((lead, trail)).decode("shift_jis")
    except UnicodeDecodeError:
        return f"{{{lead:02X}{trail:02X}}}"
    code = ord(char)
    if FULLWIDTH_FIRST <= code <= FULLWIDTH_LAST:
        return chr(code - FULLWIDTH_TO_ASCII)
    if code == IDEOGRAPHIC_SPACE:
        return " "
    return _PUNCTUATION.get(code, char)


def _eu_pair(lead: int, trail: int) -> str:
    return EU_LETTERS.get(lead << 8 | trail) or _decode_pair(lead, trail)


def _jp_pair(lead: int, trail: int) -> str:
    try:
        return bytes((lead, trail)).decode("shift_jis")
    except UnicodeDecodeError:
        return f"{{{lead:02X}{trail:02X}}}"


_PAIRS = {"us": _decode_pair, "eu": _eu_pair, "jp": _jp_pair}


def decode_string(rom: Rom, offset: int) -> str:
    """Decode the string that starts at ``offset``, as the ROM's release writes them."""
    pair = _PAIRS[region_of(rom).encoding]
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


def string_at_pointer(rom: Rom, pointer_offset: int) -> str:
    """Decode the string a pointer refers to; a null or non-cartridge pointer gives ``""``."""
    if not rom.is_gba_pointer(pointer_offset):
        return ""
    return decode_string(rom, rom.gba_pointer(pointer_offset))


def block_string(rom: Rom, address: int, language: int = 0) -> str:
    """The string of one language in the pointer block at a cartridge address; ``""`` for no block."""
    if not GBA_ROM_BASE <= address < GBA_ROM_BASE + len(rom):
        return ""
    pointer = gba_offset(address) + 4 * language
    if not rom.is_gba_pointer(pointer):
        raise FormatError(f"language block at 0x{address:X} has no pointer {language}")
    return decode_string(rom, rom.gba_pointer(pointer))


def name_at_pointer(rom: Rom, pointer_offset: int, language: int = 0) -> str:
    """Decode a name or description: like ``string_at_pointer``, through the language block of a
    release that has several languages."""
    if region_of(rom).blocks:
        return block_string(rom, rom.u32(pointer_offset), language)
    return string_at_pointer(rom, pointer_offset)


def strip_icon(name: str) -> str:
    """Remove the leading menu-icon code from an item, equipment or spell name."""
    while name.startswith("{") and "}" in name:
        name = name[name.index("}") + 1 :]
    return name
