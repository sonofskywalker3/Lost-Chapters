"""The 67 Soul of Chaos monsters in FF1 Pixel Remaster's bestiary, after the PR's own entries.

Dawn of Souls lists them as bestiary entries 129-195 in monster id order; the PR's bestiary has
129 rows under the numbers 1-128 (two share No. 46), so the new ones follow as 129-195 too. An entry (``picture_book``) names
the monster, the battle background its picture is shown on and a habitat group: points on the
world map, each in an area. The base entries put a dungeon's monsters at its world door (the
Earth Cave's: area 7, the door's cell centre, FF1 PR 1.2.1.0), so a Soul of Chaos monster's points
are the world doors of the dungeons it is met in, each in its dungeon's area.

A monster of the game's own that is met in a Soul of Chaos dungeon keeps its entry and gets that
dungeon's door as one more point. The game reads a group's points as ``point_max`` ids on from
``base_id``, so the entry is given a new group: its own points again, then the new ones. The old
group stays (two of the game's entries share one).
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

import soc_ids
from soc_build import MASTER_DIR, ModWriter, add_rows

TILE_PX = 16
# a habitat point sits at a dungeon door's cell centre, measured from the cell's bottom edge
# (Earth Cave: door object at (928, 2880), point at (936, 2876))
POINT_DX, POINT_DY = 8, -4
ENTRY_SHOWN = "1"  # status_display: the base entries' value (Chaos' 0 hides his)
GROUP_SINGLE = "1"  # group_type of a one-monster group
LISTED = "picture_book_group.group"  # beside the tables: the first number to list an entry under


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


def _point_row(at: int, group: str, place: tuple[int, int, int]) -> dict[str, str]:
    area, x, y = map(str, place)
    return {"id": str(at), "area_id": area, "group_id": group, "pos_x": x, "pos_y": y}


def with_dungeons(
    game: dict[str, list[dict[str, str]]],
    more: dict[int, tuple[tuple[int, int, int], ...]],
    first_group: int,
    first_point: int,
) -> dict[str, list[dict[str, str]]]:
    """The rows that add ``more`` (PR monster -> its new dungeons' area and door cell) to the entries of
    the game's own monsters: new groups and points, and the entries changed to name them."""
    groups = {r["id"]: r for r in game["habitat_point_group"]}
    points = {int(r["id"]): r for r in game["habitat_point"]}
    out: dict[str, list[dict[str, str]]] = {
        "picture_book": [],
        "habitat_point_group": [],
        "habitat_point": [],
    }
    for entry in (r for r in game["picture_book"] if int(r["monster_id"]) in more):
        old = groups[entry["habitat_point_group_id"]]
        base, group = int(old["base_id"]), str(first_group + len(out["picture_book"]))
        own = [points[base + n] for n in range(int(old["point_max"]))]
        places = [(int(r["area_id"]), int(r["pos_x"]), int(r["pos_y"])) for r in own]
        places += [point(*p) for p in more[int(entry["monster_id"])]]
        start = first_point + len(out["habitat_point"])
        out["habitat_point"] += [
            _point_row(start + n, group, p) for n, p in enumerate(places)
        ]
        ids = {"id": group, "group_id": group, "base_id": str(start)}
        size = {"point_max": str(len(places))}
        out["habitat_point_group"].append({**old, **ids, **size})
        out["picture_book"].append({**entry, "habitat_point_group_id": group})
    if len(out["picture_book"]) != len(more):
        raise ValueError(f"monsters without one bestiary entry among {sorted(more)}")
    return out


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
    # the number an entry is listed under (129-195; 0.1.0 to 0.1.2 left 129 out)
    number = first[LISTED]
    book, group, hgroup, hpoint = (
        first["picture_book"],
        first["picture_book_group"],
        first["habitat_point_group"],
        first["habitat_point"],
    )
    for e in entries:
        base = hpoint
        for place in (point(*p) for p in e.places):
            out["habitat_point"].append(_point_row(hpoint, str(hgroup), place))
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
                "group": str(number),
                "picture_book_id": str(book),
                "group_type": GROUP_SINGLE,
            }
        )
        book, group, hgroup = book + 1, group + 1, hgroup + 1
        number += 1
    return out


def add_all(
    export: Path,
    mod: ModWriter,
    entries: list[Entry],
    more: dict[int, tuple[tuple[int, int, int], ...]],
) -> None:
    """Adds the entries' rows to the bestiary tables, and ``more`` to the game's own entries."""
    tables = (
        "picture_book",
        "picture_book_group",
        "habitat_point_group",
        "habitat_point",
    )
    headers, game = {}, {}
    for t in tables:
        headers[t], game[t] = _rows(export / MASTER_DIR / f"{t}.csv")
    first = {t: soc_ids.first(t) for t in tables}
    # the number, not the row: rows 46 and 47 are both No. 46, so the 129 rows end at No. 128
    first[LISTED] = max(int(r["group"]) for r in game["picture_book_group"]) + 1
    longer = with_dungeons(
        game, more, first["habitat_point_group"], first["habitat_point"]
    )
    changed = longer.pop("picture_book")
    for t, rs in longer.items():
        first[t] += len(rs)
    new = rows(entries, first)
    for t in tables:
        both = [*longer.get(t, ()), *new[t]]
        add_rows(mod, export, t, [[r[h] for h in headers[t]] for r in both])
    book = headers["picture_book"]
    mod.change_table_rows(
        export, "picture_book", [[r[h] for h in book] for r in changed]
    )
