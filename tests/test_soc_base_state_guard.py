"""Safety rule: the Soul of Chaos plugin never writes FF1 PR's own save state.

Every flag or variable the plugin writes goes through ``ModStorage.Set``, which refuses FF1 PR's
own bits (``Core/BaseState.cs``: scenario 0-49 and 901-927, treasure 0-255, 500-520, 757, 761, 764,
variables 0-2 and 4-6). The only code that may write those is ``ModStorage.RepairBase``: it puts back
the player's own values in a save an older build changed, and only ``Migration.cs`` (the flag
layout before 2026-11-30) and ``Vehicles.cs`` (a small-world stay saved by a build before 2026-12-01) call it.
A data-driven index cannot be read from the source, so the scan checks the route and the refusal
is checked at run time.
"""

from __future__ import annotations

import re
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "plugins" / "SoulOfChaos"
STORAGE_FILE = "ModStorage.cs"
REPAIR_CALLERS = frozenset({"Migration.cs", "Vehicles.cs", STORAGE_FILE})
# a write on FF1 PR's DataStorage: Set / Add / Reset ... with a category, or a raw Set(category, ...)
CATEGORY_WRITE = re.compile(
    r"\.(?:Set|Add|Sub|Reset|Clear|Increment)\w*\(\s*(?:Last\.Interpreter\.)?DataStorage\.Category\."
)
RAW_WRITE = re.compile(r"\bstorage\.Set\(\s*category\b")
REPAIR_CALL = re.compile(r"\bRepairBase\(")
# the vehicles' ownership: FF1 PR's own OwnedTransportationData flag setter
OWNERSHIP_WRITE = re.compile(
    r"\bSetDataStorageFlag\(|\bSetFlag\(\s*\w+\s*,\s*(?:true|false)\)"
)


def sources() -> dict[str, str]:
    return {
        str(p.relative_to(PLUGIN)).replace("\\", "/"): p.read_text(encoding="utf-8")
        for p in sorted(PLUGIN.rglob("*.cs"))
        if "obj" not in p.parts and "bin" not in p.parts
    }


def test_only_mod_storage_writes_the_save_and_only_named_code_repairs_base_state() -> (
    None
):
    src = sources()
    bad = [
        f"{name}:{text.count(chr(10), 0, m.start()) + 1}: {m.group(0)}"
        for name, text in src.items()
        if name != STORAGE_FILE
        for pattern in (CATEGORY_WRITE, OWNERSHIP_WRITE)
        for m in pattern.finditer(text)
    ]
    bad += [
        f"{name}: calls RepairBase"
        for name, text in src.items()
        if REPAIR_CALL.search(text) and Path(name).name not in REPAIR_CALLERS
    ]
    assert not bad, "writes outside ModStorage / RepairBase:\n" + "\n".join(bad)
    storage = src.get(STORAGE_FILE, "")
    # two raw writes: Set's (after BaseState refuses FF1 PR's bits) and RepairBase's
    assert len(RAW_WRITE.findall(storage)) == 2, (
        "ModStorage.cs must hold exactly two raw writes"
    )
    assert "BaseState.IsBase(" in storage


def test_every_part_that_runs_each_frame_waits_while_a_file_loads() -> None:
    """While a file loads, the flags are already the file's and the map number still the old one (Loading.cs)."""
    ticks = re.compile(
        r"typeof\(FieldMap\), nameof\(FieldMap\.LateUpdate\)\),\s*postfix: new HarmonyMethod\(typeof\(\w+\), nameof\((\w+)\)"
    )
    waits = "static void {}\\([^)]*\\)\\s*\\{{\\s*if \\(Loading\\.Now\\b"
    found = [
        (name, m[1], text)
        for name, text in sources().items()
        for m in ticks.finditer(text)
    ]
    assert len(found) >= 13
    late = [
        f"{name}: {tick}"
        for name, tick, text in found
        if not re.search(waits.format(tick), text)
    ]
    assert late == ["Clouds.cs: Tick"]  # draws its clouds, reads nothing of the save
