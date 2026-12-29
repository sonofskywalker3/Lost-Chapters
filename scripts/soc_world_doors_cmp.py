"""Compare Soul of Chaos's world-map doors with Dawn of Souls' world map, by data.

For each door cell (the cell above each entrance's exit to the world) the original draws a background
tile with a foreground over it. The rule this checks, from the lost-DLC bar (a tile FF1 PR has a
repaint of is drawn with FF1 PR's picture; only art it lacks comes from the ROM):

- **peers**: the other cells of the original's world with the door's whole tile (background and
  foreground); when it has none, those whose foreground has the same pixels as the door's.
  FF1 PR's base world draws each of them with some picture (its ground and upper tiles); the door must
  carry the picture most of them carry (one peer with an extra tile, the Cavern of Earth's pond edge,
  is not the norm). When the door's background is the peers' too, its bottom tile must be theirs; when
  it differs (Whisperwind's mouth over the river, the peers' over grass), the bottom must be a
  see-through tile, so that FF1 PR's own water shows under the picture.
- **no peers**: the door's art is the ROM's own (Lifespring's bubble); its picture must be a tile the
  base world never uses (the pasted art, compared pixel by pixel by the C29/C90 check).
- **everything else**: every other cell of the tilemap, attribute and transportation layers identical
  to FF1 PR's base world.
- **See Map's three copies of the world** (``soc_see_map``): the built world's tiles at the doors, on its
  atlas; every other cell the copy's own. A copy the build lacks, and an atlas that is no file of the
  copies' group, are differences too.

usage: soc_world_doors_cmp.py --export <Magicite export> --gba <ROM extract> --built <mod folder>
       [--game <game folder>] [--plant]
``--game`` reads the world atlas to test see-through bottoms; ``--plant`` changes one plain cell and a
door's picture before comparing, and must be reported.
"""

from __future__ import annotations

import argparse
import collections
import json
import logging
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops
from soc_modwriter import mod_files

log = logging.getLogger("soc_world_doors_cmp")

WORLD_GBA = "maps/00.json"
WORLD_RES = "map_10010/Assets/GameAssets/Serial/Res/Map/Map_10010/Map_10010"
SEE_MAP_RES = "map_00000/Assets/GameAssets/Serial/Res/Map/Map_00000"
SEE_MAPS = ("Map_00000_1", "Map_00000_2", "Map_00000_3")
TILEMAP_FILE = "tilemap.json"
LAYER_FILES = ("tilemap", "attribute", "transportation")
BOTTOM, GROUND, UPPER = "BottomLayer", "GroundLayer", "UpperLayer"
PICTURE = (GROUND, UPPER)
BACKGROUND, FOREGROUND = 0, 1  # the GBA map's two drawn layers
SOC_MAPS = range(0x78, 0xD4)  # Soul of Chaos's GBA maps
TILE = 16
EMPTY_GID = 0
Cell = tuple[int, int]


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def flat_layers(layers: list[dict[str, Any]]) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for layer in layers:
        if "data" in layer:
            out[layer["name"]] = layer["data"]
        out.update(flat_layers(layer.get("layers", [])))
    return out


def door_cells(gba_maps: list[dict[str, Any]]) -> list[Cell]:
    """The world cells Soul of Chaos's entrances lead out below: one door each, sorted."""
    doors = {
        (e["to_x"], e["to_y"] - 1)
        for m in gba_maps
        for e in m.get("exits", [])
        if e["to_map"] == 0
    }
    return sorted(doors)


def same_foreground(sheet: Image.Image, a: int, b: int) -> bool:
    cols = sheet.width // TILE

    def cut(k: int) -> Image.Image:
        x, y = (k % cols) * TILE, (k // cols) * TILE
        return sheet.crop((x, y, x + TILE, y + TILE))

    return a == b or ImageChops.difference(cut(a), cut(b)).getbbox() is None


def compare(
    gba_world: dict[str, Any],
    sheet: Image.Image,
    doors: list[Cell],
    base: dict[str, dict[str, list[int]]],
    built: dict[str, dict[str, list[int]]],
    width: int,
    see_through: set[int] | None = None,
) -> tuple[list[str], list[str]]:
    """(problems, notes). ``base``/``built``: layer file -> layer name -> data."""
    problems: list[str] = []
    notes: list[str] = []
    gw = gba_world["width"]
    bg_l = gba_world["layers"][BACKGROUND]["tiles"]
    fg_l = gba_world["layers"][FOREGROUND]["tiles"]
    tm_base, tm_built = base["tilemap"], built["tilemap"]
    used = {g for data in tm_base.values() for g in data}
    for door in doors:
        gi = door[1] * gw + door[0]
        bg, fg = bg_l[gi], fg_l[gi]
        i = door[1] * width + door[0]
        pic = tuple(tm_built[n][i] for n in PICTURE)
        by_fg = [
            (j % gw, j // gw)
            for j, k in enumerate(fg_l)
            if j != gi
            and (j % gw, j // gw) not in doors
            and k >= 0
            and same_foreground(sheet, k, fg)
        ]
        # the whole tile where the original has it elsewhere; else its foreground over another ground
        whole = [c for c in by_fg if bg_l[c[1] * gw + c[0]] == bg]
        peers = whole or by_fg
        if not peers:
            if pic[0] in used or pic[0] <= EMPTY_GID + 1:
                problems.append(
                    f"door {door}: the original's own art (no peer), but the picture {pic} "
                    "is not a pasted tile"
                )
            else:
                notes.append(f"door {door}: ROM art, picture {pic} (pasted tile)")
            continue
        kinds = collections.Counter(
            tuple(tm_base[n][c[1] * width + c[0]] for n in PICTURE) for c in peers
        )
        want, count = kinds.most_common(1)[0]
        notes.append(
            f"door {door}: GBA ({bg},{fg}), {len(peers)} peers drawn {dict(kinds)}; built {pic}"
        )
        if pic != want:
            problems.append(
                f"door {door}: picture {pic}, FF1 PR draws {want} on {count} of its "
                f"{len(peers)} peers"
            )
        peer_bg = {bg_l[c[1] * gw + c[0]] for c in peers}
        bottom = tm_built[BOTTOM][i]
        if whole:
            want_bottom = {tm_base[BOTTOM][c[1] * width + c[0]] for c in peers}
            if bottom not in want_bottom:
                problems.append(
                    f"door {door}: bottom {bottom}, the peers' is {want_bottom}"
                )
        elif see_through is not None and bottom not in see_through:
            problems.append(
                f"door {door}: the original's background ({bg}) is not the peers' "
                f"{peer_bg}, so the bottom must be see-through; {bottom} is not"
            )
        elif see_through is None:
            notes.append(f"door {door}: see-through bottom not tested (no --game)")
    for name in LAYER_FILES:
        for layer, data in base[name].items():
            got = built[name].get(layer)
            if got is None:
                problems.append(f"{name}/{layer}: missing from the build")
                continue
            for j, (a, b) in enumerate(zip(data, got, strict=True)):
                if a != b and (j % width, j // width) not in doors:
                    problems.append(
                        f"{name}/{layer} ({j % width},{j // width}): {a} -> {b}, not a door"
                    )
    return problems, notes


def compare_copy(
    name: str,
    base: dict[str, Any],
    built: dict[str, Any],
    world: dict[str, Any],
    doors: list[Cell],
) -> list[str]:
    """What is wrong on one of See Map's copies of the world: ``base`` the game's, ``built`` the mod's,
    ``world`` the built world map."""
    out = []
    atlas, want = (m["tilesets"][0]["image"] for m in (built, world))
    if atlas != want:
        out.append(f"{name}: drawn from {atlas}, the world from {want}")
    own, got, field = (flat_layers(m["layers"]) for m in (base, built, world))
    width = world["width"]
    at_doors = set()
    for layer, data in own.items():
        if layer not in got:
            out.append(f"{name}/{layer}: missing from the build")
            continue
        for i, gid in enumerate(data):
            cell = (i % width, i // width)
            right = field[layer][i] if cell in doors else gid
            if cell in doors:
                at_doors.add(right - 1)  # a tile's id is its gid less the first gid, 1
            if got[layer][i] != right:
                out.append(f"{name}/{layer} {cell}: {got[layer][i]}, not {right}")
    moves, now, there = (
        {t["id"]: t for t in m["tilesets"][0].get("tiles", [])}
        for m in (base, built, world)
    )
    wanted = {i: t for i, t in there.items() if i in at_doors} | moves
    out += [
        f"{name}: tile {i} moves as {now.get(i)}, not {wanted.get(i)}"
        for i in sorted(wanted.keys() | now.keys())
        if now.get(i) != wanted.get(i)
    ]
    return out


def see_map_problems(
    export: Path, built: Path, world: dict[str, Any], doors: list[Cell]
) -> list[str]:
    """What is wrong on See Map's copies of the world in the ``built`` files, their atlas file included:
    the mod's own, or else the game's."""
    out = []
    for name in SEE_MAPS:
        tilemap = built / SEE_MAP_RES / name / TILEMAP_FILE
        if not tilemap.is_file():
            out.append(f"{name}: the build has no such copy of the world for See Map")
            continue
        base, got = _read(export / SEE_MAP_RES / name / TILEMAP_FILE), _read(tilemap)
        out += compare_copy(name, base, got, world, doors)
        atlas = got["tilesets"][0]["image"]
        if not any((root / SEE_MAP_RES / atlas).is_file() for root in (built, export)):
            out.append(f"{name}: its picture file {SEE_MAP_RES}/{atlas} is missing")
    return out


def transparent_gids(atlas: Image.Image) -> set[int]:
    """Gids (first gid 1) of the fully see-through tiles of a PR atlas as UnityPy reads it."""
    img = atlas.convert("RGBA").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    cols = img.width // TILE
    out = set()
    for k in range(cols * (img.height // TILE)):
        x, y = (k % cols) * TILE, (k // cols) * TILE
        if img.crop((x, y, x + TILE, y + TILE)).getextrema()[3][1] == 0:
            out.add(k + 1)
    return out


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--export", type=Path, required=True)
    ap.add_argument("--gba", type=Path, required=True)
    ap.add_argument("--built", type=mod_files, required=True)
    ap.add_argument("--game", type=Path)
    ap.add_argument("--plant", action="store_true")
    a = ap.parse_args()
    gba_world = _read(a.gba / WORLD_GBA)
    tileset = _read(a.gba / gba_world["tileset"])
    sheet = Image.open(a.gba / "tilesets" / tileset["image"]).convert("RGBA")
    maps = [_read(p) for p in sorted((a.gba / "maps").glob("*.json")) if p.stem != "00"]
    # the maps folder also holds files that are not maps (no id)
    doors = door_cells([m for m in maps if m.get("id") in SOC_MAPS])
    base = {
        n: flat_layers(_read(a.export / WORLD_RES / f"{n}.json")["layers"])
        for n in LAYER_FILES
    }
    built_tm = _read(a.built / WORLD_RES / TILEMAP_FILE)
    built = {
        n: flat_layers(_read(a.built / WORLD_RES / f"{n}.json")["layers"])
        for n in LAYER_FILES
    }
    width = built_tm["width"]
    if a.plant:
        built["tilemap"][BOTTOM][10 * width + 10] += 1
        d = doors[-1]
        built["tilemap"][GROUND][d[1] * width + d[0]] = EMPTY_GID + 1
        log.info("planted: (10,10) bottom changed, door %s picture removed", d)
    see = None
    if a.game is not None:
        sys.path.insert(0, str(Path(__file__).parent))
        import soc_recolour

        atlas = soc_recolour.bundle_atlas(a.game, "map_10010", "Map_10010")
        see = transparent_gids(atlas) if atlas is not None else None
    problems, notes = compare(gba_world, sheet, doors, base, built, width, see)
    problems += see_map_problems(a.export, a.built, built_tm, doors)
    for n in notes:
        log.info("%s", n)
    for p in problems:
        log.info("DIFFERENT: %s", p)
    log.info(
        "%d doors, %d problems%s",
        len(doors),
        len(problems),
        " (planted)" if a.plant else "",
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
