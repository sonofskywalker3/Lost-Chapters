"""Bit and id labels shared by the table decoders (meanings from the dos-notes id lists)."""

from __future__ import annotations

# Bit order, lowest bit first.
ELEMENTS: tuple[str, ...] = (
    "paralysis",
    "stone",
    "time",
    "death",
    "fire",
    "ice",
    "lightning",
    "quake",
    "poison",
    "darkness",
    "sleep",
    "silence",
    "confuse",
    "mind",
)
STATUSES: tuple[str, ...] = (
    "death",
    "stone",
    "poison",
    "blind",
    "stun",
    "sleep",
    "silence",
    "confusion",
)
FAMILIES: tuple[str, ...] = (
    "supernatural",
    "dragon",
    "giant",
    "undead",
    "lycanthrope",
    "aquatic",
    "spellcaster",
    "regenerating",
)
TARGETS: tuple[str, ...] = (
    "all_enemies",
    "one_enemy",
    "user",
    "all_allies",
    "one_ally",
)
USAGE: tuple[str, ...] = ("field", "battle", "anytime")
BASE_CLASSES: tuple[str, ...] = (
    "warrior",
    "thief",
    "monk",
    "red_mage",
    "white_mage",
    "black_mage",
)
PROMOTED_CLASSES: tuple[str, ...] = (
    "knight",
    "ninja",
    "master",
    "red_wizard",
    "white_wizard",
    "black_wizard",
)
SPELL_TYPES: tuple[str, ...] = (
    "warp",
    "damage",
    "damage_undead",
    "inflict_status",
    "hits_down",
    "morale_down",
    "unused_6",
    "heal",
    "cure_status",
    "defense_up",
    "resist_element",
    "attack_accuracy_up",
    "hit_multiplier_up",
    "attack_up",
    "evasion_down",
    "full_heal",
    "evasion_up",
    "remove_resistance",
    "inflict_status_under_300_hp",
    "heal_fixed",
    "max_hp_up",
    "max_mp_up",
    "accuracy_up",
    "fixed_damage",
)
# Spell types whose power word is a status bitfield rather than a number.
STATUS_SPELL_TYPES: frozenset[str] = frozenset(
    {"inflict_status", "cure_status", "inflict_status_under_300_hp"}
)
ITEM_FIELD_EFFECTS: tuple[str, ...] = (
    "rest",
    "max_hp_up",
    "max_mp_up",
    "strength_up",
    "stamina_up",
    # 5 raises Agility and 6 Intellect (read in the ROM's item code: Mind Plus is 6); Kea's
    # editor labels have them the other way round
    "agility_up",
    "intellect_up",
    "luck_up",
    "giant_tonic",
    "faerie_tonic",
    "strength_tonic",
    "protect_drink",
    "speed_drink",
    "restore_hp",
    "restore_mp",
    "elixir",
    "revive",
    "remedy",
    "cast_spell",
)
DROP_TYPES: tuple[str, ...] = ("none", "item", "weapon", "armor")
CONTENT_TYPES: tuple[str, ...] = ("key_item", "item", "weapon", "armor")
MONSTER_SIZES: tuple[str, ...] = ("small", "large", "fiend", "guest_boss")
FORMATION_LAYOUTS: tuple[str, ...] = (
    "nine_small",
    "two_large_six_small",
    "four_large",
    "fiend",
    "small_miniboss",
    "nine_small_with_flyers",
    "guest_boss",
)
FACINGS: tuple[str, ...] = ("down", "up", "right", "left")


def bit_names(value: int, names: tuple[str, ...]) -> list[str]:
    """Names of the set bits of ``value``; a set bit past the list becomes ``bit_<n>``."""
    found = []
    bit = 0
    while value >> bit:
        if value >> bit & 1:
            found.append(names[bit] if bit < len(names) else f"bit_{bit}")
        bit += 1
    return found


def id_name(value: int, names: tuple[str, ...]) -> str:
    """Name of an enumerated value; a value past the list becomes ``unknown_<n>``."""
    return names[value] if value < len(names) else f"unknown_{value}"
