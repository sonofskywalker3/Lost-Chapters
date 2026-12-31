"""What an event script does in each state.

A small interpreter of the event script format (``Mnemonics``: a list of commands, each with
``iValues`` and ``sValues``). Two ways to run a script:

- ``explore``: every way through it. A flag the script reads before writing it can be 0 or 1, a
  question can be answered either way, and the party can face any side it is asked about; each way
  through is one ``Outcome`` with the flags it needs, the answers, the lines in order and what it
  does.
- ``settle``: the one way it goes with given flags (a flag nobody set reads 0), for a map's own
  script, which decides what stands on the map.

Commands that only move, draw, wait or sound are passed over. Nothing here reads the game.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

Flag = tuple[str, int]  # (category, index)
Command = dict[str, Any]
Scripts = Mapping[str, list[Command]]

SCENARIO = "ScenarioFlag1"
ANSWER = "MessageSelection"  # what Select left: 0 the first choice, 1 the second
SCRIPT_LOCAL = "ScriptLocalVariable"  # starts at 0 in every script
TREASURE = "TreasureFlag1"
SCENARIO_2 = "ScenarioFlag2"  # where FF2 keeps its own
# the rest is set by code while a script runs
SETTABLE = frozenset({SCENARIO, SCENARIO_2, TREASURE})
EQUALS = "＝"
NOWHERE = -1
ANSWERS = (0, 1)
BITS = (0, 1)
FACINGS = ("up", "right", "down", "left")  # BranchByPlayerDirection's targets, in order

LINES = frozenset({"Msg", "MsgFunfare"})
# leave their answer in a variable of the map's: how many need the church, enough gil or not
SETS_VARIABLES = frozenset({"SysCall", "RemoveGil"})
LEAVES = frozenset({"TreasureBox"})  # shows a chest's own line: no key in the script

# how a way through a script can end
END_EXIT = "exit"
END_MAP = "map"  # a ChangeMap with no script after it
END_NO_SCRIPT = "no script"  # it goes on to a script that is not there
END_LOOPS = "loops"
END_BAD = "bad target"
END_UNREAD = "unread"  # a condition this reader does not know

MAX_STEPS = 60_000
MAX_OUTCOMES = 4_000


class TooManyWays(ValueError):
    """A script with more ways through it than can be listed."""


@dataclass(frozen=True)
class Outcome:
    """One way through a script."""

    needs: tuple[
        tuple[Flag, int], ...
    ] = ()  # flags read before any write, with their value
    answers: tuple[int, ...] = ()
    facing: str = ""  # "": the script does not ask
    lines: tuple[str, ...] = ()
    writes: tuple[tuple[Flag, int], ...] = ()
    gives: tuple[int, ...] = ()
    uses: tuple[int, ...] = ()
    battles: tuple[int, ...] = ()
    map_to: tuple[int, int] | None = None  # (map id, arrival point): the last ChangeMap
    hidden: frozenset[int] = frozenset()  # entity ids a Hide leaves hidden
    shown: frozenset[int] = frozenset()
    sets: tuple[str, ...] = ()  # the ev_* sets put on the map
    scripts: tuple[str, ...] = ()  # every script it ran, in order
    end: str = END_EXIT

    @property
    def silent(self) -> bool:
        """Nothing the player could notice: no line, battle, map change, item or figure."""
        return not (
            self.lines
            or self.battles
            or self.map_to
            or self.gives
            or self.hidden
            or self.shown
            or self.sets
            or any(name in LEAVES for name in self.scripts)
        )


@dataclass
class _Way:
    """A way through a script while it is being followed."""

    script: str
    at: int = 0
    calls: tuple[int, ...] = ()
    known: dict[Flag, int] = field(default_factory=dict)
    out: Outcome = field(default_factory=Outcome)
    steps: int = 0
    seen: frozenset[Any] = (
        frozenset()
    )  # where it has forked, to end a question asked again

    def fork(self) -> _Way:
        return replace(self, known=dict(self.known))


def operands(command: Command) -> tuple[list[int], list[str]]:
    o = command.get("operands") or {}
    return list(o.get("iValues") or []), list(o.get("sValues") or [])


def _first(values: list[Any], default: Any) -> Any:
    return values[0] if values else default


def _past(named: int) -> int:
    """Where a script goes on after a jump: the game steps past the command the jump names
    (FF2 PR Store 1.2.1.0: ``ProgramCounter.JumpTo``, then ``ForwardStep``)."""
    return named + 1 if named >= 0 else NOWHERE


def puppet_acts(
    commands: list[Command], entity: int, start: int
) -> tuple[frozenset[int], frozenset[int]]:
    """The entity a figure's own block (``SetPuppet``'s target up to its ``Exit``) leaves hidden
    or shown: the last of its ``Hide`` and ``Show``."""
    last = ""
    for c in commands[max(start, 0) :]:
        if c.get("mnemonic") == "Exit":
            break
        if c.get("mnemonic") in ("Hide", "Show"):
            last = c["mnemonic"]
    one = frozenset({entity})
    none: frozenset[int] = frozenset()
    return (one if last == "Hide" else none), (one if last == "Show" else none)


def conditions(commands: Iterable[Command]) -> list[tuple[Flag, int]]:
    """Every (flag, value) a script's branches compare, the player's answers left out."""
    out = []
    for c in commands:
        iv, sv = operands(c)
        if c.get("mnemonic") == "Branch" and len(iv) > 1 and sv and sv[0] != ANSWER:
            out.append(((sv[0], iv[0]), iv[1]))
    return out


class Reader:
    """Follows scripts. ``deal``: the scripts a placeholder name can stand for (none: itself)."""

    def __init__(
        self, scripts: Scripts, deal: Callable[[str], Iterable[str]] | None = None
    ) -> None:
        self.scripts = scripts
        self.deal = deal
        # the values each flag is compared with anywhere: what a fork on it has to try
        self.values: dict[Flag, set[int]] = {}
        for commands in scripts.values():
            for flag, value in conditions(commands):
                self.values.setdefault(flag, set(BITS)).add(value)

    def explore(self, name: str) -> list[Outcome]:
        """Every way through ``name``, each once."""
        return self._run(name, {}, forks=True)

    def settle(
        self, name: str, flags: Mapping[Flag, int], facing: str = ""
    ) -> list[Outcome]:
        """The ways ``name`` can go with ``flags`` set and every other flag at 0: one for each
        answer the player can give, each script a deal can bring and each value of a variable only
        the game's code sets."""
        return self._run(name, dict(flags), forks=False, facing=facing)

    # ------------------------------------------------------------------ inside

    def _run(
        self, name: str, known: dict[Flag, int], forks: bool, facing: str = ""
    ) -> list[Outcome]:
        done: dict[Outcome, None] = {}
        todo = self._enter(_Way("", known=known), name)
        while todo:
            way = todo.pop()
            if way.script == "" or way.script not in self.scripts:
                done[replace(way.out, end=END_NO_SCRIPT)] = None
                continue
            mark = (way.script, way.at, way.calls, tuple(sorted(way.known.items())))
            if mark in way.seen:
                continue  # back where it was: the player says no and is asked again
            way.seen |= {mark}
            todo += self._follow(way, done, forks, facing)
            if len(done) + len(todo) > MAX_OUTCOMES:
                raise TooManyWays(f"{name}: over {MAX_OUTCOMES} ways through it")
        return list(done) or [Outcome(end=END_LOOPS)]

    def _enter(self, way: _Way, name: str) -> list[_Way]:
        """``way`` at the start of ``name``, or of each script a deal puts in its place."""
        ways = []
        names = list(self.deal(name)) if self.deal else [name]
        for real in reversed(names or [name]):
            new = way.fork()
            new.script, new.at, new.calls = real, 0, ()
            new.known = {k: v for k, v in new.known.items() if k[0] != SCRIPT_LOCAL}
            new.out = replace(new.out, scripts=(*new.out.scripts, real))
            ways.append(new)
        return ways

    def _follow(
        self, way: _Way, done: dict[Outcome, None], forks: bool, facing: str
    ) -> list[_Way]:
        """Runs ``way`` to its end or its next fork; returns the ways still to follow."""
        commands = self.scripts[way.script]
        while True:
            way.steps += 1
            if way.steps > MAX_STEPS:
                done[replace(way.out, end=END_LOOPS)] = None
                return []
            if not 0 <= way.at < len(commands):
                done[replace(way.out, end=END_BAD)] = None
                return []
            command = commands[way.at]
            op = command.get("mnemonic", "")
            iv, sv = operands(command)
            way.at += 1
            if op == "Exit":
                done[way.out] = None
                return []
            if op == "Jump":
                way.at = _past(_first(iv, NOWHERE))
            elif op == "Call":
                way.calls = (*way.calls, way.at)
                way.at = _past(_first(iv, NOWHERE))
            elif op == "Return":
                if not way.calls:
                    done[way.out] = None
                    return []
                way.at, way.calls = way.calls[-1], way.calls[:-1]
            elif op == "Branch":
                split = self._branch(way, iv, sv, forks)
                if split is None:
                    done[replace(way.out, end=END_UNREAD)] = None
                    return []
                if len(split) > 1:
                    return split
            elif op == "Select":
                return [self._answer(way, a) for a in reversed(ANSWERS)]
            elif op == "BranchByPlayerDirection":
                sides = [facing] if facing else list(FACINGS)
                if way.out.facing:
                    sides = [way.out.facing]
                return [self._turn(way, side, iv) for side in reversed(sides)]
            elif op in ("ChangeScript", "Encount", "ChangeMap"):
                ways = self._go_on(way, op, iv, sv)
                if op == "ChangeMap" and not (ways and ways[0].script in self.scripts):
                    ways = None  # its script lies with the other map
                if ways is None:
                    end = END_MAP if op == "ChangeMap" else END_EXIT
                    done[replace(way.out, end=end)] = None
                    return []
                return ways
            else:
                self._act(way, op, iv, sv, commands)

    def _branch(
        self, way: _Way, iv: list[int], sv: list[str], forks: bool
    ) -> list[_Way] | None:
        """``way`` after a condition: itself moved on, or one way for each value of a flag not
        known yet. None: a condition this reader does not know."""
        if len(iv) < 3 or len(sv) < 2 or sv[1] != EQUALS:
            return None
        flag = (sv[0], iv[0])
        value = way.known.get(flag)
        if value is None and (
            flag[0] == SCRIPT_LOCAL or (not forks and flag[0] in SETTABLE)
        ):
            value = 0
        if value is not None:
            way.at = _past(iv[2]) if value == iv[1] else way.at
            return [way]
        ways = []
        for bit in sorted(self.values.get(flag, BITS), reverse=True):
            new = way.fork()
            new.known[flag] = bit
            new.out = replace(new.out, needs=(*new.out.needs, (flag, bit)))
            new.at = _past(iv[2]) if bit == iv[1] else way.at
            ways.append(new)
        return ways

    @staticmethod
    def _answer(way: _Way, answer: int) -> _Way:
        new = way.fork()
        new.known[ANSWER, 0] = answer
        new.out = replace(new.out, answers=(*new.out.answers, answer))
        return new

    @staticmethod
    def _turn(way: _Way, side: str, targets: list[int]) -> _Way:
        new = way.fork()
        new.out = replace(new.out, facing=side)
        index = FACINGS.index(side)
        new.at = _past(targets[index] if index < len(targets) else NOWHERE)
        return new

    def _go_on(
        self, way: _Way, op: str, iv: list[int], sv: list[str]
    ) -> list[_Way] | None:
        """The ways after a command that hands over to another script (None: it names none)."""
        if op == "Encount":
            way.out = replace(way.out, battles=(*way.out.battles, _first(iv, 0)))
        elif op == "ChangeMap":
            point = iv[1] if len(iv) > 1 else 0
            way.out = replace(way.out, map_to=(_first(iv, 0), point))
        name = _first(sv, "")
        return self._enter(way, name) if name else None

    @staticmethod
    def _act(
        way: _Way, op: str, iv: list[int], sv: list[str], commands: list[Command]
    ) -> None:
        """A command that does something and goes on to the next."""
        out = way.out
        if op in LINES:
            way.out = replace(out, lines=(*out.lines, _first(sv, "")))
        elif op in ("SetFlag", "Calc"):
            if op == "Calc" and (len(sv) < 2 or sv[1] != "←"):
                return
            flag = (_first(sv, SCENARIO), _first(iv, 0))
            value = 1 if op == "SetFlag" else (iv[1] if len(iv) > 1 else 0)
            way.known[flag] = value
            if flag[0] != SCRIPT_LOCAL:
                kept = tuple(w for w in out.writes if w[0] != flag)
                way.out = replace(out, writes=(*kept, (flag, value)))
        elif op in SETS_VARIABLES:
            way.known = {
                f: v
                for f, v in way.known.items()
                if f[0] in SETTABLE or f[0] in (SCRIPT_LOCAL, ANSWER)
            }
        elif op == "GetItem":
            way.out = replace(out, gives=(*out.gives, _first(iv, 0)))
        elif op == "UseItem":
            way.out = replace(out, uses=(*out.uses, _first(iv, 0)))
        elif op == "SetEntities":
            way.out = replace(out, sets=(*out.sets, _first(sv, "")))
        elif op in LEAVES:
            way.out = replace(out, scripts=(*out.scripts, op))
        elif op == "SetPuppet" and len(iv) > 2:
            hide, show = puppet_acts(commands, iv[1], iv[2])
            way.out = replace(
                out,
                hidden=(out.hidden | hide) - show,
                shown=(out.shown | show) - hide,
            )
