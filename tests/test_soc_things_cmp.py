from __future__ import annotations

import copy
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import soc_things_cmp as cmp
from soc_languages_keys import MAPS_FROM

TOWN, FLOOR = 0x78, 0x88
TALK, DOOR, STEP = 0x2328, 0x2329, 0x232A
SCRIPTS = {
    1: f"sc_soc_ev_{TALK:04x}_{TOWN:02x}_n00",
    2: f"sc_soc_ev_{TALK:04x}_{TOWN:02x}_n01",
    3: f"sc_soc_ev_{DOOR:04x}_{TOWN:02x}_5_5",
    4: f"sc_soc_ev_{DOOR:04x}_{TOWN:02x}_6_5",
    5: f"sc_soc_ev_{STEP:04x}_{FLOOR:02x}",
    6: "sc_e_0001",
}
PERSON, STEPPED_ON, TREASURE = 6, cmp.STEPPED_ON, cmp.TREASURE
POTION = {"type": "item", "id": 1}  # FF1 PR's content 2
NEW_SWORD = {"type": "weapon", "id": 41}  # third of the ROM's list
GIL = {"type": "gil", "amount": 250}


def _event(kind: str, event: int, x: int, y: int) -> dict[str, Any]:
    return {"type": kind, "event": event, "x": x, "y": y}


ROM = {
    f"maps/{TOWN:02x}.json": {
        "npcs": [_event("npc", TALK, 1, 1), _event("npc", TALK, 2, 1)],
        "triggers": [_event("trigger", DOOR, 5, 5), _event("trigger", DOOR, 6, 5)],
        "chests": [{"x": 9, "y": 9, "chest": 0}],
    },
    f"maps/{FLOOR:02x}.json": {
        "npcs": [],
        "triggers": [_event("trigger", STEP, 3, 3)],
        "chests": [],
        "floor": {"group": 0, "chest_slots": [{"x": 4, "y": 4}, {"x": 7, "y": 4}]},
    },
    "dungeons.json": {
        "chest_table": [NEW_SWORD],
        "groups": [{"chests_by_floor_index": [2, 1]}],
        "dungeons": [
            {
                "normal_maps": [FLOOR],
                "chest_contents_by_floor": [
                    {"floor": 1, "contents": [POTION, GIL]},
                    {"floor": 2, "contents": None},
                ],
            }
        ],
    },
    f"events/{TALK:x}.json": {
        "commands": [
            {"op": "take_item", "at": 0, "list": "event_items", "index": 0},
            {"op": "give_item", "at": 4, "list": "trade", "index": 1},
        ]
    },
    "event_items.json": {
        "event_items": [
            {"type": "key_item", "id": 9},  # FF1 PR's content 53
            {"type": "key_item", "id": 19},
            {"type": "key_item", "id": 27},
        ],
        "trade_records": [
            {"event_item_a": 1, "event_item_b": 2},
            {"event_item_a": 1, "event_item_b": 1},
        ],
    },
    "weapons.json": [{"id": 41, "sort_order": 3}],
    "armor.json": [],
}


def _object(kind: int, x: int, y: int, **values: int) -> dict[str, Any]:
    properties = [{"name": k, "value": v} for k, v in values.items()]
    properties.append({"name": "object_type", "value": kind})
    return {"gid": 1, "x": x * 16, "y": (y + 1) * 16, "properties": properties}


def _chest(x: int, y: int, flag: int, content: int, count: int) -> dict[str, Any]:
    held = {"flag_id": flag, "content_id": content, "content_num": count}
    return _object(TREASURE, x, y, script_id=0, **held)


BUILT: dict[str, Any] = {
    "town": [
        _object(PERSON, 1, 1, script_id=1),
        _object(PERSON, 2, 1, script_id=2),
        _object(STEPPED_ON, 5, 5, script_id=3),
        _object(STEPPED_ON, 6, 5, script_id=4),
        _object(PERSON, 8, 8, script_id=6),
        _chest(9, 9, 300, 20103, 1),
    ],
    "floor": [
        _object(STEPPED_ON, 3, 3, script_id=5),
        _chest(4, 4, 301, 2, 1),
        _chest(7, 4, 302, 2, 1),
    ],
    "talk": {n: [["UseItem", 53, 1], ["GetItem", 20327 - 8 * n, 1]] for n in (0, 1)},
    "visits": {
        "dungeons": [
            {
                "contents": [[[2, 1], [1, 250]], []],
                "pool": [
                    {
                        "map": MAPS_FROM + FLOOR,
                        "chest_flags": [301, 302],
                        "chest_counts": [2, 1],
                    }
                ],
                "alternate_entries": [],
            }
        ]
    },
}


def _write(root: Path, files: dict[str, Any]) -> None:
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        text = data if isinstance(data, str) else json.dumps(data)
        path.write_text(text, encoding="utf-8")


def _faults(tmp_path: Path, change: Callable[[dict[str, Any]], object]) -> list[str]:
    built = copy.deepcopy(BUILT)
    change(built)
    rom = copy.deepcopy(ROM)
    for number in (TOWN, FLOOR):
        rom[f"maps/{number:02x}.json"] |= {"id": number, "exits": []}
    _write(tmp_path / "rom", rom)
    maps = "\n".join(f"{MAPS_FROM + n},Map_{n}" for n in (TOWN, FLOOR))
    scripts = "\n".join(f"{n},{name}" for n, name in SCRIPTS.items())
    layers = {
        n: {"layers": [{"objects": built[k]}]}
        for n, k in ((TOWN, "town"), (FLOOR, "floor"))
    }
    _write(
        tmp_path / "mod",
        {
            "map.csv": f"id,map_name\n{maps}\n",
            "script.csv": f"id,script_name\n{scripts}\n",
            "visits.json": built["visits"],
            **{
                f"sc_soc_ev_{TALK:x}_{TOWN:02x}_k{trade}.json": {
                    "Mnemonics": [
                        {"mnemonic": name, "operands": {"iValues": [*numbers, 0]}}
                        for name, *numbers in gifts
                    ]
                }
                for trade, gifts in built["talk"].items()
            },
            **{f"Map_{n}/entity_default.json": d for n, d in layers.items()},
        },
    )
    faults, _ = cmp.compare(tmp_path / "mod", tmp_path / "rom")
    return [f"{where}: {what}" for where, what in faults]


def _put(where: str, thing: int, name: str, value: int) -> Callable[[dict], None]:
    def change(built: dict[str, Any]) -> None:
        for p in built[where][thing]["properties"]:
            if p["name"] == name:
                p["value"] = value

    return change


def _dungeon(change: Callable[[dict[str, Any]], object]) -> Callable[[dict], object]:
    return lambda built: change(built["visits"]["dungeons"][0])


def test_a_build_with_the_roms_scripts_and_chests_passes(tmp_path: Path) -> None:
    assert _faults(tmp_path, lambda built: None) == []


@pytest.mark.parametrize(
    ("change", "named"),
    [
        (_put("town", 0, "script_id", 3), 1),  # a person runs the door's
        (_put("town", 0, "script_id", 2), 1),  # ... the next person's, one event
        (_put("town", 0, "script_id", 5), 1),  # ... another map's
        (_put("town", 2, "script_id", 4), 1),  # a door, the next door's
        (_put("floor", 0, "script_id", 0), 1),  # a step that starts nothing
        (lambda built: built["floor"].pop(0), 1),
        (_put("town", 5, "content_id", 20104), 1),  # the map's own chest
        (_put("town", 5, "content_num", 2), 1),
        (lambda built: built["town"].pop(5), 1),
        (_dungeon(lambda d: d["contents"][0].reverse()), 1),
        (_dungeon(lambda d: d["contents"][0][1].__setitem__(1, 251)), 1),
        (_dungeon(lambda d: d["contents"].reverse()), 2),
        (_dungeon(lambda d: d["contents"].append([[2, 1]])), 1),
        (_dungeon(lambda d: d["pool"][0]["chest_flags"].reverse()), 1),
        (_dungeon(lambda d: d["pool"][0].update(chest_counts=[1, 1])), 1),
        (_dungeon(lambda d: d["pool"].clear()), 1),  # the floor's map is never drawn
        (_dungeon(lambda d: d["alternate_entries"].extend(d["pool"])), 1),
        (lambda built: built["talk"][0][1].__setitem__(1, 20319), 1),
        (lambda built: built["talk"][0][1].__setitem__(2, 2), 1),
        (lambda built: built["talk"][0].pop(0), 1),  # it takes nothing
        (lambda built: built["talk"][0].append(["GetItem", 20327, 1]), 1),  # twice
        (lambda built: built["talk"].pop(1), 1),  # a trade without a script
    ],
)
def test_a_thing_that_is_not_the_roms_is_named(
    tmp_path: Path, change: Callable[[dict[str, Any]], object], named: int
) -> None:
    assert len(_faults(tmp_path, change)) == named
