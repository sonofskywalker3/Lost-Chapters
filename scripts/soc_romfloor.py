"""Soul of Chaos floors drawn whole with Dawn of Souls' own tiles, from the player's ROM extract.

The floors on tilesets FF1 Pixel Remaster has no art for
(eight then; 0x90 since C164) are drawn with the original's tiles, cut at install time from the
player's ROM extract into the floor's own copy of its atlas (``soc_recolour.add_second_atlas``).
Nothing of the ROM is shipped.

Per cell: the GBA background picture on BottomLayer, its foreground picture (what the original
draws over the party: tree tops, roofs, wall tops) on UpperLayer. Where the floor's template has a
water layer, FF1 PR's animated water stays: a cell whose picture holds the original's water
colours takes the template's own water stack (its river bed on BottomLayer, the water mask on the
water layer), and the original's picture goes over it on GroundLayer with those water pixels made
see-through. The water's shade (the darker blue the original draws along the banks, used for nothing
else) becomes a see-through shadow on FF1 PR's water, as much darker than it as the shade is than
the original's water. Only water pixels joined to the tile's edge or to the shade are cut, so a
highlight of the same colour inside a wall or roof stays. Passability is the GBA's, set elsewhere (``soc_floor``).
Cells left open on the sky are kept; chests are drawn afterwards, over the floor.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import soc_roomdoors
from PIL import Image
from soc_tileanim import (  # noqa: F401  (names the build and tests reach through here)
    MS_PER_SECOND,
    TICKS_PER_SECOND,
    TileAnim,
    cut_cell,
    durations_ms,
    frames_of,
    load_anims,
    timeline,
)

log = logging.getLogger("soc_romfloor")

TILE_PX = 16
SHEET_COLUMNS = 16
NO_PICTURE = 1  # the see-through first tile of every atlas
EMPTY = 0
GID_FLAGS = 0xE0000000
EMPTY_CELL = -1  # a GBA layer cell with no picture
BOTTOM, GROUND, UPPER, CEIL = "BottomLayer", "GroundLayer", "UpperLayer", "CeilLayer"
WATER_LAYER = "BottomWater"
OPAQUE = 255
RGB = tuple[int, int, int]


@dataclass(frozen=True)
class RomFloor:
    """A floor drawn whole from the ROM: its water colours (the original's palette entries the
    floor's water is drawn in; empty: the floor keeps the ROM's water as it is), the ``shade`` of
    that water along its banks, the ``glint`` colour of the lone pixels in it, and whether it lies
    over Dawn of Souls' cloud sea (``sky``: drawn from the extract's tilesets/sky/ atlases, whose
    background colour-0 pixels are see-through, as the GBA shows the cloud layer through them;
    the cloud sea is the far layer behind, soc_sky)."""

    water: frozenset[RGB] = frozenset()
    sky: bool = False
    shade: frozenset[RGB] = frozenset()
    glint: frozenset[RGB] = frozenset()


# Each floor's open-water colours (the colours of its all-water tile, from the ROM extract)
WATER_47: frozenset[RGB] = frozenset({(58, 165, 255), (115, 214, 255), (173, 239, 255)})
WATER_48: frozenset[RGB] = frozenset(
    {(16, 49, 107), (25, 107, 123), (74, 148, 156), (107, 197, 197)}
)
WATER_50: frozenset[RGB] = frozenset({(25, 123, 181), (33, 132, 181), (49, 140, 181)})
# The colours of its shade along the banks: on these floors no other picture holds them (every cell and
# animation frame read; tilesets 47 and 50 are one drawing in two palettes, so one entry each)
SHADE_47: frozenset[RGB] = frozenset({(49, 115, 239)})
SHADE_48: frozenset[RGB] = frozenset({(0, 58, 99), (8, 41, 82), (0, 33, 74)})
SHADE_50: frozenset[RGB] = frozenset({(8, 115, 181)})
# The colour of the glints in the shore water of tilesets 47 and 50 (one or two pixels each)
GLINT_47: frozenset[RGB] = frozenset({(247, 255, 255)})
GLINT_50: frozenset[RGB] = frozenset({(58, 148, 189)})
LUMA = (0.299, 0.587, 0.114)

SKY_SUB = "sky"  # the extract's tilesets/sky/ (legacy/ff1/extract_maps.SKY_FOLDER)

# The lakes of 0x80, 0x8A and 0xA1: "pr" draws FF1 PR's animated water
# under the original's shores; "rom" keeps Dawn of Souls' own water pictures,
# animated as the ROM animates them (as 0x7B, 0xA9 and 0xBC, whose lake came out grey on Elfheim's
# river bed).
LAKE_WATER = "pr"
LAKE_WATERS = ("pr", "rom")


def whole(lake_water: str = LAKE_WATER) -> dict[int, RomFloor]:
    """GBA map -> how it is drawn. Water colours only where the floor's
    template has a water layer, the place's liquid is water and ``lake_water`` is "pr"; 0x7B and
    0xA9 (no water layer), 0xBC and 0xC6 (its pools purple and grey-green, not water)
    keep the ROM's own pictures, animated as the ROM does."""
    if lake_water not in LAKE_WATERS:
        raise ValueError(f"lake water {lake_water!r}: one of {LAKE_WATERS}")
    pr = lake_water == "pr"

    def lake(
        colours: frozenset[RGB],
        shade: frozenset[RGB],
        glint: frozenset[RGB] = frozenset(),
    ) -> RomFloor:
        return RomFloor(colours, shade=shade, glint=glint) if pr else RomFloor()

    return {
        0x7B: RomFloor(),
        0x80: lake(WATER_47, SHADE_47, GLINT_47),
        0x8A: lake(WATER_48, SHADE_48),
        # Hellfire's Scalding Bats: in Mount Gulg's tiles its pillars and holes turned to lava and the
        # bricks that do not burn looked like the rest
        0x90: RomFloor(),
        0xA1: lake(WATER_50, SHADE_50, GLINT_50),
        0xA9: RomFloor(sky=True),
        0xBC: RomFloor(),
        0xC1: RomFloor(),
        0xC6: RomFloor(sky=True),
    }


WHOLE: dict[int, RomFloor] = whole()


EXTRACT_AGAIN = (
    "make the extract again (uv run python scripts/legacy/ff1 extract "
    '"<Dawn of Souls (USA).gba>" <gba dir> --all)'
)


class OldExtract(ValueError):
    """The extract was made before the code that reads it."""


def atlas_folder(tileset: dict[str, Any], floor: RomFloor) -> str:
    """The folder under tilesets/ the floor's pictures come from: the sky copies for a floor over
    the cloud sea. Refuses an extract made before they existed."""
    if not floor.sky:
        return ""
    if tileset.get("sky") != SKY_SUB:
        raise OldExtract(
            f"tileset {tileset.get('id', '?')} has no see-through sky atlas: {EXTRACT_AGAIN}"
        )
    return SKY_SUB


def load_doors(
    gba_dir: Path, tileset: dict[str, Any], gba: dict[str, Any]
) -> dict[int, Image.Image]:
    """Cell index -> the shut door Dawn of Souls' code lays over the open doorway of the tile."""
    if not gba.get("doors"):
        return {}
    if "doors" not in tileset:
        raise OldExtract(
            f"tileset {tileset.get('id', '?')} has no door pictures: {EXTRACT_AGAIN}"
        )
    strip = Image.open(gba_dir / "tilesets" / tileset["doors"]).convert("RGBA")
    return {
        d["y"] * gba["width"] + d["x"]: strip.crop(
            (d["style"] * TILE_PX, 0, (d["style"] + 1) * TILE_PX, TILE_PX)
        )
        for d in gba["doors"]
    }


def with_door(
    seq: list[tuple[Image.Image, int]], door: Image.Image
) -> list[tuple[Image.Image, int]]:
    return [(Image.alpha_composite(picture, door), t) for picture, t in seq]


def layer_cells(gba: dict[str, Any], room: bool = False) -> tuple[list[int], list[int]]:
    """Each cell's background and foreground atlas cells (EMPTY_CELL: none), as the original's
    render draws the floor (a dungeon floor: its outside view, or with ``room`` its room view)."""
    by_name = {lay["name"]: lay["tiles"] for lay in gba["layers"]}
    if "background" in by_name:
        return by_name["background"], by_name["foreground"]
    view = "room" if room else "outside"
    return by_name[f"{view}_background"], by_name[f"{view}_foreground"]


def is_dungeon(gba: dict[str, Any]) -> bool:
    """A dungeon floor: two views, as FF1 PR's own dungeons keep them: the room view on BottomLayer
    and GroundLayer, the outside view on UpperLayer and CeilLayer, which FF1 PR shows while the party
    walks the corridor (its upper collision layer) and hides inside a room (seen on 0x7B and 0xA9,
    2026-12-21, 1.2.1.0)."""
    return any(lay["name"] == "room_background" for lay in gba["layers"])


def water_mask(
    tile: Image.Image, water: frozenset[RGB], shade: frozenset[RGB] = frozenset()
) -> set[tuple[int, int]]:
    """The tile's water pixels joined to its edge through other water pixels; with ``shade``, its
    shade pixels too, and the water joined to those or to its see-through pixels (a bank drawn as
    foreground over the water)."""
    px = tile.load()
    assert px is not None

    def wet(x: int, y: int) -> bool:
        r, g, b, a = px[x, y]
        return a == OPAQUE and ((r, g, b) in water or (r, g, b) in shade)

    def starts(x: int, y: int) -> bool:
        if x in (0, last) or y in (0, last):
            return True
        around = ((x, y), (x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
        return bool(shade) and any(px[q][3] == 0 or px[q][:3] in shade for q in around)

    last = TILE_PX - 1
    todo = [
        (x, y)
        for x in range(TILE_PX)
        for y in range(TILE_PX)
        if wet(x, y) and starts(x, y)
    ]
    seen = set(todo)
    while todo:
        x, y = todo.pop()
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            inside = 0 <= nx < TILE_PX and 0 <= ny < TILE_PX
            if inside and (nx, ny) not in seen and wet(nx, ny):
                seen.add((nx, ny))
                todo.append((nx, ny))
    return seen


def glints(
    tile: Image.Image, mask: set[tuple[int, int]], colours: frozenset[RGB]
) -> set[tuple[int, int]]:
    """The pixels of a glint's colour that touch the water of ``mask``, over a corner or over each
    other too: they would stand still as lone dots in FF1 PR's moving water."""
    lone = {
        (x, y)
        for x in range(TILE_PX)
        for y in range(TILE_PX)
        if colours and (x, y) not in mask and tile.getpixel((x, y))[:3] in colours
    }
    found: set[tuple[int, int]] = set()
    todo = list(mask)
    while todo:
        x, y = todo.pop()
        new = {(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)} & lone
        lone -= new
        found |= new
        todo += new
    return found


def at_the_water(wet: set[int], width: int) -> set[int]:
    """The ``wet`` cells with another beside them, corners included: a lone one is a dark patch of
    ground in a colour the water has too (0xA1's (27,18))."""
    return {
        i
        for i in wet
        if any(
            i + dy * width + dx in wet and 0 <= i % width + dx < width
            for dy in (-1, 0, 1)
            for dx in (-1, 0, 1)
            if (dx, dy) != (0, 0)
        )
    }


def see_through(
    tile: Image.Image,
    cut: Iterable[tuple[int, int]],
    shadows: dict[RGB, int] | None = None,
) -> Image.Image:
    """The tile with the ``cut`` pixels clear, those of a ``shadows`` colour black at its alpha."""
    out = tile.copy()
    for xy in cut:
        alpha = shadows.get(tile.getpixel(xy)[:3], 0) if shadows else 0
        out.putpixel(xy, (0, 0, 0, alpha))
    return out


def _luma(rgb: Iterable[float]) -> float:
    return sum(w * c for w, c in zip(LUMA, rgb))


def shadow_alphas(floor: RomFloor, open_water: Image.Image | None) -> dict[RGB, int]:
    """Each shade colour -> the alpha of black that darkens FF1 PR's water as the shade is darker
    than the floor's all-water picture (none given: than its water colours' mean)."""
    if not floor.shade:
        return {}
    seen = open_water.getcolors() if open_water else [(1, c) for c in floor.water]
    light = sum(n * _luma(c) for n, c in seen) / sum(n for n, _ in seen)
    return {
        c: max(0, min(OPAQUE, round(OPAQUE * (1 - _luma(c) / light))))
        for c in floor.shade
    }


def blank(tile: Image.Image) -> bool:
    return tile.getextrema()[3][1] == 0


def water_stack(tpl_tiles: dict[str, Any]) -> tuple[int, int] | None:
    """The template's commonest open-water stack: (river bed gid on BottomLayer, water mask gid)."""
    from soc_floor import named_layers

    lay = named_layers(tpl_tiles["layers"])
    if WATER_LAYER not in lay or BOTTOM not in lay:
        return None
    water, bottom = lay[WATER_LAYER]["data"], lay[BOTTOM]["data"]
    pairs = Counter(
        (bottom[i] & ~GID_FLAGS, w & ~GID_FLAGS) for i, w in enumerate(water) if w
    )
    return pairs.most_common(1)[0][0] if pairs else None


@dataclass
class Drawn:
    """The floor's cells as gids from ``first_gid`` on, the sheet those gids index, and the
    animated gids with their frames (gid, ms)."""

    layers: dict[str, list[int]]
    sheet: Image.Image
    pictures: int
    wet: int
    animations: dict[int, list[tuple[int, int]]]


def add_animations(tilemap: dict[str, Any], drawn: Drawn) -> None:
    """The animated gids as Tiled tile animations in the floor's tileset (``add_second_atlas``
    moves them with the pictures)."""
    ts = tilemap["tilesets"][0]
    first = ts.get("firstgid", 1)
    tiles = ts.setdefault("tiles", [])
    for gid, frames in drawn.animations.items():
        tiles.append(
            {
                "id": gid - first,
                "animation": [
                    {"tileid": f - first, "duration": ms} for f, ms in frames
                ],
            }
        )


def draw(
    gba: dict[str, Any],
    sheet_of_rom: Image.Image,
    rom_columns: int,
    floor: RomFloor,
    stack: tuple[int, int] | None,
    first_gid: int,
    anims: tuple[TileAnim, ...] = (),
    doors: dict[int, Image.Image] | None = None,
) -> Drawn:
    """Every cell's layers drawn with the ROM's pictures (gids into the returned sheet), animated
    as the original animates them, a shut door (``load_doors``) over the background: for good on a
    town map, and on a dungeon floor until its door object plays the second frame."""
    bg, fg = layer_cells(gba)
    room_bg, room_fg = layer_cells(gba, room=True)
    pictures: list[Image.Image] = []
    index: dict[Any, int] = {}
    animations: dict[int, list[tuple[int, int]]] = {}

    def slot(key: Any, tile: Image.Image) -> int:
        if key not in index:
            index[key] = len(pictures)
            pictures.append(tile)
        return first_gid + index[key]

    def gid_of(seq: list[tuple[Image.Image, int]]) -> int:
        """A still picture, or an animated tile of its own (never shared with a still one) whose
        frames are pictures too."""
        first = seq[0][0]
        if all(pic.tobytes() == first.tobytes() for pic, _ in seq):
            return NO_PICTURE if blank(first) else slot(first.tobytes(), first)
        key = ("animated", tuple((pic.tobytes(), t) for pic, t in seq))
        if key in index:
            return first_gid + index[key]
        gid = slot(key, first)
        frames = []
        for (pic, _), ms in zip(seq, durations_ms([t for _, t in seq])):
            frame = NO_PICTURE if blank(pic) else slot(("frame", pic.tobytes()), pic)
            frames.append((frame, ms))
        animations[gid] = frames
        return gid

    def door_gid(doorway: list[tuple[Image.Image, int]], door: Image.Image) -> int:
        """A tile shut, then open, as FF1 PR's own door tiles; its door object plays it."""
        opened = doorway[0][0]
        shut = with_door(doorway, door)[0][0]
        key = ("door", shut.tobytes(), opened.tobytes())
        if key not in index:
            gid = slot(key, shut)
            frames = [slot(("frame", p.tobytes()), p) for p in (shut, opened)]
            animations[gid] = [(f, soc_roomdoors.FRAME_MS) for f in frames]
        return first_gid + index[key]

    def cut(seq: list[tuple[Image.Image, int]]) -> list[tuple[Image.Image, int]]:
        masks = [water_mask(p, water, floor.shade) for p, _ in seq]
        return [
            (see_through(p, mask | glints(p, mask, floor.glint), shadows), t)
            for (p, t), mask in zip(seq, masks)
        ]

    water = floor.water if stack is not None else frozenset()
    n = len(bg)
    shadows: dict[RGB, int] = {}
    if water:
        stills = (cut_cell(sheet_of_rom, c, rom_columns) for c in sorted(set(bg)))
        all_water = (p for p in stills if len(water_mask(p, water)) == TILE_PX**2)
        shadows = shadow_alphas(floor, next(all_water, None))
    out = {name: [NO_PICTURE] * n for name in (BOTTOM, GROUND, UPPER, CEIL)} | {
        WATER_LAYER: [EMPTY] * n
    }
    wet: set[int] = set()
    if water and not is_dungeon(gba):
        firsts = {
            c: frames_of(sheet_of_rom, rom_columns, c, anims)[0][0] for c in set(bg)
        }
        watery = {c for c, p in firsts.items() if water_mask(p, water)}
        wet = at_the_water({i for i, c in enumerate(bg) if c in watery}, gba["width"])
    for i in range(n):
        back = frames_of(sheet_of_rom, rom_columns, bg[i], anims)
        door = doors.get(i) if doors else None
        if door is not None and not is_dungeon(gba):
            back = with_door(back, door)
        front = (
            frames_of(sheet_of_rom, rom_columns, fg[i], anims)
            if fg[i] != EMPTY_CELL
            else [(Image.new("RGBA", (TILE_PX, TILE_PX)), 0)]
        )
        if is_dungeon(gba):
            room_back = frames_of(sheet_of_rom, rom_columns, room_bg[i], anims)
            if door is not None:
                out[UPPER][i] = door_gid(back, door)
                out[BOTTOM][i] = door_gid(room_back, door)
            else:
                out[UPPER][i] = gid_of(back)
                out[BOTTOM][i] = gid_of(room_back)
            out[CEIL][i] = gid_of(front)
            out[GROUND][i] = (
                gid_of(frames_of(sheet_of_rom, rom_columns, room_fg[i], anims))
                if room_fg[i] != EMPTY_CELL
                else NO_PICTURE
            )
            continue
        if i in wet:
            assert stack is not None
            out[BOTTOM][i], out[WATER_LAYER][i] = stack
            out[GROUND][i] = gid_of(cut(back))
            front = cut(front)
        else:
            out[BOTTOM][i] = gid_of(back)
        out[UPPER][i] = gid_of(front)
    rows = max(1, -(-len(pictures) // SHEET_COLUMNS))
    sheet = Image.new("RGBA", (SHEET_COLUMNS * TILE_PX, rows * TILE_PX), (0, 0, 0, 0))
    for k, pic in enumerate(pictures):
        sheet.paste(
            pic, ((k % SHEET_COLUMNS) * TILE_PX, (k // SHEET_COLUMNS) * TILE_PX)
        )
    return Drawn(out, sheet, len(pictures), len(wet), animations)


def open_sky(tile_layers: dict[str, dict[str, Any]], i: int) -> bool:
    """A cell the build left open on the sky (every layer empty)."""
    return all((lay["data"][i] & ~GID_FLAGS) == EMPTY for lay in tile_layers.values())


def only(drawn: Drawn, cells: Iterable[int]) -> Drawn:
    """``drawn`` for these cells alone: the animations no other cell uses are left out."""
    kept = {lay[i] for lay in drawn.layers.values() for i in cells}
    return replace(
        drawn,
        animations={g: f for g, f in drawn.animations.items() if g in kept},
    )


def apply(
    tilemap: dict[str, Any], drawn: Drawn, cells: Iterable[int] | None = None
) -> int:
    """Writes the drawn cells (``cells``: these only) into the floor's tilemap, leaving the open sky;
    returns how many cells were left. A missing water layer is not added (the floor's template has none)."""
    from soc_floor import named_layers

    lay = named_layers(tilemap["layers"])
    tile_layers = {k: v for k, v in lay.items() if k in (BOTTOM, GROUND, UPPER, CEIL)}
    n = len(drawn.layers[BOTTOM])
    # the template's other water layers (0xA1's UpperWater) hold the look-alike's water
    others = [k for k in lay if k.endswith("Water") and k not in drawn.layers]
    skipped = 0
    for i in range(n) if cells is None else cells:
        if open_sky(tile_layers, i):
            skipped += 1
            continue
        for name, data in drawn.layers.items():
            if name in lay:
                lay[name]["data"][i] = data[i]
        for name in others:
            lay[name]["data"][i] = EMPTY
    return skipped
