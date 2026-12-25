"""The water of a floor that ``soc_moods`` recolours: FF1 PR's own, with its bed no further from Dawn of
Souls' water than FF1 PR's is.

FF1 PR draws water in two parts. ``BottomLayer`` holds the bed, a picture. The layers named ``Water``
hold masks, not pictures. Their shader draws its moving sheet, half see-through, only where a mask pixel
has no red at all, and by its blue how light the water is there: 255 the open water, 0 the shade at the
foot of a bank. A recoloured mask got a little red in half its pixels, and those showed the bare bed
between spots of water. The masks stay as they are.

The bed, being half of what the player sees, takes one even change instead of the change of each of the
original's pixels, which are waves and not stones. The change is the one Dawn of Souls makes to its open
water, and on each axis of the colour (light, red to green, yellow to blue) it goes only as far as the bed
comes nearer to Dawn of Souls' water: where FF1 PR's bed is already past it, or the original leaves its
water alone, the bed stays as it is. In the shade,
where a bed tile holds the foot of the bank, the picture keeps the colours of ``soc_moods`` on the pixels
the original recolours, and FF1 PR's own on the rest.

Read from FF1 PR 1.2.1.0's masks and from shots of the game: of the wet pixels in shots of 0xB0, 0x83 and
0xAC, those whose mask had red 1 or more showed the bed's exact colour, those with red 0 the water.
"""

from __future__ import annotations

import logging
from collections import Counter, defaultdict
from collections.abc import Iterator
from typing import Any

import numpy as np
from soc_lab import to_lab, to_rgb
from soc_layout import GID_FLAGS, NO_TILE, TILE_PX

log = logging.getLogger("soc_watercolour")

BED = "BottomLayer"
WATER = "Water"  # in the name of every layer of masks
MASK = "BottomWater"
FULL = 255  # the blue of a mask's open water; 0 is the shade of a bank
FOREGROUND_CELL = 512  # the original's sheets: a tile's foreground, this many cells on
OPAQUE = 128


def _layers(layers: list[dict[str, Any]]) -> Iterator[tuple[str, list[int]]]:
    for lay in layers:
        if isinstance(lay.get("data"), list):
            yield lay["name"], [g & ~GID_FLAGS for g in lay["data"]]
        yield from _layers(lay.get("layers", []))


def masks(tilemap: dict[str, Any]) -> set[int]:
    """The gids of the water's masks, their animation frames with them."""
    found = {
        g
        for name, data in _layers(tilemap["layers"])
        if WATER in name
        for g in data
        if g not in NO_TILE
    }
    sheet = tilemap["tilesets"][0]
    first = sheet.get("firstgid", 1)
    for tile in sheet.get("tiles", []):
        if tile["id"] + first in found:
            found |= {f["tileid"] + first for f in tile.get("animation", [])}
    return found


def beds(tilemap: dict[str, Any], tiles: list[int]) -> dict[int, tuple[int, int]]:
    """Each bed gid with the mask and the original's tile it goes with most; none that the floor
    draws dry as often as wet."""
    layers = dict(_layers(tilemap["layers"]))
    if BED not in layers or MASK not in layers:
        return {}
    over: dict[int, Counter[tuple[int, int]]] = defaultdict(Counter)
    dry = Counter(g for name, data in layers.items() if name != BED for g in data)
    for bed, mask, tile in zip(layers[BED], layers[MASK], tiles, strict=True):
        if mask in NO_TILE:
            dry[bed] += 1
        elif bed not in NO_TILE:
            over[bed][mask, tile] += 1
    return {
        bed: count.most_common(1)[0][0]
        for bed, count in over.items()
        if count.total() > dry[bed]
    }


def open_water(
    tilemap: dict[str, Any], tiles: list[int], full: set[int]
) -> tuple[int, int] | None:
    """The open water, the commonest where only a bed is drawn and one of the ``full`` masks on it: the
    original's tile and the bed's gid."""
    layers = dict(_layers(tilemap["layers"]))
    if BED not in layers or MASK not in layers:
        return None
    above = [d for name, d in layers.items() if name != BED and WATER not in name]
    count = Counter(
        (tile, layers[BED][i])
        for i, tile in enumerate(tiles)
        if layers[MASK][i] in full and all(d[i] in NO_TILE for d in above)
    )
    return count.most_common(1)[0][0] if count else None


def nearer(mean: np.ndarray, old: np.ndarray, new: np.ndarray) -> np.ndarray:
    """How far a bed of the colour ``mean`` moves when the original changes its water from ``old`` to
    ``new`` (all Lab): that way on each axis, and on none past ``new`` or away from it; no change of hue
    at all where the original's, taken whole, leads away from ``new``."""
    way, gap = new - old, new - mean
    move = np.where(way * gap > 0, np.sign(gap) * np.minimum(abs(way), abs(gap)), 0.0)
    if way[1:] @ gap[1:] <= 0:
        move[1:] = 0
    return move


def changed(base: np.ndarray, variant: np.ndarray, tile: int) -> np.ndarray:
    """The pixels (16 x 16) of the original's ``tile`` that the second sheet recolours."""
    out = np.zeros((TILE_PX, TILE_PX), bool)
    for cell in (tile, FOREGROUND_CELL + tile):
        a, b = _cell(base, cell), _cell(variant, cell)
        out |= (a[..., 3] >= OPAQUE) & (a[..., :3] != b[..., :3]).any(-1)
    return out


def _cell(sheet: np.ndarray, cell: int) -> np.ndarray:
    y, x = divmod(cell, sheet.shape[1] // TILE_PX)
    return sheet[y * TILE_PX : (y + 1) * TILE_PX, x * TILE_PX : (x + 1) * TILE_PX]


def keep(
    picture: np.ndarray,
    own: np.ndarray,
    base: np.ndarray,
    variant: np.ndarray,
    tilemap: dict[str, Any],
    tiles: list[int],
) -> int:
    """Puts the water back into ``picture``, the recoloured copy of the atlas ``own`` (RGBA arrays, the
    way the tilemap counts its cells); ``base`` and ``variant`` are the original's two sheets, ``tiles``
    the floor's. Returns the number of beds."""
    first = tilemap["tilesets"][0].get("firstgid", 1)
    full = set()
    for gid in masks(tilemap):
        mask = _cell(own, gid - first)
        _cell(picture, gid - first)[:] = mask
        if mask[..., 2].min() == FULL:
            full.add(gid)
    water = open_water(tilemap, tiles, full)
    if water is None:
        return 0
    tile, bed = water
    seen = _cell(base, tile)[..., 3] >= OPAQUE
    old, new = (
        to_lab(_cell(sheet, tile)[seen][:, :3]).mean(0) for sheet in (base, variant)
    )
    # one move for all of them, so that no piece stands out from its neighbours
    move = nearer(to_lab(_cell(own, bed - first)[..., :3]).mean((0, 1)), old, new)
    under = beds(tilemap, tiles)
    for bed, (mask, tile) in under.items():
        mine = _cell(own, bed - first)
        wet = _cell(own, mask - first)[..., 2:3] / FULL
        even = mine[..., :3]
        if move.any():
            even = to_rgb(to_lab(even) + move)
        cell = _cell(picture, bed - first)
        bank = changed(base, variant, tile)[..., None]
        shade = np.where(bank, cell[..., :3], mine[..., :3])
        cell[..., :3] = np.round(shade * (1 - wet) + even * wet)
    return len(under)
