"""The scene at a dungeon's entrance as its fiend falls (Dawn of Souls' events 0x13B3, 0x13A8, 0x13A3 and
0x13BB, the part after each battle) as FF1 PR scripts.

Dawn of Souls fades from the fiend's room to the dungeon's entrance with the party out of sight: the ground
shakes, whoever stands there hops, comes nearer, looks about; with the third tremor the statue starts to
flicker; a "!", two white flashes, and a light over the statue, which is gone as the light goes; then back to
the fiend's room (seen in BizHawk, every single frame). The four events are one script but for the maps, the
flag and how far the walk goes.

FF1 PR's own scenes elsewhere go the same way (its canal, sc_e_0015): FadeOut, ``ChangeMap`` with the script
the other map starts with, and a ``ChangeMap`` back. The fiend's script has set the flag that opens the door
by then, so a save made on the way holds an open dungeon; the scene puts the statue back for itself.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import soc_event_kinds
import soc_events
import soc_floor
import soc_npcs
import soc_statues
import soc_tilesets
import soc_trial

SCENES_FILE = "fiend_scenes.json"  # legacy/ff1/extract_maps.write_events_and_text
WITNESS, STATUE = 0, 1  # the entrance's NPCs, by number
WITNESS_REF = soc_trial.npc_ref(WITNESS)
# the statue comes with the lock's entity set, numbered after the map's own things: name_statue writes its id
STATUE_REF = -7001
FIEND_POINT = (
    90  # the arrival point added to a fiend's room (the base game's are 1 to 9)
)

# The tremor: the party, out of sight, walked a cell down and up, so the picture jumps 16 px and back in 8
# frames, with sound 0x77 (the canal's explosion) after each. FF1 PR shakes its own canal scene with
# Shake(1, 1, 1, 1), type VerticalHigh (Misc.Shake, rva 0x8CB6C0: type = second * 2 + third), and its
# canal_opening_explosion (102)
TREMOR_FRAMES = 8
TREMOR_SOUND, TREMOR_EFFECT = 0x77, 102
SHAKE_ON, SHAKE_OFF = (1, 1, 1, 1), (0, 1, 1, 1)
TREMOR_OPS = frozenset({"move_party", "wait_for_party", "music"})
HOP = "unknown_08"  # NpcJump
HOP_CELL_FRAMES = 4  # 32 px up in 8 frames, and down
HOP_PACE = soc_npcs.MOVE_PACES[6]  # speed 6: 4 frames a cell
BALLOON_FRAMES = 26  # how long the "!" stays (soc_event_kinds, dos/balloon)
CLIPS = {"down": "Default", "up": "WalkB", "right": "WalkR", "left": "WalkL"}
EFFECT_LAYER = 3
# State 4 of the four statues' sprites (0x67 to 0x6A, in all three ROMs) is their picture for one frame and
# nothing for one: seen in BizHawk frame by frame, every statue flickers so from the end of the third tremor
# until the light covers it, 20 frames after the light's first picture (Lich 844 to 864, Kraken 861 to 881)
FLICKER_STATE = 4
FLICKER = (
    (soc_event_kinds.POSE_FLIP, soc_event_kinds.POSE_TIMES),
    (soc_statues.FLICKER,),
)  # PlayAnim, looped, the scene going on at once
LIGHT_COVERS_FRAMES = 20
# from FF1 PR's PlayAnim to its light's first picture (filmed frame by frame, FF1 PR 1.2.1.0, 2026-12-30)
EFFECT_STARTS_FRAMES = 2
QUIET = frozenset({soc_event_kinds.WAIT_FOR_WALK, "set_flag", "set_repeat"})


@dataclass(frozen=True)
class Room:
    """A fiend's room in FF1 PR and the script that runs after its battle."""

    group: str
    name: str
    map_id: int
    script: str


# by dungeon: Lich, Marilith, Kraken, Tiamat (each script sets the dungeon's lock flag; checked by send_off)
ROOMS = (
    Room("map_30031", "Map_30031_5", 80, "sc_e_0021_2"),
    Room("map_30051", "Map_30051_6", 87, "sc_e_0023_2"),
    Room("map_30081", "Map_30081_1", 96, "sc_e_0036_2"),
    Room("map_30111", "Map_30111_5", 112, "sc_e_0037_2"),
)


def scene_name(gba_id: int) -> str:
    return f"sc_soc_fiend_{gba_id:02x}"


def load(gba_dir: Path) -> dict[int, list[dict[str, Any]]]:
    """Entrance map -> its scene's commands."""
    found = json.loads((gba_dir / SCENES_FILE).read_text(encoding="utf-8"))
    return {int(k, 16): v for k, v in found.items()}


def arrivals(commands: list[dict[str, Any]]) -> list[tuple[int, int, int]]:
    """The two places the scene loads: the entrance, then the fiend's room (map, x, y)."""
    out = [(c["map"], c["x"], c["y"]) for c in commands if c["op"] == "load_map"]
    if len(out) != 2:
        raise ValueError(f"a fiend's scene loads {len(out)} maps, not two")
    return out


def _m(
    name: str, ints: tuple[int, ...] = (), strings: tuple[str, ...] = ()
) -> dict[str, Any]:
    return soc_events.mnemonic(name, ints, strings)


Act = tuple[int, list[dict[str, Any]]]


class _Scene:
    def __init__(self, statue_cell: tuple[int, int]) -> None:
        self.main: list[dict[str, Any]] = [soc_events.mnemonic("Nop", label="Main")]
        self.calls: list[tuple[int, list[Act]]] = []
        self.statue_cell = statue_cell
        self.facing = "right"  # both start-up states are 2, right
        self.hops = False  # the next tremor starts with a hop

    def call(self, *acts: Act) -> None:
        self.calls.append((len(self.main), list(acts)))
        self.main.append(_m("Call", (0,)))

    def look(self, direction: str) -> None:
        self.facing = direction
        self.call((WITNESS_REF, soc_event_kinds.look(direction) or []))

    def tremor(self, times: int) -> None:
        beat = [
            soc_event_kinds.wait(TREMOR_FRAMES / soc_event_kinds.FRAMES_PER_SECOND),
            _m("PlaySE", (TREMOR_EFFECT, soc_npcs.SE_ONCE, soc_events.SE_NOT_KEPT)),
        ]
        acts: list[Act] = [
            (
                STATUE_REF,  # the leader would be seen: whom a scene moves, FF1 PR shows
                [copy.deepcopy(m) for _ in range(times) for m in beat],
            )
        ]
        if self.hops:
            acts.append((WITNESS_REF, self._hop()))
            self.hops = False
        self.main.append(_m("Shake", SHAKE_ON))
        self.call(*acts)
        self.main.append(_m("Shake", SHAKE_OFF))

    def _hop(self) -> list[dict[str, Any]]:
        clip = CLIPS[self.facing]
        direction = soc_event_kinds.DIRECTION
        return [
            _m("Move", (direction["up"], 2, HOP_PACE), (clip,)),
            _m("Move", (direction["down"], 2, HOP_PACE), (clip,)),
            *(soc_event_kinds.look(self.facing) or []),
        ]

    def light(self) -> None:
        """FF1 PR's warp effect over the statue (its sound has played already), which hides it."""
        covers = soc_event_kinds.wait(
            (EFFECT_STARTS_FRAMES + LIGHT_COVERS_FRAMES)
            / soc_event_kinds.FRAMES_PER_SECOND
        )
        self.call(
            (STATUE_REF, [covers, _m("Hide")]),
            (
                soc_event_kinds.WARP_EFFECT_REF,
                [
                    _m("SetPos", (*self.statue_cell, EFFECT_LAYER)),
                    _m("PlayAnim"),
                    _m("SetPos", soc_event_kinds.SET_POS_STAY),
                ],
            ),
        )

    def script(self) -> dict[str, Any]:
        body = [*self.main, _m("Exit")]
        for n, (at, acts) in enumerate(self.calls):
            body[at]["operands"]["iValues"][0] = len(body)
            body += soc_event_kinds.multi_block(
                len(body), acts, f"{soc_events.SEGMENT_PREFIX}fiend_{n}"
            )
        return soc_events.script(body)


def _hop_checked(c: dict[str, Any]) -> None:
    npc, speed, frames = c["bytes"][:3]
    speed -= 256 if speed > 127 else 0
    cell_frames = soc_event_kinds.CELL // abs(speed)
    if npc != WITNESS or speed > 0 or cell_frames != HOP_CELL_FRAMES or frames != 8:
        raise ValueError(f"a hop unlike the others: {c['bytes']}")


def translate(
    commands: list[dict[str, Any]],
    lock_set: str,
    statue_cell: tuple[int, int],
    back: tuple[int, int],
    title: str,
) -> dict[str, Any]:
    """The entrance's scene: the commands between the scene's two load_maps; ``back``: the fiend's
    room and its arrival point; ``title``: the dungeon's name. FF1 PR keeps an arrival's banner back
    while a scene runs, so the scene shows it itself as the picture comes in."""
    loads = [k for k, c in enumerate(commands) if c["op"] == "load_map"]
    cmds = commands[loads[0] + 1 : loads[1]]
    s = _Scene(statue_cell)
    s.main.append(_m("SetEntities", (), (lock_set,)))
    k = 0
    while k < len(cmds):
        c, op = cmds[k], cmds[k]["op"]
        if op == "set_repeat":
            end = next(
                j
                for j in range(k, len(cmds))
                if cmds[j]["op"] == soc_event_kinds.REPEAT_BACK
            )
            inside = cmds[k + 1 : end]
            if {x["op"] for x in inside} != TREMOR_OPS or not any(
                x.get("id") == TREMOR_SOUND for x in inside
            ):
                raise ValueError(f"a loop that is no tremor at {c['at']}")
            s.tremor(c["count"])
            k = end
        elif op == HOP:
            _hop_checked(c)
            s.hops = True
        elif op == "show_leader":
            s.call((soc_event_kinds.LEADER, [_m("Show" if c["visible"] else "Hide")]))
        elif op == "move_npc" and c["npc"] == WITNESS:
            direction = soc_event_kinds.DIRECTION[c["direction"]]
            pace = soc_npcs.MOVE_PACES[c["speed"]]
            s.facing = c["direction"]
            s.call((WITNESS_REF, [_m("Move", (direction, c["tiles"], pace))]))
        elif op == soc_event_kinds.POSE_FRAME and c["npc"] == WITNESS:
            facing = soc_event_kinds.pose_facing(c)
            if facing is None:
                raise ValueError(f"no facing for frame {c['frame']}")
            s.look(facing)
        elif op == soc_event_kinds.POSE_STATE and c["bytes"] == [
            STATUE,
            FLICKER_STATE,
        ]:
            s.call((STATUE_REF, [_m("PlayAnim", *FLICKER)]))
        elif op == soc_event_kinds.POSE_RELEASE and c["bytes"][0] == STATUE:
            pass  # its next state is set at once
        elif op == soc_event_kinds.BALLOON_OP and c["bytes"][1] == WITNESS:
            after = cmds[k + 1]
            if after["op"] != "delay":
                raise ValueError(f"no delay after the balloon at {c['at']}")
            ref = soc_event_kinds.BALLOON_REF
            s.call((ref, soc_event_kinds.balloon_on(WITNESS_REF)))
            s.main += soc_event_kinds.delay({"frames": BALLOON_FRAMES})
            s.call((ref, soc_event_kinds.balloon_off()))
            s.main += soc_event_kinds.delay(
                {"frames": after["frames"] - BALLOON_FRAMES}
            )
            k += 1
        elif op == soc_event_kinds.WARP_OP:
            s.light()
        elif op == "music":
            sound = soc_npcs.sound(c)
            if sound is None:
                raise ValueError(f"no FF1 PR sound for {c}")
            s.main += sound
        elif op == "delay":
            s.main += soc_event_kinds.delay(c)
        elif op == "fade":
            clears = c["mode"] & soc_event_kinds.FADE_BACK
            if clears and c.get("what") == soc_event_kinds.FADE_MAP_ONLY:
                c = {**c, "amount": 0}  # the dimmed map alone comes back, by the filter
            s.main += soc_event_kinds.fade(c)
            if title and clears:
                s.main.append(_m("ShowMapTitle", (), (title,)))
                title = ""  # once, as the picture comes in
        elif op not in QUIET:
            raise ValueError(f"a fiend's scene has {op} at {c['at']}")
        k += 1
    s.main.append(_m("ChangeMap", back))
    return s.script()


def name_statue(script: dict[str, Any], entity_id: int) -> None:
    """The statue's entity id, once the lock's set is numbered, where a scene hides it."""
    for m in script["Mnemonics"]:
        ints = m["operands"]["iValues"]
        if m["mnemonic"] == "SetPuppet" and ints[1] == STATUE_REF:
            ints[1] = entity_id


def send_off(
    script: dict[str, Any],
    flag: int,
    fade: dict[str, Any],
    entrance: tuple[int, int],
    scene: str,
) -> dict[str, Any]:
    """FF1 PR's after-battle script of a fiend: in place of its end, the fade and the way to the
    entrance's scene."""
    out = copy.deepcopy(script)
    ms = out["Mnemonics"]
    end = next(k for k, m in enumerate(ms) if m["mnemonic"] == "Exit")
    if not any(
        m["mnemonic"] == "SetFlag"
        and m["operands"]["iValues"][0] == flag
        and m["operands"]["sValues"][0] == soc_events.SCENARIO_FLAG
        for m in ms[:end]
    ):
        raise ValueError(f"the fiend's script does not set flag {flag} before its end")
    soc_events.insert(
        out, end, [*soc_event_kinds.fade(fade), _m("ChangeMap", entrance, (scene,))]
    )
    return out


def add_rooms(export: Path, mod: Any, the_plan: Any, gba_dir: Path) -> None:
    """The four fiends' rooms: the way to the scene, and the arrival the scene comes back to."""
    for gba_id, commands in load(gba_dir).items():
        p = the_plan.maps[gba_id]
        room = ROOMS[p.dungeon.index]
        (_, *cell), (_, x, y) = arrivals(commands)
        base = soc_tilesets.res(export, room.group) / room.name
        asset = f"{soc_tilesets.MAP_RES}/{base.parent.name}/{room.name}"
        entity = json.loads((base / "entity_default.json").read_text(encoding="utf-8"))
        layers = {lay["name"] for lay in entity["layers"]}
        inside = (
            frozenset({(x, y)}) if soc_floor.LAYER_BOTTOM in layers else frozenset()
        )
        entity = soc_floor.add_places(
            entity,
            [(FIEND_POINT, x, y)],
            [],
            None,
            rooms=inside,
            facings={(x, y): "down"},
        )
        script = json.loads((base / f"{room.script}.json").read_text(encoding="utf-8"))
        script = send_off(
            script,
            p.dungeon.lock_flag,
            commands[0],
            (p.spec.map_id, p.point(tuple(cell))),
            scene_name(gba_id),
        )
        for name, data in (("entity_default", entity), (room.script, script)):
            mod.put_json(room.group, f"{asset}/{name}", data, f"{room.name}/{name}")


def plan_scenes(the_plan: Any, gba_dir: Path, lock_set: str) -> None:
    """Each entrance's scene among its scripts, and the arrival it opens on, under the dungeon's name
    (Dawn of Souls' banner routine 0x08064168 is silent only where the map stays the same)."""
    for gba_id, commands in load(gba_dir).items():
        p = the_plan.maps[gba_id]
        (entrance, *cell), _ = arrivals(commands)
        if entrance != gba_id:
            raise ValueError(f"the scene of {gba_id:02x} plays on {entrance:02x}")
        statue = p.gba["npcs"][STATUE]
        p.point(tuple(cell))
        p.thing_scripts[scene_name(gba_id)] = translate(
            commands,
            lock_set,
            (statue["x"], statue["y"]),
            (ROOMS[p.dungeon.index].map_id, FIEND_POINT),
            p.dungeon.area_key,
        )
