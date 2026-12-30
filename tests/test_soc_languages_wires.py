"""The names in a built Soul of Chaos mod's tables and data files, by each thing's number and the ROM's tables
(soc_languages_wires). Synthetic data only (no ROM, no game)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import soc_languages_events as events
import soc_languages_wires as wires


def _wired(gba: Path, mod: Path) -> None:
    """A mod whose every key stands where the ROM's tables have it."""
    visits: dict = {"trial": {"kind_names": ["MSG_SOC_MON_NAME_066"]}}
    for role, key in wires.ROLES.items():
        place = visits
        for part in role[:-1]:
            place = place.setdefault(part, {})
        place[role[-1]] = key
    dungeon = {
        "entrance_map": 0x78,
        "floors": 1,
        "boss_floors": [],
        "normal_maps": [0x88],
    }
    formation = {"id": 9, "groups": [{"monster": 66}]}
    contents = [
        [1, 20105, "MSG_SOC_WEAPON_NAME_63"],
        [2, 20491, "MSG_SOC_ABI_NAME_091"],
    ]
    files = {
        gba / "weapons.json": [{"id": 63, "sort_order": 5}],
        gba / "formations.json": [formation],
        gba / "dungeons.json": {
            "dungeons": [dungeon, {**dungeon, "entrance_map": 0x7A, "normal_maps": []}],
            "dragon_trial": {"dragon_formations": [9]},
        },
        mod / "visits.json": visits,
        mod / "ids.json": {
            "contents": contents,
            "monsters": [
                [3, 20128, "MSG_SOC_MON_NAME_128"],
                [4, 20060, "MSG_MON_NAME_61"],
            ],
        },
    }
    for path, data in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
    tables = {
        "content.csv": "id,mes_id_name,type_value\n20105,MSG_SOC_WEAPON_NAME_63,20105\n20491,MSG_SOC_ABI_NAME_091,20491\n",
        "monster.csv": "id,mes_id_name\n20128,MSG_SOC_MON_NAME_128\n20060,MSG_MON_NAME_61\n",
        "area.csv": "id,area_name\n900,MSG_MAP_NAME_SOC_01\n901,MSG_MAP_NAME_SOC_02\n",
        "map.csv": "id,area_id\n900,900\n916,900\n902,901\n",
    }
    for name, text in tables.items():
        (mod / name).write_text(text, encoding="utf-8")


@pytest.mark.parametrize(
    ("file", "right", "wrong", "named"),
    [
        ("visits.json", "", "", None),
        ("content.csv", "WEAPON_NAME_63", "WEAPON_NAME_62", "content 20105"),
        ("content.csv", "ABI_NAME_091", "ABI_NAME_092", "content 20491"),
        ("content.csv", "SOC_WEAPON_NAME_63", "WPN_NAME_5", "content 20105"),
        ("content.csv", "63,20105", "63,20106", "content 20105"),
        ("monster.csv", "MON_NAME_128", "MON_NAME_129", "monster 20128"),
        ("monster.csv", "MON_NAME_61", "MON_NAME_62", "monster 20060"),
        ("monster.csv", "SOC_MON_NAME_128", "MON_NAME_12", "monster 20128"),
        ("area.csv", "900,MSG_MAP_NAME_SOC_01", "900,MSG_MAP_NAME_SOC_02", "area 900"),
        ("map.csv", "916,900", "916,901", "map 916's area"),
        ("ids.json", "MON_NAME_128", "MON_NAME_129", "ids.json monster 20128"),
        ("ids.json", "WEAPON_NAME_63", "WEAPON_NAME_62", "ids.json content 20105"),
        (
            "ids.json",
            ', [2, 20491, "MSG_SOC_ABI_NAME_091"]',
            "",
            "ids.json contents 20491",
        ),
        ("visits.json", "MON_NAME_066", "MON_NAME_067", "visits.json trial/kind_names"),
        ("visits.json", "BEAVER_ASK", "BEAVER_AGAIN", "visits.json beavers/ask_key"),
        (
            "visits.json",
            "CHOICE_0",
            "CHOICE_1",
            "visits.json right_left/words/MSG_SYSTEM_003",
        ),
    ],
)
def test_a_thing_with_anothers_key_is_named(
    tmp_path: Path, file: str, right: str, wrong: str, named: str | None
) -> None:
    gba, mod = tmp_path / "gba", tmp_path / "mod"
    _wired(gba, mod)
    path = mod / file
    path.write_text(path.read_text("utf-8").replace(right or "\0", wrong), "utf-8")
    found = {where for where, _ in wires.faults(mod, gba, events.Original(gba))}
    assert named in found if named else not found


def test_a_mod_without_the_wired_tables_does_not_pass(tmp_path: Path) -> None:
    found = {
        where
        for where, _ in wires.faults(tmp_path, tmp_path, events.Original(tmp_path))
    }
    assert found == set(wires.NEEDED)
