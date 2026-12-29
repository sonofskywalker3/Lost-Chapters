"""Record sizes, counts and ids in the FF1 half of Dawn of Souls: the same in every release.

Where each release keeps the tables is in ``regions``.
"""

from __future__ import annotations

# --- Maps -------------------------------------------------------------------------------------
MAP_COUNT = 212  # the map-init pointer table has 212 entries before the next table
MAP_RECORD_SIZE = 32
MAP_MISC_RECORD_SIZE = 8
FIRST_EXTRA_MAP = 0x78  # first Soul of Chaos map (the Earthgift Shrine entrance)
LAST_EXTRA_MAP = 0xD3
# Maps from here on have a floor record; the stair code compares with 0x87.
FIRST_FLOOR_MAP = 0x87

# --- Tilesets ---------------------------------------------------------------------------------
TILESET_RECORD_SIZE = 36
TILESET_COUNT = 60  # record 60 is empty
FIRST_EXTRA_TILESET = 46  # no base-game map (ids below 0x78) uses a tileset from 46 up

# --- Soul of Chaos dungeons -------------------------------------------------------------------
DUNGEON_RECORD_SIZE = 12
# where a wipe-out in a dungeon revives the party: map, then the cell in pixels (one record a
# dungeon; HMS Jayne events/battles.md "Wiping out in a dungeon")
WIPEOUT_RECORD_SIZE = 16
# the bestiary: monster id, battle background, 0, 0; one a monster, in id order
BESTIARY_RECORD_SIZE = 4
DUNGEON_COUNT = 4
FLOOR_MAP_RECORD_SIZE = 12  # indexed by map id, valid from FIRST_FLOOR_MAP
# the fixed chests' contents, one word each (HMS Jayne ids/chests.md; 0xFC-0xFF are the Soul of
# Chaos boss chests)
CHEST_TABLE_COUNT = 256
GROUP_COUNT = 23  # the encounter routine rejects groups above 0x16
ALTERNATE_MAP = 0x95  # the generator swaps this map for one of ALTERNATE_COUNT ids
ALTERNATE_COUNT = 3
# The encounter routine (0x5B85C in the USA release), from its first byte: the jump table, one
# per group, and its end. Every table it loads lies in one run of bytes.
ENCOUNTER_GROUP_JUMPS = 0x94
ENCOUNTER_ROUTINE_SIZE = 0x14C
ENCOUNTER_TABLES_SIZE = 0x400
ENCOUNTER_TIERS = 4
ENCOUNTER_SLOTS = 8
FLOORS_PER_TIER = 10  # the routine divides the floor counter by 10
SLOT_ODDS_ROLLS = 64

# --- Battles ----------------------------------------------------------------------------------
FORMATION_RECORD_SIZE = 20
FORMATION_COUNT = 369
FIRST_EXTRA_FORMATION = 0x100
MONSTER_RECORD_SIZE = 32
MONSTER_COUNT = 195
# 0x80-0x90 are the guest bosses, the rest are regular monsters.
FIRST_EXTRA_MONSTER = 0x80
LAST_BOSS_MONSTER = 0x90  # the sprite loader 0x75074 tests for 0x80..0x90
AI_RECORD_SIZE = 16
MONSTER_GRAPHICS_RECORD_SIZE = 12  # three pointers per monster

# --- Items and magic --------------------------------------------------------------------------
ITEM_RECORD_SIZE = 16
ITEM_COUNT = 44
WEAPON_COUNT = 65
ARMOR_COUNT = 71
EQUIPMENT_RECORD_SIZE = 28
WEAPON_GRAPHICS_RECORD_SIZE = 12  # tile art, palette, object list
# the names are one run of records: the first of each kind, and how many there are in all
FIRST_NAME = {"key_item": 0, "item": 37, "weapon": 81, "armor": 146}
NAME_COUNT = 217
SPELL_RECORD_SIZE = 16
SPELL_COUNT = 116
SPELL_NAME_RECORD_SIZE = 8
SPELL_ANIMATION_RECORD_SIZE = 16
FIRST_MONSTER_ABILITY = 0x41  # AI ability bytes are stored relative to this spell id
FIRST_EXTRA_ABILITY = 0x5B  # the eleven abilities only the guest bosses use
LAST_EXTRA_ABILITY = 0x65
FIRST_EXTRA_WEAPON = 0x29
EXTRA_ARMOR_RANGES = ((0x11, 0x1B), (0x25, 0x29), (0x31, 0x39), (0x42, 0x46))

# --- Chests -----------------------------------------------------------------------------------
# Chest routine 0x5C91C: a negative word is an item, else gil.
CHEST_ITEM_FLAG = 0x80000000

# --- Events and text --------------------------------------------------------------------------
FIRST_EXTRA_EVENT = 0x2328
EXTRA_EVENT_COUNT = 366  # up to the map scripts' table

# Dark Bahamut's dragon trial on Lifespring 0xA4 (ROM, read in its handlers 0x8A/0x8C/0x8D):
# 10 rows of three dragon kinds, 10 rows of three counts, the nine kinds' formations (words)
TRIAL_ROWS = 10
TRIAL_KINDS = 9
# its texts (printf templates): the quota, then what remains with three, two or one kinds left
TRIAL_TEXTS = {"ask": 0x2A3, "left_3": 0x2A4, "left_2": 0x41F, "left_1": 0x420}
# Whisperwind 0xC8's sage (EvtGBMsgSet 0x85): his task and his asking again, with R and L
BEAVER_TEXTS = {"ask": 0x2EB, "again": 0x2EC}
BEAVER_MOST = 10  # EvtGBWorkInit 0x80: R and L are each 1-10
# NpcRandInit (0x74, handler 0x08061678): its index -> (pointer, count) of an event table dealt
# to a floor's event-less NPCs (index 0 Feyhome 0xBC, 1 the dwarves of 0xB7; index 2, the robots,
# has none: it reads the two tables below)
NPC_DEAL_RECORD_SIZE = 8
NPC_DEAL_SHUFFLED = 2  # indexes 0 and 1
# the robots' events by their slot's value: 0 nothing, 1 part A, 2 part B; their slots: 0xC1's
# NPC 2 + i -> 0-31
ROBOT_EVENT_COUNT = 3
ROBOT_SLOT_COUNT = 22
