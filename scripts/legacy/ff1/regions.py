"""Where each release of Final Fantasy I & II: Dawn of Souls keeps what the extractor reads.

The one place that knows the releases apart. A release is a ``Region``: how it is recognised (SHA-1), the
languages it holds, how its text is stored, and an ``Addresses`` record: the file offset of every table and
routine the readers start from. ``Addresses`` has no defaults, so a release cannot be added with one missing.

A reader asks ``where(rom)`` for the addresses of the image it was given. An image that names no region (the
tests' synthetic ones) has the USA release's.

How the addresses were found: the USA ones are in the published notes (dos-notes, ffr-hmsj ``doslib``, HMS Jayne)
and confirmed by decoding. The others were found from them by ``region_finder``, which looks for each table's
contents and for the code that loads its address, and confirmed by decoding every record and comparing it with
the USA release's (``soc_region_compare``). Record sizes and counts are the same in every release (``layout``),
but for the two the Region gives: the size of a name record, and where Europe keeps its maps' records.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from legacy.common.binary import Rom
from legacy.common.errors import UnsupportedRomError

from .region_record import Addresses, Region

USA = Region(
    key="ff12_gba_us",
    sha1="6472695d69661490f78245e2982e1e676c080be7",
    encoding="us",
    languages=("en",),
    name_record_size=12,
    name_at=0,
    at=Addresses(
        map_table=0x21F274,
        map_misc_table=0x2160D0,
        map_feature_table=0x1E4F40,
        map_init_table=0x7050,
        battle_background_table=0x2176F8,
        tileset_table=0x21DC54,
        dungeon_table=0x2187F8,
        wipeout_table=0x218828,
        floor_map_table=0x217E08,
        chest_count_table=0x218400,
        chest_table=0x217FB4,
        alternate_table=0x214CA0,
        encounter_routine=0x5B85C,
        encounter_tables=0x217C00,
        slot_odds_table=0x2170A0,
        event_battle_table=0x216FB8,
        base_encounter_table=0x2177CC,
        rate_pointer_table=0x216F70,
        terrain_c6_table=0x217C94,
        world_land_table=0x217CD4,
        world_sea_table=0x217CE4,
        forced_table=0x217CF4,
        terrain_class_table=0x217020,
        terrain_rate_pointers=0x216F88,
        formation_table=0x2288B4,
        monster_table=0x1DE044,
        monster_name_table=0x1DDD38,
        monster_ai_index_table=0x22F0B8,
        ai_table=0x22F17C,
        monster_size_table=0x223644,
        monster_attack_animation_table=0x223540,
        monster_graphics_table=0x2227D8,
        bestiary_table=0x1DCA34,
        background_table=0x222604,
        random_multiplier=0x696C0,
        item_table=0x19F07C,
        item_battle_spell_table=0x226EA2,
        weapon_table=0x19F33C,
        armor_table=0x19FA58,
        name_table=0x19E650,
        weapon_graphics_table=0x22318C,
        weapon_hit_table=0x223603,
        spell_table=0x1A1980,
        spell_name_table=0x1A1650,
        spell_animation_table=0x1BE540,
        shop_table=0x1E070C,
        white_magic_shops=0x213338,
        black_magic_shops=0x213348,
        event_table_0fa0=0x7900,
        event_table_1388=0x7788,
        event_table_1f40=0x73A0,
        extra_event_table=0x6A98,
        event_item_table=0x2183B4,
        trade_table=0x218954,
        msgset_85=0x212FE8,
        msgset_92=0x213358,
        msgset_97=0x213378,
        msgset_9b=0x21359C,
        msgset_9e=0x2135DC,
        toytown_tables=(0x2137FC, 0x2138BC, 0x21397C),
        trial_kind_rows=0x213224,
        trial_count_rows=0x21329C,
        trial_dragon_formations=0x213314,
        npc_deal_table=0x21893C,
        robot_events=0x212DCC,
        robot_slots=0x212FD2,
        sprite_settings_table=0x21D2F4,
        sprite_resource_table=0x21CEC4,
        sprite_arrangement_table=0x21CCE4,
        cloud_tilemap=0x493AA4,
        cloud_tiles=0x4942B0,
        cloud_palette_blue=0x494EB4,
        cloud_palette_sunset=0x494EDC,
        cloud_sprite_pictures=0x2160A0,
        cloud_sprite_speeds=0x2160A8,
        cloud_scroll_step=0x599B0,
        dialogue=(0x211770,),
        dungeon_name_table=0x220D78,
        gil_word=0x212B78,  # " gil": literal of the chest routine's gil branch 0x0805C99E
        right_left=0x212BA4,  # literal at 0x5EEB0, beside "Yes" / "No"
    ),
)

EUROPE = Region(
    key="ff12_gba_eu",
    sha1="200c4aaae84720f56c8140f7e8d0086292121c4b",
    encoding="eu",
    languages=("en", "de", "fr", "it", "es"),
    name_record_size=8,
    name_at=0,
    at=Addresses(
        map_table=None,
        map_misc_table=0x278B40,
        map_feature_table=0x206E38,
        map_init_table=0x7050,
        battle_background_table=0x27A168,
        tileset_table=0x280A64,
        dungeon_table=0x27B268,
        wipeout_table=0x27B298,
        floor_map_table=0x27A878,
        chest_count_table=0x27AE70,
        chest_table=0x27AA24,
        alternate_table=0x278A14,
        encounter_routine=0x5E020,
        encounter_tables=0x27A670,
        slot_odds_table=0x279B10,
        event_battle_table=0x279A28,
        base_encounter_table=0x27A23C,
        rate_pointer_table=0x2799E0,
        terrain_c6_table=0x27A704,
        world_land_table=0x27A744,
        world_sea_table=0x27A754,
        forced_table=0x27A764,
        terrain_class_table=0x279A90,
        terrain_rate_pointers=0x2799F8,
        formation_table=0x285098,
        monster_table=0x1C30E8,
        monster_name_table=0x1C8220,
        monster_ai_index_table=0x286D6C,
        ai_table=0x286E30,
        monster_size_table=0x284C00,
        monster_attack_animation_table=0x284AFC,
        monster_graphics_table=0x283D94,
        bestiary_table=0x1FFFF0,
        background_table=0x283BC0,
        random_multiplier=0x6D920,
        item_table=0x1AF8B4,
        item_battle_spell_table=0x287A06,
        weapon_table=0x1AFB74,
        armor_table=0x1B0290,
        name_table=0x1AF1EC,
        weapon_graphics_table=0x284748,
        weapon_hit_table=0x284BBF,
        spell_table=0x1B6D2C,
        spell_name_table=0x1B69FC,
        spell_animation_table=0x1E468C,
        shop_table=0x2007E4,
        white_magic_shops=0x2770AC,
        black_magic_shops=0x2770BC,
        event_table_0fa0=0x7900,
        event_table_1388=0x7788,
        event_table_1f40=0x73A0,
        extra_event_table=0x6A98,
        event_item_table=0x27AE24,
        trade_table=0x27B764,
        msgset_85=0x276D5A,
        msgset_92=0x2770CC,
        msgset_97=0x2770EC,
        msgset_9b=0x277310,
        msgset_9e=0x277350,
        toytown_tables=(0x277570, 0x277630, 0x2776F0),
        trial_kind_rows=0x276F98,
        trial_count_rows=0x277010,
        trial_dragon_formations=0x277088,
        npc_deal_table=0x27B74C,
        robot_events=0x276B3E,
        robot_slots=0x276D44,
        sprite_settings_table=0x280104,
        sprite_resource_table=0x27FCD4,
        sprite_arrangement_table=0x27FAF4,
        cloud_tilemap=0x51D390,
        cloud_tiles=0x51DB9C,
        cloud_palette_blue=0x51E7A0,
        cloud_palette_sunset=0x51E7C8,
        cloud_sprite_pictures=0x278B10,
        cloud_sprite_speeds=0x278B18,
        cloud_scroll_step=0x5C104,
        dialogue=(0x220054, 0x236648, 0x24C3AC, 0x260F94, 0x275504),
        dungeon_name_table=0x2812E4,
        gil_word=0x27690C,  # " ", then the language's word (gil branch 0x0805F172)
        gil_word_block=0x1B7FE0,
        right_left_blocks=(0x1B7F78, 0x1B7FB4),  # literals at 0x616AC, 0x616BC
        dialogue_list=0x20DEA8,
        map_record_routine=(0x6A548, 0x193114),
    ),
)

# Its text is written in kana or with kanji as the player's setting says (byte 0xB90, bit 2). The kanji form is read
# here wherever there are two, as FF1 PR's own Japanese is written with kanji:
# - dialogue: kana table 0x2088A0, kanji table 0x1F4A98 (routine 0x08054CA8);
# - key items, items, weapons, armour: a record's kana name at +0, its kanji name at +4 (routine 0x0807DB50). They
#   differ for 24 key items; every other record has the same name twice. Their texts exist once;
# - the four dungeons: kana list 0x2179C8, kanji list 0x217A2C (routine 0x0806467C, the name shown on arrival;
#   0x0806477C, which the menu and the save list call, knows only the kana list).
# Monsters, spells and abilities, and the gil word exist once, in kana. The other pairs the setting picks between
# are not read by the extractor: the ending (0x1CF9D0, 0x1D02E0) and the prologue (0x1D0CEC, 0x1D0EC0).
JAPAN_REV_1 = Region(
    key="ff12_gba_jp",
    sha1="3d1c580b9b3007f6f910d80f4c7421f5d2e19dbe",
    encoding="jp",
    languages=("ja",),
    name_record_size=12,
    name_at=4,
    at=Addresses(
        map_table=0x215EE8,
        map_misc_table=0x20CD34,
        map_feature_table=0x1DAE6C,
        map_init_table=0x7050,
        battle_background_table=0x20E35C,
        tileset_table=0x2148B4,
        dungeon_table=0x20F45C,
        wipeout_table=0x20F48C,
        floor_map_table=0x20EA6C,
        chest_count_table=0x20F064,
        chest_table=0x20EC18,
        alternate_table=0x20BDC4,
        encounter_routine=0x5AC2C,
        encounter_tables=0x20E864,
        slot_odds_table=0x20DD04,
        event_battle_table=0x20DC1C,
        base_encounter_table=0x20E430,
        rate_pointer_table=0x20DBD4,
        terrain_c6_table=0x20E8F8,
        world_land_table=0x20E938,
        world_sea_table=0x20E948,
        forced_table=0x20E958,
        terrain_class_table=0x20DC84,
        terrain_rate_pointers=0x20DBEC,
        formation_table=0x21F0A8,
        monster_table=0x1D5324,
        monster_name_table=0x1D5018,
        monster_ai_index_table=0x225318,
        ai_table=0x2253DC,
        monster_size_table=0x21A2E8,
        monster_attack_animation_table=0x21A1E4,
        monster_graphics_table=0x21947C,
        bestiary_table=0x1D41D4,
        background_table=0x2192A8,
        random_multiplier=0x68AC0,
        item_table=0x19A4AC,
        item_battle_spell_table=0x21D666,
        weapon_table=0x19A76C,
        armor_table=0x19AE88,
        name_table=0x199A80,
        weapon_graphics_table=0x219E30,
        weapon_hit_table=0x21A2A7,
        spell_table=0x19C7A8,
        spell_name_table=0x19C478,
        spell_animation_table=0x1B5D50,
        shop_table=0x1D74AC,
        white_magic_shops=0x20A45C,
        black_magic_shops=0x20A46C,
        event_table_0fa0=0x78EC,
        event_table_1388=0x7774,
        event_table_1f40=0x73A0,
        extra_event_table=0x6A98,
        event_item_table=0x20F018,
        trade_table=0x20F5B4,
        msgset_85=0x20A10A,
        msgset_92=0x20A47C,
        msgset_97=0x20A49C,
        msgset_9b=0x20A6C0,
        msgset_9e=0x20A700,
        toytown_tables=(0x20A920, 0x20A9E0, 0x20AAA0),
        trial_kind_rows=0x20A348,
        trial_count_rows=0x20A3C0,
        trial_dragon_formations=0x20A438,
        npc_deal_table=0x20F59C,
        robot_events=0x209EEE,
        robot_slots=0x20A0F4,
        sprite_settings_table=0x213F54,
        sprite_resource_table=0x213B24,
        sprite_arrangement_table=0x213944,
        cloud_tilemap=0x4AA5D8,
        cloud_tiles=0x4AADE4,
        cloud_palette_blue=0x4AB9E8,
        cloud_palette_sunset=0x4ABA10,
        cloud_sprite_pictures=0x20CD04,
        cloud_sprite_speeds=0x20CD0C,
        cloud_scroll_step=0x58D9E,
        dialogue=(0x1F4A98,),
        dungeon_name_table=0x217A2C,
        gil_word=0x209CA8,  # gil branch 0x0805BD72
        right_left=0x209CD0,  # literal at 0x5E284, beside "Yes" / "No"
    ),
)

REGIONS: tuple[Region, ...] = (USA, EUROPE, JAPAN_REV_1)
_BY_SHA1 = {r.sha1: r for r in REGIONS}
_BY_KEY = {r.key: r for r in REGIONS}


def by_sha1(sha1: str) -> Region:
    """The release with this SHA-1; any other dump is refused, never guessed."""
    region = _BY_SHA1.get(sha1)
    if region is None:
        raise UnsupportedRomError(
            f"no addresses for the dump with SHA-1 {sha1}; known: "
            + ", ".join(r.key for r in REGIONS)
        )
    return region


def by_key(key: str) -> Region | None:
    """The release ``legacy.common.rom`` calls ``key``; None for another game's."""
    return _BY_KEY.get(key)


class RegionRom(Rom):
    """An image of a known release."""

    def __init__(self, data: bytes, region: Region) -> None:
        super().__init__(data)
        self.region = region


def open_rom(path: Path) -> RegionRom:
    """The dump at ``path``, recognised by its SHA-1."""
    data = path.read_bytes()
    return RegionRom(data, by_sha1(hashlib.sha1(data).hexdigest()))


def region_of(rom: Rom) -> Region:
    return rom.region if isinstance(rom, RegionRom) else USA


def where(rom: Rom) -> Addresses:
    """The addresses of the release ``rom`` is."""
    return region_of(rom).at
