"""What Dawn of Souls itself says and shows, for the comparison of a built mod's text (``soc_languages_check``).

The build shapes its lines with ``soc_pages``; a comparison that shaped the ROM's lines with it too would agree
with every fault in it. So nothing here uses it: a line's windows are worked out again from the ROM's string, by
the original's printer followed sign by sign and by a rule of its own for words cut at a row's end. The strings
are read from the ROM when it is given, not from the extract the build used.
"""

from __future__ import annotations

import re
from pathlib import Path

import soc_languages as sl
from legacy.ff1 import regions, text_langs

JAPANESE, GERMAN = "ja", "de"
# the original's printer (USA routine 0x0805D7F8): at a newline the pen goes down a row; past the last
# place a row can begin, the box waits for the button and is emptied
ROW_PIXELS = 14
LAST_ROW_BEGINS = 39
ROW_KEPT = "\\n"  # a row break in FF1 PR's text
A_LISTS_FIELD = "%s"  # only the trial's lists have it: each of their rows is one entry
# a word's first part with its hyphen, the row's end, and what the next row begins with
CUT_WORD = re.compile(r"(\S*\w)- *\n *(\S+) ?")
AFTER_WORD = re.compile(r"\W+\Z")
# The German words with a hyphen of their own that a row of the original ends inside. Every other hyphen before a
# capital is a speech breaking off (Italian dialogue 801), so a new one is reported until it is listed here.
OWN_HYPHEN = frozenset({"Roboter-Bahamut", "Trance-Kuja", "Rosetta-Stein"})
# the ROM's icon before a name -> FF1 PR's; the drink's is the flask or the pouch, as FF1 PR has it by item
ICONS = {
    "": ("",),
    "{8740}": ("<IC_SRD>",),
    "{8741}": ("<IC_KTN>",),
    "{8742}": ("<IC_NIF>",),
    "{8744}": ("<IC_AX>",),
    "{8745}": ("<IC_HMR>",),
    "{8746}": ("<IC_WND>",),
    "{8747}": ("<IC_CLTH>",),
    "{8748}": ("<IC_ARMOR>",),
    "{8749}": ("<IC_RING>",),
    "{874A}": ("<IC_SHIELD>",),
    "{874B}": ("<IC_HEAD>",),
    "{874C}": ("<IC_GLOV>",),
    "{874F}": ("<IC_DRAG>", "<IC_BAG>"),
    "{8750}": ("<IC_BAG>",),
}
KEY_ITEM, KEY_ITEM_ICONS = (
    "MSG_SOC_KEY_NAME_",
    ("<IC_IOBJ>",),
)  # the ROM gives them none

# the ROM's fields FF1 PR's own code fills in: the price and the fallen member (soc_inns)
PR_FIELDS = {"(KINGAKU)": "%1", "(SITAI)": "%2"}

Strings = dict[str, dict[sl.Ref, str]]  # by language


def read_rom(path: Path) -> Strings:
    """Every string of the ROM, read from its bytes."""
    tables = text_langs.read_all(regions.open_rom(path))
    return {lang: sl.strings(t) for lang, t in tables.items()}


def stale(extract: Strings, rom: Strings) -> list[tuple[str, str, str]]:
    """Where an extract does not say what the ROM says: (what, the extract's, the ROM's)."""
    out = []
    for lang, strings in rom.items():
        have = extract.get(lang, {})
        for ref in sorted(strings.keys() | have.keys(), key=str):
            if have.get(ref) != strings.get(ref):
                what = f"extract {lang} {ref.table} {ref.index} {ref.field}".strip()
                out.append((what, str(have.get(ref)), str(strings.get(ref))))
    return out


def printed(text: str) -> list[str]:
    """The boxes the original's printer shows for a string."""
    out, y = [""], 0
    for char in text:
        if char == "\n":
            y += ROW_PIXELS
        if y > LAST_ROW_BEGINS:
            out.append("")
            y = 0
        else:
            out[-1] += char
    return [box for box in out if box.strip()]


def _whole(cut: re.Match[str], lang: str) -> str:
    """A word the original's row cuts, whole in the first row; a speech that breaks off, as it is."""
    start, rest = cut.groups()
    if lang == GERMAN and AFTER_WORD.sub("", f"{start}-{rest}") in OWN_HYPHEN:
        return f"{start}-{rest}\n"
    if not rest[0].islower():
        return cut[0]
    return f"{start}{'' if lang == GERMAN else '-'}{rest}\n"


def windows(source: str, lang: str) -> list[str]:
    """The windows a ROM's string must be in FF1 PR: a window for each of the original's boxes. Japanese
    and a box that lists keep the original's rows; in any other box the window wraps them itself.
    The blanks inside a row are the original's; those at its ends only end it."""
    if lang == JAPANESE:
        boxes = [box.rstrip().split("\n") for box in printed(source)]
        return [ROW_KEPT.join(row.rstrip() for row in box) for box in boxes]
    out = []
    for box in printed(CUT_WORD.sub(lambda m: _whole(m, lang), source)):
        rows = [row.strip() for row in box.split("\n") if row.strip()]
        out.append((ROW_KEPT if A_LISTS_FIELD in box else " ").join(rows))
    return out


def fields(source: str, first: str, first_source: str) -> list[str] | None:
    """The fields a line has to have, in the order of its own language's string: each of the ROM's is what
    the first language's line has for it (a language may leave one out: German's chapel names no member).
    None: the first language's line has not the ROM's fields itself."""
    ours, theirs = sl.PLACEHOLDER.findall(first), sl.PLACEHOLDER.findall(first_source)
    if len(ours) != len(theirs) or any(
        PR_FIELDS.get(a, b) != b for a, b in zip(ours, theirs, strict=True)
    ):
        return None
    left = list(zip(theirs, ours, strict=True))
    out = []
    for name in sl.PLACEHOLDER.findall(source):
        pair = next((p for p in left if p[0] == name), None)
        if pair is None:
            return None
        left.remove(pair)
        out.append(pair[1])
    return out


def icon_fault(key: str, got: str, source: str) -> str | None:
    """Does a built line begin with another icon than FF1 PR's for the ROM's?"""
    shown = sl.LEADING_TAGS.match(got)[0]
    code = sl.LEADING_TAGS.match(source)[0]
    want = KEY_ITEM_ICONS if key.startswith(KEY_ITEM) else ICONS.get(code, ())
    return None if shown in want else f"icon {shown or 'none'} for the ROM's {code}"
