"""Copies of a map group's tile atlas for one Soul of Chaos floor: read from the player's own game
bundle, written back under a name of its own, with other tiles pasted into its empty cells.

The copy is made on the player's machine from the atlas in their own game bundle (the Magicite
export's textures are placeholders of one colour), added to the group's textures, and only that
floor's tilemap points at it; every other map of the group keeps the original. Nothing from the
game ships. The colours Dawn of Souls gives a floor are ``soc_moods``.
"""

from __future__ import annotations

import io
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import soc_inputs
from PIL import Image
from soc_build import ModWriter

log = logging.getLogger("soc_recolour")

MAP_RES = "Assets/GameAssets/Serial/Res/Map"
SPRITEDATA = (
    "Rect = [0,0,{w},{h}]\nPivot = [0.5,0.5]\nPixelsPerUnit = 1\nBorder = [0,0,0,0]\n"
    "WrapMode = Clamp\nFilterMode = Point\n"
)


# atlases this build has made (a floor's own copy): a later paste into the same floor starts
# from the copy, which the game's bundle does not have
MADE: dict[str, Image.Image] = {}


def bundle_atlas(game: Path, group: str, texture: str) -> Image.Image:
    """The group's atlas texture from the game's own bundle (or a copy this build made)."""
    if texture in MADE:
        return MADE[texture].copy()
    import UnityPy

    path = soc_inputs.bundle(game, group)
    env = UnityPy.load(str(path))
    for name, obj in env.container.items():
        if obj.type.name == "Texture2D" and Path(name).stem == texture:
            return obj.read().image
    raise soc_inputs.MissingInput(path, f"no picture {texture} in this bundle")


def put_texture(
    export: Path,
    mod: ModWriter,
    group: str,
    group_dir: str,
    name: str,
    picture: Image.Image,
) -> None:
    """``picture`` as the group's texture ``name`` (its file and package entry). No sprite data
    beside it: with one, Magicite loads a PNG as a Sprite, and a map's atlas must be a Texture2D
    (FF4FalconDive's updater skips .spritedata for tilemap PNGs for the same reason)."""
    group_res = f"{MAP_RES}/{group_dir}"
    MADE[name] = picture.copy()
    buf = io.BytesIO()
    picture.save(buf, format="PNG")
    mod.put_bytes(group, f"{group_res}/{name}", ".png", buf.getvalue(), name)
    textures = mod.package(export, group, group_res).setdefault("texture", [])
    if not any(t.get("name") == name for t in textures):
        textures.append({"name": name, "asset": name})


TILE_PX = 16
GID_FLAGS = 0xE0000000


def add_second_atlas(
    export: Path,
    mod: ModWriter,
    game: Path | None,
    group: str,
    group_dir: str,
    tilemap: dict[str, Any],
    source_group: str,
    source_tileset: dict[str, Any],
    first_gid: int,
    gba_id: int = 0,
    other_atlas: Image.Image | None = None,
    tint: Callable[[Image.Image], Image.Image] | None = None,
    reuse: bool = False,
) -> bool:
    """The tiles the floor takes from another FF1 place (gids from ``first_gid`` on) pasted into
    empty cells of a copy of its own atlas that only this floor uses, and renumbered there. FF1
    PR cannot set up a map with two textures (seen 2026-11-28, 1.2.1.0: FilterManager
    .UseColorFilter finds no entry and the map change hangs), so the map keeps one tileset.
    ``reuse``: a floor drawn whole with other tiles may take the cells of its atlas's own pictures
    that nothing on it uses, when the empty ones are too few (the empty ones stay for later)."""
    if game is None:
        return False
    sets = tilemap.get("tilesets", [])
    own_name = Path(sets[0]["image"]).stem
    own = bundle_atlas(game, group, own_name)
    # other_atlas: the other place's atlas when it comes from another game (FF4's Kaipo)
    other = (
        other_atlas
        if other_atlas is not None
        else bundle_atlas(game, source_group, Path(source_tileset["image"]).stem)
    )
    # A PR atlas as UnityPy reads it is upside down to the tilemap: tile k is at row k // columns
    # of the image turned over (FF1's Caravan draws right only so, 2026-11-29). Cells are cut and
    # pasted in that turned-over image, which is turned back before it is saved.
    own = own.convert("RGBA").transpose(Image.FLIP_TOP_BOTTOM)
    other = other.convert("RGBA").transpose(Image.FLIP_TOP_BOTTOM)
    cols = own.width // TILE_PX
    other_cols = other.width // TILE_PX

    def cell(img: Image.Image, k: int, columns: int) -> tuple[int, int, int, int]:
        x, y = (k % columns) * TILE_PX, (k // columns) * TILE_PX
        return (x, y, x + TILE_PX, y + TILE_PX)

    empty = [
        k
        for k in range(cols * (own.height // TILE_PX))
        if own.crop(cell(own, k, cols)).getextrema()[3][1] == 0
    ]
    layers: list[dict[str, Any]] = []

    def collect(ls: list[dict[str, Any]]) -> None:
        for lay in ls:
            if isinstance(lay.get("data"), list):
                layers.append(lay)
            collect(lay.get("layers", []))

    collect(tilemap["layers"])
    # with the frames of the pasted tiles' animations (a chest's opened tile is on no layer)
    first_own = sets[0].get("firstgid", 1)
    animated = [t for t in sets[0].get("tiles", []) if "animation" in t]
    frames = {
        k + first_own
        for t in animated
        for k in (t["id"], *(f["tileid"] for f in t["animation"]))
        if k + first_own >= first_gid
    }
    used = sorted(
        {
            g & ~GID_FLAGS
            for lay in layers
            for g in lay["data"]
            if (g & ~GID_FLAGS) >= first_gid
        }
        | frames
    )
    # a see-through cell the map uses is not free: an animation may start on one (0xA9's walkways)
    taken = {0} | {
        k for t in animated for k in (t["id"], *(f["tileid"] for f in t["animation"]))
    }
    taken |= {(g & ~GID_FLAGS) - first_own for lay in layers for g in lay["data"]}
    empty = [k for k in empty if k not in taken]
    if reuse and len(used) > len(empty):
        kept = taken | set(empty)
        cells = range(cols * (own.height // TILE_PX))
        empty = [k for k in cells if k not in kept] + empty
    if len(used) > len(empty):
        log.info(
            "map %02x: %d tiles to paste, %d empty cells", gba_id, len(used), len(empty)
        )
        return False
    moved: dict[int, int] = {}
    for gid, slot in zip(used, empty):
        tile = other.crop(cell(other, gid - first_gid, other_cols))
        if tint is not None:
            tile = tint(
                tile
            )  # recoloured on the player's machine (soc_stairs.dos_tint)
        own.paste(tile, cell(own, slot, cols)[:2])
        moved[gid] = slot + sets[0].get("firstgid", 1)
    for lay in layers:
        lay["data"] = [
            (g & GID_FLAGS) | moved[g & ~GID_FLAGS] if (g & ~GID_FLAGS) in moved else g
            for g in lay["data"]
        ]
    for t in animated:
        t["id"] = moved.get(t["id"] + first_own, t["id"] + first_own) - first_own
        for f in t["animation"]:
            f["tileid"] = (
                moved.get(f["tileid"] + first_own, f["tileid"] + first_own) - first_own
            )
    suffix = f"_soc{gba_id:02x}"
    name = own_name if own_name.endswith(suffix) else f"{own_name}{suffix}"
    put_texture(
        export, mod, group, group_dir, name, own.transpose(Image.FLIP_TOP_BOTTOM)
    )
    sets[0]["image"] = f"{name}.png"
    sets[0]["name"] = name
    log.info(
        "map %02x: %d tiles of %s pasted into %s", gba_id, len(used), source_group, name
    )
    return True
