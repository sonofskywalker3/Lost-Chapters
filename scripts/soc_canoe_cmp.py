"""Compare a build's canoe floors (visits.json ``canoe_floors``) with Dawn of Souls' ROM.

Reads each canoe floor's grid straight from the ROM (``legacy.ff1.maps``, not the extract the builder used)
and applies the original's rule as its code reads it: 0x7B a cell whose tile's terrain byte is 0x13
(0x0805A0D0-0x0805A0F4: tile id 0x0806858D, then the tile's property 0x080692CD, low byte); 0xAE a cell whose
tile id is 0x01, 0x12 or 0x13 (0x0805A13C-0x0805A15A); 0xA1 every cell (0x0805A104-0x0805A11C). Every
difference is listed by cell; ``--plant`` flips one built cell first, to show the comparison can fail.

    uv run python scripts/soc_canoe_cmp.py <build out> --rom <the ROM it was built from> [--plant 903:5,7]
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from legacy.common.binary import Rom
from legacy.ff1 import maps, tilesets
from legacy.ff1.regions import open_rom

LOG = logging.getLogger("soc_canoe_cmp")
PR_MAP_OFFSET = 780  # PR map = 780 + GBA map (soc_dungeon.pr_map_id)
VISITS = "visits.json"
CANOE, FOOT = "c", "."
TERRAIN_7B, TILES_AE = 0x13, frozenset({0x01, 0x12, 0x13})
MAP_7B, MAP_AE, MAP_A1 = 0x7B, 0xAE, 0xA1
FLOORS = (MAP_7B, MAP_AE, MAP_A1)


def rom_grid(rom: Rom, map_id: int) -> tuple[int, list[int], list[int]]:
    """(width, tile ids, terrain bytes) of a map, read from the ROM."""
    header = maps.read_header(rom, map_id)
    width, _height, tiles = maps.read_grid(rom, header.grid_offset)
    props = tilesets.read_tileset(rom, header.tileset).properties
    return width, tiles, [props[t % len(props)] & 0xFF for t in tiles]


def original_cells(map_id: int, tiles: list[int], terrain: list[int]) -> str:
    """The original's canoe cells, one character a cell."""
    if map_id == MAP_A1:
        return CANOE * len(tiles)
    if map_id == MAP_7B:
        return "".join(CANOE if t == TERRAIN_7B else FOOT for t in terrain)
    if map_id == MAP_AE:
        return "".join(CANOE if t in TILES_AE else FOOT for t in tiles)
    raise ValueError(f"map {map_id:02x} is not a canoe floor")


def differences(
    map_id: int, width: int, original: str, built: dict | None
) -> list[str]:
    """Each way the built entry differs from the original's cells."""
    pr = map_id + PR_MAP_OFFSET
    if built is None:
        return [f"{pr} (0x{map_id:02X}): no canoe_floors entry"]
    out = []
    if built.get("width") != width:
        out.append(f"{pr}: width {built.get('width')}, original {width}")
    cells = built.get("cells", "")
    if len(cells) != len(original):
        out.append(f"{pr}: {len(cells)} cells, original {len(original)}")
    for i, (a, b) in enumerate(zip(original, cells, strict=False)):
        if a != b:
            out.append(
                f"{pr} cell {i % width},{i // width}: original {a!r}, built {b!r}"
            )
    return out


def plant(entry: dict, x: int, y: int) -> None:
    """Flip one built cell (a fault the comparison must report)."""
    i = y * entry["width"] + x
    c = entry["cells"]
    entry["cells"] = c[:i] + (FOOT if c[i] == CANOE else CANOE) + c[i + 1 :]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "build", type=Path, help="the build's output folder (holds visits.json)"
    )
    ap.add_argument("--rom", type=Path, required=True)
    ap.add_argument("--plant", help="PRMAP:X,Y: flip that built cell first")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    visits = next(args.build.rglob(VISITS), None)
    if visits is None:
        LOG.error("no %s under %s", VISITS, args.build)
        return 2
    built = json.loads(visits.read_text(encoding="utf-8")).get("canoe_floors", {})
    if args.plant:
        m, xy = args.plant.split(":")
        x, y = (int(v) for v in xy.split(","))
        plant(built[m], x, y)
        LOG.info("planted: %s cell %d,%d flipped", m, x, y)
    rom = open_rom(args.rom)
    found = []
    for map_id in FLOORS:
        width, tiles, terrain = rom_grid(rom, map_id)
        original = original_cells(map_id, tiles, terrain)
        diff = differences(
            map_id, width, original, built.get(str(map_id + PR_MAP_OFFSET))
        )
        LOG.info(
            "%d (0x%02X): original %d canoe cells of %d, built %s; %d differences",
            map_id + PR_MAP_OFFSET,
            map_id,
            original.count(CANOE),
            len(original),
            built.get(str(map_id + PR_MAP_OFFSET), {}).get("cells", "").count(CANOE),
            len(diff),
        )
        found += diff
    extra = set(built) - {str(m + PR_MAP_OFFSET) for m in FLOORS}
    found += [
        f"{m}: built as a canoe floor, not one in the original" for m in sorted(extra)
    ]
    for line in found:
        LOG.info("  %s", line)
    LOG.info("%s", "SAME" if not found else f"DIFFERENT: {len(found)}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
