"""The people and things on the Soul of Chaos maps, and their events, in FF1 Pixel Remaster.

Each GBA NPC becomes a PR NPC (object type 6) drawn with the PR field sprite closest in role to the
GBA's (``SPRITES``; reduced where the PR has none: zombie and stone townsfolk, children, beavers,
coloured wizards), and each event trigger on a cell an event region (type 2), as the base maps make
pits and warps. Their GBA events are translated to PR scripts for what changes play:

- dialogue (``Msg``), flag checks and jumps (``Branch``, ``Jump``), flag sets (``SetFlag``), battles
  (``Encount``, the rest of the event in an after-battle script), map changes (``ChangeMap``);
- the GBA's story flags the events test are the PR's (the lit crystals, the Lufenian translation);
  its Soul of Chaos flags are ScenarioFlag1 soc_flags.SOC_FIRST and up;
- NPC movement, screen effects, music, items checked or taken, yes/no questions and shops are left
  out; each event's report says which commands were (reduced).
"""

from __future__ import annotations

import copy
import itertools
import json
from collections.abc import Container
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import soc_beavers
import soc_event_kinds
import soc_events
import soc_flags
import soc_floor
import soc_trial

# GBA field sprite -> PR field sprite (asset_id of a base NPC: names from HMS Jayne ids/sprites.md
# and the base maps' NPC objects)
SPRITES = {
    1: 24,  # woman -> villager (woman)
    3: 30,  # old woman
    13: 18,  # soldier
    14: 46,
    15: 46,
    16: 46,
    17: 46,
    18: 46,
    19: 46,  # scholars
    20: 36,  # mohawk dude
    23: 21,  # man
    24: 28,  # old man
    25: 61,  # dwarf
    26: 69,
    28: 69,
    29: 69,
    30: 69,  # mermaids
    33: 77,  # Lufenian
    35: 11,  # undead king -> Cornelia's king (reduced)
    37: 83,  # bat
    41: 64,  # fairy
    43: 78,
    44: 78,
    133: 78,  # robots
    45: 66,  # dragon
    48: 60,  # elf
    53: 21,  # item vendor -> villager (man)
    63: 13,  # undead queen -> Cornelia's queen (reduced)
    66: 24,  # inn owner (woman)
    67: 89,  # priest
    69: 56,  # Bikke
    90: 120,  # Excalibur
    101: 96,  # dark Bahamut -> Bahamut (reduced)
    102: 80,  # giant
    103: 98,
    104: 99,
    105: 101,
    106: 100,  # Lich, Marilith, Kraken, Tiamat (the entrance statues)
    125: 75,  # wandering spirit -> the mermaid's spirit
    127: 21,
    128: 21,
    129: 24,
    130: 21,
    131: 24,  # children -> villagers (reduced)
    134: 83,  # beaver -> bat (reduced)
    4: 40,
    5: 40,
    6: 40,
    7: 40,
    8: 40,
    9: 40,  # Lifespring 0x99's dancers -> Cornelia's dancer (inferred: her NPC has no line of its own)
    135: 24,
    136: 18,
    137: 36,
    138: 21,
    139: 28,  # undead townsfolk -> townsfolk (reduced)
    140: 24,
    141: 21,
    142: 18,  # stone townsfolk -> townsfolk (reduced)
    143: 52,
    144: 52,
    145: 52,
    146: 52,
    147: 52,
    148: 52,  # wizards -> witch (reduced)
}
# Dawn of Souls' own characters made by the build (soc_fieldsprites): GBA sprite id -> mapobject
FIELD_SPRITES: dict[int, int] = {}
# ... and those made for one map alone: Seahold tells its mermaids apart by colour; on 0x7A the same
# mermaid stands alone, in FF1 PR's own look
ONLY_ON = {0x1A: 0x96, 0x1C: 0x96, 0x1D: 0x96, 0x1E: 0x96}


def pr_sprite(gba_sprite: int, default: int = 0, gba_map: int = -1) -> int:
    """The FF1 PR field sprite for a GBA one: Dawn of Souls' own made by the build, else the
    stand-in (SPRITES), else ``default``."""
    stand_in = SPRITES.get(gba_sprite, default)
    if ONLY_ON.get(gba_sprite, gba_map) != gba_map:
        return stand_in
    return FIELD_SPRITES.get(gba_sprite, stand_in)


# an NPC that walks about, as the base caves' bats do (move type 2, one cell at a time); no rest of
# its own before the first step (interval 0): the plugin gives it Dawn of Souls' (Walkers.cs)
WANDER = {"move_type": 2, "move_step": 1, "move_speed_id": 1, "move_interval_id": 0}
# How Dawn of Souls' people walk (ROM 0x0805A834; measured in the emulator at speeds 2 to 6): frames a
# step (table 0x08216032) and frames of rest after it (0x08216020) by speed. The player takes 16 a cell
STEP_FRAMES = soc_event_kinds.STEP_FRAMES
REST_FRAMES = {1: 120, 2: 80, 3: 40, 4: 20, 5: 10, 6: 5, 7: 2, 8: 1}
DOS_PLAYER_FRAMES = 16
PR_PLAYER_SECONDS = 0.24  # FF1 PR's player's cell
# Dawn of Souls' NPC speed -> the map's move_speed_id, which divides the player's pace: 1 FieldPlayer
# 0.24 s a cell, 2 Half 0.48, 4 Quarter 0.96, 8 OneEighth 1.92 (seen on FF1 PR 1.2.1.0, harness 'npcs').
# The other speeds have none that fits: the plugin scales the player's (Walkers.cs)
SPEED_IDS = {2: 4, 3: 2, 4: 1}
PLAYER_SPEED_ID = 1
# tiles nobody wanders onto: doors and stairs (ROM 0x08057E3A)
CLOSED_TILES = range(2, 16)
ALL_SHUT = 15  # GBA collision: no side of the cell can be crossed


def walk_pace(speed: int) -> tuple[float, float]:
    """What the plugin gives a person of ``speed``: the step's time against the player's (1 where a
    move_speed_id already says it) and the rest after it, in seconds."""
    pace = 1.0 if speed in SPEED_IDS else STEP_FRAMES[speed] / DOS_PLAYER_FRAMES
    return pace, round(REST_FRAMES[speed] / DOS_PLAYER_FRAMES * PR_PLAYER_SECONDS, 4)


def closed_cells(gba: dict[str, Any]) -> list[list[int]]:
    """The cells of ``gba`` nobody wanders onto: its door and stairs tiles, hidden stairs too."""
    w = gba["width"]
    cells = {(i % w, i // w) for i, t in enumerate(gba["tiles"]) if t in CLOSED_TILES}
    cells |= {(t["x"], t["y"]) for t in gba["triggers"] if t["kind"] == "next_floor"}
    return [list(c) for c in sorted(cells)]


def shut_cells(gba: dict[str, Any]) -> list[list[int]]:
    """The ground of a world that is shut to people (its mountains and its water, ROM 0x08057CE8: no side of the
    cell can be crossed), where it borders ground that is not. The built world has no collision there."""
    w, h, walls = gba["width"], gba["height"], list(gba["collision"])
    for x, y in gba.get("canoe", []):  # open for the party's canoe alone
        walls[y * w + x] = ALL_SHUT
    return [
        [i % w, i // w]
        for i, wall in enumerate(walls)
        if wall == ALL_SHUT
        and any(
            walls[(i // w + dy) % h * w + (i % w + dx) % w] != ALL_SHUT
            for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0))
        )
    ]


def wander(speed: int) -> dict[str, int]:
    """WANDER at Dawn of Souls' ``speed`` (1 slow, 2 normal, higher faster). Item 10."""
    return {
        **WANDER,
        "move_speed_id": SPEED_IDS.get(speed, PLAYER_SPEED_ID),
    }


NPC_TEMPLATE = (
    "map_20011",
    "Map_20011_1",
    13,
)  # a still NPC to copy (Cornelia's queen)
OBJ_NPC, OBJ_REGION, OBJ_SHOP = 6, 2, 17
STORY_FLAGS = {
    17: 21,
    19: 23,
    29: 34,
    34: 35,
    30: 32,
    0: soc_flags.GBA_MAIN_0,
}  # GBA main flag -> ScenarioFlag1
SOC_FLAG_BASE = soc_flags.SOC_FIRST
# Dawn of Souls' event-local flags (flag modes 4-7, scripts/legacy/ff1/event_ops.py) as FF1 PR's
# script-local variables
EVENT_BANK, EVENT_LOCAL = "event", "ScriptLocalVariable"
# A Soul of Chaos floor's task stage (GBA VarMem+0x724: 0, 1 or 2) as two flags
STAGE_1_FLAG, STAGE_2_FLAG = soc_flags.STAGE_FLAGS
STAGES = 3
STAGE_SELECT = frozenset({"unknown_83", "unknown_8b", "unknown_a2", "unknown_a7"})
# 0x84 and 0x8E (EvtDgnModeSet) run the same code: the stage := byte 2 (read in the ROM)
STAGE_SET = frozenset({"unknown_84", "unknown_8e"})
# 0x4C: run the cell's next trigger (its stairs or exit), which an event region on the same
# cell gates (read in the ROM: the boss floors' pads that offer the way out, the task stairs)
RUN_NEXT_TRIGGER = "unknown_4c"
# Exit's and Teleport's return points. Dawn of Souls' warp-back stack holds only the world
# point a Soul of Chaos dungeon was entered by (its exits inside are all "same floor", 0x7FFF; the 14 out to
# the world are -1). FF1 PR's door onto a world area empties its stack (FieldController.OnCacheTelepoPoint ->
# TelepoCache.RemoveAll); a script's ChangeMap does not touch it, so a trigger's map change out to the world
# empties it first, as FF1 PR's own sc_telepor_cache starts with RemoveTelepoCache.
PR_WORLD_MAP = 1
CLEAR_RETURN_POINTS = "RemoveTelepoCache"
# Flags a Soul of Chaos floor keeps only while the party is on it: its task flags (the GBA's
# Soul of Chaos bank, 0-12 used) and its task stage; reset on arriving at another floor, kept
# while it is in a side map of the floor. The floor it is on: a GBA map id in 8 flags.
SOC_FLAGS_USED = 13
FLOOR_FLAGS = (
    *range(SOC_FLAG_BASE, SOC_FLAG_BASE + SOC_FLAGS_USED),
    *soc_flags.STAGE_FLAGS,
    soc_flags.STAIRS_DRAWN,
    # each NPC gone this visit (beaten dragons, undead); the dragon trial's quota met, rolled
    *range(soc_trial.GONE_FIRST, soc_trial.PATTERN_FLAGS[-1] + 1),
    *soc_beavers.FLOOR_FLAGS,
)
FLOOR_MARK_FIRST, FLOOR_MARK_BITS = (
    soc_flags.FLOOR_MARK_FIRST,
    soc_flags.FLOOR_MARK_BITS,
)

# 0xAD (EvtDncWorkInit, the dancers' floor start-up): Dawn of Souls sets Soul of Chaos flag
# 5-9 by the start point the party came in at and flag 0-3 at random (which room each warp
# leads to). Read on Dawn of Souls (USA): entering at the floor's one start point gave flags 0
# and 5 (VarMem+0x71C = 0x21). The mod keeps that one pick.
DANCE_INIT = "unknown_ad"
DANCE_FLAGS = (SOC_FLAG_BASE + 0, SOC_FLAG_BASE + 5)


def init_flags(ops: Any) -> tuple[int, ...]:
    """ScenarioFlag1 flags a floor's map script sets on entry, from its GBA start-up script."""
    return DANCE_FLAGS if DANCE_INIT in ops else ()


# Dawn of Souls' sound effects in the Soul of Chaos events (music command, mode 0 = play; names
# from HMS Jayne's docs/ids/music-and-sound.md) -> FF1 PR's own effect of the same name
# (se_asset.csv, FF1 PR 1.2.1.0). Effects without a PR match stay silent.
SOUND_PLAY = 0
GBA_SOUND_TO_PR = {
    0x66: 4,  # No select/Reject -> beep
    0x67: 9,  # Open/Close door -> door01
    0x68: 910,  # Get item (the chest sound) -> getitem
    0x126: 160,  # Mind Blast (last half) -> mindblast_after
    0x12B: 167,  # Teleport/Exit 1 -> terepo (inferred by name; FF1 PR's warp tiles play it)
    0x12C: 166,  # Exit (part) -> daterepo (inferred by name)
    0x6D: 101,  # Crystal white-out
    0x74: 7,  # Cashier -> buy
    0x86: 105,  # Titan footstep -> giant_footstep
    0x8E: 908,  # "!" -> exclamation
    0x92: 115,  # Giant's Cry -> giant_shout
    0x93: 116,  # Giant Eats Ruby -> eat_giant_ruby
    0xA1: 129,  # Levistone Flashing -> floating_stone_flashing
    0xBB: 932,  # Healara -> healing01
    0x103: 250,  # Flash(half) -> flash
    0x11A: 131,  # Church Revive Orb 1 -> ball_1_resurrection_church
    0x11B: 132,
    0x11C: 133,
    0x124: 141,  # Church Light Orb Falling -> church_hikari_ball_fall
    0x14E: 918,  # Falling Character -> fall_trap
}
SE_ONCE = (
    1  # PlaySE's second number in FF1 PR's own scripts: the script goes on at once
)
# PlaySE's third number (decompiled, 1.2.1.0, rva 0x8F1D20): the script-local slot that keeps the playing
# sound for SyncSE, -1 for none, as FF1 PR's own scripts give their church and crystal effects. A slot the
# script does not declare ends it at the PlaySE and holds the event (seen 2026-11-29 with 0 on Seahold's
# mermaid and chest). No event here needs one: a wait for an effect lasts what is left of Dawn of Souls'
# (soc_event_kinds.effect_waits), not FF1 PR's longer sound
SE_NOT_KEPT = soc_events.SE_NOT_KEPT


# Jingles an event plays over the map's music (Sound mode 0 with a music id): FF1 PR's bgm, played
# the way its own Tent and Cottage play theirs (sc_itm_16: PlayBGM, SyncBGM, StopBGM, ReplayBgm).
# FF1 PR plays 84 where Dawn of Souls plays its Fanfare (0x20: Nerrick's canal 0x1393, Bahamut's
# class change 0x1396; FF1 PR sc_e_0015_2, sc_e_0048) and for a key item (the Chime, sc_e_0035), so
# both Dawn of Souls jingles take it. The inns' jingle is part of their own scene (soc_inn_scene)
GBA_JINGLE_TO_BGM = dict.fromkeys(
    soc_event_kinds.JINGLES - {soc_event_kinds.INN_JINGLE}, 84
)
MAP_MUSIC = 0  # StopBGM's channel for the map's music
SOUND_RESUME, SOUND_FADE = (
    4,
    5,
)  # Sound modes: back to the earlier music; fade it (6: the same)
SOUND_WAIT = soc_event_kinds.EFFECT_WAIT_MODE
# The fade's length (soc_event_kinds.music_fade_seconds) is the first real number of FF1 PR's StopBGM
# (Audio.StopBGM, rva 0x8F2E70, 1.2.1.0; its own scripts pass 0.35 to 1.4) and of its PauseBGM, out and
# back in (rva 0x8F0340; sc_e_0035 passes 1.05 both ways where Dawn of Souls' id 4 makes 1.07)
JINGLE_PLAY, JINGLE_SYNC, JINGLE_STOP = (1, 1), 1, 1  # FF1 PR's numbers in sc_itm_16
# A jingle played with its line: FF1 PR's MsgFunfare (decompiled, 1.2.1.0, rva 0xA557F0) takes the
# song from iValues[2] (all 19 of FF1 PR's own are [0, 0, 84, 0]; iValues 0 and 1 are the window's
# place), pauses the map's music itself, shows the line with the song playing on channel 1, waits for
# both the box to close and the song to end, then resumes the map's music: Dawn of Souls' pause,
# jingle, line, wait for the sound, box closed, resume. The wrap round it is FF1 PR's crown scene's
# (sc_e_0010_1): PauseBGM 0 1 before (an earlier pause, as Dawn of Souls' mode 5/6), PauseBGM 0 0
# after (Dawn of Souls' mode 4, ``sound``)
FUNFARE_SONG_OPERAND = 2
UNPAUSE = (0, 0)


def funfare(sid: int, key: str) -> dict[str, Any]:
    """FF1 PR's MsgFunfare for a Dawn of Souls jingle ``sid`` played with the line ``key``."""
    ints = [0] * (FUNFARE_SONG_OPERAND + 1)
    ints[FUNFARE_SONG_OPERAND] = GBA_JINGLE_TO_BGM[sid]
    return soc_events.mnemonic("MsgFunfare", tuple(ints), (key,))


def is_jingle(c: dict[str, Any]) -> bool:
    return (
        c.get("op") == "music"
        and c.get("mode") == SOUND_PLAY
        and c.get("id") in GBA_JINGLE_TO_BGM
    )


QUIET_TO_END = frozenset({"fade", "delay"})


def ends_quietly(commands: list[dict[str, Any]], at: int) -> bool:
    """Whether the GBA commands from ``at`` reach an end with only fades and delays on the way
    (a battle's lose/flee target, an already-done check): ending the script there loses nothing."""
    for c in commands:
        if c["at"] < at:
            continue
        if c["op"] == "end":
            return True
        if c["op"] not in QUIET_TO_END:
            return False
    return False


def sound(c: dict[str, Any], resumes: bool = True) -> list[dict[str, Any]] | None:
    """FF1 PR's commands for a GBA Sound command: an effect with a PR match (PlaySE), a jingle
    (played over the map's music, which then comes back), the music faded for an event's sound
    and brought back after (Dawn of Souls' modes 5 and 4). In an event that never brings it back
    (``resumes`` false: the exit warp fades it and the next map starts its own) the fade stops it,
    so no pause is left standing over a map change. The waits (modes 6, 9, 10) are the caller's."""
    mode, sid = c.get("mode"), c.get("id")
    m = soc_events.mnemonic
    if mode == SOUND_PLAY and sid in GBA_JINGLE_TO_BGM:
        return [
            m("PlayBGM", (GBA_JINGLE_TO_BGM[sid], *JINGLE_PLAY)),
            m("SyncBGM", (JINGLE_SYNC,)),
            m("StopBGM", (JINGLE_STOP,)),
        ]
    if mode == SOUND_PLAY and sid in GBA_SOUND_TO_PR:
        return [m("PlaySE", (GBA_SOUND_TO_PR[sid], SE_ONCE, SE_NOT_KEPT))]
    if mode == SOUND_FADE:
        # no resume: the map's music stops (channel 0, as FF1 PR's own scripts stop it; 1 is
        # the jingles' channel)
        faded = m("PauseBGM", (0, 1)) if resumes else m("StopBGM", (MAP_MUSIC,))
        faded["operands"]["rValues"][0] = soc_event_kinds.music_fade_seconds(c)
        return [faded]
    if mode == SOUND_RESUME:
        # FF1 PR undoes its PauseBGM 0 1 with PauseBGM 0 0 every time (sc_e_0003_3, sc_e_0035,
        # sc_e_0039): AudioManager.Resume. ReplayBgm stops the map's song and plays it again from
        # the start (rva 0x8F2610); FF1 PR uses it only after the Tent's jingle stopped the music
        back = m("PauseBGM", UNPAUSE)
        back["operands"]["rValues"][0] = soc_event_kinds.music_fade_seconds(c)
        return [back]
    return None


LEAVES_EVENT = frozenset({"battle", "battle_formation", "load_map", RUN_NEXT_TRIGGER})


def straight_to_end(rest: list[dict[str, Any]], landed: set[int]) -> bool:
    """Whether the event runs from here (``rest``: the commands that follow) to its end with no
    branch, nothing jumped to on the way and no way out before it: what waits for the end is then
    done exactly once, and only by who came past here."""
    for c in rest:
        if c["at"] in landed or c["op"] in LEAVES_EVENT or jump_targets([c], None):
            return False
        if c["op"] == "end":
            return True
    return False


WAIT_FOR_WALK = soc_event_kinds.WAIT_FOR_WALK


def during_step(
    rest: list[dict[str, Any]], landed: set[int]
) -> tuple[int, list[dict[str, Any]]] | None:
    """What an event does while a step it just started is walked: the waits and effects between
    its move_npc and the 0x04 that waits for the walk (``rest``: the commands after the move), as
    (how many commands, their mnemonics). None when there is nothing, something else, something
    a jump lands on, or no 0x04."""
    acts: list[dict[str, Any]] = []
    for n, c in enumerate(rest):
        if c["op"] == WAIT_FOR_WALK:
            return (n, acts) if acts else None
        if c["at"] in landed:
            return None
        if c["op"] == "delay":
            acts += soc_event_kinds.delay(c)
        elif (
            c["op"] == "music"
            and c.get("mode") == SOUND_PLAY
            and c.get("id") in GBA_SOUND_TO_PR
        ):
            acts += (
                sound(c) or []
            )  # an effect only: a jingle stays in the event's own flow
        else:
            return None
    return None


# move_npc on NPC 0 (the one whose event runs) -> FF1 PR's Move in a puppet block: Move(direction,
# cells, pace). Directions inferred as up 0, right 1, down 2, left 3 (the PR's clockwise order);
# pace 0, the most common in FF1 PR's own scripts
WALKER_SELF = 0
TREASURE_FLAG = "TreasureFlag1"
CHEST_OPEN_FRAME = 1  # sprite 0xC7's frames: 0 shut, 1 open
# TreasureBox's numbers after the chest: open (FF1 PR's sc_t_0040_after), without a line (sc_e_0014)
CHEST_OPEN, CHEST_NO_LINE = 1, 1
CHEST_SOUND = 0x68  # the event's own opening sound: FF1 PR's chest plays its own
MOVE_DIRECTION = {"up": 0, "right": 1, "down": 2, "left": 3}
# move_npc's speed -> Move's pace (FieldSpriteSpeedID: 0 the player's, 1 half, 2 double, 3 quarter, 4 four
# times): the same fractions of the player's 16 frames a cell as STEP_FRAMES. FF1 PR's own giant (sc_e_0018)
# walks at 3, Dawn of Souls' at speed 2
MOVE_PACES = {2: 3, 3: 1, 4: 0, 5: 2, 6: 4}


SELECTION = "MessageSelection"  # the answer to the last Select: 0 yes, 1 no
ANSWER_NO = 1
# the GBA yes/no's mode bit for "cursor on No"; FF1 PR's Select takes the cursor's start as its
# third number (its warp prompts, sc_war_*, pass 1)
YES_NO_DEFAULT_NO = 0x80
YES_NO_RIGHT_LEFT = (
    0x01  # 0x63's mode bit 0: the choices read Right / Left (the beavers' prompt)
)
CURSOR_ON_NO = 1
# GBA facing (down, up, right, left: legacy/ff1 fields.FACINGS) -> the PR's direction bits
# (up 1, right 2, down 4, left 8)
FACING = {0: 4, 1: 1, 2: 2, 3: 8}
# GBA commands that only animate or pace an event (HMS Jayne events/instructions.md: 0x04
# WaitNpcWalk, 0x60 TalkOff, 0x68 Terepo...): left out without counting as a loss
SKIPPED_QUIET = frozenset(
    {
        "show_dialog",
        "close_dialog",
        "music",
        "fade",
        "unknown_04",
        "unknown_60",
        "unknown_68",
        "move_npc",
        "set_npc_frame",
        "shift_npc",
        "face_party",
        "set_repeat",
        "repeat",
        "show_leader",
        "load_pc_sprite",
        "npc_update",
        "wait_for_party",
        "move_party",
        "unknown_1c",
        "unknown_6b",
        "unknown_88",  # EvtNpcDispOn/Off: a beaten NPC flickers out (it is then hidden)
        "unknown_89",
        # a task floor's stairs drawn once the task is done: done by the plugin (Stairs.cs)
        "unknown_9a",
        "unknown_75",
        "unknown_87",
        "unknown_a8",
    }
)
# commands that only pace or animate an event, built or not (a walk or a warp may hold them)
PACING_OPS = SKIPPED_QUIET | {"delay"}
# the party leader's stand-in sprite for the item pose (load_pc_sprite puts it in as NPC 32, then
# remove_npc mode 0 takes it out): presentation FF1 PR does its own way when an item is received
LEADER_STAND_IN = 32


@dataclass
class Translated:
    """A GBA event as PR scripts (the first is the one the object starts)."""

    scripts: dict[str, dict[str, Any]] = field(default_factory=dict)
    text: dict[str, str] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)
    battles: list[tuple[int, str]] = field(
        default_factory=list
    )  # (formation, script) to fill
    # an added sprite's placeholder -> its pixel path (soc_event_kinds.drift_path; Drifts.cs)
    drifts: dict[int, list[list[int]]] = field(default_factory=dict)


CALL_STEP = (
    1 / 1000
)  # the copies of a called routine sit between their call and the next command


TARGET_KEYS = (
    "to",
    "to_if_missing",
    "to_if_no",
    "to_if_inventory_full",
    "to_if_up",
    "to_if_right",
    "to_if_left",
)
CALL_DEPTH = 4  # nested calls expanded this deep at most


def leaves_run(c: dict[str, Any]) -> bool:
    """Whether the event may go on elsewhere than at the next command."""
    return c["op"] == "end" or (c["op"] != "call" and bool(jump_targets([c], None)))


def inline_calls(commands: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each Call (0x48) replaced by a copy of the routine it calls, up to the routine's end (the
    PR scripts have no return; the routines say the event's last lines: the robots' line
    for the part they give, read in their events). A jump inside the routine lands in the copy, and calls the
    routine makes are expanded too."""
    return _expand(commands, commands, 1)


def _expand(
    seq: list[dict[str, Any]], event: list[dict[str, Any]], level: int
) -> list[dict[str, Any]]:
    by_at = {c["at"]: k for k, c in enumerate(event)}
    out: list[dict[str, Any]] = []
    for c in seq:
        if c["op"] != "call" or c.get("to") not in by_at or level > CALL_DEPTH:
            out.append(c)
            continue
        routine = []
        for d in event[by_at[c["to"]] :]:
            if d["op"] == "end":
                break
            routine.append(d)
        step = (
            CALL_STEP**level
        )  # copies of nested calls fit between their caller's commands
        moved = {d["at"]: c["at"] + (k + 1) * step for k, d in enumerate(routine)}
        copy = []
        for d in routine:
            e = {**d, "at": moved[d["at"]]}
            for key in TARGET_KEYS:
                if e.get(key) in moved:
                    e[key] = moved[e[key]]
            if isinstance(e.get("targets"), list):
                e["targets"] = [moved.get(t, t) for t in e["targets"]]
            copy.append(e)
        out += _expand(copy, event, level + 1)
    return out


ITEM_NAME = "%0"


def fill_item_name(
    text: str,
    commands: list[dict[str, Any]],
    at: dict[str, Any],
    item_names: dict[int, str] | None,
) -> str:
    """Dawn of Souls fills %0 with the name of the item the event has just given: the last
    give_item before the line, else the event's first."""
    if ITEM_NAME not in text or not item_names:
        return text
    gives = [
        c for c in commands if c["op"] == "give_item" and c.get("list") == EVENT_ITEMS
    ]
    before = [c for c in gives if c["at"] < at["at"]]
    pick = before[-1] if before else (gives[0] if gives else None)
    if pick is None or pick.get("index") not in item_names:
        return text
    return text.replace(ITEM_NAME, item_names[pick["index"]])


def flag_of(c: dict[str, Any]) -> int | None:
    if c["bank"] == "main":
        return STORY_FLAGS.get(c["flag"])
    if c["bank"] == "soul_of_chaos":
        return SOC_FLAG_BASE + c["flag"]
    return None


def jump_targets(commands: list[dict[str, Any]], entry: int | None) -> set[int]:
    """GBA offsets something in the event jumps to (its entry point too)."""
    out = {entry} if entry is not None else set()
    for c in commands:
        for key in TARGET_KEYS:
            if isinstance(c.get(key), int):
                out.add(c[key])
        out.update(t for t in c.get("targets", []) if isinstance(t, int))
    return out


# MsgSet commands (games/ff1-gba text/msgsets.json): the message just opened says the line of
# the event's NPC (its number on the map) from a ROM table
MSGSET_OPS = frozenset(
    {"unknown_85", "unknown_92", "unknown_97", "unknown_9b", "unknown_9e", "unknown_a5"}
)
BEAVER_OWN_LINE = (
    0xFF  # 0x85's byte 2 for "the beaver's own line" (0/1: the sage's task text)
)
TOYTOWN_PATTERN = 0  # the hide-and-seek pattern until that task is built


def msgset_line(c: dict[str, Any], npc: int, msgsets: dict[str, Any]) -> str | None:
    """The line a MsgSet command gives NPC number ``npc``, or None if it has none."""
    op, mode = c["op"], (c.get("bytes") or [0])[0]
    table = msgsets.get(op)
    if table is None:
        return None
    if op == "unknown_85" and mode != BEAVER_OWN_LINE:
        return None  # the sage's task text, with the task's numbers: not built
    if op == "unknown_92":
        index = npc - mode
    elif op == "unknown_a5":
        table, index = table[TOYTOWN_PATTERN], npc * 3 + mode
    else:
        index = npc
    return table[index] if 0 <= index < len(table) else None


def translate(
    event: int,
    commands: list[dict[str, Any]],
    name: str,
    change_map: Any = None,
    battle_formations: dict[int, int] | None = None,
    entry: int | None = None,
    next_trigger: tuple[int, int] | None = None,
    npc: int | None = None,
    msgsets: dict[str, Any] | None = None,
    trial: dict[str, Any] | None = None,
    npc_number: int | None = None,
    floor_party: int | None = None,
    toytown: bool = False,
    item_contents: dict[int, int] | None = None,
    beavers: list[int] | None = None,
    walker: bool = False,
    roams: bool = False,
    chest: int = 0,
    item_names: dict[int, str] | None = None,
    switched: frozenset[int] = frozenset(),
    start_up: bool = False,
    npc_facing: str | None = None,
    stays_gone: bool = False,
) -> Translated:
    """``change_map(gba map, x, y)`` -> (PR map, point) for a load_map, or None.
    ``next_trigger`` is where the trigger after the event on its cell leads (PR map, point):
    the GBA's 0x4C runs that trigger (the stairs or the exit), here a ChangeMap.
    ``trial`` (on Lifespring 0xA4: dungeons.json ``dragon_trial``) turns on the dragon trial's
    commands (``soc_trial``); ``npc_number`` is the event's NPC's number on its map (0x9D hides it); ``floor_party``
    a party of the floor's random battles, for 0x94 (the plugin draws the real one).
    ``toytown``: the hide-and-seek commands branch on the visit's pattern (``soc_trial``).
    ``switched``: the map's NPCs built as a still copy and a walking copy by a flag (
    ``soc_poses.switched_poses``); 0x20 letting one go swaps them, so it walks on from there.
    ``start_up``: the commands are a map's start-up script, whose 0x30 action 2 hides a map NPC.
    ``npc_facing``: the way the event's NPC faces on its map (its state until a 0x21 changes it:
    what 0x20 lets a held frame go back to).
    ``chest``: the treasure flag of a chest that runs the event (0x96's Gilgamesh chest), 0 for
    another talker: FF1 PR opens a chest itself when it is talked to, then runs its script.
    ``stays_gone``: the event's NPC, once it has left, is gone on later loads of the map too
    (``leaves_for_good``)."""
    if npc_number is not None and floor_party is not None:
        # 0x94: a battle of the floor's, then the soldier is gone (0x9D's work)
        commands = [
            d
            for c in commands
            for d in (
                [
                    {
                        **c,
                        "op": "battle_formation",
                        "formation": soc_trial.FLOOR_BATTLE_FORMATION,
                    },
                    {"at": c["at"] + 1, "op": soc_trial.GONE},
                ]
                if c["op"] == soc_trial.FLOOR_BATTLE
                else [c]
            )
        ]
    if trial is not None and npc_number is not None:
        # 0x8C: the battle of the NPC's dragon kind
        commands = [
            {
                **c,
                "op": "battle_formation",
                "formation": soc_trial.dragon_formation(trial, npc_number),
            }
            if c["op"] == soc_trial.BATTLE_BY_SLOT
            else c
            for c in commands
        ]
    commands = soc_event_kinds.unroll_repeats(inline_calls(commands))
    # ``roams``: the talker walks and stays where it ends until the map is loaded again (0x80's
    # elder, soc_dungeon.stepped_aside), its moves played as a leaver's are
    leaves = npc_number is not None and (roams or any(leaving(c) for c in commands))
    out = Translated()
    parts: list[list[tuple[dict[str, Any], dict[str, Any] | None]]] = [[]]
    # split at each battle: the rest goes into an after-battle script. A place a jump reaches
    # after a battle without fighting it (0x234C's stage 2 line) starts a part of its own, which
    # the jump hands over to (ChangeScript) and the part before it runs on into
    first_battle = next(
        (c["at"] for c in commands if c["op"] in ("battle", "battle_formation")), None
    )
    entries = (
        {
            t
            for c in commands
            for t in [c.get("to"), *c.get("targets", [])]
            if isinstance(t, int)
            and t > first_battle
            and not ends_quietly(commands, t)  # an end needs no part of its own
        }
        if first_battle is not None
        else set()
    )
    run_on: set[int] = set()  # parts the one before runs on into
    after_battle: set[int] = set()  # parts that start right after a battle
    for c in commands:
        if c["at"] in entries and parts[-1] and c["at"] > first_battle:
            if parts[-1][-1][0]["op"] not in ("end", "jump"):
                run_on.add(len(parts))
            parts.append([])
        parts[-1].append((c, None))
        if c["op"] in ("battle", "battle_formation"):
            after_battle.add(len(parts))
            parts.append([])
    names = [name if n == 0 else f"{name}_{n}" for n in range(len(parts))]
    # the first GBA command of each part: where a jump into a later part can hand over
    part_starts = {part[0][0]["at"]: k for k, part in enumerate(parts) if part}
    text_n = 0
    for n, part in enumerate(parts):
        body: list[dict[str, Any]] = [soc_events.mnemonic("Nop", label="Main")]
        # the event's own flags (Dawn of Souls' flag modes 4-7) live for one run of it: cleared
        # as the event starts (its first part), kept through the parts after a battle
        body += [
            soc_events.mnemonic(
                "Calc",
                (f, 0),
                (EVENT_LOCAL, soc_events.ASSIGN, soc_events.IMMEDIATE_VALUE),
            )
            for f in sorted(
                {
                    c["flag"]
                    for part_ in parts
                    for c, _ in part_
                    if c["op"] in ("set_flag", "check_flag")
                    and c.get("bank") == EVENT_BANK
                }
                if n == 0  # a later part keeps what the earlier ones set
                else set()
            )
        ]
        if n in after_battle:
            # after a battle the field stays black until a FadeIn (FF1 PR's own after-battle
            # scripts start with one, sc_enc_30031_1_2)
            body.append(
                soc_events.mnemonic("FadeIn", (0, 0, 0, soc_trial.FADE_IN_FULL))
            )
        puppets: list[
            tuple[int, list[int], str | list[dict[str, Any]]]
        ] = []  # (the Call, entities, Show/Hide or the block's mnemonics)
        # a walker's walk (only NPCs the builder gave a walk's end): done after its last step
        last_step = max(
            (
                c["at"]
                for c, _ in part
                if c["op"] == "move_npc" and c.get("npc") == WALKER_SELF
            ),
            default=None,
        )

        def swap(
            ref: int,
            body: list[dict[str, Any]],
            puppets: list[tuple[int, list[int], Any]],
        ) -> None:
            """``ref`` hidden and its copy shown by one call: by two, neither is there for a few
            frames (the repaired robot blinked)."""
            acts = [
                (ref, [soc_events.mnemonic("Hide")]),
                (soc_trial.twin_ref(ref), [soc_events.mnemonic("Show")]),
            ]
            puppets.append((len(body), [], ("multi", acts)))
            body.append(soc_events.mnemonic("Call", (0,)))

        def walk_done(
            npc: int | None,
            body: list[dict[str, Any]],
            puppets: list[tuple[int, list[int], str | list[dict[str, Any]]]],
        ) -> None:
            """The walk is over: gone for the visit, the original hidden, its copy shown."""
            if npc is None:
                return
            ref = soc_trial.npc_ref(npc)
            body.append(
                soc_events.mnemonic(
                    "SetFlag", (soc_trial.gone_flag(npc),), (soc_events.SCENARIO_FLAG,)
                )
            )
            swap(ref, body, puppets)

        index: dict[int, int] = {}
        # (mnemonic index, GBA offset it jumps to[, which of its targets, if it has several])
        fixups: list[tuple[int, ...]] = []
        if n == 0 and entry is not None and part and part[0][0]["at"] != entry:
            # the event starts part-way in (blocks before it are reached by jumps)
            fixups.append((len(body), entry))
            body.append(soc_events.mnemonic("Jump", (0,)))
        landed = jump_targets(commands, entry)
        # Dawn of Souls' item pose (soc_event_kinds): FF1 PR's own pose before the next line
        posing = False
        pose_event = any(soc_event_kinds.is_pose_start(x) for x in commands)
        # the stand-in is given its pose frame by a command of its own (the giant's ruby is held
        # out after his first line closes): the pose starts there, not at the next line
        pose_framed = any(soc_event_kinds.is_item_pose_frame(x) for x in commands)
        posed = False  # FF1 PR's pose is up
        displayed = -1  # where the body stood after the talker's last hide or show
        by_facing = False  # the pose was picked by the leader's facing
        # held NPCs released, still to be swapped for their walkers
        let_go: list[int] = []
        # walked NPCs -> the puppets from which on their copies act for them
        copied: dict[int, int] = {}
        folded: set[int] = set()  # commands already built into a step's block
        warped = False  # a warp effect played: the next map change fades out first
        dimmed = False  # the map darkened behind it: cleared in the dark after
        balloon_up = (
            False  # Dawn of Souls' "!" over the talker: taken away before the line
        )
        over_music = soc_event_kinds.pauses_for_a_sound(commands)
        sound_waits = {
            **soc_event_kinds.music_waits(commands),
            **soc_event_kinds.effect_waits(commands),
        }
        resumes = any(
            x["op"] == "music" and x.get("mode") == SOUND_RESUME for x in commands
        )
        # the talker's state before a held frame
        held = npc_facing or soc_event_kinds.STATE_FACING[0]
        drift_npc: int | None = (
            None  # the added sprite the plugin drifts (the giant's ruby)
        )
        # a jingle played just before its line is loaded (0x234B's pass line): it goes on the line
        jingle_before_line = {
            c["at"]: c["id"]
            for (c, _), (nxt, _) in itertools.pairwise(part)
            if is_jingle(c) and nxt["op"] == "load_text"
        }
        funfare_pending: int | None = None  # the jingle the next line carries
        # after the beavers' reload: FF1 PR's ChangeMap ends the script (Blankings.kExit,
        # External.Misc$$ChangeMap), so Dawn of Souls' fade in after the load would never run; the load
        # fades in itself. Other map loads keep what follows: the build rewrites some of it
        # (soc_world.send_to_scene) and soc_event_audit's mark k lists any left
        after_reload = False
        for k, (c, _) in enumerate(part):
            if c["at"] in landed:
                after_reload = False
            elif after_reload or k in folded:
                index[c["at"]] = len(body)
                continue
            if let_go and c["op"] == "end":
                for ref in let_go:
                    swap(ref, body, puppets)
                let_go.clear()
            if c["at"] in landed:
                # a Branch or Jump does not run what it lands on (seen in FF1 PR 1.2.1.0):
                # land on a Nop before the command
                body.append(soc_events.mnemonic("Nop"))
            index[c["at"]] = len(body) - (1 if c["at"] in landed else 0)
            op = c["op"]
            if balloon_up and op in ("load_text", "end"):
                puppets.append(
                    (
                        len(body),
                        [soc_event_kinds.BALLOON_REF],
                        soc_event_kinds.balloon_off(),
                    )
                )
                body.append(soc_events.mnemonic("Call", (0,)))
                balloon_up = False
            if posing and op == "load_text":
                puppets.append(
                    (len(body), [soc_event_kinds.LEADER], soc_event_kinds.item_pose())
                )
                body.append(soc_events.mnemonic("Call", (0,)))
                posing = False
                posed = True
            if warped and op in ("load_map", RUN_NEXT_TRIGGER):
                body.append(soc_event_kinds.fade_out())
                if dimmed:
                    body.append(soc_event_kinds.undim())
                warped = dimmed = False
            if op == "load_text":
                key = f"MSG_SOC_EV_{event:04X}_{text_n}"
                text_n += 1
                out.text[key] = soc_events.pr_text(
                    fill_item_name(c.get("string", ""), commands, c, item_names)
                )
                if funfare_pending is not None:
                    body.append(funfare(funfare_pending, key))
                    funfare_pending = None
                else:
                    body.append(soc_events.mnemonic("Msg", strings=(key,)))
            elif (
                toytown
                and op == soc_trial.PATTERN_LINE
                and npc is not None
                and msgsets is not None
                and body
                and body[-1]["mnemonic"] == "Msg"
            ):
                # the child's line for this visit's pattern: one Msg per pattern, by its flag
                mode = (c.get("bytes") or [0])[0]
                table = msgsets[op]
                lines = [
                    table[p][npc * 3 + mode]
                    if 0 <= npc * 3 + mode < len(table[p])
                    else None
                    for p in range(len(soc_trial.PATTERN_FLAGS))
                ]
                if any(line is None for line in lines):
                    out.skipped.append(op)
                    continue
                out.text.pop(body.pop()["operands"]["sValues"][0], None)
                keys = []
                for p, line in enumerate(lines):
                    key = f"MSG_SOC_EV_{event:04X}_N{npc:02d}_P{p}_{text_n}"
                    out.text[key] = soc_events.pr_text(line)
                    keys.append(key)
                text_n += 1
                start = len(body)
                pf = soc_trial.PATTERN_FLAGS
                body += [
                    _flag_branch(pf[1], 1, start + 4),
                    _flag_branch(pf[2], 1, start + 7),
                    soc_events.mnemonic("Msg", strings=(keys[0],)),
                    soc_events.mnemonic("Jump", (start + 9,)),
                    soc_events.mnemonic("Nop"),
                    soc_events.mnemonic("Msg", strings=(keys[1],)),
                    soc_events.mnemonic("Jump", (start + 9,)),
                    soc_events.mnemonic("Nop"),
                    soc_events.mnemonic("Msg", strings=(keys[2],)),
                    soc_events.mnemonic("Nop"),
                ]
            elif (
                toytown
                and op == soc_trial.IS_HIDER
                and c.get("targets")
                and npc is not None
            ):
                # on only if this child hides in this visit's pattern
                patterns = [p for p, h in enumerate(soc_trial.HIDERS) if h == npc]
                cont = len(body) + len(patterns) + 1
                for p in patterns:
                    body.append(_flag_branch(soc_trial.PATTERN_FLAGS[p], 1, cont))
                fixups.append((len(body), c["targets"][0]))
                body.append(soc_events.mnemonic("Jump", (0,)))
                body.append(soc_events.mnemonic("Nop"))
            elif (
                toytown
                and op == soc_trial.BY_PATTERN
                and len(c.get("targets", [])) == len(soc_trial.PATTERN_FLAGS)
            ):
                t0, t1, t2 = c["targets"]
                pf = soc_trial.PATTERN_FLAGS
                for flag, target in ((pf[2], t2), (pf[1], t1)):
                    fixups.append((len(body), target))
                    body.append(_flag_branch(flag, 1, 0))
                fixups.append((len(body), t0))
                body.append(soc_events.mnemonic("Jump", (0,)))
            elif (
                op in ("give_item", "take_item")
                and c.get("list") == EVENT_ITEMS
                and item_contents
                and c.get("index") in item_contents
            ):
                # FF1 PR's own GetItem / UseItem (Princess Sarah's Lute, sc_e_0004), and a flag
                # that says the party holds it (its scripts have no item-count branch)
                item_index = c["index"]
                give = op == "give_item"
                body.append(
                    soc_events.mnemonic(
                        "GetItem" if give else "UseItem", (item_contents[item_index], 1)
                    )
                )
                body.append(
                    soc_events.mnemonic(
                        "SetFlag", (have_flag(item_index),), (soc_events.SCENARIO_FLAG,)
                    )
                    if give
                    else soc_events.clear_flag(have_flag(item_index))
                )
            elif (
                op == "check_item"
                and c.get("list") == EVENT_ITEMS
                and item_contents
                and c.get("index") in item_contents
                and isinstance(c.get("to_if_missing"), int)
            ):
                fixups.append((len(body), c["to_if_missing"]))
                body.append(_flag_branch(have_flag(c["index"]), 0, 0))
            elif (
                beavers is not None
                and op == soc_beavers.GOTO_ROOM
                and npc_number is not None
            ):
                mode = (c.get("bytes") or [soc_beavers.OUT])[0]
                # the plugin walks it (Beavers.cs); the script waits for the walk
                body += soc_beavers.goto_room(npc_number, mode, len(body))
            elif (
                beavers is not None
                and op == soc_beavers.IN_ROOM
                and c.get("targets")
                and npc_number is not None
            ):
                fixups.append((len(body), c["targets"][0]))
                body.append(_flag_branch(soc_trial.gone_flag(npc_number), 0, 0))
            elif (
                beavers is not None
                and op == soc_beavers.COUNTS_MATCH
                and c.get("targets")
            ):
                fixups.append((len(body), c["targets"][0]))
                body.append(_flag_branch(soc_beavers.MATCH_FLAG, 0, 0))
            elif (
                beavers is not None
                and op == soc_beavers.SAGE_TEXT
                and (c.get("bytes") or [BEAVER_OWN_LINE])[0]
                in (soc_beavers.ASK, soc_beavers.AGAIN)
                and any(m["mnemonic"] == "Msg" for m in body)
            ):
                opened = next(m for m in reversed(body) if m["mnemonic"] == "Msg")
                out.text.pop(opened["operands"]["sValues"][0], None)
                ask = c["bytes"][0] == soc_beavers.ASK
                opened["operands"]["sValues"][0] = (
                    soc_beavers.ASK_KEY if ask else soc_beavers.AGAIN_KEY
                )
            elif (
                beavers is not None
                and op == "load_map"
                and c.get("map") == soc_beavers.BEAVER_MAP
            ):
                # the wrong answer reloads the floor on Dawn of Souls (a fresh load: 0x80 rolls new
                # counts, stage 0, every beaver back on its start cell): the floor's task flags
                # cleared, then the map loaded again as FF1 PR's own warp reloads its map
                # (sc_war_30071_2: FadeOut, ChangeMap with skipFade 0 and no arrival script, the load
                # fading in)
                body += soc_beavers.reset(beavers)
                if change_map is not None and change_map(c) is not None:
                    reload = soc_events.mnemonic(
                        "ChangeMap", (*change_map(c), 0, soc_beavers.RELOAD_SKIP_FADE)
                    )
                    reload["comment"] = "pr: sc_war_30071_2"
                    body.append(reload)
                    after_reload = True
            elif op == "party_status" and c.get("action") == PARTY_STATUS:
                value = c.get("value")
                if value in RECOVER:
                    # FF1 PR's own full recovery (its inns' RecoveryHP / RecoveryMP 0, 0, 0)
                    body.append(soc_events.mnemonic(RECOVER[value], (0, 0, 0)))
                elif value in DRAIN_FLAGS:
                    # no PR command drops HP to 1 or MP to 0: a request the plugin carries out
                    body.append(
                        soc_events.mnemonic(
                            "SetFlag",
                            (DRAIN_FLAGS[value],),
                            (soc_events.SCENARIO_FLAG,),
                        )
                    )
                else:
                    out.skipped.append(op)
            elif op == "check_flag" and c.get("bank") == EVENT_BANK:
                value = 1 if c["condition"] == "jump_if_set" else 0
                fixups.append((len(body), c["to"]))
                body.append(
                    soc_events.mnemonic(
                        "Branch",
                        (c["flag"], value, 0),
                        (EVENT_LOCAL, soc_events.EQUALS, soc_events.IMMEDIATE),
                    )
                )
            elif op == "set_flag" and c.get("bank") == EVENT_BANK:
                body.append(
                    soc_events.mnemonic(
                        "Calc",
                        (c["flag"], 1 if c.get("mode", 0) == 0 else 0),
                        (EVENT_LOCAL, soc_events.ASSIGN, soc_events.IMMEDIATE_VALUE),
                    )
                )
            elif op == "check_flag" and flag_of(c) is not None:
                value = 1 if c["condition"] == "jump_if_set" else 0
                fixups.append((len(body), c["to"]))
                body.append(
                    soc_events.mnemonic(
                        "Branch",
                        (flag_of(c), value, 0),
                        (
                            soc_events.SCENARIO_FLAG,
                            soc_events.EQUALS,
                            soc_events.IMMEDIATE,
                        ),
                    )
                )
            elif op == "set_flag" and flag_of(c) is not None and c.get("mode", 0) == 0:
                body.append(
                    soc_events.mnemonic(
                        "SetFlag", (flag_of(c),), (soc_events.SCENARIO_FLAG,)
                    )
                )
                if chest and n and npc_number is not None:
                    # won: the map is set up again after the battle, so the chest is opened again, as
                    # sc_t_0040_after does; its flag first, which keeps the opening quiet
                    ref = soc_trial.npc_ref(npc_number)
                    body += [
                        soc_events.mnemonic("SetFlag", (chest,), (TREASURE_FLAG,)),
                        soc_events.mnemonic(
                            "TreasureBox", (ref, CHEST_OPEN, CHEST_NO_LINE)
                        ),
                    ]
            elif op == "yes_no":
                # as the base scripts ask (Cornelia's inn): Select, then Branch on the answer
                # mode 0x80 starts the cursor on No, as FF1 PR's own warp prompts do
                start = CURSOR_ON_NO if c.get("mode", 0) & YES_NO_DEFAULT_NO else 0
                # mode bit 1 offers Right / Left (the beavers' question): the plugin shows
                # those words for Yes and No while this flag is set (Choices.cs)
                right_left = bool(c.get("mode", 0) & YES_NO_RIGHT_LEFT)
                if right_left:
                    body.append(
                        soc_events.mnemonic(
                            "SetFlag",
                            (soc_flags.RIGHT_LEFT_FLAG,),
                            (soc_events.SCENARIO_FLAG,),
                        )
                    )
                body.append(soc_events.mnemonic("Select", (0, 0, start)))
                if right_left:
                    body.append(soc_events.clear_flag(soc_flags.RIGHT_LEFT_FLAG))
                fixups.append((len(body), c["to_if_no"]))
                body.append(
                    soc_events.mnemonic(
                        "Branch",
                        (0, ANSWER_NO, 0),
                        (SELECTION, soc_events.EQUALS, soc_events.IMMEDIATE),
                    )
                )
            elif op in STAGE_SELECT and len(c.get("targets", [])) == STAGES:
                # go to one of three places by the floor's task stage (HMS Jayne: 0x83 and kin)
                t0, t1, t2 = c["targets"]
                for flag, target in ((STAGE_2_FLAG, t2), (STAGE_1_FLAG, t1)):
                    fixups.append((len(body), target))
                    body.append(
                        soc_events.mnemonic(
                            "Branch",
                            (flag, 1, 0),
                            (
                                soc_events.SCENARIO_FLAG,
                                soc_events.EQUALS,
                                soc_events.IMMEDIATE,
                            ),
                        )
                    )
                fixups.append((len(body), t0))
                body.append(soc_events.mnemonic("Jump", (0,)))
            elif op == soc_trial.TASK_DONE and c.get("targets"):
                # 0x99: on only once the floor's task slots are filled (each a gone flag)
                for slot in range(soc_trial.TASK_SLOTS):
                    fixups.append((len(body), c["targets"][0]))
                    body.append(_flag_branch(soc_trial.gone_flag(slot), 0, 0))
            elif (
                op == soc_trial.STAIRS_TABLE
                and c.get("bytes", [])[:2] == soc_trial.STAIRS_SHOWN
            ):
                # 0x9A(1, 1): the floor's stairs drawn, here and now (under the event's white)
                body.append(
                    soc_events.mnemonic(
                        "SetFlag",
                        (soc_trial.STAIRS_DRAWN_FLAG,),
                        (soc_events.SCENARIO_FLAG,),
                    )
                )
            elif op in STAGE_SET and c.get("bytes"):
                # 0x84: the stage becomes byte 2 (vanilla: 1, then 2; it only rises)
                stage = c["bytes"][0]
                for flag in (STAGE_1_FLAG, STAGE_2_FLAG)[:stage]:
                    body.append(
                        soc_events.mnemonic(
                            "SetFlag", (flag,), (soc_events.SCENARIO_FLAG,)
                        )
                    )
            elif op == "jump":
                fixups.append((len(body), c["to"]))
                body.append(soc_events.mnemonic("Jump", (0,)))
            elif op == "end":
                body.append(soc_events.mnemonic("Exit"))
            elif op in ("battle", "battle_formation") and n + 1 < len(names):
                formation = c.get("formation")
                if formation == soc_trial.FLOOR_BATTLE_FORMATION:
                    body.append(
                        soc_events.mnemonic(
                            "Encount",
                            (floor_party,),
                            (names[n + 1], soc_trial.FLOOR_BATTLE_MARK),
                        )
                    )
                    body.append(soc_events.mnemonic("Exit"))
                    continue
                if formation is None and battle_formations is not None:
                    formation = battle_formations.get(c["battle"])
                if formation is None:
                    out.skipped.append(op)
                    continue
                out.battles.append((formation, names[n]))
                body.append(soc_events.mnemonic("Encount", (0,), (names[n + 1],)))
                body.append(soc_events.mnemonic("Exit"))
            elif (
                op == "load_map"
                and change_map is not None
                and change_map(c) is not None
            ):
                body.append(soc_events.mnemonic("ChangeMap", change_map(c)))
            elif op == RUN_NEXT_TRIGGER and next_trigger is not None:
                if (
                    next_trigger[0] == PR_WORLD_MAP
                ):  # out to the world: the stack emptied
                    body.append(soc_events.mnemonic(CLEAR_RETURN_POINTS))
                body.append(soc_events.mnemonic("ChangeMap", next_trigger))
            elif (
                op in MSGSET_OPS
                and npc is not None
                and msgsets is not None
                and (line := msgset_line(c, npc, msgsets)) is not None
                and any(m["mnemonic"] == "Msg" for m in body)
            ):
                opened = next(m for m in reversed(body) if m["mnemonic"] == "Msg")
                # the text just loaded only opens the box: no line of its own is said
                out.text.pop(opened["operands"]["sValues"][0], None)
                key = f"MSG_SOC_EV_{event:04X}_N{npc:02d}_{text_n}"
                text_n += 1
                out.text[key] = soc_events.pr_text(line)
                opened["operands"]["sValues"][0] = key
            elif (
                trial is not None
                and op == soc_trial.TRIAL_TEXT
                and any(m["mnemonic"] == "Msg" for m in body)
            ):
                # the text just loaded ("0") is the quota, or what remains: the plugin's lines
                opened = next(m for m in reversed(body) if m["mnemonic"] == "Msg")
                out.text.pop(opened["operands"]["sValues"][0], None)
                kind = (c.get("bytes") or [soc_trial.ASK])[0]
                opened["operands"]["sValues"][0] = (
                    soc_trial.ASK_KEY if kind == soc_trial.ASK else soc_trial.LEFT_KEY
                )
            elif trial is not None and op == soc_trial.QUOTA_MET and c.get("targets"):
                # on to the target unless the quota is met (the flag the plugin keeps)
                fixups.append((len(body), c["targets"][0]))
                body.append(
                    soc_events.mnemonic(
                        "Branch",
                        (soc_trial.DONE_FLAG, 0, 0),
                        (
                            soc_events.SCENARIO_FLAG,
                            soc_events.EQUALS,
                            soc_events.IMMEDIATE,
                        ),
                    )
                )
            elif op == "npc_update" and c.get("action") == soc_trial.SHOW:
                who = soc_trial.npc_ref(c["npc"])
                at, shown, act = puppets[-1] if puppets else (-1, [], None)
                if (
                    act == "Show"
                    and at == len(body) - 1
                    and len(shown) < soc_trial.PUPPET_SLOTS
                ):
                    shown.append(who)  # all in one frame, as Dawn of Souls (0xA4's 27)
                else:
                    puppets.append((len(body), [who], "Show"))
                    body.append(soc_events.mnemonic("Call", (0,)))
            elif start_up and op == "npc_update" and c.get("action") == soc_trial.HIDE:
                # a start-up hides one of the map's NPCs (0x96's Excalibur until the mermaid
                # points it out, who shows it again with action 3)
                puppets.append((len(body), [soc_trial.npc_ref(c["npc"])], "Hide"))
                body.append(soc_events.mnemonic("Call", (0,)))
            elif op == "remove_trigger" and c.get("event"):
                # the object of that event gone (a lock, a door, a trigger's sprite)
                puppets.append(
                    (
                        len(body),
                        soc_trial.hidden_together(soc_trial.event_ref(c["event"])),
                        "Hide",
                    )
                )
                body.append(soc_events.mnemonic("Call", (0,)))
            elif (
                op in (soc_trial.GONE, soc_trial.SLOT_FILLED) and npc_number is not None
            ):
                # the NPC is gone for the visit: its flag, and hidden now
                body.append(
                    soc_events.mnemonic(
                        "SetFlag",
                        (soc_trial.gone_flag(npc_number),),
                        (soc_events.SCENARIO_FLAG,),
                    )
                )
                puppets.append((len(body), [soc_trial.npc_ref(npc_number)], "Hide"))
                body.append(soc_events.mnemonic("Call", (0,)))
            elif (
                (walker or leaves)
                and op == "move_npc"
                and c.get("npc") == WALKER_SELF
                and npc_number is not None
            ):
                # the talker walks (the elder stepping aside): Move as a puppet, then at the
                # walk's end the original is hidden for the visit and its copy there shown. A
                # talker that walks off and is taken away (Toy Town's child, the giant) only walks
                if c.get("direction") in MOVE_DIRECTION:
                    ref = soc_trial.npc_ref(npc_number)
                    step = [
                        soc_events.mnemonic(
                            "Move",
                            (
                                MOVE_DIRECTION[c["direction"]],
                                c["tiles"],
                                MOVE_PACES[c["speed"]],
                            ),
                        )
                    ]
                    during = during_step([x for x, _ in part[k + 1 :]], landed)
                    if during:
                        # what the event does while the step is walked (the giant's footstep 4
                        # frames into each): beside the Move, as FF1 PR's own giant walks
                        # (sc_e_0018), not after it
                        folded.update(range(k + 1, k + 1 + during[0]))
                        acts = [(ref, step), (soc_event_kinds.LEADER, during[1])]
                        puppets.append((len(body), [], ("multi", acts)))
                    else:
                        puppets.append((len(body), [ref], step))
                    body.append(soc_events.mnemonic("Call", (0,)))
                if walker and c["at"] == last_step:
                    walk_done(npc_number, body, puppets)
                    if straight_to_end([x for x, _ in part[k + 1 :]], landed):
                        copied[soc_trial.npc_ref(npc_number)] = len(puppets)
            elif soc_event_kinds.is_drift_add(c):
                drift_npc = c.get("npc")
                k = next(i for i, x in enumerate(commands) if x is c)
                out.drifts[soc_event_kinds.DRIFT_REF] = soc_event_kinds.drift_path(
                    commands[k + 1 :], drift_npc or 0
                )
                puppets.append(
                    (len(body), [soc_event_kinds.DRIFT_REF], soc_event_kinds.drift_on())
                )
                body.append(soc_events.mnemonic("Call", (0,)))
            elif (
                op == "shift_npc"
                and drift_npc is not None
                and c.get("npc") == drift_npc
            ):
                pass  # the plugin moves it along the path (Drifts.cs)
            elif (
                op == "remove_npc"
                and drift_npc is not None
                and c.get("npc") == drift_npc
            ):
                puppets.append(
                    (
                        len(body),
                        [soc_event_kinds.DRIFT_REF],
                        soc_event_kinds.balloon_off(),
                    )
                )
                body.append(soc_events.mnemonic("Call", (0,)))
                drift_npc = None
            elif op == "remove_npc" and leaving(c) and npc_number is not None:
                # remove_npc mode 0 on the talker: off the map until it is loaded again
                if stays_gone:
                    # and on later loads too, where the map's start-up takes it out
                    # (``leaves_for_good``): its gone flag, which the floor's script reads
                    body.append(
                        soc_events.mnemonic(
                            "SetFlag",
                            (soc_trial.gone_flag(npc_number),),
                            (soc_events.SCENARIO_FLAG,),
                        )
                    )
                puppets.append((len(body), [soc_trial.npc_ref(npc_number)], "Hide"))
                body.append(soc_events.mnemonic("Call", (0,)))
            elif op == "delay":
                body += (
                    soc_event_kinds.delay_after_display(c)
                    if displayed == len(body)
                    else soc_event_kinds.delay(c)
                )
                displayed = -1
            elif op == "fade":
                body += soc_event_kinds.fade(c)
                dimmed = soc_event_kinds.dims_the_map(c)
            elif soc_event_kinds.is_pose_start(c):
                posing = not pose_framed
            elif soc_event_kinds.is_bow(c):
                puppets.append(
                    (len(body), [soc_event_kinds.LEADER], soc_event_kinds.bow())
                )
                body.append(soc_events.mnemonic("Call", (0,)))
                posed = True
            elif (
                by_facing
                and soc_event_kinds.is_item_pose_frame(c)
                and c["frame"] == soc_event_kinds.BACK_POSE_FRAME
            ):
                pass  # the leader keeps its back turned
            elif soc_event_kinds.is_item_pose_frame(c):
                # every one of them: 0x236E has four, one on each way out of its 0x61
                puppets.append(
                    (len(body), [soc_event_kinds.LEADER], soc_event_kinds.item_pose())
                )
                body.append(soc_events.mnemonic("Call", (0,)))
                posed = True
            elif (
                pose_event
                and op == soc_event_kinds.POSE_FRAME
                and c.get("npc") == soc_event_kinds.STAND_IN
                and soc_event_kinds.look(soc_event_kinds.pose_facing(c) or "")
            ):
                # the stand-in on a facing frame: the leader faces that way, and a pose that was
                # up is over (the giant's scene: right again once the ruby has flashed, then down
                # and right again as the giant goes)
                puppets.append(
                    (
                        len(body),
                        [soc_event_kinds.LEADER],
                        [
                            *(soc_event_kinds.pose_end() if posed else []),
                            *(
                                soc_event_kinds.look(
                                    soc_event_kinds.pose_facing(c) or ""
                                )
                                or []
                            ),
                        ],
                    )
                )
                body.append(soc_events.mnemonic("Call", (0,)))
                posed = False
            elif pose_event and soc_event_kinds.is_stand_in_gone(c):
                # the leader's stand-in taken away by its member number (remove_npc 0 mode 1,
                # after show_leader True): FF1 PR's leader is himself again, so a pose still up
                # ends here (0x234B has no facing frame after its pose); the talker stays
                if posed:
                    puppets.append(
                        (
                            len(body),
                            [soc_event_kinds.LEADER],
                            soc_event_kinds.pose_end(),
                        )
                    )
                    body.append(soc_events.mnemonic("Call", (0,)))
                    posed = False
            elif soc_event_kinds.is_pose_end(c):
                if by_facing:
                    # a leader who faced up took no pose: ending one would turn it to the front
                    start = len(body)
                    body += [
                        soc_events.mnemonic(
                            soc_events.BY_FACING,
                            (start + 3, start + 1, start + 1, start + 1),
                        ),
                        soc_events.mnemonic("Nop"),
                    ]
                puppets.append(
                    (len(body), [soc_event_kinds.LEADER], soc_event_kinds.pose_end())
                )
                body.append(soc_events.mnemonic("Call", (0,)))
                if by_facing:
                    body.append(soc_events.mnemonic("Nop"))
                posed = False
            elif op == "face_party" and soc_event_kinds.look(c.get("direction", "")):
                puppets.append(
                    (
                        len(body),
                        [soc_event_kinds.LEADER],
                        soc_event_kinds.look(c["direction"]) or [],
                    )
                )
                body.append(soc_events.mnemonic("Call", (0,)))
            elif op in soc_event_kinds.DISPLAY and npc_number is not None:
                # EvtNpcDispOn / Off on the event's own NPC (a beaten soul's flicker)
                action = soc_event_kinds.DISPLAY[op]
                puppets.append((len(body), [soc_trial.npc_ref(npc_number)], action))
                body.append(soc_events.mnemonic("Call", (0,)))
                displayed = len(body)
            elif (
                chest
                and op == soc_event_kinds.POSE_FRAME
                and soc_event_kinds.pose_npc(c) in (WALKER_SELF, npc_number)
                and c.get("frame") == CHEST_OPEN_FRAME
                and npc_number is not None
            ):
                pass  # the talker is a chest (sprite 0xC7: frame 1 open): the talk opened it
            elif chest and op == "music" and c.get("id") == CHEST_SOUND:
                pass
            elif (
                op in (soc_event_kinds.POSE_STATE, soc_event_kinds.POSE_FRAME)
                and soc_event_kinds.pose_npc(c) == WALKER_SELF
                and npc_number is not None
                and soc_event_kinds.look(soc_event_kinds.pose_facing(c) or "")
            ):
                # the talker turns (0x21) or holds a frame (0x1F): FF1 PR's LookAt on it
                facing = soc_event_kinds.pose_facing(c) or ""
                if op == soc_event_kinds.POSE_STATE:
                    held = facing
                puppets.append(
                    (
                        len(body),
                        [soc_trial.npc_ref(npc_number)],
                        soc_event_kinds.look(facing) or [],
                    )
                )
                body.append(soc_events.mnemonic("Call", (0,)))
            elif (
                op == soc_event_kinds.POSE_RELEASE
                and soc_event_kinds.pose_npc(c) == WALKER_SELF
                and npc_number is not None
            ):
                # 0x20: the held frame let go, back to the facing its state shows
                puppets.append(
                    (
                        len(body),
                        [soc_trial.npc_ref(npc_number)],
                        soc_event_kinds.look(held) or [],
                    )
                )
                body.append(soc_events.mnemonic("Call", (0,)))
            elif (
                op == soc_event_kinds.POSE_RELEASE
                and soc_event_kinds.pose_npc(c) in switched
                and soc_event_kinds.pose_npc(c) != npc_number
            ):
                # 0x20 on a held NPC the start-up froze (0xC1's broken robot): it walks once the
                # event is over (the same still picture until then), so its walking copy, on the
                # same cell, takes its place there: shown sooner, it starts a step and stops in it
                ref = soc_trial.npc_ref(soc_event_kinds.pose_npc(c) or 0)
                if straight_to_end([x for x, _ in part[k + 1 :]], landed):
                    let_go.append(ref)
                else:
                    swap(ref, body, puppets)
            elif op == "jump_by_facing" and pose_event:
                # it picks the stand-in's frame for the leader's facing; down goes on
                at = len(body)
                for way, slot in soc_event_kinds.DIRECTION.items():
                    if way != "down":
                        fixups.append((at, c[f"to_if_{way}"], slot))
                body += [
                    soc_events.mnemonic(
                        soc_events.BY_FACING, (at + 1, at + 1, at + 1, at + 1)
                    ),
                    soc_events.mnemonic("Nop"),
                ]
                by_facing = True
            elif soc_event_kinds.is_balloon(c) and npc_number is not None:
                puppets.append(
                    (
                        len(body),
                        [soc_event_kinds.BALLOON_REF],
                        soc_event_kinds.balloon_on(soc_trial.npc_ref(npc_number)),
                    )
                )
                body.append(soc_events.mnemonic("Call", (0,)))
                balloon_up = True
            elif op == soc_event_kinds.WARP_OP:
                body.append(soc_event_kinds.wait(soc_event_kinds.WARP_WAIT))
                own_sound = (
                    c.get("bytes", [0])[0] in soc_event_kinds.WARP_MODES_WITH_SOUND
                )
                puppets.append(
                    (len(body), [], ("multi", soc_event_kinds.warp_acts(own_sound)))
                )
                body.append(soc_events.mnemonic("Call", (0,)))
                body.append(soc_event_kinds.wait(soc_event_kinds.WARP_WAIT))
                warped = True
            elif is_jingle(c) and body and body[-1]["mnemonic"] == "Msg":
                # the jingle plays while the line just loaded is shown (Dawn of Souls loads the
                # line, plays the jingle, then shows the box): FF1 PR's own MsgFunfare does that
                # (sc_e_0004_1 "MSG_LUTE_03", sc_e_0012); a plain Msg then PlayBGM played it after
                body[-1] = funfare(c["id"], body[-1]["operands"]["sValues"][0])
            elif c["at"] in jingle_before_line:
                funfare_pending = jingle_before_line[c["at"]]
            elif op == "music" and c["at"] in sound_waits:
                body.extend(soc_event_kinds.delay({"frames": sound_waits[c["at"]]}))
            elif op == "music" and c["at"] in over_music:
                pass
            elif op == "music" and sound(c, resumes) is not None:
                body.extend(sound(c, resumes) or [])
            elif op == "remove_npc" and c.get("npc") == LEADER_STAND_IN:
                pass  # the item pose's stand-in (LEADER_STAND_IN)
            elif op not in SKIPPED_QUIET:
                out.skipped.append(op)
        if n + 1 in run_on:
            body.append(soc_events.mnemonic("ChangeScript", (0,), (names[n + 1],)))
        stop = len(body)  # a Nop before the Exit: where a jump out of this part goes
        body += [soc_events.mnemonic("Nop"), soc_events.mnemonic("Exit")]
        handover: dict[
            int, int
        ] = {}  # a later part's script -> where its ChangeScript sits
        for at, to, *slot in fixups:
            target = index.get(to)
            later = part_starts.get(to)
            if target is None and later is not None and later > n:
                # a jump to the start of an after-battle part without the battle (Dawn of Souls'
                # "already won" lines): hand over to that part's script, as FF1 PR's own scripts
                # pass to another (ChangeScript, sc_hol_30060_1)
                if later not in handover:
                    handover[later] = len(body)
                    body += [
                        soc_events.mnemonic("Nop"),
                        soc_events.mnemonic("ChangeScript", (0,), (names[later],)),
                        soc_events.mnemonic("Exit"),
                    ]
                target = handover[later]
            elif target is None:
                # a jump into the middle of a part after a battle: the event ends here. Where it
                # lands on an end (a battle's own lose/flee target, an already-done check) that is
                # what Dawn of Souls does too: its win falls through into the after-battle part
                target = stop
                if not ends_quietly(commands, to):
                    out.skipped.append("jump across a battle")
            ops = body[at]["operands"]
            (default, *_) = soc_events.TARGET_SLOTS[body[at]["mnemonic"]]
            ops["iValues"][slot[0] if slot else default] = target
        # FF1 PR switches on whoever a puppet turns: the walked elder's last look put his hidden
        # original back beside his copy, so the copy looks instead
        puppets = [
            (
                at,
                [
                    soc_trial.twin_ref(e) if i >= copied.get(e, i + 1) else e
                    for e in who
                ],
                act,
            )
            for i, (at, who, act) in enumerate(puppets)
        ]
        shared: dict[tuple[tuple[int, ...], str], int] = {}
        for k, (at, entities, action) in enumerate(puppets):
            # FF1 PR's own way to show or hide an entity: a block run on it as a puppet (one
            # block for each entity and action, however often it is called: the flicker)
            if isinstance(action, str) and (tuple(entities), action) in shared:
                body[at]["operands"]["iValues"][0] = shared[(tuple(entities), action)]
                continue
            start = len(body)
            if isinstance(action, str):
                shared[(tuple(entities), action)] = start
            label = f"{soc_events.SEGMENT_PREFIX}puppet{k}"
            if isinstance(action, tuple):  # ("multi", each entity's own mnemonics)
                body += soc_event_kinds.multi_block(start, action[1], label)
            else:
                body += soc_trial.puppet_block(start, entities, action, label)
            body[at]["operands"]["iValues"][0] = start
        out.scripts[names[n]] = soc_events.script(body)
    return out


PARTY_STATUS = (
    4  # party_status action: 0 HP full, 1 MP full, 2 HP to 1, 3 MP to 0 (Feyhome)
)
RECOVER = {0: "RecoveryHP", 1: "RecoveryMP"}
# ScenarioFlag1: "drop the party's HP to 1" / "MP to 0", done and cleared by the plugin (Items.cs)
DRAIN_FLAGS = soc_flags.DRAIN_FLAGS
EVENT_ITEMS = "event_items"
# "the party holds event item n" (soc_flags.HAVE_FIRST + n),
# kept across visits
HAVE_FLAG_BASE = soc_flags.HAVE_FIRST
# remove_npc's second operand says what its first one numbers: 0 one of the map's NPCs, 1 a party
# member's stand-in (load_pc_sprite member n; soc_event_kinds.REMOVE_MEMBER). Every mode 1 in
# the game follows a load_pc_sprite of that member (0x233C, 0x234B, 0x2362, 0x23D1-0x23D3,
# 0x23F4), and HMS Jayne's Script Snippets end the leader's "!" the same way: load_pc_at_leader
# %PC_Sprite_0x0, hide_leader, ..., reveal_leader, remove_npc %PC_0x0 0x1
REMOVE_TILL_RELOAD = 0


def leaving(c: dict[str, Any]) -> bool:
    """remove_npc mode 0 on the event's own NPC: it leaves the map until the map is loaded again
    (Toy Town's child after its last walk, the giant after eating the ruby)."""
    return (
        c["op"] == "remove_npc"
        and c.get("npc") == WALKER_SELF
        and c.get("mode") == REMOVE_TILL_RELOAD
    )


def leaves_for_good(
    commands: list[dict[str, Any]], init_commands: list[dict[str, Any]], event: int
) -> bool:
    """The event's NPC leaves (``leaving``) and the map's start-up takes it out on later loads:
    0xB7's giant, whose event 0x2362 sets Soul of Chaos flag 0 and whose map's start-up runs
    remove_trigger 0x2362 while that flag is set."""
    return any(leaving(c) for c in commands) and any(
        c["op"] == "remove_trigger" and c.get("event") == event for c in init_commands
    )


def have_flag(index: int) -> int:
    return HAVE_FLAG_BASE + index


def _flag_branch(flag: int, value: int, to: int) -> dict[str, Any]:
    """Branch to ``to`` when ScenarioFlag1 ``flag`` equals ``value``."""
    return soc_events.mnemonic(
        "Branch",
        (flag, value, to),
        (soc_events.SCENARIO_FLAG, soc_events.EQUALS, soc_events.IMMEDIATE),
    )


def npc_template(export: Path) -> dict[str, Any]:
    import soc_tilesets

    group, name, asset = NPC_TEMPLATE
    data = json.loads(
        (soc_tilesets.res(export, group) / name / "entity_default.json").read_text(
            encoding="utf-8"
        )
    )
    for lay in data["layers"]:
        for o in lay.get("objects", []):
            props = {p["name"]: p["value"] for p in o.get("properties", [])}
            if props.get("object_type") == OBJ_NPC and props.get("asset_id") == asset:
                return o
    raise ValueError("no NPC to copy")


def place(
    template: dict[str, Any],
    x: int,
    y: int,
    entity_id: int,
    values: dict[str, Any],
    name: str,
) -> dict[str, Any]:
    o = copy.deepcopy(template)
    o["id"], o["name"] = entity_id, name
    o["x"], o["y"] = x * soc_floor.TILE_PX, (y + 1) * soc_floor.TILE_PX
    for p in o["properties"]:
        if p["name"] in values:
            p["value"] = values[p["name"]]
        elif p["name"] == "entity_id":
            p["value"] = entity_id
    return o


def set_parties(
    tr: Translated, party_of: dict[int, int], marks: dict[int, str] | None = None
) -> list[int]:
    """Each Encount gets its formation's party, and a formation's mark (a draw the plugin
    makes) as its second string; returns formations left without one."""
    missing = []
    for formation, name in tr.battles:
        party = party_of.get(formation)
        for m in tr.scripts[name]["Mnemonics"]:
            if m["mnemonic"] == "Encount" and m["operands"]["iValues"][0] == 0:
                if party is None:
                    missing.append(formation)
                else:
                    m["operands"]["iValues"][0] = party
                    if marks and formation in marks:
                        m["operands"]["sValues"][1] = marks[formation]
                break
    return missing


def region_template(export: Path) -> dict[str, Any]:
    """An event region (type 2) of the base maps, to copy for the GBA's event triggers."""
    pattern = "map_3*/Assets/GameAssets/Serial/Res/Map/*/Map_*/entity_default.json"
    for path in sorted(export.glob(pattern)):
        data = json.loads(path.read_text(encoding="utf-8"))
        for lay in data["layers"]:
            for o in lay.get("objects", []):
                props = {p["name"]: p["value"] for p in o.get("properties", [])}
                if props.get("object_type") == OBJ_REGION and props.get("script_id"):
                    return o
    raise ValueError("no event region to copy")


@dataclass(frozen=True)
class Thing:
    """An NPC or event region to put on a map."""

    kind: int  # OBJ_NPC, OBJ_REGION or OBJ_SHOP
    x: int
    y: int
    asset: int
    script: str
    in_room: bool
    direction: int
    speed: int = (
        0  # the GBA's speed (0 still, 1 slow, 2 normal, higher faster): it walks about
    )
    product_group: int = 0  # a shopkeeper's goods
    relay: tuple[int, int] | None = (
        None  # the counter cell a shopkeeper is talked to across
    )
    message: str = ""  # a shopkeeper's greeting, or a blocker's line (text key)
    # how scripts name its entity before ids are known (soc_trial)
    ref: int | None = None
    event: int = 0  # its GBA event (remove_trigger names a thing by it)
    # a walker's box (x1, y1, x2, y2), Dawn of Souls' own (0x73); else the whole map
    area: tuple[int, int, int, int] | None = None
    patrol: int | None = (
        None  # its 0x73 patrol round ``area`` (PATROL_*), if it has one
    )
    # where its event walks it (Whisperwind's village elder): a copy stands there, shown once
    # the walk is done this visit (its gone flag)
    walk_end: tuple[int, int] | None = None
    # a chest that runs its event: FF1 PR's own chest, with this treasure flag
    chest_flag: int = 0
    # the copy's facing (PR direction bits): the start-up's place_npc direction there
    walk_end_direction: int = 0
    # a copy in another sprite on its cell, hidden: a dealt faerie's trickster look, which the
    # plugin shows in its place once the visit's trickster event has played (Reveals.cs)
    twin_asset: int | None = None
    # its start-up holds its frame (0x1F, no 0x20): it does not turn to who speaks to it
    held: bool = False


def npc_values(t: Thing) -> dict[str, Any]:
    """An NPC's look as its map entity's properties. FF1 PR turns an NPC to the party when it is
    spoken to only if ``eye_contact`` is set (FieldNonPlayer.TakeAction, 1.2.1.0; ``turn_around``
    is whether it turns back afterwards). One with nothing to say has no action, as FF1 PR's own:
    the copied NPC's action runs a script, and there is none to run."""
    values = {
        "asset_id": t.asset,
        "direction": t.direction,
        "message_key": "",
        "eye_contact": not t.held,
    }
    if not t.script:
        values["action_id"] = soc_events.NO_ACTION
    return values


def sprite_changes(init: list[dict[str, Any]]) -> dict[int, tuple[int, int]]:
    """A map start-up's sprite changes behind a flag test (check_flag jump_if_clear, then
    change_npc_sprite): GBA event of the NPC that changes -> (the PR flag, the GBA sprite)."""
    out: dict[int, tuple[int, int]] = {}
    for test, change in itertools.pairwise(init):
        flag = flag_of(test) if test["op"] == "check_flag" else None
        if (
            flag is not None
            and test.get("condition") == "jump_if_clear"
            and change["op"] == "change_npc_sprite"
        ):
            out[change["event"]] = (flag, change["sprite"])
    return out


def removed_checks(
    init: list[dict[str, Any]], refs: Container[int]
) -> list[soc_trial.Check]:
    """The people a map's start-up removes behind a Soul of Chaos flag (check_flag jump_if_clear,
    then remove_npc: Toy Town's boy once his task is done), hidden on every load while the flag is
    set. ``refs``: the entities the map has (a boss is another part's work)."""
    out: list[soc_trial.Check] = []
    for test, removal in itertools.pairwise(init):
        if (
            test["op"] == "check_flag"
            and test["bank"] == "soul_of_chaos"
            and test.get("condition") == "jump_if_clear"
            and removal["op"] == "remove_npc"
            and soc_trial.npc_ref(removal["npc"]) in refs
        ):
            flag = SOC_FLAG_BASE + test["flag"]
            out.append((flag, 0, [soc_trial.npc_ref(removal["npc"])]))
    return out


OBJ_MOVE_AREA = 13
MOVE_AREA_FIRST_ID = (
    200  # move areas' object ids (links), past the doors' and chest lids'
)


def move_area_template(export: Path) -> dict[str, Any]:
    """A walking NPC's area (type 13; the Cavern of Earth's bats link to theirs)."""
    import soc_tilesets

    data = json.loads(
        (
            soc_tilesets.res(export, "map_30031")
            / "Map_30031_2"
            / "entity_default.json"
        ).read_text(encoding="utf-8")
    )
    for lay in data["layers"]:
        for o in lay.get("objects", []):
            props = {p["name"]: p["value"] for p in o.get("properties", [])}
            if props.get("object_type") == OBJ_MOVE_AREA:
                return o
    raise ValueError("no move area to copy")


def move_area(
    template: dict[str, Any],
    x: int,
    y: int,
    entity_id: int,
    object_id: int,
    box: tuple[int, int, int, int],
) -> dict[str, Any]:
    """``box`` (x1, y1, x2, y2, inclusive), the cells a walker at (x, y) keeps to, as a region (y is
    its top edge)."""
    # grown to take in the start cell (0xB0's soul 2 starts a cell beside its Dawn of Souls box)
    x1, y1 = min(box[0], x), min(box[1], y)
    x2, y2 = max(box[2], x), max(box[3], y)
    o = copy.deepcopy(template)
    o["id"], o["name"] = entity_id, f"SocMoveArea{object_id}"
    o["x"], o["y"] = x1 * soc_floor.TILE_PX, y1 * soc_floor.TILE_PX
    o["width"] = (x2 - x1 + 1) * soc_floor.TILE_PX
    o["height"] = (y2 - y1 + 1) * soc_floor.TILE_PX
    for p in o["properties"]:
        if p["name"] == "entity_id":
            p["value"] = entity_id
        elif p["name"] == "object_id":
            p["value"] = object_id
    return o


# Dawn of Souls' 0x73 patrols (HMS Jayne `events/movement.md`): round the box's edge clockwise or
# anticlockwise, or back and forth along its row or column; no rest between two cells, unlike a
# wander's (ROM 0x0805A934-0x0805AB02). Built as FF1 PR routes: an object of type 14 the NPC (move
# type 3, Route) links to. FF1 PR turns back at a polyline's end and goes round a polygon for ever,
# its last point being the first again (PropertyPolyline.ConvertPropertyToData, 1.2.1.0)
PATROL_CLOCKWISE, PATROL_ANTICLOCKWISE, PATROL_ROW, PATROL_COLUMN = 0, 1, 2, 3
MOVE_ROUTE = 3
OBJ_POLYLINE = 14
RING_CORNERS = 4
ROUTE_PATROLS = True


def patrol_cells(patrol: int, box: tuple[int, int, int, int]) -> list[tuple[int, int]]:
    """The corners a patrol walks between, in order."""
    x1, y1, x2, y2 = box
    if patrol in (PATROL_ROW, PATROL_COLUMN) or x1 == x2 or y1 == y2:
        return [(x1, y1), (x2, y2)]
    ring = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]  # clockwise with y down
    return ring if patrol == PATROL_CLOCKWISE else [ring[0], *reversed(ring[1:])]


def patrol_route(
    template: dict[str, Any],
    entity_id: int,
    object_id: int,
    patrol: int,
    box: tuple[int, int, int, int],
) -> dict[str, Any]:
    """The route through the patrol's corners (cell centres), from a move area's copy: a ring
    closed as a polygon, a row or column as a polyline."""
    half = soc_floor.TILE_PX // 2
    cells = patrol_cells(patrol, box)
    ring = len(cells) == RING_CORNERS
    points = [
        (x * soc_floor.TILE_PX + half, y * soc_floor.TILE_PX + half)
        for x, y in ([*cells, cells[0]] if ring else cells)
    ]
    o = copy.deepcopy(template)
    o["id"], o["name"] = entity_id, f"SocRoute{object_id}"
    o["x"], o["y"] = points[0]
    o["width"] = o["height"] = 0
    o["polygon" if ring else "polyline"] = [
        {"x": px - points[0][0], "y": py - points[0][1]} for px, py in points
    ]
    props = [p for p in o["properties"] if p["name"] != "is_loop"]
    for p in props:
        if p["name"] == "entity_id":
            p["value"] = entity_id
        elif p["name"] == "object_id":
            p["value"] = object_id
        elif p["name"] == "object_type":
            p["value"] = OBJ_POLYLINE
    o["properties"] = [*props, {"name": "is_loop", "type": "bool", "value": True}]
    return o


ACTIONS = frozenset({"Msg", "Encount", "ChangeMap", "SetFlag", "Select"})


def does_something(tr: Translated) -> bool:
    """Whether any of the event's scripts shows, starts, sets or moves anything."""
    return any(
        m["mnemonic"] in ACTIONS for sc in tr.scripts.values() for m in sc["Mnemonics"]
    )


def event_destination(
    event: dict, soc_flags: frozenset[int]
) -> tuple[int, int, int] | None:
    """Where an event's first load_map takes the party (map, x, y), following its flag checks
    with the Soul of Chaos flags ``soc_flags`` set; None if it ends first."""
    by_at = {c["at"]: i for i, c in enumerate(event["commands"])}
    i = by_at.get(event.get("offset"), 0)
    for _ in range(len(event["commands"])):
        if i >= len(event["commands"]):
            return None
        c = event["commands"][i]
        op = c["op"]
        if op == "load_map":
            return (c["map"], c["x"], c["y"])
        if op == "end":
            return None
        if op == "jump":
            i = by_at[c["to"]]
            continue
        if op == "check_flag" and c.get("bank") == "soul_of_chaos":
            is_set = c["flag"] in soc_flags
            if (c["condition"] == "jump_if_clear") != is_set:
                i = by_at[c["to"]]
                continue
        i += 1
    return None


# commands an event may hold and still be only a warp (fades and waits around a load_map)
WARP_ONLY = frozenset(
    {"check_flag", "jump", "load_map", "end", *PACING_OPS, "unknown_68"}
)


def only_warps(event: dict) -> bool:
    """Whether an event does nothing but move the party (after its flag checks)."""
    ops = {c["op"] for c in event["commands"]}
    return "load_map" in ops and ops <= WARP_ONLY
