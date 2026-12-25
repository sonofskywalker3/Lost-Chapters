"""Dawn of Souls' sky behind 0xA9 (the Shimmering Walkways) and 0xC6 (Whisperwind's sunset island):
its cloud sea and its six drifting cloud sprites.

The original draws the sea as background layer BG1, opaque, fixed to the screen and scrolled left
0x21/256 px a frame (scripts/legacy/ff1/clouds.py). FF1 PR's own way to draw a sky picture behind a
floor is a far image layer (its Flying Fortress, Map_30111_1's ``FarBGLayer1``): the build gives
these two floors such a layer with the original's picture, from the player's ROM extract, at the
original's speed. FF1 PR's layer moves ``h_speed`` texture pixels a second (its UV offset grows by
h_speed x dt / texture width each frame, ``MapMultipleScroll.UpateAutoScroll``, read in the game's
code 2026-12-01) and follows the camera by ``*_manual_speed_scale``: 0 keeps it on the screen.

The tileset-0x21 floors (the Flying Fortress's own place: 0x7F, 0xA7, 0xAA, 0xAB, 0xAD, 0xBD-0xC0)
keep FF1 PR's Flying Fortress sky, as FF1 PR draws its own Flying Fortress (presentation PR has).
The sprites are drawn by the plugin (``Clouds.cs``) from ``clouds.json``, which this writes.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from soc_modwriter import ModWriter

log = logging.getLogger(__name__)

SKY_FLOORS = {
    0xA9: "blue",
    0xC6: "sunset",
}  # GBA map -> the cloud palette (clouds.PALETTES)
SPRITE_IDS = {
    "blue": "c2",
    "sunset": "c3",
}  # the cloud sprite of each palette (extract sprites/field)
PICTURES = 5  # c2_0..c2_4: the five cloud pictures
FAR_GROUP = "map_far_background"  # the game finds far images in this group, by name
FAR_RES = "Assets/GameAssets/Serial/Res/Map/Map_Far"
FAR_SPRITEDATA = (
    "Rect = [0,0,{w},{h}]\nPivot = [0.5,0.5]\nPixelsPerUnit = 1\nBorder = [0,0,0,0]\n"
    "WrapMode = Repeat\nFilterMode = Point\n"
)
LAYER_NAME = "FarBGLayer1"
SCREEN_FIXED = 0.0
# The layer's drawn size in game pixels; the picture (its centre slice, h_center_width x
# v_center_height) repeats across it. FF1 PR's Flying Fortress draws its 256-px sky with 1280
# (Map_30111_1 FarBGLayer1); a layer only as wide as the picture left black bands each side of
# FF1 PR's 320-px view, where the original's 256-px BG1 wraps round its screen.
FAR_COVER = 1280
CLOUDS_FILE = "clouds.json"


class SkyError(ValueError):
    """The extract has no sky (made before clouds.py): it must be made again."""


def far_name(palette: str) -> str:
    return f"soc_clouds_{palette}"


def _motion(gba_dir: Path) -> dict[str, Any]:
    path = gba_dir / "sky" / "clouds.json"
    if not path.is_file():
        raise SkyError(
            f"{path} is missing: make the extract again "
            '(uv run python scripts/legacy/ff1 extract "<Dawn of Souls (USA).gba>" <gba dir> --all)'
        )
    return json.loads(path.read_text(encoding="utf-8"))


def cloud_layer(
    mod: ModWriter, gba_dir: Path, gba_id: int, base: dict[str, Any]
) -> dict[str, Any]:
    """The floor's far layer: FF1 PR's Flying Fortress layer ``base`` with the original's cloud
    sea in the floor's palette, copied into the mod, at the original's speed, screen-fixed."""
    palette = SKY_FLOORS[gba_id]
    motion = _motion(gba_dir)
    picture = gba_dir / "sky" / f"clouds_{palette}.png"
    from PIL import Image

    with Image.open(picture) as img:
        w, h = img.size
    name = far_name(palette)
    asset = f"{FAR_RES}/{FAR_GROUP}/{name}"
    mod.put_bytes(FAR_GROUP, asset, ".png", picture.read_bytes(), name)
    mod.put(FAR_GROUP, asset, ".spritedata", FAR_SPRITEDATA.format(w=w, h=h), None)
    values: dict[str, Any] = {
        "auto_scroll": True,
        "h_speed": -float(motion["layer_px_per_second"]),  # leftward, as the original
        "v_speed": 0.0,
        "h_manual_speed_scale": SCREEN_FIXED,
        "v_manual_speed_scale": SCREEN_FIXED,
        "width": max(FAR_COVER, w),
        "height": max(FAR_COVER, h),
        "h_center_width": w,
        "v_center_height": h,
    }
    props = [
        {**p, "value": values[p["name"]]} if p.get("name") in values else p
        for p in base.get("properties", [])
    ]
    log.info(
        "map %02x: Dawn of Souls' cloud sea (%s) as the far layer", gba_id, palette
    )
    return {**base, "image": f"../Map_far/{FAR_GROUP}/{name}.png", "properties": props}


def write_clouds(mod: ModWriter, gba_dir: Path, pr_map_ids: dict[int, int]) -> None:
    """``clouds.json`` (PR map id -> its pictures; the six sprites' motion) and the cloud
    pictures, at the mod folder's top for the plugin. ``pr_map_ids``: GBA map -> FF1 PR map id."""
    motion = _motion(gba_dir)
    sprites = gba_dir / "sprites" / "field"
    maps = {}
    for gba_id, palette in SKY_FLOORS.items():
        if gba_id not in pr_map_ids:
            continue
        sid = SPRITE_IDS[palette]
        for k in range(PICTURES):
            mod.extra_files[f"clouds/{sid}_{k}.png"] = (
                sprites / f"{sid}_{k}.png"
            ).read_bytes()
        maps[str(pr_map_ids[gba_id])] = {
            "pictures": [f"clouds/{sid}_{k}.png" for k in range(PICTURES)],
        }
    data = {
        "maps": maps,
        "sprites": motion["sprites"],
        "wrap_below_x": motion["wrap_below_x"],
        "wrap_to_x": motion["wrap_to_x"],
        "random_height": motion["random_height"],
        "anchor_x": ANCHOR_X,
    }
    mod.extra_files[CLOUDS_FILE] = json.dumps(data, indent=1)
    log.info("clouds: %d maps", len(maps))


# A sprite's picture is drawn with its top-left at (x - 112, y) on the GBA screen (fitted on the
# emulator frames, tiles-offline-6/fit_sprites.py: every visible slot at -112/-111, 0).
ANCHOR_X = -112
