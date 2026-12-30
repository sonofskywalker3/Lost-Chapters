"""What the numbers of the two games' scripts and maps stand for, in one set of words (``soc_deeds``): the ROM's
from its extract and its code, the built mod's from the built mod's own tables."""

from __future__ import annotations

import json
from collections.abc import Iterator
from functools import cached_property
from pathlib import Path
from typing import Any, NamedTuple

import soc_languages_keys as keys
import soc_languages_wires as wires
import soc_names
from legacy.common.binary import Rom
from soc_deeds import STOOD, WRONG, Deed
from soc_deeds_rom import PRICE_FIELD
from soc_languages_events import Original
from soc_languages_walk import Thing, objects_of
from soc_things_cmp import Contents

Row = dict[str, Any]

WORLD = 0  # Dawn of Souls' map number of the world
BUILT_WORLD, WORLD_NAME = 1, "Map_10010"  # FF1 PR's
POINT, STAIRS_POINT = 0, 63  # an object's type; the point that stairs lead to
PARTY_TABLE, PRODUCT_TABLE = "monster_party.csv", "product.csv"
VISITS = "visits.json"
PARTY_SLOTS = 9
CANNOT_RUN = "2"
DRAW_MARK, FLOOR_MARK = "soc_draw_", "soc_floor_battle"

# The two switches over the map's number that hold what an inn and a chapel ask (USA 0x0805DC94, 0x0805DD50):
# each starts with these comparisons in every release
PRICE_CODE = {
    1: bytes.fromhex("48280fdc122839d0122805dc"),
    2: bytes.fromhex("412818d041280cdc162837d0"),
}
STORE_PRICE = 0x6188  # str r0, [r1, #0x18]
MOST_CODE = 64
WORD = 4
CLOSED = 15  # a cell's collision: no way in
OTHER_WAY = "unknown_77"  # ChangeYukaEvent: a cell gets another of the map's exits


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


class Way(NamedTuple):
    """Where a door leads once these flags (bank, number) are set."""

    waits: tuple[tuple[str, int], ...]
    leads: Deed


class NotRead(ValueError):
    """The ROM's code is not what this check can read."""


def price_of(rom: Rom, mode: int, number: int) -> int:
    """What map ``number``'s inn (mode 1) or chapel (mode 2) asks: runs the ROM's own switch for it."""
    data = rom.bytes_at(0, len(rom))
    at = data.find(PRICE_CODE[mode])
    if at < 0 or data.find(PRICE_CODE[mode], at + 1) >= 0:
        raise NotRead(f"the prices of mode {mode} are not where they are looked for")
    held, against = number, 0
    for _ in range(MOST_CODE):
        op = rom.u16(at)
        at += 2
        top, low = op >> 8, op & 0xFF
        if op == STORE_PRICE:
            return held
        if top == 0x28:  # cmp r0
            against = low
        elif top in (0xD0, 0xD1, 0xDC):  # beq, bne, bgt
            now = (held == against, held != against, held > against)
            if now[(0xD0, 0xD1, 0xDC).index(top)]:
                at += 2 + (low - ((low & 0x80) << 1)) * 2
        elif op >> 11 == 0b11100:  # b
            far = op & 0x7FF
            at += 2 + (far - ((far & 0x400) << 1)) * 2
        elif top == 0x20:  # mov r0
            held = low
        elif top == 0x48:  # ldr r0, a word after the code
            held = rom.u32((at + 2 & ~3) + low * WORD)
        elif op >> 6 < 0x20 and op & 0x3F == 0:  # lsl r0, r0
            held <<= op >> 6
        elif top not in (0x49, 0x4A, 0x4B, 0x18, 0x68):  # where the price goes
            break
    raise NotRead(f"what map {number:02x} asks in mode {mode} (0x{at:X})")


class RomTables:
    """The ROM's side."""

    def __init__(self, gba: Path, rom: Rom) -> None:
        self.gba, self.rom = gba, rom
        self.original = Original(gba)
        self.contents = Contents(gba)
        self.maps = {m["id"]: m for m in self.original.maps()}
        self.places = self.original.places()
        self.floors = {WORLD, *self.places}

    @cached_property
    def with_world(self) -> dict[int, Row]:
        """The maps, and the world they are in."""
        return {WORLD: read(self.gba / "maps" / f"{WORLD:02x}.json"), **self.maps}

    @cached_property
    def dungeons(self) -> Row:
        return read(self.gba / "dungeons.json")

    @cached_property
    def shops(self) -> Row:
        return read(self.gba / "shops.json")

    @cached_property
    def _formations(self) -> dict[int, Row]:
        return {f["id"]: f for f in read(self.gba / "formations.json")}

    @cached_property
    def event_battles(self) -> dict[int, int]:
        rows = read(self.gba / "encounters.json")["event_battles"]
        return {r["battle"]: r["formation"] for r in rows}

    def event(self, number: int) -> Row | None:
        path = self.gba / "events" / f"{number:x}.json"
        return read(path) if path.exists() else None

    @cached_property
    def priced(self) -> set[int]:
        """The lines that name a price."""
        events = {n["event"] for m in self.maps.values() for n in m["npcs"]}
        events |= {
            t["event"]
            for m in self.maps.values()
            for t in m["triggers"]
            if "event" in t
        }
        return {
            c["text"]
            for event in events
            for c in self.original.event(event)
            if c["op"] == "load_text" and PRICE_FIELD in c.get("string", "")
        }

    def beside(self, number: int, npc: int | None) -> list[tuple[int, int]]:
        """The open cells next to one of a map's people."""
        m = self.maps[number]
        if npc is None:
            return []
        x, y = m["npcs"][npc]["x"], m["npcs"][npc]["y"]
        return [
            c
            for c in ((x, y - 1), (x + 1, y), (x, y + 1), (x - 1, y))
            if m["collision"][c[1] * m["width"] + c[0]] != CLOSED
        ]

    def start_up(self, number: int) -> list[Row]:
        path = self.gba / "events" / f"map_init_{number:02x}.json"
        return read(path)["commands"] if path.exists() else []

    def battle(self, number: int | None) -> Deed:
        f = self._formations.get(-1 if number is None else number)
        if f is None:
            return WRONG, f"formation {number}"
        if any(g["min"] != g["max"] for g in f["groups"]):
            return "battle", "drawn from formation", number
        held = sorted((g["monster"], g["max"]) for g in f["groups"])
        return "battle", tuple(held), "can run" if f["can_run"] else "cannot run"

    def gives(self, record: Row) -> Any:
        return tuple(self.contents.of(record) or ("nothing", record))

    def price(self, number: int, mode: int) -> int:
        return price_of(self.rom, mode, number)

    def ways(self, number: int, cell: tuple[int, int]) -> list[Way]:
        """Where the ROM's stairs or door at a cell of a map lead, each with the flags it waits for: the
        start-up gives a door another way once they are set."""
        m = self.with_world[number]
        out = []
        for t in m["triggers"]:
            if (t["x"], t["y"]) == cell and t["kind"] == "next_floor":
                dungeon, floor = self.places[number]
                out.append(Way((), ("map", "stairs to", dungeon, floor + 1)))
            elif (t["x"], t["y"]) == cell and t["kind"] == "exit":
                out.append(Way((), _leads(m["exit_records"][t["exit"]])))
        waits: list[Row] = []
        for c in self.start_up(number) if out else ():
            waits = [w for w in waits if w["to"] > c["at"]]
            if c["op"] == "check_flag":
                waits.append(c)
            elif c["op"] == OTHER_WAY and tuple(c["bytes"][:2]) == cell:
                flags = tuple((w["bank"], w["flag"]) for w in waits)
                record = m["exit_records"][c["bytes"][2] - 1]
                out.insert(0, Way(flags, _leads(record)))
        return out


def _leads(record: Row) -> Deed:
    return "map", record["to_map"], record["to_x"], record["to_y"]


class ModTables:
    """The built mod's side."""

    def __init__(self, mod: Path, tables: RomTables) -> None:
        self.mod, self.rom = mod, tables
        self.names = {
            r["map_name"]: int(r["id"]) for r in keys.rows(mod, keys.MAP_TABLE)
        } | {WORLD_NAME: BUILT_WORLD}
        self.paths: dict[str, Path] = {}
        self.unlike: dict[str, list[Path]] = {}  # a script's files that differ
        self.ran: set[str] = set()
        self.things: list[Thing] = []
        for path in sorted(mod.rglob("*.json")):
            if path.stem.startswith("sc_soc_"):
                first = self.paths.setdefault(path.stem, path)
                if first != path and first.read_bytes() != path.read_bytes():
                    self.unlike.setdefault(path.stem, [first]).append(path)
            elif path.parent.name in self.names and path.stem.startswith("e"):
                number = self.names[path.parent.name]
                self.things += objects_of(path, read(path), number)
        self._scripts: dict[str, list[Row]] = {}
        self._lines: dict[str, Any] = {}
        visits = next(mod.rglob(VISITS), None)
        self.visits: Row = read(visits) if visits else {}
        self.draws: Row = self.visits.get("draws", {})

    def script(self, name: str) -> list[Row] | None:
        if name not in self.paths:
            return None
        self.ran.add(name)
        if name not in self._scripts:
            self._scripts[name] = read(self.paths[name])["Mnemonics"]
        return self._scripts[name]

    def line(self, key: str) -> Any:
        """The ROM's dialogue number of a text key; the key itself where the ROM's command puts the line in."""
        if key in keys.TASK_SAID.values():
            return key
        if key not in self._lines:
            found = keys.source(key, self.rom.original, {})
            self._lines[key] = (
                found[0].index if found else f"{key}, no line of the ROM's"
            )
        return self._lines[key]

    @cached_property
    def parties(self) -> dict[int, dict[str, str]]:
        return {int(r["id"]): r for r in keys.rows(self.mod, PARTY_TABLE)}

    def party(self, number: int) -> Deed:
        row = self.parties.get(number)
        if row is None:
            return WRONG, f"party {number}"
        held: dict[int, int] = {}
        for n in range(1, PARTY_SLOTS + 1):
            if monster := int(row[f"monster{n}"]):
                own = MONSTERS.get(monster, monster - wires.ADDED)
                held[own] = held.get(own, 0) + 1
        ran = "cannot run" if row["not_escape"] == CANNOT_RUN else "can run"
        return "battle", tuple(sorted(held.items())), ran

    def battle(self, number: int, mark: str) -> Deed:
        if mark == FLOOR_MARK:
            return "battle", "of the floor"
        if not mark:
            return self.party(number)
        if not mark.startswith(DRAW_MARK) or mark not in self.draws:
            return WRONG, f"battle mark {mark}"
        return "battle", "drawn from formation", int(mark.split("_")[2])

    def content(self, number: int, count: int) -> Any:
        return (number, count)

    def products(self, group: int) -> list[dict[str, str]]:
        """What a shop has for sale, in its order."""
        return [
            r for r in keys.rows(self.mod, PRODUCT_TABLE) if int(r["group_id"]) == group
        ]

    def price(self, group: int) -> int | None:
        rows = self.products(group)
        return int(rows[0]["coefficient"]) if len(rows) == 1 else None

    def of_type(self, kind: int) -> Iterator[Thing]:
        return (t for t in self.things if t.values.get("object_type") == kind)

    @cached_property
    def _points(self) -> dict[tuple[int, int], set[tuple[int, int]]]:
        out: dict[tuple[int, int], set[tuple[int, int]]] = {}
        for t in self.of_type(POINT):
            out.setdefault((t.map, t.values.get("object_id")), set()).add(t.cell)
        return out

    def point(self, number: int, point: int) -> tuple[int, int] | None:
        """The cell of a map's point; None: it has none of that number, or two."""
        cells = self._points.get((number, point), set())
        return next(iter(cells)) if len(cells) == 1 else None

    @cached_property
    def returns(self) -> dict[int, dict[int, Any]]:
        """The points of which the plugin picks the one the party stood at (``OasisReturn.cs``), where they are."""
        return {
            m["map"]: {n: self.point(m["map"], n) for *_, n in m["returns"]}
            for m in self.visits.get("small_worlds", {}).get("maps", [])
            if "returns" in m
        }

    def arrival(self, number: int, point: int) -> Deed:
        """Where a map change ends: a cell of one of the ROM's maps, or the floor the stairs go to."""
        cell = self.point(number, point)
        cells = self._points.get((number, point), set())
        if cell is None:
            return WRONG, f"map {number} point {point}, at {sorted(cells) or 'no cell'}"
        own = WORLD if number == BUILT_WORLD else number - keys.MAPS_FROM
        if point == STAIRS_POINT:
            dungeon, floor = self.rom.places.get(own, (None, None))
            return "map", "stairs to", dungeon, floor
        if own not in self.rom.floors:
            return "map", own
        if point in self.returns.get(number, {}):
            return "map", own, STOOD, *sorted(self.returns[number].values())
        return "map", own, *cell


# FF1 PR's own monsters in the mod's battles -> Dawn of Souls' numbers
MONSTERS = {
    number: n
    for n in range(wires.FIRST_OWN_MONSTER)
    if (number := soc_names.pr_number(soc_names.MONSTER, n)) is not None
}
