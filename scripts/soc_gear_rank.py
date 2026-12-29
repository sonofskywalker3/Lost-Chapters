"""The new weapons' and armour's places in FF1 PR's own ranking of gear (``sort_id``), the one Optimize goes by.

Optimize takes, slot by slot, the piece with the highest ``sort_id`` the character can wear, and the equipment
window lists its pieces the same way; neither looks at a piece's numbers (OwnedCharacterClient.SetStrongestEquip,
rva 0xF81C80, over ItemFilters.GetEquipItems, rva 0xE96630, whose sort key is OwnedItemData.SortId; FF1 PR 1.2.1.0).
The table's own order is by strength: a weapon's attack then its accuracy, a piece of armour's defence, and Dawn of
Souls' list order where those are equal. All 85 rows of the game follow it, and the numbers it leaves out are where
Dawn of Souls' other pieces would stand. So each new piece takes a left-out number between its neighbours in strength.

``problems`` checks a finished build by pairs, without the placing code. By hand:
    uv run python scripts/soc_gear_rank.py <mod dir> --export <Magicite export>
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Mapping, Sequence
from itertools import pairwise
from pathlib import Path

import soc_ids
from soc_habitat_cmp import table
from soc_modwriter import mod_files

log = logging.getLogger("soc_gear_rank")

SORT = "sort_id"
STRENGTH = {"weapon": ("attack", "accuracy_rate"), "armor": ("defense",)}
UNLISTED = -1  # the empty rows, which Dawn of Souls does not list
FIRST_LISTED = {
    "weapon": 2,
    "armor": 5,
}  # the game's row of the first piece in that list (Knife, Clothes)

Row = Mapping[str, str]


def strength(kind: str, row: Row) -> tuple[int, ...]:
    """What the game ranks the piece by."""
    return tuple(int(row[c]) for c in STRENGTH[kind])


def places(
    kind: str, base: Sequence[Row], new: Sequence[Row], listed: Mapping[str, int]
) -> dict[str, str]:
    """New piece's id -> its ``sort_id``. ``listed``: row id -> place in Dawn of Souls' list."""

    def key(row: Row) -> tuple[tuple[int, ...], int]:
        return strength(kind, row), listed.get(row["id"], UNLISTED)

    ranked = sorted(base, key=lambda r: int(r[SORT]))
    for weaker, stronger in pairwise(ranked):
        if key(weaker)[0] > key(stronger)[0]:
            raise ValueError(
                f"{kind} {weaker['id']} is stronger than {stronger['id']}, ranked above it"
            )
    out: dict[str, str] = {}
    last = 0
    for row in sorted(new, key=key):
        below = [int(b[SORT]) for b in base if key(b) < key(row)]
        above = [int(b[SORT]) for b in base if key(b) > key(row)]
        last = max(last, *below, 0) + 1
        if above and last >= min(above):
            raise ValueError(
                f"no number left for {kind} {row['id']} below {min(above)}"
            )
        out[row["id"]] = str(last)
    return out


def _order(kind: str, row: Row) -> tuple[tuple[int, ...], int]:
    """Strength, then the place in Dawn of Souls' list, which both the game's and the mod's row ids keep."""
    at = int(row["id"])
    mine = soc_ids.first(kind, kind)
    return strength(kind, row), at - (mine if at >= mine else FIRST_LISTED[kind])


def problems(built: Path, export: Path) -> list[str]:
    """Pieces of the build Optimize would rank against their strength, or whose number is not theirs alone.
    No game table or no new piece means nothing was compared, which is a problem too."""
    out: list[str] = []
    for kind in STRENGTH:
        base, both = table(kind, export), table(kind, export, built)
        if not base:
            out.append(f"{kind}: nothing compared, the export has no {kind} table")
        elif both.keys() == base.keys():
            out.append(f"{kind}: nothing compared, the build has no new piece")
        for piece in (r for i, r in both.items() if i not in base):
            for other in both.values():
                if other["id"] == piece["id"]:
                    continue
                mine, its = _order(kind, piece), _order(kind, other)
                higher = int(piece[SORT]) - int(other[SORT])
                if higher == 0:
                    out.append(
                        f"{kind} {piece['id']} shares {piece[SORT]} with {other['id']}"
                    )
                elif (mine > its) != (higher > 0):
                    word = "above" if higher > 0 else "below"
                    out.append(
                        f"{kind} {piece['id']} {mine[0]} ranks {word} {other['id']} {its[0]}"
                    )
        out += [
            f"{kind} {i}: the game's own number {r[SORT]} is now {both[i][SORT]}"
            for i, r in base.items()
            if both[i][SORT] != r[SORT]
        ]
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("built", type=mod_files)
    parser.add_argument("--export", type=Path, required=True)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for kind in STRENGTH:
        new = table(kind, args.built).keys() - table(kind, args.export).keys()
        log.info("%s: %d new pieces", kind, len(new))
    found = problems(args.built, args.export)
    for line in found:
        log.info("%s", line)
    log.info("%d problem(s)", len(found))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
