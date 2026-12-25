"""Dark Bahamut's dragon trial on Lifespring 0xA4, as Dawn of Souls plays it.

Read in the ROM (handlers 0x8A-0x8F, tables in games/ff1-gba dungeons.json ``dragon_trial``) and
seen on Dawn of Souls in the emulator: 27 dragons (NPCs 0-26, kind
n // 3) stand hidden until Dark Bahamut (NPC 27) names three kinds and how many of each to beat
(a row of kinds and a row of counts, rolled per visit); talking to a dragon starts its kind's
battle, and a win removes it for the visit; once the quota is met he lets the party pass and the
lock on the exit (event 0x234D) springs.

Here: the dragons' and Bahamut's events are translated with these commands (``soc_npcs``):
0x8C a battle with the NPC's kind, after which its flag is set and it is hidden; 0x8D his two
lines, which the plugin writes (Trial.cs: it rolls the quota when he first speaks and counts the
flags); 0x8F a branch on the "quota met" flag the plugin keeps; ``npc_update`` (show) and
``remove_trigger`` (the lock) as FF1 PR's own puppet Show/Hide. The map script hides every
dragon until he has spoken, each beaten one, and the lock once the trial is passed.
"""

from __future__ import annotations

import copy
from collections.abc import Sequence
from typing import Any

import soc_events
import soc_flags

TRIAL_MAP = 0xA4
TRIAL_BACKGROUND = 0x0C  # 0x8C's battles: the Earth Cave (Dawn of Souls' battle code)
BAHAMUT_EVENT = 0x234B
LOCK_EVENT = 0x234D
DRAGONS = 27
PER_KIND = 3  # dragon NPC n is kind n // 3
BATTLE_BY_SLOT = "unknown_8c"  # EvtDgnBattle: the NPC's kind's battle
TRIAL_TEXT = "unknown_8d"  # EvtDgnMsg: byte 2 0 the quota, 1 what remains
QUOTA_MET = "unknown_8f"  # EvtDgnCheck: on to its target unless the quota is met
ASK, LEFT = 0, 1
PUPPET_SLOTS = 32  # SetPuppet's first operand: FF1 PR's own scripts go up to 31
SHOW = 3  # npc_update action: show (5 makes it solid: FF1 PR's NPCs are)
# npc_update action: hide (4 lets the party walk through it: FF1 PR's hidden NPCs do)
HIDE = 2

# ScenarioFlag1 (the game keeps 1024): "NPC n is gone this visit" on any floor (a beaten dragon,
# 0xAE's beaten undead: 0x9D), reset with the floor's flags; then the trial's "quota met"
GONE_FIRST = soc_flags.GONE_FIRST
GONE_SLOTS = soc_flags.GONE_SLOTS  # NPC numbers 0-31 (0xA4 has 28 NPCs, 0xAE 17)
DONE_FLAG = soc_flags.TRIAL_DONE
# the quota is rolled once a visit: when Bahamut first names it
ROLLED_FLAG = soc_flags.TRIAL_ROLLED
# Whisperwind's Toy Town (0x83, with the boy on 0xD1): which child hides this visit (Dawn of
# Souls' 0xA4 rolls it; here the plugin picks one of these flags); pattern p's hider is NPC
# HIDERS[p] of 0x83 (0xA6's table: black, blue, red hair)
PATTERN_FLAGS = soc_flags.PATTERN_FLAGS
HIDERS = (13, 19, 17)
TOYTOWN_MAPS = frozenset({0x83, 0xD1})
PATTERN_LINE = "unknown_a5"  # EvtOmtMsgSet: the child's line for the pattern and a mode
IS_HIDER = (
    "unknown_a6"  # EvtOmtChkTarget: on to the target unless this child is the hider
)
BY_PATTERN = (
    "unknown_a7"  # three targets, by pattern (the boy: which child to look for)
)
GONE = "unknown_9d"  # EvtNpcGone: the talking NPC is removed for the visit
SLOT_FILLED = (
    "unknown_96"  # Whisperwind 0xB0: the soul's slot is filled (it is gone, as 0x9D)
)
# 0x99 EvtGstIsFinish: on only once the floor's task slots are filled (0xB0's 18 souls, the
# Vampire and Astos: NPCs 0-19), else to its target
TASK_DONE = "unknown_99"
# 0x9A (handler 0x08065B90) turns the floor's tile-substitution table on or off and redraws the
# map: with (1, 1) the stairs at (18,24) are drawn, with (1, 0) they stay plain ground. The
# events run (1, 1) under their white flash once all 20 are laid, the start-up on a load of
# the floor in that state. Here a flag the plugin shows the stairs by (Stairs.cs)
STAIRS_TABLE = "unknown_9a"
STAIRS_SHOWN = [1, 1]
STAIRS_DRAWN_FLAG = soc_flags.STAIRS_DRAWN
LOST_SOULS = 0xB0
TASK_SLOTS = 20
# Lifespring 0x96 Seahold: its start-up (0xA0) rolls the task stage rand % 3 on a fresh entry. The
# plugin rolls it when the stairs lead there, into two flags outside the floor's (the map script
# clears those on arrival) that the map script copies into the stage flags: 1 -> stage >= 1,
# 2 -> stage 2. Its start-up script is translated into the map script (INIT_SCRIPT_MAPS)
SEAHOLD = 0x96
STAGE_ROLL_FLAGS = soc_flags.STAGE_ROLL_FLAGS
INIT_SCRIPT_MAPS = frozenset({SEAHOLD, LOST_SOULS})


def stage_copy(start: int, stage_flags: tuple[int, int]) -> list[dict[str, Any]]:
    """Mnemonics from ``start``: each stage flag set when its roll flag is."""
    m = soc_events.mnemonic
    out: list[dict[str, Any]] = []
    for roll, stage in zip(STAGE_ROLL_FLAGS, stage_flags):
        at = start + len(out)
        out += [
            m(
                "Branch",
                (roll, 0, at + 2),
                (soc_events.SCENARIO_FLAG, soc_events.EQUALS, soc_events.IMMEDIATE),
            ),
            m("SetFlag", (stage,), (soc_events.SCENARIO_FLAG,)),
            m("Nop"),
        ]
    return out


# 0x94 EvtFrstBattle (Earthgift 0x8A's zombie soldiers): a battle drawn from the floor's own
# random battles; won, the soldier is gone for the visit. Built as Encount with a party of the
# floor's set, marked so the plugin (Visits.cs) draws it as the visit's random battles are drawn
FLOOR_BATTLE = "unknown_94"
FLOOR_BATTLE_MARK = "soc_floor_battle"
FLOOR_BATTLE_FORMATION = -1  # stands for "the floor's" in the translated commands
# ScenarioVariable (16 kept; the game uses 0-2, the visits 13-15): the rolled rows
KIND_ROW_VAR, COUNT_ROW_VAR = 11, 12

ASK_KEY = "MSG_SOC_TRIAL_ASK"
LEFT_KEY = "MSG_SOC_TRIAL_LEFT"
TEMPLATE_KEYS = {
    "ask": "MSG_SOC_TRIAL_T_ASK",
    "left_3": "MSG_SOC_TRIAL_T_LEFT3",
    "left_2": "MSG_SOC_TRIAL_T_LEFT2",
    "left_1": "MSG_SOC_TRIAL_T_LEFT1",
}

# a SetPuppet's entity, before the map's entity ids are known: an NPC by its number, or the
# object of an event (add_things fills them in)
# below FF1 PR's own puppet ids (party members -1001..-1004, camera 0, NPC entity ids)
NPC_REF_BASE = -100_000
EVENT_REF_BASE = -1_000_000


def npc_ref(npc: int) -> int:
    return NPC_REF_BASE - npc


def event_ref(event: int) -> int:
    return EVENT_REF_BASE - event


def is_ref(value: int) -> bool:
    return value <= NPC_REF_BASE


# a blocker on a room door stands on both walking layers (the party changes layer in the
# doorway): its copy on the other layer is named by this
TWIN_OFFSET = 500_000


def twin_ref(ref: int) -> int:
    return ref - TWIN_OFFSET


def is_twin(ref: int) -> bool:
    """A twin placeholder (an NPC's, or an event's object's)."""
    npc_twins = (
        twin_ref(NPC_REF_BASE - GONE_SLOTS * 1000) < ref <= twin_ref(NPC_REF_BASE)
    )
    return npc_twins or ref <= twin_ref(EVENT_REF_BASE)


def hidden_together(ref: int) -> list[int]:
    """An object's placeholder and its twin's (the twin is resolved only where built)."""
    return [ref, twin_ref(ref)]


def gone_flag(npc: int) -> int:
    if not 0 <= npc < GONE_SLOTS:
        raise ValueError(f"NPC {npc} has no gone flag")
    return GONE_FIRST + npc


def dragon_formation(trial: dict[str, Any], npc: int) -> int:
    return trial["dragon_formations"][npc // PER_KIND]


LINE_BREAK = (
    "\\n"  # a new line within a PR text box (its text files keep it as two characters)
)


def template_text(gba: str) -> str:
    """A quota template as PR text: as ``soc_events.pr_text``, except that a box listing kinds
    ("%s: %d" lines) keeps its lines apart."""
    pages = []
    for part in soc_events.BLANK_LINES.split(gba.strip()):
        lines = [" ".join(line.split()) for line in part.split("\n") if line.strip()]
        if lines:
            pages.append((LINE_BREAK if "%s" in part else " ").join(lines))
    return soc_events.PAGE_BREAK.join(pages)


def texts(trial: dict[str, Any]) -> dict[str, str]:
    """The quota's templates (printf: "%s: %d" per kind) under their keys, and stand-ins for
    the two lines the plugin writes."""
    out = {TEMPLATE_KEYS[k]: template_text(v) for k, v in trial["texts"].items()}
    out[ASK_KEY] = out[TEMPLATE_KEYS["ask"]]
    out[LEFT_KEY] = out[TEMPLATE_KEYS["left_3"]]
    return out


def visits_entry(
    trial: dict[str, Any], map_id: int, kind_names: list[str], stage_1_flag: int
) -> dict[str, Any]:
    """What the plugin needs (visits.json ``trial``): ``kind_names`` are the nine kinds' PR
    monster name keys."""
    return {
        "map": map_id,
        "kind_rows": trial["kind_rows"],
        "count_rows": trial["count_rows"],
        "kind_names": kind_names,
        "per_kind": PER_KIND,
        "dragon_flag_first": GONE_FIRST,
        "dragons": DRAGONS,
        "done_flag": DONE_FLAG,
        "rolled_flag": ROLLED_FLAG,
        "stage_1_flag": stage_1_flag,
        "vars": [KIND_ROW_VAR, COUNT_ROW_VAR],
        "ask_key": ASK_KEY,
        "left_key": LEFT_KEY,
        "templates": TEMPLATE_KEYS,
    }


def puppet_block(
    start: int,
    entities: list[int],
    action: str | list[dict[str, Any]],
    label: str,
) -> list[dict[str, Any]]:
    """A segment (to Call at ``start``) that runs ``action`` ("Show" or "Hide", or a list of
    mnemonics such as a Move) on each entity, as FF1 PR's own scripts do (sc_map_30031_1):
    SetPuppet(slot, entity, the action's address), ExecPuppet, Return; then Nop, the action,
    Exit."""
    act_at = start + len(entities) + 3
    m = soc_events.mnemonic
    acts = [m(action)] if isinstance(action, str) else action
    return [
        m("Nop", label=label),
        *(m("SetPuppet", (slot, e, act_at)) for slot, e in enumerate(entities)),
        m("ExecPuppet"),
        m("Return"),
        m("Nop", label=label.removeprefix(soc_events.SEGMENT_PREFIX) + "_act"),
        *acts,
        m("Exit"),
    ]


Check = tuple[
    int, int, list[int]
]  # (flag, the value that skips hiding, entities to hide)


def trial_checks(stage_1_flag: int, stage_2_flag: int) -> list[Check]:
    """0xA4: every dragon hidden until Bahamut has spoken, the lock once the trial is passed."""
    return [
        (stage_1_flag, 1, [npc_ref(n) for n in range(DRAGONS)]),
        (stage_2_flag, 0, hidden_together(event_ref(LOCK_EVENT))),
    ]


def gone_checks(npcs: list[int]) -> list[Check]:
    """Each NPC gone this visit hidden (a beaten dragon, a beaten undead)."""
    return [(gone_flag(n), 0, [npc_ref(n)]) for n in npcs]


def walked_checks(npcs: list[int]) -> list[Check]:
    """Each NPC that walks aside: its copy at the walk's end hidden until it has walked (the
    original is hidden by its gone flag)."""
    return [(gone_flag(n), 1, [twin_ref(npc_ref(n))]) for n in npcs]


def map_body(start: int, checks: list[Check]) -> list[dict[str, Any]]:
    """Mnemonics for a map script, placed from index ``start`` (it ends with Exit): for each
    check, its entities hidden unless the flag has the skipping value."""
    m = soc_events.mnemonic

    def branch(flag: int, value: int, to: int) -> dict[str, Any]:
        return m(
            "Branch",
            (flag, value, to),
            (soc_events.SCENARIO_FLAG, soc_events.EQUALS, soc_events.IMMEDIATE),
        )

    # a Branch lands on a Nop (FF1 PR does not run what a Branch lands on)
    head_len = 3 * len(checks) + 1  # Branch, Call, Nop each; then Exit
    body: list[dict[str, Any]] = []
    blocks: list[dict[str, Any]] = []
    at = start + head_len
    for n, (flag, skip_when, entities) in enumerate(checks):
        here = start + len(body)
        body.append(branch(flag, skip_when, here + 2))
        body.append(m("Call", (at,)))
        body.append(m("Nop"))
        block = puppet_block(
            at, entities, "Hide", f"{soc_events.SEGMENT_PREFIX}hide_{n}"
        )
        blocks += block
        at += len(block)
    body.append(m("Exit"))
    return body + blocks


HIDE_AT = (
    5  # the hiding block's address in ``after_dragon``, before the event's own fades
)
FADE_IN_FULL = 255  # FadeIn's fourth number in FF1 PR's own after-battle script
FADES = frozenset({"FadeIn", "FadeOut"})


def after_dragon(npc: int, fades: Sequence[dict[str, Any]] = ()) -> dict[str, Any]:
    """After a dragon's battle (a win: it cannot be fled): its flag set, and it hidden as FF1
    PR's own fight-on-talk monsters are (sc_enc_30031_1_2), then ``fades``, the event's own
    there (Dawn of Souls comes back from white over 24 frames, as after the Vampire)."""
    m = soc_events.mnemonic
    hide_at = HIDE_AT + len(fades)
    body = [
        m("Nop", label="Main"),
        m("SetFlag", (gone_flag(npc),), (soc_events.SCENARIO_FLAG,)),
        m("Call", (hide_at,)),
        m(
            "FadeIn", (0, 0, 0, FADE_IN_FULL)
        ),  # the field stays black after a battle without it
        *copy.deepcopy(list(fades)),
        m("Exit"),
    ]
    body += puppet_block(
        hide_at, [npc_ref(npc)], "Hide", f"{soc_events.SEGMENT_PREFIX}beaten"
    )
    return soc_events.script(body)


def finish_dragon(tr: Any, npc: int, stage_2_flag: int | None = None) -> None:
    """A translated dragon event (``soc_npcs.Translated``): its after-battle script is
    ``after_dragon`` with the fades Dawn of Souls has there (it only fades). Once the trial is
    passed (stage 2) a surviving dragon says its line again (Dawn of Souls' stage-2 block repeats the stage-0 line; it
    lies after the battle in the ROM, so it was cut with the after-battle part)."""
    for _, name in tr.battles:
        mnemonics = tr.scripts[name]["Mnemonics"]
        after = next(
            m["operands"]["sValues"][0] for m in mnemonics if m["mnemonic"] == "Encount"
        )
        # the translated part, to its first end (the event has the same fade on both ways out of
        # 0x8C); of FF1 PR's black FadeIn and the event's own the last is kept (soc_events.light_once)
        part = tr.scripts.get(after, {}).get("Mnemonics", [])
        end = next((i for i, m in enumerate(part) if m["mnemonic"] == "Exit"), 0)
        fades = [m for m in part[:end] if m["mnemonic"] in FADES]
        tr.scripts[after] = after_dragon(npc, fades)
        line = next((m for m in mnemonics if m["mnemonic"] == "Msg"), None)
        stage_2 = next(
            (
                m["operands"]["iValues"][2]
                for m in mnemonics
                if stage_2_flag is not None
                and m["mnemonic"] == "Branch"
                and m["operands"]["iValues"][:2] == [stage_2_flag, 1]
            ),
            None,
        )
        if line is None or stage_2 is None or stage_2 + 1 >= len(mnemonics):
            continue
        if mnemonics[stage_2 + 1]["mnemonic"] == "Exit":
            mnemonics.insert(stage_2 + 1, copy.deepcopy(line))


SET_POS_ENTITY = (
    4  # SetPos's fifth number: the entity it places by (FF1 PR's sc_war: -1001)
)


def resolve(scripts: dict[str, dict[str, Any]], refs: dict[int, int]) -> list[int]:
    """Each SetPuppet's entity placeholder becomes the entity id; one whose entity was not built
    becomes a Nop (its block then shows or hides nothing). Returns those placeholders."""
    missing = []
    for s in scripts.values():
        for i, mn in enumerate(s["Mnemonics"]):
            ints = (mn.get("operands") or {}).get("iValues") or []
            if mn["mnemonic"] == "SetPos" and len(ints) > SET_POS_ENTITY:
                # SetPos(dx, dy, 3, 1, entity): placed by another entity (the balloon over its NPC)
                if is_ref(ints[SET_POS_ENTITY]) and ints[SET_POS_ENTITY] in refs:
                    ints[SET_POS_ENTITY] = refs[ints[SET_POS_ENTITY]]
                continue
            if mn["mnemonic"] == "TreasureBox" and is_ref(ints[0]):
                # a chest opened by its own event (soc_npcs CHEST_OPEN): the chest's entity
                if ints[0] in refs:
                    ints[0] = refs[ints[0]]
                else:
                    missing.append(ints[0])
                    s["Mnemonics"][i] = soc_events.mnemonic("Nop", label=mn["label"])
                continue
            if mn["mnemonic"] != "SetPuppet":
                continue
            ints = mn["operands"]["iValues"]
            if is_ref(ints[1]):
                if ints[1] in refs:
                    ints[1] = refs[ints[1]]
                else:
                    if not is_twin(
                        ints[1]
                    ):  # most things have no twin: not worth a word
                        missing.append(ints[1])
                    s["Mnemonics"][i] = soc_events.mnemonic("Nop", label=mn["label"])
        _drop_empty_exec(s["Mnemonics"])
    return missing


def _drop_empty_exec(ms: list[dict[str, Any]]) -> None:
    """An ExecPuppet whose block (back to its labelled start) sets no puppet becomes a Nop: FF1 PR
    then waits for a puppet that never runs and the script hangs (seen 2026-12-01, the oasis scene)."""
    for i, mn in enumerate(ms):
        if mn["mnemonic"] != "ExecPuppet":
            continue
        j = i - 1
        while j >= 0 and ms[j]["mnemonic"] != "SetPuppet" and not ms[j].get("label"):
            j -= 1
        if j < 0 or ms[j]["mnemonic"] != "SetPuppet":
            ms[i] = soc_events.mnemonic("Nop", label=mn.get("label", ""))
