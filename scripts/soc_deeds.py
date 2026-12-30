"""What an event does, in words both games share, for ``soc_deeds_cmp``: its deeds in their order on one way
through it, and every way through it.

A run asks for what it cannot know (is a flag set, what does the player answer), and is started again with each
answer there is. So the two games' scripts are run on the same answers, and their deeds have to be the same.

A way: ``Facts``, what each condition was when the event began. Conditions and flags have the same names on both
sides, and none is a number of the built mod's:

- ``("main", n)``, ``("soc", n)``, ``("event", n)``: a flag of Dawn of Souls' three banks;
- ``("stage", n)``: the floor's task has come to stage n (1 or 2);
- ``("gone", n)``: person n has left the floor, is laid to rest, or is in one of the beavers' rooms;
- ``("holds", n)``: the party has event item n;
- ``("heals", what)``, ``("raises",)``: what the event has done for the party (marks alone: which line stands
  before it is the look of the scene);
- ``("answer", k)``: the k-th question is answered with Yes; ``("paid", k)``: there was gil enough.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

Var = tuple[Any, ...]
Facts = dict[Var, int]
Deed = tuple[Any, ...]

BITS = (0, 1)
DOMAINS: dict[str, tuple[int, ...]] = {
    "pattern": (0, 1, 2),
    "route": (0, 1, 2, 3),
    "fallen": (0, 1, 2),
    "facing": (0, 1, 2, 3),
}
MOST_ANSWERS = 3  # a question asked again after a No: enough to see that it is
MOST_WAYS = 4_000
MOST_STEPS = 60_000

MARKS = "marks"  # the flags set and cleared since the last battle
# a deed the flags before it are gathered at: which of them comes first within is no matter to the player
GATHERED_AT = frozenset({"battle", "map", "end", "..."})
SCENE = 2  # the length of a map change to where the party does not walk: nothing there asks for a flag
STOOD = "where the party stood"  # one of these cells
FREE = "free"  # what the built script may mark or not (never clear): its map's start-up sees to it
WRONG = "wrong"  # what no event of the original can do


class Ask(Exception):
    """A run needs a condition it has not been told."""

    def __init__(self, var: Var) -> None:
        super().__init__(var)
        self.var = var


class Over(Exception):
    """The event is over."""


class World:
    """The conditions of one way, what the event has changed of them, and its deeds so far."""

    def __init__(self, facts: Facts) -> None:
        self.facts = facts
        self.now: Facts = {}
        self.marks: Facts = {}
        self.marked: Facts = {}
        self.price: int | None = None  # what a line's gil is
        self.deeds: list[Deed] = []
        self.asked = 0
        self.paid = 0
        self.fought = 0
        self.steps = 0

    def read(self, var: Var) -> int:
        if var in self.now:
            return self.now[var]
        if var[0] == "event":  # lives for one run of the event
            return 0
        known = self.was(var)
        if known is None:
            raise Ask(var)
        return known

    def was(self, var: Var) -> int | None:
        """What a condition was before the marks not told yet; None: nobody has asked."""
        if var in self.marked:
            return self.marked[var]
        if var not in self.facts and var[0] == "stage":  # 2 comes after 1
            if self.facts.get(("stage", 2)) and var[1] == 1:
                return 1
            if self.facts.get(("stage", 1)) == 0:
                return 0
        return self.facts.get(var)

    def write(self, var: Var, value: int) -> None:
        self.now[var] = value
        if var[0] != "event":
            self.marks[var] = value

    def do(self, *deed: Any) -> None:
        # back from the airship's scene the ROM's event puts the ship there itself; the mod's map does, from the flag
        looks = deed[0] == "map" and (len(deed) == SCENE or STOOD in deed)
        if deed[0] in GATHERED_AT and self.marks and not looks:
            new = {v: n for v, n in self.marks.items() if self.was(v) != n}
            if new:
                self.deeds.append((MARKS, *sorted(new.items(), key=repr)))
            self.marked |= self.marks
            self.marks = {}
        self.deeds.append(deed)

    def end(self) -> None:
        self.do("end")
        raise Over

    def answer(self) -> int:
        """What the player says to the next question."""
        self.asked += 1
        if self.asked > MOST_ANSWERS:
            self.do("...")
            raise Over
        return self.read(("answer", self.asked))

    def won(self) -> int:
        self.fought += 1
        return self.read(("won", self.fought))

    def can_pay(self) -> int:
        self.paid += 1
        return self.read(("paid", self.paid))

    def step(self) -> None:
        self.steps += 1
        if self.steps > MOST_STEPS:
            self.do(WRONG, "never ends")
            raise Over


Run = Callable[[World], None]


def deeds(run: Run, facts: Facts) -> list[Deed]:
    """What ``run`` does on the way ``facts``. Raises ``Ask`` for a condition they leave out."""
    world = World(facts)
    try:
        run(world)
    except Over:
        pass
    return world.deeds


class TooManyWays(ValueError):
    """An event with more ways through it than are followed."""


def ways(
    *runs: Run, given: Facts | None = None
) -> Iterator[tuple[Facts, list[list[Deed]]]]:
    """Every way through ``runs``, all told the same, with what each of them does on it."""
    todo: list[Facts] = [dict(given or {})]
    done = 0
    while todo:
        facts = todo.pop()
        try:
            out = [deeds(run, facts) for run in runs]
        except Ask as ask:
            for value in reversed(DOMAINS.get(ask.var[0], BITS)):
                todo.append({**facts, ask.var: value})
            continue
        done += 1
        if done > MOST_WAYS:
            raise TooManyWays(f"over {MOST_WAYS} ways")
        yield facts, out


def told(facts: Facts) -> str:
    """A way in words, for the report."""
    return (
        ", ".join(f"{' '.join(map(str, v))}={n}" for v, n in facts.items()) or "always"
    )


def _asked_for(told_of: list[Deed], free: set[Var]) -> list[Deed]:
    """The deeds without the marks that may be there or not."""
    out = []
    for deed in told_of:
        if deed[0] == MARKS:
            deed = (MARKS, *(m for m in deed[1:] if m[0] not in free or not m[1]))
        if deed[0] == FREE or deed == (MARKS,):
            continue
        out.append(deed)
    return out


def differ(theirs: list[Deed], ours: list[Deed]) -> str | None:
    """The first deed in which the built script parts from the ROM's event."""
    free = {v for deed in theirs if deed[0] == FREE for v in deed[1:]}
    theirs, ours = _asked_for(theirs, free), _asked_for(ours, free)
    for n in range(max(len(theirs), len(ours))):
        want = theirs[n] if n < len(theirs) else None
        got = ours[n] if n < len(ours) else None
        if want != got:
            return f"does {_words(got)}, the ROM's event {_words(want)}"
    return None


def _words(deed: Deed | None) -> str:
    if deed is None:
        return "nothing more"
    if deed[0] == MARKS:
        return "marks " + " ".join(f"{' '.join(map(str, v))}={n}" for v, n in deed[1:])
    return " ".join(str(part) for part in deed)
