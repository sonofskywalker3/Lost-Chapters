"""The bed under a floor's water, laid as FF1 PR lays it, and the haze over the floor.

The bed of FF1 PR's Sunken Shrine is one picture of paving, three tiles wide and two high, stamped side by
side over open water and up to the plain shores: a dark one under the water and its light twin over it,
always the same piece at the same place. A GBA tile says only "water", so a tile learned from those maps
carries whichever piece lay under most of its cells, and a floor drawn with it repeated that one piece in
an even grid. Here every piece takes the one its place asks for, on both layers. The banks' own bed pieces
(under rock, over a ledge) go with their GBA tile and stay.

Checked on Map_30081_1, 2, 5, 6, 7 and 8 (FF1 PR 1.2.1.0): all 6769 of their water cells with both
pictures have the same piece of both. In the towns (Map_20040, 20090, 20110, 20160) the bed goes with the
GBA's tile: the open water is one bed tile in each of them, the banks have pieces of their own.

A floor drawn whole from the original's tiles knows only "water" and takes one bed and one mask, the open
water's (``open_stack``). Lufenia's canals are two cells wide at most, so the commonest pair on them is a
bank's, whose mask is half dry; its open water is named here.

The haze that drifts over a dungeon is an effect on the map's layer ``NearBGLayer1``, set alike on all the
maps of a place. Only Map_30081_8, which the new shrine floors start from, has a small patch of it at one
spot instead of the whole screen's. A new floor takes the setting most of its place's maps have.
"""

from __future__ import annotations

import copy
import json
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

HAZE = "NearBGLayer1"
WATER = "BottomWater"
PAVED = ("BottomLayer", "UpperLayer")  # below the water and above it
NO_TILE = 1  # the see-through first tile; below it, no tile at all

Block = tuple[tuple[int, ...], ...]  # rows of tile numbers in the tilemap

BEDS: dict[str, tuple[Block, ...]] = {
    "map_30081": (
        ((743, 744, 745), (807, 808, 809)),
        ((738, 739, 740), (802, 803, 804)),
    ),
}

# where a place's commonest bed and mask are not its open water's
OPEN: dict[str, tuple[int, int]] = {"map_20160": (290, 899)}


def open_stack(group: str, commonest: tuple[int, int] | None) -> tuple[int, int] | None:
    """The bed and the mask of the place's open water, given its ``commonest`` pair of them."""
    return OPEN.get(group, commonest) if commonest is not None else None


def _layers(layers: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for lay in layers:
        yield lay
        yield from _layers(lay.get("layers", []))


def lay(tilemap: dict[str, Any], group: str) -> int:
    """Lays the bed of the place ``group`` by position on ``tilemap``; returns the pieces changed."""
    blocks = BEDS.get(group, ())
    named = {lay["name"]: lay for lay in _layers(tilemap["layers"])}
    if not blocks or WATER not in named:
        return 0
    block_of = {gid: block for block in blocks for row in block for gid in row}
    water, width = named[WATER]["data"], tilemap["width"]
    changed = 0
    for data in (named[name]["data"] for name in PAVED if name in named):
        for i, over in enumerate(water):
            block = block_of.get(data[i])
            if over <= NO_TILE or block is None:
                continue
            row = block[i // width % len(block)]
            gid = row[i % width % len(row)]
            changed += gid != data[i]
            data[i] = gid
    return changed


def usual_haze(place: Path) -> dict[str, Any] | None:
    """The haze most of the place's own maps have, or None where none has any."""
    found: list[dict[str, Any]] = []
    for path in sorted(place.glob("*/tilemap.json")):
        tilemap = json.loads(path.read_text(encoding="utf-8-sig"))
        found += [x for x in _layers(tilemap["layers"]) if x["name"] == HAZE]
    if not found:
        return None
    settings = [json.dumps(x.get("properties"), sort_keys=True) for x in found]
    usual, _count = Counter(settings).most_common(1)[0]
    return found[settings.index(usual)]


def set_haze(tilemap: dict[str, Any], haze: dict[str, Any] | None) -> None:
    """Gives ``tilemap``'s haze, where it has one, the settings and the place of ``haze``."""
    if haze is None:
        return
    for layer in _layers(tilemap["layers"]):
        if layer["name"] == HAZE:
            own = layer["id"]
            layer.clear()
            layer.update(copy.deepcopy(haze), id=own)
