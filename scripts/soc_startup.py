"""Run a map's start-up as Dawn of Souls has it (its commands) and as a built map has it (its script): what is left
standing on the map, and the flags as they are then. ``soc_startup_cmp`` holds the one to the other."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import soc_flags
from soc_languages_walk import Thing, objects_of
from soc_tally import read

Var = tuple[Any, ...]
Facts = dict[Var, int]
Stand = tuple[Any, ...]  # what is on the map: ("person", cell), ("event", n, cell), ...
Command = dict[str, Any]

STORY = "ScenarioFlag1"
SET_FILE, FIRST_FILE = "ev_", "entity_default"
PERSON, SHOP, BOSS, CHEST, BLOCK = 6, 17, 10, 7, 5
STEPPED_ON = (2, 9)
UNSEEN = 20010  # the picture of a person who is none: something on the spot to look at
LINE = re.compile(r"^MSG_SOC_EV_([0-9A-F]{4})")
OWN_SCRIPT = "sc_soc_ev_"
SOLID = (
    "block",
    "object",
)  # one that is only a trigger is walked through (seen in Dawn of Souls on 0xC8)
BARRED = 0x23CB  # the event the ROM puts on a door it bars
MOVED = "unknown_2f"  # an event put on a cell: its number, 255, the cell
STAGES = frozenset({"unknown_83", "unknown_8b", "unknown_a2"})
# the engine's own start-ups that take the people away who are gone for this visit: undead laid to rest, dragons
# beaten, and the like (each one's bit is set by the event that sends them away)
# -> how many of the map's people, from the first on
SENDS_AWAY = {"unknown_93": 32, "unknown_8a": 27, "unknown_9c": 32, "unknown_95": 20}
ALL_GONE, STAIRS = (
    "unknown_99",
    "unknown_9a",
)  # the lost souls' floor: its stairs once all are laid to rest
DRAWN = [1, 1]
ROLLS = {soc_flags.STAGE_ROLL_FLAGS[0]: 1, soc_flags.STAGE_ROLL_FLAGS[1]: 2}
DANCES = "unknown_ad"  # sets the dance's flag and the way it goes (one start point: 5; the mod keeps way 0)
DANCE_SETS = {("soc", 0): 1, ("soc", 5): 1}
SHIPS = frozenset({164, 172})  # the small worlds' ship and airship: the plugin's
HIDDEN = 2
MOST_STEPS = 2_000


# the ROM's side


def rom_names(code: list[Command], people: int) -> set[Var]:
    out: set[Var] = set()
    for c in code:
        if c["op"] == "check_flag":
            out.add(("soc" if c["bank"] == "soul_of_chaos" else c["bank"], c["flag"]))
        elif c["op"] in STAGES:
            out |= {("stage", 1), ("stage", 2)}
        elif c["op"] in SENDS_AWAY:
            out |= {("gone", n) for n in range(min(people, SENDS_AWAY[c["op"]]))}
    return out


def _at(c: Any) -> tuple[int, int]:
    return c["x"], c["y"]


def rom_stands(
    m: dict[str, Any], code: list[Command], facts: Facts
) -> tuple[set[Stand], Facts] | None:
    """What the ROM's start-up leaves on a map, and the flags it sets. None: no visit comes to this, since the
    start-up marks the first one itself and others of the floor's flags are set before."""
    people: dict[int, Any] = {n: _at(p) for n, p in enumerate(m["npcs"])}
    events = {n: p["event"] for n, p in enumerate(m["npcs"])}
    cells = {(t["event"], _at(t)) for t in m["triggers"] if t["kind"] == "event"}
    blocks = {_at(t) for t in m["triggers"] if (t["kind"], t["type"]) == SOLID}
    # a cell with the event of a barred door of its own
    barred: set[Any] = {cell for n, cell in cells if n == BARRED}
    cells = {e for e in cells if e[0] != BARRED}
    writes: Facts = {}
    at = {c["at"]: n for n, c in enumerate(code)}
    here = 0
    for _ in range(MOST_STEPS):
        if here >= len(code) or code[here]["op"] == "end":
            break
        c = code[here]
        op, here = c["op"], here + 1
        if op == "check_flag":
            bank = "soc" if c["bank"] == "soul_of_chaos" else c["bank"]
            if facts[bank, c["flag"]] == (c["condition"] == "jump_if_set"):
                here = at[c["to"]]
        elif op == "jump":
            here = at[c["to"]]
        elif op in STAGES:
            here = at[c["targets"][facts["stage", 1] + facts["stage", 2]]]
        elif op in SENDS_AWAY:
            for n in [n for n in people if facts.get(("gone", n))]:
                del people[n]
        elif op == ALL_GONE:
            if not all(v for k, v in facts.items() if k[0] == "gone"):
                here = at[c["targets"][0]]
        elif op == STAIRS and c["bytes"][:2] == DRAWN:
            writes["stairs",] = 1
        elif op == DANCES:
            writes |= DANCE_SETS
        elif op == "set_flag":
            if any(facts.values()):
                return None
        elif op == "remove_npc" or (op == "npc_update" and c["action"] == HIDDEN):
            people.pop(c["npc"], None)
        elif op == "place_npc" or op == "add_npc" and c["sprite"] not in SHIPS:
            people[c["npc"]] = _at(c)
        elif op in ("remove_trigger", "remove_all"):
            cells = {e for e in cells if e[0] != c["event"]}
            people = {n: p for n, p in people.items() if events.get(n) != c["event"]}
            if not c["event"]:
                blocks = set()
        elif op == MOVED and c["bytes"][0] + (c["bytes"][1] << 8) == BARRED:
            barred.add((c["bytes"][3], c["bytes"][4]))
    # a person between two blocks bars the way as they do
    barred |= blocks | {
        p for p in people.values() if {(p[0] - 1, p[1]), (p[0] + 1, p[1])} <= blocks
    }
    return (
        {("person", p) for p in people.values()}
        | {("event", *e) for e in cells}
        | {("barred", b) for b in barred}
    ), writes


# the built side


class BuiltMap:
    """A built map: its objects by the file they are in, and its script."""

    def __init__(
        self, folder: Path, names: dict[int, str], waits: dict[int, int]
    ) -> None:
        self.waits = waits  # chests the plugin shows at one stage of the task only
        self.name = folder.name
        self.sets = {
            p.stem: list(objects_of(p, read(p), None)) for p in folder.glob("e*.json")
        }
        self.code: list[Command] = read(folder / f"sc_{folder.name.lower()}.json")[
            "Mnemonics"
        ]
        self.names = names
        layers = read(folder / "collision.json")["layers"]
        self.wide = layers[0]["width"]
        self.walls = [all(cell) for cell in zip(*(la["data"] for la in layers))]

    def walled(self, cell: tuple[int, int]) -> bool:
        return self.walls[cell[1] * self.wide + cell[0]]

    def flags(self) -> set[int]:
        return {
            c["operands"]["iValues"][0]
            for c in self.code
            if c["mnemonic"] == "Branch" and c["operands"]["sValues"][0] == STORY
        }

    def _event(self, t: Thing) -> int | None:
        """The ROM's event an object runs, or says the line of."""
        script = self.names.get(t.values.get("script_id") or 0, "")
        if script.startswith(OWN_SCRIPT):
            return int(script.split("_")[3], 16)
        line = LINE.match(t.values.get("message_key") or "")
        return int(line[1], 16) if line else None

    def _stand(self, t: Thing) -> Iterator[Stand]:
        kind, event = t.values.get("object_type"), self._event(t)
        if min(t.cell) < 0:  # kept off the map for the scenes
            return
        if kind in (PERSON, SHOP) and t.values.get("asset_id") != UNSEEN:
            yield "person", t.cell
        elif kind in (
            BOSS,
            CHEST,
        ):  # one without a script is a light, or a chest with something in it
            if t.values.get("script_id"):
                yield "person", t.cell
        elif kind in (BLOCK, PERSON, *STEPPED_ON) and event is not None:
            yield "event", event, t.cell
        elif kind == BLOCK and t.values.get("collision"):  # else only a picture
            yield "barred", t.cell

    def run(self, told: dict[int, int]) -> tuple[set[Stand], dict[int, int]]:
        """What the script leaves on the map, and the flags as they are then."""
        flags, away, put = dict(told), set(), [FIRST_FILE]
        at, back, puppets = 0, [], []
        for _ in range(MOST_STEPS):
            c = self.code[at]
            given = c.get("operands") or {}
            i, s = given.get("iValues") or [0], given.get("sValues") or [""]
            op, at = c["mnemonic"], at + 1
            if op == "Exit":
                break
            if op == "Return" and back:
                at = back.pop()
            elif op == "Jump":
                at = i[0] + 1
            elif op == "Call":
                back.append(at)
                at = i[0] + 1
            elif op == "Branch":
                if flags.get(i[0], 0) == i[1]:
                    at = i[2] + 1
            elif op == "SetFlag" and s[0] == STORY:
                flags[i[0]] = 1
            elif op == "Calc" and s[0] == STORY:
                flags[i[0]] = i[1]
            elif op == "SetPuppet":
                puppets.append((i[1], i[2]))
            elif op == "ExecPuppet":
                away |= {
                    who
                    for who, does in puppets
                    if self.code[does + 1]["mnemonic"] == "Hide"
                }
                puppets = []
            elif op == "SetEntities":
                put.append(s[0])
        else:
            raise ValueError(f"{self.name}'s script never ends")
        there = [t for name in put for t in self.sets.get(name, [])]
        stage = sum(flags.get(n, 0) for n in soc_flags.STAGE_FLAGS)
        stands = {
            one
            for t in there
            if self.waits.get(t.values.get("flag_id") or 0, stage) == stage
            and t.values.get("entity_id") not in away
            for one in self._stand(t)
        }
        return stands, flags
