"""Dawn of Souls event commands built with FF1 PR's own script commands.

Each function answers the PR mnemonics for one kind of GBA command, copied from how FF1 PR's own
scripts do the same thing on screen (FF1 PR 1.2.1.0 export):

- ``delay`` (0x06, frames at 60 a second) -> ``Wait`` in seconds, as FF1 PR waits (0.35, 0.7...).
- The party leader's item pose (Dawn of Souls puts in a stand-in sprite for the leader, turns it to
  face down, raises the item while the fanfare plays, then takes it out) -> FF1 PR's own pose for a
  key item: the leader's ``PlayAnim "right_hand_up"`` before the line, ``CueAnim "front_stop"``
  after (sc_e_0004_1, sc_e_0012, sc_e_0052).
- ``face_party`` (0x22) -> the leader's ``LookAt`` (FF1 PR's own direction numbers, as ``Move``).
- 0x1B SetMapFade (modes 0-7) -> FF1 PR's FadeOut / FadeIn, black or white, waiting or not, with
  Dawn of Souls' measured length (``fade``).
- 0x68 Terepo, the warp effect on the party (modes 0 and 1, sounds 0x12E / 0x12D) -> FF1 PR's own
  warp tile effect (sc_war_30071_2 on the Flying Fortress, map 94): a wait, the warp effect entity
  (asset 180) put on the leader with its sound 167, the leader hidden 0.8 s in, a wait; a map
  change after it fades out first, as FF1 PR's warp does.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import soc_events

FRAMES_PER_SECOND = 60
LEADER = -1001  # FF1 PR's puppet id for the party leader (sc_e_0001)
HAND_UP, FRONT_STOP = "right_hand_up", "front_stop"
# The raised hand is a clip of all twelve characters. FF1 PR's item pose, "Get treasure", is not: each of
# its scripts defines it in its own Animations (stand, bow, bow, hand up), so by name alone it shows
# nothing. Its bow and hand are Dawn of Souls' two frames, played here at Dawn of Souls' times.
# PlayAnim's numbers. By the decompile (rva
# 0x97B5D0) iValues[0] is PlayAnimation's flip (0 the sprite's own, 1 flipped, 2 not flipped) and
# iValues[1] how many times it plays (0 counts as 1); [1, 0] drew the pose flipped. Negative
# loops it and goes on at once, FF1 PR's own way for a pose held until the next (sc_e_0025_2): with a
# count the puppet stays busy until the character stops playing, for good when a pose that never ends
# has replaced the clip (front_stop after look_down, seen in the game)
POSE_FLIP, POSE_TIMES = 0, -1
POSE_RATE = 1.0
# FF1 PR's direction numbers (Move, LookAt: 0 up, 1 right, 2 down, 3 left; LookAt 2 is the one
# FF1 PR's own scripts use most, after an NPC turns to the party)
DIRECTION = {"up": 0, "right": 1, "down": 2, "left": 3}

# Dawn of Souls' stand-in for the party leader in an item pose (load_pc_sprite member 0 is NPC 32)
STAND_IN = 32
LEADER_MEMBER = 0
# The stand-in's frames that show an item (0x1F on NPC 32), told from the events that use them, not
# from their pictures: 33 before the item's line (0x234B, 0x2370, 0x2371, the oasis); 27, 29, 34,
# 30 are 0x236E's four, picked by the leader's facing (0x61), and 34 is the giant's (0x2362), where
# the leader faces right. Frames 0-7 are facings; 26 is another action, not read
ITEM_POSE_FRAMES = frozenset({27, 29, 30, 33, 34})
# 29 is 0x236E's for a leader who faces up: seen in BizHawk, the back stays turned and only a few
# pixels of the forearm move. FF1 PR's leader has no picture of that: it keeps its back turned
BACK_POSE_FRAME = 29
# 16 (0x2370, 0x2371, 0x2362, the oasis), seen in BizHawk: the head bowed, the eyes shut, until
# frame 0. FF1 PR's twelve characters each have it as look_down, which its own scripts play
BOW_FRAME = 16
LOOK_DOWN = "look_down"

# FF1 PR's warp tile (sc_war_30071_2): its waits, fade, sound and the effect entity's object
WARP_OP = "unknown_68"
WARP_WAIT = 0.35
WARP_HIDE_AFTER = 0.8
WARP_FADE = 0.7
WARP_SOUND = 167
# 0x68's byte 2: the modes whose effect plays its own sound (0x12E, 0x12D; handler 0x0805FF18)
WARP_MODES_WITH_SOUND = frozenset({0, 1})
WARP_EFFECT_ASSET = 180
AFFECTED = "affected"  # by the map's own screen filter
WARP_TEMPLATE = "map_30071/Assets/GameAssets/Serial/Res/Map/Map_30071/Map_30071_2/entity_default.json"
# the effect entity's placeholder until add_things knows its id (below soc_trial's NPC and event
# placeholders, above their twins)
WARP_EFFECT_REF = -1_200_000
OPAQUE = 255
BLACK = (0, 0, 0, OPAQUE)
WHITE = (255, 255, 255, OPAQUE)
# 0x1B's mode bits and length (measured, see fade())
FADE_BACK, FADE_WHITE, FADE_NO_WAIT = 1, 2, 4
FADE_FRAMES_PER_TIMER = 8
# 0x1B's palettes and strength: the map's palettes only (0xFFFF: people too), in 32nds
FADE_MAP_ONLY, FADE_FULL = 0xFF, 32
SET_POS_ON = (
    0,
    0,
    3,
    1,
)  # SetPos(0, 0, 3, 1, entity): onto that entity's cell (sc_war)
# FF1 PR's own last command of its warp effect (sc_war). By the decompile (SetPos, rva 0x97D5C0) -1
# keeps that coordinate, so it moves nothing: the effect is only over because its pictures are.
# A sprite that must go is put on OFF_MAP_CELL
SET_POS_STAY = (-1, -1)


def _real(mn: dict[str, Any], *values: float) -> dict[str, Any]:
    mn["operands"]["rValues"][: len(values)] = list(values)
    return mn


def wait(seconds: float) -> dict[str, Any]:
    return _real(soc_events.mnemonic("Wait"), round(seconds, 2))


def delay(c: dict[str, Any]) -> list[dict[str, Any]]:
    """0x06: the event waits ``frames`` frames."""
    frames = c.get("frames", 0)
    return [wait(frames / FRAMES_PER_SECOND)] if frames else []


# FF1 PR takes a frame for each puppet block it runs (seen on Map_20110_3, 2026-12-22: about 38 more
# frames than the waits of a 38-turn flicker), and Wait counts Unity's fixed clock, which moves on every
# 0.02 s (TimeManager), so it ends late by up to a step. With this margin, in frames, the turns come
# closest to Dawn of Souls' at 60 frames a second (by simulation: 138 frames in all, not 183, for 132)
PUPPET_FRAMES = 1
# Dawn of Souls' Sound command (0x11): play an effect or a jingle, silence the map's music (5, 6), bring it back (4)
SOUND_PLAY_MODE, MUSIC_BACK_MODE = 0, 4
MUSIC_OFF_MODES = frozenset({5, 6})
# Mode 5 starts the fade, its id the frames a step, and the volume goes down in 16 steps (0x0818ADA4 sets
# the fade, the tick at 0x0818B454 takes 0x10 off 0x100 every id frames); mode 4 lets it rise the same way
# (0x0818ADC4). Modes 6 and 10 hold the event until the music has faded (handler 0x0805CC10, one case)
MUSIC_FADE_MODE, MUSIC_FADE_STEPS = 5, 16
MUSIC_WAIT_MODES = frozenset({6, 10})
STEP_FRAMES = {1: 96, 2: 64, 3: 32, 4: 16, 5: 8, 6: 4, 7: 2, 8: 1}  # speed -> a cell's
WAIT_FOR_WALK = "unknown_04"  # WaitNpcWalk: on once the sprites have stopped
JUMP_OPS, WAY_ENDS = frozenset({"check_flag", "jump"}), frozenset({"jump", "end"})
INN_JINGLE = 0x15  # the night at an inn (0x233C, 0x23F4)
JINGLES = frozenset({INN_JINGLE, 0x20, 0x21})
# Mode 9 holds the event while the last effect or jingle played still sounds (its player's status, handler
# 0x0805CD94). The driver clears that status when a song starts and sets it on its next frame (0x0818B378), so a
# wait with no frame since the start does not hold: 0x234B's white goes at once, its effect sounding on for
# 100 frames (seen in BizHawk, 2026-12-23)
EFFECT_WAIT_MODE = 9
# How long each effect waited for sounds, in frames: its tracks' waits and tempos in the song table
# (0x088D3058; checked on 0x12C, 100 frames in BizHawk, and on the inns' jingle)
EFFECT_FRAMES = {
    0x74: 49,
    0x92: 96,
    0xA1: 60,
    0xBB: 177,
    0x103: 65,
    0x12C: 99,
    0x14E: 21,
}
READ_OPS = frozenset({"show_dialog", "close_dialog"})


def pauses_for_a_sound(commands: list[dict[str, Any]]) -> frozenset[int]:
    """The places of the music pauses (and their ends) that hold an effect and no jingle. The build
    leaves these out: the short sound plays over the map's music, whose pause was heard as a hitch
    in FF1 PR. A pause that never ends (an exit warp's fade) stays."""
    out: set[int] = set()
    pause: set[int] = set()
    effect = jingle = False
    for c in commands:
        if c["op"] != "music":
            continue
        mode = c.get("mode")
        if mode in MUSIC_OFF_MODES:
            pause.add(c["at"])
        elif mode == SOUND_PLAY_MODE and pause:
            jingle |= c.get("id") in JINGLES
            effect |= c.get("id") not in JINGLES
        elif mode == MUSIC_BACK_MODE:
            if pause and effect and not jingle:
                out |= pause | {c["at"]}
            pause, effect, jingle = set(), False, False
    return frozenset(out)


def music_fade_seconds(c: dict[str, Any]) -> float:
    """How long the music takes to fade out (mode 5) or back in (mode 4)."""
    return round(MUSIC_FADE_STEPS * (c.get("id") or 0) / FRAMES_PER_SECOND, 2)


def music_waits(commands: list[dict[str, Any]]) -> dict[int, int]:
    """Each wait for the music's fade (its place) -> the frames of the fade still to run there: what the
    event's own delays, fades and waits for a walk since its start have not used up, by the way there
    that leaves the most (a forward jump skips the waits it passes). The white after the last lost soul
    (0x233E) and Toy Town's (0x23C2) last as long as this, not as long as their 8 frames of fade."""

    def fade_out(c: dict[str, Any]) -> int | None:
        fades = c["op"] == "music" and c.get("mode") == MUSIC_FADE_MODE
        return MUSIC_FADE_STEPS * (c.get("id") or 0) if fades else None

    return _rests(commands, fade_out, MUSIC_WAIT_MODES)


def effect_waits(commands: list[dict[str, Any]]) -> dict[int, int]:
    """Each wait for an effect (its place) -> the frames of Dawn of Souls' effect still to sound there; 0
    where no frame has passed since it started (EFFECT_WAIT_MODE), after a line the player has read, and
    after a jingle, whose own commands wait for it. FF1 PR's effects last their own time and may sound on."""

    def played(c: dict[str, Any]) -> int | None:
        if c["op"] in READ_OPS:
            return 0
        if c["op"] != "music" or c.get("mode") != SOUND_PLAY_MODE:
            return None
        return 0 if c["id"] in JINGLES else EFFECT_FRAMES.get(c["id"], 0)

    return _rests(commands, played, frozenset({EFFECT_WAIT_MODE}), holds_at_once=False)


def _rests(
    commands: list[dict[str, Any]],
    begins: Callable[[dict[str, Any]], int | None],
    waits: frozenset[int],
    holds_at_once: bool = True,
) -> dict[int, int]:
    """Each command in a mode of ``waits`` (its place) -> the frames left there of what ``begins`` last
    started. ``holds_at_once`` false: none where no frame has passed since the start."""
    out: dict[int, int] = {}
    left = whole = walking = 0

    def held() -> int:
        return left if holds_at_once or left < whole else 0

    # a jump's target -> the way there that holds a wait the longest: (what it holds, left, whole)
    jumped: dict[int, tuple[int, int, int]] = {}
    for c in commands:
        way = max((held(), left, whole), jumped.get(c.get("at", -1), (0, 0, 0)))
        _, left, whole = way
        if c["op"] in JUMP_OPS and c["to"] > c["at"]:
            jumped[c["to"]] = max(jumped.get(c["to"], (0, 0, 0)), way)
        if c["op"] in WAY_ENDS:
            left = whole = 0  # the next command is reached by a jump only
        elif c["op"] == "move_npc":
            walking = max(
                walking, c.get("tiles", 0) * STEP_FRAMES.get(c.get("speed"), 0)
            )
        elif c["op"] == WAIT_FOR_WALK:
            left, walking = max(0, left - walking), 0
        elif c["op"] == "delay":
            left = max(0, left - c.get("frames", 0))
        elif c["op"] == "fade" and not c.get("mode", 0) & FADE_NO_WAIT:
            left = max(0, left - (c.get("timer", 0) * FADE_FRAMES_PER_TIMER or 1))
        elif c["op"] == "music" and c.get("mode") in waits:
            out[c["at"]] = held()
            left -= held()  # one that does not hold leaves the effect sounding
        elif (started := begins(c)) is not None:
            left = whole = started
    return out


WAIT_MARGIN = 0.25


def delay_after_display(c: dict[str, Any]) -> list[dict[str, Any]]:
    """The delay after an EvtNpcDispOn / Off, less the frame FF1 PR spends on the hide or show: the
    beaten soul's flicker keeps Dawn of Souls' 6, 4 and 2 frames a turn."""
    frames = c.get("frames", 0) - PUPPET_FRAMES
    seconds = round((frames - WAIT_MARGIN) / FRAMES_PER_SECOND, 4)
    return [_real(soc_events.mnemonic("Wait"), seconds)] if frames > 0 else []


def fade(c: dict[str, Any]) -> list[dict[str, Any]]:
    """0x1B SetMapFade as FF1 PR's FadeOut / FadeIn. Measured in BizHawk (events-fade.plan,
    2026-12-01): mode & 1 fades back from the colour (else to it), & 2 white (else black), & 4 the
    event goes on at once (else it waits); the fade lasts timer x 8 frames (0: one frame; handler
    0x0805D288). FF1 PR's own rule for "go on at once" is a negative duration (Fader.FaderCommon).
    A part fade of the map alone (0x13CC's dimmed room, people and effect bright) is FF1 PR's
    ColorFade, the filter its own tent and cottage scenes darken the field with (sc_itm_16 to 18)."""
    mode = c.get("mode", 0)
    timer = c.get("timer", 0)
    frames = timer * FADE_FRAMES_PER_TIMER if timer else 1
    seconds = round(frames / FRAMES_PER_SECOND, 3)
    if mode & FADE_NO_WAIT:
        seconds = -seconds
    colour = WHITE if mode & FADE_WHITE else BLACK
    if dims_the_map(c):
        back = bool(mode & FADE_BACK)
        alpha = 0 if back else round(OPAQUE * c["amount"] / FADE_FULL)
        dim = _real(soc_events.mnemonic("ColorFade", (*colour[:3], alpha)), seconds)
        return [dim] if back else [undim(), dim]
    name = "FadeIn" if mode & FADE_BACK else "FadeOut"
    return [_real(soc_events.mnemonic(name, colour), seconds)]


def fade_frames_left(c: dict[str, Any]) -> int:
    """How long a fade still runs once the event has gone on: 0 when it waited for it."""
    if not c.get("mode", 0) & FADE_NO_WAIT:
        return 0
    return c.get("timer", 0) * FADE_FRAMES_PER_TIMER or 1


def dims_the_map(c: dict[str, Any]) -> bool:
    return c.get("what") == FADE_MAP_ONLY and c.get("amount", FADE_FULL) < FADE_FULL


def undim() -> dict[str, Any]:
    """The field filter cleared at once (FF1 PR's scenes start and end theirs so)."""
    return soc_events.mnemonic("ColorFade", (0, 0, 0, 0))


def item_pose() -> list[dict[str, Any]]:
    """The leader's action for FF1 PR's item pose (a puppet block's body)."""
    m = soc_events.mnemonic("PlayAnim", (POSE_FLIP, POSE_TIMES), (HAND_UP,))
    return [_real(m, POSE_RATE)]


def bow() -> list[dict[str, Any]]:
    """The leader's head bowed (``BOW_FRAME``), until ``pose_end``."""
    m = soc_events.mnemonic("PlayAnim", (POSE_FLIP, POSE_TIMES), (LOOK_DOWN,))
    return [_real(m, POSE_RATE)]


def is_bow(c: dict[str, Any]) -> bool:
    return (
        c["op"] == POSE_FRAME
        and c.get("npc") == STAND_IN
        and c.get("frame") == BOW_FRAME
    )


def pose_end() -> list[dict[str, Any]]:
    return [soc_events.mnemonic("CueAnim", (), (FRONT_STOP,))]


def look(direction: str) -> list[dict[str, Any]] | None:
    if direction not in DIRECTION:
        return None
    return [soc_events.mnemonic("LookAt", (DIRECTION[direction],))]


def is_pose_start(c: dict[str, Any]) -> bool:
    """Dawn of Souls' item pose starts by putting the leader's stand-in in."""
    return c["op"] == "load_pc_sprite" and c.get("member") == LEADER_MEMBER


def is_item_pose_frame(c: dict[str, Any]) -> bool:
    """The stand-in is given one of its item frames."""
    return (
        c["op"] == POSE_FRAME
        and c.get("npc") == STAND_IN
        and c.get("frame") in ITEM_POSE_FRAMES
    )


def is_pose_end(c: dict[str, Any]) -> bool:
    return c["op"] == "remove_npc" and c.get("npc") == STAND_IN


REMOVE_MEMBER = (
    1  # remove_npc's mode when its number is a party member's, not a map NPC's
)


def is_stand_in_gone(c: dict[str, Any]) -> bool:
    """The leader's stand-in taken away by his member number (0x234B, 0x2362), not by its
    place among the map's NPCs (``is_pose_end``)."""
    return (
        c["op"] == "remove_npc"
        and c.get("mode") == REMOVE_MEMBER
        and c.get("npc") == LEADER_MEMBER
    )


def multi_block(
    start: int, acts: list[tuple[int, list[dict[str, Any]]]], label: str
) -> list[dict[str, Any]]:
    """A segment (Called at ``start``) that runs each entity's own mnemonics at once, as FF1 PR's
    warp does: SetPuppet(slot, entity, its block), ExecPuppet, Return, then each block and Exit."""
    m = soc_events.mnemonic
    at = start + len(acts) + 3
    heads, bodies = [], []
    for slot, (entity, body) in enumerate(acts):
        heads.append(m("SetPuppet", (slot, entity, at)))
        bodies += [
            m("Nop", label=f"{label.removeprefix(soc_events.SEGMENT_PREFIX)}_{slot}")
        ]
        bodies += [*body, m("Exit")]
        at += len(body) + 2
    return [m("Nop", label=label), *heads, m("ExecPuppet"), m("Return"), *bodies]


def warp_acts(own_sound: bool = True) -> list[tuple[int, list[dict[str, Any]]]]:
    """FF1 PR's warp effect: the effect entity on the leader with its sound, the leader hidden.
    ``own_sound`` false: the effect is silent (0x68 modes 2 and 3 play none themselves; the event
    plays its sound where it wants it, 0x13CC before its flashes)."""
    m = soc_events.mnemonic
    return [
        (
            WARP_EFFECT_REF,
            [
                m("SetPos", (*SET_POS_ON, LEADER)),
                *([m("PlaySE", (WARP_SOUND, 1))] if own_sound else []),
                m("PlayAnim"),
                m("SetPos", SET_POS_STAY),
            ],
        ),
        (LEADER, [wait(WARP_HIDE_AFTER), m("Hide")]),
    ]


def fade_out() -> dict[str, Any]:
    return _real(soc_events.mnemonic("FadeOut", BLACK), WARP_FADE)


def uses_warp_effect(scripts: dict[str, dict[str, Any]]) -> bool:
    return any(
        mn["mnemonic"] == "SetPuppet"
        and mn["operands"]["iValues"][1] == WARP_EFFECT_REF
        for s in scripts.values()
        for mn in s.get("Mnemonics", [])
    )


def warp_effect_object(
    export: Path, object_id: int, *, over_people: bool = False
) -> dict[str, Any]:
    """FF1 PR's warp effect entity (object type 11, asset 180, off the map) with a new id.

    As FF1 PR has it, a map's own screen filter (the heat haze of Hellfire Chasm's entrance) draws again over
    all it covers, from a picture with nobody in it: whoever stands under it has a hole. ``over_people`` keeps
    it out of the filter (seen in the game, FF1 PR 1.2.1.0, 2026-12-30)."""
    data = json.loads((export / WARP_TEMPLATE).read_text(encoding="utf-8"))
    for lay in data["layers"]:
        for o in lay.get("objects", []):
            props = {p["name"]: p for p in o.get("properties", [])}
            if props.get("asset_id", {}).get("value") == WARP_EFFECT_ASSET:
                out = copy.deepcopy(o)
                out["id"] = object_id
                for p in out["properties"]:
                    if p["name"] == "entity_id":
                        p["value"] = object_id
                    if p["name"] == AFFECTED and over_people:
                        p["value"] = False
                return out
    raise ValueError("FF1 PR's warp effect entity not found")


def warp_script(
    dest: tuple[int, int],
    alt: tuple[int, tuple[int, int]] | None,
    frames: int,
) -> dict[str, Any]:
    """A warp trigger as FF1 PR's own warp tile (sc_war_30071_2): the effect, Dawn of Souls' wait
    (``frames``), a fade, then ``dest`` (PR map, point), or ``alt`` = (flag, (map, point)) when that
    flag is set (Dawn of Souls' warps on 0x99 branch on the route its start-up rolled)."""
    m = soc_events.mnemonic
    body = [m("Nop", label="Main"), wait(WARP_WAIT), m("Call", (0,)), wait(WARP_WAIT)]
    body += delay({"frames": frames})
    body.append(fade_out())
    branch_at = len(body)
    if alt is not None:
        body.append(
            m(
                "Branch",
                (alt[0], 1, 0),
                (soc_events.SCENARIO_FLAG, soc_events.EQUALS, soc_events.IMMEDIATE),
            )
        )
    body += [m("ChangeMap", dest), m("Exit")]
    if alt is not None:
        body[branch_at]["operands"]["iValues"][2] = len(body)
        body += [m("Nop"), m("ChangeMap", alt[1]), m("Exit")]
    start = len(body)
    body[2]["operands"]["iValues"][0] = start
    body += multi_block(start, warp_acts(), f"{soc_events.SEGMENT_PREFIX}warp")
    return soc_events.script(body)


# 0x23 AddMapSprite with byte 3 0xFE: Dawn of Souls' "!" balloon (sprite 0xB4) over the NPC whose event
# runs. Seen in BizHawk: one cell above the
# talker with the "!" sound, about 26 frames (the event's 30-frame delay), gone before the line opens.
# FF1 PR has no balloon: Dawn of Souls' own sprite from the player's ROM (soc_fieldsprites.DOS_ART), one
# object per map off the map, put above the talker as FF1 PR's warp puts its effect on the leader.
BALLOON_OP = "unknown_23"
BALLOON_SPRITE = 0xB4
OWN_NPC = 0xFE  # byte 3: the NPC whose event runs
BALLOON_REF = WARP_EFFECT_REF - 1
ABOVE = (
    0,
    -1,
    3,
    1,
)  # SetPos(dx, dy, 3, 1, entity): one cell above it (inferred from sc_war's 0, 0)
OFF_MAP_CELL = (-3, 0)  # where FF1 PR keeps its warp effect (x -48)
CELL = 16
# The command's own offset (s16 x, y from the talker, y down) is 8, -16 in every event that has it: seen
# half a cell right of the talker's middle and in front of the leader.
# SetPos gives the whole cell; the plugin (Offsets.cs, offsets.json) draws the rest.
BALLOON_BYTES = [255, OWN_NPC, 8, 0, 240, 255, BALLOON_SPRITE, 0, 136, 1]
# FF1 PR's depth on a layer (FieldController.UpdateVisualInstancePosition): 2 for each row up, less 0.5
# for the leader. Beside the talker the leader is a row nearer than the balloon's cell.
ROW_DEPTH = 2.0
LEADER_FRONT = 0.5
BEFORE_THE_LEADER = 3.0


def is_balloon(c: dict[str, Any]) -> bool:
    return c["op"] == BALLOON_OP and (c.get("bytes") or [0, 0])[1] == OWN_NPC


def balloon_offset(c: dict[str, Any]) -> list[float]:
    """[x, y, front] of the balloon's picture from the cell SetPos gives it (pixels, y up)."""
    x, y = (
        int.from_bytes(bytes(c["bytes"][at : at + 2]), "little", signed=True)
        for at in (2, 4)
    )
    return [x - ABOVE[0] * CELL, ABOVE[1] * CELL - y, BEFORE_THE_LEADER]


def balloon_on(entity: int) -> list[dict[str, Any]]:
    return [soc_events.mnemonic("SetPos", (*ABOVE, entity))]


def balloon_off() -> list[dict[str, Any]]:
    return [soc_events.mnemonic("SetPos", OFF_MAP_CELL)]


# 0x2362's Star Ruby: add_npc of Dawn of Souls' sprite 0x58 on the leader's stand-in (where 32),
# shifted 1 px right and 1 up every 4 frames, 8 times, then removed. Seen in
# BizHawk: it appears on the leader's sprite, ends 8 px
# right and 8 up, and loops its four sparkle pictures (12 frames each). FF1 PR moves objects by whole
# cells: Dawn of Souls' sprite from the player's ROM, one object off the map, put on the leader's
# cell where the event adds it and away where it removes it; the plugin (Drifts.cs, drifts.json)
# moves that one object by pixels along the path the event's shifts give. It is drawn before the
# leader, whose hands hold it up: offsets.json's front.
DRIFT_SPRITES = frozenset({0x58})
DRIFT_REF = BALLOON_REF - 1
DRIFT_SPRITES_BY_REF = {DRIFT_REF: 0x58}


def is_drift_add(c: dict[str, Any]) -> bool:
    return (
        c["op"] == "add_npc"
        and c.get("sprite") in DRIFT_SPRITES
        and c.get("where") == STAND_IN
    )


def drift_path(after: list[dict[str, Any]], npc: int) -> list[list[int]]:
    """[frame, x, y] from the add on (PR units, 1 a GBA pixel, y up): where the added sprite stands
    after each shift, until it is removed. ``after`` is the event's commands after the add, loops
    unrolled."""
    frame = x = y = 0
    path: list[list[int]] = []
    for c in after:
        if c["op"] == "delay":
            frame += c.get("frames", 0)
        elif c["op"] == "shift_npc" and c.get("npc") == npc:
            if c.get("axis") == "x":
                x += c.get("pixels", 0)
            else:
                y -= c.get("pixels", 0)  # GBA y down, PR y up
            if path and path[-1][0] == frame:
                path[-1] = [frame, x, y]
            else:
                path.append([frame, x, y])
        elif c["op"] == "remove_npc" and c.get("npc") == npc:
            break
    return path


DRIFT_OFFSET = [0, 0, BEFORE_THE_LEADER]


def drift_on() -> list[dict[str, Any]]:
    return [soc_events.mnemonic("SetPos", (*SET_POS_ON, LEADER))]


def uses_ref(scripts: dict[str, dict[str, Any]], ref: int) -> bool:
    return any(
        mn["mnemonic"] == "SetPuppet" and mn["operands"]["iValues"][1] == ref
        for s in scripts.values()
        for mn in s.get("Mnemonics", [])
    )


# 0x19 Loop (handler 0x0805D238, HMS Jayne instruction-disassembly/0x19.asm): the 4-byte form stores
# its count at +0x1E of the event's state; the 8-byte form takes one off and goes back unless it
# reached 0. So ``set_repeat n`` ... ``repeat`` runs the commands between them n times (count 0
# would wrap to 256: no event has one).
REPEAT_SET, REPEAT_BACK = "set_repeat", "repeat"
# 0x88 EvtNpcDispOn / 0x89 EvtNpcDispOff (handlers 0x08065DDC / 0x08065D9C): set / clear bit 0x0002
# ("shown") of the flags of the sprite that started the event (state +0x8B's sprite, MapMem+0x9174):
# FF1 PR's Show / Hide run on that NPC
DISPLAY = {"unknown_88": "Show", "unknown_89": "Hide"}
COUNT_WRAP = 256


def loops(commands: list[dict[str, Any]]) -> list[tuple[int, list[dict[str, Any]]]]:
    """Each repeat loop of an event: (how many times its body runs, the body's commands)."""
    at = {c["at"]: k for k, c in enumerate(commands)}
    out = []
    for k, c in enumerate(commands):
        if c["op"] != REPEAT_BACK or c.get("to") not in at:
            continue
        start = at[c["to"]]
        count = next(
            (
                d.get("count", 0) or COUNT_WRAP
                for d in reversed(commands[:start])
                if d["op"] == REPEAT_SET
            ),
            1,
        )
        body = commands[start:k]
        if any(d["op"] in (REPEAT_SET, REPEAT_BACK) for d in body):
            raise ValueError(f"a loop inside a loop at {c['at']}: not unrolled")
        out.append((count, body))
    return out


def unroll_repeats(commands: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each ``repeat`` replaced by the copies its loop still runs (its body is there once), placed
    between the repeat and the next command; FF1 PR's scripts have no counted loop of their own
    that waits between turns, and every Dawn of Souls count is fixed. Jumps into the body still
    land on its first copy; the ``set_repeat`` stays (a jump may land on it, it does nothing)."""
    bodies = {id(body[-1]) if body else None: (n, body) for n, body in loops(commands)}
    out: list[dict[str, Any]] = []
    for k, c in enumerate(commands):
        if c["op"] != REPEAT_BACK:
            out.append(c)
            continue
        prev = commands[k - 1] if k else None
        n, body = bodies.get(id(prev), (1, []))
        if not body:
            continue
        nxt = commands[k + 1]["at"] if k + 1 < len(commands) else c["at"] + c["size"]
        step = (nxt - c["at"]) / ((n - 1) * len(body) + 1)
        moved = 0
        for _ in range(n - 1):
            for d in body:
                moved += 1
                e = {**d, "at": c["at"] + moved * step}
                out.append(e)
    return out


# 0x21 NpcDirChange (state) and 0x1F set_npc_frame (one frame, held until 0x20 NpcWaitCancel) on an
# NPC: states 0-3 are its facings, in the map's order (down, up, right, left; each sprite's state
# table at +0xA of its arrangement, started by 0x08014750), stepping in place. A held frame f shows
# the facing whose pair holds it (f // 2 for every sprite these events use: the giant 0x66, the
# robots 0x2B/0x2C; seen 2026-12-01, frame 4 faces right). FF1 PR: LookAt on that NPC. States 4+
# and frames 8+ are a sprite's own actions (arms up): no facing, not built here.
POSE_STATE, POSE_FRAME, POSE_RELEASE = "unknown_21", "set_npc_frame", "unknown_20"
STATE_FACING = ("down", "up", "right", "left")
FRAMES_PER_FACING = 2


def pose_npc(c: dict[str, Any]) -> int | None:
    """The NPC a pose command acts on (0x20 and 0x21 keep it in their first byte)."""
    return c.get("npc", (c.get("bytes") or [None])[0])


def pose_facing(c: dict[str, Any]) -> str | None:
    """The facing a 0x21 state or a held frame shows, or None (an action, not a facing)."""
    if c["op"] == POSE_STATE:
        state = (c.get("bytes") or [0, 0xFF])[1]
    elif c["op"] == POSE_FRAME:
        state = c.get("frame", 0) // FRAMES_PER_FACING
    else:
        return None
    return STATE_FACING[state] if state < len(STATE_FACING) else None
