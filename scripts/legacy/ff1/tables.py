"""Stat tables: monsters and their action rows, spells and abilities, items, weapons, armour.

Record layouts follow the dos-notes ``Data Tables`` description and the field lists of ffr-hmsj
``doslib/datatype.def`` (Apache-2.0, Nicole Borrelli); the reading code is written for this
project. Each decoder returns plain dictionaries with named fields. Bytes whose purpose is not
known are kept as ``unknown_<offset>`` when they are not zero.
"""

from __future__ import annotations

from typing import Any

from legacy.common.binary import Rom

from . import fields, layout
from .regions import region_of, where
from .text import name_at_pointer, strip_icon

Row = dict[str, Any]

AI_SPELL_SLOTS = 8  # bytes 2..9 of an action row
AI_ABILITY_SLOTS = 4  # bytes 11..14
AI_EMPTY = 0xFF
SPELL_CHANCE_DENOMINATOR = 200
ABILITY_CHANCE_DENOMINATOR = 128
ITEM_CAST_EFFECT = "cast_spell"


def _name_record(rom: Rom, kind: str, index: int) -> int:
    """Where the name record of a key item, item, weapon or armour piece is."""
    number = layout.FIRST_NAME[kind] + index
    return where(rom).name_table + region_of(rom).name_record_size * number


def _name_pointer(rom: Rom, kind: str, index: int) -> int:
    """Where the pointer to its name is."""
    return _name_record(rom, kind, index) + region_of(rom).name_at


def monster_name(rom: Rom, monster_id: int) -> str:
    return name_at_pointer(rom, where(rom).monster_name_table + 4 * monster_id)


def spell_name(rom: Rom, spell_id: int) -> str:
    at = where(rom).spell_name_table + layout.SPELL_NAME_RECORD_SIZE * spell_id
    return strip_icon(name_at_pointer(rom, at))


def content_name(rom: Rom, kind: str, index: int) -> str:
    """Name of a key item, item, weapon or armour piece."""
    return strip_icon(name_at_pointer(rom, _name_pointer(rom, kind, index)))


def _description(rom: Rom, kind: str, index: int) -> str:
    last = region_of(rom).name_record_size - 4  # the record's last pointer
    return name_at_pointer(rom, _name_record(rom, kind, index) + last)


def _unknown(rom: Rom, row: Row, base: int, offsets: tuple[int, ...]) -> None:
    for offset in offsets:
        value = rom.u8(base + offset)
        if value:
            row[f"unknown_{offset:02x}"] = value


def read_monster_row(rom: Rom, offset: int) -> Row:
    """Decode one 32-byte monster record (the PSP record starts with the same 32 bytes)."""
    row: Row = {
        "exp": rom.u16(offset),
        "gil": rom.u16(offset + 2),
        "hp": rom.u16(offset + 4),
        "morale": rom.u8(offset + 6),
        "evasion": rom.u8(offset + 8),
        "defense": rom.u8(offset + 9),
        "hits": rom.u8(offset + 0x0A),
        "accuracy": rom.u8(offset + 0x0B),
        "attack": rom.u8(offset + 0x0C),
        "agility": rom.u8(offset + 0x0D),
        "intellect": rom.u8(offset + 0x0E),
        "crit_rate": rom.u8(offset + 0x0F),
        "status_attack_element": fields.bit_names(
            rom.u16(offset + 0x10), fields.ELEMENTS
        ),
        "status_attack_ailment": fields.bit_names(
            rom.u8(offset + 0x12), fields.STATUSES
        ),
        "family": fields.bit_names(rom.u8(offset + 0x13), fields.FAMILIES),
        "magic_defense": rom.u8(offset + 0x14),
        "weak": fields.bit_names(rom.u16(offset + 0x16), fields.ELEMENTS),
        "resist": fields.bit_names(rom.u16(offset + 0x18), fields.ELEMENTS),
        "drop_type": fields.id_name(rom.u8(offset + 0x1A), fields.DROP_TYPES),
        "drop_id": rom.u8(offset + 0x1B),
        "drop_chance": rom.u8(offset + 0x1C),
    }
    _unknown(rom, row, offset, (0x07, 0x15, 0x1D, 0x1E, 0x1F))
    return row


def read_monster(rom: Rom, monster_id: int) -> Row:
    row: Row = {"id": monster_id, "name": monster_name(rom, monster_id)}
    row.update(
        read_monster_row(
            rom, where(rom).monster_table + layout.MONSTER_RECORD_SIZE * monster_id
        )
    )
    if row["drop_type"] != "none":
        row["drop_name"] = content_name(rom, row["drop_type"], row["drop_id"])
    row["size"] = fields.id_name(
        rom.u8(where(rom).monster_size_table + monster_id), fields.MONSTER_SIZES
    )
    row["is_guest_boss"] = (
        layout.FIRST_EXTRA_MONSTER <= monster_id <= layout.LAST_BOSS_MONSTER
    )
    row["attack_animation"] = rom.u8(
        where(rom).monster_attack_animation_table + monster_id
    )
    row["ai"] = rom.u8(where(rom).monster_ai_index_table + monster_id)
    row["sprite"] = f"sprites/monsters/{monster_id:02x}.png"
    # the background its bestiary picture is shown on (the record names the monster itself)
    record = where(rom).bestiary_table + layout.BESTIARY_RECORD_SIZE * monster_id
    if rom.u8(record) == monster_id:
        row["bestiary_background"] = rom.u8(record + 1)
    return row


def read_ai_row(rom: Rom, offset: int) -> Row:
    """Decode one 16-byte action row: two chances and two queues that are cycled in order."""
    spells = [
        value for value in rom.bytes_at(offset + 2, AI_SPELL_SLOTS) if value != AI_EMPTY
    ]
    abilities = [
        value + layout.FIRST_MONSTER_ABILITY
        for value in rom.bytes_at(offset + 11, AI_ABILITY_SLOTS)
        if value != AI_EMPTY
    ]
    return {
        "operations": [
            {
                "op": "cast_next_spell",
                "chance": rom.u8(offset),
                "out_of": SPELL_CHANCE_DENOMINATOR,
                "queue": spells,
            },
            {
                "op": "use_next_ability",
                "chance": rom.u8(offset + 1),
                "out_of": ABILITY_CHANCE_DENOMINATOR,
                "queue": abilities,
            },
            {"op": "attack"},
        ]
    }


def read_ai(rom: Rom, monster_id: int) -> Row:
    index = rom.u8(where(rom).monster_ai_index_table + monster_id)
    row: Row = {"monster": monster_id, "ai": index}
    row.update(read_ai_row(rom, where(rom).ai_table + layout.AI_RECORD_SIZE * index))
    for operation in row["operations"]:
        if "queue" in operation:
            operation["queue_names"] = [
                spell_name(rom, spell) for spell in operation["queue"]
            ]
    return row


def read_spell_row(rom: Rom, offset: int) -> Row:
    """Decode one 16-byte spell or ability record."""
    kind = fields.id_name(rom.u8(offset + 6), fields.SPELL_TYPES)
    power = rom.u16(offset + 2)
    row: Row = {
        "usage": fields.bit_names(rom.u8(offset), fields.USAGE),
        "target": fields.bit_names(rom.u8(offset + 1), fields.TARGETS),
        "type": kind,
        "power": power,
        "element": fields.bit_names(rom.u16(offset + 4), fields.ELEMENTS),
        "caster_animation": rom.u8(offset + 7),
        "accuracy": rom.u8(offset + 8),
        "level": rom.u8(offset + 9),
        "mp_cost": rom.u16(offset + 0x0A),
        "price": rom.u32(offset + 0x0C),
    }
    if kind in fields.STATUS_SPELL_TYPES:
        row["status"] = fields.bit_names(power, fields.STATUSES)
    return row


def read_spell_animation(rom: Rom, spell_id: int) -> Row:
    """The effect animation of a spell: a mode byte and three pointers, as file offsets.

    Two spells that share the art offset are drawn with the same effect, so a stand-in for an
    ability can be picked by looking for another spell with the same ``art_offset``.
    """
    base = (
        where(rom).spell_animation_table + layout.SPELL_ANIMATION_RECORD_SIZE * spell_id
    )

    def pointer(offset: int) -> int | None:
        return rom.gba_pointer(offset) if rom.is_gba_pointer(offset) else None

    return {
        "id": spell_id,
        "mode": rom.u8(base),
        "script_offset": pointer(base + 4),
        "art_offset": pointer(base + 8),
        "palette_offset": pointer(base + 12),
    }


def read_spell(rom: Rom, spell_id: int) -> Row:
    row: Row = {"id": spell_id, "name": spell_name(rom, spell_id)}
    if spell_id < layout.FIRST_MONSTER_ABILITY:  # abilities have no description text
        row["description"] = name_at_pointer(
            rom,
            where(rom).spell_name_table + layout.SPELL_NAME_RECORD_SIZE * spell_id + 4,
        )
    row.update(
        read_spell_row(
            rom, where(rom).spell_table + layout.SPELL_RECORD_SIZE * spell_id
        )
    )
    row["is_monster_ability"] = spell_id >= layout.FIRST_MONSTER_ABILITY
    row["animation"] = read_spell_animation(rom, spell_id)
    return row


def read_spells(rom: Rom) -> list[Row]:
    """Every spell, each with the ids of the other spells that share its effect art."""
    rows = [read_spell(rom, spell_id) for spell_id in range(layout.SPELL_COUNT)]
    by_art: dict[int, list[int]] = {}
    for row in rows:
        art = row["animation"]["art_offset"]
        if art is not None:
            by_art.setdefault(art, []).append(row["id"])
    for row in rows:
        art = row["animation"]["art_offset"]
        shared = [other for other in by_art.get(art, []) if other != row["id"]]
        row["animation"]["same_art_as"] = shared
    return rows


def read_item(rom: Rom, item_id: int) -> Row:
    """Decode one 16-byte consumable record plus the spell it casts in battle."""
    base = where(rom).item_table + layout.ITEM_RECORD_SIZE * item_id
    effect = fields.id_name(rom.u8(base + 2), fields.ITEM_FIELD_EFFECTS)
    row: Row = {
        "id": item_id,
        "name": content_name(rom, "item", item_id),
        "description": _description(rom, "item", item_id),
        "sort_order": rom.u16(base),
        "field_effect": effect,
        "target": fields.bit_names(rom.u8(base + 3), fields.TARGETS),
        "usage": fields.bit_names(rom.u8(base + 4), fields.USAGE),
        "animation": rom.u8(base + 5),
        "power": rom.u16(base + 6),
        "price": rom.u32(base + 8),
        "sell_price": rom.u32(base + 12),
        "battle_spell": rom.u16(where(rom).item_battle_spell_table + 2 * item_id),
    }
    if effect == ITEM_CAST_EFFECT:
        row["field_spell"] = row["power"]
    return row


def _equipment_common(rom: Rom, base: int, row: Row) -> None:
    row["sort_order"] = rom.u16(base)
    row["equip_base"] = fields.bit_names(rom.u8(base + 2), fields.BASE_CLASSES)
    row["equip_promoted"] = fields.bit_names(rom.u8(base + 3), fields.PROMOTED_CLASSES)
    row["price"] = rom.u32(base + 0x14)
    row["sell_price"] = rom.u32(base + 0x18)


def read_weapon_row(rom: Rom, base: int) -> Row:
    """Decode one 28-byte weapon record."""
    row: Row = {}
    _equipment_common(rom, base, row)
    row.update(
        {
            "attack": rom.u8(base + 4),
            "accuracy": rom.s8(base + 5),  # signed (ROM 0x08015F44)
            "evasion": rom.s8(
                base + 6
            ),  # signed (ROM 0x08015AF0): the Viking Axe is -10
            "cast_spell": rom.u8(base + 7),
            "element": fields.bit_names(rom.u16(base + 8), fields.ELEMENTS),
            "strong_against": fields.bit_names(rom.u8(base + 0x0A), fields.FAMILIES),
            "strength": rom.s8(base + 0x0B),
            "stamina": rom.s8(base + 0x0C),
            "agility": rom.s8(base + 0x0D),
            "intellect": rom.s8(base + 0x0E),
            "crit_rate": rom.u8(base + 0x0F),
            "hp_boost_percent": rom.u8(base + 0x10),
            "mp_boost_percent": rom.u8(base + 0x11),
        }
    )
    _unknown(rom, row, base, (0x12, 0x13))
    return row


def read_armor_row(rom: Rom, base: int) -> Row:
    """Decode one 28-byte armour record."""
    row: Row = {}
    _equipment_common(rom, base, row)
    row.update(
        {
            "defense": rom.u8(base + 4),
            "weight": rom.u8(base + 5),
            "evasion": rom.u8(base + 6),
            "cast_spell": rom.u8(base + 7),
            "resist": fields.bit_names(rom.u16(base + 8), fields.ELEMENTS),
            "strength": rom.s8(base + 0x0A),
            "stamina": rom.s8(base + 0x0B),
            "agility": rom.s8(base + 0x0C),
            "intellect": rom.s8(base + 0x0D),
            "hp_boost_percent": rom.u8(base + 0x0E),
            "mp_boost_percent": rom.u8(base + 0x0F),
        }
    )
    _unknown(rom, row, base, (0x10, 0x11, 0x12, 0x13))
    return row


def read_weapon(rom: Rom, weapon_id: int) -> Row:
    raw_name = name_at_pointer(rom, _name_pointer(rom, "weapon", weapon_id))
    row: Row = {
        "id": weapon_id,
        "name": content_name(rom, "weapon", weapon_id),
        # the weapon's kind (sword, axe, staff...) is the icon code that starts its name
        "type_icon": raw_name[1 : raw_name.index("}")] if raw_name[:1] == "{" else "",
        "description": _description(rom, "weapon", weapon_id),
    }
    row.update(
        read_weapon_row(
            rom, where(rom).weapon_table + layout.EQUIPMENT_RECORD_SIZE * weapon_id
        )
    )
    return row


def read_armor(rom: Rom, armor_id: int) -> Row:
    raw_name = name_at_pointer(rom, _name_pointer(rom, "armor", armor_id))
    row: Row = {
        "id": armor_id,
        "name": strip_icon(raw_name),
        # The game picks the equipment slot from the icon code that starts the name.
        "slot_icon": raw_name[1 : raw_name.index("}")] if raw_name[:1] == "{" else "",
        "description": _description(rom, "armor", armor_id),
    }
    row.update(
        read_armor_row(
            rom, where(rom).armor_table + layout.EQUIPMENT_RECORD_SIZE * armor_id
        )
    )
    return row


def is_extra_armor(armor_id: int) -> bool:
    return any(first <= armor_id <= last for first, last in layout.EXTRA_ARMOR_RANGES)
