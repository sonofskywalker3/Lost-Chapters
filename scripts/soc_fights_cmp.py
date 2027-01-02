"""Compare how the battles of a built Soul of Chaos are set up with the ROM.

    uv run python scripts/soc_fights_cmp.py <mod> --gba <the ROM's extract> --rom <the ROM> --export <FF1 PR's export>

``soc_odds_cmp`` holds who is met and how often. Here is the rest of a battle, for every party the mod adds:

- **running away**, and with it a first strike or an ambush: as the ROM's formation says (0x080789B6);
- **the picture behind it**: the map's own (table 0x082176F8), a small world's by the ground (0x08217020, 0x08217060
  for the cloud sea), the corridors' of the flooded keep (0x0805B80C), an event's own (table 0x08216FB8, or its
  command's). FF1 PR has
  the ROM's first 31 one further on; the mod paints the eight that recolour another;
- **the music**: a boss's (0x08078A60), else FF1 PR's usual;
- **where they stand**: as in a battle of FF1 PR's own with monsters in those places (decided: the layouts are its own).

And for every floor: how many steps to a battle, by the ROM's odds, on FF1 PR's scale (100 to 150 steps where the ROM
has the rate of its first dungeons); and whether it is safe, which is where no step can start one (decided).

Exit 1 when one differs, or when there is nothing to compare.
"""

from __future__ import annotations

import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from functools import cached_property
from itertools import product
from pathlib import Path
from typing import Any

import soc_tally
from legacy.common.binary import Rom
from legacy.ff1.battle_backgrounds import ENTRY
from legacy.ff1.regions import open_rom, where
from soc_numbers_cmp import Tables
from soc_odds_cmp import (
    FORMATION_SIZE,
    PARTY_SLOTS,
    SLOTS,
    SPLIT_LAYOUT,
    TOTAL_CAP,
    Party,
    groups,
    parties,
    pr_ids,
    split_combos,
)
from soc_tally import Result, Tally

Row = dict[str, Any]

MAPS_ON, ADDED_FROM = 780, 20000
SHARED = 0x1F  # the ROM's backgrounds before this are FF1 PR's, one further on
BACKGROUNDS = 0x27
SLOT_TABLES = range(1, PARTY_SLOTS + 1)
PLACES = ("x_position", "y_position", "group")
# the Phantom Train, the ROM's one picture that is cut off at its left: its first column is the screen's first, as in
# the ROM. One less and a column is lost, one more and the ground shows to its left
CUT_OFF, EDGE_X = 0x8F, -26
FIRST_STRIKE = ("battle_pattern5", "battle_pattern6")
RUN, STAY = "0", "2"  # not_escape

# The ROM's jump table 0x08078A60, and FF1 PR's tracks of the same music
MINI_BOSS, BOSS_A, BOSS_B = "15", "82", "16"
BOSS_MUSIC = {
    **dict.fromkeys((0x7C, 0x7D, 0x7F), MINI_BOSS),
    **dict.fromkeys(range(0x100, 0x104), BOSS_A),
    **dict.fromkeys(range(0x104, 0x109), BOSS_B),
    **dict.fromkeys(range(0x109, 0x10D), BOSS_A),
    **dict.fromkeys(range(0x10D, 0x111), BOSS_B),
}

# The backgrounds by the ground, 16 words each, lie before the ROM's table of odds
GROUND, GROUND_AT, CLOUDS_AT = 16, -0x80, -0x40
CLOUD_SEA = 0xC6
CORRIDORS = {0xAE: 0x10}  # the encounter routine's own, 0x0805B80C
TRIAL = 0x0C  # the dragon trial's, set in its people's own code (0x08062DF4)

FIRST_DUNGEONS, USUAL_STEPS = "3", (100, 150)
NEVER = 1e-9
ONE_STEP = 1
SHUT = 15  # no side of the cell can be crossed


def background(number: int) -> int:
    """FF1 PR's number for a background of the ROM's."""
    return number + 1 if number < SHARED else ADDED_FROM + number


def steps(odds: list[int], out_of: int) -> float:
    """How many steps to a battle on average, when step k starts one with the k-th odds, then the last."""
    still, total, k = 1.0, 0.0, 0
    while still > NEVER:
        total += still
        still *= 1 - odds[min(k, len(odds) - 1)] / out_of
        k += 1
    return total


class Fights:
    def __init__(self, mod: Path, gba: Path, rom: Rom, export: Path) -> None:
        self.mod, self.gba, self.rom = mod, gba, rom
        self.tables = Tables(mod, export)
        self.visits = soc_tally.told(mod, "visits.json")
        self.odds = soc_tally.read(gba / "encounters.json")
        self.can_run = {
            f["id"]: f["can_run"] for f in soc_tally.read(gba / "formations.json")
        }
        self.numbers = pr_ids(mod)
        self.held = parties(mod)
        self.added = {
            int(r["id"]): r for r in soc_tally.table(mod, "monster_party.csv")
        }
        self.maps = {
            int(r["id"]): r
            for r in soc_tally.table(mod, "map.csv")
            if int(r["id"]) > MAPS_ON
        }
        self.tally = Tally(
            *("runs", "pictures", "tracks", "places", "floors' pictures"),
            *("grounds' pictures", "steps", "floors' safety", "painted pictures"),
        )

    # who can be meant

    def fields(self, formation: int) -> set[Party]:
        """Every party a formation can field."""
        at = where(self.rom).formation_table + FORMATION_SIZE * formation
        layout = self.rom.u8(at)
        if layout == SPLIT_LAYOUT:
            return set(split_combos(self.rom, formation, self.numbers)[0])
        own = groups(self.rom, formation)
        out = set()
        for counts in product(*(range(low, high + 1) for _, low, high in own)):
            room, party = TOTAL_CAP.get(layout, 0), Counter()
            for (monster, _, _), n in zip(own, counts, strict=True):
                take = min(n, room)
                room -= take
                party[self.numbers.get(monster, monster + 1)] += take
            out.add(tuple(sorted((+party).items())))
        return out

    def meant(self) -> dict[int, set[tuple[int, int]]]:
        """Each party the mod adds: the (formation, background) of the ROM's that it can be."""
        out: dict[int, set[tuple[int, int]]] = {n: set() for n in self.added}

        def met(party: int, formations: set[int], behind: int) -> None:
            if party in out:
                fits = {f for f in formations if self.held[party] in self.fields(f)}
                out[party] |= {(f, behind) for f in fits}

        for key, tiers in self.visits["encounters"].items():
            table, _, behind = key.partition("@")
            for tier, drawn in enumerate(tiers):
                at = int(table, 16) + 2 * SLOTS * tier
                own = {self.rom.u16(at + 2 * slot) for slot in range(SLOTS)}
                for party, _ in drawn:
                    met(party, own, int(behind))
        for number, row in self.maps.items():
            drawn = self.tables["monster_set.csv"].get(int(row["monster_set_id"]))
            own = {f for _, m in self.floors(number) for f in m["formations"]}
            behind = background(self.behind(number - MAPS_ON))
            for n in range(1, 17):
                if drawn and (party := int(drawn[f"monster_set{n}"])):
                    met(party, own, behind)
        for party, found in out.items():
            if not found:
                for formation, behind in self.staged:
                    met(party, {formation}, behind)
        return out

    def floors(self, number: int) -> Iterator[tuple[int, Row]]:
        for dungeon in self.odds["by_depth"]:
            for f in dungeon["floors"]:
                for m in f.get("maps") or []:
                    if m["map"] == number - MAPS_ON and m["formations"]:
                        yield f["floor"], m

    @cached_property
    def staged(self) -> set[tuple[int, int]]:
        """The battles that events start: (formation, FF1 PR's background)."""
        out = {
            (r["formation"], background(r["battle_background"]))
            for r in self.odds["event_battles"]
        }
        for path in (self.gba / "events").glob("*.json"):
            for c in soc_tally.commands(self.gba, path.stem):
                if c["op"] == "battle_formation":
                    out.add((c["formation"], background(c["battle_background"])))
        dragons = soc_tally.read(self.gba / "dungeons.json")["dragon_trial"]
        return out | {(f, background(TRIAL)) for f in dragons["dragon_formations"]}

    # the parties

    def parties(self) -> None:
        usual = self.usual
        stands = self.stands
        for number, meant in self.meant().items():
            row, at = self.added[number], f"party {number}"
            if not meant:
                self.tally.wrong(at, f"{self.held[number]} is no battle of the ROM's")
                continue
            runs = {self.can_run[f] for f, _ in meant}
            got = row["not_escape"], *(row[c] == "1" for c in FIRST_STRIKE)
            want = [(RUN, True, True) if can else (STAY, False, False) for can in runs]
            self.one_of("runs", at, got, want)
            behind = int(row["battle_background_asset_id"])
            self.one_of("pictures", at, behind, {b for _, b in meant})
            tracks = {BOSS_MUSIC.get(f, usual) for f, _ in meant}
            self.one_of("tracks", at, row["battle_bgm_asset_id"], tracks)
            stood = [standing(r) for r in self.at_the_edge(row, at)]
            self.tally.compared["places"] += 1
            if not any(place <= own for own in stands for place in stood):
                self.tally.wrong(at, "stands where no battle of FF1 PR's does")

    def at_the_edge(self, row: Row, at: str) -> list[Row]:
        """The party; with the cut-off monster, which is held to the screen's edge, the party with it at each x
        FF1 PR has in its slot."""
        for n in SLOT_TABLES:
            if row[f"monster{n}"] != str(self.numbers[CUT_OFF]):
                continue
            x = f"monster{n}_{PLACES[0]}"
            self.tally.compared["places"] += 1
            if int(row[x]) != EDGE_X:
                self.tally.wrong(
                    at, f"its picture's cut end shows, or is lost, at x {row[x]}"
                )
            own = {r[x] for r in self.own if r[f"monster{n}"] != "0"}
            return [row | {x: one} for one in sorted(own)]
        return [row]

    def one_of(self, kind: str, at: str, got: Any, wanted: Any) -> None:
        wanted = list(wanted)
        self.tally.hold(kind, at, got, got if got in wanted else wanted)

    @cached_property
    def own(self) -> list[Row]:
        rows = self.tables["monster_party.csv"]
        return [r for number, r in rows.items() if number < ADDED_FROM]

    @cached_property
    def usual(self) -> str:
        """FF1 PR's music for a battle you can run from."""
        tracks = Counter(
            r["battle_bgm_asset_id"] for r in self.own if r["not_escape"] == RUN
        )
        return tracks.most_common(1)[0][0]

    @cached_property
    def stands(self) -> list[frozenset[tuple[str, ...]]]:
        return list({standing(r) for r in self.own})

    # the pictures

    def behind(self, number: int) -> int:
        """The ROM's background of a map."""
        return self.rom.u8(where(self.rom).battle_background_table + number)

    def ground(self, number: int) -> list[int]:
        at = where(self.rom).slot_odds_table
        at += CLOUDS_AT if number == CLOUD_SEA else GROUND_AT
        return [background(self.rom.u32(at + 4 * t) & 0xFF) for t in range(GROUND)]

    def pictures(self) -> None:
        """What the plugin draws a map's battles from: a table, on a background."""
        worlds = set(self.odds["terrain_maps"])
        for one in places(self.visits["dungeons"]):
            number = one["map"] - MAPS_ON
            if one.get("table") and number not in worlds:
                got = int(one["table"].partition("@")[2])
                want = background(self.behind(number))
                self.tally.hold("floors' pictures", f"map {one['map']}", got, want)
        for text, told in self.visits["cells"].items():
            number = int(text) - MAPS_ON
            path = self.gba / "maps" / f"{number:02x}.json"
            ground = soc_tally.read(path).get("terrain", [])
            behind = self.ground(number)
            seen: dict[tuple[str, int], int] = defaultdict(int)
            for letter, t in zip(told["cells"], ground, strict=True):
                if letter != ".":
                    seen[letter, t] += 1
            for letter, t in seen:
                table = told["kinds"][ord(letter) - ord("a")]["table"]
                want = None
                if number in worlds:
                    want = behind[t]
                elif number in CORRIDORS and table:
                    want = background(CORRIDORS[number])
                got = int(table.partition("@")[2]) if table else None
                self.tally.hold(
                    "grounds' pictures", f"map {text}, ground {t}", got, want
                )

    def painted(self) -> None:
        """The eight pictures the mod paints: each over the one whose drawing the ROM's shares."""
        told = soc_tally.told(self.mod, "backgrounds.json")
        table = where(self.rom).background_table
        drawing = {}
        for n in range(BACKGROUNDS):
            at = table + ENTRY * n
            drawing[n] = (
                self.rom.u32(at),
                self.rom.u32(at + 8),
            )  # tiles and map, not colours
        assets = self.tables["battle_background_asset.csv"]
        for n in range(SHARED, BACKGROUNDS):
            older = next(o for o in range(SHARED) if drawing[o] == drawing[n])
            number = background(n)
            got = (
                assets.get(number, {}).get("asset_name"),
                told.get(str(number), "").rpartition("_")[2],
            )
            want = assets[background(older)]["asset_name"], f"{n:02x}.png"
            self.tally.hold("painted pictures", f"background {number}", got, want)
        self.tally.hold("painted pictures", "how many", len(told), BACKGROUNDS - SHARED)

    # the floors

    def world_odds(self, rom_map: int) -> list[int] | None:
        """A world's steps are as likely as on the ground most of it has (FF1 PR has one countdown to a map; the
        ROM asks each cell's terrain)."""
        classes = self.odds["terrain_classes"]
        m = soc_tally.read(self.gba / "maps" / f"{rom_map:02x}.json")
        ground = Counter(
            classes[str(t)]
            for t, shut in zip(m["terrain"], m["collision"], strict=True)
            if shut != SHUT and str(t) in classes
        )
        return self.odds["terrain_rates"][str(ground.most_common(1)[0][0])]

    def steps_and_safety(self) -> None:
        rates, out_of = self.odds["rates"], self.odds["rate_out_of"]
        usual = steps(rates[FIRST_DUNGEONS], out_of)
        safe = set(self.visits["safe_maps"])
        rate_of = {m["map"]: str(m["encounter_rate"]) for m in self.odds["maps"]}
        for number, row in self.maps.items():
            rom_map = number - MAPS_ON
            if rom_map not in rate_of:
                continue
            world = rom_map in self.odds["terrain_maps"]
            odds = self.world_odds(rom_map) if world else rates[rate_of[rom_map]]
            can = odds is not None
            at = f"map {number}"
            self.tally.hold("floors' safety", at, number in safe, not can, "safe")
            has = row["monster_set_id"] != "0"
            self.tally.hold("floors' safety", at, has, can, "random battles")
            if can:
                scale = steps(odds, out_of) / usual
                want = [round(n * scale) for n in USUAL_STEPS]
                got = [int(row[f"required_steps_{end}"]) for end in ("min", "max")]
                near = all(
                    abs(a - b) <= ONE_STEP for a, b in zip(got, want, strict=True)
                )
                self.tally.hold("steps", at, want if near else got, want)
                told = self.visits["step_rates"].get(str(number))
                self.tally.hold("steps", at, told, odds, "each step's odds")


def places(dungeons: list[Row]) -> Iterator[Row]:
    for dungeon in dungeons:
        yield from dungeon["pool"]
        yield from dungeon.get("alternate_entries", [])


def standing(row: Row) -> frozenset[tuple[str, ...]]:
    """Where a party's monsters are: the places taken, and what is said of each."""
    return frozenset(
        (str(n), *(row[f"monster{n}_{p}"] for p in PLACES))
        for n in SLOT_TABLES
        if row[f"monster{n}"] != "0"
    )


def compare(mod: Path, gba: Path, rom: Path, export: Path) -> Result:
    fights = Fights(mod, gba, open_rom(rom), export)
    fights.parties()
    fights.pictures()
    fights.painted()
    fights.steps_and_safety()
    return fights.tally.result()


def main(argv: list[str] | None = None) -> int:
    return soc_tally.run(compare, __doc__, ("gba", "rom", "export"), argv)


if __name__ == "__main__":
    sys.exit(main())
