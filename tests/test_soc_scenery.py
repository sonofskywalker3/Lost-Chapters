"""What is seen and heard of a scene of a built Soul of Chaos, held to its event in the ROM (soc_scenery_cmp)."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import soc_deeds
import soc_scenery
import soc_scenery_cmp
from soc_deeds_mod import Built
from soc_deeds_place import Place
from soc_tally import Tally

TOWN, TALK = 0x78, 0x2328
MARK_0 = "sc_scene"


def _does(op: str, *numbers: int) -> dict[str, Any]:
    return {
        "mnemonic": op,
        "operands": {"iValues": [*numbers], "sValues": ["", "", ""]},
    }


def _rom(*commands: dict[str, Any]) -> dict[str, Any]:
    return {"offset": 0, "commands": [{"at": n, **c} for n, c in enumerate(commands)]}


WHO, SOUND_NUMBER, COLLAPSE = 7, 129, 0xA1


def _timed(op: str, seconds: float, *numbers: int) -> dict[str, Any]:
    command = _does(op, *numbers)
    command["operands"]["rValues"] = [seconds]
    return command


STAGED_EVENT = _rom(
    {"op": "music", "mode": 0, "id": COLLAPSE},
    {"op": "delay", "frames": 60},
    {"op": "move_npc", "npc": 0, "direction": "left", "tiles": 2, "speed": 4},
    {"op": "unknown_04"},
    {"op": "npc_update", "npc": 0, "action": soc_scenery.HIDDEN},
    {"op": "end"},
)
STAGED_SCRIPT = [
    _does("PlaySE", SOUND_NUMBER, 1),
    _timed("Wait", 1.0),
    _does("SetPuppet", 0, WHO, 5),
    _does("ExecPuppet"),
    _does("Exit"),
    _does("Nop"),
    _does("Move", 3, 2, 0),
    _does("Hide"),
    _does("Exit"),
]


def _looks(script: list[dict[str, Any]]) -> list[str]:
    where = (4, 5)
    original = SimpleNamespace(own_lines={}, items={})
    place = Place(original=original, map=TOWN, formations={}, floors=set(), people=1)
    built = Built(*(lambda *_: None for _ in range(6)))
    built.script = lambda _: script
    seen, built_seen = soc_scenery.Trace(), soc_scenery.Trace()

    def theirs(world: soc_deeds.World) -> None:
        args = (place, STAGED_EVENT, world)
        soc_scenery.SeenEvent(*args, trace=seen, cells=lambda _: where).run()

    def ours(world: soc_deeds.World) -> None:
        soc_scenery.SeenScript(
            *(built, MARK_0, world),
            trace=built_seen,
            who=lambda n: where if n == WHO else n,
            sound=lambda n: soc_scenery.SOUNDS[COLLAPSE] if n == SOUND_NUMBER else "",
            tune=str,
        ).run()

    list(soc_deeds.ways(theirs, ours))
    scenes = object.__new__(soc_scenery_cmp.Scenes)
    scenes.tally = Tally(*soc_scenery_cmp.KINDS)
    scenes.rom = SimpleNamespace(maps={TOWN: {"npcs": [], "triggers": []}})
    scenes.differ("here", TALK, TOWN, seen, built_seen)
    return [what.split(":")[0] for _, what in scenes.tally.faults]


@pytest.mark.parametrize(
    ("at", "command", "named"),
    [
        (0, STAGED_SCRIPT[0], []),
        (0, _does("PlaySE", 40, 1), ["sounds"]),
        (1, _timed("Wait", 60.0), ["times"]),
        (6, _does("Move", 1, 2, 0), ["walks"]),
        (6, _does("Move", 3, 2, 1), ["walks", "times"]),
        (7, _does("Show"), ["comings and goings"]),
        (7, _does("SetPos", 3, 3, 1, 0), ["comings and goings", "places"]),
    ],
)
def test_a_scene_is_held_to_what_is_seen_and_heard(
    at: int, command: dict[str, Any], named: list[str]
) -> None:
    script = [*STAGED_SCRIPT[:at], command, *STAGED_SCRIPT[at + 1 :]]
    assert [kind for kind in _looks(script) if kind != "moments"] == named


def test_each_sound_and_each_going_comes_at_its_second() -> None:
    sound, wait, *rest = STAGED_SCRIPT
    assert _looks([wait, sound, *rest]) == ["moments"]


def test_a_door_on_two_layers_goes_once_and_a_second_figure_is_the_first() -> None:
    gone, there = ((2, 2), "gone"), ((3, 2), "shown")
    assert soc_scenery_cmp.by_whom([gone, gone]) == {(2, 2): ["gone"]}
    walked = soc_scenery.Trace(moved={(2, 2): (1, 0)})
    shown = soc_scenery_cmp.by_whom([gone, there])
    assert soc_scenery_cmp.without_a_second_figure(shown, walked) == {}
    assert soc_scenery_cmp.without_a_second_figure(shown, soc_scenery.Trace()) == shown
