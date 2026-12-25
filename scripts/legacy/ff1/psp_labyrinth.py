"""The PSP-only dungeon (Labyrinth of Time): its map records and floor grids.

What is plain data, and is read here:

* the map table in ``BOOT.BIN``: 48-byte records, map id 0 upward; ids 0x00-0xD3 are the
  Advance maps and 0xD4-0x103 are the 48 records of the new dungeon. A record holds pointers to
  the grid file name, the message bundle name, the map name and the package that supplies the
  tile art, plus the tileset id (the same numbering as the Advance game's tileset table);
* the floor grids, stored inside the tileset packages they borrow art from
  (``MAP_<nn>_<nn>.PCK``): ``<NAME>_AMD.BIN`` is u32 zero, u16 width, u16 height, then one u16
  tile id per cell (the Advance layout); ``<NAME>_OUT.ACD`` / ``.ACT`` (and ``_IN`` for maps with
  rooms) are grids of the same size holding object numbers drawn over the floor;
* the package's ``<PKG>_ATT.BIN``: 256 u16 property words, one per tile id, the Advance layout
  (low byte tile type, bits 0x1000/0x2000/0x4000/0x8000 blocked right/left/bottom/top);
* tile art: ``0<PKG>.GIM`` is a 512x512 sheet of 32x32 tiles, tile id -> cell (id & 15, id >> 4).

What is not data: see ``CODE_DRIVEN``. The puzzles of the floors are event scripts using
commands the Advance game does not have, and the timer, the sealed abilities and the choice of
superboss row are native code; none of that is decoded.
"""

from __future__ import annotations

import logging
import re
import struct
from dataclasses import dataclass
from typing import Any

from PIL import Image

from legacy.common.errors import FormatError

from . import psp_gfx
from .psp_archive import Dpk

log = logging.getLogger(__name__)

# ELF32 header and program header fields (System V ABI).
ELF_PHOFF_OFFSET = 28
ELF_PHNUM_OFFSET = 44
ELF_PH_BYTES = 32
ELF_PT_LOAD = 1
# Found by following the pointers to the grid file names; record 0 is the world map and the
# records run up to a table of unrelated numbers.
MAP_TABLE = 0x14C374
MAP_RECORD_BYTES = 48
MAP_COUNT = 260
FIRST_LABYRINTH_MAP = 0xD4
MAX_NAME_BYTES = 40
GRID_HEADER_BYTES = 8
GRID_SUFFIX = "_AMD.BIN"
OVERLAY_SUFFIXES = (
    ("_OUT.ACD", "objects_out_acd"),
    ("_OUT.ACT", "objects_out_act"),
    ("_IN.ACD", "objects_in_acd"),
    ("_IN.ACT", "objects_in_act"),
)
PROPERTY_SUFFIX = "_ATT.BIN"
PROPERTY_COUNT = 256
MAP_PACKAGE_PREFIX = "MAP_"
PACKAGE_SUFFIX = ".PCK"
LABYRINTH_GRID = re.compile(r"^EX_MAP\d{3}(_\d)?_AMD\.BIN$")
TILE_SHEET_PREFIX = "0"
PICTURE_SUFFIX = ".GIM"
PSP_TILE_SIZE = 32
SHEET_COLUMNS = 16
TILE_ID_MASK = 0xFF

CODE_DRIVEN: tuple[str, ...] = (
    "Floor puzzles (about 30): event scripts in BOOT.BIN using PSP-only commands 0xB0-0xF3.",
    "Order and choice of floors, the blue and red seals: script and native code, no table.",
    "Time limit, time bought by sealing abilities, the miasma after time runs out: native code.",
    "Which of the eight superboss rows is fought: computed; formations 0x260-0x267 hold one each.",
    "Exits, NPC and object placement on the floors: set up by the floor's event script.",
    "Which formations a floor draws from: no table found (0x200-0x25F are six blocks of sixteen).",
)


@dataclass(frozen=True)
class ElfImage:
    """Maps addresses of the loaded executable back to file offsets."""

    data: bytes
    address: int
    offset: int
    size: int

    @classmethod
    def parse(cls, data: bytes) -> ElfImage:
        phoff = struct.unpack_from("<I", data, ELF_PHOFF_OFFSET)[0]
        phnum = struct.unpack_from("<H", data, ELF_PHNUM_OFFSET)[0]
        for index in range(phnum):
            kind, offset, address, _phys, size = struct.unpack_from(
                "<5I", data, phoff + ELF_PH_BYTES * index
            )
            if kind == ELF_PT_LOAD:
                return cls(data, address, offset, size)
        raise FormatError("executable has no loadable segment")

    def string_at(self, address: int) -> str | None:
        """Read a NUL-terminated ASCII string by address; None for a null or bad pointer."""
        pos = address - self.address + self.offset
        if address == 0 or not self.offset <= pos < self.offset + self.size:
            return None
        end = self.data.find(b"\0", pos, pos + MAX_NAME_BYTES)
        if end < 0:
            return None
        raw = self.data[pos:end]
        if not all(0x20 <= byte < 0x7F for byte in raw):
            return None
        return raw.decode("ascii")


def read_map_record(elf: ElfImage, map_id: int) -> dict[str, Any]:
    """Decode one record of the map table."""
    if not 0 <= map_id < MAP_COUNT:
        raise FormatError(f"map {map_id} is outside the map table")
    pos = MAP_TABLE + MAP_RECORD_BYTES * map_id
    if pos + MAP_RECORD_BYTES > len(elf.data):
        raise FormatError("map table runs past the end of the executable")
    fields = struct.unpack_from("<12I", elf.data, pos)
    return {
        "id": map_id,
        "grid_file": elf.string_at(fields[0]),
        "tileset_id": fields[1],
        "map_type": fields[2],
        "group_id": fields[3],
        "unknown_16_pointer": fields[4],
        "unknown_20_count": fields[5],
        "message_bundle": elf.string_at(fields[6]),
        "message_bundle_2": elf.string_at(fields[7]),
        "unknown_32_low": fields[8] & 0xFFFF,
        "unknown_32_high": fields[8] >> 16,
        "unknown_36": fields[9],
        "name": elf.string_at(fields[10]),
        "tileset_package": elf.string_at(fields[11]),
    }


def read_grid(data: bytes) -> tuple[int, int, list[int]]:
    """Decode a grid file: returns (width, height, row-major values)."""
    if len(data) < GRID_HEADER_BYTES:
        raise FormatError("grid file is shorter than its header")
    width, height = struct.unpack_from("<HH", data, 4)
    if GRID_HEADER_BYTES + width * height * 2 > len(data):
        raise FormatError(f"grid of {width}x{height} cells does not fit its file")
    return (
        width,
        height,
        list(struct.unpack_from(f"<{width * height}H", data, GRID_HEADER_BYTES)),
    )


def read_properties(data: bytes) -> list[int]:
    """Decode a package's tile property words."""
    if len(data) < PROPERTY_COUNT * 2:
        raise FormatError("tile property file is cut short")
    return list(struct.unpack_from(f"<{PROPERTY_COUNT}H", data, 0))


def find_labyrinth_grids(dpk: Dpk) -> dict[str, str]:
    """Return {map name: package} for every labyrinth grid, from the package directories."""
    found: dict[str, str] = {}
    for package in dpk.names():
        if not (
            package.startswith(MAP_PACKAGE_PREFIX) and package.endswith(PACKAGE_SUFFIX)
        ):
            continue
        for name in dpk.list_pck(package):
            if LABYRINTH_GRID.match(name):
                found[name[: -len(GRID_SUFFIX)]] = package
    return found


def build_map(
    name: str,
    package: str,
    files: dict[str, bytes],
    record: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build the neutral description of one floor from its package's files."""
    width, height, tiles = read_grid(files[name + GRID_SUFFIX])
    layers = [{"name": "base", "tiles": tiles}]
    for suffix, layer_name in OVERLAY_SUFFIXES:
        data = files.get(name + suffix)
        if data is None:
            continue
        layer_width, layer_height, values = read_grid(data)
        if (layer_width, layer_height) != (width, height):
            raise FormatError(f"{name}{suffix} does not match the size of its floor")
        layers.append({"name": layer_name, "tiles": values})
    stem = package[: -len(PACKAGE_SUFFIX)]
    properties_file = next(
        (files[key] for key in files if key.endswith(PROPERTY_SUFFIX)), None
    )
    collision: list[int] = []
    if properties_file is not None:
        properties = read_properties(properties_file)
        collision = [properties[tile & TILE_ID_MASK] for tile in tiles]
    return {
        "id": record["id"] if record else None,
        "name": name,
        "width": width,
        "height": height,
        "tile_size": PSP_TILE_SIZE,
        "layers": layers,
        "tileset": stem,
        "tileset_id": record["tileset_id"] if record else None,
        "collision": collision,
        "message_bundle": record["message_bundle"] if record else None,
        "exits": [],
        "chests": [],
        "npcs": [],
        "triggers": [],
    }


def tile_sheet(package: str, files: dict[str, bytes]) -> Image.Image | None:
    """Decode the first 32-pixel tile sheet of a tileset package."""
    name = TILE_SHEET_PREFIX + package[: -len(PACKAGE_SUFFIX)] + PICTURE_SUFFIX
    data = files.get(name)
    if data is None:
        log.warning("%s has no tile sheet %s", package, name)
        return None
    return psp_gfx.decode_gim(data)


def render_map(floor: dict[str, Any], sheet: Image.Image) -> Image.Image:
    """Draw the base layer of a floor with its tile sheet."""
    width, height = floor["width"], floor["height"]
    image = Image.new("RGBA", (width * PSP_TILE_SIZE, height * PSP_TILE_SIZE))
    cells: dict[int, Image.Image] = {}
    for index, tile in enumerate(floor["layers"][0]["tiles"]):
        tile &= TILE_ID_MASK
        cell = cells.get(tile)
        if cell is None:
            left = (tile % SHEET_COLUMNS) * PSP_TILE_SIZE
            top = (tile // SHEET_COLUMNS) * PSP_TILE_SIZE
            cell = sheet.crop((left, top, left + PSP_TILE_SIZE, top + PSP_TILE_SIZE))
            cells[tile] = cell
        image.paste(
            cell, ((index % width) * PSP_TILE_SIZE, (index // width) * PSP_TILE_SIZE)
        )
    return image
