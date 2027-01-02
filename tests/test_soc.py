"""Soul of Chaos builder: synthetic maps only (no game data)."""

from __future__ import annotations

import copy
import csv
import dataclasses
import hashlib
import json
import shutil
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import pr_export
import soc_build
import soc_checks
import soc_counts
import soc_dungeon
import soc_fieldsprites
import soc_floor
import soc_inputs
import soc_layout
import soc_mends
import soc_modwriter
import soc_pr_shows
import soc_romfloor
import soc_route
import soc_statues
from pr_bundles import BUNDLE_SUFFIX, bundle_file

W, H = 3, 2


def gba(
    tiles: list[int], collision: list[int] | None = None, w: int = W, h: int = H
) -> dict[str, Any]:
    return {
        "id": 1,
        "width": w,
        "height": h,
        "tiles": tiles,
        "collision": collision or [0] * (w * h),
    }


def pr_tilemap(layers: dict[str, list[int]], w: int = W, h: int = H) -> dict[str, Any]:
    return {
        "width": w,
        "height": h,
        "layers": [
            {
                "type": "group",
                "name": "TileGroup",
                "layers": [
                    {"name": n, "data": d, "width": w, "height": h}
                    for n, d in layers.items()
                ],
            }
        ],
    }


def pr_collision(
    bottom: list[int], upper: list[int], w: int = W, h: int = H
) -> dict[str, Any]:
    return {
        "layers": [
            {"name": "BottomCollision", "data": bottom, "width": w, "height": h},
            {"name": "UpperCollision", "data": upper, "width": w, "height": h},
        ]
    }


def stacked(bottom: list[int]) -> dict[str, list[int]]:
    """A PR tilemap whose four layers are derived from the bottom one."""
    return {
        "BottomLayer": bottom,
        "GroundLayer": [1] * len(bottom),
        "UpperLayer": [b + 512 for b in bottom],
        "CeilLayer": [1] * len(bottom),
    }


def test_learn_takes_each_gba_tiles_most_common_stack() -> None:
    floor = gba([0, 5, 5, 7, 7, 7])
    tilemap = pr_tilemap(stacked([2, 40, 40, 50, 50, 51]))
    collision = pr_collision([1, 0, 0, 0, 0, 0], [1, 0, 0, 0, 0, 0])
    table = soc_floor.learn([(floor, tilemap, collision)])
    assert table.stacks[5] == (40, 1, 552, 1, 0, 0)
    assert table.stacks[7] == (50, 1, 562, 1, 0, 0)
    assert table.agreement == pytest.approx(5 / 6)
    assert table.by_collision == {0: (40, 1, 552, 1, 0, 0)}  # a tie: the first seen


def test_learn_takes_a_stack_over_a_pit_only_when_there_is_no_other() -> None:
    floor = gba([0, 5, 5, 5, 7, 7])
    tilemap = pr_tilemap(stacked([2, 40, 40, 41, 40, 40]))
    collision = pr_collision([0] * 6, [0] * 6)
    table = soc_floor.learn([(floor, tilemap, collision)], pit=frozenset({40}))
    assert table.stacks[5][0] == 41
    assert table.stacks[7][0] == 40


def test_learn_refuses_floors_of_different_sizes() -> None:
    with pytest.raises(ValueError, match="size"):
        soc_floor.learn(
            [
                (
                    gba([0] * 6),
                    pr_tilemap(stacked([2] * 4), w=2, h=2),
                    pr_collision([1] * 4, [1] * 4, 2, 2),
                )
            ]
        )


def test_convert_draws_a_floor_and_stands_in_for_tiles_it_cannot() -> None:
    table = soc_floor.TileTable(
        {0: (2, 1, 514, 1, 1, 1), 5: (40, 1, 552, 1, 0, 0), 37: (60, 1, 572, 1, 0, 0)},
        by_collision={0: (40, 1, 552, 1, 0, 0)},
    )
    floor = gba([0, 5, 60, 5, 99, 98], [0, 0, 0, 0, 0, 15])
    tilemap, collision, missing = soc_floor.convert(
        floor,
        table,
        pr_tilemap(stacked([0] * 6)),
        pr_collision([0] * 6, [0] * 6),
        {60: 37},
    )
    layers = {lay["name"]: lay["data"] for lay in tilemap["layers"][0]["layers"]}
    # 60 by the fallback; 99 (open) as the common open tile; 98 (blocked) has none: the outside
    assert layers["BottomLayer"] == [2, 40, 60, 40, 40, 2]
    assert collision["layers"][1]["data"] == [1, 0, 0, 0, 0, 1]
    assert missing == [(1, 1, 99), (2, 1, 98)]


def test_convert_draws_tile_zero_floor_as_its_neighbour() -> None:
    # the commonest open stack (90) is not what the floor next to it is drawn with (40)
    table = soc_floor.TileTable(
        {0: (2, 1, 514, 1, 1, 1), 5: (40, 1, 552, 1, 0, 0)},
        by_collision={0: (90, 1, 602, 1, 1, 1)},
    )
    floor = {
        **gba([5, 0, 0, 7, 7, 7], [0, 0, 0, 15, 15, 15]),
        "map_type": 1,
        "tile0_drawn": True,
        "floor": {"start_points": [{"x": 0, "y": 0}]},
    }
    table.stacks[7] = (2, 1, 514, 1, 1, 1)
    tilemap, _, _ = soc_floor.convert(
        floor, table, pr_tilemap(stacked([0] * 6)), pr_collision([0] * 6, [0] * 6), {}
    )
    layers = {lay["name"]: lay["data"] for lay in tilemap["layers"][0]["layers"]}
    assert layers["BottomLayer"][:3] == [
        40,
        40,
        40,
    ]  # a run of tile 0 drawn from its start
    # a wall drawn on an open GBA cell is not copied: tile 0 takes the walked floor's stack
    table.stacks[9] = (3, 1, 515, 1, 1, 1)
    floor["tiles"] = [5, 0, 9, 7, 7, 7]
    tilemap, _, _ = soc_floor.convert(
        floor, table, pr_tilemap(stacked([0] * 6)), pr_collision([0] * 6, [0] * 6), {}
    )
    layers = {lay["name"]: lay["data"] for lay in tilemap["layers"][0]["layers"]}
    assert layers["BottomLayer"][1] == 40
    # where FF1 PR walks on the tile too, its own picture, with the neighbour's collision
    table.stacks[0] = (77, 1, 589, 1, 0, 1)
    tilemap, collision, _ = soc_floor.convert(
        floor, table, pr_tilemap(stacked([0] * 6)), pr_collision([0] * 6, [0] * 6), {}
    )
    layers = {lay["name"]: lay["data"] for lay in tilemap["layers"][0]["layers"]}
    assert layers["BottomLayer"][:3] == [40, 77, 3]
    assert collision["layers"][1]["data"][1] == 0


def _template_entities() -> dict[str, Any]:
    def obj(object_type: int, extra: dict[str, Any]) -> dict[str, Any]:
        props = {"object_type": object_type, "entity_id": 0, "object_id": 0, **extra}
        return {
            "id": 9,
            "gid": 7,
            "name": "x",
            "x": 0,
            "y": 0,
            "properties": [
                {"name": k, "type": "int", "value": v} for k, v in props.items()
            ],
        }

    return {
        "width": 60,
        "height": 61,
        "layers": [
            {"name": "BottomObject", "objects": [obj(7, {})]},
            {
                "name": "UpperObject",
                "objects": [
                    obj(0, {"title_id": "T"}),
                    obj(3, {"map_id": 1, "point_id": 12}),
                ],
            },
            {"name": "MinimapObject", "objects": [obj(18, {"minimap_icon_type": 3})]},
        ],
    }


def test_entities_place_arrivals_and_doors_on_cells() -> None:
    out = soc_floor.entities(
        _template_entities(),
        [(14, 26)],
        [soc_floor.Door(18, 6, 76, 1), soc_floor.Door(19, 6, 76, 1, marked=False)],
        "MSGARA_NAME_06",
    )
    by_layer = {lay["name"]: lay["objects"] for lay in out["layers"]}
    assert by_layer["BottomObject"] == []
    point, door, _ = by_layer["UpperObject"]
    assert [o["x"] for o in by_layer["MinimapObject"]] == [
        18 * 16
    ]  # the marked door only
    props = {p["name"]: p["value"] for p in point["properties"]}
    assert (point["x"], point["y"]) == (14 * 16, 27 * 16)
    assert props["object_id"] == 1 and props["title_id"] == "MSGARA_NAME_06"
    dprops = {p["name"]: p["value"] for p in door["properties"]}
    assert (door["x"], door["y"], dprops["map_id"], dprops["point_id"]) == (
        18 * 16,
        7 * 16,
        76,
        1,
    )
    ids = [o["id"] for objs in by_layer.values() for o in objs]
    assert len(ids) == len(set(ids))


def test_a_door_out_to_the_world_records_where_exit_returns() -> None:
    entity = _template_entities()
    tpl = copy.deepcopy(entity["layers"][1]["objects"][0])
    tpl["properties"] = [
        {"name": k, "type": "int", "value": v}
        for k, v in {
            "object_type": 20,
            "entity_id": 0,
            "goto_entity_id": 0,
            "pointin_entity_id": 0,
        }.items()
    ]
    entity["layers"][1]["objects"].append(tpl)
    out = soc_floor.add_places(
        entity, [(30, 5, 6)], [soc_floor.Door(5, 5, 900, 1)], None, telepo=True
    )
    new = out["layers"][1]["objects"][3:]
    props = [{p["name"]: p["value"] for p in o["properties"]} for o in new]
    point, door, telepo = props
    assert telepo["object_type"] == 20
    assert telepo["goto_entity_id"] == door["entity_id"]
    assert telepo["pointin_entity_id"] == point["entity_id"]
    assert (new[2]["x"], new[2]["y"]) == (
        new[0]["x"],
        new[0]["y"],
    )  # on the arrival cell


def _with_room_door(entities: dict[str, Any]) -> dict[str, Any]:
    """The template entities plus one room door's five objects, as a base floor has them."""
    layers = {lay["name"]: lay["objects"] for lay in entities["layers"]}

    def obj(object_type: int, extra: dict[str, Any]) -> dict[str, Any]:
        props = {"object_type": object_type, "entity_id": 0, "object_id": 0, **extra}
        return {
            "id": 9,
            "name": "x",
            "x": 0,
            "y": 0,
            "properties": [{"name": k, "value": v} for k, v in props.items()],
        }

    layers["BottomObject"] += [
        obj(1, {"reverse": False}),  # a chest lid's animation: not a door's
        obj(1, {"reverse": True}),
        obj(8, {"link_object_id": 4}),
        obj(4, {"layer": 2}),
    ]
    layers["UpperObject"] += [obj(8, {"link_object_id": 4}), obj(4, {"layer": 0})]
    return entities


def test_room_doors_and_the_places_inside_rooms() -> None:
    out = soc_floor.entities(
        _with_room_door(_template_entities()),
        [(14, 26), (16, 20)],
        [soc_floor.Door(16, 18, 1, 900)],
        "T",
        rooms=frozenset({(16, 20), (16, 18)}),
        room_doors=[(10, 36)],
    )

    def placed(layer: str) -> list[tuple[str, int, int, dict[str, Any]]]:
        objs = next(lay["objects"] for lay in out["layers"] if lay["name"] == layer)
        return [
            (
                o["name"],
                o["x"] // 16,
                o["y"] // 16 - 1,
                {p["name"]: p["value"] for p in o["properties"]},
            )
            for o in objs
        ]

    bottom, upper = placed("BottomObject"), placed("UpperObject")
    # the door: its animation above, the way into the room on it, the way out below
    assert [(n, x, y) for n, x, y, _ in bottom[:3]] == [
        ("1.TileAnimRegion", 10, 35),
        ("1.OpenTrigger", 10, 36),
        ("1.ToUpper", 10, 37),
    ]
    assert bottom[0][3]["reverse"] and bottom[0][3]["object_id"] == 1
    assert bottom[1][3]["link_object_id"] == 1 and bottom[2][3]["layer"] == 2
    assert [(n, x, y, p.get("layer")) for n, x, y, p in upper[:2]] == [
        ("1.OpenTrigger", 10, 36, None),
        ("1.ToBottom", 10, 36, 0),
    ]
    # the arrival and the way out inside the room go on the room's layer, the other arrival not
    assert [(x, y, p["object_type"]) for _, x, y, p in bottom[3:]] == [
        (16, 20, 0),
        (16, 18, 3),
    ]
    assert [(x, y, p["object_type"]) for _, x, y, p in upper[2:]] == [(14, 26, 0)]
    ids = [o["id"] for lay in out["layers"] for o in lay.get("objects", [])]
    assert len(ids) == len(set(ids))
    # doors added to a map that has some are numbered after them, with fresh entity ids
    more = soc_floor.add_room_doors(
        out, [(22, 36)], _with_room_door(_template_entities())
    )
    objs = [o for lay in more["layers"] for o in lay.get("objects", [])]
    names = [o["name"] for o in objs]
    assert "2.TileAnimRegion" in names and "2.ToBottom" in names
    eids = [
        p["value"] for o in objs for p in o["properties"] if p["name"] == "entity_id"
    ]
    assert len(eids) == len(set(eids))


def test_a_door_that_is_a_way_out_is_met_on_the_corridors_layer() -> None:
    """The way down stands where the party walks, and no switch takes the party off that layer."""
    out = soc_floor.entities(
        _with_room_door(_template_entities()),
        [(10, 37)],
        [soc_floor.Door(10, 36, 922, 1)],
        "T",
        rooms=frozenset({(10, 36), (10, 35)}),
        room_doors=[(10, 36)],
    )
    placed = {
        lay["name"]: [o["name"] for o in lay["objects"]]
        for lay in out["layers"]
        if lay.get("objects")
    }
    assert placed["BottomObject"] == ["1.TileAnimRegion"]
    assert placed["UpperObject"] == ["1.OpenTrigger", "PointIn1", "922.GotoMap"]


@pytest.mark.parametrize("backwards", [True, False])
def test_a_room_door_plays_as_the_games_own(backwards: bool) -> None:
    """A door's animation runs the way FF1 PR runs that tile's, so it rests shut."""

    def region(entity: dict[str, Any]) -> dict[str, Any]:
        return next(
            o
            for lay in entity["layers"]
            for o in lay.get("objects", [])
            if o["name"] == "1.TileAnimRegion"
        )

    def way(entity: dict[str, Any]) -> bool:
        return {p["name"]: p["value"] for p in region(entity)["properties"]}["reverse"]

    built = soc_floor.add_room_doors(
        _template_entities(), [(1, 2)], _with_room_door(_template_entities())
    )
    own = copy.deepcopy(built)
    for prop in region(own)["properties"]:
        if prop["name"] == "reverse":
            prop["value"] = backwards
    frames = [{"tileid": 3}, {"tileid": 2}]
    tilemap = {
        "tilesets": [{"firstgid": 1, "tiles": [{"id": 3, "animation": frames}]}],
        "layers": [{"name": "GroundLayer", "width": 2, "data": [0, 0, 0, 0, 0, 4]}],
    }
    directions = soc_floor.door_directions([(tilemap, own)])
    assert directions == {4: backwards}
    soc_floor.rest_doors_shut(built, tilemap, [(1, 2)], directions)
    assert way(built) is backwards
    # a tile the game plays both ways says nothing: the template's stays
    other = copy.deepcopy(own)
    for prop in region(other)["properties"]:
        if prop["name"] == "reverse":
            prop["value"] = not backwards
    assert not soc_floor.door_directions([(tilemap, own), (tilemap, other)])


def test_a_plain_doorway_takes_the_games_own_shut_door() -> None:
    """A floor drawn in another tileset's closest tiles has its room doors drawn as FF1 PR's."""
    import soc_roomdoors

    def floor(data: list[int]) -> dict[str, Any]:
        frames = [{"tileid": 3, "duration": 1}, {"tileid": 2, "duration": 1}]
        water = [{"tileid": 5, "duration": 100}, {"tileid": 6, "duration": 100}]
        tiles = [{"id": 3, "animation": frames}, {"id": 5, "animation": water}]
        return {
            "tilesets": [{"firstgid": 1, "tiles": tiles}],
            "layers": [{"name": "GroundLayer", "width": 2, "data": data}],
        }

    entity = soc_floor.add_room_doors(
        _template_entities(), [(1, 1)], _with_room_door(_template_entities())
    )
    own = soc_roomdoors.own_door([(floor([9, 8, 9, 4]), entity)])
    assert own == ({"GroundLayer": 8}, {"GroundLayer": 4})
    built = floor([9, 9, 9, 9, 9, 8, 9, 4])  # a doorway at (0, 1), a door at (1, 3)
    assert soc_roomdoors.draw_shut(built, [(0, 1), (1, 3)], own) == [(0, 1)]
    assert built["layers"][0]["data"] == [8, 9, 4, 9, 9, 8, 9, 4]
    town = floor(
        [9, 9, 6, 9]
    )  # a door of slower frames (as 0xAF has) is no plain doorway
    assert soc_roomdoors.draw_shut(town, [(0, 1)], own) == []
    with pytest.raises(ValueError, match="no door tile"):
        soc_roomdoors.draw_shut(floor([9, 9, 9, 9]), [(0, 1)], None)


def test_a_tile_the_games_own_maps_move_moves_on_the_built_floor() -> None:
    """The template lists only its own moving tiles; another map of the atlas gives the rest."""

    def own(image: str, moving: dict[int, list[int]]) -> dict[str, Any]:
        tiles = [
            {"id": i, "animation": [{"tileid": t, "duration": 150} for t in frames]}
            for i, frames in moving.items()
        ]
        return {
            "tilesets": [{"firstgid": 1, "image": image, "tiles": tiles}],
            "layers": [{"name": "GroundLayer", "width": 2, "data": [5, 7, 0, 9]}],
        }

    floor, template = own("a.png", {}), own("a.png", {})
    lamp = own(
        "a.png", {4: [4, 5], 6: [6, 6], 20: [20, 21]}
    )  # one frame; one not drawn
    other_atlas = own("b.png", {8: [8, 9]})
    got = soc_dungeon.own_animations(
        floor, template, [(template, {}), (lamp, {}), (other_atlas, {})]
    )
    assert [a["id"] for a in got] == [4]
    soc_dungeon.add_animations(floor, got)
    assert soc_dungeon.animated_gids(floor) == {5}


def test_a_wall_with_no_lamp_beside_it_does_not_light_up() -> None:
    """804 lights its right side, 802 both; without a lamp there the still twin is drawn."""
    import soc_lampglow as glow

    data = [802, 804, 609, 802, 609, 802, 804, 804]
    floor = {
        "tilesets": [{"name": glow.ATLAS}],
        "layers": [{"name": glow.WALL_LAYER, "width": 8, "data": data}],
    }
    assert glow.still_bare_walls(floor) == 4
    assert data == [290, 804, 609, 802, 609, 290, 292, 292]


def test_the_second_places_door_keeps_its_shut_and_open_frames(tmp_path: Path) -> None:
    """0xAE's doors are the Western Keep's own, not taken for plain doorways."""
    import soc_newtiles
    import soc_tilesets

    src = soc_tilesets.SOURCES[soc_newtiles.SECOND_PLACE[53]]
    base = soc_tilesets.res(tmp_path, src.group) / src.pairs[0][1][0]
    base.mkdir(parents=True)
    frames = [{"duration": 1, "tileid": 2}, {"duration": 1, "tileid": 3}]
    tiles = [{"id": 2, "animation": frames}, {"id": 6, "animation": frames}]
    keep = {"tilesets": [{"firstgid": 1, "tiles": tiles}]}
    (base / "tilemap.json").write_text(json.dumps(keep), encoding="utf-8")
    door = soc_newtiles.SECOND_FIRST_GID + 2
    floor = {
        "tilesets": [{"firstgid": 1}],
        "layers": [{"name": "GroundLayer", "width": 2, "data": [7, door]}],
    }
    got = soc_dungeon.second_animations(tmp_path, floor, 53)
    assert got == (
        {
            "id": door - 1,  # the tile the map draws; the undrawn one (6) stays out
            "animation": [
                {"duration": 1, "tileid": door - 1},
                {"duration": 1, "tileid": door},
            ],
        },
    )


def test_a_way_out_entered_from_a_room_is_on_the_rooms_layer() -> None:
    import soc_dungeon

    rooms = frozenset({(1, 1), (1, 2)})
    gba = {"width": 6, "height": 6, "collision": [0] * 36}
    exits = [(1, 0), (0, 2), (5, 5), (2, 2)]
    gba["collision"][2 * 6 + 1] = soc_floor.BLOCKED_ALL  # (1, 2): the room's outer wall
    out = soc_dungeon.with_room_exits(rooms, exits, [(2, 2)], gba)
    # (0, 2) only touches the wall, so the party falls there from the corridor; (5, 5) is in a
    # corridor; (2, 2) is the room's door
    assert out == rooms | {(1, 0)}


def test_a_one_layer_map_walks_where_the_gba_does() -> None:
    gba_map = {"collision": [0, 15, 4, 0, 15]}
    coll = {"layers": [{"name": "GroundCollision", "data": [1, 0, 1, 6, 1]}]}
    assert soc_floor.fit_one_layer(coll, gba_map) == 3
    # free -> open, all edges -> blocked, some edges -> open (the party stands there); a
    # special value (6) is kept
    assert coll["layers"][0]["data"] == [0, 1, 0, 6, 1]


def test_room_cells_drawn_as_corridor_open_on_the_rooms_layer() -> None:
    gba_map = {"width": 3, "collision": [0, 0, 15]}
    coll = pr_collision([1, 1, 1], [0, 0, 1], w=3, h=1)
    assert soc_floor.fit_rooms(coll, gba_map, frozenset({(1, 0), (2, 0)})) == 1
    # (0, 0) is a corridor, (2, 0) a wall inside the room: both kept
    assert [lay["data"] for lay in coll["layers"]] == [[1, 0, 1], [0, 1, 1]]


def test_ways_out_open_on_the_layer_the_party_walks_there() -> None:
    collision = pr_collision([1] * 6, [1] * 6)
    soc_floor.open_cells(collision, [(0, 0), (2, 1)], frozenset({(2, 1)}), W)
    assert collision["layers"][0]["data"] == [1, 1, 1, 1, 1, 0]
    assert collision["layers"][1]["data"] == [0, 1, 1, 1, 1, 1]
    # a room door and the cell below it: open on both layers
    soc_floor.open_doorways(collision, [(1, 0)], W)
    assert collision["layers"][0]["data"] == [1, 0, 1, 1, 0, 0]
    assert collision["layers"][1]["data"] == [0, 0, 1, 1, 0, 1]
    with pytest.raises(ValueError, match="below"):
        soc_floor.open_doorways(collision, [(1, 1)], W)
    assert soc_floor.room_cells({"width": W, "room": [0, 1, 0, 0, 0, 1]}) == {
        (1, 0),
        (2, 1),
    }


def test_places_join_a_maps_own_objects_with_fresh_ids() -> None:
    world = _template_entities()
    world["layers"] = [
        world["layers"][1]
    ]  # one object layer, no minimap (as the world map)
    out = soc_floor.add_places(
        world, [(900, 127, 135)], [soc_floor.Door(127, 134, 903, 1)], None
    )
    objs = out["layers"][0]["objects"]
    assert len(objs) == 4
    new = objs[2:]
    assert [o["id"] for o in new] == [10, 11]
    assert {p["name"]: p["value"] for p in new[0]["properties"]}["title_id"] == "T"
    assert (new[1]["x"], new[1]["y"]) == (127 * 16, 135 * 16)


def test_an_arrival_point_the_map_has_is_refused() -> None:
    world = _template_entities()
    with pytest.raises(ValueError, match="already"):
        soc_floor.add_places(world, [(0, 1, 1)], [], None)


def test_route_walks_round_walls_to_a_door_cell() -> None:
    #  . # .
    #  . . .     (the goal at (2,0) is reached round the wall)
    floor = gba([1, 1, 1, 1, 1, 1], [0, 15, 0, 0, 0, 0])
    moves = soc_route.route(soc_route.walkable(floor), (0, 0), (2, 0))
    assert moves == ["down", "right", "right", "up"]
    assert soc_route.as_steps(moves) == ["step down 1", "step right 2", "step up 1"]


def test_route_is_none_when_walled_off() -> None:
    floor = gba([1, 1, 1, 1, 1, 1], [0, 15, 0, 0, 15, 0])
    assert soc_route.route(soc_route.walkable(floor), (0, 0), (2, 0)) is None


def test_cloned_maps_lose_their_chests_lids_and_npcs() -> None:
    def o(name: str, kind: int, object_id: int = 0) -> dict[str, Any]:
        return {
            "name": name,
            "properties": [
                {"name": "object_type", "value": kind},
                {"name": "object_id", "value": object_id},
            ],
        }

    kept = [o("door", 3), o("TileAnimRegion", 1, 2)]
    dropped = [o("chest", 7), o("npc", 6), o("TileAnimRegion", 1, 100)]
    out = soc_build.clone_entities({"layers": [{"objects": kept + dropped}]})
    assert out["layers"][0]["objects"] == kept


def _export(tmp: Path) -> Path:
    master = tmp / soc_build.MASTER_DIR
    master.mkdir(parents=True)
    (master / "map.csv").write_text(
        "id,map_name,asset_name,script_id,area_id\n76,Map_X_1,map_x,128,7\n",
        encoding="utf-8",
    )
    (master / "map_script.csv").write_text(
        "id,script_name\n128,sc_map_x_1\n", encoding="utf-8"
    )
    (master / "area.csv").write_text(
        "id,map_type,area_name\n7,1,MSG_A\n", encoding="utf-8"
    )
    group = tmp / "map_x" / soc_build.MAP_RES / "Map_x"
    group.mkdir(parents=True)
    (group / "package.json").write_text(
        json.dumps({"name": "Map_x", "map": [{"name": "Map_x_1"}]}), encoding="utf-8"
    )
    (tmp / "message_xbox").mkdir()
    return tmp


SPEC = soc_build.NewMap(
    group="map_x",
    base="Map_X_1",
    name="Map_x_2",
    map_id=900,
    script_id=900,
    row={"area_id": "901"},
)
LAYERS = {"tilemap": {}, "collision": {}, "entity_default": {}}


def test_a_new_map_gets_its_files_rows_and_keys(tmp_path: Path) -> None:
    export = _export(tmp_path / "export")
    (tmp_path / "mod" / "map_x").mkdir(parents=True)  # an older build's layout
    mod = soc_build.ModWriter(tmp_path / "mod", inside=soc_build.FILES_FOLDER)
    soc_build.add_map(export, mod, SPEC, LAYERS)
    mod.finish()
    # Magicite would find a group in the mod folder itself, without the plugin
    assert [p.name for p in (tmp_path / "mod").iterdir()] == [soc_build.FILES_FOLDER]
    out = tmp_path / "mod" / soc_build.FILES_FOLDER
    rows = list(
        csv.reader((out / soc_build.MASTER_DIR / "map.csv").open(encoding="utf-8"))
    )
    assert rows[1] == ["900", "Map_x_2", "map_x", "900", "901"]
    package = json.loads(
        (out / "map_x" / soc_build.MAP_RES / "Map_x" / "package.json").read_text(
            encoding="utf-8"
        )
    )
    assert [m["name"] for m in package["map"]] == ["Map_x_1", "Map_x_2"]
    keys = json.loads(
        (out / "map_x" / soc_build.KEYS_FOLDER / soc_build.KEYS_FILE).read_text(
            encoding="utf-8"
        )
    )
    assert "Map_x_2/tilemap" in keys["keys"] and "package" in keys["keys"]
    listed = json.loads((out / "files.json").read_text(encoding="utf-8"))
    assert len(listed) == sum(f.is_file() for f in out.rglob("*")) - 1  # not itself
    assert f"map_x/{soc_build.KEYS_FOLDER}/{soc_build.KEYS_FILE}" in listed


def test_ids_the_game_already_uses_are_refused(tmp_path: Path) -> None:
    export = _export(tmp_path / "export")
    mod = soc_build.ModWriter(tmp_path / "mod")
    taken = soc_build.NewMap(
        group="map_x", base="Map_X_1", name="Map_x_2", map_id=76, script_id=900
    )
    with pytest.raises(ValueError, match="already"):
        soc_build.add_map(export, mod, taken, LAYERS)
    with pytest.raises(ValueError, match="already"):
        soc_build.add_rows(mod, export, "area", [["7", "1", "MSG_B"]])


@pytest.mark.parametrize(
    ("group", "folder", "other"),
    [
        ("message_xbox", "MessageXbox", "message"),  # the Xbox app's copy
        ("message", "Message", "message_xbox"),  # Steam's
    ],
)
def test_text_goes_to_the_games_own_text_groups_with_unix_line_ends(
    tmp_path: Path, group: str, folder: str, other: str
) -> None:
    export = tmp_path / "export"
    (export / group).mkdir(parents=True)
    mod = soc_build.ModWriter(tmp_path / "mod")
    soc_build.add_text(mod, export, {"MSG_K": "Earthgift Shrine"})
    mod.finish()
    assert not (tmp_path / "mod" / other).exists()
    path = (
        tmp_path
        / "mod"
        / group
        / "Assets/GameAssets/Serial/Data"
        / folder
        / "system_en.txt"
    )
    assert path.read_bytes() == b"MSG_K\tEarthgift Shrine\n"
    # the same English in every language, so no other language shows a missing key
    french = path.with_name("system_fr.txt")
    assert french.read_bytes() == path.read_bytes()


def test_a_bundle_is_found_with_and_without_steams_hash(tmp_path: Path) -> None:
    digits = "0123456789abcdef" * 2
    names = {
        "map_1": "map_1_assets_all.bundle",
        "map_2": f"map_2_assets_all_{digits}.bundle",
    }
    for name in (*names.values(), f"map_20_assets_all_{digits}.bundle"):
        (tmp_path / name).write_bytes(b"")
    (tmp_path / "map_3_assets_all_old.bundle").write_bytes(b"")

    for group, name in names.items():
        assert bundle_file(tmp_path, group) == tmp_path / name
    assert bundle_file(tmp_path, "map_3") is None
    assert bundle_file(tmp_path, "map_") is None


def test_an_export_without_a_text_group_is_refused(tmp_path: Path) -> None:
    mod = soc_build.ModWriter(tmp_path / "mod")
    with pytest.raises(soc_inputs.MissingInput):
        soc_build.add_text(mod, tmp_path, {"MSG_K": "Earthgift Shrine"})
    mod.abort()


def test_a_failed_build_leaves_the_previous_mod_as_it_was(tmp_path: Path) -> None:
    export = _export(tmp_path / "export")
    out = tmp_path / "mod"
    (out / "old").mkdir(parents=True)
    mod = soc_build.ModWriter(out)
    taken = soc_build.NewMap(
        group="map_x", base="Map_X_1", name="Map_x_2", map_id=76, script_id=900
    )
    with pytest.raises(ValueError):
        soc_build.add_map(export, mod, taken, LAYERS)
    mod.abort()
    assert [p.name for p in out.iterdir()] == ["old"]
    assert not mod.out.exists()


@pytest.mark.parametrize("more", [0, 1])
def test_a_build_with_many_faults_says_a_few_and_lists_them_all(
    tmp_path: Path, more: int
) -> None:
    faults = [f"fault {n}" for n in range(soc_modwriter.FAULTS_SHOWN + more)]
    mod = soc_build.ModWriter(tmp_path / "mod")
    mod.checks.append(lambda _: faults)
    with pytest.raises(ValueError) as failed:
        mod.finish()
    said = str(failed.value)
    assert (faults[-1] in said, str(mod.faults) in said) == (not more, bool(more))
    assert mod.faults.read_text(encoding="utf-8").splitlines() == faults
    # a list that cannot be written, or taken away again, hides no fault and stops no good build
    mod.faults.unlink()
    mod.faults.mkdir()
    assert faults[0] in mod._say(faults)
    mod = soc_build.ModWriter(tmp_path / "mod")
    mod.put("g", "a", ".txt", "x", "a")
    mod.finish()
    mod.faults.rmdir()
    mod.faults.write_text("old", encoding="utf-8")
    mod = soc_build.ModWriter(tmp_path / "mod")
    mod.put("g", "a", ".txt", "x", "a")
    mod.finish()
    assert not mod.faults.exists()


def test_a_finished_build_that_cannot_take_its_place_leaves_the_last_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "mod"
    (out / "old").mkdir(parents=True)
    mod = soc_build.ModWriter(out)
    mod.put("g", "a", ".txt", "x", "a")
    rename, waits = Path.rename, []
    # how often another program still has the folder open
    held = soc_modwriter.RENAME_TRIES

    def refused(self: Path, target: Path) -> Path:
        if self == mod.staging and len(waits) < held:
            raise PermissionError(self)
        return rename(self, target)

    monkeypatch.setattr(Path, "rename", refused)
    monkeypatch.setattr(soc_modwriter.time, "sleep", waits.append)
    with pytest.raises(PermissionError):
        mod.finish()
    assert [p.name for p in out.iterdir()] == ["old"]
    # a run that was stopped with the last build still set aside: it is not lost either
    out.rename(out.with_name(out.name + mod.LAST_SUFFIX))
    waits.clear()
    with pytest.raises(PermissionError):
        mod._replace()
    assert [p.name for p in out.iterdir()] == ["old"]
    waits.clear()
    held = 2  # a virus scanner that lets go in time: waited for
    mod.finish()
    assert waits == [soc_modwriter.RENAME_PAUSE] * 2
    assert sorted(p.name for p in tmp_path.iterdir()) == ["mod"]
    assert sorted(p.name for p in out.iterdir()) == ["files.json", "g"]


def test_two_maps_in_one_group_share_its_package_and_tables(tmp_path: Path) -> None:
    export = _export(tmp_path / "export")
    mod = soc_build.ModWriter(tmp_path / "mod")
    soc_build.add_map(export, mod, SPEC, LAYERS)
    second = soc_build.NewMap(
        group="map_x", base="Map_X_1", name="Map_x_3", map_id=901, script_id=901
    )
    soc_build.add_map(export, mod, second, LAYERS)
    mod.finish()
    out = tmp_path / "mod"
    package = json.loads(
        (out / "map_x" / soc_build.MAP_RES / "Map_x" / "package.json").read_text(
            encoding="utf-8"
        )
    )
    assert [m["name"] for m in package["map"]] == ["Map_x_1", "Map_x_2", "Map_x_3"]
    rows = list(
        csv.reader(
            (out / soc_build.MASTER_DIR / "map_script.csv").open(encoding="utf-8")
        )
    )
    assert [r[0] for r in rows[1:]] == ["900", "901"]


def test_a_world_cell_takes_another_cells_values_in_every_layer() -> None:
    import soc_dungeon

    layered = {
        "layers": [
            {"name": "A", "data": [1, 2, 3, 4]},
            {"type": "group", "layers": [{"name": "B", "data": [5, 6, 7, 8]}]},
        ]
    }
    soc_dungeon.copy_cell(layered, (0, 0), (1, 1), 2)
    assert layered["layers"][0]["data"] == [1, 2, 3, 1]
    assert layered["layers"][1]["layers"][0]["data"] == [5, 6, 7, 5]


def test_a_world_doors_picture_is_laid_over_its_own_bottom_tile() -> None:
    import soc_dungeon

    size = soc_dungeon.WORLD_SIZE * soc_dungeon.WORLD_SIZE

    def layer(name: str, src: int, dst: int) -> dict[str, Any]:
        data = [0] * size
        data[0], data[1] = src, dst
        return {"name": name, "data": data}

    tilemap = {
        "layers": [
            {
                "type": "group",
                "layers": [
                    layer(
                        "BottomLayer", 1027, 1040
                    ),  # grass under the source, river here
                    layer("GroundLayer", 1043, 1),
                    layer("UpperLayer", 0, 7),
                ],
            }
        ]
    }
    soc_dungeon.lay_picture(tilemap, (0, 0), (1, 0))
    got = {
        k: v["data"][1]
        for k, v in soc_dungeon.soc_floor.named_layers(tilemap["layers"]).items()
    }
    assert got == {"BottomLayer": 1040, "GroundLayer": 1043, "UpperLayer": 0}
    by_name = {d.name: d for d in soc_dungeon.DUNGEONS}
    # Whisperwind passes like the Waterfall Cavern and shows FF1 PR's mouth; Earthgift
    # takes the plain mouth, not the Cavern of Earth's cell with the pond's animated edge
    assert by_name["Whisperwind Cove"].world_picture == soc_dungeon.PR_CAVE_MOUTH
    assert by_name["Earthgift Shrine"].world_lookalike == soc_dungeon.PR_CAVE_MOUTH


def test_world_doors_compare_reports_a_wrong_picture_and_a_stray_cell() -> None:
    import soc_world_doors_cmp as cmp
    from PIL import Image

    # GBA tiles: 0 grass, 1 river, 2 the mouth's foreground, 3 nothing
    sheet = Image.new("RGBA", (4 * cmp.TILE, cmp.TILE), (0, 0, 0, 0))
    sheet.paste((9, 9, 9, 255), (2 * cmp.TILE, 4, 3 * cmp.TILE, 12))
    # cells: two mouths over grass (FF1 PR draws one with an extra upper tile), a door with the
    # mouth over the river
    gba = {
        "width": 4,
        "layers": [{"tiles": [0, 0, 0, 1]}, {"tiles": [2, 2, 2, 2]}],
    }
    gba["layers"][1]["tiles"][2] = -1  # cell 2 plain grass
    base_tm = {
        "BottomLayer": [5, 5, 5, 0],
        "GroundLayer": [8, 8, 0, 0],
        "UpperLayer": [0, 4, 0, 0],
    }
    base = {
        "tilemap": base_tm,
        "attribute": {"A": [1, 1, 1, 2]},
        "transportation": {"T": [0] * 4},
    }

    def built_with(**cells: list[int]) -> dict[str, dict[str, list[int]]]:
        out = {k: {n: list(d) for n, d in v.items()} for k, v in base.items()}
        out["tilemap"]["GroundLayer"][3] = 8
        for name, data in cells.items():
            out["tilemap"][name] = data
        return out

    doors = [(3, 0)]
    ok, _ = cmp.compare(gba, sheet, doors, base, built_with(), 4, see_through={0})
    assert ok == []
    bad, _ = cmp.compare(
        gba, sheet, doors, base, built_with(UpperLayer=[0, 4, 0, 4]), 4, {0}
    )
    assert (
        len(bad) == 1 and "picture" in bad[0]
    )  # the pond edge's extra tile copied too
    stray, _ = cmp.compare(
        gba, sheet, doors, base, built_with(BottomLayer=[5, 5, 6, 0]), 4, {0}
    )
    assert len(stray) == 1 and "not a door" in stray[0]
    solid, _ = cmp.compare(
        gba, sheet, doors, base, built_with(BottomLayer=[5, 5, 5, 5]), 4, {0}
    )
    assert len(solid) == 1 and "see-through" in solid[0]


def _world_map(ground: list[int], tiles: list[dict[str, Any]]) -> dict[str, Any]:
    tileset = {"firstgid": 1, "image": "W.png", "name": "W", "tiles": tiles}
    layers = [
        {"name": "BottomLayer", "data": [5, 5, 5, 5]},
        {"name": "GroundLayer", "data": ground},
    ]
    return {"width": 2, "layers": [{"layers": layers}], "tilesets": [tileset]}


def test_the_bestiarys_copies_of_the_world_get_the_doors(tmp_path: Path) -> None:
    import soc_recolour
    import soc_see_map as see
    import soc_world_doors_cmp as cmp
    from PIL import Image

    export, built = tmp_path / "export", tmp_path / "built"
    base = export / see.GROUP / soc_recolour.MAP_RES / see.GROUP_DIR
    # a copy differs from the world off the doors (cell 0), and that stays its own
    for name in see.MAPS:
        (base / name).mkdir(parents=True)
        plain = json.dumps(_world_map([1, 0, 0, 0], [{"id": 8}]))
        (base / name / "tilemap.json").write_text(plain, encoding="utf-8")
    (base / "package.json").write_text('{"texture": []}', encoding="utf-8")
    # the built world: a door in a tile that moves and one in a pasted tile, on the mod's own atlas
    moving = [{"id": 8, "animation": []}, {"id": 40, "animation": [{"tileid": 40}]}]
    world = _world_map([2, 9, 0, 41], moving)
    world["tilesets"][0] |= {"image": "W_soc.png", "name": "W_soc"}
    doors = [(1, 0), (1, 1)]
    mod = soc_build.ModWriter(built)
    soc_recolour.MADE["W_soc"] = Image.new("RGBA", (1, 1))
    try:
        see.add_doors(export, mod, world, doors)
    finally:
        del soc_recolour.MADE["W_soc"]
    mod.finish()

    out = built / see.GROUP / soc_recolour.MAP_RES / see.GROUP_DIR
    assert (out / "W_soc.png").is_file()
    package = json.loads((out / "package.json").read_text(encoding="utf-8"))
    assert package["texture"] == [{"name": "W_soc", "asset": "W_soc"}]
    for name in see.MAPS:
        got = json.loads((out / name / "tilemap.json").read_text(encoding="utf-8"))
        assert cmp.flat_layers(got["layers"])["GroundLayer"] == [1, 9, 0, 41]
        assert got["tilesets"][0]["image"] == "W_soc.png"
        assert [t["id"] for t in got["tilesets"][0]["tiles"]] == [8, 40]
        plain = json.loads((base / name / "tilemap.json").read_text(encoding="utf-8"))
        assert cmp.compare_copy(name, plain, got, world, doors) == []
        # as before there were any doors on it (atlas, two cells, a moving tile), then one fault each
        assert len(cmp.compare_copy(name, plain, plain, world, doors)) == 4
        touched, still, bare = (copy.deepcopy(got) for _ in range(3))
        touched["layers"][0]["layers"][1]["data"][0] = 7
        still["tilesets"][0]["tiles"][1]["animation"] = []
        del bare["layers"][0]["layers"][1]
        for wrong in (touched, still, bare):
            assert cmp.compare_copy(name, plain, wrong, world, doors) != []


@pytest.fixture
def see_map_builds(tmp_path: Path) -> tuple[Path, Path, dict[str, Any]]:
    """An export and a build with See Map's three copies of the world and the build's atlas for them; and the
    built world. No doors, so that nothing but a missing file can differ."""
    import soc_world_doors_cmp as cmp

    export, built = tmp_path / "export", tmp_path / "built"
    world = _world_map([1, 0, 0, 0], [])
    world["tilesets"][0]["image"] = "W_soc.png"
    for root in (export, built):
        for name in cmp.SEE_MAPS:
            path = root / cmp.SEE_MAP_RES / name / cmp.TILEMAP_FILE
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(world), encoding="utf-8")
    (built / cmp.SEE_MAP_RES / "W_soc.png").touch()
    assert cmp.see_map_problems(export, built, world, []) == []
    return export, built, world


def test_world_doors_compare_reports_a_missing_picture_of_see_maps_copies(
    see_map_builds: tuple[Path, Path, dict[str, Any]],
) -> None:
    import soc_world_doors_cmp as cmp

    export, built, world = see_map_builds
    (built / cmp.SEE_MAP_RES / "W_soc.png").unlink()
    found = cmp.see_map_problems(export, built, world, [])
    assert len(found) == len(cmp.SEE_MAPS) and all("W_soc.png" in f for f in found)


def test_world_doors_compare_reports_a_build_without_see_maps_copies(
    see_map_builds: tuple[Path, Path, dict[str, Any]],
) -> None:
    import soc_world_doors_cmp as cmp

    export, built, world = see_map_builds
    shutil.rmtree(built / cmp.SEE_MAP_RES)
    found = cmp.see_map_problems(export, built, world, [])
    assert [f.partition(":")[0] for f in found] == list(cmp.SEE_MAPS)


def _gba_dungeon_dir(tmp: Path) -> Path:
    """A tiny Dawn of Souls extract: one dungeon of three floors (the second a boss floor with a
    side map and an altar back to its own hub), a world map leading to its entrance."""

    def gba_map(i: int, **kw: Any) -> dict[str, Any]:
        base = {
            "id": i,
            "width": 4,
            "height": 4,
            "map_type": 1,
            "tileset": "tilesets/1.json",
            "tiles": [1] * 16,
            "collision": [0] * 16,
            "exits": [],
            "triggers": [],
            "chests": [],
        }
        return {**base, **kw}

    def ex(x: int, y: int, to: int, tx: int, ty: int) -> dict[str, Any]:
        return {"x": x, "y": y, "to_map": to, "to_x": tx, "to_y": ty}

    stairs = [{"x": 3, "y": 0, "kind": "next_floor"}]
    maps = {
        0: gba_map(0, exits=[ex(5, 5, 120, 1, 3)]),
        120: gba_map(120, exits=[ex(1, 3, 0, 5, 6)], triggers=stairs),
        136: gba_map(
            136,
            triggers=stairs,
            floor={
                "group": 1,
                "start_points": [{"x": 0, "y": 3}],
                "chest_slots": [{"x": 2, "y": 2}, {"x": 1, "y": 1}],
            },
        ),
        135: gba_map(
            135,
            exits=[ex(0, 0, 135, 2, 2), ex(3, 3, 124, 1, 1), ex(1, 0, 0, 5, 6)],
            chests=[{"x": 2, "y": 1, "chest": 252}],
            floor={"group": 0, "start_points": [{"x": 3, "y": 2}], "chest_slots": []},
        ),
        124: gba_map(124, exits=[ex(1, 2, 135, 3, 2)]),
        137: gba_map(
            137,
            floor={"group": 1, "start_points": [{"x": 1, "y": 1}], "chest_slots": []},
        ),
    }
    d = tmp / "gba"
    (d / "maps").mkdir(parents=True)
    for i, m in maps.items():
        (d / "maps" / f"{i:02x}.json").write_text(json.dumps(m), encoding="utf-8")
    potion = {"type": "item", "id": 1, "name": "Potion"}
    silk = {"type": "item", "id": 19, "name": "Spider's Silk"}
    dungeon = {
        "label": "earthgift",
        "entrance_map": 120,
        "floors": 3,
        "boss_floors": [{"floor": 2, "map": 135}],
        "normal_maps": [136, 137],
        "chest_contents_by_floor": [
            {"floor": 1, "contents": [silk, potion, potion]},
            {"floor": 2, "contents": None},
            {"floor": 3, "contents": [potion]},
        ],
    }
    table = [{"chest": n, "type": "gil", "amount": n} for n in range(256)]
    table[252] = {"chest": 252, "type": "item", "id": 8, "name": "Megalixir"}
    data = {
        "dungeons": [dungeon],
        "groups": [
            {"group": 0, "chests_by_floor_index": None},
            {"group": 1, "chests_by_floor_index": [2, 0, 1]},
        ],
        "chest_table": table,
    }
    (d / "dungeons.json").write_text(json.dumps(data), encoding="utf-8")
    (d / "tilesets").mkdir()
    Image.new("RGB", (16, 16)).save(d / "tilesets" / "1.png")
    return d


def test_floors_come_in_the_tables_order_with_boss_floors_in_place() -> None:
    import soc_dungeon

    dungeon = {
        "label": "x",
        "floors": 5,
        "boss_floors": [{"floor": 2, "map": 9}, {"floor": 5, "map": 8}],
        "normal_maps": [1, 2, 3],
    }
    assert soc_dungeon.floor_sequence(dungeon) == [1, 9, 2, 3, 8]
    with pytest.raises(ValueError, match="more normal maps"):
        soc_dungeon.floor_sequence({**dungeon, "normal_maps": [1, 2, 3, 4]})


def test_a_dungeons_maps_lead_into_each_other(tmp_path: Path) -> None:
    import soc_dungeon

    dungeons = (soc_dungeon.DUNGEONS[0],)
    plan = soc_dungeon.plan(_gba_dungeon_dir(tmp_path), dungeons)
    assert plan.sequence[0] == [120, 136, 135, 137]
    assert set(plan.maps) == {120, 136, 135, 124, 137}  # the side map 124 too
    assert plan.maps[124].floor == 2  # it counts as the boss floor that leads to it
    assert plan.maps[120].points == [(1, 3)]  # where the world map's door leads
    doors = {
        g: {(d.x, d.y): (d.map_id, d.point_id) for d in soc_dungeon.ways_out(p, plan)}
        for g, p in plan.maps.items()
    }
    world = (soc_dungeon.WORLD_MAP_ID, dungeons[0].world_point)
    stairs = soc_dungeon.STAIRS_POINT  # the arrival the plugin redirects
    assert doors[120] == {(1, 3): world, (3, 0): (916, stairs)}  # to floor 1 (0x88)
    assert doors[136] == {(3, 0): (915, stairs)}  # floor 1's stairs: the boss floor
    # arrivals other maps lead to come after the start point: the hub, the side map's way back
    assert plan.maps[135].points == [(3, 2), (2, 2)]  # (3, 2) is also the start
    assert doors[135] == {(0, 0): (915, 2), (3, 3): (904, 1), (1, 0): world}
    assert doors[124] == {(1, 2): (915, 1)}
    with pytest.raises(ValueError, match="last floor"):
        soc_dungeon.ways_out(
            soc_dungeon.Planned(
                137,
                dungeons[0],
                3,
                {"exits": [], "triggers": [{"x": 0, "y": 0, "kind": "next_floor"}]},
            ),
            plan,
        )


def test_exit_spells_work_only_on_the_entrance(tmp_path: Path) -> None:
    import soc_dungeon

    plan = soc_dungeon.plan(_gba_dungeon_dir(tmp_path), (soc_dungeon.DUNGEONS[0],))
    rules = {g: soc_dungeon.menu_rules(p, plan) for g, p in plan.maps.items()}
    assert {g for g, r in rules.items() if r["moving_availability"] == "1"} == {120}


@pytest.mark.parametrize(
    ("monster_set", "grid", "rolls", "rest"),
    [
        ("0", "0", False, "1"),
        ("72", "0", False, "0"),
        ("0", "1", False, "0"),
        ("0", "0", True, "0"),  # the plugin rolls Dawn of Souls' battles by cell
    ],
)
def test_save_and_tents_work_together_where_no_random_battle_can_start(
    monster_set: str, grid: str, rolls: bool, rest: str
) -> None:
    import soc_dungeon

    row = {"monster_set_id": monster_set, "encount_area_grid_id": grid}
    assert soc_dungeon.rest_rules(row, rolls) == {
        "save_availability": rest,
        "sleeping_availability": rest,
    }


def test_a_safe_maps_name_says_so_and_an_unsafe_entrance_has_none(
    tmp_path: Path,
) -> None:
    import soc_dungeon

    plan = soc_dungeon.plan(_gba_dungeon_dir(tmp_path), (soc_dungeon.DUNGEONS[0],))

    def title(gba_id: int, save: str) -> str:
        p = plan.maps[gba_id]
        p.spec = dataclasses.replace(
            soc_build.CLONE_TEST, row={"save_availability": save}
        )
        return soc_dungeon.map_title(p, plan)

    assert [title(g, "1") for g in (120, 135, 124)] == [
        "Safe",
        "B2 (Safe)",
        "B2 (Safe)",
    ]
    assert [title(g, "0") for g in (120, 135, 124)] == ["", "B2", "B2"]


def test_placed_objects_never_take_a_resident_entitys_id() -> None:
    entity = {"layers": [{"objects": [{"id": 898, "properties": []}]}]}
    placer = soc_floor._Placer(entity)
    tpl = {"properties": [{"name": "entity_id", "type": "int", "value": 0}]}
    placed = [placer.place(tpl, 0, 0, "x", {}) for _ in range(3)]
    assert [o["id"] for o in placed] == [899, 904, 905]
    assert soc_floor.resident_clashes({"layers": [{"objects": placed}]}) == []
    tent = {"properties": [{"name": "entity_id", "type": "int", "value": 901}]}
    assert soc_floor.resident_clashes({"layers": [{"objects": [tent]}]}) == [901]


def test_a_map_plays_its_own_gba_track() -> None:
    import soc_dungeon

    assert soc_dungeon.map_music({"music": 0x14}) == {"bgm_id": "79"}  # Game Over
    assert soc_dungeon.map_music({"music": 0x77}) == {}  # unknown: the base row's


def test_the_ten_chest_floor_can_land_everywhere_and_nothing_else_is_lost() -> None:
    bosses = [10, 20, 30, 40]
    cove = {
        "floors": 40,
        "boss_floors": [{"floor": f} for f in bosses],
        "normal_maps": list(range(soc_mends.TEN_CHESTS, soc_mends.TEN_CHESTS + 36)),
    }
    swaps = soc_mends.order_swaps(soc_mends.WHISPERWIND)
    assert soc_mends.order_faults(cove, swaps) == []
    told = " ".join(soc_mends.order_faults(cove, {}))
    assert [f for f in range(1, 41) if f"B{f} in 0 orders" in told] == list(
        soc_mends.UNMET_FLOORS
    )
    assert [sum(f in s for s in swaps.values()) for f in (18, 33)] == [3, 16]
    for gone in swaps:  # one order fewer is refused
        assert soc_mends.order_faults(
            cove, {s: f for s, f in swaps.items() if s != gone}
        )
    one_more = soc_mends.ten_chest_swaps(soc_mends.ORDERS_ON_B33 + 1)
    assert soc_mends.order_faults(cove, {str(s): list(f) for s, f in one_more.items()})
    assert soc_mends.order_faults(cove, swaps | {"17": [1, 5]})
    elsewhere = cove | {"normal_maps": list(range(36))}
    assert soc_mends.order_faults(elsewhere, {}) == []
    assert soc_mends.order_faults(elsewhere, {"5": [3, 4]})
    for orders in range(1, len(soc_mends.TO_B33) + 1):  # whatever number is chosen
        chosen = soc_mends.ten_chest_swaps(orders)
        built = {str(seed): list(floors) for seed, floors in chosen.items()}
        assert soc_mends.order_faults(cove, built, orders) == []
        assert sum(33 in floors for floors in chosen.values()) == orders


def test_stairs_skip_a_floor_that_is_not_built(tmp_path: Path) -> None:
    import soc_dungeon

    plan = soc_dungeon.plan(_gba_dungeon_dir(tmp_path), (soc_dungeon.DUNGEONS[0],))
    for p in plan.maps.values():
        p.spec = None if p.gba_id in (135, 124) else soc_build.CLONE_TEST
    plan.built_only = True
    doors = soc_dungeon.ways_out(plan.maps[136], plan)
    # 0x89, past the boss floor
    assert [(d.map_id, d.point_id) for d in doors] == [(917, soc_dungeon.STAIRS_POINT)]


def test_chests_get_their_floors_contents_and_flags_in_map_order(
    tmp_path: Path,
) -> None:
    import soc_content
    import soc_dungeon

    gba_dir = _gba_dungeon_dir(tmp_path)
    data = json.loads((gba_dir / "dungeons.json").read_text(encoding="utf-8"))
    data["groups"][1]["chests_by_floor_index"] = [
        1,
        0,
        1,
    ]  # a visit rolls one of the two
    (gba_dir / "dungeons.json").write_text(json.dumps(data), encoding="utf-8")
    plan = soc_dungeon.plan(gba_dir, (soc_dungeon.DUNGEONS[0],))
    records = soc_dungeon.chest_records(plan, gba_dir)
    # floor 1: a chest on both positions (the visit's roll picks), position i holding entry i
    assert [(x, y, c["name"], t) for x, y, c, t in records[136]] == [
        (2, 2, "Spider's Silk", False),
        (1, 1, "Potion", False),
    ]
    # the boss chest, drawn in the map's own tiles
    assert [(c["name"], t) for _, _, c, t in records[135]] == [("Megalixir", True)]
    assert 137 not in records  # no chest slots
    contents = soc_content.Contents({("1", "potion"): 2, ("1", "megalixir"): 9})
    chests = soc_dungeon.place_chests(records, contents)
    assert chests[135] == [soc_floor.Chest(2, 1, 9, 1, 300)]
    # Spider's Silk is not in the PR: left out, but its flag (301) stays taken
    assert chests[136] == [soc_floor.Chest(1, 1, 2, 1, 302, False)]
    assert contents.missing == {("item", 19): "Spider's Silk"}


def test_a_chest_is_its_object_and_lid_on_the_rooms_layer() -> None:
    tpl = _with_room_door(_template_entities())
    keys = ("object_id", "link_object_id", "flag_id", "content_id", "content_num")
    props = [{"name": "object_type", "value": 7}, {"name": "message_key", "value": "x"}]
    props += [{"name": k, "value": 0} for k in (*keys, "entity_id")]
    props.append({"name": "script_id", "value": 505})  # a base chest with an event
    chest = {"id": 9, "name": "x", "x": 0, "y": 0, "properties": props}
    tpl["layers"][0]["objects"].insert(0, chest)  # the chest to copy
    out = soc_floor.entities(
        tpl,
        [(1, 1)],
        [],
        "T",
        rooms=frozenset({(25, 9)}),
        chests=[soc_floor.Chest(25, 9, 9, 1, 300)],
    )
    bottom = next(
        lay["objects"] for lay in out["layers"] if lay["name"] == "BottomObject"
    )
    lid, chest = ({p["name"]: p["value"] for p in o["properties"]} for o in bottom)
    assert [(o["x"] // 16, o["y"] // 16 - 1) for o in bottom] == [(25, 8), (25, 9)]
    assert lid["object_type"] == 1 and not lid["reverse"] and lid["object_id"] == 100
    assert (chest["link_object_id"], chest["flag_id"], chest["content_id"]) == (
        100,
        300,
        9,
    )
    assert (
        chest["content_num"] == 1 and chest["message_key"] == soc_floor.MSG_CHEST_ITEM
    )
    assert chest["script_id"] == 0
    # a chest in a corridor (a Soul of Chaos chest slot outside a room) goes on its layer
    more = soc_floor.add_chests(
        out, [soc_floor.Chest(1, 1, 9, 1, 301)], tpl, frozenset()
    )
    upper = next(o for o in more["layers"] if o["name"] == "UpperObject")["objects"]
    assert [(o["x"] // 16, o["y"] // 16 - 1) for o in upper[-2:]] == [(1, 0), (1, 1)]
    # one that runs an event: linked to a lid of its own, with the script and nothing to give
    lid, box = soc_floor.event_chest(tpl, (15, 17), 70, 756, 2375)
    lid, box = ({p["name"]: p["value"] for p in o["properties"]} for o in (lid, box))
    assert (lid["entity_id"], box["entity_id"]) == (70, 71)
    assert box["link_object_id"] == lid["object_id"] == soc_floor.EVENT_LID_ID
    assert (box["flag_id"], box["script_id"], box["content_num"]) == (756, 2375, 0)


def test_the_megalixir_is_the_elixir_for_the_whole_party() -> None:
    import soc_items as eg

    header = ["id", "sort_id", "renge_id", "menu_renge_id", "battle_renge_id", "sell"]
    item, content = eg.megalixir_rows(header, [["7", "7", "1", "1", "1", "1000"]], 2000)
    assert item == [
        "20008",
        "8",
        "2",
        "2",
        "2",
        "2000",
    ]  # the GBA's sell price, not the Elixir's
    assert content[0] == "20008" and content[-2:] == ["1", "20008"]


def test_the_chests_lines_are_the_roms(tmp_path: Path) -> None:
    lines = [""] * 0xF0 + ["%0 lay\nin it.", "Bags full.", "Nothing."]
    path = tmp_path / "text" / "lang" / "en.json"
    path.parent.mkdir(parents=True)
    (tmp_path / "manifest.json").write_text(json.dumps({"languages": ["en", "de"]}))
    path.write_text(
        json.dumps({"dialogue": lines, "chest_gil": [" gil"]}), encoding="utf-8"
    )
    assert soc_floor.chest_text(tmp_path) == {
        "MSG_SOC_CHEST_ITEM": "(ITEM_N) lay in it.",
        "MSG_SOC_CHEST_GIL": "(NUM) gil lay in it.",
        "MSG_SOC_CHEST_FULL": "Bags full.",
        "MSG_SOC_CHEST_EMPTY": "Nothing.",
    }
    lines[0xF2] = ""
    path.write_text(
        json.dumps({"dialogue": lines, "chest_gil": [" gil"]}), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="0xF2"):
        soc_floor.chest_text(tmp_path)


def test_things_are_matched_by_number_whatever_the_rom_calls_them() -> None:
    import soc_content
    import soc_names

    known = soc_names.Names({2: "Potion", 104: "Nunchaku"}, {1: "Goblin"})
    records = [{"id": 1, "name": "ポーション"}, {"id": 5, "name": "ターボエーテル"}]
    potion, new = soc_names.keyed(records, known, "item")
    assert (potion["name"], potion["own_name"]) == ("Potion", "ポーション")
    assert new["name"] == new["own_name"] == "ターボエーテル"
    red_cap = [{"id": 55, "name": "あかいぼうし"}]
    assert soc_names.keyed(red_cap, known, "armor")[0]["name"] == "Red Cap"
    with pytest.raises(ValueError, match="new, but named like"):
        soc_names.keyed([records[0], {"id": 5, "name": "Potion"}], known, "item")
    contents = soc_content.Contents({("1", "potion"): 2}, known=known)
    assert contents.lookup({"type": "item", "id": 1, "name": "ポーション"}) == (2, 1)
    assert contents.lookup({"type": "item", "id": 5, "name": "ターボエーテル"}) is None
    # (skills share a name, as six kinds of Gaze do: a name is one row)
    for kind in ("item", "weapon", "armor", "monster", "key_item"):
        rows = [r for n in range(256) if (r := soc_names.pr_number(kind, n))]
        assert len(rows) == len(set(rows)), kind


def test_every_name_the_build_goes_by_is_one_it_gives_a_thing() -> None:
    import soc_items
    import soc_names
    import soc_weaponlooks

    new = {
        *soc_items.GEAR_EFFECTS,
        *soc_items.DODGE_LOOK,
        *soc_items.WEAR_CONDITION,
        *soc_items.WEAR_RATE,
        soc_items.MEGALIXIR_NAME,
        *soc_weaponlooks.HELD_AS,
    }
    assert new == set(soc_names.LABELS.values())


def test_new_gear_takes_the_place_kept_for_it_in_the_games_gear_order() -> None:
    import soc_sort

    header = ["id", "content_id"]
    rows = [["1", "86"], ["1002", "95"], ["1007", "92"], ["1126", "135"]]
    pieces = {("weapon", 32): 322, ("armor", 1): 335}  # Ultima Weapon, Bard's Tunic
    assert soc_sort.rows_for(header, rows, pieces) == [["1002", "322"], ["1126", "335"]]
    with pytest.raises(ValueError, match="no place"):
        soc_sort.rows_for(header, rows, {("weapon", 66): 400})


def _gear(tmp_path: Path, name: str, rows: list[tuple[int, int, int, int]]) -> Path:
    """A folder with a weapon table of (id, sort_id, attack, accuracy) and an armour table without rows."""
    folder = tmp_path / name / soc_build.MASTER_DIR
    folder.mkdir(parents=True)
    lines = ["id,sort_id,attack,accuracy_rate", *(",".join(map(str, r)) for r in rows)]
    (folder / "weapon.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    armor = "1,1,1" if name == "export" else "20101,2,2"
    (folder / "armor.csv").write_text(
        f"id,sort_id,defense\n{armor}\n", encoding="utf-8"
    )
    return tmp_path / name


def test_new_gear_stands_between_its_neighbours_in_strength_for_optimize(
    tmp_path: Path,
) -> None:
    import soc_gear_rank as rank

    game = [(1, 1, 0, 0), (2, 2, 10, 5), (3, 5, 20, 10), (4, 6, 30, 10)]
    export = _gear(tmp_path, "export", game)
    base = list(rank.table("weapon", export).values())
    new = [
        {"id": str(i), "attack": str(a), "accuracy_rate": str(h)}
        for i, a, h in ((900, 20, 10), (901, 20, 5), (902, 99, 0))
    ]
    listed = {"2": 0, "900": 1, "3": 2, "4": 3, "901": 4, "902": 5}
    # 900 equals base piece 3 and is listed before it; 902 is stronger than every base piece
    placed = rank.places("weapon", base, new, listed)
    assert placed == {"901": "3", "900": "4", "902": "7"}
    with pytest.raises(ValueError, match="no number left"):
        rank.places("weapon", base, [{**new[0], "attack": "15"}] * 3, listed)
    with pytest.raises(ValueError, match="ranked above"):
        rank.places(
            "weapon", [*base, {**base[1], "id": "5", "sort_id": "9"}], new, listed
        )

    # 20102 is as strong as base piece 3, which Dawn of Souls lists just before it
    good = _gear(tmp_path, "good", [(20101, 3, 20, 5), (20104, 7, 99, 0)])
    assert rank.problems(good, export) == []
    bad = _gear(tmp_path, "bad", [(20101, 2, 20, 5), (20104, 4, 99, 0), (4, 8, 30, 10)])
    tied = _gear(tmp_path, "tied", [(20102, 4, 20, 10)])
    assert rank.problems(tied, export) == [
        "weapon 20102 (20, 10) ranks below 3 (20, 10)"
    ]
    found = rank.problems(bad, export)
    assert "weapon 20101 shares 2 with 2" in found
    assert "weapon 20104 (99, 0) ranks below 3 (20, 10)" in found
    assert "weapon 4: the game's own number 6 is now 8" in found


def test_the_gear_ranking_check_fails_when_it_compared_nothing(tmp_path: Path) -> None:
    import soc_gear_rank as rank
    from soc_modwriter import FILES_FOLDER

    export = _gear(tmp_path, "export", [(1, 1, 0, 0), (2, 5, 10, 5)])
    built = _gear(tmp_path / "mod", FILES_FOLDER, [(20101, 3, 5, 5)])
    empty = tmp_path / "empty"
    empty.mkdir()
    no_piece = "weapon: nothing compared, the build has no new piece"
    no_table = "weapon: nothing compared, the export has no weapon table"
    assert no_piece in rank.problems(empty, export)
    assert no_table in rank.problems(built, empty)
    # by hand it takes the mod folder as well as the folder of its files
    assert rank.main([str(tmp_path / "mod"), "--export", str(export)]) == 0
    assert rank.main([str(empty), "--export", str(export)]) == 1


def test_a_one_layer_map_teaches_the_walking_layer_of_a_two_layer_schema() -> None:
    tilemap = pr_tilemap(stacked([5] * (W * H)))
    ground = {"layers": [{"name": "GroundCollision", "data": [0] * (W * H)}]}
    stack = soc_floor.cell_stacks(tilemap, ground, soc_floor.DEFAULT_SCHEMA)[0]
    # BottomCollision (rooms) missing: blocked; UpperCollision: the map's one walking layer
    assert stack[-2:] == (1, 0)


def _layered(width: int, stacks: dict[str, list[int]]) -> dict[str, Any]:
    return {
        "width": width,
        "tilesets": [{"firstgid": 1, "tiles": []}],
        "layers": [{"name": n, "data": list(d)} for n, d in stacks.items()],
    }


def test_drawn_chests_open_and_remember_the_floor_under_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import soc_dungeon
    import soc_tilesets

    group = "map_g"
    src = soc_tilesets.res(tmp_path, group)
    (src / "Map_g_1").mkdir(parents=True)
    (src / "package.json").write_text(
        json.dumps({"map": [{"name": "Map_g_1"}]}), encoding="utf-8"
    )
    # a base map with a chest at (1, 0): gid 7 on the bottom layer (animated 6 -> 7), 519 on the
    # upper one (not animated), the blank tile (1) on the ground layer
    base = _layered(
        2, {"BottomLayer": [1, 7], "GroundLayer": [1, 1], "UpperLayer": [513, 519]}
    )
    opening = [{"duration": 1, "tileid": 6}, {"duration": 1, "tileid": 7}]
    base["tilesets"][0]["tiles"] = [
        {"id": 6, "animation": opening},
        {"id": 99, "animation": [{"duration": 1, "tileid": 99}]},
    ]
    chest = {
        "x": 16,
        "y": 16,
        "properties": [{"name": "object_type", "value": soc_floor.OBJ_TREASURE}],
    }
    files = {
        "tilemap": base,
        "collision": {"layers": []},
        "entity_default": {"layers": [{"objects": [chest]}]},
    }
    for name, data in files.items():
        (src / "Map_g_1" / f"{name}.json").write_text(
            json.dumps(data), encoding="utf-8"
        )
    # a new floor (its ground layer has a ledge, 346, under the corridor chest) whose tileset has
    # the chest tile without its animation (a record the tile already has: the animation joins
    # it); chest slots at (0, 0) (corridor) and (1, 0) (room)
    new = _layered(
        2, {"BottomLayer": [40, 41], "GroundLayer": [346, 1], "UpperLayer": [552, 553]}
    )
    new["tilesets"][0]["tiles"] = [{"id": 6, "type": "chest"}]
    slots = [
        soc_floor.Chest(0, 0, 2, 1, 300, False),
        soc_floor.Chest(1, 0, 2, 1, 301, False),
    ]
    floors = soc_dungeon.draw_chests(
        tmp_path, group, new, 2, slots, frozenset({(1, 0)})
    )
    soc_dungeon.add_animations(new, soc_dungeon.chest_tiles(tmp_path, group).animations)
    tiles = {t["id"]: t for t in new["tilesets"][0]["tiles"]}
    assert sorted(tiles) == [
        6,
        518,
    ]  # merged once; the upper chest tile gets a still frame
    assert tiles[6]["animation"] == opening and tiles[6]["type"] == "chest"
    assert [f["tileid"] for f in tiles[518]["animation"]] == [518]
    # the corridor chest is drawn on both walking layers, the room's has its upper look; the
    # ledge under the corridor chest stays (the chest is blank there)
    data = {lay["name"]: lay["data"] for lay in new["layers"]}
    assert data == {
        "BottomLayer": [7, 7],
        "GroundLayer": [346, 1],
        "UpperLayer": [7, 519],
    }
    assert floors == {(0, 0): [40, 552], (1, 0): [41, 553]}
    # a map that uses the chest's tile as scenery too (0xA9: its black filler) animates nothing of
    # it, so nothing of it is restored; a boss chest drawn in the map's tiles does not count
    shared = _layered(3, {"BottomLayer": [40, 41, 7], "UpperLayer": [552, 553, 519]})
    boss = soc_floor.Chest(2, 0, 9, 1, 302)  # in the tiles
    room = frozenset({(1, 0)})
    floors = soc_dungeon.draw_chests(tmp_path, group, shared, 3, [boss, slots[1]], room)
    assert [t["id"] for t in shared["tilesets"][0]["tiles"]] == [6, 518]
    assert floors == {(1, 0): [41, 553]}
    boss_only = _layered(2, {"BottomLayer": [40, 7], "UpperLayer": [552, 519]})
    soc_dungeon.draw_chests(
        tmp_path, group, boss_only, 2, [soc_floor.Chest(1, 0, 9, 1, 303)]
    )
    assert [t["id"] for t in boss_only["tilesets"][0]["tiles"]] == [6, 518]
    scenery = _layered(2, {"BottomLayer": [7, 41], "UpperLayer": [519, 553]})
    floors = soc_dungeon.draw_chests(tmp_path, group, scenery, 2, [slots[1]], room)
    assert scenery["tilesets"][0]["tiles"] == [] and floors == {(1, 0): []}
    # a group with no chest of its own (a town, the world map) built with the game: the cave's
    # chest goes over the ground, numbered for pasting; ground kept on the layer above moves under
    town = soc_tilesets.res(tmp_path, "map_t")
    town.mkdir(parents=True)
    (town / "package.json").write_text(json.dumps({"map": []}), encoding="utf-8")
    monkeypatch.setattr(soc_dungeon.soc_stairs, "SOURCE_GROUP", group)
    monkeypatch.setattr(soc_dungeon, "GAME", [tmp_path])
    first = soc_dungeon.CHEST_FIRST_GID
    field = _layered(2, {"BottomLayer": [40, 0], "GroundLayer": [1, 96]})
    floors = soc_dungeon.draw_chests(tmp_path, "map_t", field, 2, slots)
    data = {lay["name"]: lay["data"] for lay in field["layers"]}
    assert data == {"BottomLayer": [40, 96], "GroundLayer": [first + 6, first + 6]}
    assert floors == {(0, 0): [1], (1, 0): [96]}
    (entry,) = field["tilesets"][0]["tiles"]
    frames = [f["tileid"] for f in entry["animation"]]
    assert (entry["id"], frames) == (first + 5, [first + 5, first + 6])
    # so does a chest standing in the corridor's lava, on the layer over the lava
    lava = _layered(
        2,
        {
            "BottomLayer": [40, 41],
            "GroundLayer": [1, 1],
            "UpperLayer": [40, 41],
            "CeilLayer": [1, 1],
            "UpperWater": [881, 0],
        },
    )
    floors = soc_dungeon.draw_chests(tmp_path, group, lava, 2, slots)
    assert {lay["name"]: lay["data"] for lay in lava["layers"]} == {
        "BottomLayer": [40, 7],
        "GroundLayer": [1, 1],
        "UpperLayer": [40, 7],
        "CeilLayer": [first + 6, 1],
        "UpperWater": [881, 0],
    }
    assert floors == {(0, 0): [1], (1, 0): [41, 41]}
    # a floor drawn whole from the ROM takes that chest too, though its group has one:
    # over the floor's own tile, on the view the party sees it in: the room's, or in the corridor
    # the outside view (whose floor goes under the see-through chest)
    monkeypatch.setattr(
        soc_dungeon,
        "pasted_chest",
        lambda export: soc_dungeon.ChestArt({"GroundLayer": 900}),
    )
    rom = _layered(
        2,
        {
            "BottomLayer": [40, 41],
            "GroundLayer": [1, 1],
            "UpperLayer": [50, 51],
            "CeilLayer": [1, 1],
        },
    )
    floors = soc_dungeon.draw_chests(tmp_path, group, rom, 2, slots, room, rom_views=2)
    assert {lay["name"]: lay["data"] for lay in rom["layers"]} == {
        "BottomLayer": [40, 41],
        "GroundLayer": [50, 900],
        "UpperLayer": [900, 51],
        "CeilLayer": [1, 1],
    }
    assert floors == {(0, 0): [50], (1, 0): [1]}


def test_a_gil_chest_says_gil() -> None:
    tpl = _template_entities()
    tpl["layers"][0]["objects"].append(
        {
            **tpl["layers"][0]["objects"][0],
            "properties": [
                {"name": "object_type", "value": 1},
                {"name": "reverse", "value": False},
                {"name": "object_id", "value": 0},
                {"name": "entity_id", "value": 0},
            ],
        }
    )
    props = [
        {"name": k, "value": 0}
        for k in (
            "link_object_id",
            "flag_id",
            "content_id",
            "content_num",
            "message_key",
            "script_id",
        )
    ]
    tpl["layers"][0]["objects"][0]["properties"] += props
    out = soc_floor.add_chests(
        tpl,
        [soc_floor.Chest(1, 1, soc_floor.GIL_CONTENT_ID, 700, 256)],
        tpl,
        frozenset({(1, 1)}),
    )
    chest = {
        p["name"]: p["value"] for p in out["layers"][0]["objects"][-1]["properties"]
    }
    assert (chest["message_key"], chest["content_num"]) == (
        soc_floor.MSG_CHEST_GIL,
        700,
    )


def test_a_map_script_shows_each_set_while_its_flag_has_its_value() -> None:
    import soc_events

    m = soc_events.gates_map_script([(21, 0, "ev_soc_lock"), (902, 1, "ev_soc_seal")])[
        "Mnemonics"
    ]
    # the lock while flag 21 is clear: skip it when the flag is 1
    assert m[2]["operands"]["iValues"][:3] == [21, 1, 5]
    assert m[3]["operands"]["sValues"][0] == "ev_soc_lock"
    assert m[5]["label"] == "gate0"
    # the seal once flag 902 is set: skip it when the flag is 0
    assert m[6]["operands"]["iValues"][:3] == [902, 0, 9]
    assert (m[9]["label"], m[-1]["mnemonic"]) == ("gate1", "Exit")


def test_coming_back_from_a_side_map_shows_no_banner() -> None:
    import soc_dungeon

    inn = {"exits": [{"to_map": 0xAF, "to_x": 23, "to_y": 21}]}
    other_floor = {"exits": [{"to_map": 0xAF, "to_x": 5, "to_y": 5}]}
    maps = [
        (0x7D, inn, []),
        (0xB0, other_floor, []),
        (0x7F, {"exits": []}, [{"to_map": 0xAF, "to_x": 1, "to_y": 2}]),
    ]
    # the inn (a side map) and 0x7F lead back without a banner; another floor's stairs do not count
    assert soc_dungeon.quiet_arrivals(maps, 0xAF) == {(23, 21), (1, 2)}


def test_a_map_leading_back_onto_itself_shows_no_banner(tmp_path: Path) -> None:
    import soc_dungeon

    (tmp_path / "events").mkdir()
    loads = [
        {"op": "load_map", "map": 0x99, "x": 46, "y": 18},
        {"op": "load_map", "map": 0x9A, "x": 1, "y": 1},
    ]
    (tmp_path / "events" / "2493.json").write_text(json.dumps({"commands": loads}))
    gba = {
        "exits": [
            {"to_map": 0x99, "to_x": 31, "to_y": 13},
            {"to_map": 0x7F, "to_x": 5, "to_y": 5},
        ],
        "triggers": [{"event": 0x2493}, {"kind": "next_floor"}],
        "npcs": [{"event": 0}],
    }
    assert soc_dungeon.same_map_arrivals(tmp_path, gba, 0x99) == {(31, 13), (46, 18)}


def test_a_fall_back_to_the_start_takes_its_own_arrival_point() -> None:
    """0xA9: a fresh arrival on the start shows the banner, so a fall must not share its point;
    nor is it a way out for the minimap to mark."""
    import soc_dungeon

    gba = {
        "floor": {"start_points": [{"x": 36, "y": 26}]},
        "triggers": [],
        "exits": [
            {"x": 37, "y": 14, "to_map": 0xA9, "to_x": 36, "to_y": 26},
            {"x": 1, "y": 1, "to_map": 0xA9, "to_x": 5, "to_y": 5},
        ],
    }
    p = soc_dungeon.Planned(0xA9, soc_dungeon.DUNGEONS[0], 1, gba)
    p.point((36, 26))
    the_plan = soc_dungeon.Plan({0xA9: p}, {0: [0xA9]})
    doors = soc_dungeon.ways_out(p, the_plan)
    assert [(d.point_id, d.marked) for d in doors] == [
        (soc_dungeon.FALL_POINT, False),
        (2, True),
    ]


def test_a_tasks_mark_moves_to_where_the_event_draws_the_stairs() -> None:
    """0xC8's sage marks the last stage before the flash, 0xBC's man after it."""
    import soc_npcs
    import soc_stairs

    def ats(commands: list[dict[str, Any]], flags: list[int]) -> list[int]:
        return [c["at"] for c in soc_stairs.set_at_reveal(commands, flags)]

    sage = [
        {"at": 0, "op": "unknown_84", "bytes": [2, 255]},
        {"at": 2, "op": "load_text"},
        {"at": 4, "op": "fade"},
        {"at": 6, "op": "unknown_87", "bytes": [1, 255]},
        {"at": 8, "op": "fade"},
    ]
    assert ats(sage, [soc_npcs.STAGE_2_FLAG]) == [2, 4, 0, 6, 8]
    man = [
        {"at": 0, "op": "unknown_75"},
        {"at": 2, "op": "fade"},
        {"at": 4, "op": "set_flag", "bank": soc_stairs.SOC_BANK, "flag": 0},
    ]
    assert ats(man, [soc_npcs.SOC_FLAG_BASE]) == [4, 0, 2]
    assert ats(man, [soc_npcs.SOC_FLAG_BASE + 1]) == [0, 2, 4]  # another task's flag
    branch = [sage[0], {"at": 2, "op": "jump", "to": 8}, *sage[3:]]
    with pytest.raises(ValueError):
        soc_stairs.set_at_reveal(branch, [soc_npcs.STAGE_2_FLAG])
    trickster = [{"at": 0, "op": "change_npc_sprite"}, *man[1:]]
    moved = soc_stairs.set_at_reveal(
        trickster, [soc_npcs.SOC_FLAG_BASE], soc_stairs.SPRITE_CHANGES
    )
    assert [c["at"] for c in moved] == [4, 0, 2]


def test_the_beaver_floors_reload_faces_the_sage(tmp_path: Path) -> None:
    import soc_dungeon

    reload = {"op": "load_map", "map": 0xC8, "x": 27, "y": 24, "unknown_09": 1}
    elsewhere = {**reload, "map": 0xAF, "x": 5}
    (tmp_path / "events").mkdir()
    (tmp_path / "events" / "2347.json").write_text(
        json.dumps({"commands": [{"op": "fade_out"}, elsewhere, reload]})
    )
    assert soc_dungeon.reload_arrivals(tmp_path) == {(27, 24): "up"}


def test_a_quiet_arrival_point_shows_no_banner() -> None:
    import soc_dungeon

    def point(x: int, y: int) -> dict[str, Any]:
        props = {"object_type": soc_floor.OBJ_POINT_IN, "title_type": 1}
        return {
            "x": x * 16,
            "y": (y + 1) * 16,
            "properties": [{"name": k, "value": v} for k, v in props.items()],
        }

    start, reload = point(26, 44), point(27, 24)
    soc_dungeon.quiet_points({"layers": [{"objects": [start, reload]}]}, {(27, 24)})
    assert start["properties"][1]["value"] == 1
    assert reload["properties"][1]["value"] == 4  # the place is set, silently


def test_the_trials_base_dragons_get_a_name_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import soc_dungeon
    import soc_encounters
    import soc_monsters

    # formation 5 is the base White Dragon (its battle copy, PR 301), 6 a new dragon (PR 130)
    monkeypatch.setattr(soc_dungeon, "TRIAL_PARTIES", {5: 900, 6: 901})
    slots = [f"monster{n}" for n in range(1, soc_encounters.SLOT_COUNT + 1)]
    blank = {s: "0" for s in slots}
    parties = SimpleNamespace(
        header=["id", *slots],
        rows=[
            ["900", *{**blank, "monster2": "301"}.values()],
            ["901", *{**blank, "monster1": "130"}.values()],
        ],
    )
    kinds = soc_dungeon.trial_kinds(
        {"dragon_formations": [6, 5]}, parties, {66: 301, 128: 130}
    )
    assert kinds == [128, 66]
    (tmp_path / "monsters.json").write_text(
        json.dumps([{"id": 66, "name": "White Dragon"}, {"id": 128, "name": "Echidna"}])
    )
    assert soc_monsters.name_texts(tmp_path, kinds) == {
        "MSG_SOC_MON_NAME_128": "Echidna",
        "MSG_SOC_MON_NAME_066": "White Dragon",
    }


def test_lock_cells_are_the_statue_and_its_blocks() -> None:
    import soc_dungeon

    entrance = {
        "npcs": [{"x": 8, "y": 10, "event": 9000}, {"x": 11, "y": 6, "event": 9206}],
        "triggers": [
            {"x": 10, "y": 6, "kind": "block"},
            {"x": 11, "y": 5, "kind": "next_floor"},
        ],
    }
    assert soc_dungeon.lock_cells(entrance, soc_dungeon.DUNGEONS[1]) == [
        (11, 6),
        (10, 6),
    ]


def test_an_entrance_statue_says_its_line_when_talked_to() -> None:
    import soc_dungeon
    import soc_npcs

    # the NPC the build copies runs a script of its own when talked to
    template = {
        "properties": [
            {"name": "entity_id", "value": 3},
            {"name": "action_id", "value": soc_dungeon.NPC_RUN_SCRIPT},
            {"name": "script_id", "value": 77},
            {"name": "message_key", "value": "MSG_OTHER"},
        ]
    }
    statue = {"x": 11, "y": 6, "sprite": next(iter(soc_npcs.SPRITES))}
    for d in soc_dungeon.DUNGEONS:
        built = soc_dungeon.statue_npc(template, statue, 16, d)
        assert {p["name"]: p["value"] for p in built["properties"]} == {
            "entity_id": 16,
            "action_id": soc_dungeon.NPC_TALK,
            "script_id": 0,
            "message_key": d.statue_key,
        }


def test_gba_dialogue_becomes_pr_text_boxes() -> None:
    import soc_events

    gba = "This is the old wine cellar.\n\n\nOnce you could walk in,\nnot now."
    assert soc_events.pr_text(gba) == (
        r"This is the old wine cellar.<P>\nOnce you could walk in, not now."
    )


def test_a_weapon_strong_against_families_takes_their_species_group() -> None:
    import soc_items

    # FF1 PR's species_group rows: group 5 holds species 6 (giant), group 9 holds 1 and 4
    groups = soc_items.species_groups_of(
        {
            "1": {"group_id": "5", "species_id": "6"},
            "2": {"group_id": "9", "species_id": "1"},
            "3": {"group_id": "9", "species_id": "4"},
        }
    )
    assert soc_items.effective_species(["giant"], groups) == "5"
    assert soc_items.effective_species(["regenerating", "lycanthrope"], groups) == "9"
    assert soc_items.effective_species([], groups) == "0"


def test_a_new_weapon_gets_its_own_picture_and_its_hit(tmp_path: Path) -> None:
    import soc_weaponlooks
    from PIL import Image
    from soc_modwriter import ModWriter

    master = tmp_path / "export" / soc_weaponlooks.MASTER_DIR
    master.mkdir(parents=True)
    (master / "battle_equipment_asset.csv").write_text(
        "id,asset_name,type_id,motion_type,se_asset_id\n"
        "9,wp_ff1_sw02_c00,1,2,33\n3,wp_ff1_kn00_c00,2,1,31\n",
        encoding="utf-8",
    )
    (master / "battle_effect_asset.csv").write_text(
        "id,asset_name,se_asset_id\n97,ef_ff1_hitslashspurple,388\n"
        "49,ef_ff0_scourge,232\n58,ef_ff0_banish,241\n30,ef_ff0_fire,218\n"
        "70,ef_ff0_gazestone,248\n",
        encoding="utf-8",
    )
    pictures = tmp_path / "gba" / "sprites" / "weapons"
    pictures.mkdir(parents=True)
    for n in range(4):
        for weapon in (41, 42):
            Image.new("RGBA", (3, 2), (9, 9, 9, 255)).save(
                pictures / f"{weapon}_{n}.png"
            )

    def weapon(i: int, name: str, art: int, hit: int) -> dict[str, Any]:
        return {"id": i, "name": name, "battle_art": art, "battle_hit": hit}

    pairs = [
        (
            weapon(1, "Broadsword", 500, 7),
            {"battle_equipment_asset_id": "9", "battle_effect_asset_id": "117"},
        ),
        (
            weapon(2, "Knife", 600, 8),
            {"battle_equipment_asset_id": "3", "battle_effect_asset_id": "96"},
        ),
    ]
    looks = soc_weaponlooks.WeaponLooks(tmp_path / "export", tmp_path / "gba", pairs)
    mod = ModWriter(tmp_path / "mod")
    row: dict[str, str] = {}
    looks.give(mod, weapon(41, "Dagger of the Same Shape", 600, 7), row)
    assert row == {
        "battle_equipment_asset_id": "20041",
        "battle_effect_asset_id": "117",
    }
    looks.give(mod, weapon(42, "Lightbringer", 700, 0x25), row)  # held as a Broadsword
    assert row["battle_effect_asset_id"] == soc_weaponlooks.NEW_HITS[0x25]
    assert looks.added == [
        ["20041", "wp_ff1_n41_c00", "2", "1", "31"],
        ["20042", "wp_ff1_n42_c00", "1", "2", "33"],
    ]
    looks.write(mod, tmp_path / "export")
    added = mod.tables["battle_effect_asset"][1]
    hit = [soc_weaponlooks.NEW_HITS[0x2B], "ef_ff1_hitslashspurple", "388"]
    assert added[0] == hit
    # each changed picture is a row of its own, and the plugin is told what to change in it
    assert list(json.loads(mod.extra_files["hits.json"])) == [r[0] for r in added]
    names = ("scourge", "banish", "fire", "gazestone")
    assert [r[1] for r in added[1:]] == [f"ef_ff0_{name}" for name in names]
    # in the bottom left corner of the kind's own canvas, where the game holds it
    for name, size in (("41", (32, 28)), ("42", (54, 46))):
        (path,) = mod.out.rglob(f"WP_FF1_N{name}_C00/Default_03.png")
        picture = Image.open(path).convert("RGBA")
        assert picture.size == size
        assert picture.getbbox() == (0, size[1] - 2, 3, size[1])
    with pytest.raises(ValueError, match="no base weapon"):
        looks.give(mod, weapon(43, "Unknown", 800, 7), {})


def test_new_equipment_never_gets_a_resistance_the_gba_lacks() -> None:
    import soc_items

    def armour(name: str, resist: list[str], defense: int) -> dict[str, Any]:
        return {
            "name": name,
            "slot_icon": "s",
            "equip_base": ["a"],
            "resist": resist,
            "defense": defense,
        }

    pairs = [
        (armour("Aegis", ["stone", "poison"], 16), {"id": "1"}),
        (armour("Plain", [], 30), {"id": "2"}),
        (armour("Flame", ["ice"], 12), {"id": "3"}),
    ]
    # a stone-proof shield: Aegis would add poison, Flame ice; the plain one adds nothing
    g, _ = soc_items.equipment_model(armour("Crystal", ["stone"], 14), pairs, "armor")
    assert g["name"] == "Plain"
    g, _ = soc_items.equipment_model(
        armour("Genji", ["stone", "poison"], 20), pairs, "armor"
    )
    assert g["name"] == "Aegis"


def test_an_item_casting_a_spell_takes_the_abilitys_effect() -> None:
    import soc_items

    item_cols = {"id": "0", "sort_id": "0", "system_id": "2", "buy": "0", "sell": "0"}
    item_cols |= dict.fromkeys(soc_items.ABILITY_COLUMNS, "0")
    tonic = {**item_cols, "id": "33"}
    names = {("1", "33"): "<IC_BAG>Strength Tonic", ("1", "1"): "<IC_BAG>Potion"}
    fira = dict.fromkeys(soc_items.ABILITY_COLUMNS.values(), "7") | {
        "id": "41",
        "system_id": "3",
    }
    game = soc_items.Game(
        {
            "item": {"33": tonic, "1": {**item_cols, "id": "1"}},
            "weapon": {},
            "armor": {},
        },
        {},
        names,
        {},
        {"fira": fira},
    )
    spells = [{"name": f"s{i}"} for i in range(60)]
    spells[41] = {"name": "Fira"}
    fang = {
        "id": 21,
        "name": "Red Fang",
        "field_effect": "cast_spell",
        "battle_spell": 41,
        "field_spell": 48,
        "price": 0,
        "sell_price": 100,
    }
    row = soc_items.item_row(game, fang, 21, spells)
    assert row["battle_function_group_id"] == "7" and row["id"] == "21"
    # it points at the side the spell is for, and the plugin is told the spell
    assert (row["system_id"], row["sell"]) == ("3", "100")
    assert game.casts == {"21": 41}
    # for a game that does not take the spell: out of the battle's list, if it does damage
    header, harmless = list(row), {**row, "id": "22", "standard_value": "0"}
    rows = [list(row.values()), list(harmless.values())]
    (left,) = soc_items.unusable_without_casts(header, rows, {"21": 41, "22": 41})
    assert dict(zip(header, left, strict=True)) == {
        **row,
        "battle_function_group_id": "0",
    }
    apple = {
        "id": 36,
        "name": "Golden Apple",
        "field_effect": "max_hp_up",
        "power": 10,
        "price": 0,
        "sell_price": 5,
    }
    # a stat raiser takes the Potion's menu row (the plugin raises the stat), not in battle
    raised = soc_items.item_row(game, apple, 36, spells)
    assert raised["system_id"] != "0" and raised["battle_function_group_id"] == "0"
    assert soc_items.raiser(apple)["stat"] == "max_hp"
    assert (
        soc_items.raiser({**apple, "power": soc_items.PLUS_POWER})["amount"] == "plus"
    )
    assert "Golden Apple" not in game.reduced  # it raises max HP now (the plugin)


def test_the_capes_take_the_protect_cloaks_dodge_animation() -> None:
    import soc_items

    names = {("3", "44"): "<IC_SHIELD>Protect Cloak", ("3", "32"): "<IC_SHIELD>Buckler"}
    armor = {
        "44": {"id": "44", "guard_icon": "73"},
        "32": {"id": "32", "guard_icon": "62"},
    }
    game = soc_items.Game({"armor": armor}, {}, names, set(), {}, {})
    cloak, helm = {"guard_icon": "62"}, {"guard_icon": "0"}
    soc_items.dodge_look(game, "Elven Cloak", cloak)
    soc_items.dodge_look(game, "Genji Helm", helm)
    assert (cloak["guard_icon"], helm["guard_icon"]) == ("73", "0")


def test_equipment_classes_become_a_job_group_reused_or_new() -> None:
    import soc_items

    header = ["id", "job1_accept", "job2_accept", "job7_accept"]
    jobs = soc_items.JobGroups(
        header, {("0", "0", "1"): "10"}, {"warrior": 1, "thief": 2, "knight": 7}, 11
    )
    assert jobs.group_for(frozenset({"knight"})) == "10"  # the game's own group
    assert jobs.group_for(frozenset({"warrior", "knight"})) == "11"  # a new one
    assert jobs.added == [["11", "1", "0", "1"]]
    assert jobs.group_for(frozenset({"knight", "warrior"})) == "11"  # added once


def test_a_new_tileset_floor_walks_where_the_gba_does_on_both_layers() -> None:
    gba_map = {"width": 3, "collision": [0, 0, 15]}
    coll = pr_collision([1, 1, 0], [1, 1, 0], w=3, h=1)
    assert soc_floor.fit_two_layers(coll, gba_map, frozenset({(1, 0)})) == 3
    # corridor (1, 0); room (0, 1); a wall blocked on both layers
    assert [lay["data"] for lay in coll["layers"]] == [[1, 0, 1], [0, 1, 1]]
    # the outside (tile 0) stays shut even where its edge bits leave it open (Hellfire's chasm)
    chasm = {"width": 2, "height": 1, "collision": [3, 0], "tiles": [0, 5]}
    coll = pr_collision([0, 0], [0, 0], w=2, h=1)
    soc_floor.fit_two_layers(coll, chasm, frozenset())
    assert [lay["data"] for lay in coll["layers"]] == [[1, 1], [1, 0]]


def test_weaknesses_and_resistances_become_pr_groups() -> None:
    import soc_resist as r

    assert r.attribute_set(["fire"], ["ice", "stone", "sleep"], ["undead"]) == {
        (1, r.WEAK),
        (2, r.RESIST),
        (r.HOLY, r.WEAK),  # undead: weak to holy, and no stone element resistance
    }
    assert r.condition_set(["sleep", "stone", "fire"]) == {(6, 1), (r.STONE_STATUS, 1)}
    groups = r.Groups(
        "attribute_group",
        "attribute_id",
        ["id", "group_id", "attribute_id", "type_id", "mes_id_name"],
        {frozenset({(1, 2)}): "5"},
        100,
        50,
    )
    assert groups.id_for(frozenset({(1, 2)})) == "5"
    assert groups.id_for(frozenset()) == r.NONE_GROUP
    assert groups.id_for(frozenset({(2, 1), (1, 2)})) == "50"
    assert groups.added == [
        ["100", "50", "1", "2", "None"],
        ["101", "50", "2", "1", "None"],
    ]


def test_encounter_odds_that_rise_per_step_give_a_step_range() -> None:
    import soc_encounters as e

    assert e.expected_steps([1024], 1024) == 1  # a battle on the first step
    assert e.expected_steps([512], 1024) == pytest.approx(2)
    enc = {"rates": {"3": [512], "6": [256], "0": None}, "rate_out_of": 1024}
    assert e.step_range(3, enc) == e.BASE_STEPS
    assert e.step_range(6, enc) == (200, 300)  # half the odds: twice the steps
    assert e.step_range(0, enc) is None


def test_a_world_style_map_takes_the_rate_of_its_commonest_terrain() -> None:
    import soc_encounters as e

    enc = {
        "rates": {"3": [512]},
        "rate_out_of": 1024,
        "terrain_classes": {"2": 0, "9": 5},
        "terrain_rates": {"0": [256], "5": [1024]},
    }
    # three walkable grass cells (2), one river (9), a wall of river ignored
    gba = {"terrain": [2, 2, 2, 9, 9], "collision": [0, 0, 0, 0, 15]}
    key = e.terrain_rate_key(gba, enc)
    assert key == "terrain:0"
    assert e.step_range(key, enc) == (200, 300)


def test_a_monster_sets_weights_add_up_to_the_games_whole() -> None:
    import soc_encounters as e

    header = ["id"] + [f"monster_set{n}{s}" for n in (1, 2, 3) for s in ("", "_rate")]
    row = dict(
        zip(header, e.monster_set_row(header, 7, [(500, 48), (501, 12), (502, 4)]))
    )
    rates = [int(row[f"monster_set{n}_rate"]) for n in (1, 2, 3)]
    # past its threshold FF1 PR rolls 1-1000 against the set: vanilla sets sum to 1000
    assert sum(rates) == e.SET_WHOLE and rates == [750, 188, 62]


def test_a_boss_cut_off_at_its_left_stands_at_the_screens_edge() -> None:
    import soc_encounters as e

    (cut, x), *_ = e.AT_THE_EDGE.items()
    header = ["id", "battle_pattern5", "battle_pattern6", "not_escape"]
    header += ["battle_background_asset_id", "monster7", "monster7_x_position"]
    lays = {("fiend",): e.Layout([(7, "fiend")], dict.fromkeys(header, "45"))}
    b = e.Builder(header, lays, {cut: "fiend", 1: "fiend"}, {}, 500)
    for boss in (cut, 1):
        groups = [{"monster": boss, "min": 1, "max": 1}]
        b.party({"id": boss, "groups": groups, "can_run": False}, 9)
    assert [row[-1] for row in b.rows] == [x, "45"]


def test_every_table_is_built_at_every_tier_for_the_visits() -> None:
    import soc_encounters as e

    header = ["id", "battle_pattern5", "battle_pattern6", "not_escape"]
    header += ["battle_background_asset_id", "monster7"]
    lays = {("small",): e.Layout([(7, "small")], dict.fromkeys(header, "0"))}
    b = e.Builder(header, lays, {1: "small", 2: "small"}, {}, 500)
    formations = [
        {"id": 0, "groups": [{"monster": 1, "min": 1, "max": 1}], "can_run": True},
        {"id": 1, "groups": [{"monster": 2, "min": 1, "max": 1}], "can_run": True},
    ]
    enc = {"tables": {"t": [[0, 1], [1, 1]]}, "slot_odds": [3, 1]}
    sets = e.depth_sets(enc, formations, b, {("t", 9)})
    # tier 0, tier 1: the slot odds (no formation rolls a count)
    assert sets == {"t@9": [[[500, 3], [501, 1]], [[501, 4]]]}
    many = {
        "groups": [
            {"monster": 1, "min": 0, "max": 2},
            {"monster": 2, "min": 1, "max": 1},
        ]
    }
    assert e.combinations(many) == [[(2, 1)], [(1, 1), (2, 1)], [(1, 2), (2, 1)]]
    # count = min + (byte mod n): the lowest 256 mod n counts get one more of the 256 bytes
    assert e.roll_ways(3) == [86, 85, 85] and e.roll_ways(4) == [64] * 4
    assert [w for _, w in e.weighted_combinations(many)] == [86, 85, 85]
    # layout 1 rolls the low byte and each placed monster calls the random routine once more:
    # one starting byte fixes every group; A 1-2 then B 0-1 never gives B (parity flips
    # on every call: A's roll, its placements and B's roll make B's byte even)
    tied = {"layout": e.SPLIT_LAYOUT, "groups": [
        {"monster": 1, "min": 1, "max": 2}, {"monster": 2, "min": 0, "max": 1}]}  # fmt: skip
    assert sorted(e.weighted_combinations(tied, b.sizes)) == [
        ([(1, 1)], 128),
        ([(1, 2)], 128),
    ]
    assert e.roll_exponent(tied) == 1
    # layouts 0, 2 and 5 are tied the same way, on bits 16-23 and with all groups sharing the
    # slots; with the byte at bit 0 the case above comes out again, and 5 wanted where 4
    # fit call the routine 4 times
    assert e.shared_layout_ways(((1, 2), (0, 1)), 9, 0) == {(1, 0): 128, (2, 0): 128}
    assert e.shared_layout_ways(((4, 5), (0, 1)), 4, 0) == {(4, 1): 128, (5, 0): 128}
    shared = {**tied, "layout": "four_large"}
    one = {**many, "layout": "nine_small"}
    assert e.roll_exponent(shared) == 3 and e.roll_exponent(one) == 1
    assert [w for _, w in e.weighted_combinations(one)] == [86, 85, 85]
    # 331 (Black Goblin 1-5) in slot odds 12 beside a fixed formation in odds 4: x 256^(1 - 0)
    b.lays[("small",) * 5] = e.Layout([(7, "small")] * 5, dict.fromkeys(header, "0"))
    for k in range(2, 5):
        b.lays[("small",) * k] = e.Layout(
            [(7, "small")] * k, dict.fromkeys(header, "0")
        )
    goblins = {"id": 2, "groups": [{"monster": 1, "min": 1, "max": 5}], "can_run": True}
    got = e.tier_weights([12, 4], [goblins, formations[1]], b, 9)
    assert sorted(got.values()) == [12 * 51] * 4 + [12 * 52, 4 * 256]
    # four ranged groups overflow an int at 256^4: scaled to 256^3, rounded, total kept
    four = {
        "id": 3,
        "groups": [{"monster": 1, "min": 0, "max": 2}] * 3
        + [{"monster": 2, "min": 1, "max": 2}],
        "can_run": True,
    }
    b.lays[("small",) * 6] = e.Layout([(7, "small")] * 6, dict.fromkeys(header, "0"))
    for k in range(7, 9):
        b.lays[("small",) * k] = e.Layout(
            [(7, "small")] * k, dict.fromkeys(header, "0")
        )
    got = e.tier_weights([1], [four], b, 9)
    assert sum(got.values()) == 256**3
    assert e.depth_sets(enc, formations, b, set()) == {}  # a table no built map uses


def test_the_odds_check_rolls_and_cuts_counts_as_the_rom() -> None:
    from fractions import Fraction

    import soc_odds_cmp as c
    from legacy.common.binary import Rom
    from legacy.ff1.regions import USA

    data = bytearray(USA.at.formation_table + c.FORMATION_SIZE * 2)
    at = USA.at.formation_table
    # formation 0, layout 0 (nine): goblin 1-5, then wolf 5-5 past the cap of 9, then the end
    data[at + 4 : at + 16] = bytes([1, 1, 5, 0, 2, 5, 5, 0, 0xFF, 0, 0, 0])
    got, empty = c.combos(Rom(bytes(data)), 0, {})
    assert empty == 0 and got[((2, 1), (3, 5))] == Fraction(52, 256)
    assert got[((2, 5), (3, 4))] == Fraction(
        51, 256
    )  # 5 goblins leave room for 4 wolves
    # formation 1, layout 1: A 1-2 then B 0-1, both small. Each call of x * 0x6C078965 + 7 flips
    # the low byte's parity, and A's roll plus its 1 or 2 placements leave B's roll always even:
    # B never comes, where independent rolls would give it half the time
    at = USA.at.formation_table + c.FORMATION_SIZE
    data[at] = c.SPLIT_LAYOUT
    data[at + 4 : at + 12] = bytes([1, 1, 2, 0, 2, 0, 1, 0])
    data[at + 12] = 0xFF
    literal = USA.at.random_multiplier
    data[literal : literal + 4] = (0x6C078965).to_bytes(4, "little")
    got, empty = c.combos(Rom(bytes(data)), 1, {})
    assert empty == 0 and got == {((2, 1),): Fraction(1, 2), ((2, 2),): Fraction(1, 2)}
    # the other layouts' tied groups, here on the low byte: 1-2 of A never leave B a turn, and
    # where A fills the four slots B has no room
    odds = c.shared_odds(((1, 2), (0, 1)), 4, 0x65, 8)
    assert odds == {(1, 0): Fraction(1, 2), (2, 0): Fraction(1, 2)}
    assert c.shared_odds(((4, 5), (0, 1)), 4, 0x65, 8) == {(4, 0): Fraction(1)}


def test_the_odds_check_does_not_pass_a_build_without_encounters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import soc_odds_cmp as c

    (tmp_path / "visits.json").write_text('{"encounters": {}}', encoding="utf-8")
    monkeypatch.setattr(c, "open_rom", lambda _path: None)
    monkeypatch.setattr(c, "check", lambda *_: (0, 0, [], 0, 0))
    monkeypatch.setattr(c, "mod_files", lambda path: Path(path))
    assert c.main([str(tmp_path), "--rom", "x"]) == 1


def test_a_formation_takes_a_base_layout_lowering_counts_to_fit() -> None:
    import soc_encounters as e

    small, large = "small", "large"
    lays = {
        (small, small, small): e.Layout([(7, small), (8, small), (9, small)], {}),
        (large, small, small): e.Layout([(4, large), (5, small), (8, small)], {}),
    }
    sizes = {1: small, 2: large}
    assert e.counts({"groups": [{"monster": 1, "min": 2, "max": 4}]}) == [(1, 3)]
    have, lay = e.fit([(1, 3)], sizes, lays)
    assert (have, lay.slots[0]) == ([(1, 3)], (7, small))
    have, _ = e.fit(
        [(2, 1), (1, 4)], sizes, lays
    )  # 1 large + 4 small: no layout, lowered
    assert have == [(2, 1), (1, 2)]


def test_a_party_the_party_cannot_flee_has_no_surprise_attacks() -> None:
    import soc_encounters as e

    header = ["id", "battle_pattern1", "battle_pattern5", "battle_pattern6"]
    header += ["not_escape", "battle_background_asset_id", "monster7"]
    row = {"battle_pattern1": "1", "battle_pattern5": "1", "battle_pattern6": "1"}
    lays = {("small",): e.Layout([(7, "small")], row)}
    b = e.Builder(header, lays, {1: "small"}, {}, 500)
    group = [{"monster": 1, "min": 1, "max": 1}]
    b.party({"id": 1, "groups": group, "can_run": True}, 3)
    b.party({"id": 2, "groups": group, "can_run": False}, 3)
    runnable, unrunnable = (dict(zip(header, r, strict=True)) for r in b.rows)
    assert (runnable["battle_pattern5"], runnable["battle_pattern6"]) == ("1", "1")
    assert (unrunnable["battle_pattern5"], unrunnable["battle_pattern6"]) == ("0", "0")


def _monster_game() -> Any:
    import soc_monsters

    spells = [
        {
            "id": 0,
            "name": "Fire",
            "type": "damage",
            "target": ["one_enemy"],
            "element": ["fire"],
            "power": 10,
            "animation": {},
        },
        {
            "id": 1,
            "name": "Fira",
            "type": "damage",
            "target": ["all_enemies"],
            "element": ["fire"],
            "power": 30,
            "animation": {},
        },
        {
            "id": 2,
            "name": "Scorch",
            "type": "damage",
            "target": ["one_enemy"],
            "element": ["fire"],
            "power": 96,
            "animation": {"same_art_as": []},
            "added_by_extra_content": True,
        },
    ]
    return soc_monsters.Game([], [], {}, {"fire": "9", "fira": "40"}, [], {}, spells)


def test_a_gba_shop_becomes_one_product_group_its_npcs_open() -> None:
    import soc_content
    import soc_shops

    gba = {
        "shops": [
            {
                "graphic": 3,  # an item shop's sign, though it sells a weapon first
                "goods": [
                    {"type": "weapon", "id": 48, "name": "Duel Rapier"},
                    {"type": "item", "id": 99, "name": "Unknown"},
                ],
            },
            {"goods": [{"type": "spell", "id": 1, "name": "Cure"}]},
        ],
        "white_magic_shops": [1, 0],
        "black_magic_shops": [0, 0],
    }
    contents = soc_content.Contents({("2", "duel rapier"): 500})
    shops = soc_shops.Shops(
        gba, contents, {"cure": 213}, {"weapon": "W", "item": "I", "white": "M"}, 30, 200,
        spell_kind={"cure": "white"},
    )  # fmt: skip
    mage = [{"op": "unknown_90", "bytes": [16, 255]}]
    assert soc_shops.shop_of_event(mage, 16, gba) == 1  # level 1: NPC 16 minus 16
    assert (
        soc_shops.shop_of_event([{"op": "unknown_a9", "bytes": [0, 255]}], 3, gba) == 0
    )
    assert (
        soc_shops.record_shop(0xFFFF) == 40
    )  # 0x7C's unset record, as seen on the GBA
    assert shops.group(0) == 30 and shops.group(0) == 30  # made once
    assert shops.group_rows == [["30", "I"]]
    assert shops.product_rows == [["200", "500", "30", "0", "0"]]
    assert shops.missing == ["shop 0: Unknown not in the PR"]
    assert shops.group(1) == 31 and shops.group_rows[1] == ["31", "M"]


INN_KEYS = {626: "K_ASK", 261: "K_NIGHT", 259: "K_NO", 262: "K_POOR"}


def test_an_inns_and_the_chapels_words_are_their_events_own() -> None:
    import soc_inns

    said = [
        (265, "Raise %2?"),
        (260, "%1 gil for\n%2."),
        (263, "Whom?"),  # said by FF1 PR's command
        (260, "%1 gil for\n%2."),  # said again on the event's other way
        (257, "Arise!"),
        (262, "Too poor."),
        (264, "None fallen."),
    ]
    commands = [{"op": "load_text", "text": n, "string": s} for n, s in said]
    own = soc_inns.event_lines(0x138A, commands)
    assert own.text == {
        "MSG_SOC_EV_138A_0": "Raise (SITAI)?",
        "MSG_SOC_EV_138A_1": "(KINGAKU) gil for (SITAI).",
        "MSG_SOC_EV_138A_2": "Whom?",
        "MSG_SOC_EV_138A_4": "Arise!",
        "MSG_SOC_EV_138A_5": "Too poor.",
        "MSG_SOC_EV_138A_6": "None fallen.",
    }
    assert {*soc_inns.CHAPEL_LINES.values(), soc_inns.ASK_WHOM} == set(own.keys)


def test_the_chapels_command_carries_the_line_that_asks_whom(tmp_path: Path) -> None:
    import soc_events
    import soc_inns
    import soc_tilesets

    group, name, script = soc_inns.CHAPEL_TEMPLATE
    commands = [
        soc_events.mnemonic("Nop"),
        soc_events.mnemonic("SysCall", strings=("教会：人数確認",)),
        soc_events.mnemonic("SysCall", strings=(soc_inns.CHOOSE_FALLEN,)),
        soc_events.mnemonic("Msg", strings=("MSG_MAP0A01_05",)),
    ]
    commands[0]["operands"]["sValues"] = []
    path = soc_tilesets.res(tmp_path, group) / name / f"{script}.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(soc_events.script(commands)), encoding="utf-8")
    keys = {soc_inns.ASK_WHOM: "K_WHOM", soc_inns.ARISE: "K_ARISE"}
    made = soc_inns.chapel_script(tmp_path, keys)["Mnemonics"]
    said = [m["operands"]["sValues"][:2] for m in made]
    assert said == [
        [],
        ["教会：人数確認", ""],
        [soc_inns.CHOOSE_FALLEN, "K_WHOM"],
        ["K_ARISE", ""],
    ]


def test_an_inn_charges_its_price_rests_and_puts_the_party_outside() -> None:
    import soc_inns

    body = soc_inns.inn_script((955, 3), INN_KEYS)[0]["Mnemonics"]
    ops = [m["mnemonic"] for m in body]
    charge = [m for m in body if m["mnemonic"] in ("SetGilTag", "RemoveGil")]
    assert {m["operands"]["iValues"][0] for m in charge} == {soc_inns.INN_PRICE_GROUP}
    branches = [i for i, m in enumerate(body) if m["mnemonic"] == "Branch"]
    yes, paid = (body[i]["operands"]["iValues"][2] for i in branches)
    assert ops[yes] == "Nop" and ops[yes + 1] == "RemoveGil"
    # paid (MapLocalVariable 1, as the PR's own inn tests it): the rest; else the refusal (NO_GIL)
    assert body[branches[1]]["operands"]["iValues"][1] == 1
    # Dawn of Souls' Reject before the refusal, its Cashier before the good-night line
    refused, paying = body[branches[1] + 1], body[paid + 1]
    assert refused["operands"]["iValues"][0] == soc_inns.SE_REJECT
    assert body[branches[1] + 2]["operands"]["sValues"][0] == INN_KEYS[soc_inns.NO_GIL]
    assert (
        ops[paid] == "Nop" and paying["operands"]["iValues"][0] == soc_inns.SE_CASHIER
    )
    # the line comes 30 frames on: the wait for the Cashier does not hold
    assert ops[paid + 2] == "Wait"
    assert body[paid + 3]["operands"]["sValues"][0] == INN_KEYS[soc_inns.GOOD_NIGHT]
    rest = ops[paid:]
    assert rest.index("RecoveryHP") < rest.index("ChangeMap")
    assert "AddTelepoCache" not in ops  # Dawn of Souls sets no warp point
    change = next(m for m in body if m["mnemonic"] == "ChangeMap")
    assert change["operands"]["iValues"][:2] == [955, 3]
    # Dawn of Souls' walk to the bed: the player puppeted through its moves before the rest
    walk = soc_inns.bed_walk(
        [
            {"op": "move_party", "tiles": 1, "direction": "down"},
            {"op": "wait_for_party"},
            {"op": "move_party", "tiles": 4, "direction": "right"},
        ]
    )
    walked = soc_inns.inn_script((955, 3), INN_KEYS, walk)[0]["Mnemonics"]
    call = next(m for m in walked if m["mnemonic"] == "Call")["operands"]["iValues"][0]
    # the picture's puppet walks beside the leader's, so the beds are in the picture
    puppets = [walked[call + n]["operands"]["iValues"][1] for n in (1, 2)]
    assert puppets == [soc_inns.CAMERA_ENTITY, soc_inns.PLAYER_ENTITY]
    moves = [m["operands"]["iValues"] for m in walked if m["mnemonic"] == "Move"]
    assert moves[:2] == moves[2:]
    # the step back from the counter too, or all lie a cell above their beds
    assert [m[:2] for m in moves[:2]] == [[2, 1], [1, 4]]
    # then faces down and waits 38 frames before the rest, as 0x233C does
    names = [m["mnemonic"] for m in walked]
    look = next(m for m in walked if m["mnemonic"] == "LookAt")
    assert look["operands"]["iValues"][0] == 2
    pause = walked[names.index("FadeOut") - 1]
    assert pause["mnemonic"] == "Wait" and pause["operands"]["rValues"][0] == 0.63
    assert [r[2:4] for r in soc_inns.price_rows(300)] == [
        [str(soc_inns.INN_PRICE_GROUP), "1000"],
        [str(soc_inns.CHAPEL_PRICE_GROUP), "1000"],
    ]


def test_an_inns_rest_scene_is_played_by_the_party_puppets_with_the_shifts_cued() -> (
    None
):
    import soc_flags
    import soc_inns

    def c(at: int, op: str, **kw: object) -> dict[str, object]:
        return {"at": at, "op": op, **kw}

    move = {"speed": 2, "tiles": 2, "direction": "up"}
    event = {
        "commands": [
            c(0, "call", to=100),
            c(4, "move_npc", npc=32, tiles=1, speed=2, direction="right"),
            c(8, "load_map", map=175, x=27, y=8),
            c(12, "end"),
            c(100, "load_pc_sprite", member=0, position_mode=1),
            c(104, "load_pc_sprite", member=1, position_mode=1),
            c(108, "show_leader", visible=False),
            c(112, "move_npc", npc=32, **move),
            c(116, "move_npc", npc=33, **move),
            c(120, "set_repeat", count=2),
            c(124, "delay", frames=8),
            c(128, "shift_npc", npc=32, axis="x", pixels=-1),
            c(132, "shift_npc", npc=33, axis="x", pixels=1),
            c(136, "repeat", counter=1, to=124),
            c(140, "unknown_04", bytes=[255, 255]),
            c(144, "unknown_21", bytes=[32, 0]),
            c(148, "party_status", action=2, value=0),
            c(152, "set_npc_frame", npc=33, frame=26),
            c(156, "unknown_08", bytes=[33, 252, 4, 0, 255, 255]),
            c(160, "unknown_20", bytes=[33, 255]),
            c(164, "remove_npc", npc=1, mode=1),
            c(168, "end"),
        ]
    }
    script, cues = soc_inns.inn_script((955, 3), INN_KEYS, None, event)
    body = script["Mnemonics"]
    ops = [m["mnemonic"] for m in body]
    iv = [m["operands"].get("iValues", []) for m in body]
    sv = [m["operands"].get("sValues", []) for m in body]
    # the music plays on through the walk (the scene fades it at bedtime)
    assert "StopBGM" not in ops
    # member 1 put on the leader and shown; the leader is stand-in 32 itself
    puppets = [v[1] for o, v in zip(ops, iv) if o == "SetPuppet"]
    assert puppets[0] == -1002 and -1001 in puppets
    # on the leader's cell, on their own layer: 3 would draw them over the blankets
    assert [0, 0, 0, 1, -1001] in [v[:5] for o, v in zip(ops, iv) if o == "SetPos"]
    # the shifts: the cue flag set before the walk's Call, then a bounded wait on it
    cue = soc_flags.DRIFT_CUE_FLAG
    at = ops.index("SetFlag")
    assert iv[at][0] == cue and ops[at + 1] == "Call"
    waits = [
        k for k, (o, v) in enumerate(zip(ops, iv)) if o == "Branch" and v[0] == cue
    ]
    assert len(waits) > 1 and ops[iv[waits[0]][2]] == "Nop"
    assert cues == [
        {"-1001": [[8, -1, 0], [16, -2, 0]], "-1002": [[8, 1, 0], [16, 2, 0]]}
    ]
    # the hop: FF1 PR's own, up a cell and down, arms kept up
    hops = [
        k
        for k, (o, v) in enumerate(zip(ops, sv))
        if o == "Move" and v[0] == "right_hand_up"
    ]
    assert [iv[k][:2] for k in hops] == [[0, 1], [2, 1]]
    assert ops[hops[1] + 1] == "PlayAnim" and sv[hops[1] + 1][0] == "right_hand_up"
    # healed in the dark, member 1 hidden, the leader walks right, then outside
    assert ops.index("RecoveryHP") < ops.index("ChangeMap")
    hides = [k for k, o in enumerate(ops) if o == "Hide"]
    assert hides and puppets.count(-1002) >= 3
    change = ops.index("ChangeMap")
    assert iv[change][:2] == [955, 3] and ops[change + 1] == "Exit"
    walks = [v[:2] for o, v, t in zip(ops, iv, sv) if o == "Move" and not t[0]]
    assert walks[-1] == [1, 1]  # the leader's step right (0x233C after the scene)


def test_a_new_monster_is_listed_with_its_dungeons_doors_as_habitat() -> None:
    import soc_bestiary as b

    # the Earth Cave's door at cell (58, 179): its base habitat point is (936, 2876)
    assert b.point(7, 58, 179) == (7, 936, 2876)
    entries = [
        b.Entry(300, 17, ((900, 127, 134), (903, 10, 20))),
        b.Entry(301, 19, ()),
    ]
    first = dict.fromkeys(b.rows([], {t: 0 for t in (
        "picture_book", "picture_book_group", "habitat_point_group", "habitat_point", b.LISTED)}), 1)  # fmt: skip
    first |= {"picture_book": 130, "picture_book_group": 20128, b.LISTED: 129}
    out = b.rows(entries, first)
    book = out["picture_book"]
    assert [(r["id"], r["monster_id"], r["battle_backgroud_id"]) for r in book] == [
        ("130", "300", "17"),
        ("131", "301", "19"),
    ]
    group = out["habitat_point_group"][0]
    points = out["habitat_point"]
    assert (group["point_max"], group["base_id"]) == ("2", points[0]["id"])
    assert [p["area_id"] for p in points] == ["900", "903"]
    assert out["habitat_point_group"][1]["point_max"] == "0"
    # the row's id is the mod's own; the number it is listed under counts on from the game's
    listed = [(r["id"], r["group"]) for r in out["picture_book_group"]]
    assert listed == [("20128", "129"), ("20129", "130")]


def _bestiary_tables(export: Path, **more: list[dict[str, str]]) -> None:
    """Two of the game's monsters, 5 and 6, whose entries share the place group 4 (points 8 and 9)."""
    import soc_bestiary

    points = [
        {"id": str(n), "area_id": str(n), "group_id": "4", "pos_x": "1", "pos_y": "2"}
        for n in (8, 9)
    ]
    names = (
        "picture_book",
        "picture_book_group",
        "habitat_point_group",
        "habitat_point",
    )
    entry = soc_bestiary.Entry(1, 1, ())
    new = soc_bestiary.rows([entry], dict.fromkeys((*names, soc_bestiary.LISTED), 1))
    group = new["habitat_point_group"][0]
    group |= {"id": "4", "group_id": "4", "point_max": "2", "base_id": "8"}
    book = [
        {**new["picture_book"][0], "id": f"{m}0", "monster_id": m}
        | {"habitat_point_group_id": "4", "scenario_number": m}
        for m in ("5", "6")
    ]
    tables = {
        "habitat_point": points,
        "habitat_point_group": [group],
        "picture_book": book,
        "picture_book_group": new["picture_book_group"],
        **more,
    }
    folder = export / soc_build.MASTER_DIR
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        with (folder / f"{name}.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def test_a_base_monsters_entry_gets_the_dungeons_it_is_met_in(tmp_path: Path) -> None:
    import soc_bestiary as b
    import soc_habitat_cmp as cmp

    export, built = tmp_path / "export", tmp_path / "built"
    _bestiary_tables(export)
    names = ("picture_book", "habitat_point_group", "habitat_point")
    game = {n: list(cmp.table(n, export).values()) for n in names}
    mod = soc_build.ModWriter(built)
    new = b.Entry(300, 17, ((901, 1, 1),))
    b.add_all(export, mod, [new], {5: ((900, 58, 179),)})
    mod.finish()
    # its own places first, then the dungeon's; the entry it shared them with is as it was
    assert cmp.listed(built, export) == {5: {8, 9, 900}, 6: {8, 9}, 300: {901}}
    entry = cmp.table("picture_book", built)["50"]
    assert (entry["habitat_point_group_id"], entry["scenario_number"]) == ("20000", "5")
    with pytest.raises(ValueError, match="one bestiary entry"):
        b.with_dungeons(game, {7: ((900, 58, 179),)}, 20, 30)


def test_the_bestiarys_places_are_held_against_the_built_battles(
    tmp_path: Path,
) -> None:
    import soc_habitat_cmp as cmp

    slots = [f"monster{n}" for n in cmp.SLOTS]
    sets = [f"monster_set{n}" for n in cmp.SETS]
    export, built = tmp_path / "export", tmp_path / "built"
    _bestiary_tables(
        export,
        monster_party=[
            {"id": party, **dict.fromkeys(slots, "0"), "monster2": monster}
            for party, monster in (
                ("1", "5"),
                ("2", "6"),
                ("3", "77"),
                ("4", "8"),
                ("5", "10"),
                ("6", "11"),
                ("7", "12"),
                ("8", "13"),
            )
        ],
        monster_set=[{"id": "2", **dict.fromkeys(sets, "0"), "monster_set3": "1"}],
        map=[
            {"id": "50", "area_id": "900", "monster_set_id": "0"},
            {"id": "51", "area_id": "900", "monster_set_id": "2"},
        ],
    )
    built.mkdir()
    (export / soc_build.MASTER_DIR / "map.csv").rename(tmp_path / "map.csv")
    (built / soc_build.MASTER_DIR).mkdir(parents=True)
    (tmp_path / "map.csv").rename(built / soc_build.MASTER_DIR / "map.csv")
    script = built / "map_x" / "Map_x_1" / "sc_e.json"
    script.parent.mkdir(parents=True)
    fight = {"mnemonic": "Encount", "operands": {"iValues": [3], "sValues": ["", "d"]}}
    script.write_text(json.dumps({"Mnemonics": [fight]}), encoding="utf-8")
    visits = {
        "floors_per_tier": 5,
        "encounters": {
            "deep": [[[2, 1]], [[4, 1]]],  # the second from floor 5 on
            "sea": [[[5, 1]]],
            "other": [[[6, 1]]],
            "quiet": [[[8, 1]]],
        },
        "step_rates": {"51": [1, 2], "52": [1, 2], "54": [0, 0]},
        "cells": {
            "51": {"cells": ".a", "kinds": [{"table": "sea"}]},
            "52": {"cells": "a.", "kinds": [{"table": None}]},
            "54": {"cells": "aa", "kinds": [{"table": None}]},
            "55": {"cells": "aa", "kinds": [{"table": None}]},
        },
        "draws": {"d": [[3, 1], [7, 1]]},
        "dungeons": [
            {
                "entrance": 50,
                "floors": 5,
                "boss_floors": {"5": 0},
                # 54 and 55 name a table, but no step on them starts a battle: 13 is met nowhere
                "pool": [
                    {"map": 51, "table": "deep"},
                    {"map": 54, "table": "quiet"},
                    {"map": 55, "table": "quiet"},
                ],
                "alternate_entries": [{"map": 52, "table": "other"}],
                "maps": {"a": {"map": 51, "asset": "Map_x_1"}},
            }
        ],
    }
    (built / cmp.VISITS_FILE).write_text(json.dumps(visits), encoding="utf-8")
    copies = {"copies": {"77": 9}}  # 77 is a copy of the game's 9
    (built / cmp.COPIES_FILE).write_text(json.dumps(copies), encoding="utf-8")
    # the map's own set, by depth (floor 5 is the boss's: 8 is never drawn), a script's battle, a
    # cell's own table, the other way in, a script's draw
    fought = cmp.met(built, export)
    assert fought == {m: {900} for m in (5, 6, 9, 10, 11, 12)}
    fought = {m: fought[m] for m in (5, 6, 9)}
    # a place too few, one too many, no entry; the game's own area 1 is not the mod's to judge
    shown = {5: {1}, 6: {1, 900, 901}}
    assert len(cmp.compare(fought, shown, {900, 901})) == 3
    assert cmp.compare(fought, {5: {1, 900}, 6: {900}, 9: {900}}, {900, 901}) == []


def test_a_quiet_floor_with_a_monster_set_is_a_difference(tmp_path: Path) -> None:
    import soc_habitat_cmp as cmp

    # 50 rolls; 51 has no rate, 52 no cell that rolls, 53 is in neither table; 54 is quiet in both files
    sets = {50: "2", 51: "3", 52: "4", 53: "5", 54: "0"}
    rolling, still = {"cells": ".a", "kinds": []}, {"cells": "..", "kinds": []}
    visits = {
        "step_rates": {"50": [1, 2], "51": [0, 0], "52": [1, 2]},
        "cells": {"50": rolling, "51": rolling, "52": still},
        "dungeons": [{"maps": {str(m): {"map": m} for m in sets}}],
    }
    (tmp_path / cmp.VISITS_FILE).write_text(json.dumps(visits), encoding="utf-8")
    folder = tmp_path / soc_build.MASTER_DIR
    folder.mkdir(parents=True)
    rows = "".join(f"{m},{s}\n" for m, s in sets.items())
    (folder / "map.csv").write_text(f"id,monster_set_id\n{rows}", encoding="utf-8")
    found = cmp.quiet_with_set(tmp_path)
    assert [f.partition(":")[0] for f in found] == ["map 51", "map 52", "map 53"]


def test_a_dungeon_is_a_place_see_map_can_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import soc_flags
    import soc_places

    folder = tmp_path / soc_build.MASTER_DIR
    folder.mkdir(parents=True)
    columns = "id,area_id,parent_area_id,pos_x,pos_y,icon_type,map_flag,display_flag"
    (folder / "gps_point.csv").write_text(f"{columns}\n33,7,0,1,1,1,927,1\n", "utf-8")
    mod = soc_build.ModWriter(tmp_path / "out")
    places = [(1, 901, (0, 255))]
    told = soc_places.add_all(tmp_path, mod, places)
    # its door cell's middle on the picture 800 wide; the last column: none of the menu's places, or
    # the achievement for having been everywhere would need it
    flag = str(soc_flags.VISITED_FLAGS[1])
    row = ["20000", "901", "0", "2", "798", "1", flag, "0"]
    assert mod.tables["gps_point"][1] == [row]
    # nothing the achievements for places and chests, or the play data, count
    assert set(mod.tables) == {"gps_point"}
    # the plugin lists it on the map on the field; switched off, it is not told and the row is the same
    assert told == {"map_places": {"1": 20000}}
    monkeypatch.setattr(soc_places, "LISTED_ON_THE_MAP", False)
    off = soc_build.ModWriter(tmp_path / "off")
    assert soc_places.add_all(tmp_path, off, places) == {}
    assert off.tables["gps_point"][1] == [row]


def test_an_ability_the_pr_lacks_becomes_a_row_with_the_gbas_power_and_art() -> None:
    import soc_abilities
    import soc_hits

    game = _monster_game()
    scorch = game.spells[2]  # damage 96, fire, one enemy, drawn like spell 1
    like = soc_abilities.model(game, scorch)
    assert like["name"] == "Fire"  # same kind, targets and element
    rows = {"9": {"id": "9", "sort_id": "9", "standard_value": "10", "battle_effect_asset_id": "30"},
            "40": {"id": "40", "sort_id": "40", "standard_value": "30", "battle_effect_asset_id": "81"}}  # fmt: skip
    scorch["animation"]["same_art_as"] = [1]
    scorch["accuracy"] = 32
    art = soc_abilities.art(game, scorch, rows, {})
    row = soc_abilities.ability_row(rows["9"], scorch, 500, art, "1")
    assert (row["id"], row["standard_value"], row["battle_effect_asset_id"]) == (
        "500",
        "96",
        "81",
    )
    assert (row["adding_hit_rate"], row["attribute_id"]) == ("32", "1")  # GBA's, fire
    # one that was seen to be drawn as another effect has that, whatever sheet it shares
    wind = scorch | {"id": 95}
    effects = {"ef_ff1_hitwindslash": "137"}
    assert soc_abilities.art(game, wind, rows, effects) == "137"
    # one that no effect of FF1 PR's draws has the mod's own changed one
    rain = scorch | {"id": 101}
    assert soc_abilities.art(game, rain, rows, {}) == soc_hits.ACID_RAIN


def test_an_ability_the_pr_lacks_gets_the_closest_stand_in() -> None:
    import soc_monsters

    game = _monster_game()
    assert (
        soc_monsters.ability_for(game, 2, "Rubicante") == "9"
    )  # Scorch -> Fire (one foe)
    assert game.stand_ins == {"Scorch": "Fire"}
    assert soc_monsters.ability_for(game, 1, "x") == "40"  # Fira is the PR's own


def test_each_soul_of_chaos_boss_plays_its_dawn_of_souls_track() -> None:
    import soc_bosses as b

    assert [b.boss_bgm(f) for f in (0x100, 0x104, 0x109, 0x110)] == [82, 16, 82, 16]
    assert b.boss_bgm(0x50) is None  # a random battle keeps its layout's music


def test_a_monster_skill_is_its_pr_ability_by_id_not_by_name() -> None:
    import soc_monsters

    game = _monster_game()
    gaze = {"id": 67, "name": "Gaze", "type": "status", "target": [], "element": []}
    game.abilities["gaze"] = "92"  # the name finds some Gaze row: the wrong one
    assert soc_monsters.pr_ability(game, gaze) == "71"
    assert (
        soc_monsters.pr_ability(game, {"id": 0, "name": "Fire"}) == "9"
    )  # spells: name


def test_a_monster_attacks_enters_and_dies_as_base_monsters_like_it() -> None:
    import soc_monsters

    def r(art: str, style: tuple[str, str, str]) -> dict[str, str]:
        cols = ("in_type_id", "disappear_type_id", "luck")
        return {"battle_effect_asset_id": art, **dict(zip(cols, style, strict=True))}

    base = [
        ({"attack_animation": 3, "size": "large"}, r("140", ("2", "1", "2"))),
        (
            {"attack_animation": 3, "size": "large"},
            r("140", ("6", "2", "22")),
        ),  # Garland
        ({"attack_animation": 3, "size": "large"}, r("139", ("2", "1", "2"))),
        ({"attack_animation": 1, "size": "fiend"}, r("138", ("6", "5", "22"))),
    ]
    tiger = soc_monsters.look(base, {"attack_animation": 3, "size": "large"})
    assert tiger == r("140", ("2", "1", "2"))  # not Garland's boss entry
    boss = soc_monsters.look(base, {"attack_animation": 1, "size": "guest_boss"})
    assert boss == r("138", ("6", "5", "22"))  # a guest boss as the fiends


def test_only_the_regenerating_family_starts_with_regen() -> None:
    import soc_monsters

    base = [
        ({"family": ["aquatic"]}, {"initial_condition": "29"}),  # a model with Regen
        ({"family": ["regenerating"]}, {"initial_condition": "29"}),
    ]
    assert soc_monsters.initial_condition(base, {"family": ["aquatic"]}) == "0"
    assert soc_monsters.initial_condition(base, {"family": ["regenerating"]}) == "29"


def test_gba_ai_odds_become_an_act_table() -> None:
    import soc_monsters

    game = _monster_game()
    game.ai[200] = {
        "operations": [
            {
                "op": "cast_next_spell",
                "chance": 50,
                "out_of": 200,
                "queue": [0, 1],
                "queue_names": ["Fire", "Fira"],
            },
            {
                "op": "use_next_ability",
                "chance": 64,
                "out_of": 128,
                "queue": [2],
                "queue_names": ["Scorch"],
            },
            {"op": "attack"},
        ]
    }
    acts, rates = soc_monsters.act_table(game, {"id": 200, "name": "x"})
    # a spell 25% (Fire, Fira 12.5% each), else a skill half the time (37.5%, Scorch -> Fire)
    assert acts == [soc_monsters.ATTACK_ABILITY, 9, 40]
    assert rates == [37.5, 50.0, 12.5]
    # odds over 1 (Scarmiglione: 133/128) mean every turn, never a negative attack share
    game.ai[200]["operations"][0]["chance"] = 266
    _, rates = soc_monsters.act_table(game, {"id": 200, "name": "x"})
    assert rates == [0.0, 50.0, 50.0]


def test_a_boss_event_gives_its_lines_battles_flag_and_seal(tmp_path: Path) -> None:
    import soc_bosses
    import soc_events
    import soc_npcs

    (tmp_path / "events").mkdir()
    commands = [
        {"op": "load_text", "string": "????: Not one more step!"},
        {"op": "show_dialog"},
        {"op": "battle", "battle": 13},
        # between the battles, as 0x2330
        {"op": "npc_update", "action": 2, "npc": 1},
        {"op": "npc_update", "action": 4, "npc": 1},
        {"op": "fade", "mode": 3, "timer": 3, "what": 65535, "amount": 32},
        {"op": "load_text", "string": "Nicely fought!"},
        {"op": "show_dialog"},
        {"op": "close_dialog", "wait_for_button": True},
        {"op": "battle", "battle": 14},
        # after the last battle, in Dawn of Souls' order (0x233A's, with a seal as 0x232C's)
        {"op": "npc_update", "action": 2, "npc": 1},
        {"op": "npc_update", "action": 4, "npc": 1},
        {"op": "set_flag", "flag": 0, "bank": "soul_of_chaos"},
        {"op": "unknown_2f", "bytes": [203, 35, 255, 14, 16, 2]},
        {"op": "unknown_77", "bytes": [37, 56, 3, 0, 2, 0]},
        {"op": "fade", "mode": 3, "timer": 3, "what": 65535, "amount": 32},
        {"op": "load_text", "string": "A smell of fresh paint..."},
        {"op": "show_dialog"},
        {"op": "close_dialog", "wait_for_button": True},
        {"op": "end"},
    ]
    (tmp_path / "events" / "2330.json").write_text(json.dumps({"commands": commands}))
    npc = {"x": 14, "y": 10, "event": 0x2330, "in_room": True}
    with pytest.raises(ValueError, match="not its own"):  # never another NPC's hide
        soc_bosses.read_boss(tmp_path, 3, 0x8C, npc, {13: 260, 14: 261}, own_npc=0)
    b = soc_bosses.read_boss(tmp_path, 3, 0x8C, npc, {13: 260, 14: 261}, own_npc=1)
    assert b is not None
    assert (b.lines, b.formations, b.seal) == (
        ("????: Not one more step!",),
        (260, 261),
        (14, 16),
    )
    assert (b.flag, b.stand) == (soc_bosses.BOSS_FLAG_BASE + 3, (14, 11))
    touch = soc_bosses.touch_script(b, [700, 701], ["a1", "a2"])["Mnemonics"]
    assert touch[1]["operands"]["iValues"][:3] == [b.flag, 1, 5]  # beaten: nothing
    assert [x["mnemonic"] for x in touch[2:5]] == ["Msg", "Encount", "Exit"]
    first = soc_bosses.after_script(b, 0, [700, 701], ["a1", "a2"], "seal")["Mnemonics"]
    # the first form hidden and the field back from white before his line, then the
    # second form; no flag until that one is won
    assert [x["mnemonic"] for x in first[1:7]] == [
        "Call",
        "Nop",
        "FadeIn",
        "Msg",
        "Encount",
        "Exit",
    ]
    assert first[3]["operands"]["iValues"][:4] == [255, 255, 255, 255]
    assert first[4]["operands"]["sValues"][0] == b.between_key(0, 0)
    assert first[5]["operands"]["iValues"][0] == 701
    assert first[5]["operands"]["sValues"][0] == "a2"
    assert first[first[1]["operands"]["iValues"][0] + 5]["mnemonic"] == "Hide"
    script = soc_bosses.after_script(b, 1, [700, 701], ["a1", "a2"], "seal")
    last = script["Mnemonics"]
    assert (b.won_flags, b.after) == ((0,), ("A smell of fresh paint...",))
    # in place and in the event's order, the party never moved: the orb hidden, the boss's
    # flag with the event's own, the seal, the field back from white over 24 frames, the line
    assert [x["mnemonic"] for x in last[1:10]] == [
        "Call",
        "SetFlag",
        "SetFlag",
        "SetEntities",
        "Nop",
        "FadeIn",
        "Msg",
        "Exit",
        "Nop",
    ]
    assert "ChangeMap" not in {x["mnemonic"] for x in last}
    assert [x["operands"]["iValues"][0] for x in last[2:4]] == [
        b.flag,
        soc_npcs.SOC_FLAG_BASE,
    ]
    assert last[4]["operands"]["sValues"][0] == "seal"
    assert last[6]["operands"]["iValues"][:4] == [255, 255, 255, 255]
    assert last[6]["operands"]["rValues"][0] == 0.4
    assert last[7]["operands"]["sValues"][0] == b.after_key(0)
    # the Call runs a puppet block that hides the orb (its entity filled in with the map)
    block = last[last[1]["operands"]["iValues"][0] :]
    assert [x["mnemonic"] for x in block] == [
        "Nop",
        "SetPuppet",
        "ExecPuppet",
        "Return",
        "Nop",
        "Hide",
        "Exit",
    ]
    assert block[1]["operands"]["iValues"][1] == soc_bosses.orb_ref(3)
    assert block[1]["operands"]["iValues"][2] == last[1]["operands"]["iValues"][0] + 4
    assert [s["Label"] for s in script["Segments"]] == ["Main", soc_bosses.BEATEN_LABEL]
    # a script running puppets declares a local, or it stalls
    assert script["ScriptLocal"] == list(soc_events.PUPPET_LOCAL)
    # a boss hidden after an earlier battle and not again by the event (0x2330) is hidden when
    # the last one ends too
    early = dataclasses.replace(b, parts=(((soc_bosses.HIDE, None),), ()))
    carried = soc_bosses.after_script(early, 1, [700, 701], ["a1", "a2"])["Mnemonics"]
    assert carried[1]["mnemonic"] == "Call"


def test_an_event_that_runs_its_cells_exit_changes_map_there() -> None:
    import soc_npcs

    commands = [
        {"at": 0, "op": "yes_no", "mode": 0x80, "to_if_no": 12},
        {"at": 8, "op": "unknown_4c", "bytes": [255, 255]},
        {"at": 12, "op": "end"},
    ]
    tr = soc_npcs.translate(0x13CC, commands, "sc_x", next_trigger=(1, 900))
    body = tr.scripts["sc_x"]["Mnemonics"]
    select = next(m for m in body if m["mnemonic"] == "Select")
    # the cursor starts on No, as on the GBA
    assert select["operands"]["iValues"][2] == 1
    change = [m for m in body if m["mnemonic"] == "ChangeMap"]
    assert [m["operands"]["iValues"][:2] for m in change] == [[1, 900]]
    # No: the branch after Select lands past the ChangeMap, on a Nop, and the event ends
    on_no = body[body.index(select) + 1]["operands"]["iValues"][2]
    assert on_no > body.index(change[0])
    rest = [m["mnemonic"] for m in body[on_no:]]
    assert set(rest[: rest.index("Exit")]) == {"Nop"}
    assert tr.skipped == []
    # without a way out on its cell, 0x4C is left out
    assert "unknown_4c" in soc_npcs.translate(0x13CC, commands, "sc_y").skipped


def test_an_npc_says_its_own_line_from_a_msgset_table() -> None:
    import soc_npcs

    commands = [
        {"at": 0, "op": "load_text", "string": "The kettle has been on for an hour..."},
        {"at": 8, "op": "unknown_97", "bytes": [255, 255]},
        {"at": 12, "op": "end"},
    ]
    msgsets = {"unknown_97": ["Soul 0.", "Soul 1."], "unknown_92": ["Mage 16."]}
    tr = soc_npcs.translate(0x233E, commands, "sc_s", npc=1, msgsets=msgsets)
    key = tr.scripts["sc_s"]["Mnemonics"][1]["operands"]["sValues"][0]
    assert tr.text[key] == "Soul 1."
    mage = {"at": 8, "op": "unknown_92", "bytes": [16, 255]}  # numbers from 16
    assert soc_npcs.msgset_line(mage, 16, msgsets) == "Mage 16."
    beaver_task = {
        "op": "unknown_85",
        "bytes": [0, 255],
    }  # the sage's text: not a table
    assert soc_npcs.msgset_line(beaver_task, 0, {"unknown_85": ["Chirp."]}) is None


def test_a_gba_event_becomes_a_pr_script() -> None:
    import soc_npcs

    commands = [
        {
            "at": 0,
            "op": "check_flag",
            "flag": 17,
            "bank": "main",
            "condition": "jump_if_set",
            "to": 40,
        },
        {"at": 8, "op": "load_text", "string": "Shut."},
        {"at": 16, "op": "show_dialog"},
        {"at": 20, "op": "move_npc"},  # animation: left out quietly
        {"at": 24, "op": "end"},
        {"at": 40, "op": "load_text", "string": "Open now."},
        {"at": 48, "op": "battle", "battle": 9},
        {"at": 52, "op": "set_flag", "flag": 1, "bank": "soul_of_chaos", "mode": 0},
        {"at": 56, "op": "yes_no", "to_if_no": 0},
        {"at": 60, "op": "end"},
    ]
    tr = soc_npcs.translate(0x2328, commands, "sc_x", battle_formations={9: 256})
    first = tr.scripts["sc_x"]["Mnemonics"]
    ops = [m["mnemonic"] for m in first]
    # a jump lands on a Nop (the PR does not run what it lands on), then the command
    assert ops == [
        "Nop", "Nop", "Branch", "Msg", "Exit", "Nop", "Msg", "Encount", "Exit", "Nop", "Exit"
    ]  # fmt: skip
    # flag 17 (the lit Earth crystal) is the PR's ScenarioFlag1 21; set: go to the second text
    assert first[2]["operands"]["iValues"][:3] == [21, 1, 5]
    assert first[6]["operands"]["sValues"][0] == "MSG_SOC_EV_2328_1"
    assert tr.text == {"MSG_SOC_EV_2328_0": "Shut.", "MSG_SOC_EV_2328_1": "Open now."}
    after = [m["mnemonic"] for m in tr.scripts["sc_x_1"]["Mnemonics"]]
    # an after-battle script fades the field back in first (FF1 PR's own do)
    assert after == [
        "Nop",
        "FadeIn",
        "SetFlag",
        "Select",
        "Branch",
        "Exit",
        "Nop",
        "Exit",
    ]
    # "no" jumped back before the battle: here it ends the event instead of fighting again
    assert tr.scripts["sc_x_1"]["Mnemonics"][4]["operands"]["iValues"][2] == 6
    assert (
        tr.scripts["sc_x_1"]["Mnemonics"][2]["operands"]["iValues"][0]
        == soc_npcs.SOC_FLAG_BASE + 1
    )
    # "no" goes to offset 0, which is in the first script: past the battle, so it ends there
    assert tr.skipped == ["jump across a battle"] and tr.battles == [(256, "sc_x")]
    assert soc_npcs.set_parties(tr, {256: 900}) == []
    assert first[7]["operands"]["iValues"][0] == 900


def test_a_status_attack_is_its_ailment_and_element() -> None:
    import soc_monsters as m

    poison = {
        "status_attack_ailment": ["poison"],
        "status_attack_element": ["stone", "poison"],
    }
    stun = {
        "status_attack_ailment": ["stun"],
        "status_attack_element": ["paralysis", "sleep"],
    }
    assert m.status_attack(poison) == ("9", m.STONE_ELEMENT_GROUP)
    assert m.status_attack(stun) == ("7", m.STATUS_ELEMENT_GROUP)
    death = {"status_attack_ailment": ["death"], "status_attack_element": ["death"]}
    assert m.status_attack(death) == (
        "4",
        m.DEATH_ELEMENT_GROUP,
    )  # as FF1 PR's own death touch
    assert m.status_attack({}) == ("0", "0")


def test_a_door_on_a_one_layer_map_only_opens() -> None:
    tpl = _with_room_door(_template_entities())
    town = {"layers": [{"name": "GroundObject", "objects": []}]}
    out = soc_floor.add_room_doors(town, [(5, 5)], tpl)
    kinds = sorted(
        {p["name"]: p["value"] for p in o["properties"]}["object_type"]
        for o in out["layers"][0]["objects"]
    )
    assert kinds == [
        soc_floor.OBJ_TILE_ANIM,
        soc_floor.OBJ_OPEN_TRIGGER,
    ]  # no layer switch


def test_an_event_that_starts_part_way_in_jumps_to_its_entry() -> None:
    import soc_npcs

    commands = [
        {"at": 0, "op": "load_text", "string": "Reached by a jump only."},
        {"at": 8, "op": "end"},
        {"at": 12, "op": "load_text", "string": "Start here."},
        {"at": 20, "op": "end"},
    ]
    tr = soc_npcs.translate(0x13CC, commands, "sc_y", entry=12)
    m = tr.scripts["sc_y"]["Mnemonics"]
    assert m[1]["mnemonic"] == "Jump"
    to = m[1]["operands"]["iValues"][0]
    assert m[to]["mnemonic"] == "Nop"
    assert m[to + 1]["operands"]["sValues"][0] == "MSG_SOC_EV_13CC_1"


def test_a_wipe_out_leads_to_the_dungeons_entrance(tmp_path: Path) -> None:
    import soc_dungeon

    plan = soc_dungeon.plan(_gba_dungeon_dir(tmp_path), (soc_dungeon.DUNGEONS[0],))
    for p in plan.maps.values():
        p.spec = soc_build.NewMap("g", "b", "n", soc_dungeon.pr_map_id(p.gba_id), 0)
    table = soc_dungeon.wipeout_table(plan)
    assert table["916"] == [900, 1] and table["904"] == [900, 1]  # a floor, a side map
    assert "900" not in table  # the entrance itself: a game over, as on the GBA


@pytest.mark.parametrize("stage_set", ["unknown_84", "unknown_8e"])
def test_a_floors_task_stage_picks_where_an_event_goes(stage_set: str) -> None:
    import soc_npcs

    commands = [
        {"at": 0, "op": "unknown_8b", "bytes": [255, 255], "targets": [16, 24, 32]},
        {"at": 16, "op": "load_text", "string": "Stage 0."},
        {"at": 20, "op": stage_set, "bytes": [1, 255]},
        {"at": 24, "op": "load_text", "string": "Stage 1."},
        {"at": 28, "op": "end"},
        {"at": 32, "op": "load_text", "string": "Stage 2."},
        {"at": 36, "op": "end"},
    ]
    tr = soc_npcs.translate(0x234B, commands, "sc_z")
    m = tr.scripts["sc_z"]["Mnemonics"]
    assert [x["mnemonic"] for x in m[1:4]] == ["Branch", "Branch", "Jump"]
    assert m[1]["operands"]["iValues"][:2] == [soc_npcs.STAGE_2_FLAG, 1]
    targets = [
        m[1]["operands"]["iValues"][2],
        m[2]["operands"]["iValues"][2],
        m[3]["operands"]["iValues"][0],
    ]
    assert all(m[t]["mnemonic"] == "Nop" for t in targets)
    assert [m[t + 1]["operands"]["sValues"][0][-1] for t in targets] == [
        "2",
        "1",
        "0",
    ]  # text keys _2, _1, _0
    sets = [x for x in m if x["mnemonic"] == "SetFlag"]
    assert [x["operands"]["iValues"][0] for x in sets] == [soc_npcs.STAGE_1_FLAG]
    sets = [x["operands"]["iValues"][0] for x in m if x["mnemonic"] == "SetFlag"]
    assert sets == [soc_npcs.STAGE_1_FLAG]
    assert tr.skipped == []


def test_tile_zero_reached_from_a_start_point_is_floor() -> None:
    import soc_floor

    # a 4x1 strip: start at 0, tile 0 at 1 (floor), wall at 2, tile 0 at 3 (outside, cut off)
    gba = {
        "width": 4,
        "height": 1,
        "tiles": [5, 0, 7, 0],
        "collision": [0, 0, 15, 0],
        "floor": {"start_points": [{"x": 0, "y": 0}]},
        "map_type": 1,
        "tile0_drawn": True,
    }
    assert soc_floor.floor_zero(gba) == {(1, 0)}
    assert soc_floor.floor_zero({**gba, "tile0_drawn": False}) == frozenset()
    gba["collision"][0] = 1  # the start cell's right edge blocked
    assert soc_floor.floor_zero(gba) == frozenset()


def test_a_floor_wraps_where_its_edge_can_be_walked_across() -> None:
    import soc_floor

    wall = [15, 15, 15]

    def strip(
        middle: list[int], triggers: list[dict[str, object]] = ()
    ) -> dict[str, object]:
        # 3x3, the top and bottom rows walled; the start in the middle of the middle row
        return {
            "width": 3,
            "height": 3,
            "tiles": [1] * 9,
            "collision": wall + middle + wall,
            "floor": {"start_points": [{"x": 1, "y": 1}]},
            "triggers": list(triggers),
            "map_type": 2,
        }

    # open ends walk across the side edge (Dawn of Souls wraps)
    assert soc_floor.crosses_edge(strip([0, 0, 0]))
    # the far end walled: the near end's move left lands on it, so no crossing
    assert not soc_floor.crosses_edge(strip([0, 0, 15]))
    # an exit on each end cell leaves the map before the edge
    exits = [{"x": 0, "y": 1, "type": "trigger"}, {"x": 2, "y": 1, "type": "trigger"}]
    assert not soc_floor.crosses_edge(strip([0, 0, 0], exits))
    # the start cell's own edge bits stop it
    assert not soc_floor.crosses_edge(strip([2, 3, 1]))


def test_an_events_destination_follows_its_flag_checks() -> None:
    import soc_npcs

    event = {
        "offset": 40,
        "commands": [
            {"at": 0, "op": "load_map", "map": 153, "x": 46, "y": 18},
            {"at": 12, "op": "end"},
            {"at": 16, "op": "load_map", "map": 153, "x": 82, "y": 9},
            {"at": 28, "op": "end"},
            {
                "at": 40,
                "op": "check_flag",
                "flag": 0,
                "bank": "soul_of_chaos",
                "condition": "jump_if_clear",
                "to": 56,
            },
            {"at": 48, "op": "jump", "to": 0},
            {
                "at": 56,
                "op": "check_flag",
                "flag": 2,
                "bank": "soul_of_chaos",
                "condition": "jump_if_clear",
                "to": 72,
            },
            {"at": 64, "op": "jump", "to": 16},
            {"at": 72, "op": "end"},
        ],
    }
    assert soc_npcs.event_destination(event, frozenset({0, 5})) == (153, 46, 18)
    assert soc_npcs.event_destination(event, frozenset({2})) == (153, 82, 9)
    assert soc_npcs.event_destination(event, frozenset()) is None
    assert soc_npcs.only_warps(event)
    talk = {**event, "commands": [*event["commands"], {"at": 80, "op": "load_text"}]}
    assert not soc_npcs.only_warps(talk)


def test_a_canoe_river_is_walked_where_the_floor_has_landings() -> None:
    import soc_floor

    gba = {"width": 3, "height": 1, "collision": [0, 15, 0], "terrain": [16, 9, 3]}
    assert soc_floor.with_canoe_water(gba)["collision"] == [0, 0, 0]
    gba["terrain"] = [3, 9, 3]  # no landing: water stays blocked
    assert soc_floor.with_canoe_water(gba)["collision"] == [0, 15, 0]


def test_an_npc_whose_event_walks_it_away_walks_there(tmp_path: Path) -> None:
    import json

    import soc_dungeon
    import soc_npcs
    import soc_trial

    (tmp_path / "events").mkdir()
    moves = [
        {"op": "move_npc", "npc": 0, "tiles": 2, "speed": 2, "direction": "up"},
        {"op": "move_npc", "npc": 0, "tiles": 1, "speed": 2, "direction": "left"},
    ]
    (tmp_path / "events" / "2390.json").write_text(json.dumps({"commands": moves}))
    gba = {"width": 4, "height": 4, "collision": [0] * 16}
    npc = {"x": 2, "y": 3, "event": 0x2390, "speed": 0}
    soc_dungeon.stepped_aside(tmp_path, gba, npc)
    assert (npc["x"], npc["y"]) == (2, 3)  # it stands at its post
    assert npc["walk_end"] == (1, 1)  # its copy where the walk ends
    # the event walks it (Move up 2, left 1 as puppets), then hides it and shows the copy
    tr = soc_npcs.translate(
        0x2390,
        [{"at": i * 12, **c} for i, c in enumerate([*moves, {"op": "end"}])],
        "ev",
        npc_number=5,
        walker=True,
    )
    ms = tr.scripts["ev"]["Mnemonics"]
    moved = [m["operands"]["iValues"][:3] for m in ms if m["mnemonic"] == "Move"]
    assert moved == [[0, 2, 3], [3, 1, 3]]  # speed 2: a quarter of the player's pace
    assert any(
        m["mnemonic"] == "SetFlag"
        and m["operands"]["iValues"][0] == soc_trial.gone_flag(5)
        for m in ms
    )
    # a turn after the walk is the copy's: a puppet switches its entity on again, and the hidden
    # original stood beside the copy
    steps = [*moves, {"op": "unknown_21", "bytes": [0, 2]}, {"op": "end"}]
    at = [{"at": i * 12, **c} for i, c in enumerate(steps)]
    turned = soc_npcs.translate(0x2390, at, "ev", npc_number=5, walker=True)
    ms = turned.scripts["ev"]["Mnemonics"]
    sets = [m["operands"]["iValues"] for m in ms if m["mnemonic"] == "SetPuppet"]
    looks = [v[1] for v in sets if ms[v[2] + 1]["mnemonic"] == "LookAt"]
    assert looks == [soc_trial.twin_ref(soc_trial.npc_ref(5))]
    # the restored village 0x80 (no start-up): the same walk, no copy, no visit flag; the elder is
    # back at his post on the next entry
    npc = {"x": 2, "y": 3, "event": 0x2390, "speed": 0}
    soc_dungeon.stepped_aside(tmp_path, {**gba, "id": 0x80}, npc)
    assert npc.get("walks_free") and "walk_end" not in npc
    free = soc_npcs.translate(
        0x2390,
        [{"at": i * 12, **c} for i, c in enumerate([*moves, {"op": "end"}])],
        "ev",
        npc_number=5,
        roams=True,
    ).scripts["ev"]["Mnemonics"]
    assert [m["operands"]["iValues"][:2] for m in free if m["mnemonic"] == "Move"] == [
        [0, 2],
        [3, 1],
    ]
    assert not any(m["mnemonic"] == "SetFlag" for m in free)
    gba["collision"][1 * 4 + 1] = 15  # the end is blocked: no walk
    npc = {"x": 2, "y": 3, "event": 0x2390, "speed": 0}
    soc_dungeon.stepped_aside(tmp_path, gba, npc)
    assert "walk_end" not in npc
    # walks, talks, walks on and leaves (Toy Town's child): not a walker, its moves not played
    gba["collision"][1 * 4 + 1] = 0
    leaves = [moves[0], {"op": "load_text"}, moves[1], {"op": "remove_npc", "npc": 0}]
    (tmp_path / "events" / "2390.json").write_text(json.dumps({"commands": leaves}))
    npc = {"x": 2, "y": 3, "event": 0x2390, "speed": 0}
    soc_dungeon.stepped_aside(tmp_path, gba, npc)
    assert "walk_end" not in npc
    tr = soc_npcs.translate(
        0x2390,
        [{"at": i * 12, **c} for i, c in enumerate(moves)],
        "ev",
        npc_number=5,
    )
    assert not any(m["mnemonic"] == "Move" for m in tr.scripts["ev"]["Mnemonics"])


def test_a_boss_is_touched_from_the_side_the_start_reaches() -> None:
    import soc_bosses

    # a corridor: start (0,0) -> boss (2,0) -> room (3,0) and (3,1) below; nothing below the boss
    gba = {
        "width": 4,
        "height": 2,
        "collision": [0, 0, 0, 0, 15, 15, 15, 0],
        "tiles": [1] * 8,
        "floor": {"start_points": [{"x": 0, "y": 0}]},
    }
    assert soc_bosses.stand_beside(gba, (2, 0)) == (1, 0)


def test_a_floors_flags_reset_when_the_party_comes_from_another_floor() -> None:
    import soc_events

    mark = soc_events.FloorMark(number=0b101, first=970, bits=3, floor_flags=(920, 921))
    m = soc_events.gates_map_script([], (925,), mark)["Mnemonics"]
    ops = [(x["mnemonic"], x["operands"]["iValues"][:3]) for x in m]

    def run(flags: dict[int, int]) -> dict[int, int]:
        """Interpret the script's Branch/Jump/SetFlag/ResetFlag on ScenarioFlag1 values."""
        flags = dict(flags)
        i = 0
        while i < len(ops):
            op, v = ops[i]
            if op == "Branch" and flags.get(v[0], 0) == v[1]:
                i = v[2]
                continue
            if op == "Jump":
                i = v[0]
                continue
            if op == "SetFlag":
                flags[v[0]] = 1
            if op == "Calc":  # assignment of an immediate
                flags[v[0]] = v[1]
            if op == "Exit":
                break
            i += 1
        return flags

    # from another floor (kept number 0): task flags reset, number kept, entry flag set
    after = run({920: 1, 921: 1})
    assert (after[920], after[921], after[925]) == (0, 0, 1)
    assert [after[970], after.get(971, 0), after[972]] == [1, 0, 1]
    # back from a side map of the same floor: task flags stay
    same = run({920: 1, 970: 1, 972: 1})
    assert same[920] == 1


def test_a_town_template_keeps_its_objects_on_the_ground() -> None:
    import soc_floor

    entity = {"layers": [{"name": "GroundObject"}, {"name": "UpperObject"}]}
    soc_floor.without_unwalked_upper(entity, {"layers": [{"name": "GroundCollision"}]})
    assert [lay["name"] for lay in entity["layers"]] == ["GroundObject"]
    two = {"layers": [{"name": "GroundObject"}, {"name": "UpperObject"}]}
    walls = {"layers": [{"name": "BottomCollision"}, {"name": "UpperCollision"}]}
    soc_floor.without_unwalked_upper(two, walls)
    assert len(two["layers"]) == 2


def test_a_reached_free_cell_drawn_as_a_wall_is_opened() -> None:
    import soc_floor

    # start (0,0); (1,0) a statue the GBA walks over; (2,0) outside (tile 0), unreachable
    gba = {
        "width": 3,
        "height": 1,
        "tiles": [5, 9, 0],
        "collision": [0, 0, 15],
        "floor": {"start_points": [{"x": 0, "y": 0}]},
    }
    collision = {
        "layers": [
            {"name": "BottomCollision", "data": [1, 1, 1]},
            {"name": "UpperCollision", "data": [0, 1, 1]},
        ]
    }
    assert soc_floor.open_free_cells(collision, gba, frozenset()) == 1
    assert collision["layers"][1]["data"] == [0, 0, 1]


def test_stepping_off_a_walkway_into_the_void_leads_back_to_the_start() -> None:
    import soc_dungeon

    # a walkway (tile 5) from the start (1, 1) to (3, 1), void (tile 0) all round
    w, h = 5, 3
    tiles = [0] * (w * h)
    for x in (1, 2, 3):
        tiles[1 * w + x] = 5
    tiles[1 * w + 2] = 0xED  # a walkway tile that drops the party too
    gba = {
        "id": 0xA9, "width": w, "height": h, "tiles": tiles, "collision": [0] * (w * h),
        "exits": [], "triggers": [], "npcs": [], "chests": [],
        "floor": {"start_points": [{"x": 1, "y": 1}]},
    }  # fmt: skip
    soc_dungeon.fall_exits(gba)
    falls = {(e["x"], e["y"]) for e in gba["exits"]}
    assert (1, 0) in falls and (0, 1) in falls and (4, 1) in falls
    assert (2, 1) in falls  # the falling tile on the walkway
    assert (0, 0) not in falls  # a corner touches no walkway
    assert {(e["to_x"], e["to_y"], e["to_map"]) for e in gba["exits"]} == {(1, 1, 0xA9)}


def test_a_cell_blocked_on_every_side_drawn_open_is_closed() -> None:
    import soc_floor

    # (1,0): a pillar on the GBA that the base tile draws as open corridor (a shortcut)
    gba = {"width": 3, "height": 1, "collision": [0, 15, 0]}
    collision = {
        "layers": [
            {"name": "BottomCollision", "data": [1, 1, 1]},
            {"name": "UpperCollision", "data": [0, 0, 0]},
        ]
    }
    assert soc_floor.close_blocked_cells(collision, gba) == 1
    assert [lay["data"] for lay in collision["layers"]] == [[1, 1, 1], [0, 1, 0]]


def test_cells_blocked_on_some_edges_get_the_prs_half_ids() -> None:
    import soc_floor

    # row 1: bottom edge; top+bottom; right+bottom beside a wall (the right edge goes); the wall;
    # top+left+right between the wall and the map's edge (top only stays)
    # row 2: top+right (the right edge moves to the open neighbour); a free cell; bottom only at
    # the map's edge, drawn shut (it opens)
    gba = {
        "width": 5,
        "height": 3,
        "collision": [0, 0, 0, 0, 0, 4, 12, 5, 15, 11, 9, 0, 4, 0, 0],
    }
    data = [0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0]
    collision = {"layers": [{"name": "GroundCollision", "data": data}]}
    assert soc_floor.half_cells(collision, gba) == 7
    assert collision["layers"][0]["data"] == [
        0,
        0,
        0,
        0,
        0,
        4,
        6,
        4,
        1,
        2,
        2,
        5,
        0,
        0,
        0,
    ]


def test_a_task_is_done_once_every_slot_is_filled() -> None:
    import soc_npcs
    import soc_trial

    commands = [
        {"at": 0, "op": soc_trial.TASK_DONE, "bytes": [255, 255], "targets": [16]},
        {"at": 8, "op": "load_text", "string": "All twenty."},
        {"at": 12, "op": "end"},
        {"at": 16, "op": "load_text", "string": "Two short."},
        {"at": 20, "op": "end"},
    ]
    tr = soc_npcs.translate(0x2341, commands, "sc_t")
    m = tr.scripts["sc_t"]["Mnemonics"]
    branches = [x for x in m if x["mnemonic"] == "Branch"]
    # any slot's gone flag still 0: to "Two short."
    assert [b["operands"]["iValues"][:2] for b in branches] == [
        [soc_trial.gone_flag(n), 0] for n in range(soc_trial.TASK_SLOTS)
    ]
    to = branches[0]["operands"]["iValues"][2]
    assert m[to + 1]["operands"]["sValues"][0] == "MSG_SOC_EV_2341_1"


def test_the_lost_souls_stairs_are_drawn_under_the_white(tmp_path: Path) -> None:
    """0xB0: the last soul's event fills its slot, waits 40 frames, fades to white and only
    then draws the stairs (0x9A with 1, 1); 0x9A with 1, 0 leaves them plain ground."""
    import soc_npcs
    import soc_stairs
    import soc_trial

    commands = [
        {"at": 0, "op": soc_trial.SLOT_FILLED, "bytes": [255, 255]},
        {"at": 4, "op": soc_trial.TASK_DONE, "bytes": [255, 255], "targets": [40]},
        {"at": 12, "op": "delay", "frames": 40},
        {"at": 16, "op": "fade", "mode": 2, "timer": 1},
        {"at": 24, "op": soc_trial.STAIRS_TABLE, "bytes": [1, 1]},
        {"at": 28, "op": "fade", "mode": 3, "timer": 3},
        {"at": 36, "op": "end"},
        {"at": 40, "op": soc_trial.STAIRS_TABLE, "bytes": [1, 0]},
        {"at": 44, "op": "end"},
    ]
    tr = soc_npcs.translate(0x233E, commands, "sc_s", npc_number=3)
    m = tr.scripts["sc_s"]["Mnemonics"]
    drawn = [
        i
        for i, x in enumerate(m)
        if x["mnemonic"] == "SetFlag"
        and x["operands"]["iValues"][0] == soc_trial.STAIRS_DRAWN_FLAG
    ]
    assert len(drawn) == 1
    assert [m[drawn[0] - 1]["mnemonic"], m[drawn[0] + 1]["mnemonic"]] == [
        "FadeOut",
        "FadeIn",
    ]
    # the plugin shows the stairs by that flag with the 20 slots; a new floor clears it
    (tmp_path / "events").mkdir()
    owner = {"commands": [{"at": 0, "op": soc_trial.TASK_DONE, "targets": [8]}]}
    (tmp_path / "events" / "233d.json").write_text(json.dumps(owner))
    flags = soc_stairs.task_flags(tmp_path, soc_trial.LOST_SOULS)
    assert flags[-1] == soc_trial.STAIRS_DRAWN_FLAG and len(flags) == 21
    assert soc_trial.STAIRS_DRAWN_FLAG in soc_npcs.FLOOR_FLAGS
    assert (
        soc_trial.LOST_SOULS in soc_trial.INIT_SCRIPT_MAPS
    )  # a load in that state draws them


def test_a_route_ends_by_fighting_the_last_floors_bosses(tmp_path: Path) -> None:
    import soc_check
    import soc_dungeon

    # a corridor: start (0,0), the boss at (3,0), so the party stands at (2,0) facing right
    gba = {
        "id": 0x87,
        "width": 4,
        "height": 1,
        "tiles": [1, 1, 1, 1],
        "collision": [0, 0, 0, 0],
        "npcs": [{"x": 3, "y": 0, "event": 9004}],
        "boss_battles": [{"event": 9004}],
        "exits": [],
        "doors": [],
        "floor": {"start_points": [{"x": 0, "y": 0}]},
    }
    p = soc_dungeon.Planned(0x87, soc_dungeon.DUNGEONS[0], 5, gba)
    p.point((0, 0))
    out = soc_check.last_bosses(p, tmp_path / "eg")
    assert out[1:3] == ["step right 2", "step right 1"]
    assert "toughen" in out and "winbattle" in out
    first, last = soc_check.BOSS_FLAGS[0], soc_check.BOSS_FLAGS[-1]
    assert (
        out[-1] == f"flag ScenarioFlag1 {last}"
        and out[-15] == f"flag ScenarioFlag1 {first}"
    )


def test_a_puppet_block_runs_its_action_on_each_entity() -> None:
    import soc_trial

    block = soc_trial.puppet_block(10, [35, 36], "Hide", "seg_x")
    names = [(m["mnemonic"], m["operands"]["iValues"][:3]) for m in block]
    # SetPuppet(slot, entity, the action's address), as FF1 PR's sc_map_30031_1
    assert names[1:3] == [("SetPuppet", [0, 35, 15]), ("SetPuppet", [1, 36, 15])]
    assert [n for n, _ in names[3:]] == ["ExecPuppet", "Return", "Nop", "Hide", "Exit"]


def test_people_shown_one_after_another_appear_in_one_block() -> None:
    """0xA4's 27 dragons appear in one frame: FF1 PR takes a frame for every block it runs."""
    import soc_npcs
    import soc_trial

    commands: list[dict[str, Any]] = []
    for n in range(soc_trial.PUPPET_SLOTS + 1):
        for action in (soc_trial.SHOW, 5):  # shown, then made solid
            commands.append({"op": "npc_update", "action": action, "npc": n})
    commands.append({"op": "end"})
    commands = [{"at": 4 * i, **c} for i, c in enumerate(commands)]
    tr = soc_npcs.translate(0x234B, commands, "sc_s", npc_number=27)
    mns = tr.scripts["sc_s"]["Mnemonics"]
    count = Counter(m["mnemonic"] for m in mns)
    assert (count["Call"], count["SetPuppet"]) == (2, soc_trial.PUPPET_SLOTS + 1)


def test_the_trial_map_script_hides_dragons_until_asked_and_once_beaten() -> None:
    import soc_events
    import soc_trial

    script = soc_events.gates_map_script(
        [],
        tail=lambda start: soc_trial.map_body(
            start,
            soc_trial.trial_checks(940, 941)
            + soc_trial.gone_checks(list(range(soc_trial.DRAGONS))),
        ),
    )
    ms = script["Mnemonics"]
    branches = [m["operands"]["iValues"][:2] for m in ms if m["mnemonic"] == "Branch"]
    # stage 1 skips hiding them all; a dragon's flag 0 skips hiding it; stage 2 0 keeps the lock
    assert branches[0] == [940, 1]
    assert branches[1] == [941, 0]
    assert branches[2] == [soc_trial.gone_flag(0), 0]
    for i, m in enumerate(ms):
        if m["mnemonic"] in ("Branch", "Call"):
            to = m["operands"]["iValues"][2 if m["mnemonic"] == "Branch" else 0]
            assert ms[to]["mnemonic"] == "Nop"  # FF1 PR skips what it lands on
    seg = {s["Label"] for s in script["Segments"]}
    assert "seg_hide_0" in seg and not any(s.endswith("_act") for s in seg)
    hide_all = next(s for s in script["Segments"] if s["Label"] == "seg_hide_0")
    puppets = ms[hide_all["EntryPoint"] : hide_all["EntryPoint"] + hide_all["Count"]]
    assert sum(m["mnemonic"] == "SetPuppet" for m in puppets) == soc_trial.DRAGONS


def test_a_person_the_start_up_removes_is_hidden_on_every_load() -> None:
    """Toy Town's boy, whom 0xD1's start-up removes once flag 3 is set. A seal's statue (a main
    flag) and a person the build has no entity for (0x7F's boss) are other parts' work."""
    import soc_npcs
    import soc_trial

    def test(flag: int, bank: str = "soul_of_chaos") -> dict[str, Any]:
        jump = {"condition": "jump_if_clear", "to": 99}
        return {"op": "check_flag", "flag": flag, "bank": bank, **jump}

    def remove(npc: int) -> dict[str, Any]:
        return {"op": "remove_npc", "npc": npc, "mode": 0}

    init = [test(3), remove(0), test(1), remove(5), test(17, "main"), remove(1)]
    refs = {soc_trial.npc_ref(0): 6, soc_trial.npc_ref(1): 7}
    checks = soc_npcs.removed_checks(init, refs)
    assert checks == [(623, 0, [soc_trial.npc_ref(0)])]


def test_a_beaten_dragon_sets_its_flag_and_hides_and_refs_become_ids() -> None:
    import soc_trial

    s = soc_trial.after_dragon(4)
    ms = s["Mnemonics"]
    assert ms[1]["operands"]["iValues"][0] == soc_trial.gone_flag(4)
    assert any(m["mnemonic"] == "FadeIn" for m in ms)  # or the field stays black
    assert (
        ms[2]["mnemonic"] == "Call"
        and ms[ms[2]["operands"]["iValues"][0]]["mnemonic"] == "Nop"
    )
    missing = soc_trial.resolve({"a": s}, {soc_trial.npc_ref(4): 77})
    puppet = next(m for m in ms if m["mnemonic"] == "SetPuppet")
    assert missing == [] and puppet["operands"]["iValues"][1] == 77
    assert soc_trial.resolve({"a": soc_trial.after_dragon(5)}, {}) == [
        soc_trial.npc_ref(5)
    ]
    # with its only puppet not built, the block runs no puppet at all (an empty ExecPuppet hangs the
    # script: seen 2026-12-01 on the oasis scene)
    empty = soc_trial.after_dragon(5)
    soc_trial.resolve({"a": empty}, {})
    assert not any(m["mnemonic"] == "ExecPuppet" for m in empty["Mnemonics"])


def test_a_beaten_dragon_fades_back_as_its_event_does() -> None:
    import soc_npcs
    import soc_trial

    # 0x234C after the battle: back from white over 3 x 8 frames, nothing else, on both ways
    # out of the battle command
    commands = [
        {"at": 0, "op": soc_trial.BATTLE_BY_SLOT, "targets": [16]},
        {"at": 4, "op": "fade", "mode": 3, "timer": 3},
        {"at": 12, "op": "end"},
        {"at": 16, "op": "fade", "mode": 3, "timer": 3},
        {"at": 24, "op": "end"},
    ]
    trial = {"dragon_formations": list(range(0x160, 0x169))}
    tr = soc_npcs.translate(0x234C, commands, "sc", trial=trial, npc_number=4)
    soc_trial.finish_dragon(tr, 4)
    ms = tr.scripts[tr.battles[0][1] + "_1"]["Mnemonics"]
    fades = [
        (m["operands"]["iValues"][:3], m["operands"]["rValues"][0])
        for m in ms
        if m["mnemonic"] == "FadeIn"
    ]
    # only the event's own: after an instant one from black it would show nothing
    assert fades == [([255, 255, 255], 0.4)]
    hide = ms[next(m for m in ms if m["mnemonic"] == "Call")["operands"]["iValues"][0]]
    assert hide["mnemonic"] == "Nop" and ms.index(hide) > len(fades)


def test_only_the_builds_own_black_fade_gives_way_to_the_events() -> None:
    """FF1 PR fades from the opacity it finds, so the event's own fade needs the dark."""
    import soc_events

    def lit(between: list[dict[str, Any]], seconds: float = 0.0) -> bool:
        m = soc_events.mnemonic
        first = m("FadeIn", (0, 0, 0, 255))
        first["operands"]["rValues"][0] = seconds
        ms = [first, *between, m("FadeIn", (255, 255, 255, 255)), m("Exit")]
        ms += [
            m("Nop"),
            m("SetPuppet", (0, 9, len(ms) + 4)),
            m("ExecPuppet"),
            m("Return"),
        ]
        ms += [m("Nop"), m("Hide"), m("Exit"), m("Msg"), m("Return")]
        soc_events.light_once(ms)
        return ms[0]["mnemonic"] == "FadeIn"

    m = soc_events.mnemonic
    hides, speaks = 4, 11
    assert not lit([m("Call", (hides,))])
    assert lit([m("Call", (speaks,))])  # something is seen in that light
    assert lit([m("Msg")])
    assert lit([], seconds=1.0)  # a fade of the event's own


def test_a_chest_that_runs_an_event_is_opened_by_the_talk_and_again_after_the_win() -> (
    None
):
    import soc_npcs
    import soc_trial

    # 0x2421 (0x96's Gilgamesh chest, NPC 29): frame 1 (open) and its sound, the line, the battle
    cmds = [
        {"at": 0, "op": "set_npc_frame", "npc": 29, "frame": 1},
        {"at": 4, "op": "music", "mode": 0, "id": 0x68},
        {"at": 8, "op": "load_text", "string": "x"},
        {"at": 12, "op": "show_dialog"},
        {"at": 16, "op": "battle_formation", "formation": 265, "to": 28},
        {"at": 20, "op": "set_flag", "flag": 0, "bank": "soul_of_chaos", "mode": 0},
        {"at": 28, "op": "end"},
    ]

    def parts(**talker: int) -> list[list[tuple[str, list[int]]]]:
        out = soc_npcs.translate(
            0x2421, cmds, "ev", battle_formations={265: 3600}, npc_number=29, **talker
        )
        return [
            [(m["mnemonic"], m["operands"]["iValues"][:3]) for m in s["Mnemonics"]]
            for s in out.scripts.values()
        ]

    before, after = parts(chest=756)
    # FF1 PR's own talk opens the lid with its sound; the script waits on no animation of it
    assert not {"PlayAnim", "TreasureBox", "PlaySE"} & {name for name, _ in before}
    ref = soc_trial.npc_ref(29)
    at = after.index(("TreasureBox", [ref, 1, 1]))  # open, without a line
    assert after[at - 1] == ("SetFlag", [756, 0, 0])
    # another talker keeps the event's sound and has no chest
    plain_before, plain_after = parts()
    assert "PlaySE" in [name for name, _ in plain_before]
    assert "TreasureBox" not in [name for name, _ in plain_after]


def test_trial_templates_keep_the_kind_lines_apart() -> None:
    import soc_trial

    text = soc_trial.template_text("Welcome.\n\n\n%s: %d\n%s: %d\n%s: %d\nGo on\nnow.")
    assert text == "Welcome.<P>\\n%s: %d\\n%s: %d\\n%s: %d<P>\\nGo on now."


def test_the_trial_commands_translate_to_flags_puppets_and_battles() -> None:
    import soc_npcs
    import soc_trial

    trial = {"dragon_formations": list(range(0x160, 0x169))}
    commands = [
        {"at": 0, "op": "load_text", "string": "0"},
        {"at": 8, "op": soc_trial.TRIAL_TEXT, "bytes": [1, 255]},
        {"at": 12, "op": soc_trial.QUOTA_MET, "targets": [24]},
        {"at": 16, "op": "npc_update", "action": soc_trial.SHOW, "npc": 7},
        {"at": 20, "op": "end"},
        {"at": 24, "op": soc_trial.BATTLE_BY_SLOT, "targets": [28]},
        {"at": 28, "op": "end"},
    ]
    tr = soc_npcs.translate(0x234B, commands, "sc", trial=trial, npc_number=7)
    main = tr.scripts["sc"]["Mnemonics"]
    assert any(
        m["operands"]["sValues"][:1] == [soc_trial.LEFT_KEY]
        for m in main
        if m["mnemonic"] == "Msg"
    )
    assert not tr.text  # the "0" placeholder is not kept
    branch = next(m for m in main if m["mnemonic"] == "Branch")
    assert branch["operands"]["iValues"][:2] == [soc_trial.DONE_FLAG, 0]
    shown = next(m for m in main if m["mnemonic"] == "SetPuppet")
    assert shown["operands"]["iValues"][1] == soc_trial.npc_ref(7)
    assert tr.battles == [(0x162, "sc")]  # NPC 7 is kind 2


def test_a_start_up_hides_the_npc_it_names_and_an_event_does_not() -> None:
    import soc_npcs
    import soc_trial

    # 0x96's start-up, stage 0 with neither flag: the Excalibur (NPC 28) hidden and passable
    commands = [
        {"at": 0, "op": "npc_update", "action": soc_trial.HIDE, "npc": 28},
        {"at": 4, "op": "npc_update", "action": 4, "npc": 28},
        {"at": 8, "op": "end"},
    ]

    def hidden(start_up: bool) -> list[int]:
        tr = soc_npcs.translate(0x96, commands, "init", start_up=start_up)
        ms = tr.scripts["init"]["Mnemonics"]
        return [
            p["operands"]["iValues"][1]
            for p in ms
            if p["mnemonic"] == "SetPuppet"
            and ms[p["operands"]["iValues"][2] + 1]["mnemonic"] == "Hide"
        ]

    assert hidden(True) == [soc_trial.npc_ref(28)]
    assert hidden(False) == []


def test_a_forest_soldier_fights_a_floor_battle_then_is_gone() -> None:
    import soc_npcs
    import soc_trial

    commands = [
        {"at": 0, "op": soc_trial.FLOOR_BATTLE},
        {"at": 4, "op": "end"},
    ]
    tr = soc_npcs.translate(0x2342, commands, "sc", npc_number=3, floor_party=1072)
    encount = next(
        m for m in tr.scripts["sc"]["Mnemonics"] if m["mnemonic"] == "Encount"
    )
    assert encount["operands"]["iValues"][0] == 1072
    assert encount["operands"]["sValues"][:2] == ["sc_1", soc_trial.FLOOR_BATTLE_MARK]
    after = [m["mnemonic"] for m in tr.scripts["sc_1"]["Mnemonics"]]
    assert after[:4] == ["Nop", "FadeIn", "SetFlag", "Call"]
    assert tr.battles == []  # its party is the floor's, not a formation's


def test_a_jump_past_a_battle_hands_over_to_the_after_battle_script() -> None:
    import soc_npcs

    commands = [
        {"at": 0, "op": "jump", "to": 8},  # already won: straight to the closing line
        {"at": 4, "op": "battle", "battle": 9},
        {"at": 8, "op": "load_text", "string": "won"},
        {"at": 16, "op": "end"},
    ]
    tr = soc_npcs.translate(0x2342, commands, "sc", npc_number=3)
    ms = tr.scripts["sc"]["Mnemonics"]
    jump = next(m for m in ms if m["mnemonic"] == "Jump")
    landed = ms[jump["operands"]["iValues"][0] + 1]
    assert landed["mnemonic"] == "ChangeScript"
    assert landed["operands"]["sValues"][0] == "sc_1"
    assert "jump across a battle" not in tr.skipped


def test_toy_towns_children_answer_by_the_visits_pattern() -> None:
    import soc_npcs
    import soc_trial

    msgsets = {"unknown_a5": [[f"p{p} n{n}" for n in range(60)] for p in range(3)]}
    commands = [
        {"at": 0, "op": "load_text", "string": "0"},
        {"at": 8, "op": soc_trial.PATTERN_LINE, "bytes": [1, 255]},
        {"at": 12, "op": soc_trial.IS_HIDER, "targets": [24]},
        {"at": 20, "op": "set_flag", "flag": 2, "bank": "soul_of_chaos", "mode": 0},
        {"at": 24, "op": "end"},
    ]
    npc = soc_trial.HIDERS[1]  # the hider in pattern 1
    tr = soc_npcs.translate(
        0x23C1, commands, "sc", npc=npc, msgsets=msgsets, toytown=True
    )
    ms = tr.scripts["sc"]["Mnemonics"]
    said = {m["operands"]["sValues"][0] for m in ms if m["mnemonic"] == "Msg"}
    assert {tr.text[k] for k in said} == {f"p{p} n{npc * 3 + 1}" for p in range(3)}
    flags = [m["operands"]["iValues"][0] for m in ms if m["mnemonic"] == "Branch"]
    # it carries on to "found" only under its own pattern's flag
    assert soc_trial.PATTERN_FLAGS[1] in flags[2:]
    assert soc_trial.PATTERN_FLAGS[0] not in flags[2:]
    for m in ms:
        if m["mnemonic"] in ("Branch", "Jump"):
            to = m["operands"]["iValues"][2 if m["mnemonic"] == "Branch" else 0]
            assert ms[to]["mnemonic"] == "Nop"


@pytest.mark.parametrize(
    ("effect", "icon"),
    [
        ("restore_mp", "<IC_DRAG>"),
        ("elixir", "<IC_DRAG>"),
        ("cast_spell", "<IC_BAG>"),
        ("max_hp_up", "<IC_BAG>"),
        ("faerie_tonic", "<IC_BAG>"),
    ],
)
def test_a_new_item_has_the_icon_the_game_gives_its_kind(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, effect: str, icon: str
) -> None:
    import soc_content
    import soc_items
    import soc_names

    names = {("1", "1"): "<IC_DRAG>Potion", ("1", "2"): "<IC_BAG>Antidote"}
    items = {"1": {"id": "1"}, "2": {"id": "2"}}
    record = {"id": 77, "name": "New Thing", "field_effect": effect}
    [new] = soc_names.keyed([record], soc_names.Names({}, {}), soc_names.ITEM)
    game = soc_items.Game({"item": items, "weapon": {}, "armor": {}}, {}, names, {}, {})
    game.gba.update({"item": [new], "weapon": [], "armor": []})
    game.headers["item"] = ["id"]
    written: dict[str, str] = {}
    for name in ("add_megalixir", "add_rows", "add_key_items"):
        monkeypatch.setattr(soc_items, name, lambda *a, **k: None)
    monkeypatch.setattr(soc_items, "load", lambda *a: game)
    monkeypatch.setattr(soc_items, "job_groups", lambda *a: SimpleNamespace(added=[]))
    looks = SimpleNamespace(write=lambda *a: None)
    monkeypatch.setattr(soc_items.soc_weaponlooks, "WeaponLooks", lambda *a: looks)
    monkeypatch.setattr(
        soc_items, "item_row", lambda g, i, new_id, sp: {"id": str(new_id)}
    )
    monkeypatch.setattr(
        soc_items, "add_text", lambda mod, export, text: written.update(text)
    )
    monkeypatch.setattr(soc_items, "held_flags", lambda *a: {})
    monkeypatch.setattr(soc_items, "raiser", lambda g: {})
    mod = SimpleNamespace(extra_files={})
    soc_items.add_all(tmp_path, mod, soc_content.Contents({}, {}), tmp_path)
    assert written["MSG_SOC_ITEM_NAME_77"] == icon + "New Thing"


def test_an_mp_item_restores_charges_in_proportion_to_the_ether() -> None:
    import soc_items

    ether = {"id": "4", "sort_id": "4", "system_id": "2", "standard_value": "1"}
    game = soc_items.Game(
        {"item": {"4": ether}, "weapon": {}, "armor": {}},
        {},
        {("1", "4"): "<IC_DRAG>Ether"},
        {"item": [{"name": "Ether", "power": 50}]},
        {},
    )
    turbo = {
        "id": 5,
        "name": "Turbo Ether",
        "field_effect": "restore_mp",
        "power": 150,
        "price": 0,
        "sell_price": 1,
    }
    assert soc_items.item_row(game, turbo, 42, [])["standard_value"] == "3"


def test_every_flag_the_mod_uses_is_one_the_game_keeps() -> None:
    import soc_npcs
    import soc_trial

    limit = 1024  # ScenarioFlag1 entries FF1 PR 1.2.1.0 keeps (harness flagsizes)
    used = [
        *soc_npcs.FLOOR_FLAGS,
        *soc_trial.STAGE_ROLL_FLAGS,
        soc_npcs.have_flag(36),
        soc_trial.DONE_FLAG,
    ]
    assert max(used) < limit


def test_the_flags_command_fails_on_a_clash_and_passes_without_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import soc_flags

    game = {soc_flags.SCENARIO: {0, 43}, soc_flags.TREASURE: {1}}
    clean = {soc_flags.SCENARIO: {soc_flags.SCENARIO_FIRST}, soc_flags.TREASURE: set()}
    clash = {soc_flags.SCENARIO: {900}, soc_flags.TREASURE: set()}
    monkeypatch.setattr(soc_flags, "game_flags", lambda export: game)
    args = ["--export", str(tmp_path), "--built", str(tmp_path / "missing")]
    assert soc_flags.main(args) == 2  # a missing folder is an error, not "no clash"
    args = ["--export", str(tmp_path), "--built", str(tmp_path)]
    assert soc_flags.main(args) == 2  # and so is an empty one
    monkeypatch.setattr(soc_flags, "mod_flags", lambda built, export: clean)
    assert soc_flags.main(args) == 0
    monkeypatch.setattr(soc_flags, "mod_flags", lambda built, export: clash)
    assert soc_flags.main(args) == 1


def test_a_beaver_walks_to_a_room_and_the_wrong_answer_reloads_the_floor() -> None:
    """0x81 sets the room flags and the walk cue and waits for the plugin; the wrong answer clears the
     floor's task flags (stage too) and loads the map again as FF1 PR's warp sc_war_30071_2 reloads its
     own (skipFade 0, the load fading in); the fade in after the load is dropped: ChangeMap ends the script
    ."""
    import soc_beavers
    import soc_npcs
    import soc_trial

    commands = [
        {"at": 0, "op": soc_beavers.IN_ROOM, "targets": [12]},
        {"at": 8, "op": soc_beavers.GOTO_ROOM, "bytes": [soc_beavers.RIGHT, 255]},
        {"at": 12, "op": soc_beavers.COUNTS_MATCH, "targets": [20]},
        {"at": 16, "op": "load_map", "map": soc_beavers.BEAVER_MAP, "x": 27, "y": 24},
        {"at": 18, "op": "fade", "mode": 1, "timer": 2},  # back from black
        {"at": 20, "op": "end"},
    ]
    tr = soc_npcs.translate(
        0x2346,
        commands,
        "sc",
        npc_number=5,
        beavers=[5, 6],
        change_map=lambda c: (980, 3),
    )
    ms = tr.scripts["sc"]["Mnemonics"]
    names = [m["mnemonic"] for m in ms]
    assert not {"Hide", "Show", "SetPuppet"} & set(
        names
    )  # shown and walked by the plugin
    sets = [m["operands"]["iValues"][0] for m in ms if m["mnemonic"] == "SetFlag"]
    assert sets == [
        soc_trial.gone_flag(5),
        soc_beavers.right_flag(5),
        soc_beavers.WALK_FLAG,
    ]
    waits = [
        m
        for m in ms
        if m["mnemonic"] == "Branch"
        and m["operands"]["iValues"][0] == soc_beavers.WALK_FLAG
    ]
    assert len(waits) == soc_beavers.WALK_WAIT_STEPS
    done = waits[0]["operands"]["iValues"][2]
    assert {w["operands"]["iValues"][2] for w in waits} == {done}
    assert ms[done]["mnemonic"] == "Nop"
    after = next(m for m in ms[done:] if m["mnemonic"] != "Nop")
    assert (
        after["operands"]["iValues"][0] == soc_beavers.MATCH_FLAG
    )  # on to COUNTS_MATCH
    cleared = [m["operands"]["iValues"][0] for m in ms if m["mnemonic"] == "Calc"]
    assert set(soc_beavers.TASK_FLAGS_RESET_BY_LOAD) <= set(cleared)
    assert {soc_trial.gone_flag(6), soc_beavers.right_flag(6)} <= set(cleared)
    reload = next(m for m in ms if m["mnemonic"] == "ChangeMap")
    assert reload["operands"]["iValues"][:4] == [980, 3, 0, 0]
    assert reload["comment"] == "pr: sc_war_30071_2"
    at = ms.index(reload)
    assert [m["mnemonic"] for m in ms[at + 1 :]][:2] == ["Nop", "Exit"]


@pytest.mark.parametrize(
    ("start", "mode", "n", "path"),
    [
        # the ends seen in Dawn of Souls (in the emulator)
        ((33, 29), 1, 0, [(43, 29), (43, 17), (31, 17)]),
        ((28, 31), 0, 0, [(10, 31), (10, 16), (22, 16)]),
        ((24, 33), 0, 1, [(10, 33), (10, 16), (21, 16)]),
        ((14, 18), 2, 0, [(10, 18), (10, 35), (26, 35)]),
        ((33, 18), 2, 0, [(43, 18), (43, 35), (28, 35)]),
        # read in 0x81: the eleventh beaver in a room starts the next row
        ((20, 30), 1, 10, [(43, 30), (43, 18), (31, 18)]),
    ],
)
def test_a_beavers_walk_follows_0x81s_three_legs(
    start: tuple[int, int], mode: int, n: int, path: list[tuple[int, int]]
) -> None:
    import soc_beavers

    assert soc_beavers.walk_path(start, mode, n) == path


def test_the_dancers_come_from_the_start_up_with_their_boxes() -> None:
    import soc_dungeon

    gba = {
        "id": soc_dungeon.DANCE_MAP,
        "init_commands": [
            {"op": "check_flag"},
            {"op": "add_npc", "npc": 0, "x": 11, "y": 10, "sprite": 4},
            {"op": "add_npc", "npc": 1, "x": 12, "y": 10, "sprite": 9},
            {"op": "unknown_73", "bytes": [1, 3, 12, 10, 12, 12]},
            {"op": "unknown_21", "bytes": [0, 4]},
            {"op": "check_flag"},
            {"op": "add_npc", "npc": 0, "x": 50, "y": 9, "sprite": 6, "speed": 1},
            {"op": "unknown_73", "bytes": [0, 0, 48, 9, 52, 13]},
            {"op": "unknown_21", "bytes": [0, 2]},
            {"op": "npc_update", "action": 0, "npc": 0, "value": 0xFF04},
            {"op": "add_npc", "npc": 1, "x": 64, "y": 9, "sprite": 6, "speed": 1},
            {"op": "npc_update", "action": 0, "npc": 1, "value": 0xFF00},
        ],
    }
    dancers = soc_dungeon.start_up_npcs(gba)
    assert [d["event"] for d in dancers] == [0x2436, 0x2437, 0x2438, 0x2439]
    # npc_update 0 sets the speed anew: 4 for the dancers, 0 for the one who stands
    assert [d["speed"] for d in dancers[2:]] == [4, 0]
    # slot numbers restart in each area's block
    assert "box" not in dancers[0]
    assert dancers[1]["box"] == (12, 10, 12, 12)
    assert dancers[1]["patrol"] == 3
    assert dancers[2]["box"] == (48, 9, 52, 13)
    # state 4 spins; a state 0-3 is a facing (0x99's fourth area: 2 faces right)
    assert dancers[0]["spin"] == "spin" and "spin" not in dancers[1]
    assert dancers[2]["facing"] == 2 and "spin" not in dancers[2]
    assert soc_dungeon.start_up_npcs({**gba, "id": 0x98}) == []


def test_a_start_up_box_belongs_to_the_maps_own_npc() -> None:
    import soc_dungeon

    wander = {"op": "npc_update", "action": 7, "npc": 5, "box": [1, 2, 3, 4]}
    gba = {
        "init_commands": [{"op": "unknown_73", "bytes": [3, 3, 10, 4, 10, 8]}, wander]
    }
    assert soc_dungeon.npc_boxes(gba) == {3: (10, 4, 10, 8), 5: (1, 2, 3, 4)}
    added = {"init_commands": [*gba["init_commands"], {"op": "add_npc"}]}
    assert soc_dungeon.npc_boxes(added) == {}  # those boxes are for the NPCs it adds


def test_a_patrol_becomes_a_looped_route_round_its_box() -> None:
    import soc_dungeon
    import soc_npcs

    gba = {"init_commands": [{"op": "unknown_73", "bytes": [4, 1, 2, 3, 5, 6]}]}
    assert soc_dungeon.npc_patrols(gba) == {4: soc_npcs.PATROL_ANTICLOCKWISE}
    box = (2, 3, 5, 6)
    assert soc_npcs.patrol_cells(soc_npcs.PATROL_CLOCKWISE, box) == [
        (2, 3),
        (5, 3),
        (5, 6),
        (2, 6),
    ]
    assert soc_npcs.patrol_cells(soc_npcs.PATROL_ANTICLOCKWISE, box) == [
        (2, 3),
        (2, 6),
        (5, 6),
        (5, 3),
    ]
    assert soc_npcs.patrol_cells(soc_npcs.PATROL_ROW, (2, 3, 5, 3)) == [(2, 3), (5, 3)]
    template = {
        "x": 0,
        "y": 0,
        "width": 16,
        "height": 16,
        "properties": [
            {"name": "entity_id", "type": "int", "value": 0},
            {"name": "object_id", "type": "int", "value": 0},
            {"name": "object_type", "type": "int", "value": soc_npcs.OBJ_MOVE_AREA},
        ],
    }
    route = soc_npcs.patrol_route(template, 9, 201, soc_npcs.PATROL_ROW, (2, 3, 5, 3))
    props = {p["name"]: p["value"] for p in route["properties"]}
    assert props == {
        "entity_id": 9,
        "object_id": 201,
        "object_type": soc_npcs.OBJ_POLYLINE,
        "is_loop": True,
    }
    assert (route["x"], route["y"]) == (
        2 * 16 + 8,
        3 * 16 + 8,
    )  # the first corner's centre
    assert route["polyline"] == [{"x": 0, "y": 0}, {"x": 48, "y": 0}]
    # a ring is closed: FF1 PR turns back at the end of an open line
    ring = soc_npcs.patrol_route(template, 9, 201, soc_npcs.PATROL_CLOCKWISE, box)
    corners = [(p["x"] / 16, p["y"] / 16) for p in ring["polygon"]]
    assert (
        corners == [(0, 0), (3, 0), (3, 3), (0, 3), (0, 0)] and "polyline" not in ring
    )


def test_a_walker_keeps_its_speed_and_its_start_cell() -> None:
    import soc_npcs

    # the original's step and rest: from FF1 PR's speed ids where one fits, else scaled (pace)
    speeds = (1, 2, 3, 4, 5, 6)
    assert [soc_npcs.wander(s)["move_speed_id"] for s in speeds] == [1, 4, 2, 1, 1, 1]
    assert [soc_npcs.walk_pace(s) for s in speeds] == [
        (6, 1.8),
        (1, 1.2),
        (1, 0.6),
        (1, 0.3),
        (0.5, 0.15),
        (0.25, 0.075),
    ]
    template = {
        "properties": [
            {"name": "entity_id", "value": 0},
            {"name": "object_id", "value": 0},
        ]
    }
    area = soc_npcs.move_area(template, 13, 17, 9, 200, (12, 17, 12, 21))
    cell = 16
    assert (area["x"], area["y"], area["width"], area["height"]) == (
        12 * cell,
        17 * cell,
        2 * cell,
        5 * cell,
    )


def test_nobody_wanders_onto_a_door_or_the_stairs() -> None:
    import soc_npcs

    gba = {
        "width": 3,
        "tiles": [1, 2, 15, 16, 37, 40],  # 2 and 15: a stairs and a door tile
        "triggers": [
            {"x": 1, "y": 1, "kind": "next_floor"},  # hidden: drawn as floor
            {"x": 2, "y": 1, "kind": "event"},
        ],
    }
    assert soc_npcs.closed_cells(gba) == [[1, 0], [1, 1], [2, 0]]


def test_a_world_s_shut_ground_is_listed_where_somebody_could_step_onto_it() -> None:
    import soc_npcs

    shut, one_side = 15, 1
    row = [0, one_side, shut, shut, shut, shut]  # the last lies beside the first
    gba = {"width": 6, "height": 1, "collision": row}
    assert soc_npcs.shut_cells(gba) == [[2, 0], [5, 0]]
    river = gba | {"canoe": [(1, 0)]}
    assert soc_npcs.shut_cells(river) == [[1, 0], [5, 0]]


def test_a_mended_tile_changes_the_picture_alone_and_only_on_its_own_rom() -> None:
    (x, y), (theirs, ours) = next(iter(soc_mends.TILE_MENDS[0xD2].items()))
    width, cell = x + 1, y * (x + 1) + x
    size = width * 60
    tiles = [0] * size
    for (cx, cy), (was, _) in soc_mends.TILE_MENDS[0xD2].items():
        tiles[cy * width + cx] = was
    floor = {"id": 0xD2, "width": width, "tiles": tiles, "terrain": [3] * size}
    floor["layers"] = [{"tiles": list(tiles)}, {"tiles": [t + 512 for t in tiles]}]
    got = soc_mends.with_mended_tiles(floor)
    assert got["tiles"][cell] == got["layers"][0]["tiles"][cell] == ours
    assert got["layers"][1]["tiles"][cell] == ours + 512
    assert got["terrain"] == floor["terrain"] and floor["tiles"][cell] == theirs
    with pytest.raises(ValueError, match="not the ROM"):
        soc_mends.with_mended_tiles(got)


def test_the_small_worlds_are_drawn_from_ff1_prs_world_cut_to_dos_size() -> None:
    import soc_floor
    import soc_tilesets

    assert soc_tilesets.SOURCES[0].group == "map_10010" and soc_tilesets.SOURCES[0].crop
    # FF1 PR's world is one row and column larger, aligned at the top left
    pr = {
        "width": 3,
        "height": 3,
        "layers": [
            {"name": "G", "layers": [{"width": 3, "height": 3, "data": list(range(9))}]}
        ],
    }
    cut = soc_tilesets.cropped(pr, 2, 2)
    layer = cut["layers"][0]["layers"][0]
    assert (layer["data"], layer["width"], cut["height"]) == ([0, 1, 3, 4], 2, 2)
    assert pr["layers"][0]["layers"][0]["data"] == list(range(9))
    # the world keeps no collision layer: the floor gets one open layer of its size
    open_layer = soc_floor.open_layer("GroundCollision", {"width": 2, "height": 3})
    assert open_layer["data"] == [0] * 6 and open_layer["width"] == 2


def test_a_pr_map_that_stands_lower_is_learned_from_the_rows_both_have(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import soc_floor
    import soc_tilesets

    # one column: the PR map holds the GBA's rows 5, 6, 7 one row down, under a row of its own
    tilemap = pr_tilemap(stacked([90, 50, 60, 70]), w=1, h=4)
    collision = pr_collision([9, 0, 1, 2], [9, 0, 1, 2], 1, 4)
    monkeypatch.setattr(soc_floor, "pr_layers", lambda _: (tilemap, collision, {}))
    source = soc_tilesets.TileSource("map_1", (), lower=(("Map_1", 1),))
    floor = {"id": 1, "width": 1, "height": 4}
    floor |= {"tiles": [5, 6, 7, 8], "collision": [0, 1, 2, 3]}
    table = soc_floor.learn([soc_tilesets.paired(Path(), source, "Map_1", floor)])
    assert {t: s[0] for t, s in table.stacks.items()} == {5: 50, 6: 60, 7: 70}
    assert (table.stacks[6][4], floor["height"]) == (1, 4)


def test_a_small_worlds_bridge_stands_whole() -> None:
    import soc_world

    # ground, then the base world's broken bridge; the whole one is drawn three tiles before it
    stacks = {352: (1409, 1637, 0), 370: (19, 1703, 0), 166: (647, 663, 0)}
    assert soc_world.with_whole_bridge(stacks) == {
        352: (1409, 1634, 0),
        370: (19, 1700, 0),
        166: (647, 663, 0),
    }


def test_a_small_worlds_channel_shows_the_moving_sea() -> None:
    import soc_world

    stacks = {57: (202, 218, 0), 59: (0, 220, 0), 166: (647, 663, 0)}
    assert soc_world.with_moving_sea(stacks) == {**stacks, 57: (0, 218, 0)}


def test_a_small_worlds_waterfall_gets_ff1_prs_effect(tmp_path: Path) -> None:
    import soc_world

    def effect(object_id: int) -> dict:
        ids = {"entity_id": object_id, "asset_id": soc_world.WATERFALL_EFFECT}
        props = [{"name": k, "value": v} for k, v in ids.items()]
        return {"id": object_id, "gid": 1000, "x": 752, "y": 352, "properties": props}

    upper = {"name": "UpperObject", "objects": [effect(261)]}
    (tmp_path / "entity_default.json").write_text(
        json.dumps({"layers": [upper]}), encoding="utf-8"
    )
    # river above and below a waterfall of two cells, in the middle column
    gba = {"id": 0x95, "width": 3, "terrain": [2, 9, 2, 2, 10, 2, 2, 10, 2, 2, 9, 2]}
    own = {"layers": [{"name": "UpperObject", "objects": [{"id": 4}]}]}
    sets = {"ev": {"layers": [{"name": "UpperObject", "objects": [{"id": 7}]}]}}
    out = soc_world.with_waterfalls(own, gba, tmp_path, sets)
    fall = {**effect(8), "x": 16, "y": 48}
    assert out["layers"][0]["objects"] == [{"id": 4}, fall]
    with pytest.raises(ValueError, match="2 cells tall"):
        soc_world.waterfall_tops({**gba, "terrain": [10] * 3 + [2] * 9})


def test_a_fortress_floors_torches_get_ff1_prs_flames() -> None:
    import soc_effects

    # a torch at (1, 1); a wide one at (2, 0)-(3, 0); half a wide one at the end of a row is none
    tiles = [0, 0, 0xEB, 0xFF, 0, 0x37, 0, 0xEB, 0xFF, 0, 0, 0]
    gba = {"width": 4, "tiles": tiles}
    places = soc_effects.torch_places(gba, soc_effects.FLYING_FORTRESS)
    assert places == [
        ("BottomObject", 16, 33),
        ("UpperObject", 16, 33),
        ("BottomObject", 40, 17),
    ]
    assert soc_effects.torch_places(gba, 9) == []


def test_a_copied_floor_takes_every_picture_from_ff1_prs_own_map(monkeypatch) -> None:
    import soc_effects

    def tilemap(ground: int, ceil: int) -> dict:
        names = (("GroundLayer", ground), ("CeilLayer", ceil), ("Other", ground))
        return {"layers": [{"name": n, "data": [v]} for n, v in names]}

    monkeypatch.setattr(soc_effects, "_asset", lambda *_: tilemap(0, 676))
    built = soc_effects.with_twins_pictures(None, 0x7E, tilemap(676, 1))
    assert [lay["data"] for lay in built["layers"]] == [[0], [676], [676]]
    assert soc_effects.with_twins_pictures(None, 0x7F, tilemap(5, 1)) == tilemap(5, 1)


def test_a_small_worlds_collision_leaves_blocking_to_the_vehicle_layers() -> None:
    import soc_world

    gba = {"collision": [15, 0, 2]}
    col = {"layers": [{"name": "UpperCollision", "data": [1, 0, 3]}]}
    # the all-sides block goes (its attribute blocks it), a one-edge cell keeps its value
    assert soc_world.open_blocked(col, gba)["layers"][0]["data"] == [0, 0, 3]


def test_the_oasis_plays_ff1_prs_airship_scene_and_comes_back_to_the_palm() -> None:
    import soc_events
    import soc_world

    m = soc_events.mnemonic
    palm = {
        "Mnemonics": [
            m("Nop", label="Main"),
            m("Branch", (620, 1, 3), (soc_events.SCENARIO_FLAG,)),
            m("Exit"),
            m("PauseBGM"),
            m("Call", (9,)),
            m("Msg", strings=("MSG_X",)),
            m("SetFlag", (681,), (soc_events.SCENARIO_FLAG,)),
            m("SetFlag", (621,), (soc_events.SCENARIO_FLAG,)),
            m("Exit"),
            m("Nop", label="seg_puppet0"),
            m("Return"),
        ]
    }
    scripts = {"sc_soc_ev_23d1_95_n01": palm, "other": {"Mnemonics": [m("Exit")]}}
    assert soc_world.send_to_scene(scripts, 621, 899, "sc_soc_airship_95_1") == [
        "sc_soc_ev_23d1_95_n01"
    ]
    ms = palm["Mnemonics"]
    # written in place: nothing after it moves, so Calls and segments still point right
    assert len(ms) == 11 and ms[9]["label"] == "seg_puppet0"
    assert [x["mnemonic"] for x in ms[:9]] == [
        "Nop", "Branch", "Exit", "SetFlag", "ChangeMap", "Nop", "Nop", "Nop", "Exit",
    ]  # fmt: skip
    assert ms[3]["operands"]["iValues"][0] == 621
    assert ms[4]["operands"]["iValues"][:2] == [899, 1]
    assert ms[4]["operands"]["sValues"][0] == "sc_soc_airship_95_1"
    # FF1 PR's own scene (Map_20180): its trips to the world become the next part, then the palm
    part1 = {
        "Mnemonics": [m("StopBGM"), m("ChangeMap", (1, 1), ("sc_e_0025_2",)), m("Exit")]
    }
    part1["Mnemonics"][0]["operands"]["rValues"][0] = 1.05
    part3 = {
        "Mnemonics": [
            m("MsgFunfare", (0, 0, 84)),
            m("Call", (5,)),
            m("FadeOut"),
            m("ChangeMap", (1, 102), ("sc_e_0025_4",)),
            m("Exit"),
            m("Nop", label="regroup"),
            m("SetPuppet", (0, -1001, 7)),
        ]
    }
    scene = soc_world.airship_scene(part1, part3, 899, 0x95, 929, 7, "K_SHIP")
    assert sorted(scene) == ["sc_soc_airship_95_1", "sc_soc_airship_95_3"]
    stop, to3 = (x["operands"] for x in scene["sc_soc_airship_95_1"]["Mnemonics"][:2])
    assert to3["iValues"][:2] == [899, 1] and to3["sValues"][0] == "sc_soc_airship_95_3"
    after = scene["sc_soc_airship_95_3"]["Mnemonics"]
    assert after[0]["operands"]["sValues"][0] == "K_SHIP"  # the event's own line
    back = after[5]["operands"]
    assert back["iValues"][:2] == [929, 7] and back["sValues"][0] == ""
    # Dawn of Souls pauses the map's music for the scene and brings it back before the last fade
    assert (stop["iValues"][:2], stop["rValues"][0]) == ([0, 1], 1.05)
    assert [(x["mnemonic"], x["operands"]["iValues"][:2]) for x in after[1:5]] == [
        ("PauseBGM", [0, 1]), ("Call", [7, 0]), ("PauseBGM", [0, 0]), ("FadeOut", [0, 0]),
    ]  # fmt: skip
    assert after[7]["label"] == "regroup"
    assert after[8]["operands"]["iValues"][2] == 9
    assert (
        part1["Mnemonics"][1]["operands"]["iValues"][0] == 1
    )  # the game's copy untouched
    # the palm: talked to from each open side, facing it; below comes first
    gba = {"width": 3, "height": 3, "collision": [15, 15, 15, 0, 15, 15, 15, 0, 15]}
    sides = list(soc_world.stand_cells(gba, (1, 1)).items())
    assert sides == [((1, 2), "up"), ((0, 1), "right")]


def test_a_small_world_is_laid_out_as_ff1_prs_world_with_its_ship_on_sea(
    tmp_path: Path,
) -> None:
    import soc_flags
    import soc_world

    # a 3 x 2 world: sea, dock, rock / land, sea (the berth), mountain
    gba = {
        "id": 0x95,
        "map_type": 0,
        "width": 3,
        "height": 2,
        "terrain": [15, 0, 2, 2, 15, 18],
        "collision": [15, 0, 15, 0, 15, 15],
        "init_commands": [
            {"op": "add_npc", "sprite": 164, "x": 1, "y": 1},
            {"op": "check_flag", "flag": 1, "bank": "soul_of_chaos"},
            {"op": "add_npc", "sprite": 172, "x": 0, "y": 1},
        ],
    }
    assert soc_world.attributes(gba) == [16, 1, 19, 3, 16, 19]
    world = tmp_path / soc_world.WORLD_GROUP / soc_world.WORLD_RES
    world.mkdir(parents=True)
    header = {"name": "AttributeGroup", "type": "group"}
    layer = {"name": "UpperAttribute", "width": 256, "height": 256, "data": [0]}
    (world / "attribute.json").write_text(
        json.dumps({**header, "layers": [layer]}), encoding="utf-8"
    )
    vehicle_layers = [{"name": f"Transportation0{n}", "data": []} for n in range(1, 5)]
    (world / "transportation.json").write_text(
        json.dumps({"name": "TransportationGroup", "layers": vehicle_layers}),
        encoding="utf-8",
    )
    master = tmp_path / soc_world.MASTER
    master.mkdir(parents=True)
    # group 1 walks 1, 3 and 19 here; 4 (the ship) sails 16 only
    passes = {1: {1, 3, 19}, 2: set(), 3: {1, 3, 16, 19}, 4: {16}}
    rows = ["id," + ",".join(f"type{n}" for n in range(1, 33))]
    rows += [
        f"{g}," + ",".join("1" if n in ok else "0" for n in range(1, 33))
        for g, ok in passes.items()
    ]
    (master / "transportation_group.csv").write_text("\n".join(rows), encoding="utf-8")
    walk = {"name": "GroundCollision", "data": [0] * 6}
    objects = {"name": "GroundObject", "objects": []}
    layers, sets = soc_world.lay_out(
        tmp_path,
        gba,
        {"collision": {"layers": [walk]}, "entity_default": {"layers": [objects]}},
        {"ev": {"layers": [{"name": "GroundObject", "objects": []}]}},
    )
    assert layers["collision"]["layers"][0]["name"] == "UpperCollision"
    assert layers["entity_default"]["layers"][0]["name"] == "UpperObject"
    assert sets is not None and sets["ev"]["layers"][0]["name"] == "UpperObject"
    attr = layers["attribute"]["layers"][0]
    assert (attr["name"], attr["width"], attr["height"]) == ("UpperAttribute", 3, 2)
    foot, _, _, ship = layers["transportation"]["layers"]
    assert foot["data"] == [1, 0, 0, 0, 1, 0] and ship["data"] == [0, 1, 1, 1, 0, 1]
    entry = soc_world.plugin_entry(929, gba)
    assert entry == {
        "map": 929,
        "width": 3,
        "height": 2,
        "ship": [1, 1],
        "airship": [0, 1],
        "airship_flag": soc_flags.SOC_FIRST + 1,
    }
    assert soc_world.check(gba, entry) == []
    assert soc_world.check(gba, {**entry, "ship": [1, 0]})  # a dock is not sea


def test_the_canoe_world_is_crossed_only_by_canoe_as_on_dawn_of_souls() -> None:
    import soc_world

    # 0xC6 in small: land, river, land, with sky (15) and a blocked bank around; the stairs on the right
    gba = {
        "id": 0xC6,
        "map_type": 0,
        "width": 5,
        "height": 3,
        "terrain": [15] * 5 + [3, 9, 9, 3, 2] + [15] * 5,
        "collision": [15] * 5 + [0, 15, 15, 0, 15] + [15] * 5,
    }
    assert soc_world.is_world_floor(gba) and not soc_world.is_small_world(gba)
    # FF1 PR 1.2.1.0's groups: on foot passes grass 4 and land 7, the canoe the river 10 only
    foot = [1 if a in {4, 7} else 0 for a in range(1, 33)]
    canoe = [1 if a == 10 else 0 for a in range(1, 33)]
    groups = {1: foot, 2: canoe, 3: [1] * 32, 4: [0] * 32}
    start, stairs = (0, 1), (3, 1)
    for owned in (False, True):
        pr = soc_world.reach_pr(gba, groups, start, owned)
        assert pr == soc_world.reach_original(gba, start, owned)
        assert (stairs in pr) is owned
    assert soc_world.canoe_cells(gba, groups) == {6, 7}  # the river, no other cell


@pytest.mark.parametrize(
    ("terrain", "is_ship_door"),
    [
        ([15, 15, 15, 15], True),  # door and the cell below it on the sea: Lifespring
        (
            [15, 15, 15, 9],
            False,
        ),  # river below: the canoe, which FF1 PR lets in on its own
        ([19, 15, 15, 3], False),  # a door on land
    ],
)
def test_world_doors_on_the_sea_are_ship_doors(
    terrain: list[int], is_ship_door: bool
) -> None:
    import soc_flags
    import soc_world

    world = {"width": 2, "height": 2, "terrain": terrain}
    entry = soc_world.ship_door(world, (1, 0), (1, 1), 902, 1, (3, 4), 902)
    if not is_ship_door:
        assert entry is None
        return
    assert entry == {
        "world": 1,
        "width": 3,
        "height": 4,
        "door": [1, 0],
        "arrival": [1, 1],
        "map": 902,
        "point": 1,
        "parked_flag": soc_flags.SHIP_PARKED,
        "world_point": 902,
    }


def test_small_world_land_has_ff1_prs_attribute_for_its_class() -> None:
    """Each walkable Dawn of Souls class gets the attribute FF1 PR's own world gives it, so only the forest
    hides the party's legs (FF1 PR's forest-foot attributes 7 and 9); every land cell had 7, so the party waded
    through the sand on 929."""
    import soc_world

    classes = [
        3,
        6,
        14,
        13,
        12,
        2,
        11,
    ]  # airship fields, forest, desert, marsh, swamp, fields, other
    gba = {"terrain": classes, "collision": [0] * len(classes)}
    got = soc_world.attributes(gba)
    assert got == [4, 7, 15, 14, 13, 3, 3]
    forest_foot = {7, 9}
    assert [a in forest_foot for a in got] == [c == 6 for c in classes]


def test_a_small_worlds_bridge_is_walked_over_and_sailed_under() -> None:
    """A bridge's middle, walked, and its two ends, which nobody on foot can stand on."""
    import soc_world

    gba = {"terrain": [15, 17, 17, 17, 15], "collision": [15, 15, 0, 15, 15]}
    assert soc_world.attributes(gba) == [16, 16, 18, 16, 16]


def test_a_small_worlds_bridge_hides_the_ship(tmp_path: Path) -> None:
    """FF1 PR's own deck, in front of the ship alone, laid over the bridge's 3 x 3 cells."""
    import soc_world

    def deck(object_id: int) -> dict:
        ids = {"entity_id": object_id, "asset_id": soc_world.DECK_OBJECT, "front": True}
        props = [{"name": k, "value": v} for k, v in ids.items()]
        return {"id": object_id, "gid": 1001, "x": 2304, "y": 2352, "properties": props}

    sets = {"layers": [{"name": "UpperObject", "objects": [deck(276)]}]}
    (tmp_path / soc_world.DECK_FROM).write_text(json.dumps(sets), encoding="utf-8")
    sea = [15] * 5
    gba = {"id": 0xD3, "width": 5, "terrain": [*sea, 15, 17, 17, 17, 15, *sea]}
    own = {"layers": [{"name": "UpperObject", "objects": [{"id": 4}]}]}
    out = soc_world.with_bridge_decks(own, gba, tmp_path, None)
    assert out["layers"][0]["objects"] == [{"id": 4}, {**deck(5), "x": 16, "y": 48}]
    assert (
        soc_world.with_bridge_decks(own, {**gba, "terrain": sea * 3}, tmp_path, None)
        == own
    )
    with pytest.raises(ValueError, match="3 cells wide"):
        soc_world.bridge_tops({**gba, "terrain": [*sea, 15, 17, 17, 15, 15, *sea]})


def test_event_sounds_play_pr_effects() -> None:
    import soc_npcs

    se = soc_npcs.sound({"op": "music", "mode": 0, "id": 0x92})
    assert se is not None and se[0]["mnemonic"] == "PlaySE"
    # the giant's cry, its sound kept in no slot (-1: nothing waits for it)
    assert se[0]["operands"]["iValues"][:3] == [115, 1, -1]
    assert (
        soc_npcs.sound({"op": "music", "mode": 1, "id": 0x92}) is None
    )  # music, not an effect
    assert soc_npcs.sound({"op": "music", "mode": 0, "id": 0x15}) is None  # no PR match
    # the key item jingle over the map's music, which fades for it and comes back after
    names = [
        m["mnemonic"]
        for mode, sid in ((5, 4), (0, 0x21), (4, 4))
        for m in soc_npcs.sound({"op": "music", "mode": mode, "id": sid}) or []
    ]
    # FF1 PR's own pair (sc_e_0035): PauseBGM 0 1 ... PauseBGM 0 0 resumes; ReplayBgm restarts the song
    assert names == ["PauseBGM", "PlayBGM", "SyncBGM", "StopBGM", "PauseBGM"]
    resume = soc_npcs.sound({"op": "music", "mode": 4, "id": 4}) or []
    assert resume[0]["operands"]["iValues"][:2] == [0, 0]
    # an event that never brings the music back (the exit warp) stops it instead of pausing it
    stop = soc_npcs.sound({"op": "music", "mode": 5, "id": 10}, resumes=False)
    assert [m["mnemonic"] for m in stop or []] == ["StopBGM"]


def test_the_cloud_sea_opens_on_the_sky() -> None:
    import soc_dungeon

    gba = {"id": 0xC6, "width": 3, "height": 1, "tiles": [0, 5, 0]}
    tilemap = {
        "nextlayerid": 7,
        "layers": [
            {
                "name": "TileGroup",
                "layers": [{"name": "GroundLayer", "data": [9, 9, 9]}],
            }
        ],
    }
    sky = {
        "type": "imagelayer",
        "name": soc_dungeon.SKY_LAYER,
        "image": "sky.png",
        "id": 1,
    }
    soc_dungeon.open_sky(tilemap, gba, 0, sky)
    assert tilemap["layers"][1]["layers"][0]["data"] == [
        0,
        9,
        0,
    ]  # clouds emptied, land kept
    assert (
        tilemap["layers"][0]["name"] == soc_dungeon.SKY_LAYER
    )  # the sky under the tiles
    assert tilemap["layers"][0]["id"] == 7


def test_a_small_worlds_river_is_told_from_its_sea() -> None:
    """Rivers and their banks green, the sea clear and paler by the land, a mouth fading the way to the sea."""
    import soc_water

    # land, a river that runs right, open sea that goes on at the other edge, where the land is again
    gba = {"width": 24, "height": 1, "terrain": [2, 9, 9, *[15] * 21]}
    picture = soc_water.picture(gba)
    assert picture.size == (48, 2)
    got = [picture.getpixel((x, 0)) for x in range(48)]
    # the land has the sea on its other side: green on the river's alone
    assert got[:4] == [(0, 0, 0, soc_water.SHELF[0]), *[soc_water.RIVER] * 3]
    assert got[4:6] == [
        (255, soc_water.INNER, 128, 255),
        (255, soc_water.OUTER, 128, 255),
    ]
    sea = got[6:46:2]
    assert {c[:3] for c in sea} == {(0, 0, 0)}
    pale = [c[3] for c in sea]
    assert pale[:10] == sorted(pale[:10], reverse=True)
    assert (pale[0], min(pale), pale[-1]) == (soc_water.SHELF[3], 0, soc_water.SHELF[2])
    # as the shader reads it: the small world in the bottom left corner, on past its right edge, above its top and,
    # before its first cell, at the far end; half a cell to the right, as FF1 PR's own
    read = soc_water.as_read(picture)
    assert read.size == (1024, 1024)
    for start in (0, 24 * 4, 1024 - 24 * 4):
        for row in (1022, 1018):
            line = [read.getpixel((start + x, row))[1] for x in range(5, 18)]
            assert line[:4] == [255] * 4  # from the land's river side to the mouth
            assert line[4:] == sorted(line[4:], reverse=True) and line[-1] == 0
    # a world of near half the big one's width: the lap before 0 is whole, as the one at 0 is
    wide = Image.new("RGBA", (240, 2))
    wide.putdata([(x, 0, 0, 255) for x in range(240)] * 2)
    read = soc_water.as_read(wide)
    shift = 1024 - 480
    for x in range(8, 472, 8):
        assert read.getpixel((x, 1022)) == read.getpixel((shift + x, 1022)), x


def test_the_cloud_sea_repeats_across_ff1_prs_wider_view(tmp_path: Path) -> None:
    import soc_sky
    from PIL import Image
    from soc_modwriter import ModWriter

    gba = tmp_path / "gba"
    (gba / "sky").mkdir(parents=True)
    (gba / "sky" / "clouds.json").write_text(
        json.dumps({"layer_px_per_second": 7.5}), encoding="utf-8"
    )
    Image.new("RGB", (256, 256)).save(gba / "sky" / "clouds_sunset.png")
    names = ("width", "height", "h_center_width", "v_center_height", "h_speed")
    base = {"properties": [{"name": n, "value": 0} for n in names]}
    layer = soc_sky.cloud_layer(ModWriter(tmp_path / "mod"), gba, 0xC6, base)
    got = {p["name"]: p["value"] for p in layer["properties"]}
    # the picture is the repeating slice, the layer as wide as FF1 PR's own Flying Fortress sky
    assert (got["h_center_width"], got["v_center_height"]) == (256, 256)
    assert (got["width"], got["height"]) == (soc_sky.FAR_COVER, soc_sky.FAR_COVER)
    assert got["width"] >= 320 and got["height"] >= 180  # FF1 PR's view in game pixels


def test_a_fiend_turns_to_stone() -> None:
    import soc_statues
    from PIL import Image

    # an atlas 4 wide, 2 high: a red frame at x 0-1 and a blue one at x 2-3 (Unity's rect, y up)
    atlas = Image.new("RGBA", (4, 2), (0, 0, 0, 0))
    for x in range(2):
        for y in range(2):
            atlas.putpixel((x, y), (255, 0, 0, 255))
            atlas.putpixel((x + 2, y), (0, 0, 255, 128))
    blue = soc_statues.frame(atlas, (2, 0, 2, 2))
    assert blue.getpixel((0, 0)) == (0, 0, 255, 128)
    grey = soc_statues.stone(blue).getpixel((0, 0))
    assert (
        abs(grey[0] - grey[1]) <= 4 and abs(grey[1] - grey[2]) <= 4
    )  # grey: no hue left
    assert grey[3] == 128  # alpha kept
    assert soc_statues.statue_name("mo_ff1_n046_c00") == "mo_ff1_n146_c00"


def test_a_chosen_place_and_hand_pairs_override_the_look_match(monkeypatch) -> None:
    import numpy as np
    import soc_floor
    import soc_newtiles

    img = np.zeros((8, 8, 3), dtype=np.float32)
    looks = {5: (img, 0)}  # one new tile, walkable
    monkeypatch.setattr(soc_newtiles, "atlas", lambda *_: None)
    monkeypatch.setattr(soc_newtiles, "tile_looks", lambda *_: looks)
    monkeypatch.setitem(soc_newtiles.PLACE, 99, 7)
    monkeypatch.setitem(soc_newtiles.HAND, 99, {5: 2})
    table = soc_floor.TileTable(stacks={}, schema=None, by_collision={})  # type: ignore[arg-type]

    def cand(key: int, kind: int) -> soc_newtiles.Candidates:
        # tile 1 looks exactly like the new tile; tile 2 does not
        images = np.stack([img, img + 1.0])
        return soc_newtiles.Candidates(
            key, kind, images, [0, 0], [(10,), (20,)], table, [1, 2]
        )

    gba = {"tileset": "tilesets/99.json", "map_type": 1, "tiles": [5, 5]}
    near = soc_newtiles.nearest(gba, None, [cand(3, 1), cand(7, 2)])  # type: ignore[arg-type]
    assert (
        near.source == 7
    )  # the chosen place, though another of the floor's type exists
    assert near.table.stacks[5] == (20,)  # the hand pair, though tile 1 looks closer


def test_a_flooded_copy_takes_all_but_its_water_from_the_place_it_copies(
    monkeypatch,
) -> None:
    import soc_floor
    import soc_newtiles as nt

    def place(
        key: int, layers: int, stacks: dict[int, tuple[int, ...]]
    ) -> nt.Candidates:
        schema = soc_floor.Schema(tuple("abc"[:layers]), ("low",))
        table = soc_floor.TileTable(stacks={}, schema=schema, by_collision={})
        return nt.Candidates(
            key,
            1,
            None,
            [],
            list(stacks.values()),
            table,
            list(stacks),  # type: ignore[arg-type]
        )

    monkeypatch.setitem(nt.SAME_TILES, 99, {7: 17})
    monkeypatch.setitem(nt.HAND, 99, {8: 0})
    now = {t: (50, 51, 52, t) for t in (5, 6, 7, 8)}  # 8 is water
    second = place(31, 2, {5: (2, 1, 0), 6: (3, 1, 0), 17: (4, 0, 0), 8: (9, 9, 0)})
    gba = {"tileset": "tilesets/99.json", "tiles": [5, 6, 7, 8]}
    out = nt.same_stacks(gba, now, place(9, 3, {}), second)
    far = nt.SECOND_FIRST_GID - 1
    # its own collision, the see-through tile kept
    assert out == {
        5: (2 + far, 1, 0, 5),
        6: (3 + far, 1, 0, 6),
        7: (4 + far, 0, 0, 7),
    }


def test_a_floors_colours_are_carried_onto_ff1_prs_repaint() -> None:
    import soc_moods
    from PIL import Image

    red, purple, grey = (200, 40, 40, 255), (120, 50, 180, 255), (120, 120, 120, 255)
    base = Image.new("RGBA", (256, 1024), (0, 0, 0, 0))
    base.paste(red, (16, 0, 32, 16))  # tile 1, a roof
    base.paste(grey, (32, 0, 48, 16))  # tile 2, a stone the variant leaves alone
    variant = base.copy()
    variant.paste(purple, (16, 0, 32, 16))
    light, dark, stone = (230, 90, 80, 255), (110, 40, 35, 255), (140, 138, 130, 255)
    atlas = Image.new("RGBA", (64, 16), (0, 0, 0, 0))
    atlas.paste(light, (16, 0, 32, 8))
    atlas.paste(dark, (16, 8, 32, 15))  # its last row see-through
    atlas.paste(stone, (32, 0, 48, 16))
    out = soc_moods.carry(
        atlas, base, variant, {1: [(1, False)], 2: [(2, False)]}
    ).convert("RGBA")
    for y in (4, 12):
        r, g, b, _ = out.getpixel((24, y))
        assert b > r > g  # the roof turns purple
    assert sum(out.getpixel((24, 4))[:3]) > sum(out.getpixel((24, 12))[:3])  # shaded
    assert out.getpixel((24, 15))[3] == 0
    assert out.getpixel((40, 8)) == stone


def test_a_recoloured_tile_is_drawn_as_the_main_games_own(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import soc_moods
    from PIL import Image

    base = Image.new("RGBA", (256, 1024), (0, 0, 0, 0))
    base.paste((200, 40, 40, 255), (16, 0, 48, 16))  # tiles 1 and 2
    variant = base.copy()
    variant.paste((120, 50, 180, 255), (16, 0, 48, 16))
    variant.putpixel((40, 8), (9, 9, 9, 255))  # tile 2 is drawn anew
    (tmp_path / "tilesets").mkdir()
    base.save(tmp_path / "tilesets" / "5.png")
    variant.save(tmp_path / "tilesets" / "60.png")
    monkeypatch.setattr(soc_moods, "MADE_FROM", {60: 5})
    schema = soc_floor.Schema(("BottomLayer",), ("GroundCollision",))
    looked = soc_floor.TileTable(schema=schema, stacks={1: (70, 1), 2: (71, 1)})
    main = soc_floor.TileTable(schema=schema, stacks={1: (2, 0), 2: (3, 0)})
    assert soc_moods.by_number(looked, main, 60, tmp_path) == [1]
    assert looked.stacks == {1: (2, 1), 2: (71, 1)}  # the collision stays its own
    assert soc_moods.by_number(looked, main, 61, tmp_path) == []


def test_what_a_cell_of_the_atlas_paints() -> None:
    import soc_moods

    layers = [("BottomLayer", [2, 3]), ("UpperLayer", [5, 1])]  # gid = cell + 1
    uses = soc_moods.uses_of(
        layers,
        tiles=[7, 8],
        learned={9: (4, 1), 6: (2, 1)},
        names=("BottomLayer", "UpperLayer"),
        first_gid=1,
        cells=8,
        columns=8,
        animations=[(2, [2, 6])],
    )
    assert uses[1] == [(7, False)]  # the floor's own use, not the main game's of tile 6
    assert uses[4] == [(7, True)]
    assert uses[2] == [(8, True)]  # nothing above it: both pictures of its tile in one
    assert uses[3] == [(9, True)]
    assert uses[6] == uses[2]  # a frame of its animation


def _pond(gba_new: tuple[int, int, int]) -> dict[str, Any]:
    """A floor of six cells: a bed under open water, two under a bank's half dry mask, a stone
    under water and dry; with its atlas, a spoiled recolour of it and the
    original's two sheets (tile 1 the water, tile 3 the bank's, ``gba_new`` in the second)."""
    import numpy as np

    atlas = np.zeros((16, 16 * 8, 4), np.uint8)
    atlas[..., 3] = 255
    colours = {1: (110, 140, 152), 2: (0, 0, 255), 4: (90, 80, 70), 5: (110, 140, 152)}
    for cell, colour in colours.items():
        atlas[:, cell * 16 : cell * 16 + 16, :3] = colour
    atlas[8:, 3 * 16 : 4 * 16, 2] = 255  # a bank's mask: its upper half dry
    atlas[:, 6 * 16 : 7 * 16, 2] = 200  # the open mask's second frame
    base = np.full((1024, 256, 4), 255, np.uint8)
    base[512:, :, 3] = 0  # no foregrounds
    base[..., :3] = (106, 193, 255)
    variant = base.copy()
    variant[..., :3] = gba_new
    variant[:16, 48:56] = base[:16, 48:56]  # the left half of tile 3 left alone
    return {
        "own": atlas,
        "picture": np.where(np.arange(4) < 3, np.uint8(77), atlas),
        "base": base,
        "variant": variant,
        "tiles": [1, 3, 3, 1, 9, 9],
        "tilemap": {
            "tilesets": [
                {
                    "firstgid": 1,
                    "tiles": [{"id": 2, "animation": [{"tileid": 2}, {"tileid": 6}]}],
                }
            ],
            "layers": [
                {"name": "BottomLayer", "data": [2, 6, 6, 5, 5, 5]},
                {"name": "BottomWater", "data": [3, 4, 4, 3, 1, 1]},
                {"name": "GroundLayer", "data": [0, 0, 0, 1, 1, 1]},
            ],
        },
    }


def test_a_recoloured_floor_keeps_ff1_prs_own_water() -> None:
    import numpy as np
    import soc_watercolour

    pond = _pond((111, 168, 214))  # greyer and darker, as Whisperwind's lake
    own, out = pond["own"], pond["picture"]
    assert (
        soc_watercolour.keep(out, **{k: v for k, v in pond.items() if k != "picture"})
        == 2
    )

    def cell(sheet: Any, n: int) -> Any:
        return sheet[:, n * 16 : n * 16 + 16]

    for mask in (2, 3, 6):  # the open water's, its frame, the bank's
        assert np.array_equal(cell(out, mask), cell(own, mask))
    # the bed is darker and greyer than Dawn of Souls' water already
    assert np.array_equal(cell(out, 1), cell(own, 1))
    # the shade on the upper half: the recolour stays where the original recolours
    assert (cell(out, 5)[:8, 8:, :3] == 77).all()
    assert np.array_equal(cell(out, 5)[:8, :8], cell(own, 5)[:8, :8])
    assert np.array_equal(cell(out, 5)[8:], cell(own, 5)[8:])
    # mostly drawn dry: a picture like any other
    assert (cell(out, 4)[..., :3] == 77).all()
    # the commonest water is a bank's: the open water is where the mask is full
    assert soc_watercolour.open_water(pond["tilemap"], pond["tiles"], {3}) == (1, 2)


@pytest.mark.parametrize(
    ("bed", "old", "new", "moves"),  # moves: light, red to green, yellow to blue
    [
        # already darker and greyer than the new water: Whisperwind's lake
        ((110, 140, 152), (106, 193, 255), (111, 168, 214), (False, False, False)),
        # dark but not blue: the cursed village's river turns blue, not purple
        ((60, 75, 69), (114, 189, 192), (53, 98, 130), (False, True, True)),
        ((160, 200, 200), (114, 189, 192), (53, 98, 130), (True, True, True)),
        ((54, 96, 118), (85, 168, 252), (85, 168, 252), (False, False, False)),
    ],
)
def test_a_waters_bed_only_comes_nearer_to_dawn_of_souls(
    bed: tuple[int, ...],
    old: tuple[int, ...],
    new: tuple[int, ...],
    moves: tuple[bool, ...],
) -> None:
    import numpy as np
    import soc_watercolour
    from soc_lab import to_lab

    was, before, to = (to_lab(np.array(c)) for c in (bed, old, new))
    now = was + soc_watercolour.nearer(was, before, to)
    assert tuple(abs(now - to) < abs(was - to) - 0.1) == moves
    assert (abs(now - to) <= abs(was - to)).all()


def test_lifesprings_lake_takes_the_open_waters_bed_and_mask() -> None:
    import soc_waterbed

    bank = (302, 897)
    assert soc_waterbed.open_stack("map_20160", bank) == (290, 899)
    assert soc_waterbed.open_stack("map_20110", (559, 401)) == (559, 401)
    assert soc_waterbed.open_stack("map_20160", None) is None


def test_the_shrines_bed_is_laid_by_position() -> None:
    import soc_waterbed

    dark, light, bank, see_through = 744, 739, 555, 1
    tilemap = {
        "width": 4,
        "layers": [
            {
                "name": "TileGroup",
                "layers": [
                    {"name": "BottomLayer", "data": [dark] * 7 + [bank]},
                    {"name": "UpperLayer", "data": [light] * 7 + [bank]},
                ],
            },
            {"name": "BottomWater", "data": [1832] * 6 + [see_through, 1832]},
        ],
    }
    assert soc_waterbed.lay(copy.deepcopy(tilemap), "map_20011") == 0
    assert soc_waterbed.lay(tilemap, "map_30081") == 10
    below, above = (lay["data"] for lay in tilemap["layers"][0]["layers"])
    assert below == [
        743,
        744,
        745,
        743,
        807,
        808,
        dark,
        bank,
    ]  # dry cells and banks stay
    assert above == [738, 739, 740, 738, 802, 803, light, bank]


def test_a_floor_takes_the_haze_most_of_its_places_maps_have(tmp_path: Path) -> None:
    import soc_waterbed

    def tilemap(layer_id: int, whole_screen: bool) -> dict[str, Any]:
        setting = [{"name": "screen_effect", "value": whole_screen}]
        haze = {"name": "NearBGLayer1", "id": layer_id, "properties": setting}
        return {"layers": [haze if whole_screen else haze | {"offsetx": -640}]}

    for i, whole_screen in enumerate((True, True, False)):
        (tmp_path / f"m{i}").mkdir()
        text = json.dumps(tilemap(i, whole_screen))
        (tmp_path / f"m{i}" / "tilemap.json").write_text(text, encoding="utf-8")
    floor = tilemap(9, False)
    soc_waterbed.set_haze(floor, soc_waterbed.usual_haze(tmp_path))
    assert floor == tilemap(9, True)


def test_a_second_place_draws_the_pale_walls() -> None:
    import numpy as np
    import soc_floor
    import soc_newtiles

    white = np.full((8, 8, 3), 0.9, dtype=np.float32)
    green = np.zeros((8, 8, 3), dtype=np.float32)
    green[..., 1] = 0.8
    looks = {1: (white, 15), 2: (green, 0)}
    schema1 = soc_floor.Schema(tiles=("B", "G", "W"), collision=("C",))  # type: ignore[call-arg]
    schema2 = soc_floor.Schema(tiles=("B", "G"), collision=("C1", "C2"))  # type: ignore[call-arg]
    t1 = soc_floor.TileTable(stacks={}, schema=schema1, by_collision={})  # type: ignore[arg-type]
    t2 = soc_floor.TileTable(stacks={}, schema=schema2, by_collision={})  # type: ignore[arg-type]
    first = soc_newtiles.Candidates(
        3,
        2,
        np.stack([green, green]),
        [15, 0],
        [(5, 1, 0, 7), (6, 1, 0, 0)],
        t1,
        [10, 11],
    )
    second = soc_newtiles.Candidates(
        2,
        2,
        np.stack([white, green]),
        [15, 0],
        [(0x80000009, 1, 9, 9), (8, 1, 0, 0)],
        t2,
        [20, 21],
    )
    found = soc_newtiles.match(looks, first)
    out = soc_newtiles.second_stacks(looks, found, first, second)
    assert set(out) == {
        1
    }  # only the pale wall; the green grass stays the first place's
    gid = soc_newtiles.SECOND_FIRST_GID - 1
    # tile ids moved past the second tileset's first gid (flip bit kept, tile 1 kept), padded to
    # the first place's layers, with the first place's collision for a blocked cell
    assert out[1] == (0x80000000 | (9 + gid), 1, 0, 7)


def test_an_outside_second_place_draws_any_tile_it_matches_better() -> None:
    import numpy as np
    import soc_floor
    import soc_newtiles

    sand = np.full((8, 8, 3), 0.5, dtype=np.float32)
    grey = np.full((8, 8, 3), 0.2, dtype=np.float32)
    looks = {1: (sand, 0)}
    table = soc_floor.TileTable(stacks={}, schema=soc_floor.DEFAULT_SCHEMA)
    first = soc_newtiles.Candidates(
        3, 2, np.stack([grey]), [0], [(5, 0, 0, 0, 0, 0)], table, [10]
    )
    kaipo = soc_newtiles.Candidates(57, 2, np.stack([sand]), [0], [(7, 0, 0, 0)], table)
    found = soc_newtiles.match(looks, first)
    assert soc_newtiles.second_stacks(looks, found, first, kaipo) == {}  # not pale
    out = soc_newtiles.second_stacks(looks, found, first, kaipo, pale_only=False)
    assert out[1][0] == 7 + soc_newtiles.SECOND_FIRST_GID - 1


def _atlas(colours: list[tuple[int, int, int, int]], cols: int = 2) -> Any:
    """A PR atlas as UnityPy reads it (upside down) whose tile k, read the game's way, has
    colour k."""
    from PIL import Image

    rows = (len(colours) + cols - 1) // cols
    img = Image.new("RGBA", (cols * 16, rows * 16), (0, 0, 0, 0))
    for k, c in enumerate(colours):
        y, x = divmod(k, cols)
        img.paste(Image.new("RGBA", (16, 16), c), (x * 16, y * 16))
    return img.transpose(Image.FLIP_TOP_BOTTOM)


def test_kaipo_cells_are_read_from_the_turned_over_atlas() -> None:
    import soc_kaipo

    red, blue = (255, 0, 0, 255), (0, 0, 255, 255)
    layers = [
        {"name": "BottomLayer", "data": [2, 3, 2]},
        {"name": "GroundLayer", "data": [0, 0, 0]},
        {"type": "group", "layers": [{"name": "BottomWater", "data": [0, 9, 0]}]},
    ]
    place = soc_kaipo.Place(
        {"width": 3, "height": 1, "layers": layers, "tilesets": [{"image": "t.png"}]},
        _atlas([(0, 0, 0, 0), red, blue, blue]),
    )
    cand = soc_kaipo.candidates(place)
    # the water cell is left out, the repeated stack listed once, its picture the red tile
    assert cand.stacks == [(2, 0, 0, 0)]
    assert cand.images.shape == (1, 8, 8, 3)
    assert cand.images[0, 0, 0].tolist() == [1.0, 0.0, 0.0]


@pytest.mark.parametrize(
    ("reuse", "tiles", "expected"),
    [
        (True, [1], [4]),  # the empty cells do: FF1 PR's pictures stay
        (
            True,
            [1, 2],
            [3, 4],
        ),  # too few: the unused picture's cell first, tile 1 is drawn
        (False, [1, 2], None),
    ],
)
def test_a_floor_drawn_whole_may_take_its_atlas_s_unused_cells(
    monkeypatch: pytest.MonkeyPatch,
    reuse: bool,
    tiles: list[int],
    expected: list[int] | None,
) -> None:
    import soc_recolour

    clear, own_c, red, blue = (0, 0, 0, 0), (9,) * 3 + (255,), (255, 0), (0, 0, 255)
    own = _atlas([clear, own_c, own_c, clear])
    other = _atlas([clear, red + (0, 255), blue + (255,), clear])
    monkeypatch.setattr(soc_recolour, "bundle_atlas", lambda *a: own)
    monkeypatch.setattr(soc_recolour, "put_texture", lambda *a: None)
    data = [2, *(4097 + t for t in tiles)]  # tile 1 of its own is on the map
    tilemap = {
        "tilesets": [{"image": "own.png", "firstgid": 1}],
        "layers": [{"name": "BottomLayer", "data": data}],
    }
    done = soc_recolour.add_second_atlas(
        *(None, None, Path("game"), "g", "g", tilemap, "g", {}, 4097),
        other_atlas=other,
        reuse=reuse,
    )
    assert done == (expected is not None)
    if expected is not None:
        assert tilemap["layers"][0]["data"] == [2, *expected]


def test_a_pasted_tile_lands_where_the_game_reads_its_new_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import soc_recolour
    from PIL import Image

    clear, own_c, red, blue = (
        (0, 0, 0, 0),
        (9, 9, 9, 255),
        (255, 0, 0, 255),
        (0, 0, 255, 255),
    )
    own = _atlas([clear, own_c, own_c, clear])  # tile 3 (gid 4) is free
    other = _atlas([clear, red, blue, clear])
    saved: dict[str, Any] = {}
    monkeypatch.setattr(soc_recolour, "bundle_atlas", lambda *a: own)
    monkeypatch.setattr(
        soc_recolour, "put_texture", lambda *a: saved.update(img=a[-1], name=a[-2])
    )
    first = 4097
    tilemap = {
        "tilesets": [{"image": "own.png", "firstgid": 1}],
        "layers": [
            {"name": "BottomLayer", "data": [first + 2, 2]}
        ],  # Kaipo's tile 2: blue
    }
    assert soc_recolour.add_second_atlas(
        Path("x"),
        None,
        Path("game"),
        "g",
        "g",
        tilemap,
        "other",
        {},
        first,  # type: ignore[arg-type]
        other_atlas=other,
    )
    gid = tilemap["layers"][0]["data"][0]
    assert gid == 4 and tilemap["layers"][0]["data"][1] == 2
    view = saved["img"].transpose(Image.FLIP_TOP_BOTTOM)
    k = gid - 1
    assert view.getpixel(((k % 2) * 16 + 8, (k // 2) * 16 + 8)) == blue
    # a pasted tile's animation comes with it: its other frame (on no layer) is pasted too, and
    # the tileset's entry is renumbered with the tiles
    own = _atlas([clear, own_c, clear, clear])
    monkeypatch.setattr(soc_recolour, "bundle_atlas", lambda *a: own)
    opening = [{"duration": 1, "tileid": first}, {"duration": 1, "tileid": first + 1}]
    tilemap = {
        "tilesets": [
            {
                "image": "own.png",
                "firstgid": 1,
                "tiles": [{"id": first, "animation": opening}],
            }
        ],
        "layers": [{"name": "GroundLayer", "data": [first + 2]}],  # the opened frame
    }
    assert soc_recolour.add_second_atlas(
        Path("x"),
        None,
        Path("game"),
        "g",
        "g",
        tilemap,
        "other",
        {},
        first,  # type: ignore[arg-type]
        other_atlas=other,
    )
    (entry,) = tilemap["tilesets"][0]["tiles"]
    assert tilemap["layers"][0]["data"] == [4]
    assert (entry["id"], [f["tileid"] for f in entry["animation"]]) == (2, [2, 3])
    view = saved["img"].transpose(Image.FLIP_TOP_BOTTOM)
    assert [view.getpixel((k % 2 * 16 + 8, k // 2 * 16 + 8)) for k in (2, 3)] == [
        red,
        blue,
    ]
    # see-through cells the map uses are not free: tile 1 on a layer, tile 2 as a frame (0xA9's
    # walkways start see-through; a chest pasted there took over their animation)
    monkeypatch.setattr(soc_recolour, "bundle_atlas", lambda *a: _atlas([clear] * 4))
    steps = [{"duration": 1, "tileid": 1}, {"duration": 1, "tileid": 2}]
    walkway = {"id": 1, "animation": steps}
    tilemap = {
        "tilesets": [{"image": "own.png", "firstgid": 1, "tiles": [walkway]}],
        "layers": [{"name": "GroundLayer", "data": [2, first + 1]}],
    }
    assert soc_recolour.add_second_atlas(
        Path("x"),
        None,
        Path("game"),
        "g",
        "g",
        tilemap,
        "other",
        {},
        first,  # type: ignore[arg-type]
        other_atlas=other,
    )
    assert tilemap["layers"][0]["data"] == [2, 4]


def test_after_battle_parts_are_listed_for_wipe_outs() -> None:
    from types import SimpleNamespace

    import soc_dungeon
    import soc_events

    m = soc_events.mnemonic
    scripts = {
        "sc_soc_ev_2425_96": {
            "Mnemonics": [
                m("Nop"),
                m("Encount", (1988,), ("sc_soc_ev_2425_96_1",)),
                m("Exit"),
            ]
        },
        "sc_soc_ev_2425_96_1": {"Mnemonics": [m("Nop"), m("FadeIn"), m("Exit")]},
    }
    plan = SimpleNamespace(maps={0x96: SimpleNamespace(thing_scripts=scripts)})
    assert soc_dungeon.after_battle_scripts(plan) == ["sc_soc_ev_2425_96_1"]  # type: ignore[arg-type]


def _flag_export(root: Path) -> Path:
    """A tiny export: a script setting story flag 3 and place flag ScenarioFlag4 133, a chest
    with treasure flag 7, and the tables that name flags."""
    import soc_flags

    script = {
        "Mnemonics": [
            {
                "mnemonic": "SetFlag",
                "operands": {"iValues": [3], "sValues": ["ScenarioFlag1"]},
            },
            {
                "mnemonic": "SetFlag",
                "operands": {"iValues": [133], "sValues": ["ScenarioFlag4"]},
            },
            {
                "mnemonic": "SetFlag",
                "operands": {"iValues": [4], "sValues": ["TreasureFlag3"]},
            },
        ]
    }
    (root / "g").mkdir(parents=True)
    (root / "g" / "sc_x.json").write_text(json.dumps(script), encoding="utf-8")
    chest = {
        "layers": [{"objects": [{"properties": [{"name": "flag_id", "value": 7}]}]}]
    }
    (root / "g" / "entity_default.json").write_text(json.dumps(chest), encoding="utf-8")
    master = root / soc_flags.MASTER
    master.mkdir(parents=True)
    tables = {
        "gps_point.csv": "id,map_flag\n1,902\n",
        "transportation.csv": "id,release_flag\n2,517\n",
        "achievement.csv": "id,type,condition_value\n1,1,48\n2,3,300\n",
        "game_constant_int.csv": "id,key_name,value1\n343,ENDING_FLAG,43\n100,MAX_GIL,999999\n",
        "treasure_box.csv": "id,flag\n1,501\n",
    }
    for name, body in tables.items():
        (master / name).write_text(body, encoding="utf-8")
    return root


def test_the_game_flags_come_from_scripts_chests_tables_and_code(
    tmp_path: Path,
) -> None:
    import soc_flags

    used = soc_flags.game_flags(_flag_export(tmp_path / "export"))
    # ScenarioFlag4 133 is bit 768 + 133; TreasureFlag3 4 is 512 + 4; 27 is set in the game's code
    assert used["scenario"] == {3, 27, 43, 48, 901, 902}
    assert used["treasure"] == {7, 501, 516, 517}


def test_the_flag_check_finds_a_mod_bit_the_game_uses(tmp_path: Path) -> None:
    import soc_flags

    export = _flag_export(tmp_path / "export")
    out = tmp_path / "out"
    (out / "g").mkdir(parents=True)
    # a replaced game file keeps its own flags (not the mod's); a new script names its own
    (out / "g" / "sc_x.json").write_text(
        (export / "g" / "sc_x.json").read_text(encoding="utf-8"), encoding="utf-8"
    )
    mine = {
        "Mnemonics": [
            {
                "mnemonic": "Branch",
                "operands": {"iValues": [21, 1, 4], "sValues": ["ScenarioFlag1"]},
            },
            {
                "mnemonic": "SetFlag",
                "operands": {"iValues": [600], "sValues": ["ScenarioFlag1"]},
            },
        ]
    }
    (out / "g" / "sc_soc.json").write_text(json.dumps(mine), encoding="utf-8")
    game = soc_flags.game_flags(export)
    assert soc_flags.clashes(game, soc_flags.mod_flags(out, export)) == []
    mine["Mnemonics"].append(
        {
            "mnemonic": "SetFlag",
            "operands": {"iValues": [901], "sValues": ["ScenarioFlag1"]},
        }
    )
    (out / "g" / "sc_soc.json").write_text(json.dumps(mine), encoding="utf-8")
    assert soc_flags.clashes(game, soc_flags.mod_flags(out, export)) == [
        "scenario flags the mod names outside its block: [901]"
    ]
    # the plugin's data counts too: a route flag, a chest list (the old layout is left alone)
    (out / "g" / "sc_soc.json").write_text(
        json.dumps({"Mnemonics": []}), encoding="utf-8"
    )
    visits = {
        "route_rolls": [{"flag": 1022}],
        "pool": [{"chest_flags": [517]}],
        "migration": {"x_flag": 901},
    }
    (out / "visits.json").write_text(json.dumps(visits), encoding="utf-8")
    assert soc_flags.clashes(game, soc_flags.mod_flags(out, export)) == [
        "scenario flags the mod names outside its block: [1022]",
        "treasure flags the mod names outside its block: [517]",
    ]


def test_each_chest_has_a_second_flag_of_its_own() -> None:
    import soc_flags

    once = soc_flags.OPENED_FLAGS
    assert set(once) == set(soc_flags.CHEST_FLAGS)
    bits = set(once.values())
    assert len(bits) == len(once) and not bits & set(once)


def test_a_dungeons_fixed_chests_are_the_ones_in_its_maps_tiles() -> None:
    import soc_visits

    def built(dungeon: int, spec: object = "map") -> SimpleNamespace:
        return SimpleNamespace(dungeon=SimpleNamespace(index=dungeon), spec=spec)

    def chest(flag: int, in_tiles: bool) -> soc_floor.Chest:
        return soc_floor.Chest(1, 1, 2, 1, flag, in_tiles)

    plan = SimpleNamespace(maps={1: built(0), 2: built(1), 3: built(0, None)})
    chests = {1: [chest(300, True), chest(301, False)], 2: [chest(302, True)], 3: [chest(303, True)]}  # fmt: skip
    assert soc_visits.boss_chests(plan, 0, chests) == [300]


def test_the_migration_moves_the_old_layout_into_the_new() -> None:
    import soc_flags

    m = soc_flags.migration()
    moves = dict(map(tuple, m["scenario_moves"]))
    # every old constant lands on its new one: bosses, floor flags, the drain flags
    assert moves[900] == soc_flags.BOSS_FIRST and moves[920] == soc_flags.SOC_FIRST
    assert (
        moves[1023] == soc_flags.DRAIN_FLAGS[3]
        and moves[800] == soc_flags.BEAVER_RIGHT_FIRST
    )
    chests = m["chest_moves"]
    # old chest flag 513 is new 521 (the 237th chest either way); highest moved first
    assert [513, 521] in chests and chests[0][0] > chests[-1][0]
    old = (*range(300, 400), *range(256, 300), *range(408, 500), *range(513, 543))
    assert all(soc_flags.CHEST_FLAGS[old.index(o)] == n for o, n in chests)
    # and no move reaches the bits that say a chest was ever opened
    assert not {n for _, n in chests} & set(soc_flags.OPENED_FLAGS.values())
    assert m["shared"] == [901, 927]
    # old 513-520 were the game's own bits too: they cannot tell that Whisperwind was visited
    detect = soc_flags.migration([300, 521, 528, 529])["old_whisperwind_chests"]
    assert detect == [300, 521]


def test_a_map_a_roll_puts_in_a_floors_place_is_built_on_that_floor(
    tmp_path: Path,
) -> None:
    import soc_dungeon

    d = _gba_dungeon_dir(tmp_path)
    # 137 (floor 3) may be replaced by 138, as Hellfire's 0x95 by 0xD2 and 0xD3
    alt = json.loads((d / "maps" / "89.json").read_text(encoding="utf-8"))
    alt.update(
        id=138,
        floor={
            "group": 1,
            "start_points": [{"x": 2, "y": 2}],
            "chest_slots": [{"x": 3, "y": 3}],
        },
    )
    (d / "maps" / "8a.json").write_text(json.dumps(alt), encoding="utf-8")
    data = json.loads((d / "dungeons.json").read_text(encoding="utf-8"))
    data["alternate_map"] = {"map": 137, "replaced_by_one_of": [137, 138]}
    (d / "dungeons.json").write_text(json.dumps(data), encoding="utf-8")
    plan = soc_dungeon.plan(d, (soc_dungeon.DUNGEONS[0],))
    assert plan.alternates == {137: (138,)}
    assert plan.maps[138].floor == plan.maps[137].floor == 3
    assert plan.is_floor(plan.maps[138]) and not plan.is_floor(plan.maps[124])
    assert [(x, y) for x, y, _, _ in soc_dungeon.chest_records(plan, d)[138]] == [
        (3, 3)
    ]


def test_an_unset_shop_record_sells_shops_40_to_43_by_depth() -> None:
    import soc_content
    import soc_shops

    weapon = {"type": "weapon", "id": 48, "name": "Duel Rapier"}
    gba = {"shops": [{"graphic": 3, "goods": [weapon]} for _ in range(44)]}
    contents = soc_content.Contents({("2", "duel rapier"): 500})
    shops = soc_shops.Shops(gba, contents, {}, {"item": "I"}, 30, 200)
    # the keeper names shop 40's group; the plugin swaps in 41-43 ten floors at a time
    assert soc_shops.depth_groups(shops) == [30, 31, 32, 33]
    assert shops.group(soc_shops.record_shop(soc_shops.UNSET_SHOP)) == 30
    gba["shops"][42]["goods"] = [{"type": "item", "id": 99, "name": "Unknown"}]
    assert (
        soc_shops.depth_groups(
            soc_shops.Shops(gba, contents, {}, {"item": "I"}, 30, 200)
        )
        is None
    )


def test_the_canoe_floors_cells_follow_dawn_of_souls_rule_and_a_planted_fault_is_found() -> (
    None
):
    import soc_canoe_cmp
    import soc_cells

    # 0x7B by terrain 0x13, 0xAE by tile id 1/0x12/0x13, 0xA1 every cell; any other map none
    base = {"width": 3, "height": 1, "tiles": [0x12, 5, 1], "terrain": [0x13, 0, 3]}
    assert soc_cells.canoe_cells({**base, "id": 0x7B}) == "c.."
    assert soc_cells.canoe_cells({**base, "id": 0xAE}) == "c.c"
    assert soc_cells.canoe_cells({**base, "id": 0xA1}) == "ccc"
    assert soc_cells.canoe_cells({**base, "id": 0x7C}) is None
    entry = soc_cells.canoe_entry({**base, "id": 0xAE})
    assert entry == {"width": 3, "cells": "c.c"}
    # the comparison reads the original's rule on its own; a flipped cell is reported by place
    original = soc_canoe_cmp.original_cells(0xAE, base["tiles"], base["terrain"])
    assert soc_canoe_cmp.differences(0xAE, 3, original, entry) == []
    soc_canoe_cmp.plant(entry, 1, 0)
    assert soc_canoe_cmp.differences(0xAE, 3, original, entry) == [
        "954 cell 1,0: original '.', built 'c'"
    ]


def test_lava_on_the_fire_tilesets_takes_hp_and_canoe_water_does_not() -> None:
    import soc_cells

    lava = {
        "tileset": "tilesets/13.json",
        "width": 2,
        "height": 1,
        "terrain": [0x13, 2],
    }
    layer = soc_cells.damage_layer(lava)
    assert layer["name"] == soc_cells.DAMAGE_GROUP
    assert layer["layers"][0]["data"] == [soc_cells.TILE_DAMAGE_ID, 0]
    # the same terrain id on Whisperwind's tileset 46 is canoe water
    assert soc_cells.damage_layer({**lava, "tileset": "tilesets/46.json"}) is None
    # Hellfire's heat floor 0x90: every cell off the brick tile hurts, the outside (tile 0) does not
    heat = {
        "id": 0x90,
        "width": 3,
        "height": 1,
        "tiles": [0xBB, 5, 0],
        "terrain": [0, 0, 0],
    }
    assert soc_cells.damage_layer(heat)["layers"][0]["data"] == [
        0,
        soc_cells.TILE_DAMAGE_ID,
        0,
    ]


def test_only_cells_of_terrain_2_to_15_start_battles_and_forced_cells_always() -> None:
    import soc_cells

    rate = [100] * 16
    dungeon = {
        "id": 0x8F,
        "map_type": 1,
        "terrain": [2, 0, 0x13, 2],
        "tiles": [1, 1, 1, 9],
    }
    cells, kinds = soc_cells.battle_kinds(dungeon, rate, {}, {}, None)
    assert cells == "a..a"
    # Hellfire's 0x8E: its forced cells and no other, whatever their terrain
    dungeon["id"] = 0x8E
    cells, kinds = soc_cells.battle_kinds(dungeon, rate, {}, {}, None)
    assert cells == "...a"
    assert [k["forced"] for k in kinds] == [True]
    # a world map: each terrain at its class's rate
    world = {"id": 0x95, "map_type": 0, "terrain": [3, 4, 1], "tiles": [0, 0, 0]}
    cells, kinds = soc_cells.battle_kinds(
        world, rate, {"3": 1, "4": 2}, {"1": [5] * 16, "2": [9] * 16}, None
    )
    assert cells == "ab." and [k["rate"][0] for k in kinds] == [5, 9]
    # a small world's sea cells (terrain 15) meet the sea table while sailing
    sea = {"id": 0x95, "map_type": 0, "terrain": [3, 15], "tiles": [0, 0]}
    cells, kinds = soc_cells.battle_kinds(
        sea, rate, {"3": 1, "15": 1}, {"1": [5] * 16}, "land@1", "sea@7"
    )
    assert cells == "ab" and [k["table"] for k in kinds] == ["land@1", "sea@7"]
    # 0xAE: its corridors' battles stand on another background than its rooms'
    keep = {"id": 0xAE, "map_type": 1, "terrain": [3, 6, 0], "tiles": [2, 2, 2]}
    keep["room"] = [0, 1, 0]
    cells, kinds = soc_cells.battle_kinds(keep, rate, {}, {}, None, None, "t@17")
    assert cells == "ab." and [k["table"] for k in kinds] == ["t@17", None]
    # a map whose every cell rolls alike needs no cell list
    plain = {"id": 0x90, "map_type": 1, "terrain": [2, 3], "tiles": [1, 1]}
    assert soc_cells.battle_kinds(plain, rate, {}, {}, None) is None


def test_a_new_monsters_families_become_the_species_group_with_exactly_those_species() -> (
    None
):
    import soc_monsters

    game = soc_monsters.Game([], [], {}, {}, [], {}, [])
    game.species_groups = {frozenset({6}): "5", frozenset({1, 4, 8}): "9"}
    assert (
        soc_monsters.species_group(game, ["giant"]) == "5"
    )  # the giants, not the Goblin's none
    assert soc_monsters.species_group(game, []) == soc_monsters.NO_SPECIES
    # a set the game has no group for gets one
    assert soc_monsters.species_group(game, ["dragon", "giant"]) == "20000"
    rows = [["20000", "20000", "6"], ["20001", "20000", "7"]]
    assert game.new_species_rows == rows
    assert soc_monsters.species_group(game, ["giant", "dragon"]) == "20000"  # once


def test_a_drop_chance_byte_is_one_percent_more_in_ff1_prs_terms() -> None:
    import soc_monsters

    # Dawn of Souls drops when rand % 100 <= byte (never at 0); FF1 PR when rand(0, 100) < rate
    assert [soc_monsters.drop_rate(c) for c in (0, 1, 2, 99, 100)] == [
        0,
        2,
        3,
        100,
        100,
    ]


def test_an_event_call_runs_its_routine_and_a_line_names_the_item_given() -> None:
    import soc_npcs

    commands = [
        {"at": 0, "op": "give_item", "index": 18, "list": "event_items"},
        {"at": 4, "op": "call", "to": 20},
        {"at": 8, "op": "end"},
        {"at": 20, "op": "load_text", "string": "You now hold the %0!"},
        {"at": 24, "op": "end"},
    ]
    inlined = soc_npcs.inline_calls(commands)
    assert [c["op"] for c in inlined] == [
        "give_item",
        "load_text",
        "end",
        "load_text",
        "end",
    ]
    line = inlined[1]
    assert soc_npcs.fill_item_name(line["string"], inlined, line, {18: "Carobo"}) == (
        "You now hold the Carobo!"
    )


def test_a_battle_takes_dawn_of_souls_background_where_ff1_pr_has_it() -> None:
    import soc_encounters

    # DoS 0x0E Sunken Shrine is FF1 PR's 15; 0x1F Lava Shrine is its palette swap: the same painting
    assert soc_encounters.pr_background(0x0E, 1) == 15
    assert soc_encounters.pr_background(0x1F, 21) == 15
    assert soc_encounters.pr_background(None, 21) == 21


def test_an_events_battles_carry_their_own_backgrounds(tmp_path: Path) -> None:
    import soc_dungeon

    (tmp_path / "events").mkdir()
    commands = [
        {"op": "battle_formation", "formation": 300, "battle_background": 0x15},
        {"op": "battle", "battle": 2},
    ]
    (tmp_path / "events" / "232c.json").write_text(json.dumps({"commands": commands}))
    battles = [{"battle": 2, "formation": 310, "battle_background": 0x0F}]
    (tmp_path / "encounters.json").write_text(json.dumps({"event_battles": battles}))
    assert soc_dungeon.event_backgrounds(tmp_path, 0x232C) == {300: 0x15, 310: 0x0F}


def test_a_called_routines_jumps_stay_in_its_copy_and_its_own_calls_run() -> None:
    import soc_npcs

    commands = [
        {"at": 0, "op": "call", "to": 20},
        {"at": 4, "op": "end"},
        {"at": 20, "op": "check_flag", "to": 28},
        {"at": 24, "op": "call", "to": 40},
        {"at": 28, "op": "load_text", "string": "a"},
        {"at": 32, "op": "end"},
        {"at": 40, "op": "load_text", "string": "b"},
        {"at": 44, "op": "end"},
    ]
    out = soc_npcs.inline_calls(commands)
    ops = [c["op"] for c in out[: out.index(next(c for c in out if c["op"] == "end"))]]
    assert ops == [
        "check_flag",
        "load_text",
        "load_text",
    ]  # b's routine runs inside a's
    jump = out[0]
    assert jump["to"] == out[2]["at"]  # the jump lands on the copy of "a"


def test_a_script_declares_the_local_variables_it_uses() -> None:
    import soc_events

    m = [
        soc_events.mnemonic("Nop", label="Main"),
        soc_events.mnemonic(
            "Calc", (2, 1), (soc_events.LOCAL_CATEGORY, soc_events.ASSIGN, "imm")
        ),
    ]
    s = soc_events.script(m)
    assert len(s["ScriptLocal"]) == 3 and s["ScriptLocalValue"] == [0, 0, 0]
    assert soc_events.script(m[:1])["ScriptLocal"] == []


def test_switched_exits_take_the_new_record_of_change_yuka_event(
    tmp_path: Path,
) -> None:
    """Dawn of Souls' opcode 0x77 (x, y, new, old; 1-based records) switches an exit's target."""
    import soc_dungeon

    (tmp_path / "events").mkdir()
    cmd = {"op": soc_dungeon.CHANGE_EXIT, "bytes": [37, 56, 3, 0, 2, 0]}
    (tmp_path / "events" / "init.json").write_text(json.dumps({"commands": [cmd]}))
    records = [{"to_map": m, "to_x": 27, "to_y": 36} for m in (0x00, 0xAC, 0x80)]
    gba = {"init_event": "events/init.json", "exit_records": records}
    got = soc_dungeon.switched_exits(tmp_path, gba)
    assert got == {(37, 56): {"to_map": 0x80, "to_x": 27, "to_y": 36, "x": 37, "y": 56}}
    assert soc_dungeon.switched_exits(tmp_path, {"exit_records": records}) == {}


def test_a_switched_warp_pad_warps_by_its_boss_flag() -> None:
    """0x7F's pad (37,56) (event 0x13C9) leads to its first exit, and once the floor's boss is
    beaten to the exit its start-up switches in: FF1 PR's warp tile with a Branch on the flag."""
    from types import SimpleNamespace

    import soc_dungeon

    after = SimpleNamespace(spec=SimpleNamespace(map_id=908), point=lambda cell: 1)
    p = SimpleNamespace(
        switched={(37, 56): {"to_map": 0x80, "to_x": 27, "to_y": 36}},
        bosses=[SimpleNamespace(flag=600)],
    )
    the_plan = SimpleNamespace(maps={0x80: after})
    data = {"commands": [{"op": "delay", "frames": 35}]}
    pad = {"x": 37, "y": 56}
    script = soc_dungeon.switched_warp(p, the_plan, pad, 0x13C9, data, (952, 2))
    assert script is not None
    seq = [(m["mnemonic"], m["operands"]["iValues"][:2]) for m in script["Mnemonics"]]
    assert ("Branch", [600, 1]) in seq
    assert [v for n, v in seq if n == "ChangeMap"] == [[952, 2], [908, 1]]
    other = {"x": 40, "y": 18}
    assert (
        soc_dungeon.switched_warp(p, the_plan, other, 0x13C9, data, (981, 63)) is None
    )


def test_solid_objects_are_shut_except_an_entrance_statue_blocks() -> None:
    """Dawn of Souls' type-4 features with no event block the party (gravestones, barred doors);
    an entrance's are its statue's, which the lock set builds instead."""
    import soc_dungeon

    gba = {
        "id": 0xAC,
        "width": 3,
        "height": 2,
        "triggers": [
            {"x": 1, "y": 0, "kind": soc_dungeon.BLOCK},
            {"x": 2, "y": 1, "kind": "event"},
        ],
    }
    assert soc_dungeon.solid_cells(gba, entrance=False) == [(1, 0)]
    assert soc_dungeon.solid_cells(gba, entrance=True) == []
    # 0xC8's two beaver-room doorways let the party through; its other such cells do not
    cells = [(10, 20), (43, 20), (9, 20)]
    beavers = {
        "id": 0xC8,
        "triggers": [{"x": x, "y": y, "kind": soc_dungeon.BLOCK} for x, y in cells],
    }
    assert soc_dungeon.solid_cells(beavers, entrance=False) == [(9, 20)]
    collision = {"layers": [{"name": "GroundCollision", "data": [0] * 6}]}
    soc_floor.close_cells(collision, [(1, 0)], 3)
    assert collision["layers"][0]["data"] == [0, 1, 0, 0, 0, 0]


def test_deals_give_the_robots_parts_by_configuration_and_the_faeries_their_table() -> (
    None
):
    """NpcRandInit: robot slots get part A, part B or nothing by the trade record; a shuffled
    map's NPCs run stubs whose placeholders the plugin answers from the table's scripts."""
    import soc_deals

    deals = {
        "shuffled": [[0x2351, 0x2352], [0x2363]],
        "robot_events": [0x238F, 0x2370, 0x2371],
        "robot_slots": [2, 3],
    }
    records = [{"unknown_00": 3, "unknown_01": 6}, {"unknown_00": 2, "unknown_01": 17}]
    town = {"npcs": [{"event": 0x236E}, {"event": 0x236F}, {"event": 0}, {"event": 0}]}
    assert soc_deals.default_deal(0xC1, town, deals, records) == {2: 0x238F, 3: 0x2370}
    entry = soc_deals.map_entry(0xC1, town, deals, records, robot_npc=0)
    second = entry["configs"][1]
    assert (
        second[soc_deals.placeholder(soc_deals.stub_name(0xC1, 2))]
        == "sc_soc_ev_2370_c1_k1"
    )
    assert (
        second[soc_deals.placeholder(soc_deals.stub_name(0xC1, 0))]
        == "sc_soc_ev_236e_c1_k1"
    )
    feyhome = {"npcs": [{"event": 0x2350}, {"event": 0}, {"event": 0}]}
    entry = soc_deals.map_entry(0xBC, feyhome, deals, records, None)
    assert entry["scripts"] == ["sc_soc_ev_2351_bc", "sc_soc_ev_2352_bc"]
    assert len(entry["placeholders"]) == 2


def test_a_configuration_script_keeps_text_keys_of_its_own() -> None:
    import soc_deals
    import soc_npcs

    key = "MSG_SOC_EV_2370_2"
    tr = soc_npcs.Translated(
        scripts={"s": {"Mnemonics": [{"operands": {"sValues": [key]}}]}},
        text={key: "You now hold the Leg Parts!"},
    )
    out = soc_deals.retagged(tr, 0x2370, "K5")
    assert out.text == {"MSG_SOC_EV_2370_K5_2": "You now hold the Leg Parts!"}
    assert out.scripts["s"]["Mnemonics"][0]["operands"]["sValues"] == [
        "MSG_SOC_EV_2370_K5_2"
    ]


def test_a_shut_cell_whose_edges_cannot_be_said_stays_shut() -> None:
    """A drawn-shut centre entered from the left only (GBA bits 13: right, bottom, top), whose
    neighbours are all partly blocked, so no edge can move: it stays shut."""
    import soc_floor

    gba = {"width": 3, "height": 3, "collision": [0, 4, 0, 4, 13, 4, 0, 4, 0]}
    collision = {
        "layers": [{"name": "GroundCollision", "data": [0, 0, 0, 0, 1, 0, 0, 0, 0]}]
    }
    soc_floor.half_cells(collision, gba)
    assert collision["layers"][0]["data"][4] == 1


def test_dawn_of_souls_cuts_a_formation_in_group_order_at_its_layout() -> None:
    import soc_encounters

    sizes = {1: "small", 2: "small", 3: "large", 4: "large"}
    wanted = [(1, 5), (2, 3), (3, 2), (4, 2)]
    # two large and six small: the goblins take five, the wolves one; the giants both, no Catoblepas
    assert soc_encounters.dos_cut("two_large_six_small", wanted, sizes) == [
        (1, 5),
        (2, 1),
        (3, 2),
    ]
    assert soc_encounters.dos_cut("guest_boss", wanted, sizes) == wanted


def test_a_palette_swap_moves_each_colour_by_its_dawn_of_souls_entry() -> None:
    import soc_fieldsprites
    from PIL import Image

    img = Image.new("RGBA", (2, 1))
    img.putpixel((0, 0), (200, 10, 10, 255))  # near base entry 1 (red), 10 brighter
    img.putpixel((1, 0), (0, 0, 0, 0))
    base = [[0, 0, 0], [190, 10, 10], [10, 10, 190]]
    variant = [[0, 0, 0], [10, 150, 10], [190, 190, 190]]
    out = soc_fieldsprites.swap_colours(img, base, variant)
    # entry 1's green, as much brighter as the pixel is than entry 1 (+10 red: luma +3)
    assert out.getpixel((0, 0)) == (13, 153, 13, 255)
    # a colour the position says is entry 2 takes entry 2's variant, however red it looks
    told = soc_fieldsprites.swap_colours(img, base, variant, {(200, 10, 10): 2})
    assert told.getpixel((0, 0))[:3] == (226, 226, 226)  # 190 + luma 66.8 - 30.5
    # the mermaids: only the tail's entries change, and a pixel in a kept entry's own colour
    # (the fin's blue) stays even where the tail is drawn on Dawn of Souls
    tail = frozenset({1})
    img.putpixel((1, 0), (11, 12, 190, 255))
    fin = soc_fieldsprites.swap_colours(img, base, variant, {(11, 12, 190): 1}, tail)
    assert fin.getpixel((0, 0)) == (13, 153, 13, 255)
    assert fin.getpixel((1, 0)) == (11, 12, 190, 255)
    img.putpixel((1, 0), (0, 0, 0, 0))
    assert out.getpixel((1, 0))[3] == 0


def test_seaholds_mermaids_are_told_apart_by_colour_there_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import soc_npcs

    monkeypatch.setattr(soc_npcs, "FIELD_SPRITES", {0x1A: 900, 0x1D: 901})
    assert [soc_npcs.pr_sprite(s, gba_map=0x96) for s in (0x1A, 0x1D)] == [900, 901]
    for s in (0x1A, 0x1D):
        assert soc_npcs.pr_sprite(s, gba_map=0x7A) == soc_npcs.SPRITES[s]


def test_dawn_of_souls_frames_walk_as_ff1_prs_npcs() -> None:
    import soc_fieldsprites

    anim, names = soc_fieldsprites.dos_anim(8)
    assert names[:2] == ["Default_00", "Default_01"] and len(names) == 6
    walks = {
        a["name"]: [f["sprite_name"] for f in a["frames"]] for a in anim["animation"]
    }
    assert walks["WalkR"] == walks["WalkL"]  # FF1 PR mirrors the left frames
    _, palm = soc_fieldsprites.dos_anim(1)
    assert palm == ["Default_00"]
    # the scrap robot 0x85: one picture a state (wreck poses), each its own still group
    assert soc_fieldsprites.is_pose_sprite({"states": [[0], [1], [2], [3]]})
    assert not soc_fieldsprites.is_pose_sprite(
        {"states": [[0, 1], [2, 3], [4, 5], [6, 7]]}
    )
    still = soc_fieldsprites.pose_anim("Default_00")["animation"]
    assert {a["name"] for a in still} == {"Default", "WalkB", "WalkL", "WalkR"}
    assert {f["sprite_name"] for a in still for f in a["frames"]} == {"Default_00"}


@pytest.mark.parametrize(
    ("states", "frames"),
    [  # states: down, up, right, left; FF1 PR's own WalkL faces left (its right is the mirror)
        ([[0, 1], [2, 3], [4, 5], [6, 7]], [0, 1, 2, 3, 6, 7]),  # a wizard
        ([[4, 5], [0, 1], [2, 3], [6, 7]], [4, 5, 0, 1, 6, 7]),  # Toy Town's child
    ],
)
def test_a_dawn_of_souls_person_looks_where_he_faces(
    states: list[list[int]], frames: list[int]
) -> None:
    import soc_fieldsprites

    anim, names = soc_fieldsprites.dos_anim(8)
    # FF1 PR's 55 walkers: WalkR plays WalkL's pictures reversed, no other clip is
    assert [a["name"] for a in anim["animation"] if a["is_reverse"]] == ["WalkR"]
    pictures = soc_fieldsprites.frame_pictures({"states": states}, names)
    assert pictures == dict(zip(soc_fieldsprites.PERSON_FRAMES, frames))
    # an object's pictures stay in their own order
    assert soc_fieldsprites.frame_pictures({"states": [[0, 1]] * 4}, ["a", "b"]) == {
        "a": 0,
        "b": 1,
    }


def test_dawn_of_souls_objects_loop_standing_and_people_only_walking() -> None:
    import soc_fieldsprites as fs

    # the Star Ruby's four sparkles, 12 game frames each, loop standing (mode 1, a whole cycle)
    ruby, _ = fs.dos_anim(4, fs.OBJECT_CYCLES[0x58])
    (only,) = ruby["animation"]
    assert (only["play_mode"], only["play_speed"]) == (1, 0.8)
    # people walk-cycle only while moving (FF1 PR's own NPCs: LinkToMovement)
    person, _ = fs.dos_anim(8, 30)
    assert {a["play_mode"] for a in person["animation"]} == {3}


def test_the_plugin_is_told_which_objects_never_stand_still() -> None:
    import soc_fieldsprites as fs

    def thing(entity: int, asset: int) -> dict[str, Any]:
        values = {"entity_id": entity, "asset_id": asset}
        return {"properties": [{"name": k, "value": v} for k, v in values.items()]}

    ruby, person, spirit = 250, 60, 239
    layers = [
        {"objects": [thing(9, spirit), thing(3, person)]},
        {"objects": [thing(4, ruby)]},
        {},
    ]
    assert fs.looping_objects(layers, {0x58: ruby, 0x7D: spirit, 0x7F: person}) == [
        4,
        9,
    ]


def test_the_dancers_spin_through_ff1_prs_own_four_facings() -> None:
    import soc_fieldsprites
    import soc_spins

    anim = soc_spins.spin_anim("spin", soc_fieldsprites._frame_entry)["animation"]
    assert {a["name"] for a in anim} == {"Default", "WalkL", "WalkR", "WalkB"}
    turn = [(f["sprite_name"], f["flip"]) for f in anim[0]["frames"]]
    # down, left, up, right (WalkL mirrored, as FF1 PR's kaiten), 6 game frames each, looped
    assert turn == [
        ("Default_00", False),
        ("WalkL_00", False),
        ("WalkB_00", False),
        ("WalkL_00", True),
    ]
    assert (anim[0]["play_mode"], anim[0]["play_speed"]) == (1, 0.4)
    back = soc_spins.spin_anim("spin_back", soc_fieldsprites._frame_entry)
    assert [f["flip"] for f in back["animation"][0]["frames"]] == [
        False,
        True,
        False,
        False,
    ]


def test_a_background_class_takes_the_variants_colours_by_brightness_rank() -> None:
    import numpy as np
    import soc_backgrounds as bg

    # Dawn of Souls: a green field whose variant is purple (dark green -> dark purple, light -> light)
    base = np.zeros((10, 10, 3))
    base[..., 1] = np.linspace(0.3, 0.9, 100).reshape(10, 10)
    variant = np.zeros((10, 10, 3))
    variant[..., 0] = variant[..., 2] = np.linspace(0.3, 0.9, 100).reshape(10, 10)
    ramp = bg.ramps(base, variant)
    # FF1 PR's painting: another green, darker and lighter pixels
    painting = np.zeros((10, 10, 3))
    painting[..., 1] = np.linspace(0.2, 0.6, 100).reshape(10, 10)
    painting[..., 0] = 0.05
    out = bg.recolour(painting, ramp)
    assert out[0, 0, 0] > out[0, 0, 1] and out[0, 0, 2] > out[0, 0, 1]  # purple now
    assert out[-1, -1].sum() > out[0, 0].sum()  # its lightest pixel stays its lightest


# an atlas 32 cells wide in the GBA's order: tile t in cell (t // 16) * 32 + t % 16, its upper
# layer's picture 512 cells on; tiles 17-19 are learned walls, 20 a learned water tile drawn by
# another cell, 33 a learned floor tile
LAYOUT_COLUMNS, LAYOUT_CELLS = 32, 1024
WALL_EDGES = ["right", "left", "bottom", "top"]


def layout_table() -> tuple[soc_floor.TileTable, dict[str, Any]]:
    schema = soc_floor.Schema(("BottomLayer", "UpperLayer"), ("UpperCollision",))
    table = soc_floor.TileTable(schema=schema)
    for tile in (17, 18, 19):
        gid = soc_layout.cell_of(tile, LAYOUT_COLUMNS) + 1
        table.stacks[tile] = (gid, gid + 512, 1)
    table.stacks[20] = (900, 1, 1)
    table.stacks[33] = (soc_layout.cell_of(33, LAYOUT_COLUMNS) + 1, 1, 0)
    tiles = [{"tile": t, "blocked_edges": WALL_EDGES} for t in range(48)]
    tiles[33]["blocked_edges"] = tiles[34]["blocked_edges"] = []
    return table, {"tiles": tiles}


@pytest.mark.parametrize(
    ("drawn", "skip", "alike", "expected"),
    [
        # a wall no base map uses: its own cell, in the layers the learned walls use
        (None, (), None, {21: (38, 550, 1), 34: (67, 1, 0)}),
        # its upper picture is not in the atlas: no learned pattern fits, so it stays unknown
        ({37, 66}, (), None, {21: None, 34: (67, 1, 0)}),
        # ... and, asked for with a look-alike, is drawn as that learned tile is
        ({37, 66}, (), {21: 18}, {21: (35, 547, 1)}),
        # a tile the tileset's fallback already draws is left to it
        (None, (21,), None, {21: None}),
        # only the tiles asked for; one that looks like the water tile is drawn as the water is
        (None, (), {21: 20, 22: 17}, {21: (900, 1, 1), 22: (39, 551, 1), 34: None}),
    ],
)
def test_tiles_the_base_maps_never_use_come_from_their_atlas_cells(
    drawn: set[int] | None,
    skip: tuple[int, ...],
    alike: dict[int, int] | None,
    expected: dict[int, soc_floor.Stack | None],
) -> None:
    table, tileset = layout_table()
    check = None if drawn is None else drawn.__contains__
    soc_layout.extend(table, tileset, LAYOUT_COLUMNS, LAYOUT_CELLS, check, skip, alike)
    assert {t: table.stacks.get(t) for t in expected} == expected


def test_an_atlas_in_another_order_gives_only_look_alikes() -> None:
    table, tileset = layout_table()
    table.stacks = {t: (500 + t, 1, 1) for t in table.stacks}
    assert soc_layout.extend(table, tileset, LAYOUT_COLUMNS, LAYOUT_CELLS) == []
    closest: dict[int, int] = {}
    added = soc_layout.extend(
        table, tileset, LAYOUT_COLUMNS, LAYOUT_CELLS, alike={21: 17}, closest=closest
    )
    assert (added, table.stacks[21], closest) == ([21], (517, 1, 1), {21: 17})


@pytest.mark.parametrize(
    ("tile", "foreground", "drawn", "expected"),
    [
        # ground from its own cell and the cell half the atlas on; no foreground: no upper
        (21, False, None, (38, 550, 1, 1, 0, 1)),
        # the original draws a foreground: the upper and ceiling cells 16 on
        (21, True, None, (38, 550, 54, 566, 0, 1)),
        # a tile whose picture for the ceiling layer is another thing's keeps its upper cell
        (22, True, None, (39, 551, 55, 1, 0, 1)),
        # a kept tile keeps its learned stack
        (23, True, None, (900, 1, 1, 1, 7, 0)),
        # a ground picture missing from the atlas is left empty; an empty own cell: not drawn
        (21, False, {37}, (38, 1, 1, 1, 0, 1)),
        (21, False, set(), None),
    ],
)
def test_an_ordered_tileset_draws_each_tile_from_its_own_cell(
    tile: int,
    foreground: bool,
    drawn: set[int] | None,
    expected: soc_floor.Stack | None,
) -> None:
    schema = soc_floor.Schema(
        ("BottomLayer", "GroundLayer", "UpperLayer", "CeilLayer", "BottomWater"),
        ("GroundCollision",),
    )
    table = soc_floor.TileTable(schema=schema)
    table.stacks[0] = (17, 513, 1, 1, 0, 1)
    table.stacks[23] = (900, 1, 1, 1, 7, 0)
    order = soc_layout.Ordered(keep=frozenset({0, 23}), no_ceil=frozenset({22}))
    soc_layout.from_order(
        table,
        order,
        [tile],
        lambda t: foreground,
        LAYOUT_COLUMNS,
        LAYOUT_CELLS,
        None if drawn is None else drawn.__contains__,
    )
    assert table.stacks.get(tile) == expected


BLUE, RED = (0, 0, 255, 255), (255, 0, 0, 255)


@pytest.mark.parametrize(
    ("foreground", "animated", "expected"),
    [
        (
            1,
            False,
            [(BLUE, 0)],
        ),  # the bubble's cell of the sheet, a tileset with no animation
        (
            1,
            True,
            [(BLUE, 133), (RED, 134), (BLUE, 133)],
        ),  # the loop's steps, in ms
        (0, False, None),  # a foreground cell with nothing drawn
        (-1, False, None),  # no foreground tile
    ],
)
def test_a_world_doors_mark_is_the_originals_foreground_tile_animated(
    tmp_path: Path,
    foreground: int,
    animated: bool,
    expected: list[tuple[tuple[int, int, int, int], int]] | None,
) -> None:
    import soc_world
    from PIL import Image

    def sheet_with(colour: tuple[int, int, int, int]) -> Image.Image:
        sheet = Image.new("RGBA", (32, 16), (0, 0, 0, 0))
        sheet.paste(Image.new("RGBA", (16, 16), colour), (16, 0))
        return sheet

    (tmp_path / "tilesets").mkdir()
    sheet_with(BLUE).save(tmp_path / "tilesets" / "0.png")
    sheet_data: dict[str, Any] = {}
    if animated:
        for f, colour in ((0, BLUE), (1, RED)):
            sheet_with(colour).save(tmp_path / "tilesets" / f"0_anim0_{f}.png")
        steps = [[0, 8], [1, 8], [0, 8]]
        frames = {"0": "0_anim0_0.png", "1": "0_anim0_1.png"}
        group = {"cells": [1], "steps": steps, "frames": frames}
        sheet_data["animation"] = {"groups": [group]}
    (tmp_path / "tilesets" / "0.json").write_text(
        json.dumps(sheet_data), encoding="utf-8"
    )
    world = {
        "width": 2,
        "tileset": "tilesets/0.json",
        "layers": [{"tiles": [0, 0]}, {"tiles": [-1, foreground]}],
    }
    mark = soc_world.door_mark(tmp_path, world, (1, 0))
    got = None if mark is None else [(pic.getpixel((8, 8)), ms) for pic, ms in mark]
    assert got == expected


def test_jingle_with_its_line_in_either_order() -> None:
    """Dawn of Souls' pause, jingle, line, wait, resume is one MsgFunfare whichever of the
    jingle and the line comes first (2371 loads the line first, 234B plays the jingle first), wrapped
    the way FF1 PR's crown scene is (PauseBGM 0 1 ... PauseBGM 0 0), never ReplayBgm."""
    import soc_npcs

    def music(at: int, mode: int, sid: int) -> dict[str, Any]:
        return {"at": at, "op": "music", "mode": mode, "id": sid}

    line = {"op": "load_text", "string": "You now hold the %0!"}
    for jingle_first in (False, True):
        first, second = (
            (music(8, 0, 0x20), {**line, "at": 12})
            if jingle_first
            else ({**line, "at": 8}, music(12, 0, 0x21))
        )
        commands = [
            music(0, 5, 4),
            music(4, 6, 0xFFFF),
            first,
            second,
            {"at": 16, "op": "show_dialog"},
            music(20, 9, 0xFFFF),
            {"at": 24, "op": "close_dialog", "wait_for_button": True},
            music(28, 4, 4),
            {"at": 32, "op": "end"},
        ]
        tr = soc_npcs.translate(0x2371, commands, "sc_j")
        body = [
            (m["mnemonic"], m["operands"]["iValues"][:4])
            for m in tr.scripts["sc_j"]["Mnemonics"]
            if "BGM" in m["mnemonic"]
            or "Bgm" in m["mnemonic"]
            or "Msg" in m["mnemonic"]
        ]
        assert body == [
            ("PauseBGM", [0, 1, 0, 0]),
            ("MsgFunfare", [0, 0, 84, 0]),
            ("PauseBGM", [0, 0, 0, 0]),
        ], jingle_first


def test_event_commands_built_with_ff1_prs_own() -> None:
    """A delay waits, the item pose is the raised hand, the jingle plays with its line,
    a warp effect plays FF1 PR's warp before the map change."""
    import soc_event_kinds
    import soc_npcs

    def mnems(tr: Any, name: str) -> list[str]:
        return [m["mnemonic"] for m in tr.scripts[name]["Mnemonics"]]

    pose_commands = pose = [
        {"at": 0, "op": "face_party", "direction": "down"},
        {"at": 4, "op": "load_pc_sprite", "member": 0, "position_mode": 1},
        {"at": 8, "op": "delay", "frames": 30},
        {"at": 12, "op": "load_text", "string": "You now hold the %0!"},
        {"at": 16, "op": "music", "mode": 0, "id": 0x21},
        {"at": 20, "op": "remove_npc", "npc": 32, "mode": 0},
        {"at": 24, "op": "end"},
    ]
    tr = soc_npcs.translate(0x2370, pose, "sc_p")
    body = tr.scripts["sc_p"]["Mnemonics"]
    names = mnems(tr, "sc_p")
    wait = body[names.index("Wait")]
    assert wait["operands"]["rValues"][0] == 0.5
    funfare = body[names.index("MsgFunfare")]
    # the song in operand 2, as all 19 of FF1 PR's own (operand 0 played song 0, silence)
    assert funfare["operands"]["iValues"][:4] == [0, 0, 84, 0] and "Msg" not in names
    anims = [
        m["operands"]["sValues"][0]
        for m in body
        if m["mnemonic"] in ("PlayAnim", "CueAnim")
    ]
    assert anims == ["right_hand_up", "front_stop"]
    pose = next(m for m in body if m["mnemonic"] == "PlayAnim")
    # not flipped ([1, 0] flipped it), and the script goes on at once
    assert pose["operands"]["iValues"][:2] == [0, -1]
    assert "PlayBGM" not in names and tr.skipped == []
    # 0x234B: the stand-in taken away by the leader's member number (remove_npc 0 mode 1)
    # after show_leader True ends the pose too, and never hides the talker (here NPC 0)
    by_member = [
        *pose_commands[:5],
        {"at": 20, "op": "show_leader", "visible": True},
        {"at": 22, "op": "remove_npc", "npc": 0, "mode": 1},
        {"at": 24, "op": "face_party", "direction": "down"},
        {"at": 28, "op": "end"},
    ]
    tr = soc_npcs.translate(0x234B, by_member, "sc_b", npc_number=0)
    body = tr.scripts["sc_b"]["Mnemonics"]
    acts = [
        m["mnemonic"]
        for m in body
        if m["mnemonic"] in ("PlayAnim", "CueAnim", "Hide", "SetFlag")
    ]
    assert acts == ["PlayAnim", "CueAnim"] and tr.skipped == []

    warp = [
        {"at": 0, "op": "unknown_68", "bytes": [1, 255]},
        {"at": 4, "op": "delay", "frames": 35},
        {"at": 8, "op": "unknown_4c", "bytes": [255, 255]},
        {"at": 12, "op": "end"},
    ]
    tr = soc_npcs.translate(0x13C9, warp, "sc_w", next_trigger=(907, 2))
    names = mnems(tr, "sc_w")
    assert names.index("FadeOut") + 1 == names.index("ChangeMap")
    assert soc_event_kinds.uses_warp_effect(tr.scripts) and tr.skipped == []


def test_the_surface_circle_fades_the_music_and_sounds_before_its_flashes() -> None:
    """0x13CC: the music fades over 16 steps of 10 frames, 20 frames, the teleport sound,
    the white flashes, then the effect, which (mode 3) has no sound of its own."""
    import soc_event_kinds
    import soc_npcs

    circle = [
        {"at": 0, "op": "music", "mode": 5, "id": 10},
        {"at": 4, "op": "delay", "frames": 20},
        {"at": 8, "op": "music", "mode": 0, "id": 0x12B},
        {"at": 12, "op": "fade", "mode": 2, "timer": 1},
        {"at": 20, "op": "fade", "mode": 3, "timer": 1},
        {"at": 24, "op": "fade", "mode": 0, "timer": 1, "what": 255, "amount": 16},
        {"at": 28, "op": "unknown_68", "bytes": [3, 255]},
        {"at": 32, "op": "unknown_4c", "bytes": [255, 255]},
        {"at": 36, "op": "end"},
    ]
    tr = soc_npcs.translate(0x13CC, circle, "sc_c", next_trigger=(902, 1))
    ms = tr.scripts["sc_c"]["Mnemonics"]
    played = [
        (m["mnemonic"], m["operands"]["iValues"][0], m["operands"]["rValues"][0])
        for m in ms
        if m["mnemonic"] in ("StopBGM", "PlaySE", "FadeOut")
    ]
    assert played[:3] == [
        ("StopBGM", soc_npcs.MAP_MUSIC, 2.67),
        ("PlaySE", soc_event_kinds.WARP_SOUND, 0),
        ("FadeOut", 255, 0.133),
    ]
    assert len([p for p in played if p[0] == "PlaySE"]) == 1  # none in the effect
    dims = [m["operands"]["iValues"][3] for m in ms if m["mnemonic"] == "ColorFade"]
    # the map alone at half strength, cleared once the screen is black
    assert dims == [0, 128, 0]
    names = [m["mnemonic"] for m in ms]
    assert names[names.index("ChangeMap") - 2 :][:2] == ["FadeOut", "ColorFade"]


def test_event_comparison_reports_a_dropped_command(tmp_path: Path) -> None:
    import soc_event_cmp

    gba = tmp_path / "gba"
    (gba / "events").mkdir(parents=True)
    event = {
        "offset": 0,
        "commands": [
            {"at": 0, "op": "load_text", "string": "a"},
            {"at": 8, "op": "load_text", "string": "b"},
            {"at": 16, "op": "delay", "frames": 10},
            {"at": 20, "op": "end"},
            {"at": 24, "op": "load_text", "string": "unreached"},
        ],
    }
    (gba / "events" / "2364.json").write_text(json.dumps(event), encoding="utf-8")
    mod = tmp_path / "mod" / "Map_1"
    mod.mkdir(parents=True)

    def write(*names: str) -> None:
        ms = [{"mnemonic": n} for n in names]
        (mod / "sc_soc_ev_2364_b7.json").write_text(json.dumps({"Mnemonics": ms}))

    write("Msg", "Msg", "Wait", "Exit")
    (r,) = soc_event_cmp.run(tmp_path / "mod", gba)
    assert r.left_out == {}
    write("Msg", "Wait", "Exit")  # one line dropped
    (r,) = soc_event_cmp.run(tmp_path / "mod", gba)
    assert r.content() == {"load_text": 1} and r.pacing() == {}
    args = [str(tmp_path / "mod"), "--gba", str(gba)]
    assert soc_event_cmp.main(args) == 0  # a report by default
    assert soc_event_cmp.main([*args, "--strict"]) == 1  # a failing check
    write("Msg", "Msg", "Wait", "Exit")
    assert soc_event_cmp.main([*args, "--strict"]) == 0
    (mod / "sc_soc_ev_2365_b7.json").write_text(json.dumps({"Mnemonics": []}))
    assert soc_event_cmp.main([*args, "--strict"]) == 1  # no original event to compare
    assert soc_event_cmp.families(["sc_a_12_34", "sc_a_12_34_1", "sc_b_n03"]) == {
        "sc_a_12_34": ["sc_a_12_34", "sc_a_12_34_1"],
        "sc_b_n03": ["sc_b_n03"],
    }


@pytest.mark.parametrize(
    ("mode", "cursor", "right_left", "same"),
    [
        (0x80, 1, False, True),
        (0x80, 0, False, False),
        (0, 1, False, False),
        (1, 0, True, True),
        (1, 0, False, False),
    ],
)
def test_event_comparison_fails_on_a_prompt_asked_in_another_mode(
    tmp_path: Path, mode: int, cursor: int, right_left: bool, same: bool
) -> None:
    """The Japanese surface pads start on Yes, the others on No: a count of prompts sees no difference."""
    import soc_event_cmp
    import soc_events
    import soc_flags

    (tmp_path / "gba/events").mkdir(parents=True)
    commands = [
        {"at": 0, "op": "yes_no", "mode": mode, "to_if_no": 8},
        {"at": 8, "op": "end"},
    ]
    (tmp_path / "gba/events/13cc.json").write_text(
        json.dumps({"offset": 0, "commands": commands}), encoding="utf-8"
    )
    flag = soc_events.mnemonic(
        "SetFlag", (soc_flags.RIGHT_LEFT_FLAG,), (soc_events.SCENARIO_FLAG,)
    )
    script = [flag] * right_left + [soc_events.mnemonic("Select", (0, 0, cursor))]
    (tmp_path / "mod").mkdir()
    (tmp_path / "mod/sc_soc_ev_13cc_87.json").write_text(
        json.dumps({"Mnemonics": script}), encoding="utf-8"
    )
    args = [str(tmp_path / "mod"), "--gba", str(tmp_path / "gba"), "--strict"]
    assert soc_event_cmp.main(args) == (0 if same else 1)


def test_prompt_modes_are_followed_through_a_script_and_counted() -> None:
    import soc_event_prompts
    import soc_events
    import soc_flags

    select = soc_events.mnemonic("Select", (0, 0, 1))
    flag = (soc_flags.RIGHT_LEFT_FLAG,)
    script = [
        soc_events.mnemonic("SetFlag", flag, (soc_events.SCENARIO_FLAG,)),
        soc_events.mnemonic("Nop"),
        select,
        soc_events.clear_flag(*flag),
        select,
    ]
    built = soc_event_prompts.built_prompts([{"Mnemonics": script}])
    assert built == {(True, True): 1, (True, False): 1}
    yes, no = (False, False), (True, False)
    count = Counter
    assert not soc_event_prompts.difference(count({no: 3}), count({no: 2}))
    assert soc_event_prompts.difference(count({yes: 1, no: 2}), count({yes: 2, no: 2}))


def test_event_comparison_excuses_only_the_guarded_chests_two_commands(
    tmp_path: Path,
) -> None:
    """FF1 PR's chest plays its own sound and opens its lid for 0x2421; the lock's sound of that
    event, a second chest sound, and the same omission in another event are still reported."""
    import soc_event_cmp

    lid = {"op": "set_npc_frame", "npc": 29, "frame": 1}
    chest = {"op": "music", "mode": 0, "id": 0x68}
    lock = {"op": "music", "mode": 0, "id": 0x67}
    (tmp_path / "events").mkdir()

    def left_out(event: str, *commands: dict[str, Any], built: int) -> dict[str, int]:
        cmds = [{"at": 8 * i, "size": 8, **c} for i, c in enumerate(commands)]
        data = {"commands": [*cmds, {"at": 99, "size": 4, "op": "end"}]}
        (tmp_path / "events" / f"{event}.json").write_text(json.dumps(data))
        mod = tmp_path / event
        mod.mkdir(exist_ok=True)
        script = {"Mnemonics": [{"mnemonic": "PlaySE"}] * built}
        (mod / f"sc_soc_ev_{event}_96.json").write_text(json.dumps(script))
        (r,) = soc_event_cmp.run(mod, tmp_path)
        return r.left_out

    assert left_out("2421", lid, chest, lock, built=1) == {}
    assert left_out("2421", lid, chest, lock, built=0) == {"music": 1}
    assert left_out("2421", lid, chest, chest, lock, built=1) == {"music": 1}
    assert left_out("2421", {**lid, "npc": 28}, built=0) == {"set_npc_frame": 1}
    other = left_out("2422", lid, chest, lock, built=1)
    assert other == {"set_npc_frame": 1, "music": 1}


def test_event_comparison_reports_a_dropped_pass_of_a_repeat_loop() -> None:
    """A flicker loop run 4 then 3 times (one run of 7 hide-show passes) built as Calls: one Call
    in the middle made a Nop breaks the run in two (longest 3 of 7), reported for both loops even
    where a group total would still reach the floor. A loop of waits alone is not compared."""
    import soc_event_cmp
    import soc_npcs

    def flicker(at: int, count: int) -> list[dict]:
        return [
            {"at": at, "op": "set_repeat", "count": count},
            {"at": at + 4, "op": "unknown_89", "bytes": [255, 255]},
            {"at": at + 8, "op": "delay", "frames": 4},
            {"at": at + 12, "op": "unknown_88", "bytes": [255, 255]},
            {"at": at + 16, "op": "delay", "frames": 4},
            {"at": at + 20, "op": "repeat", "counter": 1, "to": at + 4, "size": 8},
        ]

    commands = [
        *flicker(0, 4),
        *flicker(28, 3),
        {"at": 56, "op": "set_repeat", "count": 5},
        {"at": 60, "op": "delay", "frames": 2},
        {"at": 64, "op": "repeat", "counter": 1, "to": 60, "size": 8},
        {"at": 72, "op": "unknown_96", "bytes": [255, 255]},
        {"at": 76, "op": "end"},
    ]
    event = {"offset": 0, "commands": commands}
    script = soc_npcs.translate(0x233F, commands, "sc_f", npc_number=2).scripts["sc_f"]
    assert soc_event_cmp.loop_check(0x233F, event, [script]) == ([], 1)
    mns = script["Mnemonics"]
    calls = [i for i, m in enumerate(mns) if m["mnemonic"] == "Call"]
    mns[calls[len(calls) // 2]] = {**mns[calls[len(calls) // 2]], "mnemonic": "Nop"}
    passes, _ = soc_event_cmp.loop_check(0x233F, event, [script])
    assert passes == [(4, 4, 7, 3), (32, 3, 7, 3)]


def _audit_tree(
    root: Path, scripts: dict[str, list[tuple]], points: tuple[int, ...] = (1,)
) -> None:
    """A build or export with map 7 (Map_7_1, entity 21, arrival points) and one event script per name."""
    master = root / "master/Assets/GameAssets/Serial/Data/Master"
    master.mkdir(parents=True, exist_ok=True)
    (master / "map.csv").write_text("id,map_name\n7,Map_7_1\n", encoding="utf-8")
    folder = root / "map_7/Assets/GameAssets/Serial/Res/Map/Map_7/Map_7_1"
    folder.mkdir(parents=True, exist_ok=True)
    objs = [{"properties": [{"name": "entity_id", "value": 21}]}] + [
        {
            "properties": [
                {"name": "object_type", "value": 0},
                {"name": "object_id", "value": p},
            ]
        }
        for p in points
    ]
    (folder / "entity_default.json").write_text(
        json.dumps({"layers": [{"objects": objs}]}), encoding="utf-8"
    )
    for name, rows in scripts.items():
        ms = [
            {
                "mnemonic": r[0],
                "operands": {"iValues": list(r[1]), "sValues": list(r[2:])},
                "comment": "",
            }
            for r in rows
        ]
        import soc_events

        local = soc_events.puppet_local(ms)  # as the build declares it
        (folder / f"{name}.json").write_text(
            json.dumps({"Mnemonics": ms, "ScriptLocal": local}), encoding="utf-8"
        )


# FF1 PR's own same-map warp (sc_war_30071_*): the effect and the leader's Hide as puppets, fade, ChangeMap
_WARP = [
    ("Call", (5,)),
    ("FadeOut", (0, 0, 0, 255)),
    ("ChangeMap", (7, 1)),
    ("Exit", ()),
    ("Nop", ()),
    ("SetPuppet", (0, 21, 10)),  # 5
    ("SetPuppet", (1, -1001, 12)),
    ("ExecPuppet", ()),
    ("Return", ()),
    ("Nop", ()),
    ("PlayAnim", ()),  # 10
    ("Exit", ()),
    ("Hide", ()),  # 12
    ("Exit", ()),
]


def _warp_without(*at: int) -> list[tuple]:
    return [("Nop", ()) if i in at else r for i, r in enumerate(_WARP)]


_POLL = [
    ("SetFlag", (662,), "ScenarioFlag1"),
    ("Wait", ()),
    ("Branch", (662, 0, 5), "ScenarioFlag1", "＝", "imm"),
]
_POLL += [
    ("Wait", ()),
    ("Branch", (662, 0, 5), "ScenarioFlag1", "＝", "imm"),
    ("Exit", ()),
]


def test_event_audit_marks_puppets_without_a_local_but_not_pr_own_copies(
    tmp_path: Path,
) -> None:
    """A built script running puppets with no script-local; FF1 PR's own script
    copied whole (it keeps its Name) and a script with its local are not marked."""
    import soc_event_audit

    rows = [("SetPuppet", (0, 21, 2)), ("ExecPuppet", ()), ("Exit", ())]
    _audit_tree(tmp_path / "pr", {"sc_war_7_1": _WARP})
    names = {"sc_soc_ev_1": {}, "sc_soc_ev_2": {"ScriptLocal": [], "Name": "sc_e_1"}}
    names["sc_soc_ev_3"] = {"ScriptLocal": []}  # planted: the local left out
    _audit_tree(tmp_path / "mod", {n: rows for n in names})
    folder = tmp_path / "mod/map_7/Assets/GameAssets/Serial/Res/Map/Map_7/Map_7_1"
    for name, extra in names.items():
        path = folder / f"{name}.json"
        path.write_text(
            json.dumps({**json.loads(path.read_text("utf-8")), **extra}), "utf-8"
        )
    found, _ = soc_event_audit.run(tmp_path / "mod", tmp_path / "pr")
    assert [(a.name, "".join(sorted(a.risks))) for a in found] == [("sc_soc_ev_3", "i")]


def test_event_audit_keeps_the_field_filter_apart_from_the_screens_fade(
    tmp_path: Path,
) -> None:
    dark, dim, clear = (0, 0, 0, 255), (0, 0, 0, 128), (0, 0, 0, 0)
    skip = ("ChangeMap", (1, 2, 0, 1))
    scripts = {
        "sc_soc_ev_1": [("ColorFade", dim), ("Exit", ())],  # left dim
        "sc_soc_ev_2": [("FadeOut", dark), ("ColorFade", clear), skip],  # still black
        "sc_soc_ev_3": [("ColorFade", dim), ("ColorFade", clear), ("Exit", ())],
    }
    import soc_event_audit

    _audit_tree(tmp_path / "pr", {"sc_war_7_1": _WARP})
    _audit_tree(tmp_path / "mod", scripts)
    found, _ = soc_event_audit.run(tmp_path / "mod", tmp_path / "pr")
    risks = {a.name: "".join(sorted(a.risks)) for a in found}
    assert risks["sc_soc_ev_1"] == "d" and "j" in risks["sc_soc_ev_2"]
    assert "sc_soc_ev_3" not in risks


def test_a_script_running_puppets_declares_a_local_and_others_none() -> None:
    """FF1 PR's warp (sc_war_30071_2) declares one script-local; the same script built with
    none stalls at ExecPuppet in the game. Warp pads, balloons, inns: any SetPuppet/ExecPuppet."""
    import soc_event_kinds
    import soc_events

    warp = soc_event_kinds.warp_script((920, 4), None, 35)
    assert warp["ScriptLocal"] == list(soc_events.PUPPET_LOCAL)
    m = soc_events.mnemonic
    plain = soc_events.script(
        [m("Nop", label="Main"), m("ChangeMap", (920, 4)), m("Exit")]
    )
    assert plain["ScriptLocal"] == []
    one = soc_events.script(
        [m("Nop", label="Main"), m("SetPuppet", (0, 5, 3)), m("Exit")]
    )
    assert one["ScriptLocal"] == list(soc_events.PUPPET_LOCAL)


@pytest.mark.parametrize(
    ("rows", "risks", "follows"),
    [
        (
            _WARP,
            "ab",
            True,
        ),  # a copy of PR's order: listed (test first), and it follows the reference
        (_warp_without(1, 2), "ae", None),  # planted: hides the leader and ends
        (_warp_without(2), "ade", None),  # planted: no map change after the fade
        (
            _warp_without(1),
            "ab",
            False,
        ),  # planted: the fade left out: order differs from PR's
        (
            [("ChangeMap", (7, 9)), ("Exit", ())],
            "bg",
            None,
        ),  # planted: no arrival point 9
        (
            [("SetPuppet", (0, 99, 2)), ("ExecPuppet", ()), ("Exit", ())],
            "f",
            None,
        ),  # planted: no entity 99
        (_POLL, "c", None),  # planted: waits on a flag only a plugin clears
        (
            _POLL + [("Calc", (662, 0), "ScenarioFlag1", "←", "imm")],
            "c",
            None,
        ),  # only the waiting script itself clears it: it cannot while it waits
        (
            [
                ("BranchByPlayerDirection", (2, 1, 1, 1)),
                ("Exit", ()),
                ("HidePlayer", ()),
                ("Exit", ()),
            ],
            "ae",
            None,
        ),  # planted: hides the leader on one facing's path only
        ([("Msg", (), "A"), ("Exit", ())], "", None),
        (
            [("ChangeMap", (1, 1)), ("Exit", ())],
            "h",
            None,
        ),  # planted: to the world, return points kept
        ([("RemoveTelepoCache", ()), ("ChangeMap", (1, 1)), ("Exit", ())], "", None),
        (
            [
                ("FadeOut", ()),
                ("ChangeMap", (7, 1, 0, 1)),
                ("FadeIn", ()),
                ("Exit", ()),
            ],
            "bjk",
            None,
        ),  # planted: skipFade with no arrival script, and a fade in after the ChangeMap
        ([("FadeOut", ()), ("ChangeMap", (7, 1, 0, 0)), ("Exit", ())], "b", None),
        (
            [("FadeOut", ()), ("ChangeMap", (7, 1, 0, 1), "sc_war_7_1"), ("Exit", ())],
            "bj",
            None,
        ),  # planted: its arrival script has no fade in
        (
            [("FadeOut", ()), ("ChangeMap", (7, 1, 0, 1), "sc_soc_in"), ("Exit", ())],
            "b",
            None,
        ),  # the arrival script fades in (sc_e_0002_1)
    ],
)
def test_event_audit_lists_scripts_that_can_hang(
    tmp_path: Path, rows: list[tuple], risks: str, follows: object
) -> None:
    import soc_event_audit

    _audit_tree(tmp_path / "pr", {"sc_war_7_1": _WARP})
    _audit_tree(
        tmp_path / "mod",
        {"sc_soc_ev_1": rows, "sc_soc_in": [("FadeIn", ()), ("Exit", ())]},
    )
    found, control = soc_event_audit.run(tmp_path / "mod", tmp_path / "pr")
    assert "".join(sorted(found[0].risks)) == risks if risks else found == []
    assert [a.name for a in control] == ["sc_war_7_1"]
    if follows is not None:
        assert (found[0].reference, found[0].follows) == ("sc_war_7_1", follows)


def test_event_audit_lists_operand_layouts_ff1_pr_never_uses() -> None:
    """The built MsgFunfare had its song in operand 0, FF1 PR's own 19 in operand 2; nothing compared
    operand slots. The planted one is listed (+i0 -i2, unexplained); the fixed one and a copy of FF1 PR's
    own script (it keeps its Name) are not."""
    import soc_event_audit_data
    import soc_event_layouts
    import soc_events

    def funfare(*ints: int) -> dict[str, Any]:
        return soc_events.mnemonic("MsgFunfare", ints, ("MSG",))

    own = [{"Mnemonics": [funfare(0, 0, 84)]}]
    built = [
        ("sc_soc_ev_2371", {"Mnemonics": [funfare(84)]}),  # planted
        ("sc_soc_ev_2370", {"Mnemonics": [funfare(0, 0, 84)]}),
        ("sc_soc_airship", {"Name": "sc_e_0015", "Mnemonics": [funfare(84)]}),
    ]
    found = soc_event_audit_data.odd_layouts(built, own)
    assert [(o.mnemonic, o.key, o.scripts) for o in found] == [
        ("MsgFunfare", "+i0 -i2", {"sc_soc_ev_2371"})
    ]
    assert soc_event_layouts.unexplained(found) == found


def test_event_audit_fails_on_an_unexplained_layout_only_when_strict(
    tmp_path: Path,
) -> None:
    import soc_event_audit

    _audit_tree(tmp_path / "pr", {"sc_war_7_1": [("Wait", ()), ("Exit", ())]})
    _audit_tree(tmp_path / "mod", {"sc_soc_ev_1": [("Wait", (9,)), ("Exit", ())]})
    args = [str(tmp_path / "mod"), "--pr", str(tmp_path / "pr")]
    assert soc_event_audit.main(args) == 0
    assert soc_event_audit.main([*args, "--strict"]) == 1


@pytest.mark.parametrize(
    ("clearer", "marked"),
    [("other", False), ("floor reset", True)],
)
def test_event_audit_wait_ended_only_by_a_floor_reset_is_plugin_only(
    tmp_path: Path, clearer: str, marked: bool
) -> None:
    """Mark c: a script that sets 663 and waits for 663 = 0 (the beavers, 0xC8) is plugin-only when the
    only other write of 663 = 0 is a floor-mark reset block, which runs on arrival from another floor."""
    import soc_event_audit
    import soc_events

    poll = [("SetFlag", (663,), "ScenarioFlag1")] + [
        r for r in _POLL[1:] if r[0] != "SetFlag"
    ]
    poll = [(r[0], (663, *r[1][1:]), *r[2:]) if r[0] == "Branch" else r for r in poll]
    clear = ("Calc", (663, 0), "ScenarioFlag1", "←", "imm")
    if clearer == "other":
        map_rows = [("Nop", ()), clear, ("Exit", ())]
    else:
        mark = soc_events.FloorMark(3, 670, 2, (620, 663))
        body = soc_events.floor_mark_body(mark)
        map_rows = [("Nop", ()), ("SysCall", ())] + [
            (m["mnemonic"], tuple(m["operands"]["iValues"][:3]),
             *[v for v in m["operands"]["sValues"] if v])
            for m in body
        ] + [("Exit", ())]  # fmt: skip
    _audit_tree(tmp_path / "pr", {"sc_war_7_1": _WARP})
    _audit_tree(tmp_path / "mod", {"sc_soc_ev_2346_c8_n00": poll, "sc_map_7": map_rows})
    found, _ = soc_event_audit.run(tmp_path / "mod", tmp_path / "pr")
    beaver = [a for a in found if a.name == "sc_soc_ev_2346_c8_n00"]
    assert bool(beaver and "c" in beaver[0].risks) == marked


@pytest.mark.parametrize(
    ("mode", "timer", "name", "colour", "seconds"),
    [
        (0, 2, "FadeOut", (0, 0, 0, 255), 0.267),  # measured: 16 frames to black
        (1, 2, "FadeIn", (0, 0, 0, 255), 0.267),
        (2, 10, "FadeOut", (255, 255, 255, 255), 1.333),  # 80 frames to white
        (3, 10, "FadeIn", (255, 255, 255, 255), 1.333),
        (4, 20, "FadeOut", (0, 0, 0, 255), -2.667),  # the event goes on at once
        (5, 10, "FadeIn", (0, 0, 0, 255), -1.333),
        (6, 1, "FadeOut", (255, 255, 255, 255), -0.133),
        (7, 0, "FadeIn", (255, 255, 255, 255), -0.017),  # timer 0: one frame
    ],
)
def test_a_fade_is_ff1_prs_fade_with_dawn_of_souls_length(
    mode: int, timer: int, name: str, colour: tuple[int, ...], seconds: float
) -> None:
    import soc_event_kinds

    (mn,) = soc_event_kinds.fade({"op": "fade", "mode": mode, "timer": timer})
    assert mn["mnemonic"] == name
    assert tuple(mn["operands"]["iValues"][:4]) == colour
    assert mn["operands"]["rValues"][0] == seconds


def test_dancers_warps_are_warp_scripts_on_the_route() -> None:
    """0x99's warp (effect, wait, a load_map by the route flags) is FF1 PR's warp tile whose
    arrival follows the route flag, not a door."""
    import soc_dungeon

    def warp(at: int, x: int, y: int) -> list[dict[str, Any]]:
        return [
            {"at": at, "op": "unknown_68", "bytes": [0, 255]},
            {"at": at + 4, "op": "delay", "frames": 35},
            {"at": at + 8, "op": "load_map", "map": 0x99, "x": x, "y": y},
            {"at": at + 12, "op": "end"},
        ]

    picks = [
        {"at": 100 + 16 * f, "op": "check_flag", "flag": f, "bank": "soul_of_chaos",
         "condition": "jump_if_clear", "to": 116 + 16 * f}
        for f in range(4)
    ]  # fmt: skip
    jumps = [
        {"at": 108 + 16 * f, "op": "jump", "to": 0 if f < 2 else 20} for f in range(4)
    ]
    commands = sorted(
        [*warp(0, 46, 18), *warp(20, 82, 9), *picks, *jumps, {"at": 164, "op": "end"}],
        key=lambda c: c["at"],
    )
    event = {"id": 0x2493, "offset": 100, "commands": commands}
    points = {(46, 18): 2, (82, 9): 3}
    script = soc_dungeon.route_warp(
        {"id": 0x99}, event, lambda c: (933, points[(c["x"], c["y"])])
    )
    ms = script["Mnemonics"]
    names = [m["mnemonic"] for m in ms]
    branch = ms[names.index("Branch")]["operands"]["iValues"]
    assert branch[:2] == [soc_dungeon.ROUTE_FLAGS[0], 1]
    changes = [m["operands"]["iValues"][:2] for m in ms if m["mnemonic"] == "ChangeMap"]
    assert changes == [[933, 2], [933, 3]]
    assert names.index("FadeOut") < names.index("Branch")
    assert soc_dungeon.route_warp({"id": 0x98}, event, lambda c: (0, 0)) is None


def test_the_balloon_stands_half_a_cell_right_and_before_the_leader() -> None:
    """0x23's own bytes put it 8 px right and 16 up; the 16 are SetPos's cell above."""
    import soc_event_kinds

    c = {"op": "unknown_23", "bytes": [255, 254, 8, 0, 240, 255, 180, 0, 136, 1]}
    x, y, front = soc_event_kinds.balloon_offset(c)
    assert (x, y) == (8, 0)
    # the party beside the talker stands a row nearer than the balloon's cell
    assert front > soc_event_kinds.ROW_DEPTH + soc_event_kinds.LEADER_FRONT


def test_a_balloon_goes_over_its_npc_until_the_line() -> None:
    """0x23 with byte 3 0xFE puts Dawn of Souls' "!" over the NPC whose event runs and takes
    it away before the line; the placeholder becomes that NPC's entity."""
    import soc_event_kinds
    import soc_npcs
    import soc_trial

    commands = [
        {
            "at": 0,
            "op": "unknown_23",
            "bytes": [255, 254, 8, 0, 240, 255, 180, 0, 136, 1],
        },
        {"at": 12, "op": "delay", "frames": 30},
        {"at": 16, "op": "load_text", "string": "A made-up line!"},
        {"at": 24, "op": "end"},
    ]
    tr = soc_npcs.translate(0x2364, commands, "sc_b", npc_number=3)
    ms = tr.scripts["sc_b"]["Mnemonics"]
    pos = [m["operands"]["iValues"][:5] for m in ms if m["mnemonic"] == "SetPos"]
    # taken off the map: SetPos reads -1 as "keep this coordinate", so (-1, -1) moves nothing
    assert pos == [[*soc_event_kinds.ABOVE, soc_trial.npc_ref(3)], [-3, 0, 0, 0, 0]]
    names = [m["mnemonic"] for m in ms]
    calls = [i for i, n in enumerate(names) if n == "Call"]
    assert calls[0] < names.index("Wait") < calls[1] < names.index("Msg")
    assert tr.skipped == []
    soc_trial.resolve(
        tr.scripts, {soc_event_kinds.BALLOON_REF: 70, soc_trial.npc_ref(3): 41}
    )
    put = next(m for m in ms if m["mnemonic"] == "SetPos")
    assert put["operands"]["iValues"][4] == 41
    import soc_deals

    assert soc_deals.per_npc_name("sc_soc_ev_2364_b7", 2) == "sc_soc_ev_2364_b7_at_n02"


def test_the_giants_ruby_is_put_on_the_leader_and_drifts_by_its_shifts() -> None:
    """0x2362: add_npc of sprite 0x58 on the leader's stand-in, shifted (+1, -1) px every 4
    frames 8 times, then removed: SetPos onto the leader and away, the shifts as the plugin's path
    (y up), the comparison counting none of them left out."""
    import soc_event_cmp
    import soc_event_kinds
    import soc_npcs

    shift = [
        {"at": 20, "op": "shift_npc", "npc": 15, "axis": "x", "pixels": 1},
        {"at": 28, "op": "shift_npc", "npc": 15, "axis": "y", "pixels": -1},
        {"at": 36, "op": "delay", "frames": 4},
    ]
    commands = [
        {"at": 0, "op": "add_npc", "sprite": 0x58, "npc": 15, "where": 32},
        {"at": 8, "op": "set_repeat", "count": 8},
        *shift,
        {"at": 40, "op": "repeat", "counter": 1, "to": 20},
        {"at": 48, "op": "delay", "frames": 30},
        {"at": 52, "op": "remove_npc", "npc": 15, "mode": 0},
        {"at": 56, "op": "end"},
    ]
    tr = soc_npcs.translate(0x2362, commands, "sc_g", npc_number=0)
    ms = [m for s in tr.scripts.values() for m in s["Mnemonics"]]
    pos = [m["operands"]["iValues"][:5] for m in ms if m["mnemonic"] == "SetPos"]
    assert pos == [
        [*soc_event_kinds.SET_POS_ON, soc_event_kinds.LEADER],
        [-3, 0, 0, 0, 0],
    ]
    assert tr.drifts[soc_event_kinds.DRIFT_REF] == [
        [4 * i, i + 1, i + 1] for i in range(8)
    ]
    assert tr.skipped == []
    gba = soc_event_cmp.kind_counts(
        soc_event_cmp.reachable({"commands": commands, "offset": 0})
    )
    built = soc_event_cmp.script_counts(tr.scripts["sc_g"])
    assert not soc_event_cmp.compare("sc_g", 0x2362, gba, built).content()
    import soc_fieldsprites

    assert 0x58 in soc_fieldsprites.DOS_ART


def test_the_finder_bows_the_head_before_the_item_is_held_up() -> None:
    """0x2370: the stand-in's frame 16 is the leader looking down with the eyes shut (seen in
    BizHawk): FF1 PR's own look_down on the leader, over when frame 0 comes, then the item pose."""
    import soc_npcs

    commands = [
        {"at": 0, "op": "load_pc_sprite", "member": 0, "position_mode": 1},
        {"at": 8, "op": "set_npc_frame", "npc": 32, "frame": 16},
        {"at": 12, "op": "delay", "frames": 30},
        {"at": 16, "op": "set_npc_frame", "npc": 32, "frame": 0},
        {"at": 20, "op": "delay", "frames": 40},
        {"at": 24, "op": "set_npc_frame", "npc": 32, "frame": 33},
        {"at": 28, "op": "load_text", "string": "Behind the crate!"},
        {"at": 36, "op": "remove_npc", "npc": 32, "mode": 0},
        {"at": 40, "op": "end"},
    ]
    tr = soc_npcs.translate(0x2370, commands, "sc_f", npc_number=2)
    anims = [
        m["operands"]["sValues"][0]
        for m in tr.scripts["sc_f"]["Mnemonics"]
        if m["mnemonic"] in ("PlayAnim", "CueAnim")
    ]
    assert anims == ["look_down", "front_stop", "right_hand_up", "front_stop"]
    assert tr.skipped == []


@pytest.mark.parametrize(
    ("name", "times", "fault"),
    [
        ("Get treasure", -1, "no clip"),  # FF1 PR's scripts carry this one themselves
        ("look_down", 1, "waits"),  # cut short by the next pose, it never ends
        ("", 0, "waits"),
        ("look_down", -1, None),
    ],
)
def test_a_party_pose_has_a_clip_and_does_not_wait(
    name: str, times: int, fault: str | None
) -> None:
    """A name no clip or Animations entry defines shows nothing, and a pose that waits for
    its end holds the event for good once the next one replaces it (973, 2026-12-21)."""
    import soc_events

    m = soc_events.mnemonic
    body = [
        m("SetPuppet", (0, -1001, 2)),
        m("Exit"),
        m("Nop"),
        m("PlayAnim", (0, times), (name,)),
        m("Exit"),
    ]
    if fault is None:
        assert soc_events.script(body)["Animations"] == []
    else:
        with pytest.raises(ValueError, match=fault):
            soc_events.script(body)


@pytest.mark.parametrize(
    ("facing", "anims"),
    [
        (
            0,
            [],
        ),  # up: the back stays turned, FF1 PR has no picture of it with a hand out
        (1, ["right_hand_up", "front_stop"]),
        (2, ["right_hand_up", "front_stop"]),
        (3, ["right_hand_up", "front_stop"]),
    ],
)
def test_a_part_is_handed_over_by_the_leaders_facing(
    facing: int, anims: list[str]
) -> None:
    """0x236E: 0x61 picks the stand-in's frame by the leader's facing (29 up, 34 right, 30
    left, 27 down), as FF1 PR's BranchByPlayerDirection (up, right, down, left) does; a leader who
    faces the robot above keeps its back turned to the end. Run by following the script."""
    import soc_npcs

    def frame(at: int, n: int) -> dict[str, Any]:
        return {"at": at, "op": "set_npc_frame", "npc": 32, "frame": n}

    commands = [
        {"at": 0, "op": "load_pc_sprite", "member": 0, "position_mode": 1},
        {
            "at": 8,
            "op": "jump_by_facing",
            "to_if_up": 32,
            "to_if_right": 40,
            "to_if_left": 48,
        },
        frame(24, 27),
        {"at": 28, "op": "jump", "to": 52},
        frame(32, 29),
        {"at": 36, "op": "jump", "to": 52},
        frame(40, 34),
        {"at": 44, "op": "jump", "to": 52},
        frame(48, 30),
        {"at": 52, "op": "load_text", "string": "You put it all down."},
        {"at": 60, "op": "remove_npc", "npc": 32, "mode": 0},
        {"at": 64, "op": "end"},
    ]
    tr = soc_npcs.translate(0x236E, commands, "sc_h", npc_number=0)
    ms = tr.scripts["sc_h"]["Mnemonics"]
    seen, said, at = [], 0, 0
    while ms[at]["mnemonic"] != "Exit":
        name, ints = ms[at]["mnemonic"], ms[at]["operands"]["iValues"]
        if name == "BranchByPlayerDirection":
            at = ints[facing]
            assert ms[at]["mnemonic"] == "Nop"  # what a jump lands on does not run
            continue
        if name == "Jump":
            at = ints[0]
            assert ms[at]["mnemonic"] == "Nop"
            continue
        if name == "Call":
            body = ms[ints[0] + 1]["operands"]["iValues"][2] + 1
            while ms[body]["mnemonic"] != "Exit":
                seen += [s for s in ms[body]["operands"]["sValues"] if s]
                body += 1
        said += name == "Msg"
        at += 1
    assert (seen, said) == (anims, 1)
    assert tr.skipped == []


@pytest.mark.parametrize(
    ("name", "tag"),
    [
        ("sc_soc_ev_236c_b7", "B7"),
        ("sc_soc_ev_236c_b7_at_n02", "B7"),  # a per-dwarf copy keeps its parent's keys
        ("sc_soc_ev_2370_c1_k5", "K5"),
    ],
)
def test_a_dealt_scripts_keys_never_read_as_an_npcs_msgset_line(
    name: str, tag: str
) -> None:
    import soc_deals
    import soc_languages

    assert soc_deals.variant_tag(name) == tag
    assert soc_languages.MSGSET_KEY.search(f"MSG_SOC_EV_236C_{tag}_2") is None


@pytest.mark.parametrize(
    ("sound", "played", "pauses"), [(0x92, "PlaySE", False), (0x21, "PlayBGM", True)]
)
def test_only_a_jingle_pauses_the_music(sound: int, played: str, pauses: bool) -> None:
    """A short sound plays over the map's music; a jingle still pauses it."""
    import soc_event_cmp
    import soc_npcs

    commands = [
        {"at": 0, "op": "music", "mode": 5, "id": 4},
        {"at": 8, "op": "music", "mode": 0, "id": sound},
        {"at": 16, "op": "music", "mode": 6, "id": 0xFFFF},
        {"at": 24, "op": "music", "mode": 4, "id": 4},
        {"at": 32, "op": "end"},
    ]
    mns = soc_npcs.translate(0x233E, commands, "sc_s").scripts["sc_s"]["Mnemonics"]
    count = Counter(m["mnemonic"] for m in mns)
    assert count[played] == 1
    assert (count["PauseBGM"] > 0) == pauses
    assert (soc_event_cmp.kind_counts(commands)["music:fade"] > 0) == pauses


@pytest.mark.parametrize(
    ("between", "sound", "seconds"),
    [
        (
            [],
            0x92,
            0,
        ),  # no frame since it started: Dawn of Souls' wait does not hold (0x2362)
        ([("delay", {"frames": 36})], 0x92, 1.0),  # 60 of its 96 frames are left
        (
            [("fade", {"mode": 2, "timer": 2})] * 2,
            0xBB,
            2.42,
        ),  # the learned spells' heal (0x2351)
        ([("delay", {"frames": 200})], 0x92, 0),  # over
        (
            [("delay", {"frames": 10}), ("show_dialog", {})],
            0x92,
            0,
        ),  # a line read meanwhile
        ([("delay", {"frames": 10})], 0x21, 0),  # the jingle's own SyncBGM has waited
    ],
)
def test_an_event_waits_for_the_rest_of_dawn_of_souls_effect(
    between: list[tuple[str, dict[str, Any]]], sound: int, seconds: float
) -> None:
    """Not for FF1 PR's own sound, whose length is its own."""
    import soc_npcs

    event = [
        {"op": "music", "mode": 0, "id": sound},
        *({"op": op, **more} for op, more in between),
        {"op": "music", "mode": 9, "id": 0xFFFF},
        {"op": "end"},
    ]
    event = [{"at": 8 * i, **c} for i, c in enumerate(event)]
    script = soc_npcs.translate(0x2362, event, "sc_s").scripts["sc_s"]
    waits = [
        m["operands"]["rValues"][0]
        for m in script["Mnemonics"]
        if m["mnemonic"] == "Wait"
    ]
    own = [round(more["frames"] / 60, 2) for op, more in between if op == "delay"]
    assert waits == own + [seconds] * (seconds > 0)
    assert all(m["mnemonic"] != "SyncSE" for m in script["Mnemonics"])


@pytest.mark.parametrize("sound", [0x92, 0x21])  # an effect; a jingle
def test_an_event_holds_until_the_music_has_faded(sound: int) -> None:
    """Toy Town's white (0x23C2: fade 5, white 8 frames, wait 6) lasts the music's 64 frames, also
    where the effect plays over the music, and the comparison misses the wait when it is lost."""
    import soc_event_cmp
    import soc_npcs

    commands = [
        {"at": 0, "op": "music", "mode": 5, "id": 4},
        {"at": 8, "op": "fade", "mode": 2, "timer": 1},
        {"at": 16, "op": "music", "mode": 6, "id": 0xFFFF},
        {"at": 24, "op": "music", "mode": 0, "id": sound},
        {"at": 32, "op": "music", "mode": 6, "id": 0xFFFF},  # faded already
        {"at": 40, "op": "music", "mode": 4, "id": 4},
        {"at": 48, "op": "end"},
    ]
    script = soc_npcs.translate(0x23C2, commands, "sc_s").scripts["sc_s"]
    timed = {"FadeOut", "Wait", "PauseBGM"}
    seen = [
        (m["mnemonic"], m["operands"]["rValues"][0])
        for m in script["Mnemonics"]
        if m["mnemonic"] in timed
    ]
    pause = [("PauseBGM", 1.07)] if sound == 0x21 else []
    assert seen == [*pause, ("FadeOut", 0.133), ("Wait", 0.93), *pause]
    original = soc_event_cmp.kind_counts(commands)
    built = soc_event_cmp.script_counts(script)
    assert soc_event_cmp.compare("s", 0x23C2, original, built).left_out == {}
    del built["Wait"]
    lost = soc_event_cmp.compare("s", 0x23C2, original, built).left_out
    assert lost == {"delay": 1}


def test_a_music_fades_rest_counts_walks_and_the_way_there() -> None:
    from soc_event_kinds import music_waits

    fade_out = {"at": 0, "op": "music", "mode": 5, "id": 8}  # 128 frames
    hold = {"at": 40, "op": "music", "mode": 6}
    walks = [
        {"at": 8, "op": "move_npc", "tiles": 1, "speed": 3},
        {"at": 16, "op": "move_npc", "tiles": 1, "speed": 1},
    ]
    waited = {"at": 24, "op": "unknown_04"}
    # both walk at once, the longer 96 frames; unwaited, they take no time of the event's
    assert music_waits([fade_out, *walks, waited, hold]) == {40: 32}
    assert music_waits([fade_out, *walks, hold]) == {40: 128}
    # a delay that a jump passes is not waited
    past = {"at": 32, "op": "delay", "frames": 64}
    for op in ("jump", "check_flag"):
        assert music_waits([fade_out, {"at": 8, "op": op, "to": 40}, past, hold]) == {
            40: 128
        }


def test_a_wait_that_does_not_hold_leaves_the_effect_sounding() -> None:
    from soc_event_kinds import effect_waits

    play = {"at": 0, "op": "music", "mode": 0, "id": 0x92}  # 96 frames
    first, last = ({"at": at, "op": "music", "mode": 9} for at in (8, 32))
    delay = {"at": 16, "op": "delay", "frames": 10}
    assert effect_waits([play, first, delay, last]) == {8: 0, 32: 86}
    # two ways to the wait: the one on which it holds
    jump = {"at": 8, "op": "check_flag", "to": 32}
    assert effect_waits([play, jump, delay, last]) == {32: 86}


def test_a_sound_kept_in_a_slot_nobody_declares_is_refused() -> None:
    """The script would stop at that PlaySE and the event never end."""
    import soc_events

    m = soc_events.mnemonic
    warp = [m("SetPuppet", (0, -1001, 0)), m("PlaySE", (166, 1))]  # FF1 PR's slot 0
    assert soc_events.script(warp)["ScriptLocal"] == [*soc_events.PUPPET_LOCAL]
    with pytest.raises(ValueError):
        soc_events.script([m("PlaySE", (115, 1, 0))])


def test_the_inns_scene_keeps_dawn_of_souls_clock() -> None:
    """Walks at the speeds' own frames a cell, the hop at 4 pixels a frame; a wait beside a walk
    takes only what the walk leaves, the dark is full before the light comes back, and the tune
    has ended before the map's music does come back."""
    import soc_inn_scene

    def npc(op: str, **more: Any) -> dict[str, Any]:
        return {"op": op, "npc": 32, "tiles": 1, "direction": "left", **more}

    scene = soc_inn_scene.translate(
        [
            {"at": 0, "op": "music", "mode": 5, "id": 4},
            {"at": 8, "op": "music", "mode": 10, "id": 65535},
            {"op": "music", "mode": 0, "id": soc_inn_scene.SLEEP_TUNE},
            {"op": "fade", "mode": 4, "timer": 20},
            npc("move_npc", speed=2),
            {"op": "unknown_04"},
            {"op": "unknown_3f"},
            {"op": "fade", "mode": 5, "timer": 20},
            npc("move_npc", speed=3),
            {"op": "delay", "frames": 80},
            {"op": "music", "mode": 9, "id": 65535},
            {"op": "unknown_08", "bytes": [32, 252, 4, 0, 255, 255]},
            {"op": "delay", "frames": 30},
        ],
        0,
    )
    seen = [
        (m["mnemonic"], m["operands"]["rValues"][0])
        for m in scene.main
        if m["mnemonic"] != "Call"
    ]
    assert seen == [
        ("PauseBGM", 1.07),  # 64 frames of fade, waited for
        ("Wait", 1.07),
        ("PlayBGM", 0.0),
        ("FadeOut", -2.667),
        ("Wait", 1.72),  # 160 frames less the 57 of the walk
        ("FadeIn", -2.667),
        ("Wait", 0.87),  # 80 less 28
        ("SyncBGM", 0.0),
        ("Wait", 0.38),  # 30 less 7
    ]
    moves = [
        m["operands"]["iValues"][:3]
        for _, acts in scene.blocks
        for _, body in acts
        for m in body
        if m["mnemonic"] == "Move"
    ]
    assert moves == [[3, 1, 3], [3, 1, 1], [0, 1, 4], [2, 1, 4]]


def test_an_inn_whose_jingle_lost_its_pause_is_reported() -> None:
    """The inns' night jingle (0x15) pauses the map's music as the other jingles do."""
    import soc_event_cmp

    inn = soc_event_cmp.kind_counts(
        {"at": 8 * i, "op": "music", "mode": mode, "id": sound}
        for i, (mode, sound) in enumerate([(5, 4), (0, 0x15), (4, 4)])
    )
    for pauses, lost in ((2, {}), (0, {"music:fade": 1})):
        built = Counter({"PlayBGM": 1, "PauseBGM": pauses})
        assert soc_event_cmp.compare("inn", 0x233C, inn, built).left_out == lost


def test_a_lost_souls_flicker_is_its_loops_unrolled_as_hide_and_show() -> None:
    """0x19 Loop runs its body ``count`` times (handler 0x0805D238); the beaten soul's
    0x89/0x88 inside it hide and show the event's own NPC. The loop is unrolled, each turn its
    Hide, Wait, Show, Wait, and the comparison counts each Call into the shared blocks."""
    import soc_event_cmp
    import soc_event_kinds
    import soc_npcs

    commands = [
        {"at": 0, "op": "jump", "to": 8},
        {"at": 4, "op": "end"},
        {"at": 8, "op": "set_repeat", "count": 3, "size": 4},
        {"at": 12, "op": "unknown_89", "bytes": [255, 255]},
        {"at": 16, "op": "delay", "frames": 6},
        {"at": 20, "op": "unknown_88", "bytes": [255, 255]},
        {"at": 24, "op": "delay", "frames": 6},
        {"at": 28, "op": "repeat", "counter": 1, "to": 12, "size": 8},
        {"at": 36, "op": "end"},
    ]
    assert [(n, len(b)) for n, b in soc_event_kinds.loops(commands)] == [(3, 4)]
    flat = soc_event_kinds.unroll_repeats(commands)
    ops = [c["op"] for c in flat if c["op"] in ("unknown_88", "unknown_89")]
    assert ops == ["unknown_89", "unknown_88"] * 3
    assert [c["at"] for c in flat] == sorted(c["at"] for c in flat)
    tr = soc_npcs.translate(0x233E, commands, "sc_s", npc_number=2)
    counts = soc_event_cmp.script_counts(tr.scripts["sc_s"])
    assert (counts["Hide"], counts["Show"], counts["Wait"]) == (3, 3, 6)
    # each hide or show takes FF1 PR a frame: the wait after it is Dawn of Souls' 6 frames less one
    waits = {
        m["operands"]["rValues"][0]
        for m in tr.scripts["sc_s"]["Mnemonics"]
        if m["mnemonic"] == "Wait"
    }
    assert len(waits) == 1
    assert 4 / 60 < waits.pop() < 5 / 60
    # one hide gives back one frame, to the first delay after it only
    twice = [commands[3], {"at": 14, "op": "delay", "frames": 1}, commands[4]]
    tr = soc_npcs.translate(0x233E, [*twice, commands[-1]], "sc_s", npc_number=2)
    (last,) = [m for m in tr.scripts["sc_s"]["Mnemonics"] if m["mnemonic"] == "Wait"]
    assert last["operands"]["rValues"][0] == 0.1
    assert "unknown_88" not in tr.skipped and "unknown_89" not in tr.skipped


def test_a_talker_that_walks_off_moves_and_is_hidden() -> None:
    """Toy Town's child (0x23C2) walks 6 down and is removed (mode 0, until the map is loaded
    again): a Move on that NPC, then its Hide; no gone flag (it is not removed for good)."""
    import soc_npcs

    commands = [
        {"at": 0, "op": "move_npc", "npc": 0, "tiles": 6, "speed": 5, "direction": "down"},
        {"at": 12, "op": "unknown_04", "bytes": [255, 255]},
        {"at": 16, "op": "remove_npc", "npc": 0, "mode": 0},
        {"at": 20, "op": "end"},
    ]  # fmt: skip
    tr = soc_npcs.translate(0x23C2, commands, "sc_c", npc_number=4)
    mns = tr.scripts["sc_c"]["Mnemonics"]
    acts = [m["mnemonic"] for m in mns if m["mnemonic"] in ("Move", "Hide", "SetFlag")]
    assert acts == ["Move", "Hide"]
    move = next(m for m in mns if m["mnemonic"] == "Move")
    assert move["operands"]["iValues"][:3] == [2, 6, 2]  # speed 5: twice the player's
    assert tr.skipped == []


@pytest.mark.parametrize(
    ("command", "look"),
    [
        ({"op": "unknown_21", "bytes": [0, 3]}, 3),  # state 3: faces left
        ({"op": "unknown_21", "bytes": [0, 2]}, 1),  # state 2: right
        ({"op": "set_npc_frame", "npc": 0, "frame": 6}, 3),  # the giant's frame 6: left
        ({"op": "set_npc_frame", "npc": 0, "frame": 2}, 0),  # frame 2: its back (up)
    ],
)
def test_a_talkers_pose_is_ff1_prs_look_at(command: dict[str, Any], look: int) -> None:
    """0x21's states and 0x1F's held frames on the talker are facings (map order: down, up,
    right, left; frame 4 faces right on the giant and the robots): FF1 PR's LookAt on that
    NPC. 0x20 lets the held frame go: back to the state's facing, which is the way the NPC
    stands on its map (the giant: right) until a 0x21 changes it."""
    import soc_npcs

    commands = [
        {"at": 0, **command},
        {"at": 4, "op": "unknown_20", "bytes": [0, 255]},
        {"at": 8, "op": "end"},
    ]
    tr = soc_npcs.translate(0x2362, commands, "sc_g", npc_number=2, npc_facing="right")
    looks = [
        m["operands"]["iValues"][0]
        for m in tr.scripts["sc_g"]["Mnemonics"]
        if m["mnemonic"] == "LookAt"
    ]
    back = (
        1 if command["op"] == "set_npc_frame" else look
    )  # the map's, or the state's own
    assert looks == [look, back]


def test_the_giants_scene_poses_after_his_line_and_steps_with_the_sound() -> None:
    """0x2362: the stand-in's item frame (34) comes after the first line, so FF1 PR's pose
    does; its facing frames end the pose and turn the leader; each step's footstep (4 frames in,
    before the 0x04 that waits for the walk) runs beside the Move, not after it."""
    import soc_npcs
    import soc_trial

    step = [
        {"at": 40, "op": "move_npc", "npc": 0, "tiles": 1, "speed": 2, "direction": "up"},
        {"at": 52, "op": "delay", "frames": 4},
        {"at": 56, "op": "music", "mode": 0, "id": 0x86},
        {"at": 64, "op": "unknown_04", "bytes": [255, 255]},
    ]  # fmt: skip
    commands = [
        {"at": 0, "op": "load_pc_sprite", "member": 0, "position_mode": 1},
        {"at": 8, "op": "set_npc_frame", "npc": 32, "frame": 4},
        {"at": 12, "op": "load_text", "string": "You have brought it!?"},
        {"at": 20, "op": "set_npc_frame", "npc": 32, "frame": 34},
        {"at": 24, "op": "delay", "frames": 30},
        {"at": 28, "op": "set_npc_frame", "npc": 32, "frame": 4},
        {"at": 32, "op": "set_npc_frame", "npc": 32, "frame": 16},
        {"at": 36, "op": "set_npc_frame", "npc": 32, "frame": 0},
        *step,
        {"at": 68, "op": "remove_npc", "npc": 0, "mode": 0},
        # the leader shown again and his stand-in taken away by his member number
        {"at": 72, "op": "show_leader", "visible": True},
        {"at": 76, "op": "remove_npc", "npc": 0, "mode": 1},
        {"at": 80, "op": "end"},
    ]
    tr = soc_npcs.translate(0x2362, commands, "sc_g", npc_number=0)
    ms = tr.scripts["sc_g"]["Mnemonics"]
    # the giant is gone on later loads because his map's start-up takes his event's object out
    # (not because of the stand-in's removal): then his gone flag is set where he leaves
    start_up = [{"at": 0, "op": "remove_trigger", "event": 0x2362}]
    assert soc_npcs.leaves_for_good(commands, start_up, 0x2362)
    assert not soc_npcs.leaves_for_good(commands, [], 0x2362)
    assert "SetFlag" not in [m["mnemonic"] for m in ms] and tr.skipped == []
    gone = soc_npcs.translate(
        0x2362, commands, "sc_g", npc_number=0, stays_gone=True
    ).scripts["sc_g"]["Mnemonics"]
    flags = [i for i, m in enumerate(gone) if m["mnemonic"] == "SetFlag"]
    assert [gone[i]["operands"]["iValues"][0] for i in flags] == [
        soc_trial.gone_flag(0)
    ]
    assert gone[flags[0] + 1]["mnemonic"] == "Call"  # his Hide

    def block(call: dict[str, Any]) -> list[list[str]]:
        """Each puppet's mnemonics in the block a Call runs."""
        at = call["operands"]["iValues"][0] + 1
        out = []
        while ms[at]["mnemonic"] == "SetPuppet":
            k = ms[at]["operands"]["iValues"][2] + 1
            names = []
            while ms[k]["mnemonic"] != "Exit":
                names.append(ms[k]["mnemonic"])
                k += 1
            out.append(names)
            at += 1
        return out

    main = ms[: next(i for i, m in enumerate(ms) if m["mnemonic"] == "Exit")]
    flow = [
        m["mnemonic"] if m["mnemonic"] != "Call" else block(m)
        for m in main
        if m["mnemonic"] in ("Call", "Msg", "Wait", "PlaySE")
    ]
    assert flow == [
        [["LookAt"]],  # the leader faces right
        "Msg",
        [["PlayAnim"]],  # the pose, after the line
        "Wait",
        [["CueAnim", "LookAt"]],  # over: right again
        [["PlayAnim"]],  # the head bowed
        [["CueAnim", "LookAt"]],  # up again, facing down
        [["Move"], ["Wait", "PlaySE"]],  # the footstep inside the step
        [["Hide"]],
    ]


def test_start_up_poses_by_path_and_built_into_npcs() -> None:
    """A start-up's poses walked on every path; the fixed facing ones become the NPC's direction
    (still for a held frame), a pose behind a flag and an action frame are left alone."""
    import soc_npcs
    import soc_poses
    import soc_trial

    cmds = [
        {
            "at": 0,
            "op": "check_flag",
            "flag": 0,
            "bank": "soul_of_chaos",
            "condition": "jump_if_set",
            "to": 8,
        },
        {"at": 4, "op": "set_npc_frame", "npc": 1, "frame": 0},
        {"at": 8, "op": "set_npc_frame", "npc": 2, "frame": 5},
        {"at": 12, "op": "set_npc_frame", "npc": 3, "frame": 8},
        {"at": 16, "op": "unknown_21", "bytes": [4, 1]},
        {"at": 20, "op": "end"},
    ]
    assert len(soc_poses.paths(cmds)) == 2
    fixed = soc_poses.fixed_poses(cmds)
    assert (fixed[2].facing, fixed[2].held) == ("right", True)
    assert fixed[3].facing is None  # frame 8: an action pose
    assert (fixed[4].facing, fixed[4].held) == ("up", False)
    assert list(soc_poses.flagged_poses(cmds)) == [1]
    gba = {
        "init_commands": cmds,
        "npcs": [
            {"x": x, "y": 0, "speed": 2, "facing": 0, "sprite": 0x2C} for x in range(5)
        ],
        "sprite_states": {0x2C: [[0, 1], [2, 3], [4, 5], [6, 7]], 0x85: [[0], [1]]},
    }
    things = [
        soc_npcs.Thing(
            soc_npcs.OBJ_NPC, x, 0, 1, "", False, soc_npcs.FACING[0], 2, ref=x
        )
        for x in range(5)
    ]
    # NPC 1's held frame only while task flag 0 is clear (0xC1's broken robot): a still copy and
    # its walking copy, shown by the flag; a still NPC already facing that way needs none (0x78)
    switched = soc_poses.switched_npcs(gba, soc_npcs.flag_of)
    assert list(switched) == [1] and switched[1].value == 0
    still = {**gba, "npcs": [{**n, "speed": 0} for n in gba["npcs"]]}
    assert soc_poses.switched_npcs(still, soc_npcs.flag_of) == {}
    # the scrap robot 0x85: one picture a state, wreck poses, not facings: no pose is a facing
    scrap = {**gba, "npcs": [{**n, "sprite": 0x85} for n in gba["npcs"]]}
    assert soc_poses.switched_npcs(scrap, soc_npcs.flag_of) == {}
    assert [
        t.direction
        for t in soc_poses.pose_things(things, scrap, soc_npcs.FACING, soc_npcs.OBJ_NPC)
    ] == [soc_npcs.FACING[0]] * 5
    posed = soc_poses.pose_things(
        things, gba, soc_npcs.FACING, soc_npcs.OBJ_NPC, switched, lambda r: -r - 100
    )
    assert [(t.direction, t.speed, t.ref) for t in posed] == [
        (soc_npcs.FACING[0], 2, 0),
        (soc_npcs.FACING[0], 0, 1),  # behind a flag: the still copy
        (soc_npcs.FACING[0], 2, -101),  # and the walking one
        (soc_npcs.FACING[2], 0, 2),  # held frame 5: right, still
        (soc_npcs.FACING[0], 2, 3),  # action frame: unchanged
        (soc_npcs.FACING[1], 2, 4),  # state 1: up, still stepping
    ]
    # only a held one keeps its facing when spoken to
    template = {"properties": [{"name": "eye_contact", "type": "bool", "value": True}]}
    placed = [
        soc_npcs.place(template, t.x, t.y, 1, soc_npcs.npc_values(t), "") for t in posed
    ]
    assert [o["properties"][0]["value"] for o in placed] == [
        *(True, False, True, False, True, True)
    ]
    assert [c[:2] for c in soc_dungeon.switched_checks(gba)] == [
        (soc_npcs.flag_of({"bank": "soul_of_chaos", "flag": 0}), 0),
        (soc_npcs.flag_of({"bank": "soul_of_chaos", "flag": 0}), 1),
    ]

    # the repair lets it go (0x20 on NPC 1): it stands until the event ends, then one call hides
    # the still copy and shows the walking one (by two calls it blinked)
    def released(after: list[dict[str, Any]]) -> list[dict[str, Any]]:
        tr = soc_npcs.translate(
            0x236E,
            [{"at": 0, "op": "unknown_20", "bytes": [1, 255]}, *after],
            "x",
            npc_number=0,
            switched=frozenset({1}),
        )
        return tr.scripts["x"]["Mnemonics"]

    wait_, end = {"at": 4, "op": "delay", "frames": 30}, {"at": 8, "op": "end"}
    ms = released([wait_, end])
    names = [m["mnemonic"] for m in ms]
    iv = [m["operands"]["iValues"] for m in ms]
    assert names.index("Wait") < names.index("Call") == names.index("Exit") - 1
    # an event that branches, or leaves the map, on the way: at once, on every path
    branch = {**cmds[0], "at": 2, "to": 8}
    for way in ([branch, wait_, end], [wait_, {"at": 6, "op": "load_map"}, end]):
        early = [m["mnemonic"] for m in released(way)]
        assert early.index("Call") < early.index("Wait")
    assert (names.count("Call"), names.count("ExecPuppet")) == (1, 1)
    still = soc_trial.npc_ref(1)
    assert {
        v[1]: ms[v[2] + 1]["mnemonic"] for n, v in zip(names, iv) if n == "SetPuppet"
    } == {still: "Hide", soc_trial.twin_ref(still): "Show"}


def test_a_walkers_copy_faces_as_the_start_up_places_it() -> None:
    """0xAC's start-up places the elder (place_npc, routine 0x0805E83C) at his walk's end with
    direction 2, the state routine's state 2 (sprite 0x88: frames 4-5, right); direction 0 keeps the
    facing; a place_npc elsewhere is not the copy's."""
    import soc_dungeon
    import soc_npcs

    def npc() -> dict:
        return {"x": 27, "y": 40, "facing": 0, "walk_end": (26, 38)}

    for command, facing in (
        ({"op": "place_npc", "npc": 0, "direction": 2, "x": 26, "y": 38}, 2),
        ({"op": "place_npc", "npc": 0, "direction": 0, "x": 26, "y": 38}, None),
        ({"op": "place_npc", "npc": 0, "direction": 3, "x": 5, "y": 5}, None),
    ):
        gba = {"init_commands": [command], "npcs": [npc()]}
        soc_dungeon.placed_facings(gba)
        assert gba["npcs"][0].get("walk_end_facing") == facing
    assert soc_npcs.FACING[2] == 2  # the PR's right


ROM_WATER = (58, 165, 255)
ROM_GRASS = (0, 200, 0)


def rom_sheet() -> Any:
    """Four ROM cells: 0 open water, 1 grass with water on its left half, 2 grass with one
    water-coloured pixel inside (a highlight), 3 a foreground leaf at its centre."""
    from PIL import Image

    sheet = Image.new("RGBA", (64, 16), (0, 0, 0, 0))
    sheet.paste(ROM_WATER + (255,), (0, 0, 16, 16))
    sheet.paste(ROM_GRASS + (255,), (16, 0, 48, 16))
    sheet.paste(ROM_WATER + (255,), (16, 0, 24, 16))
    sheet.putpixel((40, 8), ROM_WATER + (255,))
    sheet.putpixel((56, 8), (9, 9, 9, 255))
    return sheet


@pytest.mark.parametrize(
    ("stack", "expected"),
    [
        # over FF1 PR's water: wet cells take the bed and mask, the ROM picture goes on Ground
        # with its edge-joined water see-through; the inner highlight stays
        (
            (559, 401),
            {
                "BottomLayer": [559, 559, 101],
                "GroundLayer": [1, 100, 1],
                "UpperLayer": [1, 1, 102],
                "BottomWater": [401, 401, 0],
                "holes": 128,
            },
        ),
        # no water layer in the template: the ROM's water stays as it is
        (
            None,
            {
                "BottomLayer": [100, 101, 102],
                "GroundLayer": [1, 1, 1],
                "UpperLayer": [1, 1, 103],
                "BottomWater": [0, 0, 0],
                "holes": 0,
            },
        ),
    ],
)
def test_a_floor_drawn_whole_from_the_rom(
    stack: tuple[int, int] | None, expected: dict[str, Any]
) -> None:
    gba = {
        "layers": [
            {"name": "background", "tiles": [0, 1, 2]},
            {"name": "foreground", "tiles": [-1, -1, 3]},
        ],
        "width": 3,
    }
    floor = soc_romfloor.RomFloor(frozenset({ROM_WATER}))
    drawn = soc_romfloor.draw(gba, rom_sheet(), 4, floor, stack, 100)
    got = {k: v for k, v in drawn.layers.items() if k != "CeilLayer"}
    holes = 0
    if stack is not None:
        shore = drawn.sheet.crop((0, 0, 16, 16))
        holes = shore.getchannel("A").histogram()[0]
    assert got | {"holes": holes} == expected


def test_the_waters_shade_darkens_ff1_prs_water() -> None:
    """Along the banks the original's darker blue is a shadow on FF1 PR's water, not a bright line;
    the water it encloses is open too, a highlight of the same colour elsewhere is not."""
    from PIL import Image

    shade, land = (
        (29, 82, 127),
        (9, 9, 9),
    )  # the shade: half as light as ROM_WATER below
    water = (58, 164, 254)
    sheet = Image.new("RGBA", (32, 16), (*water, 255))
    sheet.paste((*land, 255), (16, 0, 32, 16))
    sheet.paste((*shade, 255), (20, 4, 26, 10))
    sheet.putpixel((22, 6), (*water, 255))  # enclosed by the shade
    sheet.putpixel((29, 13), (*water, 255))  # a highlight in the land
    sheet.putpixel((31, 0), (*water, 255))
    gba = {
        "layers": [
            {"name": "background", "tiles": [0, 1]},
            {"name": "foreground", "tiles": [-1, -1]},
        ],
        "width": 2,
    }
    floor = soc_romfloor.RomFloor(frozenset({water}), shade=frozenset({shade}))
    drawn = soc_romfloor.draw(gba, sheet, 2, floor, (559, 401), 100)
    shore = drawn.sheet.crop((0, 0, 16, 16))
    assert drawn.layers["GroundLayer"] == [1, 100]
    assert shore.getpixel((4, 4)) == (0, 0, 0, 128)
    assert shore.getpixel((6, 6))[3] == shore.getpixel((15, 0))[3] == 0
    assert shore.getpixel((13, 13)) == (*water, 255)
    # a bank drawn as foreground: water beside its see-through pixels is open too
    bank = Image.new("RGBA", (16, 16), (*land, 255))
    bank.paste((0, 0, 0, 0), (4, 4, 8, 8))
    bank.putpixel((8, 6), (*water, 255))
    assert soc_romfloor.water_mask(bank, floor.water, floor.shade) == {(8, 6)}
    assert soc_romfloor.water_mask(bank, floor.water) == set()
    assert shore.getpixel((0, 0)) == (*land, 255)
    # the same tile with no water beside it is ground: nothing is cut
    gba["layers"][0]["tiles"] = [1, 2]
    dry = soc_romfloor.draw(gba, sheet, 2, floor, (559, 401), 100)
    assert dry.layers["BottomWater"] == [0, 0]
    assert dry.sheet.getpixel((4, 4)) == (*shade, 255)


def test_some_cells_of_a_floor_take_the_originals_tiles_and_their_animations() -> None:
    """The desert's pond moves as the original's; the cells beside it keep FF1 PR's."""
    from PIL import Image

    gba = {
        "layers": [
            {"name": "background", "tiles": [0, 1, 2]},
            {"name": "foreground", "tiles": [-1, 3, -1]},
        ]
    }
    frames = {0: rom_sheet(), 1: Image.new("RGBA", (64, 16), (1, 2, 3, 255))}
    anims = (soc_romfloor.TileAnim(frozenset({0, 1}), ((0, 12), (1, 12)), frames),)
    whole = soc_romfloor.draw(
        gba, rom_sheet(), 4, soc_romfloor.RomFloor(), None, 100, anims
    )
    drawn = soc_romfloor.only(whole, [1])
    names = ("BottomLayer", "GroundLayer", "UpperLayer", "CeilLayer", "BottomWater")
    layers = [{"name": n, "type": "tilelayer", "data": [7, 7, 7]} for n in names]
    soc_romfloor.apply({"layers": layers}, drawn, [1])
    bottom, *_, upper, _, water = (lay["data"] for lay in layers)
    assert (bottom[0], bottom[2], water) == (7, 7, [7, 0, 7])
    assert set(drawn.animations) == {bottom[1]} < set(whole.animations)
    assert [ms for _, ms in drawn.animations[bottom[1]]] == [200, 200]
    leaf = (upper[1] - 100) * 16
    assert drawn.sheet.getpixel((leaf + 8, 8)) == (9, 9, 9, 255)


def test_a_rom_floor_with_rooms_shows_the_outside_view_in_the_corridor() -> None:
    """FF1 PR shows UpperLayer and CeilLayer while the party walks the corridor and hides them
    inside a room, as its own dungeon maps are built."""
    views = {
        "outside_background": [0, 1],
        "outside_foreground": [-1, 2],
        "room_background": [3, 0],
        "room_foreground": [1, -1],
    }
    gba = {"layers": [{"name": n, "tiles": t} for n, t in views.items()]}
    drawn = soc_romfloor.draw(gba, rom_sheet(), 4, soc_romfloor.RomFloor(), None, 100)
    pictures = [
        drawn.sheet.crop((k * 16, 0, k * 16 + 16, 16)) for k in range(drawn.pictures)
    ]

    def rom_cells(layer: str) -> list[int]:
        sheet = [rom_sheet().crop((k * 16, 0, k * 16 + 16, 16)) for k in range(4)]
        return [
            -1
            if g == 1
            else [p.tobytes() for p in sheet].index(pictures[g - 100].tobytes())
            for g in drawn.layers[layer]
        ]

    assert {
        n: rom_cells(n)
        for n in ("UpperLayer", "CeilLayer", "BottomLayer", "GroundLayer")
    } == {
        "UpperLayer": views["outside_background"],
        "CeilLayer": views["outside_foreground"],
        "BottomLayer": views["room_background"],
        "GroundLayer": views["room_foreground"],
    }


def test_a_house_door_of_a_rom_floor_is_drawn_shut(tmp_path: Path) -> None:
    """Dawn of Souls' code lays the shut door of the door's style over the tile's open doorway.
    A dungeon's room door is shut, then open, in both its views, for its door object to play;
    an extract without the pictures is refused."""
    from PIL import Image

    shut = [(200, 0, 0, 255), (0, 0, 200, 255)]
    strip = Image.new("RGBA", (32, 16), shut[0])
    strip.paste(shut[1], (16, 0, 32, 16))
    (tmp_path / "tilesets").mkdir()
    strip.save(tmp_path / "tilesets" / "57_doors.png")
    gba = {
        "width": 3,
        "layers": [
            {"name": "background", "tiles": [1, 2, 2]},
            {"name": "foreground", "tiles": [-1, -1, -1]},
        ],
        "doors": [{"x": 1, "y": 0, "style": 1}],
    }
    doors = soc_romfloor.load_doors(tmp_path, {"id": 57, "doors": "57_doors.png"}, gba)
    drawn = soc_romfloor.draw(
        gba, rom_sheet(), 4, soc_romfloor.RomFloor(), None, 100, doors=doors
    )
    cells = drawn.layers["BottomLayer"]
    assert cells == [100, 101, 102]  # the same tile without a door keeps its picture
    assert drawn.sheet.getpixel((16 + 8, 8)) == shut[1]
    views = {"outside_background": 2, "room_background": 1}
    empty = {"outside_foreground": -1, "room_foreground": -1}
    room = {
        **gba,
        "layers": [{"name": n, "tiles": [t] * 3} for n, t in (views | empty).items()],
    }
    drawn = soc_romfloor.draw(
        room, rom_sheet(), 4, soc_romfloor.RomFloor(), None, 100, doors=doors
    )

    def colour(gid: int) -> tuple[int, ...]:
        x, y = (gid - 100) % 16 * 16 + 8, (gid - 100) // 16 * 16 + 8
        return drawn.sheet.getpixel((x, y))

    for layer, tile in (("UpperLayer", 2), ("BottomLayer", 1)):
        beside, door, _ = drawn.layers[layer]
        (first, ms), (second, _) = drawn.animations[door]
        assert colour(door) == colour(first) == shut[1] and ms == 1
        assert (
            colour(second) == colour(beside) == rom_sheet().getpixel((tile * 16 + 8, 8))
        )
    with pytest.raises(soc_romfloor.OldExtract):
        soc_romfloor.load_doors(tmp_path, {"id": 57}, gba)


def test_a_lone_glint_in_the_shore_water_is_cut_with_it() -> None:
    glint, land = (58, 148, 189), (99, 90, 66)
    tile = Image.new("RGBA", (16, 16), (*land, 255))
    # two in the water, corner to corner; one at the bank; one in the land
    for xy in ((6, 3), (7, 4), (3, 8), (4, 12)):
        tile.putpixel(xy, (*glint, 255))
    mask = {(x, y) for x in range(16) for y in range(8)} - {(6, 3), (7, 4)}
    colours = frozenset({glint})
    assert soc_romfloor.glints(tile, mask, colours) == {(6, 3), (7, 4), (3, 8)}
    assert soc_romfloor.glints(tile, mask, frozenset()) == set()


def test_a_sky_floor_refuses_an_extract_without_its_see_through_atlas() -> None:
    """0xA9 and 0xC6 are drawn from tilesets/sky/; an extract made before it is refused."""
    floor = soc_romfloor.RomFloor(sky=True)
    assert soc_romfloor.atlas_folder({"sky": "sky"}, floor) == "sky"
    assert soc_romfloor.atlas_folder({}, soc_romfloor.RomFloor()) == ""
    with pytest.raises(soc_romfloor.OldExtract):
        soc_romfloor.atlas_folder({"id": 51}, floor)


@pytest.mark.parametrize(
    ("steps", "expected"),
    [
        # one group: its own steps
        ([((0, 12), (1, 12))], [((0,), 12), ((1,), 12)]),
        # two groups sharing a cell loop together: every change of either is a state
        (
            [((0, 12), (1, 12)), ((5, 8), (6, 8), (7, 8))],
            [((0, 5), 8), ((0, 6), 4), ((1, 6), 4), ((1, 7), 8)],
        ),
    ],
)
def test_tile_animation_groups_play_together(
    steps: list[tuple[tuple[int, int], ...]], expected: list[Any]
) -> None:
    groups = [soc_romfloor.TileAnim(frozenset(), s, {}) for s in steps]
    assert soc_romfloor.timeline(groups) == expected


def test_a_new_tilesets_tiles_are_set_by_hand_over_the_look_match(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import soc_newlooks

    schema = soc_floor.Schema(
        ("BottomLayer", "GroundLayer", "UpperLayer", "CeilLayer", "BottomWater"),
        ("GroundCollision",),
    )
    old = (900, 901, 902, 903, 7, 1)
    table = soc_floor.TileTable(
        schema=schema, stacks=dict.fromkeys((*range(1, 7), 8, 9), old)
    )
    table.stacks[7] = (800, 801, 802, 803, 1, 2)
    looks = soc_newlooks.Looks(
        own=frozenset({1, 2, 99}),
        top=frozenset({3}),
        no_ground=frozenset({4}),
        like={5: 1},
        piece={9: 73},
        ground={7: 55},
        water={7: 6},
        bed={8: (843, 691)},
    )
    monkeypatch.setattr(soc_newlooks, "NEW_LOOKS", {9: looks})
    changed = soc_newlooks.apply(table, 9, LAYOUT_COLUMNS, lambda t: t == 2)
    assert changed == [1, 2, 3, 4, 5, 7, 8, 9]
    assert table.stacks == {
        1: (2, 1, 1, 1, 1, 1),
        2: (3, 1, 19, 1, 1, 1),  # the original has a foreground there
        3: (900, 901, 20, 1, 7, 1),
        4: (900, 0, 902, 903, 7, 1),
        5: (2, 1, 1, 1, 1, 1),
        6: old,
        7: (900, 55, 802, 803, 7, 2),  # open water below its own pieces
        8: (843, 901, 902, 903, 691, 1),
        9: (73, 1, 1, 1, 1, 1),  # that cell alone
    }


def test_an_islands_top_is_the_grass_below_the_originals_shore() -> None:
    import soc_newlooks
    from PIL import Image

    water, glint, land = (82, 148, 214, 255), (214, 214, 214, 255), (173, 247, 156, 255)
    original = Image.new("RGBA", (16, 16), water)
    original.putpixel((0, 5), glint)
    original.putpixel((0, 9), land)  # water-coloured pixels below it are grass's shade
    ground = {"data": [500, 501, 502]}
    sheet = soc_newlooks.island_tops(
        [4, 7, 8],
        frozenset({7}),
        ground,
        lambda _t: original,
        Image.new("RGBA", (16, 16), (1, 2, 3, 255)),
        9000,
    )
    assert ground["data"] == [500, 9000, 502]
    alpha = sheet.getchannel("A")
    assert [alpha.getpixel((0, y)) for y in (8, 9, 15)] == [0, 255, 255]
    assert alpha.getpixel((1, 15)) == 0  # a column of open water


def test_a_tile_is_drawn_from_its_own_cells_in_a_twins_layers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    table, _ = layout_table()
    table.stacks[17] = (1, 546, 1)  # a learned tile with an empty bottom layer
    monkeypatch.setattr(soc_layout, "OWN_OVER", {9: {21: (17, 33)}})
    found = {21: 17}
    soc_layout.by_hand(table, 9, LAYOUT_COLUMNS, found)
    # 4 cells on from the twin, over the under tile's bottom picture
    assert (table.stacks[21], found) == ((66, 550, 1), {})
    # a tile that has its own collision keeps it
    table.stacks[21] = (38, 1, 0)
    soc_layout.by_hand(table, 9, LAYOUT_COLUMNS, found)
    assert table.stacks[21] == (66, 550, 0)


@pytest.mark.parametrize(
    ("gba", "row"),
    [
        (
            {"id": 0x8C, "map_type": 1},
            {"floor": "1"},
        ),  # every floor and side map: one floor, below the world
        ({"id": 0x95, "map_type": 0}, {}),  # a small world keeps its world row's floor
    ],
)
def test_soul_of_chaos_maps_keep_exits_return_points(
    gba: dict[str, Any], row: dict[str, str]
) -> None:
    assert soc_dungeon.return_point_floor(gba) == row


def test_a_beaten_bosss_seal_bars_its_door_from_the_room_and_the_corridor(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # FF1 PR collides an object only with a walker on its own layer; inside the room the
    # party reaches the door on the bottom layer, from the corridor on the upper one
    from types import SimpleNamespace

    import soc_bosses
    import soc_dungeon
    import soc_events
    import soc_floor

    door = {"id": 0, "name": "door", "x": 0, "y": 0, "properties": [
        {"name": "entity_id", "value": 0}, {"name": "message_key", "value": "MSG_CHS_04"}]}  # fmt: skip
    monkeypatch.setattr(soc_events, "locked_door_template", lambda export: door)
    monkeypatch.setattr(soc_bosses, "orb_template", lambda export: {"properties": []})
    boss = soc_bosses.Boss(3, 0x8C, (14, 11), 0x2330, (), (260,), (14, 16), True)
    planned = SimpleNamespace(bosses=[boss], gba={"width": 50, "height": 50},
                              dungeon=SimpleNamespace(index=0))  # fmt: skip
    fb = soc_bosses.FloorBosses(script_ids={3: 9})
    hide = {"Mnemonics": [soc_events.mnemonic("SetPuppet", (0, soc_bosses.orb_ref(3), 4))]}  # fmt: skip
    fb.scripts["sc_soc_boss_03_1"] = hide
    entity = {"layers": [{"name": soc_floor.LAYER_BOTTOM, "objects": []},
                         {"name": soc_floor.LAYER_UPPER, "objects": []}]}  # fmt: skip
    got = soc_dungeon.finish_boss_sets(tmp_path, planned, fb, entity, 40)
    seal = got.sets[soc_dungeon.SEAL_SET.format(n=3)]
    placed = {
        lay["name"]: [
            (o["x"] // soc_floor.TILE_PX, o["y"] // soc_floor.TILE_PX - 1,
             {p["name"]: p["value"] for p in o["properties"]}["message_key"])
            for o in lay["objects"]
        ]
        for lay in seal["layers"]
    }  # fmt: skip
    barred = (14, 16, "MSG_SOC_BARRED_23CB")
    assert placed == {
        soc_floor.LAYER_UPPER: [barred],
        soc_floor.LAYER_BOTTOM: [barred],
    }
    ids = [o["id"] for lay in seal["layers"] for o in lay["objects"]]
    assert len(set(ids)) == 2
    # the after-battle script's hiding block names the orb the map just numbered
    assert hide["Mnemonics"][0]["operands"]["iValues"][1] == 40


def test_without_the_game_the_oasis_scene_says_the_palm_needs_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # the palm's picture is Dawn of Souls' own field sprite, made only from the game's files
    from types import SimpleNamespace

    import soc_dungeon
    import soc_npcs
    import soc_world

    gba = {
        "id": 0x95, "map_type": soc_world.WORLD_STYLE, "width": 64, "height": 64,
        "init_commands": [
            {"op": soc_world.CHECK_FLAG, "bank": soc_world.SOC_BANK, "flag": 3},
            {"op": soc_world.ADD_NPC, "sprite": soc_world.AIRSHIP_SPRITE, "x": 5, "y": 5},
        ],
        "npcs": [{"x": 57, "y": 14, "event": 0x23D1, "sprite": 126}],
    }  # fmt: skip
    plan = SimpleNamespace(maps={0x95: SimpleNamespace(
        gba_id=0x95, gba=gba, spec=object(), thing_scripts={}, facing={}, point=lambda cell: 1)})  # fmt: skip
    monkeypatch.setattr(soc_npcs, "FIELD_SPRITES", {})
    with pytest.raises(ValueError, match="field sprite 126.*--game"):
        soc_dungeon.add_airship_scene(tmp_path, None, plan)
    monkeypatch.setattr(soc_npcs, "FIELD_SPRITES", {126: 900})
    with pytest.raises(
        Exception
    ) as past:  # past the check, on to the scene (no files here)
        soc_dungeon.add_airship_scene(tmp_path, None, plan)
    assert "--game" not in str(past.value)


def _pr_script(
    folder: Path,
    name: str,
    anims: dict[str, list[str]],
    runs: list[tuple[str, str]],
    map_folder: str = "Map_1_1",
) -> None:
    """A tiny FF1 PR event script: ``anims`` its Animations block (name -> frames), ``runs`` its
    mnemonics as (mnemonic, sValues[0])."""
    path = folder / "Res" / "Map" / "Map_1" / map_folder / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "Animations": [
            {"name": n, "frames": [{"sprite_name": f} for f in frames]}
            for n, frames in anims.items()
        ],
        "Mnemonics": [
            {"mnemonic": op, "operands": {"sValues": [s, ""]}} for op, s in runs
        ],
    }
    path.write_text(json.dumps(data), encoding="utf-8")


def test_pr_shows_lists_ff1_prs_own_turns_hops_raised_arms_and_chests(
    tmp_path: Path,
) -> None:
    round_ = ["WalkL_00", "WalkB_00", "WalkL_00", "Default_00"]
    _pr_script(
        tmp_path,
        "sc_inn",
        {"pose_a": round_, "pose_b": ["RightHandUp_00"], "Jump_x": [], "idle": []},
        [("PlayAnim", "pose_a"), ("Move", "Jump_x"), ("Move", "\rJump_x")],
    )
    _pr_script(
        tmp_path,
        "sc_chest",
        {},
        [("PlayAnim", "open"), ("TreasureBox", ""), ("Jump", "")],
    )
    _pr_script(tmp_path, "sc_chest", {}, [("PlayAnim", "shop")], map_folder="Map_1_2")

    shows = soc_pr_shows.survey(tmp_path)

    def names(
        table: dict[str, dict[str, soc_pr_shows.Uses]], kind: str
    ) -> dict[str, tuple[int, list[str], bool]]:
        return {
            n: (u.count, u.scripts, u.by_frames) for n, u in table.get(kind, {}).items()
        }

    inn, chest, chest2 = "Map_1_1/sc_inn", "Map_1_1/sc_chest", "Map_1_2/sc_chest"
    assert names(shows.anims, "turn") == {"pose_a": (1, [inn], True)}
    assert names(shows.anims, "arms up") == {
        "pose_b": (0, [inn], True)
    }  # defined, not run
    assert names(shows.anims, "hop") == {
        "Jump_x": (2, [inn], False)
    }  # a stray CR cleaned
    assert names(shows.anims, "chest") == {"open": (1, [chest], False)}
    assert names(shows.mnemonics, "chest") == {"TreasureBox": (1, [chest], False)}
    # 'shop' is no hop; same-named scripts in two map folders stay two
    assert names(shows.anims, "unclassified") == {
        "idle": (0, [inn], False),
        "shop": (1, [chest2], False),
    }
    assert "hop" not in shows.mnemonics  # Jump is a script goto, not a hop


def _monster_files(folder: Path, size: tuple[int, int]) -> tuple[Path, Path]:
    """A ROM picture, red with a green first column over a shadow of two rows, and the same without the shadow."""
    bare = Image.new("RGBA", size)
    bare.paste((200, 0, 0, 255), (0, 0, size[0] - 8, size[1] - 2))
    bare.paste((0, 200, 0, 255), (0, 0, 1, size[1] - 2))
    whole = Image.new("RGBA", size)
    whole.paste((33, 33, 33, 255), (0, size[1] - 2, size[0], size[1]))
    whole.paste(bare, (0, 0), bare)
    whole.save(folder / "whole.png")
    bare.save(folder / "bare.png")
    return folder / "whole.png", folder / "bare.png"


def test_a_monsters_shadow_is_a_picture_of_its_own_as_the_games_are(
    tmp_path: Path,
) -> None:
    """The game draws that one see-through, and only that one."""
    import soc_monsters

    whole, bare = _monster_files(tmp_path, (48, 32))
    shown, shadow, _ = soc_monsters.pictures(0x90, whole, bare)
    mod = soc_build.ModWriter(tmp_path / "out")
    soc_monsters.add_image(mod, "mn_ff1_s144", shown, shadow)
    mod.finish()
    files = {p.stem: Image.open(p) for p in (tmp_path / "out").rglob("*.png")}
    body = files["MN_FF1_S144_C00"]
    assert body.tobytes() == Image.open(bare).tobytes()
    ground = files["MN_FF1_S144_Shadow"]
    assert ground.size == (48, 32) and ground.getbbox() == (0, 30, 48, 32)
    assert ground.crop((0, 30, 48, 32)).getcolors() == [(96, (24, 24, 24, 255))]


def test_the_cut_off_monster_begins_a_column_before_the_screen(tmp_path: Path) -> None:
    """Its first column twice, its middle where it was: the shake shows no ground beside it."""
    import soc_monsters

    whole, bare = _monster_files(tmp_path, (48, 32))
    for picture, had in zip(soc_monsters.pictures(0x8F, whole, bare), (bare, whole)):
        assert picture.size == (50, 32)
        assert picture.crop((49, 0, 50, 32)).getbbox() is None
        first = picture.crop((0, 0, 1, 32)).tobytes()
        assert first == picture.crop((1, 0, 2, 32)).tobytes()
        inner = picture.crop((1, 0, 49, 32)).getchannel("A").getbbox()
        rows = (30, 32) if had == whole else (0, 30)
        assert inner is not None and (inner[1], inner[3]) == rows


@pytest.mark.parametrize(
    ("top", "feet", "shadow", "stands", "bottom"),
    [
        (
            9,
            107,
            107,
            115,
            115,
        ),  # its feet where FF1 PR's own largest bosses have theirs
        (9, 88, 101, 107, 120),  # one that floats: its shadow on the ground
        (0, 101, 101, 101, 101),  # one that hangs from above
        (3, 118, 118, 118, 118),  # already lower
    ],
)
def test_a_boss_stands_where_the_games_own_largest_stand(
    top: int, feet: int, shadow: int, stands: int, bottom: int
) -> None:
    import soc_monsters
    from PIL import Image

    bare = Image.new("RGBA", soc_monsters.BOSS_CANVAS)
    bare.paste((200, 0, 0, 255), (30, top, 80, feet))
    whole = Image.new("RGBA", soc_monsters.BOSS_CANVAS)
    whole.paste((9, 9, 9, 255), (30, top, 80, shadow))
    whole.paste(bare, (0, 0), bare)
    stood = soc_monsters.stood(whole, soc_monsters.lowered_by(whole, bare))
    body = stood.getchannel("R").point(lambda red: 255 * (red > 100)).getbbox()
    assert body == (30, stands - (feet - top), 80, stands)
    assert stood.size == soc_monsters.BOSS_CANVAS
    left, _, right, low = stood.getchannel("A").getbbox() or (0, 0, 0, 0)
    assert (left, right, low) == (30, 80, bottom)


@pytest.mark.parametrize(
    ("monster", "size", "box", "down", "cursor"),
    [
        (0x90, (32, 32), (0, 0, 32, 32), 0, ("0", "0")),  # fills it: as FF1 PR's own
        (0x90, (48, 48), (7, 0, 48, 48), 0, ("35", "0")),  # 5 for each empty column
        (0x81, (112, 120), (30, 60, 80, 110), 6, ("150", "-155")),  # low in its picture
        (0x8F, (114, 120), (0, 5, 102, 109), 6, ("545", "-60")),  # before its nose
        (146, (48, 48), (1, 1, 47, 48), 0, ("90", "10")),  # where the game has it
        (159, (48, 48), (1, 1, 38, 42), 0, ("0", "0")),  # the same, in a wider picture
    ],
)
def test_the_hand_points_at_the_monster_and_not_at_its_empty_columns(
    monster: int,
    size: tuple[int, int],
    box: tuple[int, int, int, int],
    down: int,
    cursor: tuple[str, str],
) -> None:
    import soc_hand

    bare = Image.new("RGBA", size)
    left, top, right, low = box
    bare.paste((200, 0, 0, 255), (left, top + down, right, low + down))
    bare.putpixel((0, top + down), (200, 0, 0, 255))  # not at the fingertip's height
    names = ("cursor_x_position", "cursor_y_position")
    games = {48: dict(zip(names, ("95", "10"))), 20: dict.fromkeys(names, "0")}
    got = soc_hand.cursor(monster, bare, down, games)
    assert (got["cursor_x_position"], got["cursor_y_position"]) == cursor


def test_what_the_plugin_is_told_for_other_mods_pictures(tmp_path: Path) -> None:
    import soc_monsters
    import soc_packs

    mod = soc_build.ModWriter(tmp_path / "out")
    small, large = Image.new("RGBA", (32, 32)), Image.new("RGBA", (114, 120))
    small.putpixel((3, 3), (24, 24, 24, 255))
    shown = [
        soc_monsters.add_image(mod, group, picture, picture)
        for group, picture in (("mn_a", small), ("mn_b", small), ("mn_c", large))
    ]
    soc_packs.write_pictures(mod, shown)
    told = json.loads(mod.extra_files["packs/pictures.json"])
    assert [t["empty"] for t in told] == [
        "packs/no-shadow/32x32.png",
        "packs/no-shadow/32x32.png",
        "packs/no-shadow/114x120.png",
    ]
    assert told[0]["body"].endswith("/MN_A/MN_A_C00")
    import io

    empty = Image.open(io.BytesIO(mod.extra_files[told[0]["empty"]]))
    assert empty.size == small.size and empty.getbbox() is None

    header = ["id", "monster1", "monster1_x_position", "monster2"]
    header += ["monster2_x_position", *(f"monster{n}" for n in range(3, 10))]
    rows = [["5", "1", "0", "20143", "-26"] + ["0"] * 7]
    rows.append(["6", "1", "0", "2", "3"] + ["0"] * 7)
    soc_packs.write_edge(mod, header, rows, 20143, "mn_c", "a/MN_C", 112)
    edge = json.loads(mod.extra_files["packs/edge.json"])
    assert edge["lines"] == [",".join(rows[0])]
    moved = mod.extra_files[soc_packs.EDGE_TABLE].splitlines()
    assert moved == [",".join(header), edge["lines"][0].replace("-26", "-27")]
    assert soc_packs.EDGE_TABLE == f"packs/edge/{edge['table']}"


def test_what_the_plugin_is_told_of_a_big_boss_for_another_mods_picture(
    tmp_path: Path,
) -> None:
    import soc_monsters
    import soc_packs

    mod = soc_build.ModWriter(tmp_path / "out")
    red = (200, 0, 0, 255)
    whole, body, shadow = (Image.new("RGBA", (112, 120)) for _ in range(3))
    whole.paste(red, (10, 0, 60, 90))
    body.paste(red, (10, 0, 60, 90))
    shadow.paste(red, (10, 85, 60, 94))
    row = {"cursor_x_position": "50", "cursor_y_position": "20"}
    shown = soc_packs.Shown("g", "a/G_C00", "1", "a/G_Shadow", "2", "none.png")
    boss = soc_monsters.boss(20128, 0x80, row, shown, whole, body, shadow)
    header = ["id"]
    for n in range(1, 10):
        header += [f"monster{n}", f"monster{n}_x_position", f"monster{n}_y_position"]
    rows = [["5", "7", "1", "2", "20128", "45", "-20", *["0"] * 21]]
    soc_packs.write_stands(mod, [boss], header, rows)
    told = json.loads(mod.extra_files["packs/stands.json"])["bosses"]
    assert [(t["hangs"], t["front"], t["free"], t["hand"]) for t in told] == [
        (True, False, 26, [50, 20])
    ]
    assert told[0]["places"] == [[5, 2, 45, -20]]


def test_the_hand_is_turned_at_the_train_alone() -> None:
    import soc_hand

    row = {"cursor_x_position": "545", "cursor_y_position": "-60"}
    other = dict.fromkeys(row, "0")
    told = soc_hand.turned({0x8F: row, 0x90: other}, {0x8F: 20143, 0x90: 20144})
    assert told == {20143: [545, -60]}


def test_a_monsters_thumbnail_is_its_picture_cut_and_three_times_as_large() -> None:
    import soc_thumbnails as t

    red, blue = (200, 0, 0, 255), (0, 0, 200, 255)
    small = Image.new("RGBA", (40, 40))
    small.paste(red, (5, 6, 14, 16))  # 9 x 10 shown: 27 x 30 on the square
    small.putpixel((5, 6), blue)
    made = t.picture(small)
    # 199 and 196 left over: the odd pixel goes to the left
    assert made.size == (226, 226) and made.getbbox() == (100, 98, 127, 128)
    assert made.crop((100, 98, 103, 101)).getcolors() == [(9, blue)]
    assert made.getpixel((103, 98)) == red
    wide = Image.new("RGBA", (100, 10), red)
    wide.paste(blue, (0, 0, 20, 10))
    part = t.picture(wide, (30, None))
    assert [part.getpixel((x, 98)) for x in (29, 30)] == [blue, red]


def test_a_monsters_thumbnail_is_under_the_name_the_game_makes(tmp_path: Path) -> None:
    import soc_thumbnails as t

    assert t.group_name("mn_ff1_024", "C01") == "mt_ff1_024_C01"
    Image.new("RGBA", (8, 8), (200, 0, 0, 255)).save(tmp_path / "m.png")
    out = tmp_path / "out"
    mod = soc_build.ModWriter(out)
    t.add(mod, tmp_path / "m.png", "mn_ff1_s150", "c00", 150)
    mod.finish()
    files = [p for p in out.rglob("Thumbnail.*") if "mt_ff1_s150_c00" in p.parts]
    assert {p.suffix for p in files} == {".png", ".spritedata"}
    assert {p.parent.name for p in files} == {"MT_FF1_S150_C00"}
    keys = [json.loads(p.read_text("utf-8")) for p in out.rglob("mt_*/**/*.json")]
    assert [k["keys"] for k in keys] == [["Thumbnail"]]


# --- a build that is complete or stops --------------------------------------------------------


# the end of a bundle's name in the Xbox app's copy, and in Steam's
ENDINGS = [BUNDLE_SUFFIX, f"_assets_all_{'0123456789abcdef' * 2}.bundle"]


class _Sprite:
    """A sprite of a bundle, as the exporter reads it: a 16x24 one at (32, 8) of its sheet."""

    m_Name = "Default_00"
    m_Rect = SimpleNamespace(x=32.0, y=8.0, width=16.0, height=24.0)
    m_Pivot = SimpleNamespace(x=0.5, y=0.25)
    m_Border = SimpleNamespace(x=0.0, y=0.0, z=0.0, w=0.0)
    m_PixelsToUnits = 1.0

    def read(self) -> _Sprite:
        return self


@pytest.mark.parametrize("ending", ENDINGS)
def test_an_export_says_where_each_sprite_stands_and_holds_the_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ending: str
) -> None:
    group = {"keys": ["Default_00"], "values": ["A/Chara/Default_00"]}
    names = ["mo_x", "map_x"]
    body = json.dumps({"keys": names, "values": [json.dumps(group)] * len(names)})
    index_path = "Assets/GameAssets/AssetsPath.json"

    def assets(path: Path) -> list[tuple[str, str, Any]]:
        if path.name.startswith(pr_export.INDEX_GROUP):
            text = SimpleNamespace(m_Script=body)
            data = SimpleNamespace(read=lambda: text)
            return [(index_path, pr_export.TEXT_TYPE, data)]
        return [("A/Chara/Default_00.png", pr_export.SPRITE_TYPE, _Sprite())]

    monkeypatch.setattr(pr_export, "bundle_assets", assets)
    bundles = tmp_path / "game" / "X_Data" / pr_export.BUNDLES_UNDER_DATA
    bundles.mkdir(parents=True)
    for name in (*names, pr_export.INDEX_GROUP):
        (bundles / f"{name}{ending}").touch()
    out = tmp_path / "export"
    pr_export.export(tmp_path / "game", out, ["*"])
    assert (out / "assetspath" / index_path).read_text(encoding="utf-8") == body
    # none in a map group: the game hangs on them there
    places = [p.relative_to(out).as_posix() for p in out.rglob("*.spritedata")]
    assert places == ["mo_x/A/Chara/Default_00.spritedata"]
    assert (out / places[0]).read_text(encoding="utf-8").splitlines() == [
        "Rect = [0,0,16,24]",
        "Pivot = [0.5,0.25]",
        "PixelsPerUnit = 1",
        "Border = [0,0,0,0]",
    ]


STATUE_ASSETS = [f"mo_ff1_n{n:03d}_c00" for n in soc_statues.FIEND_OBJECTS]


def _statue_export(tmp: Path) -> Path:
    """The four fiends' field sprites, one picture each, and their table rows."""
    rows = "".join(
        f"{n},{a}\n"
        for n, a in zip(soc_statues.FIEND_OBJECTS, STATUE_ASSETS, strict=True)
    )
    master = tmp / soc_build.MASTER_DIR
    master.mkdir(parents=True)
    (master / "mapobject.csv").write_text(f"id,asset_name\n{rows}", encoding="utf-8")
    for a in STATUE_ASSETS:
        folder = tmp / a / soc_statues.CHARA_RES / a.upper()
        folder.mkdir(parents=True)
        still = {"name": "Default", "frames": [{"sprite_name": "Default_00"}]}
        (folder / "anim_info.json").write_text(
            json.dumps({"animation": [still]}), encoding="utf-8"
        )
        (folder / "Default_00.spritedata").write_text(
            "Pivot = [0.5,0.25]", encoding="utf-8"
        )
    return tmp


@pytest.mark.parametrize("held", [None, "WalkL_00"])
def test_a_sprite_without_its_place_in_the_export_stops_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, held: str | None
) -> None:
    """An export with no ``.spritedata``, or without one frame's, would leave the pictures out."""
    export = _statue_export(tmp_path / "export")
    frame = Image.new("RGBA", (16, 16), (200, 10, 10, 255))
    monkeypatch.setattr(
        soc_statues, "bundle_frames", lambda game, asset: {"default_00": frame}
    )
    mod = soc_build.ModWriter(tmp_path / "mod")
    assert len(soc_statues.add(export, mod, tmp_path)) == len(STATUE_ASSETS)
    made = next(mod.out.rglob("anim_info.json"))
    *_, flicker = json.loads(made.read_text(encoding="utf-8"))["animation"]
    assert flicker["name"] == soc_statues.FLICKER
    assert [f.get("alpha", 1) for f in flicker["frames"]] == [1, 0]
    first = export / STATUE_ASSETS[0] / soc_statues.CHARA_RES / STATUE_ASSETS[0].upper()
    place = first / "Default_00.spritedata"
    if held is None:
        place.unlink()
    else:
        place.rename(first / f"{held}.spritedata")
    mod = soc_build.ModWriter(tmp_path / "mod")
    with pytest.raises(soc_inputs.MissingInput) as stop:
        soc_statues.add(export, mod, tmp_path)
    assert stop.value.paths[0].parent == first


def test_field_sprites_the_extract_lacks_stop_the_build(tmp_path: Path) -> None:
    index = tmp_path / soc_inputs.FIELD_INDEX
    index.parent.mkdir(parents=True)
    index.write_text("[]", encoding="utf-8")
    mod = soc_build.ModWriter(tmp_path / "mod")
    with pytest.raises(soc_inputs.MissingInput) as stop:
        soc_fieldsprites.add(tmp_path, mod, tmp_path, tmp_path, {})
    assert stop.value.paths == [index]


@pytest.mark.parametrize("text", ["message_xbox", "message"])
def test_every_gap_in_the_export_is_found_before_the_build(
    tmp_path: Path, text: str
) -> None:
    export = _export(tmp_path)
    (export / "message_xbox").rename(export / text)
    master = export / soc_build.MASTER_DIR
    (master / "mapobject.csv").write_text(
        "id,asset_name\n1,mo_a\n2,ef_not_read\n", encoding="utf-8"
    )

    def group(name: str, assets: list[str], files: list[str]) -> None:
        keys = export / name / "keys" / "Export.json"
        keys.parent.mkdir(parents=True, exist_ok=True)
        keys.write_text(
            json.dumps({"keys": assets, "values": assets}), encoding="utf-8"
        )
        for f in files:
            (export / name / f).parent.mkdir(parents=True, exist_ok=True)
            (export / name / f).touch()

    group("master", [f"{soc_build.MASTER_ASSETS}/map"], [])
    group("map_script", [], [])
    group(text, ["T/system_en"], [])
    group("map_x", ["M/tilemap", "M/atlas"], ["M/tilemap.json", "M/atlas.png"])
    # a field sprite needs its places, not its pictures; its atlas is in no offline export
    sprite = ["A/MO_A/anim_info", "A/MO_A/Default_00", "A/MO_A/WalkL_00", "A/MO_A/MO_A"]
    held = ["anim_info.json", "Default_00.spritedata", "WalkL_00.png"]
    group("mo_a", sprite, [f"A/MO_A/{f}" for f in held])
    assert soc_inputs.export_gaps(export) == [
        export / text / "T/system_en",
        export / "mo_a" / "A/MO_A/WalkL_00.spritedata",
    ]


@pytest.mark.parametrize("ending", ENDINGS)
def test_the_games_bundles_are_looked_for_under_either_name(
    tmp_path: Path, ending: str
) -> None:
    export = _export(tmp_path / "export")
    master = export / soc_build.MASTER_DIR
    (master / "mapobject.csv").write_text(
        "id,asset_name\n1,mo_a\n2,mo_b\n", encoding="utf-8"
    )
    game, ff4 = tmp_path / "game", tmp_path / "ff4"
    held = [(game / soc_inputs.BUNDLES, g) for g in ("map_x", "map_script", "mo_a")]
    held.append((ff4 / soc_inputs.FF4_BUNDLES, soc_inputs.FLAME_GROUP))
    for folder, group in held:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{group}{ending}").touch()
    inputs = soc_inputs.Inputs(export, game=game, ff4=ff4)
    assert [p.name for p in soc_inputs.bundle_gaps(inputs)] == [
        f"mo_b{BUNDLE_SUFFIX}",
        f"{soc_inputs.KAIPO_GROUP}{BUNDLE_SUFFIX}",
    ]
    assert soc_inputs.bundle(game, "mo_a").name == f"mo_a{ending}"
    with pytest.raises(soc_inputs.MissingInput):
        soc_inputs.bundle(game, "mo_b")


def test_a_missing_input_ends_the_build_with_the_way_to_get_it(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    folders = {k: tmp_path / k for k in ("export", "gba", "game")}
    for folder in folders.values():
        folder.mkdir()
    out = tmp_path / "mod"
    (out / "old").mkdir(parents=True)
    given = [x for k, folder in folders.items() for x in (f"--{k}", str(folder))]
    assert soc_build.main([*given, "--out", str(out), "soc"]) == 1
    said = caplog.text
    assert all(
        way in said
        for way in (
            soc_inputs.GET_EXPORT,
            soc_inputs.GET_EXTRACT,
            soc_inputs.GET_GAME,
            "map.csv",
            soc_inputs.MANIFEST,
        )
    )
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith("mod")] == ["mod"]
    assert [p.name for p in out.iterdir()] == ["old"]


def test_a_missing_file_gets_the_advice_of_the_innermost_folder(tmp_path: Path) -> None:
    game = tmp_path / "game" / "Content"
    inputs = soc_inputs.Inputs(tmp_path / "export", tmp_path / "game", game)
    assert inputs.how_to_get(game / "x.bundle") == soc_inputs.GET_GAME
    assert inputs.how_to_get(tmp_path / "game" / "x.json") == soc_inputs.GET_EXTRACT
    # a file outside them is no missing input: the build's own trouble
    assert not inputs.lacks(FileNotFoundError(2, "no", str(tmp_path / "mod" / "a")))
    assert inputs.lacks(FileNotFoundError(2, "no", str(game / "a")))


def test_an_older_extract_is_named_before_the_build(tmp_path: Path) -> None:
    """A file made before the extract held a field, a picture a tileset names, a short count."""

    def write(name: str, data: Any) -> None:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(json.dumps(data), encoding="utf-8")

    for name in soc_inputs.EXTRACT_SINGLES:
        write(name, {})
    fields = soc_inputs.EXTRACT_FIELDS
    for name in fields:
        write(name, dict.fromkeys(fields[name], 1))
    said = {"counts": {"maps": 2, "cloud_layers": 1}}
    write(soc_inputs.MANIFEST, said)
    old = f"{soc_inputs.MANIFEST} {soc_inputs.OLD.format('languages')}"
    assert [g.name for g in soc_inputs.extract_gaps(tmp_path)] == [old]
    write(soc_inputs.MANIFEST, {**said, "languages": ["en", "de"]})
    for lang in ("en", "de"):
        write(f"text/lang/{lang}.json", {"chest_gil": [" gil"]})
    write("maps/README.json", {})  # not a map
    write("maps/01.json", {"terrain": []})
    write("maps/02.json", {"terrain": []})
    write("events/1.json", {})
    write("ai/1.json", {})
    group = {"frames": {"0": "1_anim0_0.png"}}
    write("tilesets/1.json", {"image": "1.png", "animation": {"groups": [group]}})
    write(soc_inputs.FIELD_INDEX, [{"id": 1, "frames": 1}])
    pictures = [
        "tilesets/1.png",
        "tilesets/1_anim0_0.png",
        "sprites/monsters/1.png",
        "sprites/bodies/1.png",
        "sprites/field/01_0.png",
        "backgrounds/1.png",
        "sky/clouds_blue.png",
    ]
    for name in pictures:
        write(name, "")
    assert soc_inputs.extract_gaps(tmp_path) == []
    write("dungeons.json", dict.fromkeys(fields["dungeons.json"][1:], 1))
    write("maps/01.json", {})
    (tmp_path / "maps/02.json").unlink()
    (tmp_path / "tilesets/1_anim0_0.png").unlink()
    (tmp_path / "sky/clouds_blue.png").unlink()
    gaps = [
        g.relative_to(tmp_path).as_posix() for g in soc_inputs.extract_gaps(tmp_path)
    ]
    assert gaps == [
        "maps/[0-9a-f][0-9a-f].json (1 of 2)",
        soc_inputs.SKIES,
        f"dungeons.json {soc_inputs.OLD.format(fields['dungeons.json'][0])}",
        f"maps/01.json {soc_inputs.OLD.format(soc_inputs.MAP_FIELD)}",
        "tilesets/1_anim0_0.png",
    ]


def test_the_built_files_are_counted_by_kind_and_compared(tmp_path: Path) -> None:
    export = _export(tmp_path / "export")
    mod = soc_build.ModWriter(tmp_path / "mod")
    layers = {**LAYERS, "tilemap": {"tilesets": [{"image": "Map_x_soc01.png"}]}}
    soc_build.add_map(export, mod, SPEC, layers)
    here = f"{soc_build.MAP_RES}/Map_x"
    mod.put_bytes("map_x", f"{here}/Map_x_soc01", ".png", b"", "Map_x_soc01")
    mod.put_json("mo_a", "A/anim_info", {"animation": []}, "anim_info")
    want = {
        "maps: tilemap": 1,
        "maps: collision": 1,
        "map scripts": 1,
        "map packages": 1,
        "map tile pictures": 1,
        "field sprites: animations": 1,
    }
    mod.checks.append(lambda out: soc_counts.check(out, want))
    mod.finish()
    out = tmp_path / "mod"
    assert soc_counts.differences(
        soc_counts.count(out), {**want, "monsters: pictures": 2}
    ) == ["monsters: pictures: 0 files, the inputs call for 2"]
    # what the mod names and lacks, however it names it
    (out / "map_x" / here / "Map_x_soc01.png").unlink()
    (out / "map_x" / here / "Map_x_2" / "sc_map_x_2.json").unlink()
    (out / "map_x" / here / "Map_x_2" / "collision.json").unlink()
    frames = [{"frames": [{"sprite_name": "Default_00"}]}]
    (out / "mo_a/A/anim_info.json").write_text(
        json.dumps({"animation": frames}), encoding="utf-8"
    )
    lost = " ".join(soc_counts.loose_ends(out))
    for name in ("Map_x_soc01.png", "Map_x_2/collision", "sc_map_x_2", "Default_00"):
        assert name in lost


def test_no_built_object_names_a_script_a_line_or_a_row_that_is_not_there(
    tmp_path: Path,
) -> None:
    import soc_dungeon

    files, export = tmp_path / "mod", tmp_path / "export"
    for folder, script, key in ((export, 1, "MSG_GAME"), (files, 2001, "MSG_SOC")):
        master = folder / soc_build.MASTER_DIR
        master.mkdir(parents=True)
        (master / "script.csv").write_text(f"id,script_name\n{script},sc_a\n")
        (folder / "message").mkdir()
        (folder / "message/system_en.txt").write_text(f"{key}\tA line\n")
    run, talk = soc_dungeon.NPC_RUN_SCRIPT, soc_dungeon.NPC_TALK
    objects = [
        # (action, script, line)
        (run, 1, ""),
        (run, 2001, ""),
        (talk, 0, "MSG_GAME"),
        (talk, 0, "MSG_SOC"),
        (0, 0, ""),
        (run, 0, "MSG_SOC"),
        (run, 2002, ""),
        (talk, 0, "MSG_LOST"),
        (talk, 0, ""),
    ]
    names = ("action_id", "script_id", "message_key")
    built = [
        {
            "id": n,
            "name": "Soc",
            "properties": [
                {"name": k, "value": v} for k, v in zip(names, o, strict=True)
            ],
        }
        for n, o in enumerate(objects)
    ]
    (files / "map_x").mkdir()
    (files / "map_x/ev_a.json").write_text(json.dumps({"layers": [{"objects": built}]}))
    assert [
        fault.partition(": Soc ")[2]
        for fault in soc_counts.loose_objects(files, export)
    ] == [
        "(5) is to run a script and has none",
        "(6) names script_id 2002, which is no row of script.csv",
        "(7) says MSG_LOST, which is in no text file",
        "(8) is to say a line and has none",
    ]


def test_someone_with_nothing_to_say_has_no_action() -> None:
    import soc_events
    import soc_npcs

    silent, talker = (
        soc_npcs.Thing(soc_npcs.OBJ_NPC, 1, 1, 24, script, False, 4)
        for script in ("", "sc_soc_ev_1")
    )
    assert soc_npcs.npc_values(silent)["action_id"] == soc_events.NO_ACTION
    assert "action_id" not in soc_npcs.npc_values(talker)  # it keeps the copied one's


def test_every_new_row_has_an_id_in_its_part_of_the_mods_block() -> None:
    import soc_ids

    for table, parts in soc_ids.PARTS.items():
        spans = sorted((p.offset, p.offset + p.size) for p in parts.values())
        ends = [0, *(end for _, end in spans)]
        assert all(at >= end for (at, _), end in zip(spans, ends, strict=False)), table
        assert ends[-1] <= soc_ids.BLOCK_SIZE, table
    assert soc_ids.own("content", 3, soc_ids.WEAPON) == 20103
    assert soc_ids.outside("content", [311, 20103, 24000]) == [311, 24000]
    assert soc_ids.outside("map", [802, 900]) == [802]
    with pytest.raises(ValueError, match="no room"):
        soc_ids.own("content", 100, soc_ids.WEAPON)


def test_a_new_row_outside_the_mods_ranges_stops_the_build(tmp_path: Path) -> None:
    import soc_ids

    folder = tmp_path / "export" / soc_build.MASTER_DIR
    folder.mkdir(parents=True)
    (folder / "weapon.csv").write_text("id,name\n1,A\n", encoding="utf-8")
    mod = soc_build.ModWriter(tmp_path / "mod")
    mod.outside = soc_ids.outside
    mod.add_table_rows(tmp_path / "export", "weapon", [["20103", "B"]])
    with pytest.raises(ValueError, match="outside the mod's ranges"):
        mod.add_table_rows(tmp_path / "export", "weapon", [["2", "C"]])


def test_every_id_a_released_save_can_hold_has_a_row_to_move_to() -> None:
    import soc_oldids

    contents, monsters = soc_oldids.contents(), soc_oldids.monsters()
    assert (len(contents), len(monsters)) == (109, 75)
    rows = [[str(new), f"NAME_{new}"] for new in contents.values()]
    kinds = [[str(new), f"NAME_{new}"] for new in monsters.values()]
    plan = soc_oldids.plan(rows, kinds)
    assert [311, 20103, "NAME_20103"] in plan["contents"]  # the first weapon
    assert len({new for _, new, _ in plan["contents"]}) == len(contents)
    with pytest.raises(ValueError, match="20103"):
        soc_oldids.plan([r for r in rows if r[0] != "20103"], kinds)


@pytest.mark.parametrize(
    ("drop", "problems"),
    [("20005", 0), ("311", 1), ("20006", 1)],  # followed, left behind, another row
)
def test_two_builds_differ_in_ids_and_nothing_else(
    tmp_path: Path, drop: str, problems: int
) -> None:
    import soc_id_cmp

    def build(name: str, content: str, dropped: str) -> Path:
        tables = tmp_path / name / soc_id_cmp.TABLES
        tables.mkdir(parents=True)
        (tables / "content.csv").write_text(f"id,name\n{content},A\n", "utf-8")
        head = "id,drop_content_id1,hp"
        (tables / "monster.csv").write_text(f"{head}\n7,{dropped},311\n", "utf-8")
        return tmp_path / name

    before, after = build("before", "311", "311"), build("after", "20005", drop)
    assert len(soc_id_cmp.compare(before, after).problems) == problems


def test_the_checks_refuse_an_extract_of_another_rom(tmp_path: Path) -> None:
    rom = tmp_path / "x.gba"
    rom.write_bytes(b"rom")
    sha1 = hashlib.sha1(b"rom").hexdigest()
    for held, right in ((sha1, True), ("0" * 40, False)):
        manifest = {"source": {"sha1": held}}
        (tmp_path / "manifest.json").write_text(json.dumps(manifest), "utf-8")
        assert soc_checks.extract_is_of(rom, tmp_path) is right
    args = [str(tmp_path / "mod"), "--rom", str(rom), "--gba", str(tmp_path)]
    assert soc_checks.main([*args, "--export", str(tmp_path)]) == soc_checks.UNUSABLE


def test_every_check_names_its_files_in_full() -> None:
    names = ("mod", "rom", "gba", "export", "plan")
    values = {n: Path(f"/{n}") for n in names}
    for check in soc_checks.CHECKS.values():
        script, *rest = soc_checks.command(check, values)
        assert Path(script).is_file()
        assert not [a for a in rest if a.startswith("{")]


def _fiend_scene() -> list[dict[str, Any]]:
    """A fiend's scene cut to one of each kind of thing it does."""
    tremor = [
        {"op": "set_repeat", "count": 2},
        {"op": "move_party", "npc": 1},
        {"op": "wait_for_party"},
        {"op": "music", "action": 0, "id": 0x77},
        {"op": "repeat", "bytes": [1]},
    ]
    fade = {"op": "fade", "mode": 0, "timer": 8, "colours": 0xFFFF, "amount": 32}
    scene = [
        fade,
        {"op": "load_map", "map": 0x7A, "x": 11, "y": 11},
        {"op": "show_leader", "visible": False},
        {**fade, "mode": 1},
        *tremor,
        {"op": "unknown_08", "bytes": [0, 252, 8, 0, 255, 255]},
        *tremor,
        {"op": "move_npc", "npc": 0, "tiles": 3, "speed": 4, "direction": "right"},
        {"op": "unknown_21", "bytes": [1, 4]},
        {"op": "unknown_68", "bytes": [2, 1]},
        fade,
        {"op": "load_map", "map": 23, "x": 20, "y": 11},
        {"op": "end"},
    ]
    return [{**c, "at": k} for k, c in enumerate(scene)]


def test_a_fiends_scene_plays_at_the_entrance_and_comes_back() -> None:
    """The ground shakes, the witness hops with the second tremor, the statue flickers and
    goes under the light."""
    import soc_event_kinds
    import soc_fiends

    script = soc_fiends.translate(_fiend_scene(), "lock", (11, 9), (96, 90), "MSG_X")
    shown = [
        k for k, m in enumerate(script["Mnemonics"]) if m["mnemonic"] == "ShowMapTitle"
    ]
    assert [script["Mnemonics"][k - 1]["mnemonic"] for k in shown] == ["FadeIn"]
    soc_fiends.name_statue(script, 41)
    ms = script["Mnemonics"]
    main = [
        m["mnemonic"]
        for m in ms[: next(k for k, m in enumerate(ms) if m["mnemonic"] == "Exit")]
    ]
    assert main[1] == "SetEntities"
    assert main[-2:] == ["FadeOut", "ChangeMap"]
    assert main.count("Shake") == 4

    def blocks(entity: int) -> list[list[str]]:
        starts = [
            m["operands"]["iValues"][2]
            for m in ms
            if m["mnemonic"] == "SetPuppet" and m["operands"]["iValues"][1] == entity
        ]
        out = []
        for at in starts:
            end = next(k for k in range(at, len(ms)) if ms[k]["mnemonic"] == "Exit")
            out.append([m["mnemonic"] for m in ms[at + 1 : end]])
        return out

    assert blocks(soc_fiends.WITNESS_REF) == [["Move", "Move", "LookAt"], ["Move"]]
    assert blocks(41)[-2:] == [["PlayAnim"], ["Wait", "Hide"]]
    assert blocks(soc_event_kinds.LEADER) == [["Hide"]]  # moved again, it would be seen


def test_a_fiends_room_sends_the_party_to_the_scene_once_the_door_is_open() -> None:
    import soc_events
    import soc_fiends

    def room(flag: int) -> dict[str, Any]:
        return soc_events.script(
            [
                soc_events.mnemonic("Nop", label="Main"),
                soc_events.mnemonic("SetFlag", (flag,), ("ScenarioFlag1",)),
                soc_events.mnemonic("Exit"),
            ]
        )

    fade = _fiend_scene()[0]
    out = soc_fiends.send_off(room(23), 23, fade, (901, 4), "sc_scene")["Mnemonics"]
    assert [m["mnemonic"] for m in out] == [
        "Nop",
        "SetFlag",
        "FadeOut",
        "ChangeMap",
        "Exit",
    ]
    assert out[3]["operands"]["iValues"][:2] == [901, 4]
    assert out[3]["operands"]["sValues"][0] == "sc_scene"
    with pytest.raises(ValueError, match="does not set flag"):
        soc_fiends.send_off(room(21), 23, fade, (901, 4), "sc_scene")
