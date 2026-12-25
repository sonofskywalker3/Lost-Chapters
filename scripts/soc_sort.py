"""The new weapons and armour take their places in FF1 PR's own order of gear (name_sort.csv).

The bag's Sort > Weapons and Sort > Armor compare two pieces by their places in name_sort.csv when both
are in its rows above id 1000, and by sort_id when one is not (OwnedItemClient.CompareBase.CompareSortId,
read in FF1 PR 1.2.1.0). Without a row the new pieces are therefore never sorted among the base ones.
The table still has a row for every piece Dawn of Souls added: its content id is the piece's place in
Dawn of Souls' list plus a fixed number (all 80 base pieces agree), and FF1 PR has no such content.
Each of those rows is given the new piece's content id; no row is added or moved."""

from __future__ import annotations

import logging
from pathlib import Path

from soc_modwriter import MASTER_DIR, ModWriter, read_rows

log = logging.getLogger(__name__)

TABLE = "name_sort"
ID, CONTENT = "id", "content_id"
# the first weapon's and armour's content id in FF1 PR: Dawn of Souls' sort_order counts from it
FIRST = {"weapon": 63, "armor": 134}


def rows_for(
    header: list[str], rows: list[list[str]], pieces: dict[tuple[str, int], int]
) -> list[list[str]]:
    """The rows of name_sort that name a piece FF1 PR left out, with the new piece's content id.
    ``pieces``: (kind, Dawn of Souls' sort_order) -> content id."""
    column = header.index(CONTENT)
    new = {str(FIRST[k] + order): str(c) for (k, order), c in pieces.items()}
    changed = []
    for row in rows:
        if row[column] in new:
            changed.append([*row[:column], new[row[column]], *row[column + 1 :]])
    missing = set(new.values()) - {r[column] for r in changed}
    if missing:
        raise ValueError(f"{TABLE} has no place for content {sorted(missing)}")
    return changed


def write(mod: ModWriter, export: Path, pieces: dict[tuple[str, int], int]) -> None:
    """The changed rows, into the build."""
    header, rows = read_rows(export / MASTER_DIR / f"{TABLE}.csv")
    contents = {r[0] for r in read_rows(export / MASTER_DIR / "content.csv")[1]}
    taken = {str(FIRST[k] + order) for k, order in pieces} & contents
    if taken:
        raise ValueError(f"content {sorted(taken)} is the game's, not a left-out piece")
    changed = rows_for(header, rows, pieces)
    mod.change_table_rows(export, TABLE, changed)
    log.info("%d places in %s given to the new gear", len(changed), TABLE)
