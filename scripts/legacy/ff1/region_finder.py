"""Find where another release of Dawn of Souls keeps what ``regions`` lists for a known one.

    uv run python -m legacy.ff1.region_finder <known ROM> <new ROM>      (from scripts/)

A tool for whoever adds a release, not part of an extraction: it prints an ``Addresses`` to read over and put
in ``regions``. Each address is looked for in two ways that know nothing of each other:

* by the code that loads it: the instructions before each literal of the known ROM that names the table, with
  calls and addresses left open, are looked for in the new one, and the literal after them is read;
* by what is there: the first bytes of the table, with the addresses among them left open.

An address both ways give, or one way gives and the other says nothing of, is printed. Anything else is
printed as a line that does not run, with what was found, to be settled by hand. What it prints is proved by
extracting with it and comparing the result with the known release's (``soc_region_compare``).
"""

from __future__ import annotations

import argparse
import collections
import dataclasses
import logging
import re
import struct
import sys
from pathlib import Path

from .region_record import Addresses
from .regions import open_rom

log = logging.getLogger(__name__)

ROM_BASE = 0x08000000
ROM_SIZE = 0x1000000
RAM = ((0x02000000, 0x02040000), (0x03000000, 0x03008000))
CODE_END = 0x200000
WINDOWS = (
    160,
    128,
    96,
    64,
    48,
    32,
    24,
)  # bytes of code before a literal, longest first
CONTENT = (256, 128, 64, 32)
LEAST_FIXED = 14  # bytes a pattern must hold that are not left open
MOST_LITERALS = 30
ROUTINES = frozenset({"encounter_routine", "cloud_scroll_step"})  # code, not a table
ROUTINE_LENGTHS = (96, 64, 48, 32, 24)
ENOUGH = 2
WILD = b"\1"


def is_address(value: int) -> bool:
    return ROM_BASE <= value < ROM_BASE + ROM_SIZE or any(
        first <= value < last for first, last in RAM
    )


def pattern(data: bytes, start: int, end: int, calls: bool = True) -> tuple[bytes, int]:
    """The bytes from ``start`` to ``end`` as an expression, addresses (and calls) left open; and how many
    bytes of it are fixed."""
    wild = bytearray(end - start)
    for at in range((start + 3) & ~3, end - 3, 4):
        if is_address(struct.unpack_from("<I", data, at)[0]):
            wild[at - start : at - start + 4] = WILD * 4
    for at in range(start, end - 3, 2) if calls else ():
        first, second = struct.unpack_from("<HH", data, at)
        if first >> 11 == 0b11110 and second >> 11 == 0b11111:
            wild[at - start : at - start + 4] = WILD * 4
    parts = (
        b"." if w else re.escape(bytes([c]))
        for c, w in zip(data[start:end], wild, strict=True)
    )
    return b"".join(parts), len(wild) - sum(wild)


def places(data: bytes, expression: bytes, end: int | None = None) -> list[int]:
    """Where it matches, two places at most: more than one is no answer."""
    compiled = re.compile(expression, re.DOTALL)
    last = len(data) if end is None else end
    found: list[int] = []
    at = 0
    while len(found) < ENOUGH and (match := compiled.search(data, at, last)):
        found.append(match.start())
        at = match.start() + 1
    return found


def by_code(known: bytes, new: bytes, offset: int) -> set[int]:
    """The addresses the new ROM's code loads where the known one's loads ``offset``."""
    literal = re.escape(struct.pack("<I", ROM_BASE + offset))
    votes: collections.Counter[int] = collections.Counter()
    found_at = (m.start() for m in re.finditer(literal, known[:CODE_END]))
    at_literals = [at for at in found_at if at % 4 == 0]
    for at in at_literals[:MOST_LITERALS]:
        for length in WINDOWS:
            if at < length:
                continue
            expression, fixed = pattern(known, at - length, at)
            if fixed < LEAST_FIXED:
                continue
            found = places(new, expression, CODE_END)
            if len(found) == 1:
                value = struct.unpack_from("<I", new, found[0] + length)[0] - ROM_BASE
                if 0 < value < len(new):
                    votes[value] += 1
                break
    if not votes:
        return set()
    most = max(votes.values())
    return {value for value, n in votes.items() if n == most}


def by_content(
    known: bytes, new: bytes, offset: int, lengths: tuple[int, ...], code: bool
) -> set[int]:
    """Where the new ROM holds what the known one holds at ``offset``: one place only, or nothing."""
    for length in lengths:
        expression, fixed = pattern(known, offset, offset + length, calls=code)
        if fixed < LEAST_FIXED:
            continue
        found = places(new, expression, CODE_END if code else None)
        if len(found) == 1:
            return set(found)
    return set()


def find(known: bytes, new: bytes, field: str, offset: int) -> tuple[int | None, str]:
    """The address in the new ROM, or None; and how it was found, or what was found instead."""
    if field in ROUTINES:
        found = by_content(known, new, offset, ROUTINE_LENGTHS, code=True)
        return (next(iter(found)), "code") if found else (None, "no such code")
    code = by_code(known, new, offset)
    content = by_content(known, new, offset, CONTENT, code=False)
    both = code & content
    if len(both) == 1:
        return both.pop(), "code and content"
    for found, way in ((code, "code"), (content, "content")):
        if len(found) == 1 and (code == found or not code):
            only = next(iter(found))
            if not content or not code:
                return only, way
    said = f"code {sorted(map(hex, code))}, content {sorted(map(hex, content))}"
    return None, said


def proposal(known: bytes, new: bytes, at: Addresses) -> list[str]:
    """The lines of an ``Addresses`` for the new ROM; those not found are left as they are not Python."""
    lines = []
    for field in dataclasses.fields(Addresses):
        value = getattr(at, field.name)
        if value is None or field.name == "map_record_routine":
            continue
        each = value if isinstance(value, tuple) else (value,)
        found = [find(known, new, field.name, v) for v in each]
        said = "; ".join(dict.fromkeys(how for _, how in found))
        if any(address is None for address, _ in found):
            lines.append(f"{field.name}=???,  # {said}")
            continue
        text = ", ".join(f"0x{address:X}" for address, _ in found if address)
        text = f"({text},)" if isinstance(value, tuple) else text
        lines.append(f"{field.name}={text},  # {said}")
    return lines


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("known", type=Path, help="a ROM regions.py lists")
    p.add_argument("new", type=Path, help="the ROM to find the same things in")
    args = p.parse_args(argv)
    known = open_rom(args.known)
    lines = proposal(known.data, args.new.read_bytes(), known.region.at)
    print("\n".join(lines))
    lost = sum("=???" in line for line in lines)
    log.info("%d of %d found", len(lines) - lost, len(lines))
    return 1 if lost else 0


if __name__ == "__main__":
    sys.exit(main())
