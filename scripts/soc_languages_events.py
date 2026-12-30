"""The Dawn of Souls events a built mod's text is compared by: which line each one says at which place
(``soc_languages_keys``). Read from the extract's events and tables; nothing of the build is used, so a fault
in how the build numbers or picks a line is not agreed with."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import soc_languages as sl
from legacy.ff1 import layout

# Soul of Chaos's maps in the ROM: legacy.ff1.layout's first and last extra map
FIRST_MAP, LAST_MAP = 0x78, 0xD3
# the dungeons' bosses' events; other events with a battle are talks and chests that end in one
BOSS_EVENTS = range(0x232C, 0x233B + 1)

# the ROM's commands that put a line of their own in the box just opened (MsgSet and the two tasks')
OWN_LINE = 0xFF  # 0x85's byte for the talker's own line; 0 and 1 are the beavers' task
BEAVER_OP, TRIAL_OP = "unknown_85", "unknown_8d"
DEEPEST_CALL = 4
ITEM_LISTS = (
    "event_items",
    "trade",
)  # what %0 can be: given by its number or by the visit's trade


@dataclass(frozen=True)
class Slot:
    """One line of an event: a dialogue number, one per pattern of the visit, or none (the box opened for a
    line that a later command puts in it)."""

    ids: tuple[int, ...]
    place: int  # the command's place among the event's
    task: tuple[str, int] | None = (
        None  # the task's command that puts the line in, and which of its lines
    )


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


class Original:
    """The events and tables of one extract."""

    def __init__(self, gba_dir: Path) -> None:
        self.gba = gba_dir
        self._events: dict[int, list[dict[str, Any]]] = {}
        self._bosses: list[tuple[int, int]] | None = None
        ids = gba_dir / sl.MSGSET_IDS
        self.own_lines: dict[str, list] = _read(ids) if ids.exists() else {}
        items = gba_dir / "event_items.json"
        self.items: dict[str, list] = _read(items) if items.exists() else {}

    def event(self, number: int) -> list[dict[str, Any]]:
        """An event's commands, each call replaced by the routine it runs."""
        if number not in self._events:
            path = self.gba / "events" / f"{number:x}.json"
            commands = _read(path)["commands"] if path.exists() else []
            self._events[number] = _with_calls(commands, commands, DEEPEST_CALL)
        return self._events[number]

    def slots(self, number: int, npc: int | None) -> list[Slot]:
        """The event's lines in their order, as NPC ``npc`` says them."""
        out: list[Slot] = []
        for place, c in enumerate(self.event(number)):
            if c["op"] == "load_text":
                out.append(Slot((c["text"],), place))
                continue
            own = self._own_line(c, npc)
            tasks = c["op"] == TRIAL_OP or (
                c["op"] == BEAVER_OP and c["bytes"][0] != OWN_LINE
            )
            if (own is not None or tasks) and out:
                task = (c["op"], c["bytes"][0]) if tasks else None
                out[-1] = Slot((), out[-1].place, task)
            if own is not None:
                out.append(Slot(own, place))
        return out

    def _own_line(self, c: dict[str, Any], npc: int | None) -> tuple[int, ...] | None:
        """The line a command puts in the box as NPC ``npc``; None: it is no such command."""
        table = self.own_lines.get(c["op"])
        if table is None or (c["op"] == BEAVER_OP and c["bytes"][0] != OWN_LINE):
            return None
        if npc is None:  # a line of the talker's, and it is not asked whose
            return ()
        mode = c["bytes"][0]
        if c["op"] == sl.TOYTOWN_OP:
            return tuple(at(one, npc * 3 + mode) for one in table)
        line = at(table, npc - mode if c["op"] == sl.STEP_OP else npc)
        return () if line is None else (line,)

    def item(self, number: int, place: int, config: int | None) -> sl.Ref | None:
        """What an event's %0 stands for at command ``place``: the item given last before it, or first."""
        gives = [
            (i, c)
            for i, c in enumerate(self.event(number))
            if c["op"] == "give_item" and c.get("list") in ITEM_LISTS
        ]
        before = [c for i, c in gives if i < place]
        if not gives:
            return None
        given = before[-1] if before else gives[0][1]
        index = given["index"]
        if given["list"] == "trade":
            trade = self.items["trade_records"][config or 0]
            index = (trade["event_item_a"], trade["event_item_b"])[index]
        record = self.items["event_items"][index]
        first = layout.FIRST_NAME[record["type"]]
        return sl.Ref("items", first + record["id"], "name")

    def maps(self) -> list[dict[str, Any]]:
        paths = (
            self.gba / "maps" / f"{n:02x}.json" for n in range(FIRST_MAP, LAST_MAP + 1)
        )
        return [_read(p) for p in paths if p.exists()]

    def boss_places(self) -> list[tuple[int, int]]:
        """Each boss's map and event, in the order they are numbered: over the maps, and over each map's NPCs."""
        if self._bosses is None:
            self._bosses = [
                (m["id"], n["event"])
                for m in self.maps()
                for n in m["npcs"]
                if n["event"] in BOSS_EVENTS
            ]
        return self._bosses

    def bosses(self) -> list[int]:
        """Each boss's event, in the order they are numbered."""
        return [event for _, event in self.boss_places()]

    def boss_scripts(self) -> dict[str, list[str]]:
        """What each of the bosses' scripts says, by its key: the one that starts the battle the lines before
        it, the one after each battle those that follow it."""
        out = {}
        for number, event in enumerate(self.bosses()):
            parts = self.boss_parts(event)
            for part, lines in enumerate(parts):
                mark, name = "", f"sc_soc_boss_{number:02d}"
                if part:
                    mark = "W" if part == len(parts) - 1 else f"B{part - 1}_"
                    name += f"_{part}"
                out[name] = [
                    f"MSG_SOC_BOSS_{number:02d}_{mark}{n}" for n in range(len(lines))
                ]
        return out

    def boss_parts(self, event: int) -> list[list[int]]:
        """A boss's lines: before its first battle, then after each."""
        parts: list[list[int]] = [[]]
        for c in self.event(event):
            if c["op"] == "battle":
                parts.append([])
            elif c["op"] == "load_text":
                parts[-1].append(c["text"])
        return parts

    def boss_line(self, boss: int, battle: str | None, won: bool, n: int) -> int | None:
        """Line n of a boss's: before the first battle, after ``battle``, or after the last."""
        event = at(self.bosses(), boss)
        parts = self.boss_parts(event) if event is not None else [[]]
        part = -1 if won else 0 if battle is None else int(battle) + 1
        said = parts[part] if part < len(parts) else []
        return at(said, n)

    def floors(self) -> dict[int, int]:
        """The floor each map of the dungeons stands at (0: an entrance)."""
        return {m: floor for m, (_, floor) in self.places().items()}

    def places(self) -> dict[int, tuple[int, int]]:
        """The dungeon and the floor of each map: the dungeons' own maps as the ROM's tables have them in
        order, a map beside them by the floor its way out leads to."""
        path = self.gba / "dungeons.json"
        data = _read(path) if path.exists() else {"dungeons": []}
        out: dict[int, tuple[int, int]] = {}
        for n, d in enumerate(data["dungeons"]):
            out[d["entrance_map"]] = (n, 0)
            bosses = {b["floor"]: b["map"] for b in d["boss_floors"]}
            normal = iter(d["normal_maps"])
            for floor in range(1, d["floors"] + 1):
                here = bosses[floor] if floor in bosses else next(normal, None)
                if here is not None:
                    out[here] = (n, floor)
        other = data.get("alternate_map")
        if other and other["map"] in out:
            out |= {m: out[other["map"]] for m in other["replaced_by_one_of"]}
        beside = [m for m in self.maps() if m["id"] not in out]
        for _ in beside:  # one may be reached through another
            for m in beside:
                leads = [out[e["to_map"]] for e in m["exits"] if e["to_map"] in out]
                if leads and m["id"] not in out:
                    out[m["id"]] = leads[0]
        return out


def at(table: list, index: int) -> Any:
    return table[index] if 0 <= index < len(table) else None


def _with_calls(
    part: Iterable[dict[str, Any]], event: list[dict[str, Any]], levels: int
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for c in part:
        starts = [i for i, x in enumerate(event) if x["at"] == c.get("to")]
        if c["op"] != "call" or not starts or not levels:
            out.append(c)
            continue
        end = next(
            (i for i in range(starts[0], len(event)) if event[i]["op"] == "end"),
            len(event),
        )
        out += _with_calls(event[starts[0] : end], event, levels - 1)
    return out
