"""Map tile animations (tileset record pointer 5, ``+0x14``; dos-notes calls it "Tile animation
data pointer?").

Read from the USA ROM (2026-12-01, checked by matching each group's first frame against the
tileset's own art at the group's destination: tilesets 46, 48, 50, 51 and 56; tileset 47's still
art is another picture than its loop's first frame, so a still render is not what the game shows):

* the pointer leads to one 16-byte entry: the frames' art (an art block, LZ77), u16 frame count,
  u16 group count, a pointer to the frames, a pointer to the groups. The entries of all tilesets
  sit one after another, so a tileset's pointer is the start of its own entry only.
* a frame is u16 first tile in the frames' art, u16 tile count.
* a group is u16 destination (the 8x8 tile of the tileset's art the frames are copied over), u16
  step count, a pointer to its steps; a step is u16 frame, u16 ticks (at 60 a second), played in
  a loop. The world map's door bubble (tileset 0, destination 505) shows four frames, 8 ticks each,
  as seen in the emulator.

Each group's frames are written as whole atlases with that group's tiles swapped in (the other
groups on their first frame), so a frame of any cell can be cut like the still atlas.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass

from PIL import Image

from legacy.common import gfx
from legacy.common.binary import Rom

from . import layout
from .regions import where
from .sprites import BLOCK_ART, TILE_MASK, read_block
from .tilesets import (
    ATLAS_CELLS,
    FOREGROUND_FIRST_CELL,
    TILE_IDS,
    Tileset,
    build_atlas,
)

ANIMATION_POINTER = 0x14
ENTRY_SIZE = 16
FRAME_SIZE = 4
GROUP_SIZE = 8
STEP_SIZE = 4
TICKS_PER_SECOND = 60


@dataclass(frozen=True)
class Group:
    dest: int  # first 8x8 tile of the tileset's art the frames are copied over
    tiles: int
    steps: tuple[tuple[int, int], ...]  # (frame, ticks), looped


@dataclass(frozen=True)
class Animation:
    art: bytes
    frames: tuple[tuple[int, int], ...]  # (first tile in art, tile count)
    groups: tuple[Group, ...]


def read_animation(rom: Rom, tileset_id: int) -> Animation | None:
    base = where(rom).tileset_table + layout.TILESET_RECORD_SIZE * tileset_id
    if not rom.is_gba_pointer(base + ANIMATION_POINTER):
        return None
    entry = rom.gba_pointer(base + ANIMATION_POINTER)
    art_at = rom.gba_pointer(entry)
    frame_count, group_count = rom.u16(entry + 4), rom.u16(entry + 6)
    frames_at, groups_at = rom.gba_pointer(entry + 8), rom.gba_pointer(entry + 12)
    _, art = read_block(rom, art_at, BLOCK_ART)
    frames = tuple(
        (rom.u16(frames_at + FRAME_SIZE * i), rom.u16(frames_at + FRAME_SIZE * i + 2))
        for i in range(frame_count)
    )
    groups = []
    for g in range(group_count):
        at = groups_at + GROUP_SIZE * g
        steps_at = rom.gba_pointer(at + 4)
        steps = tuple(
            (rom.u16(steps_at + STEP_SIZE * i), rom.u16(steps_at + STEP_SIZE * i + 2))
            for i in range(rom.u16(at + 2))
        )
        tiles = frames[steps[0][0]][1]
        groups.append(Group(rom.u16(at), tiles, steps))
    return Animation(art, frames, tuple(groups))


def tile_bytes(tileset: Tileset) -> int:
    return gfx.BYTES_PER_8BPP_TILE if tileset.eight_bpp else gfx.BYTES_PER_4BPP_TILE


def with_frame(tileset: Tileset, anim: Animation, group: Group, frame: int) -> Tileset:
    """The tileset with one group's tiles replaced by one frame."""
    size = tile_bytes(tileset)
    first, count = anim.frames[frame]
    count = min(count, group.tiles)
    art = bytearray(tileset.art)
    art[group.dest * size : (group.dest + count) * size] = anim.art[
        first * size : (first + count) * size
    ]
    return dataclasses.replace(tileset, art=bytes(art))


def group_cells(tileset: Tileset, group: Group) -> list[int]:
    """Atlas cells drawn with any of the group's tiles."""
    lo, hi = group.dest, group.dest + group.tiles
    out = []
    for cell in range(ATLAS_CELLS):
        entries = tileset.cell_entries(cell % TILE_IDS, cell >= FOREGROUND_FIRST_CELL)
        if any(lo <= (e & TILE_MASK) < hi for e in entries if e):
            out.append(cell)
    return out


def frame_atlases(
    tileset: Tileset, anim: Animation, map_type: int, clear_backdrop: bool = False
) -> dict[tuple[int, int], Image.Image]:
    """(group, frame) -> the atlas with that group on that frame."""
    out = {}
    for g, group in enumerate(anim.groups):
        for frame in sorted({f for f, _ in group.steps}):
            out[(g, frame)] = build_atlas(
                with_frame(tileset, anim, group, frame), map_type, clear_backdrop
            )
    return out


def animation_json(tileset: Tileset, anim: Animation) -> dict[str, object]:
    """The tileset JSON's ``animation``: each group's cells, steps and frame atlases."""
    return {
        "ticks_per_second": TICKS_PER_SECOND,
        "groups": [
            {
                "dest": group.dest,
                "tiles": group.tiles,
                "cells": group_cells(tileset, group),
                "steps": [list(s) for s in group.steps],
                "frames": {
                    str(f): f"{tileset.tileset_id}_anim{g}_{f}.png"
                    for f in sorted({f for f, _ in group.steps})
                },
            }
            for g, group in enumerate(anim.groups)
        ],
    }
