"""Map scripts, event objects and text for the Soul of Chaos maps in FF1 Pixel Remaster.

Built the way the PR's own maps do it (FF1 PR 1.2.1.0 export): a map script branches on a flag
(``Branch``: flag category, number, value, the mnemonic to go to) and switches an entity set on
(``SetEntities``); a locked door is an invisible event object (type 5) that blocks its cell and
shows a message when the party talks to it (Chaos Shrine's locked door, ``ev_e_0002``).
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import soc_floor

SCENARIO_FLAG = "ScenarioFlag1"
EQUALS = "＝"  # the PR's own comparison operand (full-width)
IMMEDIATE = "imm"
OPERANDS = 8
OBJ_EVENT = 5  # an event object: no picture of its own when asset_id is 0
# Chaos Shrine's locked door: the event object to copy (FF1 PR 1.2.1.0)
LOCKED_DOOR = ("map_30011", "Map_30011_1", "ev_e_0002", "MSG_CHS_04")
PAGE_BREAK = "<P>\\n"  # a new text box; the PR's text files keep "\n" as two characters
BLANK_LINES = re.compile(r"\n\s*\n+")


def mnemonic(
    name: str,
    ints: tuple[int, ...] = (),
    strings: tuple[str, ...] = (),
    label: str = "",
) -> dict[str, Any]:
    if name == "Nop":
        operands: dict[str, list[Any]] = {"iValues": [], "rValues": [], "sValues": []}
    else:
        operands = {
            "iValues": [*ints, *[0] * (OPERANDS - len(ints))],
            "rValues": [0.0] * OPERANDS,
            "sValues": [*strings, *[""] * (OPERANDS - len(strings))],
        }
    return {
        "label": label,
        "mnemonic": name,
        "operands": operands,
        "type": 1,
        "comment": "",
    }


SEGMENT_PREFIX = (
    "seg_"  # a label that starts a segment of its own (a block other code Calls)
)


# what may stand between two FadeIns without the player seeing or hearing it
UNSEEN = frozenset({"Nop", "SetFlag", "Calc", "SetEntities"})
CASTING = frozenset({"Nop", "SetPuppet", "ExecPuppet", "Show", "Hide"})
BLOCK_ENDS = frozenset({"Return", "Exit"})
PUPPET_BLOCK = 2  # SetPuppet's third number: the address of the puppet's own block


def only_casts(mnemonics: list[dict[str, Any]], at: int) -> bool:
    """The block at ``at`` does nothing but show and hide people."""
    for mn in mnemonics[at:]:
        name = mn["mnemonic"]
        if name in BLOCK_ENDS:
            return True
        if name not in CASTING:
            return False
        if name == "SetPuppet" and not only_casts(
            mnemonics, mn["operands"]["iValues"][PUPPET_BLOCK]
        ):
            return False
    return False


def light_once(mnemonics: list[dict[str, Any]]) -> None:
    """The instant FadeIn from black that FF1 PR's after-battle scripts start with is left out (a Nop
    in its place, so no address moves) when the event's own FadeIn follows with nothing seen in
    between: FF1 PR fades from the opacity it finds (FadeManager.FadeIn), so after the first one
    the event's own from white had nothing to show."""
    lit_at = None
    for i, mn in enumerate(mnemonics):
        name, operands = mn["mnemonic"], mn["operands"]
        if name == "FadeIn":
            if lit_at is not None:
                mnemonics[lit_at] = mnemonic("Nop", label=mnemonics[lit_at]["label"])
            instant_black = (
                not any(operands["iValues"][:3]) and not operands["rValues"][0]
            )
            lit_at = i if instant_black else None
        elif name == "Call" and only_casts(mnemonics, operands["iValues"][0]):
            continue
        elif name not in UNSEEN:
            lit_at = None


def script(mnemonics: list[dict[str, Any]]) -> dict[str, Any]:
    """A script whose segments are Main and each block labelled ``seg_...`` (as FF1 PR's own
    scripts list the blocks their Calls and SetPuppets run, sc_map_30031_1)."""
    check_party_poses(mnemonics)
    light_once(mnemonics)
    names = declared_locals(mnemonics)
    starts = [0] + [
        i
        for i, mn in enumerate(mnemonics)
        if i > 0 and mn["label"].startswith(SEGMENT_PREFIX)
    ]
    ends = starts[1:] + [len(mnemonics)]
    return {
        "Segments": [
            {
                "Label": "Main" if s == 0 else mnemonics[s]["label"],
                "EntryPoint": s,
                "Count": e - s,
            }
            for s, e in zip(starts, ends)
        ],
        # FF1 PR keeps a script's local variables in the slots it declares (sc_b_0044 declares
        # two): one for each index the script reads or writes
        "ScriptLocal": names,
        "ScriptLocalValue": [0]
        * (local_slots(mnemonics) if names == puppet_local(mnemonics) else len(names)),
        "Animations": [],
        "Mnemonics": mnemonics,
    }


SE_NOT_KEPT = -1  # PlaySE's slot: none
SE_SLOT = 2  # where PlaySE keeps the script-local slot of its sound


def declared_locals(mnemonics: list[dict[str, Any]]) -> list[str]:
    """The script-locals to declare. Refuses a PlaySE that keeps its sound in a slot nobody declares: the
    script stops there and the event never ends."""
    names = [f"{LOCAL_NAME}{k}" for k in range(local_slots(mnemonics))]
    names = names or puppet_local(mnemonics)
    for mn in mnemonics:
        if mn["mnemonic"] == "PlaySE" and mn["operands"]["iValues"][SE_SLOT] >= len(
            names
        ):
            raise ValueError("PlaySE keeps its sound in no declared slot")
    return names


# the clips all twelve party characters have (anim_info.json of MO_FF1_P001_C00 to P012_C00)
PARTY_CLIPS = frozenset(
    {
        *(
            "Default",
            "WalkB",
            "WalkL",
            "WalkR",
            "banzai",
            "crystal_revival",
            "front_rev",
        ),
        *("front_stop", "left_hand_up", "look_down", "right_hand_up", "run_right"),
    }
)
PARTY = frozenset(
    {-1001, -1002, -1003, -1004}
)  # the puppet ids of the leader and the members
PLAYS = frozenset({"PlayAnim", "CueAnim", "Move"})


def check_party_poses(mnemonics: list[dict[str, Any]]) -> None:
    """Refuse a party animation no clip defines (these scripts carry no Animations of their own: it
    would show nothing) and a PlayAnim that waits for its end (iValues[1] 0 or more): the next
    animation on the same character replaces it and the event never ends."""
    for m in mnemonics:
        if m["mnemonic"] != "SetPuppet" or m["operands"]["iValues"][1] not in PARTY:
            continue
        for act in mnemonics[m["operands"]["iValues"][2] :]:
            if act["mnemonic"] == "Exit":
                break
            name = act["operands"]["sValues"][0] if act["operands"]["sValues"] else ""
            if act["mnemonic"] not in PLAYS:
                continue
            if name and name not in PARTY_CLIPS:
                raise ValueError(f"no clip of the party's is called {name!r}")
            if act["mnemonic"] == "PlayAnim" and act["operands"]["iValues"][1] >= 0:
                raise ValueError(f"the party's {name!r} waits for its end")


LOCAL_CATEGORY, LOCAL_NAME = "ScriptLocalVariable", "Local"

# FF1 PR's warp tile (sc_war_30071_2) declares one script-local and runs its effect through
# ExecPuppet. The same script declaring none stalls at the puppets in the game and never
# changes map (2026-12-01, build 1.2.1.0: two launches, order and cell swapped).
PUPPET_LOCAL = ("１",)
PUPPET_MNEMONICS = frozenset({"SetPuppet", "ExecPuppet"})


def puppet_local(mnemonics: list[dict[str, Any]]) -> list[str]:
    """The script-local a script running puppets declares, as FF1 PR's warp does."""
    runs = any(m["mnemonic"] in PUPPET_MNEMONICS for m in mnemonics)
    return list(PUPPET_LOCAL) if runs else []


def local_slots(mnemonics: list[dict[str, Any]]) -> int:
    """How many script-local variables the mnemonics use (the highest index + 1)."""
    used = [
        m["operands"]["iValues"][0]
        for m in mnemonics
        if LOCAL_CATEGORY in (m.get("operands", {}).get("sValues") or [])
    ]
    return max(used) + 1 if used else 0


BY_FACING = "BranchByPlayerDirection"
# where each control-flow mnemonic keeps its target addresses (indexes into the script). By the
# decompile (rva 0x8BE6E0) BranchByPlayerDirection goes to iValues[0] when the leader faces up,
# [1] right, [2] down, [3] left: soc_event_kinds.DIRECTION's numbers
TARGET_SLOTS: dict[str, tuple[int, ...]] = {
    "Branch": (2,),
    "Jump": (0,),
    "Call": (0,),
    "SetPuppet": (2,),
    BY_FACING: (0, 1, 2, 3),
}


def relocate(mnemonics: list[dict[str, Any]], offset: int) -> list[dict[str, Any]]:
    """A script's mnemonics moved ``offset`` places on: every target shifted with them (to put
    a translated script inside another, as a map script's tail)."""
    out = copy.deepcopy(mnemonics)
    for m in out:
        for slot in TARGET_SLOTS.get(m["mnemonic"], ()):
            m["operands"]["iValues"][slot] += offset
    return out


def insert(script: dict[str, Any], at: int, new: list[dict[str, Any]]) -> None:
    """``new`` put before the mnemonic at ``at``, in place. Every target after it moves on with it; a jump
    to ``at`` itself runs ``new`` first."""
    ms = script["Mnemonics"]
    for m in ms:
        for slot in TARGET_SLOTS.get(m["mnemonic"], ()):
            if m["operands"]["iValues"][slot] > at:
                m["operands"]["iValues"][slot] += len(new)
    ms[at:at] = new


def gated_map_script(flag: int, entity_set: str) -> dict[str, Any]:
    """A map script that switches ``entity_set`` on while ScenarioFlag1 ``flag`` is clear."""
    return gates_map_script([(flag, 0, entity_set)])


ASSIGN, IMMEDIATE_VALUE = "←", "imm"


def clear_flag(flag: int) -> dict[str, Any]:
    """ScenarioFlag1 ``flag`` set to 0. FF1 PR's own scripts never clear a scenario flag, and
    ResetFlag (FF4 PR's) did nothing in FF1 PR 1.2.1.0 (checked); this is the assignment its
    scripts make to map variables (Calc ... MapLocalVariable ← imm)."""
    return mnemonic("Calc", (flag, 0), (SCENARIO_FLAG, ASSIGN, IMMEDIATE_VALUE))


@dataclass(frozen=True)
class FloorMark:
    """Flags that belong to the floor the party is on (Dawn of Souls keeps a floor's task flags
    only while the party is on it): reset when it arrives on another floor. Which floor it is on
    is kept as a number in ``bits`` flags from ``first``."""

    number: int
    first: int
    bits: int
    floor_flags: tuple[int, ...]


def floor_mark_body(mark: FloorMark) -> list[dict[str, Any]]:
    """Mnemonics, to run first: if the floor kept is not ``mark.number``, reset the floor's flags
    and keep this one."""
    values = [(mark.number >> b) & 1 for b in range(mark.bits)]
    head: list[dict[str, Any]] = []
    reset = [
        *(clear_flag(f) for f in mark.floor_flags),
        *(
            mnemonic("SetFlag", (mark.first + b,), (SCENARIO_FLAG,))
            if v
            else clear_flag(mark.first + b)
            for b, v in enumerate(values)
        ),
    ]
    # each bit: if it differs, go to the reset; all equal: jump past it
    start = 2  # after the script's Nop and SysCall
    reset_at = start + mark.bits + 1
    for b, v in enumerate(values):
        head.append(
            mnemonic(
                "Branch",
                (mark.first + b, 1 - v, reset_at),
                (SCENARIO_FLAG, EQUALS, IMMEDIATE),
            )
        )
    # each target is a Nop: what a Branch lands on is not run (seen in FF1 PR 1.2.1.0: the first
    # Calc after the jump was skipped, the next ones ran); the game's own scripts land on labels
    reset = [mnemonic("Nop"), *reset, mnemonic("Nop")]
    head.append(mnemonic("Jump", (reset_at + len(reset) - 1,)))
    return head + reset


def gates_map_script(
    gates: list[tuple[int, int, str]],
    entry: tuple[int, ...] = (),
    mark: FloorMark | None = None,
    tail: Any = None,
) -> dict[str, Any]:
    """A map script that, on a new floor, resets the floor's flags (``mark``), sets ScenarioFlag1
    ``entry`` flags, then switches each entity set on while its flag has the value given:
    (ScenarioFlag1 flag, 0 or 1, set). Sets add up (checked in the game: a second SetEntities
    leaves the first set's objects in place). ``tail(start)`` gives mnemonics to run last,
    placed from index ``start`` (they end with their own Exit)."""
    body = [
        mnemonic("Nop", label="Main"),
        mnemonic("SysCall", strings=("MapEntryRoofControl",)),
        *(floor_mark_body(mark) if mark is not None else []),
        *(mnemonic("SetFlag", (f,), (SCENARIO_FLAG,)) for f in entry),
    ]
    for n, (flag, shown_when, name) in enumerate(gates):
        after = len(body) + 3
        body += [
            mnemonic(
                "Branch",
                (flag, 1 - shown_when, after),
                (SCENARIO_FLAG, EQUALS, IMMEDIATE),
            ),
            mnemonic("SetEntities", strings=(name,)),
            mnemonic("Exit")
            if n == len(gates) - 1 and tail is None
            else mnemonic("Nop"),
            mnemonic("Nop", label=f"gate{n}"),
        ]
    body += tail(len(body)) if tail is not None else [mnemonic("Exit")]
    return script(body)


def entity_set(
    name: str, width: int, height: int, layers: dict[str, list[dict[str, Any]]]
) -> dict[str, Any]:
    """An entity layer a script switches on: object layers by name."""
    return {
        "id": 1,
        "name": name,
        "opacity": 1,
        "type": "group",
        "visible": True,
        "x": 0,
        "y": 0,
        "width": width,
        "height": height,
        "layers": [
            {
                "draworder": "topdown",
                "id": 2 + n,
                "name": layer,
                "opacity": 1,
                "type": "objectgroup",
                "visible": True,
                "x": 0,
                "y": 0,
                "objects": objects,
            }
            for n, (layer, objects) in enumerate(layers.items())
        ],
    }


def locked_door_template(export: Path) -> dict[str, Any]:
    group, map_name, set_name, key = LOCKED_DOOR
    import soc_tilesets

    data = json.loads(
        (soc_tilesets.res(export, group) / map_name / f"{set_name}.json").read_text(
            encoding="utf-8"
        )
    )
    for lay in data["layers"]:
        for o in lay.get("objects", []):
            props = {p["name"]: p["value"] for p in o.get("properties", [])}
            if (
                props.get("object_type") == OBJ_EVENT
                and props.get("message_key") == key
            ):
                return o
    raise ValueError("no locked door object to copy")


NO_ACTION = 0  # an object's action_id / interactive_icon_type: none
RUN_SCRIPT, TALK = 2, 4  # an object's action_id: run its script, or say its message


def blocker(
    template: dict[str, Any], x: int, y: int, message_key: str, entity_id: int
) -> dict[str, Any]:
    """An invisible object on (x, y) that blocks it and says ``message_key`` when talked to; with
    no key, a plain block that does nothing when talked to (no action, no talk icon)."""
    obj = copy.deepcopy(template)
    obj["id"] = entity_id
    obj["name"] = f"SocLock{entity_id}"
    obj["x"], obj["y"] = x * soc_floor.TILE_PX, (y + 1) * soc_floor.TILE_PX
    plain = {"action_id": NO_ACTION, "interactive_icon_type": NO_ACTION}
    for p in obj["properties"]:
        if p["name"] == "entity_id":
            p["value"] = entity_id
        elif p["name"] == "message_key":
            p["value"] = message_key
        elif not message_key and p["name"] in plain:
            p["value"] = plain[p["name"]]
    return obj


def pr_text(gba: str) -> str:
    """Dawn of Souls dialogue as a PR text line: a blank line starts a new box; lines within a
    box run on (the PR wraps them itself)."""
    pages = [" ".join(part.split()) for part in BLANK_LINES.split(gba.strip())]
    return PAGE_BREAK.join(p for p in pages if p)


def event_text(gba_dir: Path, event: int) -> list[str]:
    """The strings a GBA event shows, in order."""
    path = gba_dir / "events" / f"{event:x}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return [c["string"] for c in data["commands"] if c.get("op") == "load_text"]
