"""Hellfire Chasm's small worlds (GBA 0x95 and its alternates 0xD2, 0xD3), laid out as FF1 PR's world
map is, so that FF1 PR's own ship and airship work there.

Dawn of Souls crosses these floors by ship and airship. FF1 PR runs its boarding, sailing and
landing code only on a map whose area has ``map_type`` 0 (``MapModel.isAreaTypeWorld``), and builds
each vehicle's collision from the map's ``attribute`` and ``transportation`` assets. Checked on FF1 PR
1.2.1.0 with 0x95 laid out this way: the map loads as a
world, foot collision matches the original, and the ship sails on sea and under bridges. What this module gives a
small world:

- its own area, of ``map_type`` 0, under the dungeon's place name (so its banner reads as before);
- the entity and collision layers moved to the upper layers the world map uses (FF1 PR's world keeps
  its objects on ``UpperObject`` and the party walks the upper layer there);
- an ``attribute`` asset with one layer copied from the world map's header, each cell an FF1 PR world
  attribute from Dawn of Souls' terrain class of the cell;
- a ``transportation`` asset: the world map's four vehicle layers (on foot, canoe, airship, ship),
  1 where ``transportation_group.csv`` says that vehicle cannot pass the cell's attribute;
- for the plugin (``plugins/SoulOfChaos/Vehicles.cs``), where Dawn of Souls' start-up script puts the
  ship and, once the floor's Soul of Chaos flag 1 is set, the airship.

Whisperwind's canoe river 0xC6 is world-style too (``map_type`` 0) and is laid out the same way, with no
ship: its river is the only way from its start to its stairs, and Dawn of Souls lets the party onto it only
with the canoe (story flag 0x12, ROM 0x080579E0-0x08057A2E), in the canoe (0x08056858). That is FF1 PR's
own canoe rule on a world (boarding by walking onto a river with the canoe owned: OnPlayerHitCollider ->
SeamlessHitCheck, world maps only), so laid out as a world, FF1 PR's own canoe crosses it.
"""

from __future__ import annotations

import copy
import csv
import json
from pathlib import Path
from typing import Any

import soc_effects
import soc_flags
import soc_tileanim
from PIL import Image

SMALL_WORLDS = frozenset({0x95, 0xD2, 0xD3})
CANOE_WORLDS = frozenset({0xC6})  # world-style maps crossed by canoe, with no ship
WORLD_FLOORS = SMALL_WORLDS | CANOE_WORLDS
WORLD_STYLE = 0  # a GBA map's map_type, and an FF1 PR area's map_type: a world
# The world map's own assets, the source of the layer headers (FF1 PR 1.2.1.0: Map_10010)
WORLD_GROUP, WORLD_ASSET = "map_10010", "Map_10010"
WORLD_RES = f"Assets/GameAssets/Serial/Res/Map/Map_10010/{WORLD_ASSET}"
MASTER = "master/Assets/GameAssets/Serial/Data/Master"
ATTRIBUTE, TRANSPORTATION = "attribute", "transportation"
# a small world's area: this + the dungeon's index (the place areas are 900-903, FF1 PR's own end at 32)
WORLD_AREA_FIRST = 910

# Layers a world keeps its objects and collision on, in place of a town's single ground layer
LAYER_RENAMES = {"GroundObject": "UpperObject", "GroundCollision": "UpperCollision"}

# Dawn of Souls' world terrain classes (HMS Jayne docs/maps/tilesets.md, world type) -> FF1 PR's world
# attribute ids. FF1 PR's rules (1.2.1.0): transportation_group.csv lets the ship sail 16 and 18;
# landing_group.csv lands the ship on 1 (a port) and 10, the airship on 4.
SEA, DOCK, MOUNTAIN, RIVER, WATERFALL, AIRSHIP_LAND = 15, 0, 18, 9, 10, 3
TERRAIN_ATTRIBUTE = {
    SEA: 16,
    DOCK: 1,
    MOUNTAIN: 19,
    RIVER: 10,
    WATERFALL: 11,  # as Map_10010 has at (47,20) and (47,21): the canoe goes up it
    AIRSHIP_LAND: 4,
}
# Walkable land by Dawn of Souls' class (its world backgrounds, soc_encounters.WORLD_TERRAIN_BACKGROUNDS: 0-3
# fields, 6 forest, 12 swamp, 13 marsh, 14 desert) -> the attribute FF1 PR's own world map gives the same class:
# Map_10010's attribute layer beside Dawn of Souls' world 0x00, cell for cell (forest 6 -> 7 on all 4516 cells,
# desert 14 -> 15 on all 1732, marsh 13 -> 14, swamp 12 -> 13, fields 2 -> 3). FF1 PR draws the party's legs hidden
# only on its forest attributes 7 and 9 (and 10-13 as water: Serial.FF1.Map.TransportationEvent's
# ForestFootAttribute and RiverFootAttribute, decompiled 1.2.1.0); every land cell used to get 7, so the party
# waded through the sand. Each of these is walked on foot and by nothing else, as 7 is
# (transportation_group.csv), and none is a landing place (landing_group.csv)
LAND_ATTRIBUTE = {1: 2, 2: 3, 6: 7, 12: 13, 13: 14, 14: 15, 16: 17, 19: 20}
# any other walkable class: plain fields; rock where the GBA blocks it
LAND, BLOCKED_LAND = 3, 19
# A bridge: walked over, and the ship passes under it (ROM 0x08057BE8, the ship's jump table by class: 17 goes
# on, as sea does). FF1 PR's world has the same by Cornelia: 18 where it is walked, sea under its two ends
BRIDGE, BRIDGE_ATTRIBUTE = 17, 18
BLOCKED_ALL = 15  # GBA collision: no edge can be crossed
# on foot, canoe, airship, ship: Transportation01-04
TRANSPORTATION_GROUPS = (1, 2, 3, 4)
BLOCKED, OPEN = 1, 0

# The world map's bridge (3x3 cells at (144,144)) is FF1 PR's broken one, each tile animated to the same tile
# of the whole one (3 tiles before it in the atlas) by a region object once the king has it rebuilt. A small
# world's bridge (0xD3's, at (51,42)) has no such object and stands whole from the start
BROKEN_BRIDGE = frozenset(row + k for row in (1637, 1701, 1765) for k in range(3))
TO_WHOLE_BRIDGE = -3

# Still sea in the atlas (bottom tiles FF1 PR's own maps never draw): left empty, a cell shows the moving sea
# drawn behind the tiles, as every other shore cell of the world does
STILL_SEA = frozenset(range(201, 205))

# FF1 PR's waterfall is no tile: an effect object on UpperObject, two cells tall, standing on its lower cell
# (Map_10010: at (47,20)-(47,21), the cells where Dawn of Souls' world has its waterfall class too)
WATERFALL_EFFECT, WATERFALL_CELLS = 205, 2
EFFECT_LAYER = "UpperObject"

# FF1 PR hides its ship under a bridge with an object too: the whole bridge's picture, 3 x 3 cells, in front of
# the ship alone (``front`` with ``target_transportation_ids`` 4; Map_10010's entity sets once the king has the
# bridge rebuilt). Dawn of Souls hides the ship under 0xD3's bridge as well
DECK_OBJECT, DECK_CELLS = 194, 3
DECK_FROM = "ev_e_0007.json"

# Dawn of Souls' start-up script of each small world: add_npc of these sprites places the vehicles
SHIP_SPRITE, AIRSHIP_SPRITE = 164, 172
ADD_NPC, CHECK_FLAG = "add_npc", "check_flag"
SOC_BANK = "soul_of_chaos"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def is_small_world(gba: dict[str, Any]) -> bool:
    return gba.get("id") in SMALL_WORLDS and gba.get("map_type") == WORLD_STYLE


def is_world_floor(gba: dict[str, Any]) -> bool:
    """A Soul of Chaos map laid out as a world: a small world or a canoe world."""
    return gba.get("id") in WORLD_FLOORS and gba.get("map_type") == WORLD_STYLE


def area_id(dungeon_index: int) -> int:
    return WORLD_AREA_FIRST + dungeon_index


def attributes(gba: dict[str, Any]) -> list[int]:
    """Each cell's FF1 PR world attribute, row by row."""
    return [
        _attribute(t, c == BLOCKED_ALL)
        for t, c in zip(gba["terrain"], gba["collision"], strict=True)
    ]


def _attribute(terrain: int, blocked: bool) -> int:
    if terrain in TERRAIN_ATTRIBUTE:
        return TERRAIN_ATTRIBUTE[terrain]
    if terrain == BRIDGE:
        return TERRAIN_ATTRIBUTE[SEA] if blocked else BRIDGE_ATTRIBUTE
    return BLOCKED_LAND if blocked else LAND_ATTRIBUTE.get(terrain, LAND)


def transportation_groups(export: Path) -> dict[int, list[int]]:
    """transportation_group.csv: group -> 1 where it may pass attribute n + 1."""
    with (export / MASTER / "transportation_group.csv").open(
        encoding="utf-8-sig", newline=""
    ) as f:
        return {
            int(r["id"]): [int(v) for k, v in r.items() if k != "id"]
            for r in csv.DictReader(f)
        }


def _tile_layer(
    header: dict[str, Any], w: int, h: int, data: list[int]
) -> dict[str, Any]:
    out = {k: v for k, v in header.items() if k != "data"}
    return {**out, "width": w, "height": h, "data": data}


def attribute_asset(
    world_attribute: dict[str, Any], gba: dict[str, Any]
) -> dict[str, Any]:
    """The map's ``attribute`` asset: the world's group and its first layer's header, the map's cells."""
    out = {k: v for k, v in world_attribute.items() if k != "layers"}
    first = world_attribute["layers"][0]
    out["layers"] = [_tile_layer(first, gba["width"], gba["height"], attributes(gba))]
    return out


def transportation_asset(
    world_transportation: dict[str, Any],
    groups: dict[int, list[int]],
    gba: dict[str, Any],
) -> dict[str, Any]:
    """The map's ``transportation`` asset: one layer per vehicle, 1 where it may not pass."""
    attrs = attributes(gba)
    out = {k: v for k, v in world_transportation.items() if k != "layers"}
    out["layers"] = [
        _tile_layer(
            layer,
            gba["width"],
            gba["height"],
            [OPEN if groups[g][a - 1] else BLOCKED for a in attrs],
        )
        for g, layer in zip(
            TRANSPORTATION_GROUPS, world_transportation["layers"], strict=True
        )
    ]
    return out


def renamed(asset: dict[str, Any]) -> dict[str, Any]:
    """An entity or collision asset with its ground layers moved to the world's upper layers."""
    out = copy.deepcopy(asset)
    for layer in out.get("layers", []):
        layer["name"] = LAYER_RENAMES.get(layer["name"], layer["name"])
    return out


def open_blocked(collision: dict[str, Any], gba: dict[str, Any]) -> dict[str, Any]:
    """The collision with every cell Dawn of Souls blocks on all sides cleared: FF1 PR's world keeps no
    collision (its vehicles' layers block), and a collision cell stops the airship too (seen
    2026-12-01: the airship stopped over sea and rock). Those cells are blocked on foot and for the
    ship by their attribute; cells with one blocked edge keep it."""
    out = copy.deepcopy(collision)
    for layer in out.get("layers", []):
        data = layer.get("data")
        if data is None:
            continue
        for i, v in enumerate(gba["collision"]):
            if v == BLOCKED_ALL and i < len(data):
                data[i] = 0
    return out


def with_whole_bridge(stacks: dict[int, tuple[int, ...]]) -> dict[int, tuple[int, ...]]:
    """The world's tile table with the whole bridge in place of the broken one."""
    return {
        tile: tuple(g + TO_WHOLE_BRIDGE if g in BROKEN_BRIDGE else g for g in stack)
        for tile, stack in stacks.items()
    }


def with_moving_sea(stacks: dict[int, tuple[int, ...]]) -> dict[int, tuple[int, ...]]:
    """The world's tile table with the moving sea in place of the atlas's still sea."""
    return {
        tile: (0 if stack[0] in STILL_SEA else stack[0], *stack[1:]) if stack else stack
        for tile, stack in stacks.items()
    }


def waterfall_tops(gba: dict[str, Any]) -> list[tuple[int, int]]:
    """The top cell of each waterfall; every one must be as tall as FF1 PR's."""
    w, terrain = gba["width"], gba["terrain"]
    falls = {(i % w, i // w) for i, t in enumerate(terrain) if t == WATERFALL}
    tops = sorted((x, y) for x, y in falls if (x, y - 1) not in falls)
    covered = {(x, y + k) for x, y in tops for k in range(WATERFALL_CELLS)}
    if covered != falls:
        raise ValueError(
            f"map {gba['id']:02x}: a waterfall is not {WATERFALL_CELLS} cells tall"
        )
    return tops


def with_waterfalls(
    entity: dict[str, Any],
    gba: dict[str, Any],
    world: Path,
    entity_sets: dict[str, Any] | None,
) -> dict[str, Any]:
    """The entity asset with FF1 PR's waterfall effect on each of the map's waterfalls."""
    tops = waterfall_tops(gba)
    if not tops:
        return entity
    _, template = soc_effects.objects_of(
        _read(world / "entity_default.json"), WATERFALL_EFFECT
    )[0]
    # a tile object's y is its lower edge
    return soc_effects.with_objects(
        entity,
        entity_sets,
        [
            (template, EFFECT_LAYER, x * TILE_PX, (y + WATERFALL_CELLS) * TILE_PX)
            for x, y in tops
        ],
    )


def bridge_tops(gba: dict[str, Any]) -> list[tuple[int, int]]:
    """The top left cell of each bridge: its picture stands a row above and a row below its row of class 17."""
    w, terrain = gba["width"], gba["terrain"]
    spans = {(i % w, i // w) for i, t in enumerate(terrain) if t == BRIDGE}
    lefts = sorted((x, y) for x, y in spans if (x - 1, y) not in spans)
    if {(x + k, y) for x, y in lefts for k in range(DECK_CELLS)} != spans:
        raise ValueError(
            f"map {gba['id']:02x}: a bridge is not {DECK_CELLS} cells wide"
        )
    return [(x, y - 1) for x, y in lefts]


def with_bridge_decks(
    entity: dict[str, Any],
    gba: dict[str, Any],
    world: Path,
    entity_sets: dict[str, Any] | None,
) -> dict[str, Any]:
    """The entity asset with FF1 PR's own deck over each bridge, which hides the ship that passes under it."""
    tops = bridge_tops(gba)
    if not tops:
        return entity
    _, template = soc_effects.objects_of(_read(world / DECK_FROM), DECK_OBJECT)[0]
    return soc_effects.with_objects(
        entity,
        entity_sets,
        [
            (template, EFFECT_LAYER, x * TILE_PX, (y + DECK_CELLS) * TILE_PX)
            for x, y in tops
        ],
    )


def lay_out(
    export: Path,
    gba: dict[str, Any],
    layers: dict[str, Any],
    entity_sets: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """A small world's map assets laid out as a world: (layers, entity sets)."""
    world = export / WORLD_GROUP / WORLD_RES
    entity = with_waterfalls(renamed(layers["entity_default"]), gba, world, entity_sets)
    out = {
        **layers,
        "collision": open_blocked(renamed(layers["collision"]), gba),
        "entity_default": with_bridge_decks(entity, gba, world, entity_sets),
        ATTRIBUTE: attribute_asset(_read(world / "attribute.json"), gba),
        TRANSPORTATION: transportation_asset(
            _read(world / "transportation.json"),
            transportation_groups(export),
            gba,
        ),
    }
    sets = (
        {k: renamed(v) for k, v in entity_sets.items()} if entity_sets else entity_sets
    )
    return out, sets


def vehicles(init_commands: list[dict[str, Any]]) -> dict[str, Any]:
    """Where Dawn of Souls' start-up script puts the ship and the airship, and the Soul of Chaos
    flag (the floor's own bank) it checks before adding the airship."""
    out: dict[str, Any] = {}
    flag = None
    for c in init_commands:
        if c.get("op") == CHECK_FLAG and c.get("bank") == SOC_BANK:
            flag = c["flag"]
        if c.get("op") != ADD_NPC:
            continue
        if c.get("sprite") == SHIP_SPRITE:
            out["ship"] = [c["x"], c["y"]]
        elif c.get("sprite") == AIRSHIP_SPRITE:
            out["airship"] = [c["x"], c["y"]]
            if flag is not None:
                out["airship_flag"] = soc_flags.SOC_FIRST + flag
    return out


def plugin_entry(map_id: int, gba: dict[str, Any]) -> dict[str, Any]:
    """A small world's line in visits.json ``small_worlds``."""
    found = vehicles(gba.get("init_commands", []))
    if "ship" not in found:
        raise ValueError(f"map {gba['id']:02x}: its start-up script places no ship")
    return {"map": map_id, "width": gba["width"], "height": gba["height"], **found}


def ship_door(
    world: dict[str, Any],
    door: tuple[int, int],
    arrival: tuple[int, int],
    pr_map: int,
    world_map: int,
    pr_size: tuple[int, int],
    world_point: int,
) -> dict[str, Any] | None:
    """A world door Dawn of Souls' party reaches only by ship (its cell and the arrival cell below it are
    sea): its line in visits.json ``ship_doors``, else None. FF1 PR's door objects fire only for the
    walking party (GotoMapEventEntity.CanEnter: a FieldPlayer or a companion, never a vehicle), so the
    plugin takes the ship in. ``pr_size`` is FF1 PR's world map's (256 x 256; Dawn of Souls' is
    255 wide), which the plugin turns the party's position into a cell with. ``world_point`` is the world's
    arrival point below the door: a door puts (world map, that point) on FF1 PR's Exit/Teleport cache, and the
    plugin does the same, or Exit cast inside has nowhere to go (seen 2026-12-01: the game hung)."""
    w = world["width"]
    if any(world["terrain"][y * w + x] != SEA for x, y in (door, arrival)):
        return None
    return {
        "world": world_map,
        "width": pr_size[0],
        "height": pr_size[1],
        "door": list(door),
        "arrival": list(arrival),
        "map": pr_map,
        "point": 1,
        "parked_flag": soc_flags.SHIP_PARKED,
        "world_point": world_point,
    }


def check(gba: dict[str, Any], entry: dict[str, Any]) -> list[str]:
    """What is wrong with a small world's ship: its berth must be sea, which the party on foot
    cannot enter."""
    x, y = entry["ship"]
    i = y * gba["width"] + x
    problems = []
    if attributes(gba)[i] != TERRAIN_ATTRIBUTE[SEA]:
        problems.append(f"map {gba['id']:02x}: its ship's cell {x},{y} is not sea")
    if gba["collision"][i] != BLOCKED_ALL:
        problems.append(f"map {gba['id']:02x}: its ship's cell {x},{y} is walkable")
    return problems


FOOT, CANOE = 1, 2  # transportation_group.csv: on foot, canoe
# Dawn of Souls' canoe terrain on a world-style map (ROM 0x080579E6-0x080579EE: classes 9-11)
CANOE_TERRAIN = range(9, 12)
NEIGHBOURS = ((1, 0), (-1, 0), (0, 1), (0, -1))


def _flood(
    w: int, h: int, start: tuple[int, int], passable: list[bool]
) -> set[tuple[int, int]]:
    """Cells reached from ``start`` by steps onto passable cells; the map wraps (world-style maps)."""
    seen = {start}
    todo = [start]
    while todo:
        x, y = todo.pop()
        for dx, dy in NEIGHBOURS:
            n = ((x + dx) % w, (y + dy) % h)
            if n not in seen and passable[n[1] * w + n[0]]:
                seen.add(n)
                todo.append(n)
    return seen


def reach_pr(
    gba: dict[str, Any],
    groups: dict[int, list[int]],
    start: tuple[int, int],
    canoe: bool,
) -> set[tuple[int, int]]:
    """Cells the party reaches on the map as laid out here, by FF1 PR's rules: on foot where
    ``transportation_group`` 1 passes the cell's attribute, and with the canoe owned also where group 2
    does (boarding and leaving it by walking). One-sided edges are left out on both sides."""
    attrs = attributes(gba)
    ok = [
        bool(groups[FOOT][a - 1]) or (canoe and bool(groups[CANOE][a - 1]))
        for a in attrs
    ]
    return _flood(gba["width"], gba["height"], start, ok)


def reach_original(
    gba: dict[str, Any], start: tuple[int, int], canoe: bool
) -> set[tuple[int, int]]:
    """The same by Dawn of Souls' step handler on a world-style map (0x0805789C): a cell blocked on every
    side is entered only if its terrain is 9-11 and the canoe is owned (story flag 0x12)."""
    ok = [
        c != BLOCKED_ALL or (canoe and t in CANOE_TERRAIN)
        for t, c in zip(gba["terrain"], gba["collision"], strict=True)
    ]
    return _flood(gba["width"], gba["height"], start, ok)


def canoe_cells(gba: dict[str, Any], groups: dict[int, list[int]]) -> set[int]:
    """Cells only the canoe enters, as laid out here (indices, row by row)."""
    return {
        i
        for i, a in enumerate(attributes(gba))
        if groups[CANOE][a - 1] and not groups[FOOT][a - 1]
    }


# Dawn of Souls' oasis scene (events 0x23D1-0x23D3) plays the base game's airship cutscene, sets the floor's
# flag 1 and adds the airship, then puts the party back where it stood (0x7B PosiPush). The airship can only be
# set up as the map loads (a vehicle placed while it runs is not: seen 2026-11-30), so the translated scene
# ends by reloading the floor beside the palm; the plugin then places the airship (Vehicles.cs).
STAND_SIDES = {
    (0, 1): "up",
    (0, -1): "down",
    (-1, 0): "right",
    (1, 0): "left",
}  # a side of the palm -> the way the party faces it; below first


def stand_cells(
    gba: dict[str, Any], npc: tuple[int, int]
) -> dict[tuple[int, int], str]:
    """The open cells beside an NPC the party talks to it from, each with the way it faces it."""
    w = gba["width"]
    out = {}
    for (dx, dy), facing in STAND_SIDES.items():
        x, y = npc[0] + dx, npc[1] + dy
        if (
            0 <= x < w
            and 0 <= y < gba["height"]
            and gba["collision"][y * w + x] != BLOCKED_ALL
        ):
            out[(x, y)] = facing
    if not out:
        raise ValueError(f"no open cell beside {npc}")
    return out


# FF1 PR's own airship scene (the Floater raised on Map_20180, map 122): Dawn of Souls' oasis runs the
# base game's scene too (load_map 0x77, routine 0xD398), without the world's rising. PR map 899 is GBA
# 0x77's slot (780 + 0x77): a copy of Map_20180 holding the scene's two parts for each small world.
SCENE_GROUP, SCENE_BASE, SCENE_NAME = "map_20180", "Map_20180", "Map_20180_1"
SCENE_MAP, SCENE_POINT = 899, 1
SCENE_PARTS = ("sc_e_0025_1", "sc_e_0025_3")
# where each part goes next on FF1 PR (the world map's parts of the scene)
SCENE_NEXT = {"sc_e_0025_1": "sc_e_0025_2", "sc_e_0025_3": "sc_e_0025_4"}
SCENE_HEAD = frozenset({"Nop", "Branch", "Exit"})  # the palm script's flag checks


def scene_name(gba_id: int, part: str) -> str:
    """``sc_soc_airship_95_1`` for 0x95's first part (the vanilla part name's last digit)."""
    return f"sc_soc_airship_{gba_id:02x}_{part[-1]}"


def _change_map(script: dict[str, Any], going_to: str) -> dict[str, Any]:
    found = [
        mn
        for mn in script["Mnemonics"]
        if mn.get("mnemonic") == "ChangeMap"
        and ((mn.get("operands") or {}).get("sValues") or [""])[0] == going_to
    ]
    if len(found) != 1:
        raise ValueError(f"expected one ChangeMap to {going_to}, found {len(found)}")
    return found[0]["operands"]


def airship_scene(
    part1: dict[str, Any],
    part3: dict[str, Any],
    scene_map: int,
    gba_id: int,
    return_map: int,
    point: int,
    line: str,
) -> dict[str, dict[str, Any]]:
    """The scene's two parts for one small world, copied from FF1 PR's own: the first goes on to the
    second instead of the world, the second back to the palm (``return_map``, ``point``). ``line``: what it says as the airship is
    given, the palm's event's own line and not FF1 PR's."""
    first, second = SCENE_PARTS
    out = {
        scene_name(gba_id, first): copy.deepcopy(part1),
        scene_name(gba_id, second): copy.deepcopy(part3),
    }
    ops = _change_map(out[scene_name(gba_id, first)], SCENE_NEXT[first])
    ops["iValues"][:2] = [scene_map, SCENE_POINT]
    ops["sValues"][0] = scene_name(gba_id, second)
    ops = _change_map(out[scene_name(gba_id, second)], SCENE_NEXT[second])
    ops["iValues"][:2] = [return_map, point]
    ops["sValues"][0] = ""
    given = _only(out[scene_name(gba_id, second)], "MsgFunfare")
    given["operands"]["sValues"][0] = line
    _keep_the_music(out[scene_name(gba_id, first)], out[scene_name(gba_id, second)])
    return out


def obtained_key(event: int) -> str:
    """The key of the palm event's one line (soc_npcs.translate gives it)."""
    return f"MSG_SOC_EV_{event:04X}_0"


def _keep_the_music(first: dict[str, Any], second: dict[str, Any]) -> None:
    """FF1 PR's scene stops the map's music for good. Dawn of Souls (0x23D1: Sound modes 5 and 6, then
    4 at 54776) fades it to a pause and brings it back where it was once the party stands together
    again, before the last fade. MsgFunfare ends by resuming the map's music itself (rva 0xA557F0),
    which is too early here, so the music is paused again right after it."""
    import soc_events

    stop = _only(first, "StopBGM")
    seconds = stop["operands"]["rValues"][0]
    stop.update(soc_events.mnemonic("PauseBGM", (0, 1)))
    stop["operands"]["rValues"][0] = seconds
    for beside, pause in (("FadeOut", 0), ("MsgFunfare", 1)):
        at = second["Mnemonics"].index(_only(second, beside))
        at += pause  # the pause stands after the jingle's line, the resume before the last fade
        soc_events.insert(second, at, [soc_events.mnemonic("PauseBGM", (0, pause))])


def _only(script: dict[str, Any], name: str) -> dict[str, Any]:
    found = [mn for mn in script["Mnemonics"] if mn.get("mnemonic") == name]
    if len(found) != 1:
        raise ValueError(f"expected one {name}, found {len(found)}")
    return found[0]


def send_to_scene(
    scripts: dict[str, dict[str, Any]], flag: int, scene_map: int, scene: str
) -> list[str]:
    """Each script that sets ``flag`` (the palm's): after its flag checks, sets the flag and goes to
    the scene; the rest of its scene body (the base game's cutscene, translated onto the floor)
    becomes Nops. Written in place, so no Call or segment moves. The names patched."""
    import soc_events

    done = []
    for name, script in scripts.items():
        ms = script.get("Mnemonics", [])
        sets = [
            i
            for i, mn in enumerate(ms)
            if mn.get("mnemonic") == "SetFlag" and _ints(mn)[:1] == [flag]
        ]
        if not sets:
            continue
        start = next(
            i for i, mn in enumerate(ms) if mn.get("mnemonic") not in SCENE_HEAD
        )
        end = next(
            i for i in range(sets[0], len(ms)) if ms[i].get("mnemonic") == "Exit"
        )
        if end - start < 2:
            raise ValueError(f"{name}: no room for the scene's change of map")
        ms[start] = soc_events.mnemonic("SetFlag", (flag,), (soc_events.SCENARIO_FLAG,))
        ms[start + 1] = soc_events.mnemonic(
            "ChangeMap", (scene_map, SCENE_POINT), (scene,)
        )
        for i in range(start + 2, end):
            ms[i] = soc_events.mnemonic("Nop")
        done.append(name)
    return done


def _ints(mn: dict[str, Any]) -> list[int]:
    return list((mn.get("operands") or {}).get("iValues") or [])


# Dawn of Souls marks Lifespring's door, a sea cell, with a bubble: a foreground tile over the sea.
# FF1 PR's world atlas has no such picture, so the mark is the original's own tile,
# read from the player's ROM extract at install time and never shipped.
TILE_PX = 16
FOREGROUND_LAYER = 1  # a GBA map's second drawn layer
GBA_EMPTY = -1
MARK_FIRST_GID = (
    16385  # the mark's gid until it is renumbered (past the pasted chests' range)
)
MARK_LAYER = "GroundLayer"  # over the sea, which FF1 PR draws under its tile layers


def door_mark(
    gba_dir: Path, world: dict[str, Any], cell: tuple[int, int]
) -> list[tuple[Any, int]] | None:
    """The pictures Dawn of Souls' world map draws over ``cell`` (its foreground tile there) over one
    loop of its tile animation, (picture, milliseconds); one picture with 0 when it does not
    animate (an extract made before the animation reader), None when it draws nothing."""
    k = world["layers"][FOREGROUND_LAYER]["tiles"][cell[1] * world["width"] + cell[0]]
    if k == GBA_EMPTY:
        return None
    anims = soc_tileanim.load_anims(gba_dir, _read(gba_dir / world["tileset"]))
    sheet = Image.open(gba_dir / world["tileset"].replace(".json", ".png")).convert(
        "RGBA"
    )
    seq = soc_tileanim.frames_of(sheet, sheet.width // TILE_PX, k, anims)
    if all(pic.getextrema()[3][1] == 0 for pic, _ in seq):
        return None
    if len(seq) == 1:
        return [(seq[0][0], 0)]
    return list(
        zip(
            [pic for pic, _ in seq],
            soc_tileanim.durations_ms([t for _, t in seq]),
            strict=True,
        )
    )
