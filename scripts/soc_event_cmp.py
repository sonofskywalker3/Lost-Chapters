"""Compare each built Soul of Chaos event script with Dawn of Souls' own event, command by command kind.

For every built script family (``sc_soc_ev_<event>_<map>`` with its NPC, cell and after-battle parts),
the Dawn of Souls event's commands reachable from its entry are counted by kind, each kind is mapped
to the FF1 PR script commands that do the same thing on screen, and the built scripts' commands are
counted. Where a group of PR commands falls short of the original's commands it stands for, every
original kind in that group is reported as left out. Reads only the built mod folder and the
player's ROM extract; nothing is written but the report.

    uv run python scripts/soc_event_cmp.py <mod dir> --gba games/ff1-gba [-o report.txt]

The groups are a floor, not a proof: a PR command emitted for one kind can stand in for another of
the same group. A kind with no group is listed as "not compared", never as matching.

Repeat loops are compared exactly: each loop body's groups are a pattern, and the longest unbroken run
of that pattern in the original (its passes, with any identical loop beside it) must equal the longest
run in the built scripts as they run (each Call followed into its block). A pass dropped or added is
reported even where the group totals still reach the floor.
"""

from __future__ import annotations

import argparse
import collections
import json
import logging
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from soc_event_groups import (
    DONE_BY_ENGINE,
    FLOW,
    GROUPS,
    LEADER_OPS,
    MUSIC_FADES,
    MUSIC_WAITS,
    OWN_FLOWS,
    PACING,
    PR_GROUPS,
    PRESENCE,
    STAND_INS,
    SUBSTITUTED,
)
from soc_event_kinds import (
    REMOVE_MEMBER,
    effect_waits,
    is_drift_add,
    loops,
    music_waits,
    pauses_for_a_sound,
    unroll_repeats,
)
from soc_event_loops import block as _block
from soc_event_loops import compared_loops
from soc_event_prompts import built_prompts, difference, original_prompts
from soc_modwriter import mod_files

log = logging.getLogger("soc_event_cmp")

SCRIPT_GLOB = "sc_soc_ev_*.json"
NAME = re.compile(r"sc_soc_ev_([0-9a-f]{4})_([0-9a-f]{2})")
PART = re.compile(r"_\d{1,2}$")

TARGET_KEYS = (
    "to",
    "to_if_missing",
    "to_if_no",
    "to_if_up",
    "to_if_right",
    "to_if_left",
)
STOPS = frozenset({"end", "jump"})


def reachable(event: dict[str, Any]) -> list[dict[str, Any]]:
    """The event's commands that its entry reaches (jumps, branches and calls followed; a called
    routine's end returns), each repeat loop's body counted as often as it runs."""
    cmds = unroll_repeats(event["commands"])
    at = {c["at"]: k for k, c in enumerate(cmds)}
    start = at.get(event.get("offset"), 0)
    seen: set[int] = set()
    todo = [start]
    while todo:
        k = todo.pop()
        while k < len(cmds) and k not in seen:
            seen.add(k)
            c = cmds[k]
            targets = [c.get(key) for key in TARGET_KEYS] + list(c.get("targets") or [])
            todo += [at[t] for t in targets if isinstance(t, int) and t in at]
            if c["op"] in STOPS:
                break
            k += 1
    return [cmds[k] for k in sorted(seen)]


def without_the_engines(
    event: int, commands: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """``commands`` less those FF1 PR's engine does itself (``DONE_BY_ENGINE``), each once."""
    todo = [dict(c) for c in DONE_BY_ENGINE.get(event, ())]
    out = []
    for c in commands:
        bare = {k: v for k, v in c.items() if k not in ("at", "size")}
        if bare in todo:
            todo.remove(bare)
        else:
            out.append(c)
    return out


def kind_of(c: dict[str, Any], drifting: frozenset[int] = frozenset()) -> str:
    """A command's kind: its op, ``leader:<op>`` for what it does to a party stand-in, or
    ``drift:<op>`` for an added sprite the plugin drifts (``drifting``: their NPC numbers)."""
    if is_drift_add(c) or (
        c["op"] in ("shift_npc", "remove_npc") and c.get("npc") in drifting
    ):
        return f"drift:{c['op']}"
    if c["op"] in LEADER_OPS and c.get("npc", c.get("bytes", [None])[0]) in STAND_INS:
        return f"leader:{c['op']}"
    if c["op"] == "remove_npc" and c.get("mode") == REMOVE_MEMBER:
        # a stand-in taken away by its party member's number, not its place among the NPCs
        return f"leader:{c['op']}"
    if c["op"] == "music" and c.get("mode") in MUSIC_FADES:
        return "music:fade"
    if c["op"] == "music" and c.get("mode") in MUSIC_WAITS:
        return "music:wait"
    return c["op"]


def group_of(kind: str) -> str | None:
    return "leader" if kind.startswith("leader:") else GROUPS.get(kind)


def kind_counts(commands: Iterable[dict[str, Any]]) -> collections.Counter[str]:
    commands = list(commands)
    drifting = frozenset(c.get("npc", -1) for c in commands if is_drift_add(c))
    left_out = pauses_for_a_sound(commands)  # by choice: no pause for an effect
    counts = collections.Counter(
        kind_of(c, drifting)
        for c in commands
        if c["op"] not in FLOW and c.get("at") not in left_out
    )
    waits = [*music_waits(commands).values(), *effect_waits(commands).values()]
    counts["delay"] += sum(1 for frames in waits if frames)
    return +counts


def script_counts(script: dict[str, Any]) -> collections.Counter[str]:
    """A script's mnemonics, each puppet segment counted once for every Call into it beyond the
    first (one Show block called 19 times is 19 Shows: the flicker)."""
    mns = script.get("Mnemonics", [])
    counts = collections.Counter(m.get("mnemonic") for m in mns)
    calls = collections.Counter(
        m["operands"]["iValues"][0]
        for m in mns
        if m.get("mnemonic") == "Call" and m.get("operands")
    )
    for start, n in calls.items():
        if n < 2 or not 0 <= start < len(mns):
            continue
        seg = _block(mns, start, "Return")
        acts = [
            k
            for i in seg
            if mns[i].get("mnemonic") == "SetPuppet"
            for k in _block(mns, mns[i]["operands"]["iValues"][2], "Exit")
        ]
        for k in seg + acts:
            counts[mns[k].get("mnemonic")] += n - 1
    return counts


def loop_check(
    event: int, data: dict[str, Any], built: Iterable[dict[str, Any]]
) -> tuple[list[tuple[int, int, int, int]], int]:
    """The event's repeat loops whose passes differ in the built scripts, and how many loops were
    pacing only (not compared)."""
    reached = reachable(data)
    drifting = frozenset(c.get("npc", -1) for c in reached if is_drift_add(c))

    def group(c: dict[str, Any]) -> str | None:
        kind = kind_of(c, drifting)
        if c["op"] in FLOW or (event, kind) in SUBSTITUTED:
            return None
        return group_of(kind)

    return compared_loops(data["commands"], reached, built, group)


def mnemonic_counts(scripts: Iterable[dict[str, Any]]) -> collections.Counter[str]:
    total: collections.Counter[str] = collections.Counter()
    for s in scripts:
        total.update(script_counts(s))
    return total


@dataclass
class Result:
    """One built script family beside its Dawn of Souls event."""

    family: str
    event: int
    left_out: dict[str, int] = field(default_factory=dict)  # kind -> commands short
    not_compared: dict[str, int] = field(default_factory=dict)
    reason: str = ""
    loops: list[tuple[int, list[str]]] = field(
        default_factory=list
    )  # (runs, body kinds)
    # repeat loops whose passes differ: (body offset, count, original's run, built run)
    passes: list[tuple[int, int, int, int]] = field(default_factory=list)
    unchecked: int = 0  # repeat loops of pacing only, not compared
    prompt: str = ""  # a yes/no prompt asked in another mode

    def content(self) -> dict[str, int]:
        return {k: n for k, n in self.left_out.items() if group_of(k) not in PACING}

    def pacing(self) -> dict[str, int]:
        return {k: n for k, n in self.left_out.items() if group_of(k) in PACING}


def compare(
    family: str, event: int, gba: collections.Counter[str], pr: collections.Counter[str]
) -> Result:
    """What the built scripts (``pr``: mnemonic counts) leave out of the original (``gba``: kind
    counts)."""
    r = Result(family, event, reason=OWN_FLOWS.get(event, ""))
    needed: collections.Counter[str] = collections.Counter()
    for kind, n in gba.items():
        if (event, kind) in SUBSTITUTED:
            continue
        group = group_of(kind)
        if group is None:
            r.not_compared[kind] = n
        else:
            needed[group] = 1 if group in PRESENCE else needed[group] + n
    for group, n in needed.items():
        have = sum(pr[m] for m in PR_GROUPS[group])
        if group in PRESENCE:
            have = min(have, 1)
        if have >= n:
            continue
        for kind in gba:
            if group_of(kind) == group:
                r.left_out[kind] = min(gba[kind], n - have)
    return r


def families(names: Iterable[str]) -> dict[str, list[str]]:
    """Script names by family: a name ending in a part number (``_1``) whose stem is also built
    belongs to the stem's family (cells ``_12_34`` and NPCs ``_n03`` stay families of their own)."""
    names = set(names)
    out: dict[str, list[str]] = collections.defaultdict(list)
    for name in sorted(names):
        stem = name
        while PART.search(stem) and PART.sub("", stem) in names:
            stem = PART.sub("", stem)
        out[stem].append(name)
    return out


def built_scripts(mod: Path) -> dict[str, dict[str, Any]]:
    return {
        p.stem: json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(mod.rglob(SCRIPT_GLOB))
    }


def run(mod: Path, gba_dir: Path) -> list[Result]:
    scripts = built_scripts(mod)
    results = []
    for family, names in sorted(families(scripts).items()):
        m = NAME.match(family)
        path = gba_dir / "events" / f"{int(m.group(1), 16):x}.json" if m else None
        if path is None or not path.exists():
            continue
        event = json.loads(path.read_text(encoding="utf-8"))
        number = int(m.group(1), 16)
        gba = kind_counts(without_the_engines(number, reachable(event)))
        pr = mnemonic_counts(scripts[n] for n in names)
        r = compare(family, number, gba, pr)
        r.loops = [
            (n, [kind_of(c) for c in body]) for n, body in loops(event["commands"])
        ]
        r.passes, r.unchecked = loop_check(r.event, event, (scripts[n] for n in names))
        r.prompt = difference(
            original_prompts(reachable(event)),
            built_prompts(scripts[n] for n in names),
        )
        results.append(r)
    return results


def unmatched(mod: Path, gba_dir: Path) -> list[str]:
    """Built event families (named for a Dawn of Souls event) whose event the ROM extract does not have: they
    were not compared, so a strict run must not pass over them."""
    out = []
    for family in sorted(families(built_scripts(mod))):
        m = NAME.match(family)
        if m and not (gba_dir / "events" / f"{int(m.group(1), 16):x}.json").exists():
            out.append(family)
    return out


def short_of(results: list[Result]) -> list[Result]:
    """Families that leave out content, change a repeat loop's passes or a prompt's mode, other than those built as FF1 PR's
    own flow (their reason says why)."""
    return [
        r for r in results if (r.content() or r.passes or r.prompt) and not r.reason
    ]


def report(results: list[Result]) -> list[str]:
    def by_kind(pick: str) -> collections.Counter[str]:
        c: collections.Counter[str] = collections.Counter()
        for r in results:
            if not r.reason:
                c.update(set(getattr(r, pick)()))
        return c

    content, pacing = by_kind("content"), by_kind("pacing")
    unmapped: collections.Counter[str] = collections.Counter()
    for r in results:
        unmapped.update(set(r.not_compared))
    short = short_of(results)
    lines = [
        (
            f"script families: {len(results)}; content left out in {len(short)}; "
            f"built as FF1 PR's own flow: {sum(1 for r in results if r.reason)}"
        ),
        "content left out, by kind (families):",
        *(f"  {n:3d} {k}" for k, n in _by_count(content)),
        "pacing and animation left out, by kind (families):",
        *(f"  {n:3d} {k}" for k, n in _by_count(pacing)),
        "kinds not compared (no PR group; families using them):",
        *(f"  {n:3d} {k}" for k, n in _by_count(unmapped)),
        "",
        "events with repeat loops (counted as often as they run; families):",
        *sorted(
            {
                f"  {r.event:04x}: "
                + "; ".join(f"{n} x [{', '.join(body)}]" for n, body in r.loops)
                for r in results
                if r.loops
            }
        ),
        (
            "repeat loops whose passes differ (loop at: count; original run, built run); "
            f"loops of pacing only, not compared: {sum(r.unchecked for r in results)}"
        ),
        *(
            f"  {r.family}: "
            + "; ".join(
                f"{at:x}: {n}; {want}, {have}" for at, n, want, have in r.passes
            )
            for r in results
            if r.passes and not r.reason
        ),
        "",
        "per family (content | pacing | own flow):",
    ]
    for r in results:
        if r.reason:
            lines.append(f"  {r.family}: own flow: {r.reason}")
        elif r.left_out or r.passes or r.prompt:
            c = ", ".join(
                [f"{k} {n}" for k, n in sorted(r.content().items())]
                + [
                    f"loop {at:x} {have}/{want} passes"
                    for at, _, want, have in r.passes
                ]
                + [r.prompt] * bool(r.prompt)
            )
            p = ", ".join(f"{k} {n}" for k, n in sorted(r.pacing().items()))
            lines.append(f"  {r.family}: {c or '-'} | {p or '-'}")
    return lines


def _by_count(counts: collections.Counter[str]) -> list[tuple[str, int]]:
    """Most common first, ties by name: Counter.most_common keeps insertion order, which follows set
    order and so changes from run to run (the planted-gap test saw two untouched copies differ)."""
    return sorted(counts.items(), key=lambda kn: (-kn[1], kn[0]))


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("mod", type=mod_files, help="the built mod folder")
    p.add_argument("--gba", type=Path, required=True, help="the ROM extract")
    p.add_argument("-o", "--out", type=Path, help="write the report here")
    p.add_argument(
        "--strict",
        action="store_true",
        help="exit 1 when any family leaves out content",
    )
    a = p.parse_args(argv)
    results = run(a.mod, a.gba)
    if not results:
        log.error("no built event scripts under %s", a.mod)
        return 1
    text = "\n".join(report(results)) + "\n"
    if a.out:
        a.out.write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    if not a.strict:
        return 0
    missing = unmatched(a.mod, a.gba)
    for family in missing:
        log.error(
            "%s: no Dawn of Souls event in the ROM extract to compare with", family
        )
    if short_of(results):
        log.error("%d script families leave out content", len(short_of(results)))
    return 1 if missing or short_of(results) else 0


if __name__ == "__main__":
    sys.exit(main())
