"""Soul of Chaos NPCs FF1 PR has no sprite for, by one rule: a character FF1 PR lacks
altogether is Dawn of Souls' own sprite from the player's ROM; a character FF1 PR has, which Dawn of
Souls shows in colours that mean something (undead, stone, Dark Bahamut, the trickster, Seahold's
mermaids, whom the hints name by colour), is FF1 PR's drawing recoloured. Colour-only variants keep FF1 PR's own look (not made here).

Two ways, both on the player's machine (nothing from either game ships):

- **Palette swaps.** Most of them are, on Dawn of Souls, the same drawing as a base-game character in
  other colours (the undead and stone townsfolk are the townsfolk, Dark Bahamut is Bahamut, the
  trickster the faerie). FF1 PR has that base character redrawn,
  so its drawing is recoloured the way Dawn of Souls recolours its own: each pixel takes the colour
  of the Dawn of Souls palette entry drawn at the same pixels (colour_indices), swapped for the
  variant's entry at the same index at the pixel's own brightness (FF1 PR's shading survives).
- **Dawn of Souls' art.** Characters with no FF1 PR drawing at all (the children, the beaver, the
  wizards, the palm, the wandering spirit, the crawling creature) are Dawn of Souls' own frames,
  read from the player's ROM by ``legacy/ff1/field_sprites.py`` (16x16 cells, the same size as FF1
  PR's).

Each becomes a field sprite group of its own (``mo_ff1_n2NN_c00``) with a mapobject row copied from
its stand-in's, and ``soc_npcs.pr_sprite`` answers it for the GBA sprite id.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import soc_inputs
from PIL import Image
from soc_build import MASTER_DIR, ModWriter, add_rows, read_rows
from soc_statues import (
    CHARA_RES,
    FIELD_PIVOT,
    ORB_OBJECT,
    SPRITEDATA,
    _png,
    bundle_frames,
    sprite_places,
)

log = logging.getLogger("soc_fieldsprites")

# variant GBA sprite id -> the base-game GBA sprite with the same drawing (read in the ROM: same
# arrangement and graphics, another palette) whose FF1 PR sprite is recoloured
RECOLOURED = {
    0x23: 0x22,  # undead king <- king
    0x3F: 0x3E,  # undead queen <- queen
    0x65: 0x64,  # Dark Bahamut <- Bahamut
    0x87: 0x01, 0x8C: 0x01,  # undead / stone woman <- woman
    0x88: 0x0D, 0x8E: 0x0D,  # undead / stone soldier <- soldier
    0x89: 0x14,  # undead mohawk <- mohawk
    0x8A: 0x17, 0x8D: 0x17,  # undead / stone man <- man
    0x8B: 0x18,  # undead old man <- old man
    0x2A: 0x29,  # trickster <- faerie
}  # fmt: skip
# only where the colour means something (undead, stone, the undead king and queen,
# Dark Bahamut, the trickster); the colour-only variants (scholars 0x0F-0x13, the second robot 0x2C,
# dancers 0x05-0x09) keep FF1 PR's own look
# Seahold's mermaids (map 0x96): its hints send the party to the "pink" and the "blue" one. FF1
# PR's own mermaid is pink where Dawn of Souls' 0x1A is magenta, beside the red-tailed 0x1E the hints
# call pink, so 0x1A takes its own Dawn of Souls colours too. Made after every other sprite, whose
# mapobject ids stay as they were.
MERMAID = 0x1A
MERMAIDS = {0x1A: MERMAID, 0x1C: MERMAID, 0x1D: MERMAID, 0x1E: MERMAID}
# base -> the only palette entries its recolours change (the mermaids' tails and tops: Dawn of Souls
# changes no other); a base not here changes whole (the undead, stone, Dark Bahamut and trickster swaps
# change nearly every entry)
SWAPPED_ENTRIES: dict[int, frozenset[int]] = {MERMAID: frozenset(range(10, 14))}
SAME_COLOUR = (
    4  # an FF1 PR colour this near a kept entry (0-255 a channel) is that entry
)
# base-game GBA sprite -> FF1 PR mapobject drawing the same character
PR_BASE = {
    0x22: 11, 0x3E: 13, 0x64: 96, 0x01: 24, 0x0D: 18, 0x14: 36, 0x17: 21, 0x18: 28,
    0x29: 64, MERMAID: 69,
}  # fmt: skip
# characters with no FF1 PR drawing: Dawn of Souls' frames
DOS_ART = (
    0x7F, 0x80, 0x81, 0x82, 0x83,  # children
    0x86,  # beaver
    0x8F, 0x90, 0x91, 0x92, 0x93, 0x94,  # wizards
    0x7E,  # palm
    0x7D,  # wandering spirit
    0x85,  # the crawling creature (Dawn of Souls' 0x85, not a robot)
    0xB4,  # the "!" balloon events put over their NPC (soc_event_kinds)
    0x58,  # the Star Ruby the giant eats (event 0x2362; soc_event_kinds.DRIFT_SPRITES)
)  # fmt: skip
FIRST_NUMBER = (
    200  # mo_ff1_n200_c00 on (FF1 PR's own end at n114; the statues use 146-150, 199)
)
GROUP = "mo_ff1_n{:03d}_c00"
# a person's pictures by FF1 PR's frame names: down, up, left (the right is the left's mirror)
PERSON_FRAMES = (
    "Default_00",
    "Default_01",
    "WalkB_00",
    "WalkB_01",
    "WalkL_00",
    "WalkL_01",
)
PERSON_STATES = (
    0,
    1,
    3,
)  # Dawn of Souls' states behind them: down, up, left (2 is right)
PERSON_MIN_FRAMES = 6
PLAY_SPEED, LOOP = 0.4, 3  # FF1 PR's NPC animations (mo_ff1_n024_c00)
# FF1 PR's AnimationPlayMode 1 Loop plays standing too (3 LinkToMovement only while moving), its
# play_speed the whole cycle in seconds. Dawn of Souls' looping objects' state 0 cycle in game frames
# (state table at arrangement +0xA, (frame, frames shown) pairs): ruby 0x58 4 x 12, spirit 0x7D 5 x 6
LOOP_ALWAYS, GBA_FPS, OBJECT_CYCLES = 1, 60, {0x58: 48, 0x7D: 30}  # C97
LUMA = (0.299, 0.587, 0.114)
VOTE_LUMA = 60  # how far apart in brightness a vote's two colours may be (0-255)


Rgb = tuple[int, int, int]


def _luma(rgb: Any) -> float:
    return sum(w * c for w, c in zip(LUMA, rgb))


def colour_indices(
    pairs: list[tuple[Image.Image, Image.Image]], base: list[list[int]]
) -> dict[Rgb, int]:
    """Which Dawn of Souls palette entry each FF1 PR colour stands for: the entry Dawn of Souls
    draws most often at the same pixels, over pairs of matching frames (FF1 PR's, Dawn of Souls'),
    both standing on the bottom-centre of their image."""
    exact = {tuple(c): i for i, c in enumerate(base) if i}
    votes: dict[Rgb, dict[int, int]] = {}
    for pr, dos in pairs:
        pr, dos = pr.convert("RGBA"), dos.convert("RGBA")
        dx = (dos.width - pr.width) // 2
        dy = dos.height - pr.height
        for y in range(pr.height):
            for x in range(pr.width):
                r, g, b, a = pr.getpixel((x, y))
                gx, gy = x + dx, y + dy
                if a == 0 or not (0 <= gx < dos.width and 0 <= gy < dos.height):
                    continue
                dr, dg, db, da = dos.getpixel((gx, gy))
                i = exact.get((dr, dg, db))
                # a vote counts only between colours of like brightness: the two drawings'
                # outlines do not fall on the same pixels, and a coloured FF1 PR shade must not
                # be taken for Dawn of Souls' black outline
                if (
                    da
                    and i is not None
                    and abs(_luma((r, g, b)) - _luma(base[i])) <= VOTE_LUMA
                ):
                    v = votes.setdefault((r, g, b), {})
                    v[i] = v.get(i, 0) + 1
    return {c: max(v, key=v.get) for c, v in votes.items()}


def swap_colours(
    img: Image.Image,
    base: list[list[int]],
    variant: list[list[int]],
    indices: dict[Rgb, int] | None = None,
    swapped: frozenset[int] | None = None,
) -> Image.Image:
    """``img`` (FF1 PR's drawing of the base character) recoloured from Dawn of Souls palette
    ``base`` to ``variant`` (same index): each opaque pixel takes the variant's entry for the base
    entry it stands for (``indices``, else the closest base colour), shifted by the pixel's own
    brightness against that base entry (FF1 PR's shading kept). ``swapped``: the only entries that
    change; a pixel standing for another, or drawn in another's very colour (the mermaid's blue fin
    under Dawn of Souls' tail), keeps FF1 PR's."""
    entries = list(range(1, min(len(base), len(variant))))
    known = indices or {}
    kept = [] if swapped is None else [base[k] for k in entries if k not in swapped]
    rgba = img.convert("RGBA")
    out = rgba.copy()
    src, dst = rgba.load(), out.load()
    for y in range(rgba.height):
        for x in range(rgba.width):
            r, g, b, a = src[x, y]
            if a == 0:
                continue
            if any(
                max(abs(c - k) for c, k in zip((r, g, b), entry)) <= SAME_COLOUR
                for entry in kept
            ):
                continue
            i = known.get((r, g, b))
            if i is None or i >= len(variant):
                i = min(
                    entries,
                    key=lambda k: sum(
                        w * (c - bc) ** 2 for w, c, bc in zip(LUMA, (r, g, b), base[k])
                    ),
                )
            if swapped is not None and i not in swapped:
                continue
            shade = _luma((r, g, b)) - _luma(base[i])
            dst[x, y] = (
                *(max(0, min(255, round(vc + shade))) for vc in variant[i]),
                a,
            )
    return out


def _frame_entry(name: str, offsety: float = 0.0) -> dict[str, Any]:
    return {
        "sprite_name": name,
        "offsetx": 0.0,
        "offsety": offsety,
        "alpha": 1.0,
        "rgb": {"r": 1.0, "g": 1.0, "b": 1.0, "a": 1.0},
        "flip": False,
    }


def dos_anim(frames: int, cycle: int | None = None) -> tuple[dict[str, Any], list[str]]:
    """anim_info for Dawn of Souls frames, and the frame names in order: a person (6 or more
    frames) walks as FF1 PR's NPCs do, only while moving; an object loops all its frames, standing
    too, once every ``cycle`` game frames (OBJECT_CYCLES)."""
    if frames >= PERSON_MIN_FRAMES:
        names = list(PERSON_FRAMES)

        def two(prefix: str) -> list[dict[str, Any]]:
            return [_frame_entry(f"{prefix}_01"), _frame_entry(f"{prefix}_00")]

        animations = [
            ("Default", two("Default")),
            ("WalkL", two("WalkL")),
            ("WalkR", two("WalkL")),  # drawn mirrored: is_reverse below
            ("WalkB", two("WalkB")),
        ]
    else:
        names = [f"Default_{n:02d}" for n in range(frames)]
        animations = [("Default", [_frame_entry(n) for n in names])]
    looping = frames < PERSON_MIN_FRAMES and cycle is not None
    anim = {
        "animation": [
            {
                "name": name,
                "frames": fr,
                "play_speed": cycle / GBA_FPS if looping else PLAY_SPEED,
                "play_mode": LOOP_ALWAYS if looping else LOOP,
                "is_reverse": name == "WalkR",  # as all of FF1 PR's own walkers
            }
            for name, fr in animations
        ],
        "shader_type": 0,
    }
    return anim, names


def looping_objects(
    layers: Iterable[dict[str, Any]], sprites: dict[int, int]
) -> list[int]:
    """The ids of a map's objects that show one of OBJECT_CYCLES' sprites (``sprites``: Dawn of Souls'
    sprite -> the mapobject made for it): FF1 PR stops them on their last picture, the plugin keeps
    them going (Loops.cs)."""
    assets = {sprites[s] for s in OBJECT_CYCLES if s in sprites}
    found = []
    for layer in layers:
        for o in layer.get("objects", []):
            props = {p["name"]: p["value"] for p in o.get("properties", [])}
            if props.get("asset_id") in assets:
                found.append(props["entity_id"])
    return sorted(found)


def frame_pictures(entry: dict[str, Any], names: list[str]) -> dict[str, int]:
    """Which of a Dawn of Souls sprite's frames each FF1 PR frame name shows: a person's by the
    sprite's own facing states (most people's frames go down, up, right, left; Toy Town's children
    and the beaver's up, right, down, left), an object's in their own order."""
    if names != list(PERSON_FRAMES):
        return {n: k for k, n in enumerate(names)}
    shown = [k for state in PERSON_STATES for k in entry["states"][state][:2]]
    return dict(zip(names, shown, strict=True))


POSE_ANIMS = ("Default", "WalkB", "WalkL", "WalkR")


def is_pose_sprite(entry: dict[str, Any]) -> bool:
    """A sprite whose states show one picture each, not facings (the scrap robot 0x85: nine wreck
    poses): FF1 PR shows it as one still picture a group (``pose_anim``)."""
    import soc_poses

    states = entry.get("states")
    return (
        bool(states)
        and not soc_poses.has_facings(states)
        and all(len(st) == 1 for st in states)
    )


def pose_anim(name: str) -> dict[str, Any]:
    """anim_info of one still picture, whichever way the NPC faces."""
    return {
        "animation": [
            {
                "name": anim,
                "frames": [_frame_entry(name)],
                "play_speed": PLAY_SPEED,
                "play_mode": LOOP,
                "is_reverse": False,
            }
            for anim in POSE_ANIMS
        ],
        "shader_type": 0,
    }


def _write_group(
    mod: ModWriter,
    name: str,
    anim: dict[str, Any],
    pictures: dict[str, Image.Image],
    pivot: str,
) -> None:
    up = name.upper()
    folder = f"{CHARA_RES}/{up}"
    mod.put_json(name, f"{folder}/anim_info", anim, "anim_info")
    lines = []
    for frame_name, picture in pictures.items():
        sprite = f"{folder}/{frame_name}"
        mod.put_bytes(name, sprite, ".png", _png(picture), frame_name)
        mod.put(
            name,
            sprite,
            ".spritedata",
            SPRITEDATA.format(w=picture.width, h=picture.height, pivot=pivot),
            None,
        )
        lines.append(f"{frame_name};{folder.replace('/', chr(92))}/{frame_name}")
    mod.put(name, f"{folder}/{up}", ".atlas", "\n".join(lines) + "\n", up)


# (GBA sprite, frame) -> the mapobject showing that one picture still (``is_pose_sprite``)
POSES: dict[tuple[int, int], int] = {}


def add(
    export: Path,
    mod: ModWriter,
    gba_dir: Path,
    game: Path,
    stand_ins: dict[int, int],
) -> dict[int, int]:
    """The field sprites; returns GBA sprite id -> new mapobject id."""
    folder = gba_dir / "sprites" / "field"
    index_file = folder / "index.json"
    POSES.clear()
    index = {e["id"]: e for e in json.loads(index_file.read_text("utf-8"))}
    swaps = RECOLOURED | MERMAIDS
    if lacking := sorted({*swaps, *swaps.values(), *DOS_ART} - index.keys()):
        raise soc_inputs.MissingInput(
            index_file, f"it has no field sprites {', '.join(map(hex, lacking))}"
        )
    header, rows = read_rows(export / MASTER_DIR / "mapobject.csv")
    by_id = {r[0]: r for r in rows}
    asset_col = header.index("asset_name")
    added = mod.tables.get("mapobject", ([], []))[1]
    next_id = max(int(r[0]) for r in [*rows, *added]) + 1
    out: dict[int, int] = {}
    new_rows: list[list[str]] = []
    number = FIRST_NUMBER

    def row_from(template: int, name: str) -> None:
        nonlocal next_id
        row = list(by_id[str(template)])
        row[0] = str(next_id)
        row[asset_col] = name
        new_rows.append(row)

    def recolour(gba_id: int, base: int) -> None:
        nonlocal next_id, number
        pr = PR_BASE[base]
        asset = by_id[str(pr)][asset_col]
        src = export / asset / CHARA_RES / asset.upper()
        frames = bundle_frames(game, asset)
        anim = json.loads((src / "anim_info.json").read_text("utf-8"))
        pictures = {}
        pivot = FIELD_PIVOT
        # FF1 PR's frames beside Dawn of Souls' same frames of the base character
        pairs = [
            (frames[n.lower()], Image.open(folder / f"{base:02x}_{k}.png"))
            for k, n in enumerate(PERSON_FRAMES)
            if n.lower() in frames and k < index[base]["frames"]
        ]
        indices = colour_indices(pairs, index[base]["colours"])
        for data in sprite_places(src, frames):
            pictures[data.stem] = swap_colours(
                frames[data.stem.lower()],
                index[base]["colours"],
                index[gba_id]["colours"],
                indices,
                SWAPPED_ENTRIES.get(base),
            )
        name = GROUP.format(number)
        _write_group(mod, name, anim, pictures, pivot)
        row_from(pr, name)
        out[gba_id] = next_id
        next_id += 1
        number += 1

    for gba_id, base in RECOLOURED.items():
        recolour(gba_id, base)
    for gba_id in DOS_ART:
        e = index[gba_id]
        if is_pose_sprite(e):
            # one still group a picture; the sprite's own id answers state 0's picture
            pivot = f"[{e['pivot_x'] / e['width']:g},{e['pivot_y'] / e['height']:g}]"
            for k in range(e["frames"]):
                name = GROUP.format(number)
                picture = Image.open(folder / f"{gba_id:02x}_{k}.png").convert("RGBA")
                _write_group(
                    mod, name, pose_anim("Default_00"), {"Default_00": picture}, pivot
                )
                row_from(stand_ins.get(gba_id, ORB_OBJECT), name)
                POSES[(gba_id, k)] = next_id
                if k == e["states"][0][0]:
                    out[gba_id] = next_id
                next_id += 1
                number += 1
            continue
        anim, names = dos_anim(e["frames"], OBJECT_CYCLES.get(gba_id))
        pictures = {
            n: Image.open(folder / f"{gba_id:02x}_{k}.png").convert("RGBA")
            for n, k in frame_pictures(e, names).items()
        }
        pivot = f"[{e['pivot_x'] / e['width']:g},{e['pivot_y'] / e['height']:g}]"
        name = GROUP.format(number)
        _write_group(mod, name, anim, pictures, pivot)
        row_from(stand_ins.get(gba_id, ORB_OBJECT), name)
        out[gba_id] = next_id
        next_id += 1
        number += 1
    import soc_spins

    def spin_group(n: str, a: dict[str, Any], p: dict[str, Image.Image]) -> None:
        _write_group(mod, n, a, p, FIELD_PIVOT)

    spins, next_id, number = soc_spins.add(
        game, by_id, asset_col, next_id, number, spin_group, _frame_entry, GROUP
    )
    new_rows += spins
    for gba_id, base in MERMAIDS.items():
        recolour(gba_id, base)
    add_rows(mod, export, "mapobject", new_rows)
    log.info("field sprites: %d Dawn of Souls characters as mapobject rows", len(out))
    return out
