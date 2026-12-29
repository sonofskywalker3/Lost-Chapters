"""Offline audit of built event scripts for one class of hang (a warp pad that hid the
leader, faded out and asked for a same-map ChangeMap that never landed).

Nobody can see a hang offline, so this lists every built script that does one of the risky things, so the game
check can test those first, and names the FF1 PR script that does the same thing:

a  hides the leader (a ``Hide`` run by puppet -1001, or ``HidePlayer``);
b  calls ``ChangeMap`` to its own map;
c  waits on a flag no other script writes to the value it waits for (only the plugin can end the wait; a write
   in a floor's reset block, run only on arrival from another floor, does not count);
d  fades out and can end without a fade in or a map change;
e  can end with the leader hidden, or a party member left shown, without a map change;
f  hands a puppet to an entity the map does not have (``SetPuppet``),
g  asks ``ChangeMap`` for an arrival point the target map does not have, or
h  changes map out to the world and leaves Exit's and Teleport's return points (a door would empty them),
j  fades out, then changes map with skipFade set and no arrival script that fades in: the screen can stay black
   (every FF1 PR skipFade ChangeMap names an arrival script that runs FadeIn),
k  has commands right after a ``ChangeMap`` that no path reaches: ChangeMap ends the script, so they never run
   (a translator slip: FF1 PR puts them in the arrival script, sc_e_0002 / sc_e_0002_1),
i  runs puppets (``SetPuppet``/``ExecPuppet``) and declares no script-local: built that way the warp pads
   stalled at ``ExecPuppet`` in the game; FF1 PR's own scripts copied whole (they keep their ``Name``)
   are left out, as they run as FF1 PR's do.

Each script is walked path by path (``Branch``, ``Jump``, ``Call``/``Return``; a puppet block's commands at its
``ExecPuppet``). Its order of the risky steps (hide, show, fade, map change, flag wait) is compared with an FF1 PR
script's: the one named in a mnemonic comment ``pr: sc_...``, else the PR script of the same kind whose order is
nearest. The same walk over FF1 PR's own scripts is the control: what PR's own scripts trip is listed apart.
A last section lists built commands whose filled operand slots match no FF1 PR use (``soc_event_layouts``).
"""

from __future__ import annotations

import argparse
import difflib
import logging
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import soc_events
from soc_event_audit_data import (
    FLAG_KIND,
    SKIP_FADE,
    arrival_fades_in,
    dead_after_map,
    flag_waits,
    flag_writes,
    map_entities,
    map_ids,
    odd_layouts,
    operands,
    scripts_under,
)
from soc_event_layouts import lines as layout_lines
from soc_event_layouts import unexplained
from soc_modwriter import mod_files

log = logging.getLogger("soc_event_audit")

ROOT = Path(__file__).resolve().parent.parent
MAIN = ROOT.parent.parent if ROOT.parent.name == ".worktrees" else ROOT
PR_EXPORT = MAIN / "games" / "ff1-store" / "export"
LEADER = -1001
MEMBERS = frozenset({-1002, -1003, -1004})
OPAQUE = 255  # ColorFade alpha: the screen covered
MAX_STATES = 20000  # walk states per script (the inns' 150 polls stay far below)
MAX_PUPPET_STEPS = 500
REFERENCE = re.compile(r"\bpr:\s*(sc_\w+)")
KEY_TOKENS = frozenset(
    {
        "hide-leader",
        "show-leader",
        "hide-member",
        "show-member",
        "fade-out",
        "fade-in",
        "map",
        "map-self",
        "wait-flag",
    }
)
RISKS = "abcdefghijk"
PUPPETS = frozenset({"SetPuppet", "ExecPuppet"})
WORLD_MAP = 1
# a door onto the world empties Exit's and Teleport's return points; a script does it with these
CLEARS_RETURN_POINTS = frozenset({"RemoveTelepoCache", "CastTelepo"})
ENDS = frozenset(
    {"Encount", "EncountBoss", "ChangeScript", "CastTelepo", "GoToTitle"}
)  # hand the screen over


@dataclass(frozen=True)
class State:
    pc: int
    stack: tuple[int, ...]
    leader_hidden: bool
    faded: bool
    shown: frozenset[int]
    bound: tuple[
        tuple[int, int], ...
    ]  # (entity, entry) of SetPuppet since the last ExecPuppet
    tint: int = 0  # ColorFade's alpha: the field's own filter, under the screen's fade


@dataclass
class Audit:
    name: str
    map_folder: str
    risks: dict[str, list[str]] = field(default_factory=dict)
    order: list[str] = field(default_factory=list)  # key steps along the longest path
    reference: str = ""
    named: bool = False
    follows: bool | None = None
    reference_order: list[str] = field(default_factory=list)

    def add(self, risk: str, why: str) -> None:
        if why not in self.risks.setdefault(risk, []):
            self.risks[risk].append(why)


def puppet_block(ms: list[dict[str, Any]], entry: int) -> Iterator[dict[str, Any]]:
    for m in ms[entry : entry + MAX_PUPPET_STEPS]:
        if m["mnemonic"] == "Exit":
            return
        yield m


def walk(
    ms: list[dict[str, Any]],
    own_map: int | None,
    audit: Audit,
    waits: set[tuple[int, int]],
    scripts: dict[str, dict[str, Any]],
) -> None:
    """Every path from the entry: risks d and e at each end, a and b on the way, the longest path's key order."""
    todo = [(State(0, (), False, False, frozenset(), ()), [])]
    seen: set[State] = set()
    while todo and len(seen) < MAX_STATES:
        st, order = todo.pop()
        if st in seen or not 0 <= st.pc < len(ms):
            continue
        seen.add(st)
        m = ms[st.pc]
        iv, sv = operands(m)
        op = m["mnemonic"]
        nxt = st.pc + 1
        tint = st.tint
        hidden, faded, shown, bound, stack = (
            st.leader_hidden,
            st.faded,
            st.shown,
            st.bound,
            st.stack,
        )
        steps: list[str] = []
        end = ""
        if op == "SetPuppet":
            bound = (*bound, (iv[1], iv[2]))
        elif op == "ExecPuppet":
            for entity, entry in bound:
                for pm in puppet_block(ms, entry):
                    if pm["mnemonic"] in ("Hide", "Show") and (
                        entity == LEADER or entity in MEMBERS
                    ):
                        who = "leader" if entity == LEADER else "member"
                        steps.append(f"{pm['mnemonic'].lower()}-{who}")
                        if entity == LEADER:
                            hidden = pm["mnemonic"] == "Hide"
                        else:
                            shown = (
                                shown | {entity}
                                if pm["mnemonic"] == "Show"
                                else shown - {entity}
                            )
                    elif pm["mnemonic"] in ("FadeOut", "FadeIn"):
                        steps.append(
                            "fade-out" if pm["mnemonic"] == "FadeOut" else "fade-in"
                        )
                        faded = pm["mnemonic"] == "FadeOut"
            bound = ()
        elif op == "HidePlayer":
            steps.append("hide-leader")
            hidden = True
        elif op in ("FadeOut", "FadeIn"):
            steps.append("fade-out" if op == "FadeOut" else "fade-in")
            faded = op == "FadeOut"
        elif op == "ColorFade":
            tint = iv[3]
            if tint in (0, OPAQUE):
                steps.append("fade-out" if tint else "fade-in")
        elif op == "ChangeMap":
            steps.append("map-self" if iv[0] == own_map else "map")
            # ChangeMap ends the script (Blankings.kExit); the load fades in unless skipFade is set, and an
            # arrival script (sValue) is audited as its own
            end = "map"
            if (
                faded
                and iv[SKIP_FADE] == 1
                and not (sv and arrival_fades_in(sv[0], scripts))
            ):
                audit.add(
                    "j",
                    f"FadeOut, then ChangeMap {iv[0]} point {iv[1]} with skipFade and "
                    + (
                        f"arrival script {sv[0]} with no fade in"
                        if sv
                        else "no arrival script"
                    ),
                )
        elif op in ENDS:
            end = op
        elif op == "Exit":
            end = "exit"
        elif op == "Return":
            if not stack:
                end = "exit"
            else:
                nxt, stack = stack[-1], stack[:-1]
        elif op == "Call":
            stack, nxt = (*stack, nxt), iv[0]
        elif op == "Jump":
            nxt = iv[0]
        elif op == "Branch" and sv[:1] == [FLAG_KIND] and (iv[0], iv[1]) in waits:
            steps.append("wait-flag")
        order = order + [
            s for s in steps if s in KEY_TOKENS and (not order or order[-1] != s)
        ]
        if "hide-leader" in steps:
            audit.add(
                "a", "Hide on the leader -1001" if op == "ExecPuppet" else "HidePlayer"
            )
        if "map-self" in steps:
            audit.add("b", f"ChangeMap {iv[0]} point {iv[1]} (its own map)")
        if end:
            if end == "exit" and faded:
                audit.add("d", f"ends at {st.pc} faded out")
            if tint and (end == "exit" or end == "map"):
                audit.add("d", f"ends at {st.pc} with the field darkened (ColorFade)")
            if end == "exit" and hidden:
                audit.add("e", f"ends at {st.pc} with the leader hidden")
            if end == "exit" and shown:
                audit.add("e", f"ends at {st.pc} with members {sorted(shown)} shown")
            if len(order) > len(audit.order):
                audit.order = order
            continue
        ways = [nxt]
        if op == "Branch":
            ways = [iv[2], nxt]
        elif op == soc_events.BY_FACING:  # one of its four, never the next command
            ways = [iv[slot] for slot in soc_events.TARGET_SLOTS[op]]
        for way in ways:
            todo.append((State(way, stack, hidden, faded, shown, bound, tint), order))


def audit_script(
    name: str,
    folder: str,
    script: dict[str, Any],
    ids: dict[str, int],
    entities: dict[str, tuple[set[int], set[int]]],
    writes: dict[tuple[int, int], set[str]],
    scripts: dict[str, dict[str, Any]] | None = None,
) -> Audit:
    ms = script["Mnemonics"]
    audit = Audit(name, folder)
    waits = flag_waits(ms)
    for (flag, value), bounded in sorted(waits.items()):
        # only another script can end the wait: this one is waiting, and a floor's reset block runs on arrival
        if not writes.get((flag, value), set()) - {name}:
            ends = "ends by itself after its steps" if bounded else "no time limit"
            audit.add("c", f"flag {flag} = {value}: no other script writes it ({ends})")
    walk(ms, ids.get(folder), audit, set(waits), scripts or {})
    for at, op in dead_after_map(ms):
        audit.add("k", f"{op} at {at}, after a ChangeMap: never runs")
    by_id = {v: k for k, v in ids.items()}
    have, _ = entities.get(folder, (set(), set()))
    for m in ms:
        iv, _sv = operands(m)
        if (
            m["mnemonic"] == "SetPuppet"
            and iv[1] > 0
            and folder in entities
            and iv[1] not in have
        ):
            audit.add("f", f"SetPuppet entity {iv[1]} not on {folder}")
        if m["mnemonic"] == "ChangeMap":
            target = by_id.get(iv[0])
            if target in entities and iv[1] not in entities[target][1]:
                audit.add(
                    "g",
                    f"ChangeMap {iv[0]} point {iv[1]}: {target} has no such arrival point",
                )
        if (
            m["mnemonic"] == "ChangeMap"
            and iv[0] == WORLD_MAP != ids.get(folder)
            and not any(x["mnemonic"] in CLEARS_RETURN_POINTS for x in ms)
        ):
            audit.add(
                "h",
                f"ChangeMap {iv[0]} point {iv[1]}: out to the world, return points kept",
            )
        named = REFERENCE.search(m.get("comment", "") or "")
        if named and not audit.reference:
            audit.reference, audit.named = named.group(1), True
    return audit


def pick_reference(audit: Audit, pr: dict[str, Audit]) -> None:
    """The named PR script, else the PR script sharing a risk of kind a, b or c whose order is nearest."""
    if not audit.named:
        kinds = set(audit.risks) & set("abd")
        pool = [a for a in pr.values() if set(a.risks) & kinds]
        if (
            "c" in audit.risks
        ):  # FF1 PR's own scripts never wait on a flag: compare the rest of the order
            pool += [a for a in pr.values() if a.order]
        mine = without_waits(audit.order)
        best = max(
            pool,
            key=lambda a: difflib.SequenceMatcher(None, a.order, mine).ratio(),
            default=None,
        )
        audit.reference = best.name if best and mine else ""
    ref = pr.get(audit.reference)
    if ref is not None:
        audit.reference_order = ref.order
        audit.follows = without_waits(ref.order) == without_waits(audit.order)


def lacks_puppet_local(script: dict[str, Any]) -> bool:
    """A built script that runs puppets and declares no script-local, unless it is FF1 PR's own."""
    if str(script.get("Name", "")).startswith("sc_"):
        return False
    runs = any(m["mnemonic"] in PUPPETS for m in script.get("Mnemonics", []))
    return runs and not script.get("ScriptLocal")


def without_waits(order: list[str]) -> list[str]:
    """The order with the flag waits left out (FF1 PR has none), repeats merged."""
    out: list[str] = []
    for step in order:
        if step != "wait-flag" and (not out or out[-1] != step):
            out.append(step)
    return out


def run(mod: Path, pr_export: Path) -> tuple[list[Audit], list[Audit]]:
    """(built scripts with a risk, FF1 PR's own scripts with a risk: the control)."""
    ids = map_ids(pr_export, mod)
    entities = map_entities(pr_export, mod)
    built = list(scripts_under(mod))
    own = list(scripts_under(pr_export))
    writes = flag_writes([(n, s) for n, _, s in built] + [(n, s) for n, _, s in own])
    scripts = {n: s for n, _, s in own} | {n: s for n, _, s in built}
    pr = {n: audit_script(n, f, s, ids, entities, writes, scripts) for n, f, s in own}
    found = []
    for name, folder, script in built:
        audit = audit_script(name, folder, script, ids, entities, writes, scripts)
        if lacks_puppet_local(script):
            audit.add("i", "runs puppets with no script-local declared")
        if audit.risks:
            pick_reference(audit, pr)
            found.append(audit)
    return found, [a for a in pr.values() if a.risks]


def report(found: list[Audit], control: list[Audit]) -> list[str]:
    lines = [
        f"# Built scripts with a hang risk: {len(found)} (test these first in the game)",
        "",
    ]
    for risk in RISKS:
        n = sum(risk in a.risks for a in found)
        pr_n = sum(risk in a.risks for a in control)
        lines.append(f"{risk}: {n} built, {pr_n} of FF1 PR's own")
    lines.append("")
    lines.append(
        "Order: hide/show leader or member, fade-out/in, map (map-self: its own map), wait-flag; the longest path."
    )
    lines.append("")
    for a in sorted(found, key=lambda a: (-len(set(a.risks) & set("abcefgj")), a.name)):
        follows = {
            True: "follows its order",
            False: "DIFFERS",
            None: "no FF1 PR script of this kind",
        }[a.follows]
        how = "named" if a.named else "nearest"
        lines.append(f"## {a.name} ({a.map_folder}): {''.join(sorted(a.risks))}")
        for risk, whys in sorted(a.risks.items()):
            lines.extend(f"- {risk}: {w}" for w in whys)
        lines.append(f"- order: {' > '.join(a.order) or '-'}")
        lines.append(
            f"- FF1 PR ({how}): {a.reference}: {' > '.join(a.reference_order) or '-'}; {follows}"
        )
        lines.append("")
    lines.append("# FF1 PR's own scripts with the same marks (control)")
    lines.extend(
        f"- {a.name}: {''.join(sorted(a.risks))}"
        for a in sorted(control, key=lambda a: a.name)
    )
    return lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument(
        "mod", type=mod_files, help="a Soul of Chaos build (soc_build.py --out)"
    )
    ap.add_argument("--pr", type=Path, default=PR_EXPORT, help="FF1 PR's own export")
    ap.add_argument("-o", "--out", type=Path)
    ap.add_argument(
        "--strict",
        action="store_true",
        help="exit 1 when an operand layout is unexplained",
    )
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    found, control = run(args.mod, args.pr)
    layouts = odd_layouts(
        [(n, s) for n, _, s in scripts_under(args.mod)],
        [s for _, _, s in scripts_under(args.pr)],
    )
    text = "\n".join([*report(found, control), "", *layout_lines(layouts)]) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        log.info("%d scripts with a risk -> %s", len(found), args.out)
    else:
        sys.stdout.write(text)
    odd = unexplained(layouts)
    if args.strict and odd:
        log.error("%d operand layouts are unexplained", len(odd))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
