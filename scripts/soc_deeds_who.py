"""Who runs what, where no event of the ROM's names it, for ``soc_deeds_cmp``: the bosses, and the people whose
events each visit deals out (the ROM's NpcRandInit), and the people a map's start-up puts there. ``soc_things_cmp``
has the steps, and whose script each cell of the maps' own lists runs."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import soc_languages_keys as keys
from soc_deeds_rom import STEPS
from soc_deeds_tables import ModTables, RomTables, read
from soc_languages_walk import Thing

Fault = tuple[str, str]
Cell = tuple[int, int]

PERSON = 6  # an object's type

SCRIPT_TABLE, DEALS = "script.csv", "deals.json"
DEAL_OP = "unknown_74"  # NpcRandInit: which deal
ROBOTS = 2  # the deal of the desert town and its houses: by the visit's trade
ASKS_FOR_PARTS = 0x236E  # its robot who names the trade's two things: not dealt, but another script a trade
TOWN, TOWN_FIRST = 0xC1, 2  # robot_slots' map, and the person its first is
# the houses' two robots' slots, read in the ROM's code (0x08061678): no table of the ROM's holds them
HOUSES = {0x81: (28, 29), 0x82: (30, 31), 0x84: (6, 17), 0x85: (24, 26)}
OF_A_TRADE = "_k"
COPY = "_at_n"  # a script for each it can be dealt to, where its scene moves who speaks


def who_faults(rom: RomTables, mod: ModTables) -> Iterator[Fault]:
    names = {int(r["id"]): r["script_name"] for r in keys.rows(mod.mod, SCRIPT_TABLE)}
    runs: dict[str, list[Thing]] = {}
    for t in mod.things:
        if name := names.get(t.values.get("script_id")):
            runs.setdefault(name, []).append(t)
    yield from _bosses(rom, runs)
    yield from _people(rom, runs)
    path = next(mod.mod.rglob(DEALS), None)
    yield from _deals(rom, mod, runs, read(path) if path else {"maps": {}})


def _stands(runs: dict[str, list[Thing]], name: str, at: set[Any]) -> Iterator[Fault]:
    """A script is run where, and only where, the ROM has who runs it."""
    got = {(t.map, t.cell) for t in runs.get(name, [])}
    if got != at:
        yield name, f"is run at {sorted(got) or 'no place'}, the ROM's at {sorted(at)}"


def _bosses(rom: RomTables, runs: dict[str, list[Thing]]) -> Iterator[Fault]:
    for n, (number, event) in enumerate(rom.original.boss_places()):
        at = {
            (number + keys.MAPS_FROM, (one["x"], one["y"]))
            for one in rom.maps[number]["npcs"]
            if one["event"] == event
        }
        yield from _stands(runs, f"sc_soc_boss_{n:02d}", at)


def stand_at(rom: RomTables, number: int, event: int) -> tuple[set[Cell], set[Cell]]:
    """Where a map of the ROM's has who runs an event: by its list or its start-up, and where the event takes them."""
    people = list(enumerate(rom.maps[number]["npcs"]))
    people += [(c["npc"], c) for c in rom.start_up(number) if c["op"] == "add_npc"]
    first = set()
    # an innkeeper's event is his counter's; the mod gives it to him
    steps = rom.maps[number]["triggers"]
    after = {(t["x"], t["y"]) for t in steps if t.get("event") == event}
    for npc, one in people:
        if one["event"] != event:
            continue
        x, y = one["x"], one["y"]
        first.add((x, y))
        for c in (rom.event(event) or {}).get("commands", []):
            if c["op"] == "move_npc" and c["npc"] == npc:
                dx, dy = STEPS[c["direction"]]
                x, y = x + dx * c["tiles"], y + dy * c["tiles"]
        after.add((x, y))
    return first, after


def _people(rom: RomTables, runs: dict[str, list[Thing]]) -> Iterator[Fault]:
    """Each person who runs an event's script stands where the ROM has one who does, and each of those is there."""
    there: dict[tuple[int, int], set[Cell]] = {}
    for name, things in runs.items():
        script = keys.SCRIPT.match(name)
        if script is None:
            continue
        spot = int(script["map"], 16), int(script["event"], 16)
        there.setdefault(spot, set()).update(
            t.cell for t in things if t.values.get("object_type") == PERSON
        )
    for (number, event), got in sorted(there.items()):
        if not got or number not in rom.maps:
            continue
        first, after = stand_at(rom, number, event)
        if first - got or got - first - after:
            yield (
                f"map {number:02x} event {event:04X}",
                f"is run by people at {sorted(got)}, the ROM's at {sorted(first)}",
            )


def _deals(
    rom: RomTables, mod: ModTables, runs: dict[str, list[Thing]], deals: dict[str, Any]
) -> Iterator[Fault]:
    dealt = {}
    for number in rom.maps:
        for c in rom.start_up(number):
            if c["op"] == DEAL_OP:
                dealt[number] = c["bytes"][0]
    built = {int(number) - keys.MAPS_FROM for number in deals["maps"]}
    if built != set(dealt):
        yield DEALS, f"deals on maps {sorted(built)}, the ROM on {sorted(dealt)}"
    for number in built & set(dealt):
        people = rom.maps[number]["npcs"]
        entry = deals["maps"][str(number + keys.MAPS_FROM)]
        given = [n for n, one in enumerate(people) if not one["event"]]
        if dealt[number] == ROBOTS:
            yield from _robots(rom, number, given, entry)
            given += [
                n for n, one in enumerate(people) if one["event"] == ASKS_FOR_PARTS
            ]
        else:
            yield from _shuffle(rom, mod, number, dealt[number], given, entry)
        for n in given:
            name = f"sc_soc_deal_{number:02x}_n{n:02d}"
            at = (number + keys.MAPS_FROM, (people[n]["x"], people[n]["y"]))
            yield from _stands(runs, name, {at})
            does = [
                (c["mnemonic"], c["operands"]["sValues"][0])
                for c in mod.script(name) or []
                if c["mnemonic"] not in ("Nop", "Exit")
            ]
            if does != [("ChangeScript", f"{name}_dealt")]:
                yield name, f"does {does}, not what it is dealt"


def _shuffle(
    rom: RomTables,
    mod: ModTables,
    number: int,
    deal: int,
    given: list[int],
    entry: dict[str, Any],
) -> Iterator[Fault]:
    where = f"{DEALS} map {number:02x}"
    events = rom.dungeons["npc_deals"]["shuffled"][deal]
    scripts = [f"sc_soc_ev_{e:04x}_{number:02x}" for e in events]
    each = [s for s in scripts if any(n.startswith(s + COPY) for n in mod.paths)]
    want = {
        "placeholders": [f"sc_soc_deal_{number:02x}_n{n:02d}_dealt" for n in given],
        "scripts": scripts,
        "per_npc": each,
    }
    for name, theirs in want.items():
        if entry.get(name, []) != theirs:
            yield where, f"{name}: {entry.get(name)}, not {theirs}"
    for name in [f"{s}{COPY}{n:02d}" for s in each for n in given] + scripts:
        if name not in mod.paths:
            yield where, f"deals {name}, which is not there"


def _robots(
    rom: RomTables, number: int, given: list[int], entry: dict[str, Any]
) -> Iterator[Fault]:
    """The visit's trade picks two robots of the town's and the houses': each has a part."""
    deals = rom.dungeons["npc_deals"]
    if number == TOWN:
        slots = {n: deals["robot_slots"][n - TOWN_FIRST] for n in given}
    else:
        slots = dict(zip(given, HOUSES[number], strict=True))
    trades = rom.original.items["trade_records"]
    if len(entry.get("configs", [])) != len(trades):
        yield f"{DEALS} map {number:02x}", f"has not the ROM's {len(trades)} trades"
        return
    for k, (trade, got) in enumerate(zip(trades, entry["configs"])):
        want = {}
        for n, slot in slots.items():
            part = (
                1 if slot == trade["unknown_00"] else 2 * (slot == trade["unknown_01"])
            )
            event = deals["robot_events"][part]
            of = f"{OF_A_TRADE}{k}" if part else ""
            want[n] = f"sc_soc_ev_{event:04x}_{number:02x}{of}"
        if number == TOWN:
            asks = [
                n
                for n, one in enumerate(rom.maps[number]["npcs"])
                if one["event"] == ASKS_FOR_PARTS
            ]
            want |= {
                n: f"sc_soc_ev_{ASKS_FOR_PARTS:04x}_{number:02x}{OF_A_TRADE}{k}"
                for n in asks
            }
        want = {f"sc_soc_deal_{number:02x}_n{n:02d}_dealt": s for n, s in want.items()}
        for name in sorted(want.keys() | got.keys()):
            if want.get(name) != got.get(name):
                yield (
                    f"{DEALS} map {number:02x} trade {k}",
                    f"{name} is {got.get(name)}, the ROM's {want.get(name)}",
                )
