"""Write the stat tables, encounter data, dungeon rules and monster sprites of the GBA game."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from legacy.common.binary import Rom
from legacy.common.output import write_json

from . import battles, dungeons, layout, shops, sprites, tables, weapon_sprites
from .regions import where

log = logging.getLogger(__name__)

Row = dict[str, Any]
NO_SPELL = 0xFF


def _extra_maps() -> range:
    return range(layout.FIRST_EXTRA_MAP, layout.LAST_EXTRA_MAP + 1)


def encounter_data(rom: Rom) -> Row:
    """Encounter tables, which map uses which, and the candidates for every dungeon depth."""
    by_group = battles.group_tables(rom)
    at = where(rom)
    by_map = {**battles.map_tables(rom), battles.TERRAIN_MAP: at.terrain_c6_table}
    offsets = sorted(
        {t for t in by_group.values() if t is not None} | set(by_map.values())
    )
    table_rows = {
        f"{offset:06x}": battles.read_encounter_table(rom, offset) for offset in offsets
    }
    for offset in (at.world_land_table, at.world_sea_table):
        table_rows[f"{offset:06x}"] = battles.read_one_tier_table(rom, offset)

    def table_of(map_id: int) -> str | None:
        if map_id in battles.WORLD_TABLE_MAPS:
            return f"{at.world_land_table:06x}"
        if map_id in by_map:
            return f"{by_map[map_id]:06x}"
        group = rom.u8(at.floor_map_table + layout.FLOOR_MAP_RECORD_SIZE * map_id)
        offset = by_group.get(group)
        return None if offset is None else f"{offset:06x}"

    map_rows = []
    for map_id in _extra_maps():
        rate = rom.u16(at.map_misc_table + layout.MAP_MISC_RECORD_SIZE * map_id + 6)
        row: Row = {"map": map_id, "encounter_rate": rate}
        if map_id >= layout.FIRST_FLOOR_MAP:
            row["table"] = table_of(map_id)
            if map_id in battles.WORLD_TABLE_MAPS:
                row["sea_table"] = f"{at.world_sea_table:06x}"
            if map_id == battles.FORCED_MAP:
                row["forced_table"] = f"{at.forced_table:06x}"
        else:
            row["formations"] = battles.read_base_encounters(rom, map_id)
        map_rows.append(row)
    depth_rows = []
    alternates = dungeons.read_alternates(rom)
    for index in range(layout.DUNGEON_COUNT):
        dungeon = dungeons.read_dungeon(rom, index)
        boss = {entry["floor"]: entry["map"] for entry in dungeon["boss_floors"]}
        pool = list(dungeon["normal_maps"])
        if alternates["map"] in pool:
            pool += [m for m in alternates["replaced_by_one_of"] if m not in pool]
        floors = []
        for floor in range(1, dungeon["floors"] + 1):
            tier = (floor - 1) // layout.FLOORS_PER_TIER
            if floor in boss:
                floors.append({"floor": floor, "tier": tier, "boss_map": boss[floor]})
                continue
            candidates = []
            for map_id in pool:
                key = table_of(map_id)
                candidates.append(
                    {
                        "map": map_id,
                        "table": key,
                        # a one-tier table (the small worlds'): the same at every depth
                        "formations": table_rows[key][
                            min(tier, len(table_rows[key]) - 1)
                        ]
                        if key
                        else None,
                    }
                )
            floors.append({"floor": floor, "tier": tier, "maps": candidates})
        depth_rows.append(
            {"dungeon": index, "label": dungeon["label"], "floors": floors}
        )
    rates = sorted({row["encounter_rate"] for row in map_rows})
    return {
        "slot_odds": battles.slot_odds(rom),
        "slot_odds_out_of": layout.SLOT_ODDS_ROLLS,
        "floors_per_tier": layout.FLOORS_PER_TIER,
        "tables": table_rows,
        "group_tables": {
            str(group): None if offset is None else f"{offset:06x}"
            for group, offset in by_group.items()
        },
        "maps": map_rows,
        "by_depth": depth_rows,
        "rates": {str(rate): battles.read_rate(rom, rate) for rate in rates},
        "rate_out_of": battles.RATE_DENOMINATOR,
        # world-style maps (0xC6): terrain -> rate class -> chances per step
        "terrain_classes": {str(t): c for t, c in battles.terrain_classes(rom).items()},
        "terrain_rates": {
            str(c): battles.terrain_rate(rom, c)
            for c in sorted(set(battles.terrain_classes(rom).values()))
        },
        "terrain_maps": sorted({battles.TERRAIN_MAP, *battles.WORLD_TABLE_MAPS}),
        "event_battles": battles.read_event_battles(rom),
    }


def used_formations(encounters: Row, everything: bool) -> list[int]:
    """Formation ids to write: the added ones plus any base formation the additions use."""
    if everything:
        return list(range(layout.FORMATION_COUNT))
    used = set(range(layout.FIRST_EXTRA_FORMATION, layout.FORMATION_COUNT))
    for table in encounters["tables"].values():
        for tier in table:
            used.update(tier)
    for row in encounters["maps"]:
        if row["encounter_rate"]:
            used.update(row.get("formations", []))
    used.update(
        row["formation"]
        for row in encounters["event_battles"]
        if row["formation"] >= layout.FIRST_EXTRA_FORMATION
    )
    return sorted(value for value in used if value < layout.FORMATION_COUNT)


def write_battle_data(rom: Rom, out_dir: Path, everything: bool) -> dict[str, int]:
    """encounters.json, formations.json, monsters.json and ai/."""
    encounters = encounter_data(rom)
    write_json(out_dir / "encounters.json", encounters)
    formations = [
        battles.read_formation(rom, formation_id)
        for formation_id in used_formations(encounters, everything)
    ]
    write_json(out_dir / "formations.json", formations)
    monsters = set(range(layout.FIRST_EXTRA_MONSTER, layout.MONSTER_COUNT))
    if everything:
        monsters = set(range(layout.MONSTER_COUNT))
    for formation in formations:
        monsters.update(group["monster"] for group in formation["groups"])
    rows = [tables.read_monster(rom, monster_id) for monster_id in sorted(monsters)]
    write_json(out_dir / "monsters.json", rows)
    for monster_id in sorted(monsters):
        write_json(
            out_dir / "ai" / f"{monster_id:02x}.json", tables.read_ai(rom, monster_id)
        )
    return {
        "encounter_tables": len(encounters["tables"]),
        "formations": len(formations),
        "monsters": len(rows),
        "ai": len(rows),
    }


def _referenced_spells(rom: Rom, monsters: list[int], rows: list[Row]) -> set[int]:
    spells: set[int] = set()
    for monster_id in monsters:
        for operation in tables.read_ai(rom, monster_id)["operations"]:
            spells.update(operation.get("queue", []))
    for row in rows:
        for key in ("battle_spell", "field_spell", "cast_spell"):
            value = row.get(key)
            if value is not None and value not in (0, NO_SPELL):
                spells.add(value)
    return {spell for spell in spells if spell < layout.SPELL_COUNT}


def write_item_data(rom: Rom, out_dir: Path, everything: bool) -> dict[str, int]:
    """items.json, weapons.json, armor.json, spells.json."""
    items = [tables.read_item(rom, item_id) for item_id in range(1, layout.ITEM_COUNT)]
    for item in items:
        if item["battle_spell"] == NO_SPELL:
            item["battle_spell"] = None
    weapons = [
        tables.read_weapon(rom, weapon_id)
        for weapon_id in range(1, layout.WEAPON_COUNT)
        if everything or weapon_id >= layout.FIRST_EXTRA_WEAPON
    ]
    for weapon in weapons:
        look = weapon_sprites.read_look(rom, weapon["id"])
        weapon["battle_art"], weapon["battle_hit"] = look.art, look.hit
    armor = [
        tables.read_armor(rom, armor_id)
        for armor_id in range(1, layout.ARMOR_COUNT)
        if everything or tables.is_extra_armor(armor_id)
    ]
    write_json(out_dir / "items.json", items)
    write_json(out_dir / "weapons.json", weapons)
    write_json(out_dir / "armor.json", armor)
    wanted = set(range(layout.FIRST_EXTRA_ABILITY, layout.LAST_EXTRA_ABILITY + 1))
    monsters = list(range(layout.FIRST_EXTRA_MONSTER, layout.MONSTER_COUNT))
    wanted |= _referenced_spells(rom, monsters, items + weapons + armor)
    spells = []
    for row in tables.read_spells(rom):
        if not everything and row["id"] not in wanted:
            continue
        row["added_by_extra_content"] = (
            layout.FIRST_EXTRA_ABILITY <= row["id"] <= layout.LAST_EXTRA_ABILITY
        )
        spells.append(row)
    write_json(out_dir / "spells.json", spells)
    return {
        "items": len(items),
        "weapons": len(weapons),
        "armor": len(armor),
        "spells": len(spells),
    }


def write_dungeons(rom: Rom, out_dir: Path) -> dict[str, int]:
    """dungeons.json: pools, boss floors, chest lists and the generator's rule."""
    rows = [dungeons.read_dungeon(rom, index) for index in range(layout.DUNGEON_COUNT)]
    write_json(
        out_dir / "dungeons.json",
        {
            "dungeons": rows,
            "alternate_map": dungeons.read_alternates(rom),
            "groups": dungeons.read_groups(rom),
            "generator": dungeons.rule_description(),
            "chest_table": dungeons.read_chest_table(rom),
            "dragon_trial": dungeons.read_dragon_trial(rom),
            "beaver_task": dungeons.read_beaver_task(rom),
            "npc_deals": dungeons.read_npc_deals(rom),
        },
    )
    chests = sum(
        len(entry["contents"])
        for row in rows
        for entry in row["chest_contents_by_floor"]
        if entry["contents"]
    )
    write_json(out_dir / "shops.json", shops.read_shops(rom))
    return {"dungeons": len(rows), "dungeon_chest_entries": chests}


def write_sprites(rom: Rom, out_dir: Path, everything: bool) -> dict[str, int]:
    """sprites/monsters/<id>.png and an index that says which monsters share art; sprites/bodies/<id>.png,
    each without the shadow on the ground;
    sprites/weapons/<id>_<n>.png, what a member swings in battle."""
    first = 0 if everything else layout.FIRST_EXTRA_MONSTER
    index = []
    first_user: dict[int, int] = {}
    for monster_id in range(layout.MONSTER_COUNT):
        blocks = sprites.sprite_blocks(rom, monster_id)
        original = first_user.setdefault(blocks.art, monster_id)
        if monster_id < first:
            continue
        canvas = sprites.render_sprite(rom, blocks)
        canvas.save(out_dir / "sprites" / "monsters" / f"{monster_id:02x}.png")
        body = sprites.render_sprite(rom, blocks, sprites.body_dots(rom, blocks))
        body.save(out_dir / "sprites" / "bodies" / f"{monster_id:02x}.png")
        width, height = canvas.image.size
        index.append(
            {
                "id": monster_id,
                "name": tables.monster_name(rom, monster_id),
                "image": f"{monster_id:02x}.png",
                "width": width,
                "height": height,
                "scale": 1,
                "recolour_of": original if original != monster_id else None,
            }
        )
    write_json(out_dir / "sprites" / "monsters" / "index.json", index)
    log.info("wrote %d monster sprites", len(index))
    weapons = range(1 if everything else layout.FIRST_EXTRA_WEAPON, layout.WEAPON_COUNT)
    folder = out_dir / "sprites" / "weapons"
    folder.mkdir(parents=True, exist_ok=True)
    for weapon_id in weapons:
        look = weapon_sprites.read_look(rom, weapon_id)
        for n, picture in enumerate(weapon_sprites.read_pictures(rom, look)):
            picture.save(folder / f"{weapon_id:02d}_{n}.png")
    return {
        "monster_sprites": len(index),
        "monster_bodies": len(index),
        "weapon_sprites": len(weapons),
    }
