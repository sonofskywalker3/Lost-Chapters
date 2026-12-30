"""Runs an event of the ROM, as the extract has it, for what it does (``soc_deeds``).

Each command has a method here, or is in one of the sets of those that do the same, or in
``SCENERY``: what is seen and heard of it, compared by others (``soc_event_cmp``) or by eye. A command in none of
them is a fault: nothing is passed over unsaid.
"""

from __future__ import annotations

from typing import Any

import soc_languages_keys as keys
from soc_deeds import FREE, STOOD, WRONG, World
from soc_deeds_place import Place, flag, var
from soc_languages_events import OWN_LINE

Command = dict[str, Any]

SCENERY = frozenset(
    {
        "close_dialog",
        "show_dialog",
        "delay",
        "fade",
        "music",
        "face_party",
        "load_pc_sprite",
        "show_leader",
        "move_party",
        "wait_for_party",
        "shift_npc",
        "set_npc_frame",
        "change_npc_sprite",
        # people and trigger cells of this stay on the map, put up or taken away: the look of the scene, and
        # what the maps' start-ups do from the flags the event sets
        "npc_update",
        "remove_trigger",
        # a barred door, a pad's other way: the maps' start-ups do them too, from the flag set beside them
        "unknown_2f",
        "unknown_77",
        # poses, puppets, flashes, the picture of the airship, the camera
        *(f"unknown_{n:02x}" for n in (0x01, 0x04, 0x08, 0x1C, 0x20, 0x21, 0x23)),
        *(f"unknown_{n:02x}" for n in (0x34, 0x3F, 0x60, 0x64, 0x67, 0x68)),
        *(f"unknown_{n:02x}" for n in (0x7B, 0x7C, 0x88, 0x89)),
    }
)
STAGES = frozenset({"unknown_83", "unknown_8b", "unknown_a2"})
SET_STAGE = frozenset({"unknown_84", "unknown_8e"})
DRAW_STAIRS = frozenset({"unknown_75", "unknown_87", "unknown_a8"})
GONE = frozenset({"unknown_96", "unknown_9d"})  # who is spoken to
STAGE_COUNT = 2
OWN_WORDS = 1  # yes_no's mode bit 0: Right and Left for Yes and No
ON_NO = 0x80  # ... and the cursor starts on No
PRICE_INN, PRICE_CHAPEL, PRICE_SHORT, PRICE_TAKE = 1, 2, 3, 4
CODE = 0x8000000
REST, REVIVE, GAUGE = 2, 3, 4  # party_status's actions
GAUGES = {
    0: ("heals", "HP"),
    1: ("heals", "MP"),
    2: ("drains", "HP to 1"),
    3: ("drains", "MP to 0"),
}
CONDITION = 4  # FF1 PR's group of conditions that its own inns heal
A_NIGHT = (("heals", "HP"), ("heals", "MP"), ("heals", "condition", CONDITION))
PRICE_FIELD = "%1"
BEAVER_OUT, BEAVER_RIGHT = 2, 1
SLOTS = range(20)  # the lost souls' floor: NPCs 0-19 are the graves
FACINGS = (("to_if_up", 0), ("to_if_right", 1), ("to_if_left", 3))  # down falls through
HIDES = (13, 19, 17)  # Toy Town: the child that hides, by the visit's pattern
STEPS = {"up": (0, -1), "right": (1, 0), "down": (0, 1), "left": (-1, 0)}
AWAY = (float("inf"), 0.0)
OF_THE_MAP = 0  # remove_npc's mode; 1 is the party's own figures


class RomEvent:
    """One run of an event."""

    def __init__(self, place: Place, record: dict[str, Any], world: World) -> None:
        self.place, self.world = place, world
        self.code: list[Command] = record["commands"]
        self.at = {c["at"]: n for n, c in enumerate(self.code)}
        self.next = self.at[record["offset"]]
        self.back: list[int] = []
        self.left = 0  # of a repeat
        self.beaten = False
        self.guests: set[int] = set()  # put up by the event for its scene
        self.moved: dict[int, tuple[float, float]] = {}  # the map's people: how far
        self.line: Any = (
            None  # in the box, not said yet: a later command may put another in
        )

    def run(self) -> None:
        while self.next < len(self.code):
            self.world.step()
            c = self.code[self.next]
            self.next += 1
            if not self._says(c):
                self._say_it()
                self._do(c["op"], c)
        self.world.do(WRONG, "runs past the end")

    def _go(self, to: int | None) -> None:
        if to is None or to not in self.at:
            self.world.do(WRONG, f"leads to {to}, where no command is")
            self.world.end()
        else:
            self.next = self.at[to]

    def _say_it(self) -> None:
        if self.line is not None:
            self.world.do("says", self.line)
            self.line = None

    def _says(self, c: Command) -> bool:
        """The commands that put a line in the box."""
        op = c["op"]
        if op == "load_text":
            self._say_it()
            self.line = c["text"]
            if PRICE_FIELD in c.get("string", ""):
                self.line = (c["text"], self.world.price)
            return True
        task = keys.TASK_SAID.get((op, (c.get("bytes") or [OWN_LINE])[0]))
        if task:
            self.line = task
            return True
        if op not in self.place.original.own_lines:
            return False
        own = self.place.original._own_line(c, self.place.npc)
        if not own:
            self.line = f"no line: {op} as person {self.place.npc}"
        else:
            self.line = own[self.world.read(("pattern",)) if len(own) > 1 else 0]
        return True

    def _do(self, op: str, c: Command) -> None:
        if op in SCENERY:
            return
        method = getattr(self, f"_{op}", None)
        if op in STAGES:
            stage = next(
                (n for n in (2, 1) if self.world.read(("stage", n))),
                0,
            )
            self._go(c["targets"][stage])
        elif op in SET_STAGE:
            for n in range(1, STAGE_COUNT + 1):
                self.world.write(("stage", n), int(n <= c["bytes"][0]))
        elif op in DRAW_STAIRS:
            self.world.write(("stairs",), 1)
        elif op in GONE:
            self.world.write(("gone", self.place.npc), 1)
        elif method is None:
            self.world.do(WRONG, f"command {op}, which this check has no rule for")
        else:
            method(c)

    # where it leads

    def _end(self, _: Command) -> None:
        if self.back:
            self.next = self.back.pop()
        else:
            # away from their place: the start-up puts them there again, from the flag the event sets
            self.world.do(
                FREE, *(("gone", n) for n, at in self.moved.items() if any(at))
            )
            if self.place.boss is not None and self.beaten:
                self.world.write(("boss", self.place.boss), 1)
            self.world.end()

    def _call(self, c: Command) -> None:
        self.back.append(self.next)
        self._go(c["to"])

    def _jump(self, c: Command) -> None:
        self._go(c["to"])

    def _set_repeat(self, c: Command) -> None:
        self.left = c["count"]

    def _repeat(self, c: Command) -> None:
        self.left -= 1
        if self.left > 0:
            self._go(c["to"])

    def _check_flag(self, c: Command) -> None:
        is_set = flag(self.place, self.world, c["bank"], c["flag"])
        if is_set == (c["condition"] == "jump_if_set"):
            self._go(c["to"])

    def _check_item(self, c: Command) -> None:
        if not self.world.read(("holds", self._item(c))):
            self._go(c["to_if_missing"])

    def _yes_no(self, c: Command) -> None:
        words = "Right or Left" if c["mode"] & OWN_WORDS else "Yes or No"
        cursor = "from No" if c["mode"] & ON_NO else "from Yes"
        self.world.do("asks", words, cursor)
        if not self.world.answer():
            self._go(c["to_if_no"])

    def _jump_by_facing(self, c: Command) -> None:
        facing = self.world.read(("facing",))
        for to, way in FACINGS:
            if facing == way:
                self._go(c[to])

    def _unknown_65(self, c: Command) -> None:
        fallen = self.world.read(("fallen",))
        if fallen:
            self._go(c["targets"][fallen - 1])

    def _unknown_66(self, _: Command) -> None:
        self.world.do("asks whom")  # turned down: the engine's own list closes

    def _unknown_82(self, c: Command) -> None:
        if not self.world.read(("gone", self.place.npc)):
            self._go(c["targets"][0])

    def _unknown_86(self, c: Command) -> None:
        if not self.world.read(("match",)):
            self._go(c["targets"][0])

    def _unknown_8f(self, c: Command) -> None:
        if not self.world.read(("quota",)):
            self._go(c["targets"][0])

    def _unknown_99(self, c: Command) -> None:
        if not all(self.world.read(("gone", n)) for n in SLOTS):
            self._go(c["targets"][0])

    def _unknown_a6(self, c: Command) -> None:
        if HIDES[self.world.read(("pattern",))] != self.place.npc:
            self._go(c["targets"][0])

    def _unknown_a7(self, c: Command) -> None:
        self._go(c["targets"][self.world.read(("pattern",))])

    # what it does

    def _own(self, npc: int) -> bool:
        return npc < self.place.people and npc not in self.guests

    def _add_npc(self, c: Command) -> None:
        self.guests.add(c["npc"])

    def _move_npc(self, c: Command) -> None:
        if self._own(c["npc"]):
            x, y = self.moved.get(c["npc"], (0, 0))
            dx, dy = STEPS[c["direction"]]
            self.moved[c["npc"]] = (x + dx * c["tiles"], y + dy * c["tiles"])

    def _remove_npc(self, c: Command) -> None:
        if c["mode"] == OF_THE_MAP and self._own(c["npc"]):
            self.moved[c["npc"]] = AWAY

    def _item(self, c: Command) -> int:
        if c["list"] != "trade":
            return c["index"]
        trade = self.place.original.items["trade_records"][self.place.trade]
        return (trade["event_item_a"], trade["event_item_b"])[c["index"]]

    def _hand(self, c: Command, deed: str, holds: int) -> None:
        item = self._item(c)
        record = self.place.original.items["event_items"][item]
        self.world.do(deed, self.place.gives(record))
        self.world.write(("holds", item), holds)

    def _give_item(self, c: Command) -> None:
        self._hand(c, "gives", 1)

    def _take_item(self, c: Command) -> None:
        self._hand(c, "takes", 0)

    def _set_flag(self, c: Command) -> None:
        self.world.write(var(c["bank"], c["flag"]), int(c["mode"] == 0))

    def _price(self, c: Command) -> None:
        mode = c["mode"]
        if mode in (PRICE_INN, PRICE_CHAPEL):
            self.world.price = self.place.price(mode)
        elif mode == PRICE_SHORT:
            if not self.world.can_pay():
                self._go(c["value"] - CODE)
        elif mode == PRICE_TAKE:
            self.world.do("takes", self.world.price, "gil")
        else:
            self.world.do(WRONG, f"price mode {mode}")

    def _party_status(self, c: Command) -> None:
        if c["action"] == REST:
            for healed in A_NIGHT:
                self.world.write(healed, 1)
        elif c["action"] == REVIVE:
            self.world.write(("raises",), 1)
        elif c["action"] == GAUGE and c["value"] in GAUGES:
            self.world.write(GAUGES[c["value"]], 1)
        else:
            self.world.do(WRONG, f"party status {c['action']} {c['value']}")

    def _fight(self, formation: int | None, lost: int | None) -> None:
        self.world.do(*self.place.battle(formation))
        if self.world.won():
            self.beaten = True
        elif lost is None:
            self.world.end()
        else:
            self._go(lost)

    def _battle(self, c: Command) -> None:
        self._fight(self.place.formations.get(c["battle"]), None)

    def _battle_formation(self, c: Command) -> None:
        self._fight(c["formation"], c.get("to"))

    def _unknown_8c(self, c: Command) -> None:
        kinds = self.place.dragons
        kind = (self.place.npc or 0) // 3
        self._fight(kinds[kind] if kind < len(kinds) else None, c["targets"][0])
        if self.beaten:
            self.world.write(("gone", self.place.npc), 1)

    def _unknown_94(self, _: Command) -> None:
        self.world.do("battle", "of the floor")
        self.world.write(("gone", self.place.npc), 1)

    def _unknown_9a(self, c: Command) -> None:
        if c["bytes"][:2] == [1, 1]:
            self.world.write(("stairs",), 1)

    def _unknown_81(self, c: Command) -> None:
        room, npc = c["bytes"][0], self.place.npc
        self.world.write(("gone", npc), int(room != BEAVER_OUT))
        self.world.write(("right", npc), int(room == BEAVER_RIGHT))

    def _load_map(self, c: Command) -> None:
        if c["map"] == self.place.map and self.place.beavers:  # the floor begins anew
            for npc in self.place.beavers:
                self.world.write(("gone", npc), 0)
                self.world.write(("right", npc), 0)
            for var in (("match",), ("rolled",), ("stage", 1), ("stage", 2)):
                self.world.write(var, 0)
        if c["map"] in self.place.floors:
            self.world.do("map", c["map"], c["x"], c["y"])
        else:
            self.world.do("map", c["map"])

    def _unknown_4c(self, _: Command) -> None:
        self.world.do(*self.place.way(self.world))

    def _unknown_49(self, _: Command) -> None:
        if self.place.cell:
            self.world.do("map", self.place.map, *self.place.cell)
        else:  # spoken to: one of the cells beside who is
            self.world.do("map", self.place.map, STOOD, *sorted(self.place.beside))
