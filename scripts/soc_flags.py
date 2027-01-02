"""Soul of Chaos's save flags: where they live, the bits FF1 PR itself uses, and the check.

FF1 PR keeps 1024 scenario flags and 1024 treasure flags, each as one bit array:
``ScenarioFlag2`` index i is bit 256 + i, ``ScenarioFlag3`` 512 + i, ``ScenarioFlag4`` 768 + i,
and the same for ``TreasureFlag1-4`` (``DataStorage.Set``, FF1 PR 1.2.1.0, read in its code). A
mod flag written as ``ScenarioFlag1 n`` is bit n, whichever category the game names it by.

The bits the game uses (FF1 PR 1.2.1.0 export and code, read 2026-11-30):
- scenario: 0-49 (its scripts; story flags, ``ENDING_FLAG`` 43, achievements 7-48, the fairy
  shop's 27 set in code) and 901-927 (``ScenarioFlag4`` 133-159: each place's map script marks
  it visited, ``gps_point.csv`` ``map_flag`` shows it on the world map);
- treasure: 0-255 (chests and scripts), 500-520 (``TreasureFlag2`` 244-255, chests 501-512,
  ``TreasureFlag3`` 1-8: the warp cube, fairy, Oxyale and class-change events and, at 516-519,
  ``transportation.csv`` ``release_flag``: canoe, ship, airship, on foot) and 757, 761, 764.

Until 2026-11-30 the mod kept its scenario flags at 800-1023 (boss and floor flags on the
place flags 901-927) and chest flags at 513-532 (four on the vehicles' release flags). Saves made
then are moved on load by the plugin (``Migration.cs``) from the pairs ``migration()`` gives.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from soc_modwriter import mod_files

log = logging.getLogger("soc_flags")

SCENARIO = "scenario"
TREASURE = "treasure"
FLAG_BITS = 1024
SEGMENT = 256  # bits per category (ScenarioFlag1-4, TreasureFlag1-4)
CATEGORY = re.compile(r"^(Scenario|Treasure)Flag([1-4])$")

# The mod's scenario flags: one block of bits no game script, table or code uses
SCENARIO_FIRST, SCENARIO_LAST = 500, 723
BEAVER_RIGHT_FIRST = 500  # + NPC (0-30): the beaver went to the right room
ROUTE_FLAGS = (540, 541)  # Lifespring 0x99: the dancers' route ("via P2", "via P4")
HAVE_FIRST = 550  # + event item index: the party holds it (kept across visits)
IDS_FLAG = 598  # this save's items have the ids of soc_ids.py (set by the plugin)
LAYOUT_FLAG = 599  # this save's mod flags are in this layout (set by the plugin)
BOSS_FIRST = 600  # + the boss's number over all dungeons (0-14)
SOC_FIRST = 620  # + n: Dawn of Souls' Soul of Chaos bank (n 0-12, the floor's own)
STAGE_FLAGS = (640, 641)  # a floor's task stage: >= 1, == 2
STAIRS_DRAWN = 642  # the lost souls' floor: its stairs are drawn (0x9A with 1, 1)
GBA_MAIN_0 = 660  # Dawn of Souls' main flag 0 (no FF1 PR equivalent)
SHIP_PARKED = 661  # the ship waits below Lifespring's world door (plugin ShipDoors.cs)
DRIFT_CUE_FLAG = (
    662  # a party puppet drift starts; the plugin clears it when done (Drifts.cs)
)
BEAVER_WALK = (
    663  # a beaver's walk to or from a room starts; the plugin clears it when done
)
# + dungeon: the party has been to its entrance (the bestiary's See Map opens a dungeon by it)
VISITED_FLAGS = (664, 665, 666, 667)
FLOOR_MARK_FIRST, FLOOR_MARK_BITS = 670, 8  # the floor the party is on (GBA map id)
GONE_FIRST, GONE_SLOTS = 680, 32  # + NPC: gone this visit; then the task flags below
TRIAL_DONE = GONE_FIRST + GONE_SLOTS  # 712: the dragon trial's quota met
TRIAL_ROLLED = TRIAL_DONE + 1  # 713: its quota rolled this visit
PATTERN_FLAGS = (714, 715, 716)  # Toy Town: which child hides
BEAVER_MATCH, BEAVER_ROLLED = 717, 718
RIGHT_LEFT_FLAG = 719  # a choice reads Right / Left while set (plugin Choices.cs)
STAGE_ROLL_FLAGS = (720, 721)  # Seahold's stage, rolled by the plugin
DRAIN_FLAGS = {2: 722, 3: 723}  # Feyhome: HP to 1, MP to 0 (done by the plugin)

# ScenarioVariables: FF1 PR keeps 16 (DataStorage.kGlobalVariables, 1.2.1.0; no index 16 or above
# exists). The game's scripts use 0-2 and its Colosseum code 4-6; the mod's beavers 9-10
# (soc_beavers.COUNT_VARS), trial 11-12 (soc_trial) and visit 13-15 (plugin Visits.cs). The plugin's
# Vehicles.cs keeps a small world's own ship and airship in these three for the stay (soc_world): the
# ship's map and cell, the airship's, then both directions (plugins/SoulOfChaos/Core/SmallWorldStay.cs;
# 0 = no stay). FF1 PR's own vehicle list and release flags are never written for it.
# Builds before 2026-12-01 kept the player's own vehicles here instead; the plugin repairs such a save on load.
VEHICLE_VARS = (7, 8, 3)

# The mod's chest flags (TreasureFlag1), in the order chests are numbered: 300 first (the
# Megalixir chest had it before the other dungeons were built); 400-407 are FF1PRAP's
NUMBERED_CHEST_FLAGS = (
    *range(300, 400),
    *range(256, 300),
    *range(408, 500),
    *range(521, 551),
)
# a chest that runs an event instead of giving something (GBA map -> flag). Set by the event when
# its battle is won, cleared by a new visit (plugin VisitLogic.ChestFlags)
EVENT_CHEST_FLAGS = {0x96: 756}  # Gilgamesh's
CHEST_FLAGS = (*NUMBERED_CHEST_FLAGS, *EVENT_CHEST_FLAGS.values())
# The flags above are the current visit's: a new one fills the chests again. A second bit for each
# chest says that the player has ever opened it, and nothing clears it (plugin Core/PlaceLogic.cs).
# Treasure bits, not scenario ones: the bestiary's own save gathers the scenario bits of all saves.
OPENED_BITS = (*range(551, 756), *range(765, FLAG_BITS))
# chest flag -> its bit; the event's first, so that more numbered chests would only add to the end
OPENED_FLAGS = dict(
    zip((*EVENT_CHEST_FLAGS.values(), *NUMBERED_CHEST_FLAGS), OPENED_BITS, strict=False)
)
# the task stage it stands in: in the others the floor's start-up takes its event, and with it
# the chest, away (bare floor the party walks over; seen in Dawn of Souls 2026-12-22)
EVENT_CHEST_STAGE = {0x96: 1}

# The layout before 2026-11-30: old scenario bit = new + OLD_SHIFT; old chest flags from 513 on
# are new - 8 (the eight bits 513-520 are the game's); 542 is the last a chest can have had
OLD_SHIFT = 300
OLD_CHEST_FIRST, OLD_CHEST_END, CHEST_SKIP = 513, 543, 8
# Old bits that are also the game's world-map place flags (ScenarioFlag4 133-159)
PLACE_FLAGS = range(901, 928)

# Treasure bits the old layout's Whisperwind visits rewrote, and the story flag the game sets
# with each (its scripts: sc_e_0026, 0027, 0029, 0052 and the canoe, ship and airship events;
# -1: always set, the party's walking). Restored from those on a migrated save.
TREASURE_REPAIRS = {
    513: 26,  # warp cube
    514: 27,  # fairy's bottle shop (FF1 PR sets story flag 27 in its code)
    515: 29,  # Oxyale
    516: 22,  # canoe (transportation.csv release_flag)
    517: 9,  # ship
    518: 25,  # airship
    519: -1,  # on foot
    520: 48,  # class change
}

# FF1 PR's own flags set in code, not data (read in GameAssembly.dll)
CODE_SCENARIO = frozenset({27})  # SystemCall.Current.FairyShop

MASTER = "master/Assets/GameAssets/Serial/Data/Master"


def bit(category: str, index: int) -> tuple[str, int]:
    """(``scenario`` or ``treasure``, bit) for a script category name and index."""
    m = CATEGORY.match(category)
    if m is None:
        raise ValueError(f"{category} is not a flag category")
    kind = SCENARIO if m.group(1) == "Scenario" else TREASURE
    return kind, (int(m.group(2)) - 1) * SEGMENT + index


def script_flags(scripts: Iterable[Any]) -> Iterator[tuple[str, int]]:
    """Every flag bit a script's commands name (any command, any operand position)."""
    for script in scripts:
        if not isinstance(script, dict):
            continue
        for m in script.get("Mnemonics", []):
            if not isinstance(m, dict):
                continue
            ops = m.get("operands", {})
            names = ops.get("sValues") or []
            values = ops.get("iValues") or []
            for k, name in enumerate(names):
                if isinstance(name, str) and CATEGORY.match(name) and k < len(values):
                    yield bit(name, values[k])


def entity_flags(entities: Any) -> Iterator[tuple[str, int]]:
    """Treasure bits of a map's chests (``flag_id`` on its objects)."""
    for layer in entities.get("layers", []) if isinstance(entities, dict) else []:
        for obj in layer.get("objects", []):
            for p in obj.get("properties", []):
                if (
                    p.get("name") == "flag_id"
                    and isinstance(p.get("value"), int)
                    and p["value"] > 0
                ):
                    yield TREASURE, p["value"]


def _column(path: Path, column: str, where: dict[str, str] | None = None) -> set[int]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    out = set()
    for r in rows:
        if where and any(r.get(k) != v for k, v in where.items()):
            continue
        v = r.get(column, "")
        if v.lstrip("-").isdigit() and int(v) > 0:
            out.add(int(v))
    return out


ACHIEVEMENT_FLAG_TYPE = (
    "1"  # achievement.csv type 1: condition_value is a scenario flag
)


def game_flags(export: Path) -> dict[str, set[int]]:
    """The scenario and treasure bits FF1 PR's own scripts, tables and code use."""
    used: dict[str, set[int]] = {SCENARIO: set(CODE_SCENARIO), TREASURE: set()}
    for path in export.rglob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        for kind, b in (*script_flags([data]), *entity_flags(data)):
            used[kind].add(b)
    master = export / MASTER
    used[SCENARIO] |= _column(master / "gps_point.csv", "map_flag")
    used[SCENARIO] |= _column(
        master / "achievement.csv", "condition_value", {"type": ACHIEVEMENT_FLAG_TYPE}
    )
    used[SCENARIO] |= _column(
        master / "game_constant_int.csv", "value1", {"key_name": "ENDING_FLAG"}
    )
    used[TREASURE] |= _column(master / "treasure_box.csv", "flag")
    used[TREASURE] |= _column(master / "transportation.csv", "release_flag")
    return used


def _json_flags(path: Path) -> set[tuple[str, int]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return set()
    return {*script_flags([data]), *entity_flags(data)}


# The plugin's data files (the mod folder's top) and their keys that hold flag bits, besides any
# key with "flag" in its name; "chest" in a key means treasure bits, else scenario. ``migration``
# holds the old layout on purpose.
PLUGIN_DATA = ("visits.json", "items.json", "ids.json")
PLUGIN_FLAG_KEYS = frozenset({"hp_to_1", "mp_to_0", "gone_first", "right_first"})
NOT_FLAGS = frozenset({"migration"})


def _ints(x: Any) -> Iterator[int]:
    if isinstance(x, bool):
        return
    if isinstance(x, int):
        yield x
    elif isinstance(x, list):
        for v in x:
            yield from _ints(v)


def plugin_flags(data: Any) -> Iterator[tuple[str, int]]:
    """Flag bits in the plugin's data: values under keys that name flags."""
    if isinstance(data, dict):
        for k, v in data.items():
            if k in NOT_FLAGS:
                continue
            if "flag" in k.lower() or k in PLUGIN_FLAG_KEYS:
                kind = TREASURE if "chest" in k.lower() else SCENARIO
                for b in _ints(v):
                    if b > 0:
                        yield kind, b
            else:
                yield from plugin_flags(v)
    elif isinstance(data, list):
        for v in data:
            yield from plugin_flags(v)


def mod_flags(out: Path, export: Path) -> dict[str, set[int]]:
    """The bits the built mod's own scripts and chests name: in each built file, those its export
    counterpart (a game file the mod replaces) does not already name (so a new write to a bit the
    replaced game file already names is not seen); and the bits in the plugin's data."""
    used: dict[str, set[int]] = {SCENARIO: set(), TREASURE: set()}
    for name in PLUGIN_DATA:
        if (out / name).exists():
            for kind, b in plugin_flags(
                json.loads((out / name).read_text(encoding="utf-8"))
            ):
                used[kind].add(b)
    for path in out.rglob("*.json"):
        found = _json_flags(path)
        if found:
            found -= _json_flags(export / path.relative_to(out))
        for kind, b in found:
            used[kind].add(b)
    return used


STORY_FLAGS = range(
    50
)  # the game's story flags, which the mod reads (the fiends beaten...)


def clashes(game: dict[str, set[int]], mod: dict[str, set[int]]) -> list[str]:
    """What is wrong with the mod's flags: its own blocks overlapping a bit the game uses, or a
    bit its files name outside its blocks (other than the story flags it reads)."""
    own = {
        SCENARIO: set(range(SCENARIO_FIRST, SCENARIO_LAST + 1)),
        TREASURE: {*CHEST_FLAGS, *OPENED_FLAGS.values()},
    }
    out = []
    for kind in (SCENARIO, TREASURE):
        if shared := own[kind] & game[kind]:
            out.append(
                f"{kind} flags of the mod's block the game uses too: {sorted(shared)}"
            )
        outside = (
            mod[kind] - own[kind] - (set(STORY_FLAGS) if kind == SCENARIO else set())
        )
        if outside:
            out.append(
                f"{kind} flags the mod names outside its block: {sorted(outside)}"
            )
    return out


def old_chest_flag(new: int) -> int:
    """A chest's flag in the layout before 2026-11-30."""
    return new - CHEST_SKIP if new >= OLD_CHEST_FIRST + CHEST_SKIP else new


def migration(whisperwind_chests: Iterable[int] = ()) -> dict[str, Any]:
    """What the plugin does once to a save made with the old layout (see ``Migration.cs``).
    ``whisperwind_chests``: Whisperwind's chest flags (new layout); any of them set in a save
    still in the old layout means a Whisperwind visit rewrote the game's eight bits there."""
    old_scenario = range(SCENARIO_FIRST + OLD_SHIFT, SCENARIO_LAST + OLD_SHIFT + 1)
    old_chests = range(OLD_CHEST_FIRST, OLD_CHEST_END)
    return {
        "layout_flag": LAYOUT_FLAG,
        "scenario_moves": [[old, old - OLD_SHIFT] for old in old_scenario],
        "shared": [PLACE_FLAGS.start, PLACE_FLAGS.stop - 1],
        # highest first, so a move never reads a bit an earlier move wrote
        "chest_moves": [[old, old + CHEST_SKIP] for old in reversed(old_chests)],
        "treasure_repairs": [[t, s] for t, s in sorted(TREASURE_REPAIRS.items())],
        # the old bits only the mod used (513-520 were the game's as well)
        "old_whisperwind_chests": sorted(
            old
            for f in whisperwind_chests
            if not OLD_CHEST_FIRST
            <= (old := old_chest_flag(f))
            < OLD_CHEST_FIRST + CHEST_SKIP
        ),
    }


def main(argv: list[str] | None = None) -> int:
    """Exit 1 when the built mod's flags clash with the bits FF1 PR uses (``clashes``), 0 when not."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser(
        description="Check a built Soul of Chaos's save flags against FF1 PR's own."
    )
    p.add_argument(
        "--export", type=Path, required=True, help="FF1 PR's Magicite export"
    )
    p.add_argument(
        "--built", type=mod_files, required=True, help="the built mod folder"
    )
    a = p.parse_args(argv)
    missing = [str(d) for d in (a.export, a.built) if not d.is_dir()]
    if missing:  # an empty scan would read as "no clash"
        log.error("no such folder: %s", ", ".join(missing))
        return 2
    mod = mod_flags(a.built, a.export)
    if not any(mod.values()):
        log.error("no save flag in %s: not a built mod?", a.built)
        return 2
    problems = clashes(game_flags(a.export), mod)
    for problem in problems:
        log.error("%s", problem)
    print(f"flags: {len(problems)} clash(es)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
