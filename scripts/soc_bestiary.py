"""The 67 Soul of Chaos monsters in FF1 Pixel Remaster's bestiary, after the PR's own entries.

Dawn of Souls lists them as bestiary entries 129-195 in monster id order; the PR's bestiary has
its own 129 entries, so the new ones follow in the same order. An entry (``picture_book``) names
the monster, the battle background its picture is shown on and a habitat group: points on the
world map, each in an area. The base entries put a dungeon's monsters at its world door (the
Earth Cave's: area 7, the door's cell centre, FF1 PR 1.2.1.0), so a Soul of Chaos monster's points
are the world doors of the dungeons it is met in, each in its dungeon's area.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from soc_build import MASTER_DIR, ModWriter, add_rows

TILE_PX = 16
# a habitat point sits at a dungeon door's cell centre, measured from the cell's bottom edge
# (Earth Cave: door object at (928, 2880), point at (936, 2876))
POINT_DX, POINT_DY = 8, -4
ENTRY_SHOWN = "1"  # status_display: the base entries' value (Chaos' 0 hides his)
GROUP_SINGLE = "1"  # group_type of a one-monster group


@dataclass(frozen=True)
class Entry:
    monster: int  # PR monster id
    background: int  # battle background asset
    places: tuple[tuple[int, int, int], ...]  # (area id, door cell x, door cell y)


def _rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def point(area: int, x: int, y: int) -> tuple[int, int, int]:
    """A habitat point (area, pos x, pos y) for a dungeon door at cell (x, y)."""
    return area, x * TILE_PX + POINT_DX, (y + 1) * TILE_PX + POINT_DY


def rows(
    entries: list[Entry], first: dict[str, int]
) -> dict[str, list[dict[str, str]]]:
    """New rows of the four tables, numbered from ``first`` (table -> first free id)."""
    out: dict[str, list[dict[str, str]]] = {
        "picture_book": [],
        "picture_book_group": [],
        "habitat_point_group": [],
        "habitat_point": [],
    }
    book, group, hgroup, hpoint = (
        first["picture_book"],
        first["picture_book_group"],
        first["habitat_point_group"],
        first["habitat_point"],
    )
    for e in entries:
        base = hpoint
        for area, x, y in (point(*p) for p in e.places):
            out["habitat_point"].append(
                {
                    "id": str(hpoint),
                    "area_id": str(area),
                    "group_id": str(hgroup),
                    "pos_x": str(x),
                    "pos_y": str(y),
                }
            )
            hpoint += 1
        out["habitat_point_group"].append(
            {
                "id": str(hgroup),
                "group_id": str(hgroup),
                "point_max": str(len(e.places)),
                "base_id": str(base),
                "asset_group_id": "1",
            }
        )
        out["picture_book"].append(
            {
                "id": str(book),
                "monster_id": str(e.monster),
                "habitat_point_group_id": str(hgroup),
                "scenario_number": "0",
                "overwrite_asset_id": "0",
                "battle_backgroud_id": str(e.background),
                "status_display": ENTRY_SHOWN,
            }
        )
        out["picture_book_group"].append(
            {
                "id": str(group),
                "group": str(group),
                "picture_book_id": str(book),
                "group_type": GROUP_SINGLE,
            }
        )
        book, group, hgroup = book + 1, group + 1, hgroup + 1
    return out


def add_all(export: Path, mod: ModWriter, entries: list[Entry]) -> int:
    """Adds the entries' rows to the bestiary tables; returns how many entries."""
    tables = (
        "picture_book",
        "picture_book_group",
        "habitat_point_group",
        "habitat_point",
    )
    headers, first = {}, {}
    for t in tables:
        headers[t], existing = _rows(export / MASTER_DIR / f"{t}.csv")
        first[t] = max(int(r["id"]) for r in existing) + 1
    new = rows(entries, first)
    for t in tables:
        add_rows(mod, export, t, [[r[h] for h in headers[t]] for r in new[t]])
    return len(entries)
