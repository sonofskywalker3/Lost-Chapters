"""The walls beside the lamps of FF1 PR's cottages (atlas Map_20091_1): still where no lamp stands.

FF1 PR's own cottage lights the wall on both sides of a lamp: the wall tile's picture changes in the one
column of pixels that touches the lamp. A restored cottage draws the same wall tiles in other places, some
of them with no lamp beside them, where that column would flash alone on a bare wall."""

from __future__ import annotations

from typing import Any

import soc_floor

ATLAS = "Map_20091_1"
WALL_LAYER = "GroundLayer"
LAMP = 609
LEFT, RIGHT = -1, 1
# wall tile: the sides its light is on (compared by pixels, FF1 PR 1.2.1.0)
LIT_SIDES: dict[int, tuple[int, ...]] = {
    802: (LEFT, RIGHT),
    803: (LEFT, RIGHT),
    804: (RIGHT,),
}
# the same picture without the movement stands this many tiles earlier in the atlas (compared by pixels)
STILL_TWIN = 512


def still_bare_walls(tilemap: dict[str, Any]) -> int:
    """Draw the still twin of each lit wall tile that lacks a lamp on a side it lights; how many."""
    if tilemap["tilesets"][0]["name"] != ATLAS:
        return 0
    layer = soc_floor.named_layers(tilemap["layers"])[WALL_LAYER]
    data, width = layer["data"], layer["width"]
    bare = [
        i
        for i, gid in enumerate(data)
        if any(
            not 0 <= i % width + side < width or data[i + side] != LAMP
            for side in LIT_SIDES.get(gid, ())
        )
    ]
    for i in bare:
        data[i] -= STILL_TWIN
    return len(bare)
