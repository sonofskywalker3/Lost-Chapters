"""The four dungeons in the bestiary's See Map view and on the map on the field, once the party has been there.

Each of the game's places has a row in ``gps_point``: its area, where its mark stands on the world map
picture, the flag its first map's script sets on arrival, and whether it counts as one of the world map
menu's places. See Map opens a dungeon only when some row names its area and that row's flag is set, so a
dungeon with no row never opens (``ExtraLibrary.CheckOpenDungeonPoint``, FF1 PR 1.2.1.0).

The rows are none of the menu's places (``display_flag`` 0, which See Map does not look at): the
achievement for having been everywhere asks for the flag of every row with ``display_flag`` 1
(``AchievementManager.UpdateBaseBook``), and the menu goes through one run of ids from the game's own first.

The map on the field lists and marks them all the same: the plugin (Places.cs) adds them to the menu and to
the small map in the corner, with the treasures ever found there. ``LISTED_ON_THE_MAP`` is the one switch: it
decides whether the plugin is told of the rows (visits.json ``map_places``). The rows themselves are the
same either way, so nothing that counts places or chests can tell.
"""

from __future__ import annotations

from pathlib import Path

import soc_flags
import soc_ids
from soc_bestiary import TILE_PX
from soc_modwriter import ModWriter

# The map picture is 800 wide for the world's 256 cells of 16; a mark stands at its door cell's middle
# (the game's own places with a single door: within a pixel, but for the Western Keep, set 3 lower)
PICTURE_SIZE, WORLD_CELLS = 800, 256
PLACE_ICON, NO_PARENT = "1", "0"  # as each of the game's places has them
NOT_ON_THE_MENU = "0"
LISTED_ON_THE_MAP = True
MAP_PLACES = "map_places"  # visits.json's key, dungeon index -> row
POINTS = "gps_point"


def mark(cell: int) -> int:
    """Where on the map picture the middle of a world cell is, across or down."""
    return round((cell + 0.5) * TILE_PX * PICTURE_SIZE / (WORLD_CELLS * TILE_PX))


def add_all(
    export: Path, mod: ModWriter, places: list[tuple[int, int, tuple[int, int]]]
) -> dict[str, dict[str, int]]:
    """A row for each place: (dungeon index, area id, door cell on the world map). Returns what visits.json
    is to say of them."""
    first = soc_ids.first(POINTS)
    rows = [
        [
            str(first + n),
            str(area),
            NO_PARENT,
            str(mark(x)),
            str(mark(y)),
            PLACE_ICON,
            str(soc_flags.VISITED_FLAGS[index]),
            NOT_ON_THE_MENU,
        ]
        for n, (index, area, (x, y)) in enumerate(places)
    ]
    mod.add_table_rows(export, POINTS, rows)
    if not LISTED_ON_THE_MAP:
        return {}
    return {MAP_PLACES: {str(i): first + n for n, (i, _, _) in enumerate(places)}}
