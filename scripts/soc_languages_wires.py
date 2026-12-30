"""Which thing of a built Soul of Chaos mod has to have which text key, for the comparison of its text
(``soc_languages_check``).

Every line can read as the ROM's does and still be shown for another thing: two rows with each other's keys, the
Yes key saying Left. What a thing's key has to be follows here from its number and the ROM's
tables; the build's own lists are not used."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import soc_languages_keys as keys
from soc_languages_events import Original

ADDED = 20000  # an added thing's number less this: its kind's part, and its number in the ROM
# the first number of each kind of added content row, and its key
KEY_ITEMS, WEAPONS, ARMOR, ABILITIES, END = 300, 100, 200, 400, 600
SMALL_ITEMS = 0
GEAR = {WEAPONS: ("weapons.json", "WEAPON"), ARMOR: ("armor.json", "ARMOR")}
MEGALIXIR = "MSG_ITEM_NAME_SOC_01"
AREA_TABLE, MONSTER_TABLE = "area.csv", "monster.csv"
AREAS = (900, 910)  # an added dungeon's place name, inside and in the world's style
DUNGEON_KEY = "MSG_MAP_NAME_SOC_0{}"
BOSS_SCRIPT = re.compile(r"^sc_soc_boss_(\d\d)(?:_\d+)?$")
VISITS, IDS = "visits.json", "ids.json"
# what a build always has: one of them gone is a fault, not nothing to compare
NEEDED = (keys.CONTENT_TABLE, MONSTER_TABLE, AREA_TABLE, keys.MAP_TABLE, VISITS, IDS)
FIRST_OWN_MONSTER = 128  # below it: a copy of one of FF1 PR's, by its name
# visits.json: the place of each key the plugin asks for by what it is for
ROLES = {
    ("right_left", "words", "MSG_SYSTEM_003"): "MSG_SOC_CHOICE_0",
    ("right_left", "words", "MSG_SYSTEM_004"): "MSG_SOC_CHOICE_1",
    ("beavers", "ask_key"): "MSG_SOC_BEAVER_ASK",
    ("beavers", "again_key"): "MSG_SOC_BEAVER_AGAIN",
    ("beavers", "templates", "ask"): "MSG_SOC_BEAVER_T_ASK",
    ("beavers", "templates", "again"): "MSG_SOC_BEAVER_T_AGAIN",
    ("trial", "ask_key"): "MSG_SOC_TRIAL_ASK",
    ("trial", "left_key"): "MSG_SOC_TRIAL_LEFT",
    ("trial", "templates", "ask"): "MSG_SOC_TRIAL_T_ASK",
    ("trial", "templates", "left_3"): "MSG_SOC_TRIAL_T_LEFT3",
    ("trial", "templates", "left_2"): "MSG_SOC_TRIAL_T_LEFT2",
    ("trial", "templates", "left_1"): "MSG_SOC_TRIAL_T_LEFT1",
}

Fault = tuple[str, str]  # where, and what is wrong


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _records(path: Path) -> list[dict[str, Any]]:
    data = _read(path) if path.exists() else []
    return data if isinstance(data, list) else next(iter(data.values()))


def wrong(where: str, got: str | None, want: str | None) -> Iterator[Fault]:
    if got != want:
        yield where, f"has the key {got}, not {want}"


def gear_numbers(gba_dir: Path) -> dict[tuple[int, int], int]:
    """(kind, place in the ROM's own order) -> the record's number: gear is numbered by its place."""
    return {
        (kind, r["sort_order"]): r["id"]
        for kind, (file, _) in GEAR.items()
        for r in _records(gba_dir / file)
    }


def content_key(number: int, gear: dict[tuple[int, int], int]) -> str | None:
    """The name key of an added content row; None: no added thing has this number."""
    n = number - ADDED
    if not 0 <= n < END:
        return None
    if n >= ABILITIES:
        return f"MSG_SOC_ABI_NAME_{n - ABILITIES:03d}"
    if n >= KEY_ITEMS:
        return f"MSG_SOC_KEY_NAME_{n - KEY_ITEMS:02d}"
    for kind in (ARMOR, WEAPONS):
        if n >= kind:
            record = gear.get((kind, n - kind))
            if record is None:
                return None
            return f"MSG_SOC_{GEAR[kind][1]}_NAME_{record:02d}"
    if n - SMALL_ITEMS == keys.MEGALIXIR_ITEM:
        return MEGALIXIR
    return f"MSG_SOC_ITEM_NAME_{n:02d}"


def monster_key(number: int) -> str:
    """The name key of an added monster row."""
    n = number - ADDED
    if n < FIRST_OWN_MONSTER:
        return f"MSG_MON_NAME_{n + 1}"
    return f"MSG_SOC_MON_NAME_{n:03d}"


def row_faults(mod: Path, gba_dir: Path) -> Iterator[Fault]:
    """The rows of the mod's tables, and of its list of numbers, with another thing's name."""
    gear = gear_numbers(gba_dir)
    for r in keys.rows(mod, keys.CONTENT_TABLE):
        number, key = int(r["id"]), r[keys.NAME]
        if number >= ADDED or keys.MODS_OWN.search(key):
            yield from wrong(f"content {number}", key, content_key(number, gear))
            if r["type_value"] != r["id"]:
                yield f"content {number}", f"is the row of thing {r['type_value']}"
    for r in keys.rows(mod, MONSTER_TABLE):
        number, key = int(r["id"]), r[keys.NAME]
        if number >= ADDED or keys.MODS_OWN.search(key):
            yield from wrong(f"monster {number}", key, monster_key(number))
    for path in sorted(mod.rglob(IDS)):
        lists = _read(path)
        for what, table in (
            ("contents", keys.CONTENT_TABLE),
            ("monsters", MONSTER_TABLE),
        ):
            rows = {int(r["id"]) for r in keys.rows(mod, table)}
            listed = {number for _, number, _ in lists.get(what, [])}
            for number in sorted(n for n in rows ^ listed if n >= ADDED):
                yield f"{IDS} {what} {number}", f"is not both there and in {table}"
        for _, number, key in lists.get("contents", []):
            want = content_key(number, gear)
            yield from wrong(f"{IDS} content {number}", key, want)
        for _, number, key in lists.get("monsters", []):
            yield from wrong(f"{IDS} monster {number}", key, monster_key(number))


def area_faults(mod: Path, original: Original) -> Iterator[Fault]:
    """The place names with another dungeon's key, and the maps with another dungeon's place name."""
    areas = {}
    for r in keys.rows(mod, AREA_TABLE):
        number, key = int(r["id"]), r["area_name"]
        if number < AREAS[0] and not keys.MODS_OWN.search(key):
            continue
        areas[number] = key
        first = max((a for a in AREAS if a <= number), default=0)
        want = DUNGEON_KEY.format(number - first + 1)
        yield from wrong(f"area {number}", key, want)
    places = original.places()
    for r in keys.rows(mod, keys.MAP_TABLE):
        place = places.get(int(r["id"]) - keys.MAPS_FROM)
        if place is not None:
            got = areas.get(int(r["area_id"]))
            want = DUNGEON_KEY.format(place[0] + 1)
            yield from wrong(f"map {r['id']}'s area", got, want)


def trial_keys(gba_dir: Path) -> list[str]:
    """The names of the trial's kinds in the ROM's order: each one's battle, and the monster met there."""
    path = gba_dir / "dungeons.json"
    trial = _read(path).get("dragon_trial") if path.exists() else None
    if not trial:
        return []
    met = {f["id"]: f["groups"] for f in _records(gba_dir / "formations.json")}
    return [
        f"MSG_SOC_MON_NAME_{met[number][0]['monster']:03d}"
        for number in trial["dragon_formations"]
    ]


def role_faults(mod: Path, gba_dir: Path) -> Iterator[Fault]:
    """The keys of the plugin's data that stand where another belongs."""
    for path in sorted(mod.rglob(VISITS)):
        data = _read(path)
        for role, want in ROLES.items():
            got = data
            for part in role:
                got = got.get(part) if isinstance(got, dict) else None
            yield from wrong(f"{VISITS} {'/'.join(role)}", got, want)
        kinds, want = data.get("trial", {}).get("kind_names"), trial_keys(gba_dir)
        if kinds != want:
            yield f"{VISITS} trial/kind_names", f"names {kinds}, the ROM's are {want}"


def faults(mod: Path, gba_dir: Path, original: Original) -> list[Fault]:
    return [
        *((name, "the mod has none") for name in NEEDED if not any(mod.rglob(name))),
        *row_faults(mod, gba_dir),
        *area_faults(mod, original),
        *role_faults(mod, gba_dir),
    ]
