"""What Soul of Chaos' new weapons look like in battle: the picture a member swings and the
hit a blow shows.

FF1 PR's own weapon pictures are Dawn of Souls' pixel for pixel, each cut to what it shows and set in the
bottom left corner of its kind's canvas, so each new weapon gets the ROM's four pictures
(``legacy/ff1/weapon_sprites.py``) the same way, as a ``battle_equipment_asset`` of its own.

The hit is a particle effect of FF1 PR's: the one its own weapon with the same hit number in the ROM has;
for the numbers only new weapons have, FF1 PR's effect of that size and colour (``NEW_HITS``). One has the
size but not the colour: it gets an effect row of its own, and the plugin (Hits.cs) hands out a copy of FF1
PR's effect in the original's colours (``RECOLOURED``, hits.json).
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import soc_inputs
from PIL import Image
from soc_modwriter import MASTER_DIR, ModWriter, read_rows

TABLE = "battle_equipment_asset"
PICTURE_COLUMN, HIT_COLUMN = "battle_equipment_asset_id", "battle_effect_asset_id"
ASSET_BASE = (
    100  # battle_equipment_asset id = this + the GBA weapon id (the game's end at 73)
)
GROUP = "wp_ff1_n{:02d}_c00"
RES = "Assets/GameAssets/Serial/Res/Battle/BattleWeapon"
PICTURES = 4
SPRITEDATA = """Rect = [0,0,{w},{h}]
Pivot = [0.5,0.5]
PixelsPerUnit = 1
Border = [0,0,0,0]
WrapMode = Clamp
FilterMode = Point
"""
# the canvas FF1 PR draws a weapon's pictures on, by its asset's kind (wp_ff1_<kind>..); the game puts
# the middle of the canvas in the hand's place, so it must be the kind's own
CANVASES = {"sw": (54, 46), "kn": (32, 28)}
CANVAS = (52, 52)
# four new weapons have a drawing of their own: the base weapon held the same way (its pictures' corners
# in the ROM's object lists are the same, the Ultima Weapon's within two pixels)
HELD_AS = {
    "Ultima Weapon": "Excalibur",
    "Lightbringer": "Broadsword",
    "Viking Axe": "Battle Axe",
    "Sage's Staff": "Staff",
}
# hits only new weapons have -> battle_effect_asset, by the ROM's shape and colours (0x081BEC80)
NEW_HITS = {
    0x23: "101",  # Ultima Weapon: the Mythril Sword's own colours
    0x24: "110",  # Ragnarok: the Excalibur's shape in yellow
    0x25: "105",  # Lightbringer: the Defender's own colours
    0x26: "116",  # Rune Staff, Judgment Staff: the staves' shape in yellow
    0x27: "109",  # Dark Claymore: the Excalibur's shape in grey
    0x28: "107",  # Braveheart: the broadswords' shape in lemon yellow
    0x29: "106",  # Deathbringer: the broadswords' shape in grey
    0x2A: "100",  # Enhancer: the rapiers' shape in yellow
    0x2B: "300",  # Assassin Dagger: the Coral Sword's small one, in red (RECOLOURED)
    0x2C: "100",  # Orichalcum: small and yellow
}
# new battle_effect_asset row -> the row it copies, and the colours the copy's materials take. FF1 PR draws a
# slash as a grey picture between two colours: like its own ones, the edge has the first of the ROM's five
# colours for that hit (0x081BEC80: ff0800 ff5a00 ffac41 ffcd94 ffffff) and the middle the fourth; the
# grains around it the second.
EFFECT_TABLE = "battle_effect_asset"
FILE = "hits.json"
RECOLOURED: dict[str, tuple[str, dict[str, dict[str, tuple[int, int, int]]]]] = {
    "300": (
        "97",
        {
            "EF_FF1_HitSlashSPurple00": {
                "_GradientBlackColor": (0xFF, 0x08, 0x00),
                "_GradientWhiteColor": (0xFF, 0xCD, 0x94),
            },
            "EF_FF1_HitSlashSPurple01": {"_GradientWhiteColor": (0xFF, 0x5A, 0x00)},
        },
    ),
}
Pair = tuple[dict[str, Any], dict[str, str]]


def like(new: dict[str, Any], pairs: list[Pair]) -> dict[str, str]:
    """The base weapon's row whose picture the new one shares (its art in the ROM), or is held as."""
    for g, row in pairs:
        if g["battle_art"] == new["battle_art"]:
            return row
    for g, row in pairs:
        if g["name"] == HELD_AS.get(new["name"]):
            return row
    raise ValueError(f"{new['name']}: no base weapon is drawn or held like it")


def hit(new: dict[str, Any], pairs: list[Pair]) -> str:
    """The battle_effect_asset of the new weapon's hit."""
    for g, row in pairs:
        if g["battle_hit"] == new["battle_hit"]:
            return row[HIT_COLUMN]
    return NEW_HITS[new["battle_hit"]]


def on_canvas(picture: Image.Image, group: str) -> Image.Image:
    """The picture in the bottom left corner of the canvas of the base weapon's ``group``."""
    width, height = CANVASES.get(group.split("_")[2][:2], CANVAS)
    if picture.width > width or picture.height > height:
        raise ValueError(f"{picture.size} does not fit {group}'s {width}x{height}")
    canvas = Image.new("RGBA", (width, height))
    canvas.paste(picture, (0, height - picture.height))
    return canvas


class WeaponLooks:
    """Gives new weapon rows their picture and hit, and the mod the pictures."""

    def __init__(self, export: Path, gba_dir: Path, pairs: list[Pair]) -> None:
        self.gba_dir, self.pairs = gba_dir, pairs
        self.header, rows = read_rows(export / MASTER_DIR / f"{TABLE}.csv")
        self.assets = {r[0]: r for r in rows}
        self.added: list[list[str]] = []

    def give(self, mod: ModWriter, new: dict[str, Any], row: dict[str, str]) -> None:
        base = dict(
            zip(
                self.header,
                self.assets[like(new, self.pairs)[PICTURE_COLUMN]],
                strict=True,
            )
        )
        group, asset_id = GROUP.format(new["id"]), str(ASSET_BASE + new["id"])
        folder = f"{RES}/{group.upper()}"
        for n in range(PICTURES):
            source = self.gba_dir / "sprites" / "weapons" / f"{new['id']:02d}_{n}.png"
            if not source.is_file():
                raise soc_inputs.MissingInput(source, "the weapons' pictures")
            picture = on_canvas(Image.open(source).convert("RGBA"), base["asset_name"])
            data = io.BytesIO()
            picture.save(data, format="PNG")
            key = f"Default_{n:02d}"
            mod.put_bytes(group, f"{folder}/{key}", ".png", data.getvalue(), key)
            sprite = SPRITEDATA.format(w=picture.width, h=picture.height)
            mod.put(group, f"{folder}/{key}", ".spritedata", sprite, None)
        base.update(id=asset_id, asset_name=group)
        self.added.append([base[h] for h in self.header])
        row[PICTURE_COLUMN], row[HIT_COLUMN] = asset_id, hit(new, self.pairs)

    def write(self, mod: ModWriter, export: Path) -> None:
        if self.added:
            mod.add_table_rows(export, TABLE, self.added)
        _, rows = read_rows(export / MASTER_DIR / f"{EFFECT_TABLE}.csv")
        effects = {r[0]: r for r in rows}
        mod.add_table_rows(
            export,
            EFFECT_TABLE,
            [[new, *effects[base][1:]] for new, (base, _) in RECOLOURED.items()],
        )
        colours = {new: materials for new, (_, materials) in RECOLOURED.items()}
        mod.extra_files[FILE] = json.dumps(colours, indent=1)
