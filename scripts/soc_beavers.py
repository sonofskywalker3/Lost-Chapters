"""Whisperwind 0xC8's giant beavers, as Dawn of Souls plays them.

Read in the ROM (handlers 0x80-0x87, and the HMS Jayne notes): the sage asks
for R beavers in the right-hand room and L in the left-hand one (each 1-10, rolled on a
fresh entry); talking to a beaver sends it to the right room on Yes, the left on
No (0x81), and talking to one in a room sends it back out; when the counts match exactly (0x86)
the stairs appear, and a wrong count sends every beaver back out.

Read in the ROM's routines
and seen in the emulator:

- 0x80 (EvtGBWorkInit, 0x08062084), the floor's start-up, on every load: unless the field is being restored
  (MapMem+0x43C = 1: a save loaded on the floor), it rolls R and L (1-10 each), sets the stage to 0, both
  led counts to 0 and empties the 30 room slots (VarMem+0x724-0x755). Restored, it keeps them all and gives
  each beaver held in a slot its room's wander box (left (10,16)-(22,19) if its x <= 26, else right
  (31,17)-(43,19)).
- 0x81 (EvtGBGotoRoom, 0x080621FC): the beaver walks a fixed path of three legs at 4 frames a cell and,
  once it is off the screen, stands at its end cell (``slot``; seen: walk3 "out"); its wander box becomes the
  room's (or the open area's again) and the slot list and led count follow. Paths: ``walk_path``.
- 0x2347's wrong answer: fade out, ``load_map`` 200 at (27,24), fade in: a fresh load of the floor, so
  new counts, stage 0 (the sage asks again), every beaver back at its start.

Here: a beaver in a room is shown and wanders in that room; "in a room" is its gone flag
(``soc_trial``, not used to hide beavers) and the right room a flag of its own. The script sets them and
the walk cue (``WALK_FLAG``) and waits; the plugin (Beavers.cs) walks the beaver on ``walk_path`` (at
once to ``slot`` once it is off the camera, as the original), gives it the room's area (``ROOM_BOXES``,
built as move areas ``ROOM_AREA_IDS``) and clears the cue. On a load onto the same floor (a save) the
plugin puts each beaver held in a room back in it. R and L are rolled when the sage first asks after a
fresh load; the wrong answer clears the floor's task flags and reloads the map as FF1 PR's own
warp ``sc_war_30071_2`` reloads its map (fade out, ChangeMap to its own map with skipFade 0 and no arrival
script: the load fades in; the script ends at the ChangeMap).
"""

from __future__ import annotations

from typing import Any

import soc_event_kinds
import soc_events
import soc_flags
import soc_trial

BEAVER_MAP = 0xC8
BEAVER_EVENT = 0x2346
SAGE_EVENT = 0x2347
GOTO_ROOM = "unknown_81"  # mode 0 left room, 1 right room, 2 back out
IN_ROOM = "unknown_82"  # on to its target unless the beaver is in a room
SAGE_TEXT = (
    "unknown_85"  # mode 0 the task, 1 his asking again, 0xFF a beaver's own line
)
COUNTS_MATCH = "unknown_86"  # on to its target unless the counts match
LEFT, RIGHT, OUT = 0, 1, 2
ASK, AGAIN = 0, 1

RIGHT_FLAG_FIRST = (
    soc_flags.BEAVER_RIGHT_FIRST
)  # + NPC: the beaver went to the right room
MATCH_FLAG = soc_flags.BEAVER_MATCH
ROLLED_FLAG = soc_flags.BEAVER_ROLLED  # R and L rolled this visit
COUNT_VARS = (9, 10)  # ScenarioVariable: R, L (+1, so 0 means not rolled)
BEAVER_SLOTS = 30
WALK_FLAG = (
    soc_flags.BEAVER_WALK
)  # set by the script, cleared by the plugin when the walk is done
# the script looks at the cue every quarter second, at most 10 s (the plugin ends a walk by 8 s);
# unrolled, so each look is two mnemonics: 2-frame looks made each beaver's script 0.7 MB
WALK_WAIT_FRAMES = 15
WALK_WAIT_STEPS = 40

# 0x81's geometry (0x080621FC, read; the ends seen in walk/walk3): the rooms' wander boxes (x1, y1, x2, y2),
# the column each side's path runs up or down, the slot of the n-th beaver in a room, and the cell a
# beaver sent out ends on. A beaver is on the left side when its x <= LEFT_MAX_X (0x80 and 0x81 both).
LEFT_MAX_X = 26
ROOM_BOXES = {LEFT: (10, 16, 22, 19), RIGHT: (31, 17, 43, 19)}
PATH_COLUMN = {LEFT: 10, RIGHT: 43}
OUT_ROW = 35
OUT_END_X = {LEFT: 26, RIGHT: 28}
SLOTS_PER_ROW = 10
ROOM_AREA_IDS = {
    LEFT: 400,
    RIGHT: 401,
}  # move-area object ids, past every NPC's own (200 + n)

ASK_KEY = "MSG_SOC_BEAVER_ASK"
AGAIN_KEY = "MSG_SOC_BEAVER_AGAIN"
TEMPLATE_KEYS = {"ask": "MSG_SOC_BEAVER_T_ASK", "again": "MSG_SOC_BEAVER_T_AGAIN"}


def right_flag(npc: int) -> int:
    if not 0 <= npc < BEAVER_SLOTS + 1:
        raise ValueError(f"NPC {npc} has no right-room flag")
    return RIGHT_FLAG_FIRST + npc


FLOOR_FLAGS = (
    *range(RIGHT_FLAG_FIRST, RIGHT_FLAG_FIRST + BEAVER_SLOTS + 1),
    MATCH_FLAG,
    ROLLED_FLAG,
    WALK_FLAG,  # never left set by a walk cut short
)


def slot(side: int, n: int) -> tuple[int, int]:
    """The cell 0x81 puts the n-th beaver led into a room on (n counts those already there, phase 1)
    once it is off the screen."""
    col, row = n % SLOTS_PER_ROW, n // SLOTS_PER_ROW
    x1, y1, x2, _ = ROOM_BOXES[side]
    return (x2 - col, y1 + row) if side == LEFT else (x1 + col, y1 + row)


def walk_path(start: tuple[int, int], mode: int, n: int = 0) -> list[tuple[int, int]]:
    """0x81's three legs from ``start``: along its row to the side's column, along the column, then
    across: into a room (``mode`` LEFT or RIGHT, ``n`` beavers already there) or out (OUT: the side
    is the one ``start`` is on). The original's last leg can run on past the end, through the wall,
    until the beaver is off the screen (a negative count read as unsigned): a bug, not copied."""
    x, y = start
    side = (LEFT if x <= LEFT_MAX_X else RIGHT) if mode == OUT else mode
    col = PATH_COLUMN[side]
    end = (OUT_END_X[side], OUT_ROW) if mode == OUT else slot(side, n)
    return [(col, y), (col, end[1]), end]


def texts(task: dict[str, Any]) -> dict[str, str]:
    """The sage's templates under their keys, and stand-ins for the lines the plugin writes."""
    out = {
        TEMPLATE_KEYS[k]: soc_trial.template_text(v.replace("%2d", "%d"))
        for k, v in task["texts"].items()
    }
    out[ASK_KEY] = out[TEMPLATE_KEYS["ask"]]
    out[AGAIN_KEY] = out[TEMPLATE_KEYS["again"]]
    return out


def visits_entry(
    task: dict[str, Any], map_id: int, beavers: list[int], entities: list[int]
) -> dict[str, Any]:
    """What the plugin needs (visits.json ``beavers``); ``entities``: each beaver's entity id."""
    if len(entities) != len(beavers):
        raise ValueError("every beaver needs its entity id")
    return {
        "map": map_id,
        "beavers": beavers,
        "entities": entities,
        "gone_first": soc_trial.GONE_FIRST,
        "right_first": RIGHT_FLAG_FIRST,
        "match_flag": MATCH_FLAG,
        "rolled_flag": ROLLED_FLAG,
        "vars": list(COUNT_VARS),
        "most": task["most"],
        "ask_key": ASK_KEY,
        "again_key": AGAIN_KEY,
        "templates": TEMPLATE_KEYS,
        "walk_flag": WALK_FLAG,
        "left_max_x": LEFT_MAX_X,
        "room_areas": [ROOM_AREA_IDS[LEFT], ROOM_AREA_IDS[RIGHT]],
        "room_boxes": [list(ROOM_BOXES[LEFT]), list(ROOM_BOXES[RIGHT])],
        "path_columns": [PATH_COLUMN[LEFT], PATH_COLUMN[RIGHT]],
        "out_ends": [[OUT_END_X[LEFT], OUT_ROW], [OUT_END_X[RIGHT], OUT_ROW]],
        "slots_per_row": SLOTS_PER_ROW,
        "floor_mark": [soc_flags.FLOOR_MARK_FIRST, soc_flags.FLOOR_MARK_BITS],
        "floor_number": BEAVER_MAP,
    }


def goto_room(npc: int, mode: int, at: int) -> list[dict[str, Any]]:
    """Mnemonics for 0x81 on beaver ``npc``, starting at script index ``at``: its room flags, the walk
    cue, then wait until the plugin has walked it (Beavers.cs clears the cue)."""
    m = soc_events.mnemonic
    gone, right = soc_trial.gone_flag(npc), right_flag(npc)
    if mode == OUT:
        flags = [soc_events.clear_flag(gone), soc_events.clear_flag(right)]
    else:
        side = (
            m("SetFlag", (right,), (soc_events.SCENARIO_FLAG,))
            if mode == RIGHT
            else soc_events.clear_flag(right)
        )
        flags = [m("SetFlag", (gone,), (soc_events.SCENARIO_FLAG,)), side]
    body = [*flags, m("SetFlag", (WALK_FLAG,), (soc_events.SCENARIO_FLAG,))]
    done = at + len(body) + 2 * WALK_WAIT_STEPS
    for _ in range(WALK_WAIT_STEPS):
        body.append(
            soc_event_kinds.wait(WALK_WAIT_FRAMES / soc_event_kinds.FRAMES_PER_SECOND)
        )
        body.append(
            m(
                "Branch",
                (WALK_FLAG, 0, done),
                (soc_events.SCENARIO_FLAG, soc_events.EQUALS, soc_events.IMMEDIATE),
            )
        )
    body.append(
        m("Nop")
    )  # what a Branch lands on is not run (soc_events.floor_mark_body)
    return body


# ChangeMap iValues[3] is skipFade (External.Misc$$ChangeMap); 0: the load fades in by itself, as FF1 PR's
# own warp reloading its map (sc_war_30071_2). The script ends at the ChangeMap.
RELOAD_SKIP_FADE = 0
TASK_FLAGS_RESET_BY_LOAD = (MATCH_FLAG, ROLLED_FLAG, *soc_flags.STAGE_FLAGS)


def reset(beavers: list[int]) -> list[dict[str, Any]]:
    """The wrong answer's fresh load (0x80 without the restore): every beaver out of the rooms, the
    stage back to 0 and the counts to be rolled again; the map change after it puts the beavers back
    on their start cells."""
    out = []
    for n in beavers:
        out += [
            soc_events.clear_flag(soc_trial.gone_flag(n)),
            soc_events.clear_flag(right_flag(n)),
        ]
    out += [soc_events.clear_flag(f) for f in TASK_FLAGS_RESET_BY_LOAD]
    return out
