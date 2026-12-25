"""Dawn of Souls' tile animations (read by ``legacy.ff1.tileanim`` into the player's ROM extract)
played back for the floors and the world mark the build draws from the ROM: a cell's
pictures over one loop, and their ticks as Tiled frame durations."""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageChops

TILE_PX = 16


def cut_cell(sheet: Image.Image, cell: int, columns: int) -> Image.Image:
    x, y = (cell % columns) * TILE_PX, (cell // columns) * TILE_PX
    return sheet.crop((x, y, x + TILE_PX, y + TILE_PX)).convert("RGBA")


@dataclass(frozen=True)
class TileAnim:
    """One animation group of the original's tileset (``legacy.ff1.tileanim``): the atlas cells it
    draws, its looped steps (frame, ticks at TICKS_PER_SECOND) and each frame's whole atlas."""

    cells: frozenset[int]
    steps: tuple[tuple[int, int], ...]
    atlases: dict[int, Image.Image]


TICKS_PER_SECOND = 60
MS_PER_SECOND = 1000
MAX_TIMELINE_TICKS = (
    3600  # a minute: groups sharing a cell loop together well within it
)


def load_anims(
    gba_dir: Any, tileset: dict[str, Any], sub: str = ""
) -> tuple[TileAnim, ...]:
    """The tileset's animation groups from the player's ROM extract (none: an older extract);
    ``sub``: the folder under tilesets/ the frames are read from (the sky floors' see-through
    copies)."""
    anim = tileset.get("animation")
    if not anim:
        return ()
    return tuple(
        TileAnim(
            frozenset(g["cells"]),
            tuple((f, t) for f, t in g["steps"]),
            {
                int(f): Image.open(gba_dir / "tilesets" / sub / name).convert("RGBA")
                for f, name in g["frames"].items()
            },
        )
        for g in anim["groups"]
    )


def timeline(groups: list[TileAnim]) -> list[tuple[tuple[int, ...], int]]:
    """The states of several groups played together: (each group's frame, ticks), one loop."""
    totals = [sum(t for _, t in g.steps) for g in groups]
    span = 1
    for t in totals:
        span = span * t // math.gcd(span, t)
    span = min(span, MAX_TIMELINE_TICKS)
    cuts = {0, span}
    for g in groups:
        at = 0
        while at < span:
            for _, ticks in g.steps:
                at += ticks
                if at < span:
                    cuts.add(at)
    points = sorted(cuts)

    def frame_at(g: TileAnim, total: int, tick: int) -> int:
        tick %= total
        for frame, ticks in g.steps:
            if tick < ticks:
                return frame
            tick -= ticks
        return g.steps[-1][0]

    out: list[tuple[tuple[int, ...], int]] = []
    for a, b in itertools.pairwise(points):
        state = tuple(frame_at(g, t, a) for g, t in zip(groups, totals))
        if out and out[-1][0] == state:
            out[-1] = (state, out[-1][1] + b - a)
        else:
            out.append((state, b - a))
    return out


def frames_of(
    sheet: Image.Image, columns: int, cell: int, anims: tuple[TileAnim, ...]
) -> list[tuple[Image.Image, int]]:
    """The cell's pictures over one loop, (picture, ticks); one still picture when it does not
    animate. Each group changes only its own 8x8 tiles, so its changed pixels go over the rest."""
    still = cut_cell(sheet, cell, columns)
    groups = [g for g in anims if cell in g.cells]
    if not groups:
        return [(still, 0)]
    out = []
    for state, ticks in timeline(groups):
        pic = still.copy()
        for g, frame in zip(groups, state):
            shown = cut_cell(g.atlases[frame], cell, columns)
            changed = (
                ImageChops.difference(shown, still)
                .convert("L")
                .point(lambda v: 255 if v else 0)
            )
            pic.paste(shown, (0, 0), changed)
        out.append((pic, ticks))
    return out


def durations_ms(ticks: list[int]) -> list[int]:
    """Steps of ``ticks`` (at TICKS_PER_SECOND) as whole milliseconds that add up over the loop as
    the ticks do (8 ticks: 133, 134, 133, 133)."""
    out, at = [], 0
    for t in ticks:
        out.append(
            round((at + t) * MS_PER_SECOND / TICKS_PER_SECOND)
            - round(at * MS_PER_SECOND / TICKS_PER_SECOND)
        )
        at += t
    return out
