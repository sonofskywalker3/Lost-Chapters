"""Room doors drawn shut on the floors whose tiles have none.

Dawn of Souls' code draws a shut door over the open doorway of a room door's tile. FF1 PR's own floors
have the shut door in the tile, with a two-frame animation its door object plays when the party walks in.
A floor drawn in another tileset's closest tiles (0x90, 0xAE) got a plain doorway there: it takes its
group's own door. A floor drawn from the ROM gets the ROM's door the same way (soc_romfloor.draw)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from typing import Any

import soc_floor
from soc_floor import Cell

DOOR_ROWS = (-1, 0)  # the top of the door's frame, and the door
FRAMES = 2  # shut and open
FRAME_MS = 1  # each frame's time in FF1 PR's own door tiles: the door object shows them

Picture = tuple[
    dict[str, int], ...
]  # for each of DOOR_ROWS, the tile of each layer by name


def door_tiles(tilemap: dict[str, Any]) -> set[int]:
    """The tiles a door object can play: two frames of FRAME_MS (water and torches have longer ones)."""
    return {
        sheet["firstgid"] + tile["id"]
        for sheet in tilemap["tilesets"]
        for tile in sheet.get("tiles", [])
        if len(frames := tile.get("animation") or []) == FRAMES
        and all(f.get("duration") == FRAME_MS for f in frames)
    }


def picture_at(tilemap: dict[str, Any], cell: Cell) -> Picture:
    x, y = cell
    layers = soc_floor.named_layers(tilemap["layers"]).items()
    return tuple(
        {
            name: lay["data"][(y + dy) * lay["width"] + x]
            for name, lay in layers
            if "data" in lay
        }
        for dy in DOOR_ROWS
    )


def own_door(
    maps: Iterable[tuple[dict[str, Any], dict[str, Any]]],
) -> Picture | None:
    """The door FF1 PR draws most often on ``maps`` (tilemap, entities); None when they have none."""
    seen: Counter[tuple[tuple[tuple[str, int], ...], ...]] = Counter()
    for tilemap, entity in maps:
        moving = door_tiles(tilemap)
        for cell in soc_floor.door_regions(entity):
            if moving.intersection(soc_floor.drawn_at(tilemap, cell)):
                seen[
                    tuple(tuple(row.items()) for row in picture_at(tilemap, cell))
                ] += 1
    if not seen:
        return None
    return tuple(dict(row) for row in seen.most_common(1)[0][0])


def draw_shut(
    tilemap: dict[str, Any], doors: list[Cell], own: Picture | None
) -> list[Cell]:
    """Puts ``own`` on each room door drawn as a plain doorway; returns those doors."""
    moving = soc_floor.moving_tiles(tilemap)
    plain = [
        c for c in doors if not moving.intersection(soc_floor.drawn_at(tilemap, c))
    ]
    if plain and own is None:
        raise ValueError(f"no door tile of its own for the room doors {plain}")
    layers = soc_floor.named_layers(tilemap["layers"])
    for x, y in plain:
        for dy, row in zip(DOOR_ROWS, own or ()):
            for name, tile in row.items():
                if name in layers:
                    layers[name]["data"][(y + dy) * layers[name]["width"] + x] = tile
    return plain


def shut_first(tilemap: dict[str, Any], doors: list[Cell]) -> dict[int, bool]:
    """Door tile -> not backwards, for the ROM's doors: drawn shut, then open."""
    moving = door_tiles(tilemap)
    return {
        t: False
        for c in doors
        for t in moving.intersection(soc_floor.drawn_at(tilemap, c))
    }
