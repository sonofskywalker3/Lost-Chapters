"""The checks that hold a built Soul of Chaos to the original kind by kind (soc_tally and the soc_*_cmp that use it)."""

from __future__ import annotations

import hashlib
import json
import struct
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import soc_fights_cmp
import soc_flags
import soc_floor_cmp
import soc_gear_cmp
import soc_hand_cmp
import soc_lists_cmp
import soc_locks_cmp
import soc_monsters_cmp
import soc_package_cmp
import soc_pairs
import soc_people_cmp
import soc_people_looks
import soc_startup
import soc_startup_cmp
import soc_sweep_maps
import soc_told_cmp
import soc_told_gear_cmp
import soc_told_tasks_cmp
from legacy.common.binary import Rom
from soc_tally import Tally

STORY = "ScenarioFlag1"


def _write(path: Path, data: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data)
    path.write_text(text, encoding="utf-8")
    return path


def _does(op: str, *numbers: int, word: str = "") -> dict[str, Any]:
    return {"mnemonic": op, "operands": {"iValues": [*numbers], "sValues": [word]}}


# what a check compared


def test_a_kind_that_was_never_met_is_a_fault() -> None:
    tally = Tally("doors", "people")
    assert tally.hold("doors", "here", 1, 1)
    assert not tally.hold("doors", "there", 2, 1)
    faults, said = tally.result()
    assert [where for where, _ in faults] == ["people", "there"]
    assert said == "2 doors, 0 people"


# the dungeons' doors and FF1 PR's own scripts (soc_locks_cmp)

THEIRS = [
    _does("Call", 3),
    _does("SetFlag", 21, word=STORY),
    _does("Exit"),
    _does("Hide"),
]
LEAVES = [_does("FadeOut", 255), _does("ChangeMap", 900, 3)]


@pytest.mark.parametrize(
    ("copy", "lost", "added"),
    [
        (THEIRS, 0, 0),
        ([_does("Call", 5), THEIRS[1], *LEAVES, *THEIRS[2:]], 0, 2),
        ([THEIRS[0], _does("Nop", 21, word=STORY), *THEIRS[2:]], 1, 1),
        ([THEIRS[0], _does("SetFlag", 23, word=STORY), *THEIRS[2:]], 1, 1),
        (THEIRS[:-1], 1, 0),
    ],
)
def test_a_copied_script_keeps_what_it_did(
    copy: list[dict[str, Any]], lost: int, added: int
) -> None:
    gone, more = soc_locks_cmp.lost_and_added(THEIRS, copy)
    assert (len(gone), len(more)) == (lost, added)


@pytest.mark.parametrize(
    ("to", "right"), [(0, 0), (1, 1), (2, 1), (3, 1), (4, 0), (99, 0)]
)
def test_a_copied_scripts_jumps_lead_where_they_did(to: int, right: int) -> None:
    own = [_does("Call", 1), *THEIRS[1:]]  # to its Exit, or to what was added before it
    copy = [_does("Call", to), THEIRS[1], *LEAVES, *THEIRS[2:]]
    assert len(soc_locks_cmp.led_astray(own, copy)) == 1 - right


def test_a_lock_is_told_by_the_flag_before_it() -> None:
    lock = _does("SetEntities", word=soc_locks_cmp.LOCK)
    assert soc_locks_cmp.locked_until(
        [_does("Branch", 21, 1, 9, word=STORY), lock]
    ) == [(21, 1)]
    assert soc_locks_cmp.locked_until([_does("Nop"), lock]) == [(-1, 0)]


# what stands on a floor as the party comes in (soc_startup_cmp)


def _command(at: int, op: str, **given: Any) -> dict[str, Any]:
    return {"at": at, "op": op, **given}


ON = {"bank": "soul_of_chaos", "condition": "jump_if_set"}
START_UP = [
    _command(0, "check_flag", flag=3, to=2, **ON),
    _command(1, "end"),
    _command(2, "npc_update", npc=0, action=soc_startup.HIDDEN),
    _command(3, "remove_trigger", event=9001),
    _command(4, "end"),
]
FLOOR = {
    "npcs": [{"x": 4, "y": 5, "event": 9000}, {"x": 7, "y": 5, "event": 0}],
    "triggers": [
        {"kind": "event", "type": "trigger", "x": 1, "y": 2, "event": 9001},
        {"kind": "block", "type": "object", "x": 3, "y": 3},
        {"kind": "block", "type": "trigger", "x": 3, "y": 4},
    ],
}


@pytest.mark.parametrize("flag", [0, 1])
def test_a_start_up_takes_away_who_its_flag_says(flag: int) -> None:
    ran = soc_startup.rom_stands(FLOOR, START_UP, {("soc", 3): flag})
    assert ran is not None
    gone = {("person", (4, 5)), ("event", 9001, (1, 2))}
    stays = {("person", (7, 5)), ("barred", (3, 3))}
    assert ran[0] == (stays if flag else stays | gone)


def _script(*does: dict[str, Any]) -> dict[str, Any]:
    return {"Mnemonics": [*does]}


@pytest.fixture
def built(tmp_path: Path) -> soc_startup.BuiltMap:
    folder = tmp_path / "Map_1_1"
    flag = soc_flags.SOC_FIRST + 3
    person = {"object_type": soc_startup.PERSON, "asset_id": 5, "entity_id": 9}
    values = [{"name": k, "type": "int", "value": v} for k, v in person.items()]
    thing = {
        "id": 1,
        "name": "one",
        "gid": 7,
        "x": 64,
        "y": 96,
        "width": 16,
        "height": 16,
    }
    layer = {"name": "Ground", "objects": [thing | {"properties": values}]}
    _write(folder / "entity_default.json", {"layers": [layer]})
    _write(folder / "collision.json", {"layers": [{"width": 2, "data": [0, 1]}]})
    _write(
        folder / "sc_map_1_1.json",
        _script(
            _does("Branch", flag, 0, 2, word=STORY),
            _does("SetPuppet", 0, 9, 4),
            _does("ExecPuppet"),
            _does("Exit"),
            _does("Nop"),
            _does("Hide"),
        ),
    )
    return soc_startup.BuiltMap(folder, {}, {})


@pytest.mark.parametrize(
    ("solid", "there"), [(True, {("barred", (4, 5))}), (False, set())]
)
def test_only_a_solid_thing_bars_the_way(
    built: soc_startup.BuiltMap, solid: bool, there: set[Any]
) -> None:
    thing = built.sets[soc_startup.FIRST_FILE][0]
    thing.values.update(object_type=soc_startup.BLOCK, collision=solid)
    assert set(built._stand(thing)) == there


@pytest.mark.parametrize(("flag", "there"), [(0, {("person", (4, 5))}), (1, set())])
def test_a_built_start_up_is_run(
    built: soc_startup.BuiltMap, flag: int, there: set[Any]
) -> None:
    stands, _ = built.run({soc_flags.SOC_FIRST + 3: flag})
    assert stands == there


def test_many_people_are_tried_one_by_one() -> None:
    many = [("gone", n) for n in range(20)]
    tried = list(soc_startup_cmp.cases([*many, ("soc", 1)]))
    pairs = len(many) * (len(many) - 1) // 2
    assert len(tried) == 2 * (2 + 2 * len(many) + pairs)
    assert len(list(soc_startup_cmp.cases(many[:3]))) == 2**3


# who the people are and how they walk (soc_people_cmp)


def test_the_rom_s_people_wherever_a_start_up_puts_them() -> None:
    who = {"x": 1, "y": 2, "sprite": 41, "speed": 1, "facing": 0, "event": 0}
    floor = {"npcs": [who, who | {"x": 5, "event": 9000, "facing": 3}]}
    code = [
        _command(0, "change_npc_sprite", event=9001, sprite=42),
        _command(1, "change_npc_sprite", event=9000, sprite=7),
        _command(2, "place_npc", npc=1, x=6, y=6, direction=2),
        _command(3, soc_people_cmp.BEAT, bytes=[0, 2, 1, 2, 4, 2]),
    ]
    got = [
        (p.cell, p.sprite, p.facing, p.box) for p in soc_people_cmp.people(floor, code)
    ]
    beat = (1, 2, 4, 2)
    assert got == [
        # an event nobody of the floor holds is dealt to whoever has none
        *[((1, 2), sprite, 0, beat) for sprite in (41, 42)],
        *[((5, 2), 41, 3, None), ((6, 6), 41, 2, None)],
        *[((5, 2), 7, 3, None), ((6, 6), 7, 2, None)],
    ]


def test_the_rom_s_paces_lie_behind_its_rests() -> None:
    steps = tuple(range(9))
    data = b"\1\2" + struct.pack("<18H", *soc_people_cmp.RESTS, *steps) + b"\0\0"
    assert soc_people_cmp.pace_tables(Rom(data))[0] == steps
    with pytest.raises(ValueError, match="walking times"):
        soc_people_cmp.pace_tables(Rom(data * 2))


@pytest.mark.parametrize(
    ("walls", "told", "faults"),
    [
        ([0, 0, 1, 0], {}, 0),  # the built map's own wall stops them
        ([0, 0, 0, 0], {"shut": [[2, 0]]}, 0),  # a world has none: the plugin does
        ([0, 0, 0, 0], {}, 1),
        ([0, 1, 1, 0], {}, 1),  # shut in
    ],
)
def test_somebody_wanders_as_far_as_the_rom_lets_them(
    walls: list[int], told: dict[str, Any], faults: int
) -> None:
    check = object.__new__(soc_people_cmp.Check)
    check.tally, check.paces = Tally(), {"781": told}
    built = _floor({UPPER: walls})
    built.things.append(
        soc_sweep_maps.Thing(
            *("entity_default", 0, 7, "", soc_sweep_maps.PERSON, 0), UPPER, (0, 0)
        )
    )
    room = ROOM | {"collision": [0, 0, 15, 0], "tiles": [99] * 4}
    check.floors, check.walked = SimpleNamespace(maps={1: room}), {1: built}
    one = soc_people_cmp.Built((0, 0), {"entity_id": 7}, None)
    check._reach("here", 1, one, (0, 0, 3, 0))
    assert len(check.tally.faults) == faults


@pytest.mark.parametrize("sure", [True, False])
def test_a_map_of_both_games_is_told_by_its_people(sure: bool) -> None:
    people = dict.fromkeys([(1, 1), (2, 5), (4, 4)])
    theirs = {(x + 3, y + 1): None for x, y in people}
    maps: Any = {"Map_1": {(9, 9): None} if sure else theirs, "Map_2": theirs}
    found = ("Map_2", (3, 1)) if sure else None
    assert soc_people_looks.partner(people, maps) == found


# what the plugin is told (soc_told_cmp, soc_told_tasks_cmp)


def test_a_chest_with_an_event_stands_in_the_stage_that_keeps_it() -> None:
    code = [
        _command(0, "unknown_a2", targets=[4, 8, 12]),
        _command(4, "remove_trigger", event=7),
        _command(8, "remove_trigger", event=6),
        _command(12, "remove_trigger", event=7),
    ]
    assert soc_told_tasks_cmp._stages_kept(code, 7) == [1]
    assert soc_told_tasks_cmp._stages_kept(code[1:], 7) == []


def test_a_warp_leads_where_its_number_says() -> None:
    code = [
        _command(0, "check_flag", flag=0),
        _command(1, "jump", to=4),
        _command(2, "check_flag", flag=1),
        _command(3, "jump", to=5),
        _command(4, "load_map", x=1, y=2),
        _command(5, "load_map", x=3, y=4),
    ]
    assert soc_told_cmp._by_way(code) == {0: (1, 2), 1: (3, 4)}


# the ROM's words and FF1 PR's numbers (soc_pairs, soc_gear_cmp, soc_monsters_cmp)


def test_a_word_and_a_number_that_go_together() -> None:
    samples = [({"fire"}, {1}), ({"fire", "ice"}, {1, 2}), ({"ice"}, {2}), (set(), {1})]
    assert soc_pairs.likeness("ice", 2, samples) == 1.0
    assert soc_pairs.likeness("fire", 1, samples) == pytest.approx(2 / 3)
    assert soc_pairs.likeness("mind", 5, samples) == 0.0


class _Groups:
    """Stands for soc_pairs.Pairs: a group's number is its one member's."""

    def members(self, _name: str, group: str) -> set[tuple[int, int]]:
        return {(int(group), 1)} if int(group) else set()

    def numbers(self, name: str, group: str) -> set[int]:
        return {n for n, _ in self.members(name, group)}


@pytest.mark.parametrize(("column", "value"), [("effective_species", 7), (None, 0)])
def test_a_weapon_slays_what_the_rom_s_does(column: str | None, value: int) -> None:
    gear = object.__new__(soc_gear_cmp.Gear)
    gear.pairs, gear.tally = _Groups(), Tally()
    row = dict.fromkeys(("effective_species", "attribute_id", *soc_gear_cmp.PLAIN), "0")
    rom = {"strong_against": ["dragon"], "element": []}
    gear.blow("a sword", rom, row | ({column: str(value)} if column else {}))
    assert bool(gear.tally.faults) == (column is None)


@pytest.mark.parametrize(
    ("skill", "picture", "said"),
    [
        (93, "20004", None),
        (93, "66", "sea, not ef_ff0_gazestone"),  # and its base's in the ROM is 70
        (99, "32", None),
        (99, "70", "ef_ff0_gazestone, not ef_ff0_firaga"),
        (98, "20002", None),
        (98, "58", "no attack's effect"),  # Banish itself hides who lives through it
        (98, "20001", "['colours'], not ['walk', 'without']"),
        (101, "49", "changes FF1 PR's own picture 49"),
        (110, "70", "no line in LOOKS"),
        (86, "70", None),  # FF1 PR's own skill with the ROM's accuracy
        (86, "66", "66, not 70"),
        (86, "87", "no attack's effect"),  # its name says it is an ailment's
        (86, "85", "no attack's effect"),  # a condition has it
    ],
)
def test_an_added_ability_has_the_picture_that_was_looked_at(
    skill: int, picture: str, said: str | None
) -> None:
    monsters = object.__new__(soc_monsters_cmp.Monsters)
    monsters.tally = Tally()
    how = {"mode": 3, "script_offset": 1, "art_offset": 5, "palette_offset": 6}
    new = {"id": skill, "added_by_extra_content": skill != 86}
    new["animation"] = how | ({} if skill == 93 else {"script_offset": skill})
    monsters.spells = {67: {"id": 67, "animation": how}, skill: new}
    names = {
        32: "ef_ff0_firaga",
        49: "ef_ff0_scourge",
        58: "ef_ff0_banish",
        66: "sea",
        85: "mist",
    }
    names |= {70: "ef_ff0_gazestone", 87: "ef_ff0_statpoison"}
    names |= {20001: "ef_ff0_banish", 20002: "ef_ff0_banish", 20004: names[70]}
    monsters.tables = {
        "ability.csv": {n: {"battle_effect_asset_id": "70"} for n in (71, 90)},
        "battle_effect_asset.csv": {n: {"asset_name": s} for n, s in names.items()},
        "condition.csv": {5: {"battle_effect_asset_id": "85"}},
    }
    monsters.hits = {"20001": {"colours": 1}, "20002": {"walk": 1, "without": 1}}
    monsters.hits["20004"] = dict.fromkeys(("colours", "field", "with"), 1)
    monsters.hits["49"] = dict.fromkeys(("colours", "untinted", "with", "without"), 1)
    monsters.picture("it", new, {"battle_effect_asset_id": picture})
    faults = [what for _, what in monsters.tally.faults]
    assert any(said in what for what in faults) if said else not faults


class _Fang(_Groups):
    """One item of the ROM's, which casts FF1 PR's 25; none of FF1 PR's own items has its function."""

    tables: ClassVar = {
        "item.csv": {
            31: {"battle_function_group_id": "56"},
            20021: {"battle_function_group_id": "10", "standard_value": "30"},
        }
    }

    def added(self, _kind: str) -> list[tuple[dict[str, Any], dict[str, str]]]:
        return [({"field_effect": "cast_spell", "battle_spell": 21}, {"id": "20021"})]

    def row(self, _kind: str, _number: int) -> dict[str, str]:
        return {"id": "25"}


@pytest.mark.parametrize(
    ("told", "function", "faults"),
    [
        ({"20021": 25}, "0", 0),
        ({"20021": 26}, "0", 1),
        ({}, "0", 2),
        ({"20021": 25}, "10", 1),  # it would stop a battle where the plugin cannot help
        ({"20021": 25}, None, 1),
    ],
)
def test_an_item_that_casts_is_told_its_spell(
    told: dict[str, int], function: str | None, faults: int
) -> None:
    gear = object.__new__(soc_told_gear_cmp.ToldGear)
    gear.pairs, gear.tally, gear.items = _Fang(), Tally(), {"casts": told}
    row = _Fang.tables["item.csv"][20021]
    gear.without = (
        {20021: {**row, "battle_function_group_id": function}} if function else {}
    )
    gear.casts()
    assert len(gear.tally.faults) == faults


# battles (soc_fights_cmp)


def test_a_worlds_steps_are_those_of_the_ground_most_of_it_has(tmp_path: Path) -> None:
    (tmp_path / "maps").mkdir()
    ground = {"terrain": [2, 2, 2, 7, 7, 99], "collision": [15, 15, 0, 0, 0, 0]}
    (tmp_path / "maps/95.json").write_text(json.dumps(ground), encoding="utf-8")
    held = object.__new__(soc_fights_cmp.Fights)
    held.gba = tmp_path
    held.odds = {
        "terrain_classes": {"2": 0, "7": 3},
        "terrain_rates": {"0": [1], "3": [4]},
    }
    assert held.world_odds(0x95) == [4]


def test_the_steps_to_a_battle() -> None:
    assert soc_fights_cmp.steps([1], 2) == pytest.approx(2)
    assert soc_fights_cmp.steps([0, 0, 1], 1) == pytest.approx(3)


def test_only_the_places_a_party_takes_count() -> None:
    row = {
        f"monster{n}{end}": "0"
        for n in soc_fights_cmp.SLOT_TABLES
        for end in ("", *(f"_{p}" for p in soc_fights_cmp.PLACES))
    }
    assert not soc_fights_cmp.standing(row)
    first = f"monster{min(soc_fights_cmp.SLOT_TABLES)}"
    alone = soc_fights_cmp.standing(row | {first: "5"})
    assert len(alone) == 1
    moved = row | {first: "5", f"{first}_{soc_fights_cmp.PLACES[0]}": "9"}
    assert soc_fights_cmp.standing(moved) != alone


@pytest.mark.parametrize(
    ("monster", "tip", "right"),
    [
        (0x81, (18, 17), True),
        (0x81, (0, 17), False),  # off the body, whatever a row beside it has
        (0x81, (18, 40), False),  # not level with the body
        (0x8F, (107, 63), True),  # the train, before its nose
        (0x8F, (102, 63), False),  # on it
        (0x8F, (-2, 57), False),
        (146, (16, 19), True),  # where the game has it on the same drawing
        (146, (18, 17), False),  # at the body, and not there
    ],
)
def test_a_hand_away_from_the_body_is_a_fault(
    monster: int, tip: tuple[int, int], right: bool
) -> None:
    body = Image.new("L", (48, 48))
    body.paste(255, (20, 0, 48, 40))
    body.putpixel((1, 18), 255)
    hands = object.__new__(soc_hand_cmp.Hands)
    hands.tally = Tally()
    hands.at("it", {"id": monster}, tip, body, 0)
    assert bool(hands.tally.faults) != right


@pytest.mark.parametrize(
    ("size", "drawn", "body", "down", "right"),
    [
        ((112, 120), (0, 5, 112, 110), (0, 5, 112, 109), 6, True),  # its feet
        ((112, 120), (0, 5, 112, 110), (0, 5, 112, 109), 7, False),
        ((112, 120), (0, 5, 112, 110), (0, 5, 112, 109), 0, False),
        ((112, 120), (0, 5, 112, 117), (0, 5, 112, 109), 3, True),  # its shadow first
        ((112, 120), (0, 5, 112, 120), (0, 5, 112, 118), 0, True),  # no room left
        ((112, 120), (0, 0, 112, 90), (0, 0, 112, 90), 0, True),  # hangs from the top
        ((112, 120), (0, 0, 112, 90), (0, 0, 112, 90), 9, False),
        ((48, 48), (0, 5, 48, 40), (0, 5, 48, 40), 0, True),  # no boss
        ((48, 48), (0, 5, 48, 40), (0, 5, 48, 40), 3, False),
    ],
)
def test_a_boss_picture_is_moved_down_to_the_ground_and_no_other(
    size: tuple[int, int], drawn: Any, body: Any, down: int, right: bool
) -> None:
    assert soc_hand_cmp.stands(size, drawn, body, down) == right


def test_what_a_monsters_two_pictures_have_to_show() -> None:
    whole, bare = (Image.new("RGBA", (4, 3)) for _ in range(2))
    red, green, ground = (200, 0, 0, 255), (0, 200, 0, 255), (33, 33, 33, 255)
    for picture in (whole, bare):
        picture.putpixel((0, 0), green)
        picture.putpixel((1, 0), red)
    whole.putpixel((0, 1), ground)
    whole.putpixel((2, 1), ground)
    dark = soc_hand_cmp.SHADOW
    assert soc_hand_cmp.expected(whole, bare, 1, edge=False) == (
        {(0, 1): green, (1, 1): red},
        {(0, 2): dark, (2, 2): dark},
    )
    assert soc_hand_cmp.expected(whole, bare, 0, edge=True) == (
        {(0, 0): green, (1, 0): green, (2, 0): red},
        {(0, 1): dark, (1, 1): dark, (3, 1): dark},
    )


def test_a_monster_without_its_second_picture_is_a_fault(tmp_path: Path) -> None:
    hands = object.__new__(soc_hand_cmp.Hands)
    hands.tally, hands.mod, body = Tally(), tmp_path, "a/G_C00"
    hands.tables = {
        "monster.csv": {7: {"monster_asset_id": "3"}},
        "monster_asset.csv": {3: {"group_name": "g"}},
    }
    for path in (f"g/{body}.png", "packs/none.png"):
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGBA", (2, 2)).save(file)
        file.with_suffix(".spritedata").write_text("placed")
    number = hashlib.sha256((tmp_path / f"g/{body}.png").read_bytes()).hexdigest()
    said = {"group": "g", "body": body, "body_sha256": number, "shadow": "a/G_Shadow"}
    said |= {"shadow_sha256": number, "empty": "packs/none.png"}
    (tmp_path / "packs/pictures.json").write_text(json.dumps([said]))
    hands.told("it", 7)
    assert [where for where, _ in hands.tally.faults] == ["it, Shadow", "it, none"]


def test_a_cut_off_picture_comes_in_from_the_screens_edge() -> None:
    x = f"monster8_{soc_fights_cmp.PLACES[0]}"
    empty = {f"monster{n}": "0" for n in soc_fights_cmp.SLOT_TABLES}
    held = object.__new__(soc_fights_cmp.Fights)
    held.tally, held.numbers = Tally(), {soc_fights_cmp.CUT_OFF: 20143}
    held.own = [empty | {"monster8": "1", x: own} for own in ("45", "25")]
    train = empty | {"monster8": "20143"}
    other = empty | {"monster8": "7", x: "3"}
    assert held.at_the_edge(other, "party 1") == [other]
    stood = held.at_the_edge(train | {x: "-26"}, "party 2")
    assert [row[x] for row in stood] == ["25", "45"]
    assert not held.tally.faults
    for shown in ("45", "-25", "-27", "-30"):
        held.at_the_edge(train | {x: shown}, "party 3")
    assert len(held.tally.faults) == 4


# the floors (soc_floor_cmp)

ROOM = {  # four cells in a row, a wall right of the second
    "id": 0x80,
    "width": 4,
    "height": 1,
    "collision": [0, 1, 0, 0],
    "tiles": [5, 5, 5, 6],
    "terrain": [0, soc_floor_cmp.HURTS, 0, 0],
    "tileset": "tilesets/13.json",
    "layers": [{"tiles": [5, 5, 5, 5]}],
    "npcs": [],
    "triggers": [],
    "exits": [],
}
OPEN, WALL_RIGHT = 0, 3
UPPER, BOTTOM = "UpperObject", "BottomObject"


def _floor(layers: dict[str, list[int]], switch: int | None = None) -> Any:
    m = soc_sweep_maps.Map(1, "here", "", 4, 1, layers)
    if switch is not None:
        m.things.append(
            soc_sweep_maps.Thing(
                *("entity_default", 0, 0, "", soc_sweep_maps.SWITCH, 0),
                *(UPPER, (switch, 0)),
                to_layer=BOTTOM,
            )
        )
    return m


@pytest.mark.parametrize(
    ("layers", "switch", "same"),
    [
        ({UPPER: [OPEN, WALL_RIGHT, OPEN, OPEN]}, None, True),
        ({UPPER: [OPEN, OPEN, OPEN, OPEN]}, None, False),
        ({UPPER: [OPEN, 1, 1, 1], BOTTOM: [1, WALL_RIGHT, 1, 1]}, None, False),
        ({UPPER: [OPEN, OPEN, 1, 1], BOTTOM: [OPEN, OPEN, 1, 1]}, 1, True),
    ],
)
def test_the_party_takes_the_rom_s_steps(
    layers: dict[str, list[int]], switch: int | None, same: bool
) -> None:
    rom = soc_floor_cmp.rom_steps(ROOM, [(0, 0)], set(), frozenset())
    assert rom == {((0, 0), "right"), ((1, 0), "left")}
    got = soc_floor_cmp.built_steps(
        _floor(layers, switch), [(UPPER, (0, 0))], frozenset()
    )
    assert (got == rom) == same


@pytest.mark.parametrize(("switch", "stuck"), [(1, 0), (None, 1)])
def test_a_layer_the_party_cannot_leave_is_a_fault(
    switch: int | None, stuck: int
) -> None:
    """Below, the whole room is walked; above, only its first two cells are, up to the switch."""
    solid = soc_sweep_maps.SOLID
    m = _floor({UPPER: [OPEN, OPEN, solid, solid], BOTTOM: [OPEN] * 4}, switch)
    m.things += [
        soc_sweep_maps.Thing(
            *("entity_default", 0, 0, "", soc_sweep_maps.ARRIVAL, n, layer, (0, 0))
        )
        for n, layer in enumerate((UPPER, BOTTOM))
    ]
    floors = object.__new__(soc_floor_cmp.Floors)
    floors.tally, floors.steps = Tally(), 0
    floors.walk(ROOM | {"collision": [0] * 4}, m, "here")
    assert len(floors.tally.faults) == stuck


def test_a_way_out_is_not_walked_past_but_for_the_one_it_starts_on() -> None:
    room = ROOM | {"collision": [0] * 4}
    ends = frozenset({(1, 0)})
    past = {((0, 0), "right")}
    assert soc_floor_cmp.rom_steps(room, [(0, 0)], set(), ends) == past
    assert ((1, 0), "right") in soc_floor_cmp.rom_steps(room, [(1, 0)], set(), ends)


def test_ground_that_hurts_is_the_rom_s_lava() -> None:
    assert soc_floor_cmp.hurting(ROOM) == [0, 1, 0, 0]
    assert not any(soc_floor_cmp.hurting(ROOM | {"tileset": "tilesets/46.json"}))


@pytest.mark.parametrize(
    ("last", "chest", "faults"), [(30, None, 0), (17, None, 1), (17, 3, 0)]
)
def test_a_cell_drawn_unlike_its_tile_s_others(
    last: int, chest: int | None, faults: int
) -> None:
    floors = object.__new__(soc_floor_cmp.Floors)
    floors.tally, floors.unheld = Tally(), 0
    chests = [] if chest is None else [{"x": chest, "y": 0}]
    floors.pictures(ROOM | {"chests": chests}, {"Ground": [30, 30, 30, last]}, "here")
    assert len(floors.tally.faults) == faults


# the maps' settings and the lists' order (soc_lists_cmp)


@pytest.mark.parametrize(
    ("walls", "exits", "wraps"),
    [
        ([0, 0, 0, 0], [], True),
        ([0, 1, 0, 0], [], True),  # the far side is reached over the edge
        ([2, 0, 0, 0], [], False),
        ([0, 0, 0, 0], [{"x": 3, "y": 0}, {"x": 1, "y": 0}], False),
    ],
)
def test_a_map_wraps_where_its_edge_is_walked(
    walls: list[int], exits: list[dict[str, int]], wraps: bool
) -> None:
    # one row, its top and bottom shut
    room = ROOM | {"collision": [w | 12 for w in walls], "exits": exits}
    assert soc_lists_cmp.wraps(room, {(0, 0)}) == wraps


def _lists(games: dict[str, Any], tables: dict[str, Any]) -> Any:
    lists = object.__new__(soc_lists_cmp.Lists)
    lists.tally, lists.game, lists.tables = Tally(), games, tables
    return lists


@pytest.mark.parametrize("swapped", [False, True])
def test_the_bestiary_follows_the_rom_s_order(swapped: bool) -> None:
    numbers = range(soc_lists_cmp.LISTED_BEFORE, soc_lists_cmp.ROM_MONSTERS)
    books = {n: {"monster_id": str(soc_pairs.ADDED_FROM + n)} for n in numbers}
    if swapped:
        books[128], books[129] = books[129], books[128]
    groups = {n: {"group": str(n + 1), "picture_book_id": str(n)} for n in numbers}
    own = {"picture_book_group.csv": {1: {}}}
    lists = _lists(
        own, {"picture_book.csv": books, "picture_book_group.csv": groups | own}
    )
    lists.tables["picture_book_group.csv"] = groups
    lists.bestiary()
    assert len(lists.tally.faults) == (2 if swapped else 0)


# the packages (soc_package_cmp)


@pytest.mark.parametrize(
    ("change", "kinds"),
    [
        (None, set()),
        ("texture", {"files", "pictures", "of the game's own"}),
        ("script", {"files"}),
        ("key", {"keys"}),
        ("file", {"names"}),
    ],
)
def test_a_package_names_what_is_there(
    tmp_path: Path, change: str | None, kinds: set[str]
) -> None:
    inside = "map_1/Assets/GameAssets/Serial/Res/Map/Map_1"
    mod, export = tmp_path / "mod", tmp_path / "export"
    here = mod / inside
    picture = {"name": "Map_1", "asset": "Map_1"}
    script = {"name": "sc_a", "asset": "Map_1_1/sc_a"}
    layers = {"name": "Map_1_1", "tilemap": "Map_1_1/tilemap", "entity": []}
    package = {"texture": [picture], "map": [layers | {"script": [script]}]}
    _write(export / inside / "package.json", {"texture": [picture], "map": []})
    _write(here / "Map_1.png", "")
    _write(here / "Map_1_1/tilemap.json", {"tilesets": [{"image": "../Map_1.png"}]})
    if change != "file":
        _write(here / "Map_1_1/sc_a.json", {})
    files = [
        "Map_1",
        "Map_1_1/tilemap",
        *(["Map_1_1/sc_a"] if change != "file" else []),
    ]
    if change == "texture":
        package["texture"] = []
    if change == "script":
        package["map"] = [layers | {"script": []}]
    _write(here / "package.json", package)
    keys = {f: f"{inside.partition('/')[2]}/{f}" for f in files}
    if change == "key":
        keys.popitem()
    held = {"keys": [*keys], "values": [*keys.values()]}
    _write(mod / "map_1/plugin-keys/mod.json", held)
    packages = soc_package_cmp.Packages(mod, export)
    counted: set[str] = set()
    hold = packages.tally.hold

    def note(kind: str, *given: Any) -> bool:
        same = hold(kind, *given)
        counted.update([] if same else [kind])
        return same

    packages.tally.hold = note  # type: ignore[method-assign]
    packages.package(here / "package.json")
    assert counted == kinds
