"""Stairs drawn where Dawn of Souls draws them.

Floors drawn in another place's tiles show their stairs cell as whatever the GBA tile there is
closest to (sand, grass, lava, a door), so on 14 floors the stairs were invisible (seen in
the side-by-side pictures). Here the stairs cell of those floors is drawn with FF1 PR's own stairs:
the floor's group's own (the stack its vanilla maps draw under their stairs icon), or, where the
group has none (towns, the Waterfall, the Caravan), Earth Cave's framed stairs pasted into the
floor's own copy of its atlas from the player's game (``soc_recolour.add_second_atlas``).
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

log = logging.getLogger("soc_stairs")

# Floors whose stairs cell shows no stairs in the tiles FF1 PR has for it (each
# checked in a picture): the floors on Dawn of Souls' new tilesets, and 0x99, whose stairs tile 1
# has a chest in its atlas cell (it was drawn as wall: C76, 2026-12-01). They take Earth Cave's stairs,
# pasted. Not the floors whose own atlas holds FF1 PR's repaint of their stairs tile (soc_layout): 0x8C
# (tile 8), the desert 0x8B (tile 15, from Caravan's atlas in the GBA order) and 0x7D, 0x8F,
# 0xB5, 0xC2, 0xC3, 0xC4, 0xD1 (tile 15: FF1 PR's own picture, as every other tile is
# drawn)
UNDRAWN = frozenset({0x7B, 0x8A, 0x99, 0xA9, 0xB0, 0xBC, 0xC1})
# Task floors: Dawn of Souls hides their stairs until the task is done, then reveals them (0x75 on
# 0xBC and 0xC1, 0x9A on 0xB0, 0x87 on 0xC8, 0xA8 on 0xD1). GBA map -> the event
# that owns the stairs (soc_dungeon.DOOR_OWNERS), whose Soul of Chaos flag says the task is done.
TASK_EVENTS = {0xBC: 0x2361, 0xC1: 0x236D, 0xB0: 0x233D, 0xC8: 0x2348, 0xD1: 0x23C7}
REGION_ID = 900  # the stairs' TileAnimRegion (object_id; chests' lids use 100 and up)
# a cell beside the stairs whose look stands in for them while hidden: below first, as the GBA's
# hidden stairs show the floor around them
BESIDE = ((0, 1), (-1, 0), (1, 0), (0, -1))
SOC_BANK = "soul_of_chaos"
BLOCKED_ALL = 15


def task_flags(gba_dir: Path, gba_id: int) -> list[int]:
    """The ScenarioFlag1 flags that are all set once a task floor's task is done, as its stairs'
    owner tests them (translated by soc_npcs): a Soul of Chaos flag (0xBC, 0xC1, 0xD1), every
    task slot filled (0xB0's 0x99), or the task's second stage (0xC8's 0x83)."""
    import soc_npcs
    import soc_trial

    event = TASK_EVENTS.get(gba_id)
    if event is None:
        return []
    for c in _read(gba_dir / "events" / f"{event:x}.json")["commands"]:
        if c["op"] == "check_flag" and c.get("bank") == SOC_BANK:
            return [soc_npcs.SOC_FLAG_BASE + int(c["flag"])]
        if c["op"] == soc_trial.TASK_DONE:
            # and the stairs drawn (0x9A with 1, 1), which the last soul's event does under
            # its white flash, 40 frames and a fade after the last slot is filled
            return [
                *(soc_trial.gone_flag(slot) for slot in range(soc_trial.TASK_SLOTS)),
                soc_trial.STAIRS_DRAWN_FLAG,
            ]
        if c["op"] in soc_npcs.STAGE_SELECT:
            return [soc_npcs.STAGE_2_FLAG]
    return []


# the commands that draw a task floor's stairs (0x75, 0x9A, 0x87, 0xA8)
REVEALS = frozenset({"unknown_75", "unknown_9a", "unknown_87", "unknown_a8"})
# the command that redraws a trickster faerie (0x76), under the black fade
SPRITE_CHANGES = frozenset({"change_npc_sprite"})
LAST_STAGE = 2


def set_at_reveal(
    commands: list[dict[str, Any]],
    flags: list[int],
    reveals: frozenset[str] = REVEALS,
) -> list[dict[str, Any]]:
    """The event with the command that marks the floor's task done moved to where the event draws
    the stairs. The plugin shows them as soon as the task is done (Stairs.cs), and Dawn of Souls draws
    them at its own place: under the white flash on 0xC8, 0xBC and 0xD1, after the robot's words on 0xC1.
    Its marks stand before or after that. 0xB0's task is its filled slots: left as it is,
    and its own flag is set by the command that draws the stairs (``task_flags``).
    With ``reveals`` SPRITE_CHANGES, the same for a trickster's flag, which shows its other look
    (Reveals.cs)."""
    reveal = next((c for c in commands if c["op"] in reveals), None)
    done = next((c for c in commands if _marks_done(c, flags)), None)
    if reveal is None or done is None:
        return commands
    import soc_npcs

    # both stand on one straight run, so moving the mark changes only when it is made
    first, last = sorted((commands.index(done), commands.index(reveal)))
    targets = soc_npcs.jump_targets(commands, None)
    run = commands[first : last + 1]
    if any(soc_npcs.leaves_run(c) for c in run) or any(
        c["at"] in targets for c in run[1:]
    ):
        raise ValueError(f"the task's mark at {done['at']} cannot move to its reveal")
    if done["at"] in targets:
        raise ValueError(f"the task's mark at {done['at']} is jumped to")
    out = [c for c in commands if c is not done]
    out.insert(out.index(reveal), done)
    return out


def _marks_done(c: dict[str, Any], flags: list[int]) -> bool:
    import soc_npcs

    if c["op"] in soc_npcs.STAGE_SET:
        return c["bytes"][0] == LAST_STAGE and flags == [soc_npcs.STAGE_2_FLAG]
    return (
        c["op"] == "set_flag"
        and c.get("bank") == SOC_BANK
        and c.get("mode", 0) == 0
        and flags == [soc_npcs.flag_of(c)]
    )


def beside(gba: dict[str, Any], cell: tuple[int, int]) -> tuple[int, int] | None:
    """A cell beside the stairs the party can stand on (its look hides the stairs)."""
    w, h = gba["width"], gba["height"]
    for dx, dy in BESIDE:
        x, y = cell[0] + dx, cell[1] + dy
        if 0 <= x < w and 0 <= y < h and gba["collision"][y * w + x] != BLOCKED_ALL:
            return (x, y)
    return None


# FF1 PR's Earth Cave (group map_30031): its framed stairs, bottom and upper variants
SOURCE_GROUP = "map_30031"
SOURCE_GIDS = (70, 582)
FIRST_GID = 8193  # pasted tiles' gids before they are renumbered (past SECOND_FIRST_GID's range)
HALF = 512  # an FF1 atlas repeats its tiles from here for the upper layers
EMPTY_GIDS = frozenset({0, 1})
MINIMAP_STAIRS = 2
TILE_PX = 16
WATER = "Water"  # layers named so draw water or lava: cleared under the stairs


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def tile_layers(tilemap: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []

    def walk(layers: list[dict[str, Any]]) -> None:
        for lay in layers:
            if lay.get("type") == "group":
                walk(lay["layers"])
            elif isinstance(lay.get("data"), list) and "Collision" not in lay["name"]:
                out.append(lay)

    walk(tilemap["layers"])
    return out


def group_stairs(res_dir: Path) -> dict[str, int] | None:
    """The stack (layer name -> gid) a group's vanilla maps draw most often under the stairs
    icon of their minimap, or None if they have no stairs."""
    seen: Counter[tuple[tuple[str, int], ...]] = Counter()
    for entity_path in res_dir.glob("*/entity_default.json"):
        tilemap_path = entity_path.with_name("tilemap.json")
        if "_soc" in entity_path.parent.name:
            continue
        tilemap = _read(tilemap_path)
        w, h = tilemap["width"], tilemap["height"]
        layers = tile_layers(tilemap)
        for lay in _read(entity_path)["layers"]:
            for o in lay.get("objects", []):
                props = {p["name"]: p["value"] for p in o.get("properties", [])}
                if props.get("minimap_icon_type") != MINIMAP_STAIRS:
                    continue
                x, y = int(o["x"] // TILE_PX), int(o["y"] // TILE_PX) - 1
                if 0 <= x < w and 0 <= y < h:
                    seen[tuple((t["name"], t["data"][y * w + x]) for t in layers)] += 1
    if not seen:
        return None
    return dict(seen.most_common(1)[0][0])


def draw(
    tilemap: dict[str, Any], cells: list[tuple[int, int]], own: dict[str, int] | None
) -> bool:
    """Draws stairs on ``cells``: the group's own stack, or Earth Cave's (gids from FIRST_GID,
    pasted later). Returns whether tiles must be pasted."""
    w = tilemap["width"]
    first = tilemap["tilesets"][0].get("firstgid", 1)
    for x, y in cells:
        i = y * w + x
        layers = tile_layers(tilemap)
        if own is not None:
            for lay in layers:
                if lay["name"] in own:
                    lay["data"][i] = own[lay["name"]]
            continue
        drawn = False
        for lay in layers:
            g = lay["data"][i]
            if WATER in lay["name"]:
                lay["data"][i] = 0
            elif g not in EMPTY_GIDS:
                upper = (g & 0x1FFFFFFF) - first >= HALF
                lay["data"][i] = FIRST_GID + SOURCE_GIDS[1 if upper else 0] - 1
                drawn = True
        if not drawn and layers:
            layers[0]["data"][i] = FIRST_GID + SOURCE_GIDS[0] - 1
    return own is None


# Dawn of Souls draws its stairs in the floor's own colours; FF1 PR's pasted stairs are Earth Cave's grey.
# The pasted tile keeps FF1 PR's drawing and takes the colours of the floor's own GBA stairs
# tile, read from the player's ROM extract: each pixel takes the GBA colour at the same place in the
# order of brightness.
GBA_EMPTY = -1
FLAT_COLOURS = 2  # a layer pair this plain draws no stairs (0x8C's black floor)
LUMA = np.array([0.299, 0.587, 0.114])


def gba_stairs_colours(gba: dict[str, Any], gba_dir: Path) -> np.ndarray | None:
    """The opaque colours of the floor's GBA stairs tile (background, then foreground over it),
    sorted by brightness: n x 3, 0-255."""
    cells = [
        (t["x"], t["y"]) for t in gba.get("triggers", []) if t["kind"] == "next_floor"
    ]
    if not cells:
        return None
    x, y = cells[0]
    i = y * gba["width"] + x
    sheet = Image.open(gba_dir / gba["tileset"].replace(".json", ".png")).convert(
        "RGBA"
    )
    cols = sheet.width // TILE_PX
    best: dict[tuple[int, int], tuple[int, int, int]] = {}
    # layers 0-1 draw the floor, 2-3 the inside of a room (0x8C draws its stairs there over black):
    # the room pair only where the floor pair draws next to nothing
    for pair in (gba["layers"][:2], gba["layers"][2:4]):
        pixels: dict[tuple[int, int], tuple[int, int, int]] = {}
        for layer in pair:
            c = layer["tiles"][i]
            if c == GBA_EMPTY or (c // cols) * TILE_PX >= sheet.height:
                continue
            cy, cx = divmod(c, cols)
            box = (cx * TILE_PX, cy * TILE_PX, (cx + 1) * TILE_PX, (cy + 1) * TILE_PX)
            tile = np.asarray(sheet.crop(box))
            for py in range(TILE_PX):
                for px in range(TILE_PX):
                    if tile[py, px, 3]:
                        pixels[(py, px)] = tuple(int(v) for v in tile[py, px, :3])
        if len(set(best.values())) <= FLAT_COLOURS:
            best = pixels
    pixels = best
    if not pixels:
        return None
    colours = np.array(
        sorted(pixels.values(), key=lambda rgb: float(np.dot(rgb, LUMA)))
    )
    return colours


def dos_tint(colours: np.ndarray) -> Any:
    """A tint for a pasted tile: its pixels ranked by brightness take ``colours`` (the GBA
    stairs' own, by brightness) at the same rank; see-through pixels stay so."""

    def tint(tile: Image.Image) -> Image.Image:
        a = np.asarray(tile.convert("RGBA")).copy()
        opaque = a[..., 3] > 0
        if not opaque.any():
            return tile
        luma = a[..., :3].astype(float) @ LUMA
        # rank by distinct brightness, so pixels of one colour keep one colour
        levels, which = np.unique(np.round(luma[opaque], 3), return_inverse=True)
        rank = which / max(len(levels) - 1, 1)
        pick = np.minimum(
            (rank * (len(colours) - 1)).round().astype(int), len(colours) - 1
        )
        a[..., :3][opaque] = colours[pick]
        return Image.fromarray(a, "RGBA")

    return tint
