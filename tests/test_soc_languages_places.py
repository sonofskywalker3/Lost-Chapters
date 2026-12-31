"""Every place of a built Soul of Chaos mod that names a text key, held to the ROM (soc_languages_places): a
made-up ROM of three maps and the mod built from it (no ROM, no game)."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import soc_languages_places as places
import soc_languages_walk as walk
import soc_languages_wires as wires
from soc_languages_events import Original

WAY_IN, TOWN, LAIR = 0x78, 0x88, 0x89
STATUE, BARRED, LOCK, SHOP, BOSS, AIRSHIP, TALK = (
    *(0x23F5, 0x23CB, 0x2422, 0x23C8, 0x232C, 0x23D1, 0x2328),
)


def _said(*texts: int) -> list[dict[str, Any]]:
    return [{"op": "load_text", "text": n, "at": 0} for n in texts]


EVENTS = {
    STATUE: _said(1),
    BARRED: _said(2),
    LOCK: _said(3),
    SHOP: [*_said(4), {"op": places.SHOP_OP, "at": 0, "bytes": [1, 255]}],
    BOSS: [
        *_said(5, 6),
        {"op": "battle", "at": 0},
        *_said(7),
        {"op": places.ADD_EVENT_OP, "at": 0, "bytes": [0xCB, 0x23, 0xFF, 3, 4, 2]},
    ],
    AIRSHIP: _said(8, 8),
    TALK: _said(9),
}


def _person(event: int, x: int, y: int) -> dict[str, Any]:
    return {"type": "npc", "x": x, "y": y, "event": event}


ROM_MAPS = {
    WAY_IN: {"npcs": [_person(STATUE, 11, 6)]},
    TOWN: {
        "npcs": [_person(SHOP, 5, 5), _person(TALK, 1, 1), _person(AIRSHIP, 9, 9)],
        "shops": [{"x": 8, "y": 8, "shop": places.NO_SHOP}],
        "chests": [{"x": 2, "y": 2}],
    },
    LAIR: {
        "npcs": [_person(BOSS, 3, 9)],
        "triggers": [{"type": "object", "x": 7, "y": 7, "event": LOCK}],
        "floor": {"chest_slots": [{"x": 4, "y": 4}]},
    },
}


def _object(kind: int, x: int, y: int, **values: object) -> dict[str, Any]:
    properties = [{"name": k, "value": v} for k, v in values.items()]
    properties.append({"name": "object_type", "value": kind})
    return {"gid": 1, "x": x * 16, "y": (y + 1) * 16, "properties": properties}


def _way_in(number: int) -> dict[str, Any]:
    """A place to arrive at: no tile, so its cell is its own row."""
    title = {"name": "title_id", "value": f"MSG_MAP_NAME_SOC_M{number}"}
    return {"x": 0, "y": 0, "properties": [title]}


def _objects(*objects: dict[str, Any]) -> dict[str, Any]:
    return {"layers": [{"name": "Ground", "objects": list(objects)}]}


def _script(*keys: str) -> dict[str, Any]:
    return {
        "Mnemonics": [
            {"mnemonic": "Nop", "operands": {"sValues": []}},
            *({"mnemonic": "Msg", "operands": {"sValues": [k, ""]}} for k in keys),
        ]
    }


def _keeper(x: int, y: int, group: int, line: str) -> dict[str, Any]:
    own = {"message_key": line, "close_message_key": places.THANKS}
    return _object(places.SHOPKEEPER, x, y, product_group_id=group, **own)


def _chest(x: int, y: int, content: int, line: str) -> dict[str, Any]:
    return _object(places.TREASURE, x, y, content_id=content, message_key=line)


MOD = {
    "Way/entity_default.json": _objects(_way_in(900)),
    "Way/ev_soc_lock.json": _objects(
        _object(5, 11, 6, message_key="MSG_SOC_STATUE_01"),
        _object(5, 10, 6, message_key=""),
    ),
    "Town/entity_default.json": _objects(
        _way_in(916),
        _keeper(5, 5, 20004, "MSG_SOC_SHOP_23C8"),
        _keeper(8, 7, 20000, places.WELCOME),
        _chest(2, 2, places.GIL, walk.GIL_LINE),
    ),
    "Town/sc_soc_ev_2328_88.json": _script("MSG_SOC_EV_2328_0"),
    "Raised/sc_soc_airship_88_3.json": _script("MSG_SOC_EV_23D1_0"),
    "Lair/entity_default.json": _objects(
        _way_in(917),
        _object(6, 7, 7, message_key="MSG_SOC_EV_2422_LOCK"),
        _chest(4, 4, 30, walk.ITEM_LINE),
    ),
    "Lair/ev_soc_seal_00.json": _objects(
        _object(5, 3, 4, message_key="MSG_SOC_BARRED_23CB")
    ),
    "Lair/sc_soc_boss_00.json": _script("MSG_SOC_BOSS_00_0", "MSG_SOC_BOSS_00_1"),
    "Lair/sc_soc_boss_00_1.json": _script("MSG_SOC_BOSS_00_W0"),
    "visits.json": {
        "title_prefix": places.FLOOR_TITLE,
        "beavers": {"ask_key": "MSG_SOC_BEAVER_ASK"},
        "depth_shops": {"20000": {"groups": [20000, 20001]}},
    },
    "ids.json": {"contents": [[1, 20105, "MSG_SOC_WEAPON_NAME_63"]]},
}
TABLES = {
    "map.csv": "id,map_name,map_title\n900,Way,None\n916,Town,None\n917,Lair,None\n",
    "product_group.csv": "id,mes_id_name\n"
    "20000,MSG_SYSTEM_160\n20001,MSG_SYSTEM_160\n20004,MSG_SYSTEM_158\n",
}


def _write(folder: Path, files: dict[str, object]) -> None:
    for name, data in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        text = data if isinstance(data, str) else json.dumps(data)
        path.write_text(text, encoding="utf-8")


def _faults(folder: Path, files: dict[str, object]) -> dict[str, str]:
    signs = {1: 1, **dict.fromkeys(places.DEPTH_SHOPS, 3)}
    dungeon = {"entrance_map": WAY_IN, "floors": 2, "boss_floors": []}
    dungeon["normal_maps"] = [TOWN, LAIR]
    empty = {"npcs": [], "triggers": [], "chests": [], "shops": [], "exits": []}
    _write(
        folder / "gba",
        {
            "dungeons.json": {"dungeons": [dungeon]},
            "shops.json": {
                "shops": [{"index": i, "graphic": g} for i, g in signs.items()]
            },
            **{f"events/{e:x}.json": {"commands": c} for e, c in EVENTS.items()},
            **{
                f"maps/{n:02x}.json": {"id": n, **empty, **m}
                for n, m in ROM_MAPS.items()
            },
        },
    )
    _write(folder / "mod", files)
    original = Original(folder / "gba")
    found = places.faults(folder / "mod", original, {TALK}, folder / "no plugin")
    return dict(found)


def test_a_mod_with_every_key_in_its_place_has_no_fault(tmp_path: Path) -> None:
    assert _faults(tmp_path, {**MOD, **TABLES}) == {}


def _to(old: str, new: str) -> Callable[[str], str]:
    def change(text: str) -> str:
        assert old in text
        return text.replace(old, new)

    return change


@pytest.mark.parametrize(
    ("file", "old", "new", "named"),
    [
        (
            "Way/entity_default.json",
            "SOC_M900",
            "SOC_M916",
            "Way/entity_default (0, 0)",
        ),
        ("Way/ev_soc_lock.json", "STATUE_01", "STATUE_02", "Way/ev_soc_lock (11, 6)"),
        ("Way/ev_soc_lock.json", "MSG_SOC_STATUE_01", "", "map 78 (11, 6)"),
        ("Town/entity_default.json", "SHOP_23C8", "SHOP_23C9", "map 88 (5, 5)"),
        (
            "Town/entity_default.json",
            places.WELCOME,
            "MSG_SOC_SHOP_23C8",
            "map 88 (8, 7)",
        ),
        (
            "Town/entity_default.json",
            places.THANKS,
            places.WELCOME,
            "Town/entity_default (5, 5)",
        ),
        (
            "Town/entity_default.json",
            walk.GIL_LINE,
            walk.ITEM_LINE,
            "Town/entity_default (2, 2)",
        ),
        (
            "Lair/entity_default.json",
            walk.ITEM_LINE,
            walk.GIL_LINE,
            "Lair/entity_default (4, 4)",
        ),
        (
            "Lair/entity_default.json",
            "EV_2422_LOCK",
            "BARRED_23CB",
            "Lair/entity_default (7, 7)",
        ),
        ("Lair/ev_soc_seal_00.json", "BARRED_23CB", "EV_2422_LOCK", "boss 00's door"),
        ("Lair/sc_soc_boss_00.json", "00_1", "00_W0", "sc_soc_boss_00"),
        ("Lair/sc_soc_boss_00.json", "00_0", "01_0", "sc_soc_boss_00"),
        (
            "Lair/sc_soc_boss_00_1.json",
            "SOC_BOSS_00_W0",
            "MAP0A01_04",
            "sc_soc_boss_00_1",
        ),
        ("Lair/sc_soc_boss_00_1.json", '"Msg"', '"PlaySE"', "sc_soc_boss_00_1.json"),
        (
            "Raised/sc_soc_airship_88_3.json",
            "SOC_EV_23D1_0",
            "MAP1B_01",
            "the airship of map 88",
        ),
        (
            "product_group.csv",
            "20004,MSG_SYSTEM_158",
            "20004,MSG_SYSTEM_159",
            "shop 20004",
        ),
        (
            "product_group.csv",
            "20001,MSG_SYSTEM_160",
            "20001,MSG_SYSTEM_158",
            "shop 20001",
        ),
        ("map.csv", "916,Town,None", "916,Town,MSG_MAP_NAME_SOC_01", "map.csv"),
        ("map.csv", "916,Town", "918,Town", "sc_soc_ev_2328_88"),
        ("visits.json", "SOC_M", "SOC_B", "title_prefix"),
        ("visits.json", "ask_key", "another_key", "visits.json"),
    ],
)
def test_a_key_that_stands_where_another_belongs_is_named(
    tmp_path: Path, file: str, old: str, new: str, named: str
) -> None:
    files = {
        k: v if isinstance(v, str) else json.dumps(v)
        for k, v in {**MOD, **TABLES}.items()
    }
    files[file] = _to(old, new)(files[file])
    found = _faults(tmp_path, files)
    assert any(where.split(" ")[0] == named or where == named for where in found), found


@pytest.mark.parametrize(
    ("file", "gone", "named"),
    [
        ("Town/entity_default.json", 0, "map 88"),
        ("Town/entity_default.json", 3, "map 88 (2, 2)"),
    ],
)
def test_a_title_or_a_chest_that_is_gone_is_named(
    tmp_path: Path, file: str, gone: int, named: str
) -> None:
    objects = list(MOD[file]["layers"][0]["objects"])
    del objects[gone]
    assert list(_faults(tmp_path, {**MOD, **TABLES, file: _objects(*objects)})) == [
        named
    ]


def test_a_shops_name_that_is_gone_or_serves_two_kinds_is_named(tmp_path: Path) -> None:
    table = "product_group.csv"
    assert list(
        _faults(tmp_path / "a", {**MOD, **TABLES, table: "id,mes_id_name\n"})
    ) == [
        "shop 20000",
        "shop 20001",
        "shop 20004",
    ]
    file = "Town/entity_default.json"
    one = json.dumps(MOD[file]).replace("20004", "20001")
    assert "shop 20001" in _faults(tmp_path / "b", {**MOD, **TABLES, file: one})


@pytest.mark.parametrize(
    ("command", "key", "fault"),
    [
        (places.CHOOSE_FALLEN, places.ASKS_WHOM, False),
        ("another", places.ASKS_WHOM, True),
        (places.CHOOSE_FALLEN, "MSG_SOC_EV_138A_2", True),
    ],
)
def test_only_the_choice_of_members_carries_the_line_that_asks_whom(
    tmp_path: Path, command: str, key: str, fault: bool
) -> None:
    call = {"mnemonic": "SysCall", "operands": {"sValues": [command, key]}}
    file = "Town/sc_soc_ev_138a_88.json"
    found = _faults(tmp_path, {**MOD, **TABLES, file: {"Mnemonics": [call]}})
    assert bool(found) is fault


@pytest.mark.parametrize("name", ["new.json", "new.dat"])
def test_a_kind_of_place_without_a_rule_is_named(tmp_path: Path, name: str) -> None:
    files = {**MOD, **TABLES, name: '{"line": "MSG_SOC_EV_2328_0"}'}
    assert [w.split(" ")[0] for w in _faults(tmp_path, files)] == [name]


def test_the_plugins_keys_are_those_it_is_known_to_name(tmp_path: Path) -> None:
    assert not list(walk.plugin_faults(walk.PLUGIN))
    lines: dict[str, str] = {}
    for file, name, key in walk.PLUGIN_KEYS:
        code = f'{name} = "{key}"' if name else f'$"{key}{{n:00}}"'
        lines[file] = lines.get(file, "") + f"    {code};  // was MSG_OTHER\n"
    _write(tmp_path, lines)
    assert not list(walk.plugin_faults(tmp_path))
    swapped = (
        lines["ChestLines.cs"].replace("FullKey", "x").replace("EmptyKey", "FullKey")
    )
    _write(tmp_path, {"ChestLines.cs": swapped.replace("x =", "EmptyKey =")})
    assert len(list(walk.plugin_faults(tmp_path))) == 4


def test_what_a_build_always_has_a_rule_for_is_one_list() -> None:
    """The plugin's data: every role's key is a place that is walked."""
    assert set(wires.ROLES) < places.DATA_PLACES[wires.VISITS]


def test_a_fiends_scene_shows_its_own_dungeons_name(tmp_path: Path) -> None:
    for number, entrance in enumerate(("78", "79", "7a", "7b"), 1):
        shown = _script(f"MSG_MAP_NAME_SOC_0{min(number, 3)}")  # the last: another's
        shown["Mnemonics"][1]["mnemonic"] = "ShowMapTitle"
        path = tmp_path / f"Map_{entrance}" / f"sc_soc_fiend_{entrance}.json"
        path.parent.mkdir()
        path.write_text(json.dumps(shown), encoding="utf-8")
    rows = "900,Map_78\n901,Map_79\n902,Map_7b\n903,Map_7a\n"  # the last two: swapped
    (tmp_path / "map.csv").write_text("id,map_name\n" + rows, encoding="utf-8")
    mod = walk.Mod(tmp_path)
    assert not list(places.unruled(mod))
    found = [(name[-2:], why[:5]) for name, why in places.fiend_title_faults(mod)]
    assert sorted(found) == [("7a", "is in"), ("7b", "is in"), ("7b", "shows")]
