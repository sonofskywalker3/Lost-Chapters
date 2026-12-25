"""File offsets, record sizes and counts in the FF1 half of Dawn of Souls (USA).

Every table address was first taken from published notes (dos-notes, ffr-hmsj ``doslib``) and then
confirmed by decoding it: the comment on each constant says what confirmed it. "Literal" means the
address appears in the literal pool of the named routine.
"""

from __future__ import annotations

# --- Maps -------------------------------------------------------------------------------------
MAP_COUNT = 212  # the map-init pointer table at MAP_INIT_TABLE has 212 entries before the next table
MAP_TABLE = 0x21F274  # 32-byte records; decoded sizes match the rendered maps
MAP_RECORD_SIZE = 32
# 8 bytes: exit list pointer, u16 music, u16 encounter-rate index.
MAP_MISC_TABLE = 0x2160D0
MAP_MISC_RECORD_SIZE = 8
MAP_FEATURE_TABLE = 0x1E4F40  # one pointer per map to its feature list
MAP_INIT_TABLE = 0x7050  # one pointer per map to the script run when the map loads
# One byte per map; literal of the encounter routine 0x5B398.
BATTLE_BACKGROUND_TABLE = 0x2176F8
FIRST_EXTRA_MAP = 0x78  # first Soul of Chaos map (the Earthgift Shrine entrance)
LAST_EXTRA_MAP = 0xD3
# Maps from here on have a floor record; the stair code compares with 0x87.
FIRST_FLOOR_MAP = 0x87

# --- Tilesets ---------------------------------------------------------------------------------
TILESET_TABLE = 0x21DC54  # 36-byte records of nine pointers
TILESET_RECORD_SIZE = 36
TILESET_COUNT = 60  # record 60 is empty
FIRST_EXTRA_TILESET = 46  # no base-game map (ids below 0x78) uses a tileset from 46 up

# --- Soul of Chaos dungeons -------------------------------------------------------------------
DUNGEON_TABLE = 0x2187F8  # 12-byte records; literal of the floor generator 0x64DDC
DUNGEON_RECORD_SIZE = 12
# where a wipe-out in a dungeon revives the party: map, then the cell in pixels (16-byte records,
# one a dungeon; HMS Jayne events/battles.md "Wiping out in a dungeon")
WIPEOUT_TABLE = 0x218828
# the bestiary: 4-byte records (monster id, battle background, 0, 0), one a monster, in id order
BESTIARY_TABLE = 0x1DCA34
BESTIARY_RECORD_SIZE = 4
WIPEOUT_RECORD_SIZE = 16
DUNGEON_COUNT = 4
# 12-byte records indexed by map id (valid from FIRST_FLOOR_MAP).
FLOOR_MAP_TABLE = 0x217E08
FLOOR_MAP_RECORD_SIZE = 12
# Pointer per map group to chests-per-floor bytes; generator literal.
CHEST_COUNT_TABLE = 0x218400
# the fixed chests' contents, one word each (HMS Jayne ids/chests.md; 0xFC-0xFF are the Soul of
# Chaos boss chests)
CHEST_TABLE = 0x217FB4
CHEST_TABLE_COUNT = 256
GROUP_COUNT = 23  # the encounter routine rejects groups above 0x16
ALTERNATE_MAP = 0x95  # the generator swaps this map for one of ALTERNATE_COUNT ids
ALTERNATE_TABLE = 0x214CA0  # the ids it picks from; generator literal
ALTERNATE_COUNT = 3
# Jump table of the encounter routine, one per group.
ENCOUNTER_ROUTINE_GROUP_JUMPS = 0x5B8F0
ENCOUNTER_ROUTINE_START = 0x5B85C
ENCOUNTER_ROUTINE_END = 0x5B9A8
ENCOUNTER_TABLE_REGION = (
    0x217C00,
    0x218000,
)  # every table the routine loads lies in here
ENCOUNTER_TIERS = 4
ENCOUNTER_SLOTS = 8
FLOORS_PER_TIER = 10  # the routine divides the floor counter by 10
SLOT_ODDS_TABLE = 0x2170A0  # 64 bytes: the slot chosen for each roll of 0..63
SLOT_ODDS_ROLLS = 64

# --- Battles ----------------------------------------------------------------------------------
FORMATION_TABLE = 0x2288B4  # 20-byte records
FORMATION_RECORD_SIZE = 20
FORMATION_COUNT = 369
FIRST_EXTRA_FORMATION = 0x100
MONSTER_TABLE = 0x1DE044  # 32-byte records (the first of four identical copies)
MONSTER_RECORD_SIZE = 32
MONSTER_COUNT = 195
MONSTER_NAME_TABLE = 0x1DDD38  # one text pointer per monster
# 0x80-0x90 are the guest bosses, the rest are regular monsters.
FIRST_EXTRA_MONSTER = 0x80
LAST_BOSS_MONSTER = 0x90  # the sprite loader 0x75074 tests for 0x80..0x90
MONSTER_AI_INDEX_TABLE = 0x22F0B8  # one byte per monster
AI_TABLE = 0x22F17C  # 16-byte records
AI_RECORD_SIZE = 16
# One byte per monster; literal of the battle loader 0x74EB4.
MONSTER_SIZE_TABLE = 0x223644
MONSTER_ATTACK_ANIMATION_TABLE = 0x223540  # one byte per monster
# Three pointers per monster; literal of the loader 0x75208.
MONSTER_GRAPHICS_TABLE = 0x2227D8
MONSTER_GRAPHICS_RECORD_SIZE = 12

# --- Items and magic --------------------------------------------------------------------------
ITEM_TABLE = 0x19F07C  # 16-byte records
ITEM_RECORD_SIZE = 16
ITEM_COUNT = 44
ITEM_BATTLE_SPELL_TABLE = 0x226EA2  # u16 per item: the spell cast when used in battle
WEAPON_TABLE = 0x19F33C  # 28-byte records
WEAPON_COUNT = 65
ARMOR_TABLE = 0x19FA58  # 28-byte records
ARMOR_COUNT = 71
EQUIPMENT_RECORD_SIZE = 28
KEY_ITEM_NAME_TABLE = 0x19E650  # three pointers each: name, name, description
ITEM_NAME_TABLE = 0x19E80C
WEAPON_NAME_TABLE = 0x19EA1C
# Three pointers per weapon (tile art, palette, object list); the hit a blow shows, one byte.
WEAPON_GRAPHICS_TABLE = 0x22318C
WEAPON_GRAPHICS_RECORD_SIZE = 12
WEAPON_HIT_TABLE = 0x223603
ARMOR_NAME_TABLE = 0x19ED28
NAME_RECORD_SIZE = 12
SPELL_TABLE = 0x1A1980  # 16-byte records
SPELL_RECORD_SIZE = 16
SPELL_COUNT = 116
SPELL_NAME_TABLE = 0x1A1650  # two pointers each: name, description
SPELL_NAME_RECORD_SIZE = 8
SPELL_ANIMATION_TABLE = 0x1BE540  # 16-byte records, one per spell id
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
EXTRA_EVENT_TABLE = 0x6A98  # pointers for event ids from FIRST_EXTRA_EVENT
FIRST_EXTRA_EVENT = 0x2328
EXTRA_EVENT_COUNT = (MAP_INIT_TABLE - EXTRA_EVENT_TABLE) // 4
EVENT_TEXT_TABLE = 0x211770  # one text pointer per dialogue id
EVENT_ITEM_TABLE = 0x2183B4  # u32 per index: what the item command gives or checks

# Dark Bahamut's dragon trial on Lifespring 0xA4 (ROM, read in its handlers 0x8A/0x8C/0x8D):
# 10 rows of three dragon kinds, 10 rows of three counts, the nine kinds' formations (words)
TRIAL_KIND_ROWS = 0x213224
TRIAL_COUNT_ROWS = 0x21329C
TRIAL_DRAGON_FORMATIONS = 0x213314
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
NPC_DEAL_TABLE = 0x21893C
NPC_DEAL_RECORD_SIZE = 8
NPC_DEAL_SHUFFLED = 2  # indexes 0 and 1
ROBOT_EVENTS = (
    0x212DCC  # the robots' events by their slot's value: 0 nothing, 1 part A, 2 part B
)
ROBOT_EVENT_COUNT = 3
ROBOT_SLOTS = 0x212FD2  # 0xC1's NPC 2 + i -> robot slot (0-31)
ROBOT_SLOT_COUNT = 22
