"""Hold what is seen and heard of each built event to the ROM's: sounds, walks, places, comings and goings, time.

    uv run python scripts/soc_scenery_cmp.py <mod> --gba <the ROM's extract> --rom <the ROM> --export <FF1 PR's export>

``soc_deeds_cmp`` holds what an event does; this holds how it looks, on every way through it (``soc_scenery``):

- **The sounds and tunes**, in order, by the names the ROM's sound test and FF1 PR's tables have for them.
- **Who walks**, which way, how many cells and how fast; and where a picture or a person is put.
- **Who comes and who goes**, person by person: a beaten soul's flicker turn by turn.
- **The fades**, their colour and length, and **how long** the whole takes, but for the lines the player reads.

Built another way, by decision: the chapel of 0x7E is FF1 PR's own event; the oasis palm's scene is FF1
PR's own airship scene, held to the ROM for its sounds and to FF1 PR's own scripts for the rest; the dancers'
warps have FF1 PR's fade. The fiends' scenes at the entrances are ``soc_deeds_cmp``'s.

Exit 1 when one differs, or when there is nothing to compare.
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

import soc_languages_keys as keys
import soc_tally
from legacy.ff1.regions import open_rom
from soc_deeds import Facts, World, told, ways
from soc_deeds_cmp import boss_faults, built_of, script_faults
from soc_deeds_mod import Built
from soc_deeds_place import Place
from soc_deeds_tables import ModTables, RomTables
from soc_scenery import (
    CAMERA,
    PR_LEADER,
    SPEAKER,
    Seen,
    SeenEvent,
    SeenScript,
    Trace,
)
from soc_tally import Fault, Result, Tally, read

SOUND, TUNE = re.compile(r"_se\d+_(.+)\.sab$"), re.compile(r"(bgm_\d+)$")
KINDS = (
    *("sounds", "walks", "comings and goings", "places", "fades", "times"),
    "moments",
)
OWN_SCENE = "scripts of FF1 PR's own scene"
CHAPEL = 0x138A
PALM = frozenset({0x23D1, 0x23D2, 0x23D3})
DANCERS_WARPS = frozenset({0x2493, 0x2494, 0x2495})
# Gilgamesh's chest is one of FF1 PR's chests: its lid's sound is the game's own (soc_event_groups.DONE_BY_ENGINE)
THE_GAMES_OWN = {0x2421: "getitem"}
CAMERA_PUPPET = 0
SLACK = 0.1  # seconds
# at the inns the plugin moves the party's figures apart pixel by pixel, and the script waits until it has done so: that
# much of the ROM's time is not in the script, and never more than the ROM's
INNS, INN_SLACK = frozenset({0x233C, 0x23F4}), 0.6
SCENE_PART = re.compile(r"sc_soc_airship_[0-9a-f]{2}_([1-4])$")
OWN_PART = "Map_20180/sc_e_0025_{}.json"
STAGED = frozenset(
    {"Move", "MoveTo", "SetPos", "Show", "Hide", "Wait", "FadeIn", "FadeOut"}
)


class Scenes:
    def __init__(self, mod: Path, gba: Path, rom: Path, export: Path) -> None:
        self.rom = RomTables(gba, open_rom(rom))
        self.mod = ModTables(mod, self.rom)
        self.export = export
        self.tally = Tally("ways", *KINDS, OWN_SCENE)
        self.sounds = names(export, "se_asset.csv", "asset_name", SOUND)
        self.tunes = names(export, "bgm_asset.csv", "bgm_name", TUNE)
        self.cells: dict[int | None, dict[Any, Any]] = defaultdict(dict)
        for t in self.mod.things:
            self.cells[t.map].setdefault(t.values.get("entity_id"), t.cell)

    def hold(
        self,
        _: RomTables,
        built: Built,
        name: str,
        event: int,
        place: Place,
        given: Facts,
    ) -> Iterator[Fault]:
        """Where a scene parts from its event: once, on the first way it does (a ``soc_deeds_cmp.Part``)."""
        record = self.rom.event(event)
        if record is None or event == CHAPEL:
            return
        people = self.rom.maps[place.map]["npcs"]
        seen = [Trace(), Trace()]
        whom = self.whom(place, event)

        def cell(n: int) -> Any:
            return (people[n]["x"], people[n]["y"]) if n < len(people) else n

        def theirs(world: World) -> None:
            seen[0] = Trace()
            SeenEvent(place, record, world, trace=seen[0], cells=cell).run()

        def ours(world: World) -> None:
            seen[1] = Trace()
            SeenScript(
                *(built, name, world),
                trace=seen[1],
                who=whom,
                sound=lambda n: self.sounds.get(n, f"sound {n}"),
                tune=lambda n: self.tunes.get(n, f"tune {n}"),
            ).run()

        for facts, _deeds in ways(theirs, ours, given=given):
            if facts.get(("plugin away",)):
                continue
            self.tally.compared["ways"] += 1
            before = len(self.tally.faults)
            self.differ(f"{name} ({told(facts)})", event, place.map, *seen)
            if len(self.tally.faults) > before:
                return
        yield from ()

    def whom(self, place: Place, event: int) -> Callable[[int], Any]:
        """The names of a script's puppets: a member of the party, or the cell of who it is."""
        cells = self.cells[place.map + keys.MAPS_FROM]
        m = self.rom.maps[place.map]
        # an event nobody has in the ROM's list is dealt out to people without one as the party comes (0xB7's)
        dealt = 0 if all(p["event"] != event for p in m["npcs"]) else event
        speakers = {(p["x"], p["y"]) for p in m["npcs"] if p["event"] == dealt}

        def named(n: int) -> Any:
            if n <= PR_LEADER:
                return f"member {PR_LEADER - n}"
            if n == CAMERA_PUPPET:
                return CAMERA
            cell = cells.get(n, n)
            if place.npc is None and cell in speakers:
                return SPEAKER
            return cell

        return named

    def differ(
        self, where: str, event: int, number: int, theirs: Trace, ours: Trace
    ) -> None:
        own = THE_GAMES_OWN.get(event)
        self.many("sounds", where, ours.heard, [s for s in theirs.heard if s != own])
        if event in PALM:
            return
        gone = self.gone(theirs.shown, number)
        self.each("walks", where, by_whom(ours.walks), by_whom(theirs.walks))
        comings = without_a_second_figure(by_whom(ours.shown), theirs)
        self.each("comings and goings", where, comings, by_whom(gone))
        self.many("places", where, ours.put, theirs.put)
        if event in DANCERS_WARPS:
            return
        self.many("fades", where, ours.fades, theirs.fades)
        less = INN_SLACK if event in INNS else SLACK
        self.moments(where, less, theirs, ours, number, own)
        if ours.seconds or theirs.seconds:
            got, want = round(ours.seconds, 2), round(theirs.seconds, 2)
            near = -less <= got - want <= SLACK
            self.tally.hold("times", where, want if near else got, want)

    def moments(
        self,
        where: str,
        less: float,
        theirs: Trace,
        ours: Trace,
        number: int,
        own: str | None,
    ) -> None:
        """The same sounds, fades, comings and goings (held above) each come at the ROM's second."""
        for kind in ("heard", "fades"):
            came = zip(getattr(theirs, kind), theirs.moments[kind], strict=True)
            want = [at for what, at in came if kind != "heard" or what != own]
            pairs = zip(want, ours.moments[kind], strict=False)
            self.near(f"{where} {kind}", less, pairs)
        first: list[dict[Any, float | None]] = [{}, {}]
        for trace, whose in zip((theirs, ours), first, strict=True):
            for seen, at in zip(trace.shown, trace.moments["shown"], strict=True):
                for who, _ in self.gone([seen], number):
                    whose.setdefault(who, at)
        both = [(first[0][who], at) for who, at in first[1].items() if who in first[0]]
        self.near(f"{where} shown or gone", less, both)

    def near(
        self,
        where: str,
        less: float,
        pairs: Iterable[tuple[float | None, float | None]],
    ) -> None:
        for want, got in pairs:
            if want is not None and got is not None:
                near = -less <= got - want <= SLACK
                got, want = round(got, 2), round(want, 2)
                self.tally.hold("moments", where, want if near else got, want)

    def many(self, kind: str, where: str, got: list[Any], want: list[Any]) -> None:
        if got or want:
            self.tally.hold(kind, where, got, want)

    def each(
        self, kind: str, where: str, got: dict[Any, Any], want: dict[Any, Any]
    ) -> None:
        for who in sorted({*got, *want}, key=repr):
            self.many(kind, f"{where} {who}", got.get(who, []), want.get(who, []))

    def gone(self, shown: Iterable[Seen], number: int) -> Iterator[Seen]:
        """What a removed event takes away: whoever and whatever has it."""
        m = self.rom.maps[number]
        for who, how in shown:
            if isinstance(who, tuple) and who[0] == "event":
                having = [*m["npcs"], *m["triggers"]]
                cells = {(t["x"], t["y"]) for t in having if t.get("event") == who[1]}
                yield from ((cell, how) for cell in sorted(cells))
            else:
                yield who, how

    def palm(self) -> None:
        """The oasis palm's scene: what the built scripts stage is FF1 PR's own, in its order."""
        for name in sorted(self.mod.paths):
            if part := SCENE_PART.search(name):
                own = read(next(self.export.rglob(OWN_PART.format(part[1]))))
                built = read(self.mod.paths[name])
                self.tally.hold(OWN_SCENE, name, staged(built), staged(own))


def staged(script: dict[str, Any]) -> list[tuple[Any, ...]]:
    out = []
    for c in script["Mnemonics"]:
        if c["mnemonic"] in STAGED:
            o = c.get("operands") or {}
            values = (*(o.get("iValues") or []), *(o.get("rValues") or []))
            out.append((c["mnemonic"], *values))
    return out


def by_whom(seen: Iterable[Seen]) -> dict[Any, list[Any]]:
    """Each one's own part, in order; gone twice over (a door on two layers) is gone once."""
    out: dict[Any, list[Any]] = defaultdict(list)
    for who, *what in seen:
        if len(what) > 1:
            out[who].append(tuple(what))
        elif out[who][-1:] != what:
            out[who] += what
    return out


def without_a_second_figure(
    shown: dict[Any, list[Any]], theirs: Trace
) -> dict[Any, list[Any]]:
    """Who has walked somewhere, or changed pose, may be another figure of FF1 PR's from then on: the one goes, and
    the other, as far away as the ROM's has walked, comes."""
    out = dict(shown)
    for who, (x, y) in theirs.moved.items():
        if not isinstance(who, tuple):
            continue
        if not (x or y) and out.get(who) == ["gone", "shown"]:
            del out[who]
        if (x or y) and out.get(who) == ["gone"]:
            there = (who[0] + x, who[1] + y)
            if out.get(there) == ["shown"]:
                del out[who], out[there]
    return out


def names(
    export: Path, table: str, column: str, name: re.Pattern[str]
) -> dict[int, str]:
    """FF1 PR's sounds or tunes by number, by the names its table gives them."""
    found = ((r["id"], name.search(r[column])) for r in keys.rows(export, table))
    return {int(n): m[1] for n, m in found if m}


def compare(mod: Path, gba: Path, rom: Path, export: Path) -> Result:
    s = Scenes(mod, gba, rom, export)
    built = built_of(s.rom, s.mod)
    for held in (script_faults, boss_faults):
        for fault in held(s.rom, s.mod, built, s.hold):
            s.tally.wrong(*fault)
    s.palm()
    return s.tally.result()


if __name__ == "__main__":
    sys.exit(soc_tally.run(compare, __doc__, ("gba", "rom", "export")))
