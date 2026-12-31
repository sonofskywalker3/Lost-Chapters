"""The maps of a built mod as the checks need them: every object, where it
stands, and where the party can walk and stand to use it.

Read from the built files alone: ``entity_default`` and the ``ev_*`` sets, ``collision.json``, the
scripts beside them, ``map.csv`` and ``script.csv``, and the plugin's ``deals.json``.

What the walking rules rest on:
- collision ids are ``MapConstants.CollisionId`` (0 open, 1 solid, 2 to 7 a wall on some edges);
- an object drawn with a tile (a ``gid``: everything used here) has its bottom edge at ``y``, as
  Tiled saves it; a rectangle has its top edge there;
- the party meets only objects on its own layer, and a layer switch it steps on moves it to
  another;
- a person who walks steps aside, so never blocks (seen in the game).
"""

from __future__ import annotations

import csv
import heapq
import json
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from soc_sweep_script import FACINGS, Command

CELL_PX = 16
MASTER = Path("master/Assets/GameAssets/Serial/Data/Master")
MAP_FILES = "map_*/**/entity_default.json"
MAIN_SET = "entity_default"
EVENT_SETS = "ev_*.json"
RESIDENT = (
    "map_script"  # scripts the game looks up when a map's folder has none by the name
)

# MapConstants.ObjectType
ARRIVAL, EVENT_AREA, EXIT, SWITCH = 0, 2, 3, 4
ENTITY, PERSON, CHEST, DOOR, ANIMATED = 5, 6, 7, 8, 10
COUNTER, SHOP, BLOCKER = 16, 17, 19
AREAS = frozenset({EVENT_AREA, EXIT, SWITCH, DOOR})
FIGURES = frozenset({ENTITY, PERSON, CHEST, ANIMATED, SHOP})
# PropertyEntity.ActionId
DO_SCRIPT, DO_TALK, DO_CHEST, DO_SHOP = 2, 4, 6, 8
USED_BY_TALK = frozenset({DO_SCRIPT, DO_TALK, DO_CHEST, DO_SHOP})
WALKS = frozenset({2, 3})  # move_type of a person who moves about
ON_FOOT = "1"  # the party's own id in target_transportation_ids

LAYERS = {
    "BottomObject": "BottomCollision",
    "GroundObject": "GroundCollision",
    "UpperObject": "UpperCollision",
}
SWITCH_TO = {0: "BottomObject", 1: "GroundObject", 2: "UpperObject"}

STEPS = {"up": (0, -1), "right": (1, 0), "down": (0, 1), "left": (-1, 0)}
BACK = {"up": "down", "down": "up", "left": "right", "right": "left"}
OPEN, SOLID = 0, 1
# CollisionId 2 to 7: the edges it walls off
WALLS: dict[int, frozenset[str]] = {
    2: frozenset({"up"}),
    3: frozenset({"right"}),
    4: frozenset({"down"}),
    5: frozenset({"left"}),
    6: frozenset({"up", "down"}),
    7: frozenset({"left", "right"}),
}
# accept_action_direction's bits, by the side of the object the party stands on. 15 (every side)
# is the only value a talk object of this mod has; the order of the bits is not checked.
ALL_SIDES = 15
STEP_COST, AREA_COST = (
    1,
    1000,
)  # an event area is walked over only when there is no other way

Cell = tuple[int, int]
Spot = tuple[str, Cell]  # (object layer, cell)


@dataclass(frozen=True)
class Thing:
    """One object of a map."""

    set_name: str  # entity_default or the ev_* set it comes with
    order: int  # its place in the file
    entity: int
    name: str
    kind: int
    action: int
    layer: str
    cell: Cell
    size: Cell = (1, 1)
    script_id: int = 0
    script: str = ""  # the name script.csv gives script_id
    message: str = ""
    accepts: int = ALL_SIDES
    solid: bool = False
    walks: bool = False
    object_id: int = 0
    flag: int = 0  # a chest's
    to_map: int = 0
    to_point: int = 0
    to_layer: str = ""

    @property
    def talked_to(self) -> bool:
        return self.kind in FIGURES and self.action in USED_BY_TALK

    @property
    def stepped_on(self) -> bool:
        return self.kind in AREAS

    def cells(self) -> Iterator[Cell]:
        for dy in range(self.size[1]):
            for dx in range(self.size[0]):
                yield self.cell[0] + dx, self.cell[1] + dy


@dataclass
class Map:
    id: int
    name: str
    own_script: str
    width: int = 0
    height: int = 0
    collision: dict[str, list[int]] = field(default_factory=dict)  # object layer -> ids
    things: list[Thing] = field(default_factory=list)
    scripts: dict[str, list[Command]] = field(default_factory=dict)

    def arrivals(self) -> list[Thing]:
        return [t for t in self.things if t.kind == ARRIVAL]

    def value(self, spot: Spot) -> int:
        layer, (x, y) = spot
        data = self.collision.get(layer)
        if data is None or not (0 <= x < self.width and 0 <= y < self.height):
            return SOLID
        return data[y * self.width + x]


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def script_names(roots: Iterable[Path], table: str = "script.csv") -> dict[int, str]:
    """script_id -> script name; a later root's rows win (the export first, then the mod). A map's
    own script is named in a table of its own, ``map_script.csv``."""
    return {
        int(r["id"]): r["script_name"]
        for root in roots
        for r in rows(root / MASTER / table)
        if r.get("id", "").isdigit()
    }


def _solid(kind: int, p: dict[str, Any]) -> bool:
    if kind in (PERSON, SHOP):
        return p.get("move_type") not in WALKS
    if kind == BLOCKER:
        ids = [i for i in str(p.get("target_transportation_ids") or "").split(",") if i]
        return not ids or ON_FOOT in ids
    return kind in FIGURES and bool(p.get("collision"))


def things(data: dict[str, Any], set_name: str, names: dict[int, str]) -> list[Thing]:
    """The objects of one entity file, in its order."""
    out: list[Thing] = []
    for layer in data.get("layers", []):
        for o in layer.get("objects", []) or []:
            p = {q["name"]: q.get("value") for q in o.get("properties", [])}
            kind = int(p.get("object_type", -1))
            top = -1 if "gid" in o else 0
            script_id = int(p.get("script_id") or 0)
            out.append(
                Thing(
                    set_name=set_name,
                    order=len(out),
                    entity=int(p.get("entity_id") or 0),
                    name=str(o.get("name", "")),
                    kind=kind,
                    action=int(p.get("action_id") or 0),
                    layer=str(layer.get("name", "")),
                    cell=(int(o["x"] // CELL_PX), int(o["y"] // CELL_PX) + top),
                    size=(
                        max(1, int(o.get("width") or 0) // CELL_PX),
                        max(1, int(o.get("height") or 0) // CELL_PX),
                    )
                    if kind in AREAS
                    else (1, 1),
                    script_id=script_id,
                    script=names.get(script_id, "") if script_id else "",
                    message=str(p.get("message_key") or ""),
                    accepts=int(p.get("accept_action_direction", ALL_SIDES)),
                    solid=_solid(kind, p),
                    walks=kind == PERSON and p.get("move_type") in WALKS,
                    object_id=int(p.get("object_id") or 0),
                    flag=int(p.get("flag_id") or 0),
                    to_map=int(p.get("map_id") or 0),
                    to_point=int(p.get("point_id") or 0),
                    to_layer=SWITCH_TO.get(p.get("layer"), "")
                    if kind == SWITCH
                    else "",
                )
            )
    return out


def load_map(
    row: dict[str, str], folder: Path, names: dict[int, str], own: dict[int, str]
) -> Map:
    script = own.get(int(row.get("script_id") or 0), "")
    m = Map(int(row["id"]), row["map_name"], script)
    for path in [folder / f"{MAIN_SET}.json", *sorted(folder.glob(EVENT_SETS))]:
        m.things += things(_read(path), path.stem, names)
    walls = folder / "collision.json"
    if walls.exists():
        data = _read(walls)
        by_name = {layer["name"]: layer for layer in data.get("layers", [])}
        for layer, collision in LAYERS.items():
            if found := by_name.get(collision):
                m.collision[layer] = found["data"]
                m.width, m.height = found["width"], found["height"]
    for path in sorted(folder.glob("sc_*.json")):
        m.scripts[path.stem] = _read(path).get("Mnemonics", [])
    return m


def load_mod(mod: Path, export: Path | None = None) -> list[Map]:
    """Every map the mod's files hold, in id order. ``export``: the game's own files, for a script
    the mod's maps run that the mod does not carry."""
    roots = [r for r in (export, mod) if r is not None]
    names, own = script_names(roots), script_names(roots, "map_script.csv")
    by_name = {r["map_name"]: r for r in rows(mod / MASTER / "map.csv")}
    resident: dict[str, list[Command]] = {}
    for root in roots:
        for path in root.glob(f"{RESIDENT}/**/sc_*.json"):
            data = _read(path)
            if isinstance(data, dict):
                resident[path.stem] = data.get("Mnemonics", [])
    out = []
    for path in mod.glob(MAP_FILES):
        row = by_name.get(path.parent.name)
        if row is not None:
            m = load_map(row, path.parent, names, own)
            m.scripts = {**resident, **m.scripts}
            out.append(m)
    return sorted(out, key=lambda m: m.id)


# ---------------------------------------------------------------------- walking


@dataclass
class Ways:
    """Where the party can stand on a map, and how it gets there from an arrival point."""

    came: dict[Spot, tuple[Spot, str] | None]
    start: dict[Spot, int]  # the arrival point (its object id) each way begins at
    cost: dict[Spot, int]

    def path(self, spot: Spot) -> list[str]:
        """The steps from the arrival point to ``spot``."""
        out = []
        while (prev := self.came[spot]) is not None:
            spot, side = prev
            out.append(side)
        return out[::-1]


def can_cross(m: Map, spot: Spot, side: str) -> bool:
    """Whether no wall stands between ``spot`` and the cell beside it, on one layer."""
    layer, (x, y) = spot
    dx, dy = STEPS[side]
    here, there = m.value(spot), m.value((layer, (x + dx, y + dy)))
    if SOLID in (here, there):
        return False
    return side not in WALLS.get(here, ()) and BACK[side] not in WALLS.get(there, ())


def walk(
    m: Map,
    present: Iterable[Thing],
    sources: Iterable[tuple[Spot, int]] | None = None,
    avoid: Collection[Cell] = (),
) -> Ways:
    """Every spot the party reaches with ``present`` on the map, from the arrival points (or from
    ``sources``). Leaving the map ends a way; an event area is entered but walked over only when
    nothing else leads on."""
    solid: set[Spot] = set()
    ends: set[Spot] = set()
    areas: set[Spot] = set()
    switches: dict[Spot, str] = {}
    for t in present:
        spots = [(t.layer, c) for c in t.cells()]
        if t.solid:
            solid.update(spots)
        elif t.kind == EXIT:
            ends.update(spots)
        elif t.kind == EVENT_AREA:
            areas.update(spots)
        elif t.kind == SWITCH and t.to_layer:
            switches.update(dict.fromkeys(spots, t.to_layer))
    if sources is None:
        points = [((a.layer, a.cell), a.object_id) for a in m.arrivals()]
        # a figure may stand on an arrival point (a statue that shuts the way): not to begin there
        sources = [p for p in points if p[0] not in solid] or points
    ways = Ways({}, {}, {})
    queue: list[tuple[int, Spot]] = []
    for spot, point in sources:
        if spot not in ways.cost:
            ways.came[spot], ways.start[spot], ways.cost[spot] = None, point, 0
            heapq.heappush(queue, (0, spot))
    while queue:
        cost, spot = heapq.heappop(queue)
        if cost > ways.cost[spot] or (spot in ends and ways.came[spot] is not None):
            continue
        layer, (x, y) = spot
        for side in FACINGS:
            if not can_cross(m, spot, side):
                continue
            cell = (x + STEPS[side][0], y + STEPS[side][1])
            entered = (layer, cell)
            if entered in solid or cell in avoid:
                continue
            new = (switches.get(entered, layer), cell)
            price = cost + (AREA_COST if entered in areas else STEP_COST)
            if price < ways.cost.get(new, price + 1):
                ways.came[new], ways.cost[new] = (spot, side), price
                ways.start[new] = ways.start[spot]
                heapq.heappush(queue, (price, new))
    return ways


@dataclass(frozen=True)
class Side:
    """A cell and a facing from which an object is used; an area is used by stepping onto it."""

    cell: Cell
    facing: str
    across: bool = False  # over a counter


def sides(m: Map, thing: Thing, present: Collection[Thing]) -> list[Side]:
    """Every side a figure could be talked to from, walls and other objects aside."""
    counters = {
        (t.layer, t.cell) for t in present if t.kind == COUNTER
    }  # a counter lets the talk through to the next cell
    out = []
    x, y = thing.cell
    for facing in FACINGS:
        dx, dy = STEPS[facing]
        near = (x - dx, y - dy)
        out.append(Side(near, facing))
        if (thing.layer, near) in counters:
            out.append(Side((x - 2 * dx, y - 2 * dy), facing, across=True))
    return [s for s in out if m.value((thing.layer, s.cell)) != SOLID]
