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
by Magicite as a new image (the PR's FF1 monster images are the GBA's size: 32x32 and 48x48), with an
empty shadow picture (the sprite carries its own). AI: a PR battle script (``Act``: abilities and their odds, as the base monsters'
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
import soc_inputs
import soc_resist
from PIL import Image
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
ASSET_BASE = 2000  # monster_asset id = this + GBA monster id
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
    species_rows: int = 0  # the game's last species_group row id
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
        group = str(max((int(g) for g in game.species_groups.values()), default=0) + 1)
        game.species_groups[wanted] = group
        next_row = len(game.new_species_rows) + game.species_rows
        for k, sp in enumerate(sorted(wanted)):
            game.new_species_rows.append([str(next_row + k + 1), group, str(sp)])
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
    row["monster_asset_id"] = str(ASSET_BASE + new["id"])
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


def no_shadow(size: tuple[int, int]) -> Image.Image:
    """An empty shadow picture: the ROM's sprites carry their own shadow under their feet, and the
    bestiary would show a second one behind the body."""
    return Image.new("RGBA", size, (0, 0, 0, 0))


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
    gba = json.loads((gba_dir / "monsters.json").read_text(encoding="utf-8"))
    ai = {
        int(p.stem, 16): json.loads(p.read_text(encoding="utf-8"))
        for p in soc_inputs.need_some(gba_dir / "ai", "*.json")
    }
    spells = json.loads((gba_dir / "spells.json").read_text(encoding="utf-8"))
    game = Game(header, rows, text, abilities, gba, ai, spells)
    members: dict[str, set[int]] = {}
    with (master / "species_group.csv").open(encoding="utf-8", newline="") as f:
        species = list(csv.DictReader(f))
    for r in species:
        members.setdefault(r["group_id"], set()).add(int(r["species_id"]))
    game.species_groups = {frozenset(v): k for k, v in members.items()}
    game.species_rows = max((int(r["id"]) for r in species), default=0)
    return game


def pr_monster_id(game: Game, gba_id: int) -> int:
    """New monsters follow the PR's own ids in GBA order."""
    return max(int(r["id"]) for r in game.rows) + 1 + (gba_id - FIRST_NEW)


def add_all(
    export: Path,
    gba_dir: Path,
    mod: ModWriter,
    contents: soc_content.Contents,
    resist: soc_resist.Resist,
) -> dict[int, int]:
    """Every new monster: rows, art, AI. Returns GBA monster id -> PR monster id."""
    import soc_abilities

    game = load(export, gba_dir)
    soc_abilities.add_all(game, export, mod)
    master = export / MASTER_DIR
    with (master / "monster_ai_script.csv").open(encoding="utf-8", newline="") as f:
        next_script = max(int(r["id"]) for r in csv.DictReader(f)) + 1
    ids: dict[int, int] = {}
    rows, assets, scripts, text = [], [], [], {}
    for g in game.gba[FIRST_NEW:]:
        pr_id = pr_monster_id(game, g["id"])
        ids[g["id"]] = pr_id
        script_name = f"sc_ai_soc_{g['id']:03d}"
        row = monster_row(game, g, pr_id, contents, next_script, resist)
        rows.append([row[h] for h in game.header])
        scripts.append([str(next_script), script_name])
        acts, rates = act_table(game, g)
        mod.put_json(
            AI_GROUP,
            f"{AI_RES}/{script_name}",
            ai_script(g["name"], acts, rates),
            script_name,
        )
        next_script += 1
        group = group_name(g["id"])
        assets.append([str(ASSET_BASE + g["id"]), group, "c00", "0", "0", "0", "0"])
        add_image(mod, gba_dir / g["sprite"], group)
        text[name_key(g["id"])] = g["name"]
    copies, copy_rows, copy_scripts = add_copies(
        game, mod, contents, resist, max(ids.values()) + 1, next_script
    )
    rows += copy_rows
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
    return ids


# Base monsters Soul of Chaos fields (the dragon trial's four, Dragon Zombie, Vampire, Astos, the
# Wyrm of its tables). FF1 PR's rows for them differ from Dawn of Souls' in AI odds, drops and
# resistances (breath 50% against 25-48%, Dragon Zombie's Megalixir, White Dragon's
# stone resistance...), so Soul of Chaos parties take a copy of each: the base row's look, name and
# stats, with Dawn of Souls' AI, drop and resistances. The base game keeps its own rows, and a
# defeated copy counts for its base monster's bestiary entry (plugin Battles.cs).
COPIES_FILE = "monster_copies.json"
REUSED_BASE = (
    "White Dragon",
    "Red Dragon",
    "Dragon Zombie",
    "Green Dragon",
    "Blue Dragon",
    "Vampire",
    "Astos",
    "Wyrm",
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
    first_id: int,
    next_script: int,
) -> tuple[dict[int, int], list[list[str]], list[list[str]]]:
    """The base monsters' copies (REUSED_BASE): GBA monster id -> the copy's PR id, their monster
    rows and their AI scripts' rows."""
    ids: dict[int, int] = {}
    rows, scripts = [], []
    for g in game.gba[:FIRST_NEW]:
        if g["name"] not in REUSED_BASE:
            continue
        pr_id = first_id + len(ids)
        ids[g["id"]] = pr_id
        script_name = f"sc_ai_soc_base_{g['id']:03d}"
        row = base_copy(game, g, pr_id, contents, next_script, resist)
        rows.append([row[h] for h in game.header])
        scripts.append([str(next_script), script_name])
        acts, rates = act_table(game, g)
        mod.put_json(
            AI_GROUP,
            f"{AI_RES}/{script_name}",
            ai_script(g["name"], acts, rates),
            script_name,
        )
        next_script += 1
    return ids, rows, scripts


def add_image(mod: ModWriter, sprite: Path, group: str) -> None:
    """The ROM's sprite as the PR image ``{GROUP}_C00``, with ``{GROUP}_Shadow``."""
    img = Image.open(sprite).convert("RGBA")
    up = group.upper()
    folder = f"{IMAGE_RES}/{up}"
    for suffix, picture in (("C00", img), ("Shadow", no_shadow(img.size))):
        asset = f"{folder}/{up}_{suffix}"
        mod.put_bytes(group, asset, ".png", _png(picture), f"{up}_{suffix}")
        data = SPRITEDATA.format(w=picture.width, h=picture.height)
        mod.put(group, asset, ".spritedata", data, None)


def _png(img: Image.Image) -> bytes:
    import io

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
