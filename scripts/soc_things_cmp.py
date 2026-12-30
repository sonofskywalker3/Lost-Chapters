"""Compare which script each thing of a built Soul of Chaos's maps runs, and what each chest holds, with the ROM.

    uv run python scripts/soc_things_cmp.py <mod> --gba <the ROM's extract>

Scripts: a thing that runs an event's script (``sc_soc_ev_<event>_<map>``) stands on its own map, at a cell where
the ROM has that event; a script made for one cell or one person is that cell's or that person's; and each event
the ROM starts by a step on a cell is started there. What a person runs that the ROM's start-up puts on a map is
the talk sweep's to say.

Chests: a chest of the map's own holds what the ROM's chest table says; the lists a visit fills a floor's chests
from (``visits.json``) are the ROM's, floor by floor and place by place, with how many chests each floor gets and
the maps it is drawn from. An event gives and takes what the ROM's does.
A thing both games have is known by ``soc_names``' numbers, and a new one by its own number in the ROM.

Exit 1 when one differs, or when there is nothing to compare.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import soc_languages_keys as keys
import soc_languages_wires as wires
import soc_names
from soc_languages_events import Original
from soc_languages_walk import Thing, objects_of
from soc_modwriter import mod_files

LOG = logging.getLogger("soc_things_cmp")

STEPPED_ON, TREASURE = 2, 7  # object_type
GIL = 1  # the content number of gil
SCRIPT_TABLE = "script.csv"
# a script's command -> the ROM's
HANDS_OVER = {"GetItem": "give_item", "UseItem": "take_item"}
TRADE = "trade"  # the list whose things the visit's trade picks
Gifts = Counter[tuple[int, ...]]  # (content, how many of it) -> times
RUNS = b'"script_id"'
AT_A_CELL = re.compile(r"^sc_soc_ev_[0-9a-f]{4}_[0-9a-f]{2}(?:_k\d+)?_(\d+)_(\d+)")
NEW_THINGS = {
    soc_names.ITEM: wires.SMALL_ITEMS,
    soc_names.WEAPON: wires.WEAPONS,
    soc_names.ARMOR: wires.ARMOR,
    soc_names.KEY_ITEM: wires.KEY_ITEMS,
}

Fault = tuple[str, str]  # where, and what is wrong
Spot = tuple[int, tuple[int, int]]  # a map of the ROM's, and a cell


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def things(mod: Path) -> list[Thing]:
    """Everything that stands on the mod's maps, in each of their files."""
    maps = {
        r["map_name"]: int(r["id"]) - keys.MAPS_FROM
        for r in keys.rows(mod, keys.MAP_TABLE)
        if r.get("map_name")
    }
    out = []
    for path in sorted(mod.rglob("*.json")):
        if path.parent.name in maps and RUNS in path.read_bytes():
            out += objects_of(path, _read(path), maps[path.parent.name])
    return out


def script_faults(
    standing: list[Thing], names: dict[int, str], original: Original
) -> Iterator[Fault]:
    """The things that run another thing's script, and the cells of the ROM's that start nothing."""
    events: dict[Spot, int] = {}
    people: dict[Spot, int] = {}
    steps: dict[Spot, int] = {}
    for m in original.maps():
        for number, t in enumerate(m["npcs"]):
            people[m["id"], (t["x"], t["y"])] = number
        for t in m["npcs"] + m["triggers"]:
            if t.get("event"):
                spot = (m["id"], (t["x"], t["y"]))
                events[spot] = t["event"]
                if t.get("type") == "trigger":
                    steps[spot] = t["event"]
    started = set()
    for t in standing:
        number = t.values.get("script_id")
        if not number or t.map is None:
            continue
        name = names.get(number)
        script = keys.SCRIPT.match(name or "")
        if script is None:  # no event's: FF1 PR's own, a boss's, a deal's
            continue
        spot, event = (t.map, t.cell), int(script["event"], 16)
        there = events.get(spot)
        stepped = t.values.get("object_type") == STEPPED_ON
        if stepped:
            started.add((spot, event))
        if int(script["map"], 16) != t.map:
            yield t.where, f"runs {name}, another map's"
        elif there != event and (there is not None or stepped):
            has = "none" if there is None else f"{there:04X}"
            yield t.where, f"runs {name}, and the ROM's event there is {has}"
        elif (cell := AT_A_CELL.match(name)) and t.cell != tuple(
            map(int, cell.groups())
        ):
            yield t.where, f"runs {name}, another cell's"
        elif script["npc"] and people.get(spot, int(script["npc"])) != int(
            script["npc"]
        ):
            yield t.where, f"runs {name}, another person's"
    for spot, event in steps.items():
        if (spot, event) not in started:
            yield f"map {spot[0]:02x} {spot[1]}", f"nothing starts event {event:04X}"


class Contents:
    """What a record of the ROM's is in the built game: its content number, and how many."""

    def __init__(self, gba_dir: Path) -> None:
        self.places = {
            (part, number): place
            for (part, place), number in wires.gear_numbers(gba_dir).items()
        }

    def of(self, record: dict[str, Any]) -> list[int] | None:
        kind = record["type"]
        if kind == "gil":
            return [GIL, record["amount"]]
        number = soc_names.pr_number(kind, record["id"])
        if number is None and kind in NEW_THINGS:
            part = NEW_THINGS[kind]
            place = self.places.get((part, record["id"]), record["id"])
            number = wires.ADDED + part + place
        return None if number is None else [number, 1]


def chest_faults(
    standing: list[Thing], original: Original, contents: Contents
) -> Iterator[Fault]:
    """The chests in the maps' own tiles that hold another thing than the ROM's."""
    held = {
        (t.map, t.cell): t for t in standing if t.values.get("object_type") == TREASURE
    }
    table = _read(original.gba / "dungeons.json")["chest_table"]
    for m in original.maps():
        for c in m["chests"]:
            want = contents.of(table[c["chest"]])
            t = held.get((m["id"], (c["x"], c["y"])))
            got = t and [t.values.get("content_id"), t.values.get("content_num")]
            if got != want:
                where = f"map {m['id']:02x} ({c['x']}, {c['y']})"
                yield where, f"the chest holds {got}, the ROM's {want}"


def _records(
    original: Original, event: int, config: str | None, op: str
) -> Iterator[dict[str, Any]]:
    """The things an event gives, or takes, in the visit's trade ``config``."""
    for c in original.event(event):
        if c["op"] != op:
            continue
        index = c["index"]
        if c["list"] == TRADE:
            trade = original.items["trade_records"][int(config or 0)]
            index = (trade["event_item_a"], trade["event_item_b"])[index]
        yield original.items["event_items"][index]


def gift_faults(mod: Path, original: Original, contents: Contents) -> Iterator[Fault]:
    """The events that give or take another thing than the ROM's, another number of it, or in another
    trade. An event's script may stand in several files (a way to walk each): each gives a thing once."""
    built: dict[tuple[int, str], dict[str | None, dict[str, Gifts]]] = {}
    for path in sorted(mod.rglob("sc_soc_ev_*.json")):
        script = keys.SCRIPT.match(path.stem)
        if script is None:
            continue
        trades = built.setdefault((int(script["event"], 16), script["map"]), {})
        here = trades.setdefault(
            script["config"], {name: Gifts() for name in HANDS_OVER}
        )
        file: dict[str, Gifts] = {name: Gifts() for name in HANDS_OVER}
        for m in _read(path)["Mnemonics"]:
            if m["mnemonic"] in file:
                file[m["mnemonic"]][tuple(m["operands"]["iValues"][:2])] += 1
        for name, gifts in file.items():
            here[name] |= gifts
    for (event, where), trades in built.items():
        place = f"event {event:04X} on map {where}"
        ops = original.event(event)
        if any(c["op"] in HANDS_OVER.values() and c["list"] == TRADE for c in ops):
            every = {str(n) for n in range(len(original.items["trade_records"]))}
            if set(trades) != every:
                yield place, f"has no script for trade {sorted(every - set(trades))}"
                continue
        for trade, here in trades.items():
            for name, op in HANDS_OVER.items():
                records = _records(original, event, trade, op)
                want = Gifts(tuple(contents.of(r) or ()) for r in records)
                if here[name] != want:
                    visit = f" in trade {trade}" if trade else ""
                    yield (
                        f"{place}{visit}",
                        f"{name} {dict(here[name])}, the ROM's {dict(want)}",
                    )


def visit_faults(
    data: dict[str, Any],
    standing: list[Thing],
    original: Original,
    contents: Contents,
) -> Iterator[Fault]:
    """A visit's chests that are not the ROM's: what each floor's hold, how many it gets, and which they are."""
    rom = _read(original.gba / "dungeons.json")
    maps = {m["id"]: m for m in original.maps()}
    flags = {
        (t.map, t.cell): t.values.get("flag_id")
        for t in standing
        if t.values.get("object_type") == TREASURE
    }
    if len(data["dungeons"]) != len(rom["dungeons"]):
        yield (
            wires.VISITS,
            f"{len(data['dungeons'])} dungeons, not {len(rom['dungeons'])}",
        )
    for number, (got, want) in enumerate(zip(data["dungeons"], rom["dungeons"])):
        lists = {
            e["floor"]: [contents.of(c) for c in e["contents"] or []]
            for e in want["chest_contents_by_floor"]
        }
        for floor in range(1, max(len(got["contents"]), *lists) + 1):
            here = dict(enumerate(got["contents"], 1)).get(floor, [])
            if here != lists.get(floor, []):
                yield (
                    f"dungeon {number} floor {floor}",
                    f"its chests hold {here}, the ROM's {lists.get(floor, [])}",
                )
        other = rom.get("alternate_map") or {"map": None, "replaced_by_one_of": []}
        drawn = {
            "pool": want["normal_maps"],
            "alternate_entries": [
                n
                for n in other["replaced_by_one_of"]
                if other["map"] in want["normal_maps"] and n != other["map"]
            ],
        }
        for name, numbers in drawn.items():
            have = [entry["map"] - keys.MAPS_FROM for entry in got[name]]
            if have != numbers:
                yield f"dungeon {number} {name}", f"has maps {have}, not {numbers}"
        for entry in got["pool"] + got["alternate_entries"]:
            floor = maps[entry["map"] - keys.MAPS_FROM].get("floor") or {}
            counts = rom["groups"][floor["group"]]["chests_by_floor_index"] or []
            if entry["chest_counts"] != counts:
                yield f"map {entry['map']}", "gets another number of chests on a floor"
            slots = [
                flags.get((entry["map"] - keys.MAPS_FROM, (s["x"], s["y"])), 0)
                for s in floor.get("chest_slots", [])
            ]
            if entry["chest_flags"] != slots:
                yield (
                    f"map {entry['map']}",
                    f"its places are chests {entry['chest_flags']}, not {slots}",
                )


def compare(mod: Path, gba_dir: Path) -> tuple[list[Fault], str]:
    """The faults, and what was compared."""
    original, contents = Original(gba_dir), Contents(gba_dir)
    standing = things(mod)
    names = {int(r["id"]): r["script_name"] for r in keys.rows(mod, SCRIPT_TABLE)}
    visits = [_read(p) for p in sorted(mod.rglob(wires.VISITS))]
    faults = [
        *script_faults(standing, names, original),
        *chest_faults(standing, original, contents),
        *gift_faults(mod, original, contents),
        *(f for v in visits for f in visit_faults(v, standing, original, contents)),
    ]
    run = sum(
        bool(keys.SCRIPT.match(names.get(t.values.get("script_id"), "")))
        for t in standing
    )
    listed = sum(len(f) for v in visits for d in v["dungeons"] for f in d["contents"])
    for what, count in (("scripts", run), ("chests of a visit", listed)):
        if not count:
            faults.append((what, "the mod has none"))
    return faults, f"{run} things that run an event, {listed} chests of a visit"


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("mod", type=mod_files, help="the built mod folder")
    p.add_argument("--gba", type=Path, required=True, help="the ROM's extract")
    a = p.parse_args(argv)
    faults, compared = compare(a.mod, a.gba)
    LOG.info("compared: %s", compared)
    for where, what in faults:
        LOG.error("%s: %s", where, what)
    LOG.info("%d differ", len(faults))
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main())
