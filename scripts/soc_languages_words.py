"""The Soul of Chaos mod's own lines (not in any ROM) in each language; the comparison lists them with ``REASONS``.

- Floor banners ("B1"...): FF1 PR's own floor names (``MSGARA_NAME_01``-``05``: "B1", "1. UG",
  "1er sous-sol", "Piano -1", "S1", "Ｂ１Ｆ"), continued past B5 in the same pattern.
- Lines a language's ROM lacks (``ROM_GAPS``): the European ROM's Italian table points dialogue
  0x334 at its empty string, so the Italian
  original shows an empty box; the mod fixes that bug with the Spanish line's sense.
"""

from __future__ import annotations

import re

FLOOR_LABEL = re.compile(r"^B(\d+)$")
FLOOR_PATTERNS = {
    "en": "B{n}",
    "de": "{n}. UG",
    "fr": "{n}e sous-sol",
    "it": "Piano -{n}",
    "es": "S{n}",
    "ja": "Ｂ{fw}Ｆ",
}
FRENCH_FIRST_FLOOR = "1er sous-sol"
FULLWIDTH_DIGIT_OFFSET = 0xFEE0  # "1" + this = "１"


def wording(value: str, lang: str) -> str | None:
    """The mod's own English line ``value`` in ``lang`` (None: not one of the mod's own)."""
    m = FLOOR_LABEL.match(value)
    if m is None:
        return None
    n = int(m.group(1))
    if lang == "fr" and n == 1:
        return FRENCH_FIRST_FLOOR
    fw = "".join(chr(ord(c) + FULLWIDTH_DIGIT_OFFSET) for c in str(n))
    return FLOOR_PATTERNS[lang].format(n=n, fw=fw)


FLOOR_REASON = "floor banner past B5: FF1 PR's own floor names continued"
GAP_REASON = "the ROM lacks this line (the original's empty box): fixed"


def reason(value: str) -> str:
    """Why an English line has a mod wording in the other languages."""
    return FLOOR_REASON if FLOOR_LABEL.match(value) else GAP_REASON


# (language, table, index) -> the mod's wording for a line that language's ROM lacks
ROM_GAPS = {
    ("it", "dialogue", 0x334): "Vi ho dato una spintarella, vero?",
}
