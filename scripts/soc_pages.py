"""Dawn of Souls dialogue as FF1 PR's message windows: one window for each box the original shows.

The original's printer (USA routine 0x0805D7F8; the same in the European ROM, 0x0805FFF4, and the Japanese one)
moves down one row of 14 pixels at every newline. When the next row would begin below pixel 39, it waits for
the button and empties the box. So a box is three rows, counted from the start of the text; the ROM's blank rows
only fill a box up, and nothing is wrapped. All of the ROMs' languages are paged by it.

Within a box FF1 PR's own remake joins the original's rows and lets its window wrap them, one
space for a row's end and any blanks beside it; the blanks inside a row are the original's and stay.
Japanese keeps its rows, and so does a box that lists ("%s: %d") in the texts that ask for it.
"""

from __future__ import annotations

import re

BOX_ROWS = 3
PAGE_BREAK = "<P>\\n"  # FF1 PR: a new text box ("\n" as two characters)
LINE_BREAK = "\\n"  # FF1 PR: a line break kept (its Japanese, the task's kind lists)
ENGLISH = "en"
JAPANESE = "ja"
GERMAN = "de"
LIST_FIELD = "%s"
WORD_HYPHEN = re.compile(r"\w-\Z")  # a row that ends inside a word, not at a dash


def mend_words(rows: list[str], lang: str) -> list[str]:
    """The rows with no word cut by a hyphen at a row's end: the word stands whole where it began. The
    hyphen goes too where it only cut the word (German, before a small letter), and stays in a German
    compound ("Bim-", "Bum"). In the other languages a row that ends so before a capital is a speech
    breaking off: the rows stay apart. The number of rows stays, so the boxes do."""
    out = [row.rstrip() for row in rows]
    for i in range(len(out) - 1):
        if not WORD_HYPHEN.search(out[i]) or not out[i + 1].strip():
            continue
        rest, _, after = out[i + 1].lstrip().partition(" ")
        goes_on = rest[0].islower()
        if not goes_on and lang != GERMAN:
            continue
        cut = lang == GERMAN and goes_on
        out[i] = (out[i][:-1] if cut else out[i]) + rest
        out[i + 1] = after
    return out


def one_line(text: str) -> str:
    """The rows of a text in one, a space for each row's end; the blanks inside a row stay."""
    return " ".join(row.strip() for row in text.split("\n") if row.strip())


def boxes(gba: str, lang: str) -> list[list[str]]:
    """The rows of each box the original shows for a dialogue string, without the blank ones that fill
    it up (Japanese: without those at a box's end)."""
    rows = gba.split("\n")
    if lang != JAPANESE:
        rows = mend_words(rows, lang)
    out = []
    for at in range(0, len(rows), BOX_ROWS):
        box = [row.rstrip() for row in rows[at : at + BOX_ROWS]]
        if lang != JAPANESE:
            box = [row.strip() for row in box if row.strip()]
        while box and not box[-1]:
            box.pop()
        if box:
            out.append(box)
    return out


def windows(gba: str, lang: str, keep_lists: bool = False) -> str:
    """A dialogue string of the ROM as FF1 PR's text line in ``lang``."""
    pages = []
    for box in boxes(gba, lang):
        kept = lang == JAPANESE or (keep_lists and any(LIST_FIELD in r for r in box))
        pages.append((LINE_BREAK if kept else " ").join(box))
    return PAGE_BREAK.join(pages)
