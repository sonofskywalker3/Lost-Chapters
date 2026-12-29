"""A test-harness script that walks a Soul of Chaos dungeon from the world map to its last floor.

The route on each floor runs from the arrival point to the stairs on the GBA floor's own grid
(``soc_route``), keeping out of rooms where it can (a room's door stops a ``step``). After each
map change the script reads ``field`` (map id and position) and takes a screenshot, so a run's
log says which floors were reached.

    uv run python scripts/soc_check.py games/ff1-gba hellfire --shots <dir> > steps.txt
    uv run python scripts/harness.py run --graphics --saveset Check --script steps.txt
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable
from pathlib import Path

import soc_bosses
import soc_dungeon
import soc_flags
import soc_floor
import soc_npcs
import soc_route
import soc_tilesets
import soc_trial

log = logging.getLogger("soc_check")

# Load the Check set's File 1 at the title: the menu opens on Load Game,
# the save list on File 1, and the prompt that asks whether to load it starts on No
LOAD_FILE_1 = (
    r"until scenes.\[Title 180",
    "waitsec 3",
    "press action",
    "waitsec 1",
    "press action",
    "waitsec 1",
    "press action",
    "waitsec 1",
    "press left",
    "press action",
    "waitsec 8",
    "waitsec 2",
    "encounters off",
)
MAP_CHANGE_WAIT_S = 3


def built(p: soc_dungeon.Planned) -> bool:
    return p.gba_id not in soc_dungeon.LEFT_OUT


def _built_exact(p: soc_dungeon.Planned) -> bool:
    return soc_dungeon.tileset_of(p.gba) in soc_tilesets.SOURCES


BLOCKED_ALL = 15
# GBA map -> cells of NPCs the builder leaves out (filled by script() from the events)
INERT: dict[int, set[tuple[int, int]]] = {}
# GBA map -> trigger cell -> where its event moves the party on the same map (filled by script())
EVENT_WARPS: dict[int, dict[tuple[int, int], tuple[int, int]]] = {}
STATUE_FIRST = 9205  # soc_dungeon.STATUE_EVENT_FIRST
# GBA collision bits (maps/README.json): an edge that cannot be crossed, by side
EDGE_BITS = {"right": (1, 2), "left": (2, 1), "down": (4, 8), "up": (8, 4)}


def crosses_edge(
    coll: dict[tuple[int, int], int], a: tuple[int, int], b: tuple[int, int], move: str
) -> bool:
    """Whether moving from a to b crosses an edge either cell blocks."""
    mine, theirs = EDGE_BITS[move]
    return bool(coll.get(a, 0) & mine or coll.get(b, 0) & theirs)


DOOR_WAIT_S = 2  # a room door's opening animation
TELEPORT_WAIT_S = 3


def floor_route(
    gba: dict,
    start: tuple[int, int],
    goal: tuple[int, int],
    freed: frozenset[tuple[int, int]] = frozenset(),
) -> list[str] | None:
    """Commands from ``start`` to ``goal``: walking (out of rooms where it can), through room
    doors (each its own step, then a wait while it opens) and across the map's exits to itself
    (a boss room's altar to the hub)."""
    w = gba["width"]
    outside = 0 if gba.get("map_type", 1) == 1 else None
    coll = {(i % w, i // w): c for i, c in enumerate(gba["collision"])}
    statues = range(STATUE_FIRST, STATUE_FIRST + 4)  # gone once the run opens the lock
    standing = (
        {
            (n["x"], n["y"])
            for n in [*gba.get("npcs", []), *soc_dungeon.start_up_npcs(gba)]
            if n["event"] not in statues and not n.get("speed")  # walkers move aside
        }
        - freed
        - {goal}
    ) | {
        tuple(n["walk_end"])  # a walker's copy stands where its walk ends
        for n in gba.get("npcs", [])
        if n.get("walk_end") is not None
    }
    floor_zero = soc_floor.floor_zero(gba)  # tile 0 the builder draws as floor
    open_cells = {
        cell
        for cell, c in coll.items()
        if c != BLOCKED_ALL
        and (gba["tiles"][cell[1] * w + cell[0]] != outside or cell in floor_zero)
    } - standing
    rooms = {(i % w, i // w) for i, r in enumerate(gba.get("room", [])) if r}
    doors = {(d["x"], d["y"]) for d in gba.get("doors", [])}
    warps = {
        (e["x"], e["y"]): (e["to_x"], e["to_y"])
        for e in gba["exits"]
        if e["to_map"] == gba["id"]
    } | EVENT_WARPS.get(gba["id"], {})
    # out of rooms and clear of NPCs if it can; then through rooms; then past NPCs too
    # past NPCs only where the builder leaves them out (their events do nothing it can play)
    passable = open_cells | (standing & set(INERT.get(gba["id"], ())))
    for cells in (open_cells - rooms, open_cells, passable):
        moves = _route(cells | doors, warps, start, goal, coll)
        if moves is not None:
            return _commands(moves, doors)
    return None


def _route(
    cells: set[tuple[int, int]],
    warps: dict[tuple[int, int], tuple[int, int]],
    start: tuple[int, int],
    goal: tuple[int, int],
    coll: dict[tuple[int, int], int] | None = None,
) -> list[tuple[str, tuple[int, int]]] | None:
    """Moves as (direction or "warp", the cell reached), shortest first."""
    import collections

    prev: dict[tuple[int, int], tuple[tuple[int, int], str] | None] = {start: None}
    queue = collections.deque([start])
    while queue:
        cell = queue.popleft()
        if cell == goal:
            out = []
            while prev[cell] is not None:
                before, move = prev[cell]  # type: ignore[misc]
                out.append((move, cell))
                cell = before
            return out[::-1]
        if cell in warps and cell != start:
            nxt = warps[cell]
            if nxt not in prev:
                prev[nxt] = (cell, "warp")
                queue.append(nxt)
            continue
        for name, (dx, dy) in soc_route.MOVES.items():
            nxt = (cell[0] + dx, cell[1] + dy)
            if coll is not None and crosses_edge(coll, cell, nxt, name):
                continue
            if nxt not in prev and (nxt in cells or nxt in warps or nxt == goal):
                prev[nxt] = (cell, name)
                queue.append(nxt)
    return None


def _commands(
    moves: list[tuple[str, tuple[int, int]]], doors: set[tuple[int, int]]
) -> list[str]:
    out: list[str] = []
    run: list[str] = []

    def flush() -> None:
        out.extend(soc_route.as_steps(run))
        run.clear()

    for move, cell in moves:
        if move == "warp":
            flush()
            out.append(f"waitsec {TELEPORT_WAIT_S}")
        elif cell in doors:
            flush()
            # the door's opening stops the first step; the second goes through
            out += [f"step {move} 1", f"waitsec {DOOR_WAIT_S}", f"step {move} 1"]
        else:
            run.append(move)
    flush()
    return out


def inert_npcs(gba_dir: Path, gba: dict) -> set[tuple[int, int]]:
    """Cells of the map's NPCs whose events translate to nothing (the builder leaves them out)."""
    out = set()
    for n in gba.get("npcs", []):
        path = gba_dir / "events" / f"{n['event']:x}.json"
        if not path.exists() or n["event"] in soc_dungeon.LEFT_OUT_EVENTS:
            out.add((n["x"], n["y"]))
            continue
        commands = soc_dungeon._read(path)["commands"]
        if not soc_npcs.does_something(soc_npcs.translate(n["event"], commands, "x")):
            out.add((n["x"], n["y"]))
    return out


def event_warps(gba_dir: Path, gba: dict) -> dict[tuple[int, int], tuple[int, int]]:
    """Triggers whose events move the party elsewhere on the same map, with the flags the
    builder sets on entry."""
    soc_flags = frozenset(
        f - soc_npcs.SOC_FLAG_BASE for f in soc_npcs.init_flags(gba.get("init_ops", ()))
    )
    out = {}
    for t in gba.get("triggers", []):
        path = gba_dir / "events" / f"{t.get('event', -1):x}.json"
        if t.get("kind") != "event" or not path.exists():
            continue
        dest = soc_npcs.event_destination(soc_dungeon._read(path), soc_flags)
        if dest is not None and dest[0] == gba["id"]:
            out[(t["x"], t["y"])] = (dest[1], dest[2])
    return out


def script(gba_dir: Path, label: str, shots: Path) -> list[str]:
    the_plan = soc_dungeon.plan(gba_dir)
    for g, p in the_plan.maps.items():
        INERT[g] = inert_npcs(gba_dir, p.gba)
        # NPCs the walk's task flags remove (TASK_DONE's gone flags) do not stand in the way
        for f in TASK_DONE.get(g, ()):
            npc = f - soc_trial.GONE_FIRST
            if (
                0 <= npc < len(p.gba["npcs"])
                and soc_trial.GONE_FIRST <= f < soc_trial.DONE_FLAG
            ):
                n = p.gba["npcs"][npc]
                INERT[g].add((n["x"], n["y"]))
        EVENT_WARPS[g] = event_warps(gba_dir, p.gba)
        BOSS_FORMS[g] = {
            b["event"]: sum(
                c["op"] in ("battle", "battle_formation")
                for c in soc_dungeon._read(gba_dir / "events" / f"{b['event']:x}.json")[
                    "commands"
                ]
            )
            for b in p.gba.get("boss_battles", [])
            if (gba_dir / "events" / f"{b['event']:x}.json").exists()
        }
    d = next(
        x
        for x in soc_dungeon.DUNGEONS
        if the_plan.sequence[x.index] and _label(gba_dir, x.index) == label
    )
    out = list(LOAD_FILE_1)
    # the run's save is from the start of the game: the dungeon's lock opens with its fiend
    out.append(f"flag ScenarioFlag1 {d.lock_flag} 1")
    door, arrival = soc_dungeon.world_door(the_plan, d)
    out += [f"warp {soc_dungeon.WORLD_MAP_ID} {d.world_point}", "waitsec 2", "field"]
    vehicle = BY_VEHICLE.get(label)
    if vehicle is not None:
        # the world door is reached by ship or canoe: board it where the door's exit lands
        out += [f"vehicle {vehicle}", "waitsec 1"]
    out += [f"step up {arrival[1] - door[1]}", f"waitsec {MAP_CHANGE_WAIT_S}"]
    if vehicle is not None:
        out += [f"vehicle {ON_FOOT}", "waitsec 1"]
    seq = [g for g in the_plan.sequence[d.index] if built(the_plan.maps[g])]
    for n, gba_id in enumerate(seq):
        p = the_plan.maps[gba_id]
        name = soc_dungeon.gba_name(gba_id)
        if n > 0:
            # stairs lead to the visit's next floor (rolled per visit): each floor of the fixed
            # order is reached by a warp to its start, its own stairs still taken at its end
            out += [
                f"warp {soc_dungeon.pr_map_id(gba_id)} 1",
                f"waitsec {MAP_CHANGE_WAIT_S}",
            ]
        out += ["field", f"shot {shots / f'{label}-{n:02d}-{name}.png'} 1280 720"]
        if n == len(seq) - 1:
            out += last_bosses(p, shots / f"{label}-last")
            break
        start = p.points[0] if p.points else None
        if start is None:
            log.error("map %s has no arrival point", name)
            break
        if gba_id in TASK_DONE or gba_id in TASK_UNSET:
            # the floor's task as done (each is checked on its own), then the floor loaded again
            # so its map script hides what the task removes; the route starts at its start again
            out += [f"flag ScenarioFlag1 {f} 1" for f in TASK_DONE.get(gba_id, ())]
            out += [f"flag ScenarioFlag1 {f} 0" for f in TASK_UNSET.get(gba_id, ())]
            out += [
                f"warp {soc_dungeon.pr_map_id(gba_id)} 1",
                f"waitsec {MAP_CHANGE_WAIT_S}",
            ]
        legs = stairs_legs(the_plan, p, start)
        if legs is None:
            log.error("map %s: no way to stairs from %s", name, start)
            out.append(f"# no route on {name}")
            break
        for leg in legs:
            gba, (a, b) = leg[0], leg[1]
            steps = None if len(leg) > 2 else floor_route(gba, a, b)
            if steps is None:
                fought = fight_through(gba, a, b)
                if fought is not None:
                    out += fought
                    continue
                log.error("map %s: no route from %s to %s", gba["id"], a, b)
                out.append(f"# no route on {name}")
                return out
            out += [
                f"# {gba['id']:02x}: {a} -> {b}",
                *steps,
                f"waitsec {MAP_CHANGE_WAIT_S}",
            ]
    return out


# The task floors' "done" flags for a walk of the route (each task has its own check): gates
# open, and the NPCs a task removes (and that stand in corridors) gone. Flags: soc_flags
_GONE = soc_trial.GONE_FIRST
_SOC = soc_flags.SOC_FIRST
TASK_DONE: dict[int, tuple[int, ...]] = {
    0xA4: (*soc_flags.STAGE_FLAGS, *range(_GONE, _GONE + soc_trial.DRAGONS)),
    0xA1: (_SOC, _SOC + 1, _SOC + 2),
    0xB0: tuple(range(_GONE, _GONE + soc_trial.TASK_SLOTS)),
    0xB7: (_GONE,),
    0xBC: (_SOC,),
    0xC1: (_SOC,),
    0xC8: soc_flags.STAGE_FLAGS,
    0xD1: (_SOC + 3,),
    0x96: (_SOC,),
    0x8A: tuple(range(_GONE, _GONE + soc_trial.GONE_SLOTS)),
    0xAC: (_GONE,),  # the village elder (NPC 0) has stepped aside
}
TASK_UNSET: dict[int, tuple[int, ...]] = {
    0x99: soc_flags.ROUTE_FLAGS
}  # route 0: the built doors' way


FACING_FROM = {(0, -1): "up", (0, 1): "down", (-1, 0): "left", (1, 0): "right"}
# Winning a boss battle on the route: the low-level test party made tough, the boss's HP set to 0,
# then the party's turns until the battle ends. Letting it land its own hits proved unreliable (a
# level-1 party can be disabled first, which is a real loss: the party goes to the entrance).
WIN_BOSS = (
    "until battle.yes 30",
    "toughen",
    "winbattle",
    *("press action", "waitsec 1") * 20,
    "until battle.no 60",
    "waitsec 6",
)
# touching a boss's orb: its lines, its battle (a second form follows at once: see fight_through),
# its scripts ending in place
TOUCH = (
    "press action",
    "waitsec 2",
    "press action",
    "waitsec 1",
    "press action",
    "waitsec 1",
    "press action",
    "waitsec 4",
)
# a form that is not the last (Scarmiglione's first): the next battle starts at once, so no waiting
# for the battle to end
WIN_FORM = tuple(c for c in WIN_BOSS if c != "until battle.no 60")


def fight(forms: int) -> list[str]:
    """Touching a boss and winning every one of its battles (its forms), then its last script ending in place."""
    return [*TOUCH, *WIN_FORM * (forms - 1), *WIN_BOSS, "waitsec 6"]


FIGHT = tuple(fight(1))
# GBA map -> boss event -> how many battles it holds (Scarmiglione: 2); filled by script()
BOSS_FORMS: dict[int, dict[int, int]] = {}


def fight_through(
    gba: dict, start: tuple[int, int], goal: tuple[int, int]
) -> list[str] | None:
    """When a boss stands between ``start`` and ``goal`` (in front of its room's altar): walk to
    the cell below it, fight it, and go on from there with its cell free."""
    bosses = {b["event"] for b in gba.get("boss_battles", [])}
    for n in gba.get("npcs", []):
        if n["event"] not in bosses:
            continue
        cell = (n["x"], n["y"])
        # the cell beside the boss the walk fights it from (soc_bosses.stand_beside)
        stand = soc_bosses.stand_beside(gba, cell)
        face = FACING_FROM[(cell[0] - stand[0], cell[1] - stand[1])]
        to_boss = floor_route(gba, start, stand)
        onward = floor_route(gba, stand, goal, frozenset({cell}))
        if to_boss is not None and onward is not None:
            forms = BOSS_FORMS.get(gba["id"], {}).get(n["event"], 1)
            fight_steps = [f"step {face} 1", *fight(forms)]
            return [
                f"# fight the boss at {cell}",
                *to_boss,
                *fight_steps,
                *onward,
                "waitsec 3",
            ]
    return None


# transportation.csv: 1 on foot, 2 canoe, 3 airship, 4 ship
ON_FOOT, CANOE, SHIP = 1, 2, 4
BY_VEHICLE = {"lifespring": SHIP, "whisperwind": CANOE}
FIGHT_FIRST = "fight"  # a leg that must go through its map's boss


Cell = tuple[int, int]
Leg = tuple  # (gba map, (from, to)) or (gba map, (from, to), FIGHT_FIRST)


BOSS_FLAGS = range(soc_flags.BOSS_FIRST, soc_flags.BOSS_FIRST + 15)  # the 15 bosses


def last_bosses(p: soc_dungeon.Planned, shots: Path) -> list[str]:
    """On the last floor: every boss fought in turn (the party is left beside each after its
    battle), then each boss flag read, so the run shows the last bosses beaten."""
    gba = p.gba
    bosses = {b["event"] for b in gba.get("boss_battles", [])}
    out: list[str] = []
    here = p.points[0] if p.points else None
    beaten: set[Cell] = set()
    for npc in gba.get("npcs", []):
        if npc["event"] not in bosses or here is None:
            continue
        cell = (npc["x"], npc["y"])
        stand = soc_bosses.stand_beside(gba, cell)
        route = floor_route(gba, here, stand, frozenset(beaten))
        if route is None:
            log.error("map %02x: no route to the boss at %s", gba["id"], cell)
            out.append(f"# no route to the boss at {cell}")
            continue
        face = FACING_FROM[(cell[0] - stand[0], cell[1] - stand[1])]
        forms = BOSS_FORMS.get(gba["id"], {}).get(npc["event"], 1)
        out += [
            f"# last floor: the boss at {cell}",
            *route,
            f"step {face} 1",
            *fight(forms),
        ]
        out.append("field")
        out.append(f"shot {shots}-{cell[0]}-{cell[1]}.png 1280 720")
        beaten.add(cell)
        here = stand
    return out + [f"flag ScenarioFlag1 {f}" for f in BOSS_FLAGS]


def switched_legs(
    the_plan: soc_dungeon.Plan,
    p: soc_dungeon.Planned,
    start: Cell,
    enter: dict,
    stairs: Callable[[dict], Cell | None],
) -> list[Leg] | None:
    """A floor whose way on is through a side map's boss (Whisperwind B30): into the boss's map,
    fight, back out by the exit the boss switches (to the restored copy of the floor, 0x80), from
    there through the door into the boss's map again, on to its stairs."""
    boss_p = the_plan.maps[enter["to_map"]]
    boss = boss_p.gba
    (cell, switched), *_ = boss_p.switched.items()
    restored = the_plan.maps[switched["to_map"]].gba
    there = stairs(boss)
    if there is None:
        return None
    # the restored map's door whose arrival in the boss's map reaches the stairs (the other
    # leads back to the boss)
    back_in = next(
        (
            e
            for e in restored["exits"]
            if e["to_map"] == boss["id"]
            and floor_route(boss, (e["to_x"], e["to_y"]), there) is not None
        ),
        None,
    )
    if back_in is None:
        return None
    return [
        (p.gba, (start, (enter["x"], enter["y"]))),
        (boss, ((enter["to_x"], enter["to_y"]), cell), FIGHT_FIRST),
        (
            restored,
            ((switched["to_x"], switched["to_y"]), (back_in["x"], back_in["y"])),
        ),
        (boss, ((back_in["to_x"], back_in["to_y"]), there)),
    ]


def stairs_legs(
    the_plan: soc_dungeon.Plan, p: soc_dungeon.Planned, start: tuple[int, int]
) -> list[Leg] | None:
    """The walks to the next floor: to the map's own stairs, or through the exit to a side map
    whose stairs they are (Whisperwind's hub 0xAF and its rooms)."""

    def stairs(gba: dict) -> tuple[int, int] | None:
        found = [t for t in gba["triggers"] if t["kind"] == soc_dungeon.NEXT_FLOOR]
        return (found[0]["x"], found[0]["y"]) if found else None

    own = stairs(p.gba)
    if own is not None:
        return [(p.gba, (start, own))]
    for e in p.gba["exits"]:
        side = the_plan.maps.get(e["to_map"])
        if side is not None and side.switched and e["to_map"] != p.gba_id:
            return switched_legs(the_plan, p, start, e, stairs)
    for e in p.gba["exits"]:
        side = the_plan.maps.get(e["to_map"])
        if side is None or e["to_map"] == p.gba_id:
            continue
        there = stairs(side.gba)
        arrive = (e["to_x"], e["to_y"])
        reached = there is not None and (
            floor_route(side.gba, arrive, there) is not None
            or fight_through(side.gba, arrive, there) is not None
        )
        if reached:
            return [
                (p.gba, (start, (e["x"], e["y"]))),
                (side.gba, (arrive, there)),
            ]
    return None


def _label(gba_dir: Path, index: int) -> str:
    return soc_dungeon._read(gba_dir / "dungeons.json")["dungeons"][index]["label"]


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("gba_dir", type=Path)
    p.add_argument(
        "dungeon", choices=["earthgift", "hellfire", "lifespring", "whisperwind"]
    )
    p.add_argument("--shots", type=Path, required=True)
    a = p.parse_args(argv)
    print("\n".join(script(a.gba_dir, a.dungeon, a.shots)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
