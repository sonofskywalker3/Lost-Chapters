"""Tiles of a base tileset that FF1 PR's own maps never use, found by their place in its atlas.

FF1 Pixel Remaster repainted each GBA tileset whole, and most of its atlases keep the GBA's tile
order: tile ``t`` sits 16 to a row in the left of the atlas, with its other layers' pictures a fixed
step away (the next 16 columns, the atlas's second half). ``soc_tilesets`` learns a tile's PR cell
stack from the base maps, so a tile only Soul of Chaos's floors use (a cave's rounded inner corner,
a rug's middle) had none and was drawn as a stand-in. Here such a tile gets the stack the atlas
order gives it: the layer pattern of the learned tiles that block the same edges, kept only where
the atlas has a picture in every cell the pattern names.
"""

from __future__ import annotations

import collections
import json
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import soc_floor
from PIL import Image

log = logging.getLogger("soc_layout")

GBA_ROW = 16  # GBA tiles to an atlas row
TILE_PX = 16
GID_FLAGS = 0xE0000000  # Tiled's flip bits
NO_TILE = frozenset({0, 1})  # no tile, and the see-through first tile of every atlas
LAYOUT_SHARE = (
    0.5  # an atlas keeps the GBA order when at least this share of learned tiles do
)
FIRST_GID = 1
OUTSIDE_TILE = 0

Pattern = tuple[
    tuple[bool, int], ...
]  # per layer: (relative to the tile's cell?, step or value)
Key = tuple[frozenset[str], bool]


def cell_of(tile: int, columns: int) -> int:
    """The atlas cell of GBA tile ``tile`` in an atlas ``columns`` wide that keeps the GBA order."""
    return (tile // GBA_ROW) * columns + tile % GBA_ROW


def steps(tilecount: int) -> frozenset[int]:
    """How far from a tile's own cell its other layers' pictures may be."""
    half = tilecount // 2
    return frozenset({0, GBA_ROW, half, half + GBA_ROW})


def pattern_of(
    stack: soc_floor.Stack, tile: int, n_tiles: int, columns: int, tilecount: int
) -> Pattern | None:
    """The stack as steps from the tile's own cell; None when no layer draws that cell."""
    base = cell_of(tile, columns) + FIRST_GID
    allowed = steps(tilecount)
    out: list[tuple[bool, int]] = []
    for k, value in enumerate(stack):
        gid = value & ~GID_FLAGS
        relative = (
            k < n_tiles
            and value == gid
            and gid not in NO_TILE
            and gid - base in allowed
        )
        out.append((True, gid - base) if relative else (False, value))
    return tuple(out) if (True, 0) in out else None


def key_of(tileset: dict[str, Any], tile: int) -> Key:
    row = tileset["tiles"][tile]
    return (frozenset(row.get("blocked_edges", [])), bool(row.get("room", False)))


def extend(
    table: soc_floor.TileTable,
    tileset: dict[str, Any],
    columns: int,
    tilecount: int,
    drawn: Callable[[int], bool] | None = None,
    skip: Iterable[int] = (),
    alike: dict[int, int] | None = None,
    closest: dict[int, int] | None = None,
) -> list[int]:
    """Adds to ``table`` a stack for each GBA tile of ``tileset`` it lacks, where the atlas keeps
    the GBA order; returns the tiles added. ``drawn(cell)`` says whether the atlas has a picture
    in a cell (None: not checked, for a build without the game's bundles). ``alike`` names, for
    the tiles wanted, the learned tile each looks most like: only those tiles are added, and one
    whose look-alike is not drawn from its own cell (a town's water, drawn by the water layer)
    takes the look-alike's stack. A wanted tile the atlas order gives nothing for (another order,
    no picture in its cell) is drawn as its look-alike too, and noted in ``closest``: the closest
    tile FF1 PR has, not its picture of that tile."""
    n_tiles = len(table.schema.tiles)
    votes: dict[Key, collections.Counter[Pattern]] = collections.defaultdict(
        collections.Counter
    )
    patterns: dict[int, Pattern | None] = {}
    known = [t for t in table.stacks if t != OUTSIDE_TILE and t < len(tileset["tiles"])]
    for tile in known:
        pattern = pattern_of(table.stacks[tile], tile, n_tiles, columns, tilecount)
        patterns[tile] = pattern
        if pattern is not None:
            votes[key_of(tileset, tile)][pattern] += 1
    kept = sum(1 for p in patterns.values() if p is not None)
    in_order = bool(known) and kept / len(known) >= LAYOUT_SHARE
    left_out = set(skip) | {OUTSIDE_TILE}
    wanted = range(len(tileset["tiles"])) if alike is None else sorted(alike)
    added: list[int] = []
    for tile in wanted:
        if tile in patterns or tile in table.stacks or tile in left_out:
            continue
        twin = None if alike is None else alike[tile]
        if twin is not None and patterns.get(twin, ()) is None:
            table.stacks[tile] = table.stacks[twin]
            added.append(tile)
            if closest is not None:
                closest[tile] = twin
            continue
        base = cell_of(tile, columns)
        for pattern, _ in (
            votes[key_of(tileset, tile)].most_common() if in_order else ()
        ):
            cells = [base + step for relative, step in pattern if relative]
            if drawn is None or all(drawn(c) for c in cells):
                table.stacks[tile] = tuple(
                    base + FIRST_GID + step if relative else step
                    for relative, step in pattern
                )
                added.append(tile)
                break
        else:
            if twin is not None:
                table.stacks[tile] = table.stacks[twin]
                added.append(tile)
                if closest is not None:
                    closest[tile] = twin
    return added


@dataclass(frozen=True)
class Ordered:
    """A tileset whose atlas keeps the GBA order while FF1 PR's own map of the place is not
    Dawn of Souls' cell for cell, so what it learns draws other pictures."""

    keep: frozenset[int]  # learned stacks kept: the outside
    no_ceil: frozenset[
        int
    ]  # the picture for the tile's ceiling layer is another thing's: its upper cell only


# Caravan (map_20140): 65% of cells agree with Dawn of Souls' Caravan; PR's palms stand a row lower
# there, in grass, so the desert 0x8B learned grass squares round its palms. In the atlas each GBA
# tile's own cell holds PR's repaint of it (palms, palm grove, dunes, grass and water edges, the
# sign), checked tile by tile beside the ROM's (2026-12-01, FF1 PR 1.2.1.0). A lone palm's canopy
# (135, 150-152) is whole on the upper cells; half the atlas on, where the ceiling layer's repeat of
# it belongs, PR has grass edges (seen 2026-12-22: without the upper cells the palms were cut square).
# The pond's tiles are the ROM's in the end (soc_dungeon.ROM_TILES).
ORDERED: dict[int, Ordered] = {
    43: Ordered(
        keep=frozenset({OUTSIDE_TILE}),
        no_ceil=frozenset({135, 150, 151, 152, 166}),
    ),
}
GROUND, UPPER = "GroundLayer", "UpperLayer"
CEIL = "CeilLayer"


def from_order(
    table: soc_floor.TileTable,
    order: Ordered,
    tiles: Iterable[int],
    foreground: Callable[[int], bool],
    columns: int,
    tilecount: int,
    drawn: Callable[[int], bool] | None = None,
) -> list[int]:
    """Each of ``tiles`` (but ``order.keep``) drawn from its own atlas cell: the bottom layer that
    cell, the ground layer its picture half the atlas on, and where the original draws a
    foreground over the tile (``foreground``) the upper and ceiling layers 16 cells on. Other
    layers and the collision are the outside tile's (the floor's collision is fitted to the GBA's
    later). Returns the tiles drawn so."""
    names = table.schema.tiles
    base = table.stacks.get(OUTSIDE_TILE)
    if base is None:
        return []
    half = tilecount // 2
    offsets = {names[0]: 0, GROUND: half, UPPER: GBA_ROW, CEIL: half + GBA_ROW}
    upper_layers = (UPPER, CEIL)
    changed: list[int] = []
    for tile in sorted(set(tiles) - order.keep):
        cell = cell_of(tile, columns)
        if drawn is not None and not drawn(cell):
            continue
        with_upper = foreground(tile)
        stack = list(base)
        for k, name in enumerate(names):
            if name not in offsets:
                continue
            if (name in upper_layers and not with_upper) or (
                name == CEIL and tile in order.no_ceil
            ):
                stack[k] = FIRST_GID
                continue
            target = cell + offsets[name]
            ok = k == 0 or drawn is None or drawn(target)
            stack[k] = target + FIRST_GID if ok else FIRST_GID
        tail = table.stacks.get(tile, base)[len(names) :]
        table.stacks[tile] = (*stack[: len(names)], *tail)
        changed.append(tile)
    return changed


def foreground_of(gba_dir: Path, tileset: dict[str, Any]) -> Callable[[int], bool]:
    """Whether the original draws a foreground picture over GBA tile ``t`` (its sheet's cell
    ``foreground_first_cell + t`` is not empty)."""
    sheet = Image.open(gba_dir / "tilesets" / tileset["image"]).convert("RGBA")
    cols = sheet.width // TILE_PX
    first = tileset["foreground_first_cell"]

    def has(tile: int) -> bool:
        k = first + tile
        x, y = (k % cols) * TILE_PX, (k // cols) * TILE_PX
        return sheet.crop((x, y, x + TILE_PX, y + TILE_PX)).getextrema()[3][1] > 0

    return has


def atlas_of(
    learned: Any,
    tileset_id: int,
    source: Any,
    export: Path,
    gba_dir: Path,
    game: Path | None,
) -> tuple[dict[str, Any], int, int, Callable[[int], bool] | None]:
    """The GBA tileset, and the learned template's atlas: its columns, its cell count, and
    whether a cell has a picture (None without the player's game)."""
    import soc_recolour
    import soc_tilesets

    tileset = json.loads(
        (gba_dir / "tilesets" / f"{tileset_id}.json").read_text(encoding="utf-8")
    )
    template = soc_tilesets.res(export, source.group) / learned.template
    sheet = json.loads((template / "tilemap.json").read_text(encoding="utf-8"))[
        "tilesets"
    ][0]
    columns, tilecount = sheet["columns"], sheet["tilecount"]
    drawn = None
    if game is not None:
        atlas = soc_recolour.bundle_atlas(game, source.group, Path(sheet["image"]).stem)
        # as UnityPy reads it the atlas is upside down to the tilemap (soc_recolour)
        alpha = atlas.convert("RGBA").transpose(Image.FLIP_TOP_BOTTOM).getchannel("A")

        def drawn(cell: int) -> bool:
            x, y = (cell % columns) * TILE_PX, (cell // columns) * TILE_PX
            box = (x, y, x + TILE_PX, y + TILE_PX)
            return cell < tilecount and alpha.crop(box).getextrema()[1] > 0

    return tileset, columns, tilecount, drawn


def reorder(
    learned: Any,
    tileset_id: int,
    source: Any,
    export: Path,
    gba_dir: Path,
    game: Path | None,
    floors: list[dict[str, Any]],
) -> list[int]:
    """``from_order`` for a tileset in ``ORDERED``: every tile its own Soul of Chaos ``floors``
    use (only those were looked at; other floors' look match keeps the learned stacks of the
    rest). Run before the tileset's tiles are offered to that look match."""
    order = ORDERED.get(tileset_id)
    if order is None:
        return []
    tileset, columns, tilecount, drawn = atlas_of(
        learned, tileset_id, source, export, gba_dir, game
    )
    tiles = {t for gba in floors for t in gba["tiles"]}
    tiles &= set(range(len(tileset["tiles"])))
    changed = from_order(
        learned.table,
        order,
        tiles,
        foreground_of(gba_dir, tileset),
        columns,
        tilecount,
        drawn,
    )
    log.info(
        "%s: %d GBA tiles drawn from their own atlas cells (the base map is laid out "
        "otherwise)",
        source.group,
        len(changed),
    )
    return changed


# GBA tileset -> {tile: (twin, under)}: the tile drawn from its own atlas cell in the layer pattern of
# ``twin`` (a learned tile of the same row), with ``under``'s bottom layer beneath where its own is
# empty. 0xA7's railing top 141: FF1 PR's repaint is the ledge with nothing above it (as its 143),
# where Dawn of Souls has the blue floor of the tile above (80). The others are tiles no base map uses,
# drawn from their ground cell alone while the thing on it stands in the atlas's cells for the upper
# layers (looked at beside the ROM's, 2026-12-22, FF1 PR 1.2.1.0): Elfheim's desks (2 and 4 the right
# halves) and the chair backs behind them (5-8, 0x9D), Earth Cave's boulder tops 252 and 253 (0xB8),
# the Waterfall's stone 62 and rock edge 87 (0xB5).
DESK, CAVE_FRONT, FALLS_FRONT = 1, 135, 88
OWN_OVER: dict[int, dict[int, tuple[int, int]]] = {
    1: {t: (CAVE_FRONT, CAVE_FRONT) for t in (252, 253)},
    5: {t: (DESK, DESK) for t in (2, 4, 5, 6, 7, 8)},
    28: {t: (FALLS_FRONT, FALLS_FRONT) for t in (62, 87)},
    33: {141: (143, 80)},
}


def by_hand(
    table: soc_floor.TileTable, tileset_id: int, columns: int, closest: dict[int, int]
) -> list[int]:
    """``OWN_OVER`` for one tileset, after ``extend``; returns the tiles set."""
    done: list[int] = []
    n = len(table.schema.tiles)
    for tile, (twin, under) in OWN_OVER.get(tileset_id, {}).items():
        if twin not in table.stacks or under not in table.stacks:
            continue
        shift = cell_of(tile, columns) - cell_of(twin, columns)
        own = [
            g if (g & ~GID_FLAGS) in NO_TILE else g + shift
            for g in table.stacks[twin][:n]
        ]
        if (own[0] & ~GID_FLAGS) in NO_TILE:
            own[0] = table.stacks[under][0]
        # the way is the tile's own: a twin inside a room would wall a corridor cell off
        walk = table.stacks.get(tile, table.stacks[twin])[n:]
        table.stacks[tile] = (*own, *walk)
        closest.pop(tile, None)
        done.append(tile)
    return done


def fill(
    learned: Any,
    tileset_id: int,
    source: Any,
    export: Path,
    gba_dir: Path,
    game: Path | None,
    floors: list[dict[str, Any]],
    pool: Any,
) -> list[int]:
    """``extend`` for one learned tileset (``soc_tilesets.Learned``) and the Soul of Chaos
    ``floors`` drawn with it, with the atlas read from the player's game when the build has it.
    ``pool`` holds the tileset's learned tiles' pictures (``soc_newtiles.Candidates``)."""
    import soc_newtiles

    looks: dict[int, Any] = {}
    sheet_gba = soc_newtiles.atlas(gba_dir, tileset_id)
    for gba in floors:
        for tile, look in soc_newtiles.tile_looks(gba, sheet_gba).items():
            if tile not in learned.table.stacks:
                looks.setdefault(tile, look)
    if not looks:
        return []
    alike = {t: pool.tiles[k] for t, (k, _) in soc_newtiles.match(looks, pool).items()}

    tileset, columns, tilecount, drawn = atlas_of(
        learned, tileset_id, source, export, gba_dir, game
    )
    added = extend(
        learned.table,
        tileset,
        columns,
        tilecount,
        drawn,
        skip=[tile for tile, _ in source.fallback],
        alike=alike,
        closest=learned.closest,
    )
    by_hand(learned.table, tileset_id, columns, learned.closest)
    if added:
        log.info(
            "%s: %d GBA tiles the base maps never use drawn from the atlas, %d of them as "
            "the closest tile it has: %s",
            source.group,
            len(added),
            len(learned.closest),
            sorted(learned.closest),
        )
    return added
