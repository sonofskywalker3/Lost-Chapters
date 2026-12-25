"""Soul of Chaos floors on the 14 tilesets Dawn of Souls added, drawn in the closest PR tiles.

FF1 Pixel Remaster has no art for these tilesets. Each of their tiles is drawn as the base-game
GBA tile that blocks the same edges and looks most like it (the mean squared difference of the two
tiles' pixels, scaled down, in the GBA's own atlases), and so with the PR cell stack learned for
that base tile (``soc_tilesets``). Of the base tilesets drawn by maps of the same kind (dungeon,
town), the one whose tiles come closest over the whole floor is used. The result keeps the GBA
floor's layout and passability; its look is the base place's.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import soc_floor
import soc_tilesets
from PIL import Image

log = logging.getLogger("soc_newtiles")

TILE_PX = 16
SCALE = 2  # tiles compared at 8x8, which keeps colour and shape but not dithering
BG_LAYER, FG_LAYER = 0, 1  # a GBA map's first two drawn layers: background, foreground
EMPTY_CELL = -1
# a world-style map (type 0) has no base place of its kind among the sources: towns are closest
KIND_FOR = {0: 2}
# New tilesets drawn from a chosen FF1 place rather than the best-scoring one of their map type
#: GBA tileset -> source tileset
PLACE = {
    46: 28,  # 0x7B Whisperwind entrance: Waterfall Cavern
    49: 13,  # 0x90 Hellfire B3: Mount Gulg
    51: 31,  # 0xA9 Lifespring B19: Western Keep
    53: 9,  # 0xAE Whisperwind B1: Sunken Shrine's water; all else the Western Keep (SAME_TILES)
    56: 3,  # 0xBC Whisperwind B16: Elfheim (with the Elven Castle: SECOND_PLACE)
    57: 43,  # 0xC1 Whisperwind B22: Caravan's sand
}
# Tiles the look match gets wrong in the chosen place, set by hand (from contact sheets of the
# floor's commonest tiles): GBA tileset -> {new tile: source tile (a GBA tile of the source)}
# A second FF1 place drawing a floor's tiles it has much closer (0xBC Feyhome: Elfheim's ground and
# lake, the Elven Castle's white walls for the palaces): GBA tileset -> source tileset. Its tiles
# come from its own atlas, a second tileset in the floor's tilemap from SECOND_FIRST_GID on.
SECOND_PLACE = {56: 2, 53: 31}
# 0xAE is the Western Keep under water: but for its water, every tile of tileset 53 is the Keep's tile of
# the same number (their pictures compared 2026-12-22; 183, the throne's top, is the Keep's 185). A floor
# listed here takes its second place's tiles by number, not by look, on the whole floor;
# the hand-picked ones, its water, stay the first place's, and so do its stairs (tile 9), which the Keep lacks.
SAME_TILES: dict[int, dict[int, int]] = {
    53: {183: 185}
}  # new tile -> the second's, where not equal
USE_SECOND = [
    False
]  # set by the build: only with the game, whose bundle gives the second atlas
# the second place draws a tile that is pale (white walls: brightness and saturation of 0xBC's
# palace tiles 0.63-0.93 and 0.10-0.25, its grass and trees over 0.3) and that it matches about
# as well as the first place (shape distances 0.75-1.2 of the first's on those tiles)
PALE_LUMA, PALE_SAT = 0.6, 0.27
SECOND_RATIO = 1.25
SECOND_FIRST_GID = 4097  # past any FF1 atlas's 1024 or 2048 tiles
# A second place from another game, set by the build when the player's install has it (as with
# FF4's Kaipo for 0xC1, ``soc_kaipo``): GBA tileset -> its cells. It draws every tile it matches about
# as well as the first place, pale or not.
EXTRA_SECOND: dict[int, Candidates] = {}
GID_FLAGS = 0xE0000000  # Tiled's flip bits
KEEP_GIDS = frozenset(
    {0, 1}
)  # no tile, and the see-through first tile every atlas starts with


def moved(stack: soc_floor.Stack, n_second: int, n_first: int) -> list[int]:
    """The second place's layer tiles as the first place's layers, ids past SECOND_FIRST_GID."""
    gids = [
        g
        if (g & ~GID_FLAGS) in KEEP_GIDS
        else (g & GID_FLAGS) | ((g & ~GID_FLAGS) + SECOND_FIRST_GID - 1)
        for g in stack[:n_second]
    ]
    return (gids + [0] * n_first)[:n_first]


def same_stacks(
    gba: dict[str, Any],
    stacks: dict[int, soc_floor.Stack],
    first: Candidates,
    second: Candidates,
) -> dict[int, soc_floor.Stack]:
    """Stacks of the tiles the second place has under the same number (``SAME_TILES``), each with the
    collision it already has in ``stacks``."""
    ts = int(Path(gba["tileset"]).stem)
    n_first = len(first.learned.schema.tiles)
    n_second = len(second.learned.schema.tiles)
    of = dict(zip(second.tiles, second.stacks))
    out: dict[int, soc_floor.Stack] = {}
    for tile in set(stacks) - set(HAND.get(ts, {})):
        stack = of.get(SAME_TILES[ts].get(tile, tile))
        if stack is not None:
            out[tile] = (*moved(stack, n_second, n_first), *stacks[tile][n_first:])
    return out


def second_stacks(
    looks: dict[int, tuple[np.ndarray, int]],
    found: dict[int, tuple[int, float]],
    first: Candidates,
    second: Candidates,
    pale_only: bool = True,
) -> dict[int, soc_floor.Stack]:
    """Stacks from the second place for the tiles it draws much closer (only pale ones unless
    ``pale_only`` is off), in the first place's layers: its tile ids moved past SECOND_FIRST_GID,
    its collision the first place's for a tile of the same GBA collision."""
    n_first = len(first.learned.schema.tiles)
    n_second = len(second.learned.schema.tiles)
    coll_of: dict[int, tuple[int, ...]] = {}
    for stack, c in zip(first.stacks, first.collisions):
        coll_of.setdefault(c, tuple(stack[n_first:]))
    out: dict[int, soc_floor.Stack] = {}
    for tile, (k2, d2) in match(looks, second).items():
        img = looks[tile][0][..., :3]
        pale = (img @ LUMA).mean() >= PALE_LUMA and (
            img.max(-1) - img.min(-1)
        ).mean() <= PALE_SAT
        if (
            tile not in found
            or (pale_only and not pale)
            or d2 >= SECOND_RATIO * found[tile][1]
        ):
            continue
        coll = looks[tile][1]
        if coll not in coll_of:
            continue
        out[tile] = (*moved(second.stacks[k2], n_second, n_first), *coll_of[coll])
    return out


HAND: dict[int, dict[int, int]] = {
    # 0xAE: its open water (matched to the Sunken Shrine's blue stone floor) -> the Shrine's water (0),
    # drawn by FF1 PR's water layer (2026-12-01); its shallows (1, 18, 19: the canoe cells in the
    # halls and passages) the same tile, not blue slabs; its stairs down the Shrine's
    53: {8: 0, 1: 0, 18: 0, 19: 0, 9: 0x71},
    # 0x90: the brick floor over the lava (matched to Gulg's lava, walkable too) -> Gulg's rock floor
    49: {48: 1, 64: 1, 49: 1, 65: 1, 89: 1},
    # 0xC1: the desert town's walkable sand (matched to grass) -> Caravan's plain sand (0)
    57: {
        17: 0,
        32: 0,
        33: 0,
        16: 0,
        37: 0,
        38: 0,
        39: 0,
        36: 0,
        23: 0,
        20: 0,
        21: 0,
        22: 0,
        19: 0,
        46: 0,
        34: 0,
        177: 0,
        35: 0,
        27: 0,
        161: 0,
        160: 0,
        203: 0,
        18: 0,
        246: 0,
        26: 0,
        30: 0,
        247: 0,
        176: 0,
        72: 0,
        43: 0,
        42: 0,
        41: 0,
        57: 0,
        149: 0,
        202: 0,
        244: 0,
        73: 0,
        234: 0,
        249: 0,
        44: 0,
        28: 0,
    },
}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def atlas(gba_dir: Path, tileset: int) -> np.ndarray:
    img = Image.open(gba_dir / "tilesets" / f"{tileset}.png").convert("RGBA")
    return np.asarray(img, dtype=np.float32) / 255.0


def cell_image(sheet: np.ndarray, cell: int) -> np.ndarray:
    cols = sheet.shape[1] // TILE_PX
    y, x = divmod(cell, cols)
    return sheet[y * TILE_PX : (y + 1) * TILE_PX, x * TILE_PX : (x + 1) * TILE_PX]


def compose(bg: np.ndarray | None, fg: np.ndarray | None) -> np.ndarray:
    """A tile as drawn: background, then foreground over it, on black; 8x8 RGB."""
    out = np.zeros((TILE_PX, TILE_PX, 3), dtype=np.float32)
    for layer in (bg, fg):
        if layer is not None:
            a = layer[..., 3:4]
            out = out * (1 - a) + layer[..., :3] * a
    return out.reshape(TILE_PX // SCALE, SCALE, TILE_PX // SCALE, SCALE, 3).mean(
        axis=(1, 3)
    )


def tile_looks(
    gba: dict[str, Any], sheet: np.ndarray
) -> dict[int, tuple[np.ndarray, int]]:
    """GBA tile id -> (its picture on this map, its most common collision)."""
    layers = gba["layers"]
    bg, fg = layers[BG_LAYER]["tiles"], layers[FG_LAYER]["tiles"]
    seen: dict[int, tuple[int, int]] = {}
    coll: dict[int, dict[int, int]] = {}
    for i, tile in enumerate(gba["tiles"]):
        seen.setdefault(tile, (bg[i], fg[i]))
        c = coll.setdefault(tile, {})
        c[gba["collision"][i]] = c.get(gba["collision"][i], 0) + 1
    out = {}
    for tile, (b, f) in seen.items():
        img = compose(
            cell_image(sheet, b) if b != EMPTY_CELL else None,
            cell_image(sheet, f) if f != EMPTY_CELL else None,
        )
        out[tile] = (img, max(coll[tile], key=coll[tile].get))
    return out


@dataclass
class Candidates:
    """A base tileset's tiles: pictures, collisions and learned PR stacks."""

    key: int  # the source's GBA tileset
    kind: int  # GBA map type of its maps
    images: np.ndarray  # n x 8 x 8 x 3
    collisions: list[int]
    stacks: list[soc_floor.Stack]
    learned: soc_floor.TileTable  # the source's own table: its layers and stand-ins
    tiles: list[int] = field(
        default_factory=list
    )  # the source's GBA tile of each entry


def candidates(gba_dir: Path, key: int, learned: soc_tilesets.Learned) -> Candidates:
    sheet = atlas(gba_dir, key)
    looks: dict[int, tuple[np.ndarray, int]] = {}
    kind = 1
    for gba_name, _ in learned.pairs:
        gba = _read(gba_dir / "maps" / f"{gba_name}.json")
        kind = gba["map_type"]
        for tile, look in tile_looks(gba, sheet).items():
            looks.setdefault(tile, look)
    tiles = [t for t in looks if t in learned.table.stacks]
    return Candidates(
        key,
        kind,
        np.stack([looks[t][0] for t in tiles]),
        [looks[t][1] for t in tiles],
        [learned.table.stacks[t] for t in tiles],
        learned.table,
        tiles,
    )


LUMA = np.array([0.299, 0.587, 0.114], dtype=np.float32)
COLOUR_WEIGHT = 0.25  # shape counts most: a purple forest is still a forest


def _shape(images: np.ndarray) -> np.ndarray:
    """Brightness with each tile's mean taken out: the drawing, not its palette."""
    y = images @ LUMA
    return y - y.mean(axis=(-2, -1), keepdims=True)


def distance(images: np.ndarray, img: np.ndarray) -> np.ndarray:
    """How unlike ``img`` each of ``images`` is: their drawings, then their colours."""
    shape = ((_shape(images) - _shape(img)) ** 2).mean(axis=(1, 2))
    colour = ((images - img) ** 2).mean(axis=(1, 2, 3))
    return shape + COLOUR_WEIGHT * colour


def match(
    looks: dict[int, tuple[np.ndarray, int]], cand: Candidates
) -> dict[int, tuple[int, float]]:
    """New tile -> (index of the closest base tile blocking the same edges, else of any, and the
    distance)."""
    colls = np.array(cand.collisions)
    out = {}
    for tile, (img, coll) in looks.items():
        d = distance(cand.images, img)
        same = colls == coll
        pool = np.where(same, d, np.inf) if same.any() else d
        k = int(np.argmin(pool))
        out[tile] = (k, float(d[k]))
    return out


@dataclass
class Nearest:
    source: int  # GBA tileset whose PR group draws the floor
    table: soc_floor.TileTable
    distance: float  # mean over the floor's cells


def nearest(gba: dict[str, Any], gba_dir: Path, pools: list[Candidates]) -> Nearest:
    """The floor's tiles drawn from the base tileset of its kind that fits it best."""
    looks = tile_looks(gba, atlas(gba_dir, int(Path(gba["tileset"]).stem)))
    counts: dict[int, int] = {}
    for t in gba["tiles"]:
        counts[t] = counts.get(t, 0) + 1
    kind = KIND_FOR.get(gba["map_type"], gba["map_type"])
    ts = int(Path(gba["tileset"]).stem)
    place = PLACE.get(ts)
    best: Nearest | None = None
    for cand in pools:
        if (place is None and cand.kind != kind) or (
            place is not None and cand.key != place
        ):
            continue
        found = match(looks, cand)
        for new, base in HAND.get(ts, {}).items():
            if new in found and base in cand.tiles:
                found[new] = (cand.tiles.index(base), found[new][1])
        total = sum(found[t][1] * n for t, n in counts.items()) / len(gba["tiles"])
        if best is None or total < best.distance:
            stacks = {t: cand.stacks[k] for t, (k, _) in found.items()}
            second = SECOND_PLACE.get(ts)
            other = next((c for c in pools if c.key == second), None)
            if place is not None and other is not None and USE_SECOND[0]:
                stacks.update(
                    same_stacks(gba, stacks, cand, other)
                    if ts in SAME_TILES
                    else second_stacks(looks, found, cand, other)
                )
            extra = EXTRA_SECOND.get(ts)
            if place is not None and extra is not None and len(extra.stacks):
                stacks.update(second_stacks(looks, found, cand, extra, pale_only=False))
            table = soc_floor.TileTable(
                stacks=stacks,
                schema=cand.learned.schema,
                by_collision=cand.learned.by_collision,
            )
            best = Nearest(cand.key, table, total)
    if best is None:
        raise ValueError(f"no base tileset of map type {kind}")
    return best
