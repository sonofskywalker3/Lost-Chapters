"""Dawn of Souls' own recolours of a main-game tileset, carried onto FF1 PR's repaint of it.

Four Soul of Chaos floors drawn with FF1 PR's tiles stand on tilesets Dawn of Souls made from a
main-game one: the same tile under the same number, in other colours (``MADE_FROM``; found by
comparing the tiles' palette numbers in the ROM). The two sheets of the ROM extract share every pixel,
so each pixel of the main-game sheet and its twin give one change of colour, a paint: red roof to
purple, white wall to mauve.

FF1 PR repainted those tilesets on the same 16x16 grid, so a pixel of its atlas knows which of the
original's pixels it stands on. First each paint learns the colour FF1 PR gives it (the pixels on it,
then only those that suit it best). Then every pixel of FF1 PR's tile takes the change of the paints
around it that it resembles: their new hue, at its own brightness scaled by how much the original
darkens or lightens that paint. A paint the original leaves alone leaves FF1 PR's pixel alone. The
drawing, its shading and its detail stay FF1 PR's.

Made on the player's machine from their own game and their own ROM's extract; nothing of either ships.
"""

from __future__ import annotations

import logging
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import soc_floor
import soc_recolour
import soc_watercolour
from PIL import Image
from soc_build import ModWriter
from soc_lab import to_lab, to_rgb
from soc_layout import FIRST_GID, GBA_ROW, GID_FLAGS, TILE_PX

log = logging.getLogger("soc_moods")

# the tileset of a Soul of Chaos floor -> the main game's tileset it recolours
MADE_FROM: dict[int, int] = {
    52: 38,  # 0xAC, the cursed village: Melmond
    54: 14,  # 0xB0, the lake of the lost souls: Crescent Lake
    55: 41,  # 0xB6, the wizards' town: Lufenia
    59: 35,  # 0x83, Toy Town: the town of Map_20040, its paving drawn anew
}

FOREGROUND_CELL = 512  # its first foreground cell
OVER = frozenset({"UpperLayer", "CeilLayer"})  # the layers above the party
OPAQUE = 128

REACH = 2  # pixels round a pixel whose paints it may take
SPREAD = 1.2  # how fast a paint's say fades with distance, in pixels
LIKENESS = 9.0  # how fast it fades with the colour's distance (CIE Lab)
ROUNDS = 3  # of learning FF1 PR's colour of each paint
FAINT = 1e-4  # the say of the paints that are nowhere near
LEAST_LIGHT = 8.0  # added to both brightnesses, so that black gives no wild ratio
RATIO = (0.25, 2.2)
# how far a paint's hue moves, as a share of its own strength: below the first FF1 PR's
# own hue is turned as much, above the second the new hue takes its place
SLIGHT, WHOLE = 0.27, 0.37
OWN_HUE = 0.5  # how much of a pixel's distance from its paint's colour it keeps
LEAST_CHROMA = 12.0
MUTED = 0.4  # FF1 PR's colours are quieter than the GBA's; the new hue follows, down to this

MOST_TILES = (
    6  # of the GBA tiles one cell paints (plain grass lies under dozens), the commonest
)

Uses = dict[int, list[tuple[int, bool]]]  # atlas cell -> (GBA tile, above the party)


def cell_of(sheet: np.ndarray, cell: int) -> np.ndarray:
    y, x = divmod(cell, sheet.shape[1] // TILE_PX)
    return sheet[y * TILE_PX : (y + 1) * TILE_PX, x * TILE_PX : (x + 1) * TILE_PX]


@dataclass
class Paints:
    """The changes of colour between two sheets of one drawing."""

    old: np.ndarray  # n x 3, Lab
    new: np.ndarray
    of: np.ndarray  # height x width: each pixel's paint, -1 where see-through

    def tile(self, tile: int, over: bool) -> np.ndarray:
        """The paints of a GBA tile as drawn (16 x 16): its background, and with ``over`` its
        foreground on it."""
        under = cell_of(self.of, tile)
        if not over:
            return under
        top = cell_of(self.of, FOREGROUND_CELL + tile)
        return np.where(top >= 0, top, under)


def paints(base: np.ndarray, variant: np.ndarray) -> Paints:
    """``base`` and ``variant``: the two sheets (RGBA arrays of one size)."""
    if base.shape != variant.shape:
        raise ValueError(f"sheets of two sizes: {base.shape}, {variant.shape}")
    pairs = np.concatenate([base[..., :3], variant[..., :3]], -1).reshape(-1, 6)
    seen = (base[..., 3] >= OPAQUE).reshape(-1)
    colours, which = np.unique(pairs[seen], axis=0, return_inverse=True)
    of = np.full(len(pairs), -1)
    of[seen] = which.reshape(-1)
    return Paints(
        to_lab(colours[:, :3]), to_lab(colours[:, 3:]), of.reshape(base.shape[:2])
    )


def around(tile: np.ndarray) -> np.ndarray:
    """Each pixel's neighbours within ``REACH`` (16 x 16 x n), -1 past the tile's edge: the next
    tile on a map is another one each time."""
    side = 2 * REACH + 1
    wide = np.pad(tile, REACH, constant_values=-1)
    view = np.lib.stride_tricks.sliding_window_view(wide, (side, side))
    return view.reshape(TILE_PX, TILE_PX, side * side)


def nearness() -> np.ndarray:
    """The say of each of ``around``'s neighbours."""
    d = np.arange(-REACH, REACH + 1)
    return np.exp(-(d[:, None] ** 2 + d[None, :] ** 2) / (2 * SPREAD**2)).reshape(-1)


def _gather(
    atlas_lab: np.ndarray, seen: np.ndarray, p: Paints, uses: Uses
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[tuple[int, np.ndarray]]]:
    """Every opaque pixel of the cells in ``uses``: its colour, the paints around it and their say,
    and which pixels of which cell they are."""
    near = nearness()
    colours, ids, says, where = [], [], [], []
    for cell, tiles in sorted(uses.items()):
        mask = cell_of(seen, cell)
        if not mask.any():
            continue
        sets = [around(p.tile(t, over))[mask] for t, over in tiles]
        most = np.concatenate(sets, 1)
        colours.append(cell_of(atlas_lab, cell)[mask])
        ids.append(most)
        says.append(np.where(most >= 0, np.tile(near, len(sets)), 0.0) / len(sets))
        where.append((cell, mask))
    wide = max((i.shape[1] for i in ids), default=0)
    n = sum(len(c) for c in colours)
    all_ids, all_says = np.full((n, wide), -1), np.zeros((n, wide))
    at = 0
    for i, s in zip(ids, says):
        all_ids[at : at + len(i), : i.shape[1]] = i
        all_says[at : at + len(i), : i.shape[1]] = s
        at += len(i)
    flat = np.concatenate(colours) if colours else np.zeros((0, 3))
    return flat, all_ids, all_says, where


def learn(colours: np.ndarray, ids: np.ndarray, says: np.ndarray, n: int) -> np.ndarray:
    """FF1 PR's colour of each paint (n x 3): the mean of the pixels around it, then of those that
    suit it best; NaN for one no pixel stands near."""

    def mean(weights: np.ndarray) -> np.ndarray:
        ok = weights > 0
        flat = ids[ok]
        w = weights[ok]
        total = np.bincount(flat, w, n)
        rows = np.broadcast_to(np.arange(len(ids))[:, None], ids.shape)[ok]
        sums = [np.bincount(flat, w * colours[rows, k], n) for k in range(3)]
        with np.errstate(invalid="ignore", divide="ignore"):
            return np.stack(sums, -1) / total[:, None]

    found = mean(says)
    for _ in range(ROUNDS):
        found = mean(says * _likeness(colours, ids, found))
    return found


def _likeness(colours: np.ndarray, ids: np.ndarray, own: np.ndarray) -> np.ndarray:
    d = ((colours[:, None, :] - own[ids]) ** 2).sum(-1)
    d = np.where(ids >= 0, np.nan_to_num(d, nan=np.inf), np.inf)
    least = d.min(1, keepdims=True) if d.shape[1] else d
    least = np.where(np.isfinite(least), least, 0.0)
    return np.exp(-(d - least) / (2 * LIKENESS**2))  # the nearest one always has a say


def _far(colours: np.ndarray, own: np.ndarray, new: np.ndarray, old: np.ndarray):
    """For each pixel the mean old, new and own colour over all paints by likeness alone."""
    d = ((colours[:, None, :] - np.nan_to_num(own, nan=1e6)[None]) ** 2).sum(-1)
    w = np.exp(-(d - d.min(1, keepdims=True)) / (2 * LIKENESS**2))
    w /= w.sum(1, keepdims=True)
    return w @ old, w @ new, w @ np.nan_to_num(own)


def _turned(hue: np.ndarray, old: np.ndarray, moved: np.ndarray) -> np.ndarray:
    """``hue`` turned and strengthened as much as ``old`` is by moving by ``moved`` (all n x 2)."""
    h, o, m = (v[:, 0] + 1j * v[:, 1] for v in (hue, old, moved))
    out = h * (1 + m * np.conj(o) / np.maximum(np.abs(o), LEAST_CHROMA) ** 2)
    return np.stack([out.real, out.imag], -1)


def change(
    colours: np.ndarray, old: np.ndarray, new: np.ndarray, own: np.ndarray
) -> np.ndarray:
    """Lab colours after the change ``old`` -> ``new`` of the paints they stand for, whose colour at
    FF1 PR's hands is ``own`` (all n x 3)."""
    ratio = (new[:, 0] + LEAST_LIGHT) / (old[:, 0] + LEAST_LIGHT)
    light = (colours[:, 0] + LEAST_LIGHT) * np.clip(ratio, *RATIO) - LEAST_LIGHT
    chroma = np.hypot(old[:, 1], old[:, 2])
    quiet = np.clip(
        np.hypot(own[:, 1], own[:, 2]) / np.maximum(chroma, LEAST_CHROMA), 0, 1
    )
    # a grey the original colours says nothing of how quiet FF1 PR's colours are
    quiet = np.where(chroma < LEAST_CHROMA, 1.0, quiet)
    hue = new[:, 1:] * np.maximum(quiet, MUTED)[:, None] + OWN_HUE * (
        colours[:, 1:] - own[:, 1:]
    )
    moved = new[:, 1:] - old[:, 1:]
    turn = np.hypot(moved[:, 0], moved[:, 1]) / np.maximum(chroma, LEAST_CHROMA)
    share = np.clip((turn - SLIGHT) / (WHOLE - SLIGHT), 0, 1)[:, None]
    added = _turned(colours[:, 1:], old[:, 1:], moved)
    hue = added * (1 - share) + hue * share
    return np.concatenate([np.clip(light, 0, 100)[:, None], hue], 1)


def carry(
    atlas: Image.Image, base: Image.Image, variant: Image.Image, uses: Uses
) -> Image.Image:
    """``atlas`` (FF1 PR's, the way the tilemap counts its cells) with the cells in ``uses`` changed
    as ``variant`` changes ``base`` (the ROM extract's sheets)."""
    pixels = np.asarray(atlas.convert("RGBA")).copy()
    p = paints(np.asarray(base.convert("RGBA")), np.asarray(variant.convert("RGBA")))
    lab = to_lab(pixels[..., :3])
    colours, ids, says, where = _gather(lab, pixels[..., 3] > 0, p, uses)
    if not len(colours):
        return atlas.convert("RGBA")
    own = learn(colours, ids, says, len(p.old))
    w = says * _likeness(colours, ids, own)
    total = w.sum(1, keepdims=True)
    known = np.nan_to_num(own)
    old, new, mine = _far(colours, own, p.new, p.old)
    sums = [(w[..., None] * table[ids]).sum(1) for table in (p.old, p.new, known)]
    old, new, mine = (
        (s + FAINT * f) / (total + FAINT) for s, f in zip(sums, (old, new, mine))
    )
    out = to_rgb(change(colours, old, new, mine))
    at = 0
    for cell, mask in where:
        n = int(mask.sum())
        cell_of(pixels, cell)[mask, :3] = out[at : at + n]
        at += n
    return Image.fromarray(pixels, "RGBA")


def uses_of(
    layers: Iterable[tuple[str, list[int]]],
    tiles: list[int],
    learned: Mapping[int, tuple[int, ...]],
    names: tuple[str, ...],
    first_gid: int,
    cells: int,
    columns: int,
    animations: Iterable[tuple[int, list[int]]] = (),
) -> Uses:
    """Which GBA tiles each cell of the atlas paints: as the floor's own ``layers`` use it, else as
    the main game's maps do (``learned``), else by its place in an atlas that keeps the GBA's order
    (its left half the backgrounds, its right half the foregrounds, both twice). An animation's
    frames paint what its first picture paints."""
    found: dict[int, Counter[tuple[int, bool]]] = defaultdict(Counter)

    def add(gid: int, tile: int, over: bool, to: dict[int, Counter]) -> None:
        cell = (gid & ~GID_FLAGS) - first_gid
        if 0 < cell < cells:
            to[cell][tile, over] += 1

    def stand(
        stack: Iterable[tuple[str, int]], tile: int, to: dict[int, Counter]
    ) -> None:
        stack = list(stack)
        # where nothing lies above the party, the ground's picture holds the foreground too
        alone = not any(n in OVER and (g & ~GID_FLAGS) > first_gid for n, g in stack)
        for name, gid in stack:
            add(gid, tile, alone or name in OVER, to)

    drawn = list(layers)
    for i, tile in enumerate(tiles):
        stand([(name, data[i]) for name, data in drawn], tile, found)
    main: dict[int, Counter[tuple[int, bool]]] = defaultdict(Counter)
    for tile, stack in learned.items():
        stand(zip(names, stack), tile, main)
    for cell, pairs in main.items():
        found.setdefault(cell, pairs)
    for first, frames in animations:
        for frame in frames:
            if first in found:
                found.setdefault(frame, found[first])
    half = cells // columns // 2
    for cell in range(1, cells):
        row, col = divmod(cell, columns)
        if cell not in found and col < 2 * GBA_ROW and half:
            tile = row % half * GBA_ROW + col % GBA_ROW
            if tile < GBA_ROW * GBA_ROW:
                found[cell] = Counter({(tile, col >= GBA_ROW): 1})
    return {
        cell: [pair for pair, _ in n.most_common(MOST_TILES)]
        for cell, n in found.items()
    }


def sheet(gba_dir: Path, tileset: int) -> Image.Image:
    return Image.open(gba_dir / "tilesets" / f"{tileset}.png").convert("RGBA")


def same_drawing(base: np.ndarray, variant: np.ndarray, tile: int) -> bool:
    """Whether ``tile`` is one drawing in two sets of colours: each colour of the one sheet stands
    for one of the other, there and back, in the background and the foreground."""
    for cell in (tile, FOREGROUND_CELL + tile):
        a, b = cell_of(base, cell), cell_of(variant, cell)
        seen = a[..., 3] >= OPAQUE
        if (seen != (b[..., 3] >= OPAQUE)).any():
            return False
        pairs = np.unique(np.concatenate([a[seen, :3], b[seen, :3]], 1), axis=0)
        if any(len(np.unique(p, axis=0)) < len(pairs) for p in np.hsplit(pairs, 2)):
            return False
    return True


def by_number(
    table: soc_floor.TileTable, main: soc_floor.TileTable, tileset: int, gba_dir: Path
) -> list[int]:
    """Draws every tile of the floor's ``table`` (its look match) that is the main game's own tile
    in other colours as FF1 PR's maps draw that tile (``main``); the collision stays the look
    match's. Returns the tiles whose picture that changes."""
    base = MADE_FROM.get(tileset)
    if base is None:
        return []
    if table.schema.tiles != main.schema.tiles:
        raise ValueError(f"tileset {tileset}: drawn in another place than its own")
    n = len(table.schema.tiles)
    old, new = (np.asarray(sheet(gba_dir, t)) for t in (base, tileset))
    changed = []
    for tile, stack in sorted(table.stacks.items()):
        own = main.stacks.get(tile)
        if own is None or own[:n] == stack[:n] or not same_drawing(old, new, tile):
            continue
        table.stacks[tile] = (*own[:n], *stack[n:])
        changed.append(tile)
    return changed


def tile_layers(
    layers: Iterable[dict[str, Any]], skip: str = "Water"
) -> list[tuple[str, list[int]]]:
    """The drawn layers of a tilemap, groups opened, those of the moving water left out: their
    tiles are masks and ripples, not a picture of the tile."""
    out: list[tuple[str, list[int]]] = []
    for lay in layers:
        if isinstance(lay.get("data"), list) and skip not in lay["name"]:
            out.append((lay["name"], lay["data"]))
        out += tile_layers(lay.get("layers", []), skip)
    return out


def apply(
    export: Path,
    mod: ModWriter,
    game: Path | None,
    gba_dir: Path | None,
    gba: dict[str, Any],
    gba_id: int,
    group: str,
    group_dir: str,
    tilemap: dict[str, Any],
    learned: Mapping[int, tuple[int, ...]],
    names: tuple[str, ...],
) -> bool:
    """Points the floor's tilemap at a copy of its atlas in Dawn of Souls' colours for it; False when
    the floor has none, or without the game or the ROM's extract: it then keeps FF1 PR's colours."""
    tileset = int(Path(gba["tileset"]).stem)
    base = MADE_FROM.get(tileset)
    if base is None or game is None or gba_dir is None:
        return False
    sheet_of = tilemap["tilesets"][0]
    texture = Path(sheet_of["image"]).stem
    atlas = soc_recolour.bundle_atlas(game, group, texture)
    turned = atlas.convert("RGBA").transpose(Image.FLIP_TOP_BOTTOM)
    columns = turned.width // TILE_PX
    uses = uses_of(
        tile_layers(tilemap["layers"]),
        gba["tiles"],
        learned,
        names,
        sheet_of.get("firstgid", FIRST_GID),
        columns * (turned.height // TILE_PX),
        columns,
        [
            (t["id"], [f["tileid"] for f in t["animation"]])
            for t in sheet_of.get("tiles", [])
            if "animation" in t
        ],
    )
    picture = carry(turned, sheet(gba_dir, base), sheet(gba_dir, tileset), uses)
    pixels = np.asarray(picture).copy()
    originals = [np.asarray(sheet(gba_dir, t)) for t in (base, tileset)]
    beds = soc_watercolour.keep(
        pixels, np.asarray(turned), *originals, tilemap, gba["tiles"]
    )
    picture = Image.fromarray(pixels, "RGBA")
    name = f"{texture}_soc{gba_id:02x}"
    soc_recolour.put_texture(
        export, mod, group, group_dir, name, picture.transpose(Image.FLIP_TOP_BOTTOM)
    )
    sheet_of["image"] = f"{name}.png"
    sheet_of["name"] = name
    log.info(
        "map %02x: %s in the colours Dawn of Souls gives tileset %d (made from its %d),"
        " FF1 PR's own water kept over %d beds",
        gba_id,
        texture,
        tileset,
        base,
        beds,
    )
    return True
