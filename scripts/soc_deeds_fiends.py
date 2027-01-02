"""Holds each fiend's scene at its dungeon's entrance to the ROM's commands: where it goes and comes back to,
and step by step what is seen and heard on the way (soc_deeds_cmp runs this).

Both sides are told as one list of steps in the order they come, each with its numbers (frames, cells, times):
a hop, a flash, the "!", the light, or the moment the statue flickers or goes cannot be left out, moved or
swapped without the lists parting.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import soc_event_kinds as kinds
import soc_fiends
import soc_languages_keys as keys
import soc_npcs
import soc_statues
from legacy.ff1.extract_maps import fiend_scenes
from soc_deeds_tables import POINT, ModTables, RomTables, read
from soc_languages_walk import objects_of

Fault = tuple[str, str]
Step = tuple[Any, ...]
Row = dict[str, Any]

FRAMES = 60
WITNESS, STATUE = 0, 1  # the entrance's NPCs in the ROM, by number
LOCKED = "ev_soc_lock"  # the statue is in the lock's set of objects
FACING = ("up", "right", "down", "left")  # FF1 PR's numbers
# seen in the ROM frame by frame, and in none of its commands: the "!" stays 26 frames, and the statue is
# there, flickering, for 20 frames of the light
BALLOON_STAYS, LIGHT_COVERS = 26, 20
# FF1 PR's own names for a walker's pictures
FACING_CLIPS = {"up": "WalkB", "right": "WalkR", "down": "Default", "left": "WalkL"}
SHAKE_SOUND = 102  # FF1 PR's
WARP_EFFECT_KIND, BALLOON = 11, "balloon"
OBJECTS = "mapobject.csv"
STILL, LIGHT = "still", "light"


def add_still(steps: list[Step], frames: int) -> None:
    """Waits that follow each other are one."""
    if steps and steps[-1][0] == STILL:
        frames += steps.pop()[1]
    steps.append((STILL, frames))


def rom_steps(commands: list[Row], looks: str) -> list[Step]:
    """What the ROM's scene does between its two maps; ``looks``: which way the witness faces as it starts."""
    first, last = (k for k, c in enumerate(commands) if c["op"] == "load_map")
    steps: list[Step] = []
    hop: str | None = None  # which way the witness faces in it: a hop turns nobody
    for c in commands[first + 1 : last]:
        op, given = c["op"], c.get("bytes") or []
        if op == "show_leader":
            steps.append(("leader", c["visible"]))
        elif op == "delay":
            add_still(steps, c["frames"])
        elif op == "fade":
            steps.append(_rom_fade(c))
        elif op == soc_fiends.HOP and given[0] == WITNESS:
            hop = looks
        elif op == "set_repeat":
            steps.append(("shake", c["count"], hop))
            hop = None
        elif op == "move_npc" and c["npc"] == WITNESS:
            looks = c["direction"]
            steps.append(("walk", looks, c["tiles"]))
        elif op == kinds.POSE_FRAME and c["npc"] == WITNESS:
            looks = kinds.pose_facing(c) or "no way"
            steps.append(("look", looks))
        elif op == kinds.POSE_STATE and given[0] == STATUE:
            steps.append(("statue", given[1]))
        elif op == kinds.BALLOON_OP:
            steps.append((BALLOON, BALLOON_STAYS))
        elif op == kinds.WARP_OP:
            steps.append((LIGHT, LIGHT_COVERS))
        elif op == "music" and c["id"] != soc_fiends.TREMOR_SOUND:
            steps.append(("sound", soc_npcs.GBA_SOUND_TO_PR.get(c["id"])))
    return steps


def _rom_fade(c: Row) -> Step:
    frames = c["timer"] * kinds.FADE_FRAMES_PER_TIMER
    back = bool(c["mode"] & kinds.FADE_BACK)
    if c["what"] == kinds.FADE_MAP_ONLY:
        share = 0 if back else c["amount"] / kinds.FADE_FULL
        return ("dim", round(share * kinds.OPAQUE), frames)
    colour = "white" if c["mode"] & kinds.FADE_WHITE else "black"
    return ("from" if back else "to", colour, frames)


class _Built:
    """A built scene's steps, told from what each of its people and things is made to do."""

    def __init__(
        self, script: list[Row], who: dict[int, str], statue: tuple[int, int]
    ) -> None:
        self.script, self.who, self.statue = script, who, statue
        self.steps: list[Step] = []
        self.shaking = False
        self.since: int | None = None  # frames since the "!" came

    def run(self) -> list[Step]:
        for m in self.script:
            name, ints = m["mnemonic"], m["operands"]["iValues"]
            seconds = (m["operands"].get("rValues") or [0])[0]
            frames = round(seconds * FRAMES)
            if name in ("Exit", "ChangeMap"):
                break
            if name == "Wait":
                add_still(self.steps, frames)
                if self.since is not None:
                    self.since += frames
            elif name in ("FadeIn", "FadeOut"):
                colour = "white" if ints[0] else "black"
                way = "from" if name == "FadeIn" else "to"
                self.steps.append((way, colour, frames))
            elif name == "ColorFade" and seconds:
                self.steps.append(("dim", ints[3], frames))
            elif name == "PlaySE":
                self.steps.append(("sound", ints[0]))
            elif name == "Shake":
                self.shaking = bool(ints[0])
            elif name == "Call":
                self._together(self._acts(ints[0]))
        return self.steps

    def _acts(self, at: int) -> dict[str, list[Row]]:
        """Who does what in the block at ``at``."""
        acts: dict[str, list[Row]] = {}
        for m in self.script[at:]:
            ints = m["operands"]["iValues"]
            if m["mnemonic"] == "Return":
                break
            if m["mnemonic"] == "SetPuppet":
                body = self.script[ints[2] + 1 :]
                end = next(k for k, x in enumerate(body) if x["mnemonic"] == "Exit")
                acts[self.who.get(ints[1], f"object {ints[1]}")] = body[:end]
        return acts

    def _together(self, acts: dict[str, list[Row]]) -> None:
        if self.shaking:
            self._tremor(acts)
            return
        if LIGHT in acts:
            lit = _is_light(acts.pop(LIGHT), self.statue)
            covers = _covers(acts.pop("statue", []))
            self.steps.append((LIGHT, covers if lit else "elsewhere"))
        if BALLOON in acts:
            self._balloon(acts.pop(BALLOON)[0]["operands"]["iValues"])
        for who, body in acts.items():
            for m in body:
                self.steps.append(_act(who, m))

    def _tremor(self, acts: dict[str, list[Row]]) -> None:
        """Its sounds and the hop; whatever else is done meanwhile is a step of its own."""
        hop = _hop(acts.get("witness", []))
        if hop is not None:
            del acts["witness"]
        times, other = 0, []
        for who, body in acts.items():
            for m in body:
                if (
                    m["mnemonic"] == "PlaySE"
                    and m["operands"]["iValues"][0] == SHAKE_SOUND
                ):
                    times += 1
                elif m["mnemonic"] != "Wait":
                    other.append(_act(who, m))
        self.steps += [("shake", times, hop), *other]

    def _balloon(self, ints: list[int]) -> None:
        """Over somebody, or back off the map: then the "!" is told how long it stayed."""
        if self.since is None:
            self.since = 0
            self.steps.append((BALLOON, None))
            return
        at = max(k for k, s in enumerate(self.steps) if s[0] == BALLOON)
        gone = tuple(ints[:2]) == kinds.OFF_MAP_CELL
        self.steps[at] = (BALLOON, self.since if gone else None)
        self.since = None


def _hop(body: list[Row]) -> str | None:
    """Two cells up and down again in the picture of one facing, then a turn to that facing, which is told."""
    acts = [_act("witness", m) for m in body]
    if acts[:2] != [("walk", "up", 2), ("walk", "down", 2)] or len(acts) != 3:
        return None
    what, way = acts[2][:2]
    pictures = {(m["operands"].get("sValues") or [""])[0] for m in body[:2]}
    return way if what == "look" and pictures == {FACING_CLIPS.get(way)} else None


def _is_light(body: list[Row], cell: tuple[int, int]) -> bool:
    """The effect put on the statue, its own picture played once, and left there."""
    if [m["mnemonic"] for m in body] != ["SetPos", "PlayAnim", "SetPos"]:
        return False
    put, play, stay = (m["operands"]["iValues"] for m in body)
    named = body[1]["operands"]["sValues"][0]
    return (
        tuple(put[:2]) == cell
        and not play[1]
        and not named
        and tuple(stay[: len(kinds.SET_POS_STAY)]) == kinds.SET_POS_STAY
    )


def _covers(body: list[Row]) -> int | None:
    """The frames of the light before the statue under it goes, or None if it does not."""
    if [m["mnemonic"] for m in body] != ["Wait", "Hide"]:
        return None
    waited = round(body[0]["operands"]["rValues"][0] * FRAMES)
    return waited - soc_fiends.EFFECT_STARTS_FRAMES


def _act(who: str, m: Row) -> Step:
    name, ints = m["mnemonic"], m["operands"]["iValues"]
    if who == "witness" and name == "Move":
        return ("walk", FACING[ints[0]], ints[1])
    if who == "witness" and name == "LookAt":
        return ("look", FACING[ints[0]])
    if who == "leader" and name in ("Hide", "Show"):
        return ("leader", name == "Show")
    if who == "statue" and name == "PlayAnim":
        flickers = m["operands"]["sValues"][0] == soc_statues.FLICKER and ints[1] < 0
        return (who, soc_fiends.FLICKER_STATE if flickers else None)
    return (who, name)


def people(rom: RomTables, folder: list[Any], number: int) -> dict[int, str]:
    """Entity id -> who it is in the scene, by where the ROM's map has them."""
    npcs = rom.maps[number]["npcs"]
    cells = {k: (npcs[k]["x"], npcs[k]["y"]) for k in (WITNESS, STATUE)}
    who = {kinds.LEADER: "leader"}
    for path in folder:
        for t in objects_of(path, read(path), None):
            entity, asset = t.values.get("entity_id"), t.values.get("asset_id")
            if not asset:
                continue
            if path.stem == LOCKED:
                if t.cell == cells[STATUE]:
                    who[entity] = "statue"
            elif t.cell == cells[WITNESS]:
                who[entity] = "witness"
            elif t.values.get("object_type") == WARP_EFFECT_KIND:
                who[entity] = LIGHT
            elif t.cell == kinds.OFF_MAP_CELL:
                who[entity] = BALLOON
    return who


def flickers(mod: ModTables, folder: list[Any], who: dict[int, str]) -> bool:
    """The statue's own sprite has the clip: its picture for a frame, nothing for a frame, always."""
    assets = {
        t.values["asset_id"]
        for path in folder
        if path.stem == LOCKED
        for t in objects_of(path, read(path), None)
        if who.get(t.values.get("entity_id")) == "statue"
    }
    names = [
        r["asset_name"] for r in keys.rows(mod.mod, OBJECTS) if int(r["id"]) in assets
    ]
    if len(names) != 1:
        return False
    info = next(mod.mod.rglob(f"{names[0].upper()}/anim_info.json"), None)
    clips = read(info)["animation"] if info else []
    clip = next((c for c in clips if c["name"] == soc_statues.FLICKER), None)
    return clip is not None and (
        [f["alpha"] for f in clip["frames"]],
        round(clip["play_speed"] * FRAMES, 3),
        clip["play_mode"],
    ) == ([1, 0], 2, soc_statues.LOOP_ALWAYS)


def cut_by_filter(folder: list[Any], who: dict[int, str]) -> bool:
    """The light is one the map's screen filter draws over, which cuts a hole in the statue under it."""
    return any(
        t.values.get(kinds.AFFECTED, True)
        for path in folder
        for t in objects_of(path, read(path), None)
        if who.get(t.values.get("entity_id")) == LIGHT
    )


def parting(want: list[Step], got: list[Step]) -> str | None:
    """The first step at which the two lists part."""
    for n in range(max(len(want), len(got))):
        w, g = (s[n] if n < len(s) else ("the end",) for s in (want, got))
        if w != g:
            return f"step {n + 1} is {_said(g)}, not {_said(w)}"
    return None


def _said(step: Step) -> str:
    return " ".join(str(x) for x in step)


def fiend_faults(rom: RomTables, mod: ModTables) -> Iterator[Fault]:
    """The scenes the fiends' events play at the entrances: where they go and come back to, and what
    is seen there."""
    scenes = fiend_scenes(rom.rom).items()
    for (entrance, commands), room in zip(scenes, soc_fiends.ROOMS, strict=True):
        number = int(entrance, 16)
        name = f"sc_soc_fiend_{entrance}"
        scene = mod.script(name)
        files = {p.stem: p for p in mod.mod.rglob(f"{room.name}/*.json")}
        if scene is None or not {room.script, "entity_default"} <= files.keys():
            yield name, f"is not there, or {room.name} does not lead to it"
            continue
        there, back = ((c["x"], c["y"]) for c in commands if c["op"] == "load_map")
        sent = _changes(read(files[room.script])["Mnemonics"])
        ends = [(to, mod.point(to, at), script) for to, at, script in sent]
        if ends != [(number + keys.MAPS_FROM, there, name)]:
            yield (
                name,
                f"{room.script} leads to {ends}, not {(number + keys.MAPS_FROM, there)}",
            )
        points = {
            t.values["object_id"]: t.cell
            for t in objects_of(
                files["entity_default"], read(files["entity_default"]), None
            )
            if t.values.get("object_type") == POINT
        }
        ends = [(to, points.get(at)) for to, at, _ in _changes(scene)]
        if ends != [(room.map_id, back)]:
            yield name, f"comes back to {ends}, not {(room.map_id, back)}"
        folder = mod.paths[name].parent
        sets = sorted(folder.glob("e*.json"))
        who = people(rom, sets, number)
        npc = rom.maps[number]["npcs"][STATUE]
        built = _Built(scene, who, (npc["x"], npc["y"]))
        looks = kinds.STATE_FACING[rom.maps[number]["npcs"][WITNESS]["facing"]]
        if said := parting(rom_steps(commands, looks), built.run()):
            yield name, said
        if not flickers(mod, sets, who):
            yield name, "the statue's sprite does not flicker every other frame"
        if cut_by_filter(sets, who):
            yield name, "the map's filter cuts the light's shape out of the statue"


def _changes(script: list[Row]) -> list[tuple[int, int, str]]:
    return [
        (*m["operands"]["iValues"][:2], m["operands"]["sValues"][0])
        for m in script
        if m["mnemonic"] == "ChangeMap"
    ]
