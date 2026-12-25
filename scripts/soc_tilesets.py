"""Which FF1 Pixel Remaster maps draw each Dawn of Souls (GBA) tileset.

The PR redrew FF1's places on the GBA's grid, cell for cell (``soc_floor``), so a GBA tileset's
tiles can be learned from the vanilla maps drawn with it on both versions. Each entry pairs the
GBA's vanilla maps (as ``scripts/legacy/ff1`` names them) with their PR maps; where several PR
maps share a size and a place name (the shops of a town, Chaos Shrine's floors), the builder
takes the one that agrees best. Paired by place name and size (FF1 PR 1.2.1.0 export, Dawn of
Souls USA); only names are recorded here, nothing from either game.
"""

from __future__ import annotations

import copy
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import soc_floor

log = logging.getLogger("soc_tilesets")

MAP_RES = "Assets/GameAssets/Serial/Res/Map"

Pair = tuple[str, tuple[str, ...]]  # (GBA map, PR maps it may be)

# below this share of agreeing cells a pair is suspect: the PR map moved, or is another place
LEAST_AGREEMENT = 0.6


@dataclass(frozen=True)
class TileSource:
    """A GBA tileset's vanilla maps and the PR group drawing them."""

    group: str
    pairs: tuple[Pair, ...]
    # GBA tile -> another GBA tile to draw in its place, for tiles the vanilla maps never use
    fallback: tuple[tuple[int, int], ...] = ()
    # the PR map is larger than the GBA map it pairs with (FF1 PR's world: 256 x 256, Dawn of Souls'
    # 255 x 255, aligned at the top left): its layers are cut to the GBA size before learning
    crop: bool = False
    # PR tiles that only fill the black pit under one vanilla map: a stack with one is learned for a
    # GBA tile only when every stack of it has one
    pit: frozenset[int] = frozenset()
    # PR map -> rows it stands lower than the GBA map: only the rows both have are learned from
    lower: tuple[tuple[str, int], ...] = ()


def _p(gba: str, *pr: str) -> Pair:
    return (gba, pr)


ELF_SHOPS = (
    "Map_20061_4",
    "Map_20061_3",
    "Map_20061_5",
    "Map_20061_6",
    "Map_20061_9",
    "Map_20061_8",
)
CHAOS_PAST = ("Map_30121_1", "Map_30121_2", "Map_30121_3", "Map_30121_4")
PRAVOKA_SHOPS = ("Map_20041_7", "Map_20041_5", "Map_20041_3", "Map_20041_4")
MELMOND_SHOPS = ("Map_20091_3", "Map_20091_1", "Map_20091_4", "Map_20091_5")
CORNELIA_SHOPS = ("Map_20021_4", "Map_20021_5", "Map_20021_6")

SOURCES: dict[int, TileSource] = {
    # Soul of Chaos's stairs down (60) is not in the base floors: it is drawn from its own cell of
    # Earth Cave's atlas (soc_layout), no longer as their stairs (37)
    1: TileSource(
        "map_30031", tuple(_p(f"0{n}", f"Map_30031_{n}") for n in range(1, 6))
    ),
    2: TileSource("map_20071", (_p("06", "Map_20071_1"),)),
    3: TileSource("map_20060", (_p("07", "Map_20060"),)),
    5: TileSource(
        "map_20061",
        (
            _p("0c", *ELF_SHOPS),
            _p("0d", *ELF_SHOPS),
            _p("0e", *ELF_SHOPS),
            _p("0f", *ELF_SHOPS),
            _p("10", "Map_20061_2"),
        ),
    ),
    6: TileSource("map_20130", (_p("11", "Map_20130"),)),
    9: TileSource(
        "map_30081",
        (
            _p("17", "Map_30081_1"),
            _p("18", "Map_30081_2"),
            _p("19", "Map_30081_3"),
            _p("1a", "Map_30081_5"),
            _p("1c", "Map_30081_6"),
            _p("1d", "Map_30081_7"),
            _p("1e", "Map_30081_8"),
        ),
        # the water of Map_30081_3 has no bed, that of the other maps has
        pit=frozenset({549}),
        lower=(("Map_30081_2", 2),),
    ),
    11: TileSource(
        "map_30121",
        tuple(_p(g, *CHAOS_PAST) for g in ("20", "21", "22", "23"))
        + tuple(_p(f"2{4 + k}", f"Map_30121_{5 + k}") for k in range(4)),
    ),
    12: TileSource("map_30041", (_p("28", "Map_30041_1"),)),
    13: TileSource(
        "map_30051",
        tuple(_p(f"2{c}", f"Map_30051_{n}") for n, c in enumerate("9abcde", start=1)),
    ),
    14: TileSource("map_20110", (_p("2f", "Map_20110"),)),
    17: TileSource("map_20101", (_p("37", "Map_20101_1"),)),
    18: TileSource(
        "map_20011",
        (_p("38", "Map_20011_1"), _p("39", "Map_20011_2")),
        lower=(("Map_20011_1", 1),),
    ),
    19: TileSource("map_20020", (_p("3a", "Map_20020"),), lower=(("Map_20020", 1),)),
    20: TileSource(
        "map_20021",
        (
            _p("3b", "Map_20021_1"),
            _p("3c", "Map_20021_3", "Map_20021_2"),
            _p("3d", "Map_20021_3", "Map_20021_2"),
            _p("3e", *CORNELIA_SHOPS),
        ),
    ),
    22: TileSource(
        "map_30061",
        (
            _p("42", "Map_30061_1"),
            _p("43", "Map_30061_2"),
            _p("44", "Map_30061_4"),
            _p("45", "Map_30061_3"),
            _p("46", "Map_30061_5"),
        ),
    ),
    23: TileSource("map_20150", (_p("47", "Map_20150"),)),
    26: TileSource(
        "map_30071",
        tuple(_p(f"4{c}", f"Map_30071_{n}") for n, c in enumerate("def", start=1)),
    ),
    27: TileSource(
        "map_30101",
        (
            _p("50", "Map_30101_1", "Map_30101_2"),
            _p("51", "Map_30101_1", "Map_30101_2"),
            _p("52", "Map_30101_3"),
        ),
    ),
    28: TileSource("map_30091", (_p("53", "Map_30091_1"),)),
    29: TileSource(
        "map_20121",
        (
            _p("54", "Map_20121_3"),
            _p("55", "Map_20121_2"),
            _p("56", "Map_20121_1"),
        ),
    ),
    30: TileSource("map_20051", (_p("57", "Map_20051_1"),)),
    31: TileSource("map_20081", (_p("58", "Map_20081_1"),)),
    32: TileSource(
        "map_30021",
        (
            _p("59", "Map_30021_1"),
            _p("5a", "Map_30021_2"),
            _p("5b", "Map_30021_3"),
        ),
    ),
    33: TileSource(
        "map_30111",
        (
            _p("5c", "Map_30111_1", "Map_30111_2"),
            _p("5d", "Map_30111_1", "Map_30111_2"),
            _p("5e", "Map_30111_3"),
            _p("5f", "Map_30111_4"),
            _p("60", "Map_30111_5"),
        ),
    ),
    34: TileSource("map_20031", (_p("61", "Map_20031_1"),)),
    35: TileSource("map_20040", (_p("62", "Map_20040"),)),
    36: TileSource(
        "map_20041",
        (
            _p("63", "Map_20041_1"),
            _p("64", *PRAVOKA_SHOPS),
            _p("65", "Map_20041_6"),
            _p("66", *PRAVOKA_SHOPS),
        ),
    ),
    37: TileSource(
        "map_20041",
        (
            _p("67", *PRAVOKA_SHOPS),
            _p("68", *PRAVOKA_SHOPS),
            _p("69", "Map_20041_2"),
        ),
    ),
    38: TileSource("map_20090", (_p("6a", "Map_20090"),)),
    39: TileSource(
        "map_20091",
        (
            _p("6b", "Map_20091_2"),
            _p("6c", *MELMOND_SHOPS),
            _p("6d", *MELMOND_SHOPS),
        ),
    ),
    # Dawn of Souls' world tileset: its world map and Hellfire's small worlds (0x95, 0xD2, 0xD3), drawn
    # with FF1 PR's own world map (without it they took Lufenia's stone, with no water)
    0: TileSource("map_10010", (_p("00", "Map_10010"),), crop=True),
    41: TileSource("map_20160", (_p("70", "Map_20160"),)),
    43: TileSource("map_20140", (_p("72", "Map_20140"),), lower=(("Map_20140", 1),)),
}


def group_dir(group: str) -> str:
    return group[0].upper() + group[1:]


def res(export: Path, group: str) -> Path:
    return export / group / MAP_RES / group_dir(group)


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


@dataclass
class Learned:
    """A tileset's table and the PR map new floors drawn with it start from."""

    table: soc_floor.TileTable
    template: str  # PR map name
    pairs: list[tuple[str, str]]  # (GBA map, PR map) used
    # GBA tile -> the learned tile it is drawn as, for a tile the atlas has no picture of (soc_layout)
    closest: dict[int, int] = field(default_factory=dict)


def choose_template(layers: dict[str, soc_floor.Schema]) -> str:
    """The map with the most data layers (a dungeon's room and corridor collision, its water)."""
    return max(
        layers, key=lambda n: (len(layers[n].tiles) + len(layers[n].collision), n)
    )


def cropped(
    asset: dict[str, Any], width: int, height: int, top: int = 0
) -> dict[str, Any]:
    """A tile asset (tilemap or collision) cut to ``width`` x ``height`` cells from the left of row ``top``."""
    out = copy.deepcopy(asset)

    def cut(layers: list[dict[str, Any]]) -> None:
        for layer in layers:
            cut(layer.get("layers", []))
            data = layer.get("data")
            if data is None:
                continue
            w = layer.get("width") or asset["width"]
            layer["data"] = [
                data[(top + y) * w + x] for y in range(height) for x in range(width)
            ]
            layer["width"], layer["height"] = width, height

    cut(out.get("layers", []))
    out["width"], out["height"] = width, height
    return out


def paired(
    export: Path, source: TileSource, pr: str, gba: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """The GBA map and a PR map's tilemap and collision, cut to the cells that show the same place."""
    tilemap, collision, _ = soc_floor.pr_layers(res(export, source.group) / pr)
    width, height = gba["width"], gba["height"]
    if source.crop and (tilemap["width"], tilemap["height"]) > (width, height):
        tilemap = cropped(tilemap, width, height)
        collision = cropped(collision, width, height)
    lower = dict(source.lower).get(pr, 0)
    if lower and (tilemap["width"], tilemap["height"]) == (width, height):
        height -= lower
        tilemap = cropped(tilemap, width, height, lower)
        collision = cropped(collision, width, height, lower)
        cells = width * height
        gba = gba | {
            "height": height,
            "tiles": gba["tiles"][:cells],
            "collision": gba["collision"][:cells],
        }
    return gba, tilemap, collision


def resolve_pairs(
    gba_maps: Path, export: Path, source: TileSource
) -> list[tuple[str, str]]:
    """Each GBA map with the one PR map of its candidates that agrees with it best (each PR map
    used once)."""
    used: set[str] = set()
    out: list[tuple[str, str]] = []
    for gba_name, candidates in source.pairs:
        whole = _read(gba_maps / f"{gba_name}.json")
        best: tuple[float, str] | None = None
        for pr in candidates:
            if pr in used:
                continue
            gba, tilemap, collision = paired(export, source, pr, whole)
            if (tilemap["width"], tilemap["height"]) != (gba["width"], gba["height"]):
                continue
            schema = soc_floor.schema_of(tilemap, collision)
            score = soc_floor.learn([(gba, tilemap, collision)], schema).agreement
            if best is None or score > best[0]:
                best = (score, pr)
        if best is None:
            raise ValueError(
                f"GBA map {gba_name}: no PR map of its size among {candidates}"
            )
        if best[0] < LEAST_AGREEMENT:
            log.warning(
                "GBA map %s: only %.0f%% of its cells agree with %s; is it moved?",
                gba_name,
                100 * best[0],
                best[1],
            )
        used.add(best[1])
        out.append((gba_name, best[1]))
    return out


def learn(gba_maps: Path, export: Path, source: TileSource) -> Learned:
    pairs = resolve_pairs(gba_maps, export, source)
    if not pairs:
        raise ValueError(f"{source.group}: no vanilla map pairs")
    data = []
    schemas: dict[str, soc_floor.Schema] = {}
    for gba_name, pr in pairs:
        whole = _read(gba_maps / f"{gba_name}.json")
        gba, tilemap, collision = paired(export, source, pr, whole)
        schemas[pr] = soc_floor.schema_of(tilemap, collision)
        data.append((gba, tilemap, collision))
    template = choose_template(schemas)
    table = soc_floor.learn(data, schemas[template], source.pit)
    log.info(
        "%s: %d GBA tiles from %d maps, %.1f%% of cells agree; drawn on %s",
        source.group,
        len(table.stacks),
        len(pairs),
        100 * table.agreement,
        template,
    )
    return Learned(table, template, pairs)
