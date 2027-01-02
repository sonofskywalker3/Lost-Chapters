"""How many files of each kind a Soul of Chaos build wrote, and whether that is what its inputs call for.

``count`` sorts the built mod's files into kinds. ``wanted`` works out from the inputs alone (the plan's
maps, the ROM extract's lists, the export's key lists), not from what the builders returned, how many of
each kind there must be. ``loose_ends`` finds what the mod names and does not hold: a key, a table's
script or sprite, a map's tile picture, an animation's frame. ``check`` runs both on the finished folder,
before it replaces the last build, and ``loose_objects`` looks there for people and things on the maps that
name a script, a line or a row neither the mod nor the game has.
"""

from __future__ import annotations

import collections
import csv
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import soc_backgrounds
import soc_events
import soc_fieldsprites
import soc_fiends
import soc_inputs
import soc_monsters
import soc_packs
import soc_see_map
import soc_sky
import soc_spins
import soc_statues
import soc_water
import soc_world
from soc_modwriter import (
    KEYS_FILE,
    KEYS_FOLDER,
    MASTER_DIR,
    TEXT_LANGUAGES,
    read_rows,
)

MAP_LAYERS = frozenset(
    {
        "tilemap",
        "collision",
        "entity_default",
        "attribute",
        "transportation",
        "damage",
    }
)
SCRIPT, MAP_SCRIPT = "sc_", "sc_map_"
MONSTER, MAP, THUMBNAIL = "mn_", "map_", "mt_"
OWN_ATLAS = "_soc"  # in the name of a tile picture the build made
# what the plugin reads beside the groups, all made by every whole build
PLUGIN_FILES = (
    "abilities.json",
    "afterbattle.json",
    "backgrounds.json",
    "clouds.json",
    "deals.json",
    "drifts.json",
    "hands.json",
    "hits.json",
    "ids.json",
    "items.json",
    "loops.json",
    "monster_copies.json",
    "offsets.json",
    "puppet_drifts.json",
    "reveals.json",
    "visits.json",
    "walkers.json",
    "wipeout.json",
)
ANIM_INFO = "anim_info"
PACKAGE = "package"
MONSTER_PICTURES = 2  # the monster and its shadow
CLEAR_PICTURES = 1
# table -> the column that names something the mod must hold: a script's file, a sprite's group
SCRIPT_TABLES = ("script", "map_script", "monster_ai_script")
GROUP_TABLES = {"mapobject": "asset_name", "monster_asset": "group_name"}


def _map_kind(name: str, suffix: str) -> str:
    if suffix == ".png":
        return "map tile pictures"
    if name in MAP_LAYERS:
        return f"maps: {name}"
    if name.startswith(MAP_SCRIPT):
        return "map scripts"
    if name.startswith(SCRIPT):
        return "event scripts"
    return "map packages" if name == PACKAGE else "event objects"


def _picture_kind(what: str, suffix: str) -> str:
    kinds = {".png": "pictures", ".spritedata": "picture places", ".atlas": "atlases"}
    return f"{what}: {kinds.get(suffix, 'animations')}"


def kind_of(path: Path) -> str:
    """The kind of a file, by its path in the mod's files folder."""
    group = path.parts[0]
    if len(path.parts) == 1:
        return "plugin files"
    if path.parts[1] == KEYS_FOLDER:
        return "key lists"
    if group == soc_sky.FAR_GROUP:
        return _picture_kind("skies", path.suffix)
    if group == soc_water.GROUP:
        return _picture_kind("waters", path.suffix)
    if group == soc_statues.FLAME_NAME:
        return "FF4's flame"
    if group.startswith(MAP):
        return _map_kind(path.stem, path.suffix)
    if group.startswith(MONSTER):
        return _picture_kind("monsters", path.suffix)
    if group.startswith(THUMBNAIL):
        return _picture_kind("monster thumbnails", path.suffix)
    if group.startswith(soc_inputs.FIELD_SPRITES):
        return _picture_kind("field sprites", path.suffix)
    others = {
        soc_monsters.AI_GROUP: "monster AI scripts",
        "backgrounds": "battle backgrounds",
        "clouds": "cloud pictures",
        soc_packs.FOLDER: "files for other mods' pictures",
        "master": "tables",
        **dict.fromkeys((g for g, _ in soc_inputs.TEXT_GROUPS), "text files"),
    }
    return others.get(group, group)


def count(files: Path) -> dict[str, int]:
    """Kind -> how many files of it the mod's files folder holds."""
    found = collections.Counter(
        kind_of(p.relative_to(files)) for p in files.rglob("*") if p.is_file()
    )
    return dict(sorted(found.items()))


def summary(counts: dict[str, int]) -> str:
    lines = [f"  {n:5} {kind}" for kind, n in counts.items()]
    return "\n".join([*lines, f"  {sum(counts.values()):5} files in all"])


def _asset_pictures(export: Path, asset: str) -> int:
    """How many pictures one of FF1 PR's field sprites has, by its group's key list."""
    path = export / asset / "keys" / "Export.json"
    keys = json.loads(path.read_text(encoding="utf-8-sig"))["keys"]
    return sum(1 for k in keys if k.lower() not in {ANIM_INFO, asset.lower()})


def _field_groups(export: Path, gba_dir: Path) -> list[int]:
    """The pictures of every field sprite the mod adds: the statues, the invisible one, the
    recoloured characters, Dawn of Souls' own and the spinning dancers."""
    with (export / MASTER_DIR / "mapobject.csv").open(
        encoding="utf-8-sig", newline=""
    ) as f:
        assets = {int(r["id"]): r["asset_name"] for r in csv.DictReader(f)}
    index = json.loads((gba_dir / soc_inputs.FIELD_INDEX).read_text(encoding="utf-8"))
    entries = {e["id"]: e for e in index}
    bases = [
        *soc_fieldsprites.RECOLOURED.values(),
        *soc_fieldsprites.MERMAIDS.values(),
    ]
    copied = [
        *soc_statues.FIEND_OBJECTS,
        *(soc_fieldsprites.PR_BASE[b] for b in bases),
    ]
    out = [_asset_pictures(export, assets[obj]) for obj in copied]
    out.append(CLEAR_PICTURES)
    spin_frames = {name for name, _ in soc_spins.FACING_FRAME.values()}
    out += [len(spin_frames)] * len(soc_spins.TURNS)
    for gba_id in soc_fieldsprites.DOS_ART:
        entry = entries[gba_id]
        if soc_fieldsprites.is_pose_sprite(entry):
            out += [1] * entry["frames"]
        else:
            _, names = soc_fieldsprites.dos_anim(entry["frames"])
            out.append(len(names))
    return out


def wanted(
    export: Path, gba_dir: Path, maps: int, worlds: int, base_groups: int
) -> dict[str, int]:
    """Kind -> how many files the inputs call for. ``maps``: how many floors, entrances, side
    maps and scenes to build; ``worlds``: how many of them are laid out as a world; ``base_groups``: the map groups they
    live in. The base game's world map, which gets the four doors, is one more, so are the four
    fiends' rooms, which get an arrival (``soc_fiends``), and so are the bestiary's
    copies of it, which get their pictures."""
    monsters = json.loads((gba_dir / "monsters.json").read_text(encoding="utf-8"))
    new = monsters[soc_monsters.FIRST_NEW :]
    copies = [
        m
        for m in monsters[: soc_monsters.FIRST_NEW]
        if m["id"] in soc_monsters.REUSED_BASE
    ]
    field = _field_groups(export, gba_dir)
    skies = len(set(soc_sky.SKY_FLOORS.values()))
    return {
        "maps: tilemap": maps + 1 + len(soc_see_map.MAPS),
        "maps: entity_default": maps + 1 + len(soc_fiends.ROOMS),
        "maps: collision": maps,
        "maps: attribute": worlds + 1,
        "maps: transportation": worlds + 1,
        "map scripts": maps,
        "map packages": base_groups,
        "monsters: pictures": MONSTER_PICTURES * len(new),
        "monsters: picture places": MONSTER_PICTURES * len(new),
        "monster thumbnails: pictures": len(new),
        "monster thumbnails: picture places": len(new),
        "monster AI scripts": len(new) + len(copies),
        "field sprites: animations": len(field),
        "field sprites: atlases": len(field),
        "field sprites: pictures": sum(field),
        "field sprites: picture places": sum(field),
        "battle backgrounds": len(soc_backgrounds.RECOLOURS),
        "skies: pictures": skies,
        "skies: picture places": skies,
        "waters: pictures": len(soc_world.SMALL_WORLDS),
        "waters: picture places": len(soc_world.SMALL_WORLDS),
        "cloud pictures": skies * soc_sky.PICTURES,
        "plugin files": len(PLUGIN_FILES),
        # the lines, and the speakers' names (soc_speakers.py)
        "text files": 2 * len(TEXT_LANGUAGES) * len(soc_inputs.text_groups(export)),
    }


def differences(have: dict[str, int], want: dict[str, int]) -> list[str]:
    return [
        f"{kind}: {have.get(kind, 0)} files, the inputs call for {n}"
        for kind, n in want.items()
        if have.get(kind, 0) != n
    ]


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _named_in_tables(files: Path) -> Iterator[tuple[str, str, bool]]:
    """(table, the script or group it names, whether that is a script)."""
    columns = {**dict.fromkeys(SCRIPT_TABLES, "script_name"), **GROUP_TABLES}
    for table, column in columns.items():
        path = files / MASTER_DIR / f"{table}.csv"
        if path.is_file():
            header, rows = read_rows(path)
            at = header.index(column)
            yield from ((table, r[at], table in SCRIPT_TABLES) for r in rows)


def _package_assets(package: dict[str, Any], here: str, whole: set[str]) -> list[str]:
    """The files the package names for the maps the mod adds (those with a script of their own)."""
    out = []
    for m in package["map"]:
        name = m["name"]
        if f"{here}/{name}/{SCRIPT}{name.lower()}.json" in whole:
            out += [v for v in m.values() if isinstance(v, str) and "/" in v]
            lists = (v for v in m.values() if isinstance(v, list))
            out += [e["asset"] for v in lists for e in v if isinstance(e, dict)]
    return out


def loose_ends(files: Path) -> list[str]:
    """What the mod names and does not hold."""
    paths = [p.relative_to(files) for p in files.rglob("*") if p.is_file()]
    assets = {p.with_suffix("").as_posix() for p in paths}
    whole = {p.as_posix() for p in paths}
    scripts = {p.stem for p in paths if p.suffix == ".json"}
    groups = {p.parts[0] for p in paths}
    out = []
    for path in paths:
        rel, group = path.as_posix(), path.parts[0]
        if path.name == KEYS_FILE and path.parent.name == KEYS_FOLDER:
            values = _json(files / path)["values"]
            lost = [v for v in values if f"{group}/{v}" not in assets]
        elif path.stem == PACKAGE:
            here = path.parent.as_posix()
            named = _package_assets(_json(files / path), here, whole)
            lost = [a for a in named if f"{here}/{a}.json" not in whole]
        elif path.name == "tilemap.json":
            images = [s.get("image", "") for s in _json(files / path)["tilesets"]]
            place = path.parent.parent
            lost = [
                i
                for i in images
                if OWN_ATLAS in i and (place / Path(i).name).as_posix() not in whole
            ]
        elif path.name == f"{ANIM_INFO}.json":
            shown = {
                f["sprite_name"]
                for a in _json(files / path)["animation"]
                for f in a["frames"]
            }
            lost = sorted(
                n for n in shown if (path.parent / f"{n}.png").as_posix() not in whole
            )
        elif path.suffix == ".png" and group.startswith(
            (MONSTER, THUMBNAIL, soc_inputs.FIELD_SPRITES)
        ):
            place = path.with_suffix(".spritedata")
            lost = [] if place.as_posix() in whole else [place.name]
        else:
            continue
        out += [f"{rel} names {name}, which was not written" for name in lost]
    for table, name, is_script in _named_in_tables(files):
        if name not in (scripts if is_script else groups):
            out.append(f"{table}.csv names {name}, which was not written")
    return out


# a map object's property -> the table whose row it names
OBJECT_ROWS = {
    "script_id": "script",
    "asset_id": "mapobject",
    "product_group_id": "product_group",
}


def _rows_named(files: Path, export: Path, table: str) -> set[int]:
    """The ids of a table's rows, the game's and the mod's."""
    ids: set[int] = set()
    for folder in (export, files):
        path = folder / MASTER_DIR / f"{table}.csv"
        if path.is_file():
            with path.open(encoding="utf-8-sig", newline="") as f:
                ids |= {int(r["id"]) for r in csv.DictReader(f)}
    return ids


def _text_keys(files: Path, export: Path) -> set[str]:
    """The keys of the game's and the mod's lines (the English ones: every language has the same)."""
    return {
        line.split("\t", 1)[0]
        for folder in (export, files)
        for group, _ in soc_inputs.TEXT_GROUPS
        for path in (folder / group).rglob("*_en.txt")
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if "\t" in line
    }


def loose_objects(files: Path, export: Path) -> list[str]:
    """What the mod's map objects name that neither the mod nor the game has, and those that are to run a
    script and have none: talking to one says nothing, and the party cannot move again (the entrance
    statues, 2026-12-28): the game takes control before it looks for the script, and only a script's end
    gives it back."""
    rows = {t: _rows_named(files, export, t) for t in OBJECT_ROWS.values()}
    keys = _text_keys(files, export)
    out = []
    for path in sorted(files.glob(f"{MAP}*/**/*.json")):
        data = _json(path)
        layers = data.get("layers", []) if path.name != "tilemap.json" else []
        for o in (o for layer in layers for o in layer.get("objects", [])):
            has = {p["name"]: p["value"] for p in o.get("properties", [])}
            faults = [
                f"names {prop} {has[prop]}, which is no row of {table}.csv"
                for prop, table in OBJECT_ROWS.items()
                if has.get(prop) and has[prop] not in rows[table]
            ]
            if has.get("action_id") == soc_events.RUN_SCRIPT and not has["script_id"]:
                faults.append("is to run a script and has none")
            lines = [has.get(k) for k in ("message_key", "close_message_key")]
            if has.get("action_id") == soc_events.TALK and not lines[0]:
                faults.append("is to say a line and has none")
            faults += [
                f"says {k}, which is in no text file"
                for k in lines
                if k and k not in keys
            ]
            where = f"{path.relative_to(files).as_posix()}: {o['name']} ({o['id']})"
            out += [f"{where} {fault}" for fault in faults]
    return out


def check(files: Path, want: dict[str, int]) -> list[str]:
    """The build's check: the counts the inputs call for, and nothing named that is not there."""
    return [*differences(count(files), want), *loose_ends(files)]
