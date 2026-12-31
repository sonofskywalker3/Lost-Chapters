"""Compare how a built Soul of Chaos opens its four dungeons, and what it did to FF1 PR's own scripts, with the originals.

    uv run python scripts/soc_locks_cmp.py <mod> --gba <the ROM's extract> --rom <ROM> --export <FF1 PR's export>

Doors: in the ROM each dungeon's entrance loses its statue and its two blocks once a fiend's flag is set (the map's
start-up). Which fiend sets a flag in the ROM is read from the battle in the event that sets it; which flag FF1 PR
gives that fiend is read from FF1 PR's own script after the same fiend's battle, in its export. The built entrance
must put its lock on the map until that flag is set, and only until then.

FF1 PR's own scripts: every script of the base game's that the mod ships a copy of still has all of its commands, in
their order (only the addresses of jumps may move), so what it set and showed it sets and shows still. What the mod
adds may only send the party to the entrance's scene.

Exit 1 when one differs, or when there is nothing to compare.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import soc_tally
from legacy.common.binary import Rom
from legacy.ff1 import battles, events
from legacy.ff1.regions import open_rom
from soc_languages_events import Original
from soc_languages_keys import MAPS_FROM
from soc_tally import Result, Tally, read

STORY = "ScenarioFlag1"
LOCK = "ev_soc_lock"
OWN = "sc_soc_"  # the mod's own scripts; sc_map_<added map> are its own too, and in no export
# commands with the address of another command: which of their numbers it is
ADDRESS = {"Jump": 0, "Call": 0, "Branch": 2, "SetPuppet": 2}
BY_FACING = "BranchByPlayerDirection"  # all its numbers are addresses
# what a copy may have more than the original: the way to the entrance's scene
MAY_ADD = frozenset({"FadeOut", "ChangeMap"})

# the ROM's events of the fiends' battles in their shrines
FIEND_EVENTS = (0x13B3, 0x13A8, 0x13A3, 0x13BB)
# The fiends by their numbers among Dawn of Souls' monsters, and FF1 PR's script after each one's battle (the
# scripts' own scene: earth, fire, water, wind). The ROM has two of each: in his shrine, and in the past.
FIENDS = {
    119: ("Lich", "sc_e_0021_2"),
    121: ("Marilith", "sc_e_0023_2"),
    123: ("Kraken", "sc_e_0036_2"),
    125: ("Tiamat", "sc_e_0037_2"),
}

Script = list[dict[str, Any]]


def numbers(c: dict[str, Any]) -> list[int]:
    return (c.get("operands") or {}).get("iValues") or []


def words(c: dict[str, Any]) -> list[str]:
    return (c.get("operands") or {}).get("sValues") or []


def bare(c: dict[str, Any]) -> tuple[Any, ...]:
    """A command without the addresses in it."""
    given = c.get("operands") or {}
    ints = list(given.get("iValues") or [])
    if c["mnemonic"] == BY_FACING:
        ints = []
    elif (at := ADDRESS.get(c["mnemonic"])) is not None and at < len(ints):
        ints[at] = 0
    return (
        c["mnemonic"],
        tuple(ints),
        tuple(given.get("rValues") or []),
        tuple(given.get("sValues") or []),
    )


def lost_and_added(own: Script, copy: Script) -> tuple[list[str], list[str]]:
    """The original's commands a copy has lost, and the ones it has more, in words. The copy is walked once: a command
    that is not the original's next one is an added one, unless the original's never turns up."""
    lost, added, at = [], [], 0
    bares = [bare(c) for c in copy]
    for n, c in enumerate(own):
        want = bare(c)
        found = next((k for k in range(at, len(bares)) if bares[k] == want), None)
        if found is None:
            lost.append(f"command {n}: {said(c)}")
            continue
        added += [said(c) for c in copy[at:found]]
        at = found + 1
    return lost, added + [said(c) for c in copy[at:]]


def leads(c: dict[str, Any]) -> list[int]:
    """The addresses it can go to: each is the command before the one that runs next."""
    if c["mnemonic"] == BY_FACING:
        return numbers(c)
    at = ADDRESS.get(c["mnemonic"])
    return [] if at is None else numbers(c)[at : at + 1]


def led_astray(own: Script, copy: Script) -> list[str]:
    """The jumps of a copy that lost nothing which lead elsewhere than the original's: to its same command, or to
    what was added right before that."""
    at, bares = [-1], [bare(c) for c in copy]
    for c in own:
        at.append(bares.index(bare(c), at[-1] + 1))
    at.append(len(copy))  # past the end
    out = []
    for n, c in enumerate(own):
        there = leads(copy[at[n + 1]])
        for k, to in enumerate(leads(c)):
            if not -1 <= to < len(own):
                right = there[k] == to
            else:
                right = at[to + 1] <= there[k] < at[to + 2]
            if not right:
                out.append(f"command {n}: {said(c)} leads to {there[k]}")
    return out


def said(c: dict[str, Any]) -> str:
    given = [*numbers(c)[:4], *(w for w in words(c) if w)]
    return " ".join(map(str, (c["mnemonic"], *given)))


def sets_flags(script: Script) -> list[int]:
    return [
        numbers(c)[0]
        for c in script
        if c["mnemonic"] == "SetFlag" and words(c)[0] == STORY
    ]


def locked_until(script: Script) -> list[tuple[int, int]]:
    """The flag and the value of it at which a map script passes over its lock's set."""
    out = []
    for n, c in enumerate(script):
        if c["mnemonic"] == "SetEntities" and words(c)[0] == LOCK:
            before = script[n - 1]
            if before["mnemonic"] == "Branch" and words(before)[0] == STORY:
                out.append((numbers(before)[0], numbers(before)[1]))
            else:
                out.append((-1, 0))  # asks for nothing
    return out


def fiends_by_flag(rom: Rom) -> dict[int, set[int]]:
    """The story flags the ROM's events after a fiend's battle set, and the fiends fought there."""
    out: dict[int, set[int]] = {}
    for number in FIEND_EVENTS:
        at = events.event_offset(rom, number)
        if at is None:
            continue
        commands = events.script_json(rom, f"{number:x}", at)["commands"]
        fought = {
            group["monster"]
            for formation in events.formations_in(
                commands, battles.read_event_battles(rom)
            )
            for group in battles.read_formation(rom, formation)["groups"]
        }
        for c in commands:
            if c["op"] == "set_flag" and c["bank"] == "main" and c["mode"] == 0:
                out.setdefault(c["flag"], set()).update(fought & FIENDS.keys())
    return out


def door_faults(
    mod: Path, gba: Path, rom: Path, base: dict[str, Path], tally: Tally
) -> None:
    flags_of = fiends_by_flag(open_rom(rom))
    folders = {p.parent for p in mod.rglob(f"{LOCK}.json")}
    built = {f.name: f for f in folders}
    names = {
        r["map_name"]: int(r["id"]) - MAPS_FROM for r in soc_tally.table(mod, "map.csv")
    }
    entrances = [
        m["id"]
        for m in Original(gba).maps()
        if any(
            c["op"] == "remove_all"
            for c in soc_tally.commands(gba, f"map_init_{m['id']:02x}")
        )
    ]
    for number in entrances:
        where = f"map {number:02x}'s door"
        start = soc_tally.commands(gba, f"map_init_{number:02x}")
        flag = next(c["flag"] for c in start if c["op"] == "check_flag")
        fiends = flags_of.get(flag, set())
        if len(fiends) != 1:
            tally.wrong(where, f"the ROM's flag {flag} is of {len(fiends)} fiends")
            continue
        name, script = FIENDS[fiends.pop()]
        flags = sets_flags(read(base[script])["Mnemonics"])
        if len(flags) != 1:
            tally.wrong(where, f"FF1 PR's {script} sets {len(flags)} flags")
            continue
        folder = next((f for n, f in built.items() if names.get(n) == number), None)
        if folder is None:
            tally.wrong(where, "has no lock")
            continue
        code = read(folder / f"sc_{folder.name.lower()}.json")["Mnemonics"]
        what = f"opens once ({name}'s flag is) set"
        tally.hold("dungeon doors", where, locked_until(code), [(flags[0], 1)], what)


def copy_faults(mod: Path, base: dict[str, Path], tally: Tally) -> None:
    for path in sorted(mod.rglob("sc_*.json")):
        if path.stem.startswith(OWN) or path.stem not in base:
            continue
        own, copy = (read(p)["Mnemonics"] for p in (base[path.stem], path))
        lost, added = lost_and_added(own, copy)
        where = f"{path.parent.name}/{path.stem}"
        tally.hold("scripts of FF1 PR's", where, lost, [], "has lost")
        if not lost:
            astray = led_astray(own, copy)
            tally.hold("where their jumps lead", where, astray, [], "goes elsewhere")
        more = [c for c in added if c.split()[0] not in MAY_ADD]
        tally.hold("scripts of FF1 PR's", where, more, [], "has more")
        tally.compared["commands of theirs"] += len(own)
        flags = [sets_flags(c) for c in (copy, own)]
        tally.hold("flags they set", where, *flags, "sets the flags")


def compare(mod: Path, gba: Path, rom: Path, export: Path) -> Result:
    tally = Tally(
        *("dungeon doors", "scripts of FF1 PR's", "commands of theirs"),
        *("flags they set", "where their jumps lead"),
    )
    base = {p.stem: p for p in export.rglob("sc_*.json")}
    door_faults(mod, gba, rom, base, tally)
    copy_faults(mod, base, tally)
    return tally.result()


def main(argv: list[str] | None = None) -> int:
    return soc_tally.run(compare, __doc__, ("gba", "rom", "export"), argv)


if __name__ == "__main__":
    sys.exit(main())
