"""Items, weapons and armour Dawn of Souls has and FF1 Pixel Remaster lacks, as new PR rows.

Each new row starts from a PR row of the same kind (the player's own), its model, and takes the
GBA's numbers where the two games measure the same thing (checked on the 40 weapons and 40 armours
both versions have: attack, accuracy, critical rate, defence, weight, price and sell price are equal
in every pair, FF1 PR 1.2.1.0 against Dawn of Souls USA). The base versions have no item with
stat bonuses, so those columns are matched by name (inferred).

- A weapon's model is the base weapon with the same classes, then the same elements, then the
  nearest attack; an armour's the base armour of the same slot and classes, then the nearest
  defence. Their icon and class group come from the model; what a new weapon looks like in
  battle is the ROM's (soc_weaponlooks).
- An item that casts a spell takes that PR ability's effect (function group, power, element,
  targets, graphics); one that restores or raises takes a base item's row that does the same.
- Items the PR has no effect for (the apples, Soma Drop and the Plus items raise stats for good;
  the PR's items cannot) are added as items with no use, and listed as reduced.

New items keep their Dawn of Souls item id where the PR leaves it free (the Megalixir is item 8);
weapons, armour and content rows take the ids after the game's own.
"""

from __future__ import annotations

import csv
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import soc_content
import soc_flags
import soc_gear_rank
import soc_ids
import soc_inputs
import soc_languages
import soc_monsters
import soc_names
import soc_pages
import soc_resist
import soc_sort
import soc_weaponlooks
from legacy.ff1 import layout
from soc_build import MASTER_DIR, ModWriter, add_rows, add_text, read_rows
from soc_modwriter import csv_text

log = logging.getLogger("soc_items")

CONTENT_TYPE = {"item": "1", "weapon": "2", "armor": "3"}
ABILITY_CONTENT = "4"
TABLE = {"item": "item", "weapon": "weapon", "armor": "armor"}
GBA_FILE = {"item": "items", "weapon": "weapons", "armor": "armor"}
TEXT_KIND = {"item": "ITEM", "weapon": "WEAPON", "armor": "ARMOR"}

# GBA field -> PR column, equal in every base pair (checked)
CHECKED = {
    "weapon": {
        "attack": "attack",
        "accuracy": "accuracy_rate",
        "crit_rate": "critical_rate",
        "price": "buy",
        "sell_price": "sell",
    },
    "armor": {
        "defense": "defense",
        "weight": "weight",
        "price": "buy",
        "sell_price": "sell",
    },
    "item": {"price": "buy", "sell_price": "sell"},
}
# by name only: no base weapon or armour has these bonuses (inferred)
INFERRED = {
    "evasion": "evasion_rate",
    "strength": "strength",
    "stamina": "vitality",
    "agility": "agility",
    "intellect": "intelligence",
}

# Equipment Dawn of Souls gives an effect in code (HMS Jayne docs/battle/mechanics.md, and the
# decisions' item 8): done by the plugin's Gear part from the content ids in items.json.
# Red Cap +25% max HP, Sage's Mitre +10% MP (as charges per level, rounded), Ultima Weapon's
# power = current HP / 10; and in the attack itself (the plugin hooks the one caller of FF1 PR's
# physical routine, CalcControllerProvider.GetFightStatus, and GetMagicStatus): the Rune Axe's
# sure critical (for a spell charge of levels 1-3, FF1 PR's stand-in for 25 MP), the Orichalcum's drain of a
# quarter of the damage (reversed against undead), the Elven Cloak's 1-in-3 cancel of a hit on
# its wearer, the Sage's Staff's Holy x1.5.
GEAR_EFFECTS = {
    "Red Cap": "max_hp_25",
    "Sage's Mitre": "charges_10",
    "Ultima Weapon": "power_from_hp",
    "Rune Axe": "sure_critical",
    "Orichalcum": "drain_quarter",
    "Elven Cloak": "cancel_third",
    "Sage's Staff": "holy_half_more",
    "Red Jacket": "fire_immune",  # no damage, no status from fire (ROM 0x0807CD74)
}
# what the plugin's attack effects need of FF1 PR's own ids (1.2.1.0): Holy's ability row
# (content 271 -> ability 63) and the undead species (species_group 4, the Zombie's and
# Skeleton's, is species 5)
GEAR_CONSTANTS = {"holy_ability": 63, "undead_species": 5, "fire_attribute": 1}
# Angel's Ring regenerates (Dawn of Souls): FF1 PR's unused Regen status (condition 29, type 25 as
# Regen in FF4-FF6 PR's condition.csv), worn always through the armour's wear_condition_group_id
# (FF4 and FF5 PR armour use that column; inferred to work in FF1 PR until seen)
# The cloak drawn over its wearer when an attack misses or is cancelled: FF1 PR's own Protect
# Cloak has it (armor.csv guard_icon 73 -> battle_equipment_asset wp_ff1_ma00_c00), and FF5 PR's
# Elven Mantle uses the same asset (its guard_icon 72), so the two capes take the Protect
# Cloak's value whatever row they are modelled on (seen 2026-11-29, FF1 PR 1.2.1.0)
DODGE_LOOK = {"Elven Cloak": "Protect Cloak", "Zephyr Cape": "Protect Cloak"}
DODGE_COLUMN = "guard_icon"
WEAR_CONDITION = {"Angel's Ring": 29}
# Dawn of Souls' Angel's Ring heals max HP / 10 a round (ROM 0x0807CBA8); FF1 PR's Regen heals 5%
# (condition 29: rate_type1 2, rate_value1 5), so the ring wears a copy at 10%
WEAR_RATE = {"Angel's Ring": 10}
RATE_COLUMN = "rate_value1"
WEAR_TYPE = 1  # condition_group.type_id on FF4 PR's worn status (group 45)


# The Megalixir: Dawn of Souls item 8, which FF1 PR leaves out (its item table skips 5 and 8).
# The player's Elixir row with every target range set to the whole party, as the tents and Healara
# have it.
ELIXIR_ITEM = "7"
MEGALIXIR = 8
CONTENT_TYPE_ITEM = "1"
RANGE_ALL_ALLIES = "2"
RANGE_COLUMNS = ("renge_id", "menu_renge_id", "battle_renge_id")
MEGALIXIR_NAME_KEY = "MSG_ITEM_NAME_SOC_01"
MEGALIXIR_INFO_KEY = "MSG_ITEM_INF_SOC_01"
MEGALIXIR_NAME = "Megalixir"  # as soc_names calls it

# A consumable's model, by its GBA field effect: the base item that does the same thing (by
# English name, from the player's own text). Effects missing here have no PR equivalent.
EFFECT_MODEL = {
    "restore_mp": "Ether",
    "giant_tonic": "Giant's Tonic",
    # raises max MP for one battle on Dawn of Souls; approved stand-in: every spell charge refilled
    "faerie_tonic": "Ether",
}
CAST_MODEL = (
    "Strength Tonic"  # a battle-only item with one target, whose effect is replaced
)
FIELD_SPELL_MODEL = "Phoenix Down"  # usable from the menu too
# Items that raise a stat for good (Dawn of Souls' field effects): FF1 PR's items have no such
# effect, so they take the Potion's menu row (one ally, from the menu only) and the plugin
# (Items.cs, items.json) applies the raise. "charges": the approved stand-in for Soma Drop's max
# MP: +1 spell charge at every level. Plus items: power 0x103 = +1 to +3 (Dawn of Souls: +1 half
# the time, +2 or +3 a quarter each)
RAISE_STAT = {
    "max_hp_up": "max_hp",
    "max_mp_up": "charges",
    "strength_up": "power",
    "stamina_up": "vitality",
    "intellect_up": "intelligence",
    "agility_up": "agility",
    "luck_up": "luck",
}
RAISE_MODEL = "Potion"
PLUS_POWER = 0x103
# one of FF1 PR's items for each of its two icons, and what those with the flask do
FLASK_ITEM, POUCH_ITEM = "Potion", "Antidote"
FLASK_EFFECTS = frozenset({"restore_hp", "restore_mp", "elixir"})
SOMA_CHARGES = 1
FULL_CHARGES = 9  # the most charges a spell level holds
RAISERS_FILE = "items.json"
# the item table for a game that does not take a spell from the plugin (Core/ModFolder.cs, Casts.cs)
WITHOUT_CASTS = f"without-casts/{MASTER_DIR.as_posix()}/item.csv"
BATTLE_FUNCTION, POWER = "battle_function_group_id", "standard_value"
# Key items the Soul of Chaos events give and take (Whisperwind's trading chain, event items
# 18 on) that the PR lacks: a row as its own key items (type 2, the Crown's)
KEY_ITEM_MODEL = "Crown"
KEY_SORT_BASE = 200  # sort_id = this + the event item's index: after every other item
KEY_ICON = "<IC_IOBJ>"
ABILITY_COLUMNS = {  # item column <- ability column, for an item casting the ability
    "attribute_id": "attribute_id",
    "standard_value": "standard_value",
    "accuracy_rate": "accuracy_rate",
    "condition_group_id": "condition_group_id",
    "renge_id": "renge_id",
    "menu_renge_id": "menu_renge_id",
    "battle_renge_id": "battle_renge_id",
    "attle_effect_asset_id": "battle_effect_asset_id",
    "menu_function_group_id": "menu_function_group_id",
    "battle_function_group_id": "battle_function_group_id",
}
# whom FF1 PR points at first when the target is chosen: 1, 2 and 4 the party, the others the foes
# (BattleTargetSelectController.GetDefaultState, 1.2.1.0). An item used in battle takes its spell's
AIM_COLUMN = "system_id"
ITEM_USE_NONE = "0"  # system_id: an item with no use (the key items' value)


def megalixir_rows(
    header: list[str], rows: list[list[str]], sell: int | None = None
) -> tuple[list[str], list[str]]:
    """The Megalixir's item and content rows, from the game's Elixir item row (``header`` and
    ``rows`` are the item table's); ``sell`` is the GBA's sell price (2000; else the Elixir's)."""
    elixir = next(r for r in rows if r[0] == ELIXIR_ITEM)
    item = dict(zip(header, elixir, strict=True))
    new_id = str(soc_ids.own("item", MEGALIXIR, soc_ids.ITEM))
    item.update(id=new_id, sort_id=str(MEGALIXIR))
    item.update(dict.fromkeys(RANGE_COLUMNS, RANGE_ALL_ALLIES))
    if sell is not None:
        item["sell"] = str(sell)
    content = [
        new_id,
        MEGALIXIR_NAME_KEY,
        "None",
        MEGALIXIR_INFO_KEY,
        "0",
        CONTENT_TYPE_ITEM,
        new_id,
    ]
    return [item[h] for h in header], content


def add_megalixir(
    export: Path,
    mod: ModWriter,
    contents: soc_content.Contents,
    gba_dir: Path,
) -> None:
    header, rows = read_rows(export / MASTER_DIR / "item.csv")
    gba_items = soc_names.read(gba_dir, "items.json", export)
    gba = next(i for i in gba_items if i["id"] == MEGALIXIR)
    text = {
        MEGALIXIR_NAME_KEY: f"<IC_DRAG>{gba['own_name']}",
        MEGALIXIR_INFO_KEY: gba["description"],  # Dawn of Souls' own line
    }
    item, content = megalixir_rows(header, rows, gba["sell_price"])
    add_rows(mod, export, "item", [item])
    add_rows(mod, export, "content", [content])
    add_text(mod, export, text)
    contents.add("item", MEGALIXIR_NAME, int(content[0]))


@dataclass
class Game:
    """What the derivation reads: PR tables (as dicts by id), PR names, GBA lists."""

    tables: dict[str, dict[str, dict[str, str]]]
    headers: dict[str, list[str]]
    names: dict[tuple[str, str], str]  # (content type, PR id) -> name with markup
    gba: dict[str, list[dict[str, Any]]]
    abilities: dict[str, dict[str, str]]  # normalised name -> ability row
    spells: list[dict[str, Any]] = field(default_factory=list)  # GBA spells, by id
    reduced: dict[str, str] = field(default_factory=dict)  # GBA name -> why
    casts: dict[str, int] = field(default_factory=dict)  # new item -> ability it casts
    species_groups: dict[frozenset[int], str] = field(default_factory=dict)


def _rows(path: Path) -> tuple[list[str], dict[str, dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        rows = {r["id"]: r for r in reader}
        return list(reader.fieldnames or []), rows


def load(export: Path, gba_dir: Path) -> Game:
    text = soc_content.read_text(export)
    master = export / MASTER_DIR
    tables, headers = {}, {}
    for kind, table in TABLE.items():
        headers[kind], tables[kind] = _rows(master / f"{table}.csv")
    _, content = _rows(master / "content.csv")
    _, ability = _rows(master / "ability.csv")
    names = {
        (r["type_id"], r["type_value"]): text.get(r["mes_id_name"], "")
        for r in content.values()
    }
    abilities = {
        soc_content.norm(names[(ABILITY_CONTENT, a)]): ability[a]
        for a in ability
        if (ABILITY_CONTENT, a) in names
    }
    gba = {k: soc_names.read(gba_dir, f"{f}.json", export) for k, f in GBA_FILE.items()}
    spells = soc_names.read(gba_dir, "spells.json", export)
    _, species = _rows(master / "species_group.csv")
    return Game(
        tables,
        headers,
        names,
        gba,
        abilities,
        spells,
        species_groups=species_groups_of(species),
    )


def pr_by_name(game: Game, kind: str) -> dict[str, str]:
    """Normalised PR name -> PR id, for one kind."""
    t = CONTENT_TYPE[kind]
    return {
        soc_content.norm(n): pid
        for (ct, pid), n in game.names.items()
        if ct == t and pid in game.tables[kind]
    }


def base_pairs(game: Game, kind: str) -> list[tuple[dict[str, Any], dict[str, str]]]:
    """(GBA row, PR row) of the things both versions have."""
    by = pr_by_name(game, kind)
    return [
        (g, game.tables[kind][by[soc_content.norm(g["name"])]])
        for g in game.gba[kind]
        if soc_content.norm(g["name"]) in by
    ]


def _classes(g: dict[str, Any]) -> frozenset[str]:
    return frozenset(g.get("equip_base", []) + g.get("equip_promoted", []))


@dataclass
class JobGroups:
    """The PR's job groups (one row of job1..job22 accept flags each), and those added."""

    header: list[str]
    by_flags: dict[tuple[str, ...], str]
    job_ids: dict[str, int]  # GBA class name -> PR job id (by the jobs' English names)
    next_id: int
    added: list[list[str]] = field(default_factory=list)

    def group_for(self, classes: frozenset[str]) -> str:
        wanted = {self.job_ids[c] for c in classes}
        flags = tuple(
            "1" if int(h[len("job") : -len("_accept")]) in wanted else "0"
            for h in self.header[1:]
        )
        if flags not in self.by_flags:
            gid = str(self.next_id)
            self.next_id += 1
            self.added.append([gid, *flags])
            self.by_flags[flags] = gid
        return self.by_flags[flags]


def job_groups(export: Path) -> JobGroups:
    master = export / MASTER_DIR
    header, rows = _rows(master / "job_group.csv")
    _, jobs = _rows(master / "job.csv")
    text = soc_content.read_text(export)
    job_ids = {
        soc_content.norm(text.get(r["mes_id_name"], "")).replace(" ", "_"): int(r["id"])
        for r in jobs.values()
    }
    by_flags: dict[tuple[str, ...], str] = {}
    for gid, r in sorted(rows.items(), key=lambda kv: int(kv[0])):
        by_flags.setdefault(tuple(r[h] for h in header[1:]), gid)
    return JobGroups(header, by_flags, job_ids, soc_ids.first("job_group"))


def _traits(g: dict[str, Any], kind: str) -> frozenset[str]:
    if kind == "weapon":
        return frozenset(g.get("element", [])) | {
            f"vs {f}" for f in g.get("strong_against", [])
        }
    return frozenset(g.get("resist", []))


def condition_copy(
    game: Game, export: Path, mod: ModWriter, condition: int, rate: int
) -> int:
    """A new condition row: a copy of ``condition`` with its first rate set to ``rate``."""
    header, rows = read_rows(export / MASTER_DIR / "condition.csv")
    col = {h: i for i, h in enumerate(header)}
    model = next(r for r in rows if r[col["id"]] == str(condition))
    new_id = soc_ids.first("condition")
    row = list(model)
    row[col["id"]] = str(new_id)
    row[col[RATE_COLUMN]] = str(rate)
    add_rows(mod, export, "condition", [row])
    return new_id


def equipment_model(
    new: dict[str, Any], pairs: list[tuple[dict[str, Any], dict[str, str]]], kind: str
) -> tuple[dict[str, Any], dict[str, str]]:
    """The base weapon or armour a new one is built from."""

    def cost(pair: tuple[dict[str, Any], dict[str, str]]) -> tuple[int, ...]:
        g, _ = pair
        # an armour's slot, a weapon's kind (its name's icon on the GBA: sword, axe, staff...),
        # which give the PR row its icon, category and battle sprite
        icon = "slot_icon" if kind == "armor" else "type_icon"
        same_slot = g.get(icon) == new.get(icon)
        shared = len(_classes(g) & _classes(new))
        union = len(_classes(g) | _classes(new)) or 1
        power = "attack" if kind == "weapon" else "defense"
        # elements, statuses and monster families the model has: never one the new thing lacks
        # (that would give it more than on the GBA), then as few missing as possible
        have, want = _traits(g, kind), _traits(new, kind)
        return (
            0 if same_slot else 1,
            len(have - want),
            len(want - have),
            round(100 * (1 - shared / union)),
            abs(g.get(power, 0) - new.get(power, 0)),
        )

    return min(pairs, key=cost)


SPECIES_COLUMN, NO_SPECIES = "effective_species", "0"


def species_groups_of(rows: dict[str, dict[str, str]]) -> dict[frozenset[int], str]:
    """FF1 PR's species_group rows as {the set of species: group id}."""
    sets: dict[str, set[int]] = {}
    for r in rows.values():
        sets.setdefault(r["group_id"], set()).add(int(r["species_id"]))
    return {frozenset(s): g for g, s in sets.items()}


def effective_species(families: list[str], groups: dict[frozenset[int], str]) -> str:
    """The species_group a weapon is strong against: the group holding exactly the species of
    Dawn of Souls' families (``strong_against``), as FF1 PR's own Great Sword (giant -> 5)."""
    wanted = frozenset(
        soc_monsters.FAMILY_SPECIES[f]
        for f in families
        if f in soc_monsters.FAMILY_SPECIES
    )
    if not wanted:
        return NO_SPECIES
    if wanted not in groups:
        raise ValueError(f"no species_group holds exactly {sorted(wanted)}")
    return groups[wanted]


def rank_gear(
    game: Game, kind: str, rows: list[list[str]], listed: dict[str, int]
) -> None:
    """Every new row's place in the game's own ranking (soc_gear_rank). ``listed``: a new row's id ->
    its place in Dawn of Souls' list."""
    header = game.headers[kind]
    order = {pr["id"]: g["sort_order"] for g, pr in base_pairs(game, kind)} | listed
    new = [dict(zip(header, row, strict=True)) for row in rows]
    ranks = soc_gear_rank.places(kind, list(game.tables[kind].values()), new, order)
    for row in rows:
        row[header.index("sort_id")] = ranks[row[header.index("id")]]


def equipment_row(
    game: Game,
    kind: str,
    new: dict[str, Any],
    new_id: int,
    resist: soc_resist.Resist | None = None,
    jobs: JobGroups | None = None,
) -> tuple[dict[str, str], dict[str, Any]]:
    """A new weapon or armour row and the GBA row of its model."""
    model_gba, model = equipment_model(new, base_pairs(game, kind), kind)
    row = dict(model)
    row["id"] = str(new_id)  # its sort_id: rank_gear, once every new row is there
    for g, col in {**CHECKED[kind], **INFERRED}.items():
        if g in new and col in row:
            row[col] = str(new[g])
    if kind == "weapon" and SPECIES_COLUMN in row:
        # Dawn of Souls' family bonus (the Ogrekiller's against giants)
        row[SPECIES_COLUMN] = effective_species(
            new.get("strong_against", []), game.species_groups
        )
    if kind == "armor" and resist is not None:
        row["resistance_attribute"], row["resistance_condition"] = resist.ids(
            [], new.get("resist", [])
        )
        model_gba = {**model_gba, "resist": new.get("resist", [])}
    missing = _traits(new, kind) - _traits(model_gba, kind)
    if missing:
        game.reduced[new["name"]] = (
            f"lacks {sorted(missing)} (its model {model_gba['name']} has "
            f"{sorted(_traits(model_gba, kind))})"
        )
    if "trigger_ability_id" in row:
        # what it casts when used in battle: the GBA's spell, never the model's
        row["trigger_ability_id"] = "0"
        if new.get("cast_spell"):
            spell = game.spells[new["cast_spell"]]["name"]
            ab = game.abilities.get(soc_content.norm(spell))
            if ab is not None:
                row["trigger_ability_id"] = ab["id"]
            else:
                game.reduced[new["name"]] = f"casts {spell}, which the PR lacks"
    if jobs is not None:
        row["equip_job_group_id"] = jobs.group_for(_classes(new))
    return row, model_gba


def dodge_look(game: Game, name: str, row: dict[str, str]) -> None:
    """Gives a cape in DODGE_LOOK the dodge animation of the game's own cloak."""
    like = pr_by_name(game, "armor").get(soc_content.norm(DODGE_LOOK.get(name, "")))
    if like is not None and DODGE_COLUMN in row:
        row[DODGE_COLUMN] = game.tables["armor"][like][DODGE_COLUMN]


def unusable_without_casts(
    header: list[str], rows: list[list[str]], casts: dict[str, int]
) -> list[list[str]]:
    """The rows of the items whose spell does damage, made such that FF1 PR does not offer them in battle.

    Without the spell its damage routine finds nothing to work with, and the battle never goes on; the other
    spells do go on."""
    at, function, power = (header.index(c) for c in ("id", BATTLE_FUNCTION, POWER))
    out = []
    for row in rows:
        if row[at] in casts and row[power] != "0":
            out.append(list(row))
            out[-1][function] = "0"
    return out


def item_row(
    game: Game, new: dict[str, Any], new_id: int, spells: list[dict[str, Any]]
) -> dict[str, str]:
    by = pr_by_name(game, "item")
    effect = new["field_effect"]
    rows = game.tables["item"]
    if effect == "cast_spell":
        spell = (
            spells[new["battle_spell"]] if new.get("battle_spell") is not None else None
        )
        field_spell = (
            spells[new["field_spell"]] if new.get("field_spell") is not None else None
        )
        use = spell or field_spell
        ab = game.abilities.get(soc_content.norm(use["name"])) if use else None
        model_name = CAST_MODEL if spell is not None else FIELD_SPELL_MODEL
        row = dict(rows[by[soc_content.norm(model_name)]])
        if ab is None:
            game.reduced[new["name"]] = (
                f"casts {use and use['name']}, which the PR lacks: no use"
            )
            row["system_id"] = ITEM_USE_NONE
        else:
            for col, acol in ABILITY_COLUMNS.items():
                row[col] = ab[acol]
            if spell is not None:
                row[AIM_COLUMN] = ab[AIM_COLUMN]
                # FF1 PR finds no spell for a plain item: the plugin (Casts.cs) is told it
                game.casts[str(new_id)] = int(ab["id"])
            else:  # a field-only spell (Emergency Exit: Exit)
                row[BATTLE_FUNCTION] = "0"
    elif effect in EFFECT_MODEL:
        row = dict(rows[by[soc_content.norm(EFFECT_MODEL[effect])]])
        if effect == "faerie_tonic":
            row["standard_value"] = str(FULL_CHARGES)
            row["menu_function_group_id"] = "0"  # battle only, as on Dawn of Souls
            game.reduced[new["name"]] = (
                "refills every spell charge (FF1 PR has charges, not MP to raise)"
            )
        if effect == "restore_mp":
            # charges in proportion to Dawn of Souls' MP against its Ether's (Turbo Ether 150/50: 3)
            ether = next(
                g for g in game.gba["item"] if soc_content.norm(g["name"]) == "ether"
            )
            scaled = int(row["standard_value"]) * new["power"] / ether["power"]
            row["standard_value"] = str(max(1, round(scaled)))
    elif effect in RAISE_STAT:
        row = dict(rows[by[soc_content.norm(RAISE_MODEL)]])
        row["battle_function_group_id"] = (
            "0"  # raised from the menu only, as on Dawn of Souls
        )
    else:
        row = dict(rows[by[soc_content.norm("Potion")]])
        for col in ABILITY_COLUMNS:
            row[col] = "0"
        row["system_id"] = ITEM_USE_NONE
        game.reduced[new["name"]] = (
            f"{effect}: the PR's items cannot raise stats for good; it has no use"
        )
    # its place in lists is Dawn of Souls' own, among FF1 PR's items, which kept their numbers
    row.update(id=str(new_id), sort_id=str(new["id"]))
    for g, col in CHECKED["item"].items():
        row[col] = str(new[g])
    return row


def add_key_items(
    game: Game,
    mod: ModWriter,
    export: Path,
    contents: soc_content.Contents,
    gba_dir: Path,
) -> None:
    """The event items (games/ff1-gba event_items.json) the PR lacks, as key items."""
    have = pr_by_name(game, "item")
    model = game.tables["item"][have[soc_content.norm(KEY_ITEM_MODEL)]]
    records = soc_languages.load(gba_dir, soc_inputs.rom_languages(gba_dir)[0])["items"]
    rows, content_rows, text = [], [], {}
    for e in soc_names.read(gba_dir, soc_names.EVENT_ITEMS_FILE, export):
        if e.get("type") != "key_item" or soc_content.norm(e["name"]) in have:
            continue
        item_id = soc_ids.own("item", e["index"], soc_ids.EVENT_ITEM)
        content_id = soc_ids.own("content", e["index"], soc_ids.EVENT_ITEM)
        place = str(KEY_SORT_BASE + e["index"])
        rows.append(
            [
                {**model, "id": str(item_id), "sort_id": place}[h]
                for h in game.headers["item"]
            ]
        )
        name_key = f"MSG_SOC_KEY_NAME_{e['index']:02d}"
        info_key = f"MSG_SOC_KEY_INF_{e['index']:02d}"
        told = records[layout.FIRST_NAME[e["type"]] + e["id"]]["text"] or ""
        content_rows.append(
            [
                str(content_id),
                name_key,
                "None",
                info_key if told else "None",
                "0",
                CONTENT_TYPE["item"],
                str(item_id),
            ]
        )
        text[name_key] = KEY_ICON + e["own_name"]
        if told:
            text[info_key] = soc_pages.one_line(told)
        contents.add("item", e["name"], content_id)
    if rows:
        add_rows(mod, export, TABLE["item"], rows)
        add_rows(mod, export, "content", content_rows)
        add_text(mod, export, text)
        log.info("added %d key items", len(rows))


def held_flags(
    export: Path, gba_dir: Path, contents: soc_content.Contents
) -> dict[str, int]:
    """ "The party holds event item n" flag -> the item's content id: the plugin keeps each flag
    equal to the bag (Dawn of Souls' check_item looks in the bag, so a Star Ruby kept from the
    main game counts for the giant; FF1 PR's scripts have no item-count branch)."""
    return {
        str(soc_flags.HAVE_FIRST + index): content
        for index, content in sorted(
            event_item_contents(export, gba_dir, contents).items()
        )
    }


def event_item_contents(
    export: Path, gba_dir: Path, contents: soc_content.Contents
) -> dict[int, int]:
    """Event item index -> PR content id, for those the PR has (or the mod added)."""
    out = {}
    for e in soc_names.read(gba_dir, soc_names.EVENT_ITEMS_FILE, export):
        kind = "weapon" if e.get("type") == "weapon" else "item"
        found = contents.lookup({**e, "type": kind, "id": e["index"]})
        if found is not None:
            out[e["index"]] = found[0]
    return out


def raiser(g: dict[str, Any]) -> dict[str, Any]:
    """A stat raiser for the plugin: the stat and the amount ("plus": +1 to +3)."""
    stat = RAISE_STAT[g["field_effect"]]
    if stat == "charges":
        return {"stat": stat, "amount": SOMA_CHARGES}
    if g.get("power") == PLUS_POWER:
        return {"stat": stat, "amount": "plus"}
    return {"stat": stat, "amount": g["power"]}


def _icon(name: str) -> str:
    return name[: name.index(">") + 1] if name.startswith("<") else ""


def item_icon(game: Game, g: dict[str, Any]) -> str:
    """The icon FF1 PR gives that kind of item: the flask of its potions, ethers and Elixir for what
    restores HP or MP, the pouch of all its others. Its tonics and drinks have the pouch where Dawn of
    Souls has the flask, so the Faerie Tonic does too."""
    like = FLASK_ITEM if g.get("field_effect") in FLASK_EFFECTS else POUCH_ITEM
    by = pr_by_name(game, "item")
    return _icon(game.names[(CONTENT_TYPE["item"], by[soc_content.norm(like)])])


def add_all(
    export: Path,
    mod: ModWriter,
    contents: soc_content.Contents,
    gba_dir: Path | None = None,
    wanted: set[tuple[str, int]] | None = None,
    resist: soc_resist.Resist | None = None,
) -> dict[str, str]:
    """Every new row, registered in ``contents`` so chests and events can give it. ``wanted``:
    (kind, GBA id) of the things to add (by default every one the PR lacks). Returns the
    reductions, by name."""
    if gba_dir is None:
        return {}
    add_megalixir(export, mod, contents, gba_dir)
    game = load(export, gba_dir)
    spells = game.spells
    jobs = job_groups(export)
    looks = soc_weaponlooks.WeaponLooks(export, gba_dir, base_pairs(game, "weapon"))
    raisers: dict[str, dict[str, Any]] = {}
    gear: dict[str, Any] = {}
    places: dict[tuple[str, int], int] = {}  # soc_sort.write
    for kind in ("item", "weapon", "armor"):
        have = pr_by_name(game, kind)
        new_rows, content_rows, text = [], [], {}
        # new weapons and armour take their row ids in Dawn of Souls' list order
        listed = (
            game.gba[kind]
            if kind == "item"
            else sorted(game.gba[kind], key=lambda g: g.get("sort_order", g["id"]))
        )
        for g in listed:
            norm = soc_content.norm(g["name"])
            if norm in have or (kind, g["id"]) == ("item", MEGALIXIR):
                continue
            if wanted is not None and (kind, g["id"]) not in wanted:
                continue
            if kind == "item":
                new_id = soc_ids.own(kind, g["id"], kind)
                row = item_row(game, g, new_id, spells)
                icon = item_icon(game, g)
            else:
                new_id = soc_ids.own(kind, g["sort_order"], kind)
                row, model_gba = equipment_row(game, kind, g, new_id, resist, jobs)
                if kind == "armor":
                    dodge_look(game, g["name"], row)
                else:
                    looks.give(mod, g, row)
                if g["name"] in WEAR_CONDITION and resist is not None:
                    # a condition group of its own (written with the resistance groups)
                    condition = WEAR_CONDITION[g["name"]]
                    if g["name"] in WEAR_RATE:
                        condition = condition_copy(
                            game, export, mod, condition, WEAR_RATE[g["name"]]
                        )
                    row["wear_condition_group_id"] = resist.conditions.id_for(
                        frozenset({(condition, WEAR_TYPE)})
                    )
                pr_model = pr_by_name(game, kind)[soc_content.norm(model_gba["name"])]
                icon = _icon(game.names[(CONTENT_TYPE[kind], pr_model)])
            # a thing and its content row have the same number
            content_id = new_id
            name_key = f"MSG_SOC_{TEXT_KIND[kind]}_NAME_{g['id']:02d}"
            info_key = f"MSG_SOC_{TEXT_KIND[kind]}_INF_{g['id']:02d}"
            new_rows.append([row[h] for h in game.headers[kind]])
            content_rows.append(
                [
                    str(content_id),
                    name_key,
                    "None",
                    info_key,
                    "0",
                    CONTENT_TYPE[kind],
                    str(new_id),
                ]
            )
            text[name_key] = icon + g["own_name"]
            text[info_key] = soc_pages.one_line(g.get("description", ""))
            contents.add(kind, g["name"], content_id)
            if kind == "item" and g.get("field_effect") in RAISE_STAT:
                raisers[str(content_id)] = raiser(g)
            if kind != "item":
                places[(kind, g["sort_order"])] = content_id
            if kind != "item" and g["name"] in GEAR_EFFECTS:
                effect = GEAR_EFFECTS[g["name"]]
                gear.setdefault(effect, []).append(content_id)
                if kind == "weapon":
                    gear["attack_" + str(content_id)] = int(row.get("attack", 0))
        if new_rows and kind != "item":
            order = {str(c): at for (k, at), c in places.items() if k == kind}
            rank_gear(game, kind, new_rows, order)
        if new_rows:
            add_rows(mod, export, TABLE[kind], new_rows)
            if kind == "item" and game.casts:
                header = game.headers[kind]
                mod.extra_files[WITHOUT_CASTS] = csv_text(
                    header, unusable_without_casts(header, new_rows, game.casts)
                )
            add_rows(mod, export, "content", content_rows)
            add_text(mod, export, text)
            log.info("added %d %s rows", len(new_rows), kind)
    looks.write(mod, export)
    if places:
        soc_sort.write(mod, export, places)
    if jobs.added:
        add_rows(mod, export, "job_group", jobs.added)
    if raisers or gear or game.casts:
        if gear:
            gear.update(GEAR_CONSTANTS)
        mod.extra_files[RAISERS_FILE] = json.dumps(
            {
                "raisers": raisers,
                "casts": game.casts,
                "gear": gear,
            },
            indent=1,
        )
    add_key_items(game, mod, export, contents, gba_dir)
    held = held_flags(export, gba_dir, contents)
    if held:
        data = json.loads(mod.extra_files.get(RAISERS_FILE, "{}"))
        data["held"] = held
        mod.extra_files[RAISERS_FILE] = json.dumps(data, indent=1)
    for name, why in sorted(game.reduced.items()):
        log.info("reduced: %s: %s", name, why)
    return game.reduced
