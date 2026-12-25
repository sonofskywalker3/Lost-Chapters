"""What the event audit (soc_event_audit.py) reads: built and FF1 PR scripts, map ids, the entities and arrival
points of each map, and which flags scripts write or wait on."""

from __future__ import annotations

import csv
import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import soc_events

MAP_CSV = Path("master/Assets/GameAssets/Serial/Data/Master/map.csv")
SCRIPT_GLOB = "**/Res/Map/*/*/sc_*.json"
FLAG_KIND = "ScenarioFlag1"
ASSIGN, EQUALS = "←", "＝"
POINT_IN = 0  # entity object_type of an arrival point


def operands(m: dict[str, Any]) -> tuple[list[int], list[str]]:
    o = m.get("operands", {})
    return list(o.get("iValues", [])) + [0] * 8, [s for s in o.get("sValues", []) if s]


def scripts_under(root: Path) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """(script name, map folder, script) for every event script under a build or export."""
    for path in sorted(root.glob(SCRIPT_GLOB)):
        yield path.stem, path.parent.name, json.loads(path.read_text(encoding="utf-8"))


def map_ids(*roots: Path) -> dict[str, int]:
    """Map folder name -> map id, later roots' map.csv rows over earlier ones'."""
    ids: dict[str, int] = {}
    for root in roots:
        table = root / MAP_CSV
        if table.is_file():
            with table.open(encoding="utf-8") as f:
                ids.update({r["map_name"]: int(r["id"]) for r in csv.DictReader(f)})
    return ids


def map_entities(*roots: Path) -> dict[str, tuple[set[int], set[int]]]:
    """Map folder -> (entity ids, arrival point ids) over every entity file of the folder, later roots first."""
    out: dict[str, tuple[set[int], set[int]]] = {}
    for root in roots:
        folders = {p.parent for p in root.glob("**/Res/Map/*/*/entity_default.json")}
        for folder in folders:
            entities: set[int] = set()
            points: set[int] = set()
            for path in folder.glob("*.json"):
                data = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(data, dict) or "layers" not in data:
                    continue
                for obj in (
                    o for layer in data["layers"] for o in layer.get("objects", [])
                ):
                    props = {p["name"]: p["value"] for p in obj.get("properties", [])}
                    if "entity_id" in props:
                        entities.add(props["entity_id"])
                    if props.get("object_type") == POINT_IN and "object_id" in props:
                        points.add(props["object_id"])
            out[folder.name] = (entities, points)
    return out


def floor_reset_span(ms: list[dict[str, Any]]) -> range:
    """The floor-mark reset block of a map script (``soc_events.floor_mark_body``): flag Branches that all go to
    the Nop after a Jump, and the Jump past the block. It runs only on arrival from another floor, so its writes
    cannot end a wait on this floor. Empty when the script has none."""
    for j, m in enumerate(ms):
        if m["mnemonic"] != "Jump" or j == 0:
            continue
        target = operands(m)[0][0]
        heads = []
        for b in range(j - 1, -1, -1):
            iv, sv = operands(ms[b])
            if ms[b]["mnemonic"] != "Branch" or sv[:2] != [FLAG_KIND, EQUALS]:
                break
            heads.append(iv[2])
        if heads and set(heads) == {j + 1} and target > j + 1:
            return range(j + 1, target)
    return range(0)


def flag_writes(
    scripts: list[tuple[str, dict[str, Any]]],
) -> dict[tuple[int, int], set[str]]:
    """(flag, value) -> the scripts that write it: SetFlag (to 1) and Calc ScenarioFlag1 <- imm. Writes in a
    floor-mark reset block are left out (they run only on arriving from another floor)."""
    writes: dict[tuple[int, int], set[str]] = {}
    for name, script in scripts:
        ms = script["Mnemonics"]
        reset = floor_reset_span(ms)
        for i, m in enumerate(ms):
            if i in reset:
                continue
            iv, sv = operands(m)
            if m["mnemonic"] == "SetFlag" and sv[:1] == [FLAG_KIND]:
                writes.setdefault((iv[0], 1), set()).add(name)
            elif m["mnemonic"] == "Calc" and sv[:2] == [FLAG_KIND, ASSIGN]:
                writes.setdefault((iv[0], iv[1]), set()).add(name)
    return writes


def flag_waits(ms: list[dict[str, Any]]) -> dict[tuple[int, int], bool]:
    """(flag, value the wait ends on) -> bounded, for each poll: the same flag Branch two or more times with a Wait
    between (bounded), or a Jump back over a Branch on it (unbounded)."""
    waits: dict[tuple[int, int], bool] = {}
    branches = {}
    for i, m in enumerate(ms):
        iv, sv = operands(m)
        if m["mnemonic"] == "Branch" and sv[:2] == [FLAG_KIND, EQUALS]:
            key = (iv[0], iv[1])
            prev = branches.get(key)
            if prev is not None and any(
                ms[j]["mnemonic"] == "Wait" for j in range(prev + 1, i)
            ):
                waits.setdefault(key, True)
            branches[key] = i
        elif m["mnemonic"] == "Jump" and iv[0] <= i:
            for key, at in branches.items():
                if iv[0] <= at < i:
                    waits[key] = False
    return waits


SLOT_KINDS = (("i", "iValues"), ("r", "rValues"), ("s", "sValues"))


def layout(m: dict[str, Any]) -> frozenset[str]:
    """The operand slots a command fills: ``i2`` for a non-zero iValues[2], ``s0`` for a non-empty sValues[0]."""
    o = m.get("operands", {})
    return frozenset(
        f"{k}{n}" for k, key in SLOT_KINDS for n, v in enumerate(o.get(key, [])) if v
    )


@dataclass
class OddLayout:
    """Built commands of one mnemonic whose filled slots match no use of it in FF1 PR's own scripts."""

    mnemonic: str
    extra: tuple[str, ...]  # filled here, empty in every FF1 PR use
    missing: tuple[str, ...]  # empty here, filled in every FF1 PR use
    filled: tuple[
        str, ...
    ] = ()  # this layout's slots (each used by FF1 PR, never together)
    count: int = 0
    scripts: set[str] = field(default_factory=set)
    example: dict[str, Any] = field(default_factory=dict)

    @property
    def key(self) -> str:
        odd = [*(f"+{s}" for s in self.extra), *(f"-{s}" for s in self.missing)]
        return " ".join(odd) or "slots " + " ".join(self.filled)


def odd_layouts(
    built: list[tuple[str, dict[str, Any]]], own: list[dict[str, Any]]
) -> list[OddLayout]:
    """Every built command whose layout no FF1 PR use of the same mnemonic has (MsgFunfare's song in operand 0
    where all 19 of FF1 PR's have it in operand 2). FF1 PR's own scripts copied whole (``Name`` sc_...) are skipped."""
    pr: dict[str, set[frozenset[str]]] = {}
    for script in own:
        for m in script["Mnemonics"]:
            pr.setdefault(m["mnemonic"], set()).add(layout(m))
    found: dict[tuple[str, str], OddLayout] = {}
    for name, script in built:
        if str(script.get("Name", "")).startswith("sc_"):
            continue
        for m in script["Mnemonics"]:
            mine, uses = layout(m), pr.get(m["mnemonic"], set())
            if mine in uses:
                continue
            ever = frozenset().union(*uses) if uses else frozenset()
            always = frozenset.intersection(*uses) if uses else frozenset()
            odd = OddLayout(
                m["mnemonic"],
                tuple(sorted(mine - ever)),
                tuple(sorted(always - mine)),
                tuple(sorted(mine)),
            )
            if not uses:
                odd.extra = ("no FF1 PR use",)
            entry = found.setdefault((odd.mnemonic, odd.key), odd)
            entry.count += 1
            entry.scripts.add(name)
            entry.example = entry.example or m.get("operands", {})
    return sorted(found.values(), key=lambda o: (-o.count, o.mnemonic))


# FF1 PR's ChangeMap (decompile External.Misc$$ChangeMap, Store 1.2.1.0): iValues = map, point, view type,
# skipFade, skipBgm; sValues[0] the arrival script. It returns Core.Blankings.kExit: the script ends there.
SKIP_FADE = 3
HARMLESS_AFTER_MAP = frozenset(
    {"Exit", "Nop"}
)  # FF1 PR itself ends `FadeOut, ChangeMap, Exit` (sc_e_0006_1)


def jump_targets(ms: list[dict[str, Any]]) -> set[int]:
    """Every command index another command can send the script to."""
    out: set[int] = set()
    for m in ms:
        iv, _ = operands(m)
        slots = soc_events.TARGET_SLOTS.get(m["mnemonic"], ())
        out.update(iv[slot] for slot in slots if len(iv) > slot)
    return out


def dead_after_map(ms: list[dict[str, Any]]) -> list[tuple[int, str]]:
    """(index, mnemonic) of commands right after a ChangeMap that no path reaches: ChangeMap ends the
    script, so they never run (a translator slip; FF1 PR moves them into the arrival script)."""
    targets = jump_targets(ms)
    out: list[tuple[int, str]] = []
    for i, m in enumerate(ms):
        if m["mnemonic"] != "ChangeMap":
            continue
        k = i + 1
        while k < len(ms) and k not in targets and ms[k]["mnemonic"] != "Nop":
            if ms[k]["mnemonic"] not in HARMLESS_AFTER_MAP:
                out.append((k, ms[k]["mnemonic"]))
            if ms[k]["mnemonic"] in ("Exit", "Return", "Jump"):
                break
            k += 1
    return out


def arrival_fades_in(name: str, scripts: dict[str, dict[str, Any]]) -> bool:
    """The arrival script exists and has a fade in of its own (ColorFade clears only the field's
    own filter, never the screen's fade)."""
    script = scripts.get(name)
    if script is None:
        return False
    return any(m["mnemonic"] == "FadeIn" for m in script.get("Mnemonics", []))
