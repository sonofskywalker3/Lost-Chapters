"""Grey stone copies of the four fiends' field sprites, for the dungeon entrances' statues.

Dawn of Souls draws each Soul of Chaos entrance statue as its fiend's own sprite in grey (Lich,
Marilith, Kraken, Tiamat). FF1 PR has the fiends' field sprites (mapobject 98-101) but no grey
copy, so the build makes one on the player's machine from their own export: each frame cut from
the fiend's atlas, turned to stone grey, saved as a new field sprite (a group of its own, as the
mod's monster images are), with a new mapobject row. Nothing from the game ships: the copies are
made where the game is. A copy has one animation of its own, ``FLICKER``, for the scene its fiend's fall
plays (``soc_fiends``).
"""

from __future__ import annotations

import io
import json
import logging
import re
from pathlib import Path
from typing import Any

import soc_ids
import soc_inputs
from PIL import Image
from soc_build import MASTER_DIR, ModWriter, add_rows, read_rows

log = logging.getLogger("soc_statues")

CHARA_RES = "Assets/GameAssets/Serial/Res/Chara/Map"
# the fiends' field sprites by dungeon (Lich, Marilith, Kraken, Tiamat): mapobject.csv rows
FIEND_OBJECTS = (98, 99, 101, 100)
STATUE_OFFSET = 100  # mo_ff1_n046_c00 -> mo_ff1_n146_c00
SHADOW_ON = "1"
# Dawn of Souls' state 4 of these sprites: the picture for one frame, nothing for the next, on and on.
# FF1 PR's play_speed is the seconds of the whole round, its frames may be see-through (its bat's FadeOut)
FLICKER = "SocFlicker"
FLICKER_SECONDS = 2 / 60
LOOP_ALWAYS = 1  # FF1 PR's AnimationPlayMode.Loop
# stone: the frame's luminance on a grey ramp from DARK to LIGHT (RGB)
STONE_DARK, STONE_LIGHT = (56, 56, 60), (208, 208, 212)
RECT = re.compile(r"Rect = \[(\d+),(\d+),(\d+),(\d+)\]")
SPRITEDATA = (
    "Rect = [0,0,{w},{h}]\nPivot = {pivot}\nPixelsPerUnit = 1\nBorder = [0,0,0,0]\n"
    "WrapMode = Clamp\nFilterMode = Point\n"
)
PIVOT = re.compile(r"Pivot = (\[[^\]]*\])")


def stone(img: Image.Image) -> Image.Image:
    """The picture in stone grey: each pixel's luminance on the stone ramp, alpha kept."""
    rgba = img.convert("RGBA")
    out = Image.new("RGBA", rgba.size)
    px, dst = rgba.load(), out.load()
    for y in range(rgba.height):
        for x in range(rgba.width):
            r, g, b, a = px[x, y]
            lum = (299 * r + 587 * g + 114 * b) / 255_000
            dst[x, y] = (
                *(round(d + (lt - d) * lum) for d, lt in zip(STONE_DARK, STONE_LIGHT)),
                a,
            )
    return out


def frame(texture: Image.Image, rect: tuple[int, int, int, int]) -> Image.Image:
    """A sprite's rectangle cut from its atlas texture (Unity's rect counts y from the bottom)."""
    x, y, w, h = rect
    top = texture.height - y - h
    return texture.crop((x, top, x + w, top + h))


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def statue_name(asset: str) -> str:
    """mo_ff1_n046_c00 -> mo_ff1_n146_c00."""
    head, number, tail = asset[:8], int(asset[8:11]), asset[11:]
    return f"{head}{number + STATUE_OFFSET:03d}{tail}"


def bundle_frames(game: Path, asset: str) -> dict[str, Image.Image]:
    """A field sprite's frames by name (default_00...), read from the game's own bundle (the
    Magicite export's textures are placeholders of one colour)."""
    import UnityPy

    path = soc_inputs.bundle(game, asset)
    env = UnityPy.load(str(path))
    out: dict[str, Image.Image] = {}
    for name, obj in env.container.items():
        if obj.type.name == "Sprite":
            out[Path(name).stem.lower()] = obj.read().image
    if not out:
        raise soc_inputs.MissingInput(path, "no pictures in this bundle")
    return out


def sprite_places(src: Path, frames: dict[str, Image.Image]) -> list[Path]:
    """The export's ``.spritedata`` file of each of the sprite's ``frames``; without one its picture
    would be left out of the mod."""
    found = [
        p for p in soc_inputs.need_some(src, "*.spritedata") if p.stem.lower() in frames
    ]
    lacking = sorted(frames.keys() - {p.stem.lower() for p in found})
    if lacking:
        raise soc_inputs.MissingInput(src / f"{lacking[0]}.spritedata")
    return found


def flicker(anim: dict[str, Any]) -> dict[str, Any]:
    """The sprite's animation that shows its first picture every other frame."""
    shown = anim["animation"][0]["frames"][0]
    return {
        "name": FLICKER,
        "frames": [shown, {**shown, "alpha": 0.0}],
        "play_speed": FLICKER_SECONDS,
        "play_mode": LOOP_ALWAYS,
        "is_reverse": False,
    }


def add(export: Path, mod: ModWriter, game: Path) -> list[int]:
    """The four grey statues; returns their mapobject ids by dungeon."""
    header, rows = read_rows(export / MASTER_DIR / "mapobject.csv")
    by_id = {r[0]: r for r in rows}
    next_id = soc_ids.first("mapobject", "statue")
    new_rows: list[list[str]] = []
    ids: list[int] = []
    for obj in FIEND_OBJECTS:
        asset = by_id[str(obj)][header.index("asset_name")]
        src = export / asset / CHARA_RES / asset.upper()
        name = statue_name(asset)
        up = name.upper()
        folder = f"{CHARA_RES}/{up}"
        anim: dict[str, Any] = json.loads((src / "anim_info.json").read_text("utf-8"))
        anim["animation"].append(flicker(anim))
        mod.put_json(name, f"{folder}/anim_info", anim, "anim_info")
        atlas_lines = []
        frames = bundle_frames(game, asset)
        for data in sprite_places(src, frames):
            text = data.read_text("utf-8")
            picture = stone(frames[data.stem.lower()])
            pivot = PIVOT.search(text)
            sprite = f"{folder}/{data.stem}"
            mod.put_bytes(name, sprite, ".png", _png(picture), data.stem)
            mod.put(
                name,
                sprite,
                ".spritedata",
                SPRITEDATA.format(
                    w=picture.width,
                    h=picture.height,
                    pivot=pivot.group(1) if pivot else "[0.5,0]",
                ),
                None,
            )
            atlas_lines.append(
                f"{data.stem};{folder.replace('/', chr(92))}/{data.stem}"
            )
        mod.put(name, f"{folder}/{up}", ".atlas", "\n".join(atlas_lines) + "\n", up)
        row = list(by_id[str(obj)])
        row[0] = str(next_id)
        row[header.index("asset_name")] = name
        new_rows.append(row)
        ids.append(next_id)
        next_id += 1
    add_rows(mod, export, "mapobject", new_rows)
    log.info("statues: grey copies of the fiends as mapobject %s", ids)
    return ids


# Option for players who own FF4 PR: Dawn of Souls' blue boss spirit as FF4's blue
# flame (mo_ff4_b026_c00, also in FF5), copied from the player's FF4 install; FF1's blue orb
# otherwise. Its mapobject row is the orb's with the new asset.
FLAME_ASSET = soc_inputs.FLAME_GROUP
FLAME_NAME = "mo_ff1_b203_c00"  # a name of its own in FF1's pattern
ORB_OBJECT = 113
FIELD_PIVOT = "[0.5,0]"  # FF1's field objects stand on their cell's bottom edge


def add_flame(export: Path, mod: ModWriter, ff4: Path | None) -> int | None:
    """FF4's blue flame as a new FF1 field sprite; its mapobject id, or None without FF4."""
    if ff4 is None:
        return None
    import UnityPy

    path = soc_inputs.bundle(ff4, FLAME_ASSET, soc_inputs.FF4_BUNDLES)
    env = UnityPy.load(str(path))
    up = FLAME_NAME.upper()
    folder = f"{CHARA_RES}/{up}"
    frames: list[str] = []
    for name, obj in sorted(env.container.items()):
        stem = Path(name).stem
        if obj.type.name == "Sprite":
            picture = obj.read().image
            sprite = f"{folder}/{stem}"
            mod.put_bytes(FLAME_NAME, sprite, ".png", _png(picture), stem)
            mod.put(
                FLAME_NAME,
                sprite,
                ".spritedata",
                SPRITEDATA.format(w=picture.width, h=picture.height, pivot=FIELD_PIVOT),
                None,
            )
            frames.append(stem)
        elif obj.type.name == "TextAsset" and stem == "anim_info":
            data = obj.read()
            text = (
                data.m_Script
                if isinstance(data.m_Script, str)
                else data.m_Script.decode("utf-8")
            )
            mod.put(FLAME_NAME, f"{folder}/anim_info", ".json", text, "anim_info")
    if not frames or "anim_info" not in mod.keys[FLAME_NAME]:
        raise soc_inputs.MissingInput(path, "no pictures or animation in this bundle")
    sep = chr(92)
    atlas = "".join(f"{f};{folder.replace('/', sep)}/{f}\n" for f in frames)
    mod.put(FLAME_NAME, f"{folder}/{up}", ".atlas", atlas, up)
    header, rows = read_rows(export / MASTER_DIR / "mapobject.csv")
    orb = next(r for r in rows if r[0] == str(ORB_OBJECT))
    new_id = soc_ids.first("mapobject", "flame")
    row = list(orb)
    row[0] = str(new_id)
    row[header.index("asset_name")] = FLAME_NAME
    add_rows(mod, export, "mapobject", [row])
    log.info("bosses: FF4's blue flame as mapobject %d", new_id)
    return new_id


# An invisible field sprite (authored: one see-through 16x16 frame) for blockers an event removes
# while the party is there. FF1 PR's events cannot hide its locked-door objects live (a puppet
# Hide on one never finishes and the event hangs: seen 2026-11-28 on Seahold 0x96's doors), but
# they hide NPCs; so such a blocker is an NPC that draws nothing.
CLEAR_NAME = "mo_ff1_n199_c00"
CLEAR_PX = 16


def add_clear(export: Path, mod: ModWriter) -> int:
    """The invisible field sprite's mapobject id."""
    up = CLEAR_NAME.upper()
    folder = f"{CHARA_RES}/{up}"
    frame = {
        "sprite_name": "Default_00",
        "offsetx": 0.0,
        "offsety": 0.0,
        "alpha": 1.0,
        "rgb": {"r": 1.0, "g": 1.0, "b": 1.0, "a": 1.0},
        "flip": False,
    }
    anim = {
        "animation": [
            {
                "name": "Default",
                "frames": [frame],
                "play_speed": 1.0,
                "play_mode": 1,
                "is_reverse": False,
            }
        ],
        "shader_type": 0,
    }
    mod.put_json(CLEAR_NAME, f"{folder}/anim_info", anim, "anim_info")
    picture = Image.new("RGBA", (CLEAR_PX, CLEAR_PX), (0, 0, 0, 0))
    sprite = f"{folder}/Default_00"
    mod.put_bytes(CLEAR_NAME, sprite, ".png", _png(picture), "Default_00")
    mod.put(
        CLEAR_NAME,
        sprite,
        ".spritedata",
        SPRITEDATA.format(w=CLEAR_PX, h=CLEAR_PX, pivot=FIELD_PIVOT),
        None,
    )
    sep = chr(92)
    mod.put(
        CLEAR_NAME,
        f"{folder}/{up}",
        ".atlas",
        f"Default_00;{folder.replace('/', sep)}/Default_00\n",
        up,
    )
    header, rows = read_rows(export / MASTER_DIR / "mapobject.csv")
    new_id = soc_ids.first("mapobject", "clear")
    row = list(next(r for r in rows if r[0] == str(ORB_OBJECT)))
    row[0] = str(new_id)
    row[header.index("asset_name")] = CLEAR_NAME
    add_rows(mod, export, "mapobject", [row])
    return new_id
