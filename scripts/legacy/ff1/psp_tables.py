"""Data tables of the PSP release, read from the game executable (``BOOT.BIN``, a plain ELF).

The PSP executable carries the Game Boy Advance tables almost unchanged, at fixed file offsets.
Every offset below was found by searching the executable for rows copied from the Advance ROM
and then counting rows up to the next table; the row layouts are the Advance ones except where
noted:

* monsters: 36-byte rows (the Advance row plus four trailing bytes), 203 rows. Ids 0xC3-0xCA are
  the eight PSP-only superboss rows;
* monster AI: one AI id per monster, then 16-byte AI rows (two chances, eight spell slots, four
  ability slots; ability slot value + 0x41 is a spell-table id);
* spells and abilities: 14-byte rows (the Advance row with a 16-bit price);
* weapons and armour: 28-byte rows. Armour rows are grouped by slot, so the PSP-only pieces sit
  in the middle of the table and PSP armour ids differ from the Advance ids;
* name ids: one (name id, description id) pair of u16 per item, weapon and armour row. The
  string banks are not in row order, so a row's name is ``names[pair[0]]``;
* formations: 15-byte rows (config, cannot-run flag, surprise rate, then four groups of monster
  id, minimum, maximum), 616 rows.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Any

from legacy.common.errors import FormatError

ELF_MAGIC = b"\x7fELF"

# Found by searching for Advance monster rows; row 0xC2 is followed by the eight new rows and
# then by unrelated data.
MONSTER_TABLE = 0x148480
MONSTER_ROW_BYTES = 36
MONSTER_COUNT = 203
FIRST_PSP_ONLY_MONSTER = 0xC3
# Found by searching for the Advance AI-id table and AI rows; the id table is one byte per
# monster and the rows follow it directly.
MONSTER_AI_ID_TABLE = 0x147180
AI_TABLE = 0x14724C
AI_ROW_BYTES = 16
AI_COUNT = 77
AI_SPELL_SLOTS = (2, 10)
AI_ABILITY_SLOTS = (11, 15)
AI_EMPTY_SLOT = 0xFF
FIRST_ABILITY_SPELL_ID = 0x41
# Found by searching for Advance spell rows (first 12 bytes match for all shared rows).
SPELL_TABLE = 0x150D60
SPELL_ROW_BYTES = 14
SPELL_COUNT = 117
PLAYER_SPELL_COUNT = 64
SPELLS_PER_LEVEL = 8
SPELLS_PER_SCHOOL_LEVEL = 4
WHITE_SPELL_NAMES = 32
# Found by searching for Advance weapon and armour rows; counts run to the next table.
WEAPON_TABLE = 0x14FC04
WEAPON_COUNT = 68
ARMOR_TABLE = 0x150374
ARMOR_COUNT = 76
EQUIPMENT_ROW_BYTES = 28
# Found by searching, at every stride, for the name order of the first weapons.
WEAPON_NAME_IDS = 0x14F704
ARMOR_NAME_IDS = 0x14F814
NAME_ID_PAIR_BYTES = 4
# Names past these counts were added by the PSP release (the Advance game has 64 weapon names
# and 70 armour names); that is how the PSP-only pieces are picked out.
ADVANCE_WEAPON_NAMES = 64
ADVANCE_ARMOR_NAMES = 70
# Found by searching for single-monster groups of the superboss ids; rows run up to the AI-id
# table.
FORMATION_TABLE = 0x144D68
FORMATION_ROW_BYTES = 15
FORMATION_COUNT = 616
FORMATION_GROUPS = 4
FORMATION_EMPTY_MONSTER = 0xFF
# The Advance game ends at formation 0x170; rows up to 0x1FF are identical placeholders and
# everything from 0x200 was added for the PSP-only dungeon.
FIRST_PSP_ONLY_FORMATION = 0x200
DROP_TYPES = ("key_item", "item", "weapon", "armor")
DROP_WEAPON = 2
DROP_ARMOR = 3


@dataclass(frozen=True)
class Names:
    """Decoded string banks needed to name table rows."""

    monsters: list[str]
    spells: list[str]
    abilities: list[str]
    weapons: list[str]
    armor: list[str]


def check_executable(boot: bytes) -> None:
    if boot[: len(ELF_MAGIC)] != ELF_MAGIC:
        raise FormatError("BOOT.BIN is not a plain ELF executable")
    if len(boot) < SPELL_TABLE + SPELL_ROW_BYTES * SPELL_COUNT:
        raise FormatError("BOOT.BIN is too short to hold the data tables")


def _row(boot: bytes, table: int, size: int, index: int, count: int) -> bytes:
    if not 0 <= index < count:
        raise FormatError(f"row {index} is outside a table of {count} rows")
    start = table + size * index
    row = boot[start : start + size]
    if len(row) != size:
        raise FormatError(f"table row at 0x{start:X} is cut short")
    return row


def _name(names: list[str], index: int) -> str | None:
    return names[index] if 0 <= index < len(names) else None


def spell_name(names: Names, spell_id: int) -> str | None:
    """Name a spell-table id. Player spells are banked white magic first, then black."""
    if spell_id >= FIRST_ABILITY_SPELL_ID:
        return _name(names.abilities, spell_id - FIRST_ABILITY_SPELL_ID)
    if not 1 <= spell_id <= PLAYER_SPELL_COUNT:
        return None
    level, slot = divmod(spell_id - 1, SPELLS_PER_LEVEL)
    index = level * SPELLS_PER_SCHOOL_LEVEL + slot % SPELLS_PER_SCHOOL_LEVEL
    if slot >= SPELLS_PER_SCHOOL_LEVEL:
        index += WHITE_SPELL_NAMES
    return _strip_icon(_name(names.spells, index))


def _strip_icon(text: str | None) -> str | None:
    if text is not None and text.startswith("{") and "}" in text:
        return text[text.index("}") + 1 :]
    return text


def _icon(text: str | None) -> int | None:
    if text is not None and text.startswith("{") and "}" in text:
        return int(text[1 : text.index("}")], 16)
    return None


def equipment_name_id(boot: bytes, table: int, row_id: int) -> int:
    return struct.unpack_from("<H", boot, table + NAME_ID_PAIR_BYTES * row_id)[0]


def drop_name(boot: bytes, names: Names, drop_type: int, drop_id: int) -> str | None:
    if drop_type == DROP_WEAPON and drop_id < WEAPON_COUNT:
        bank, table = names.weapons, WEAPON_NAME_IDS
    elif drop_type == DROP_ARMOR and drop_id < ARMOR_COUNT:
        bank, table = names.armor, ARMOR_NAME_IDS
    else:
        return None
    return _strip_icon(_name(bank, equipment_name_id(boot, table, drop_id)))


def read_monster(boot: bytes, names: Names, monster_id: int) -> dict[str, Any]:
    row = _row(boot, MONSTER_TABLE, MONSTER_ROW_BYTES, monster_id, MONSTER_COUNT)
    exp, gil, hp, morale, ai_id = struct.unpack_from("<HHHBB", row, 0)
    evasion, defense, hits, accuracy, attack, agility, intellect, crit = row[8:16]
    status_element = struct.unpack_from("<H", row, 16)[0]
    status_ailment, family, magic_defense, unknown_21 = row[18:22]
    weak, resist = struct.unpack_from("<HH", row, 22)
    drop_type, drop_id, drop_chance = row[26:29]
    return {
        "id": monster_id,
        "name": _name(names.monsters, monster_id),
        "exp": exp,
        "gil": gil,
        "hp": hp,
        "morale": morale,
        "ai_id": ai_id,
        "evasion": evasion,
        "defense": defense,
        "hits": hits,
        "accuracy": accuracy,
        "attack": attack,
        "agility": agility,
        "intellect": intellect,
        "crit_rate": crit,
        "status_attack_element": status_element,
        "status_attack_ailment": status_ailment,
        "family": family,
        "magic_defense": magic_defense,
        "unknown_21": unknown_21,
        "weak": weak,
        "resist": resist,
        "drop_type": DROP_TYPES[drop_type]
        if drop_type < len(DROP_TYPES)
        else drop_type,
        "drop_id": drop_id,
        "drop_name": drop_name(boot, names, drop_type, drop_id),
        "drop_chance": drop_chance,
        "unknown_29": list(row[29:32]),
        "unknown_32": struct.unpack_from("<i", row, 32)[0],
    }


def read_spell(boot: bytes, names: Names, spell_id: int) -> dict[str, Any]:
    row = _row(boot, SPELL_TABLE, SPELL_ROW_BYTES, spell_id, SPELL_COUNT)
    usage, target, power, element, effect, animation, accuracy, level, mp, price = (
        struct.unpack("<BBHHBBBBHH", row)
    )
    return {
        "id": spell_id,
        "name": spell_name(names, spell_id),
        "usage": usage,
        "target": target,
        "power": power,
        "element": element,
        "effect_type": effect,
        "animation": animation,
        "accuracy": accuracy,
        "spell_level": level,
        "mp_cost": mp,
        "price": price,
    }


def read_ai(boot: bytes, names: Names, monster_id: int) -> dict[str, Any]:
    """Decode a monster's AI row: two chances and two cyclic queues (spells, abilities)."""
    if not 0 <= monster_id < MONSTER_COUNT:
        raise FormatError(f"monster {monster_id} has no AI id")
    ai_id = boot[MONSTER_AI_ID_TABLE + monster_id]
    row = _row(boot, AI_TABLE, AI_ROW_BYTES, ai_id, AI_COUNT)
    spells = [v for v in row[slice(*AI_SPELL_SLOTS)] if v != AI_EMPTY_SLOT]
    abilities = [
        v + FIRST_ABILITY_SPELL_ID
        for v in row[slice(*AI_ABILITY_SLOTS)]
        if v != AI_EMPTY_SLOT
    ]
    return {
        "monster_id": monster_id,
        "ai_id": ai_id,
        "spell_chance": row[0],
        "ability_chance": row[1],
        "spells": [{"id": v, "name": spell_name(names, v)} for v in spells],
        "abilities": [{"id": v, "name": spell_name(names, v)} for v in abilities],
        "unknown_10": row[10],
        "unknown_15": row[15],
    }


def read_weapon(boot: bytes, names: Names, weapon_id: int) -> dict[str, Any]:
    row = _row(boot, WEAPON_TABLE, EQUIPMENT_ROW_BYTES, weapon_id, WEAPON_COUNT)
    sort, equip, attack, accuracy, evasion, spell, element, family = struct.unpack_from(
        "<HHBBBBHB", row, 0
    )
    strength, stamina, agility, intellect = struct.unpack_from("<4b", row, 11)
    crit, hp_bonus, mp_bonus = row[15:18]
    unknown_18, price, sell = struct.unpack_from("<HII", row, 18)
    name_id = equipment_name_id(boot, WEAPON_NAME_IDS, weapon_id)
    raw_name = _name(names.weapons, name_id)
    return {
        "id": weapon_id,
        "name": _strip_icon(raw_name),
        "name_id": name_id,
        "icon": _icon(raw_name),
        "sort_order": sort,
        "equip_classes": equip,
        "attack": attack,
        "accuracy": accuracy,
        "evasion": evasion,
        "spell_cast": spell,
        "spell_cast_name": spell_name(names, spell) if spell else None,
        "element": element,
        "strong_vs_family": family,
        "strength": strength,
        "stamina": stamina,
        "agility": agility,
        "intellect": intellect,
        "crit_rate": crit,
        "hp_bonus_percent": hp_bonus,
        "mp_bonus_percent": mp_bonus,
        "unknown_18": unknown_18,
        "price": price,
        "sell_price": sell,
    }


def read_armor(boot: bytes, names: Names, armor_id: int) -> dict[str, Any]:
    row = _row(boot, ARMOR_TABLE, EQUIPMENT_ROW_BYTES, armor_id, ARMOR_COUNT)
    sort, equip, defense, weight, evasion, spell, resist = struct.unpack_from(
        "<HHBBBBH", row, 0
    )
    strength, stamina, agility, intellect = struct.unpack_from("<4b", row, 10)
    hp_bonus, mp_bonus = row[14:16]
    unknown_16, price, sell = struct.unpack_from("<III", row, 16)
    name_id = equipment_name_id(boot, ARMOR_NAME_IDS, armor_id)
    raw_name = _name(names.armor, name_id)
    return {
        "id": armor_id,
        "name": _strip_icon(raw_name),
        "name_id": name_id,
        "icon": _icon(raw_name),
        "sort_order": sort,
        "equip_classes": equip,
        "defense": defense,
        "weight": weight,
        "evasion": evasion,
        "spell_cast": spell,
        "spell_cast_name": spell_name(names, spell) if spell else None,
        "resist": resist,
        "strength": strength,
        "stamina": stamina,
        "agility": agility,
        "intellect": intellect,
        "hp_bonus_percent": hp_bonus,
        "mp_bonus_percent": mp_bonus,
        "unknown_16": unknown_16,
        "price": price,
        "sell_price": sell,
    }


def psp_only_weapon_ids(boot: bytes) -> list[int]:
    return [
        i
        for i in range(1, WEAPON_COUNT)
        if equipment_name_id(boot, WEAPON_NAME_IDS, i) >= ADVANCE_WEAPON_NAMES
    ]


def psp_only_armor_ids(boot: bytes) -> list[int]:
    return [
        i
        for i in range(1, ARMOR_COUNT)
        if equipment_name_id(boot, ARMOR_NAME_IDS, i) >= ADVANCE_ARMOR_NAMES
    ]


def read_formation(boot: bytes, names: Names, formation_id: int) -> dict[str, Any]:
    row = _row(
        boot, FORMATION_TABLE, FORMATION_ROW_BYTES, formation_id, FORMATION_COUNT
    )
    groups = []
    for group in range(FORMATION_GROUPS):
        monster, low, high = row[3 + 3 * group : 6 + 3 * group]
        if monster != FORMATION_EMPTY_MONSTER and high:
            groups.append(
                {
                    "monster_id": monster,
                    "name": _name(names.monsters, monster),
                    "min": low,
                    "max": high,
                }
            )
    return {
        "id": formation_id,
        "config": row[0],
        "cannot_run": bool(row[1]),
        "surprise_rate": row[2],
        "groups": groups,
    }
