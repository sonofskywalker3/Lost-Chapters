"""Compare a built Soul of Chaos's settings of each map, and the order of its lists, with the ROM.

    uv run python scripts/soc_lists_cmp.py <mod> --gba <the ROM's extract> --export <FF1 PR's export>

Maps (``map.csv``): each plays the song of the ROM's header, known by its title in FF1 PR's own music player; no
ambient sound or echo, as the ROM has none; it wraps where the ROM's edge can be walked across (the ROM wraps every
map; FF1 PR's wrap also draws the far side, so the rest do not); Exit and Teleport work on a dungeon's entrance and
nowhere past it; Save and tents work where no battle can start (the mod's own rule).

The map on the field (``gps_point``): each dungeon's mark lies on the ROM's door of the world, in the dungeon's area.

Lists: the bestiary's new entries follow FF1 PR's own under the next numbers, in the order of the ROM's; the
bag's items, key items, weapons and armour sort as the ROM's lists do. FF1 PR kept a place in ``name_sort`` for each
piece it left out, under the number that the ROM's order gives it, which every piece that both games have proves.

Exit 1 when one differs, or when there is nothing to compare.
"""

from __future__ import annotations

import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import soc_names
import soc_tally
from soc_floor_cmp import SHUT, SIDE_BIT, WORLDS, Cell, rom_closed, steps_of, ways_out
from soc_habitat_cmp import rolls
from soc_numbers_cmp import KINDS, Tables, _records, row_of
from soc_pairs import ADDED_FROM
from soc_sweep_maps import BACK, STEPS
from soc_tally import Result, Tally
from soc_things_cmp import Contents
from soc_ways_cmp import built_map

SOC_MAPS = range(0x78, 0xD4)
AIRSHIP = 0x77  # the scene on the way there: FF1 PR's own map with this map's song
# the ROM's music, by the titles of its own sound test, and the same songs in FF1 PR's music player
SONGS = {
    0x03: "MSG_MPLAY_03",  # Castle Cornelia
    0x04: "MSG_MPLAY_04",  # Main Theme
    0x05: "MSG_MPLAY_11",  # Chaos Shrine
    0x06: "MSG_MPLAY_06",  # Matoya's Cave
    0x07: "MSG_MPLAY_07",  # Town
    0x08: "MSG_MPLAY_08",  # Shop
    0x09: "MSG_MPLAY_09",  # Inn
    0x0A: "MSG_MPLAY_10",  # Sailing Ship; The Ship
    0x0B: "MSG_MPLAY_05",  # Sunken Shrine
    0x0C: "MSG_MPLAY_12",  # Dungeon
    0x0F: "MSG_MPLAY_15",  # Mt. Gulg
    0x10: "MSG_MPLAY_16",  # Flying Fortress
    0x14: "MSG_MPLAY_20",  # Game Over
    0x16: "MSG_MPLAY_22",  # Church; Sanctuary
    0x1F: "MSG_MPLAY_31",  # The Ruined Castle; Derelict Keep
}
NO, YES = "0", "1"
BOTH_WAYS = "3"  # loop_type, as FF1 PR's world map
WORLD = 0  # the ROM's world map
# FF1 PR's picture of the world is 800 across for its 256 cells
PICTURE, WORLD_CELLS = 800, 256
OFF_THE_MARK = 1  # a pixel, for the rounding
LISTED_BEFORE = 128  # the numbers of FF1 PR's own bestiary
ROM_MONSTERS = 195
FIRST_CONTENT = {soc_names.WEAPON: 63, soc_names.ARMOR: 134}
SORTED_FROM = 1000  # name_sort's rows for the gear
KEY_ITEMS = "event_items.json"

Row = dict[str, Any]


def wraps(m: Row, seeds: Iterable[Cell]) -> bool:
    """Whether the party can walk across the edge of a ROM map, which wraps."""
    w, h, walls = m["width"], m["height"], m["collision"]
    closed, crossed = rom_closed(m), []
    ends = ways_out(m)

    def go(cell: Cell, side: str) -> Cell | None:
        x, y = cell[0] + STEPS[side][0], cell[1] + STEPS[side][1]
        new = x % w, y % h
        here, there = walls[cell[1] * w + cell[0]], walls[new[1] * w + new[0]]
        shut = here & SIDE_BIT[side] or there & SIDE_BIT[BACK[side]]
        if new in closed or shut or SHUT in (here, there):
            return None
        if new != (x, y) and new not in ends:
            crossed.append(cell)
        return new

    steps_of(seeds, go, lambda c: c, ends)
    return bool(crossed)


def mark(cell: int) -> float:
    """Where the middle of a cell of the world is on its picture."""
    return (cell + 0.5) * PICTURE / WORLD_CELLS


class Lists:
    def __init__(self, mod: Path, gba: Path, export: Path) -> None:
        self.mod, self.gba = mod, gba
        self.tables, self.contents = Tables(mod, export), Contents(gba)
        self.game = Tables(export, export)
        self.visits = soc_tally.told(mod, "visits.json")
        self.dungeons = soc_tally.read(gba / "dungeons.json")["dungeons"]
        self.rows = {int(r["id"]): r for r in soc_tally.table(mod, "map.csv")}
        self.tally = Tally(
            *("songs", "quiet maps", "wraps", "ways to Exit", "places to rest"),
            *("marks", "bestiary entries", "items", "key items", "pieces of gear"),
        )

    def rom_map(self, number: int) -> Row:
        return soc_tally.read(self.gba / "maps" / f"{number:02x}.json")

    def maps(self) -> None:
        plays = {
            r["message_id"]: r["bgm_asset_id"]
            for r in self.tables["sound_player_list.csv"].values()
        }
        entrances = {d["entrance_map"] for d in self.dungeons}
        for number in (AIRSHIP, *SOC_MAPS):
            row = self.rows.get(built_map(number))
            where = f"map {number:02x}"
            if row is None:
                self.tally.wrong(where, "no row in map.csv")
                continue
            music = self.rom_map(number)["music"]
            song = plays.get(SONGS.get(music, ""))
            self.tally.hold("songs", where, row["bgm_id"], song, "its song")
            if number == AIRSHIP:
                continue
            for column in ("environmental_se_id", "reverb_flag"):
                self.tally.hold("quiet maps", where, row[column], NO, column)
            leaves = YES if number in entrances else NO
            exits = row["moving_availability"]
            self.tally.hold("ways to Exit", where, exits, leaves, "Exit works")
            self.wrap(number, row, where)
            self.rest(row, where)

    def wrap(self, number: int, row: Row, where: str) -> None:
        m = self.rom_map(number)
        starts = (m.get("floor") or {}).get("start_points", [])
        seeds = {(s["x"], s["y"]) for s in starts}
        want = BOTH_WAYS if number in WORLDS or wraps(m, seeds) else NO
        self.tally.hold("wraps", where, row["loop_type"], want, "loop_type")

    def rest(self, row: Row, where: str) -> None:
        here = {"map": int(row["id"])}
        fights = row["monster_set_id"] != NO or rolls(here, self.visits)
        want = [NO if fights else YES] * 2
        got = [row["save_availability"], row["sleeping_availability"]]
        self.tally.hold("places to rest", where, got, want, "Save and tents work")

    def marks(self) -> None:
        points = self.tables["gps_point.csv"]
        doors = {
            e["to_map"]: (e["x"], e["y"])
            for e in self.rom_map(WORLD)["exits"]
            if e["to_map"] in SOC_MAPS
        }
        for d in self.dungeons:
            number, where = d["entrance_map"], d["label"]
            row = points.get(self.visits["map_places"].get(str(d["index"]), 0))
            if row is None:
                self.tally.wrong(where, "no mark on the map on the field")
                continue
            cells = zip((row["pos_x"], row["pos_y"]), doors[number], strict=True)
            off = [int(at) - mark(cell) for at, cell in cells]
            near = all(abs(o) <= OFF_THE_MARK for o in off)
            what = f"its mark, {off} from the ROM's door {doors[number]}, on it"
            self.tally.hold("marks", where, near, True, what)
            area = self.rows[built_map(number)]["area_id"]
            self.tally.hold("marks", where, row["area_id"], area, "its mark's area")

    def bestiary(self) -> None:
        books = self.tables["picture_book.csv"]
        own = self.game["picture_book_group.csv"]
        listed = {
            int(r["group"]): books.get(int(r["picture_book_id"]), {}).get("monster_id")
            for n, r in self.tables["picture_book_group.csv"].items()
            if n not in own
        }
        for number in range(LISTED_BEFORE, ROM_MONSTERS):
            monster = str(ADDED_FROM + number)
            where, what = f"bestiary No. {number + 1}", "its monster"
            got = listed.pop(number + 1, None)
            self.tally.hold("bestiary entries", where, got, monster, what)
        for number in listed:
            self.tally.wrong(f"bestiary No. {number}", "an entry the ROM has not")

    def items(self) -> None:
        last = 0
        for r in _records(self.gba / KINDS[soc_names.ITEM][0]):
            row = row_of(soc_names.ITEM, r["id"], self.contents, self.tables)
            place = int(row["sort_id"]) if row else None
            want = r["sort_order"] + 1
            self.tally.hold("items", r["name"], place, want, "its place")
            last = max(last, want)
        self.key_items(last)

    def key_items(self, last: int) -> None:
        """The new ones: after every other item, in the ROM's order."""
        content, before = self.tables["content.csv"], last
        for r in _records(self.gba / KEY_ITEMS):
            got = self.contents.of({"type": soc_names.KEY_ITEM, "id": r["id"]})
            if not got or got[0] in self.game["content.csv"] or got[0] not in content:
                continue
            row = self.tables["item.csv"][int(content[got[0]]["type_value"])]
            place = int(row["sort_id"])
            what = f"its place {place}, after {before}"
            self.tally.hold("key items", r["name"], place > before, True, what)
            before = max(before, place)

    def gear(self) -> None:
        order = self.tables["name_sort.csv"]
        for kind, first in FIRST_CONTENT.items():
            slots = {
                int(r["content_id"]): n
                for n, r in self.game["name_sort.csv"].items()
                if n > SORTED_FROM
            }
            for r in _records(self.gba / KINDS[kind][0]):
                got = self.contents.of({"type": kind, "id": r["id"]})
                slot = slots.get(first + r["sort_order"])
                held = int(order[slot]["content_id"]) if slot else None
                what = f"the piece at its place {slot}"
                self.tally.hold("pieces of gear", r["name"], held, got and got[0], what)


def compare(mod: Path, gba: Path, export: Path) -> Result:
    lists = Lists(mod, gba, export)
    lists.maps()
    lists.marks()
    lists.bestiary()
    lists.items()
    lists.gear()
    return lists.tally.result()


def main(argv: list[str] | None = None) -> int:
    return soc_tally.run(compare, __doc__, ("gba", "export"), argv)


if __name__ == "__main__":
    sys.exit(main())
