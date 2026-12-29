from __future__ import annotations

import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from legacy.common import gfx
from legacy.common.binary import Rom
from legacy.common.errors import FormatError
from legacy.ff1 import layout, mapout, maps, tilesets
from legacy.ff1.regions import USA
from test_legacy_ff1 import Image, lz_literals, real_rom  # noqa: F401 (a fixture)


def _tileset(outside: tuple[gfx.Rgba, ...] | None = None) -> tilesets.Tileset:
    entries = [0] * (tilesets.GRID_SIDE * tilesets.GRID_SIDE)
    # Map tile 17 is column 1, row 1 of the grid of map tiles.
    first = 2 * tilesets.GRID_SIDE + 2
    entries[first : first + 2] = [1, 2]
    entries[first + tilesets.GRID_SIDE : first + tilesets.GRID_SIDE + 2] = [3, 4]
    entries[first + tilesets.FOREGROUND_COLUMN] = 5
    # map tile 273 (= 17 + 256, the outside view of tile 17) uses the same entries
    first_out = first + 16 * 2 * tilesets.GRID_SIDE
    entries[first_out : first_out + 2] = [1, 2]
    entries[first_out + tilesets.GRID_SIDE : first_out + tilesets.GRID_SIDE + 2] = [
        3,
        4,
    ]
    colours = tuple((n, n, n, 255) for n in range(128))
    return tilesets.Tileset(
        tileset_id=3,
        entries=tuple(entries),
        art=bytes(32 * 8),
        tile_count=8,
        eight_bpp=False,
        palette=colours,
        outside_palette=outside or colours,
        properties=tuple(range(256)),
    )


@pytest.mark.parametrize(("clear", "see_through"), [(False, 0), (True, 256)])
def test_atlas_background_colour_zero_see_through_only_for_the_sky_copy(
    clear: bool, see_through: int
) -> None:
    """The sky floors' copy (clouds.py) leaves the background's colour 0 see-through, as the GBA
    shows its cloud layer there; the normal atlas paints the backdrop colour."""
    atlas = tilesets.build_atlas(_tileset(), 0, clear_backdrop=clear)
    x, y = 17 % tilesets.ATLAS_COLUMNS * 16, 17 // tilesets.ATLAS_COLUMNS * 16
    cell = atlas.crop((x, y, x + 16, y + 16))
    assert cell.getchannel("A").histogram()[0] == see_through


@pytest.mark.parametrize(
    ("map_type", "tile", "outside_view"),
    [
        (tilesets.MAP_TYPE_DUNGEON, 17, False),
        (tilesets.MAP_TYPE_DUNGEON, 273, True),
        (2, 17, False),
        (0, 273, False),
    ],
)
def test_atlas_palette_per_view(map_type: int, tile: int, outside_view: bool) -> None:
    """A dungeon's outside view (tiles 256-511) is drawn in the outside palette (pointer 4), its
    room view and every other map type in the main one (palette RAM on 0x7B, 0xA9, 0x2F)."""
    outside = tuple((200, n, 0, 255) for n in range(128))
    atlas = tilesets.build_atlas(_tileset(outside), map_type)
    x, y = tile % tilesets.ATLAS_COLUMNS * 16, tile // tilesets.ATLAS_COLUMNS * 16
    red = atlas.getpixel((x, y))[0]
    assert (red == 200) is outside_view


def test_tileset_cell_lookup_and_foreground() -> None:
    tileset = _tileset()
    assert tileset.cell_entries(17, False) == (1, 2, 3, 4)
    assert tileset.cell_entries(17, True) == (5, 0, 0, 0)
    assert tileset.has_foreground(17)
    assert not tileset.has_foreground(16)


def test_tile_property_word() -> None:
    word = 0x9000 | tilesets.ROOM_FLAG | 0x03
    described = tilesets.describe_property(word, tilesets.MAP_TYPE_DUNGEON)
    assert described["blocked_edges"] == ["right", "top"]
    assert described["room"] is True
    assert described["encounters"] is True
    assert described["damage"] is False


def _map_image() -> Image:
    image = Image()
    map_id = layout.FIRST_FLOOR_MAP
    grid = struct.pack("<IHH", 0, 2, 2) + struct.pack("<4H", 1, 2, 3, 4)
    record = USA.at.map_table + layout.MAP_RECORD_SIZE * map_id
    image.pointer(record, image.store(lz_literals(grid)))
    image.put(record + 4, struct.pack("<II", 5, tilesets.MAP_TYPE_DUNGEON))
    doors = image.store(bytes([7, 8, 1, 0]))
    image.pointer(record + 24, doors)
    image.put(record + 28, struct.pack("<I", 1))
    features = struct.pack("<5H", maps.FEATURE_BOUNDS, 0, 0, 1, 1)
    features += struct.pack("<4H", maps.FEATURE_TILE, 2, 3, 4)
    features += struct.pack("<4H", maps.FEATURE_TILE, maps.TRIGGER_NEXT_FLOOR, 5, 6)
    features += struct.pack("<8H", maps.FEATURE_NPC, 0x2330, 1, 2, 9, 1, 3, 1)
    features += struct.pack("<4H", maps.FEATURE_CHEST, 250, 7, 7)
    features += struct.pack("<4H", maps.FEATURE_OBJECT, 0x2400, 8, 8)
    features += struct.pack("<4H", maps.FEATURE_SHOP, 3, 9, 9)
    features += struct.pack("<H", maps.FEATURE_END)
    image.pointer(USA.at.map_feature_table + 4 * map_id, image.store(features))
    exits = struct.pack("<IIHHIhH", 0x90, 1, 40, 56, 2, -1, 0)
    exits += struct.pack("<IIHHIhH", 0x91, 0, 16, 32, 0, maps.SAME_FLOOR, 0)
    misc = USA.at.map_misc_table + layout.MAP_MISC_RECORD_SIZE * map_id
    image.pointer(misc, image.store(exits))
    image.put(misc + 4, struct.pack("<HH", 15, 4))
    floor = USA.at.floor_map_table + layout.FLOOR_MAP_RECORD_SIZE * map_id
    image.put(floor, struct.pack("<BBH", 6, 1, 2))
    image.pointer(floor + 4, image.store(struct.pack("<IHHI", 1, 24, 40, 1)))
    image.pointer(floor + 8, image.store(struct.pack("<BBHBBH", 3, 4, 0, 5, 6, 1)))
    return image


def test_map_header_grid_and_doors() -> None:
    rom = _map_image().rom()
    header = maps.read_header(rom, layout.FIRST_FLOOR_MAP)
    assert (header.tileset, header.map_type, header.door_count) == (5, 1, 1)
    assert maps.read_grid(rom, header.grid_offset) == (2, 2, [1, 2, 3, 4])
    assert maps.read_doors(rom, header) == [{"x": 7, "y": 8, "style": 1}]


def test_map_features_decode_every_type_in_order() -> None:
    features = maps.read_features(_map_image().rom(), layout.FIRST_FLOOR_MAP)
    assert [f["type"] for f in features] == [
        "bounds",
        "trigger",
        "trigger",
        "npc",
        "chest",
        "object",
        "shop",
    ]
    assert features[1]["kind"] == "exit" and features[1]["exit"] == 1
    assert (features[1]["x"], features[1]["y"]) == (3, 4)
    assert features[2]["kind"] == "next_floor"
    assert features[3]["event"] == 0x2330 and features[3]["in_room"] is True
    assert features[4]["chest"] == 250
    assert features[5]["kind"] == "event"
    assert maps.exit_count(features) == 2


def test_map_feature_of_unknown_type_is_rejected() -> None:
    image = Image()
    image.pointer(USA.at.map_feature_table, image.store(struct.pack("<H", 9)))
    with pytest.raises(FormatError):
        maps.read_features(image.rom(), 0)


def test_exit_and_floor_records_convert_pixels_to_tiles() -> None:
    rom = _map_image().rom()
    first, second = maps.read_exits(rom, layout.FIRST_FLOOR_MAP, 2)
    assert (first["to_map"], first["to_x"], first["to_y"]) == (0x90, 2, 3)
    assert (first["to_outside"], first["facing"], first["floor_change"]) == (
        True,
        "right",
        -1,
    )
    assert second["floor_change"] is None
    floor = maps.read_floor_record(rom, layout.FIRST_FLOOR_MAP)
    assert floor is not None and floor["group"] == 6
    assert floor["start_points"][0]["x"] == 1 and floor["start_points"][0]["y"] == 2
    assert [(s["x"], s["y"], s["in_room"]) for s in floor["chest_slots"]] == [
        (3, 4, False),
        (5, 6, True),
    ]
    assert maps.read_floor_record(rom, layout.FIRST_FLOOR_MAP - 1) is None


def test_build_map_joins_triggers_to_exits_and_splits_layers() -> None:
    rom = _map_image().rom()
    row = mapout.build_map(rom, layout.FIRST_FLOOR_MAP, _tileset(), 2)
    assert row["exits"][0]["x"] == 3 and row["exits"][0]["to_map"] == 0x91
    assert [layer["name"] for layer in row["layers"]] == [
        "outside_background",
        "outside_foreground",
        "room_background",
        "room_foreground",
    ]
    assert row["layers"][0]["tiles"] == [257, 258, 259, 260]
    assert row["layers"][3]["tiles"] == [mapout.EMPTY_CELL] * 4
    assert row["collision"] == [0, 0, 0, 0] and row["terrain"] == [1, 2, 3, 4]
    assert (row["music"], row["encounter_rate"]) == (15, 4)


def test_render_layers_pastes_atlas_cells() -> None:
    atlas = gfx.Canvas(tilesets.ATLAS_COLUMNS * 16, 32).image
    atlas.paste((255, 0, 0, 255), tilesets.cell_box(1))
    picture = mapout.render_layers(atlas, 2, 1, [[mapout.EMPTY_CELL, 1]])
    assert picture.size == (32, 16)
    assert picture.getpixel((20, 5)) == (255, 0, 0, 255)
    assert picture.getpixel((5, 5)) == mapout.BACKDROP


@pytest.mark.rom
def test_rom_every_extra_map_decodes(real_rom: Rom) -> None:  # noqa: F811
    for map_id in range(layout.FIRST_EXTRA_MAP, layout.LAST_EXTRA_MAP + 1):
        header = maps.read_header(real_rom, map_id)
        width, height, tiles = maps.read_grid(real_rom, header.grid_offset)
        assert len(tiles) == width * height
        assert max(tiles) < tilesets.TILE_IDS
        assert header.tileset < layout.TILESET_COUNT
        assert maps.read_features(real_rom, map_id)[0]["type"] == "bounds"
