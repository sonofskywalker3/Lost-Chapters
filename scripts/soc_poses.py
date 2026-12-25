"""Dawn of Souls' map start-ups that pose NPCs: 0x1F set_npc_frame holds one frame
(frozen until 0x20), 0x21 sets a state (0-3: a facing, stepping in place). A start-up's poses can
sit behind flag tests and a stage switch, so this walks every path of the start-up and gives each
NPC's last pose on each path with the flag values that path needs.

A pose's facing is ``soc_event_kinds.pose_facing`` (frame // 2, or the state; the map's order
down/up/right/left). A held frame also keeps the NPC still (Dawn of Souls holds the frame; it does
not walk until 0x20, nor turn to the party when spoken to). Frames 8 and up and states 4 and up are the sprite's own actions: no facing,
returned with ``facing`` None for a question."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import soc_event_kinds

CHECK = "check_flag"
JUMP = "jump"
END = "end"
JUMP_IF_CLEAR = "jump_if_clear"
STAGE_SWITCHES = frozenset({"unknown_83", "unknown_8b", "unknown_a2", "unknown_a7"})
MAX_PATHS = 4096  # a start-up's paths (the dancers' floor has 32); more means a loop

# a path's condition: ((bank, flag, value), ...) and the stage switch's branch, if any
Condition = tuple[tuple[str, int, int], ...]


@dataclass(frozen=True)
class Pose:
    npc: int
    op: str  # set_npc_frame or unknown_21
    value: int  # the frame or the state
    facing: str | None  # down/up/right/left, or None (an action pose)
    held: bool  # a held frame: the NPC stays still


@dataclass(frozen=True)
class PathPoses:
    condition: Condition
    stage: int | None  # which branch of a stage switch the path took
    poses: dict[int, Pose]  # NPC -> its last pose on this path


def pose_of(c: dict[str, Any]) -> Pose | None:
    op = c.get("op")
    if op not in (soc_event_kinds.POSE_FRAME, soc_event_kinds.POSE_STATE):
        return None
    npc = soc_event_kinds.pose_npc(c)
    if npc is None:
        return None
    if op == soc_event_kinds.POSE_FRAME:
        value = c.get("frame", 0)
    else:
        value = (c.get("bytes") or [0, 0])[1]
    return Pose(
        npc,
        op,
        value,
        soc_event_kinds.pose_facing(c),
        op == soc_event_kinds.POSE_FRAME,
    )


def paths(commands: list[dict[str, Any]]) -> list[PathPoses]:
    """Every path of a start-up, with its NPCs' last poses."""
    index = {c["at"]: i for i, c in enumerate(commands)}
    out: list[PathPoses] = []
    todo: list[tuple[int, Condition, int | None, dict[int, Pose]]] = [(0, (), None, {})]
    while todo:
        if len(out) + len(todo) > MAX_PATHS:
            raise ValueError("start-up has too many paths (a loop?)")
        i, cond, stage, poses = todo.pop()
        while i < len(commands):
            c = commands[i]
            op = c["op"]
            pose = pose_of(c)
            if pose is not None:
                poses = {**poses, pose.npc: pose}
            if op == END:
                break
            if op == JUMP:
                i = index[c["to"]]
                continue
            if op == CHECK:
                key = (c.get("bank", ""), c["flag"])
                taken = 0 if c.get("condition") == JUMP_IF_CLEAR else 1
                known = {(b, f): v for b, f, v in cond}
                if key in known:  # the same flag tested again on this path
                    i = index[c["to"]] if known[key] == taken else i + 1
                    continue
                todo.append((index[c["to"]], (*cond, (*key, taken)), stage, poses))
                cond = (*cond, (*key, 1 - taken))
                i += 1
                continue
            if op in STAGE_SWITCHES and c.get("targets"):
                for n, t in enumerate(c["targets"][1:], 1):
                    todo.append((index[t], cond, n, poses))
                i, stage = index[c["targets"][0]], 0
                continue
            i += 1
        out.append(PathPoses(cond, stage, poses))
    return out


def fixed_poses(commands: list[dict[str, Any]]) -> dict[int, Pose]:
    """The poses every path of the start-up ends with the same: built into the NPC itself."""
    all_paths = paths(commands)
    if not all_paths:
        return {}
    first = all_paths[0].poses
    return {
        npc: pose
        for npc, pose in first.items()
        if all(p.poses.get(npc) == pose for p in all_paths[1:])
    }


def flagged_poses(
    commands: list[dict[str, Any]],
) -> dict[int, list[tuple[Condition, Pose | None]]]:
    """The NPCs whose pose depends on the path: per NPC, each path's condition and pose (None: no
    pose on that path, the NPC keeps its own facing)."""
    all_paths = paths(commands)
    fixed = fixed_poses(commands)
    npcs = {n for p in all_paths for n in p.poses} - set(fixed)
    return {n: [(p.condition, p.poses.get(n)) for p in all_paths] for n in sorted(npcs)}


SPRITE_INDEX = ("sprites", "field", "index.json")
MIN_FACING_FRAMES = 2  # a facing state is a walking animation: two frames or more


def sprite_states(gba_dir: Any) -> dict[int, list[list[int]]]:
    """Each field sprite's states 0-3 (the frames each shows), from the extract's sprite index.
    An extract older than this field cannot tell a facing from a pose: refused."""
    import json
    from pathlib import Path

    path = Path(gba_dir).joinpath(*SPRITE_INDEX)
    index = json.loads(path.read_text("utf-8"))
    if index and "states" not in index[0]:
        raise ValueError(
            f"{path} has no sprite states: extract again "
            "(uv run python scripts/legacy/ff1 extract <Dawn of Souls (USA).gba> <dir> --all)"
        )
    return {e["id"]: e["states"] for e in index}


def has_facings(states: list[list[int]] | None) -> bool:
    """States 0-3 are four facings (each its own walking frames: the giant, the robots 0x2B/0x2C,
    the crawlers 0x8C-0x8E), not one picture a state (the scrap robot 0x85's wreck poses) or the
    same frames for all (0x67, 0x5A): only then is a held frame or a state a facing."""
    if not states or len(states) < len(soc_event_kinds.STATE_FACING):
        return False
    groups = [set(g) for g in states[: len(soc_event_kinds.STATE_FACING)]]
    if any(len(g) < MIN_FACING_FRAMES for g in groups):
        return False
    return all(not (a & b) for i, a in enumerate(groups) for b in groups[i + 1 :])


def npc_has_facings(gba: dict[str, Any], n: int) -> bool:
    """The map's NPC ``n`` is drawn with a sprite whose states are facings (``gba['sprite_states']``,
    set by soc_dungeon.plan)."""
    if n >= len(gba["npcs"]):
        return False
    return has_facings(gba.get("sprite_states", {}).get(gba["npcs"][n].get("sprite")))


@dataclass(frozen=True)
class Switched:
    """A held facing pose the start-up sets only while one flag has one value (0xC1's broken robot,
    NPC 1: frame 0 while task flag 0 is clear; once set it walks)."""

    npc: int
    bank: str
    flag: int
    value: int  # the flag's value on the paths that pose it
    pose: Pose


def switched_poses(commands: list[dict[str, Any]]) -> dict[int, Switched]:
    """The NPCs posed with a held facing frame on exactly the paths where one flag has one value
    (and not posed at all on the others): built as a still copy and a walking copy by that flag."""
    all_paths = paths(commands)
    out: dict[int, Switched] = {}
    for npc, per_path in flagged_poses(commands).items():
        posed = {pose for _, pose in per_path if pose is not None}
        if len(posed) != 1:
            continue
        pose = posed.pop()
        if pose.facing is None or not pose.held:
            continue
        keys = {(b, f) for p in all_paths for b, f, _ in p.condition}
        for bank, flag in sorted(keys):
            values = {
                v
                for cond, pz in per_path
                if pz is not None
                for b, f, v in cond
                if (b, f) == (bank, flag)
            }
            others = {
                v
                for cond, pz in per_path
                if pz is None
                for b, f, v in cond
                if (b, f) == (bank, flag)
            }
            if len(values) == 1 and others and not values & others:
                out[npc] = Switched(npc, bank, flag, values.pop(), pose)
                break
    return out


def switched_npcs(gba: dict[str, Any], flag_of: Any) -> dict[int, Switched]:
    """``switched_poses`` of a map's start-up, kept only where the pose changes the NPC (it walks,
    or faces another way: 0x78-0x7B's NPC 1 is already still and facing down) and its flag is one
    FF1 PR has (``flag_of`` gives None otherwise)."""
    out = {}
    for n, sw in switched_poses(gba.get("init_commands", [])).items():
        if not npc_has_facings(gba, n):
            continue
        if flag_of({"bank": sw.bank, "flag": sw.flag}) is None:
            continue
        npc = gba["npcs"][n]
        facing = soc_event_kinds.STATE_FACING.index(sw.pose.facing or "")
        if npc.get("speed", 0) or npc.get("facing", 0) != facing:
            out[n] = sw
    return out


def posed(t: Any, pose: Pose, facing_bits: dict[int, int]) -> Any:
    import dataclasses

    facing = soc_event_kinds.STATE_FACING.index(pose.facing or "")
    return dataclasses.replace(
        t,
        direction=facing_bits[facing],
        speed=0 if pose.held else t.speed,
        held=pose.held,
    )


def pose_things(
    things: list[Any],
    gba: dict[str, Any],
    facing_bits: dict[int, int],
    npc_kind: int,
    switched: dict[int, Switched] | None = None,
    twin_of: Any = None,
    pictures: dict[tuple[int, int], int] | None = None,
) -> list[Any]:
    """The map's NPCs (soc_npcs.Thing) with the start-up's fixed facing poses built in: the facing as
    the NPC's direction, a held frame as still (speed 0) and not turning when spoken to. A held pose behind one flag
    (``switched``, from ``switched_npcs``) becomes two things on the cell: the posed one, and its unposed copy named
    ``twin_of(ref)`` (the map script shows one by the flag, ``switched_checks``). Action poses (no
    facing), poses of sprites whose states are not facings (``has_facings``) and other poses behind
    a flag are left as they are. A held frame of a sprite drawn one still picture a group
    (``pictures``: (GBA sprite, frame) -> mapobject; the scrap robot's wreck poses) becomes that
    picture, still, facing down (every way shows the same picture)."""
    import dataclasses

    commands = gba.get("init_commands", [])
    cells: dict[tuple[int, int], Pose] = {}
    for n, pose in fixed_poses(commands).items():
        if pose.facing is not None and npc_has_facings(gba, n):
            npc = gba["npcs"][n]
            cells[(npc["x"], npc["y"])] = pose
    shown: dict[tuple[int, int], int] = {}
    for n, pose in fixed_poses(commands).items():
        if pose.held and n < len(gba["npcs"]) and not npc_has_facings(gba, n):
            npc = gba["npcs"][n]
            asset = (pictures or {}).get((npc.get("sprite", -1), pose.value))
            if asset is not None:
                shown[(npc["x"], npc["y"])] = asset
    held_cells: dict[tuple[int, int], Pose] = {}
    if twin_of is not None:
        for n, sw in (switched or {}).items():
            npc = gba["npcs"][n]
            held_cells[(npc["x"], npc["y"])] = sw.pose
    out = []
    for t in things:
        if t.kind != npc_kind:
            out.append(t)
            continue
        pose = cells.get((t.x, t.y))
        if pose is not None:
            t = posed(t, pose, facing_bits)
        if (t.x, t.y) in shown:
            t = dataclasses.replace(
                t, asset=shown[(t.x, t.y)], direction=facing_bits[0], speed=0
            )
        held = held_cells.get((t.x, t.y))
        if held is not None and t.ref is not None:
            out.append(posed(t, held, facing_bits))
            t = dataclasses.replace(t, ref=twin_of(t.ref))
        out.append(t)
    return out
