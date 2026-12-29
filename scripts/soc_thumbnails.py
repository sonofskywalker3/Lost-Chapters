"""The bestiary's small square picture of a monster, made from the monster's own picture.

The bestiary's See Map view lists a dungeon's monsters with a small picture each. The game asks for the
asset ``Thumbnail`` of the group ``mt_...``, named after the monster's row in ``monster_asset``: its
``group_name`` with ``mn_`` read as ``mt_``, then ``_`` and its ``asset_name``
(``LibraryResourceLoader.CreateThumbnailGroupName``, FF1 PR 1.2.1.0). It opens the list only when every
picture has loaded and gives up on none, so a monster without one keeps the list from ever opening.

How the game's own 124 follow from their monster pictures (all measured, FF1 PR 1.2.1.0): the picture cut
to what it shows, three times as large, no pixel mixed, on a clear 226 x 226 square; no shadow, frame or
background. 119 stand in the middle, an odd pixel left over going to the left and top. The four fiends and
Chaos are larger than the square, and each shows a part someone chose, always with the face in it.

Dawn of Souls draws the shadow into the monster, so these are made from the extract's pictures without it
(``sprites/bodies``; ``legacy/ff1/sprites.py`` says how the ROM tells the two apart).
"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image
from soc_modwriter import ModWriter

RES = "Assets/GameAssets/Serial/Res/UI/Common/Library/Thumbnail"
KEY = "Thumbnail"
SIZE, SCALE = 226, 3
SPRITEDATA = (
    f"Rect = [0,0,{SIZE},{SIZE}]\nPivot = [0.5,0.5]\nPixelsPerUnit = 100\n"
    "Border = [0,0,0,0]\nWrapMode = Clamp\nFilterMode = Bilinear\n"
)

# The monsters larger than the square -> where the square starts on the enlarged picture (x, y), chosen
# by eye to show the face as the game's own five do; None: in the middle. Two more are larger, and
# the middle is right for them: 130 loses the tips of its wings, 141 two pixels above and below.
FRAMES: dict[int, tuple[int | None, int | None]] = {
    128: (None, 77),  # hangs head down: the head and hands
    131: (86, None),  # both heads
    134: (14, None),  # the head, at the right
    136: (None, 0),  # the head and cloak
    139: (29, 24),  # the head and breast
    140: (None, 75),  # the open mouth
    143: (101, 60),  # the front of the engine
    144: (37, None),  # the face and hands
}


def group_name(monster_group: str, asset: str) -> str:
    """The group the game asks for, from the monster's row in ``monster_asset``."""
    return f"{monster_group}_{asset}".replace("mn_", "mt_")


def picture(
    monster: Image.Image, frame: tuple[int | None, int | None] = (None, None)
) -> Image.Image:
    """The thumbnail of a monster's picture; ``frame`` as in ``FRAMES``."""
    shown = monster.convert("RGBA")
    shown = shown.crop(shown.getchannel("A").getbbox())
    big = shown.resize(
        (shown.width * SCALE, shown.height * SCALE), Image.Resampling.NEAREST
    )
    left, top = (
        (side - SIZE) // 2 if start is None else start
        for start, side in zip(frame, big.size, strict=True)
    )
    return big.crop((left, top, left + SIZE, top + SIZE))


def add(mod: ModWriter, sprite: Path, group: str, asset: str, gba_id: int) -> None:
    """The thumbnail of the monster whose ``monster_asset`` row names ``group`` and ``asset``."""
    name = group_name(group, asset)
    path = f"{RES}/{name.upper()}/{KEY}"
    png = io.BytesIO()
    frame = FRAMES.get(gba_id, (None, None))
    picture(Image.open(sprite), frame).save(png, format="PNG")
    mod.put_bytes(name, path, ".png", png.getvalue(), KEY)
    mod.put(name, path, ".spritedata", SPRITEDATA, None)
