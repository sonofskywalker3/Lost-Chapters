"""Which text a built Soul of Chaos mod has to hold, for the comparison of its text (``soc_languages_check``).

A comparison that took its list of keys from the built text could not see a line gone from every language, and one
that looked for a line's words anywhere among its event's could not see two of them changed over. So the list is
made here from what is not text:

- the keys the mod asks for: its scripts, tables and data files, and the plugin's own (``asked_for``);
- the lines of each event in the ROM, in their order (``soc_languages_events``): line n of event E is the
  key ``MSG_SOC_EV_E_n`` and that one dialogue number, whatever the text says (``sources``). Every script built from an event has to
  ask for all of the event's lines, in that order.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import soc_languages as sl
import soc_languages_words as words
from legacy.ff1 import layout
from soc_languages_events import BEAVER_OP, TRIAL_OP, Original, at

KEY = re.compile(r"MSG_[A-Za-z0-9_]+")
MODS_OWN = re.compile(r"_SOC_")
TEXT_FOLDERS = frozenset({"message", "message_xbox"})
DATA_FILES = frozenset({".json", ".csv"})
# visits.json's start of the floor maps' keys (soc_visits "title_prefix"): no key itself
KEY_STARTS = frozenset({"MSG_MAP_NAME_SOC_M"})
# keys only the plugin's code names: ChestLines.cs, Visits.cs, and Core/VisitLogic.cs FloorNameKey
CHEST_LINES = {
    "MSG_SOC_CHEST_ITEM": 0xF0,
    "MSG_SOC_CHEST_GIL": 0xF0,
    "MSG_SOC_CHEST_FULL": 0xF1,
    "MSG_SOC_CHEST_EMPTY": 0xF2,
}
MOST_FLOORS = 40
FLOOR_KEY = re.compile(r"^MSG_MAP_NAME_SOC_B(\d\d)(_SAFE)?$")
FLOOR_MAP_KEY = re.compile(r"^MSG_MAP_NAME_SOC_M(\d+)$")
MAPS_FROM = 780  # an added map's id less its Dawn of Souls number
MAP_TABLE, CAN_SAVE, YES = "map.csv", "save_availability", "1"
CONTENT_TABLE, NAME, DESCRIPTION = "content.csv", "mes_id_name", "mes_id_description"
NO_KEY = "None"

# one script of an event: event, map, and what tells it from the event's others
SCRIPT = re.compile(
    r"^(?P<family>sc_soc_ev_(?P<event>[0-9a-f]{4})_(?P<map>[0-9a-f]{2})(?:_k(?P<config>\d+))?"
    r"(?:_\d+_\d+)?(?:_n(?P<npc>\d\d))?(?:_at_n\d\d)?)(?:_\d{1,2})?$"
)
EVENT_LINE = re.compile(
    r"^MSG_SOC_EV_(?P<event>[0-9A-F]{4})(?:_K(?P<config>\d+)|_(?P<map>[0-9A-F]{2}))?"
    r"(?:_N(?P<npc>\d\d))?(?:_P(?P<pattern>\d))?_(?P<n>\d+)$"
)
FIRST_LINE = re.compile(r"^MSG_SOC_(?:EV|SHOP|BARRED)_([0-9A-F]{4})(?:_LOCK)?$")
STATUE = re.compile(r"^MSG_SOC_STATUE_(\d\d)$")
FIRST_STATUE_EVENT, STATUES = 0x23F5, 4
BOSS_LINE = re.compile(r"^MSG_SOC_BOSS_(\d\d)_(?:B(\d+)_|(W))?(\d+)$")
MEGALIXIR = re.compile(r"^MSG_ITEM_(NAME|INF)_SOC_01$")
MEGALIXIR_ITEM = 8
RECORD = re.compile(r"^MSG_SOC_(KEY|ITEM|WEAPON|ARMOR)_(NAME|INF)_(\d+)$")
RECORD_KINDS = {
    "KEY": "key_item",
    "ITEM": "item",
    "WEAPON": "weapon",
    "ARMOR": "armor",
}
RECORD_FIELDS = {"NAME": "name", "INF": "text"}
# other keys ending in a number: the table, and what is to be added for the record's index
NUMBERED = {
    "MSG_SOC_MON_NAME_": ("monsters", 0),
    "MSG_SOC_ABI_NAME_": ("spells", 0),
    "MSG_MAP_NAME_SOC_0": ("dungeons", -1),
    "MSG_SOC_CHOICE_": (sl.CHOICE_TABLE, 0),
}
TASK_LINES = {
    "MSG_SOC_TRIAL_ASK": layout.TRIAL_TEXTS["ask"],
    "MSG_SOC_TRIAL_LEFT": layout.TRIAL_TEXTS["left_3"],
    "MSG_SOC_TRIAL_T_ASK": layout.TRIAL_TEXTS["ask"],
    "MSG_SOC_TRIAL_T_LEFT3": layout.TRIAL_TEXTS["left_3"],
    "MSG_SOC_TRIAL_T_LEFT2": layout.TRIAL_TEXTS["left_2"],
    "MSG_SOC_TRIAL_T_LEFT1": layout.TRIAL_TEXTS["left_1"],
    "MSG_SOC_BEAVER_ASK": layout.BEAVER_TEXTS["ask"],
    "MSG_SOC_BEAVER_AGAIN": layout.BEAVER_TEXTS["again"],
    "MSG_SOC_BEAVER_T_ASK": layout.BEAVER_TEXTS["ask"],
    "MSG_SOC_BEAVER_T_AGAIN": layout.BEAVER_TEXTS["again"],
}
NUMBERED_LINES = CHEST_LINES | TASK_LINES
# what a script says where a task's command puts its line in the box: the command, and which line
TASK_SAID = {
    (TRIAL_OP, 0): "MSG_SOC_TRIAL_ASK",
    (TRIAL_OP, 1): "MSG_SOC_TRIAL_LEFT",
    (BEAVER_OP, 0): "MSG_SOC_BEAVER_ASK",
    (BEAVER_OP, 1): "MSG_SOC_BEAVER_AGAIN",
}

# lines no script of these events asks for by their place: those the event says a second time on its other
# way (soc_inns.event_lines)
SPARE = {0x138A: frozenset({5, 6})}
# the airship's line is said by the scene the palm starts (soc_world.airship_scene)
SAID_IN_A_SCENE = frozenset({0x23D1, 0x23D2, 0x23D3})
# FF1 PR's own flow (its inn and chapel) has the event's lines at other places. The inn: ask; turned down; too
# little gil; good night. The chapel: nobody fallen; whom; one fallen; the price; too little gil; arise.
INN_ORDER = [0, 2, 3, 1]
FF1_PR_ORDER = {0x138A: [0, 4, 1, 2, 7, 3], 0x233C: INN_ORDER, 0x23F4: INN_ORDER}

# the folder of the item table for a game that does not take a spell from the plugin
WITHOUT_CASTS = "without-casts"
PACKS = "packs"  # the one row that counts beside a picture of another mod's
Source = tuple[sl.Ref, sl.Ref | None]  # a line, and the name its %0 is filled with


@dataclass
class Asked:
    """What the mod asks for: every key, and each event script family's keys in their order."""

    keys: set[str] = field(default_factory=set)
    scripts: dict[str, list[str]] = field(default_factory=dict)


def asked_for(mod: Path) -> Asked:
    """Every key the mod's scripts, tables and data files name, and those its plugin does."""
    out = Asked(set(CHEST_LINES))
    for n in range(1, MOST_FLOORS + 1):
        out.keys |= {f"MSG_MAP_NAME_SOC_B{n:02d}", f"MSG_MAP_NAME_SOC_B{n:02d}_SAFE"}
    for path in sorted(mod.rglob("*")):
        inside = path.relative_to(mod).parts
        if path.suffix not in DATA_FILES or TEXT_FOLDERS & set(inside):
            continue
        keys = KEY.findall(path.read_text(encoding="utf-8-sig"))
        out.keys |= set(keys) - KEY_STARTS
        if script := SCRIPT.match(path.stem):
            out.scripts.setdefault(script["family"], []).extend(keys)
    return out


def source(key: str, original: Original, first: dict[sl.Ref, str]) -> Source | None:
    """The one string of the ROM a key stands for; None: it stands for none (``first``: the strings of
    the ROM's first language)."""
    if m := EVENT_LINE.match(key):
        npc = int(m["npc"]) if m["npc"] else None
        event = int(m["event"], 16)
        slot = at(original.slots(event, npc), int(m["n"]))
        line = at(list(slot.ids), int(m["pattern"] or 0)) if slot else None
        if line is None:
            return None
        ref = sl.Ref(sl.DIALOGUE, line)
        config = int(m["config"]) if m["config"] else None
        filled = sl.ITEM_FIELD in first.get(ref, "")
        return ref, original.item(event, slot.place, config) if filled else None
    line = None
    if key in NUMBERED_LINES:
        line = NUMBERED_LINES[key]
    elif m := FIRST_LINE.match(key):
        said = [c for c in original.event(int(m[1], 16)) if c["op"] == "load_text"]
        line = said[0]["text"] if said else None
    elif m := STATUE.match(key):
        said = original.slots(FIRST_STATUE_EVENT + int(m[1]) - 1, None)
        line = said[0].ids[0] if said else None
    elif m := BOSS_LINE.match(key):
        line = original.boss_line(int(m[1]), m[2], bool(m[3]), int(m[4]))
    if line is not None:
        gil = sl.Ref(sl.GIL_TABLE, 0) if key == "MSG_SOC_CHEST_GIL" else None
        return sl.Ref(sl.DIALOGUE, line), gil
    if m := MEGALIXIR.match(key):
        index = layout.FIRST_NAME["item"] + MEGALIXIR_ITEM
        return sl.Ref("items", index, RECORD_FIELDS[m[1]]), None
    if m := RECORD.match(key):
        index = layout.FIRST_NAME[RECORD_KINDS[m[1]]] + int(m[3])
        return sl.Ref("items", index, RECORD_FIELDS[m[2]]), None
    for start, (table, add) in NUMBERED.items():
        if key.startswith(start) and (n := re.search(r"\d+$", key)):
            named = "name" if table == "spells" else ""
            return sl.Ref(table, int(n[0]) + add, named), None
    return None


def rows(mod: Path, table: str) -> Iterator[dict[str, str]]:
    """The mod's rows of a table, without those that count only in another version of the game or
    beside another mod's pictures."""
    for path in sorted(mod.rglob(table)):
        if {WITHOUT_CASTS, PACKS} & set(path.relative_to(mod).parts):
            continue
        with path.open(encoding="utf-8-sig", newline="") as f:
            yield from csv.DictReader(f)


def safe_maps(mod: Path) -> set[int]:
    """The maps where the mod's own table lets the party save."""
    return {int(r["id"]) for r in rows(mod, MAP_TABLE) if r.get(CAN_SAVE) == YES}


def anothers_description(mod: Path) -> list[tuple[str, str]]:
    """The added things whose row has the description of another."""
    return [
        (r[NAME], f"described by {r[DESCRIPTION]}")
        for r in rows(mod, CONTENT_TABLE)
        if MODS_OWN.search(r[NAME])
        and r[DESCRIPTION] not in (NO_KEY, r[NAME].replace("_NAME_", "_INF_"))
    ]


def floor_title(key: str, floors: dict[int, int], safe: set[int]) -> str | None:
    """The mod's own English a floor's key has to say; None: no floor's."""
    if m := FLOOR_KEY.match(key):
        return f"B{int(m[1])}{words.SAFE_MARK if m[2] else ''}"
    m = FLOOR_MAP_KEY.match(key)
    floor = floors.get(int(m[1]) - MAPS_FROM) if m else None
    if floor is None:
        return None
    if floor == 0:
        return words.SAFE_PLACE
    return f"B{floor}{words.SAFE_MARK if int(m[1]) in safe else ''}"


def script_faults(asked: Asked, original: Original) -> Iterator[tuple[str, str]]:
    """The event scripts that leave out a line of their event, say it out of order, or say another's."""
    for family, keys in sorted(asked.scripts.items()):
        script = SCRIPT.match(family)
        event = int(script["event"], 16)
        npc = int(script["npc"]) if script["npc"] else None
        slots = original.slots(event, npc)
        order: list[int] = []
        patterns: list[tuple[int, int]] = []  # a line of each pattern of the visit
        tasks = {n: TASK_SAID.get(s.task) for n, s in enumerate(slots) if s.task}
        for key in sorted({k for k in keys if keys.count(k) > 1}):
            yield family, f"says {key} more than once"
        for key in keys:
            m = EVENT_LINE.match(key)
            if m is None:
                n = next((n for n, k in tasks.items() if k == key), None)
                if n is None:
                    yield family, f"says {key}, no line of its event's"
                elif n not in order:
                    order.append(n)
                continue
            if int(m["event"], 16) != event or any(
                m[part] is not None
                and int(m[part], 16) != int(script[part] or "-1", 16)
                for part in ("npc", "config", "map")
            ):
                yield family, f"asks for another event's line, {key}"
            if int(m["n"]) not in order:
                order.append(int(m["n"]))
            if m["pattern"] is not None:
                patterns.append((int(m["n"]), int(m["pattern"])))
        said = {n for n, s in enumerate(slots) if s.ids or s.task}
        said -= SPARE.get(event, frozenset())
        if order != FF1_PR_ORDER.get(event, sorted(order)):
            yield family, f"says its event's lines in the order {order}"
        if (seen := list(dict.fromkeys(patterns))) != sorted(seen):
            yield family, f"says its patterns' lines in the order {seen}"
        if event in SAID_IN_A_SCENE:
            order += [
                n
                for n in said
                if f"MSG_SOC_EV_{event:04X}_{n}" in asked.keys and n not in order
            ]
        if set(order) != said:
            yield family, f"says lines {sorted(order)} of its event's {sorted(said)}"


def undescribed(asked: Asked, first: dict[sl.Ref, str]) -> list[str]:
    """The added things the ROM describes and the mod's tables do not (their description's key)."""
    out = []
    for key in sorted(asked.keys):
        m = RECORD.match(key)
        if m is None or m[2] != "NAME":
            continue
        index = layout.FIRST_NAME[RECORD_KINDS[m[1]]] + int(m[3])
        told = key.replace("_NAME_", "_INF_")
        if first.get(sl.Ref("items", index, "text")) and told not in asked.keys:
            out.append(told)
    return out


@dataclass
class Expected:
    """What the built text has to hold, and what is wrong with the mod before any text is read."""

    keys: set[str]
    sources: dict[str, Source]
    titles: dict[str, str]
    faults: list[tuple[str, str]]


def expected(
    mod: Path, gba_dir: Path, first: dict[sl.Ref, str], pr: Iterable[str]
) -> Expected:
    """``pr``: the keys FF1 PR's own text has."""
    asked, original, theirs = asked_for(mod), Original(gba_dir), set(pr)
    own = {k for k in asked.keys if MODS_OWN.search(k)}
    faults = [
        *script_faults(asked, original),
        *anothers_description(mod),
        *(
            (k, "described in the ROM, not in the mod")
            for k in undescribed(asked, first)
        ),
        *(
            (k, "asked for, and no text of FF1 PR's")
            for k in sorted(asked.keys - own - theirs)
        ),
    ]
    sources, titles = {}, {}
    floors, safe = original.floors(), safe_maps(mod)
    for key in own:
        found = source(key, original, first)
        if found is not None and found[0] in first:
            sources[key] = found
        elif (title := floor_title(key, floors, safe)) is not None:
            titles[key] = title
    return Expected(own, sources, titles, faults)


def repeated(path: Path) -> list[str]:
    """The keys a text file has more than once: the game keeps one of their lines."""
    seen: set[str] = set()
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        key = line.split("\t", 1)[0]
        if "\t" in line and key in seen:
            out.append(key)
        seen.add(key)
    return out
