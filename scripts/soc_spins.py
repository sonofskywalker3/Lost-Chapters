"""The Lifespring 0x99 dancers' spin, as FF1 PR would draw it.

Dawn of Souls puts its dancers (sprites 0x04-0x09) in state 4 from the floor's start-up: a turn on the
spot, down, left, up, right, each facing shown 6 game frames (state 5 the other way: down, right, up,
left), standing and walking alike; read in each sprite's state table (``poses-dancers.png``). FF1 PR
has a dancer (``mo_ff1_n109_c00``) with the four facings, and turns its own characters on the spot
the same way: the party's ``kaiten`` and ``crystal_revival`` play Default, WalkL, WalkB and WalkL
mirrored (``flip``) one after another. So the spin is a copy of FF1 PR's dancer whose every
animation is that turn, looped (play mode 1, which plays standing too), 4 x 6 frames a cycle.
The copy is made on the player's machine from their game's own bundle: nothing ships.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import soc_inputs
from PIL import Image

log = logging.getLogger("soc_spins")

DANCER = 40  # FF1 PR's mapobject for Cornelia's dancer (mo_ff1_n109_c00), soc_npcs.SPRITES 4-9
FACING_FRAMES = 6  # game frames each facing shows (the dancers' state 4)
GBA_FPS = 60
LOOP_ALWAYS = 1  # FF1 PR's AnimationPlayMode.Loop
# facing -> FF1 PR's frame and whether it is mirrored (kaiten: right is WalkL flipped)
FACING_FRAME = {
    "down": ("Default_00", False),
    "left": ("WalkL_00", False),
    "up": ("WalkB_00", False),
    "right": ("WalkL_00", True),
}
# the 0x21 states that spin (soc_dungeon.SPIN_STATES) -> the facings in order
TURNS = {
    "spin": ("down", "left", "up", "right"),
    "spin_back": ("down", "right", "up", "left"),
}
ANIMS = ("Default", "WalkL", "WalkR", "WalkB")  # every way the NPC faces or walks
# (FF1 PR mapobject, turn) -> the spinning copy's mapobject (this build)
SPINS: dict[tuple[int, str], int] = {}


def spin_anim(turn: str, frame_entry: Callable[..., dict[str, Any]]) -> dict[str, Any]:
    """anim_info whose every animation is the turn ``turn``, looped."""
    frames = []
    for facing in TURNS[turn]:
        name, flip = FACING_FRAME[facing]
        frames.append({**frame_entry(name), "flip": flip})
    return {
        "animation": [
            {
                "name": anim,
                "frames": frames,
                "play_speed": len(frames) * FACING_FRAMES / GBA_FPS,
                "play_mode": LOOP_ALWAYS,
                "is_reverse": False,
            }
            for anim in ANIMS
        ],
        "shader_type": 0,
    }


def add(
    game: Path,
    by_id: dict[str, list[str]],
    asset_col: int,
    next_id: int,
    number: int,
    write_group: Callable[[str, dict[str, Any], dict[str, Image.Image]], None],
    frame_entry: Callable[..., dict[str, Any]],
    group: str,
) -> tuple[list[list[str]], int, int]:
    """The dancer's spinning copies (one per turn); returns the new mapobject rows and the next
    free id and group number."""
    import soc_statues

    SPINS.clear()
    asset = by_id[str(DANCER)][asset_col]
    frames = soc_statues.bundle_frames(game, asset)
    needed = {name for name, _ in FACING_FRAME.values()}
    if lacking := sorted(n for n in needed if n.lower() not in frames):
        raise soc_inputs.MissingInput(
            soc_inputs.bundle(game, asset),
            f"no picture {', '.join(lacking)} in this bundle",
        )
    rows = []
    for turn in TURNS:
        name = group.format(number)
        pictures = {n: frames[n.lower()] for n in sorted(needed)}
        write_group(name, spin_anim(turn, frame_entry), pictures)
        row = list(by_id[str(DANCER)])
        row[0] = str(next_id)
        row[asset_col] = name
        rows.append(row)
        SPINS[(DANCER, turn)] = next_id
        next_id += 1
        number += 1
    log.info("dancer spin: %d spinning copies of %s", len(rows), asset)
    return rows, next_id, number
