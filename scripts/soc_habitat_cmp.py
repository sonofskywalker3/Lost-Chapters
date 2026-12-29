"""Compare the bestiary's locations with where a built Soul of Chaos mod's battles are, by its own files.

A bestiary entry's locations are stored (``habitat_point``), not worked out from the battles, so they can
fall behind them. This reads what the built mod can fight in each dungeon: the parties of its maps' sets
(``map``, ``monster_set``), of the tables its plugin draws from by depth and cell (``visits.json``) and of
its scripts' ``Encount`` commands. Every monster in them, a copy of a base monster counted as the base one,
must have the dungeon among its entry's locations, and no entry may name a dungeon it is not met in. A
floor where no step can start a battle is no place to meet one, whatever table it names; one that has a
monster set in ``map`` all the same is a difference, since the two files contradict each other. The
build runs this on every finished mod (``problems``).

usage: soc_habitat_cmp.py --export <game export> --built <mod folder> [--list]
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from soc_modwriter import MASTER_DIR, mod_files

log = logging.getLogger("soc_habitat_cmp")

SLOTS = range(1, 10)  # monster1-9 of a party
SETS = range(1, 17)  # monster_set1-16 of a set
NONE = "0"
NO_BATTLE = "."  # a cell of visits.json's "cells" where no step starts a battle
VISITS_FILE, COPIES_FILE = "visits.json", "monster_copies.json"
Row = dict[str, str]
Places = dict[int, set[int]]  # monster id -> area ids


def table(name: str, *folders: Path) -> dict[str, Row]:
    """A master table's rows by id, a later folder's over an earlier one's."""
    out: dict[str, Row] = {}
    for folder in folders:
        path = folder / MASTER_DIR / f"{name}.csv"
        if path.is_file():
            with path.open(encoding="utf-8-sig", newline="") as f:
                out.update({r["id"]: r for r in csv.DictReader(f)})
    return out


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _tables_of(pool: Iterable[Any], cells: dict[str, Any]) -> Iterator[str]:
    """The depth tables a dungeon's floors draw from: each floor's own, and those its cells name."""
    for floor in pool:
        yield floor.get("table") or ""
        for kind in cells.get(str(floor["map"]), {}).get("kinds", []):
            yield kind.get("table") or ""


def rolls(floor: dict[str, Any], visits: dict[str, Any]) -> bool:
    """A step on the floor can start a battle (the plugin's Battles.cs): it has a step rate above 0 and a
    cell that rolls. A quiet floor names a table all the same."""
    here = str(floor["map"])
    lit = set(visits["cells"].get(here, {}).get("cells", "")) - {NO_BATTLE}
    return any(visits["step_rates"].get(here, ())) and bool(lit)


def depth_parties(visits: dict[str, Any], dungeon: dict[str, Any]) -> set[int]:
    """The parties the plugin can draw in a dungeon, as deep as it goes."""
    floors = {*range(1, dungeon["floors"] + 1)} - {*map(int, dungeon["boss_floors"])}
    tiers = max(floors) // visits["floors_per_tier"] + 1  # VisitLogic.Tier
    floors_drawn = [*dungeon["pool"], *dungeon["alternate_entries"]]
    pool = [floor for floor in floors_drawn if rolls(floor, visits)]
    return {
        party
        for name in _tables_of(pool, visits["cells"])
        for tier in visits["encounters"].get(name, [])[:tiers]
        for party, _ in tier
    }


def script_parties(files: Path, visits: dict[str, Any]) -> dict[str, set[int]]:
    """Map asset name -> the parties its scripts start a battle with."""
    out: dict[str, set[int]] = {}
    for path in files.glob("map_*/**/sc_*.json"):
        for m in _json(path)["Mnemonics"]:
            if m["mnemonic"] == "Encount":
                got = out.setdefault(path.parent.name, set())
                got.add(m["operands"]["iValues"][0])
                draw = m["operands"]["sValues"][1]
                got |= {party for party, _ in visits["draws"].get(draw, [])}
    return out


def met(files: Path, export: Path) -> Places:
    """Monster -> the areas of the dungeons the built mod's battles have it in."""
    visits, copies = _json(files / VISITS_FILE), _json(files / COPIES_FILE)["copies"]
    maps, sets = table("map", files), table("monster_set", export, files)
    parties = table("monster_party", export, files)
    by_script = script_parties(files, visits)
    out: Places = {}
    for d in visits["dungeons"]:
        area = int(maps[str(d["entrance"])]["area_id"])
        found = depth_parties(visits, d)
        for m in d["maps"].values():
            found |= by_script.get(m["asset"], set())
            row = sets.get(maps[str(m["map"])]["monster_set_id"], {})
            found |= {int(row[f"monster_set{n}"]) for n in SETS} if row else set()
        for party in found - {0}:
            row = parties[str(party)]
            for monster in {row[f"monster{n}"] for n in SLOTS} - {NONE}:
                who = int(copies.get(monster, monster))
                out.setdefault(who, set()).add(area)
    return out


def listed(files: Path, export: Path) -> Places:
    """Monster -> the areas its bestiary entry's locations are in, as the game reads them: the entry's
    group, then ``point_max`` points on from ``base_id``."""
    groups = table("habitat_point_group", export, files)
    points = table("habitat_point", export, files)
    out: Places = {}
    for entry in table("picture_book", export, files).values():
        group = groups[entry["habitat_point_group_id"]]
        first = int(group["base_id"])
        ids = range(first, first + int(group["point_max"]))
        out[int(entry["monster_id"])] = {int(points[str(n)]["area_id"]) for n in ids}
    return out


def compare(fought: Places, shown: Places, areas: set[int]) -> list[str]:
    """What differs, for the mod's ``areas``."""
    out = [
        f"monster {m} has no bestiary entry" for m in sorted(set(fought) - set(shown))
    ]
    for monster, places in sorted(shown.items()):
        here = fought.get(monster, set())
        out += [
            f"monster {monster}: met in area {a}, not in its entry"
            for a in sorted(here - places)
        ]
        out += [
            f"monster {monster}: its entry names area {a}, where no battle has it"
            for a in sorted(places & areas - here)
        ]
    return out


def quiet_with_set(files: Path) -> list[str]:
    """The dungeons' maps that ``visits.json`` has no battles on, but ``map`` a monster set."""
    visits, maps = _json(files / VISITS_FILE), table("map", files)
    floors = {m["map"] for d in visits["dungeons"] for m in d["maps"].values()}
    return [
        f"map {floor}: no step on it starts a battle in {VISITS_FILE}, but map.csv gives it monster set {has}"
        for floor in sorted(floors)
        if (has := maps[str(floor)]["monster_set_id"]) != NONE
        and not rolls({"map": floor}, visits)
    ]


def mod_areas(files: Path) -> set[int]:
    return {int(i) for i in table("area", files)}


def problems(files: Path, export: Path) -> list[str]:
    """The build's check of the finished folder."""
    places = compare(met(files, export), listed(files, export), mod_areas(files))
    return places + quiet_with_set(files)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--export", type=Path, required=True)
    ap.add_argument("--built", type=mod_files, required=True)
    ap.add_argument("--list", action="store_true", help="print each monster's dungeons")
    args = ap.parse_args(argv)
    fought = met(args.built, args.export)
    if args.list:
        for monster, places in sorted(fought.items()):
            log.info("monster %d: areas %s", monster, sorted(places))
    found = problems(args.built, args.export)
    for line in found:
        log.info("%s", line)
    log.info("%d monsters met, %d differences", len(fought), len(found))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
