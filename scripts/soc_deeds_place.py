"""Where an event of the ROM's is run, for ``soc_deeds_rom``, and its flags by the names of ``soc_deeds``."""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from typing import Any

from soc_deeds import WRONG, Deed, Var, World
from soc_languages_events import Original

# the dancers' floor: its start-up sets one of the flags 0-3, the way the warps lead
ROUTE_MAP, ROUTES = 0x99, 4


@dataclass
class Place:
    """Where an event is run: whose it is, and what the tables say about there."""

    original: Original
    map: int
    npc: int | None = None
    trade: int = 0
    # what the ROM's tables hold: a formation as a battle, a map's prices, the stairs or door of the cell
    battle: Callable[[int], Deed] = lambda n: ("battle", n)
    price: Callable[[int], int | None] = lambda _: None  # price mode -> gil
    way: Callable[[World], Deed] = lambda _: (WRONG, "no stairs or door is here")
    cell: tuple[int, int] | None = None
    beside: Collection[
        tuple[int, int]
    ] = ()  # where the party can stand to speak to who it is
    formations: dict[int, int] = field(default_factory=dict)  # battle -> formation
    dragons: list[int] = field(default_factory=list)  # kind of dragon -> formation
    gives: Callable[[dict[str, Any]], Any] = lambda record: record
    beavers: tuple[int, ...] = ()
    floors: Collection[
        int
    ] = ()  # the maps the party walks on; on others, where it stands is a scene's look
    people: int = 0  # who stands on the map
    boss: int | None = None  # which of the bosses, by the order of the maps


def var(bank: str, number: int) -> Var:
    return ("soc" if bank == "soul_of_chaos" else bank, number)


def flag(place: Place, world: World, bank: str, number: int) -> int:
    if bank == "soul_of_chaos" and place.map == ROUTE_MAP and number < ROUTES:
        return int(world.read(("route",)) == number)
    return world.read(var(bank, number))
