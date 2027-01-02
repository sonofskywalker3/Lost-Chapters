"""What the built scripts, doors, shops and rows do, held to the ROM's: soc_deeds_cmp, soc_ways_cmp, soc_numbers_cmp."""

from __future__ import annotations

import copy
import json
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import soc_build
import soc_deeds
import soc_deeds_cmp
import soc_deeds_fiends
import soc_deeds_mod
import soc_deeds_who
import soc_numbers_cmp
import soc_ways_cmp
from soc_deeds_mod import Built
from soc_deeds_place import Place
from soc_deeds_tables import Way
from soc_languages_keys import MAPS_FROM
from soc_languages_walk import objects_of

TOWN, FLOOR, TALK = 0x78, 0x88, 0x2328
LISTS = {
    "event_items.json": {"event_items": [], "trade_records": []},
    "weapons.json": [],
    "armor.json": [],
}


def _write(root: Path, files: dict[str, Any]) -> None:
    for name, data in files.items():
        text = data if isinstance(data, str) else json.dumps(data)
        (root / name).write_text(text, encoding="utf-8")


# what a script does (soc_deeds_cmp)

BOSS_FLAG, STORY = soc_deeds_mod.soc_flags.SOC_FIRST + 3, "ScenarioFlag1"
MARK_0, MARK_1 = "sc_battle_won", "sc_after"
PARTY, STAIR, PRICE = 20001, ("map", FLOOR, 3, 3), 1000


def _rom(*commands: dict[str, Any]) -> dict[str, Any]:
    return {"offset": 0, "commands": [{"at": n, **c} for n, c in enumerate(commands)]}


def _set(flag: int, mode: int = 0) -> dict[str, Any]:
    return {"op": "set_flag", "bank": "soul_of_chaos", "flag": flag, "mode": mode}


def _does(op: str, *numbers: int, to: str = "", kind: str = "") -> dict[str, Any]:
    words = [to or kind, "", ""]
    if op == "Calc":
        words = [kind, "←", "imm"]
    return {"mnemonic": op, "operands": {"iValues": [*numbers], "sValues": words}}


EVENT = _rom(
    {
        "op": "check_flag",
        "bank": "soul_of_chaos",
        "flag": 3,
        "condition": "jump_if_set",
        "to": 5,
    },
    {"op": "battle", "battle": 1},
    _set(3),
    {"op": "give_item", "list": "event_items", "index": 0},
    {"op": "load_map", "map": FLOOR, "x": 3, "y": 3},
    {"op": "end"},
)
TALKED: dict[str, list[dict[str, Any]]] = {
    MARK_0: [
        _does("Branch", BOSS_FLAG, 1, 2, kind=STORY),
        _does("Encount", PARTY, to=MARK_1),
        _does("Nop"),
        _does("Exit"),
    ],
    MARK_1: [
        _does("SetFlag", BOSS_FLAG, kind=STORY),
        _does("GetItem", 53, 1),
        _does("SetFlag", soc_deeds_mod.soc_flags.HAVE_FIRST, kind=STORY),
        _does("ChangeMap", MAPS_FROM + FLOOR, 1),
        _does("Exit"),
    ],
}


def _parted(event: dict[str, Any], scripts: dict[str, Any]) -> list[str]:
    original = SimpleNamespace(
        own_lines={}, items={"event_items": [53], "trade_records": []}
    )
    place = Place(
        original=original, map=TOWN, formations={1: 7}, floors={FLOOR}, people=1
    )
    built = Built(
        script=scripts.get,
        line=lambda key: key,
        battle=lambda party, _: ("battle", party - PARTY + 7),
        content=lambda content, count: content,
        price=lambda group: PRICE + group,
        arrival=lambda number, point: ("map", number - MAPS_FROM, 3 * point, 3),
    )
    rom = SimpleNamespace(event=lambda _: event)
    faults = soc_deeds_cmp.parted(rom, built, MARK_0, TALK, place, {})
    return [what for _, what in faults]


def test_a_script_that_does_what_its_event_does_passes() -> None:
    assert _parted(EVENT, TALKED) == []


@pytest.mark.parametrize(
    ("script", "at", "operand", "value"),
    [
        (MARK_0, 0, 0, BOSS_FLAG + 1),  # asks for the next flag
        (MARK_0, 0, 1, 0),  # ... for the opposite
        (MARK_0, 1, 0, PARTY + 1),  # another party
        (MARK_1, 0, 0, BOSS_FLAG - 1),  # sets another flag
        (MARK_1, 1, 0, 54),  # gives another thing
        (MARK_1, 2, 0, BOSS_FLAG),  # holds another
        (MARK_1, 3, 0, MAPS_FROM + FLOOR + 1),  # leads to the next map
        (MARK_1, 3, 1, 2),  # ... to another point of it
    ],
)
def test_a_script_with_one_number_changed_is_named(
    script: str, at: int, operand: int, value: int
) -> None:
    scripts = copy.deepcopy(TALKED)
    scripts[script][at]["operands"]["iValues"][operand] = value
    assert len(_parted(EVENT, scripts)) == 1


@pytest.mark.parametrize("at", range(4))
def test_a_deed_left_out_is_named(at: int) -> None:
    scripts = copy.deepcopy(TALKED)
    scripts[MARK_1][at] = _does("Nop")
    assert len(_parted(EVENT, scripts)) == 1


def test_a_command_without_a_rule_is_a_fault_on_either_side() -> None:
    odd = {**TALKED, MARK_0: [_does("WarpAll"), *TALKED[MARK_0]]}
    assert "WarpAll" in _parted(EVENT, odd)[0]
    said = _parted(_rom({"op": "unknown_ee"}, {"op": "end"}), {MARK_0: [_does("Exit")]})
    assert "unknown_ee" in said[0]


def test_a_flag_cleared_is_not_a_flag_set() -> None:
    event = _rom(_set(3, mode=1), {"op": "end"})
    for value, named in ((0, 0), (1, 1)):
        clears = [_does("Calc", BOSS_FLAG, value, kind=STORY), _does("Exit")]
        assert len(_parted(event, {MARK_0: clears})) == named


def test_a_mark_the_start_up_may_make_is_still_not_cleared() -> None:
    theirs = [(soc_deeds.FREE, ("gone", 0)), ("end",)]
    for value, same in ((1, True), (0, False)):
        ours = [(soc_deeds.MARKS, (("gone", 0), value)), ("end",)]
        assert (soc_deeds.differ(theirs, ours) is None) is same


def test_an_event_is_followed_down_every_way_through_it() -> None:
    def run(world: soc_deeds.World) -> None:
        world.do("asks", world.read(("soc", 1)), world.answer())

    found = {tuple(did[0]) for _, (did,) in soc_deeds.ways(run)}
    assert found == {("asks", a, b) for a in (0, 1) for b in (0, 1)}


def test_people_stand_where_the_roms_do_who_run_their_event() -> None:
    """One from the map's list, one its start-up adds; the first walks a cell to the right in the event."""
    walks = {"op": "move_npc", "npc": 0, "direction": "right", "tiles": 1}
    added = {"op": "add_npc", "npc": 9, "event": TALK, "x": 5, "y": 5}
    listed = [{"event": TALK, "x": 1, "y": 1}]
    rom = SimpleNamespace(
        maps={TOWN: {"npcs": listed, "triggers": []}},
        start_up=lambda _: [added],
        event=lambda _: _rom(walks),
    )
    name = f"sc_soc_ev_{TALK:04x}_{TOWN:02x}"
    person = {"object_type": soc_deeds_who.PERSON}
    for cells, named in (
        ([(1, 1), (5, 5)], 0),
        ([(1, 1), (2, 1), (5, 5)], 0),
        ([(1, 1)], 1),  # nobody runs it where the start-up puts one
        ([(1, 1), (5, 5), (6, 5)], 1),  # someone else does too
    ):
        things = [SimpleNamespace(cell=c, values=person) for c in cells]
        assert len(list(soc_deeds_who._people(rom, {name: things}))) == named


# stairs, shops (soc_ways_cmp) and the numbers they go by (soc_numbers_cmp)


def _way_faults(**changed: Any) -> list[str]:
    values = {"object_type": soc_ways_cmp.DOOR, "map_id": 1, "point_id": 1}
    door = SimpleNamespace(
        map=MAPS_FROM + TOWN, cell=(5, 5), values=values, where="the door"
    )
    things = changed.get("things", [door])
    trigger = {"x": 5, "y": 5, "kind": "exit", "exit": 0}
    maps = {TOWN: {"triggers": [trigger]}}
    rom = SimpleNamespace(
        maps=maps,
        with_world=maps,
        ways=lambda number, cell: [Way((), STAIR)] if cell == (5, 5) else [],
    )
    mod = SimpleNamespace(
        things=[door],
        mod=changed["root"],
        of_type=lambda kind: [t for t in things if t.values["object_type"] == kind],
        arrival=lambda number, point: changed.get("leads", STAIR),
    )
    return [what for _, what in soc_ways_cmp.door_faults(rom, mod)]


def test_a_stair_is_held_to_where_the_roms_leads(tmp_path: Path) -> None:
    _write(tmp_path, {"script.csv": "id,script_name\n"})
    assert _way_faults(root=tmp_path) == []
    assert len(_way_faults(root=tmp_path, leads=("map", FLOOR, 3, 4))) == 1
    assert _way_faults(root=tmp_path, things=[]) == ["nothing leads away here"]


def test_the_stairs_come_out_where_the_roms_start_the_floor() -> None:
    floor = {"start_points": [{"x": 3, "y": 4}, {"x": 9, "y": 9}]}
    rom = SimpleNamespace(maps={FLOOR: {"floor": floor}, TOWN: {}})
    for cell, named in (((3, 4), 0), ((9, 9), 1), (None, 1)):
        mod = SimpleNamespace(point=lambda number, point, cell=cell: cell)
        assert len(list(soc_ways_cmp.stairs_faults(rom, mod))) == named


def test_the_games_own_world_map_keeps_what_it_had(tmp_path: Path) -> None:
    def thing(kind: int, x: int) -> dict[str, Any]:
        kept = [{"name": "object_type", "value": kind}]
        return {"x": 16 * x, "y": 0, "properties": kept}

    own = [thing(soc_ways_cmp.DOOR, 1), thing(soc_ways_cmp.KEEPER, 2)]
    file = tmp_path / soc_ways_cmp.WORLD_NAME / soc_ways_cmp.WORLD_FILE
    file.parent.mkdir()
    file.write_text(json.dumps({"layers": [{"objects": own}]}), encoding="utf-8")
    for built, named in (
        (own, 0),
        ([*own, thing(soc_ways_cmp.DOOR, 3)], 0),  # a way in: door_faults has it
        ([*own, thing(soc_ways_cmp.KEEPER, 3)], 1),
        (own[1:], 1),
    ):
        data = {"layers": [{"objects": built}]}
        things = list(objects_of(file, data, soc_ways_cmp.BUILT_WORLD))
        mod = SimpleNamespace(things=things)
        assert len(list(soc_ways_cmp.world_faults(mod, tmp_path))) == named


def _shop_faults(goods: list[str], price: str = "0", group: int = 20000) -> int:
    keeper = SimpleNamespace(
        map=MAPS_FROM + TOWN,
        cell=(2, 2),
        where="the keeper",
        values={"product_group_id": group},
    )
    rom = SimpleNamespace(
        shops={"shops": [{"index": 4, "goods": [2, 3]}]},
        dungeons={"dungeons": [{"floors": 5}]},
        maps={TOWN: {"shops": [{"x": 2, "y": 2, "shop": 4}], "npcs": []}},
        contents=SimpleNamespace(of=lambda good: (good, 1)),
    )
    rows = [
        {"content_id": g, "coefficient": price, "purchase_limit": "0"} for g in goods
    ]
    mod = SimpleNamespace(
        visits={},
        of_type=lambda kind: [keeper] if kind == soc_ways_cmp.KEEPER else [],
        products=lambda number: rows if number == 20000 else [],
    )
    return len(list(soc_ways_cmp.shop_faults(rom, mod)))


def test_a_shop_is_held_to_the_roms_goods_in_order() -> None:
    assert _shop_faults(["2", "3"]) == 0
    assert _shop_faults(["3", "2"]) == 1
    assert _shop_faults(["2", "3"], group=20001) == 1  # another shop's
    assert _shop_faults(["2", "3"], price="50") == 2  # each good


def test_a_row_with_other_numbers_than_the_roms_thing_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file, table, equal = soc_numbers_cmp.KINDS["item"]
    monkeypatch.setattr(soc_numbers_cmp, "KINDS", {"item": (file, table, equal)})
    monkeypatch.setattr(soc_numbers_cmp, "fought", lambda _: set())
    _write(tmp_path, {**LISTS, file: [{"id": 1, "price": 60, "sell_price": 30}]})
    for buy, named in (("60", 0), ("75", 1)):
        row = {"id": "2", "buy": buy, "sell": "30"}
        tables = {
            "content.csv": {2: {"type_id": "1", "type_value": "2"}},
            "item.csv": {2: row},
        }
        faults = soc_numbers_cmp.thing_faults(tmp_path, tables, Counter())
        assert len(list(faults)) == named


def test_a_monster_of_the_mods_beside_the_games_own_is_held_too() -> None:
    contents, own = SimpleNamespace(), {"id": "1"}
    added = {"id": str(soc_numbers_cmp.wires.ADDED)}
    rows = {1: own, soc_numbers_cmp.wires.ADDED: added}
    found = soc_numbers_cmp.rows_of("monster", 0, contents, {"monster.csv": rows})
    assert found == [own, added]


def test_a_key_item_said_to_be_a_weapon_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(soc_numbers_cmp, "KINDS", {})
    monkeypatch.setattr(soc_numbers_cmp, "fought", lambda _: set())
    key = {"event_items": [{"type": "key_item", "id": 9}], "trade_records": []}
    _write(tmp_path, {**LISTS, "event_items.json": key})
    for kind, named in (("1", 0), ("2", 1)):
        tables = {"content.csv": {53: {"id": "53", "type_id": kind}}}
        faults = soc_numbers_cmp.thing_faults(tmp_path, tables, Counter())
        assert len(list(faults)) == named


def test_a_build_is_not_compared_with_another_rom(tmp_path: Path) -> None:
    rom = tmp_path / "x.gba"
    rom.write_bytes(b"rom")
    _write(tmp_path, {"manifest.json": {"source": {"sha1": "0" * 40}}})
    with pytest.raises(ValueError, match="is not the extract"):
        soc_build.with_the_rom(rom, tmp_path, tmp_path)


def _fiends_event() -> list[dict[str, Any]]:
    fade = {"op": "fade", "mode": 2, "timer": 1, "what": 0xFFFF, "amount": 32}
    dim = {**fade, "mode": 0, "what": 0xFF, "amount": 16}
    tremor = [
        {"op": "set_repeat", "count": 2},
        {"op": "move_party"},
        {"op": "wait_for_party"},
        {"op": "music", "mode": 0, "id": 0x77},
        {"op": "repeat", "counter": 1, "to": 0},
    ]
    scene = [
        {"op": "load_map", "x": 11, "y": 8},
        {"op": "show_leader", "visible": False},
        {"op": "unknown_08", "bytes": [0, 252, 8, 0, 255, 255]},
        *tremor,
        {"op": "move_npc", "npc": 0, "tiles": 2, "speed": 4, "direction": "right"},
        {"op": "unknown_21", "bytes": [1, 4]},
        {"op": "delay", "frames": 60},
        {"op": "set_npc_frame", "npc": 0, "frame": 2},
        {"op": "music", "mode": 0, "id": 142},
        {"op": "unknown_23", "bytes": [255, 0, 8, 0, 240, 255, 180, 0, 136, 1]},
        {"op": "delay", "frames": 60},
        fade,
        {**fade, "mode": 3},
        dim,
        {"op": "unknown_68", "bytes": [2, 1]},
        {**dim, "mode": 1, "amount": 32},
        {"op": "load_map", "x": 13, "y": 29},
    ]
    return [{"at": k, "size": 1, **c} for k, c in enumerate(scene)]


def _drop(name: str, nth: int = 0) -> Any:
    def change(scene: list[dict[str, Any]]) -> None:
        found = [m for m in scene if m["mnemonic"] == name]
        found[nth]["mnemonic"] = "Nop"

    return change


def _hide_at_once(scene: list[dict[str, Any]]) -> None:
    """The statue gone as the ground stills, in place of its flicker (0.1.5's first build)."""
    next(m for m in scene if m["operands"]["sValues"][:1] == ["SocFlicker"])[
        "mnemonic"
    ] = "Hide"


def _look_down(scene: list[dict[str, Any]]) -> None:
    """After its hop the walker turns the wrong way."""
    look = next(m for m in scene if m["mnemonic"] == "LookAt")
    look["operands"]["iValues"][0] = 2


def _hop_turned(scene: list[dict[str, Any]]) -> None:
    """The whole hop, its pictures too, the wrong way."""
    _look_down(scene)
    for m in [m for m in scene if m["mnemonic"] == "Move"][:2]:
        m["operands"]["sValues"] = ["Default"]


def _light_elsewhere(scene: list[dict[str, Any]]) -> None:
    lit = next(m for m in scene if m["operands"]["iValues"][:2] == [11, 6])
    lit["operands"]["iValues"][0] = 12


def _statue_gone_in_a_tremor(scene: list[dict[str, Any]]) -> None:
    """In place of a tremor's second wait."""
    shakes = [k for k, m in enumerate(scene) if m["mnemonic"] == "PlaySE"]
    first = next(k for k in shakes if scene[k]["operands"]["iValues"][0] == 102)
    scene[first + 1]["mnemonic"] = "Hide"


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (None, None),
        (_hide_at_once, "is statue Hide, not statue 4"),
        (_drop("Hide", 1), "is light None, not light 20"),
        (_drop("Move"), "is shake 2 None, not shake 2 right"),
        (_look_down, "is shake 2 None, not shake 2 right"),
        (_hop_turned, "is shake 2 down, not shake 2 right"),
        (_drop("FadeOut"), "is from white 8, not to white 8"),
        (_drop("Wait", 2), "not still 60"),
        (_light_elsewhere, "is light elsewhere, not light 20"),
        (_statue_gone_in_a_tremor, "is statue Hide, not"),
        ("solid", "does not flicker"),
        ("filtered", "cuts the light"),
    ],
)
def test_a_fiends_scene_is_held_to_its_event_step_by_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: Any, said: str | None
) -> None:
    """Where it plays and comes back to, and everything that is seen on the way."""
    cmp = soc_deeds_fiends
    room, commands = cmp.soc_fiends.ROOMS[0], _fiends_event()
    monkeypatch.setattr(cmp, "fiend_scenes", lambda _: {"78": commands})
    monkeypatch.setattr(cmp.soc_fiends, "ROOMS", (room,))
    scene = cmp.soc_fiends.translate(commands, "", (11, 6), (room.map_id, 90), "")
    ids = {
        cmp.soc_fiends.STATUE_REF: 16,
        cmp.soc_fiends.WITNESS_REF: 10,
        cmp.kinds.WARP_EFFECT_REF: 11,
        cmp.kinds.BALLOON_REF: 12,
    }
    for m in scene["Mnemonics"]:
        ints = m["operands"]["iValues"]
        if m["mnemonic"] == "SetPuppet":
            ints[1] = ids.get(ints[1], ints[1])

    def thing(x: int, y: int, **values: int) -> dict[str, Any]:
        props = [{"name": k, "value": v} for k, v in values.items()]
        return {"x": x * 16, "y": y * 16, "properties": props}

    lit = change == "filtered"
    point = thing(13, 29, object_type=cmp.POINT, object_id=90)
    there = [
        thing(8, 13, entity_id=10, asset_id=69),
        thing(-3, 39, entity_id=11, asset_id=180, object_type=11, affected=lit),
        thing(-3, 0, entity_id=12, asset_id=20135),
    ]
    statue = thing(11, 6, entity_id=16, asset_id=20002)
    fiends, entrance = tmp_path / room.name, tmp_path / "entrance"
    fiends.mkdir()
    entrance.mkdir()
    sent = _does("ChangeMap", MAPS_FROM + 0x78, 4, to="sc_soc_fiend_78")
    _write(
        fiends,
        {
            f"{room.script}.json": {"Mnemonics": [sent]},
            "entity_default.json": {"layers": [{"objects": [point]}]},
        },
    )
    _write(
        entrance,
        {
            "entity_default.json": {"layers": [{"objects": there}]},
            f"{cmp.LOCKED}.json": {"layers": [{"objects": [statue]}]},
        },
    )
    clip = cmp.soc_statues.flicker({"animation": [{"frames": [{"alpha": 1.0}]}]})
    if change == "solid":
        clip["frames"][1]["alpha"] = 1.0
    sprite = tmp_path / "MO_FF1_N150_C00"
    sprite.mkdir()
    _write(sprite, {"anim_info.json": {"animation": [clip]}})
    (tmp_path / "mapobject.csv").write_text(
        "id,asset_name\n20002,mo_ff1_n150_c00\n", encoding="utf-8"
    )
    mod = SimpleNamespace(
        mod=tmp_path,
        script=lambda _: scene["Mnemonics"],
        point=lambda _map, _at: (11, 8),
        paths={"sc_soc_fiend_78": entrance / "sc_soc_fiend_78.json"},
    )
    rom = SimpleNamespace(
        rom=None,
        maps={0x78: {"npcs": [{"x": 8, "y": 13, "facing": 2}, {"x": 11, "y": 6}]}},
    )
    if callable(change):
        change(scene["Mnemonics"])
    faults = [fault for _, fault in cmp.fiend_faults(rom, mod)]
    if said is None:
        assert faults == []
        point["x"] = 0
        _write(fiends, {"entity_default.json": {"layers": [{"objects": [point]}]}})
        assert "comes back to" in next(cmp.fiend_faults(rom, mod))[1]
    else:
        assert len(faults) == 1 and said in faults[0]
