"""Redraw a Dawn of Souls (GBA) floor as an FF1 Pixel Remaster map, in the PR's own tiles.

The PR redrew FF1's dungeons on the GBA's grid, cell for cell: a vanilla floor is the same size on
both, and each GBA tile id stands for one PR cell stack (four tile layers and two collision layers)
in 99.6-99.9% of cells (Cavern of Earth B1-B5, FF1 PR 1.2.1.0 against Dawn of Souls USA). So a table
learned from the base game's floors redraws a Soul of Chaos floor that uses the same GBA tileset.

Inputs are the player's own files: the GBA map JSON written by ``scripts/legacy/ff1`` and the PR
map folders of their Magicite export. Nothing from either game is stored here.
"""

from __future__ import annotations

import collections
import copy
import json
import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import soc_inputs
import soc_languages
import soc_pages

log = logging.getLogger("soc_floor")

TILE_LAYERS = ("BottomLayer", "GroundLayer", "UpperLayer", "CeilLayer")
COLLISION_LAYERS = ("BottomCollision", "UpperCollision")
TILE_PX = 16
OUTSIDE_TILE = 0  # GBA tile 0: outside the floor
BLOCKED_ALL = 15  # GBA collision: no edge can be crossed

# entity_default object types and minimap icons (FF1 PR 1.2.1.0)
OBJ_POINT_IN = 0
OBJ_TILE_ANIM = 1
OBJ_GOTO_MAP = 3
OBJ_LAYER_SWITCH = 4
OBJ_TREASURE = 7
OBJ_OPEN_TRIGGER = 8
OBJ_MINIMAP = 18
# links a door to the arrival point outside it: Exit and Teleport return there (TelepoCache)
OBJ_TELEPO = 20
MINIMAP_STAIRS = 2
# an arrival point's banner: the area's name alone, or the area's name and the point's title
TITLE_AREA_ONLY, TITLE_AREA_AND_FLOOR = 2, 1
# the same places without the banner (FF1 PR's own Silence types): the save list and the menu read the
# place an arrival sets, and type 0 leaves the floor's name empty
QUIET_TITLES = {TITLE_AREA_AND_FLOOR: 4, TITLE_AREA_ONLY: 5}
# The party walks the corridors on the upper layer and the insides of rooms on the bottom one
LAYER_UPPER = "UpperObject"
LAYER_BOTTOM = "BottomObject"
LAYER_GROUND = "GroundObject"  # a town's one walking layer
LAYER_MINIMAP = "MinimapObject"
SWITCH_TO_BOTTOM, SWITCH_TO_UPPER = 0, 2  # a layer switch's ``layer``
# (BottomCollision, UpperCollision) of a cell the party may walk on, outside and inside a room
OPEN_OUTSIDE = (1, 0)
OPEN_IN_ROOM = (0, 1)
OPEN_BOTH = (0, 0)  # a room door and the cell below it: the party changes layer there
DOORWAY_ROWS = (0, 1)

# A room door is five objects, at these rows from the GBA door cell (every door on the Cavern of
# Earth's five floors and the Giant's Cave, FF1 PR 1.2.1.0): the door's opening animation (on the
# row above), a trigger that plays it from either side, and the switches between the corridor's
# layer and the room's: into the room on the door cell, out of it on the cell below.
# (object layer, object type, properties the template must have, row offset, name)
ROOM_DOOR_PARTS = (
    (LAYER_BOTTOM, OBJ_TILE_ANIM, {"reverse": True}, -1, "TileAnimRegion"),
    (LAYER_BOTTOM, OBJ_OPEN_TRIGGER, {}, 0, "OpenTrigger"),
    (LAYER_BOTTOM, OBJ_LAYER_SWITCH, {"layer": SWITCH_TO_UPPER}, 1, "ToUpper"),
    (LAYER_UPPER, OBJ_OPEN_TRIGGER, {}, 0, "OpenTrigger"),
    (LAYER_UPPER, OBJ_LAYER_SWITCH, {"layer": SWITCH_TO_BOTTOM}, 0, "ToBottom"),
)

# A chest (every chest on the Cavern of Earth's floors, FF1 PR 1.2.1.0): the chest object on its
# cell and, on the row above, its lid's animation, whose object_id the chest links to (100 and up)
CHEST_LID_FIRST_ID = 100
CHEST_LID_ROW = -1
# a chest's line: Dawn of Souls' own, dialogue 0xF0 (seen in BizHawk; the gil line written the same
# way, inferred) in place of FF1 PR's, which words it differently
MSG_CHEST_ITEM = "MSG_SOC_CHEST_ITEM"
MSG_CHEST_GIL = "MSG_SOC_CHEST_GIL"
# a chest's other two lines: Dawn of Souls' dialogue 0xF1 and 0xF2 (USA ROM) in place of FF1 PR's
# MSG_OTHER_13 / MSG_OTHER_14, which the plugin swaps in on Soul of Chaos maps (Chests.cs)
MSG_CHEST_FULL = "MSG_SOC_CHEST_FULL"
MSG_CHEST_EMPTY = "MSG_SOC_CHEST_EMPTY"
CHEST_LINES = {  # key -> its line in the ROM's dialogue
    MSG_CHEST_ITEM: 0xF0,
    MSG_CHEST_GIL: 0xF0,
    MSG_CHEST_FULL: 0xF1,
    MSG_CHEST_EMPTY: 0xF2,
}
ITEM_NAME = "(ITEM_N)"  # FF1 PR fills it with the chest's item
GIL_CONTENT_ID = 1

Stack = tuple[int, ...]  # the four tile layers' gids, then the two collision values
Cell = tuple[int, int]


@dataclass(frozen=True)
class Schema:
    """The data layers a PR map has, in the order a stack holds them: tile layers, then collision."""

    tiles: tuple[str, ...] = TILE_LAYERS
    collision: tuple[str, ...] = COLLISION_LAYERS


DEFAULT_SCHEMA = Schema()


def chest_text(gba_dir: Path) -> dict[str, str]:
    """The chests' lines, from the player's ROM: its %0 is the item, or the amount and the gil word."""
    lang = soc_inputs.rom_languages(gba_dir)[0]
    rom = soc_languages.load(gba_dir, lang)
    gil = soc_languages.AMOUNT + rom[soc_languages.GIL_TABLE][0]
    out = {}
    for key, index in CHEST_LINES.items():
        line = soc_pages.windows(rom[soc_languages.DIALOGUE][index], lang)
        if not line.strip():
            raise ValueError(f"{lang}: dialogue 0x{index:X}, a chest's line, is empty")
        fill = gil if key == MSG_CHEST_GIL else ITEM_NAME
        out[key] = line.replace(soc_languages.ITEM_FIELD, fill)
    return out


def dungeon_names(gba_dir: Path, keys: dict[int, str]) -> dict[str, str]:
    """The dungeons' names, from the player's ROM; ``keys``: the text key of each dungeon number."""
    lang = soc_inputs.rom_languages(gba_dir)[0]
    names = soc_languages.load(gba_dir, lang)["dungeons"]
    return {key: soc_languages.name_text(names[n], lang) for n, key in keys.items()}


# A map without a collision layer its group's other maps have (Mount Gulg B1 has no
# BottomCollision: no rooms) is taken as blocked there; a missing tile layer as empty
MISSING_COLLISION = 1
MISSING_TILE = 0


def schema_of(tilemap: dict[str, Any], collision: dict[str, Any]) -> Schema:
    return Schema(
        tuple(named_layers(tilemap["layers"])), tuple(named_layers(collision["layers"]))
    )


@dataclass
class TileTable:
    """GBA tile id -> the PR cell stack the base game draws for it."""

    stacks: dict[int, Stack] = field(default_factory=dict)
    schema: Schema = DEFAULT_SCHEMA
    agreement: float = 0.0
    # GBA collision value -> the stack most often drawn for a cell with it (for unknown tiles)
    by_collision: dict[int, Stack] = field(default_factory=dict)

    def stack(self, tile: int, fallback: dict[int, int]) -> Stack | None:
        if tile in self.stacks:
            return self.stacks[tile]
        other = fallback.get(tile)
        return self.stacks.get(other) if other is not None else None

    def stand_in(self, collision: int) -> Stack | None:
        """For a tile the base floors never use: a common tile that blocks or lets through alike."""
        return self.by_collision.get(collision)


def pr_layers(map_dir: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    tilemap = json.loads((map_dir / "tilemap.json").read_text(encoding="utf-8"))
    collision = json.loads((map_dir / "collision.json").read_text(encoding="utf-8"))
    entity = json.loads((map_dir / "entity_default.json").read_text(encoding="utf-8"))
    return tilemap, collision, entity


def named_layers(layers: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Tile layers by name, also inside group layers."""
    out: dict[str, dict[str, Any]] = {}
    for layer in layers:
        if "data" in layer:
            out[layer["name"]] = layer
        out.update(named_layers(layer.get("layers", [])))
    return out


def cell_stacks(
    tilemap: dict[str, Any],
    collision: dict[str, Any],
    schema: Schema = DEFAULT_SCHEMA,
) -> list[Stack]:
    tiles = named_layers(tilemap["layers"])
    coll = named_layers(collision["layers"])
    size = tilemap["width"] * tilemap["height"]
    columns = [
        tiles[n]["data"] if n in tiles else [MISSING_TILE] * size for n in schema.tiles
    ] + [_collision_layer(coll, n, size) for n in schema.collision]
    return [tuple(c[i] for c in columns) for i in range(size)]


WALK_LAYERS = ("UpperCollision", "GroundCollision")  # the layer walked outside rooms


def _collision_layer(
    coll: dict[str, dict[str, Any]], name: str, size: int
) -> list[int]:
    """A collision layer of a map for ``name``: its own; for the layer walked outside rooms, the
    one walking layer a map of the same group may have under the other name (the Flying
    Fortress mixes room-and-corridor floors with GroundCollision-only ones); else blocked."""
    if name in coll:
        return coll[name]["data"]
    if name in WALK_LAYERS:
        other = [n for n in WALK_LAYERS if n in coll]
        if other:
            return coll[other[0]]["data"]
    return [MISSING_COLLISION] * size


def learn(
    pairs: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]],
    schema: Schema = DEFAULT_SCHEMA,
    pit: frozenset[int] = frozenset(),
) -> TileTable:
    """``pairs``: (GBA map, PR tilemap, PR collision) of the same vanilla floor. Stacks hold the
    ``schema``'s layers (those of the map the new floors are drawn on). A stack drawn with a
    ``pit`` tile is taken only when every stack of the GBA tile has one."""
    seen: dict[int, collections.Counter[Stack]] = collections.defaultdict(
        collections.Counter
    )
    by_coll: dict[int, collections.Counter[Stack]] = collections.defaultdict(
        collections.Counter
    )
    for gba, tilemap, collision in pairs:
        if (gba["width"], gba["height"]) != (tilemap["width"], tilemap["height"]):
            raise ValueError(f"GBA map {gba.get('id')} is not the PR map's size")
        cells = zip(
            gba["tiles"],
            gba["collision"],
            cell_stacks(tilemap, collision, schema),
            strict=True,
        )
        for tile, coll, stack in cells:
            seen[tile][stack] += 1
            if tile != OUTSIDE_TILE:
                by_coll[coll][stack] += 1
    table = TileTable(schema=schema)
    table.by_collision = {c: n.most_common(1)[0][0] for c, n in by_coll.items()}
    agree = total = 0
    for tile, counts in seen.items():
        ranked = counts.most_common()
        stack, n = next(
            (c for c in ranked if pit.isdisjoint(c[0][: len(schema.tiles)])), ranked[0]
        )
        table.stacks[tile] = stack
        agree += n
        total += sum(counts.values())
    table.agreement = agree / total if total else 0.0
    return table


GBA_TILE_PX = 16
MAP_TYPE_DUNGEON = (
    1  # GBA map type whose tile 0 is the outside unless the tileset draws it
)


def tile0_drawn(tileset_image: Path) -> bool:
    """Whether a GBA tileset draws its tile 0 as something (not one flat colour): the Chaos
    Shrine's (tileset 11) draws floor there, most draw empty void."""
    from PIL import Image, ImageStat

    with Image.open(tileset_image) as im:
        cell = im.convert("RGB").crop((0, 0, GBA_TILE_PX, GBA_TILE_PX))
        return any(sd > 0 for sd in ImageStat.Stat(cell).stddev)


# GBA edge bits: moving (dx, dy) is stopped by (this cell's bit, the next cell's bit)
EDGE_STOPS = {(1, 0): (1, 2), (-1, 0): (2, 1), (0, 1): (4, 8), (0, -1): (8, 4)}


# A river the party crosses by canoe on some Soul of Chaos floors: terrain 9, with landing cells
# (terrain 0x10) on its banks. Checked on Dawn of Souls (USA), Whisperwind 0xC6: the party with
# the Canoe rides the purple river from a landing; without it, it cannot step on. The PR has no
# canoe inside a map, so the mod lets the party walk on the river (reduced).
CANOE_TERRAIN, LANDING_TERRAIN = 9, 0x10


def canoe_water(gba: dict[str, Any]) -> list[Cell]:
    """The cells of a floor's canoe river, if the floor has landings."""
    terrain = gba.get("terrain") or []
    if LANDING_TERRAIN not in terrain:
        return []
    w = gba["width"]
    return [(i % w, i // w) for i, t in enumerate(terrain) if t == CANOE_TERRAIN]


def with_canoe_water(gba: dict[str, Any]) -> dict[str, Any]:
    """``gba`` with its canoe river walkable (collision 0)."""
    cells = canoe_water(gba)
    if not cells:
        return gba
    w = gba["width"]
    coll = list(gba["collision"])
    for x, y in cells:
        coll[y * w + x] = 0
    return {**gba, "collision": coll, "canoe": cells}


def feature_cells(gba: dict[str, Any]) -> list[Cell]:
    """Where the party arrives or goes on a map: start points, exits, triggers, doors, chests."""
    floor = gba.get("floor") or {}
    things = [
        *floor.get("start_points", []),
        *floor.get("chest_slots", []),
        *gba.get("exits", []),
        *gba.get("triggers", []),
        *gba.get("doors", []),
    ]
    return [(t["x"], t["y"]) for t in things if "x" in t and "y" in t]


def floor_zero(gba: dict[str, Any]) -> frozenset[Cell]:
    """Cells drawn with GBA tile 0 that the party can walk onto from where it arrives or goes.
    Tile 0 is usually the outside of a floor, but some tilesets use it as a floor tile (the
    Chaos Shrine's, on Lifespring's 0x9E: checked on Dawn of Souls, the walk to the stairs
    crosses them)."""
    if gba.get("map_type") != MAP_TYPE_DUNGEON or not gba.get("tile0_drawn"):
        return frozenset()  # tile 0 drawn as empty void: the outside
    w = gba["width"]
    seen = reachable(gba, feature_cells(gba))
    return frozenset(c for c in seen if gba["tiles"][c[1] * w + c[0]] == OUTSIDE_TILE)


def reachable(
    gba: dict[str, Any], seeds: list[Cell], blocked: frozenset[Cell] = frozenset()
) -> set[Cell]:
    """Cells the party can walk to from ``seeds`` across the GBA's edges, not entering
    ``blocked``."""
    w, h = gba["width"], gba["height"]
    coll = gba["collision"]
    seen: set[Cell] = set()
    todo = [c for c in seeds if 0 <= c[0] < w and 0 <= c[1] < h]
    while todo:
        x, y = todo.pop()
        if (x, y) in seen or (x, y) in blocked or coll[y * w + x] == BLOCKED_ALL:
            continue
        seen.add((x, y))
        for (dx, dy), (mine, theirs) in EDGE_STOPS.items():
            nx, ny = x + dx, y + dy
            if not (0 <= nx < w and 0 <= ny < h) or (nx, ny) in seen:
                continue
            if coll[y * w + x] & mine or coll[ny * w + nx] & theirs:
                continue
            todo.append((nx, ny))
    return seen


def entered_from(gba: dict[str, Any], cell: Cell) -> frozenset[Cell]:
    """The cells beside ``cell`` that the GBA's edges let the party step onto it from."""
    w, h = gba["width"], gba["height"]
    coll = gba["collision"]
    x, y = cell
    out: set[Cell] = set()
    for (dx, dy), (mine, theirs) in EDGE_STOPS.items():
        nx, ny = x - dx, y - dy
        if not (0 <= nx < w and 0 <= ny < h) or coll[ny * w + nx] == BLOCKED_ALL:
            continue
        if not (coll[ny * w + nx] & mine or coll[y * w + x] & theirs):
            out.add((nx, ny))
    return frozenset(out)


def crosses_edge(gba: dict[str, Any]) -> bool:
    """Whether the party, from the floor's start points and without taking an exit, can walk across
    the map's edge. Dawn of Souls wraps every map's coordinates (seen 2026-12-01 on 0x88 and the
    desert 0x8B: a step left from column 0 lands on the last column); FF1 PR wraps only a map with
    loop_type 1, so such a floor needs it."""
    w, h = gba["width"], gba["height"]
    coll = gba["collision"]
    exits = frozenset(
        (t["x"], t["y"]) for t in gba.get("triggers", []) if t.get("type") == "trigger"
    )
    if gba.get("map_type") == MAP_TYPE_DUNGEON:
        # a dungeon's tile 0 is the void outside it unless the party walks it (floor_zero);
        # 0xC2's hole into the void (kept closed) would otherwise count
        walked = floor_zero(gba)
        exits |= frozenset(
            (i % w, i // w)
            for i, t in enumerate(gba["tiles"])
            if t == OUTSIDE_TILE and (i % w, i // w) not in walked
        )
    starts = [
        (s["x"], s["y"]) for s in (gba.get("floor") or {}).get("start_points", [])
    ]
    for x, y in reachable(gba, starts, exits):
        for (dx, dy), (mine, theirs) in EDGE_STOPS.items():
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h:
                continue
            nx, ny = nx % w, ny % h
            if (nx, ny) in exits or coll[ny * w + nx] == BLOCKED_ALL:
                continue
            if not (coll[y * w + x] & mine or coll[ny * w + nx] & theirs):
                return True
    return False


def convert(
    gba: dict[str, Any],
    table: TileTable,
    template_tilemap: dict[str, Any],
    template_collision: dict[str, Any],
    fallback: dict[int, int],
) -> tuple[dict[str, Any], dict[str, Any], list[tuple[int, int, int]]]:
    """The GBA floor drawn in PR tiles: (tilemap, collision, cells drawn with a stand-in as
    (x, y, tile)). A tile the base floors never use gets ``fallback``'s tile, else the most common
    tile with the same GBA collision, else the outside (blocked)."""
    w, h = gba["width"], gba["height"]
    # the outside of the floor: GBA tile 0 where the tileset has it (dungeons), else a tile
    # blocked on every side (a town interior's walls)
    empty = table.stacks.get(OUTSIDE_TILE) or table.by_collision.get(BLOCKED_ALL)
    if empty is None:
        raise ValueError("the table has no stack for the outside of a floor")
    missing: list[tuple[int, int, int]] = []
    stacks: list[Stack] = []
    inside = floor_zero(gba)
    for i, tile in enumerate(gba["tiles"]):
        if (i % w, i // w) in inside:
            # tile 0 used as floor: drawn below from a neighbour; meanwhile a stand-in
            s = table.stand_in(gba["collision"][i]) or empty
            stacks.append(s)
            continue
        s = table.stack(tile, fallback)
        if s is None:
            missing.append((i % w, i // w, tile))
            s = table.stand_in(gba["collision"][i]) or empty
        stacks.append(s)
    # tile 0 used as floor: drawn as a neighbouring floor cell with the same GBA collision (the
    # commonest stack with that collision can be a wall's on the base maps: Lifespring 0x9E was
    # blocked there); runs of tile 0 take it from the cells drawn before them
    todo = set(inside)
    n_tiles = len(table.schema.tiles)
    while todo:
        drawn = set()
        for x, y in sorted(todo):
            for dx, dy in EDGE_STOPS:
                nx, ny = x + dx, y + dy
                ok = 0 <= nx < w and 0 <= ny < h and (nx, ny) not in todo
                same = (
                    ok and gba["collision"][ny * w + nx] == gba["collision"][y * w + x]
                )
                # a neighbour the party walks on in the PR too (not a wall drawn there)
                walked = ok and PR_OPEN in stacks[ny * w + nx][n_tiles:]
                floor = ok and (
                    gba["tiles"][ny * w + nx] != OUTSIDE_TILE or (nx, ny) in inside
                )
                if same and walked and floor:
                    stacks[y * w + x] = stacks[ny * w + nx]
                    drawn.add((x, y))
                    break
        if not drawn:
            break
        todo -= drawn
    # its picture is the tile's own where FF1 PR's maps walk on it too: the neighbour's can be a wall's
    # shade or a ledge's notch
    own = table.stacks.get(OUTSIDE_TILE)
    if own is not None and PR_OPEN in own[n_tiles:]:
        for x, y in inside:
            i = y * w + x
            stacks[i] = (*own[:n_tiles], *stacks[i][n_tiles:])
    tilemap = copy.deepcopy(template_tilemap)
    collision = copy.deepcopy(template_collision)
    tilemap["width"], tilemap["height"] = w, h
    tiles, coll = named_layers(tilemap["layers"]), named_layers(collision["layers"])
    schema = table.schema
    for k, name in enumerate(schema.tiles):
        tiles[name]["data"] = [s[k] for s in stacks]
        tiles[name]["width"], tiles[name]["height"] = w, h
    for k, name in enumerate(schema.collision):
        coll[name]["data"] = [s[len(schema.tiles) + k] for s in stacks]
        for key in ("width", "height"):
            if key in coll[name]:
                coll[name][key] = w if key == "width" else h
    return tilemap, collision, missing


def _props(obj: dict[str, Any]) -> dict[str, Any]:
    return {p["name"]: p["value"] for p in obj.get("properties", [])}


def _set_props(obj: dict[str, Any], values: dict[str, Any]) -> None:
    for p in obj.get("properties", []):
        if p["name"] in values:
            p["value"] = values[p["name"]]


def _template(
    entity: dict[str, Any],
    layer: str,
    object_type: int,
    match: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The first object like ``want`` on ``layer``, else on any layer (the objects are the same
    on every layer: a town keeps its doors on GroundObject)."""
    want = {"object_type": object_type, **(match or {})}
    layers = sorted(entity["layers"], key=lambda lay: lay.get("name") != layer)
    for lay in layers:
        for obj in lay.get("objects", []):
            props = _props(obj)
            if all(props.get(k) == v for k, v in want.items()):
                return obj
    raise ValueError(f"no object like {want} to copy")


def without_unwalked_upper(entity: dict[str, Any], collision: dict[str, Any]) -> None:
    """Drop the upper object layer from a template whose collision has no upper layer (Lufenia's
    town maps): the party walks on the ground there, and events placed on the upper layer never
    fire (seen in FF1 PR 1.2.1.0 on the dancers' floor: its trigger at (27, 16) did nothing)."""

    def names_in(layers: list[dict[str, Any]]) -> set[str]:
        return {
            n
            for lay in layers
            for n in (lay.get("name"), *names_in(lay.get("layers", [])))
        }

    if "UpperCollision" in names_in(collision["layers"]):
        return
    names = {lay["name"] for lay in entity["layers"]}
    if LAYER_UPPER in names and LAYER_GROUND in names:
        entity["layers"] = [
            lay for lay in entity["layers"] if lay["name"] != LAYER_UPPER
        ]


def corridor_layer(layers: dict[str, dict[str, Any]]) -> str:
    """The object layer the party walks on outside rooms."""
    for name in (LAYER_UPPER, LAYER_GROUND, LAYER_BOTTOM):
        if name in layers:
            return name
    raise ValueError("the map has no object layer to walk on")


def room_cells(gba: dict[str, Any]) -> frozenset[Cell]:
    """The cells of a GBA map that are inside a room."""
    w = gba["width"]
    return frozenset((i % w, i // w) for i, r in enumerate(gba.get("room", [])) if r)


def open_cells(
    collision: dict[str, Any], cells: list[Cell], rooms: frozenset[Cell], width: int
) -> None:
    """Make ``cells`` walkable on the layer the party is on there: for a way out the GBA lets the
    party onto from one side only (an altar, blocked on three sides), which the PR's collision,
    open or shut, cannot say."""
    coll = named_layers(collision["layers"])
    for x, y in cells:
        values = OPEN_IN_ROOM if (x, y) in rooms else OPEN_OUTSIDE
        for name, value in _layer_values(coll, values):
            coll[name]["data"][y * width + x] = value


def _layer_values(
    coll: dict[str, dict[str, Any]], values: tuple[int, int]
) -> list[tuple[str, int]]:
    """(layer, value) to write for a cell: ``values`` on a map with the room and corridor layers;
    open on every layer of a map with one walking layer (a town's GroundCollision)."""
    if all(n in coll for n in COLLISION_LAYERS):
        return list(zip(COLLISION_LAYERS, values, strict=True))
    return [(n, 0) for n in coll]


def fit_rooms(
    collision: dict[str, Any], gba: dict[str, Any], rooms: frozenset[Cell]
) -> int:
    """Room cells the GBA lets the party walk on, made walkable on the room's layer where the
    tile table drew them as corridor (a tileset whose base maps have no rooms, as Mount Gulg's:
    Soul of Chaos puts rooms on it). Returns how many cells changed."""
    coll = named_layers(collision["layers"])
    if not all(n in coll for n in COLLISION_LAYERS) or not rooms:
        return 0
    w = gba["width"]
    bottom, upper = (coll[n]["data"] for n in COLLISION_LAYERS)
    changed = 0
    for x, y in rooms:
        i = y * w + x
        if gba["collision"][i] == 0 and (bottom[i], upper[i]) == OPEN_OUTSIDE:
            bottom[i], upper[i] = OPEN_IN_ROOM
            changed += 1
    return changed


GBA_FREE = 0
PR_OPEN, PR_BLOCKED = 0, 1


def open_free_cells(
    collision: dict[str, Any], gba: dict[str, Any], rooms: frozenset[Cell]
) -> int:
    """On a floor drawn in its own tileset's base tiles: a cell the GBA leaves free on every edge
    but whose drawn tile is blocked on both layers is opened on the layer of where it is (Whisperwind
    0xAB's 3x3 statue the party walks over on the GBA was a wall in FF1 PR 1.2.1.0). Returns how
    many cells changed."""
    coll = named_layers(collision["layers"])
    if not all(n in coll for n in COLLISION_LAYERS):
        return 0
    w = gba["width"]
    bottom, upper = (coll[n]["data"] for n in COLLISION_LAYERS)
    # only where the party gets to on the GBA: the outside is free there too
    walked = {
        c[1] * w + c[0]
        for c in reachable(gba, feature_cells(gba))
        if gba["tiles"][c[1] * w + c[0]] != OUTSIDE_TILE
    }
    changed = 0
    for i in sorted(walked):
        g = gba["collision"][i]
        if g == GBA_FREE and (bottom[i], upper[i]) == (PR_BLOCKED, PR_BLOCKED):
            bottom[i], upper[i] = (
                OPEN_IN_ROOM if (i % w, i // w) in rooms else OPEN_OUTSIDE
            )
            changed += 1
    return changed


def close_cells(collision: dict[str, Any], cells: list[Cell], width: int) -> None:
    """Shut ``cells`` on every collision layer: Dawn of Souls' solid objects (a type-4 feature
    with no event: a gravestone, a dome, a barred house door), which block the party."""
    for lay in named_layers(collision["layers"]).values():
        for x, y in cells:
            lay["data"][y * width + x] = PR_BLOCKED


def close_blocked_cells(collision: dict[str, Any], gba: dict[str, Any]) -> int:
    """On a floor drawn in its own tileset's base tiles: a cell the GBA blocks on every side
    but whose drawn tile is open on a layer is shut on both (the mirror of ``open_free_cells``;
    Lifespring 0xA2's pillars drawn as open corridor made its stairs 39 steps away, 105 on
    Dawn of Souls). Doors and doorways opened later stay open. Returns how many cells changed."""
    coll = named_layers(collision["layers"])
    if not all(n in coll for n in COLLISION_LAYERS):
        return 0
    bottom, upper = (coll[n]["data"] for n in COLLISION_LAYERS)
    changed = 0
    for i, g in enumerate(gba["collision"]):
        if g == BLOCKED_ALL and PR_OPEN in (bottom[i], upper[i]):
            bottom[i], upper[i] = PR_BLOCKED, PR_BLOCKED
            changed += 1
    return changed


def fit_two_layers(
    collision: dict[str, Any], gba: dict[str, Any], rooms: frozenset[Cell]
) -> int:
    """On a floor drawn in another tileset's closest tiles, the GBA's passability on both
    layers: a free cell is walkable on the layer of where it is (a room's or the corridor's), a
    cell blocked on every side is blocked on both; cells blocked on some edges keep the drawn
    tile's. Returns how many cells changed."""
    coll = named_layers(collision["layers"])
    if not all(n in coll for n in COLLISION_LAYERS):
        return 0
    w = gba["width"]
    bottom, upper = (coll[n]["data"] for n in COLLISION_LAYERS)
    # the outside (tile 0) is never ground unless the floor walks on it (``floor_zero``): its
    # edge bits can leave it open (Hellfire 0x90's black chasm, collision 3)
    tiles = gba.get("tiles")
    walked_zero = floor_zero(gba) if tiles else frozenset()
    changed = 0
    for i, g in enumerate(gba["collision"]):
        outside = (
            tiles is not None
            and tiles[i] == OUTSIDE_TILE
            and (i % w, i // w) not in walked_zero
        )
        if g == BLOCKED_ALL or outside:
            want = (PR_BLOCKED, PR_BLOCKED)
        else:  # free, or blocked on some edges only: the party can stand there
            want = OPEN_IN_ROOM if (i % w, i // w) in rooms else OPEN_OUTSIDE
        if (bottom[i], upper[i]) != want:
            bottom[i], upper[i] = want
            changed += 1
    return changed


def fit_one_layer(collision: dict[str, Any], gba: dict[str, Any]) -> int:
    """On a map with one walking layer (a town's or an open map's GroundCollision), cells the
    GBA leaves free or blocks on every side take that, where the tile table says otherwise. The
    PR blocks the parts of its towns nobody can reach (the GBA leaves them free), so a tile
    learned there can be blocked where Soul of Chaos walks on it (the desert floor's sand, from
    the Caravan's surroundings). A cell blocked on some edges only is open here (the party stands
    on it; ``half_cells`` then blocks its edges); special values keep the table's. Returns how many
    cells changed."""
    coll = named_layers(collision["layers"])
    if len(coll) != 1:
        return 0
    data = next(iter(coll.values()))["data"]
    changed = 0
    for i, g in enumerate(gba["collision"]):
        # blocked on some edges only: the party can stand there (`half_cells` blocks the edges)
        want = PR_BLOCKED if g == BLOCKED_ALL else PR_OPEN
        if want is not None and data[i] in (PR_OPEN, PR_BLOCKED) and data[i] != want:
            data[i] = want
            changed += 1
    return changed


def open_layer(name: str, gba: dict[str, Any]) -> dict[str, Any]:
    """A collision tile layer the GBA map's size, open everywhere (FF1 PR's layer fields)."""
    w, h = gba["width"], gba["height"]
    return {
        "data": [0] * (w * h),
        "height": h,
        "id": OPEN_LAYER_ID,
        "name": name,
        "opacity": 1,
        "type": "tilelayer",
        "visible": True,
        "width": w,
        "x": 0,
        "y": 0,
    }


OPEN_LAYER_ID = 900  # a layer id no FF1 PR map asset uses


# GBA edge bits (bit 0 right, 1 left, 2 bottom, 3 top: ``scripts/legacy/ff1`` extract) -> FF1 PR's
# collision id that blocks the same edges (MapConstants.CollisionId: HALF_TOP 2, HALF_RIGHT 3,
# HALF_BOTTOM 4, HALF_LEFT 5, THROUGH_HORIZONTAL 6, THROUGH_VIRTICAL 7). FF1 PR uses them on the
# same cells of its vanilla maps (Map_20060's fence: GBA 4 -> 4 above, GBA 8 -> 2 below; GBA 12 -> 6
# on 22 cells). Combinations with no id of their own (5, 9, 11...) stay open.
HALF_IDS: dict[int, int] = {8: 2, 1: 3, 4: 4, 2: 5, 12: 6, 3: 7}


# a GBA edge bit -> the step across it (dx, dy) and the neighbour's bit for the same edge
EDGE_STEPS: dict[int, tuple[int, int, int]] = {
    1: (1, 0, 2),
    2: (-1, 0, 1),
    4: (0, 1, 8),
    8: (0, -1, 4),
}


def half_cells(collision: dict[str, Any], gba: dict[str, Any]) -> int:
    """A cell the GBA blocks on some edges only gets FF1 PR's id for those edges on each layer
    the party walks it on (a layer left blocked stays blocked). FF1 PR has ids for one edge and for
    two opposite ones only, so: an edge facing a cell shut on every side (or the map's edge) is
    left out, as nothing crosses it anyway; an edge still without an id is put on the open
    neighbour across it instead (its half id for the same edge); and a partly open cell the drawn
    tile shuts on every layer opens on the layers its open neighbours are walked on. Returns how
    many cells changed."""
    w, h = gba["width"], gba["height"]
    g = gba["collision"]
    layers = [layer["data"] for layer in named_layers(collision["layers"]).values()]

    def across(i: int, bit: int) -> int | None:
        dx, dy, _ = EDGE_STEPS[bit]
        x, y = i % w + dx, i // w + dy
        return y * w + x if 0 <= x < w and 0 <= y < h else None

    def shut(i: int) -> bool:
        return all(data[i] == PR_BLOCKED for data in layers)

    def edges(v: int) -> list[int]:
        return [bit for bit in EDGE_STEPS if v & bit]

    need: dict[int, int] = {}
    for i, v in enumerate(g):
        if v in (GBA_FREE, BLOCKED_ALL):
            continue
        b = v
        for bit in edges(v):
            n = across(i, bit)
            if n is None or (g[n] == BLOCKED_ALL and shut(n)):
                b &= ~bit
        need[i] = b
    changed: set[int] = set()
    reopened: dict[int, list[list[int]]] = {}
    for i in need:
        if not shut(i):
            continue
        # entered on the GBA (across an edge both cells leave open) but drawn shut: open the
        # layers the neighbours it is entered from are walked on
        for data in layers:
            if any(
                (n := across(i, bit)) is not None
                and data[n] != PR_BLOCKED
                and g[n] != BLOCKED_ALL
                and not g[n] & EDGE_STEPS[bit][2]
                for bit in EDGE_STEPS
                if not g[i] & bit
            ):
                data[i] = PR_OPEN
                changed.add(i)
                reopened.setdefault(i, []).append(data)
    pending: dict[int, int] = {}
    for i, b in need.items():
        if b in HALF_IDS or b == GBA_FREE:
            continue
        open_on = [k for k, data in enumerate(layers) if data[i] == PR_OPEN]
        for bit in edges(b):
            n = across(i, bit)
            if n is None or g[n] != GBA_FREE or n in need:
                continue
            moved = pending.get(n, 0) | EDGE_STEPS[bit][2]
            if moved in HALF_IDS and all(layers[k][n] == PR_OPEN for k in open_on):
                pending[n] = moved
                b &= ~bit
        need[i] = b
    for i, opened in reopened.items():
        if need[i] not in HALF_IDS and need[i] != GBA_FREE:
            # its edges cannot be said: shut again, as drawn
            for data in opened:
                data[i] = PR_BLOCKED
            changed.discard(i)
    for i, b in [*need.items(), *pending.items()]:
        half = HALF_IDS.get(b)
        if half is None:
            continue
        for data in layers:
            if data[i] == PR_OPEN:
                data[i] = half
                changed.add(i)
    return len(changed)


def open_doorways(collision: dict[str, Any], doors: list[Cell], width: int) -> None:
    """Each room door and the cell below it walkable on both layers, as on every base floor (the
    cell below is an ordinary floor tile, which elsewhere is walkable on the corridor's layer
    only, so the tile table cannot know)."""
    coll = named_layers(collision["layers"])
    height = len(next(iter(coll.values()))["data"]) // width
    for x, y in doors:
        if y + max(DOORWAY_ROWS) >= height:
            raise ValueError(f"room door ({x}, {y}) has no cell below it")
        for dy in DOORWAY_ROWS:
            for name, value in _layer_values(coll, OPEN_BOTH):
                coll[name]["data"][(y + dy) * width + x] = value


@dataclass(frozen=True)
class Door:
    """A cell that sends the party to another map's arrival point."""

    x: int
    y: int
    map_id: int
    point_id: int
    marked: bool = True  # stairs on the minimap


@dataclass(frozen=True)
class Chest:
    """A chest giving ``count`` of a content id, opened once: its flag is TreasureFlag1 ``flag``."""

    x: int
    y: int
    content_id: int
    count: int
    flag: int
    # the GBA draws the floor's chests over its tiles when it makes the floor: their cells hold
    # ordinary floor tiles, so the PR's chest tiles go in (False); a fixed chest is in the tiles
    in_tiles: bool = True


def _objects(entity: dict[str, Any]) -> list[dict[str, Any]]:
    return [o for lay in entity["layers"] for o in lay.get("objects", [])]


# FF1 PR's resident entities, on every map (resident_mapobject.csv): the Sleeping Bag, Tent and Cottage
# pictures and one more. Their scripts find them by entity id, so no object of a map may have one of these
RESIDENT_IDS = range(900, 904)


def free_id(number: int) -> int:
    """``number``, or the next entity id past the resident entities'."""
    return RESIDENT_IDS.stop if number in RESIDENT_IDS else number


def resident_clashes(entity: dict[str, Any]) -> list[int]:
    """The entity ids of ``entity``'s objects that are a resident entity's."""
    ids = (_props(o).get("entity_id") for o in _objects(entity))
    return sorted(i for i in ids if i in RESIDENT_IDS)


class _Placer:
    """Copies of template objects put on cells, numbered after the entity's own objects."""

    def __init__(self, entity: dict[str, Any]) -> None:
        existing = _objects(entity)
        self.next_id = free_id(
            1
            + max(
                [o.get("id", 0) for o in existing]
                + [_props(o).get("entity_id", 0) for o in existing]
                + [0]
            )
        )

    def place(
        self, tpl_obj: dict[str, Any], x: int, y: int, name: str, values: dict[str, Any]
    ) -> dict[str, Any]:
        obj = copy.deepcopy(tpl_obj)
        obj["id"] = self.next_id
        obj["name"] = name
        obj["x"], obj["y"] = x * TILE_PX, (y + 1) * TILE_PX
        _set_props(obj, {"entity_id": self.next_id, **values})
        self.next_id = free_id(self.next_id + 1)
        return obj


def add_room_doors(
    entity: dict[str, Any],
    doors: list[Cell],
    template: dict[str, Any],
    ways_out: frozenset[Cell] = frozenset(),
) -> dict[str, Any]:
    """A copy of ``entity`` with a room door (``ROOM_DOOR_PARTS``, copied from the template's own
    doors) at each GBA door cell, numbered after the entity's own doors (1..n on a new map, as the
    base floors number theirs). A door in ``ways_out`` leads off the map, into no room: its
    animation and the corridor's trigger only, as each of FF1 PR's own doors that is a way out.
    With a layer switch on the same cell the party, if it kept walking, was past the way out before
    the switch let it touch it."""
    out = copy.deepcopy(entity)
    if not doors:
        return out
    present = {lay["name"] for lay in out["layers"] if "objects" in lay}
    one_layer = not {LAYER_BOTTOM, LAYER_UPPER} <= present
    walk = corridor_layer({n: {} for n in present})
    parts = [
        (
            walk if one_layer else layer,
            _template(template, layer, kind, match),
            dy,
            name,
        )
        for layer, kind, match, dy, name in ROOM_DOOR_PARTS
        # a map with one walking layer (a town's) has no rooms to switch into: the door only
        # opens; its trigger once
        if not one_layer or (kind != OBJ_LAYER_SWITCH and layer == LAYER_BOTTOM)
    ]
    layers = {lay["name"]: lay for lay in out["layers"]}
    placer = _Placer(out)
    first = 1 + max(
        [
            _props(o).get("object_id", 0)
            for o in _objects(out)
            if _props(o).get("object_type") in (OBJ_TILE_ANIM, OBJ_OPEN_TRIGGER)
        ]
        + [0]
    )
    for n, (x, y) in enumerate(doors, start=first):
        for layer, tpl_obj, dy, name in parts:
            kind = _props(tpl_obj)["object_type"]
            if (x, y) in ways_out and (
                kind == OBJ_LAYER_SWITCH or (kind == OBJ_OPEN_TRIGGER and layer != walk)
            ):
                continue
            values: dict[str, Any] = {}
            if kind == OBJ_TILE_ANIM:
                values["object_id"] = n
            elif kind == OBJ_OPEN_TRIGGER:
                values.update(object_id=n, link_object_id=n)
            layers[layer]["objects"].append(
                placer.place(tpl_obj, x, y + dy, f"{n}.{name}", values)
            )
    return out


def drawn_at(tilemap: dict[str, Any], cell: Cell) -> list[int]:
    """The tiles drawn at ``cell``, layer by layer."""
    x, y = cell
    return [
        layer["data"][y * layer["width"] + x]
        for layer in named_layers(tilemap["layers"]).values()
        if "data" in layer
    ]


def moving_tiles(tilemap: dict[str, Any]) -> set[int]:
    """The tiles with an animation of more than one frame."""
    return {
        sheet["firstgid"] + t["id"]
        for sheet in tilemap["tilesets"]
        for t in sheet.get("tiles", [])
        if len(t.get("animation") or []) > 1
    }


def door_regions(entity: dict[str, Any]) -> list[Cell]:
    """The cells of the entity's door animations (chest lids are numbered past them)."""
    return [
        (round(o["x"] / TILE_PX), round(o["y"] / TILE_PX))
        for o in _objects(entity)
        if _props(o).get("object_type") == OBJ_TILE_ANIM
        and _props(o).get("object_id", 0) < CHEST_LID_FIRST_ID
    ]


def door_directions(
    maps: Iterable[tuple[dict[str, Any], dict[str, Any]]],
) -> dict[int, bool]:
    """Door tile -> whether FF1 PR plays its animation backwards (``reverse``), read from its own
    doors on ``maps`` (tilemap, entities): backwards where the open door is drawn, forwards where the
    shut one is. A tile played both ways is left out."""
    seen: dict[int, set[bool]] = collections.defaultdict(set)
    for tilemap, entity in maps:
        moving = moving_tiles(tilemap)
        for obj in _objects(entity):
            props = _props(obj)
            if (
                props.get("object_type") != OBJ_TILE_ANIM
                or props.get("object_id", 0) >= CHEST_LID_FIRST_ID
            ):
                continue
            cell = (round(obj["x"] / TILE_PX), round(obj["y"] / TILE_PX))
            for tile in moving.intersection(drawn_at(tilemap, cell)):
                seen[tile].add(bool(props.get("reverse")))
    return {tile: ways.pop() for tile, ways in seen.items() if len(ways) == 1}


def rest_doors_shut(
    entity: dict[str, Any],
    tilemap: dict[str, Any],
    doors: list[Cell],
    directions: dict[int, bool],
) -> None:
    """Each room door's animation played the way FF1 PR plays that door tile (``door_directions``),
    so it rests shut: the template's is the Cavern of Earth's, which runs backwards; the Sunken
    Shrine's and the Flying Fortress's run forwards."""
    at = {(x * TILE_PX, y * TILE_PX): (x, y) for x, y in doors}
    for obj in _objects(entity):
        cell = at.get((round(obj["x"]), round(obj["y"])))
        if cell is None or _props(obj).get("object_type") != OBJ_TILE_ANIM:
            continue
        ways = {directions[t] for t in drawn_at(tilemap, cell) if t in directions}
        if len(ways) != 1:
            continue
        for prop in obj["properties"]:
            if prop["name"] == "reverse":
                prop["value"] = next(iter(ways))


def add_chests(
    entity: dict[str, Any],
    chests: list[Chest],
    template: dict[str, Any],
    rooms: frozenset[Cell],
) -> dict[str, Any]:
    """A copy of ``entity`` with ``chests`` added, copied from the template's own chests. The base
    floors have chests only inside rooms, on the room's layer; one elsewhere is refused."""
    out = copy.deepcopy(entity)
    if not chests:
        return out
    chest_tpl = _template(template, LAYER_BOTTOM, OBJ_TREASURE)
    lid_tpl = _template(template, LAYER_BOTTOM, OBJ_TILE_ANIM, {"reverse": False})
    layers = {lay["name"]: lay for lay in out["layers"] if "objects" in lay}
    lids = [
        _props(o)["object_id"]
        for o in _objects(out)
        if _props(o).get("object_type") == OBJ_TILE_ANIM
        and _props(o).get("object_id", 0) >= CHEST_LID_FIRST_ID
    ]
    placer = _Placer(out)
    for lid, c in enumerate(chests, start=max(lids + [CHEST_LID_FIRST_ID - 1]) + 1):
        in_room = (c.x, c.y) in rooms
        objects = layers[LAYER_BOTTOM if in_room else corridor_layer(layers)]["objects"]
        objects.append(
            placer.place(
                lid_tpl, c.x, c.y + CHEST_LID_ROW, "TileAnimRegion", {"object_id": lid}
            )
        )
        objects.append(
            placer.place(
                chest_tpl,
                c.x,
                c.y,
                f"Chest{c.flag}",
                {
                    "object_id": 0,
                    "link_object_id": lid,
                    "flag_id": c.flag,
                    "content_id": c.content_id,
                    "content_num": c.count,
                    "message_key": (
                        MSG_CHEST_GIL
                        if c.content_id == GIL_CONTENT_ID
                        else MSG_CHEST_ITEM
                    ),
                    "script_id": 0,
                },
            )
        )
    return out


EVENT_LID_ID = (
    899  # an event chest's lid region (chests' lids 100 and up, the stairs' 900)
)


def event_chest(
    template: dict[str, Any], cell: Cell, first_id: int, flag: int, script_id: int
) -> list[dict[str, Any]]:
    """A chest that runs ``script_id`` when it is talked to: its lid region and the chest, copied
    from ``template``'s (FF1 PR's guarded chests, map 20081's, are built so). Its own content is no
    gil: the event's TreasureBox opens it and hands that over."""
    x, y = cell
    placer = _Placer({"layers": []})
    placer.next_id = first_id
    lid = _template(template, LAYER_BOTTOM, OBJ_TILE_ANIM, {"reverse": False})
    chest = _template(template, LAYER_BOTTOM, OBJ_TREASURE)
    return [
        placer.place(
            lid, x, y + CHEST_LID_ROW, "TileAnimRegion", {"object_id": EVENT_LID_ID}
        ),
        placer.place(
            chest,
            x,
            y,
            f"Chest{flag}",
            {
                "object_id": 0,
                "link_object_id": EVENT_LID_ID,
                "flag_id": flag,
                "content_id": GIL_CONTENT_ID,
                "content_num": 0,
                "message_key": MSG_CHEST_GIL,
                "script_id": script_id,
            },
        ),
    ]


# FF1 PR's arrival point directions (entity "direction"; the values vanilla points use, as bits)
DIRECTION = {"up": 1, "right": 2, "down": 4, "left": 8}


def add_places(
    entity: dict[str, Any],
    arrivals: list[tuple[int, int, int]],
    doors: list[Door],
    title_id: str | None,
    template: dict[str, Any] | None = None,
    rooms: frozenset[Cell] = frozenset(),
    title_type: int | None = None,
    telepo: bool = False,
    facings: dict[Cell, str] | None = None,
) -> dict[str, Any]:
    """A copy of ``entity`` with arrival points ``(point id, x, y)`` and ``doors`` added (and the
    stairs icon at each marked door, where the map has a minimap layer). New objects are copies of the
    template's (by default the entity's own), numbered after the ones already there. Those on a
    cell in ``rooms`` go on the room's layer. With ``telepo``, the i-th door and arrival are a
    way in and the place outside it: a TelepoPoint on the arrival cell links them, as the world
    map's own dungeon doors are, so Exit and Teleport inside lead back there."""
    if telepo and len(arrivals) != len(doors):
        raise ValueError("a TelepoPoint pairs each door with one arrival point")
    tpl = template if template is not None else entity
    point_tpl = _template(tpl, LAYER_UPPER, OBJ_POINT_IN)
    # a fiend's room has arrivals only, and no door to copy
    door_tpl = _template(tpl, LAYER_UPPER, OBJ_GOTO_MAP) if doors else {}
    out = copy.deepcopy(entity)
    layers = {lay["name"]: lay for lay in out["layers"]}
    mini_tpl = (
        _template(tpl, LAYER_MINIMAP, OBJ_MINIMAP) if LAYER_MINIMAP in layers else None
    )
    existing = _objects(out)
    place = _Placer(out).place

    walk = corridor_layer(layers)

    def layer_at(x: int, y: int) -> list[dict[str, Any]]:
        return layers[LAYER_BOTTOM if (x, y) in rooms else walk]["objects"]

    taken = {
        _props(o).get("object_id")
        for o in existing
        if _props(o).get("object_type") == OBJ_POINT_IN
    }
    for point_id, _, _ in arrivals:
        if point_id in taken:
            raise ValueError(f"arrival point {point_id} is already on this map")
        taken.add(point_id)
    points: list[dict[str, Any]] = []
    for point_id, x, y in arrivals:
        values: dict[str, Any] = {"object_id": point_id}
        if title_id is not None:
            values["title_id"] = title_id
        if title_type is not None:
            values["title_type"] = title_type
        # the way Dawn of Souls turns the party on arriving (its start point or exit record)
        facing = (facings or {}).get((x, y))
        if facing in DIRECTION:
            values["direction"] = DIRECTION[facing]
        points.append(place(point_tpl, x, y, f"PointIn{point_id}", values))
        layer_at(x, y).append(points[-1])
    for i, d in enumerate(doors):
        door = place(
            door_tpl,
            d.x,
            d.y,
            f"{d.map_id}.GotoMap",
            {"map_id": d.map_id, "point_id": d.point_id, "object_id": 0},
        )
        layer_at(d.x, d.y).append(door)
        if telepo:
            _, x, y = arrivals[i]
            link = {
                "goto_entity_id": _props(door)["entity_id"],
                "pointin_entity_id": _props(points[i])["entity_id"],
            }
            telepo_tpl = _template(tpl, LAYER_UPPER, OBJ_TELEPO)
            layer_at(x, y).append(place(telepo_tpl, x, y, "TelepoPoint", link))
        if mini_tpl is not None and d.marked:
            layers[LAYER_MINIMAP]["objects"].append(
                place(
                    mini_tpl,
                    d.x,
                    d.y,
                    "Stairs",
                    {"minimap_icon_type": MINIMAP_STAIRS, "object_id": 0},
                )
            )
    return out


def entities(
    template: dict[str, Any],
    arrivals: list[tuple[int, int]],
    doors: list[Door],
    title_id: str,
    rooms: frozenset[Cell] = frozenset(),
    room_doors: list[Cell] | None = None,
    chests: list[Chest] | None = None,
    title_type: int | None = None,
    facings: dict[Cell, str] | None = None,
) -> dict[str, Any]:
    """A new map's entity layer: the template's layers with no objects, then a room door at each
    of ``room_doors``, arrival points 1..n at ``arrivals`` and the ``doors`` (those in ``rooms``
    on the room's layer, but for one on a room door's own cell)."""
    ways_out = frozenset((d.x, d.y) for d in doors) & frozenset(room_doors or [])
    empty = copy.deepcopy(template)
    for lay in empty["layers"]:
        if "objects" in lay:
            lay["objects"] = []
    empty = add_room_doors(empty, room_doors or [], template, ways_out)
    empty = add_chests(empty, chests or [], template, rooms)
    points = [(n, x, y) for n, (x, y) in enumerate(arrivals, start=1)]
    return add_places(
        empty,
        points,
        doors,
        title_id,
        template=template,
        rooms=rooms - ways_out,
        title_type=title_type,
        facings=facings,
    )
