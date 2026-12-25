"""Option for players who own FF4 PR: 0xC1's desert town drawn partly in FF4's Kaipo.

FF4 shares no map with FF1, so Kaipo's tiles cannot be learned from a pair of maps as the FF1
places are (``soc_tilesets``). Instead each cell of Kaipo (``Map_20030``, read from the player's
own FF4 install) is drawn as the game draws it and compared, by look, with the GBA's tiles
(``soc_newtiles.distance``). Where a Kaipo cell matches a 0xC1 tile about as well as FF1's
Caravan or better, the floor uses it; its tiles are pasted into 0xC1's own copy of Caravan's
atlas (``soc_recolour.add_second_atlas``). Passability stays the GBA's. Without FF4 the floor
keeps FF1's Caravan sand.

A PR atlas as UnityPy reads it is upside down: tile ``k`` of a tilemap is at row ``k // columns``
of the image turned over (seen by drawing FF1's Caravan, 2026-11-29); the paste works in the
unturned image on both sides, as for 0xBC.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import soc_floor
import soc_inputs
import soc_newtiles
from PIL import Image

log = logging.getLogger("soc_kaipo")

KAIPO_TILESET = 57  # 0xC1 Whisperwind B22's GBA tileset
KAIPO_GROUP = soc_inputs.KAIPO_GROUP
KAIPO_MAP = "Map_20030"
WATER_LAYER = "BottomWater"  # Kaipo's oasis: a layer a floor stack does not carry
TILE_PX = soc_newtiles.TILE_PX
GID_MASK = ~soc_newtiles.GID_FLAGS & 0xFFFFFFFF
WALKABLE = 0  # a candidate's collision: Kaipo's own says nothing of passability


@dataclass
class Place:
    """Kaipo as the bundle holds it: its tilemap and its atlas (as UnityPy reads it)."""

    tilemap: dict[str, Any]
    atlas: Image.Image


def load(ff4: Path | None) -> Place | None:
    """Kaipo from the player's FF4 install, or None without it."""
    if ff4 is None:
        return None
    path = soc_inputs.bundle(ff4, KAIPO_GROUP, soc_inputs.FF4_BUNDLES)
    import UnityPy

    env = UnityPy.load(str(path))
    tilemap: dict[str, Any] | None = None
    textures: dict[str, Image.Image] = {}
    for name, obj in env.container.items():
        if name.endswith(f"/{KAIPO_MAP}/tilemap.json"):
            script = obj.read().m_Script
            tilemap = json.loads(
                script if isinstance(script, str) else script.decode("utf-8")
            )
        elif obj.type.name == "Texture2D":
            textures[Path(name).name] = obj.read().image
    if tilemap is None or (atlas := tilemap["tilesets"][0]["image"]) not in textures:
        raise soc_inputs.MissingInput(path, "no Kaipo in this bundle")
    return Place(tilemap, textures[atlas].convert("RGBA"))


def _layers(tilemap: dict[str, Any]) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}

    def collect(ls: list[dict[str, Any]]) -> None:
        for lay in ls:
            if isinstance(lay.get("data"), list):
                out[lay["name"]] = lay["data"]
            collect(lay.get("layers", []))

    collect(tilemap["layers"])
    return out


def tile_picture(view: np.ndarray, gid: int) -> np.ndarray | None:
    """A tile of the turned-over atlas (RGBA floats), or None for no tile."""
    k = (gid & GID_MASK) - 1
    if k < 0:
        return None
    cols = view.shape[1] // TILE_PX
    y, x = divmod(k, cols)
    return view[y * TILE_PX : (y + 1) * TILE_PX, x * TILE_PX : (x + 1) * TILE_PX]


def candidates(place: Place) -> soc_newtiles.Candidates:
    """Kaipo's dry cells, each distinct stack once: its picture as drawn (8x8, like the GBA
    tiles') and its four tile layers' gids."""
    layers = _layers(place.tilemap)
    view = (
        np.asarray(place.atlas.transpose(Image.FLIP_TOP_BOTTOM), dtype=np.float32)
        / 255.0
    )
    n = place.tilemap["width"] * place.tilemap["height"]
    water = layers.get(WATER_LAYER, [0] * n)
    stacks: list[soc_floor.Stack] = []
    images: list[np.ndarray] = []
    seen: set[soc_floor.Stack] = set()
    for i in range(n):
        stack = tuple(layers.get(name, [0] * n)[i] for name in soc_floor.TILE_LAYERS)
        if water[i] or not any(stack) or stack in seen:
            continue
        seen.add(stack)
        out = np.zeros((TILE_PX, TILE_PX, 3), dtype=np.float32)
        for gid in stack:
            pic = tile_picture(view, gid)
            if pic is not None:
                a = pic[..., 3:4]
                out = out * (1 - a) + pic[..., :3] * a
        s = soc_newtiles.SCALE
        images.append(
            out.reshape(TILE_PX // s, s, TILE_PX // s, s, 3).mean(axis=(1, 3))
        )
        stacks.append(stack)
    log.info("Kaipo: %d distinct dry cells", len(stacks))
    return soc_newtiles.Candidates(
        key=KAIPO_TILESET,
        kind=2,
        images=np.stack(images) if images else np.zeros((0, 8, 8, 3), dtype=np.float32),
        collisions=[WALKABLE] * len(stacks),
        stacks=stacks,
        learned=soc_floor.TileTable(stacks={}, schema=soc_floor.DEFAULT_SCHEMA),
    )
