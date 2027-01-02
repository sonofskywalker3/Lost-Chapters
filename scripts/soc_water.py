"""The water of Hellfire's small worlds: a river looks like a river, and the sea is paler by a coast.

FF1 PR's world leaves its water cells empty and draws the water behind them (``FarBGLayer1``, the shader
``WorldmapFarBgWarterSurfaceShader``). A picture of two pixels a cell tells the shader which water is where
(``map_far_world/Map_10010_water_controller``, FF1 PR 1.2.1.0, held against the world's attribute layer cell by cell):

- green: a river, and the land around it, so that no edge of the river takes the sea's colour (all but 4 of the
  world's 1,122 river cells); of land that has the sea beside it too, the river's side only;
- at a river's mouth the green fades towards the sea, and red and blue tell which way that is;
- alpha: how pale the sea is, from the shore to nothing about six cells out.

A small world drawn with that picture has the big world's water at its own cells: rivers as open sea. So each gets a
picture of its own, painted here from its terrain. Whatever the map's size, the shader divides a place by 4096 (the big
world's 256 cells; read in its vertex program) and counts up from the bottom: a small world lies in the bottom left
corner of a picture of the big world's size, and goes on past its edges as the party sees it there. The shader also
reads half a cell to the right of the place it draws and a quarter of a cell below it, which FF1 PR's picture makes up
for by lying that much to the right; and Magicite gives a picture out of a file no filter, whatever its settings say,
so the steps between two cells are smoothed here.
"""

from __future__ import annotations

import io
import math
from typing import Any

from PIL import Image, ImageChops
from soc_modwriter import ModWriter

LAYER = "FarBGLayer1"
GROUP = "map_far_world"
ASSET_DIR = f"Assets/GameAssets/Serial/Res/Map/Map_Far/{GROUP}"
PIXELS = 2  # the picture's pixels a cell, as FF1 PR's own
WORLD = 256 * PIXELS  # the side of the picture the shader reads
SMOOTH = 2  # times as many pixels in the picture that is written, for the steps between two cells
RIGHT, DOWN = (
    2,
    1,
)  # the smoothed picture's pixels it lies aside of where the shader draws it
SPRITEDATA = (
    "Rect = [0,0,{size},{size}]\nPivot = [0.5,0.5]\nPixelsPerUnit = 1\nBorder = [0,0,0,0]\n"
    "WrapMode = Repeat\nFilterMode = Bilinear\n"
)

SEA, RIVERS = 15, frozenset({9, 10, 11})  # Dawn of Souls' classes (rivers, a waterfall)
RIVER = (0, 255, 0, 255)
# how pale the sea is at so many cells from land, measured on FF1 PR's picture
SHELF = (228, 202, 166, 126, 60, 18, 3, 0)
# a mouth's green on its river's side and its sea's side; red and blue by the way to the sea
INNER, OUTER = 204, 153
MOUTHS = {(1, 0): (255, 128), (-1, 0): (0, 128), (0, 1): (128, 0), (0, -1): (128, 255)}
Cell = tuple[int, int]
Colour = tuple[int, int, int, int]


def picture(gba: dict[str, Any]) -> Image.Image:
    """A small world's water, two pixels a cell; the world goes on at its other edge."""
    w, h = gba["width"], gba["height"]
    terrain = {(i % w, i // w): t for i, t in enumerate(gba["terrain"])}
    rivers = {c for c, t in terrain.items() if t in RIVERS}
    land = {c for c, t in terrain.items() if t != SEA} - rivers
    banks = {(x % w, y % h) for c in rivers for x, y in _around(c)} & land
    shores = {
        c for c in banks if any(terrain[x % w, y % h] == SEA for x, y in _around(c))
    }
    green = rivers | banks - shores
    out = Image.new("RGBA", (w * PIXELS, h * PIXELS))
    for x, y in terrain:
        colour = RIVER if (x, y) in green else (0, 0, 0, _shelf((x, y), land, w, h))
        out.paste(colour, _box((x, y)))
    for x, y in shores:
        left, top, right, bottom = _box((x, y))
        sides = {
            (-1, 0): (left, top, left + 1, bottom),
            (1, 0): (right - 1, top, right, bottom),
            (0, -1): (left, top, right, top + 1),
            (0, 1): (left, bottom - 1, right, bottom),
        }
        for (i, k), side in sides.items():
            if ((x + i) % w, (y + k) % h) in rivers:
                out.paste(RIVER, side)
    for cell in rivers:
        for way in MOUTHS:
            if terrain[(cell[0] + way[0]) % w, (cell[1] + way[1]) % h] == SEA:
                _mouth(out, cell, way)
    return out


def as_read(small: Image.Image) -> Image.Image:
    """A small world's picture as the shader reads it: from the bottom left of the big world's, and on past each edge."""
    w, h = small.size
    out = Image.new("RGBA", (WORLD, WORLD))
    for x in _starts(w):
        for y in _starts(h):
            out.paste(small, (x, WORLD - h - y))
    side = WORLD * SMOOTH
    smoothed = out.resize((side, side), Image.Resampling.BILINEAR)
    return ImageChops.offset(smoothed, RIGHT, DOWN)


def _starts(size: int) -> list[int]:
    """Where a copy begins along one side: at 0, before 0 (the far end, as the picture repeats) and on past it. FF1 PR
    draws a small world's farther half a lap back, so those two are whole and the one past it is what has to give."""
    return [size, WORLD - size, 0]


def _around(cell: Cell) -> list[Cell]:
    x, y = cell
    return [(x + i, y + k) for i in (-1, 0, 1) for k in (-1, 0, 1) if i or k]


def _box(cell: Cell) -> tuple[int, int, int, int]:
    x, y = (v * PIXELS for v in cell)
    return x, y, x + PIXELS, y + PIXELS


def _shelf(cell: Cell, land: set[Cell], w: int, h: int) -> int:
    """How pale the water of a cell is: by its distance from the nearest land, between two measured cells."""
    far = len(SHELF) - 1
    x, y = cell
    near = [
        math.hypot(i, k)
        for i in range(-far, far + 1)
        for k in range(-far, far + 1)
        if ((x + i) % w, (y + k) % h) in land
    ]
    d = min([*near, far])
    low = int(d)
    high = min(low + 1, far)
    return round(SHELF[low] + (SHELF[high] - SHELF[low]) * (d - low))


def _mouth(out: Image.Image, cell: Cell, way: Cell) -> None:
    red, blue = MOUTHS[way]
    left, top, _, _ = _box(cell)
    for i in range(PIXELS):
        for k in range(PIXELS):
            along = (
                i * way[0] + k * way[1]
            )  # the last pixel before the sea is the outer one
            outer = along == (PIXELS - 1 if sum(way) > 0 else 0)
            out.putpixel(
                (left + i, top + k), (red, OUTER if outer else INNER, blue, 255)
            )


def lay(
    mod: ModWriter, gba: dict[str, Any], name: str, tilemap: dict[str, Any]
) -> None:
    """Gives a small world's tilemap a water picture of its own, put into the mod under ``name``."""
    body = io.BytesIO()
    as_read(picture(gba)).save(body, "PNG")
    key = f"{name}_water_controller"
    asset = f"{ASSET_DIR}/{key}"
    mod.put_bytes(GROUP, asset, ".png", body.getvalue(), key)
    mod.put(
        GROUP,
        asset,
        ".spritedata",
        SPRITEDATA.format(size=WORLD * SMOOTH),
        None,
    )
    layer = next(at for at in tilemap["layers"] if at["name"] == LAYER)
    layer["image"] = f"../Map_far/{GROUP}/{key}.png"
