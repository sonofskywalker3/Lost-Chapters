"""The four Soul of Chaos dungeons for FF1 Pixel Remaster, built from Dawn of Souls (GBA) data.

Everything comes from the player's own files: the GBA maps, dungeon table and events written by
``scripts/legacy/ff1 extract --all`` and the PR maps of their Magicite export.

Each GBA map becomes one PR map, drawn in the PR tiles of the base-game group drawn with the same
GBA tileset (``soc_tilesets``) and added to that group, with PR map id ``MAP_ID_BASE`` + the GBA
map id. Floors come in a fixed order: the GBA rolls a new order of each dungeon's normal maps on
every visit (``dungeons.json``, ``generator``); here floor n is the dungeon's n-th normal map, with
its boss floors where the GBA puts them. Each map's ways out are the GBA's: its exits (to the world
map, to its own rooms, to the side maps) and its stairs to the next floor.
"""

from __future__ import annotations

import copy
import csv
import dataclasses
import json
import logging
from collections import Counter
from collections.abc import Container
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import soc_beavers
import soc_bosses
import soc_build
import soc_cells
import soc_content
import soc_counts
import soc_deals
import soc_effects
import soc_encounters
import soc_event_kinds
import soc_events
import soc_fiends
import soc_flags
import soc_floor
import soc_gear_rank
import soc_habitat_cmp
import soc_ids
import soc_inns
import soc_inputs
import soc_kaipo
import soc_lampglow
import soc_languages
import soc_languages_words as words
import soc_layout
import soc_mends
import soc_monsters
import soc_moods
import soc_newlooks
import soc_newtiles
import soc_npcs
import soc_oldids
import soc_packs
import soc_poses
import soc_recolour
import soc_resist
import soc_romfloor
import soc_roomdoors
import soc_see_map
import soc_shops
import soc_sky
import soc_spins
import soc_stairs
import soc_statues
import soc_tilesets
import soc_trial
import soc_water
import soc_waterbed
import soc_world
from PIL import Image
from soc_build import MASTER_DIR, ModWriter, NewMap, add_map

log = logging.getLogger("soc_dungeon")

# PR map (and map script) id = this + GBA map id: 0x78 -> 900 ... 0xD3 -> 991; the game's own
# ids run to 802 (FF1 PR 1.2.1.0)
MAP_ID_BASE = 780
WORLD_GBA_MAP = 0
WORLD_MAP_ID = 1
NEXT_FLOOR = "next_floor"
FIRST_AREA_ID = 900  # one area (place name) per dungeon: 900-903
AVAILABLE, UNAVAILABLE = "1", "0"  # map.csv's *_availability values
# Stairs lead to this arrival point, which every floor has at its first start point: the plugin
# (plugins/SoulOfChaos/Visits.cs) sends a party arriving there to the visit's next floor instead
STAIRS_POINT = 63
# where a floor's own falls come back to its start: a fresh arrival there shows the floor's banner,
# a fall does not, so the cell has a second arrival point
FALL_POINT = 62
# Each GBA map's own track (its header's music id, HMS Jayne ids/music-and-sound.md) as FF1 PR's
# bgm id: learned from the base maps the tilesets pair (every pair agrees), and by name for Main
# Theme, Sailing Ship and Game Over (bgm_asset.csv, 1.2.1.0). Ids outside it keep the base row's.
GBA_MUSIC_TO_BGM = {
    0x03: 2,  # Castle Cornelia
    0x04: 70,  # Main Theme
    0x05: 71,  # Chaos Shrine
    0x06: 3,  # Matoya's Cave
    0x07: 72,  # Town
    0x08: 73,  # Shop
    0x09: 74,  # Inn
    0x0A: 4,  # Sailing Ship
    0x0B: 5,  # Sunken Shrine
    0x0C: 6,  # Dungeon
    0x0F: 7,  # Mt. Gulg
    0x10: 8,  # Flying Fortress
    0x14: 79,  # Game Over
    0x16: 81,  # Church
    0x1F: 10,  # The Ruined Castle
}


@dataclass(frozen=True)
class Dungeon:
    index: int  # in dungeons.json
    name: str  # English place name
    # the PR world-map cell whose look and passability the dungeon's door takes (a base cave
    # entrance drawn with the same GBA world tile), or None to keep the cell as it is
    world_lookalike: tuple[int, int] | None
    world_point: int  # the world map's arrival point for leaving the dungeon
    # the PR flag (ScenarioFlag1) that opens it: the fiend whose crystal the GBA waits for
    lock_flag: int
    # a PR world cell whose picture over the ground (GroundLayer and UpperLayer) is laid on the door
    # after the lookalike's layers, when the lookalike passes like the door but looks otherwise
    world_picture: tuple[int, int] | None = None

    @property
    def area_id(self) -> int:
        return FIRST_AREA_ID + self.index

    @property
    def area_key(self) -> str:
        return f"MSG_MAP_NAME_SOC_{self.index + 1:02d}"

    @property
    def statue_key(self) -> str:
        return f"MSG_SOC_STATUE_{self.index + 1:02d}"


def lock_cells(entrance: dict[str, Any], d: Dungeon) -> list[tuple[int, int]]:
    """The cells the GBA's statue holds shut until the dungeon opens: the statue and the blocks
    beside it, which its entrance script takes away together."""
    statue = [
        (n["x"], n["y"])
        for n in entrance["npcs"]
        if n["event"] == STATUE_EVENT_FIRST + d.index
    ]
    blocks = [(t["x"], t["y"]) for t in entrance["triggers"] if t["kind"] == BLOCK]
    return statue + blocks


def statue_npc(
    template: dict[str, Any], statue: dict[str, Any], entity_id: int, d: Dungeon
) -> dict[str, Any]:
    """The statue in front of the stairs, on its blocker's cell: drawn as its fiend in grey (Dawn of
    Souls' stone fiend; soc_statues), or in its own colours if the grey copy could not be made. It
    stands still and says its line when talked to."""
    look = (
        STATUE_OBJECTS[d.index]
        if len(STATUE_OBJECTS) > d.index
        else soc_npcs.SPRITES[statue["sprite"]]
    )
    return soc_npcs.place(
        template,
        statue["x"],
        statue["y"],
        entity_id,
        {
            "asset_id": look,
            "message_key": d.statue_key,
            # the NPC template's action runs its script; the statue has none, so it must talk
            "action_id": NPC_TALK,
            "script_id": 0,
            "direction": 0,
            "move_type": 0,
            "move_step": 0,
        },
        "SocStatue",
    )


# Lookalikes: Earthgift's GBA world tile (258, a cave mouth over grass) is the cave door at
# (192, 176), FF1 PR's plain mouth on grass (the Cavern of Earth's own (58, 179) also carries the pond
# edge's animation below it); Hellfire's (211) the Dragon Caves door at (85, 51); Whisperwind's
# door is reached by canoe like the Waterfall Cavern's (47, 21), whose cell is bare river, and drawn as
# the original draws it (255, the same cave mouth over the river) with FF1 PR's mouth from (192,
# 176) laid over that river, which FF1 PR paints under its tiles; Lifespring's is entered from the sea,
# which no PR door is.
# Locks: the GBA's entrance scripts wait for story flags 0x11, 0x13, 0x1D and 0x22 (the Earth,
# Fire, Water and Air crystals lit); the PR's flags for beating Lich, Kary, Kraken and Tiamat
# are ScenarioFlag1 21, 23, 34 and 35 (FF1PRAP Enums/GameFlags.cs, MIT; 21 checked in the
# 1.2.1.0 export: Lich's battle script sc_e_0021_2 sets it)
PR_CAVE_MOUTH = (192, 176)  # FF1 PR's cave mouth on grass, no upper tile
DUNGEONS = (
    Dungeon(0, "Earthgift Shrine", PR_CAVE_MOUTH, 900, 21),
    Dungeon(1, "Hellfire Chasm", (85, 51), 901, 23),
    Dungeon(2, "Lifespring Grotto", None, 902, 34),
    Dungeon(3, "Whisperwind Cove", (47, 21), 903, 35, world_picture=PR_CAVE_MOUTH),
)
# Floors left out (reduced): the stairs before them lead to the floor after. Each needs play the
# mod cannot give yet, and built as maps they would trap the party.
LEFT_OUT = {}


@dataclass(frozen=True)
class Barred:
    """A door barred for good (Whisperwind's cursed village 0xAC): once the floor's
    boss, in a side map, is beaten, Dawn of Souls sends the party to the restored copy (0x80, whose
    door at the same cell leads on) instead (switched_exits)."""

    cell: tuple[int, int]
    event: int  # the bar's message


# copies of a floor Dawn of Souls shows once its task is done (Whisperwind's restored village)
RESTORED = frozenset({0x80})
BARRED = {0xAC: Barred((37, 10), 0x23CB)}


def barred_key(b: Barred) -> str:
    return f"MSG_SOC_BARRED_{b.event:04X}"


# NPCs left out (reduced), by GBA event
LEFT_OUT_EVENTS = {
    0x23CB: "Whisperwind B30's barred door: built as a blocker the boss's flag lifts",
}
KAIPO: list[
    soc_kaipo.Place
] = []  # FF4 PR's Kaipo, when --ff4 and --game were given (0xC1)
NPC_RUN_SCRIPT, NPC_TALK = soc_events.RUN_SCRIPT, soc_events.TALK
CLEAR_OBJECT: list[int] = []  # the invisible field sprite (soc_statues.add_clear)
GAME: list[Path] = []  # the game's Content folder, when the build was given --game
GBA_DIR: list[
    Path
] = []  # the ROM's extract, for art taken from it on the player's machine
# reveals.json (plugin Reveals.cs): PR map -> its sprite changes and its dealt NPCs' entities
REVEALS: dict[str, Any] = {}
REVEALS_FILE = "reveals.json"
# walkers.json (plugin Walkers.cs): PR map -> its wandering people's object ids -> pace and rest
# (soc_npcs.walk_pace), and the cells nobody wanders onto (on a world its shut ground too)
WALKERS: dict[str, dict[str, Any]] = {}
WALKERS_FILE = "walkers.json"
# drifts.json (plugin Drifts.cs): PR map -> object id -> its pixel path ([frame, x, y] from where an
# event puts it): the giant's Star Ruby (soc_event_kinds.drift_path)
DRIFTS: dict[str, dict[str, list[list[int]]]] = {}
DRIFTS_FILE = "drifts.json"
# offsets.json (plugin Offsets.cs): PR map -> object id -> [x, y, front]: an added sprite drawn off its
# cell and before the leader (the "!" over a talker)
OFFSETS: dict[str, dict[str, list[float]]] = {}
OFFSETS_FILE = "offsets.json"
# loops.json (plugin Loops.cs): PR map -> its objects that go through their pictures all the time
# (soc_fieldsprites.looping_objects)
LOOPS: dict[str, list[int]] = {}
LOOPS_FILE = "loops.json"
# puppet_drifts.json (plugin Drifts.cs): the cue flag, and PR map -> the cues of its inn's rest scene in
# order, each party puppet id -> its pixel path (soc_inn_scene)
PUPPET_DRIFTS: dict[str, list[dict[str, list[list[int]]]]] = {}
PUPPET_DRIFTS_FILE = "puppet_drifts.json"
STATUE_OBJECTS: list[
    int
] = []  # the grey statues' mapobject ids by dungeon (soc_statues)
STATUE_EVENT_FIRST = (
    9205  # the entrance statues' events, 0x23F5-0x23F8, one per dungeon
)
LOCK_SET = "ev_soc_lock"
BLOCK = "block"


def floor_key(floor: int, safe: bool = False) -> str:
    """The text key of a floor's title, "B<n>" as Dawn of Souls numbers them, or of the title
    marked safe (the plugin's VisitLogic.FloorNameKey picks one)."""
    return f"MSG_MAP_NAME_SOC_B{floor:02d}{'_SAFE' if safe else ''}"


def map_floor_key(map_id: int) -> str:
    """A floor map's own title key: its text is the depth it stands at, "B<n>" (the fixed
    order's to start with; the plugin sets the visit's on arrival, as Dawn of Souls' banner
    shows the depth, never the map)."""
    return f"MSG_MAP_NAME_SOC_M{map_id}"


MAX_FLOORS = 40


def pr_map_id(gba_id: int) -> int:
    return MAP_ID_BASE + gba_id


def gba_name(gba_id: int) -> str:
    return f"{gba_id:02x}"


def tileset_of(gba: dict[str, Any]) -> int:
    return int(Path(gba["tileset"]).stem)


def floor_sequence(dungeon: dict[str, Any]) -> list[int]:
    """GBA map of floors 1..n, in the fixed order: boss floors where the GBA has them, the normal
    maps in the dungeon table's order in between."""
    bosses = {b["floor"]: b["map"] for b in dungeon["boss_floors"]}
    normals = iter(dungeon["normal_maps"])
    seq = []
    for n in range(1, dungeon["floors"] + 1):
        seq.append(bosses[n] if n in bosses else next(normals))
    if next(normals, None) is not None:
        raise ValueError(f"dungeon {dungeon['label']}: more normal maps than floors")
    return seq


@dataclass
class Planned:
    """A GBA map as it is built: its PR map and the places other maps lead to on it."""

    gba_id: int
    dungeon: Dungeon
    floor: int  # 0 for the entrance; a side map counts as the floor that leads to it
    gba: dict[str, Any]
    spec: NewMap | None = None
    points: list[tuple[int, int]] = field(default_factory=list)  # arrival 1, 2, ...
    # an arrival cell -> the way Dawn of Souls faces the party there (start points, exit records)
    facing: dict[tuple[int, int], str] = field(default_factory=dict)
    # where its own warps and events lead back onto it: no banner there (same_map_arrivals)
    own_arrivals: set[tuple[int, int]] = field(default_factory=set)
    # an oasis: [x, y, arrival point] of each side of the palm (the airship scene's return)
    palm_returns: list[list[int]] = field(default_factory=list)
    # exits the map's boss switches to another record (ChangeYukaEvent): cell -> the new exit
    switched: dict[tuple[int, int], dict[str, Any]] = field(default_factory=dict)
    # how it is drawn: the GBA tileset whose PR group draws it, and its table
    source: int | None = None
    table: soc_floor.TileTable | None = None
    bosses: list[soc_bosses.Boss] = field(default_factory=list)
    things: list[soc_npcs.Thing] = field(default_factory=list)
    thing_scripts: dict[str, dict[str, Any]] = field(default_factory=dict)
    # an added sprite's placeholder -> its pixel path (soc_npcs.Translated.drifts)
    drifts: dict[int, list[list[int]]] = field(default_factory=dict)
    # a script's entity placeholder (soc_trial.npc_ref / event_ref) -> its entity id
    entity_refs: dict[int, int] = field(default_factory=dict)
    gone_npcs: list[int] = field(
        default_factory=list
    )  # NPCs an event removes for the visit
    walked_npcs: list[int] = field(
        default_factory=list
    )  # NPCs whose event walks them aside
    # a dealt floor's sprite changes (Feyhome's tricksters): (the event's script, the PR flag),
    # and each dealt NPC's placeholder (reveals.json, plugin Reveals.cs)
    reveals: list[tuple[str, int]] = field(default_factory=list)
    reveal_slots: dict[int, str] = field(default_factory=dict)
    chest_art: list[tuple[int, int]] = field(
        default_factory=list
    )  # NPCs drawn as a chest
    # a generated chest's cell -> the gids under it on its animated layers (draw_chests)
    chest_floors: dict[tuple[int, int], list[int]] = field(default_factory=dict)
    boss_sets: soc_bosses.FloorBosses | None = None
    # a task floor's stairs (soc_stairs.TASK_EVENTS): (cell, ScenarioFlag1 flags, the gids its
    # region shows until the flags are set, one per animated layer in TILE_LAYERS order)
    task_stairs: tuple[tuple[int, int], list[int], list[int]] | None = None
    task_flags: list[int] = field(default_factory=list)  # all set once its task is done

    def point(self, cell: tuple[int, int]) -> int:
        if cell not in self.points:
            self.points.append(cell)
        return self.points.index(cell) + 1


@dataclass
class Plan:
    maps: dict[int, Planned]
    sequence: dict[int, list[int]]  # dungeon index -> entrance, floor 1, ..., floor n
    # a floor map -> the other maps a roll may put in its place (Hellfire 0x95 -> 0xD2, 0xD3)
    alternates: dict[int, tuple[int, ...]] = field(default_factory=dict)
    # dungeon index -> the entrance's arrival point a wipe-out revives the party at
    wipeout_points: dict[int, int] = field(default_factory=dict)

    def is_floor(self, p: Planned) -> bool:
        """``p`` is a floor of its dungeon (or a map a roll puts in a floor's place), not the
        entrance or a side map."""
        if p.floor <= 0:
            return False
        main = self.sequence[p.dungeon.index][p.floor]
        return p.gba_id == main or p.gba_id in self.alternates.get(main, ())

    # once maps are assigned: stairs skip floors that are not built, exits to them are dropped
    built_only: bool = False


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def event_commands(gba_dir: Path, event: int) -> list[dict[str, Any]]:
    """A Dawn of Souls event's commands (0: no event, none)."""
    if not event:
        return []
    return _read(gba_dir / "events" / f"{event:x}.json")["commands"]


STEPS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}
WALK_ENDERS = frozenset(
    {"remove_npc", "unknown_9d"}
)  # the NPC leaves: no walk's end to stand at
SELF = 0  # move_npc's NPC 0: the one whose event runs


def stepped_aside(gba_dir: Path, gba: dict[str, Any], npc: dict[str, Any]) -> None:
    """A standing NPC whose event walks it elsewhere (Whisperwind's village elder, who steps out
    of the only way to the bridge once spoken to): where the walk ends, as ``walk_end`` (its
    event walks it there and a copy stands there on later entries this visit). None if the end
    is blocked."""
    if npc.get("speed") or not npc["event"]:
        return
    x, y = npc["x"], npc["y"]
    commands = event_commands(gba_dir, npc["event"])
    moves = [
        k
        for k, c in enumerate(commands)
        if c["op"] == "move_npc" and c["npc"] == SELF and c["direction"] in STEPS
    ]
    if not moves:
        return
    # one walk only: its steps in one stretch (pacing between them), the NPC never removed
    # (Toy Town's child walks, talks, walks on and leaves: not a walker)
    between = commands[moves[0] : moves[-1] + 1]
    if any(
        c["op"] != "move_npc" and c["op"] not in soc_npcs.PACING_OPS for c in between
    ) or any(c["op"] in WALK_ENDERS for c in commands):
        return
    for k in moves:
        c = commands[k]
        dx, dy = STEPS[c["direction"]]
        x, y = x + dx * c["tiles"], y + dy * c["tiles"]
    w, h = gba["width"], gba["height"]
    inside = (x, y) != (npc["x"], npc["y"]) and 0 <= x < w and 0 <= y < h
    if not inside or gba["collision"][y * w + x] == soc_floor.BLOCKED_ALL:
        return
    if gba.get("id") in RESTORED:
        # the restored village has no start-up: the elder already stands where 0xAC's walk ends,
        # walks on from there (before the boss, task flags 0 and 1 clear) and is back at his post
        # on the next entry. A plain walk, no copy
        npc["walks_free"] = True
    else:
        npc["walk_end"] = (x, y)


PLACE_NPC = "place_npc"
KEEP_FACING = (
    0  # place_npc's direction byte 0: the routine leaves the NPC's facing as it is
)


def placed_facings(gba: dict[str, Any]) -> None:
    """A walker's copy faces the way the start-up places it: Dawn of Souls' op 0x45
    place_npc (routine 0x0805E83C) moves NPC n to (x, y) and, when its direction byte is not 0,
    hands that byte to the state routine 0x08014750 as the NPC's state, so 1-3 are states 1-3
    (up, right, left; 0xAC's elder, sprite 0x88: state 2 = frames 4-5, right). Read on every
    path of the start-up: the copy stands at the walk's end on the entries after the walk, which
    is the path where the start-up places it there."""
    npcs = gba.get("npcs", [])
    for c in gba.get("init_commands", []):
        if c.get("op") != PLACE_NPC or c.get("direction", KEEP_FACING) == KEEP_FACING:
            continue
        n = c["npc"]
        if n < len(npcs) and npcs[n].get("walk_end") == (c["x"], c["y"]):
            npcs[n]["walk_end_facing"] = c["direction"]


# Floors whose void sends a party that steps into it back to the floor's start: Lifespring 0xA9,
# the Shimmering Walkways (code-driven, HMS Jayne maps/tilesets.md; seen on Dawn of Souls: one
# step off the walkway at (36, 14) and the party stood at the start (36, 26))
FALL_MAPS = frozenset({0xA9})
# tiles that drop the party as the void does (0xA9; seen for 0xED on Dawn of Souls)
FALL_TILES = frozenset({0x1D, 0xDD, 0xED})


def fall_exits(gba: dict[str, Any]) -> None:
    """Every void cell beside a walkway, and every cell of a falling tile, becomes an exit to the
    floor's first start point (a door to the same map, as the dancers' warps are). Only that ring:
    the party never gets further."""
    w, h = gba["width"], gba["height"]
    tiles = gba["tiles"]
    start = gba["floor"]["start_points"][0]
    walkway = {
        c
        for c in soc_floor.reachable(gba, soc_floor.feature_cells(gba))
        if tiles[c[1] * w + c[0]] != soc_floor.OUTSIDE_TILE
    }
    ring = set()
    for x, y in walkway:
        for dx, dy in NEIGHBOURS:
            nx, ny = x + dx, y + dy
            if (
                0 <= nx < w
                and 0 <= ny < h
                and tiles[ny * w + nx] == soc_floor.OUTSIDE_TILE
            ):
                ring.add((nx, ny))
    ring |= {(i % w, i // w) for i, t in enumerate(tiles) if t in FALL_TILES}
    gba["exits"] = [
        *gba["exits"],
        *(
            {
                "x": x,
                "y": y,
                "to_map": gba["id"],
                "to_x": start["x"],
                "to_y": start["y"],
            }
            for x, y in sorted(ring)
        ),
    ]


def warp_triggers(gba_dir: Path, gba: dict[str, Any]) -> None:
    """A trigger whose event only moves the party elsewhere on the same map (the dancers' floor's
    rooms) becomes an exit to that cell: a script's ChangeMap to the map the party is on does
    nothing in FF1 PR 1.2.1.0 (checked: the trigger at 0x99 (27, 16)), while a door to the same
    map works (the boss floors' altars). Its flag checks are followed with the flags the floor's
    map script sets on entry."""
    soc_flags = frozenset(
        f - soc_npcs.SOC_FLAG_BASE for f in soc_npcs.init_flags(gba.get("init_ops", ()))
    )
    kept, exits = [], list(gba["exits"])
    for t in gba.get("triggers", []):
        if t.get("kind") == "event" and t.get("event"):
            event = _read(gba_dir / "events" / f"{t['event']:x}.json")
            dest = soc_npcs.event_destination(event, soc_flags)
            if (
                soc_npcs.only_warps(event)
                and dest is not None
                and dest[0] == gba["id"]
                and gba["id"]
                != DANCE_MAP  # 0x99's are warps with their effect (route_warp)
            ):
                exits.append(
                    {
                        "x": t["x"],
                        "y": t["y"],
                        "to_map": dest[0],
                        "to_x": dest[1],
                        "to_y": dest[2],
                    }
                )
                continue
        kept.append(t)
    gba["triggers"], gba["exits"] = kept, exits


def plan(gba_dir: Path, dungeons: tuple[Dungeon, ...] = DUNGEONS) -> Plan:
    """Every map of the dungeons: entrance, floors in order, and the side maps their exits lead
    to, with their start points as arrival points 1..n."""
    states: dict[int, list[list[int]]] | None = None  # which held frames are facings
    table = _read(gba_dir / "dungeons.json")["dungeons"]
    maps: dict[int, Planned] = {}
    sequence: dict[int, list[int]] = {}

    def add(gba_id: int, d: Dungeon, floor: int) -> None:
        nonlocal states
        if gba_id in maps:
            return
        gba = soc_floor.with_canoe_water(
            soc_mends.with_mended_tiles(
                _read(gba_dir / "maps" / f"{gba_name(gba_id)}.json")
            )
        )
        image = gba_dir / str(gba.get("tileset", "")).replace(".json", ".png")
        gba["tile0_drawn"] = soc_floor.tile0_drawn(image)
        for n in gba.get("npcs", []):
            stepped_aside(gba_dir, gba, n)
        if gba.get("init_event"):
            gba["init_commands"] = _read(gba_dir / gba["init_event"])["commands"]
            gba["init_ops"] = [c["op"] for c in gba["init_commands"]]
            placed_facings(gba)
            if states is None:
                states = soc_poses.sprite_states(gba_dir)
            gba["sprite_states"] = states
        warp_triggers(gba_dir, gba)
        if gba_id in FALL_MAPS:
            fall_exits(gba)
        p = Planned(gba_id, d, floor, gba)
        p.switched = switched_exits(gba_dir, gba)
        p.task_flags = soc_stairs.task_flags(gba_dir, gba_id)
        p.own_arrivals = same_map_arrivals(gba_dir, gba, gba_id)
        for s in gba.get("floor", {}).get("start_points", []):
            p.point((s["x"], s["y"]))
            p.facing[(s["x"], s["y"])] = s.get("facing", "down")
        maps[gba_id] = p
        for e in [*gba["exits"], *p.switched.values()]:
            if e["to_map"] not in (WORLD_GBA_MAP, gba_id):
                add(e["to_map"], d, floor)

    alternates: dict[int, tuple[int, ...]] = {}
    wipeout_points: dict[int, int] = {}
    world = _read(gba_dir / "maps" / f"{gba_name(WORLD_GBA_MAP)}.json")
    alternate = _read(gba_dir / "dungeons.json").get("alternate_map", {})
    for d in dungeons:
        data = table[d.index]
        seq = [data["entrance_map"], *floor_sequence(data)]
        sequence[d.index] = seq
        for floor, gba_id in enumerate(seq):
            add(gba_id, d, floor)
            # the maps a roll may put in this one's place, on the same floor (Hellfire 0x95)
            if gba_id == alternate.get("map"):
                others = tuple(
                    g for g in alternate["replaced_by_one_of"] if g != gba_id
                )
                alternates[gba_id] = others
                for other in others:
                    add(other, d, floor)
        # the entrance's arrival point 1: where the world map's door leads
        for cell in world_arrivals(world, data["entrance_map"]):
            maps[data["entrance_map"]].point(cell)
        # where a wipe-out revives the party (Dawn of Souls' table: below the stairs)
        wipe = data.get("wipeout")
        if wipe and wipe["map"] == data["entrance_map"]:
            entrance = maps[data["entrance_map"]]
            wipeout_points[d.index] = entrance.point((wipe["x"], wipe["y"]))
            entrance.facing.setdefault(
                (wipe["x"], wipe["y"]), wipe.get("facing", "down")
            )
    # the beaver floor's reload after a wrong answer: the party faces as its event says
    if soc_beavers.BEAVER_MAP in maps:
        beaver_floor = maps[soc_beavers.BEAVER_MAP]
        beaver_floor.facing.update(reload_arrivals(gba_dir))
    # each exit's arrival faces as its record says (the world's doors into the entrances too)
    switched = [e for m in maps.values() for e in m.switched.values()]
    for (
        e
    ) in switched:  # the switched exits' arrivals, numbered before their maps are built
        maps[e["to_map"]].point((e["to_x"], e["to_y"]))
    for source in [world, *(m.gba for m in maps.values()), {"exits": switched}]:
        for e in source.get("exits", []):
            target = maps.get(e["to_map"])
            if target is not None and e.get("facing"):
                target.facing.setdefault((e["to_x"], e["to_y"]), e["facing"])
    return Plan(maps, sequence, alternates, wipeout_points=wipeout_points)


CHANGE_EXIT = (
    "unknown_77"  # ChangeYukaEvent: x, y, new feature number, old (1-based records)
)


def switched_exits(
    gba_dir: Path, gba: dict[str, Any]
) -> dict[tuple[int, int], dict[str, Any]]:
    """The exits the map's start-up script switches once its floor's task is done: Dawn of
    Souls' ChangeYukaEvent (opcode 0x77: x, y, new and old exit record, 1-based), which 0x7F's
    start-up runs while its boss flag is set (Whisperwind's way back to the restored village)."""
    if not gba.get("init_event"):
        return {}
    out = {}
    records = gba.get("exit_records", [])
    for c in _read(gba_dir / gba["init_event"])["commands"]:
        if c["op"] != CHANGE_EXIT:
            continue
        x, y, new = c["bytes"][0], c["bytes"][1], c["bytes"][2] | c["bytes"][3] << 8
        if 0 < new <= len(records):
            out[(x, y)] = {**records[new - 1], "x": x, "y": y}
    return out


SWITCH_OFF_SET, SWITCH_ON_SET = "ev_soc_exit_before", "ev_soc_exit_after"


def switch_sets(
    entity: dict[str, Any], p: Planned, the_plan: Plan
) -> tuple[dict[str, dict[str, Any]], list[tuple[int, int, str]]]:
    """Moves each switched exit's door into a set shown while the map's boss flag is clear, and
    adds the new door in a set shown once it is set; returns the sets and their gates."""
    switched = {c: e for c, e in p.switched.items() if c not in owned_door_cells(p.gba)}
    if not switched:
        return {}, []
    if len(p.bosses) != 1:
        raise ValueError(f"map {gba_name(p.gba_id)}: a switched exit needs one boss")
    flag = p.bosses[0].flag
    layers = {lay["name"]: lay for lay in entity["layers"] if "objects" in lay}
    placer = soc_floor._Placer(entity)
    before: dict[str, list[dict[str, Any]]] = {}
    after: dict[str, list[dict[str, Any]]] = {}
    for (x, y), e in sorted(switched.items()):
        dest = the_plan.maps[e["to_map"]]
        assert dest.spec is not None
        for name, lay in layers.items():
            doors = [
                o
                for o in lay["objects"]
                if o.get("name", "").endswith(".GotoMap")
                and (o["x"] // soc_floor.TILE_PX, o["y"] // soc_floor.TILE_PX - 1)
                == (x, y)
            ]
            for door in doors:
                lay["objects"].remove(door)
                before.setdefault(name, []).append(door)
                after.setdefault(name, []).append(
                    placer.place(
                        door,
                        x,
                        y,
                        f"{dest.spec.map_id}.GotoMap",
                        {
                            "map_id": dest.spec.map_id,
                            "point_id": dest.point((e["to_x"], e["to_y"])),
                        },
                    )
                )
        if not any(
            (o["x"] // soc_floor.TILE_PX, o["y"] // soc_floor.TILE_PX - 1) == (x, y)
            for objs in before.values()
            for o in objs
        ):
            raise ValueError(f"map {gba_name(p.gba_id)}: no door at {(x, y)} to switch")
    w, h = p.gba["width"], p.gba["height"]
    sets = {
        SWITCH_OFF_SET: soc_events.entity_set(SWITCH_OFF_SET, w, h, before),
        SWITCH_ON_SET: soc_events.entity_set(SWITCH_ON_SET, w, h, after),
    }
    return sets, [(flag, 0, SWITCH_OFF_SET), (flag, 1, SWITCH_ON_SET)]


def world_arrivals(world: dict[str, Any], gba_id: int) -> list[tuple[int, int]]:
    """Cells of ``gba_id`` the world map's exits lead to."""
    return [(e["to_x"], e["to_y"]) for e in world["exits"] if e["to_map"] == gba_id]


@dataclass
class Built:
    """What the builder made of a plan, for the docs and the harness checks."""

    stand_ins: dict[int, int] = field(default_factory=dict)  # GBA map -> cells
    reduced: dict[int, str] = field(default_factory=dict)  # GBA map -> how
    items_reduced: dict[str, str] = field(default_factory=dict)  # item name -> how
    monsters: dict[int, int] = field(default_factory=dict)  # GBA monster -> PR monster
    encounters_reduced: list[str] = field(default_factory=list)
    events: dict[str, list[str]] = field(default_factory=dict)  # script -> left out


def next_floor_of(p: Planned, the_plan: Plan) -> int | None:
    """The GBA map the stairs of ``p`` lead to (the next floor of its dungeon)."""
    seq = the_plan.sequence[p.dungeon.index]
    for gba_id in seq[p.floor + 1 :]:
        if the_plan.maps[gba_id].spec is not None or not the_plan.built_only:
            return gba_id
    return None


# type-4 cells the party was seen to walk through in Dawn of Souls: the doorways of 0xC8's two
# beaver rooms. Other maps' cells stay shut until each is seen.
OPEN_BLOCKS: dict[int, frozenset[tuple[int, int]]] = {
    soc_beavers.BEAVER_MAP: frozenset({(10, 20), (43, 20)}),
}


def solid_cells(gba: dict[str, Any], entrance: bool) -> list[tuple[int, int]]:
    """Cells Dawn of Souls blocks with a type-4 feature that runs no event (0xAC's gravestones,
    0xAB's domes, 0xAF's barred house doors): seen to block on the GBA, except ``OPEN_BLOCKS``. An
    entrance's are its statue's blocks, which the lock set builds and its fiend's flag opens
    (lock_cells)."""
    if entrance:
        return []
    cells = {(t["x"], t["y"]) for t in gba["triggers"] if t["kind"] == BLOCK}
    return sorted(cells - OPEN_BLOCKS.get(gba["id"], frozenset()))


def start_cells(gba: dict[str, Any]) -> set[tuple[int, int]]:
    return {(s["x"], s["y"]) for s in gba.get("floor", {}).get("start_points", [])}


def ways_out(p: Planned, the_plan: Plan) -> list[soc_floor.Door]:
    """The GBA map's exits and stairs as PR doors (map id, arrival point)."""
    doors: list[soc_floor.Door] = []
    for e in p.gba["exits"]:
        falls = False
        if e["to_map"] == WORLD_GBA_MAP:
            target = (WORLD_MAP_ID, p.dungeon.world_point)
        else:
            dest = the_plan.maps[e["to_map"]]
            if the_plan.built_only and dest.spec is None:
                continue
            cell = (e["to_x"], e["to_y"])
            point = dest.point(cell)
            falls = dest is p and cell in start_cells(p.gba)
            if falls:
                point = FALL_POINT
            target = (pr_map_id(dest.gba_id), point)
        # a fall is no way out: 0xA9's 1,200 would cover the minimap and slow every step
        doors.append(soc_floor.Door(e["x"], e["y"], *target, marked=not falls))
    stairs = [t for t in p.gba["triggers"] if t["kind"] == NEXT_FLOOR]
    nxt = next_floor_of(p, the_plan)
    for t in stairs:
        if nxt is None:
            raise ValueError(f"map {gba_name(p.gba_id)}: stairs on the last floor")
        doors.append(soc_floor.Door(t["x"], t["y"], pr_map_id(nxt), STAIRS_POINT))
    return doors


# Events whose region gates the door on its cell: the event ends by running it (0x4C), so the
# door is built into the event as a ChangeMap and left off the cell. 0x13CC: the boss floors'
# pads that offer the way out. (A task floor's stairs join
# this set once its task is built, so no floor becomes a dead end.)
# 0x13CC the boss floors' surface pads; 0x242C-0x242E Lifespring 0xA1's three stairs, of which
# only the one whose Soul of Chaos flag (0, 1, 2) is set works; 0x23C7 Toy Town's stairs on 0xD1,
# once the hider is found (flag 3); 0x233D 0xB0's stairs, once every lost soul is laid to rest;
# 0x2361 Feyhome's (0xBC), once the faerie who found them has said so (flag 0)
# 0x74 (NpcRandInit): a floor's start-up deals events to its event-less NPCs each visit
# (Feyhome's faeries, 0xB7's dwarves, the desert town's robots): soc_deals, plugin Deals.cs
CHEST_SPRITES = frozenset(
    {199}
)  # NPC sprites that are a chest (0x96's Gilgamesh chest)
# dealt scripts built once per NPC (their balloon goes over that NPC): filled by the build
PER_NPC_DEALT: set[str] = set()
WARP_PAD_EVENT = 0x13C9
DOOR_OWNERS = frozenset(
    {0x13CC, 0x242C, 0x242D, 0x242E, 0x23C7, 0x233D, 0x2361, 0x236D, 0x2348, 0x13C9}
)  # 0x236D: 0xC1's stairs, once the robot is repaired; 0x2348: 0xC8's, once the beavers are;
# 0x13C9: the warp pads (the Flying Fortress teleporter's event: warp effect, wait, then the cell's
# exit), FF1 PR's own warp effect before the ChangeMap (soc_event_kinds)
# 0xAC (EvtStairsRandInit, 0xA1's start-up): on a fresh arrival one of Soul of Chaos flags 0-2 at
# random. FF1 PR's scripts have no random command: the plugin (Trial.cs "picks") sets one
STAIRS_PICK_INIT = "unknown_ac"
STAIRS_PICK_FLAGS = 3


def owned_door_cells(gba: dict[str, Any]) -> set[tuple[int, int]]:
    """Cells whose way out runs only through the event on them (``DOOR_OWNERS``)."""
    return {
        (t["x"], t["y"])
        for t in gba["triggers"]
        if t["kind"] == "event" and t["event"] in DOOR_OWNERS
    }


def assign_specs(
    the_plan: Plan, learned: dict[int, soc_tilesets.Learned], export: Path
) -> None:
    """A PR map name and id for each planned map that has a drawing source, numbered after its
    group's own maps."""
    taken: dict[str, int] = {}
    for gba_id in sorted(the_plan.maps):
        p = the_plan.maps[gba_id]
        if p.source is None:
            continue
        src = soc_tilesets.SOURCES[p.source]
        if src.group not in taken:
            package = _read(soc_tilesets.res(export, src.group) / "package.json")
            taken[src.group] = max(
                int(m["name"].rsplit("_", 1)[1]) if m["name"].count("_") > 1 else 0
                for m in package["map"]
            )
        taken[src.group] += 1
        name = f"{soc_tilesets.group_dir(src.group)}_{taken[src.group]}"
        p.spec = NewMap(
            group=src.group,
            base=learned[p.source].template,
            name=name,
            map_id=pr_map_id(gba_id),
            script_id=pr_map_id(gba_id),
            row={
                # a small world or canoe world is a world of its own (soc_world), under the
                # dungeon's name
                "area_id": str(
                    soc_world.area_id(p.dungeon.index)
                    if soc_world.is_world_floor(p.gba)
                    else p.dungeon.area_id
                ),
                **NO_AREA_GRID,
                "map_title": "None",
                # Dawn of Souls plays no ambient loop or reverb on its floors (the base place's
                # fog, sparks and dust came with the template row)
                "environmental_se_id": NO_AMBIENT,
                "reverb_flag": NO_REVERB,
                # Dawn of Souls wraps every map; FF1 PR's wrap shows the far side too, so only
                # the world-style maps and a floor whose edge the party can walk across (the
                # desert 0x8B) wrap; the templates' loop_type 1 drew rooms again
                # beside themselves
                "loop_type": WRAPS
                if p.gba.get("map_type") == WORLD_STYLE or soc_floor.crosses_edge(p.gba)
                else NO_WRAP,
                **menu_rules(p, the_plan),
                **return_point_floor(p.gba),
                **map_music(p.gba),
            },
        )


# map.csv loop_type (FF1 PR's MapConstants.LoopType: 1 sideways only, 2 up and down only, 3 both,
# as its world map): Dawn of Souls wraps both ways (0xD3's top and bottom edges are walked)
WRAPS, NO_WRAP = "3", "0"
NO_AMBIENT, NO_REVERB = "0", "0"  # map.csv environmental_se_id, reverb_flag
SOC_FLOOR = "1"  # map.csv floor of every Soul of Chaos map (return_point_floor)
# no FF1 PR world encounter grid on any map, those laid out as a world on its world map's row included
# (the plugin rolls Dawn of Souls' cells)
NO_AREA_GRID = {"encount_area_grid_id": "0"}
NO_BATTLES = {
    "monster_set_id": "0",
    **NO_AREA_GRID,
}  # a row that starts no battle itself
GROUND_COLLISION = "GroundCollision"  # FF1 PR's walked collision layer on a floor
WORLD_STYLE = 0  # a GBA map's map_type: world-style (0x95, 0xC6, 0xD2, 0xD3)
# Dawn of Souls names no place for its side maps (shops, inns, houses, the village: ROM 0x08065298
# returns no name for 0x7C-0x86), so their arrival points show no banner; its save list names them by the
# floor the party is on (0x08065400), as the plugin's Visits.cs and SaveList.cs do through their title
UNNAMED_MAPS = range(0x7C, 0x87)
OASIS_EVENTS = frozenset({0x23D1, 0x23D2, 0x23D3})  # the palm that gives the airship


def add_airship_scene(export: Path, mod: ModWriter, the_plan: Plan) -> None:
    """The oasis palm (Dawn of Souls' 0x23D1-3): FF1 PR's own airship scene on PR map 899, then back
    to the palm, where the airship then waits (plugin Vehicles.cs, once the floor's flag is set)."""
    spec = NewMap(
        group=soc_world.SCENE_GROUP,
        base=soc_world.SCENE_BASE,
        name=soc_world.SCENE_NAME,
        map_id=soc_world.SCENE_MAP,
        script_id=soc_world.SCENE_MAP,
    )
    res = export / spec.group / soc_build.MAP_RES / spec.group_dir / spec.base
    scripts: dict[str, Any] = {}
    for p in the_plan.maps.values():
        if p.spec is None or not soc_world.is_small_world(p.gba):
            continue
        # Dawn of Souls' 0x77 has the small worlds' song (music 4), so it goes on into the scene; FF1 PR's
        # own row has none (0), and a map change to another song stops the one playing
        spec.row.update(map_music(p.gba))
        flag = soc_world.vehicles(p.gba.get("init_commands", [])).get("airship_flag")
        palm = next((n for n in p.gba["npcs"] if n["event"] in OASIS_EVENTS), None)
        if flag is None or palm is None:
            continue
        unsprited = sorted(
            n.get("sprite", -1)
            for n in p.gba["npcs"]
            if n["event"] in OASIS_EVENTS
            and not soc_npcs.pr_sprite(n.get("sprite", -1))
        )
        if unsprited:
            # the palm has no FF1 PR stand-in: its picture is Dawn of Souls' own field sprite, which
            # soc_fieldsprites makes only from the player's game files, so without them the palm (and
            # the script the airship scene starts from) is not built
            raise ValueError(
                f"map {gba_name(p.gba_id)}: the oasis palm (GBA field sprite "
                f"{', '.join(map(str, unsprited))}) has no FF1 PR picture: Dawn of Souls' own field "
                'sprites are made from the game\'s files, so build with --game "<game>/Content" '
                "(read only)"
            )
        # back on the side of the palm the party left, facing it: the plugin's OasisReturn.cs picks
        # the point; the script alone leads to the first
        sides = soc_world.stand_cells(p.gba, (palm["x"], palm["y"]))
        p.facing.update(sides)
        p.palm_returns = [[*cell, p.point(cell)] for cell in sides]
        point = p.palm_returns[0][2]
        parts = [_read(res / f"{part}.json") for part in soc_world.SCENE_PARTS]
        scene = soc_world.airship_scene(
            *parts,
            soc_world.SCENE_MAP,
            p.gba_id,
            p.spec.map_id,
            point,
            soc_world.obtained_key(palm["event"]),
        )
        first = soc_world.scene_name(p.gba_id, soc_world.SCENE_PARTS[0])
        if not soc_world.send_to_scene(
            p.thing_scripts, flag, soc_world.SCENE_MAP, first
        ):
            raise ValueError(f"map {gba_name(p.gba_id)}: no oasis script sets {flag}")
        scripts.update(scene)
    if scripts:
        add_map(export, mod, spec, scripts=scripts)


# Dawn of Souls shows no banner when the party comes back to a floor from one of its side maps or from
# 0x7F (banner routine 0x08064168: none when the previous map is one of those)
QUIET_FROM = frozenset({*UNNAMED_MAPS, 0x7F})


def quiet_points(entity: dict[str, Any], cells: set[tuple[int, int]]) -> None:
    """No banner on the arrival points standing on ``cells`` (an object's cell is x / 16, y / 16 - 1)."""
    for lay in entity.get("layers", []):
        for o in lay.get("objects", []):
            props = {q["name"]: q for q in o.get("properties", [])}
            if props.get("object_type", {}).get("value") != soc_floor.OBJ_POINT_IN:
                continue
            if (
                o["x"] // soc_floor.TILE_PX,
                o["y"] // soc_floor.TILE_PX - 1,
            ) in cells and "title_type" in props:
                title = props["title_type"]
                title["value"] = soc_floor.QUIET_TITLES.get(
                    title["value"], title["value"]
                )


LOAD_MAP_FACING = "unknown_09"  # load_map's ChrDir byte (HMS Jayne, 0x03 MapJump)


def reload_arrivals(gba_dir: Path) -> dict[tuple[int, int], str]:
    """Where the beaver sage's wrong answer reloads 0xC8 onto itself: cell -> the party's facing."""
    return {
        (c["x"], c["y"]): soc_event_kinds.STATE_FACING[c[LOAD_MAP_FACING]]
        for c in event_commands(gba_dir, soc_beavers.SAGE_EVENT)
        if c["op"] == "load_map" and c["map"] == soc_beavers.BEAVER_MAP
    }


def same_map_arrivals(
    gba_dir: Path, gba: dict[str, Any], gba_id: int
) -> set[tuple[int, int]]:
    """The cells a map leads back to on itself: its warp pads' exits and its events' load_map.
    Dawn of Souls shows no banner there (banner routine 0x08064168: none when the map loaded is the
    one the party was on)."""
    cells = {(e["to_x"], e["to_y"]) for e in gba["exits"] if e["to_map"] == gba_id}
    events = {t.get("event") for t in [*gba.get("triggers", []), *gba.get("npcs", [])]}
    for event in events - {None, 0}:
        cells |= {
            (c["x"], c["y"])
            for c in event_commands(gba_dir, event)
            if c["op"] == "load_map" and c["map"] == gba_id
        }
    return cells


def quiet_arrivals(
    maps: list[tuple[int, dict[str, Any], list[dict[str, Any]]]], target: int
) -> set[tuple[int, int]]:
    """The cells of ``target`` that a side map or 0x7F leads back onto: (GBA id, map, switched exits)."""
    return {
        (e["to_x"], e["to_y"])
        for gba_id, gba, switched in maps
        if gba_id in QUIET_FROM
        for e in [*gba.get("exits", []), *switched]
        if e.get("to_map") == target
    }


def draw_stairs(
    export: Path, mod: ModWriter, p: Planned, tilemap: dict[str, Any]
) -> None:
    """Stairs drawn on a floor whose stairs cell showed none (soc_stairs): the group's own, or
    Earth Cave's pasted into the floor's copy of its atlas from the player's game."""
    assert p.spec is not None
    cells = [(t["x"], t["y"]) for t in p.gba["triggers"] if t["kind"] == NEXT_FLOOR]
    own = soc_stairs.group_stairs(soc_tilesets.res(export, p.spec.group))
    if own is None and not GAME:
        return  # Earth Cave's stairs come from the player's game: built without it, none
    if not soc_stairs.draw(tilemap, cells, own):
        return
    source = next(
        soc_tilesets.res(export, soc_stairs.SOURCE_GROUP).glob("*/tilemap.json")
    )
    # in Dawn of Souls' colours for this floor's stairs
    colours = soc_stairs.gba_stairs_colours(p.gba, GBA_DIR[0]) if GBA_DIR else None
    if not soc_recolour.add_second_atlas(
        export,
        mod,
        GAME[0] if GAME else None,
        p.spec.group,
        p.spec.group_dir,
        tilemap,
        soc_stairs.SOURCE_GROUP,
        _read(source)["tilesets"][0],
        soc_stairs.FIRST_GID,
        p.gba_id,
        tint=None if colours is None else soc_stairs.dos_tint(colours),
    ):
        raise ValueError(f"map {p.gba_id:02x}: the stairs could not be pasted")


def reveal_stairs(p: Planned, tilemap: dict[str, Any]) -> None:
    """A task floor's stairs held by a tile region the plugin draws as the floor beside them until
    the task's flag is set (plugins/SoulOfChaos/Stairs.cs), as Dawn of Souls hides them: each of the
    stairs cell's drawn tiles gets a one-frame animation, so FF1 PR's region holds it."""
    stairs = [(t["x"], t["y"]) for t in p.gba["triggers"] if t["kind"] == NEXT_FLOOR]
    if not p.task_flags or len(stairs) != 1:
        return
    near = soc_stairs.beside(p.gba, stairs[0])
    if near is None:
        return
    w = tilemap["width"]
    layers = soc_floor.named_layers(tilemap["layers"])
    i, j = stairs[0][1] * w + stairs[0][0], near[1] * w + near[0]
    drawn = [
        n
        for n in soc_floor.TILE_LAYERS
        if n in layers and layers[n]["data"][i] not in soc_stairs.EMPTY_GIDS
    ]
    moving = animated_gids(tilemap)
    add_animations(
        tilemap,
        tuple(
            still_animation(tilemap, layers[n]["data"][i])
            for n in drawn
            if layers[n]["data"][i] not in moving
        ),
    )
    p.task_stairs = (
        stairs[0],
        p.task_flags,
        [layers[n]["data"][j] for n in drawn],
    )


def add_stairs_region(export: Path, p: Planned, entity: dict[str, Any]) -> None:
    """The task stairs' TileAnimRegion (Earth Cave's chest lid region as the template: a plain
    16 x 16 region over every layer), on the walking layer."""
    if p.task_stairs is None:
        return
    (x, y), _, _ = p.task_stairs
    cave = _read(
        next(
            soc_tilesets.res(export, soc_stairs.SOURCE_GROUP).glob(
                "*/entity_default.json"
            )
        )
    )
    tpl = soc_floor._template(cave, soc_floor.LAYER_BOTTOM, soc_floor.OBJ_TILE_ANIM)
    layers = {lay["name"]: lay for lay in entity["layers"] if "objects" in lay}
    walk = soc_floor.corridor_layer(layers)
    layers[walk]["objects"].append(
        soc_floor._Placer(entity).place(
            tpl,
            x,
            y + soc_floor.CHEST_LID_ROW,
            "TileAnimRegion",
            {"object_id": soc_stairs.REGION_ID, "reverse": False, "all_layers": True},
        )
    )


def _monster_records(gba_dir: Path) -> list[dict[str, Any]]:
    data = _read(gba_dir / "monsters.json")
    return data["monsters"] if isinstance(data, dict) else data


def map_music(gba: dict[str, Any]) -> dict[str, str]:
    """The ``map`` row's music: the GBA map's own track, where FF1 PR has it."""
    bgm = GBA_MUSIC_TO_BGM.get(gba.get("music", -1))
    return {} if bgm is None else {"bgm_id": str(bgm)}


def menu_rules(p: Planned, the_plan: Plan) -> dict[str, str]:
    """``map`` columns for the field menu. As on Dawn of Souls, Exit, Teleport and Emergency Exit
    work only on a dungeon's entrance (code 0x080304A6: "map > 0x7B" greys them). Save and tents
    are ``rest_rules``', once the map's battles are known."""
    entrance = the_plan.sequence[p.dungeon.index][0] == p.gba_id
    return {
        "moving_availability": AVAILABLE if entrance else UNAVAILABLE,
    }


def rest_rules(row: dict[str, str], rolls_battles: bool) -> dict[str, str]:
    """The ``map`` columns that let the party rest: Save, and Sleeping Bag, Tent and Cottage, together.
    Both work on a map where no random battle can start: its finished ``row`` has no monster set and no
    area grid, and the plugin rolls none there (``rolls_battles``: Battles.cs has the map in its step
    rates or cells). A choice of this mod's own: Dawn of Souls saves anywhere and has tents on its world
    map only (ROM 0x08030C74), FF1 PR has both on its world map only. Quick Save is
    not a column: it works everywhere."""
    calm = not rolls_battles and all(row[k] == v for k, v in NO_BATTLES.items())
    value = AVAILABLE if calm else UNAVAILABLE
    return {"save_availability": value, "sleeping_availability": value}


def is_safe(p: Planned) -> bool:
    """Save and tents work on the map (``rest_rules``, once its row is finished), so its name says so."""
    return p.spec is not None and p.spec.row["save_availability"] == AVAILABLE


def map_title(p: Planned, the_plan: Plan) -> str:
    """The map's own name beside its dungeon's, in English: its floor, marked where the map is safe. An
    entrance is no floor: it has a name only to say that it is safe."""
    if the_plan.is_floor(p) or p.gba_id in UNNAMED_MAPS:
        return f"B{p.floor}" + (words.SAFE_MARK if is_safe(p) else "")
    return words.SAFE_PLACE if is_safe(p) else ""


def return_point_floor(gba: dict[str, Any]) -> dict[str, str]:
    """The ``map`` row's floor, which FF1 PR's doors compare to push or pop Exit's and Teleport's return points
    (Serial.FF1.Map.TelepoCacheLogic.StackCache: deeper pushes, back up pops, the same floor leaves them).
    Dawn of Souls' exits inside Soul of Chaos all keep the floor count (0x7FFF), so every floor and side map is
    on one floor, below the world's 0: the door in from the world pushes its point, nothing inside changes it.
    A small world keeps its world row's floor."""
    return {} if soc_world.is_small_world(gba) else {"floor": SOC_FLOOR}


def build_map(
    export: Path,
    mod: ModWriter,
    p: Planned,
    the_plan: Plan,
    fallback: dict[int, int],
    chests: list[soc_floor.Chest],
) -> int:
    """Adds one planned map; returns how many cells were drawn with stand-in tiles."""
    assert p.spec is not None
    src_dir = soc_tilesets.res(export, p.spec.group)
    tpl_tiles, tpl_coll, tpl_ent = soc_floor.pr_layers(src_dir / p.spec.base)
    soc_floor.without_unwalked_upper(tpl_ent, tpl_coll)
    gba = p.gba
    assert p.table is not None
    tilemap, collision, stand_ins = soc_floor.convert(
        gba, p.table, tpl_tiles, tpl_coll, fallback
    )
    soc_waterbed.set_haze(tilemap, soc_waterbed.usual_haze(src_dir))
    relaid = soc_waterbed.lay(tilemap, p.spec.group)
    if relaid:
        log.info(
            "map %02x: the water's bed laid by position: %d pieces", p.gba_id, relaid
        )
    solids = solid_cells(gba, the_plan.sequence[p.dungeon.index][0] == p.gba_id)
    room_doors = [
        (d["x"], d["y"]) for d in gba.get("doors", []) if (d["x"], d["y"]) not in solids
    ]
    by_number = (
        tileset_of(gba) in soc_newtiles.SAME_TILES and soc_newtiles.USE_SECOND[0]
    )
    if by_number:
        add_animations(tilemap, second_animations(export, tilemap, tileset_of(gba)))
    if p.gba_id not in soc_romfloor.WHOLE:
        drawn = soc_roomdoors.draw_shut(
            tilemap,
            room_doors,
            soc_roomdoors.own_door(group_maps(export, p.spec.group)),
        )
        if drawn:
            log.info("map %02x: FF1 PR's own door drawn at %s", p.gba_id, drawn)
    if not soc_floor.named_layers(collision["layers"]):
        # drawn on FF1 PR's world map, which keeps no collision layer (its vehicle layers block):
        # one open layer, for the GBA's one-sided edges (half_cells) and the floor steps below
        collision["layers"].append(soc_floor.open_layer(GROUND_COLLISION, gba))
    if p.gba_id in soc_sky.SKY_FLOORS:
        sky = sky_layer(export)
        if GBA_DIR:
            sky = soc_sky.cloud_layer(mod, GBA_DIR[0], p.gba_id, sky)
        open_sky(tilemap, gba, SKY_MAPS.get(p.gba_id), sky)
    if p.gba_id not in soc_romfloor.WHOLE:
        # the colours Dawn of Souls gives the floor; one drawn whole from the ROM has them
        soc_moods.apply(
            export,
            mod,
            GAME[0] if GAME else None,
            GBA_DIR[0] if GBA_DIR else None,
            gba,
            p.gba_id,
            p.spec.group,
            p.spec.group_dir,
            tilemap,
            p.table.stacks,
            p.table.schema.tiles,
        )
    # before the other pastes: each takes every gid from its own first gid up
    paste_rom_tiles(export, mod, p, tilemap)
    paste_island_tops(export, mod, p, tilemap)
    whole = paste_rom_floor(export, mod, p, tilemap, tpl_tiles)
    # after the floor's own tiles, so that a chest stands on them and an empty place shows them
    p.chest_floors = draw_chests(
        export,
        p.spec.group,
        tilemap,
        gba["width"],
        chests,
        soc_floor.room_cells(gba),
        p.chest_art,
        rom_views=(2 if soc_romfloor.is_dungeon(gba) else 1) if whole else 0,
    )
    paste_chests(export, mod, p, tilemap)
    # a floor drawn whole from the ROM keeps the original's own stairs tile (these
    # floors are whole by choice); the other floors take FF1 PR's stairs picture
    if p.gba_id in soc_stairs.UNDRAWN and not whole:
        draw_stairs(export, mod, p, tilemap)
    ts = tileset_of(gba)
    second = soc_newtiles.SECOND_PLACE.get(ts)
    if (
        second is not None
        and soc_newtiles.USE_SECOND[0]
        and p.source == soc_newtiles.PLACE.get(ts)
    ):
        src = soc_tilesets.SOURCES[second]
        base = src.pairs[0][1][0]
        tileset = _read(soc_tilesets.res(export, src.group) / base / "tilemap.json")[
            "tilesets"
        ][0]
        copied = soc_recolour.add_second_atlas(
            export,
            mod,
            GAME[0] if GAME else None,
            p.spec.group,
            p.spec.group_dir,
            tilemap,
            src.group,
            tileset,
            soc_newtiles.SECOND_FIRST_GID,
            p.gba_id,
        )
        if not copied:
            raise ValueError(
                f"map {p.gba_id:02x}: its second atlas could not be copied"
            )
    if (
        ts in soc_newtiles.EXTRA_SECOND
        and KAIPO
        and p.source == soc_newtiles.PLACE.get(ts)
    ):
        copied = soc_recolour.add_second_atlas(
            export,
            mod,
            GAME[0] if GAME else None,
            p.spec.group,
            p.spec.group_dir,
            tilemap,
            soc_kaipo.KAIPO_GROUP,
            KAIPO[0].tilemap["tilesets"][0],
            soc_newtiles.SECOND_FIRST_GID,
            p.gba_id,
            other_atlas=KAIPO[0].atlas,
        )
        if not copied:
            raise ValueError(f"map {p.gba_id:02x}: Kaipo's tiles could not be pasted")
    if not whole:
        soc_lampglow.still_bare_walls(tilemap)
        add_animations(
            tilemap,
            own_animations(tilemap, tpl_tiles, group_maps(export, p.spec.group)),
        )
    reveal_stairs(p, tilemap)
    doors = ways_out(p, the_plan)
    rooms = with_room_exits(
        soc_floor.room_cells(gba), [(d.x, d.y) for d in doors], room_doors, gba
    )
    soc_floor.fit_rooms(collision, gba, rooms)
    if p.source != tileset_of(gba):
        # drawn in another tileset's closest tiles: their collision is that tileset's
        soc_floor.fit_two_layers(collision, gba, soc_floor.room_cells(gba))
    else:
        soc_floor.close_blocked_cells(collision, gba)
        soc_floor.open_free_cells(collision, gba, soc_floor.room_cells(gba))
    soc_floor.fit_one_layer(collision, gba)
    soc_floor.open_cells(collision, [(d.x, d.y) for d in doors], rooms, gba["width"])
    soc_floor.open_doorways(collision, room_doors, gba["width"])
    soc_floor.open_cells(collision, gba.get("canoe", []), rooms, gba["width"])
    # after the ways out are opened: a way out entered from one side only keeps its edges
    soc_floor.half_cells(collision, gba)
    soc_floor.close_cells(collision, solids, gba["width"])
    two_layers = all(
        n in soc_floor.named_layers(collision["layers"])
        for n in soc_floor.COLLISION_LAYERS
    )
    if (rooms or room_doors) and two_layers:
        tpl_ent = with_room_layers(export, tpl_ent)
    pool = template_pool(export, p.spec.group, tpl_ent)
    on_floor = the_plan.is_floor(p)
    owned = owned_door_cells(
        gba
    )  # a switched pad's two ways are in its warp (switched_warp)
    entity = soc_floor.entities(
        pool,
        list(p.points),
        [d for d in doors if (d.x, d.y) not in owned],
        map_floor_key(p.spec.map_id) if map_title(p, the_plan) else "",
        rooms=rooms,
        room_doors=room_doors,
        chests=chests,
        title_type=(
            soc_floor.TITLE_AREA_AND_FLOOR
            if on_floor
            else soc_floor.QUIET_TITLES[soc_floor.TITLE_AREA_AND_FLOOR]
            if p.gba_id in UNNAMED_MAPS
            else soc_floor.TITLE_AREA_AND_FLOOR
            if is_safe(p)
            else soc_floor.TITLE_AREA_ONLY
        ),
        facings=p.facing,
    )
    soc_floor.rest_doors_shut(
        entity,
        tilemap,
        room_doors,
        soc_roomdoors.shut_first(tilemap, room_doors)
        if whole or by_number  # the Western Keep's own door runs forwards too
        else soc_floor.door_directions(group_maps(export, p.spec.group)),
    )
    entity["width"], entity["height"] = gba["width"], gba["height"]
    if on_floor and p.points:
        # where stairs lead (the plugin redirects arrivals here to the visit's floor)
        entity = soc_floor.add_places(
            entity,
            [(STAIRS_POINT, *p.points[0])],
            [],
            map_floor_key(p.spec.map_id),
            template=pool,
            rooms=rooms,
            title_type=soc_floor.TITLE_AREA_AND_FLOOR,
            facings=p.facing,
        )
    if on_floor:
        quiet = quiet_arrivals(
            [
                (m.gba_id, m.gba, list(m.switched.values()))
                for m in the_plan.maps.values()
            ],
            p.gba_id,
        )
        quiet_points(entity, quiet - set(p.points[:1]))
    # the arrival beside each boss is the checking tools' own: the game never lands there (a
    # boss's scripts carry on in place, as Dawn of Souls loads no map after a boss), so no banner
    starts = start_cells(gba)
    quiet_points(entity, {b.stand for b in p.bosses} - starts)
    quiet_points(entity, p.own_arrivals - starts)
    if falls := p.own_arrivals & starts:
        entity = soc_floor.add_places(
            entity,
            [(FALL_POINT, *cell) for cell in falls],
            [],
            map_floor_key(p.spec.map_id),
            template=pool,
            rooms=rooms,
            title_type=soc_floor.QUIET_TITLES[soc_floor.TITLE_AREA_AND_FLOOR],
            facings=p.facing,
        )
    add_stairs_region(export, p, entity)
    if p.things:
        # the start-up's fixed poses: facing, and still for a held frame
        import soc_fieldsprites

        p.things = soc_poses.pose_things(
            p.things,
            gba,
            soc_npcs.FACING,
            soc_npcs.OBJ_NPC,
            soc_poses.switched_npcs(gba, soc_npcs.flag_of),
            soc_trial.twin_ref,
            soc_fieldsprites.POSES,
        )
        add_things(export, p, entity, rooms)
    if p.reveals and p.reveal_slots:
        REVEALS[str(p.spec.map_id)] = {
            "reveals": [{"script": s, "flag": f} for s, f in p.reveals],
            "slots": {
                ph: [
                    p.entity_refs[soc_trial.npc_ref(n)],
                    p.entity_refs[soc_trial.twin_ref(soc_trial.npc_ref(n))],
                ]
                for n, ph in sorted(p.reveal_slots.items())
                if soc_trial.npc_ref(n) in p.entity_refs
            },
        }
    script, sets = None, None
    gates: list[tuple[int, int, str]] = []
    entry = soc_npcs.init_flags(gba.get("init_ops", ()))
    mark = None
    # a floor (or the entrance), not a side map
    if p.gba_id in the_plan.sequence[p.dungeon.index] or the_plan.is_floor(p):
        mark = soc_events.FloorMark(
            p.gba_id,
            soc_npcs.FLOOR_MARK_FIRST,
            soc_npcs.FLOOR_MARK_BITS,
            soc_npcs.FLOOR_FLAGS,
        )
    if p.floor == 0:  # the entrance: shut until the dungeon's fiend is beaten
        entry += (soc_flags.VISITED_FLAGS[p.dungeon.index],)
        tpl = soc_events.locked_door_template(export)
        first = soc_floor._Placer(entity).next_id
        cells = lock_cells(gba, p.dungeon)
        statue_cells = {
            (n["x"], n["y"])
            for n in gba["npcs"]
            if n["event"] == STATUE_EVENT_FIRST + p.dungeon.index
        }
        # the statue speaks its line; the blocks beside it are plain (Dawn of Souls: event 0)
        objects = [
            soc_events.blocker(
                tpl,
                x,
                y,
                p.dungeon.statue_key if (x, y) in statue_cells else "",
                first + n,
            )
            for n, (x, y) in enumerate(cells)
        ]
        statue = next(
            (
                n
                for n in gba["npcs"]
                if n["event"] == STATUE_EVENT_FIRST + p.dungeon.index
            ),
            None,
        )
        if statue is not None and statue["sprite"] in soc_npcs.SPRITES:
            npc = soc_npcs.npc_template(export)
            statue_id = first + len(cells)
            objects.append(statue_npc(npc, statue, statue_id, p.dungeon))
            # it is no thing of the map's own: the lock's set brings it (soc_fiends' scene hides it)
            for scene in p.thing_scripts.values():
                soc_fiends.name_statue(scene, statue_id)
        layers = {lay["name"]: lay for lay in entity["layers"] if "objects" in lay}
        walk = soc_floor.corridor_layer(layers)
        gates.append((p.dungeon.lock_flag, 0, LOCK_SET))
        sets = {
            LOCK_SET: soc_events.entity_set(
                LOCK_SET, gba["width"], gba["height"], {walk: objects}
            )
        }
    bar = BARRED.get(p.gba_id)
    if bar is not None:
        # the bar never lifts, as on Dawn of Souls: once the boss is beaten the way back leads to
        # the restored copy of the map instead (switch_sets on the boss's map)
        tpl = soc_events.locked_door_template(export)
        first = soc_floor._Placer(entity).next_id
        layers = {lay["name"]: lay for lay in entity["layers"] if "objects" in lay}
        walk = soc_floor.corridor_layer(layers)
        x, y = bar.cell
        layers[walk]["objects"].append(
            soc_events.blocker(tpl, x, y, barred_key(bar), first)
        )
    switch, switch_gates = switch_sets(entity, p, the_plan)
    if switch:
        sets = {**(sets or {}), **switch}
        gates += switch_gates
    checks = soc_trial.gone_checks(sorted(set(p.gone_npcs))) + soc_trial.walked_checks(
        sorted(set(p.walked_npcs))
    )
    checks += switched_checks(gba)
    checks += soc_npcs.removed_checks(gba.get("init_commands", []), p.entity_refs)
    if p.gba_id == soc_trial.TRIAL_MAP:
        # the dragon trial: dragons hidden until Bahamut speaks and once beaten, the lock once passed
        checks = soc_trial.trial_checks(
            soc_npcs.STAGE_1_FLAG, soc_npcs.STAGE_2_FLAG
        ) + soc_trial.gone_checks(list(range(soc_trial.DRAGONS)))
    init_tail: list[dict[str, Any]] = []
    if p.gba_id in soc_trial.INIT_SCRIPT_MAPS and gba.get("init_commands"):
        tr = soc_npcs.translate(
            p.gba_id, gba["init_commands"], "init", npc_number=None, start_up=True
        )
        init_tail = tr.scripts["init"]["Mnemonics"]

    def tail(start: int) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if p.gba_id == soc_trial.SEAHOLD:
            out += soc_trial.stage_copy(
                start, (soc_npcs.STAGE_1_FLAG, soc_npcs.STAGE_2_FLAG)
            )
        body = soc_trial.map_body(start + len(out), checks)
        if init_tail:
            # then the start-up script: the checks' Exit becomes a Jump to it (it lands on the
            # start-up's opening Nop), placed after the checks' blocks
            init_at = start + len(out) + len(body)
            body[3 * len(checks)] = soc_events.mnemonic("Jump", (init_at,))
            body += soc_events.relocate(init_tail, init_at)
        return out + body

    scripts = None
    if p.boss_sets is not None:
        first = soc_floor._Placer(entity).next_id
        fb = finish_boss_sets(export, p, p.boss_sets, entity, first)
        gates += fb.gates
        sets = {**(sets or {}), **fb.sets}
        scripts = fb.scripts
    # one map script: the lock, the barred door and the boss sets, then the checks that hide
    # what this visit removed (a floor with a gate used to lose its checks: 0xAC's elder)
    if gates or checks or init_tail or entry or mark:
        script = soc_events.gates_map_script(
            gates, entry, mark, tail=tail if (checks or init_tail) else None
        )
        missing = soc_trial.resolve({"map": script}, p.entity_refs)
        if missing:
            log.info(
                "map %02x: its script shows or hides things not built: %s",
                p.gba_id,
                missing,
            )
    if p.thing_scripts:
        scripts = {**(scripts or {}), **p.thing_scripts}
    map_layers = {"tilemap": tilemap, "collision": collision, "entity_default": entity}
    map_layers["entity_default"] = soc_effects.with_effects(
        export, p.gba_id, gba, tileset_of(gba), entity, sets
    )
    map_layers["tilemap"] = soc_effects.with_twins_pictures(export, p.gba_id, tilemap)
    damage = soc_cells.damage_layer(gba)
    if damage is not None:
        map_layers["damage"] = damage
    if soc_world.is_world_floor(gba):
        # sailed with FF1 PR's own ship and airship (Vehicles.cs places them), or crossed by
        # FF1 PR's own canoe (0xC6's river)
        map_layers, sets = soc_world.lay_out(export, gba, map_layers, sets)
    if soc_world.is_small_world(gba):
        soc_water.lay(mod, gba, p.spec.name, map_layers["tilemap"])
    for name, part in {
        "entity_default": map_layers["entity_default"],
        **(sets or {}),
    }.items():
        if clash := soc_floor.resident_clashes(part):
            raise ValueError(
                f"map {gba_name(p.gba_id)}: {name} has the resident entities' ids {clash}"
            )
    add_map(
        export,
        mod,
        p.spec,
        map_layers,
        script=script,
        entity_sets=sets,
        scripts=scripts,
    )
    return len(stand_ins)


@dataclass(frozen=True)
class ChestArt:
    """A group's chest: its cell's gid on each tile layer, and its tileset's animations of those
    tiles (closed -> opened: FF1 PR's chest region plays them when the chest is opened)."""

    tiles: dict[str, int]
    animations: tuple[dict[str, Any], ...] = ()


def chest_tiles(export: Path, group: str) -> ChestArt | None:
    """The chest of one of the group's own maps (its atlas has the chest), or None for a group
    with no chests (the towns)."""
    package = _read(soc_tilesets.res(export, group) / "package.json")
    for m in package["map"]:
        d = soc_tilesets.res(export, group) / m["name"]
        tilemap, _, entity = soc_floor.pr_layers(d)
        for lay in entity["layers"]:
            for o in lay.get("objects", []):
                props = {q["name"]: q["value"] for q in o.get("properties", [])}
                if props.get("object_type") == soc_floor.OBJ_TREASURE:
                    x, y = o["x"] // soc_floor.TILE_PX, o["y"] // soc_floor.TILE_PX - 1
                    i = y * tilemap["width"] + x
                    layers = soc_floor.named_layers(tilemap["layers"])
                    tiles = {
                        n: layers[n]["data"][i]
                        for n in soc_floor.TILE_LAYERS
                        if n in layers
                    }
                    return ChestArt(tiles, tile_animations(tilemap, tiles.values()))
    return None


# A floor drawn in a group with no chest of its own (the towns, the world map: 13 floors) takes
# Earth Cave's chest, pasted into its copy of its atlas from the player's game as the stairs are. Its
# gids start here until they are renumbered (past the stairs' range, soc_stairs.FIRST_GID).
CHEST_FIRST_GID = 12289
WATER_LAYERS = ("BottomWater", "UpperWater")
WET_CHEST_LAYER = "CeilLayer"  # the corridor's one layer over the water
TWO_VIEWS = 2  # a floor with rooms: the corridor's view and the room's
PASTED_CHEST_LAYER = "GroundLayer"  # over the floor's own ground tile, under the party


def pasted_chest(export: Path) -> ChestArt | None:
    """Earth Cave's chest for a floor whose group has none: its closed tile (and the animation that
    opens it) on the layer above the ground, numbered from ``CHEST_FIRST_GID``."""
    art = chest_tiles(export, soc_stairs.SOURCE_GROUP)
    if art is None or ROOM_VIEW not in art.tiles:
        return None
    step = CHEST_FIRST_GID - 1
    closed = art.tiles[ROOM_VIEW]
    animations = tuple(
        shifted(a, step) for a in art.animations if a["id"] + 1 == closed
    )
    return ChestArt({PASTED_CHEST_LAYER: closed + step}, animations)


def paste_chests(
    export: Path, mod: ModWriter, p: Planned, tilemap: dict[str, Any]
) -> None:
    """Copies the pasted chest's tiles (``pasted_chest``) into the floor's atlas."""
    assert p.spec is not None
    layers = soc_floor.named_layers(tilemap["layers"]).values()
    if not any(g >= CHEST_FIRST_GID for lay in layers for g in lay["data"]):
        return
    source = next(
        soc_tilesets.res(export, soc_stairs.SOURCE_GROUP).glob("*/tilemap.json")
    )
    if not soc_recolour.add_second_atlas(
        export,
        mod,
        GAME[0] if GAME else None,
        p.spec.group,
        p.spec.group_dir,
        tilemap,
        soc_stairs.SOURCE_GROUP,
        _read(source)["tilesets"][0],
        CHEST_FIRST_GID,
        p.gba_id,
    ):
        raise ValueError(f"map {p.gba_id:02x}: the chest could not be pasted")


def tile_animations(tilemap: dict[str, Any], gids: Any) -> tuple[dict[str, Any], ...]:
    """The tileset's animation entries (Tiled ``tiles`` with ``animation``) of these gids, as in
    the tilemap's first tileset (the only one FF1 PR's maps have)."""
    tileset = tilemap["tilesets"][0]
    wanted = {g - tileset.get("firstgid", 1) for g in gids if g}
    return tuple(
        t for t in tileset.get("tiles", []) if "animation" in t and t["id"] in wanted
    )


def animated_gids(tilemap: dict[str, Any]) -> set[int]:
    """The gids the map's tileset animates."""
    tileset = tilemap["tilesets"][0]
    first = tileset.get("firstgid", 1)
    return {t["id"] + first for t in tileset.get("tiles", []) if "animation" in t}


def own_animations(
    tilemap: dict[str, Any],
    template: dict[str, Any],
    group: list[tuple[dict[str, Any], dict[str, Any]]],
) -> tuple[dict[str, Any], ...]:
    """The movement FF1 PR's own maps (``group``) give the tiles this map draws: the lamps, candles
    and pulsing pads another map of the same atlas moves and the template does not list.
    ``template``: FF1 PR's map this one was made from, whose atlas the tile numbers are."""
    atlas = template["tilesets"][0]["image"]
    drawn = {
        g
        for lay in soc_floor.named_layers(tilemap["layers"]).values()
        for g in lay.get("data", [])
    }
    found: dict[int, dict[str, Any]] = {}
    for own, _ in group:
        if own["tilesets"][0]["image"] != atlas:
            continue
        for a in tile_animations(own, drawn):
            if len({f["tileid"] for f in a["animation"]}) > 1:
                found.setdefault(a["id"], a)
    return tuple(found.values())


def add_animations(
    tilemap: dict[str, Any], animations: tuple[dict[str, Any], ...]
) -> None:
    """The animations put in the map's tileset where it has none for that tile (merged into a
    record the tile already has, which may carry other properties)."""
    if not animations:
        return
    tiles = tilemap["tilesets"][0].setdefault("tiles", [])
    by_id = {t["id"]: t for t in tiles}
    for a in animations:
        have = by_id.get(a["id"])
        if have is None:
            have = {"id": a["id"]}
            tiles.append(have)
            by_id[a["id"]] = have
        have.setdefault("animation", copy.deepcopy(a["animation"]))
    tiles.sort(key=lambda t: t["id"])


def shifted(animation: dict[str, Any], step: int) -> dict[str, Any]:
    """A tile's animation record with every tile number moved on by ``step``."""
    frames = [{**f, "tileid": f["tileid"] + step} for f in animation["animation"]]
    return {**animation, "id": animation["id"] + step, "animation": frames}


def second_animations(
    export: Path, tilemap: dict[str, Any], ts: int
) -> tuple[dict[str, Any], ...]:
    """The animations of the second place's tiles this map draws (its room doors' shut and open
    frames), numbered as those tiles are until they are pasted (``soc_newtiles.moved``)."""
    src = soc_tilesets.SOURCES[soc_newtiles.SECOND_PLACE[ts]]
    base = soc_tilesets.res(export, src.group) / src.pairs[0][1][0]
    step = soc_newtiles.SECOND_FIRST_GID - first_gid(tilemap)
    drawn = {
        gid - step
        for lay in soc_floor.named_layers(tilemap["layers"]).values()
        for g in lay.get("data", [])
        if (gid := g & ~soc_newtiles.GID_FLAGS) >= soc_newtiles.SECOND_FIRST_GID
    }
    return tuple(
        shifted(a, step) for a in tile_animations(_read(base / "tilemap.json"), drawn)
    )


BLANK_GID = 1  # every FF1 PR map tileset's first tile, blank: a chest's ground and ceiling layers
STILL_FRAME_MS = 1


def still_animation(tilemap: dict[str, Any], gid: int) -> dict[str, Any]:
    """A one-frame animation of a tile: FF1 PR's chest region then holds that cell, so the plugin
    can redraw it (a chest's own non-animated part, such as its look on the upper layer)."""
    local = gid - tilemap["tilesets"][0].get("firstgid", 1)
    return {"id": local, "animation": [{"duration": STILL_FRAME_MS, "tileid": local}]}


# Whisperwind 0xC6 floats on a cloud sea (its GBA tile 0) and 0xA9's walkways over one: the image
# layer FF1's Flying Fortress maps draw under their tiles (Map_30111_1's FarBGLayer1) carries Dawn of
# Souls' own cloud sea there (soc_sky), with 0xC6's cloud cells left empty so it shows through.
# Collision stays the GBA's (blocked).
SKY_MAPS = {0xC6: 0}  # GBA map -> its cloud tile
SKY_SOURCE = ("map_30111", "Map_30111_1")
SKY_LAYER = "FarBGLayer1"
EMPTY_TILE = 0


def sky_layer(export: Path) -> dict[str, Any]:
    """FF1's Flying Fortress sky image layer, from the player's own export."""
    group, base = SKY_SOURCE
    path = soc_tilesets.res(export, group) / base / "tilemap.json"
    for lay in _read(path)["layers"]:
        if lay.get("type") == "imagelayer" and lay.get("name") == SKY_LAYER:
            return lay
    raise soc_inputs.MissingInput(path, f"no layer {SKY_LAYER} in this map")


def open_sky(
    tilemap: dict[str, Any],
    gba: dict[str, Any],
    cloud_tile: int | None,
    layer: dict[str, Any] | None = None,
) -> None:
    """The cloud cells (none: no cell) emptied on every tile layer, and the sky layer put under
    them."""
    w = gba["width"]
    clouds = [i for i, t in enumerate(gba["tiles"]) if t == cloud_tile]
    for lay in soc_floor.named_layers(tilemap["layers"]).values():
        data = lay.get("data")
        if isinstance(data, list):
            for i in clouds:
                if i < len(data):
                    data[i] = EMPTY_TILE
    if layer is not None:
        next_id = tilemap.get("nextlayerid", 1)
        tilemap["layers"] = [
            {**layer, "id": next_id},
            *[lay for lay in tilemap["layers"] if lay.get("name") != SKY_LAYER],
        ]
        tilemap["nextlayerid"] = next_id + 1
    log.info(
        "map %02x: %d cloud cells open on the sky (width %d)", gba["id"], len(clouds), w
    )


Cell = tuple[int, int]


def draw_chests(
    export: Path,
    group: str,
    tilemap: dict[str, Any],
    width: int,
    chests: list[soc_floor.Chest],
    rooms: frozenset[soc_floor.Cell] = frozenset(),
    extra: list[soc_floor.Cell] | None = None,
    rom_views: int = 0,
) -> dict[Cell, list[int]]:
    """The chest's tiles on each generated chest's cell, where the group has chest art; and on
    ``extra`` cells (things Dawn of Souls draws as a chest sprite: 0x96's Gilgamesh chest). The
    map's tileset gets the chest's animation (closed -> opened) if it lacks it, and a one-frame
    animation for each other chest tile, so the chest's region holds every cell the chest covers;
    only for chest tiles the map uses nowhere else. A layer where the chest is blank keeps the
    floor's tile. Returns, for each generated chest's cell, the gids it had before the chest on
    each layer whose chest tile is animated (in ``TILE_LAYERS`` order, the order FF1 PR gives its
    region's cells): what the plugin shows where a visit rolls no chest. ``extra`` cells too.
    ``rom_views``: how many views (corridor, room) a floor drawn whole from the ROM has, 0 for the
    others. Such a floor always takes the pasted chest, which is see-through round its edge: the
    group's own stands on the group's ground. So does a chest in the corridor's water or lava
    (``wet_cells``), over it; the cell keeps its other layers."""
    todo = [(c.x, c.y) for c in chests if not c.in_tiles]
    if not chests and not extra:
        return {}
    art = chest_tiles(export, group)
    pasted = (art is None or rom_views > 0) and bool(GAME)
    if pasted:
        art = pasted_chest(export)
    if art is None:
        if GAME:
            raise ValueError(f"{soc_stairs.SOURCE_GROUP} has no chest to draw")
        return {}
    layers = soc_floor.named_layers(tilemap["layers"])
    cells = todo + list(extra or [])
    plans = {
        (x, y): {
            name: gid
            for name, gid in chest_cell_tiles(art.tiles, (x, y) in rooms).items()
            if name in layers
            and gid != BLANK_GID  # a blank layer keeps the floor's own
        }
        for x, y in cells
    }
    if not pasted and (wet := wet_cells(layers, width, cells) - rooms):
        over = pasted_chest(export) if GAME else None
        if over is not None:
            for c in wet:
                plans[c] = {WET_CHEST_LAYER: over.tiles[PASTED_CHEST_LAYER]}
            art = ChestArt(art.tiles, art.animations + over.animations)
    if rom_views == TWO_VIEWS:
        for (x, y), drawn in plans.items():
            if (x, y) in rooms or PASTED_CHEST_LAYER not in drawn:
                continue
            # in the corridor the outside view is on top: the chest goes there, its floor under it
            i = y * width + x
            drawn[CORRIDOR_VIEW] = drawn.pop(PASTED_CHEST_LAYER)
            layers[PASTED_CHEST_LAYER]["data"][i] = layers[CORRIDOR_VIEW]["data"][i]
    # an animation belongs to a tile everywhere on the map: only a chest tile the map uses nowhere
    # else gets one (some groups' chest tile is also their black filler: 0xA9's void)
    chest_cells = {c.y * width + c.x for c in chests if c.in_tiles}
    elsewhere = {
        g
        for lay in layers.values()
        for i, g in enumerate(lay["data"])
        if i not in chest_cells
    }
    drawn_here = {g for drawn in plans.values() for g in drawn.values()}
    drawn_here |= {  # a boss chest drawn in the map's tiles opens the same way
        lay["data"][i]
        for lay in layers.values()
        for i in chest_cells
        if lay["data"][i] != BLANK_GID
    }
    own = drawn_here - elsewhere
    add_animations(
        tilemap, tuple(a for a in art.animations if a["id"] + first_gid(tilemap) in own)
    )
    moving = animated_gids(tilemap)
    add_animations(
        tilemap,
        tuple(still_animation(tilemap, g) for g in sorted(own - moving)),
    )
    moving = animated_gids(tilemap)
    floors: dict[Cell, list[int]] = {}
    for (x, y), drawn in plans.items():
        i = y * width + x
        under = [
            layers[n]["data"][i]
            for n in soc_floor.TILE_LAYERS
            if n in drawn and drawn[n] in moving
        ]
        for name, gid in drawn.items():
            if pasted and layers[ROOM_VIEW]["data"][i] in (EMPTY_TILE, BLANK_GID):
                # the world map keeps its ground on this layer: it goes under the chest
                layers[ROOM_VIEW]["data"][i] = layers[name]["data"][i]
            layers[name]["data"][i] = gid
        floors[(x, y)] = under
    return floors


def wet_cells(
    layers: dict[str, dict[str, Any]], width: int, cells: list[Cell]
) -> frozenset[Cell]:
    """Those of ``cells`` with water or lava on them. FF1 PR draws both over the BottomLayer and
    UpperLayer tiles of a cell; what stands in them (Mount Gulg's rocks) is on ``CeilLayer``."""
    return frozenset(
        (x, y)
        for x, y in cells
        if any(
            layers[n]["data"][y * width + x] != EMPTY_TILE
            for n in WATER_LAYERS
            if n in layers
        )
    )


def first_gid(tilemap: dict[str, Any]) -> int:
    return int(tilemap["tilesets"][0].get("firstgid", 1))


ROOM_VIEW, CORRIDOR_VIEW = "BottomLayer", "UpperLayer"


def chest_cell_tiles(tiles: dict[str, int], in_room: bool) -> dict[str, int]:
    """A base chest's tiles for a chest cell. Base chests are all inside rooms, where the upper
    layer holds the room's roof as seen from the corridor; a chest in a corridor shows the chest
    on the upper layer as well."""
    if in_room or ROOM_VIEW not in tiles:
        return tiles
    return {**tiles, CORRIDOR_VIEW: tiles[ROOM_VIEW]}


NEIGHBOURS = ((0, -1), (0, 1), (-1, 0), (1, 0))


def with_room_exits(
    rooms: frozenset[soc_floor.Cell],
    exits: list[soc_floor.Cell],
    room_doors: list[soc_floor.Cell],
    gba: dict[str, Any],
) -> frozenset[soc_floor.Cell]:
    """``rooms`` with each way out that is entered from a room (the GBA does not always mark the
    stairs in a boss floor's hub as part of it), so it is walked on the room's layer. One that only
    touches a room's outer wall stays the corridor's: 50 cells of 0xA9's void beside its rooms were
    a wall to the party on the walkway, where Dawn of Souls lets it fall."""
    extra = {
        (x, y)
        for x, y in exits
        if (x, y) not in room_doors and rooms & soc_floor.entered_from(gba, (x, y))
    }
    return rooms | extra


def with_room_layers(export: Path, entity: dict[str, Any]) -> dict[str, Any]:
    """``entity`` with the object layers of a floor with rooms (the room's, the corridor's and
    the minimap's, in the Cavern of Earth's order), adding those it lacks with no objects (Mount
    Gulg's floors have no rooms, Soul of Chaos's Gulg-tiled boss floors do)."""
    have = {lay["name"] for lay in entity["layers"]}
    group, name = TEMPLATE_FALLBACK[0], TEMPLATE_FALLBACK[1][0]
    model = _read(soc_tilesets.res(export, group) / name / "entity_default.json")
    if all(lay["name"] in have for lay in model["layers"]):
        return entity
    out = json.loads(json.dumps(entity))
    own = {lay["name"]: lay for lay in out["layers"]}
    layers = []
    for lay in model["layers"]:
        layers.append(own.pop(lay["name"], None) or {**lay, "objects": []})
    out["layers"] = layers + list(own.values())
    return out


# Object templates a group's own maps may lack (room doors, chests): the Cavern of Earth's
TEMPLATE_FALLBACK = ("map_30031", ("Map_30031_2", "Map_30031_5"))


def template_pool(export: Path, group: str, template: dict[str, Any]) -> dict[str, Any]:
    """The template map's entity layers, with every object of its group's other maps and of the
    fallback maps appended, so a kind of object the template lacks can still be copied. The
    layers kept are the template's own; an object from a layer it lacks joins its first one."""
    pool = json.loads(json.dumps(template))
    layers = {lay["name"]: lay for lay in pool["layers"] if "objects" in lay}
    first = next(iter(layers.values()))
    package = _read(soc_tilesets.res(export, group) / "package.json")
    sources = [(group, m["name"]) for m in package["map"]]
    sources += [(TEMPLATE_FALLBACK[0], n) for n in TEMPLATE_FALLBACK[1]]
    for g, name in sources:
        path = soc_tilesets.res(export, g) / name / "entity_default.json"
        for lay in _read(path)["layers"]:
            into = layers.get(lay.get("name"), first)
            into["objects"].extend(lay.get("objects", []))
    return pool


def group_maps(export: Path, group: str) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """FF1 PR's own maps of ``group``: (tilemap, entities)."""
    res = soc_tilesets.res(export, group)
    folders = [res / m["name"] for m in _read(res / "package.json")["map"]]
    return [
        (_read(f / "tilemap.json"), _read(f / "entity_default.json")) for f in folders
    ]


# Treasure flags (TreasureFlag1) for Soul of Chaos chests, in the order chests are numbered
# (soc_flags: clear of every bit FF1 PR uses)
CHEST_FLAGS = soc_flags.NUMBERED_CHEST_FLAGS
# FF1 PR's choice window's Yes and No (system text) -> Dawn of Souls' Right / Left (0x63 mode 1)
RIGHT_LEFT_KEYS = {
    "MSG_SYSTEM_003": "MSG_SOC_CHOICE_0",
    "MSG_SYSTEM_004": "MSG_SOC_CHOICE_1",
}


ChestRecord = tuple[int, int, dict[str, Any], bool]  # x, y, GBA content, in the tiles


def chest_records(the_plan: Plan, gba_dir: Path) -> dict[int, list[ChestRecord]]:
    """GBA map -> its chests as (x, y, GBA content, drawn in the map's tiles): a map's own chests
    (the boss chests, from the ROM's chest table) and, on a normal floor, a chest on every chest
    position, position i holding entry i of its floor's list (Dawn of Souls' rule; which
    positions a visit uses is the plugin's roll, which marks the others opened)."""
    data = _read(gba_dir / "dungeons.json")
    table = data["chest_table"]
    out: dict[int, list[ChestRecord]] = {}
    for gba_id in sorted(the_plan.maps):
        p = the_plan.maps[gba_id]
        found = [(c["x"], c["y"], table[c["chest"]], True) for c in p.gba["chests"]]
        slots = p.gba.get("floor", {}).get("chest_slots", [])
        on_floor = the_plan.is_floor(p)
        if slots and on_floor:
            dungeon = data["dungeons"][p.dungeon.index]
            contents = dungeon["chest_contents_by_floor"][p.floor - 1]["contents"] or []
            found += [(s["x"], s["y"], c, False) for s, c in zip(slots, contents)]
        if found:
            out[gba_id] = found
    return out


def place_chests(
    records: dict[int, list[ChestRecord]],
    contents: soc_content.Contents,
) -> dict[int, list[soc_floor.Chest]]:
    """Chests with PR contents and their treasure flags, numbered over all maps in order. A chest
    whose contents the PR lacks keeps its flag number but is left out."""
    flags = iter(CHEST_FLAGS)
    out: dict[int, list[soc_floor.Chest]] = {}
    for gba_id in sorted(records):
        for x, y, c, in_tiles in records[gba_id]:
            flag = next(flags, None)
            if flag is None:
                raise ValueError(f"map {gba_id:02x}: out of chest flags")
            got = contents.lookup(c)
            if got is not None:
                out.setdefault(gba_id, []).append(
                    soc_floor.Chest(x, y, *got, flag, in_tiles)
                )
    return out


WORLD_GROUP = "map_10010"
WORLD_MAP = "Map_10010"
WORLD_SIZE = 256
WORLD_LAYERS = ("tilemap", "attribute", "transportation")


def world_door(the_plan: Plan, d: Dungeon) -> tuple[tuple[int, int], tuple[int, int]]:
    """(door cell, arrival cell) on the world map: the GBA's exit from the entrance lands one
    cell below the door."""
    entrance = the_plan.maps[the_plan.sequence[d.index][0]]
    out = next(e for e in entrance.gba["exits"] if e["to_map"] == WORLD_GBA_MAP)
    return (out["to_x"], out["to_y"] - 1), (out["to_x"], out["to_y"])


def copy_cell(
    layered: dict[str, Any], src: tuple[int, int], dst: tuple[int, int], width: int
) -> None:
    """In every data layer of a Tiled file, the value at ``src`` copied to ``dst``."""
    for layer in soc_floor.named_layers(layered["layers"]).values():
        layer["data"][dst[1] * width + dst[0]] = layer["data"][src[1] * width + src[0]]


PICTURE_LAYERS = (
    "GroundLayer",
    "UpperLayer",
)  # a world cell's picture over its bottom tile


def lay_picture(
    tilemap: dict[str, Any], src: tuple[int, int], dst: tuple[int, int]
) -> None:
    """The picture FF1 PR draws over the bottom tile of world cell ``src`` laid on ``dst``: its
    ground and upper tiles copied, the bottom tile (and so what shows under a see-through one) kept."""
    layers = soc_floor.named_layers(tilemap["layers"])
    for name in PICTURE_LAYERS:
        data = layers[name]["data"]
        data[dst[1] * WORLD_SIZE + dst[0]] = data[src[1] * WORLD_SIZE + src[0]]


def mark_door(
    export: Path, mod: ModWriter, tilemap: dict[str, Any], door: tuple[int, int]
) -> None:
    """A door with no lookalike (Lifespring's, on the sea) drawn with Dawn of Souls' own mark for
    it, its bubble, pasted from the player's ROM extract into a copy of the world's atlas,
    animated as the original animates it: four pictures, 8 ticks each, as a Tiled tile
    animation like the world atlas's own animated tiles."""
    gba_world = _read(GBA_DIR[0] / "maps" / f"{WORLD_GBA_MAP:02x}.json")
    frames = soc_world.door_mark(GBA_DIR[0], gba_world, door)
    if frames is None:
        return
    layer = soc_floor.named_layers(tilemap["layers"])[soc_world.MARK_LAYER]
    layer["data"][door[1] * WORLD_SIZE + door[0]] = soc_world.MARK_FIRST_GID
    mark = Image.new("RGBA", (soc_world.TILE_PX * len(frames), soc_world.TILE_PX))
    for i, (pic, _) in enumerate(frames):
        mark.paste(pic, (i * soc_world.TILE_PX, 0))
    if len(frames) > 1:
        ts = tilemap["tilesets"][0]
        first = ts.get("firstgid", 1)
        ts.setdefault("tiles", []).append(
            {
                "id": soc_world.MARK_FIRST_GID - first,
                "animation": [
                    {"tileid": soc_world.MARK_FIRST_GID + i - first, "duration": ms}
                    for i, (_, ms) in enumerate(frames)
                ],
            }
        )
    if not soc_recolour.add_second_atlas(
        export,
        mod,
        GAME[0],
        WORLD_GROUP,
        WORLD_MAP,
        tilemap,
        WORLD_GROUP,
        {},
        soc_world.MARK_FIRST_GID,
        WORLD_GBA_MAP,
        # as UnityPy reads an atlas: upside down to the tilemap
        other_atlas=mark.transpose(Image.FLIP_TOP_BOTTOM),
    ):
        raise ValueError("the world map: its door's mark could not be pasted")


# Tiles FF1 PR has no picture of and nothing like, drawn with the original's own tile from the
# player's ROM extract (2026-12-01): GBA map -> those GBA tiles. 0x99's three warp panels
# (tile 0, at the warps of events 0x2493-0x2495; the look match drew grass). The desert 0x8B's pond:
# every tile the original animates there. FF1 PR's Caravan has these pictures standing still, and its
# own water layer shows the river bed's grey (seen 2026-12-22); Dawn of Souls' pond is blue and moves
# (as Feyhome's lake).
ROM_TILES: dict[int, frozenset[int]] = {
    0x99: frozenset({0}),
    0x8B: frozenset({4, 5, 6, 9, 14, 138, 139, 140, 158, 170, 171, 174, 175, 191}),
}
ROM_TILE_FIRST_GID = 12545  # past the pasted chest's gids (CHEST_FIRST_GID)
ROM_TILE_PX = soc_floor.TILE_PX


def rom_drawn(
    gba_dir: Path,
    gba: dict[str, Any],
    floor: soc_romfloor.RomFloor,
    stack: tuple[int, int] | None = None,
) -> soc_romfloor.Drawn:
    """The floor drawn with the original's tiles from the player's ROM extract."""
    tileset = _read(gba_dir / gba["tileset"])
    sub = soc_romfloor.atlas_folder(tileset, floor)
    rom = Image.open(gba_dir / "tilesets" / sub / tileset["image"]).convert("RGBA")
    return soc_romfloor.draw(
        gba,
        rom,
        rom.width // ROM_TILE_PX,
        floor,
        stack,
        ROM_TILE_FIRST_GID,
        soc_romfloor.load_anims(gba_dir, tileset, sub),
        soc_romfloor.load_doors(gba_dir, tileset, gba),
    )


def paste_rom_tiles(
    export: Path, mod: ModWriter, p: Planned, tilemap: dict[str, Any]
) -> None:
    """The floor's ``ROM_TILES`` cells drawn with the original's tile, animated as it animates it,
    pasted into the floor's copy of its atlas (needs the game and the ROM extract)."""
    wanted = ROM_TILES.get(p.gba_id, frozenset())
    if not wanted or not GAME or not GBA_DIR:
        return
    assert p.spec is not None
    cells = [i for i, t in enumerate(p.gba["tiles"]) if t in wanted]
    drawn = soc_romfloor.only(
        rom_drawn(GBA_DIR[0], p.gba, soc_romfloor.RomFloor()), cells
    )
    soc_romfloor.apply(tilemap, drawn, cells)
    soc_romfloor.add_animations(tilemap, drawn)
    if not soc_recolour.add_second_atlas(
        export,
        mod,
        GAME[0],
        p.spec.group,
        p.spec.group_dir,
        tilemap,
        p.spec.group,
        {},
        ROM_TILE_FIRST_GID,
        p.gba_id,
        # as UnityPy reads an atlas: upside down to the tilemap
        other_atlas=drawn.sheet.transpose(Image.FLIP_TOP_BOTTOM),
    ):
        raise ValueError(
            f"map {p.gba_id:02x}: the original's tiles could not be pasted"
        )
    log.info(
        "map %02x: the original's tiles %s pasted, %d animated",
        p.gba_id,
        sorted(wanted),
        len(drawn.animations),
    )


def paste_island_tops(
    export: Path, mod: ModWriter, p: Planned, tilemap: dict[str, Any]
) -> None:
    """The floor's ``soc_newlooks.ISLAND_TOPS`` cells: FF1 PR's own grass cut along the shore of the
    original's tile, over the water layer (needs the game and the ROM extract)."""
    wanted = soc_newlooks.ISLAND_TOPS.get(p.gba_id, frozenset())
    if not wanted or not GAME or not GBA_DIR:
        return
    assert p.spec is not None and p.table is not None
    sheet = tilemap["tilesets"][0]
    atlas = soc_recolour.bundle_atlas(GAME[0], p.spec.group, Path(sheet["image"]).stem)
    # as UnityPy reads an atlas: upside down to the tilemap
    atlas = atlas.convert("RGBA").transpose(Image.FLIP_TOP_BOTTOM)
    rom_set = _read(GBA_DIR[0] / p.gba["tileset"])
    rom = Image.open(GBA_DIR[0] / "tilesets" / rom_set["image"]).convert("RGBA")

    def cell(img: Image.Image, k: int) -> Image.Image:
        columns = img.width // ROM_TILE_PX
        x, y = (k % columns) * ROM_TILE_PX, (k // columns) * ROM_TILE_PX
        return img.crop((x, y, x + ROM_TILE_PX, y + ROM_TILE_PX))

    grass = p.table.stacks[soc_layout.OUTSIDE_TILE][0] - sheet.get("firstgid", 1)
    drawn = soc_newlooks.island_tops(
        p.gba["tiles"],
        wanted,
        soc_floor.named_layers(tilemap["layers"])[soc_layout.GROUND],
        lambda t: cell(rom, t),
        cell(atlas, grass),
        ROM_TILE_FIRST_GID,
    )
    if not soc_recolour.add_second_atlas(
        export,
        mod,
        GAME[0],
        p.spec.group,
        p.spec.group_dir,
        tilemap,
        p.spec.group,
        {},
        ROM_TILE_FIRST_GID,
        p.gba_id,
        other_atlas=drawn.transpose(Image.FLIP_TOP_BOTTOM),
    ):
        raise ValueError(f"map {p.gba_id:02x}: the island tops could not be pasted")


def paste_rom_floor(
    export: Path,
    mod: ModWriter,
    p: Planned,
    tilemap: dict[str, Any],
    tpl_tiles: dict[str, Any],
) -> bool:
    """A ``soc_romfloor.WHOLE`` floor drawn cell by cell with the original's tiles from the
    player's ROM extract, pasted into the floor's copy of its atlas (needs the game and the
    extract; without them the floor keeps its look-alike tiles). Returns whether it was drawn."""
    floor = soc_romfloor.WHOLE.get(p.gba_id)
    if floor is None or not GAME or not GBA_DIR:
        return False
    assert p.spec is not None
    stack = soc_waterbed.open_stack(p.spec.group, soc_romfloor.water_stack(tpl_tiles))
    drawn = rom_drawn(GBA_DIR[0], p.gba, floor, stack)
    kept = soc_romfloor.apply(tilemap, drawn)
    soc_romfloor.add_animations(tilemap, drawn)
    if not soc_recolour.add_second_atlas(
        export,
        mod,
        GAME[0],
        p.spec.group,
        p.spec.group_dir,
        tilemap,
        p.spec.group,
        {},
        ROM_TILE_FIRST_GID,
        p.gba_id,
        # as UnityPy reads an atlas: upside down to the tilemap
        other_atlas=drawn.sheet.transpose(Image.FLIP_TOP_BOTTOM),
        reuse=True,
    ):
        raise ValueError(
            f"map {p.gba_id:02x}: {drawn.pictures} of the original's tiles do not fit"
        )
    log.info(
        "map %02x: drawn whole from the original's tiles: %d pictures, %d cells over FF1 PR's"
        " water %s, %d cells kept, %d animated pictures",
        p.gba_id,
        drawn.pictures,
        drawn.wet,
        stack,
        kept,
        len(drawn.animations),
    )
    return True


def add_world_doors(
    export: Path, mod: ModWriter, the_plan: Plan, dungeons: tuple[Dungeon, ...]
) -> None:
    """Each dungeon's door on the world map, drawn and passable like its lookalike, and the
    point its exits lead back to; the door's picture on the bestiary's copies of the world too."""
    base = soc_tilesets.res(export, WORLD_GROUP) / WORLD_MAP
    asset = f"{soc_tilesets.MAP_RES}/{WORLD_MAP}/{WORLD_MAP}"
    world = _read(base / "entity_default.json")
    files = {name: _read(base / f"{name}.json") for name in WORLD_LAYERS}
    doors = []
    for d in dungeons:
        door, arrival = world_door(the_plan, d)
        doors.append(door)
        entrance = the_plan.sequence[d.index][0]
        if the_plan.maps[entrance].spec is None:
            raise ValueError(f"{d.name}: its entrance is not built")
        world = soc_floor.add_places(
            world,
            [(d.world_point, *arrival)],
            [soc_floor.Door(*door, pr_map_id(entrance), 1)],
            None,
            telepo=True,
        )
        if d.world_lookalike is not None:
            for data in files.values():
                copy_cell(data, d.world_lookalike, door, WORLD_SIZE)
            if d.world_picture is not None:
                lay_picture(files["tilemap"], d.world_picture, door)
        elif GAME and GBA_DIR:
            mark_door(export, mod, files["tilemap"], door)
    mod.put_json(
        WORLD_GROUP, f"{asset}/entity_default", world, f"{WORLD_MAP}/entity_default"
    )
    for name, data in files.items():
        mod.put_json(WORLD_GROUP, f"{asset}/{name}", data, f"{WORLD_MAP}/{name}")
    soc_see_map.add_doors(export, mod, files["tilemap"], doors)


def build(
    export: Path,
    gba_dir: Path,
    mod: ModWriter,
    dungeons: tuple[Dungeon, ...] = DUNGEONS,
    *,
    game: Path,
    ff4: Path | None = None,
) -> Built:
    import soc_content
    import soc_items
    from soc_build import add_rows, add_text

    the_plan = plan(gba_dir, dungeons)
    built = Built()
    soc_newtiles.USE_SECOND[0] = True
    soc_bosses.ORB_ASSETS[:] = [soc_bosses.BLUE_ORB] * len(soc_bosses.ORB_ASSETS)
    learned = {
        ts: soc_tilesets.learn(gba_dir / "maps", export, src)
        for ts, src in soc_tilesets.SOURCES.items()
    }
    for ts, lr in learned.items():
        if soc_tilesets.SOURCES[ts].group == WORLD_GROUP:
            lr.table.stacks = soc_world.with_whole_bridge(lr.table.stacks)
    # tilesets whose base map is laid out otherwise than the original's (Caravan): every tile
    # from its own atlas cell, before other floors' look match is offered their stacks
    for ts, lr in learned.items():
        floors = [p.gba for p in the_plan.maps.values() if tileset_of(p.gba) == ts]
        soc_layout.reorder(
            lr, ts, soc_tilesets.SOURCES[ts], export, gba_dir, game, floors
        )
    pools = [soc_newtiles.candidates(gba_dir, ts, lr) for ts, lr in learned.items()]
    # tiles only Soul of Chaos's floors use, from their cells in FF1 PR's atlases
    for pool in pools:
        floors = [
            p.gba for p in the_plan.maps.values() if tileset_of(p.gba) == pool.key
        ]
        src = soc_tilesets.SOURCES[pool.key]
        soc_layout.fill(
            learned[pool.key], pool.key, src, export, gba_dir, game, floors, pool
        )
        if src.group == WORLD_GROUP:
            table = learned[pool.key].table
            table.stacks = soc_world.with_moving_sea(table.stacks)
    # FF4's Kaipo for 0xC1: its tiles are pasted into a copy of the FF1 atlas read
    # from the player's bundles
    kaipo = soc_kaipo.load(ff4)
    KAIPO[:] = [kaipo] if kaipo is not None else []
    soc_newtiles.EXTRA_SECOND.clear()
    if kaipo is not None:
        soc_newtiles.EXTRA_SECOND[soc_kaipo.KAIPO_TILESET] = soc_kaipo.candidates(kaipo)
    for gba_id in sorted(the_plan.maps):
        p = the_plan.maps[gba_id]
        ts = tileset_of(p.gba)
        if gba_id in LEFT_OUT:
            built.reduced[gba_id] = f"left out: {LEFT_OUT[gba_id]}"
            continue
        if ts in learned:
            p.source, p.table = ts, learned[ts].table
            continue
        near = soc_newtiles.nearest(p.gba, gba_dir, pools)
        p.source, p.table = near.source, near.table
        if ts in soc_moods.MADE_FROM:
            main = learned[soc_moods.MADE_FROM[ts]].table
            changed = soc_moods.by_number(near.table, main, ts, gba_dir)
            log.info(
                "tileset %d: %d tiles drawn as the main game's own", ts, len(changed)
            )
        if ts in soc_newlooks.NEW_LOOKS:
            tileset, columns, _, _ = soc_layout.atlas_of(
                learned[near.source],
                ts,
                soc_tilesets.SOURCES[near.source],
                export,
                gba_dir,
                None,
            )
            changed = soc_newlooks.apply(
                near.table, ts, columns, soc_layout.foreground_of(gba_dir, tileset)
            )
            log.info("tileset %d: %d tiles set by hand", ts, len(changed))
        built.reduced[gba_id] = (
            f"tileset {ts} (no PR art) drawn in the closest tiles of "
            f"{soc_tilesets.SOURCES[near.source].group}"
        )
    assign_specs(the_plan, learned, export)
    for b in soc_bosses.bosses(gba_dir, [(g, p.gba) for g, p in the_plan.maps.items()]):
        p = the_plan.maps[b.gba_map]
        p.bosses.append(b)
        p.point(b.stand)  # an arrival beside the boss, for the checking tools' walks
    the_plan.built_only = True
    # every way out first, so each map knows all the arrival points others lead to
    for p in the_plan.maps.values():
        if p.spec is not None:
            ways_out(p, the_plan)
    dance = the_plan.maps.get(DANCE_MAP)
    if dance is not None:
        # the route's other arrivals get their points before the map is written
        for pair in ROUTE_SWAPS:
            for cell in pair:
                dance.point(cell)
    PER_NPC_DEALT.clear()
    contents = soc_content.load(export)
    STATUE_OBJECTS[:] = soc_statues.add(export, mod, game)
    CLEAR_OBJECT[:] = [soc_statues.add_clear(export, mod)]
    import soc_backgrounds
    import soc_fieldsprites

    soc_encounters.NEW_BACKGROUNDS.clear()
    soc_encounters.NEW_BACKGROUNDS.update(
        soc_backgrounds.add(export, mod, gba_dir, game)
    )

    soc_npcs.FIELD_SPRITES.clear()
    soc_npcs.FIELD_SPRITES.update(
        soc_fieldsprites.add(export, mod, gba_dir, game, soc_npcs.SPRITES)
    )
    GAME[:] = [game]
    GBA_DIR[:] = [gba_dir]
    WALKERS.clear()
    DRIFTS.clear()
    OFFSETS.clear()
    LOOPS.clear()
    PUPPET_DRIFTS.clear()
    REVEALS.clear()
    flame = soc_statues.add_flame(export, mod, ff4)
    if flame is not None:
        soc_bosses.ORB_ASSETS[:] = [flame] * len(soc_bosses.ORB_ASSETS)
    resist = soc_resist.open_tables(export)
    built.items_reduced = soc_items.add_all(
        export, mod, contents, gba_dir, resist=resist
    )
    chests = place_chests(chest_records(the_plan, gba_dir), contents)
    built.monsters, big = soc_monsters.add_all(
        export,
        gba_dir,
        mod,
        contents,
        resist,
    )
    resist.write(export, mod)
    floors = [
        (g, p.dungeon.index, p.floor, p.gba.get("encounter_rate", 0), p.spec.base)
        for g, p in the_plan.maps.items()
        if p.spec is not None and the_plan.is_floor(p)
    ]
    rows, parties = soc_encounters.build_all(
        export, gba_dir, mod, floors, built.monsters
    )
    built.encounters_reduced = parties.reduced
    add_bosses(export, gba_dir, mod, the_plan, parties)
    depth_shops: dict[int, list[int]] = {}
    built.events = add_npcs(
        export, gba_dir, mod, the_plan, parties, contents, depth_shops
    )
    soc_build.add_rows(mod, export, "monster_party", parties.rows)
    soc_packs.write_stands(mod, big, parties.header, parties.rows)
    for m in soc_encounters.AT_THE_EDGE:
        group = soc_monsters.group_name(m)
        body = soc_monsters.picture_of(group, "C00")
        soc_packs.write_edge(
            mod,
            parties.header,
            parties.rows,
            built.monsters[m],
            group,
            body,
            soc_monsters.BOSS_CANVAS[0],
        )
    add_airship_scene(export, mod, the_plan)
    soc_fiends.plan_scenes(the_plan, gba_dir, LOCK_SET)
    for g, p in the_plan.maps.items():
        # entrances, side maps, boss floors: none of the template map's battles
        if p.spec is not None and g not in rows:
            rows[g] = {"monster_set_id": "0"}
    for g, values in rows.items():
        spec = the_plan.maps[g].spec
        assert spec is not None
        row = {**spec.row, **values}
        rolls = g in parties.step_rates or g in parties.cells
        the_plan.maps[g].spec = dataclasses.replace(
            spec, row={**row, **rest_rules(row, rolls)}
        )
    for gba_id in sorted(the_plan.maps):
        p = the_plan.maps[gba_id]
        if p.spec is None:
            continue
        exact = p.source == tileset_of(p.gba)
        fallback = dict(soc_tilesets.SOURCES[p.source].fallback) if exact else {}
        built.stand_ins[gba_id] = build_map(
            export, mod, p, the_plan, fallback, chests.get(gba_id, [])
        )
    add_world_doors(export, mod, the_plan, dungeons)
    soc_fiends.add_rooms(export, mod, the_plan, gba_dir)
    map_places = add_bestiary(export, gba_dir, mod, the_plan, dungeons, built, parties)
    write_wipeout_table(mod, the_plan)
    import soc_visits

    visits = soc_visits.visits(
        the_plan,
        dungeons,
        _read(gba_dir / "dungeons.json"),
        chests,
        contents,
        STAIRS_POINT,
        gba_dir,
        parties.depth,
        parties,
        built.monsters,
    )
    visits |= map_places  # the dungeons on the map on the field (Places.cs)
    # event battles whose counts Dawn of Souls rolls: a party drawn per battle (Visits.cs)
    visits["draws"] = parties.draws
    visits["picks"] = [
        {
            "map": p.spec.map_id,
            "flags": [soc_npcs.SOC_FLAG_BASE + n for n in range(STAIRS_PICK_FLAGS)],
        }
        for p in the_plan.maps.values()
        if p.spec is not None and STAIRS_PICK_INIT in p.gba.get("init_ops", ())
    ] + [
        # Toy Town's hider (Dawn of Souls' 0xA4): the same pick on either of its maps
        {"map": p.spec.map_id, "flags": list(soc_trial.PATTERN_FLAGS)}
        for g, p in the_plan.maps.items()
        if p.spec is not None and g in soc_trial.TOYTOWN_MAPS
    ]
    visits["stage_rolls"] = [
        {"map": p.spec.map_id, "flags": list(soc_trial.STAGE_ROLL_FLAGS)}
        for g, p in the_plan.maps.items()
        if p.spec is not None and g == soc_trial.SEAHOLD
    ]
    beaver_map = the_plan.maps.get(soc_beavers.BEAVER_MAP)
    beaver_task = _read(gba_dir / "dungeons.json").get("beaver_task")
    if beaver_task and beaver_map is not None and beaver_map.spec is not None:
        beaver_npcs = [
            i
            for i, n in enumerate(beaver_map.gba["npcs"])
            if n["event"] == soc_beavers.BEAVER_EVENT
        ]
        visits["beavers"] = soc_beavers.visits_entry(
            beaver_task,
            beaver_map.spec.map_id,
            beaver_npcs,
            [beaver_map.entity_refs[soc_trial.npc_ref(i)] for i in beaver_npcs],
        )
    visits["drains"] = {
        "hp_to_1": soc_npcs.DRAIN_FLAGS[2],
        "mp_to_0": soc_npcs.DRAIN_FLAGS[3],
    }
    dance = the_plan.maps.get(DANCE_MAP)
    if dance is not None and dance.spec is not None:
        visits["route_rolls"] = [
            {
                "map": dance.spec.map_id,
                "swaps": [
                    {"flag": f, "from": dance.point(a), "to": dance.point(b)}
                    for f, (a, b) in zip(ROUTE_FLAGS, ROUTE_SWAPS)
                ],
            }
        ]
    trial_map = the_plan.maps.get(soc_trial.TRIAL_MAP)
    if TRIAL_PARTIES and trial_map is not None and trial_map.spec is not None:
        trial = _read(gba_dir / "dungeons.json")["dragon_trial"]
        kinds = trial_kinds(trial, parties, built.monsters)
        visits["trial"] = soc_trial.visits_entry(
            trial,
            trial_map.spec.map_id,
            [soc_monsters.name_key(gba) for gba in kinds],
            soc_npcs.STAGE_1_FLAG,
        )
        # soc_monsters names the new monsters only; five kinds are base dragons
        add_text(mod, export, soc_monsters.name_texts(gba_dir, kinds))
    # Dawn of Souls' Right / Left choice (plugins/SoulOfChaos/Choices.cs): FF1 PR's Yes and No keys
    visits["right_left"] = {
        "flag": soc_flags.RIGHT_LEFT_FLAG,
        "words": RIGHT_LEFT_KEYS,
    }
    choice = soc_languages.load(gba_dir, soc_inputs.rom_languages(gba_dir)[0])[
        soc_languages.CHOICE_TABLE
    ]
    add_text(mod, export, dict(zip(RIGHT_LEFT_KEYS.values(), choice, strict=True)))
    # Rivertown's shop by depth (plugins/SoulOfChaos/Shops.cs)
    visits["depth_shops"] = {
        str(g): {"groups": gs, "floors_each": soc_shops.FLOORS_PER_SHOP}
        for g, gs in depth_shops.items()
    }
    # task floors' stairs, hidden until the task is done (plugins/SoulOfChaos/Stairs.cs)
    visits["task_stairs"] = [
        {
            "map": p.spec.map_id,
            "region": soc_stairs.REGION_ID,
            "flags": p.task_stairs[1],
            "floor": p.task_stairs[2],
        }
        for p in the_plan.maps.values()
        if p.task_stairs is not None and p.spec is not None
    ]
    # a save made before the flags moved is moved on load (plugins/SoulOfChaos/Migration.cs)
    visits["migration"] = soc_flags.migration(
        f
        for d in visits["dungeons"]
        if d["name"] == DUNGEONS[3].name
        for e in d["pool"]
        for f in e["chest_flags"]
        if f > 0
    )
    # Hellfire's small worlds: where the ship and airship wait (plugins/SoulOfChaos/Vehicles.cs)
    small = [
        (p, soc_world.plugin_entry(p.spec.map_id, p.gba))
        for p in the_plan.maps.values()
        if p.spec is not None and soc_world.is_small_world(p.gba)
    ]
    visits["small_worlds"] = {
        "vars": list(soc_flags.VEHICLE_VARS),
        "maps": [
            entry | ({"returns": p.palm_returns} if p.palm_returns else {})
            for p, entry in small
        ],
        # the oasis scene's map: the ship stays where it was left
        "scene": soc_world.SCENE_MAP,
    }
    # every map laid out as a world: its doors keep Exit's and Teleport's stack (ReturnPoints.cs)
    world_floors = [
        p
        for p in the_plan.maps.values()
        if p.spec is not None and soc_world.is_world_floor(p.gba)
    ]
    visits["world_floors"] = sorted(p.spec.map_id for p in world_floors)
    # the maps whose names are marked safe (Visits.cs, SaveList.cs)
    visits["safe_maps"] = sorted(
        p.spec.map_id
        for p in the_plan.maps.values()
        if p.spec is not None and is_safe(p)
    )
    # floors where Dawn of Souls draws the party in the canoe (CanoeFloors.cs)
    visits["canoe_floors"] = {
        str(p.spec.map_id): entry
        for p in the_plan.maps.values()
        if p.spec is not None
        for entry in [soc_cells.canoe_entry(p.gba)]
        if entry is not None
    }
    mod.checks.append(
        lambda out: [x for p, entry in small for x in soc_world.check(p.gba, entry)]
    )
    # world doors reached by ship (Lifespring's): the plugin takes the ship in and back out
    gba_world = _read(gba_dir / "maps" / f"{WORLD_GBA_MAP:02x}.json")
    visits["ship_doors"] = [
        entry
        for d in dungeons
        if the_plan.maps[the_plan.sequence[d.index][0]].spec is not None
        for entry in [
            soc_world.ship_door(
                gba_world,
                *world_door(the_plan, d),
                pr_map_id(the_plan.sequence[d.index][0]),
                WORLD_MAP_ID,
                (WORLD_SIZE, WORLD_SIZE),
                d.world_point,
            )
        ]
        if entry is not None
    ]
    mod.extra_files[soc_visits.VISITS_FILE] = json.dumps(visits, indent=1)
    moved = soc_oldids.plan(mod.tables["content"][1], mod.tables["monster"][1])
    mod.extra_files[soc_oldids.FILE] = json.dumps(moved, indent=1)
    mod.checks.append(
        lambda out: soc_flags.clashes(
            soc_flags.game_flags(export), soc_flags.mod_flags(out, export)
        )
    )
    add_rows(mod, export, "area", [[str(d.area_id), "1", d.area_key] for d in dungeons])
    add_rows(
        mod,
        export,
        "area",
        [
            [str(soc_world.area_id(d.index)), str(soc_world.WORLD_STYLE), d.area_key]
            for d in dungeons
            if any(p.dungeon == d for p in world_floors)
        ],
    )
    add_text(
        mod,
        export,
        soc_floor.dungeon_names(gba_dir, {d.index: d.area_key for d in dungeons}),
    )
    add_text(mod, export, soc_floor.chest_text(gba_dir))
    add_text(
        mod,
        export,
        {
            floor_key(n, bool(mark)): f"B{n}{mark}"
            for mark in ("", words.SAFE_MARK)
            for n in range(1, MAX_FLOORS + 1)
        },
    )
    add_text(
        mod,
        export,
        {
            map_floor_key(p.spec.map_id): title
            for p in the_plan.maps.values()
            if p.spec is not None and (title := map_title(p, the_plan))
        },
    )
    add_text(
        mod,
        export,
        {
            d.statue_key: soc_events.pr_text(
                soc_events.event_text(gba_dir, STATUE_EVENT_FIRST + d.index)[0]
            )
            for d in dungeons
        },
    )
    add_text(
        mod,
        export,
        {
            barred_key(b): soc_events.pr_text(
                soc_events.event_text(gba_dir, b.event)[0]
            )
            for b in BARRED.values()
        },
    )
    if contents.missing:
        lacking = [
            f"{k} {i} {name}" for (k, i), name in sorted(contents.missing.items())
        ]
        raise ValueError(f"neither FF1 PR nor the mod has {', '.join(lacking)}")
    for why in built.encounters_reduced:
        log.info("reduced encounter: %s", why)
    for gba_id, why in sorted(built.reduced.items()):
        log.info("map %s: %s", gba_name(gba_id), why)
    if WALKERS:
        mod.extra_files[WALKERS_FILE] = json.dumps(WALKERS)
    if DRIFTS:
        mod.extra_files[DRIFTS_FILE] = json.dumps(DRIFTS, indent=1)
    if OFFSETS:
        mod.extra_files[OFFSETS_FILE] = json.dumps(OFFSETS, indent=1)
    if LOOPS:
        mod.extra_files[LOOPS_FILE] = json.dumps(LOOPS)
    if GAME and GBA_DIR:
        soc_sky.write_clouds(
            mod, GBA_DIR[0], {g: pr_map_id(g) for g in soc_sky.SKY_FLOORS}
        )
    if PUPPET_DRIFTS:
        mod.extra_files[PUPPET_DRIFTS_FILE] = json.dumps(
            {"flag": soc_flags.DRIFT_CUE_FLAG, "maps": PUPPET_DRIFTS}, indent=1
        )
    if REVEALS:
        mod.extra_files[REVEALS_FILE] = json.dumps(REVEALS, indent=1)
    want = files_wanted(export, gba_dir, the_plan)
    mod.checks.append(lambda out: soc_counts.check(out, want))
    mod.checks.append(lambda out: soc_counts.loose_objects(out, export))
    mod.checks.append(lambda out: soc_habitat_cmp.problems(out, export))
    mod.checks.append(lambda out: soc_gear_rank.problems(out, export))
    return built


def files_wanted(export: Path, gba_dir: Path, the_plan: Plan) -> dict[str, int]:
    """How many files of each kind the build must write (soc_counts): every map of the plan but the
    ones left out on purpose."""
    maps = {g: p for g, p in the_plan.maps.items() if g not in LEFT_OUT}
    if unbuilt := [gba_name(g) for g, p in maps.items() if p.spec is None]:
        raise ValueError(f"maps not built: {', '.join(unbuilt)}")
    worlds = sum(soc_world.is_world_floor(p.gba) for p in maps.values())
    groups = {p.spec.group for p in maps.values() if p.spec is not None}
    numbers = {pr_map_id(g) for g in maps}
    if any(n["event"] in OASIS_EVENTS for p in maps.values() for n in p.gba["npcs"]):
        groups.add(soc_world.SCENE_GROUP)
        numbers.add(soc_world.SCENE_MAP)
    return soc_counts.wanted(
        export,
        gba_dir,
        len(numbers),
        worlds,
        len(groups | {WORLD_GROUP, soc_see_map.GROUP}),
    )


def event_backgrounds(gba_dir: Path, event: int) -> dict[int, int]:
    """Formation -> Dawn of Souls background of each battle an event starts: 0x98 names it, 0x2B
    takes it from the event battle table."""
    table = {
        b["battle"]: (b["formation"], b["battle_background"])
        for b in _read(gba_dir / "encounters.json")["event_battles"]
    }
    out: dict[int, int] = {}
    for c in event_commands(gba_dir, event):
        if c["op"] == "battle_formation":
            out[c["formation"]] = c["battle_background"]
        elif c["op"] == "battle" and c.get("battle") in table:
            f, bg = table[c["battle"]]
            out[f] = bg
    return out


def monster_dungeons(
    gba_dir: Path,
    the_plan: Plan,
    dungeons: tuple[Dungeon, ...],
    rolling: Container[int],
) -> dict[int, set[int]]:
    """GBA monster -> the dungeons (index) it is met in on Dawn of Souls: every depth's tables
    (not only the maps the fixed order builds), the bosses and the events' battles. ``rolling``: the
    GBA maps where a step can start a battle; the tables name others too, whose rate is 0."""
    enc = _read(gba_dir / "encounters.json")
    formations = _read(gba_dir / "formations.json")
    slots = {b["battle"]: b["formation"] for b in enc["event_battles"]}
    by_dungeon: dict[int, set[int]] = {}
    sea_of = {m["map"]: m["sea_table"] for m in enc["maps"] if m.get("sea_table")}
    for d in enc["by_depth"]:
        fs = by_dungeon.setdefault(d["dungeon"], set())
        for f in d["floors"]:
            for m in f.get("maps") or []:
                if m["map"] not in rolling:
                    continue
                fs.update(m.get("formations") or [])
                # the small worlds' sea (Hellfire 0x95, 0xD2, 0xD3): one tier
                for tier in enc["tables"].get(sea_of.get(m["map"], ""), []):
                    fs.update(tier)
    for p in the_plan.maps.values():
        fs = by_dungeon.setdefault(p.dungeon.index, set())
        if p.gba_id == soc_trial.TRIAL_MAP:  # drawn by the trial, not named by an event
            trial = _read(gba_dir / "dungeons.json").get("dragon_trial", {})
            fs.update(trial.get("dragon_formations", ()))
        for b in p.bosses:
            fs.update(b.formations)
        for n in p.gba["npcs"] + p.gba["triggers"]:
            for c in event_commands(gba_dir, n.get("event", 0)):
                if c["op"] == "battle_formation":
                    fs.add(c["formation"])
                elif c["op"] == "battle" and c.get("battle") in slots:
                    fs.add(slots[c["battle"]])
    out: dict[int, set[int]] = {}
    wanted = {d.index for d in dungeons}
    for index, fs in by_dungeon.items():
        if index not in wanted:
            continue
        for f in fs:
            for g in formations[f]["groups"]:
                out.setdefault(g["monster"], set()).add(index)
    return out


def add_bestiary(
    export: Path,
    gba_dir: Path,
    mod: ModWriter,
    the_plan: Plan,
    dungeons: tuple[Dungeon, ...],
    built: Built,
    parties: soc_encounters.Builder,
) -> dict[str, dict[str, int]]:
    """Bestiary entries for the new monsters, in Dawn of Souls' order (its entries 129-195), the
    dungeons added to the entries of the game's own monsters met in them, and the dungeons opened to
    See Map once visited. Returns what visits.json is to say of the dungeons' places."""
    import soc_bestiary
    import soc_places

    col = {h: i for i, h in enumerate(parties.header)}
    background: dict[int, int] = {}
    for row in parties.rows:
        for n in range(1, soc_encounters.SLOT_COUNT + 1):
            background.setdefault(
                int(row[col[f"monster{n}"]]),
                int(row[col["battle_background_asset_id"]]),
            )
    lives = monster_dungeons(gba_dir, the_plan, dungeons, parties.step_rates)
    doors = {
        d.index: (d.area_id, *world_door(the_plan, d)[0])
        for d in dungeons
        if the_plan.maps[the_plan.sequence[d.index][0]].spec is not None
    }

    def places_of(gba_id: int) -> tuple[tuple[int, int, int], ...]:
        return tuple(doors[i] for i in sorted(lives.get(gba_id, ())) if i in doors)

    entries = []
    gba_monsters = {m["id"]: m for m in _monster_records(gba_dir)}
    for gba_id, pr_id in sorted(built.monsters.items()):
        if gba_id < soc_monsters.FIRST_NEW:
            continue  # a copy of a base monster counts for the base game's own entry
        places = places_of(gba_id)
        if not places:
            log.info("bestiary: %d (PR %d) is met on no built dungeon", gba_id, pr_id)
        # Dawn of Souls' own bestiary background for it (FF1 PR's closest where it has none),
        # else the background of the first party it is met in
        shown = soc_encounters.pr_background(
            gba_monsters.get(gba_id, {}).get("bestiary_background"),
            background.get(pr_id, 1),
        )
        entries.append(soc_bestiary.Entry(pr_id, shown, places))
    base = {
        gba_id + 1: places_of(gba_id)
        for gba_id in lives
        if gba_id < soc_monsters.FIRST_NEW and places_of(gba_id)
    }
    soc_bestiary.add_all(export, mod, entries, base)
    log.info(
        "bestiary: %d entries, %d of the game's own with a new dungeon",
        len(entries),
        len(base),
    )
    return soc_places.add_all(
        export, mod, [(i, area, (x, y)) for i, (area, x, y) in sorted(doors.items())]
    )


SEAL_SET = "ev_soc_seal_{n:02d}"
BOSS_SET = "ev_soc_boss_{n:02d}"


def _sets_and_parties(
    export: Path,
) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    master = export / MASTER_DIR
    out = []
    for table in ("monster_set", "monster_party"):
        with (master / f"{table}.csv").open(encoding="utf-8", newline="") as f:
            out.append({r["id"]: r for r in csv.DictReader(f)})
    return out[0], out[1]


def add_bosses(
    export: Path,
    gba_dir: Path,
    mod: ModWriter,
    the_plan: Plan,
    parties: soc_encounters.Builder,
) -> None:
    """Each boss floor's battles, scripts and text; its entity sets are made with its map."""
    formations = _read(gba_dir / "formations.json")
    next_script = soc_ids.first("script", "boss")
    sets, base_parties = _sets_and_parties(export)
    rows, text = [], {}
    for g in sorted(the_plan.maps):
        p = the_plan.maps[g]
        if not p.bosses or p.spec is None:
            continue
        bg = soc_encounters.base_background(export, p.spec.base, sets, base_parties)
        fb = soc_bosses.FloorBosses()
        for b in p.bosses:
            # each battle on its own Dawn of Souls background (the bosses' altars)
            bgs = event_backgrounds(gba_dir, b.event)
            ids = [
                parties.party(
                    formations[f],
                    soc_encounters.pr_background(bgs.get(f), bg),
                    soc_bosses.boss_bgm(f),
                )
                for f in b.formations
            ]
            if None in ids:
                raise ValueError(f"boss {b.number}: no party for {b.formations}")
            touch = f"sc_soc_boss_{b.number:02d}"
            after = [f"{touch}_{n + 1}" for n in range(len(ids))]
            fb.scripts[touch] = soc_bosses.touch_script(b, ids, after)
            for n, name in enumerate(after):
                fb.scripts[name] = soc_bosses.after_script(
                    b, n, ids, after, SEAL_SET.format(n=b.number)
                )
            rows.append([str(next_script), touch])
            fb.script_ids[b.number] = next_script
            next_script += 1
            for n, line in enumerate(b.lines):
                text[b.line_key(n)] = soc_events.pr_text(line)
            for n, said in enumerate(b.between):
                for k, line in enumerate(said):
                    text[b.between_key(n, k)] = soc_events.pr_text(line)
            for k, line in enumerate(b.after):
                text[b.after_key(k)] = soc_events.pr_text(line)
        p.boss_sets = fb
    soc_build.add_rows(mod, export, "script", rows)
    soc_build.add_text(mod, export, text)


def seal_layers(walk: str, room: str) -> list[str]:
    """The object layers a boss room's seal goes on: the corridor's, where the party comes from
    outside, and the room's, where it stands inside; one when they are the same."""
    return [walk] if room == walk else [walk, room]


def finish_boss_sets(
    export: Path,
    p: Planned,
    fb: soc_bosses.FloorBosses,
    entity: dict[str, Any],
    first_id: int,
) -> soc_bosses.FloorBosses:
    """The floor's orb and seal sets and their gates, numbered after the map's own objects."""
    orb_tpl = soc_bosses.orb_template(export)
    door_tpl = soc_events.locked_door_template(export)
    layers = {lay["name"]: lay for lay in entity["layers"] if "objects" in lay}
    walk = soc_floor.corridor_layer(layers)
    room = soc_floor.LAYER_BOTTOM if soc_floor.LAYER_BOTTOM in layers else walk
    w, h = p.gba["width"], p.gba["height"]
    next_id = first_id
    orbs: dict[
        int, int
    ] = {}  # each orb's placeholder in its boss's scripts -> its entity
    for b in p.bosses:
        if b.number not in fb.script_ids:
            continue
        name = BOSS_SET.format(n=b.number)
        obj = soc_bosses.orb(
            orb_tpl, b, p.dungeon.index, fb.script_ids[b.number], next_id
        )
        orbs[soc_bosses.orb_ref(b.number)] = next_id
        next_id += 1
        fb.sets[name] = soc_events.entity_set(
            name, w, h, {room if b.in_room else walk: [obj]}
        )
        fb.gates.append((b.flag, 0, name))
        if b.seal is not None:
            seal = SEAL_SET.format(n=b.number)
            # Dawn of Souls' boss event puts event 0x23CB on the door (0x2F AddEvData),
            # the barred door's own line, not FF1 PR's for a locked door.
            # It bars the door from inside, where the party stands after the fight: FF1 PR collides
            # an object only with a walker on its own layer, and the party reaches the door from
            # the room on the bottom layer, from the corridor on the corridor's, so the
            # seal is on both
            blockers = {}
            for layer in seal_layers(walk, room):
                blockers[layer] = [
                    soc_events.blocker(
                        door_tpl,
                        *b.seal,
                        barred_key(Barred(b.seal, soc_bosses.SEAL_EVENT)),
                        next_id,
                    )
                ]
                next_id += 1
            fb.sets[seal] = soc_events.entity_set(seal, w, h, blockers)
            fb.gates.append((b.flag, 1, seal))
    # the after-battle scripts hide their boss's orb where it stands
    soc_trial.resolve(fb.scripts, orbs)
    return fb


def trial_kinds(
    trial: dict[str, Any],
    parties: soc_encounters.Builder,
    monsters: dict[int, int],
) -> list[int]:
    """The nine dragon kinds' Dawn of Souls monsters, from the parties their battles use
    (``monsters``: its monster -> the PR's, base monsters by their battle copies)."""
    col = {h: i for i, h in enumerate(parties.header)}
    slots = [f"monster{n}" for n in range(1, soc_encounters.SLOT_COUNT + 1)]
    first = {
        int(r[col["id"]]): next(int(r[col[s]]) for s in slots if int(r[col[s]]))
        for r in parties.rows
        if int(r[col["id"]]) in TRIAL_PARTIES.values()
    }
    gba_of = {pr: gba for gba, pr in monsters.items()}
    return [gba_of[first[TRIAL_PARTIES[f]]] for f in trial["dragon_formations"]]


def trade_items(
    gba_dir: Path, commands: list[dict[str, Any]], config: int
) -> list[dict[str, Any]]:
    """Item commands on the visit's trade list (0, 1) as a configuration's event items."""
    record = _read(gba_dir / "event_items.json")["trade_records"][config]
    pair = (record["event_item_a"], record["event_item_b"])
    return [
        {**c, "list": "event_items", "index": pair[c["index"]]}
        if c.get("list") == "trade" and c.get("index") in (0, 1)
        else c
        for c in commands
    ]


# Lifespring 0x99's dancers come from its start-up script (0x0099): each add_npc places one
# (in its area's block, which Dawn of Souls runs only for the area the party is in: the PR has no
# sprite limit, so all 93 are placed), dancer k talks with event 0x2436 + k, and 0x73 gives a
# slot of the block its box (mode 3 paces a column, 0 circles a rectangle: here both walk inside
# the box, a reduction for the rings)
START_UP_NPC_MAPS = frozenset({0x99})
# 0x99's route (Dawn of Souls' 0xAD: rand & 3 on arrival from the stairs): the warps lead P0 -> P1
# or P2, then -> P3 or P4. The doors lead the route-0 way (P1, then P3); the plugin rolls two bits
# as the stairs are taken (soc_flags.ROUTE_FLAGS: "via P2", "via P4") and sends a door bound for P1
# to P2, or for P3 to P4, when its bit is set
DANCE_MAP = 0x99
ROUTE_FLAGS = soc_flags.ROUTE_FLAGS
ROUTE_SWAPS = (
    ((46, 18), (82, 9)),
    ((113, 9), (148, 9)),
)  # (route-0 arrival, the other)
DANCE_START_FLAG = (
    5  # set on entry by 0xAD for the floor's one start point (soc_npcs.DANCE_FLAGS)
)
ROUTE_PICKS = range(4)  # Dawn of Souls' route: one of its flags 0-3


def route_warp(
    gba: dict[str, Any], event: dict[str, Any], change_map: Any
) -> dict[str, Any] | None:
    """A warp trigger on 0x99 (events 0x2493-0x2495: warp effect, wait, fade, a load_map on the
    floor chosen by the route flags) as FF1 PR's own warp tile, its arrival picked by the route
    flag the plugin rolls (ROUTE_FLAGS, as the doors were). None for other triggers."""
    if gba["id"] != DANCE_MAP or not soc_npcs.only_warps(event):
        return None
    dests = {
        d
        for f in ROUTE_PICKS
        if (d := soc_npcs.event_destination(event, frozenset({f, DANCE_START_FLAG})))
    }
    if not dests or any(d[0] != DANCE_MAP for d in dests):
        return None
    cells = {(x, y) for _, x, y in dests}

    def to(cell: tuple[int, int]) -> tuple[int, int]:
        return change_map({"map": DANCE_MAP, "x": cell[0], "y": cell[1]})

    frames = next((c["frames"] for c in event["commands"] if c["op"] == "delay"), 0)
    if len(cells) == 1:
        return soc_event_kinds.warp_script(to(next(iter(cells))), None, frames)
    for flag, (first, other) in zip(ROUTE_FLAGS, ROUTE_SWAPS):
        if cells == {first, other}:
            return soc_event_kinds.warp_script(to(first), (flag, to(other)), frames)
    raise ValueError(f"0x99 warp {event.get('id')}: arrivals {cells} not a route pair")


def switched_warp(
    p: Planned,
    the_plan: Plan,
    item: dict[str, Any],
    event: int,
    data: dict[str, Any],
    before: tuple[int, int] | None,
) -> dict[str, Any] | None:
    """A warp pad (0x13C9) on a cell whose exit the floor's start-up switches once its boss is
    beaten (0x7F (37,56): ChangeYukaEvent): FF1 PR's warp tile to the first exit, or to the
    switched one once the boss flag is set. None for any other trigger."""
    cell = (item["x"], item["y"])
    if cell not in p.switched or before is None or event != WARP_PAD_EVENT:
        return None
    e = p.switched[cell]
    dest = the_plan.maps[e["to_map"]]
    assert dest.spec is not None
    after = (dest.spec.map_id, dest.point((e["to_x"], e["to_y"])))
    frames = next((c["frames"] for c in data["commands"] if c["op"] == "delay"), 0)
    return soc_event_kinds.warp_script(before, (p.bosses[0].flag, after), frames)


DANCER_EVENT_FIRST = 0x2436
DANCER_SPEED = 4


def start_up_npcs(gba: dict[str, Any]) -> list[dict[str, Any]]:
    """NPCs a floor's start-up script adds (0x99's dancers), as map NPC records."""
    if gba["id"] not in START_UP_NPC_MAPS:
        return []
    out: list[dict[str, Any]] = []
    slots: dict[int, dict[str, Any]] = {}
    for c in gba.get("init_commands", []):
        if c["op"] == "check_flag":
            slots = {}  # the next area's block
        elif c["op"] == "add_npc":
            npc = {
                "x": c["x"],
                "y": c["y"],
                "sprite": c["sprite"],
                # AddNpc's own event and speed (developers' fields EventNo, Speed)
                "event": c.get("event") or DANCER_EVENT_FIRST + len(out),
                "speed": c.get("speed") or DANCER_SPEED,
                "facing": 0,
            }
            slots[c["npc"]] = npc
            out.append(npc)
        elif c["op"] == "unknown_73" and c.get("bytes") and c["bytes"][0] in slots:
            x1, y1, x2, y2 = c["bytes"][2:6]
            slots[c["bytes"][0]]["box"] = (x1, y1, x2, y2)
            slots[c["bytes"][0]]["patrol"] = c["bytes"][1]
        elif (
            c["op"] == "npc_update"
            and c.get("action") == NPC_SET_SPEED
            and c["npc"] in slots
        ):
            slots[c["npc"]]["speed"] = c["value"] & 0xFF  # in AddNpc's place; 0 stands
        elif _wander_box(c) and c["npc"] in slots:
            slots[c["npc"]]["box"] = tuple(c["box"])
        elif c["op"] == soc_event_kinds.POSE_STATE and c.get("bytes"):
            slot, state = c["bytes"][:2]
            if slot in slots and state < len(soc_event_kinds.STATE_FACING):
                slots[slot]["facing"] = state  # 0x99's fourth area: a facing
            elif slot in slots and state in SPIN_STATES:
                slots[slot]["spin"] = SPIN_STATES[state]  # it turns on the spot
    return out


# the dancers' 0x21 states that spin (sprites 0x04-0x09: state 4 turns down, left, up, right,
# 6 game frames a facing; state 5 the other way): FF1 PR's dancer as soc_fieldsprites' spin copy
SPIN_STATES = {4: "spin", 5: "spin_back"}


def _wander_box(c: dict[str, Any]) -> bool:
    """0x30 mode 7: an NPC kept to a box (left, top, right, bottom)."""
    return c["op"] == "npc_update" and c.get("action") == NPC_WANDER_BOX and "box" in c


NPC_SET_SPEED, NPC_WANDER_BOX = 0, 7


def npc_boxes(gba: dict[str, Any]) -> dict[int, tuple[int, int, int, int]]:
    """Map NPC number -> its Dawn of Souls walking box, from a start-up script that boxes the
    map's own NPCs (0x73 patrols with no add_npc: 0x8E's 32 walkers; 0x30 mode 7 wander boxes:
    0xAE, 0xB0, 0xC8). Item 10."""
    commands = gba.get("init_commands", [])
    if any(c["op"] == "add_npc" for c in commands):
        return {}
    boxes = {c["npc"]: tuple(c["box"]) for c in commands if _wander_box(c)}
    boxes.update(
        (c["bytes"][0], tuple(c["bytes"][2:6]))
        for c in commands
        if c["op"] == "unknown_73" and len(c.get("bytes", [])) >= 6
    )
    return boxes


def npc_patrols(gba: dict[str, Any]) -> dict[int, int]:
    """Map NPC number -> its 0x73 patrol (soc_npcs.PATROL_*), for the map's own NPCs."""
    commands = gba.get("init_commands", [])
    if any(c["op"] == "add_npc" for c in commands):
        return {}
    return {
        c["bytes"][0]: c["bytes"][1]
        for c in commands
        if c["op"] == "unknown_73" and len(c.get("bytes", [])) >= 6
    }


def removed_events(gba_dir: Path, gba: dict[str, Any]) -> set[int]:
    """Events whose object some event of the map, or its start-up, removes (remove_trigger)."""
    commands = list(gba.get("init_commands", []))
    for n in gba.get("npcs", []) + gba.get("triggers", []):
        commands += event_commands(gba_dir, n.get("event", 0))
    return {
        c["event"] for c in commands if c["op"] == "remove_trigger" and "event" in c
    }


def floor_battle_party(
    parties: soc_encounters.Builder, gba_map: int, npc: int
) -> int | None:
    """A party of the map's own random battles at its shallowest tier (a different one per NPC,
    by weight): what 0x94's soldiers fight when the plugin does not draw one."""
    key = parties.depth_of.get(gba_map)
    tiers = parties.depth.get(key) if key is not None else None
    if not tiers or not tiers[0]:
        return None
    ranked = sorted(tiers[0], key=lambda pw: (-pw[1], pw[0]))
    return ranked[npc % len(ranked)][0]


SCRIPT_IDS: dict[str, int] = {}  # event script name -> its script table id (this build)
TRIAL_PARTIES: dict[
    int, int
] = {}  # the dragon trial's formation -> PR party (this build)


def add_npcs(
    export: Path,
    gba_dir: Path,
    mod: ModWriter,
    the_plan: Plan,
    parties: soc_encounters.Builder,
    contents: soc_content.Contents | None = None,
    depth_shops: dict[int, list[int]] | None = None,
) -> dict[str, list[str]]:
    """Each map's NPCs and event triggers, their events as scripts, and its shopkeepers.
    Returns what each script left out (empty: translated whole). ``depth_shops`` gets each
    shopkeeper's group that sells by depth -> the groups for B1-10, B11-20 ... (plugin Shops.cs)."""
    if depth_shops is None:
        depth_shops = {}
    import soc_shops

    shops = soc_shops.load(export, gba_dir, contents) if contents is not None else None
    formations = _read(gba_dir / "formations.json")
    enc = _read(gba_dir / "encounters.json")
    slots = {b["battle"]: b["formation"] for b in enc["event_battles"]}
    msgsets = _read(gba_dir / "text" / "msgsets.json")
    trial_data = _read(gba_dir / "dungeons.json").get("dragon_trial")
    import soc_items

    item_names = {
        e["index"]: e["name"]
        for e in _read(gba_dir / "event_items.json")["event_items"]
    }
    item_contents = (
        soc_items.event_item_contents(export, gba_dir, contents)
        if contents is not None
        else {}
    )
    next_script = soc_ids.first("script", "event")
    sets, base_parties = _sets_and_parties(export)
    deals = _read(gba_dir / "dungeons.json").get("npc_deals")
    trade_records = _read(gba_dir / "event_items.json")["trade_records"]
    deal_entries: dict[str, Any] = {}
    rows, text, report = [], {}, {}
    skipped_npcs: set[str] = set()
    SCRIPT_IDS.clear()
    TRIAL_PARTIES.clear()

    def change_map(c: dict[str, Any]) -> tuple[int, int] | None:
        dest = the_plan.maps.get(c["map"])
        if dest is None or dest.spec is None:
            return None
        return (dest.spec.map_id, dest.point((c["x"], c["y"])))

    for g in sorted(the_plan.maps):
        p = the_plan.maps[g]
        if p.spec is None:
            continue
        bosses = {b.event for b in p.bosses}
        statue = STATUE_EVENT_FIRST + p.dungeon.index
        bg = soc_encounters.base_background(export, p.spec.base, sets, base_parties)
        # an NPC's number on its map: its place among the map's NPC records (MsgSet lines)
        found = (
            [("npc", n, i) for i, n in enumerate(p.gba["npcs"])]
            + [("npc", d, None) for d in start_up_npcs(p.gba)]
            + [("trigger", t, None) for t in p.gba["triggers"] if t["kind"] == "event"]
        )
        dealt = soc_deals.default_deal(g, p.gba, deals, trade_records) if deals else {}
        if dealt and g in soc_deals.ROBOT_MAPS:
            # every event a robot can be dealt, built whether or not the default deal uses it
            found += [
                ("script", {"event": e, "x": 0, "y": 0}, None)
                for e in deals["robot_events"]
            ]
        robot_npc = next(
            (
                i
                for i, n in enumerate(p.gba["npcs"])
                if g == soc_deals.ROBOT_TOWN and n["event"] == soc_deals.ROBOT_EVENT
            ),
            None,
        )
        if dealt:
            deal_entries[str(p.spec.map_id)] = soc_deals.map_entry(
                g, p.gba, deals, trade_records, robot_npc
            )
        doors_at = {(d.x, d.y): (d.map_id, d.point_id) for d in ways_out(p, the_plan)}
        keepers = set()
        for rec in p.gba.get("shops", []) if shops is not None else []:
            # a shop record on the counter: the vendor stands behind it (0x7C)
            vendor = next(
                (
                    n
                    for n in p.gba["npcs"]
                    if (n["x"], n["y"]) == (rec["x"], rec["y"] - 1)
                ),
                None,
            )
            group = shops.group(soc_shops.record_shop(rec["shop"]))
            if rec["shop"] == soc_shops.UNSET_SHOP and group is not None:
                by_depth = soc_shops.depth_groups(shops)
                if by_depth is not None:
                    depth_shops[group] = by_depth
            if vendor is None or group is None:
                report[f"{gba_name(g)} shop {rec['shop']}"] = ["not built (no vendor)"]
                continue
            keepers.add((vendor["x"], vendor["y"]))
            asset = soc_npcs.pr_sprite(vendor.get("sprite", -1))
            p.things.append(shopkeeper(vendor, asset, group, (rec["x"], rec["y"]), ""))
        trial = trial_data if g == soc_trial.TRIAL_MAP else None
        beavers = (
            [
                i
                for i, n in enumerate(p.gba["npcs"])
                if n["event"] == soc_beavers.BEAVER_EVENT
            ]
            if g == soc_beavers.BEAVER_MAP
            else None
        )
        # a beaver in a room stays shown and wanders there: its gone flag only says "in a room"
        removed = removed_events(gba_dir, p.gba)
        boxes = npc_boxes(p.gba)
        patrols = npc_patrols(p.gba)
        # a dealt floor's start-up that redraws the NPC holding an event once a flag is set
        changes = (
            soc_npcs.sprite_changes(p.gba.get("init_commands", [])) if dealt else {}
        )
        p.reveals = [
            (f"sc_soc_ev_{ev:04x}_{g:02x}", flag) for ev, (flag, _) in changes.items()
        ]
        trick_asset = next(
            (
                soc_npcs.pr_sprite(s)
                for _, s in changes.values()
                if soc_npcs.pr_sprite(s)
            ),
            None,
        )
        for kind, item, npc_no in found:
            event = item["event"]
            stub = None
            if kind == "npc" and not event and npc_no in dealt:
                event = dealt[
                    npc_no
                ]  # the floor deals it an event each visit (Deals.cs)
                item = {**item, "event": event}
                stub = soc_deals.stub_name(g, npc_no)
                if trick_asset is not None:
                    p.reveal_slots[npc_no] = soc_deals.placeholder(stub)
            elif kind == "npc" and npc_no is not None and npc_no == robot_npc:
                stub = soc_deals.stub_name(
                    g, npc_no
                )  # his checks name the visit's parts
            if event in bosses or event == statue:
                continue
            if kind == "trigger" and item.get("type") == "object" and event in removed:
                # an object an event removes (a lock, a door): a blocker with its line, until then
                key = f"MSG_SOC_EV_{event:04X}_LOCK"
                lock_text = next(
                    (
                        c["string"]
                        for c in event_commands(gba_dir, event)
                        if c["op"] == "load_text"
                    ),
                    "",
                )
                text[key] = soc_events.pr_text(lock_text)
                p.things.append(
                    soc_npcs.Thing(
                        soc_events.OBJ_EVENT,
                        item["x"],
                        item["y"],
                        0,
                        "",
                        bool(item.get("in_room")),
                        0,
                        message=key,
                        ref=soc_trial.event_ref(event),
                    )
                )
                continue
            if kind == "npc" and (item["x"], item["y"]) in keepers:
                continue
            next_trigger = None
            if kind == "trigger" and event in DOOR_OWNERS:
                next_trigger = doors_at.get((item["x"], item["y"]))
            if event in LEFT_OUT_EVENTS:
                report[f"{gba_name(g)} {kind} {event}"] = [LEFT_OUT_EVENTS[event]]
                continue
            path = gba_dir / "events" / f"{event:x}.json"
            asset = soc_npcs.pr_sprite(item.get("sprite", -1), gba_map=g)
            if item.get("spin"):
                asset = soc_spins.SPINS.get((asset, item["spin"]), asset)
            if kind == "npc" and not event and asset:
                # a figure with no event (an inn's keeper behind the counter, an idle robot):
                # Dawn of Souls draws it and it blocks; talking to it does nothing
                p.things.append(
                    soc_npcs.Thing(
                        soc_npcs.OBJ_NPC,
                        item["x"],
                        item["y"],
                        asset,
                        "",
                        bool(item.get("in_room")),
                        soc_npcs.FACING.get(item.get("facing", 0), 0),
                        item.get("speed", 0),
                        area=item.get("box") or boxes.get(npc_no),
                        patrol=item.get("patrol", patrols.get(npc_no)),
                    )
                )
                continue
            as_object = (
                kind == "npc" and asset == 0 and item.get("sprite") in CHEST_SPRITES
            )
            if not event or (kind == "npc" and asset == 0 and not as_object):
                report[f"{gba_name(g)} {kind} {event}"] = [
                    "not built (no event or PR sprite)"
                ]
                continue
            name = f"sc_soc_ev_{event:04x}_{g:02x}"
            if next_trigger is not None:  # one script per cell: each leads its own way
                name += f"_{item['x']}_{item['y']}"
            data = _read(path)
            shop = (
                soc_shops.shop_of_event(data["commands"], npc_no, shops.gba)
                if shops is not None and kind == "npc"
                else None
            )
            if shop is not None:
                group = shops.group(shop)
                greeting = next(
                    (c for c in data["commands"] if c["op"] == "load_text"), None
                )
                key = ""
                if greeting is not None:
                    key = f"MSG_SOC_SHOP_{event:04X}"
                    text[key] = soc_events.pr_text(greeting["string"])
                if group is not None:
                    p.things.append(shopkeeper(item, asset, group, None, key))
                continue
            own_line = npc_no is not None and any(
                c["op"] in soc_npcs.MSGSET_OPS for c in data["commands"]
            )
            dragon = (
                trial is not None
                and kind == "npc"
                and npc_no is not None
                and npc_no < soc_trial.DRAGONS
            )
            gone = kind == "npc" and any(
                c["op"]
                in (soc_trial.GONE, soc_trial.SLOT_FILLED, soc_trial.FLOOR_BATTLE)
                for c in data["commands"]
            )
            stays_gone = kind == "npc" and soc_npcs.leaves_for_good(
                data["commands"], p.gba.get("init_commands", []), event
            )
            gone = gone or stays_gone
            floor_party = None
            if kind == "npc" and any(
                c["op"] == soc_trial.FLOOR_BATTLE for c in data["commands"]
            ):
                floor_party = floor_battle_party(parties, g, npc_no)
            walks = kind == "npc" and item.get("walk_end") is not None
            gone = gone or walks
            if walks:
                p.walked_npcs.append(npc_no)
            if gone:
                p.gone_npcs.append(npc_no)
            if (
                own_line or dragon or gone
            ):  # one script per NPC: its own line, battle, flag
                name += f"_n{npc_no:02d}"
            variants = [(name, data, npc_no)]
            if (
                stub is not None
                and g in soc_deals.SHUFFLED_MAPS
                and any(soc_event_kinds.is_balloon(c) for c in data["commands"])
            ):
                # the event puts a balloon over its own NPC: a copy for each NPC it may be dealt
                # to, which Deals.cs answers (deals.json "per_npc")
                PER_NPC_DEALT.add(name)
                variants += [
                    (soc_deals.per_npc_name(name, n), data, n)
                    for n in soc_deals.dealt_npcs(g, p.gba)
                ]
            if g in soc_deals.ROBOT_MAPS and event in soc_deals.PARTS_EVENTS:
                # one script per configuration: each names its two parts
                variants = [
                    (
                        soc_deals.script_name(event, g, k),
                        {**data, "commands": trade_items(gba_dir, data["commands"], k)},
                        npc_no,
                    )
                    for k in range(min(soc_deals.CONFIGS, len(trade_records)))
                ]
            for name, data, npc_of in variants:
                if name not in p.thing_scripts:
                    outside = soc_inns.outside_of(data["commands"], change_map)
                    own = (
                        soc_inns.event_lines(event, data["commands"])
                        if event in soc_inns.INN_EVENTS | soc_inns.CHAPEL_EVENTS
                        else soc_inns.Lines({}, {})
                    )
                    if event in soc_inns.INN_EVENTS and outside is not None:
                        inn, cues = soc_inns.inn_script(
                            outside,
                            own.keys,
                            soc_inns.bed_walk(data["commands"]),
                            data,
                        )
                        tr = soc_npcs.Translated(scripts={name: inn}, text=own.text)
                        if cues:
                            PUPPET_DRIFTS[str(p.spec.map_id)] = cues
                    elif (warp := route_warp(p.gba, data, change_map)) is not None or (
                        kind == "trigger"
                        and (
                            warp := switched_warp(
                                p, the_plan, item, event, data, next_trigger
                            )
                        )
                        is not None
                    ):
                        tr = soc_npcs.Translated(scripts={name: warp})
                    elif event in soc_inns.CHAPEL_EVENTS:
                        tr = soc_npcs.Translated(
                            scripts={name: soc_inns.chapel_script(export, own.keys)},
                            text=own.text,
                        )
                    else:
                        tr = soc_npcs.translate(
                            event,
                            soc_stairs.set_at_reveal(
                                soc_stairs.set_at_reveal(
                                    data["commands"], p.task_flags
                                ),
                                [changes[event][0]] if event in changes else [],
                                soc_stairs.SPRITE_CHANGES,
                            ),
                            name,
                            change_map,
                            slots,
                            data.get("offset"),
                            next_trigger,
                            npc_of if own_line else None,
                            msgsets,
                            trial,
                            npc_of if kind == "npc" else None,
                            floor_party,
                            g in soc_trial.TOYTOWN_MAPS,
                            item_contents,
                            beavers,
                            walker=walks,
                            roams=kind == "npc" and bool(item.get("walks_free")),
                            chest=soc_flags.EVENT_CHEST_FLAGS[g] if as_object else 0,
                            item_names=item_names,
                            switched=frozenset(
                                soc_poses.switched_npcs(p.gba, soc_npcs.flag_of)
                            ),
                            npc_facing=soc_event_kinds.STATE_FACING[
                                item.get("facing", 0)
                                % len(soc_event_kinds.STATE_FACING)
                            ]
                            if kind == "npc"
                            else None,
                            stays_gone=stays_gone,
                        )
                        if dragon:
                            soc_trial.finish_dragon(tr, npc_no, soc_npcs.STAGE_2_FLAG)
                        if len(variants) > 1:
                            # each configuration's lines name its own parts: keys of its own
                            tr = soc_deals.retagged(
                                tr, event, soc_deals.variant_tag(name)
                            )
                    bgs = event_backgrounds(gba_dir, event)
                    if dragon:  # 0x8C's battles: the Earth Cave
                        bgs = {f: soc_trial.TRIAL_BACKGROUND for f, _ in tr.battles}
                    party_of = {
                        f: parties.party(
                            formations[f],
                            soc_encounters.pr_background(bgs.get(f), bg),
                            soc_bosses.boss_bgm(f),
                        )
                        for f, _ in tr.battles
                    }
                    if dragon:
                        TRIAL_PARTIES.update({f: i for f, i in party_of.items() if i})
                    marks = {
                        f: mark
                        for f, _ in tr.battles
                        if not dragon
                        and (
                            mark := parties.draw(
                                formations[f],
                                soc_encounters.pr_background(bgs.get(f), bg),
                                soc_bosses.boss_bgm(f),
                            )
                        )
                    }
                    soc_npcs.set_parties(
                        tr, {f: i for f, i in party_of.items() if i}, marks
                    )
                    if kind == "npc" and not soc_npcs.does_something(tr):
                        # an NPC whose event the mod cannot play would only stand in the way
                        report[name] = [
                            *tr.skipped,
                            "NPC not built: its event does nothing here",
                        ]
                        skipped_npcs.add(name)
                        continue
                    p.thing_scripts.update(tr.scripts)
                    p.drifts.update(tr.drifts)
                    text.update(tr.text)
                    report[name] = tr.skipped
                    rows.append([str(next_script), name])
                    SCRIPT_IDS[name] = next_script
                    next_script += 1
            if name in skipped_npcs or kind == "script":
                continue
            if stub is not None:
                # the NPC runs its stub, which hands over to the visit's dealt script
                if stub not in p.thing_scripts:
                    p.thing_scripts[stub] = soc_deals.stub_script(stub)
                    rows.append([str(next_script), stub])
                    SCRIPT_IDS[stub] = next_script
                    next_script += 1
                name = stub
            if as_object:
                # drawn as a chest on Dawn of Souls: a chest of FF1 PR's that runs the event
                p.chest_art.append((item["x"], item["y"]))
                p.things.append(
                    soc_npcs.Thing(
                        soc_events.OBJ_EVENT,
                        item["x"],
                        item["y"],
                        0,
                        name,
                        bool(item.get("in_room")),
                        0,
                        event=event,
                        ref=soc_trial.npc_ref(npc_no),
                        chest_flag=soc_flags.EVENT_CHEST_FLAGS[g],
                    )
                )
                continue
            if kind == "trigger" and item.get("type") == "object":
                # a solid object examined to run its event (the inn's and chapel's counters):
                # an invisible object the party bumps and talks to, as Dawn of Souls' type 4
                p.things.append(
                    soc_npcs.Thing(
                        soc_events.OBJ_EVENT,
                        item["x"],
                        item["y"],
                        0,
                        name,
                        bool(item.get("in_room")),
                        0,
                        event=event,
                        ref=soc_trial.event_ref(event),
                    )
                )
                continue
            p.things.append(
                soc_npcs.Thing(
                    soc_npcs.OBJ_NPC if kind == "npc" else soc_npcs.OBJ_REGION,
                    item["x"],
                    item["y"],
                    asset,
                    name,
                    bool(item.get("in_room")),
                    soc_npcs.FACING.get(item.get("facing", 0), 0),
                    item.get("speed", 0),
                    event=event,
                    area=item.get("box") or boxes.get(npc_no),
                    patrol=item.get("patrol", patrols.get(npc_no)),
                    walk_end=item.get("walk_end"),
                    walk_end_direction=soc_npcs.FACING.get(
                        item.get("walk_end_facing", item.get("facing", 0)), 0
                    ),
                    twin_asset=trick_asset
                    if kind == "npc" and npc_no in p.reveal_slots
                    else None,
                    ref=soc_trial.npc_ref(npc_no)
                    if kind == "npc" and npc_no is not None
                    else None,
                )
            )
    for entry in deal_entries.values():
        per_npc = sorted(n for n in PER_NPC_DEALT if n in entry.get("scripts", []))
        if per_npc:
            entry["per_npc"] = per_npc
    if deal_entries:
        mod.extra_files[soc_deals.DEALS_FILE] = json.dumps(
            {"maps": deal_entries, "configs": soc_deals.CONFIGS}, indent=1
        )
    if TRIAL_PARTIES and trial_data is not None:
        text.update(soc_trial.texts(trial_data))
    beaver_task = _read(gba_dir / "dungeons.json").get("beaver_task")
    beaver_map = the_plan.maps.get(soc_beavers.BEAVER_MAP)
    if beaver_task and beaver_map is not None and beaver_map.spec is not None:
        text.update(soc_beavers.texts(beaver_task))
    soc_build.add_rows(mod, export, "script", rows)
    soc_build.add_text(mod, export, text)
    if shops is not None:
        shops.write(export, mod)
        if shops.missing:
            raise ValueError("; ".join(shops.missing))
        # the inns' and chapel's 1000 gil, after the shops' products
        soc_build.add_rows(
            mod, export, "product", soc_inns.price_rows(shops.next_product)
        )
    return report


def shopkeeper(
    npc: dict[str, Any],
    asset: int,
    group: int,
    relay: tuple[int, int] | None,
    greeting: str,
) -> soc_npcs.Thing:
    """A GBA NPC as a PR shopkeeper selling ``group``."""
    return soc_npcs.Thing(
        soc_npcs.OBJ_SHOP,
        npc["x"],
        npc["y"],
        asset,
        "",
        bool(npc.get("in_room")),
        soc_npcs.FACING.get(npc.get("facing", 0), 0),
        product_group=group,
        relay=relay,
        message=greeting,
    )


SHOP_RELAY_FIRST_ID = 400  # relays' object ids (links), past move areas' (200 and up)


def switched_checks(gba: dict[str, Any]) -> list[soc_trial.Check]:
    """A held pose behind one flag (``soc_poses.switched_poses``): its posed copy shown only
    while the flag has the posing value, its own (walking) copy only while it has not."""
    out: list[soc_trial.Check] = []
    for n, sw in soc_poses.switched_npcs(gba, soc_npcs.flag_of).items():
        flag = soc_npcs.flag_of({"bank": sw.bank, "flag": sw.flag})
        ref = soc_trial.npc_ref(n)
        out += [
            (flag, sw.value, [ref]),
            (flag, 1 - sw.value, [soc_trial.twin_ref(ref)]),
        ]
    return out


def add_things(
    export: Path,
    p: Planned,
    entity: dict[str, Any],
    rooms: frozenset[tuple[int, int]] | set[tuple[int, int]] = frozenset(),
) -> None:
    """The map's NPCs and event regions, on its object layers: a thing on a cell the party walks
    on the room layer (`rooms`, the doors' cells included) goes there, as the door beside it."""
    npc_tpl = soc_npcs.npc_template(export)
    region_tpl = soc_npcs.region_template(export)
    layers = {lay["name"]: lay for lay in entity["layers"] if "objects" in lay}
    walk = soc_floor.corridor_layer(layers)
    room = soc_floor.LAYER_BOTTOM if soc_floor.LAYER_BOTTOM in layers else walk
    area_tpl = soc_npcs.move_area_template(export)
    # nobody's walk is boxed in unless Dawn of Souls boxes it: walls and doors keep it in
    whole_map = (0, 0, p.gba["width"] - 1, p.gba["height"] - 1)
    area_id = soc_npcs.MOVE_AREA_FIRST_ID
    next_id = soc_floor._Placer(entity).next_id
    relay_id = SHOP_RELAY_FIRST_ID
    shop_tpl = relay_tpl = lock_tpl = None
    events_on_map = Counter(t.event for t in p.things if t.event)
    room_doors = {(d["x"], d["y"]) for d in p.gba.get("doors", [])}
    for t in p.things:
        if t.chest_flag:
            cave = soc_tilesets.res(export, soc_stairs.SOURCE_GROUP)
            lid, box = soc_floor.event_chest(
                _read(next(cave.glob("*/entity_default.json"))),
                (t.x, t.y),
                next_id,
                t.chest_flag,
                SCRIPT_IDS[t.script],
            )
            if t.ref is not None:
                p.entity_refs[t.ref] = next_id + 1  # the chest, after its lid
            next_id += 2
            in_room = t.in_room or (t.x, t.y) in rooms
            layers[room if in_room else walk]["objects"] += [lid, box]
            continue
        if t.kind == soc_events.OBJ_EVENT:
            if lock_tpl is None:
                lock_tpl = soc_events.locked_door_template(export)
            if t.ref is not None:
                p.entity_refs[t.ref] = next_id
            if t.event and events_on_map[t.event] == 1:
                p.entity_refs[soc_trial.event_ref(t.event)] = next_id
            in_room = t.in_room or (t.x, t.y) in rooms
            on = [room if in_room else walk]
            if (t.x, t.y) in room_doors and room != walk:
                # a room door: the party reaches it on one layer and passes on the other
                on = [room, walk]
            for n, layer in enumerate(on):
                if n and t.ref is not None:
                    p.entity_refs[soc_trial.twin_ref(t.ref)] = next_id
                if n and t.event and events_on_map[t.event] == 1:
                    p.entity_refs[soc_trial.twin_ref(soc_trial.event_ref(t.event))] = (
                        next_id
                    )
                if t.ref is not None and CLEAR_OBJECT:
                    # an event removes it live: an invisible NPC (puppets hide NPCs; a locked-door
                    # object's puppet never finishes)
                    obj = soc_npcs.place(
                        npc_tpl,
                        t.x,
                        t.y,
                        next_id,
                        {
                            "asset_id": CLEAR_OBJECT[0],
                            "message_key": t.message or "",
                            "script_id": SCRIPT_IDS.get(t.script, 0) if t.script else 0,
                            # a door's own line when bumped or talked to: the talk action, as
                            # the locked-door object has (the NPC template's runs a script)
                            "action_id": NPC_RUN_SCRIPT if t.script else NPC_TALK,
                            "direction": 0,
                            "move_type": 0,
                            "move_step": 0,
                        },
                        "SocClearLock",
                    )
                else:
                    obj = soc_events.blocker(lock_tpl, t.x, t.y, t.message, next_id)
                    for prop in obj["properties"]:
                        if prop["name"] == "script_id" and t.script:
                            prop["value"] = SCRIPT_IDS.get(t.script, 0)
                next_id += 1
                layers[layer]["objects"].append(obj)
            continue
        values: dict[str, Any] = {"script_id": SCRIPT_IDS.get(t.script, 0)}
        if t.kind == soc_npcs.OBJ_SHOP:
            import soc_shops

            if shop_tpl is None:
                shop_tpl, relay_tpl = soc_shops.templates(export)
            values.update(
                asset_id=t.asset,
                direction=t.direction,
                product_group_id=t.product_group,
                link_object_id=0,
            )
            if t.message:
                values["message_key"] = t.message
            if t.relay is not None:
                rx, ry = t.relay
                values["link_object_id"] = relay_id
                relay = soc_npcs.place(
                    relay_tpl,
                    rx,
                    ry,
                    next_id,
                    {"object_id": relay_id},
                    "RelayInteraction",
                )
                next_id += 1
                relay_id += 1
                in_room = t.in_room or (rx, ry) in rooms
                layers[room if in_room else walk]["objects"].append(relay)
            obj = soc_npcs.place(shop_tpl, t.x, t.y, next_id, values, "SocShop")
            next_id += 1
            in_room = t.in_room or (t.x, t.y) in rooms
            layers[room if in_room else walk]["objects"].append(obj)
            continue
        if t.kind == soc_npcs.OBJ_NPC:
            values.update(soc_npcs.npc_values(t))
            if t.speed:
                values.update(soc_npcs.wander(t.speed), link_object_id=area_id)
                if t.patrol is not None and t.area and soc_npcs.ROUTE_PATROLS:
                    values.update(move_type=soc_npcs.MOVE_ROUTE)
                    area = soc_npcs.patrol_route(
                        area_tpl, next_id, area_id, t.patrol, t.area
                    )
                else:
                    area = soc_npcs.move_area(
                        area_tpl, t.x, t.y, next_id, area_id, t.area or whole_map
                    )
                next_id += 1
                area_id += 1
                layers[room if t.in_room else walk]["objects"].append(area)
            else:
                values.update(move_type=0, move_step=0)
            tpl = npc_tpl
        else:
            tpl = region_tpl
        if t.ref is not None:
            p.entity_refs[t.ref] = next_id
        if t.event and events_on_map[t.event] == 1:
            p.entity_refs[soc_trial.event_ref(t.event)] = (
                next_id  # remove_trigger names it so
            )
        if t.kind == soc_npcs.OBJ_NPC and t.speed:
            floor = WALKERS.setdefault(
                str(p.spec.map_id),
                {"npcs": {}, "closed": soc_npcs.closed_cells(p.gba)}
                | (
                    {"shut": soc_npcs.shut_cells(p.gba)}
                    if soc_world.is_world_floor(p.gba)
                    else {}
                ),
            )
            floor["npcs"][str(next_id)] = soc_npcs.walk_pace(t.speed)
        obj = soc_npcs.place(tpl, t.x, t.y, next_id, values, f"Soc{t.script}")
        next_id += 1
        in_room = t.in_room or (t.x, t.y) in rooms
        layers[room if in_room else walk]["objects"].append(obj)
        if t.twin_asset is not None and t.ref is not None:
            # its look once revealed, on its cell (shown and hidden by the plugin, Reveals.cs)
            p.entity_refs[soc_trial.twin_ref(t.ref)] = next_id
            if t.speed:
                floor["npcs"][str(next_id)] = soc_npcs.walk_pace(t.speed)
            twin = soc_npcs.place(
                tpl,
                t.x,
                t.y,
                next_id,
                {**values, "asset_id": t.twin_asset},
                f"Soc{t.script}",
            )
            next_id += 1
            layers[room if in_room else walk]["objects"].append(twin)
        if t.walk_end is not None and t.ref is not None:
            # its copy where its walk ends (hidden on load until the walk is done)
            p.entity_refs[soc_trial.twin_ref(t.ref)] = next_id
            ex, ey = t.walk_end
            twin = soc_npcs.place(
                tpl,
                ex,
                ey,
                next_id,
                {**values, "direction": t.walk_end_direction or t.direction},
                f"Soc{t.script}",
            )
            next_id += 1
            layers[room if t.in_room else walk]["objects"].append(twin)
    if p.gba_id == soc_beavers.BEAVER_MAP:
        # the beavers' two rooms as move areas: the plugin gives a beaver led in its room's
        assert area_id < min(soc_beavers.ROOM_AREA_IDS.values()), "room areas clash"
        for side, object_id in soc_beavers.ROOM_AREA_IDS.items():
            box = soc_beavers.ROOM_BOXES[side]
            layers[walk]["objects"].append(
                soc_npcs.move_area(area_tpl, box[0], box[1], next_id, object_id, box)
            )
            next_id += 1
    if soc_event_kinds.uses_warp_effect(p.thing_scripts):
        # FF1 PR's warp effect entity, off the map until a warp puts it on the leader
        p.entity_refs[soc_event_kinds.WARP_EFFECT_REF] = next_id
        layers[walk]["objects"].append(
            soc_event_kinds.warp_effect_object(
                export,
                next_id,
                over_people=soc_fiends.scene_name(p.gba_id) in p.thing_scripts,
            )
        )
        next_id += 1
    balloon = soc_npcs.pr_sprite(soc_event_kinds.BALLOON_SPRITE)
    if balloon and soc_event_kinds.uses_ref(
        p.thing_scripts, soc_event_kinds.BALLOON_REF
    ):
        # Dawn of Souls' "!" balloon, off the map until an event puts it over its NPC
        p.entity_refs[soc_event_kinds.BALLOON_REF] = next_id
        layers[walk]["objects"].append(
            soc_npcs.place(
                npc_tpl,
                *soc_event_kinds.OFF_MAP_CELL,
                next_id,
                {
                    "asset_id": balloon,
                    "move_type": 0,
                    "move_step": 0,
                    "message_key": "",
                },
                "SocBalloon",
            )
        )
        OFFSETS.setdefault(str(p.spec.map_id), {})[str(next_id)] = (
            soc_event_kinds.balloon_offset({"bytes": soc_event_kinds.BALLOON_BYTES})
        )
        next_id += 1
    for ref, path in sorted(p.drifts.items()):
        drifting = soc_npcs.pr_sprite(soc_event_kinds.DRIFT_SPRITES_BY_REF[ref])
        if not drifting or not soc_event_kinds.uses_ref(p.thing_scripts, ref):
            continue
        # an added Dawn of Souls sprite (the giant's ruby), off the map until its event puts it
        # on the leader; the plugin moves it by pixels along its path
        p.entity_refs[ref] = next_id
        layers[walk]["objects"].append(
            soc_npcs.place(
                npc_tpl,
                *soc_event_kinds.OFF_MAP_CELL,
                next_id,
                {
                    "asset_id": drifting,
                    "move_type": 0,
                    "move_step": 0,
                    "message_key": "",
                },
                "SocDrift",
            )
        )
        DRIFTS.setdefault(str(p.spec.map_id), {})[str(next_id)] = path
        OFFSETS.setdefault(str(p.spec.map_id), {})[str(next_id)] = (
            soc_event_kinds.DRIFT_OFFSET
        )
        next_id += 1
    import soc_fieldsprites

    looping = soc_fieldsprites.looping_objects(layers.values(), soc_npcs.FIELD_SPRITES)
    if looping:
        LOOPS[str(p.spec.map_id)] = looping
    missing = soc_trial.resolve(p.thing_scripts, p.entity_refs)
    if missing:
        log.info(
            "map %02x: scripts show or hide things not built: %s", p.gba_id, missing
        )


WIPEOUT_FILE = "wipeout.json"  # read by the plugin (plugins/SoulOfChaos/WipeOut.cs)
WORLD_ARRIVAL_POINT = 1  # an entrance's point the world map's door leads to


def wipeout_table(the_plan: Plan) -> dict[str, list[int]]:
    """PR map id -> [entrance map id, arrival point] for every built map past the entrances:
    where a wipe-out sends the party (Dawn of Souls revives it on its dungeon's entrance, one step
    below the stairs: ROM 0x218828)."""
    out = {}
    for g, p in sorted(the_plan.maps.items()):
        entrance = the_plan.maps[the_plan.sequence[p.dungeon.index][0]]
        if p.spec is None or g == entrance.gba_id or entrance.spec is None:
            continue
        point = the_plan.wipeout_points.get(p.dungeon.index, WORLD_ARRIVAL_POINT)
        out[str(p.spec.map_id)] = [entrance.spec.map_id, point]
    return out


def write_wipeout_table(mod: ModWriter, the_plan: Plan) -> None:
    mod.extra_files[WIPEOUT_FILE] = json.dumps(wipeout_table(the_plan), indent=1)
    mod.extra_files[AFTER_BATTLE_FILE] = json.dumps(
        {"scripts": after_battle_scripts(the_plan)}, indent=1
    )


AFTER_BATTLE_FILE = "afterbattle.json"


def after_battle_scripts(the_plan: Plan) -> list[str]:
    """Every script a translated event's battle runs after it (the name its Encount gives): a
    battle lost must not run it (the plugin's wipe-out part), or losing to Gilgamesh would count
    as beating him (seen 2026-11-29). Taken from the Encounts, so the dragon trial's own
    after-battle parts are caught too."""
    out = set()
    for p in the_plan.maps.values():
        for script in p.thing_scripts.values():
            for m in script.get("Mnemonics") or []:
                if m["mnemonic"] == ENCOUNT:
                    after = (m["operands"].get("sValues") or [""])[0]
                    if after:
                        out.add(after)
    return sorted(out)


ENCOUNT = "Encount"
