"""The inns' rest scene (Dawn of Souls 0x233C on 0x7D, 0x23F4 on 0x86: routine 67736) as
FF1 PR script, command by command.

Dawn of Souls puts the four party members in as stand-ins (load_pc_sprite 0-3, NPCs 32-35) on the leader,
walks two up and two down while shifting each 1 pixel sideways every 8 frames 16 times, faces them down,
fades the music for the sleep tune, fades to black, walks them into the beds, heals, fades back, walks them
out, spins them (frames 6, 2, 4, 0 twice), raises their arms (frame 26) with a 16-pixel hop (0x08), lets the
pose go, walks them back while shifting back (every 4 frames), and takes members 1-3 away (seen in
BizHawk).

FF1 PR's own inn plays a scene of the same kind (sc_sty_20021_1, 1.2.1.0): the members as puppets -1002..-1004
shown beside the leader -1001, their walks as Move in puppet blocks, a hop as ``Move`` up 1 and down 1 with
a raised-hand animation, the raised arms held (both defined in that script's own Animations, one frame,
RightHandUp_00: the characters' clip ``right_hand_up`` here), the members hidden, the leader
walked on, a fade without a wait, then ChangeMap. This builds Dawn of Souls' commands with those: stand-in 32
is the leader puppet itself (so show_leader off has nothing to hide), 33-35 the members. The 1-pixel shifts
have no PR command: the script sets ``CUE_FLAG`` as it starts the walk the shifts go with, the plugin
(Drifts.cs, puppet_drifts.json) moves the puppets on the path's axis, and the script waits until the plugin
clears the flag (at most ``CUE_WAIT_STEPS`` steps, so a missing plugin cannot hang it).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import soc_event_kinds
import soc_events
import soc_flags
import soc_npcs

STAND_INS = {
    32: -1001,
    33: -1002,
    34: -1003,
    35: -1004,
}  # load_pc_sprite member n is NPC 32 + n
# remove_npc 1-3 at the scene's end takes members 1-3 away (only the leader is left in the frames)
REMOVED_MEMBER_BASE = 32
DIRECTION = soc_event_kinds.DIRECTION
# frames a cell -> Move's pace: a walk's by its speed (soc_npcs.STEP_FRAMES), the hop's by its own
PACE_BY_FRAMES = {
    soc_npcs.STEP_FRAMES[speed]: pace for speed, pace in soc_npcs.MOVE_PACES.items()
}
HOP_ANIM = ARMS_UP = soc_event_kinds.HAND_UP  # sc_sty_20021_1's hop and raised arms
ARMS_UP_FRAME = (
    26  # Dawn of Souls' party sprite frame 26: both arms up (frames dos/inn-beds s1030)
)
CELL_PIXELS = 16
CUE_FLAG = soc_flags.DRIFT_CUE_FLAG
CUE_WAIT_FRAMES = 2  # the script looks at the cue flag every 2 frames
CUE_WAIT_STEPS = 150  # at most 5 s
SLEEP_TUNE = 21  # Dawn of Souls' inn tune -> FF1 PR's own inn jingle
INN_BGM = 80
REMOVE_ALL_CONDITIONS = 4
HEAL = 2  # party_status action 2: the party healed (the inn's rest)
QUIET = frozenset({"unknown_01", "end", "show_leader"})
KEPT_SOUND_MODES = (
    soc_npcs.SOUND_RESUME,
    soc_npcs.SOUND_FADE,
)
WAIT_NPCS, WAIT_FADE = soc_event_kinds.WAIT_FOR_WALK, "unknown_3f"  # WaitFadeEnd
POSES = frozenset({"unknown_21", "set_npc_frame", "unknown_20"})
RUN_OPS = frozenset(
    {"delay", "shift_npc", "set_repeat"}
)  # set_repeat stays after unrolling


@dataclass
class Scene:
    """Main-body mnemonics (``start``: their index in the script) and the blocks they Call."""

    start: int
    main: list[dict[str, Any]] = field(default_factory=list)
    blocks: list[tuple[int, list[tuple[int, list[dict[str, Any]]]]]] = field(
        default_factory=list
    )
    cues: list[dict[str, list[list[int]]]] = field(default_factory=list)
    facing: dict[int, str] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)
    # FF1 PR's script stands still while a block walks or hops; Dawn of Souls' event goes on beside it
    walked: int = (
        0  # frames the last walk or hop took that the event has not waited itself yet
    )
    fading: int = 0  # frames left of a fade the event did not wait for

    def pass_time(self, frames: int) -> None:
        self.fading = max(0, self.fading - frames)

    def wait(self, frames: int) -> None:
        self.main += soc_event_kinds.delay({"frames": frames})
        self.pass_time(frames)

    def call(self, acts: list[tuple[int, list[dict[str, Any]]]]) -> None:
        self.blocks.append((len(self.main), acts))
        self.main.append(soc_events.mnemonic("Call", (0,)))

    def assemble(self, at: int, label: str) -> list[dict[str, Any]]:
        """The blocks, to append to the script at index ``at``; the Calls are patched."""
        out: list[dict[str, Any]] = []
        for k, (i, acts) in enumerate(self.blocks):
            here = at + len(out)
            self.main[i]["operands"]["iValues"][0] = here
            out += soc_event_kinds.multi_block(here, acts, f"{label}_{k}")
        return out


def _m(
    name: str, ints: tuple[int, ...] = (), strings: tuple[str, ...] = ()
) -> dict[str, Any]:
    return soc_events.mnemonic(name, ints, strings)


def _move(
    direction: str, cells: int, cell_frames: int, anim: str = ""
) -> dict[str, Any]:
    pace = PACE_BY_FRAMES[cell_frames]
    return _m("Move", (DIRECTION[direction], cells, pace), (anim,) if anim else ())


def _walk(c: dict[str, Any]) -> dict[str, Any]:
    return _move(c["direction"], c["tiles"], soc_npcs.STEP_FRAMES[c["speed"]])


def _acting_frames(c: dict[str, Any]) -> int:
    """How many 60ths of a second FF1 PR's Moves for a walk or a hop take: its player's cell is a
    little shorter than Dawn of Souls' 16 frames."""
    frames = (
        c["tiles"] * soc_npcs.STEP_FRAMES[c["speed"]]
        if c["op"] == "move_npc"
        else 2 * c["bytes"][2]
    )
    cells = frames / soc_npcs.DOS_PLAYER_FRAMES
    return int(cells * soc_npcs.PR_PLAYER_SECONDS * soc_event_kinds.FRAMES_PER_SECOND)


def routine(event: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The scene's routine (the event's first call) and the event's own commands after the call up
    to its load_map, each with its repeat loops unrolled."""
    cmds = event["commands"]
    call = next(c for c in cmds if c["op"] == "call")
    start = next(k for k, c in enumerate(cmds) if c["at"] == call["to"])
    end = next(k for k in range(start, len(cmds)) if cmds[k]["op"] == "end")
    k = next(k for k, c in enumerate(cmds) if c is call)
    after = []
    for c in cmds[k + 1 :]:
        if c["op"] == "load_map":
            break
        after.append(c)
    return soc_event_kinds.unroll_repeats(cmds[start : end + 1]), after


def _cue_run(cmds: list[dict[str, Any]], k: int) -> int:
    """The end of the delays-and-shifts run from ``k`` if it holds a shift, else ``k``."""
    j = k
    while j < len(cmds) and cmds[j]["op"] in RUN_OPS:
        j += 1
    return j if any(c["op"] == "shift_npc" for c in cmds[k:j]) else k


def _cue(run: list[dict[str, Any]]) -> dict[str, list[list[int]]]:
    npcs = sorted({c["npc"] for c in run if c["op"] == "shift_npc"})
    return {str(STAND_INS[n]): soc_event_kinds.drift_path(run, n) for n in npcs}


def _wait_for_cue(s: Scene) -> None:
    """Wait until the plugin clears the cue flag, looking every ``CUE_WAIT_FRAMES``, at most
    ``CUE_WAIT_STEPS`` times."""
    done = s.start + len(s.main) + 2 * CUE_WAIT_STEPS
    for _ in range(CUE_WAIT_STEPS):
        s.main.append(
            soc_event_kinds.wait(CUE_WAIT_FRAMES / soc_event_kinds.FRAMES_PER_SECOND)
        )
        s.main.append(
            _m(
                "Branch",
                (CUE_FLAG, 0, done),
                (soc_events.SCENARIO_FLAG, soc_events.EQUALS, soc_events.IMMEDIATE),
            )
        )
    s.main.append(_m("Nop"))


def _pose(s: Scene, c: dict[str, Any]) -> list[dict[str, Any]]:
    npc = soc_event_kinds.pose_npc(c)
    if c["op"] == "set_npc_frame" and c.get("frame") == ARMS_UP_FRAME:
        return soc_event_kinds.item_pose()
    if c["op"] == "unknown_20":  # the held frame let go: back to the state's facing
        return soc_event_kinds.look(s.facing.get(npc, "down")) or []
    facing = soc_event_kinds.pose_facing(c)
    if facing is None:
        s.skipped.append(f"{c['op']} {c.get('frame', c.get('bytes'))}")
        return []
    if c["op"] == "unknown_21":
        s.facing[npc] = facing
    return soc_event_kinds.look(facing) or []


def _hop(c: dict[str, Any]) -> list[dict[str, Any]]:
    """0x08 NpcJump: byte 3 pixels a frame for bytes 4-5 frames, then back (HMS Jayne, handler
    0x0805C6A8): a 16-pixel hop is FF1 PR's own hop, Move up 1 and down 1, hand up."""
    speed = c["bytes"][1] - 256 if c["bytes"][1] > 127 else c["bytes"][1]
    cells, rest = divmod(abs(speed) * c["bytes"][2], CELL_PIXELS)
    if rest or not cells:
        raise ValueError(
            f"inn hop of {abs(speed) * c['bytes'][2]} px is not whole cells"
        )
    up, down = ("up", "down") if speed < 0 else ("down", "up")
    cell_frames = CELL_PIXELS // abs(speed)
    return [
        _move(up, cells, cell_frames, HOP_ANIM),
        _move(down, cells, cell_frames, HOP_ANIM),
        *soc_event_kinds.item_pose(),
    ]


# SetPos(0, 0, layer, 1, entity): onto that entity's cell. Layer 0 leaves the member on its own, as FF1
# PR's own inn does; soc_event_kinds.SET_POS_ON's 3 is the layer of the blankets, drawn over them
BESIDE_LEADER = (0, 0, 0, 1)


def translate(cmds: list[dict[str, Any]], start: int) -> Scene:
    """FF1 PR mnemonics for the scene's commands (``cmds``, loops unrolled); ``start``: where the
    scene's first mnemonic stands in the script."""
    s = Scene(start)
    k = 0
    music_waits = soc_event_kinds.music_waits(cmds)
    while k < len(cmds):
        c, op = cmds[k], cmds[k]["op"]
        j = k + 1
        if op == "load_pc_sprite":
            while j < len(cmds) and cmds[j]["op"] == "load_pc_sprite":
                j += 1
            on = [
                _m("SetPos", (*BESIDE_LEADER, STAND_INS[32])),
                *(soc_event_kinds.look("down") or []),
                _m("Show"),
            ]
            members = [STAND_INS[32 + x["member"]] for x in cmds[k:j] if x["member"]]
            s.call(
                [(e, list(on)) for e in members]
            )  # member 0 is the leader puppet itself
        elif op == "move_npc" or op == "unknown_08":
            group = op
            while j < len(cmds) and cmds[j]["op"] == group:
                j += 1
            if group == "move_npc":
                acts = [(STAND_INS[x["npc"]], [_walk(x)]) for x in cmds[k:j]]
            else:
                acts = [(STAND_INS[x["bytes"][0]], _hop(x)) for x in cmds[k:j]]
            end = _cue_run(cmds, j)
            if end > j:
                s.cues.append(_cue(cmds[j:end]))
                s.main.append(_m("SetFlag", (CUE_FLAG,), (soc_events.SCENARIO_FLAG,)))
            s.call(acts)
            if end > j:
                _wait_for_cue(s)
                j = end
            else:
                s.walked = max(_acting_frames(x) for x in cmds[k:j])
                s.pass_time(s.walked)
        elif op in POSES:
            while j < len(cmds) and cmds[j]["op"] in POSES:
                j += 1
            acts = [
                (STAND_INS[soc_event_kinds.pose_npc(x)], _pose(s, x)) for x in cmds[k:j]
            ]
            s.call([a for a in acts if a[1]])
            if j < len(cmds) and cmds[j]["op"] == "delay" and not s.walked:
                s.main += soc_event_kinds.delay_after_display(cmds[j])
                s.pass_time(cmds[j]["frames"])
                j += 1
        elif op == "remove_npc":
            while j < len(cmds) and cmds[j]["op"] == "remove_npc":
                j += 1
            s.call(
                [
                    (STAND_INS[REMOVED_MEMBER_BASE + x["npc"]], [_m("Hide")])
                    for x in cmds[k:j]
                ]
            )
        elif op == "delay":
            s.wait(max(0, c["frames"] - s.walked))
            s.walked = max(0, s.walked - c["frames"])
        elif op == WAIT_NPCS:
            s.walked = 0
        elif op == WAIT_FADE:
            s.wait(s.fading)
        elif op == "fade":
            s.main += soc_event_kinds.fade(c)
            s.fading = soc_event_kinds.fade_frames_left(c)
        elif (
            op == "music"
            and c.get("mode") == soc_npcs.SOUND_PLAY
            and c.get("id") == SLEEP_TUNE
        ):
            s.main.append(_m("PlayBGM", (INN_BGM, 1)))
        elif op == "music" and c.get("mode") == soc_npcs.SOUND_WAIT:
            # the tune ends by itself (FF1 PR's Tent waits for it: sc_itm_16)
            s.main.append(_m("SyncBGM", (soc_npcs.MAP_MUSIC,)))
            s.walked = s.fading = 0
        elif op == "music" and c.get("mode") in soc_event_kinds.MUSIC_WAIT_MODES:
            s.wait(music_waits[c["at"]])
        elif op == "music" and c.get("mode") in KEPT_SOUND_MODES:
            s.main += soc_npcs.sound(c) or []
        elif op == "party_status" and c.get("action") == HEAL:
            s.main += [
                _m("RecoveryHP"),
                _m("RecoveryMP"),
                _m("RemoveCondition", (REMOVE_ALL_CONDITIONS,)),
            ]
        elif op not in QUIET:
            s.skipped.append(f"{op} {c.get('mode', '')}".strip())
        k = j
    return s
