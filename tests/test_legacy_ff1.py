from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

import pytest
from PIL import Image as Picture

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import soc_region_compare
from legacy.common.binary import GBA_ROM_BASE, Rom
from legacy.common.errors import FormatError
from legacy.common.lz import LZ77_TYPE
from legacy.ff1 import (
    battles,
    cli,
    dungeons,
    events,
    extract_maps,
    layout,
    region_finder,
    sprites,
    tables,
    text,
    tileanim,
    tilesets,
)
from legacy.ff1.regions import REGIONS, USA, Region
from test_legacy_ff1_text_langs import real_rom as read_rom

IMAGE_SIZE = 0x230000  # large enough to hold the USA release's tables
SCRATCH = 0x1000  # free space in the synthetic image for pointed-to data


class Image:
    """A blank ROM image that tests fill in at the real table addresses."""

    def __init__(self) -> None:
        self.data = bytearray(IMAGE_SIZE)
        self.free = SCRATCH

    def put(self, offset: int, raw: bytes) -> None:
        self.data[offset : offset + len(raw)] = raw

    def pointer(self, offset: int, target: int) -> None:
        self.put(offset, struct.pack("<I", GBA_ROM_BASE + target))

    def store(self, raw: bytes) -> int:
        """Place data in free space (word aligned) and return its offset."""
        offset = self.free
        self.put(offset, raw)
        self.free += (len(raw) + 3) & ~3
        return offset

    def rom(self) -> Rom:
        return Rom(bytes(self.data))


def lz_literals(raw: bytes) -> bytes:
    """A type 0x10 stream that stores ``raw`` as literals only."""
    out = bytearray([LZ77_TYPE]) + len(raw).to_bytes(3, "little")
    for start in range(0, len(raw), 8):
        out.append(0)
        out += raw[start : start + 8]
    return bytes(out)


def block(kind: int, count: int, payload: bytes) -> bytes:
    return struct.pack("<II", kind, count) + payload


def test_text_folds_fullwidth_and_keeps_unknown_codes() -> None:
    image = Image()
    fullwidth_a = "Ａ".encode("shift_jis")
    start = image.store(b"\x87\x4f" + fullwidth_a + b"b\x81\x40c\x81\x5dd\x00")
    decoded = text.decode_string(image.rom(), start)
    assert decoded == "{874F}Ab c—d"  # drawn long
    assert text.strip_icon(decoded) == "Ab c—d"


def test_text_without_terminator_is_rejected() -> None:
    rom = Rom(b"A" * (text.MAX_STRING_BYTES + 8))
    with pytest.raises(FormatError):
        text.decode_string(rom, 0)


def test_monster_row_fields() -> None:
    row = bytearray(layout.MONSTER_RECORD_SIZE)
    struct.pack_into("<HHH", row, 0, 300, 20, 1234)
    row[0x08:0x10] = bytes([1, 2, 3, 4, 5, 6, 7, 8])
    struct.pack_into("<H", row, 0x10, 0b10001)
    row[0x12], row[0x13], row[0x14] = 0b100, 0b10, 99
    struct.pack_into("<HH", row, 0x16, 0x20, 0x40)
    row[0x1A:0x1D] = bytes([2, 7, 50])
    decoded = tables.read_monster_row(Rom(bytes(row)), 0)
    assert (decoded["exp"], decoded["gil"], decoded["hp"]) == (300, 20, 1234)
    assert (decoded["evasion"], decoded["crit_rate"]) == (1, 8)
    assert decoded["status_attack_element"] == ["paralysis", "fire"]
    assert decoded["status_attack_ailment"] == ["poison"]
    assert decoded["family"] == ["dragon"]
    assert (decoded["weak"], decoded["resist"]) == (["ice"], ["lightning"])
    assert (decoded["drop_type"], decoded["drop_id"], decoded["drop_chance"]) == (
        "weapon",
        7,
        50,
    )


def test_ai_row_queues_stop_at_empty_and_abilities_are_offset() -> None:
    row = bytes([40, 64, 5, 6, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 2, 0xFF])
    row += bytes([0xFF, 0xFF, 0xFF])
    spell, ability, attack = tables.read_ai_row(Rom(row), 0)["operations"]
    assert (spell["chance"], spell["out_of"], spell["queue"]) == (40, 200, [5, 6])
    assert ability["queue"] == [2 + layout.FIRST_MONSTER_ABILITY]
    assert attack == {"op": "attack"}


def test_spell_row_status_type_names_the_power_bits() -> None:
    row = struct.pack("<BBHHBBBBHI", 2, 1, 0b100000, 0x400, 3, 9, 64, 1, 5, 100)
    decoded = tables.read_spell_row(Rom(row), 0)
    assert decoded["type"] == "inflict_status"
    assert decoded["status"] == ["sleep"]
    assert decoded["target"] == ["all_enemies"]
    assert decoded["element"] == ["sleep"]
    assert (decoded["accuracy"], decoded["mp_cost"], decoded["price"]) == (64, 5, 100)


def test_weapon_and_armor_rows_read_signed_bonuses() -> None:
    weapon = bytearray(layout.EQUIPMENT_RECORD_SIZE)
    weapon[2:8] = bytes([0b1, 0b10, 30, 20, 10, 7])
    weapon[0x0B] = 0xFE
    weapon[6] = 0xF6  # the Viking Axe's evasion, -10
    struct.pack_into("<II", weapon, 0x14, 500, 250)
    decoded = tables.read_weapon_row(Rom(bytes(weapon)), 0)
    assert (decoded["equip_base"], decoded["equip_promoted"]) == (
        ["warrior"],
        ["ninja"],
    )
    assert (decoded["attack"], decoded["cast_spell"], decoded["strength"]) == (
        30,
        7,
        -2,
    )
    assert decoded["evasion"] == -10
    assert (decoded["price"], decoded["sell_price"]) == (500, 250)
    armor = bytearray(layout.EQUIPMENT_RECORD_SIZE)
    armor[4:6] = bytes([12, 3])
    armor[0x0C] = 0xFF
    decoded = tables.read_armor_row(Rom(bytes(armor)), 0)
    assert (decoded["defense"], decoded["weight"], decoded["agility"]) == (12, 3, -1)


def _sprite_image(compress: bool) -> tuple[Rom, sprites.SpriteBlocks]:
    image = Image()
    tile = bytes([0x21] + [0] * 31)  # pixel 0 = colour 1, pixel 1 = colour 2
    art = block(sprites.BLOCK_ART, 1, tile)
    colours = [0] * 32
    colours[17], colours[18] = 0x001F, 0x03E0  # palette row 1: red, green
    palette = block(sprites.BLOCK_PALETTE, 32, struct.pack("<32H", *colours))
    entries = struct.pack("<2H", 0x1000, 0x1000 | sprites.MIRROR_X)
    arrangement = block(sprites.BLOCK_ARRANGEMENT, 2, bytes([2, 1, 0, 0]) + entries)
    store = (lambda raw: image.store(lz_literals(raw))) if compress else image.store
    blocks = sprites.SpriteBlocks(store(art), store(palette), store(arrangement))
    return image.rom(), blocks


@pytest.mark.parametrize("compress", [False, True])
def test_sprite_render_uses_palette_row_and_mirror(compress: bool) -> None:
    rom, blocks = _sprite_image(compress)
    picture = sprites.render_sprite(rom, blocks).image
    assert picture.size == (16, 8)
    assert picture.getpixel((0, 0)) == (255, 0, 0, 255)
    assert picture.getpixel((1, 0)) == (0, 255, 0, 255)
    assert picture.getpixel((15, 0)) == (255, 0, 0, 255)
    assert picture.getpixel((5, 5))[3] == 0
    # without its shadow: colour 1 goes, but for a pixel named as the body's
    body = sprites.render_sprite(rom, blocks, frozenset({(15, 0)})).image
    assert [body.getpixel((x, 0))[3] for x in (0, 1, 14, 15)] == [0, 255, 255, 255]


def test_a_weapons_pictures_are_cut_to_what_they_show_with_the_objects_mirrored() -> (
    None
):
    from legacy.ff1 import weapon_sprites

    image = Image()
    tile = bytes([0x21] + [0] * 31)  # pixel 0 = colour 1, pixel 1 = colour 2
    colours = struct.pack("<16H", 0, 0x001F, 0x03E0, *([0] * 13))
    # each picture: one 8x8 object, mirrored in the second
    starts = [11, 15, 11, 11, 11]
    objects = [1, 0x0000, 0x0000, 0, 1, 0x00F8, 0x1000, 0]
    head = [weapon_sprites.OBJECTS_TYPE, 0, 5, 0, 0, 0, *starts]
    blocks = [
        image.store(block(sprites.BLOCK_ART, 1, tile)),
        image.store(block(sprites.BLOCK_PALETTE, 16, colours)),
        image.store(struct.pack(f"<{len(head + objects)}H", *head, *objects)),
    ]
    for n, target in enumerate(blocks):
        at = USA.at.weapon_graphics_table + layout.WEAPON_GRAPHICS_RECORD_SIZE * 41
        image.pointer(at + 4 * n, target)
    image.put(USA.at.weapon_hit_table + 41, b"\x2a")
    look = weapon_sprites.read_look(image.rom(), 41)
    assert (look.art, look.hit) == (blocks[0], 0x2A)
    first, second, *rest = weapon_sprites.read_pictures(image.rom(), look)
    assert first.size == second.size == (2, 1) and len(rest) == 2
    red, green = (255, 0, 0, 255), (0, 255, 0, 255)
    assert [first.getpixel((x, 0)) for x in (0, 1)] == [red, green]
    assert [second.getpixel((x, 0)) for x in (0, 1)] == [green, red]


def test_sprite_block_of_wrong_type_is_rejected() -> None:
    rom, blocks = _sprite_image(False)
    with pytest.raises(FormatError):
        sprites.read_block(rom, blocks.art, sprites.BLOCK_PALETTE)


def test_formation_skips_empty_groups() -> None:
    image = Image()
    record = bytes([6, 1, 12, 0, 0x8A, 1, 1, 0, 3, 0, 0, 0]) + bytes(8)
    image.put(USA.at.formation_table + layout.FORMATION_RECORD_SIZE * 2, record)
    formation = battles.read_formation(image.rom(), 2)
    assert formation["layout"] == "guest_boss" and formation["can_run"] is False
    assert formation["surprise_chance"] == 12
    assert [(g["monster"], g["min"], g["max"]) for g in formation["groups"]] == [
        (0x8A, 1, 1)
    ]


def test_encounter_tables_are_read_from_the_routine() -> None:
    image = Image()
    table = USA.at.encounter_tables + 0x40
    image.put(table, struct.pack("<32H", *range(100, 132)))
    start = USA.at.encounter_routine
    code = start + 0x100
    image.put(code, struct.pack("<H", 0x4A00))  # ldr r2, [pc, #0]
    image.pointer(code + 4, table)
    for group in range(layout.GROUP_COUNT):
        target = code if group == 2 else start + layout.ENCOUNTER_ROUTINE_SIZE
        image.pointer(start + layout.ENCOUNTER_GROUP_JUMPS + 4 * group, target)
    image.put(USA.at.slot_odds_table, bytes([0] * 60 + [7] * 4))
    rom = image.rom()
    found = battles.group_tables(rom)
    assert found[2] == table and found[0] is None
    assert battles.read_encounter_table(rom, table)[1] == list(range(108, 116))
    assert battles.slot_odds(rom) == [60, 0, 0, 0, 0, 0, 0, 4]


def test_shuffle_is_a_permutation_and_can_stop_early() -> None:
    order = dungeons.shuffle(7, dungeons.FLOOR_SHUFFLE_MODULUS, 36)
    assert sorted(order) == list(range(36))
    assert order != sorted(order)
    assert (
        dungeons.shuffle(3, dungeons.CHEST_SHUFFLE_MODULUS, 10, wanted=4)
        == (dungeons.shuffle(3, dungeons.CHEST_SHUFFLE_MODULUS, 10)[:4])
    )


def _dungeon_image() -> Image:
    image = Image()
    first_normal, boss_map = 0x90, 0x8F
    base = USA.at.dungeon_table
    image.put(base, bytes([1, boss_map, 3, first_normal]))
    image.pointer(base + 4, image.store(bytes([2])))
    lists = [
        image.store(struct.pack("<2I", 500, layout.CHEST_ITEM_FLAG | 0x0301))
        for _ in range(3)
    ]
    pointers = image.store(bytes(16))
    for floor, target in zip((0, 2, 3), lists, strict=True):
        image.pointer(pointers + 4 * floor, target)
    image.pointer(base + 8, pointers)
    for map_id in range(first_normal, first_normal + 3):
        record = USA.at.floor_map_table + layout.FLOOR_MAP_RECORD_SIZE * map_id
        image.put(record, struct.pack("<BBH", 1, 2, 2))
    image.pointer(USA.at.chest_count_table + 4, image.store(bytes([1, 0, 2, 2])))
    image.put(USA.at.alternate_table, bytes([layout.ALTERNATE_MAP, 0xD2, 0xD3]))
    return image


def test_dungeon_record_and_chest_contents() -> None:
    dungeon = dungeons.read_dungeon(_dungeon_image().rom(), 0)
    assert dungeon["floors"] == 4
    assert dungeon["boss_floors"] == [{"floor": 2, "map": 0x8F}]
    assert dungeon["normal_maps"] == [0x90, 0x91, 0x92]
    contents = dungeon["chest_contents_by_floor"]
    assert contents[1]["contents"] is None
    assert contents[0]["contents"][0] == {"type": "gil", "amount": 500}
    assert contents[0]["contents"][1]["type"] == "item"
    assert contents[0]["contents"][1]["id"] == 3


def test_the_fixed_chest_table_decodes_each_word() -> None:
    image = _dungeon_image()
    image.put(USA.at.chest_table + 4 * 0xFC, struct.pack("<I", 0x80000801))
    image.put(USA.at.chest_table + 4 * 0xFD, struct.pack("<I", 700))
    table = dungeons.read_chest_table(image.rom())
    assert len(table) == layout.CHEST_TABLE_COUNT
    assert (table[0xFC]["type"], table[0xFC]["id"]) == ("item", 8)
    assert table[0xFD] == {"chest": 0xFD, "type": "gil", "amount": 700}


def test_generated_floors_use_each_map_once_and_keep_boss_floor() -> None:
    rom = _dungeon_image().rom()
    state = 12345

    def random() -> int:
        nonlocal state
        state = dungeons.next_random(state)
        return state

    floors = dungeons.generate_floors(rom, 0, random)
    assert floors[1] == {"map": 0x8F, "start_point": 0, "chest_mask": 0}
    normal = floors[:1] + floors[2:]
    assert sorted(floor["map"] for floor in normal) == [0x90, 0x91, 0x92]
    assert all(floor["start_point"] in (0, 1) for floor in normal)
    assert [floor["chest_mask"].bit_count() for floor in normal] == [1, 2, 2]


def test_event_script_follows_branches_and_keeps_unknown_commands() -> None:
    image = Image()
    start = 0x400
    script = bytes([0x2D, 8, 3, 0x0A]) + struct.pack("<I", GBA_ROM_BASE + start + 0x24)
    script += bytes([0x2B, 4, 9, 0xFF])
    script += bytes([0xA7, 8, 1, 2]) + struct.pack("<I", GBA_ROM_BASE + start + 0x2C)
    script += bytes([0x98, 12, 0xFF, 0xFF]) + struct.pack("<HHI", 0x109, 14, 0)
    script += bytes([0x00, 4, 0xFF, 0xFF])
    script += bytes([0x05, 8, 0x34, 0x12, 1, 0, 0, 0])  # at +0x24
    script += bytes([0x63, 8, 0x80, 0xFF]) + struct.pack(  # at +0x2C
        "<I", GBA_ROM_BASE + start + 0x34
    )
    script += bytes([0x00, 4, 0xFF, 0xFF])  # at +0x34
    image.put(start, script)
    commands = events.decode_script(image.rom(), start)
    assert [c["op"] for c in commands] == [
        "check_flag",
        "battle",
        "unknown_a7",
        "battle_formation",
        "end",
        "load_text",
        "yes_no",
        "end",
    ]
    assert (commands[6]["mode"], commands[6]["to_if_no"]) == (0x80, start + 0x34)
    assert commands[0]["bank"] == "soul_of_chaos"
    assert commands[0]["condition"] == "jump_if_clear"
    assert commands[0]["to"] == start + 0x24
    assert commands[2]["targets"] == [start + 0x2C]
    assert commands[5]["text"] == 0x1234 and commands[5]["at_bottom"] is True
    battle_table = [{"formation": 0}] * 9 + [{"formation": 0x100}]
    assert events.formations_in(commands, battle_table) == [0x100, 0x109]


def test_a_shop_lists_its_goods_by_kind_marker(monkeypatch: pytest.MonkeyPatch) -> None:
    from legacy.ff1 import shops

    image = Image()
    goods = image.store(bytes([0xFD, 48, 0xFC, 26, 0xFE, 2]))  # a weapon, armour, item
    image.put(USA.at.shop_table + 8 * 40, bytes([0x33]))  # graphic 3, three goods
    image.pointer(USA.at.shop_table + 8 * 40 + 4, goods)
    monkeypatch.setattr(
        shops.tables, "content_name", lambda _rom, kind, i: f"{kind} {i}"
    )
    shop = shops.read_shop(image.rom(), 40)
    assert shop["graphic"] == 3
    assert [(g["type"], g["id"]) for g in shop["goods"]] == [
        ("weapon", 48),
        ("armor", 26),
        ("item", 2),
    ]


def test_a_terrain_gives_its_rate_class_and_the_class_its_rates() -> None:
    from legacy.ff1 import battles

    image = Image()
    image.put(USA.at.terrain_class_table + 4 * 3, bytes([9]))  # terrain 3 -> class 9
    rates = image.store(struct.pack("<16H", *range(4, 20)))
    image.pointer(USA.at.terrain_rate_pointers + 4 * 9, rates)
    rom = image.rom()
    assert battles.terrain_classes(rom)[3] == 9
    assert set(battles.terrain_classes(rom)) == set(range(2, 16))
    assert battles.terrain_rate(rom, 9) == list(range(4, 20))


def test_msgset_tables_give_each_npc_numbers_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    image = Image()
    image.put(
        USA.at.msgset_97, struct.pack("<3H", 0x404, 0x405, 0x406)
    )  # the souls' table
    image.put(
        USA.at.toytown_tables[0] + 2 * 4, struct.pack("<H", 0x3AB)
    )  # Toy Town: child 1, mode 1
    monkeypatch.setattr(events, "dialogue", lambda _rom, text: f"t{text:x}")
    lines = events.msgset_lines(image.rom())
    assert lines["unknown_97"][:3] == ["t404", "t405", "t406"]
    assert len(lines["unknown_97"]) == 18
    assert lines["unknown_a5"][0][1 * 3 + 1] == "t3ab"


def test_a_wander_box_keeps_all_four_edges() -> None:
    image = Image()
    image.put(0x400, bytes([0x30, 8, 7, 3, 25, 19, 27, 22]))  # NPC 3 in x25-27, y19-22
    command = events.decode_command(image.rom(), 0x400)
    assert (command["npc"], command["box"]) == (3, [25, 19, 27, 22])


def test_event_command_with_bad_length_is_rejected() -> None:
    image = Image()
    image.put(0x400, bytes([0x05, 3, 0, 0]))
    with pytest.raises(FormatError):
        events.decode_command(image.rom(), 0x400)


def test_event_number_lookup_covers_each_table() -> None:
    image = Image()
    image.pointer(USA.at.extra_event_table + 4 * 2, 0x500)
    image.pointer(0x7788, 0x600)
    rom = image.rom()
    assert events.event_offset(rom, layout.FIRST_EXTRA_EVENT + 2) == 0x500
    assert events.event_offset(rom, 0x1388) == 0x600
    assert events.event_offset(rom, layout.FIRST_EXTRA_EVENT + 3) is None
    assert events.event_offset(rom, 0x1000) is None


def test_cli_refuses_an_unknown_file(tmp_path: Path) -> None:
    stray = tmp_path / "other.gba"
    stray.write_bytes(b"not a rom")
    assert cli.main(["extract", str(stray), str(tmp_path / "out")]) == cli.EXIT_FAILED
    assert not (tmp_path / "out").exists()


@pytest.fixture(scope="module", params=REGIONS, ids=lambda r: r.key)
def real_rom(request: pytest.FixtureRequest) -> Rom:
    """Each release whose ROM is here."""
    region: Region = request.param
    return read_rom(region)


@pytest.mark.rom
def test_rom_dungeons_and_encounters_have_the_expected_shape(real_rom: Rom) -> None:
    found = [dungeons.read_dungeon(real_rom, index) for index in range(4)]
    assert [dungeon["floors"] for dungeon in found] == [5, 10, 20, 40]
    entries = sum(
        len(entry["contents"])
        for dungeon in found
        for entry in dungeon["chest_contents_by_floor"]
        if entry["contents"]
    )
    assert entries == 586
    assert sum(battles.slot_odds(real_rom)) == layout.SLOT_ODDS_ROLLS
    group_tables = battles.group_tables(real_rom)
    used = {t for t in group_tables.values() if t} | set(
        battles.map_tables(real_rom).values()
    )
    for table in used:
        for tier in battles.read_encounter_table(real_rom, table):
            assert all(formation < layout.FORMATION_COUNT for formation in tier)
    state = 1

    def random() -> int:
        nonlocal state
        state = dungeons.next_random(state)
        return state

    for index, dungeon in enumerate(found):
        floors = dungeons.generate_floors(real_rom, index, random)
        normal = [f["map"] for f in floors if f["map"] in dungeon["normal_maps"]]
        assert len(floors) == dungeon["floors"]
        assert len(set(normal)) == len(normal)


@pytest.mark.rom
@pytest.mark.slow
def test_rom_every_monster_sprite_and_extra_event_decodes(real_rom: Rom) -> None:
    sizes = set()
    for monster_id in range(layout.MONSTER_COUNT):
        blocks = sprites.sprite_blocks(real_rom, monster_id)
        sizes.add(sprites.render_sprite(real_rom, blocks).image.size)
    assert (112, 120) in sizes and (32, 32) in sizes
    decoded = 0
    for index in range(layout.EXTRA_EVENT_COUNT):
        offset = events.event_offset(real_rom, layout.FIRST_EXTRA_EVENT + index)
        if offset is not None:
            assert events.decode_script(real_rom, offset)[-1]["op"] in ("end", "jump")
            decoded += 1
    assert decoded > 300
    scenes = extract_maps.fiend_scenes(real_rom)
    assert list(scenes) == ["78", "79", "7a", "7b"]
    for commands in scenes.values():  # there and back, from the fade to the end
        ops = [c["op"] for c in commands]
        assert (ops[0], ops[-1], ops.count("load_map")) == ("fade", "end", 2)


def test_the_dragon_trial_tables_are_rows_of_three_words(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from legacy.ff1 import dungeons, events

    img = Image()
    kinds = [[r % 9, (r + 1) % 9, (r + 2) % 9] for r in range(layout.TRIAL_ROWS)]
    img.put(
        USA.at.trial_kind_rows, struct.pack("<30I", *(k for row in kinds for k in row))
    )
    img.put(USA.at.trial_count_rows, struct.pack("<30I", *([1, 2, 3] * 10)))
    img.put(USA.at.trial_dragon_formations, struct.pack("<9I", *range(0x160, 0x169)))
    monkeypatch.setattr(events, "dialogue", lambda rom, t: f"text {t:x}")
    trial = dungeons.read_dragon_trial(img.rom())
    assert trial["kind_rows"] == kinds
    assert trial["count_rows"][9] == [1, 2, 3]
    assert trial["dragon_formations"] == list(range(0x160, 0x169))
    assert trial["texts"]["left_1"] == "text 420"


def test_flag_modes_4_to_7_are_the_events_own_and_0x29_is_a_next_line() -> None:
    from legacy.ff1 import event_ops

    # 2D 08 <flag 0> <mode 7>: jump if the event's own flag 0 is set
    rom = Rom(bytes([0x2D, 8, 0, 7, 0x10, 0, 0, 0x08]))
    row = event_ops.DECODERS[0x2D](rom, 0, 8)
    assert (row["bank"], row["condition"]) == ("event", "jump_if_set")
    # 29 08 <text 0x0402> <wait 1> FF FF FF
    rom = Rom(bytes([0x29, 8, 2, 4, 1, 0xFF, 0xFF, 0xFF]))
    assert event_ops.DECODERS[0x29](rom, 0, 8) == {
        "op": "load_text",
        "text": 0x402,
        "next": True,
        "wait": True,
    }


@pytest.mark.rom
def test_rom_shut_doors_are_one_picture_per_style(real_rom: Rom) -> None:
    """C143: 0xC1's tileset has three door styles, drawn whole; the colours at the middle of the two
    0xC1 uses are those of the emulator's frames. The world map's tileset has no doors."""
    strip = tilesets.door_pictures(
        real_rom, tilesets.read_tileset(real_rom, 57), tilesets.MAP_TYPE_TOWN
    )
    assert strip is not None
    assert strip.size == (48, 16)
    assert strip.crop((16, 0, 48, 16)).getchannel("A").getextrema() == (255, 255)
    used = {c[:3] for _, c in strip.crop((16, 0, 32, 16)).getcolors()}
    assert {(90, 82, 0), (165, 90, 25), (82, 58, 0)} <= used
    two_rows = tilesets.read_tileset(
        real_rom, 3
    )  # its first style takes the second row
    strip = tilesets.door_pictures(real_rom, two_rows, tilesets.MAP_TYPE_TOWN)
    assert strip is not None
    first = {c for _, c in strip.crop((0, 0, 16, 16)).getcolors()}
    assert first <= set(two_rows.palette[16:32])
    assert (
        tilesets.door_pictures(
            real_rom, tilesets.read_tileset(real_rom, 0), tilesets.MAP_TYPE_TOWN
        )
        is None
    )
    # a dungeon's doors are in its outside palette: 0xA9's, by the emulator's frame
    sky = tilesets.read_tileset(real_rom, 51)
    strip = tilesets.door_pictures(real_rom, sky, tilesets.MAP_TYPE_DUNGEON)
    assert strip is not None
    shown = {c[:3] for _, c in strip.crop((0, 0, 16, 16)).getcolors()}
    assert {(173, 115, 33), (239, 189, 33), (58, 74, 41)} <= shown


@pytest.mark.rom
def test_rom_tile_animations_are_read_with_their_timing(real_rom: Rom) -> None:
    """Each group's first frame is the tileset's own art at its destination; the world map's door
    bubble (tileset 0, destination 505) loops four frames of 8 ticks (seen in the emulator)."""
    world = tileanim.read_animation(real_rom, 0)
    village = tileanim.read_animation(real_rom, 46)
    assert world is not None and village is not None
    bubble = next(g for g in world.groups if g.dest == 505)
    ts = tilesets.read_tileset(real_rom, 46)
    first = tileanim.with_frame(ts, village, village.groups[0], 0)
    assert (
        bubble.steps,
        first.art == ts.art,
        tileanim.read_animation(real_rom, 57),
    ) == (
        ((24, 8), (25, 8), (26, 8), (27, 8)),
        True,
        None,
    )


def test_a_moved_table_is_found_by_the_code_that_loads_it_and_by_what_it_holds() -> (
    None
):
    code, table = bytes(range(1, 65)), bytes(range(100, 164))

    def image(code_at: int, table_at: int, held: bytes = table) -> bytes:
        data = bytearray(0x1000)
        data[code_at : code_at + len(code)] = code
        address = struct.pack("<I", GBA_ROM_BASE + table_at)
        data[code_at + len(code) : code_at + len(code) + 4] = address
        data[table_at : table_at + len(held)] = held
        return bytes(data)

    known = image(0x100, 0x800)
    find = region_finder.find
    assert find(known, image(0x200, 0x900), "map_table", 0x800) == (0x900, "code and content")  # fmt: skip
    changed = image(0x200, 0x900, held=bytes(64))
    assert find(known, changed, "map_table", 0x800) == (0x900, "code")
    assert find(known, bytes(0x1000), "map_table", 0x800)[0] is None


def _extract(folder: Path, base: int, exit_row: int, colour: int) -> Path:
    """An extract of one script, one map and its picture; ``base`` is where its ROM keeps the script."""
    commands = [
        {"at": base, "op": "if", "to_if_no": base + 8},
        {"at": base + 8, "op": "end"},
    ]
    files = {
        "events/0001.json": {"offset": base, "commands": commands},
        "maps/af.json": {"exits": [{"row": exit_row}], "name": f"text {base}"},
    }
    for name, content in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(json.dumps(content), "utf-8")
    Picture.new("RGBA", (32, 16), (colour, 0, 0, 255)).save(folder / "maps" / "af.png")
    return folder


def test_two_releases_differ_in_what_they_hold_not_in_where(tmp_path: Path) -> None:
    ours = _extract(tmp_path / "a", 0x1000, 17, 1)
    moved = _extract(tmp_path / "b", 0x5000, 17, 1)
    assert soc_region_compare.compare(ours, moved) == {}
    other = _extract(tmp_path / "c", 0x5000, 19, 2)
    found = soc_region_compare.compare(ours, other)
    assert found["maps/af.json"] == "/exits[0]/row: 17 against 19"
    assert found["maps/af.png"].startswith("2 cells")
    new, gone = soc_region_compare.against_list(found, "ff12_gba_jp")
    assert new == ["maps/af.png"]
    assert "dungeons.json" in gone and "maps/af.json" not in gone
