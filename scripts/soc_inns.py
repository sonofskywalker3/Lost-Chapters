"""Whisperwind's inns and chapel in FF1 Pixel Remaster, at Dawn of Souls' prices.

Dawn of Souls' inn events (0x233C on 0x7D, 0x23F4 on Mysidia's 0x86) and chapel (0x138A on 0x7E)
run the main game's inn and chapel routines at 1000 gil (the per-map price, ROM 0x0805DC94 and
0x0805DD50): a full rest, then the party is put outside (0xAF (27, 8), 0xB6 (38, 27)) without a
warp point being set; the chapel revives the fallen. FF1 PR has the same two flows as scripts
(Cornelia's inn ``sc_sty_20021_1``, chapel ``sc_chu_0001``, FF1 PR 1.2.1.0): they charge the
``coefficient`` of the product whose group is their price operand (inns 101-107, chapels
201-206). Here they charge a new 1000-gil group each. The inn keeps the PR inn's window, its rest and
its music, without its walk to the beds (set for Cornelia's room) and without ``AddTelepoCache``, as
Dawn of Souls sets no warp point.

The words are the event's own lines in the ROM's languages (``event_lines``), not FF1 PR's
``MSG_MAP0A01_*``: those say the same in the USA ROM's inns, and something else in most other languages.
FF1 PR fills ``(KINGAKU)`` (the price of the last SetGilTag) and ``(SITAI)`` (the
fallen member) in every message, whatever its key (MessageManager.GetMessage, 1.2.1.0). One line's key is
in FF1 PR's code: whom to raise, said by its command for the choice of members (``CHOOSE_FALLEN``). The
chapel's script carries the event's key beside that command, and the plugin has it said (``Raising.cs``);
without the plugin the line is FF1 PR's.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import soc_events
import soc_ids

INN_EVENTS = frozenset({0x233C, 0x23F4})
CHAPEL_EVENTS = frozenset({0x138A})
PRICE = 1000  # Dawn of Souls' Whisperwind inns and chapel (ROM per-map price tables)
INN_PRICE_GROUP = soc_ids.first("product_group", "price")
CHAPEL_PRICE_GROUP = INN_PRICE_GROUP + 1
CHAPEL_TEMPLATE = ("map_20021", "Map_20021_7", "sc_chu_0001")
PR_CHAPEL_PRICE_GROUP = 201
# the inns' and the chapel's lines, by their dialogue number (the same in every ROM)
ASK, DECLINE, GOOD_NIGHT, NO_GIL = 626, 259, 261, 262
NONE_FALLEN, ONE_FALLEN, RAISE_PRICE, ARISE = 264, 265, 260, 257
# FF1 PR's chapel script's lines -> the event's
CHAPEL_LINES = {
    "MSG_MAP0A01_04": NO_GIL,
    "MSG_MAP0A01_05": ARISE,
    "MSG_MAP0A01_06": RAISE_PRICE,
    "MSG_MAP0A01_08": NONE_FALLEN,
    "MSG_MAP0A01_09": ONE_FALLEN,
}
# The line that asks whom to raise: the command names MSG_MAP0A01_07 itself, for every chapel. It reads its
# name alone of its texts (External.Misc.SystemCall, FF1 PR 1.2.1.0): the next place is the plugin's
ASK_WHOM = 263
CHOOSE_FALLEN = "教会：対象選択"
OWN_LINE_PLACE = 1
# what Dawn of Souls fills by number -> what FF1 PR fills
FIELDS = {"%1": "(KINGAKU)", "%2": "(SITAI)"}
INN_BGM = 80  # the PR inn's rest jingle
INN_SCENE_REFERENCE = (
    "pr: sc_sty_20021_1"  # the scene ends in FF1 PR's own inn order (soc_event_audit)
)
# Dawn of Souls' inn sounds as FF1 PR effects (soc_npcs.GBA_SOUND_TO_PR): Reject 0x66, Cashier 0x74
SE_REJECT, SE_CASHIER = 4, 7
SE_ONCE, SE_NOT_KEPT = 1, soc_events.SE_NOT_KEPT
CASHIER_PAUSE_FRAMES = 30  # after the Cashier has ended, before the good-night line
REMOVE_ALL_CONDITIONS = 4  # the PR inn's RemoveCondition operand
PAID = 1  # MapLocalVariable after RemoveGil when the party could pay (the PR inn's own test)
SELECTION, LOCAL = "MessageSelection", "MapLocalVariable"


@dataclass(frozen=True)
class Lines:
    """An event's own lines: the key of each dialogue number, and the text of each key."""

    keys: dict[int, str]
    text: dict[str, str]


def event_lines(event: int, commands: list[dict[str, Any]]) -> Lines:
    """The lines of an inn's or chapel's event, keyed by their place in it as a translated event's are
    (soc_npcs.translate). A line the event says twice, on two ways through it, has its first place."""
    keys: dict[int, str] = {}
    text: dict[str, str] = {}
    said = [c for c in commands if c["op"] == "load_text"]
    for n, c in enumerate(said):
        if c["text"] in keys:
            continue
        key = keys[c["text"]] = f"MSG_SOC_EV_{event:04X}_{n}"
        line = soc_events.pr_text(c["string"])
        for theirs, ours in FIELDS.items():
            line = line.replace(theirs, ours)
        text[key] = line
    return Lines(keys, text)


def _branch(value: int, var: str) -> dict[str, Any]:
    return soc_events.mnemonic(
        "Branch", (0, value, 0), (var, soc_events.EQUALS, soc_events.IMMEDIATE)
    )


# Dawn of Souls walks the party to the bed before the rest (move_party after the good-night line);
# FF1 PR's own scripts walk the party leader as puppet entity -1001 (sc_e_0001)
PLAYER_ENTITY = (
    -1001
)  # the party leader (sc_e_0001: SetPuppet 1, -1001; entity 0 moves the camera)
# The picture's own puppet: while a script runs FF1 PR's camera follows this one, not the leader
# (EventActionScript.ChangeCameraTargetToScrollDummy), so its scripts walk both (sc_e_0007,
# sc_sty_20021_1's move_PCandcam). Dawn of Souls' picture stays on the party.
CAMERA_ENTITY = 0
WALK_PACE = 0  # soc_npcs.MOVE_PACE
MOVE_DIRECTION = {"up": 0, "right": 1, "down": 2, "left": 3}  # soc_npcs.MOVE_DIRECTION
WALK_LABEL = f"{soc_events.SEGMENT_PREFIX}inn_walk"


def bed_walk(commands: list[dict[str, Any]]) -> list[tuple[str, int]]:
    """The party's walk to the bed in a GBA inn event: (direction, cells) of each move_party.
    The counter is solid in both games, so both parties talk from the cell below it."""
    return [
        (c["direction"], c["tiles"])
        for c in commands
        if c["op"] == "move_party" and c.get("tiles")
    ]


# after the walk Dawn of Souls turns the party to face down and waits 38 frames before the rest
# (0x233C / 0x23F4: face_party down, delay 38)
BED_FACING, BED_PAUSE_FRAMES = "down", 38


def inn_script(
    outside: tuple[int, int],
    keys: dict[int, str],
    walk: list[tuple[str, int]] | None = None,
    event: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, list[list[int]]]]]:
    """Ask (``keys``: the event's lines), charge, walk to the bed (``walk``, Dawn of Souls' route), face down and pause, play the
    rest scene of ``event`` (soc_inn_scene: the stand-ins, the dark, the heal, the wake), and put
    the party at ``outside`` (PR map, arrival point). Also the scene's puppet drift cues (for
    puppet_drifts.json). Dawn of Souls keeps the town's music until the scene fades it at bedtime."""
    import soc_event_kinds
    import soc_inn_scene

    m = soc_events.mnemonic
    body = [
        m("Nop", label="Main"),
        m("SetGilTag", (INN_PRICE_GROUP,)),
        m("Msg", strings=(keys[ASK],)),
        m("Select"),
        _branch(0, SELECTION),  # yes: on to the charge (patched below)
        m("Msg", strings=(keys[DECLINE],)),
        m("Exit"),
        m("Nop"),  # 7: yes
        m("RemoveGil", (INN_PRICE_GROUP,)),
        _branch(PAID, LOCAL),  # paid: on to the rest (patched below)
        m("PlaySE", (SE_REJECT, SE_ONCE, SE_NOT_KEPT)),  # Dawn of Souls' Reject (0x66)
        m("Msg", strings=(keys[NO_GIL],)),
        m("Exit"),
        m("Nop"),  # 13: paid
        m(
            "PlaySE", (SE_CASHIER, SE_ONCE, SE_NOT_KEPT)
        ),  # Dawn of Souls' Cashier (0x74); its wait does not hold (soc_event_kinds.EFFECT_WAIT_MODE)
        *soc_event_kinds.delay({"frames": CASHIER_PAUSE_FRAMES}),
        m("Msg", strings=(keys[GOOD_NIGHT],)),
        m("MsgClose"),
        *([m("Call", (0,))] if walk else []),
        *soc_event_kinds.delay({"frames": BED_PAUSE_FRAMES}),
    ]
    body[4]["operands"]["iValues"][2] = 7
    body[9]["operands"]["iValues"][2] = 13
    cues: list[dict[str, list[list[int]]]] = []
    if event is not None:
        scene_cmds, after = soc_inn_scene.routine(event)
        scene = soc_inn_scene.translate(scene_cmds + after, len(body))
        body += scene.main
        body += [m("ChangeMap", outside), m("Exit")]
        body[-2]["comment"] = INN_SCENE_REFERENCE
        body += scene.assemble(len(body), f"{soc_events.SEGMENT_PREFIX}inn_scene")
        cues = scene.cues
    else:
        body += [
            m("FadeOut", (0, 0, 0, 255)),
            m("PlayBGM", (INN_BGM, 1)),
            m("Wait"),
            m("RecoveryHP"),
            m("RecoveryMP"),
            m("RemoveCondition", (REMOVE_ALL_CONDITIONS,)),
            m("ChangeMap", outside),
            m("Exit"),
        ]
    if walk:
        call = next(i for i, x in enumerate(body) if x["mnemonic"] == "Call")
        start = len(body)
        moves = [m("Move", (MOVE_DIRECTION[d], n, WALK_PACE)) for d, n in walk]
        facing = soc_event_kinds.look(BED_FACING) or []
        acts = [(CAMERA_ENTITY, moves), (PLAYER_ENTITY, [*moves, *facing])]
        body += soc_event_kinds.multi_block(start, acts, WALK_LABEL)
        body[call]["operands"]["iValues"][0] = start
    return soc_events.script(body), cues


def chapel_script(export: Path, keys: dict[int, str]) -> dict[str, Any]:
    """FF1 PR's own chapel, charging the 1000-gil group and saying the event's lines (``keys``)."""
    import soc_tilesets

    group, name, script = CHAPEL_TEMPLATE
    data = json.loads(
        (soc_tilesets.res(export, group) / name / f"{script}.json").read_text(
            encoding="utf-8"
        )
    )
    out = copy.deepcopy(data)
    for mn in out["Mnemonics"]:
        if mn["mnemonic"] in ("SetGilTag", "RemoveGil"):
            ints = mn["operands"]["iValues"]
            if ints and ints[0] == PR_CHAPEL_PRICE_GROUP:
                ints[0] = CHAPEL_PRICE_GROUP
        if mn["mnemonic"] == "Msg":
            said = mn["operands"]["sValues"]
            said[0] = keys[CHAPEL_LINES[said[0]]]
        if mn["operands"]["sValues"][:1] == [CHOOSE_FALLEN]:
            mn["operands"]["sValues"][OWN_LINE_PLACE] = keys[ASK_WHOM]
    return out


def price_rows(first_product: int) -> list[list[str]]:
    """``product`` rows giving the two new price groups their 1000 gil."""
    return [
        [str(first_product), "0", str(INN_PRICE_GROUP), str(PRICE), "0"],
        [str(first_product + 1), "0", str(CHAPEL_PRICE_GROUP), str(PRICE), "0"],
    ]


def outside_of(
    commands: list[dict[str, Any]], change_map: Any
) -> tuple[int, int] | None:
    """Where the GBA inn puts the party after the rest: its load_map, as a PR place."""
    for c in commands:
        if c["op"] == "load_map":
            return change_map(c)
    return None
