"""Text of the PSP release: ``.MSG`` string banks and the ``.FIF`` font tables that encode them.

Strings are not stored as character codes. Each package that shows text carries its own font
sheet (a GIM picture), a ``.FIF`` table that says which glyph of the sheet draws each character,
and ``.MSG`` banks whose strings are lists of glyph numbers. Decoding a string therefore means
inverting the ``.FIF`` of the same package.

``.FIF``: u16 glyph height, u16 glyph count, then one u16 per character code 0-137 giving the
glyph number (0xFFFF: character not in this font). Entry 0 is the glyph number used as the
string terminator. Glyph metrics follow and are not needed here.

``.MSG``: 4 zero bytes, the tag ``TEXT``, a version byte, u16 string count at +9, u32 total size
at +12, then one u32 offset per string at +16. A string is a UTF-8 sequence of numbers: a number
that the font table maps is a glyph; the terminator ends the string; anything else is a picture
code from the shared icon sheet (equipment type icons in item names) and is written here as
``{xx}`` with the code in hex.

Layouts were worked out from the data and checked by reading the decoded English text.
"""

from __future__ import annotations

import re
import struct

from legacy.common.errors import FormatError

FIF_TABLE_OFFSET = 4
# Number of character codes in every font table of this release (codes 0-137).
FIF_CHARACTER_COUNT = 138
FIF_UNMAPPED = 0xFFFF
ASCII_LIMIT = 0x80
MSG_TAG = b"TEXT"
MSG_TAG_OFFSET = 4
MSG_COUNT_OFFSET = 9
MSG_SIZE_OFFSET = 12
MSG_OFFSETS_OFFSET = 16
MSG_SUFFIX = ".MSG"
FIF_SUFFIX = ".FIF"
# Private font tables are named after their bank with a leading underscore.
PRIVATE_FIF_PREFIX = "_"
ICON_TOKEN = re.compile(r"^\{([0-9a-f]{2,})\}")
LINE_BREAK = "\n"


def read_fif(fif: bytes) -> tuple[int, dict[int, str]]:
    """Return (terminator glyph, {glyph number: character}) from a font table."""
    end = FIF_TABLE_OFFSET + FIF_CHARACTER_COUNT * 2
    if len(fif) < end:
        raise FormatError("font table is shorter than its character map")
    table = struct.unpack_from(f"<{FIF_CHARACTER_COUNT}H", fif, FIF_TABLE_OFFSET)
    glyphs: dict[int, str] = {}
    for code in range(1, FIF_CHARACTER_COUNT):
        glyph = table[code]
        if glyph == FIF_UNMAPPED or glyph in glyphs:
            continue
        if code == ord(LINE_BREAK) or code >= ord(" "):
            glyphs[glyph] = chr(code) if code < ASCII_LIMIT else f"<{code:02x}>"
    return table[0], glyphs


def read_msg(msg: bytes, terminator: int, glyphs: dict[int, str]) -> list[str]:
    """Decode every string of a bank with an inverted font table."""
    if msg[MSG_TAG_OFFSET : MSG_TAG_OFFSET + len(MSG_TAG)] != MSG_TAG:
        raise FormatError("string bank has no TEXT tag")
    count = struct.unpack_from("<H", msg, MSG_COUNT_OFFSET)[0]
    total = struct.unpack_from("<I", msg, MSG_SIZE_OFFSET)[0]
    if total > len(msg) or MSG_OFFSETS_OFFSET + 4 * count > total:
        raise FormatError("string bank header does not fit its data")
    offsets = list(struct.unpack_from(f"<{count}I", msg, MSG_OFFSETS_OFFSET))
    offsets.append(total)
    strings = []
    for index in range(count):
        start, stop = offsets[index], offsets[index + 1]
        if not start <= stop <= total:
            raise FormatError(f"string {index} has offsets outside the bank")
        body = msg[start:stop].decode("utf-8", "replace")
        parts: list[str] = []
        for char in body:
            number = ord(char)
            if number == terminator:
                break
            parts.append(glyphs.get(number, f"{{{number:02x}}}"))
        strings.append("".join(parts))
    return strings


def read_package_text(files: dict[str, bytes]) -> dict[str, list[str]]:
    """Decode every ``.MSG`` bank of an unpacked package; keys are bank names without suffix."""
    fonts = {name: data for name, data in files.items() if name.endswith(FIF_SUFFIX)}
    out: dict[str, list[str]] = {}
    for name, data in files.items():
        if not name.endswith(MSG_SUFFIX):
            continue
        stem = name[: -len(MSG_SUFFIX)]
        fif = fonts.get(PRIVATE_FIF_PREFIX + stem + FIF_SUFFIX)
        if fif is None and fonts:
            fif = next(iter(fonts.values()))
        if fif is None:
            raise FormatError(f"{name} has no font table in its package")
        terminator, glyphs = read_fif(fif)
        out[stem] = read_msg(data, terminator, glyphs)
    return out


def split_icon(text: str) -> tuple[int | None, str]:
    """Split a leading ``{xx}`` picture code from a name: returns (code or None, bare name)."""
    match = ICON_TOKEN.match(text)
    if match is None:
        return None, text
    return int(match.group(1), 16), text[match.end() :]
