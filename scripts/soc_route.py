"""A walking route across a floor, as test-harness ``step`` commands.

Used to check a restored floor in the game: the party walks from its arrival point to the stairs,
so the floor's collision and its door are both exercised. The route is found on the GBA floor's own
grid (walkable: a tile other than 0, the outside, with no collision bits), which the PR redraw keeps
cell for cell.

    uv run python scripts/soc_route.py games/ff1-gba/maps/88.json 14 26 18 6
"""

from __future__ import annotations

import argparse
import collections
import json
import logging
from pathlib import Path
from typing import Any

log = logging.getLogger("soc_route")

OUTSIDE_TILE = 0
DUNGEON_MAP = 1  # GBA map_type: a dungeon with rooms
FREE = 0
MOVES = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}

Cell = tuple[int, int]


def walkable(gba: dict[str, Any]) -> set[Cell]:
    """Cells with no collision bits; on a dungeon map (type 1) tile 0 is the outside, while on a
    town or open map it is an ordinary tile (the desert's sand)."""
    w = gba["width"]
    outside = OUTSIDE_TILE if gba.get("map_type", DUNGEON_MAP) == DUNGEON_MAP else None
    return {
        (i % w, i // w)
        for i, (tile, coll) in enumerate(
            zip(gba["tiles"], gba["collision"], strict=True)
        )
        if tile != outside and coll == FREE
    }


def route(open_cells: set[Cell], start: Cell, goal: Cell) -> list[str] | None:
    """The shortest list of moves from ``start`` to ``goal`` (the goal itself may be a door cell
    outside ``open_cells``), or None."""
    prev: dict[Cell, tuple[Cell, str] | None] = {start: None}
    queue = collections.deque([start])
    while queue:
        cell = queue.popleft()
        if cell == goal:
            moves: list[str] = []
            while prev[cell] is not None:
                cell, move = prev[cell]  # type: ignore[misc]
                moves.append(move)
            return moves[::-1]
        for name, (dx, dy) in MOVES.items():
            nxt = (cell[0] + dx, cell[1] + dy)
            if nxt not in prev and (nxt in open_cells or nxt == goal):
                prev[nxt] = (cell, name)
                queue.append(nxt)
    return None


def as_steps(moves: list[str]) -> list[str]:
    """Moves as ``step <dir> <n>`` commands, runs of the same direction joined."""
    out: list[str] = []
    for move in moves:
        if out and out[-1].split()[1] == move:
            n = int(out[-1].split()[2]) + 1
            out[-1] = f"step {move} {n}"
        else:
            out.append(f"step {move} 1")
    return out


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("gba_map", type=Path)
    p.add_argument("coords", type=int, nargs=4, metavar="N", help="start x y, goal x y")
    a = p.parse_args(argv)
    gba = json.loads(a.gba_map.read_text(encoding="utf-8"))
    sx, sy, gx, gy = a.coords
    moves = route(walkable(gba), (sx, sy), (gx, gy))
    if moves is None:
        log.error("no route from (%d, %d) to (%d, %d)", sx, sy, gx, gy)
        return 1
    print("\n".join(as_steps(moves)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
