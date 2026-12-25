"""The monster abilities Dawn of Souls added and FF1 Pixel Remaster lacks, as new ability rows.

Eleven abilities (the guest bosses' Scorch, Ray, Excalipur, Wind Slash, Wave Cannon, Tidal Wave,
Wormhole, Comet, Snort, Acid Rain, and Scarmiglione's Thunder) have no PR row. Each becomes a copy
of the closest base ability the PR has (the same kind of effect, targets, status and element,
preferring a monster skill to a spell), with the GBA's power, the attack art of the GBA ability it
shares its own art with (FF1's art: the GBA draws them with FF1's), and its GBA name. Base monster
skills carry the GBA's numbers unchanged (Blaze 96, Tsunami 64...), so a copied row with the GBA's
power hits as the GBA's does. Excalipur's fixed 1 damage has no FF1 function: it is a damage row
of power 1 whose result the plugin sets to 1 (abilities.json).
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any

from soc_build import MASTER_DIR, ModWriter, add_rows, add_text

ABILITIES_FILE = "abilities.json"
ABILITY_CONTENT_TYPE = "4"
DAMAGE = "damage"
FIXED_DAMAGE = "fixed_damage"  # Excalipur: no FF1 function; built as damage
POWER = "standard_value"
ART = "battle_effect_asset_id"
HIT_RATE = "adding_hit_rate"
ATTRIBUTE = "attribute_id"


def _rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def kind(spell: dict[str, Any]) -> str:
    return DAMAGE if spell["type"] == FIXED_DAMAGE else spell["type"]


def model(game: Any, spell: dict[str, Any]) -> dict[str, Any] | None:
    """The base GBA ability the PR has that is most like ``spell``."""
    import soc_monsters

    best: tuple[tuple[int, ...], dict[str, Any]] | None = None
    for s in game.spells:
        if s.get("added_by_extra_content") or soc_monsters.pr_ability(game, s) is None:
            continue
        is_skill = soc_monsters.FIRST_SKILL <= s["id"] <= soc_monsters.LAST_SKILL
        key = (
            kind(s) != kind(spell),
            s["target"] != spell["target"],
            s.get("status") != spell.get("status"),
            s["element"] != spell["element"],
            not is_skill,
            s["id"] not in spell["animation"].get("same_art_as", []),
            abs(s["power"] - spell["power"]),
        )
        if best is None or key < best[0]:
            best = (key, s)
    return best[1] if best else None


def art(
    game: Any, spell: dict[str, Any], rows: dict[str, dict[str, str]]
) -> str | None:
    """The PR attack art of the first base ability the GBA draws ``spell`` like."""
    import soc_monsters

    for other in spell["animation"].get("same_art_as", []):
        pr = soc_monsters.pr_ability(game, game.spells[other])
        if pr is not None and pr in rows:
            return rows[pr][ART]
    return None


def element_attributes(
    game: Any, rows: dict[str, dict[str, str]]
) -> dict[tuple[str, ...], str]:
    """GBA element(s) -> the PR attribute FF1 PR's own spells and skills with them have most
    often (time is 7, as Stop and Warp have, though the PR files the time Gaze under death, 8;
    no element is 0)."""
    import soc_monsters

    seen: dict[tuple[str, ...], Counter[str]] = {}
    for s in game.spells:
        if not s.get("added_by_extra_content"):
            pr = soc_monsters.pr_ability(game, s)
            if pr in rows:
                seen.setdefault(tuple(s["element"]), Counter())[
                    rows[pr][ATTRIBUTE]
                ] += 1
    return {k: v.most_common(1)[0][0] for k, v in seen.items()}


def ability_row(
    base: dict[str, str],
    spell: dict[str, Any],
    new_id: int,
    art_id: str | None,
    attribute: str | None = None,
) -> dict[str, str]:
    """The model's row with the GBA's power (damage), accuracy (base monster skills keep the
    GBA's accuracy as `adding_hit_rate`), element and art."""
    row = dict(base)
    row["id"] = row["sort_id"] = str(new_id)
    if kind(spell) == DAMAGE:
        row[POWER] = str(spell["power"])
    row[HIT_RATE] = str(spell["accuracy"])
    if attribute is not None:
        row[ATTRIBUTE] = attribute
    if art_id is not None:
        row[ART] = art_id
    return row


def name_key(gba_id: int) -> str:
    return f"MSG_SOC_ABI_NAME_{gba_id:03d}"


def _next_id(mod: ModWriter, table: str, existing: list[dict[str, str]]) -> int:
    added = mod.tables.get(table, ([], []))[1]
    return max([int(r["id"]) for r in existing] + [int(r[0]) for r in added]) + 1


def add_all(game: Any, export: Path, mod: ModWriter) -> dict[int, str]:
    """A row for each GBA ability the PR lacks; returns GBA ability id -> new PR ability id
    (also kept in ``game.new_abilities`` so the monsters' AI uses them)."""
    import soc_monsters

    header, base_rows = _rows(export / MASTER_DIR / "ability.csv")
    content_header, contents = _rows(export / MASTER_DIR / "content.csv")
    by_id = {r["id"]: r for r in base_rows}
    attributes = element_attributes(game, by_id)
    next_ability = _next_id(mod, "ability", base_rows)
    next_content = _next_id(mod, "content", contents)
    rows, content_rows, text = [], [], {}
    fixed: dict[str, int] = {}  # ability id -> its fixed damage (Excalipur: 1)
    for spell in game.spells:
        if not spell.get("added_by_extra_content"):
            continue
        like = model(game, spell)
        if like is None:
            game.note(spell["name"], "no base ability to copy")
            continue
        base = by_id[soc_monsters.pr_ability(game, like) or ""]
        row = ability_row(
            base,
            spell,
            next_ability,
            art(game, spell, by_id),
            attributes.get(tuple(spell["element"])),
        )
        rows.append([row[h] for h in header])
        by_id[row["id"]] = (
            row  # a later one may be drawn like it (Tidal Wave: Wind Slash)
        )
        content = dict.fromkeys(content_header, "None")
        content.update(
            id=str(next_content),
            mes_id_name=name_key(spell["id"]),
            icon_id="0",
            type_id=ABILITY_CONTENT_TYPE,
            type_value=str(next_ability),
        )
        content_rows.append([content[h] for h in content_header])
        text[name_key(spell["id"])] = spell["name"]
        game.new_abilities[spell["id"]] = str(next_ability)
        if spell["type"] == FIXED_DAMAGE:
            fixed[str(next_ability)] = int(spell["power"])
        next_ability += 1
        next_content += 1
    # base monster skills whose PR row hits less often than Dawn of Souls' (Orthros' Ink: 72
    # against the PR's 24): a copy with the GBA's accuracy for the Soul of Chaos monsters, the
    # base game keeping its own row
    for spell in game.spells:
        if not soc_monsters.FIRST_SKILL <= spell["id"] <= soc_monsters.LAST_SKILL:
            continue
        pr = soc_monsters.pr_ability(game, spell)
        base = by_id.get(pr or "")
        if base is None or base[HIT_RATE] == str(spell["accuracy"]):
            continue
        row = dict(base)
        row["id"] = row["sort_id"] = str(next_ability)
        row[HIT_RATE] = str(spell["accuracy"])
        rows.append([row[h] for h in header])
        content = dict.fromkeys(content_header, "None")
        content.update(
            id=str(next_content),
            mes_id_name=name_key(spell["id"]),
            icon_id="0",
            type_id=ABILITY_CONTENT_TYPE,
            type_value=str(next_ability),
        )
        content_rows.append([content[h] for h in content_header])
        text[name_key(spell["id"])] = spell["name"]
        game.new_abilities[spell["id"]] = str(next_ability)
        next_ability += 1
        next_content += 1
    add_rows(mod, export, "ability", rows)
    add_rows(mod, export, "content", content_rows)
    # Dawn of Souls' fixed damage (type 23: the power, no modifiers, never a miss; Excalipur 1),
    # set by the plugin in the battle's own calculation (DosBattle.cs)
    mod.extra_files[ABILITIES_FILE] = json.dumps({"fixed_damage": fixed}, indent=1)
    add_text(mod, export, text)
    return dict(game.new_abilities)
