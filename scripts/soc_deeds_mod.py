"""Runs a built script for what it does, in the words of ``soc_deeds``, as the game's own engine runs it.

A jump goes to the command after the one it names. As in ``soc_deeds_rom``, a command, a flag or a call of the
game's that is in none of the lists here is a fault.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from typing import Any

import soc_flags
from soc_deeds import SCENE, WRONG, Deed, Over, Var, World

Command = dict[str, Any]
Script = list[Command]

SCENERY = frozenset(
    {
        *("Nop", "FadeIn", "FadeOut", "ColorFade", "Flash", "MsgClose"),
        *("PlayAnim", "CueAnim", "LookAt", "Move", "MoveTo", "SetPos", "Hide", "Show"),
        *("PlaySE", "PlayBGM", "PauseBGM", "StopBGM", "SyncBGM"),
        "RemoveTelepoCache",  # with a warp, as the game's own warps have it
        "TreasureBox",
    }
)
BOSS_SCRIPT = "sc_soc_boss_"
STORY, LOCAL = "ScenarioFlag1", "ScriptLocalVariable"
CHESTS = "TreasureFlag1"
COUNTED, ANSWER = "MapLocalVariable", "MessageSelection"
NO = 1  # the answer; 0 is Yes
# Dawn of Souls' story flags -> FF1 PR's of the same events: 0 has none, so it has one of the mod's
# (soc_numbers_cmp.story_faults holds these to the game's own scripts)
STORY_FLAGS = {17: 21, 19: 23, 29: 34, 34: 35, 30: 32, 0: soc_flags.GBA_MAIN_0}
BANK_SIZE = 13  # Dawn of Souls' flags of a floor
BEAVERS = 32
CUES = (soc_flags.DRIFT_CUE_FLAG, soc_flags.BEAVER_WALK)
DRAINS = {
    soc_flags.DRAIN_FLAGS[2]: ("drains", "HP to 1"),
    soc_flags.DRAIN_FLAGS[3]: ("drains", "MP to 0"),
}
COUNT_FALLEN, CHOOSE, RAISE = "教会：人数確認", "教会：対象選択", "教会：蘇生"
DRAW_MARK, FLOOR_MARK = "soc_draw_", "soc_floor_battle"
SEAL = "ev_soc_seal_"  # and the boss's number: his door, shut once he is beaten
SLOTS = 9  # a command's operands: enough slots for the puppets of a scene


@dataclass
class Built:
    """What a script's numbers stand for in the built mod."""

    script: Callable[[str], Script | None]
    line: Callable[[str], Any]  # a text key -> the ROM's line
    battle: Callable[[int, str], Deed]  # a party and the mark beside it
    content: Callable[[int, int], Any]
    price: Callable[[int], int | None]  # a product group -> gil
    arrival: Callable[[int, int], Deed]  # a map and a point of it
    priced: Collection[int] = ()  # the lines that name a price
    bosses: dict[int, Var] = field(default_factory=dict)  # what each one's event marks
    # the flags that draw the map's hidden stairs, where the script sets no other for them
    stairs: tuple[Var, ...] = ()


def _own_flags() -> dict[int, Var]:
    """The mod's own flags, by the names of the conditions they stand for."""
    f = soc_flags
    out: dict[int, Var] = {v: ("main", k) for k, v in STORY_FLAGS.items()}
    out |= {f.SOC_FIRST + n: ("soc", n) for n in range(BANK_SIZE)}
    out |= {f.STAGE_FLAGS[0]: ("stage", 1), f.STAGE_FLAGS[1]: ("stage", 2)}
    out |= {f.GONE_FIRST + n: ("gone", n) for n in range(f.GONE_SLOTS)}
    out |= {f.BEAVER_RIGHT_FIRST + n: ("right", n) for n in range(BEAVERS)}
    out |= {n: ("holds", n - f.HAVE_FIRST) for n in range(f.HAVE_FIRST, f.IDS_FLAG)}
    out |= {n: ("boss", n - f.BOSS_FIRST) for n in range(f.BOSS_FIRST, f.SOC_FIRST)}
    return out | {
        f.STAIRS_DRAWN: ("stairs",),
        f.TRIAL_DONE: ("quota",),
        f.BEAVER_MATCH: ("match",),
        f.BEAVER_ROLLED: ("rolled",),
    }


FLAGS = _own_flags()


@dataclass
class ModScript:
    """One run of a script."""

    built: Built
    name: str
    world: World
    local: dict[int, int] = field(default_factory=dict)
    counted: tuple[str, int] | None = None  # what MapLocalVariable 0 holds
    own_words: bool = False
    pending: int | None = None  # the cue the plugin has not answered yet
    at: Deed = ()  # the map it has gone to
    puppet: int | None = None  # whose part of a scene runs

    def run(self) -> None:
        self._start(self.name)

    def _start(self, name: str) -> None:
        code = self.built.script(name)
        if code is None:
            self.world.do(WRONG, f"leads to script {name}, which is not there")
            self.world.end()
            return
        self.local = {}
        self._from(code, 0)
        self.world.end()

    def _from(self, code: Script, at: int) -> None:
        """Runs from command ``at`` until the script, or a puppet's part in it, ends."""
        back: list[int] = []
        puppets: dict[int, tuple[int, int]] = {}
        while 0 <= at < len(code):
            self.world.step()
            c = code[at]
            op, i, s = c["mnemonic"], *_operands(c)
            at += 1
            self._seen(op, c)
            if op in SCENERY:
                continue
            if op == "Exit":
                return
            if op == "Return":
                if not back:
                    return
                at = back.pop()
            elif op == "Jump":
                at = i[0] + 1
            elif op == "Call":
                back.append(at)
                at = i[0] + 1
            elif op == "Branch":
                if self._holds(s[0], i[0], i[1]):
                    at = i[2] + 1
            elif op == "BranchByPlayerDirection":
                at = i[self.world.read(("facing",))] + 1
            elif op == "SetPuppet":
                puppets[i[0]] = i[1], i[2]
            elif op == "ExecPuppet":
                for self.puppet, block in puppets.values():
                    self._from(code, block)
                self.puppet, puppets = None, {}
            else:
                self._do(op, i, s)
        self.world.do(WRONG, "runs past the end")

    def _seen(self, op: str, c: Command) -> None:
        """Each command as it comes, for those who hold what is seen and heard (``soc_scenery``)."""

    def _holds(self, kind: str, number: int, value: int) -> bool:
        """Is this so: the condition of a Branch."""
        if kind == LOCAL:
            return self.local.get(number, 0) == value
        if kind == ANSWER:
            return self.answered == value
        if kind == COUNTED and self.counted and number == 0:
            return self.counted[1] == value
        if kind == STORY and number in CUES:
            return self._cue(number, value)
        if kind == STORY:
            return self._flag(number) == value
        self.world.do(
            WRONG, f"asks for {kind} {number}, which this check does not know"
        )
        return False

    def _flag(self, number: int) -> int:
        if number in soc_flags.ROUTE_FLAGS:
            route = self.world.read(("route",))
            return route >> 1 if number == soc_flags.ROUTE_FLAGS[0] else route & 1
        if number in soc_flags.PATTERN_FLAGS:
            pattern = self.world.read(("pattern",))
            return int(pattern == soc_flags.PATTERN_FLAGS.index(number))
        if number not in FLAGS:
            self.world.do(
                WRONG, f"asks for flag {number}, which this check does not know"
            )
            return 0
        var = FLAGS[number]
        if var[0] == "boss":  # beaten: the flag its event sets, which the ROM asks for
            var = self.built.bosses.get(var[1], var)
        return self.world.read(var)

    def _cue(self, number: int, value: int) -> bool:
        """A cue the script waits on: 1 until the plugin has done its part (it never does, on one of the ways)."""
        if self.pending != number:
            self.world.do(WRONG, f"waits for {number}, which it has not set")
            raise Over
        if value:
            self.world.do(WRONG, f"goes on while {number} is set: the plugin is at it")
            raise Over
        return not self.waiting

    def _do(self, op: str, i: list[int], s: list[str]) -> None:
        method = getattr(self, f"_{op.lower()}", None)
        if method is None:
            self.world.do(WRONG, f"command {op}, which this check has no rule for")
        else:
            method(i, s)

    # flags

    def _setflag(self, i: list[int], s: list[str]) -> None:
        self._write(s[0], i[0], 1)

    def _calc(self, i: list[int], s: list[str]) -> None:
        if s[1] != "←" or s[2] != "imm":
            self.world.do(WRONG, f"Calc {s}, which this check does not know")
        else:
            self._write(s[0], i[0], i[1])

    def _write(self, kind: str, number: int, value: int) -> None:
        if kind == LOCAL:
            self.local[number] = value
        elif kind == CHESTS and number in soc_flags.EVENT_CHEST_FLAGS.values():
            pass  # the event's own chest stays open
        elif kind != STORY:
            self.world.do(
                WRONG, f"sets {kind} {number}, which this check does not know"
            )
        elif number in CUES:
            self.pending, self.waiting = (number, 1) if value else (None, 0)
        elif number in DRAINS and value:
            self.world.write(DRAINS[number], 1)
        elif number == soc_flags.RIGHT_LEFT_FLAG:
            self.own_words = bool(value)
        elif number in FLAGS:
            self.world.write(FLAGS[number], value)
            drawn = self.built.stairs
            if FLAGS[number] in drawn and all(self.world.read(v) for v in drawn):
                self.world.write(("stairs",), 1)
        else:
            self.world.do(WRONG, f"sets flag {number}, which this check does not know")

    def _wait(self, _: list[int], __: list[str]) -> None:
        if self.pending is not None and self.waiting:
            self.waiting = self.world.read(("plugin away",))

    def _setentities(self, _: list[int], s: list[str]) -> None:
        if s[0] != SEAL + self.name.removeprefix(BOSS_SCRIPT):
            self.world.do(WRONG, f"puts {s[0]} on the map, which is not its own")

    # what it says and asks

    def _msg(self, _: list[int], s: list[str]) -> None:
        line = self.built.line(s[0])
        self.world.do(
            "says", (line, self.world.price) if line in self.built.priced else line
        )

    _msgfunfare = _msg

    def _select(self, i: list[int], _: list[str]) -> None:
        words = "Right or Left" if self.own_words else "Yes or No"
        cursor = "from No" if i[2] else "from Yes"
        self.world.do("asks", words, cursor)
        self.answered = NO - self.world.answer()

    def _syscall(self, _: list[int], s: list[str]) -> None:
        if s[0] == COUNT_FALLEN:
            self.counted = ("fallen", self.world.read(("fallen",)))
        elif s[0] == CHOOSE:
            self.world.do("says", self.built.line(s[1]))
            self.world.do("asks whom")
        elif s[0] == RAISE:
            self.world.write(("raises",), 1)
        else:
            self.world.do(WRONG, f"asks the game for {s[0]}")

    # what it does

    def _getitem(self, i: list[int], _: list[str]) -> None:
        self.world.do("gives", self.built.content(i[0], i[1]))

    def _useitem(self, i: list[int], _: list[str]) -> None:
        self.world.do("takes", self.built.content(i[0], i[1]))

    def _setgiltag(self, i: list[int], _: list[str]) -> None:
        self.world.price = self.built.price(i[0])

    def _removegil(self, i: list[int], _: list[str]) -> None:
        paid = self.world.can_pay()
        self.counted = ("paid", paid)
        if paid:
            self.world.do("takes", self.built.price(i[0]), "gil")

    def _recoveryhp(self, _: list[int], __: list[str]) -> None:
        self.world.write(("heals", "HP"), 1)

    def _recoverymp(self, _: list[int], __: list[str]) -> None:
        self.world.write(("heals", "MP"), 1)

    def _removecondition(self, i: list[int], _: list[str]) -> None:
        self.world.write(("heals", "condition", i[0]), 1)

    # where it leads

    def _encount(self, i: list[int], s: list[str]) -> None:
        self.world.do(*self.built.battle(i[0], s[1]))
        if s[1] != FLOOR_MARK and not self.world.won():
            self.world.end()
        self._start(s[0])
        raise Over

    def _changemap(self, i: list[int], s: list[str]) -> None:
        to = self.built.arrival(i[0], i[1])
        if (
            to != self.at or len(to) != SCENE
        ):  # a scene's next part is on the scene's own map again
            self.world.do(*to)
        self.at = to
        if s[0]:
            self._start(s[0])
            raise Over

    def _changescript(self, _: list[int], s: list[str]) -> None:
        self._start(s[0])
        raise Over


def _operands(c: Command) -> tuple[list[int], list[str]]:
    given = c.get("operands") or {}
    i, s = list(given.get("iValues") or []), list(given.get("sValues") or [])
    return i + [0] * (SLOTS - len(i)), s + [""] * (SLOTS - len(s))
