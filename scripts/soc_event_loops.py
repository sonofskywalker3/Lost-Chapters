"""Repeat loops compared pass by pass: the original's longest run of a loop body's pattern beside the built
scripts' longest run, each Call followed into its block (used by ``soc_event_cmp``).

The comparer's group totals are a floor, so one pass dropped from a loop the translator unrolled into Calls
(the lost soul's flicker) still passes there; the run length does not.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from soc_event_groups import PACING, PR_GROUPS, PRESENCE
from soc_event_kinds import loops


def block(mns: list[dict[str, Any]], start: int, stop: str) -> list[int]:
    """The indexes of a block from ``start`` up to its ``stop`` mnemonic (Return or Exit)."""
    out = []
    for k in range(start, len(mns)):
        out.append(k)
        if mns[k].get("mnemonic") == stop:
            break
    return out


def executed(script: dict[str, Any]) -> list[str]:
    """A script's mnemonics in file order with each Call replaced by its block and the puppet acts the
    block sets (the blocks themselves are not walked again where they stand)."""
    mns = script.get("Mnemonics", [])
    called: dict[int, list[int]] = {}
    for m in mns:
        if m.get("mnemonic") == "Call" and m.get("operands"):
            start = m["operands"]["iValues"][0]
            if 0 <= start < len(mns) and start not in called:
                seg = block(mns, start, "Return")
                called[start] = seg + [
                    k
                    for i in seg
                    if mns[i].get("mnemonic") == "SetPuppet"
                    for k in block(mns, mns[i]["operands"]["iValues"][2], "Exit")
                ]
    inside = {k for b in called.values() for k in b}
    out: list[str] = []
    for k, m in enumerate(mns):
        if k in inside:
            continue
        if m.get("mnemonic") == "Call" and m.get("operands"):
            out += [
                mns[i].get("mnemonic")
                for i in called.get(m["operands"]["iValues"][0], [])
            ]
        else:
            out.append(m.get("mnemonic"))
    return out


def exact(group: str | None) -> bool:
    """A group compared one PR command for each original command (not presence-only)."""
    return group is not None and group not in PRESENCE


def pr_groups(mnemonic: str) -> frozenset[str]:
    return frozenset(g for g, ms in PR_GROUPS.items() if mnemonic in ms and exact(g))


def longest_run(stream: list[frozenset[str]], pattern: list[str]) -> int:
    """The most passes of ``pattern`` (groups) back to back anywhere in ``stream`` (each element the
    groups a command may stand for)."""
    size, best = len(pattern), 0
    for i in range(len(stream)):
        n = 0
        while i + (n + 1) * size <= len(stream) and all(
            g in stream[i + n * size + j] for j, g in enumerate(pattern)
        ):
            n += 1
        best = max(best, n)
    return best


def compared_loops(
    commands: list[dict[str, Any]],
    reached: list[dict[str, Any]],
    built: Iterable[dict[str, Any]],
    group: Callable[[dict[str, Any]], str | None],
) -> tuple[list[tuple[int, int, int, int]], int]:
    """Each reachable repeat loop whose passes differ, as (offset of its body, its count, the original's
    longest run of its pattern, the built scripts' longest run), and the number of loops not compared:
    a body of pacing only (waits; moves and poses are presence-only) may be paced the built scene's own
    way (the inns' shake). ``reached``: the original's commands its entry runs, loops unrolled;
    ``group``: an original command's group, None for flow and kinds not compared."""

    def exact_group(c: dict[str, Any]) -> str | None:
        g = group(c)
        return g if exact(g) else None

    orig = [frozenset({g}) for g in map(exact_group, reached) if g]
    runs = [[g for g in (pr_groups(m) for m in executed(s)) if g] for s in built]
    ran = {c["at"] for c in reached}
    out, unchecked = [], 0
    for n, body in loops(commands):
        if not body or body[0]["at"] not in ran:
            continue
        pattern = [g for g in map(exact_group, body) if g]
        if all(g in PACING for g in pattern):
            unchecked += 1
            continue
        want = longest_run(orig, pattern)
        have = max((longest_run(r, pattern) for r in runs), default=0)
        if want != have:
            out.append((body[0]["at"], n, want, have))
    return out, unchecked
