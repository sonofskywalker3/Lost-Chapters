"""Every place of a built Soul of Chaos mod that names a text key, held to the ROM, for the comparison of its
text (``soc_languages_check``).

Two statues with each other's lines, a boss that says its last line first: every key is asked for and every
text is right. So every file of the mod is walked (``soc_languages_walk``) and each key found has to be of
a kind that has a rule; one that has none is a fault, so a new kind of place cannot come in unseen. The rules,
and what each holds the place to:

- a script's line: its event's lines in their order (``soc_languages_keys.script_faults``), or its boss's
  battle and map (``boss_faults``), or the airship event of its map (``airship_faults``); a fiend's scene
  shows its dungeon's name (``fiend_title_faults``);
- a line on a map's object: the event the ROM has at that cell (``Cells``: a person, a solid object, a door
  barred by a beaten boss), and each of those has to say its line somewhere;
- a chest's line: whether it holds gil; a floor's title: the map's own number;
- a shop's name: the sign of the shop its keeper's event opens;
- the tables' names: ``soc_languages_wires``;
- the keys written in the plugin's code: ``PLUGIN_KEYS``, where its source is beside the scripts.

A map's number is the mod's own table's (map.csv), and the scripts' names have to agree with it."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import soc_languages_keys as keys
import soc_languages_wires as wires
from soc_languages_events import Original
from soc_languages_walk import (
    GIL_LINE,
    ITEM_LINE,
    PLUGIN,
    Cell,
    Mod,
    Place,
    plugin_faults,
)
from soc_languages_wires import Fault

Spot = tuple[int, Cell]  # a Dawn of Souls map, and a cell of it

TREASURE, SHOPKEEPER = 7, 17  # object_type
TITLE, MESSAGE, GOODBYE = "title_id", "message_key", "close_message_key"
GIL = 1  # the content number of gil
FLOOR_TITLE = "MSG_MAP_NAME_SOC_M"
# FF1 PR's own lines a place of the mod may say, and why. No script may say any.
WELCOME = "MSG_SYSTEM_134"  # the shop of 0x7C is a record of the map, without an event: the ROM has no line
THANKS = "MSG_SYSTEM_143"  # FF1 PR's shops end with it; Dawn of Souls' say nothing

# the ROM's commands that open a shop: by its number, or one of a list by the talker's place
SHOP_OP = "unknown_a9"
SHOP_LISTS = {"unknown_90": "white_magic_shops", "unknown_91": "black_magic_shops"}
NO_SHOP = 0xFFFF  # a shop record that sells by the depth of the visit ...
DEPTH_SHOPS = (40, 41, 42, 43)  # ... one of these (read in the ROM's code)
GROUPS_TABLE = "product_group.csv"
SIGNS = {  # a shop's sign in the ROM -> FF1 PR's name for its goods
    1: "MSG_SYSTEM_158",  # weapons
    2: "MSG_SYSTEM_159",  # armor
    3: "MSG_SYSTEM_160",  # items
    5: "MSG_SYSTEM_161",  # white magic
    6: "MSG_SYSTEM_162",  # black magic
}
# a boss's event puts another on the door it came by: the event (low byte first), a slot, x, y
ADD_EVENT_OP = "unknown_2f"
SEAL_SET = re.compile(r"^ev_soc_seal_(\d\d)$")
AIRSHIP = re.compile(r"^sc_soc_airship_([0-9a-f]{2})_\d$")
FIEND = re.compile(r"^sc_soc_fiend_(7[89ab])$")
FIRST_ENTRANCE, ENTRANCES = 0x78, 4  # the dungeons' entrances, in the dungeons' order

# where a script's command holds a line; the last is read by the plugin (Raising.cs)
SAYS = frozenset({("Msg", 0), ("MsgFunfare", 0), ("SysCall", 1)})
# ... beside this command alone (the choice of members), and the one line it says: dialogue 263 in the ROM
CHOOSE_FALLEN, ASKS_WHOM = "教会：対象選択", "MSG_SOC_EV_138A_4"
# the columns with a rule: here, or in soc_languages_wires
COLUMNS = frozenset(
    {
        (keys.CONTENT_TABLE, keys.NAME),
        (keys.CONTENT_TABLE, keys.DESCRIPTION),
        (wires.MONSTER_TABLE, keys.NAME),
        (wires.AREA_TABLE, "area_name"),
        (GROUPS_TABLE, keys.NAME),
    }
)
# the same for the data files the plugin reads (None: every place of a list)
DATA_PLACES = {
    wires.VISITS: frozenset(
        {*wires.ROLES, ("trial", "kind_names", None), ("title_prefix",)}
    ),
    wires.IDS: frozenset({("contents", None, 2), ("monsters", None, 2)}),
}


class Cells:
    """What the ROM has at each cell of its maps that a line of the mod's can stand at."""

    def __init__(self, original: Original) -> None:
        self.events: dict[Spot, int] = {}
        self.speaking: dict[
            Spot, int
        ] = {}  # those that are no script: they have to say it
        self.chests: set[Spot] = set()
        self.records: dict[
            Spot, int
        ] = {}  # a shop's keeper without an event -> the shop
        self.seals: dict[int, tuple[Spot, int]] = {}  # boss -> the door, and its event
        for m in original.maps():
            here = m["id"]
            chests = [*m["chests"], *(m.get("floor") or {}).get("chest_slots", [])]
            self.chests |= {(here, (c["x"], c["y"])) for c in chests}
            for t in m["npcs"] + m["triggers"]:
                if not t.get("event"):
                    continue
                spot = (here, (t["x"], t["y"]))
                self.events[spot] = t["event"]
                solid = t.get("type") == "object"
                if solid or shop_ops(original, t["event"]) or is_statue(t["event"]):
                    self.speaking[spot] = t["event"]
            for s in m["shops"]:  # its keeper stands behind the counter
                self.records[here, (s["x"], s["y"] - 1)] = s["shop"]
        for number, (here, event) in enumerate(original.boss_places()):
            for c in original.event(event):
                if c["op"] == ADD_EVENT_OP:
                    low, high, _, x, y, *_ = c["bytes"]
                    self.seals[number] = ((here, (x, y)), high << 8 | low)


def is_statue(event: int) -> bool:
    return 0 <= event - keys.FIRST_STATUE_EVENT < keys.STATUES


def shop_ops(original: Original, event: int) -> list[dict[str, Any]]:
    return [
        c for c in original.event(event) if c["op"] == SHOP_OP or c["op"] in SHOP_LISTS
    ]


def event_of(key: str) -> int | None:
    """The event whose first line a key of an object stands for."""
    if m := keys.STATUE.match(key):
        return keys.FIRST_STATUE_EVENT + int(m[1]) - 1
    m = keys.FIRST_LINE.match(key)
    return int(m[1], 16) if m else None


def _known(place: Place, mod: Mod) -> bool:
    """Whether a place is of a kind that has a rule."""
    name, way, data = place.path.name, place.way, mod.data.get(place.path)
    if place.path.suffix == ".csv":
        return (name, way[0]) in COLUMNS
    if isinstance(data, dict) and "Mnemonics" in data:
        if len(way) != 5 or (way[0], way[2], way[3]) != (
            "Mnemonics",
            "operands",
            "sValues",
        ):
            return False
        command = data["Mnemonics"][way[1]]
        said = (command["mnemonic"], way[4])
        if FIEND.match(place.path.stem):
            return said == ("ShowMapTitle", 0)
        chooses = CHOOSE_FALLEN in command["operands"]["sValues"][:1]
        if (said == ("SysCall", 1) and chooses) != (place.key == ASKS_WHOM):
            return False
        rule = (keys.SCRIPT, wires.BOSS_SCRIPT, AIRSHIP)
        return said in SAYS and any(r.match(place.path.stem) for r in rule)
    if isinstance(data, dict) and "layers" in data:
        if way[0] != "layers" or way[-3:-2] != ("properties",) or way[-1] != "value":
            return False
        thing = data
        for part in way[:-1]:
            thing = thing[part]
        return thing["name"] in (TITLE, MESSAGE, GOODBYE)
    return any(
        len(way) == len(rule)
        and all(r in (None, w) for w, r in zip(way, rule, strict=True))
        for rule in DATA_PLACES.get(name, ())
    )


def unruled(mod: Mod) -> Iterator[Fault]:
    """The places that name a key and have no rule."""
    for path in mod.odd:
        yield path.name, "names a text key, and is no file whose keys are compared"
    for place in mod.places():
        if not _known(place, mod):
            way = "/".join(str(p) for p in place.way)
            yield f"{place.path.name} {way}", f"no rule for a key here, {place.key}"


def thing_faults(mod: Mod, original: Original, scripts: set[int]) -> Iterator[Fault]:
    """The maps' objects with another's line or title, and the ROM's that say nothing (``scripts``: the
    events the mod has as scripts)."""
    cells, floors = Cells(original), original.floors()
    said: set[Spot] = set()
    titled, chests = set(), set()
    for t in mod.things:
        spot = (t.map if t.map is not None else -1, t.cell)
        title = t.values.get(TITLE)
        if title and t.map is not None:
            titled.add(t.map)
        if title is not None and (t.map in floors or keys.KEY.search(title)):
            want = f"{FLOOR_TITLE}{keys.MAPS_FROM + (t.map or 0)}"
            if title != want:
                yield t.where, f"has the title {title}, not {want}"
        kind, line = t.values.get("object_type"), t.values.get(MESSAGE) or ""
        goodbye = t.values.get(GOODBYE) or ""
        if goodbye and (kind, goodbye) != (SHOPKEEPER, THANKS):
            yield t.where, f"ends with {goodbye}, not {THANKS}"
        if kind == TREASURE:
            chests.add(spot)
            want = GIL_LINE if t.values.get("content_id") == GIL else ITEM_LINE
            if line != want:
                yield t.where, f"a chest that says {line or 'nothing'}, not {want}"
            if spot not in cells.chests and spot not in cells.events:
                yield t.where, "a chest where the ROM has none"
            continue
        if not line:
            continue
        event = cells.events.get(spot)
        if seal := SEAL_SET.match(t.path.stem):
            at, added = cells.seals.get(int(seal[1]), (None, None))
            event = added if at == spot else None
        if line == WELCOME and kind == SHOPKEEPER and spot in cells.records:
            said.add(spot)
        elif event is None or event_of(line) != event:
            there = "nothing" if event is None else f"event {event:04X}"
            yield t.where, f"says {line}, and the ROM has {there} there"
        else:
            said.add(spot)
    for spot, event in cells.speaking.items():
        if spot not in said and event not in scripts:
            yield (
                f"map {spot[0]:02x} {spot[1]}",
                f"nothing says event {event:04X}'s line",
            )
    for here in sorted(floors.keys() - titled):
        yield f"map {here:02x}", "a floor without a title"
    for here, cell in sorted(cells.chests - chests):
        yield f"map {here:02x} {cell}", "the ROM has a chest there"
    for spot in cells.records.keys() - said:
        yield f"map {spot[0]:02x} {spot[1]}", f"no shopkeeper says {WELCOME}"
    for boss, (spot, event) in cells.seals.items():
        if spot not in said:
            yield f"boss {boss:02d}'s door", f"nothing says event {event:04X}'s line"


def shop_faults(mod: Mod, original: Original) -> Iterator[Fault]:
    """The shops' names that are not what their keepers' shops in the ROM sell."""
    path = original.gba / "shops.json"
    tables = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    signs = {s["index"]: s.get("graphic") for s in tables.get("shops", [])}
    cells, want = Cells(original), {}
    depths = [
        v
        for p, d in mod.data.items()
        if p.name == wires.VISITS
        for v in d.get("depth_shops", {}).values()
    ]
    for t in mod.things:
        if t.values.get("object_type") != SHOPKEEPER or t.map is None:
            continue
        shops: list[int] = []
        if (record := cells.records.get((t.map, t.cell))) is not None:
            shops = list(DEPTH_SHOPS) if record == NO_SHOP else [record]
        for c in shop_ops(original, cells.events.get((t.map, t.cell), 0)):
            listed = SHOP_LISTS.get(c["op"])
            shops += tables.get(listed, []) if listed else [c["bytes"][0]]
        sold = {SIGNS.get(signs.get(s, 0)) for s in shops}
        name = sold.pop() if len(sold) == 1 else None
        group = t.values.get("product_group_id")
        for g in next((d["groups"] for d in depths if group in d["groups"]), [group]):
            if want.setdefault(g, name) != name:
                yield f"shop {g}", f"sells for {want[g]} and for {name}"
    named = list(keys.rows(mod.folder, GROUPS_TABLE))
    for g in sorted(want.keys() - {int(r["id"]) for r in named}):
        yield f"shop {g}", f"has no row in {GROUPS_TABLE}, {want[g]}"
    for r in named:
        yield from wires.wrong(f"shop {r['id']}", r[keys.NAME], want.get(int(r["id"])))


def script_keys(mod: Mod, start: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for place in mod.places():
        if place.path.stem.startswith(start):
            out.setdefault(place.path.stem, []).append(place.key)
    return out


def boss_faults(mod: Mod, original: Original) -> Iterator[Fault]:
    """The bosses' scripts that do not say, in order, just the lines of their part of the battle."""
    said, want = script_keys(mod, "sc_soc_boss_"), original.boss_scripts()
    for path in mod.data:
        if script := wires.BOSS_SCRIPT.match(path.stem):
            here = original.boss_places()[int(script[1]) :][:1]
            if [mod.maps.get(path.parent.name)] != [m for m, _ in here]:
                yield (
                    path.stem,
                    f"is in {path.parent.name}, not its boss's map's folder",
                )
    for name in sorted(said.keys() | want.keys()):
        if said.get(name, []) != want.get(name, []):
            yield name, f"says {said.get(name, [])}, the ROM {want.get(name, [])}"


def airship_faults(mod: Mod, original: Original) -> Iterator[Fault]:
    """The airship's scenes that do not say their own map's event's first line, once."""
    said: dict[int, list[str]] = {}
    for name, lines in script_keys(mod, "sc_soc_airship_").items():
        if m := AIRSHIP.match(name):
            said.setdefault(int(m[1], 16), []).extend(lines)
    events = {
        m["id"]: n["event"]
        for m in original.maps()
        for n in m["npcs"]
        if n["event"] in keys.SAID_IN_A_SCENE
    }
    for here in sorted(said.keys() | events.keys()):
        event, lines = events.get(here), said.get(here, [])
        # the event's own script says the rest of its lines (script_faults)
        if event is None or lines != [f"MSG_SOC_EV_{event:04X}_0"]:
            yield f"the airship of map {here:02x}", f"says {lines}"


def fiend_title_faults(mod: Mod) -> Iterator[Fault]:
    """The fiends' scenes that do not show the name of the dungeon they play at, once, or are in another
    map's folder. (That each is there at all: ``soc_deeds_cmp``.)"""
    for path in mod.data:
        place = FIEND.match(path.stem)
        if place and mod.maps.get(path.parent.name) != int(place[1], 16):
            yield path.stem, f"is in {path.parent.name}, not map {place[1]}'s"
    said = script_keys(mod, "sc_soc_fiend_")
    for name, shown in sorted(said.items()):
        place = FIEND.match(name)
        number = int(place[1], 16) - FIRST_ENTRANCE + 1 if place else 0
        if shown != [wires.DUNGEON_KEY.format(number)]:
            yield name, f"shows {shown}, not its dungeon's name"
    if said and len(said) != ENTRANCES:
        yield "the fiends' scenes", f"{len(said)} show a name, not {ENTRANCES}"


def misplaced(mod: Mod) -> Iterator[Fault]:
    """The events' scripts whose folder is another map's by the mod's own table."""
    for path in mod.data:
        script = keys.SCRIPT.match(path.stem)
        if script and mod.maps.get(path.parent.name) != int(script["map"], 16):
            yield path.stem, f"is in {path.parent.name}, not map {script['map']}'s"


def faults(
    folder: Path, original: Original, scripts: set[int], plugin: Path = PLUGIN
) -> list[Fault]:
    """``scripts``: the events the mod has as scripts; ``plugin``: its source, if it is there."""
    mod = Mod(folder)
    prefixes = {
        d.get("title_prefix") for p, d in mod.data.items() if p.name == wires.VISITS
    }
    return [
        *unruled(mod),
        *misplaced(mod),
        *thing_faults(mod, original, scripts),
        *shop_faults(mod, original),
        *boss_faults(mod, original),
        *airship_faults(mod, original),
        *fiend_title_faults(mod),
        *(f for p in prefixes for f in wires.wrong("title_prefix", p, FLOOR_TITLE)),
        *(plugin_faults(plugin) if plugin.is_dir() else ()),
    ]
