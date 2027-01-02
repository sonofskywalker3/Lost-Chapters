"""What was used in a battle in the game, held to a build and to the plugin (soc_used_cmp, soc_battle_hooks, soc_records).

A file of its own: these checks read the workbench's records, and a copy without the records goes without them.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import soc_battle_hooks
import soc_checks
import soc_records
import soc_used_cmp
from soc_battle_hooks import Hook, Line
from test_soc_content_cmp import _does, _write

# what was used in a battle in the game (soc_used_cmp)

USED = {
    ("item", 20021): "function 10, casts 25",
    ("weapon", 20103): "casts 14, swing 96",
    ("weapon", 20105): 'swing 20000 in {"slash": [255, 8, 0]}',
    ("weapon", 20106): "drain_quarter of 5, swing 0",
    ("armour", 20267): "wears 20002",
    ("ability", 20486): "function 6",
    ("ability", 20491): "function 10, power 20, picture 20001, changed: walk 1e51491a",
    ("borrowed", 6): "by 20137",
    ("touch", 20189): "gives 4",
}


def _battle_things(mod: Path, export: Path) -> None:
    """One of each kind the mod adds, beside what is FF1 PR's own or does nothing in a battle."""
    ours, theirs = mod / "master", soc_used_cmp.Tables(mod, export).master
    function, blow = "battle_function_group_id", "attack_plus"
    picture = "battle_effect_asset_id"
    for table, column, own, added in (
        ("item", function, {31: 56}, {20021: 10, 20036: 0}),
        ("weapon", "trigger_ability_id", {80: 3}, {20103: 14, 20105: 0, 20106: 0}),
        ("armor", "wear_condition_group_id", {9: 0}, {20201: 0, 20267: 20002}),
        ("monster_ai_script", "script_name", {1: "theirs"}, {20137: "ours"}),
    ):
        for folder, rows in ((theirs, own), (ours, added)):
            text = "".join(f"{n},{v}\n" for n, v in rows.items())
            _write(folder / f"{table}.csv", f"id,{column}\n{text}")
    _write(theirs / "ability.csv", f"id,{function},standard_value\n6,39,0\n")
    _write(
        ours / "ability.csv",
        f"id,{function},standard_value,{picture}\n20486,6,0,\n20491,10,20,20001\n",
    )
    _write(theirs / "monster.csv", f"id,script_id,{blow}\n1,1,5\n")
    _write(ours / "monster.csv", f"id,script_id,{blow}\n20137,20137,0\n20189,1,4\n")
    swings = "id,trigger_ability_id,battle_effect_asset_id\n"
    swings += "20103,14,96\n20105,0,20000\n20106,0,0\n"
    _write(ours / "weapon.csv", swings)
    _write(
        mod / "hits.json",
        {"20000": {"colours": {"slash": [255, 8, 0]}}, "20001": {"walk": [1, 2]}},
    )
    for root, name, acts in (
        (export, "theirs", (1,)),
        (mod, "ours", (1, 6, 20491)),
    ):
        script = {"Mnemonics": [_does("Act", *acts)]}
        _write(root / "monster_ai" / soc_used_cmp.AI_DIR / f"{name}.json", script)
    told = {
        "casts": {"20021": 25},
        "gear": {"drain_quarter": [20106], "undead_species": 5},
    }
    _write(mod / "items.json", told)


def test_what_the_mod_adds_to_a_battle(tmp_path: Path) -> None:
    mod, export = tmp_path / "mod", tmp_path / "export"
    _battle_things(mod, export)
    built = soc_used_cmp.Built(mod, export)
    assert built.things() == USED
    assert not built.unread
    by_plugin = {("item", 20021), ("weapon", 20105), ("weapon", 20106)}
    assert built.plugins == by_plugin | {("ability", 20491)}
    (mod / "monster_ai" / soc_used_cmp.AI_DIR / "ours.json").unlink()
    built = soc_used_cmp.Built(mod, export)
    assert ("borrowed", 6) not in built.things()
    assert [*built.unread] == [20137]


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({}, None),
        ({("ability", 20491): None}, "ability 20491: never seen used"),
        ({("item", 20021): "function 10, casts 26"}, "item 20021: since"),
        ({("touch", 20190): "gives 9"}, "touch 20190: listed, and not in"),
    ],
)
def test_what_was_never_used_in_a_battle_is_named(
    change: dict[Any, Any], said: str | None
) -> None:
    listed = USED | change
    faults, _ = soc_used_cmp.held(USED, {k: v for k, v in listed.items() if v})
    assert [f"{where}: {what}"[: len(said or "")] for where, what in faults] == (
        [said] if said else []
    )


# where the plugin steps into a battle (soc_battle_hooks)

PLUGIN = """
using HarmonyLib; // harmony.Patch(typeof(Commented), "Out")
class Blows {
    const string Url = "http://a"; const string Maker = "ctor";
    void Install(Harmony harmony) {
        var one = AccessTools.Method(typeof(Damage), nameof(Damage.Get), new[] { typeof(int) });
        harmony.Patch(one, prefix: new HarmonyMethod(typeof(Blows), nameof(Before)));
        harmony.Patch(AccessTools.Method(typeof(FieldMap), "LateUpdate"));
        harmony.Patch(AccessTools.PropertyGetter(typeof(Damage), "Get"));
        foreach (var (type, name) in new[] { (typeof(FieldMap), "Run"), (typeof(Script), "Change") })
            harmony.Patch(AccessTools.Method(type, name));
        harmony.Patch(Somewhere(1, 2), null);
        if (typeof(Member).GetField(Maker)?.GetValue(null) is not IntPtr method) return;
        INativeDetour.CreateAndApply(Marshal.ReadIntPtr(method), copy, out original);
    }
}
[HarmonyPatch(typeof(Other), "Run")] class More { }
"""
IN_BATTLE = [
    "Damage.Get|(int)",
    "Damage.Get",
    "FieldMap|Script.Run|Change",
    "? Somewhere(1, 2)",
    "native: Member.ctor",
    "? [HarmonyPatch",
]


def test_every_hook_that_is_not_the_fields_alone_is_found(tmp_path: Path) -> None:
    plugin = tmp_path / "Mine"
    _write(plugin / "Core" / "Blows.cs", PLUGIN)
    _write(plugin / "obj" / "Made.cs", PLUGIN)
    _write(plugin / "Mine.csproj", '<Compile Include="..\\Shared\\**\\*.cs" />')
    _write(tmp_path / "Shared" / "Band.cs", PLUGIN)
    _write(tmp_path / "Other" / "Else.cs", PLUGIN)
    hooks = soc_battle_hooks.in_battle(plugin)
    assert hooks == [Hook(c, t) for c in ("Blows", "Band") for t in IN_BATTLE]


@pytest.mark.parametrize(
    ("line", "said"),
    [
        (Line(("weapon 20103", "item 20021"), ""), None),
        (Line(("every battle",), "the ground"), None),
        (Line(("no battle",), "the menu"), None),
        (Line(("no battle",), ""), "plugin Hits, Effect.Get: says why"),
        (Line((), ""), "plugin Hits, Effect.Get: listed without"),
        (Line(("weapon 9",), ""), "plugin Hits, Effect.Get: not in the build"),
        (None, "plugin Hits, Effect.Get: steps into a battle"),
    ],
)
def test_a_hook_is_tied_to_what_goes_through_it(
    line: Line | None, said: str | None
) -> None:
    hook = Hook("Hits", "Effect.Get")
    lines = {hook: line} if line else {}
    faults, _ = soc_used_cmp.hooked([hook], lines, USED, set())
    faults = [f for f in faults if f[0] != soc_used_cmp.HOOK]  # none compared
    assert [f"{where}: {what}"[: len(said or "")] for where, what in faults] == (
        [said] if said else []
    )


@pytest.mark.parametrize(("acts_on", "faults"), [("no battle", 1), ("every battle", 0)])
def test_what_a_battle_runs_too_is_not_in_no_battle(acts_on: str, faults: int) -> None:
    hook = Hook("Visits", "MessageManager.GetMessage")
    lines = {hook: Line((acts_on,), "a floor's title alone")}
    found, _ = soc_used_cmp.hooked([hook], lines, USED, set())
    assert len([f for f in found if f[0] != soc_used_cmp.HOOK]) == faults


def test_what_the_plugin_makes_a_thing_do_is_on_a_hooks_line() -> None:
    hook, line = Hook("Hits", "Effect.Get"), Line(("weapon 20105",), "")
    plugins = {("weapon", 20105), ("weapon", 20106)}
    faults, _ = soc_used_cmp.hooked([hook], {hook: line}, USED, plugins)
    assert [where for where, _ in faults] == ["weapon 20106"]


def test_a_hook_the_plugin_no_longer_has_is_named() -> None:
    kept, gone = Hook("Hits", "Effect.Get"), Hook("Hits", "Effect.Set")
    line = Line(("weapon 20103",), "")
    faults, _ = soc_used_cmp.hooked([kept], {kept: line, gone: line}, USED, set())
    assert faults == [("plugin Hits, Effect.Set", "listed, and not in the plugin")]


def test_all_that_goes_through_a_battle_needs_a_row_that_shows_it(
    tmp_path: Path,
) -> None:
    acts, menu, seen_too = (Hook("Hits", x) for x in ("A.Get", "B.Get", "C.Get"))
    lines = {acts: Line(("every battle",), "x")}
    lines |= {h: Line(("no battle",), "x") for h in (menu, seen_too)}
    path = tmp_path / "rows.tsv"
    assert soc_used_cmp.shown(path) == {}
    _write(path, "what\trow\nitem 1\tX1\nplugin Hits, C.Get\tX2\nitem 9\tX3\n")
    listed = {("item", 1): "casts 1", ("item", 2): "casts 2"}
    by, stray = soc_used_cmp.rows_named(listed, lines, soc_used_cmp.shown(path))
    assert by == {
        "item 1": "X1",
        "item 2": "",
        "plugin Hits, A.Get": "",
        "plugin Hits, C.Get": "X2",
    }
    assert [what for what, _ in stray] == ["item 9"]


def test_a_row_that_shows_a_thing_exists_and_has_a_verdict(tmp_path: Path) -> None:
    rows = "| X1 | todo | x |\n| X2 | fixed: x1/v.md | x |\n| X3 | todo | x |\n"
    _write(tmp_path / "notes" / "soul-of-chaos-differences.md", rows)
    _write(tmp_path / soc_records.VERDICT.format("x1"), "")
    _write(tmp_path / "x1" / "v.md", "")
    named = {"one": "X1", "two": "X2", "three": "X3", "four": "X4", "five": ""}
    faults = soc_records.unshown(tmp_path, named)
    assert [where for where, _ in faults] == ["three", "four", "five"]
    assert soc_records.unshown(tmp_path / "x1", named)[0][0] == "records"


def test_the_check_is_left_out_where_the_records_are_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(soc_records, "root", lambda: tmp_path)
    assert soc_checks.without_records()
    _write(tmp_path / "notes" / "soul-of-chaos-differences.md", "")
    assert not soc_checks.without_records()
