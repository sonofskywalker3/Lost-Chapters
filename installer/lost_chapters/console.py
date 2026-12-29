"""The mod loader's text window (BepInEx's console), which this program switches off once in a loader it put in.

BepInEx (be.697, seen by running its own ``ConfigFile`` on such files) minds capital letters, takes the last value of
a setting given twice, and completes a file that holds only this setting, keeping the setting.
"""

from __future__ import annotations

import re

SECTION, KEY = b"[Logging.Console]", b"Enabled"
OFF = b"false"
BOM = b"\xef\xbb\xbf"
LINE_ENDS = (b"\r", b"\n")
LINE = re.compile(rb"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+")
SETTING = re.compile(
    rb"(?P<before>[^=]*=[ \t]*)(?P<value>[^\r\n]*?)(?P<after>[ \t]*[\r\n]*)"
)


def switched_off(settings: bytes) -> bytes:
    """``settings`` with the window off; every other byte stays as it is."""
    end = b"\r\n" if b"\r\n" in settings or not settings else b"\n"
    lines = LINE.findall(settings)
    header, found = places(lines)
    if found is not None:
        parts = SETTING.fullmatch(lines[found])
        if parts and parts["value"].lower() != OFF:
            lines[found] = parts["before"] + OFF + parts["after"]
        return b"".join(lines)
    if header is None:
        if lines and not lines[-1].endswith(LINE_ENDS):
            lines[-1] += end
        header = len(lines)
        lines.append(SECTION + end)
    elif not lines[header].endswith(LINE_ENDS):
        lines[header] += end
    lines.insert(header + 1, KEY + b" = " + OFF + end)
    return b"".join(lines)


def places(lines: list[bytes]) -> tuple[int | None, int | None]:
    """The lines with the section's name and with the setting, the last of each as the loader reads them."""
    header = found = None
    inside = False
    for number, line in enumerate(lines):
        text = line.removeprefix(BOM).strip()
        if text.startswith(b"#"):
            continue
        if text.startswith(b"[") and text.endswith(b"]"):
            inside = text == SECTION
            header = number if inside else header
        elif inside and b"=" in text and text.split(b"=", 1)[0].strip() == KEY:
            found = number
    return header, found
