"""The effects FF1 PR draws as objects where Dawn of Souls has a picture in the tile: the flames of the Flying
Fortress's wall torches and the light through a chapel's windows. FF1 PR's own tile there is empty (a torch's
holder, a bare floor), so a floor drawn in those tiles needs the objects too.

Read off FF1 PR 1.2.1.0's own maps, laid over their GBA maps (2026-12-23): every torch of Map_30121_2 to _7 (GBA
0x21-0x26) has its flame, and only the chapel Map_20041_2 (GBA 0x69) has the light.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import soc_floor
import soc_tilesets

TILE_PX = 16
BOTTOM, UPPER = "BottomObject", "UpperObject"
TORCH_FLAME, WINDOW_LIGHT = 188, 151  # map object assets
FLYING_FORTRESS = 11  # GBA tileset
FLAMES_FROM = ("map_30121", "Map_30121_2")
# a flame's place from its torch's cell: one cell down (an object's y is its lower edge) and one pixel
FLAME_DROP = TILE_PX + 1


@dataclass(frozen=True)
class Torch:
    """A torch: its tiles from left to right (the flame stands in their middle), and the object layers FF1
    PR lights it on: both, or the rooms' alone."""

    tiles: tuple[int, ...]
    layers: tuple[str, ...]


TORCHES: dict[int, tuple[Torch, ...]] = {
    FLYING_FORTRESS: (
        Torch((0x37,), (BOTTOM, UPPER)),
        Torch((0xEB, 0xFF), (BOTTOM,)),
    )
}
# a map that is a copy of one of FF1's own (tile for tile): GBA map -> the group and map to copy: its
# window light, and its pictures (its wall tops stand before the light, and other chapels draw them behind)
TWINS: dict[int, tuple[str, str]] = {0x7E: ("map_20041", "Map_20041_2")}

# an object to copy, the layer it goes on, its x and y in pixels
Placed = tuple[dict[str, Any], str, int, int]


def asset_of(obj: dict[str, Any]) -> int | None:
    return next(
        (p["value"] for p in obj.get("properties", []) if p["name"] == "asset_id"), None
    )


def objects_of(entity: dict[str, Any], asset: int) -> list[tuple[str, dict[str, Any]]]:
    """The objects drawn with a map object asset, each with its layer's name."""
    return [
        (lay["name"], o)
        for lay in entity["layers"]
        for o in lay.get("objects", [])
        if asset_of(o) == asset
    ]


def with_objects(
    entity: dict[str, Any],
    entity_sets: dict[str, Any] | None,
    placed: Iterable[Placed],
) -> dict[str, Any]:
    """The entity asset with copies of the objects, numbered after every object the map has."""
    out = copy.deepcopy(entity)
    next_id = 1 + max(
        (
            o["id"]
            for asset in (entity, *(entity_sets or {}).values())
            for layer in asset.get("layers", [])
            for o in layer.get("objects", [])
        ),
        default=0,
    )
    layers = {lay["name"]: lay for lay in out["layers"]}
    for object_id, (template, layer, x, y) in enumerate(placed, next_id):
        o = copy.deepcopy(template)
        o.update(id=object_id, x=x, y=y)
        for p in o["properties"]:
            if p["name"] == "entity_id":
                p["value"] = object_id
        layers[layer]["objects"].append(o)
    return out


def torch_places(gba: dict[str, Any], tileset: int) -> list[tuple[str, int, int]]:
    """Each flame of a floor: its layer, and its x and y in pixels."""
    w, tiles = gba["width"], gba["tiles"]
    out = []
    for torch in TORCHES.get(tileset, ()):
        n = len(torch.tiles)
        for i in range(len(tiles)):
            x, y = i % w, i // w
            if x + n <= w and tuple(tiles[i : i + n]) == torch.tiles:
                left = x * TILE_PX + (n - 1) * TILE_PX // 2
                out += [
                    (layer, left, y * TILE_PX + FLAME_DROP) for layer in torch.layers
                ]
    return out


def _asset(export: Path, group: str, name: str, asset: str) -> dict[str, Any]:
    path = soc_tilesets.res(export, group) / name / f"{asset}.json"
    return json.loads(path.read_text(encoding="utf-8-sig"))


def with_effects(
    export: Path,
    gba_id: int,
    gba: dict[str, Any],
    tileset: int,
    entity: dict[str, Any],
    entity_sets: dict[str, Any] | None,
) -> dict[str, Any]:
    """The floor's entity asset with FF1 PR's own flames and window light where it has their tiles."""
    placed: list[Placed] = []
    if torches := torch_places(gba, tileset):
        _, flame = objects_of(
            _asset(export, *FLAMES_FROM, "entity_default"), TORCH_FLAME
        )[0]
        placed += [(flame, *place) for place in torches]
    if gba_id in TWINS:
        lights = objects_of(
            _asset(export, *TWINS[gba_id], "entity_default"), WINDOW_LIGHT
        )
        placed += [(o, layer, o["x"], o["y"]) for layer, o in lights]
    return with_objects(entity, entity_sets, placed) if placed else entity


def with_twins_pictures(
    export: Path, gba_id: int, tilemap: dict[str, Any]
) -> dict[str, Any]:
    """The floor's tilemap with every picture where FF1 PR's own copy of the map has it."""
    if gba_id not in TWINS:
        return tilemap
    out = copy.deepcopy(tilemap)
    twin = soc_floor.named_layers(_asset(export, *TWINS[gba_id], "tilemap")["layers"])
    for name, layer in soc_floor.named_layers(out["layers"]).items():
        if name in soc_floor.TILE_LAYERS:
            layer["data"] = list(twin[name]["data"])
    return out
