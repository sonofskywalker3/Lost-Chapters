"""The event audit's operand-layout section (``soc_event_audit.py``): built commands whose filled operand slots
match no use of the same command in FF1 PR's own scripts. C7's silent jingle was one (MsgFunfare's song in
operand 0, FF1 PR's in operand 2), invisible to every comparison of commands by name.

Each layout found is either explained below (read in the decompile or the plugin, with the reason) or listed as
unexplained: an unexplained layout is a fault until someone reads what the slot does, and fails the
audit's ``--strict``."""

from __future__ import annotations

from soc_event_audit_data import OddLayout

# (mnemonic, OddLayout.key) -> why the layout is right, or the known fault it is
EXPLAINED = {
    (
        "Calc",
        "-i1",
    ): "the value assigned is 0 (soc_events.clear_flag); FF1 PR's own Calcs only ever assign 1",
    (
        "SetPos",
        "slots i1 i2 i3 i4",
    ): "iValues[1] -1: one cell above the entity (soc_event_kinds.ABOVE, the "
    "balloon); SetPos adds iValues[0]/[1] to the target's place (rva 0x97D5C0)",
    (
        "SetPos",
        "slots i3 i4",
    ): "onto the leader's cell on the member's own layer (soc_inn_scene.BESIDE_LEADER): with iValues[2] 0 "
    "MoveEntityLayerWithWorldPosition (rva 0x9791B0) places it and returns before it sets a layer; FF1 PR's "
    "inns place their members with layer 0 too, by cell",
    (
        "SetPos",
        "slots i0",
    ): "off the map, x -3 y 0 (soc_event_kinds.OFF_MAP_CELL); mode 0 (rva 0x97D5C0)",
    (
        "BranchByPlayerDirection",
        "+no FF1 PR use",
    ): "its four targets as the code reads them (rva 0x8BE6E0)",
    (
        "ChangeScript",
        "-i0",
    ): "iValues[0] is Integrator.ChangeScript's tbr, false by default (dump.cs); FF1 PR's one use sets it",
    (
        "Encount",
        "+s1",
    ): "sValues[1] is a plugin mark (Visits.cs DrawMark, FloorBattleMark); the game's "
    "Encount reads sValues[0] only (rva 0x8C9030)",
    (
        "ChangeMap",
        "slots i0 i1 i3",
    ): "go on (iValues[3] 1) with no arrival script: FF1 PR's go-on changes "
    "all name one (sc_e_0002); open, C106",
}


def lines(found: list[OddLayout]) -> list[str]:
    out = [
        f"# Operand layouts FF1 PR's own scripts never use: {len(found)}",
        "",
        "+slot: filled here, empty in every FF1 PR use; -slot: empty here, filled in every FF1 PR use.",
        "",
    ]
    for o in found:
        why = EXPLAINED.get((o.mnemonic, o.key))
        mark = f"explained: {why}" if why else "UNEXPLAINED"
        ints = list(o.example.get("iValues", []))[:6]
        strings = [s for s in o.example.get("sValues", []) if s]
        out.append(
            f"- {o.mnemonic} {o.key}: {o.count} in {len(o.scripts)} scripts "
            f"(e.g. {min(o.scripts)}: {ints} {strings}); {mark}"
        )
    return out


def unexplained(found: list[OddLayout]) -> list[OddLayout]:
    return [o for o in found if (o.mnemonic, o.key) not in EXPLAINED]
