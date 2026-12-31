"""Holds what each built script does to the ROM's event it was built from.

uv run python scripts/soc_deeds_cmp.py <the built mod> --gba <the ROM's extract> --rom <the ROM>
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path

import soc_languages_keys as keys
from legacy.ff1.regions import open_rom
from soc_deeds import (
    WRONG,
    Deed,
    Facts,
    TooManyWays,
    Var,
    World,
    differ,
    told,
    ways,
)
from soc_deeds_fiends import fiend_faults
from soc_deeds_mod import FLAGS, Built, ModScript
from soc_deeds_place import Place, flag, var
from soc_deeds_rom import RomEvent
from soc_deeds_tables import ModTables, RomTables, Way
from soc_deeds_who import who_faults

LOG = logging.getLogger("soc_deeds_cmp")
Fault = tuple[str, str]
Part = Callable[..., Iterator[Fault]]  # what holds one script to its event

AT_A_CELL = re.compile(r"^sc_soc_ev_[0-9a-f]{4}_[0-9a-f]{2}(?:_k\d+)?_(\d+)_(\d+)$")
AT_A_PERSON = re.compile(r"_at_n(\d\d)$")
BOSS = re.compile(r"^sc_soc_boss_(\d\d)$")
BEAVER_EVENT = 0x2346
OWN_SCRIPT, SCRIPT_TABLE = "sc_soc_", "script.csv"
DEAL = "sc_soc_deal_"  # held to the ROM by who_faults


def built_of(rom: RomTables, mod: ModTables) -> Built:
    marks = {}
    for n, (_, event) in enumerate(rom.original.boss_places()):
        sets = [c for c in rom.original.event(event) if c["op"] == "set_flag"]
        if sets:
            marks[n] = var(sets[0]["bank"], sets[0]["flag"])
    return Built(
        script=mod.script,
        line=mod.line,
        battle=mod.battle,
        content=mod.content,
        price=mod.price,
        arrival=mod.arrival,
        priced=rom.priced,
        bosses=marks,
    )


def stairs_flags(mod: ModTables, number: int) -> tuple[Var, ...]:
    """What draws a floor's hidden stairs, where that is not a flag of the stairs' own."""
    for one in mod.visits.get("task_stairs", []):
        if one["map"] == number + keys.MAPS_FROM:
            flags = tuple(FLAGS[n] for n in one["flags"])
            return () if ("stairs",) in flags else flags
    return ()


def cells_of(rom: RomTables, number: int, event: int) -> list[tuple[int, int]]:
    """Where a map's floor runs an event."""
    return [
        (t["x"], t["y"])
        for t in rom.maps[number]["triggers"]
        if t["kind"] == "event" and t["event"] == event
    ]


def way_of(place: Place, ways_on: list[Way]) -> Callable[[World], Deed]:
    def leads(world: World) -> Deed:
        for way in ways_on:
            if all(flag(place, world, bank, n) for bank, n in way.waits):
                return way.leads
        return WRONG, "no stairs or door is here"

    return leads


def place_of(
    rom: RomTables, number: int, event: int, npc: int | None, trade: int
) -> Place:
    people = rom.maps[number]["npcs"]
    if npc is None:
        own = [n for n, one in enumerate(people) if one["event"] == event]
        npc = own[0] if len(own) == 1 else None
    return Place(
        original=rom.original,
        map=number,
        npc=npc,
        trade=trade,
        battle=rom.battle,
        price=lambda mode: rom.price(number, mode),
        floors=rom.floors,
        beside=rom.beside(number, npc),
        people=len(people),
        formations=rom.event_battles,
        dragons=rom.dungeons["dragon_trial"]["dragon_formations"],
        gives=rom.gives,
        beavers=tuple(
            n for n, one in enumerate(people) if one["event"] == BEAVER_EVENT
        ),
    )


def parted(
    rom: RomTables, built: Built, name: str, event: int, place: Place, given: Facts
) -> Iterator[Fault]:
    """Where a script parts from its event: once, on the first way it does."""
    record = rom.event(event)
    if record is None:
        yield name, f"is built from event {event:04X}, which the ROM has not"
        return

    def theirs(world: World) -> None:
        RomEvent(place, record, world).run()

    def ours(world: World) -> None:
        ModScript(built, name, world).run()

    try:
        for facts, (want, got) in ways(theirs, ours, given=given):
            if said := differ(want, got):
                yield name, f"{said} (event {event:04X}; {told(facts)})"
                return
    except TooManyWays as many:
        yield name, f"event {event:04X} has {many}"


def script_faults(
    rom: RomTables, mod: ModTables, built: Built, part: Part = parted
) -> Iterator[Fault]:
    for name in sorted(mod.paths):
        script = keys.SCRIPT.match(name)
        if script is None or script["family"] != name:
            continue  # the part after a battle is run from the part before it
        event, number = int(script["event"], 16), int(script["map"], 16)
        at = AT_A_PERSON.search(name)
        npc = script["npc"] or (at and at[1])
        place = place_of(
            rom, number, event, int(npc) if npc else None, int(script["config"] or 0)
        )
        cell = AT_A_CELL.match(name)
        cells = [(int(cell[1]), int(cell[2]))] if cell else cells_of(rom, number, event)
        here = replace(built, stairs=stairs_flags(mod, number))
        for at_cell in cells or [None]:
            if at_cell:
                place.cell, place.way = (
                    at_cell,
                    way_of(place, rom.ways(number, at_cell)),
                )
            faults = list(part(rom, here, name, event, place, {}))
            yield from faults
            if faults:
                break


def boss_faults(
    rom: RomTables, mod: ModTables, built: Built, part: Part = parted
) -> Iterator[Fault]:
    bosses = rom.original.boss_places()
    for n, (number, event) in enumerate(bosses):
        place = place_of(rom, number, event, None, 0)
        place.boss = n
        name = f"sc_soc_boss_{n:02d}"
        given = {built.bosses[n]: 0} if n in built.bosses else {}
        yield from part(rom, built, name, event, place, given)
    for name in mod.paths:
        if (boss := BOSS.match(name)) and int(boss[1]) >= len(bosses):
            yield name, "is no boss of the ROM's"


def left_faults(mod: ModTables) -> Iterator[Fault]:
    """The scripts nothing here has run, and those that stand in two files that are not the same."""
    for name in sorted(mod.paths):
        if name not in mod.ran and not name.startswith(DEAL):
            yield name, "is no event's of the ROM's, and nothing leads to it"
    for r in keys.rows(mod.mod, SCRIPT_TABLE):
        name = r["script_name"]
        if name.startswith(OWN_SCRIPT) and name not in mod.paths:
            yield name, f"is script {r['id']}, and is not in the mod"
    for name, paths in mod.unlike.items():
        yield name, f"is not the same in {' and '.join(p.parent.name for p in paths)}"


def compare(mod_dir: Path, gba: Path, rom_path: Path) -> tuple[list[Fault], str]:
    rom = RomTables(gba, open_rom(rom_path))
    mod = ModTables(mod_dir, rom)
    built = built_of(rom, mod)
    faults = [
        *script_faults(rom, mod, built),
        *boss_faults(rom, mod, built),
        *who_faults(rom, mod),
        *fiend_faults(rom, mod),
        *left_faults(mod),
    ]
    if not mod.ran:
        faults.append(("the mod", "has no script of the ROM's: nothing is compared"))
    return faults, f"{len(mod.ran)} scripts"


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("mod", type=Path)
    p.add_argument("--gba", type=Path, required=True)
    p.add_argument("--rom", type=Path, required=True)
    a = p.parse_args(argv)
    faults, said = compare(a.mod, a.gba, a.rom)
    for where, what in faults:
        LOG.error("%s %s", where, what)
    LOG.info("%s: %d faults", said, len(faults))
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main())
