"""What is known of one release of Dawn of Souls: the records ``regions`` holds one of per release."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Addresses:
    """File offsets. The comment on each says what confirmed it in the USA release."""

    # --- maps
    # 32-byte records (Europe: none in the ROM; its start-up code writes them, see ``map_record_routine``)
    map_table: int | None
    map_misc_table: (
        int  # 8 bytes: exit list pointer, u16 music, u16 encounter-rate index
    )
    map_feature_table: int  # one pointer per map to its feature list
    map_init_table: int  # one pointer per map to the script run when the map loads
    battle_background_table: int  # one byte per map; literal of the encounter routine
    tileset_table: int  # 36-byte records of nine pointers
    # --- Soul of Chaos dungeons
    dungeon_table: int  # 12-byte records; literal of the floor generator
    wipeout_table: int  # 16-byte records, one a dungeon
    floor_map_table: int  # 12-byte records indexed by map id
    chest_count_table: int  # pointer per map group to chests-per-floor bytes
    chest_table: int  # the fixed chests' contents, one word each
    alternate_table: int  # the ids the generator picks from for ALTERNATE_MAP
    # --- encounters
    encounter_routine: (
        int  # the routine that picks a floor's table; its jumps and literals follow
    )
    encounter_tables: (
        int  # every table the routine loads lies in the 0x400 bytes from here
    )
    slot_odds_table: int  # 64 bytes: the slot chosen for each roll of 0..63
    event_battle_table: int  # literal of the battle command's handler; 4-byte records
    base_encounter_table: (
        int  # 8 formation bytes per map, for maps below the floor maps
    )
    rate_pointer_table: int  # rate rows, indexed by a map's rate index minus 1
    terrain_c6_table: int  # Whisperwind 0xC6's battles by terrain, four tiers
    world_land_table: int  # Hellfire's small worlds, one tier each
    world_sea_table: int
    forced_table: int  # Hellfire 0x8E's certain battles
    terrain_class_table: int  # the rate class of each terrain
    terrain_rate_pointers: int  # class -> a rate row
    # --- battles
    formation_table: int  # 20-byte records
    monster_table: int  # 32-byte records
    monster_name_table: int  # one text pointer per monster
    monster_ai_index_table: int  # one byte per monster
    ai_table: int  # 16-byte records
    monster_size_table: int  # one byte per monster; literal of the battle loader
    monster_attack_animation_table: int  # one byte per monster
    monster_graphics_table: int  # three pointers per monster; literal of the loader
    bestiary_table: int  # 4-byte records
    background_table: int  # battle backgrounds, 12-byte records
    random_multiplier: int  # literal of the battle's random number routine
    # --- items and magic
    item_table: int  # 16-byte records
    item_battle_spell_table: int  # u16 per item: the spell cast when used in battle
    weapon_table: int  # 28-byte records
    armor_table: int  # 28-byte records
    name_table: int  # key items, items, weapons and armour in one run of name records
    weapon_graphics_table: int  # three pointers per weapon
    weapon_hit_table: int  # one byte per weapon
    spell_table: int  # 16-byte records
    spell_name_table: int  # two pointers each: name, description
    spell_animation_table: int  # 16-byte records
    shop_table: int  # 8-byte entries
    white_magic_shops: int  # Mysidia's mages: eight shops each
    black_magic_shops: int
    # --- events and text
    event_table_0fa0: int  # events 0xFA0-0xFAA
    event_table_1388: int  # events 0x1388-0x13CC
    event_table_1f40: int  # events 0x1F40-0x202F
    extra_event_table: (
        int  # event ids from FIRST_EXTRA_EVENT up to the map scripts' table
    )
    event_item_table: int  # u16 per index: what the item command gives or checks
    trade_table: int  # 4-byte records of the item command's trade list
    msgset_85: int  # Whisperwind's giant beavers
    msgset_92: int  # Mysidia's chatter mages
    msgset_97: int  # the lost souls
    msgset_9b: int  # Lifespring's library scholars
    msgset_9e: int  # the water castle's undead soldiers
    toytown_tables: tuple[int, int, int]  # one a hide-and-seek pattern
    trial_kind_rows: int  # Dark Bahamut's dragon trial
    trial_count_rows: int
    trial_dragon_formations: int
    npc_deal_table: int  # NpcRandInit's records
    robot_events: int
    robot_slots: int
    # --- field sprites and the sky
    sprite_settings_table: int  # 12 bytes a sprite id
    sprite_resource_table: int
    sprite_arrangement_table: int
    cloud_tilemap: int
    cloud_tiles: int
    cloud_palette_blue: int
    cloud_palette_sunset: int
    cloud_sprite_pictures: int
    cloud_sprite_speeds: int
    cloud_scroll_step: int  # the instruction that adds the layer's step a frame
    # --- text outside those tables
    dialogue: tuple[int, ...]  # one table per language, in ``Region.languages`` order
    dungeon_name_table: int
    gil_word: int  # the word the chest routine puts after an amount
    gil_word_block: int | None = (
        None  # Europe: a pointer per language to the word itself
    )
    # the words of the Right / Left choice (the yes-or-no command's mode bit 0): one string of two rows,
    # or in Europe a pointer block for each word
    right_left: int | None = None
    right_left_blocks: tuple[int, int] | None = None
    dialogue_list: int | None = None  # Europe: five pointers, its dialogue tables
    # Europe: the start-up routine that writes the map records, and the memory clear it calls (eu_maps)
    map_record_routine: tuple[int, int] | None = None


@dataclass(frozen=True)
class Region:
    """One release of the game."""

    key: str  # its name in legacy.common.rom
    sha1: str
    encoding: str  # "us", "eu" or "jp": how a string's bytes are read (text_langs)
    # the FF1 PR languages its text is in; the first is the one the mod's lines are made in
    languages: tuple[str, ...]
    name_record_size: (
        int  # bytes of an item name record; its description pointer is the last word
    )
    # where in an item name record the pointer to its name is (Japan: the kana name's, then the kanji name's)
    name_at: int
    at: Addresses

    @property
    def language(self) -> str:
        return self.languages[0]

    @property
    def blocks(self) -> bool:
        """A name's pointer leads to a block of one pointer per language, not to the string."""
        return len(self.languages) > 1
