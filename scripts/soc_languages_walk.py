"""The files of a built Soul of Chaos mod that name a text key, and every place of them that does, for
``soc_languages_places``."""

from __future__ import annotations

import csv
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any

import soc_fiends
import soc_languages_keys as keys

Cell = tuple[int, int]
TILE = 16
UNREAD = frozenset({".png"})
TEXT_NAME = re.compile(r"^(system|story_cha)_[a-z]+\.txt$")
GIL_LINE, ITEM_LINE = "MSG_SOC_CHEST_GIL", "MSG_SOC_CHEST_ITEM"

PLUGIN = Path(__file__).resolve().parents[1] / "plugins" / "SoulOfChaos"
PLUGIN_LITERAL = re.compile(r'(?:(\w+)\s*=\s*)?\$?"(MSG_[A-Za-z0-9_]*)')
# file, constant ("": written in place), key or the start of one
PLUGIN_KEYS = frozenset(
    {
        ("ChestLines.cs", "FullKey", "MSG_SOC_CHEST_FULL"),
        ("ChestLines.cs", "EmptyKey", "MSG_SOC_CHEST_EMPTY"),
        ("Visits.cs", "GilMessage", GIL_LINE),
        ("Visits.cs", "ItemMessage", ITEM_LINE),
        ("VisitLogic.cs", "", "MSG_MAP_NAME_SOC_B"),
        ("RaiseLine.cs", "TheirKey", "MSG_MAP0A01_07"),  # whom to raise (soc_inns)
        ("RaiseLine.cs", "OwnKeys", "MSG_SOC_"),
    }
)


@dataclass(frozen=True)
class Place:
    """One place that names a key: the file, and the way to it (names and numbers) inside."""

    path: Path
    way: tuple[str | int, ...]
    key: str


@dataclass
class Thing:
    """An object of a map with a text key: its map's number (None: not one of the mod's), its file, cell
    and properties."""

    map: int | None
    path: Path
    cell: Cell
    values: dict[str, Any] = field(default_factory=dict)

    @property
    def where(self) -> str:
        x, y = self.cell
        return f"{self.path.parent.name}/{self.path.stem} ({x}, {y})"


def objects_of(path: Path, data: Any, number: int | None) -> Iterator[Thing]:
    """The objects of one of a map's files (``number``: the map's)."""
    for layer in data.get("layers", []) if isinstance(data, dict) else []:
        for obj in layer.get("objects", []):
            values = {p["name"]: p["value"] for p in obj.get("properties", [])}
            # an object drawn as a tile stands on the row above its own y
            row = obj["y"] // TILE - ("gid" in obj)
            yield Thing(number, path, (obj["x"] // TILE, row), values)


def _strings(data: Any, way: tuple[str | int, ...] = ()) -> Iterator[tuple[tuple, str]]:
    if isinstance(data, str):
        yield way, data
    elif isinstance(data, list):
        for n, one in enumerate(data):
            yield from _strings(one, (*way, n))
    elif isinstance(data, dict):
        for name, one in data.items():
            if keys.KEY.search(name):
                yield (*way, name), name
            yield from _strings(one, (*way, name))


class Mod:
    """The files of a built mod that name a text key, read once."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.data: dict[Path, Any] = {}
        self.odd: list[Path] = []  # with a key in them, and of no kind that is read
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            if path.suffix in UNREAD or TEXT_NAME.match(path.name):
                continue
            raw = path.read_bytes()
            if b"MSG_" not in raw:
                continue
            if path.suffix == ".json":
                self.data[path] = json.loads(raw.decode("utf-8-sig"))
            elif path.suffix != ".csv":
                self.odd.append(path)
        self.maps = {
            r["map_name"]: int(r["id"]) - keys.MAPS_FROM
            for r in keys.rows(folder, keys.MAP_TABLE)
            if r.get("map_name")
        }

    def places(self) -> Iterator[Place]:
        for path, data in self.data.items():
            for way, text in _strings(data):
                for key in keys.KEY.findall(text):
                    yield Place(path, way, key)
        for path in sorted(self.folder.rglob("*.csv")):
            with path.open(encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    for column, text in row.items():
                        for key in keys.KEY.findall(str(text or "")):
                            yield Place(path, (column, str(row.get("id"))), key)

    @cached_property
    def things(self) -> list[Thing]:
        # the fiends' rooms are the game's own, with its own lines and titles: one arrival is added
        own = {room.name for room in soc_fiends.ROOMS}
        return [
            t
            for path, data in self.data.items()
            if path.parent.name not in own
            for t in objects_of(path, data, self.maps.get(path.parent.name))
        ]


def plugin_faults(source: Path) -> Iterator[tuple[str, str]]:
    """The keys written in the plugin's code that are not those it is known to name, and those gone."""
    found = set()
    for path in sorted(source.rglob("*.cs")):
        if {"obj", "bin"} & set(path.relative_to(source).parts):
            continue
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            code = line.split("//", 1)[0]
            found |= {(path.name, n, k) for n, k in PLUGIN_LITERAL.findall(code)}
    for file, name, key in sorted(found ^ PLUGIN_KEYS):
        gone = (file, name, key) in PLUGIN_KEYS
        yield (
            f"plugin {file} {name}".rstrip(),
            f"{'no longer' if gone else 'now'} {key}",
        )
