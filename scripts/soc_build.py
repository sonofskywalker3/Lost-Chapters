"""Build the Soul of Chaos mod for FF1 Pixel Remaster (Magicite) from the player's own files.

Nothing from either game is in this repository: the builder reads the player's export of FF1 PR
(written from the installed game by ``scripts/pr_export.py``, or by Magicite in the running game) and,
for restored floors, the game's own bundles and their Dawn of Souls ROM through ``scripts/legacy``,
and writes a Magicite mod folder on their machine.

The build is complete or it stops: a missing input is an error that names it and how to get it
(``soc_inputs``), and the finished folder is checked against what the inputs call for (``soc_counts``)
and, with ``--rom``, against what the ROM's events, doors, shops and numbers are (``with_the_rom``)
before it replaces the last build.

A new map lives in an existing map group, so it draws with that group's tile atlas: its tilemap,
collision and entity layers, its map script, an entry in the group's ``package.json``, asset keys,
and rows in ``map`` and ``map_script``.

    uv run python scripts/soc_build.py --export <export> --out <mod dir> clone
    uv run python scripts/soc_build.py --export <export> --gba games/ff1-gba --game "<game folder>" --out <mod dir> soc
"""

from __future__ import annotations

import argparse
import copy
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import soc_ids
import soc_inputs
from soc_modwriter import (  # noqa: F401 (re-exported: the builders import these from here)
    FILES_FOLDER,
    KEYS_FILE,
    KEYS_FOLDER,
    MASTER_ASSETS,
    MASTER_DIR,
    NEWLINE,
    TAB,
    TEXT_LANGUAGES,
    ModWriter,
    csv_text,
    mod_files,
    read_rows,
)

log = logging.getLogger("soc_build")

MAP_RES = "Assets/GameAssets/Serial/Res/Map"

# entity_default object types (FF1 PR 1.2.1.0, read from the export's maps)
OBJ_POINT_IN = 0
OBJ_GOTO_MAP = 3
OBJ_NPC = 6
OBJ_TREASURE = 7
# a chest's lid animation region carries object_id 100 and up (the chest's link_object_id)
CHEST_ANIM_FIRST_ID = 100


@dataclass(frozen=True)
class NewMap:
    """A map added to an existing group."""

    group: str  # asset group, e.g. "map_30031"
    base: (
        str  # the vanilla map whose rows and layers it starts from, e.g. "Map_30031_1"
    )
    name: str  # e.g. "Map_30031_6"
    map_id: int
    script_id: int
    row: dict[str, str] = field(
        default_factory=dict
    )  # map.csv columns to change from the base's

    @property
    def group_dir(self) -> str:
        return self.group[0].upper() + self.group[1:]  # "Map_30031"

    @property
    def script_name(self) -> str:
        return "sc_" + self.name.lower()  # "sc_map_30031_6"


def map_script() -> dict[str, Any]:
    """The smallest map script the game's own maps use: enter, roof control, exit."""
    return {
        "EntryPoint": 0,
        "Count": 1,
        "Mnemonics": [
            {"label": "0000", "mnemonic": "Nop", "type": 1},
            {
                "label": "0001",
                "mnemonic": "SysCall",
                "type": 1,
                "operands": {"sValues": ["MapEntryRoofControl"]},
            },
            {"label": "0002", "mnemonic": "Exit", "type": 1},
        ],
    }


def keep_entity(obj: dict[str, Any]) -> bool:
    """Objects of a cloned map that are kept: not its chests, their lids or its NPCs."""
    props = {p["name"]: p["value"] for p in obj.get("properties", [])}
    kind = props.get("object_type")
    if kind in (OBJ_TREASURE, OBJ_NPC):
        return False
    is_lid = (
        obj.get("name") == "TileAnimRegion"
        and props.get("object_id", 0) >= CHEST_ANIM_FIRST_ID
    )
    return not is_lid


def clone_entities(entity: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(entity)
    for layer in out.get("layers", []):
        if "objects" in layer:
            layer["objects"] = [o for o in layer["objects"] if keep_entity(o)]
    return out


# map layers named in the package entry under their own key: FF1 PR's damage floors, a world's
# attribute and vehicle (transportation) layers
PACKAGE_LAYER_KEYS = ("damage", "attribute", "transportation")


def package_entry(
    spec: NewMap, scripts: list[str], entities: list[str] | None = None
) -> dict[str, Any]:
    return {
        "name": spec.name,
        "tilemap": f"{spec.name}/tilemap",
        "collision": f"{spec.name}/collision",
        "entity_default": f"{spec.name}/entity_default",
        "entity": [{"name": e, "asset": f"{spec.name}/{e}"} for e in entities or []],
        "script": [{"name": s, "asset": f"{spec.name}/{s}"} for s in scripts],
        "route_instruction": [],
    }


def add_to_package(package: dict[str, Any], entry: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(package)
    out["map"] = [m for m in out["map"] if m["name"] != entry["name"]] + [entry]
    return out


def map_row(header: list[str], rows: list[list[str]], spec: NewMap) -> list[str]:
    """The new map's ``map`` row: the base map's, with its own id, name and script."""
    col = {name: i for i, name in enumerate(header)}
    used = {r[col["id"]] for r in rows}
    if str(spec.map_id) in used:
        raise ValueError(f"map id {spec.map_id} is already the game's")
    base = next((r for r in rows if r[col["map_name"]] == spec.base), None)
    if base is None:
        raise ValueError(f"no map row for {spec.base}")
    row = list(base)
    row[col["id"]] = str(spec.map_id)
    row[col["map_name"]] = spec.name
    row[col["script_id"]] = str(spec.script_id)
    for name, value in spec.row.items():
        row[col[name]] = value
    return row


def add_map(
    export: Path,
    mod: ModWriter,
    spec: NewMap,
    layers: dict[str, Any] | None = None,
    script: dict[str, Any] | None = None,
    entity_sets: dict[str, Any] | None = None,
    scripts: dict[str, Any] | None = None,
) -> None:
    """Adds ``spec`` to its group. ``layers`` gives tilemap/collision/entity_default; by default
    they are the base map's (entities without chests and NPCs). ``script`` is the map's own
    script (by default ``map_script()``), ``entity_sets`` the entity layers its scripts switch
    on (``SetEntities``) and ``scripts`` its event scripts, by name."""
    group_res = f"{MAP_RES}/{spec.group_dir}"
    base_dir = export / spec.group / group_res / spec.base
    if layers is None:
        layers = {
            "tilemap": json.loads(
                (base_dir / "tilemap.json").read_text(encoding="utf-8")
            ),
            "collision": json.loads(
                (base_dir / "collision.json").read_text(encoding="utf-8")
            ),
            "entity_default": clone_entities(
                json.loads(
                    (base_dir / "entity_default.json").read_text(encoding="utf-8")
                )
            ),
        }
    for name, data in layers.items():
        mod.put_json(
            spec.group, f"{group_res}/{spec.name}/{name}", data, f"{spec.name}/{name}"
        )
    all_scripts = {spec.script_name: script or map_script(), **(scripts or {})}
    for name, data in {**all_scripts, **(entity_sets or {})}.items():
        mod.put_json(
            spec.group,
            f"{group_res}/{spec.name}/{name}",
            data,
            f"{spec.name}/{name}",
        )
    package = mod.package(export, spec.group, group_res)
    entry = package_entry(spec, sorted(all_scripts), sorted(entity_sets or {}))
    # a damage floor layer, and a world's attribute and vehicle layers, are named in the package
    # as FF1 PR's own maps name theirs
    for key in PACKAGE_LAYER_KEYS:
        if key in layers:
            entry[key] = f"{spec.name}/{key}"
    package["map"] = add_to_package(package, entry)["map"]
    header, rows = read_rows(export / MASTER_DIR / "map.csv")
    mod.add_table_rows(export, "map", [map_row(header, rows, spec)])
    mod.add_table_rows(export, "map_script", [[str(spec.script_id), spec.script_name]])
    log.info("added %s (map id %d) to %s", spec.name, spec.map_id, spec.group)


def add_rows(mod: ModWriter, export: Path, table: str, rows: list[list[str]]) -> None:
    """New rows for a master table; their ids must be free."""
    mod.add_table_rows(export, table, rows)


def add_text(mod: ModWriter, export: Path, lines: dict[str, str]) -> None:
    """English text lines, in each text group the game has (message_xbox on the Xbox app copy,
    message on Steam)."""
    for group, folder in soc_inputs.text_groups(export):
        mod.text.setdefault((group, folder), {}).update(lines)


CLONE_TEST = NewMap(
    group="map_30031", base="Map_30031_1", name="Map_30031_6", map_id=900, script_id=900
)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--export",
        type=Path,
        required=True,
        help="the player's export of FF1 PR: every group, from scripts/pr_export.py or Magicite",
    )
    p.add_argument(
        "--out",
        type=Path,
        required=True,
        help=f"the mod folder to write, to be installed; its files are in its {FILES_FOLDER} folder, which the checks take",
    )
    p.add_argument(
        "--gba",
        type=Path,
        help="the folder scripts/legacy/ff1 extract --all wrote",
    )
    p.add_argument(
        "--rom",
        type=Path,
        help="the ROM --gba was made from: what the finished mod does is compared with it (soc_checks.py compares more)",
    )
    p.add_argument(
        "--game",
        type=Path,
        help="the game's folder (the one with FINAL FANTASY_Data), read only: its bundles give the art the build recolours (soc needs it)",
    )
    p.add_argument(
        "--ff4",
        type=Path,
        help="optional: FF4 PR's folder (the bosses become its blue flame; "
        "0xC1 is drawn partly in its Kaipo)",
    )
    p.add_argument("what", choices=["clone", "soc"])
    a = p.parse_args(argv)
    if a.what == "soc" and (a.gba is None or a.game is None):
        p.error("soc needs --gba and --game")
    inputs = soc_inputs.Inputs(a.export, a.gba, a.game, a.ff4)
    mod = ModWriter(a.out, inside=FILES_FOLDER)
    if a.what == "soc":
        mod.outside = soc_ids.outside
    if a.what == "soc" and a.rom is None:
        log.warning("no --rom: what the mod does is not compared with the ROM")
    elif a.what == "soc":
        mod.checks.append(with_the_rom(a.rom, a.gba, a.export))
    try:
        if a.what == "clone":
            add_map(a.export, mod, CLONE_TEST)
        else:
            build_soc(inputs, mod)
        mod.finish()
    except FileNotFoundError as error:
        mod.abort()
        if not inputs.lacks(error):
            raise
        log.error("nothing was built\n%s", soc_inputs.explain(inputs, error))
        return 1
    except Exception:
        mod.abort()
        raise
    if a.what == "soc":
        import soc_counts

        counts = soc_counts.count(mod_files(a.out))
        log.info("written to %s:\n%s", a.out, soc_counts.summary(counts))
    return 0


def with_the_rom(rom: Path, gba: Path, export: Path) -> Callable[[Path], list[str]]:
    """The check of a finished build: does each script, door, shop and number of it do what the ROM's does?"""
    import soc_checks
    import soc_deeds_cmp
    import soc_numbers_cmp
    import soc_ways_cmp

    if not soc_checks.extract_is_of(rom, gba):
        raise ValueError(f"{gba} is not the extract of {rom.name}")

    def problems(out: Path) -> list[str]:
        faults = [
            *soc_deeds_cmp.compare(out, gba, rom)[0],
            *soc_ways_cmp.compare(out, gba, rom, export)[0],
            *soc_numbers_cmp.compare(out, gba, rom, export)[0],
        ]
        return [f"{where} {what}" for where, what in faults]

    return problems


def build_soc(inputs: soc_inputs.Inputs, mod: ModWriter) -> None:
    """The whole mod, once every file it reads is found to be there."""
    import soc_dungeon
    import soc_languages_setup
    import soc_tilesets

    assert inputs.gba is not None and inputs.game is not None
    learned_from = [
        gba_map for src in soc_tilesets.SOURCES.values() for gba_map, *_ in src.pairs
    ]
    soc_inputs.check(inputs, learned_from)
    soc_languages_setup.apply(mod, inputs.gba, inputs.export)
    soc_dungeon.build(inputs.export, inputs.gba, mod, game=inputs.game, ff4=inputs.ff4)


if __name__ == "__main__":
    raise SystemExit(main())
