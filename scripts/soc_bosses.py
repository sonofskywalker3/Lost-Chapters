"""The Soul of Chaos bosses in FF1 Pixel Remaster: their rooms, battles, flags and sealed doors.

On the GBA each boss is a field sprite (the blue spirit, sprite 124) whose event shows the boss's
lines, starts one or two battles, sets a Soul of Chaos flag and changes the room's door tile so it can
no longer be walked through; the floor's start-up script hides the boss and seals the door for every
flag already set (events 0x232C-0x233B, ``events/map_init_*.json``). Built here the PR's way, as its
fiends are (Lich, ``Map_30031_5``):

- the boss is an orb object (type 10) that starts a script when touched; the PR has no blue spirit,
  so each dungeon's orb is the colour of its fiend's (reduced: the look);
- its script shows the lines (``Msg``) and starts the battle (``Encount`` with an after-battle
  script; a second battle, as Scarmiglione's second form, from the first one's);
- each after-battle script carries on in place, in the event's own order, as Dawn of Souls does
  (it loads no map after a boss; the party stays on the side it spoke from): the orb hidden (a
  puppet's ``Hide``, as Lich's own after-battle script ``sc_e_0021_2`` hides his orb), the
  boss's flag (``soc_flags.BOSS_FIRST`` and up) and the event's Soul of Chaos flags set, the seal
  put on the door (``SetEntities``, as Lich's script switches his room's next set on), the fade
  in from white, the event's line;
- a later load of the floor finds the same state through the floor's script, which shows the orb
  only while the flag is clear and, once it is set, a blocker on the sealed cell that says the
  line of the event Dawn of Souls puts there (0x23CB).
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import soc_event_kinds
import soc_events
import soc_flags
import soc_floor
import soc_npcs
import soc_trial

BOSS_FLAG_BASE = soc_flags.BOSS_FIRST  # + the boss's number over all dungeons
SEAL_TILE_OP = "unknown_2f"
# 0x77 ChangeYukaEvent: the trigger on a cell takes another exit record (0x7F's south exit leads
# to the restored village once its boss is beaten). Built in that exit's own script, which
# branches on the boss's flag (soc_dungeon.switch_sets and the cell's event), so nothing here
SWITCH_EXIT_OP = "unknown_77"
# what a boss event does after a battle, in its own order (``Boss.parts``)
HIDE, FLAG, SEAL, SWITCH, FADE, LINE = "hide", "flag", "seal", "switch", "fade", "line"
# npc_update's actions on the boss's own sprite: 2 hides it, 4 lets the party walk through it
# (no command of its own here: a hidden NPC blocks nothing in FF1 PR, seen for 0x8A's soldiers)
NPC_HIDE, NPC_PASSABLE = 2, 4
# commands that only open and close the text box of the line before them, or end the event
QUIET_AFTER = frozenset({"show_dialog", "close_dialog", "end"})
# the orb's entity in a script's SetPuppet until its map gives it an id
# (soc_dungeon.finish_boss_sets): below soc_trial's and soc_event_kinds' placeholders
ORB_REF_BASE = -2_000_000
BEATEN_LABEL = f"{soc_events.SEGMENT_PREFIX}beaten"


def orb_ref(number: int) -> int:
    return ORB_REF_BASE - number


SOC_BANK = (
    "soul_of_chaos"  # a Soul of Chaos flag (``soc_flags.SOC_FIRST`` + n in the mod)
)
SEAL_PREFIX = [
    203,
    35,
    255,
]  # 0x2F AddEvData: event 0x23CB, any slot, then (x, y) and 2
SEAL_EVENT = 0x23CB  # the event it puts on the door
# Dawn of Souls draws each Soul of Chaos boss as a blue spirit (a flame). FF1 PR has no flame; its
# nearest is the blue orb, mapobject 113 (mo_ff1_b003_c07), for every boss (the FF1
# drawing; FF4's blue flame only as an option for players who own FF4 or FF5)
BLUE_ORB = 113
ORB_ASSETS = [BLUE_ORB] * 4  # by dungeon (FF4's flame with the build's --ff4)
ORB_TEMPLATE = ("map_30031", "Map_30031_5", "ev_e_0021", 107)
# Dawn of Souls' music for the Soul of Chaos boss formations (ROM 0x08078A60, a 17-entry jump
# table): Boss Battle A or B, FF1's own tracks; FF1 PR plays them as bgm 82 (Lich's and Kraken's
# parties) and 16 (Marilith's and Tiamat's)
BOSS_BATTLE_A, BOSS_BATTLE_B = 82, 16
# encounter class 5 (formations 0x7C, 0x7D, 0x7F: the Vampire and Astos on Whisperwind 0xB0) plays
# Mini Boss, FF1 PR's bgm 15 (the same ROM table)
MINI_BOSS = 15
BOSS_TRACKS = (
    *[(f, MINI_BOSS) for f in (0x7C, 0x7D, 0x7F)],
    *[(f, BOSS_BATTLE_A) for f in range(0x100, 0x104)],  # Echidna .. 2-Headed Dragon
    *[(f, BOSS_BATTLE_B) for f in range(0x104, 0x109)],  # Scarmiglione x2 .. Rubicante
    *[(f, BOSS_BATTLE_A) for f in range(0x109, 0x10D)],  # Gilgamesh .. Atomos
    *[(f, BOSS_BATTLE_B) for f in range(0x10D, 0x111)],  # Typhon .. Death Gaze
)


def boss_bgm(formation: int) -> int | None:
    """The PR track for a Soul of Chaos boss formation; None for any other (its layout's)."""
    return dict(BOSS_TRACKS).get(formation)


OBJ_ORB = 10


@dataclass(frozen=True)
class Boss:
    """One boss as its GBA event has it."""

    number: int  # over all dungeons, from 0: its flag is BOSS_FLAG_BASE + number
    gba_map: int
    cell: tuple[int, int]  # the boss sprite's cell
    event: int
    lines: tuple[str, ...]  # GBA dialogue before the first battle
    formations: tuple[int, ...]  # one per battle, in order
    seal: tuple[int, int] | None  # the door cell sealed after it is beaten
    in_room: bool
    between: tuple[tuple[str, ...], ...] = ()  # dialogue before each later battle
    # after the last battle: the Soul of Chaos flags its event sets (0x7F's 1 turns 0x80's people to
    # their thanks; each floor's own events read them) and the lines it shows (0x7F: one
    # about flowers)
    won_flags: tuple[int, ...] = ()
    after: tuple[str, ...] = ()
    # what the event does after each battle, in its own order: (HIDE, None), (FLAG, the Soul of
    # Chaos flag), (SEAL, the door's cell), (SWITCH, None), (FADE, the fade command),
    # (LINE, its number among that part's lines)
    parts: tuple[tuple[tuple[str, Any], ...], ...] = ()

    @property
    def flag(self) -> int:
        return BOSS_FLAG_BASE + self.number

    def line_key(self, n: int) -> str:
        return f"MSG_SOC_BOSS_{self.number:02d}_{n}"

    def between_key(self, battle: int, n: int) -> str:
        return f"MSG_SOC_BOSS_{self.number:02d}_B{battle}_{n}"

    def after_key(self, n: int) -> str:
        return f"MSG_SOC_BOSS_{self.number:02d}_W{n}"

    # a cell beside it the party can stand on to touch it (the checking tools' walks fight it
    # from there, and the floor keeps an arrival point on it for them)
    stand: tuple[int, int] = (0, 0)


SIDES = (
    (0, 1),
    (-1, 0),
    (1, 0),
    (0, -1),
)  # below first: how the GBA's boss rooms are entered
BLOCKED_ALL = 15


def stand_beside(gba: dict[str, Any], cell: tuple[int, int]) -> tuple[int, int]:
    """The first cell beside ``cell`` the party can stand on (below, left, right, above),
    preferring one it reaches from the floor's start points without passing the boss (Typhon,
    on Whisperwind 0xAA, stands in his room's only doorway)."""
    w, h = gba["width"], gba["height"]
    starts = [
        (s["x"], s["y"]) for s in (gba.get("floor") or {}).get("start_points", [])
    ]
    near = soc_floor.reachable(gba, starts, frozenset({cell})) if starts else set()
    free = []
    for dx, dy in SIDES:
        x, y = cell[0] + dx, cell[1] + dy
        if 0 <= x < w and 0 <= y < h and gba["collision"][y * w + x] != BLOCKED_ALL:
            free.append((x, y))
    for side in free:
        if side in near:
            return side
    return free[0] if free else (cell[0], cell[1] + 1)


def after_parts(
    event: int, commands: list[dict[str, Any]], own_npc: int | None
) -> tuple[tuple[tuple[str, Any], ...], ...]:
    """What a boss event does after each of its battles, in order (``Boss.parts``). A command
    this builder has no meaning for is refused, not skipped: the 15 boss events (0x232C-0x233B)
    use only these."""
    parts: list[list[tuple[str, Any]]] = []
    for c in commands:
        op = c["op"]
        if op == "battle":
            parts.append([])
        elif not parts or op in QUIET_AFTER:
            continue
        elif op == "npc_update" and c.get("action") in (NPC_HIDE, NPC_PASSABLE):
            if own_npc is not None and c.get("npc") != own_npc:
                raise ValueError(
                    f"boss event {event:x}: hides NPC {c.get('npc')}, not its own {own_npc}"
                )
            if c["action"] == NPC_HIDE:
                parts[-1].append((HIDE, None))
        elif op == "set_flag" and c.get("bank") == SOC_BANK:
            parts[-1].append((FLAG, c["flag"]))
        elif op == SEAL_TILE_OP and c["bytes"][:3] == SEAL_PREFIX:
            parts[-1].append((SEAL, (c["bytes"][3], c["bytes"][4])))
        elif op == SWITCH_EXIT_OP:
            parts[-1].append((SWITCH, None))
        elif op == "fade":
            parts[-1].append((FADE, {"mode": c["mode"], "timer": c["timer"]}))
        elif op == "load_text":
            said = sum(1 for kind, _ in parts[-1] if kind == LINE)
            parts[-1].append((LINE, said))
        else:
            raise ValueError(f"boss event {event:x}: {op} after a battle is not built")
    return tuple(tuple(part) for part in parts)


def read_boss(
    gba_dir: Path,
    number: int,
    gba_map: int,
    npc: dict[str, Any],
    battles: dict[int, int],
    gba: dict[str, Any] | None = None,
    own_npc: int | None = None,
) -> Boss | None:
    """``own_npc``: the boss's number among its map's NPCs, as its event names it."""
    path = gba_dir / "events" / f"{npc['event']:x}.json"
    commands = json.loads(path.read_text(encoding="utf-8"))["commands"]
    lines, formations, seal = [], [], None
    between: list[list[str]] = []
    for c in commands:
        if c["op"] == "load_text" and not formations:
            lines.append(c["string"])
        elif c["op"] == "load_text":
            between[-1].append(c["string"])
        elif c["op"] == "battle":
            formations.append(battles[c["battle"]])
            between.append([])
        elif c["op"] == SEAL_TILE_OP and c["bytes"][:3] == SEAL_PREFIX:
            seal = (c["bytes"][3], c["bytes"][4])
    if not formations:
        return None
    last = max(i for i, c in enumerate(commands) if c["op"] == "battle")
    won = [
        c["flag"]
        for c in commands[last + 1 :]
        if c["op"] == "set_flag" and c.get("bank") == SOC_BANK
    ]
    return Boss(
        number,
        gba_map,
        (npc["x"], npc["y"]),
        npc["event"],
        tuple(lines),
        tuple(formations),
        seal,
        bool(npc.get("in_room")),
        tuple(tuple(b) for b in between[:-1]),
        won_flags=tuple(won),
        after=tuple(between[-1]),
        parts=after_parts(npc["event"], commands, own_npc),
        stand=stand_beside(gba, (npc["x"], npc["y"]))
        if gba
        else (npc["x"], npc["y"] + 1),
    )


def bosses(gba_dir: Path, gba_maps: list[tuple[int, dict[str, Any]]]) -> list[Boss]:
    """Every boss on the given maps (in map order), numbered from 0."""
    enc = json.loads((gba_dir / "encounters.json").read_text(encoding="utf-8"))
    battles = {b["battle"]: b["formation"] for b in enc["event_battles"]}
    out: list[Boss] = []
    for gba_id, gba in sorted(gba_maps, key=lambda kv: kv[0]):
        events = {b["event"] for b in gba.get("boss_battles", [])}
        for own, npc in enumerate(gba["npcs"]):
            if npc["event"] in events:
                b = read_boss(gba_dir, len(out), gba_id, npc, battles, gba, own)
                if b is not None:
                    out.append(b)
    return out


def _segments(
    blocks: list[list[dict[str, Any]]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Mnemonics and segments of a script made of labelled blocks."""
    mnemonics, segments = [], []
    for block in blocks:
        segments.append(
            {
                "Label": block[0]["label"],
                "EntryPoint": len(mnemonics),
                "Count": len(block),
            }
        )
        mnemonics.extend(block)
    return mnemonics, segments


def scripted(blocks: list[list[dict[str, Any]]]) -> dict[str, Any]:
    mnemonics, segments = _segments(blocks)
    soc_events.light_once(mnemonics)
    return {
        "SystemFlag": {
            "SkipInitialize": 0,
            "KeepPlayerPuppet": 0,
            "KeepBadStatusVisual": 0,
        },
        "Segments": segments,
        "ScriptLocal": soc_events.puppet_local(mnemonics),
        "ScriptLocalValue": [],
        "Animations": [],
        "Mnemonics": mnemonics,
    }


def m(
    name: str,
    ints: tuple[int, ...] = (),
    strings: tuple[str, ...] = (),
    label: str = "",
) -> dict[str, Any]:
    return soc_events.mnemonic(name, ints, strings, label)


def touch_script(b: Boss, parties: list[int], after: list[str]) -> dict[str, Any]:
    """Touching the orb: nothing once beaten; else the lines and the first battle."""
    body = [
        m("Nop", label="Main"),
        m(
            "Branch",
            (b.flag, 1, 0),
            (soc_events.SCENARIO_FLAG, soc_events.EQUALS, soc_events.IMMEDIATE),
        ),
    ]
    body += [m("Msg", strings=(b.line_key(n),)) for n in range(len(b.lines))]
    body += [m("Encount", (parties[0],), (after[0],)), m("Exit")]
    done = len(body)
    body += [m("Nop", label="done"), m("Exit")]
    body[1] = m(
        "Branch",
        (b.flag, 1, done),
        (soc_events.SCENARIO_FLAG, soc_events.EQUALS, soc_events.IMMEDIATE),
    )
    return scripted([body[:done], body[done:]])


def after_script(
    b: Boss,
    n: int,
    parties: list[int],
    after: list[str],
    seal_set: str | None = None,
) -> dict[str, Any]:
    """After battle n: what the event does then, in its own order and in place (Dawn of Souls
    loads no map after a boss, so the party stays where it spoke from), then the next battle
    if there is one (0x2330 hides Scarmiglione's first form, fades in from white and says his
    line before the second). ``seal_set``: the entity set holding the seal on the boss's door."""
    last = n + 1 == len(parties)
    body = [m("Nop", label="Main")]
    hides: list[int] = []  # the Calls of the hiding block, placed after the body
    lit = False  # FF1 PR's field stays black after a battle until a FadeIn

    def light() -> None:
        nonlocal lit
        if not lit:
            # FF1 PR's own after-battle scripts start with this one (sc_enc_30031_1_2)
            body.append(m("FadeIn", (0, 0, 0, soc_trial.FADE_IN_FULL)))
            lit = True

    flagged = False
    if any(kind == HIDE for part in b.parts[:n] for kind, _ in part):
        # hidden after an earlier battle (Scarmiglione's first form): hidden still, as Lich's
        # own orb is hidden before his battle and again by his after-battle script
        hides.append(len(body))
        body.append(m("Call", (0,)))
    for kind, value in b.parts[n] if n < len(b.parts) else ():
        if kind == HIDE:
            if hides:
                continue  # hidden already
            hides.append(len(body))
            body.append(m("Call", (0,)))
        elif kind == FLAG:
            if last and not flagged:
                # the mod's own flag for this boss, with the event's (the floor's script and
                # the orb's own read it)
                body.append(m("SetFlag", (b.flag,), (soc_events.SCENARIO_FLAG,)))
                flagged = True
            body.append(
                m(
                    "SetFlag",
                    (soc_npcs.SOC_FLAG_BASE + value,),
                    (soc_events.SCENARIO_FLAG,),
                )
            )
        elif kind == SEAL and seal_set is not None:
            body.append(m("SetEntities", strings=(seal_set,)))
        elif kind == FADE:
            light()
            body += soc_event_kinds.fade(value)
        elif kind == LINE:
            light()
            key = b.after_key(value) if last else b.between_key(n, value)
            body.append(m("Msg", strings=(key,)))
    if last:
        light()
        if not flagged:
            body.append(m("SetFlag", (b.flag,), (soc_events.SCENARIO_FLAG,)))
    else:
        # the boss's own flag stays clear until the last battle is won: a party wiped out by
        # a later form finds the boss back
        body.append(m("Encount", (parties[n + 1],), (after[n + 1],)))
    body.append(m("Exit"))
    if not hides:
        return scripted([body])
    for at in hides:
        body[at] = m("Call", (len(body),))
    block = soc_trial.puppet_block(len(body), [orb_ref(b.number)], "Hide", BEATEN_LABEL)
    return scripted([body, block])


def orb_template(export: Path) -> dict[str, Any]:
    import soc_tilesets

    group, name, ev, asset = ORB_TEMPLATE
    data = json.loads(
        (soc_tilesets.res(export, group) / name / f"{ev}.json").read_text(
            encoding="utf-8"
        )
    )
    for lay in data["layers"]:
        for o in lay.get("objects", []):
            props = {p["name"]: p["value"] for p in o.get("properties", [])}
            if props.get("object_type") == OBJ_ORB and props.get("asset_id") == asset:
                return o
    raise ValueError("no fiend orb to copy")


def orb(
    template: dict[str, Any], b: Boss, dungeon: int, script_id: int, entity_id: int
) -> dict[str, Any]:
    o = copy.deepcopy(template)
    o["id"] = entity_id
    o["name"] = f"SocBoss{b.number}"
    o["x"], o["y"] = b.cell[0] * soc_floor.TILE_PX, (b.cell[1] + 1) * soc_floor.TILE_PX
    values = {
        "entity_id": entity_id,
        "asset_id": ORB_ASSETS[dungeon],
        "script_id": script_id,
    }
    for p in o["properties"]:
        if p["name"] in values:
            p["value"] = values[p["name"]]
    return o


@dataclass
class FloorBosses:
    """What a boss floor gets: entity sets, scripts, script rows, text, arrival points to add."""

    sets: dict[str, dict[str, Any]] = field(default_factory=dict)
    gates: list[tuple[int, int, str]] = field(
        default_factory=list
    )  # (flag, shown when, set)
    scripts: dict[str, dict[str, Any]] = field(default_factory=dict)
    script_ids: dict[int, int] = field(default_factory=dict)  # boss -> touch script id
