"""Dawn of Souls text: zero-terminated strings of ASCII bytes and two-byte Shift-JIS codes.

The English script is stored as full-width Shift-JIS letters, which are folded to ASCII here.
Codes that are not Shift-JIS characters (menu icons, glyphs added by the game) are kept as
``{XXXX}`` so that nothing is lost. A ``%`` introduces a run-time substitution and is left as is.
"""

from __future__ import annotations

from legacy.common.binary import Rom
from legacy.common.errors import FormatError

TERMINATOR = 0x00
FIRST_TWO_BYTE_LEAD = 0x80  # every byte from here up starts a two-byte code
FULLWIDTH_FIRST = 0xFF01  # Unicode full-width forms map onto ASCII by a fixed distance
FULLWIDTH_LAST = 0xFF5E
FULLWIDTH_TO_ASCII = 0xFEE0
IDEOGRAPHIC_SPACE = 0x3000
# Longer than any string in the game; guards against a bad pointer.
MAX_STRING_BYTES = 4096
# Shift-JIS punctuation the game draws as plain ASCII marks.
_PUNCTUATION = {
    0x2019: "'",
    0x2018: "'",
    0x201C: '"',
    0x201D: '"',
    0x2212: "-",
    0x2015: "-",
    0xFFE5: "\\",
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


def decode_string(rom: Rom, offset: int) -> str:
    """Decode the string that starts at ``offset``."""
    parts: list[str] = []
    pos = offset
    while True:
        if pos - offset > MAX_STRING_BYTES:
            raise FormatError(f"string at 0x{offset:X} has no terminator")
        byte = rom.u8(pos)
        if byte == TERMINATOR:
            return "".join(parts)
        if byte >= FIRST_TWO_BYTE_LEAD:
            parts.append(_decode_pair(byte, rom.u8(pos + 1)))
            pos += 2
        else:
            parts.append(chr(byte))
            pos += 1


def string_at_pointer(rom: Rom, pointer_offset: int) -> str:
    """Decode the string a pointer refers to; a null or non-cartridge pointer gives ``""``."""
    if not rom.is_gba_pointer(pointer_offset):
        return ""
    return decode_string(rom, rom.gba_pointer(pointer_offset))


def strip_icon(name: str) -> str:
    """Remove the leading menu-icon code from an item, equipment or spell name."""
    while name.startswith("{") and "}" in name:
        name = name[name.index("}") + 1 :]
    return name
