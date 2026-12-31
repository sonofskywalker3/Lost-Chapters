"""Compares two builds of Soul of Chaos whose new rows have other ids (soc_ids.py).

    uv run python scripts/soc_id_cmp.py <build before> <build after>

A build writes its rows in one order, so the rows of a table pair up and give the table's map from old id to
new. Every other place that names such a row is in ``PLACES`` with the table it names, and must hold exactly
the new id of what it held; whatever is not in the list must be equal. The run lists how many references of
each kind it followed, and the columns that hold a moved number but are in no list, to be read by a person
(a number can be two tables' id).
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from soc_modwriter import MASTER_ASSETS, mod_files

log = logging.getLogger("soc_id_cmp")

TABLES = Path("master") / MASTER_ASSETS
CONTENT_KIND = {"1": "item", "2": "weapon", "3": "armor", "4": "ability"}  # its type_id
BY_BACKGROUND = (
    "table@background"  # visits.json's encounter tables: "<table>@<background>"
)
# numbers that several rows share, which no table numbers its rows by (a shop's group has a row, an inn's not)
SHARED = ("attribute_group", "condition_group", "species_group", "product")
# where a build names a row -> the table of the row. A place is a table's column, a script command's operand,
# an entity's property, or the path in one of the plugin's files (# a number in it, {} the names of an object)
PLACES: tuple[tuple[str, str], ...] = (
    (r"(ability|\w+)\.csv id", "own"),
    (r"ability\.csv sort_id", "ability"),
    (r"(attribute_group|condition_group|species_group)\.csv group_id", "own group"),
    (r"(product)\.csv group_id", "own group"),
    (r"(name_sort|product)\.csv content_id", "content"),
    (r"content\.csv type_value (\w+)", "named"),
    (r"monster\.csv (drop|steal)_content_id\d", "content"),
    (r"monster\.csv script_id", "monster_ai_script"),
    (r"map\.csv monster_set_id", "monster_set"),
    (r"monster\.csv monster_asset_id", "monster_asset"),
    (r"(monster|armor)\.csv resistance_attribute", "attribute_group group"),
    (r"(monster|armor)\.csv resistance_condition", "condition_group group"),
    (
        r"(weapon|armor|ability|item)\.csv (wear|additional)?_?condition_group_id",
        "condition_group group",
    ),
    (r"condition_group\.csv condition_id", "condition"),
    (r"(weapon|armor)\.csv equip_job_group_id", "job_group"),
    (r"weapon\.csv effective_species", "species_group group"),
    (r"weapon\.csv battle_equipment_asset_id", "battle_equipment_asset"),
    (r"\w+\.csv battle_effect_asset_id", "battle_effect_asset"),
    (r"monster_party\.csv battle_background_asset_id", "battle_background_asset"),
    (r"picture_book\.csv battle_backgroud_id", "battle_background_asset"),
    (r"monster_party\.csv monster\d", "monster"),
    (r"monster_set\.csv monster_set\d+", "monster_party"),
    (r"picture_book\.csv monster_id", "monster"),
    (r"picture_book\.csv habitat_point_group_id", "habitat_point_group"),
    (r"picture_book_group\.csv picture_book_id", "picture_book"),
    (r"habitat_point_group\.csv (group_id|id)", "habitat_point_group"),
    (r"habitat_point_group\.csv base_id", "habitat_point"),
    (r"habitat_point\.csv group_id", "habitat_point_group"),
    (r"entity script_id", "script"),
    (r"entity asset_id", "mapobject"),
    (r"entity content_id", "content"),
    (r"entity product_group_id", "product_group"),
    (r"command (GetItem|UseItem) 0", "content"),
    (r"command Encount 0", "monster_party"),
    (r"command (SetGilTag|RemoveGil) 0", "product group"),
    (r"command Act [1-9]", "ability"),
    (r"abilities\.json fixed_damage\{\}", "ability"),
    (r"backgrounds\.json \{\}", "battle_background_asset"),
    (r"hits\.json \{\}", "battle_effect_asset"),
    (r"monster_copies\.json copies\{\}", "monster"),
    (r"items\.json raisers\{\}", "content"),
    (r"items\.json casts\{\}", "content"),
    (r"items\.json casts\.#", "ability"),
    (r"items\.json gear\{\}", "attack of content"),
    (r"items\.json gear\.(?!attack_)\w+\.#", "content"),
    (r"items\.json held\.#", "content"),
    (r"visits\.json map_places\.#", "gps_point"),
    (r"visits\.json depth_shops\{\}", "product_group"),
    (r"visits\.json depth_shops\.#\.groups\.#", "product_group"),
    (r"visits\.json draws\.\w+\.#\.0", "monster_party"),
    (r"visits\.json encounters\{\}", BY_BACKGROUND),
    (r"visits\.json encounters\.\S+\.0", "monster_party"),
    (r"visits\.json dungeons\.#\.contents\.#\.#\.0", "content"),
    (r"visits\.json (dungeons|cells)\.\S+\.table", BY_BACKGROUND),
)
NUMBERED = re.compile(r"(?<=^attack_)\d+$|(?<=@)\d+$")
ATTACK = "attack_"  # items.json gear's "attack_<content id>"
# files whose keys are read by position: a tuple's first value is an id, its second a weight
SCRIPT_FILE, ENTITY_FILE = re.compile(r"(^|/)sc_[^/]*$"), re.compile(r"(^|/)e(v|ntity)_[^/]*$")  # fmt: skip


@dataclass
class Result:
    followed: Counter[str] = field(default_factory=Counter)  # place -> ids changed
    problems: list[str] = field(default_factory=list)
    look_at: Counter[str] = field(default_factory=Counter)  # place -> moved numbers
    maps: dict[str, dict[str, str]] = field(default_factory=dict)


def table_of(place: str) -> str | None:
    """The table the place names a row of, in the form ``Result.maps`` keeps it under."""
    for pattern, table in PLACES:
        m = re.fullmatch(pattern, place)
        if m is None:
            continue
        if table == "own":
            return m[1]
        if table == "own group":
            return f"{m[1]} group"
        if table == "named":
            return CONTENT_KIND.get(m[1])
        return table
    return None


def read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def id_maps(before: Path, after: Path) -> dict[str, dict[str, str]]:
    """Table -> old id -> new id, from the rows in their order; '<table> group' for shared numbers."""
    maps: dict[str, dict[str, str]] = {}
    for path in sorted((before / TABLES).glob("*.csv")):
        pairs = list(zip(read(path), read(after / TABLES / path.name), strict=True))
        maps[path.stem] = {a["id"]: b["id"] for a, b in pairs if a["id"] != b["id"]}
        if path.stem in SHARED:
            groups = {(a["group_id"], b["group_id"]) for a, b in pairs}
            maps[f"{path.stem} group"] = dict(groups)
            if len(dict(groups)) != len(groups):
                raise ValueError(f"{path.name}: one group became two")
    for table, m in maps.items():
        if len(set(m.values())) != len(m):
            raise ValueError(f"{table}: two rows became one")
    return maps


def renamed(value: Any, table: str, maps: dict[str, dict[str, str]]) -> Any:
    """What the place must hold in the new build."""
    if value is None:
        return None
    text = str(value)
    if table == BY_BACKGROUND:
        name, at, background = text.partition("@")
        moved = maps["battle_background_asset"].get(background, background)
        return name + at + moved
    if table == "attack of content":
        if not text.startswith(ATTACK):
            return value
        old = text.removeprefix(ATTACK)
        return ATTACK + maps["content"].get(old, old)
    new = maps.get(table, {}).get(text, text)
    return type(value)(new) if isinstance(value, int) else new


def json_places(name: str, node: Any) -> Iterator[tuple[str, Any]]:
    """(place, value) of every value and of every object's names, in the file's order."""
    if SCRIPT_FILE.search(name):
        yield from _commands(node)
    elif ENTITY_FILE.search(name):
        yield from _properties(node)
    else:
        yield from _paths(node, "", f"{name} " if "/" not in name else "file ")


def _paths(node: Any, path: str, head: str) -> Iterator[tuple[str, Any]]:
    if isinstance(node, dict):
        for key in node:
            yield head + path + "{}", key
        for key, value in node.items():
            step = "#" if key.isdigit() else NUMBERED.sub("#", key)
            yield from _paths(value, f"{path}.{step}" if path else step, head)
    elif isinstance(node, list):
        # a pair or a longer row of plain values is read by position, any other list is just a list
        row = len(node) > 1 and path.endswith("#") and not isinstance(node[0], list)
        for i, value in enumerate(node):
            yield from _paths(value, f"{path}.{i if row else '#'}", head)
    else:
        yield head + path, node


def _commands(node: Any) -> Iterator[tuple[str, Any]]:
    for part in node["Mnemonics"]:
        numbers = part.get("operands", {}).get("iValues", [])
        for i, value in enumerate(numbers):
            yield f"command {part['mnemonic']} {i}", value
        rest = {
            **part,
            "operands": {**part.get("operands", {}), "iValues": len(numbers)},
        }
        yield "command", json.dumps(rest)
    yield "command", json.dumps({**node, "Mnemonics": len(node["Mnemonics"])})


def _properties(node: Any) -> Iterator[tuple[str, Any]]:
    if isinstance(node, dict):
        if {"name", "value"} <= node.keys():
            yield f"entity {node['name']}", node["value"]
            node = {**node, "value": None}
        for key, value in node.items():
            yield "entity", key
            yield from _properties(value)
    elif isinstance(node, list):
        yield "entity", len(node)
        for value in node:
            yield from _properties(value)
    else:
        yield "entity", node


def csv_places(path: Path) -> Iterator[tuple[str, Any]]:
    for row in read(path):
        for column, value in row.items():
            kind = f" {row['type_id']}" if column == "type_value" else ""
            yield f"{path.name} {column}{kind}", value


def places(root: Path, name: str) -> Iterator[tuple[str, Any]]:
    path = root / name
    if path.suffix == ".csv":
        yield from csv_places(path)
    elif path.suffix == ".json":
        yield from json_places(
            name.removesuffix(".json") if "/" in name else name,
            json.loads(path.read_text(encoding="utf-8")),
        )
    else:
        yield "bytes", path.read_bytes()


def compare(before: Path, after: Path, new_files: frozenset[str] = frozenset()) -> Result:  # fmt: skip
    """``new_files``: the plugin's files only the new build has."""
    out = Result(maps=id_maps(before, after))
    old, new = (
        {f.relative_to(r).as_posix() for f in r.rglob("*") if f.is_file()}
        for r in (before, after)
    )
    odd = (old ^ new) - new_files
    out.problems += [f"{n}: in one build only" for n in sorted(odd)]
    moved_numbers = {i for m in out.maps.values() for i, j in m.items() if i != j}
    for name in sorted(old & new):
        same = (before / name).read_bytes() == (after / name).read_bytes()
        # an unchanged list can still hold a number that should have moved
        if name == "files.json" or (same and not name.endswith((".csv", ".json"))):
            continue
        pairs = list(zip(places(before, name), places(after, name), strict=False))
        if len(pairs) != len(list(places(before, name))) or len(pairs) != len(list(places(after, name))):  # fmt: skip
            out.problems.append(f"{name}: not the same shape")
            continue
        for (place, was), (place_now, now) in pairs:
            table = table_of(place)
            wanted = was if table is None else renamed(was, table, out.maps)
            if place != place_now or now != wanted:
                if len(str(was)) < 200:
                    out.problems.append(f"{name}: {place}: {was} became {now}")
                else:
                    out.problems.append(f"{name}: {place} changed")
            elif was != now:
                out.followed[f"{place} -> {table}"] += 1
            elif table is None and str(was) in moved_numbers and "_id" in place:
                out.look_at[place] += 1
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("before", type=mod_files)
    p.add_argument("after", type=mod_files)
    p.add_argument("--new-file", action="append", default=[])
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    result = compare(a.before, a.after, frozenset(a.new_file))
    for place, count in sorted(result.followed.items()):
        log.info("%6d  %s", count, place)
    for place, count in sorted(result.look_at.items()):
        log.info("not followed: %s holds a moved number %d times", place, count)
    for problem in result.problems[:50]:
        log.error("%s", problem)
    log.info("%d differences that are not ids", len(result.problems))
    return 1 if result.problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
