"""The 67 monsters Dawn of Souls adds for Soul of Chaos, as FF1 Pixel Remaster monsters.

Rows: each new monster copies the PR row of a base monster (its model: the same size, families,
weaknesses and resistances where one has them) and takes the GBA's numbers. On the 127 monsters both
versions have, HP, EXP, gil, attack, hits, accuracy, defence, evasion, magic evasion, agility,
intelligence, critical rate and drop rate are equal in 97-100% of pairs (FF1 PR 1.2.1.0 export
against Dawn of Souls USA), so the GBA's values go in as they are. Families, weaknesses and
resistances are written as the PR's attribute and condition groups (``soc_resist``); families
are the PR's species (``FAMILY_SPECIES``) as the ``species_group`` holding exactly those species
(a new group where the game has none; no family: group 0).

Art: the monster's own sprite from the player's ROM (``scripts/legacy/ff1 extract --all``), served
by Magicite as a new image (the PR's FF1 monster images are the GBA's size: 32x32 and 48x48), and its
shadow as the second picture the PR has for every monster, which the game draws see-through. AI: a PR battle script (``Act``: abilities and their odds, as the base monsters'
scripts are) built from the GBA's odds of casting from its spell list and using a skill.
"""

from __future__ import annotations

import csv
import json
import logging
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import soc_content
import soc_hand
import soc_ids
import soc_inputs
import soc_names
import soc_packs
import soc_resist
import soc_thumbnails
from PIL import Image, ImageChops
from soc_build import MASTER_DIR, ModWriter, add_rows, add_text

log = logging.getLogger("soc_monsters")

FIRST_NEW = (
    128  # GBA monsters 128-194: the Soul of Chaos bosses, then the new normal ones
)
CHECKED = {
    "hp": "hp",
    "exp": "exp",
    "gil": "gill",
    "attack": "attack",
    "hits": "attack_count",
    "accuracy": "accuracy_rate",
    "defense": "defense",
    "evasion": "evasion_rate",
    "magic_defense": "magic_evasion_rate",
    "agility": "agility",
    "intellect": "intelligence",
    "crit_rate": "critical_rate",
    "drop_chance": "drop_rate",
}
IMAGE_RES = "Assets/GameAssets/Serial/Res/Battle/Monster"
AI_GROUP, AI_RES = "monster_ai", "Assets/GameAssets/Serial/Res/Battle/MonsterAI"
ATTACK_ABILITY = 1  # the PR's "Attack"
NO_DROP = "none"
BOSS_SIZE = "guest_boss"
BOSS_COLUMN_VALUE = "1"
NOT_BOSS = "0"
# A monster's status attack: the ailment it gives is a PR condition (attack_plus), the element of
# the hit an attribute group (attack_attribute). Read from the 127 base monsters both versions have
# (death 4, darkness 8, sleep 6, paralysis 7, poison 9, stone 10, every one as the PR has it);
# silence and confusion are the PR's condition ids for them (inferred: no base monster gives them).
AILMENT_CONDITION = {
    "death": "4",
    "blind": "8",
    "sleep": "6",
    "stun": "7",
    "poison": "9",
    "stone": "10",
    "silence": "5",
    "confuse": "11",
}
STATUS_ELEMENT_GROUP = (
    "2"  # the hit carries the status element (paralysis, darkness, sleep...)
)
STONE_ELEMENT_GROUP = "1"  # the hit carries the stone/poison element
DEATH_ELEMENT_GROUP = "0"  # a death touch, as FF1 PR's own


def status_attack(new: dict[str, Any]) -> tuple[str, str]:
    """(attack_plus, attack_attribute) for the GBA's status attack."""
    ailments = new.get("status_attack_ailment", [])
    plus = AILMENT_CONDITION.get(ailments[0], "0") if ailments else "0"
    element = set(new.get("status_attack_element", []))
    if "death" in element:
        # FF1 PR's own death touch carries no element (its one base death-toucher: attack_plus 4,
        # attack_attribute 0); Catoblepas' and Reaper's
        return plus, DEATH_ELEMENT_GROUP
    if "stone" in element:
        return plus, STONE_ELEMENT_GROUP
    if element:
        return plus, STATUS_ELEMENT_GROUP
    return plus, "0"


SPRITEDATA = (
    "Rect = [0,0,{w},{h}]\nPivot = [0.5,0]\nPixelsPerUnit = 1\nBorder = [0,0,0,0]\n"
    "WrapMode = Clamp\nFilterMode = Point\n"
)


def group_name(gba_id: int) -> str:
    return f"mn_ff1_s{gba_id:03d}"


def _norm_set(values: list[str]) -> frozenset[str]:
    return frozenset(values)


@dataclass
class Game:
    header: list[str]
    rows: list[dict[str, str]]  # PR monster rows
    names: dict[str, str]  # PR text key -> English
    abilities: dict[str, str]  # normalised ability name -> PR ability id
    gba: list[dict[str, Any]]
    ai: dict[int, dict[str, Any]]  # GBA AI by monster id (its file name)
    spells: list[dict[str, Any]]
    reduced: dict[str, list[str]] = field(default_factory=dict)
    stand_ins: dict[str, str] = field(
        default_factory=dict
    )  # GBA ability -> PR stand-in
    # GBA abilities the PR lacked, added as rows (soc_abilities): GBA id -> PR ability id
    new_abilities: dict[int, str] = field(default_factory=dict)
    # species_group: the set of species ids of each group id; rows the build adds
    species_groups: dict[frozenset[int], str] = field(default_factory=dict)
    new_species_rows: list[list[str]] = field(default_factory=list)

    def note(self, monster: str, why: str) -> None:
        self.reduced.setdefault(monster, []).append(why)


def pairs(game: Game) -> list[tuple[dict[str, Any], dict[str, str]]]:
    by: dict[str, dict[str, str]] = {}
    for r in game.rows:
        by.setdefault(soc_content.norm(game.names.get(r["mes_id_name"], "")), r)
    return [
        (g, by[soc_content.norm(g["name"])])
        for g in game.gba[:FIRST_NEW]
        if soc_content.norm(g["name"]) in by
    ]


# Dawn of Souls' family bit -> FF1 PR's species id. Read from the 127 base monsters both versions
# have: every single-family monster maps this way except where FF1 PR gave its own monster another
# species (FF1 PR 1.2.1.0 species_group.csv against Dawn of Souls USA monsters.json)
FAMILY_SPECIES = {
    "regenerating": 1,
    "spellcaster": 2,
    "aquatic": 3,
    "lycanthrope": 4,
    "undead": 5,
    "giant": 6,
    "dragon": 7,
    "supernatural": 8,
}
NO_SPECIES = "0"


def species_group(game: Game, families: Any) -> str:
    """The species_group id holding exactly the species of ``families`` (made if missing)."""
    wanted = frozenset(
        FAMILY_SPECIES[f] for f in _norm_set(families) if f in FAMILY_SPECIES
    )
    if not wanted:
        return NO_SPECIES
    if wanted not in game.species_groups:
        rows = game.new_species_rows
        made = len({r[1] for r in rows})
        group = str(soc_ids.first("species_group.group_id") + made)
        game.species_groups[wanted] = group
        for sp in sorted(wanted):
            row_id = soc_ids.first("species_group") + len(rows)
            rows.append([str(row_id), group, str(sp)])
    return game.species_groups[wanted]


def model(
    new: dict[str, Any], base: list[tuple[dict[str, Any], dict[str, str]]]
) -> tuple[dict[str, Any], dict[str, str]]:
    def cost(p: tuple[dict[str, Any], dict[str, str]]) -> tuple[int, ...]:
        g, _ = p
        size = (
            0
            if g["size"] == new["size"]
            or (new["size"] == BOSS_SIZE and g["size"] == "large")
            else 1
        )
        extra = len(_norm_set(g["resist"]) - _norm_set(new["resist"])) + len(
            _norm_set(g["weak"]) ^ _norm_set(new["weak"])
        )
        family = len(_norm_set(g["family"]) ^ _norm_set(new["family"]))
        return (size, extra, family, abs(g["hp"] - new["hp"]))

    return min(base, key=cost)


def monster_row(
    game: Game,
    new: dict[str, Any],
    pr_id: int,
    contents: soc_content.Contents,
    script_id: int,
    resist: soc_resist.Resist,
) -> dict[str, str]:
    base = pairs(game)
    _, r_model = model(new, base)
    row = dict(r_model)
    row["id"] = str(pr_id)
    row["mes_id_name"] = name_key(new["id"])
    for g, col in CHECKED.items():
        row[col] = str(new[g])
    row["species"] = species_group(game, new["family"])
    row["resistance_attribute"], row["resistance_condition"] = resist.ids(
        new["weak"], new["resist"], new["family"]
    )
    row["initial_condition"] = initial_condition(base, new)
    row.update(look(base, new))
    row["boss"] = BOSS_COLUMN_VALUE if new["size"] == BOSS_SIZE else NOT_BOSS
    row["attack_plus"], row["attack_attribute"] = status_attack(new)
    row["attack_plus_group"] = "0"
    row["monster_asset_id"] = str(soc_ids.own("monster_asset", new["id"]))
    row["script_id"] = str(script_id)
    row["drop_content_id1"], row["drop_content_id1_value"] = "0", "0"
    if new["drop_type"] != NO_DROP:
        got = contents.lookup(
            {"type": new["drop_type"], "id": new["drop_id"], "name": new["drop_name"]}
        )
        if got is None:
            game.note(new["name"], f"drop {new['drop_name']} not in the PR")
        else:
            row["drop_content_id1"], row["drop_content_id1_value"] = (
                str(got[0]),
                str(got[1]),
            )
            row["drop_rate"] = str(drop_rate(new["drop_chance"]))
    return row


DROP_PERCENT_MAX = 100


def drop_rate(chance: int) -> int:
    """FF1 PR's drop_rate for Dawn of Souls' chance byte: the GBA drops nothing at 0 and otherwise
    when ``rand % 100 <= chance`` (ROM 0x0807CAC0-0x0807CAFC), so byte + 1 percent; FF1 PR drops when
    ``Random.Range(0, 100) < drop_rate`` (``BattleItemDropPlug.Lot``, read in its code)."""
    return 0 if chance <= 0 else min(DROP_PERCENT_MAX, chance + 1)


FIEND_SIZE = "fiend"
STYLE_COLUMNS = ("in_type_id", "disappear_type_id", "luck")
ATTACK_ART = "battle_effect_asset_id"


def look(
    base: list[tuple[dict[str, Any], dict[str, str]]], new: dict[str, Any]
) -> dict[str, str]:
    """How the monster attacks, enters and dies, learned from the base monsters both versions
    have: the attack art the base monsters with its GBA ``attack_animation`` use, and the entry,
    death and luck of base monsters of its size, a guest boss taking the fiends' (a boss's entry
    and death, luck 22; the model's could be Garland's or an ordinary monster's). Columns with
    nothing to learn keep the model's."""
    out: dict[str, str] = {}
    art = Counter(
        r[ATTACK_ART]
        for g, r in base
        if g.get("attack_animation") == new.get("attack_animation")
    )
    if art:
        out[ATTACK_ART] = art.most_common(1)[0][0]
    size = FIEND_SIZE if new["size"] == BOSS_SIZE else new["size"]
    styles = Counter(
        tuple(r[c] for c in STYLE_COLUMNS) for g, r in base if g["size"] == size
    )
    if styles:
        out.update(zip(STYLE_COLUMNS, styles.most_common(1)[0][0], strict=True))
    return out


REGENERATING = "regenerating"
NO_CONDITION = "0"


def initial_condition(
    base: list[tuple[dict[str, Any], dict[str, str]]], new: dict[str, Any]
) -> str:
    """Regen for the GBA's regenerating family only (FF1 PR 1.2.1.0 gives its Regen row value to
    exactly the base monsters of that family); else none, whatever the model row has (Cagnazzo,
    the Phantom Train and the Killer Shark had copied Regen)."""
    if REGENERATING not in _norm_set(new["family"]):
        return NO_CONDITION
    return next(
        (
            r["initial_condition"]
            for g, r in base
            if REGENERATING in _norm_set(g["family"])
            and r["initial_condition"] != NO_CONDITION
        ),
        NO_CONDITION,
    )


def name_key(gba_id: int) -> str:
    return f"MSG_SOC_MON_NAME_{gba_id:03d}"


def name_texts(gba_dir: Path, gba_ids: list[int]) -> dict[str, str]:
    """Dawn of Souls' names of these monsters, by ``name_key`` (its other languages follow from
    the key: soc_languages)."""
    monsters = json.loads((gba_dir / "monsters.json").read_text(encoding="utf-8"))
    names = {m["id"]: m["name"] for m in monsters}
    return {name_key(g): names[g] for g in gba_ids}


def stand_in(game: Game, spell_id: int) -> dict[str, Any] | None:
    """For a GBA ability the PR lacks: the base ability the PR has that is most like it: the same
    kind of effect and targets, then the same elements, then one the GBA draws with the same art,
    then the nearest power. Chosen from data only."""
    want = game.spells[spell_id]
    best: tuple[tuple[int, ...], dict[str, Any]] | None = None
    for s in game.spells[:spell_id]:
        if pr_ability(game, s) is None:
            continue
        shares_art = s["id"] in want["animation"].get("same_art_as", [])
        key = (
            0 if s["type"] == want["type"] else 1,
            0 if s["target"] == want["target"] else 1,
            0 if s["element"] == want["element"] else 1,
            0 if shares_art else 1,
            abs(s["power"] - want["power"]),
        )
        if best is None or key < best[0]:
            best = (key, s)
    return best[1] if best else None


# GBA monster skills 65-90 are FF1 PR abilities 69-94 in the same order (all 26 agree in name and
# power, checked against 1.2.1.0's data). By id, not name: the PR has six "Gaze" and five "Blaze"
# rows (death, stone, paralysis...), which a name cannot tell apart.
FIRST_SKILL, LAST_SKILL, SKILL_TO_PR = 65, 90, 4


def pr_ability(game: Game, spell: dict[str, Any]) -> str | None:
    """The PR ability id of a GBA spell or skill the PR has (or the mod added), else None."""
    if spell["id"] in game.new_abilities:
        return game.new_abilities[spell["id"]]
    if spell.get("added_by_extra_content"):
        return None
    if FIRST_SKILL <= spell["id"] <= LAST_SKILL:
        return str(spell["id"] + SKILL_TO_PR)
    return game.abilities.get(soc_content.norm(spell["name"]))


def ability_for(game: Game, spell_id: int, monster: str) -> str | None:
    """The PR ability for a GBA spell or monster ability, or its stand-in (noted)."""
    spell = game.spells[spell_id]
    ab = pr_ability(game, spell)
    if ab is not None:
        return ab
    other = stand_in(game, spell_id)
    if other is None:
        game.note(monster, f"{spell['name']}: no stand-in, attacks instead")
        return None
    game.stand_ins[spell["name"]] = other["name"]
    return pr_ability(game, other)


def act_table(game: Game, new: dict[str, Any]) -> tuple[list[int], list[float]]:
    """The monster's actions and their odds (percent) from its GBA AI: first the chance to cast
    the next spell of its list, else the chance to use the next skill, else a plain attack. A list
    is used in turn on the GBA; here each entry gets its share of the odds."""
    ai = game.ai[new["id"]]
    odds: dict[int, float] = {}
    left = 1.0
    for op in ai["operations"]:
        if op["op"] == "attack" or not op.get("queue_names"):
            continue
        # a chance over its out_of (Scarmiglione's 133/128) is every turn (read in the ROM)
        p = min(1.0, op["chance"] / op["out_of"]) if op["out_of"] else 0.0
        if p <= 0:
            continue
        share = left * p / len(op["queue_names"])
        for spell_id in op["queue"]:
            ab = ability_for(game, spell_id, new["name"])
            if ab is None:
                continue
            odds[int(ab)] = odds.get(int(ab), 0.0) + share
        left *= 1 - p
    acts = [ATTACK_ABILITY, *odds]
    rates = [
        round(100 * (1 - sum(odds.values())), 2),
        *(round(100 * v, 2) for v in odds.values()),
    ]
    return acts, rates


def label(g: dict[str, Any]) -> str:
    """The monster's name in its AI script's own (never shown): plain letters, or its number."""
    return g["name"] if g["name"].isascii() else f"{g['id']:03d}"


def ai_script(name: str, acts: list[int], rates: list[float]) -> dict[str, Any]:
    """A battle AI as the base monsters' simple ones are (sc_ai_027_Hellhound): wait, act from
    one table, loop."""
    act: dict[str, Any] = {"iValues": acts, "rValues": rates}

    def m(
        label: str, mnemonic: str, operands: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        out: dict[str, Any] = {"label": label, "mnemonic": mnemonic}
        if operands is not None:
            out["operands"] = operands
        return out

    body = [
        m("0000", "Nop"),
        m("0001", "SyncAI", {"iValues": [6]}),
        m("0002", "StartTable", {"iValues": [0]}),
        m("0003", "Act", act),
        m("0004", "EndTable"),
        m("0005", "JumpBattleAI", {"iValues": [0]}),
        m("0006", "Nop"),
        m("0007", "Exit"),
    ]
    return {
        "Name": f"BattleAI-monster-{name}",
        "EntryPoint": 0,
        "Count": 1,
        "Mnemonics": body,
    }


BOSS_CANVAS = (112, 120)
# the one colour of all 58 shadow pictures of FF1 PR (1.2.1.0). It is solid there: the game makes it see-through as it
# draws it, in battle (the material LastShadowMatrial) and on the bestiary's page (LibraryInfoController)
SHADOW_COLOUR = (24, 24, 24, 255)
CLEAR = (0, 0, 0, 0)
# the ROM's one picture that is cut off at its left, where the screen begins (soc_encounters.AT_THE_EDGE): the
# Phantom Train. As it dies FF1 PR shakes it a column to the right, and the ground would show beside it
CUT_OFF = frozenset({0x8F})


def body(g: dict[str, Any]) -> str:
    """The ROM's sprite without its shadow (``legacy.ff1.sprites``), in the extract."""
    return f"sprites/bodies/{g['id']:02x}.png"


def load(export: Path, gba_dir: Path) -> Game:
    master = export / MASTER_DIR
    with (master / "monster.csv").open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        header = list(reader.fieldnames or [])
    text = soc_content.read_text(export)
    with (master / "content.csv").open(encoding="utf-8", newline="") as f:
        abilities = {
            soc_content.norm(text.get(r["mes_id_name"], "")): r["type_value"]
            for r in csv.DictReader(f)
            if r["type_id"] == "4"
        }
    gba = soc_names.read(gba_dir, "monsters.json", export)
    ai = {
        int(p.stem, 16): json.loads(p.read_text(encoding="utf-8"))
        for p in soc_inputs.need_some(gba_dir / "ai", "*.json")
    }
    spells = soc_names.read(gba_dir, "spells.json", export)
    game = Game(header, rows, text, abilities, gba, ai, spells)
    members: dict[str, set[int]] = {}
    with (master / "species_group.csv").open(encoding="utf-8", newline="") as f:
        species = list(csv.DictReader(f))
    for r in species:
        members.setdefault(r["group_id"], set()).add(int(r["species_id"]))
    game.species_groups = {frozenset(v): k for k, v in members.items()}
    return game


def add_all(
    export: Path,
    gba_dir: Path,
    mod: ModWriter,
    contents: soc_content.Contents,
    resist: soc_resist.Resist,
) -> tuple[dict[int, int], list[soc_packs.Boss]]:
    """Every new monster: rows, art, AI. Returns GBA monster id -> PR monster id, and the big bosses' pictures."""
    import soc_abilities

    game = load(export, gba_dir)
    soc_abilities.add_all(game, export, mod)
    ids: dict[int, int] = {}
    games = {int(r["id"]): r for r in game.rows}
    rows, assets, scripts, text = [], [], [], {}
    drawn: list[soc_packs.Shown] = []
    hands: dict[int, soc_hand.Row] = {}
    bosses: list[soc_packs.Boss] = []
    for g in game.gba[FIRST_NEW:]:
        pr_id = soc_ids.own("monster", g["id"])
        script_id = soc_ids.own("monster_ai_script", g["id"])
        ids[g["id"]] = pr_id
        script_name = f"sc_ai_soc_{g['id']:03d}"
        sprite, bare = gba_dir / g["sprite"], gba_dir / body(g)
        row = monster_row(game, g, pr_id, contents, script_id, resist)
        shown, shadow, down = pictures(g["id"], sprite, bare)
        row.update(soc_hand.cursor(g["id"], shown, down, games))
        hands[g["id"]] = row
        rows.append([row[h] for h in game.header])
        scripts.append([str(script_id), script_name])
        acts, rates = act_table(game, g)
        mod.put_json(
            AI_GROUP,
            f"{AI_RES}/{script_name}",
            ai_script(label(g), acts, rates),
            script_name,
        )
        group = group_name(g["id"])
        asset_id = soc_ids.own("monster_asset", g["id"])
        assets.append([str(asset_id), group, "c00", "0", "0", "0", "0"])
        drawn.append(add_image(mod, group, shown, shadow))
        whole = Image.open(sprite).convert("RGBA")
        if whole.size == BOSS_CANVAS:
            bosses.append(boss(pr_id, g["id"], row, drawn[-1], whole, shown, shadow))
        soc_thumbnails.add(mod, bare, group, "c00", g["id"])
        text[name_key(g["id"])] = g["own_name"]
    soc_packs.write_pictures(mod, drawn)
    mod.extra_files[soc_hand.TURNED_FILE] = json.dumps(soc_hand.turned(hands, ids))
    copies, copy_rows, copy_scripts = add_copies(game, mod, contents, resist)
    rows += copy_rows
    soc_packs.write_groups(mod, game.header, rows)
    scripts += copy_scripts
    # a copy's defeats count for its base monster's bestiary entry (plugin Battles.cs)
    mod.extra_files[COPIES_FILE] = json.dumps(
        {
            "copies": {str(pr): gid + 1 for gid, pr in copies.items()},
        },
        indent=1,
    )
    ids.update(copies)
    add_rows(mod, export, "monster", rows)
    add_rows(mod, export, "species_group", game.new_species_rows)
    add_rows(mod, export, "monster_asset", assets)
    add_rows(mod, export, "monster_ai_script", scripts)
    add_text(mod, export, text)
    for name, why in sorted(game.reduced.items()):
        log.info("reduced: %s: %s", name, "; ".join(why))
    for name, other in sorted(game.stand_ins.items()):
        log.info("stand-in: %s -> %s", name, other)
    log.info("added %d monsters", len(rows))
    return ids, bosses


# Base monsters Soul of Chaos fields (the dragon trial's four, Dragon Zombie, Vampire, Astos, the
# Wyrm of its tables). FF1 PR's rows for them differ from Dawn of Souls' in AI odds, drops and
# resistances (breath 50% against 25-48%, Dragon Zombie's Megalixir, White Dragon's
# stone resistance...), so Soul of Chaos parties take a copy of each: the base row's look, name and
# stats, with Dawn of Souls' AI, drop and resistances. The base game keeps its own rows, and a
# defeated copy counts for its base monster's bestiary entry (plugin Battles.cs).
COPIES_FILE = "monster_copies.json"
REUSED_BASE = (
    60,  # Vampire
    66,  # White Dragon
    67,  # Red Dragon
    68,  # Dragon Zombie
    84,  # Wyrm
    106,  # Green Dragon
    107,  # Blue Dragon
    113,  # Astos
)


def base_copy(
    game: Game,
    g: dict[str, Any],
    pr_id: int,
    contents: soc_content.Contents,
    script_id: int,
    resist: soc_resist.Resist,
) -> dict[str, str]:
    """A copy of a base monster's own PR row (``g`` its GBA record) with Dawn of Souls' AI,
    drop and resistances."""
    base = next(r for r in game.rows if r["id"] == str(g["id"] + 1))
    row = dict(base)
    row["id"] = str(pr_id)
    row["script_id"] = str(script_id)
    row["resistance_attribute"], row["resistance_condition"] = resist.ids(
        g["weak"], g["resist"], g["family"]
    )
    row["drop_content_id1"], row["drop_content_id1_value"], row["drop_rate"] = (
        "0",
        "0",
        "0",
    )
    if g["drop_type"] != NO_DROP:
        got = contents.lookup(
            {"type": g["drop_type"], "id": g["drop_id"], "name": g["drop_name"]}
        )
        if got is not None:
            row["drop_content_id1"], row["drop_content_id1_value"] = map(str, got)
            row["drop_rate"] = str(drop_rate(g["drop_chance"]))
    return row


def add_copies(
    game: Game,
    mod: ModWriter,
    contents: soc_content.Contents,
    resist: soc_resist.Resist,
) -> tuple[dict[int, int], list[list[str]], list[list[str]]]:
    """The base monsters' copies (REUSED_BASE): GBA monster id -> the copy's PR id, their monster
    rows and their AI scripts' rows."""
    ids: dict[int, int] = {}
    rows, scripts = [], []
    for g in game.gba[:FIRST_NEW]:
        if g["id"] not in REUSED_BASE:
            continue
        pr_id = soc_ids.own("monster", g["id"])
        script_id = soc_ids.own("monster_ai_script", g["id"])
        ids[g["id"]] = pr_id
        script_name = f"sc_ai_soc_base_{g['id']:03d}"
        row = base_copy(game, g, pr_id, contents, script_id, resist)
        rows.append([row[h] for h in game.header])
        scripts.append([str(script_id), script_name])
        acts, rates = act_table(game, g)
        mod.put_json(
            AI_GROUP,
            f"{AI_RES}/{script_name}",
            ai_script(label(g), acts, rates),
            script_name,
        )
    return ids, rows, scripts


def hangs(img: Image.Image) -> bool:
    """Does the ROM's picture of a boss begin at the very top? Then the boss hangs there, and stays."""
    drawn = img.getchannel("A").getbbox()
    return drawn is not None and drawn[1] == 0


def boss(
    pr_id: int,
    monster: int,
    row: soc_hand.Row,
    told: soc_packs.Shown,
    whole: Image.Image,
    shown: Image.Image,
    shadow: Image.Image,
) -> soc_packs.Boss:
    """What the plugin is told of a big boss. ``whole``: the ROM's picture; ``shown``, ``shadow``: the build's two."""
    low = max(box[3] for p in (shown, shadow) if (box := p.getchannel("A").getbbox()))
    return soc_packs.Boss(
        monster=pr_id,
        shown=told,
        hangs=hangs(whole),
        front=monster in soc_hand.AT_THE_FRONT,
        free=shown.height - low,
        hand=(int(row[soc_hand.X]), int(row[soc_hand.Y])),
    )


def lowered_by(img: Image.Image, bare: Image.Image) -> int:
    """How many rows a boss is lowered in its picture, until its feet are where FF1 PR's own largest bosses have theirs,
    or its shadow where they have theirs. FF1 PR puts the picture's bottom edge on the ground; the ROM leaves up
    to 40 empty rows there. One that hangs from the picture's top edge stays, and so does one that is no boss."""
    drawn, feet = img.getchannel("A").getbbox(), bare.getchannel("A").getbbox()
    if img.size != BOSS_CANVAS or drawn is None or feet is None or hangs(img):
        return 0
    down = min(img.height - drawn[3], img.height - soc_packs.UNDER_THE_FEET - feet[3])
    return max(0, down)


def stood(img: Image.Image, down: int) -> Image.Image:
    """The picture with what is drawn in it so many rows lower."""
    if not down:
        return img
    lowered = Image.new("RGBA", img.size, CLEAR)
    lowered.paste(img, (0, down))
    return lowered


def shadow_of(img: Image.Image, bare: Image.Image) -> Image.Image:
    """What the ROM's picture has beside the monster (``bare``): its shadow, in FF1 PR's colour for one."""
    shadow = Image.new("RGBA", img.size, CLEAR)
    only = ImageChops.subtract(img.getchannel("A"), bare.getchannel("A"))
    shadow.paste(SHADOW_COLOUR, (0, 0), only)
    return shadow


def past_the_edge(img: Image.Image) -> Image.Image:
    """The picture with its first column once more at its left, for the shake, and an empty one at its right, so that
    its middle, which FF1 PR places everything by, stays where it is."""
    wider = Image.new("RGBA", (img.width + 2, img.height), CLEAR)
    wider.paste(img.crop((0, 0, 1, img.height)), (0, 0))
    wider.paste(img, (1, 0))
    return wider


def pictures(
    monster: int, sprite: Path, bare: Path
) -> tuple[Image.Image, Image.Image, int]:
    """The monster and its shadow as the PR has them, in two pictures of one size, and how many rows lower than in the
    ROM's. ``sprite``: the ROM's picture, which has both; ``bare``: the same without the shadow."""
    img, seen = (Image.open(p).convert("RGBA") for p in (sprite, bare))
    down = lowered_by(img, seen)
    shown, shadow = stood(seen, down), stood(shadow_of(img, seen), down)
    if monster in CUT_OFF:
        shown, shadow = past_the_edge(shown), past_the_edge(shadow)
    return shown, shadow, down


def picture_of(group: str, suffix: str) -> str:
    up = group.upper()
    return f"{IMAGE_RES}/{up}/{up}_{suffix}"


def add_image(
    mod: ModWriter, group: str, shown: Image.Image, shadow: Image.Image
) -> soc_packs.Shown:
    """The PR images ``{GROUP}_C00`` and ``{GROUP}_Shadow``."""
    up = group.upper()
    said: list[str] = []
    for suffix, picture in (("C00", shown), ("Shadow", shadow)):
        asset, png = picture_of(group, suffix), _png(picture)
        mod.put_bytes(group, asset, ".png", png, f"{up}_{suffix}")
        said += [asset, soc_packs.sha256(png)]
        data = SPRITEDATA.format(w=picture.width, h=picture.height)
        mod.put(group, asset, ".spritedata", data, None)
    return soc_packs.Shown(
        group, *said, soc_packs.empty_picture(mod, shadow.size, SPRITEDATA)
    )


def _png(img: Image.Image) -> bytes:
    import io

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
