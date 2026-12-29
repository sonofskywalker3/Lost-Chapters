"""The four entrances on the world the bestiary's See Map shows.

See Map does not open the world map the party walks on. ``habitat_asset.csv`` names maps 800 to 802, which
are ``Map_00000_1`` to ``_3`` of the group ``map_00000``: three copies of the world in one group of their own,
drawn from a copy of the world's atlas (FF1 PR 1.2.1.0: the two atlases are the same picture). A door
the mod draws on the world has to be drawn on each of them too.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import soc_floor
import soc_recolour
import soc_tilesets
from soc_modwriter import ModWriter

GROUP, GROUP_DIR = "map_00000", "Map_00000"
MAPS = ("Map_00000_1", "Map_00000_2", "Map_00000_3")
TILEMAP = "tilemap"

Cell = tuple[int, int]


def _index(cell: Cell, width: int) -> int:
    return cell[1] * width + cell[0]


def with_doors(
    copy_of_world: dict[str, Any], world: dict[str, Any], doors: list[Cell]
) -> dict[str, Any]:
    """``copy_of_world`` with the built ``world``'s tiles at ``doors``, on every tile layer, its atlas and
    the animations of the tiles laid."""
    out = copy.deepcopy(copy_of_world)
    ours, theirs = (soc_floor.named_layers(m["layers"]) for m in (out, world))
    laid = set()
    for name, layer in ours.items():
        for i in (_index(cell, world["width"]) for cell in doors):
            layer["data"][i] = theirs[name]["data"][i]
            laid.add(layer["data"][i])
    tiles, from_tiles = out["tilesets"][0], world["tilesets"][0]
    tiles["image"], tiles["name"] = from_tiles["image"], from_tiles["name"]
    has = {t["id"] for t in tiles.setdefault("tiles", [])}
    tiles["tiles"] += [
        copy.deepcopy(t)
        for t in from_tiles.get("tiles", [])
        if t["id"] + from_tiles["firstgid"] in laid and t["id"] not in has
    ]
    return out


def add_doors(
    export: Path, mod: ModWriter, world: dict[str, Any], doors: list[Cell]
) -> None:
    """The built ``world``'s ``doors`` on the bestiary's three copies of it."""
    atlas = Path(world["tilesets"][0]["image"]).stem
    if atlas in soc_recolour.MADE:  # the mod's own copy, with a door's pasted picture
        picture = soc_recolour.MADE[atlas]
        soc_recolour.put_texture(export, mod, GROUP, GROUP_DIR, atlas, picture)
    base = soc_tilesets.res(export, GROUP)
    for name in MAPS:
        tilemap = json.loads(
            (base / name / f"{TILEMAP}.json").read_text(encoding="utf-8")
        )
        mod.put_json(
            GROUP,
            f"{soc_tilesets.MAP_RES}/{GROUP_DIR}/{name}/{TILEMAP}",
            with_doors(tilemap, world, doors),
            f"{name}/{TILEMAP}",
        )
