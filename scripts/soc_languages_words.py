"""The Soul of Chaos mod's own lines (not in any ROM) in each language; the comparison lists them with ``REASONS``.

- Floor banners ("B1"...): FF1 PR's own floor names (``MSGARA_NAME_01``-``05``: "B1", "1. UG",
  "1er sous-sol", "Piano -1", "S1", "Ｂ１Ｆ"), continued past B5 in the same pattern.
- The mark of a safe map, where Save and tents work (``SAFE``): after a floor's name
  ("B5 (Safe)"), and alone as the name of a dungeon's entrance ("Earthgift Shrine – Safe").
- Lines a language's ROM lacks (``ROM_GAPS``): the European ROM's Italian table points dialogue
  0x334 (a trickster's) at its empty string, so the Italian
  original shows an empty box; the mod fixes that bug with the Spanish line's sense.
- What an MP item says it does (``TRUE_HERE``): FF1 PR has spell charges, so three of
  the ROM's descriptions are not true in it. They follow FF1 PR's own lines for the Ethers.
"""

from __future__ import annotations

import re

SAFE_MARK = " (Safe)"
SAFE_PLACE = "Safe"
FLOOR_LABEL = re.compile(rf"^B(\d+)({re.escape(SAFE_MARK)})?$")
# the mark after a floor's name (it agrees with the word for a floor), and the entrance's name
SAFE = {
    "en": (SAFE_MARK, SAFE_PLACE),
    "de": (" (sicher)", "Sicher"),
    "fr": (" (sûr)", "Zone sûre"),
    "it": (" (sicuro)", "Zona sicura"),
    "es": (" (seguro)", "Zona segura"),
    "ja": ("（安全）", "安全"),
}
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
    mark, place = SAFE[lang]
    if value == SAFE_PLACE:
        return place
    m = FLOOR_LABEL.match(value)
    if m is None:
        return None
    n = int(m.group(1))
    if lang == "fr" and n == 1:
        name = FRENCH_FIRST_FLOOR
    else:
        fw = "".join(chr(ord(c) + FULLWIDTH_DIGIT_OFFSET) for c in str(n))
        name = FLOOR_PATTERNS[lang].format(n=n, fw=fw)
    return name + (mark if m.group(2) else "")


MOST_FLOORS = 99


def english(value: str, lang: str) -> str | None:
    """The English of a line of the mod's own that reads ``value`` in ``lang``; None: not one."""
    if lang == "en":
        return value if wording(value, lang) is not None else None
    lines = [SAFE_PLACE]
    for n in range(1, MOST_FLOORS + 1):
        lines += [f"B{n}", f"B{n}{SAFE_MARK}"]
    return next((line for line in lines if wording(line, lang) == value), None)


FLOOR_REASON = "floor banner past B5: FF1 PR's own floor names continued"
SAFE_REASON = "the mark of a map where Save and tents work: the mod's own"
GAP_REASON = "the ROM lacks this line (the original's empty box): fixed"


def reason(value: str) -> str:
    """Why an English line has a mod wording in the other languages."""
    if value == SAFE_PLACE or value.endswith(SAFE_MARK):
        return SAFE_REASON
    return FLOOR_REASON if FLOOR_LABEL.match(value) else GAP_REASON


# (language, table, index) -> the mod's wording for a line that language's ROM lacks
ROM_GAPS = {
    ("it", "dialogue", 0x334): "Vi ho dato una spintarella, vero?",
}

TRUE_HERE_REASON = (
    "what the item does with FF1 PR's spell charges, where the ROM's line is not true"
)
# key -> language -> the line that takes the place of the ROM's
TRUE_HERE = {
    "MSG_SOC_ITEM_INF_05": {  # Turbo Ether: the ROM's 150 MP, three times the Ether's
        "en": "Restores 3 MP at every magic level.",
        "de": "Heilt pro Magiestufe 3 MP.",
        "fr": "Rend 3 PM par niveau de magie.",
        "it": "Ripristina 3 PM a ogni livello di magia.",
        "es": "Devuelve 3 PM por cada nivel de magia.",
        "ja": "ＭＰを魔法ＬＶごとに３回復する",
    },
    "MSG_SOC_ITEM_INF_32": {  # Faerie Tonic: every charge is back, no maximum is raised
        "en": "Brings all MP back.",
        "de": "Heilt alle MP.",
        "fr": "Rétablit tous les PM.",
        "it": "Riporta tutti i PM al massimo.",
        "es": "Restablece los PM al tope.",
        "ja": "ＭＰがすべてもどる",
    },
    "MSG_SOC_ITEM_INF_38": {  # Soma Drop: one charge more at every level, for good
        "en": "Raises max MP by 1 at every magic level.",
        "de": "Steigert die max. MP jeder Magiestufe um 1.",
        "fr": "Augmente de 1 les PM max. par niveau de magie.",
        "it": "Aumenta di 1 i PM massimi a ogni livello di magia.",
        "es": "Aumenta en 1 los PM máximos de cada nivel de magia.",
        "ja": "最大ＭＰを魔法ＬＶごとに１上げる",
    },
}


def true_here(lines: dict[str, str], lang: str) -> dict[str, str]:
    """``lines`` with those the ROM words otherwise than FF1 PR works."""
    return {k: TRUE_HERE[k][lang] if k in TRUE_HERE else v for k, v in lines.items()}
