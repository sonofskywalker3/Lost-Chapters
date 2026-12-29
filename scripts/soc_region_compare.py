"""List what one release of Dawn of Souls holds differently from another, by the extract of each.

    uv run python scripts/soc_region_compare.py <extract> <other extract> [--builds <mod> <other mod>] [-v]

Every table, script, map and picture of the two extracts is compared: a ROM address counts as the same one
wherever it is, a jump as the command it leads to, and text is counted apart, by kind, where both hold the
language. With ``--builds`` it also lists the files the two built mods differ in. A difference is a fact of
the releases, not a fault; but ``LISTED`` names those known for each release, and the run fails (1) on one
that is not there, and on one there that is not found: a reader that went astray shows as such.
Its output can hold the game's text: keep it out of git.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from PIL import Image
from soc_modwriter import mod_files

LOG = logging.getLogger("soc_region_compare")

MANIFEST = "manifest.json"
TEXT_FOLDER = "text"
LANG_FOLDER = "text/lang"
EVENTS_FOLDER = "events"
TEXT_FIELDS = frozenset(
    {"name", "description", "string", "queue_names", "drop_name", "names", "texts", "title"}
)  # fmt: skip
ADDRESS_FIELDS = frozenset(
    {"script_offset", "art_offset", "palette_offset", "battle_art"}
)
JUMP = re.compile(r"to(_if_\w+)?$")
ROM_BASE, ROM_END = 0x08000000, 0x09000000
ABSENT = "absent"
CELL = 16
SHOWN = 6  # differences said of a file without -v

# Release -> the files that differ from the USA release's, and what the difference is.
CHEST_TAIL = "chests-a-floor lists read on past their end; no floor has so many chests"
FOREST = "three tiles of a forest's edge are drawn otherwise"
SAND = "the tiles' palette"
LISTED: dict[str, dict[str, str]] = {
    "ff12_gba_us": {},
    "ff12_gba_eu": {
        "dungeons.json": CHEST_TAIL,
        r"maps/61(_rooms)?\.png": f"{SAND} (a map of the main game)",
        r"maps/c2(_rooms)?\.(json|png)": "five cells of a corner; two that could be walked on are solid",
        r"tilesets/34\w*\.png": SAND,
    },
    "ff12_gba_jp": {
        "dungeons.json": CHEST_TAIL,
        "events/13cc.json": "the yes/no choice has mode 0, not 128",
        "events/23cd.json": "not there: event 8010 is used in its place",
        r"maps/(06|38)\.json": "event 8010 in place of 0x23CD (maps of the main game)",
        "maps/af.json": "the way to 0x7C arrives at row 19, not 17",
        r"maps/(47|bc)\.png": FOREST,
        r"tilesets/(23|56)\w*\.png": FOREST,
        "spells.json": "which spells share an animation's art",
        r"sprites/field/(c4_0\.png|index\.json)": "sprite 0xC4 is 120 pixels wide, not 128",
    },
}


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def jumps_as_numbers(event: dict[str, Any]) -> dict[str, Any]:
    """A script with each command's address, and each jump to one, as the command's number."""
    number = {c["at"]: i for i, c in enumerate(event["commands"])}

    def word(raw: bytes, at: int) -> str:
        value = int.from_bytes(raw[at : at + 4], "little")
        if value - ROM_BASE in number:
            return f"command {number[value - ROM_BASE]}"
        return "address" if ROM_BASE <= value < ROM_END else raw[at : at + 4].hex()

    commands = []
    for command in event["commands"]:
        c = {k: v for k, v in command.items() if k != "at"}
        for k, v in c.items():
            if JUMP.match(k) and isinstance(v, int):
                c[k] = f"command {number.get(v, 'outside')}"
        if "targets" in c:
            c["targets"] = [f"command {number.get(t, 'outside')}" for t in c["targets"]]
        if "bytes" in c:  # an undecoded command: its operands from its third byte on
            raw = bytes([0, 0, *c["bytes"]])
            c["bytes"] = [word(raw, at) for at in range(0, len(raw), 4)]
        commands.append(c)
    return {**event, "offset": number.get(event["offset"]), "commands": commands}


def without_addresses(value: Any, tables: dict[str, str]) -> Any:
    """``value`` with its texts and ROM addresses blanked, and each encounter table under its place in the
    ROM's order (``tables``) instead of its address."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            blank = k in TEXT_FIELDS or k in ADDRESS_FIELDS
            out[tables.get(k, k)] = None if blank else without_addresses(v, tables)
        return out
    if isinstance(value, list):
        return [without_addresses(v, tables) for v in value]
    if isinstance(value, str):
        return tables.get(value, value)
    if isinstance(value, int) and ROM_BASE <= value < ROM_END:
        return "address"
    return value


def differences(a: Any, b: Any, path: str = "") -> Iterator[tuple[str, Any, Any]]:
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted({*a, *b}, key=str):
            yield from differences(a.get(k, ABSENT), b.get(k, ABSENT), f"{path}/{k}")
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            yield path, f"{len(a)} entries", f"{len(b)} entries"
        for i, (x, y) in enumerate(zip(a, b, strict=False)):
            yield from differences(x, y, f"{path}[{i}]")
    elif a != b:
        yield path, a, b


def picture_difference(a: Path, b: Path) -> str | None:
    with Image.open(a) as first, Image.open(b) as second:
        x, y = first.convert("RGBA"), second.convert("RGBA")
    if x.size != y.size:
        return f"{x.width}x{x.height} against {y.width}x{y.height}"
    p, q = x.tobytes(), y.tobytes()
    if p == q:
        return None
    cells = {
        (i // 4 % x.width // CELL, i // 4 // x.width // CELL)
        for i in range(0, len(p), 4)
        if p[i : i + 4] != q[i : i + 4]
    }
    return f"{len(cells)} cells of {CELL} pixels, the first {min(cells)}"


def table_places(folder: Path) -> dict[str, str]:
    path = folder / "encounters.json"
    tables = _json(path)["tables"] if path.exists() else {}
    return {name: f"table {i}" for i, name in enumerate(sorted(tables))}


def compare(a: Path, b: Path, shown: int | None = SHOWN) -> dict[str, str]:
    """File (as ``maps/c2.json``) -> what differs in it, text apart."""
    places = table_places(a), table_places(b)
    names = {
        p.relative_to(folder).as_posix()
        for folder in (a, b)
        for p in folder.rglob("*")
        if p.is_file()
    }
    out: dict[str, str] = {}
    for name in sorted(names):
        x, y = a / name, b / name
        if name == MANIFEST or name.startswith(f"{TEXT_FOLDER}/"):
            continue
        if not (x.exists() and y.exists()):
            out[name] = f"only in {(a if x.exists() else b).name}"
        elif x.suffix == ".png":
            if said := picture_difference(x, y):
                out[name] = said
        elif x.read_bytes() != y.read_bytes():
            both = [_json(x), _json(y)]
            if name.startswith(f"{EVENTS_FOLDER}/"):
                both = [jumps_as_numbers(e) for e in both]
            plain = [without_addresses(v, t) for v, t in zip(both, places, strict=True)]
            found = [f"{p}: {v!r} against {w!r}" for p, v, w in differences(*plain)]
            if found:
                rest = len(found) - len(found[:shown])
                out[name] = "; ".join(found[:shown]) + (f"; {rest} more" * bool(rest))
    return out


def texts(a: Path, b: Path) -> list[str]:
    """For each language both extracts hold, how many texts of each kind read the same."""
    out = []
    for path in sorted((a / LANG_FOLDER).glob("*.json")):
        other = b / LANG_FOLDER / path.name
        if not other.exists():
            continue
        first, second = _json(path), _json(other)
        for kind in first:
            found = list(differences(first[kind], second[kind]))
            letters = [
                1
                for _, x, y in found
                if re.sub(r"[\W_]", "", str(x)).lower()
                != re.sub(r"[\W_]", "", str(y)).lower()
            ]
            out.append(
                f"{path.stem} {kind}: {len(found)} texts of {len(first[kind])} entries differ, "
                f"{len(letters)} of them in more than breaks, points and capitals"
            )
    return out


def built(a: Path, b: Path) -> list[str]:
    """The files two built mods differ in."""
    a, b = mod_files(a), mod_files(b)
    names = {
        p.relative_to(f).as_posix() for f in (a, b) for p in f.rglob("*") if p.is_file()
    }

    def content(path: Path) -> bytes:
        return path.read_bytes() if path.exists() else b""

    return sorted(n for n in names if content(a / n) != content(b / n))


def against_list(found: dict[str, str], release: str) -> tuple[list[str], list[str]]:
    """The files that differ and are not listed for the release, and the listed that do not differ."""
    listed = LISTED.get(release, {})
    new = [n for n in found if not any(re.fullmatch(p, n) for p in listed)]
    gone = [p for p in listed if not any(re.fullmatch(p, n) for n in found)]
    return new, gone


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("first", type=Path, help="the USA release's extract")
    p.add_argument("second", type=Path, help="another release's")
    p.add_argument("--builds", type=Path, nargs=2, metavar=("MOD", "OTHER_MOD"))
    p.add_argument("-v", "--verbose", action="store_true", help="every value")
    a = p.parse_args(argv)
    release = _json(a.second / MANIFEST)["source"]["key"]
    found = compare(a.first, a.second, None if a.verbose else SHOWN)
    listed = LISTED.get(release, {})
    for name, said in found.items():
        why = next(
            (w for q, w in listed.items() if re.fullmatch(q, name)), "NOT LISTED"
        )
        LOG.info("%s: %s\n    %s", name, why, said)
    for line in texts(a.first, a.second):
        LOG.info("%s", line)
    if a.builds:
        files = built(*a.builds)
        LOG.info("the built mods differ in %d files: %s", len(files), ", ".join(files))
    new, gone = against_list(found, release)
    for name in new:
        LOG.error("not listed for %s: %s", release, name)
    for name in gone:
        LOG.error("listed for %s, and not found: %s", release, name)
    LOG.info("%s: %d files differ, %d not listed", release, len(found), len(new))
    return 1 if new or gone else 0


if __name__ == "__main__":
    sys.exit(main())
