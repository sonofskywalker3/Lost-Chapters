"""Who speaks a line: on FF1 PR's name plate, not in the line itself.

Dawn of Souls writes a speaker's name at the head of the words: ``Name: words...``, in French
``Name : words...``, in Japanese the name before the opening bracket. FF1 PR keeps it apart, under the line's own key in
``story_cha_<lang>.txt``, and draws it on a plate over the window (the King, Garland, ``???``). A line of an event,
a boss or the trial whose head is a name in the ROM's first language is parted in every language. Japanese words on
a plate lose the ROM's bracket round them and the blank that hangs every later line under it, as FF1 PR writes
its own; a Japanese line without a plate keeps both.
"""

from __future__ import annotations

import re

STEM = "story_cha"  # FF1 PR's text file of its speakers' names
JAPANESE, FRENCH = "ja", "fr"
SPOKEN = re.compile(r"^MSG_SOC_(EV|BOSS|TRIAL)_")
HEAD = re.compile(r"^([^\n\\<:]{1,24}?) ?: ")
HEAD_JA = re.compile(r"^([^\n\\<「」]{1,12})(?=「)")
OPEN_JA, CLOSE_JA = "「」"
BREAK = "\\n"  # a line break, as the text files write it
BREAK_JA = BREAK + "\u3000"  # the ROM's: a blank hangs the next line under the bracket
MARKS = {FRENCH: " : "}
MARK = ": "

Lines = dict[str, str]


def parted(line: str, lang: str) -> tuple[str, str]:
    """(the speaker, the words) of a line of the ROM; no name at its head: ("", the line)."""
    found = (HEAD_JA if lang == JAPANESE else HEAD).match(line)
    if not found:
        return "", line
    words = line[found.end() :]
    if lang == JAPANESE:
        words = words.removeprefix(OPEN_JA).removesuffix(CLOSE_JA)
        words = words.replace(BREAK_JA, BREAK)
    return found[1], words


def joined(name: str, words: str, lang: str) -> str:
    """The line as the ROM writes it."""
    if not name:
        return words
    if lang == JAPANESE:
        return f"{name}{OPEN_JA}{words.replace(BREAK, BREAK_JA)}{CLOSE_JA}"
    return f"{name}{MARKS.get(lang, MARK)}{words}"


def named(first: Lines, lang: str) -> frozenset[str]:
    """The keys of the lines somebody by name says, from the text in the ROM's first language."""
    return frozenset(
        k for k, v in first.items() if SPOKEN.match(k) and parted(v, lang)[0]
    )


def apart(lines: Lines, keys: frozenset[str], lang: str) -> tuple[Lines, Lines]:
    """(the lines without their speakers, who speaks each of them)."""
    both = {k: parted(v, lang) for k, v in lines.items() if k in keys}
    names = {k: name for k, (name, _) in both.items() if name}
    return {k: both[k][1] if k in both else v for k, v in lines.items()}, names
