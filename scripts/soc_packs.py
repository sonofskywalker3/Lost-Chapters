"""What the plugin has to know to make room for another mod's pictures of the restored monsters.

Until 0.1.5 a restored monster's shadow was drawn into its picture, and the page for sprite packs said so. Now it is a
picture of its own. A pack made before that brings the monster's picture alone, with the shadow in it, and the mod's
own would be a second one under it. So the plugin compares the picture in use with the one this build made
(``pictures.json``), and where it is another's that came without a shadow picture, it gives the game an empty one
(``plugins/SoulOfChaos/Core/PackPictures.cs``).

The Phantom Train is cut off at its left and stands at the screen's edge. The mod's picture has a column to spare there
for the shake as it dies (``soc_monsters.past_the_edge``). A pack's may be as wide as the ROM's and have none: for that
one the party's row is there again with the train one column further left (``edge.json`` and the table beside it).

A pack may also bring its own copy of the monsters' table, made from an older build. The groups of weaknesses and
ailments are numbered anew by every build, so those two columns are there again for the plugin to put right
(``groups.json``, ``Core/PackGroups.cs``).

A big boss is lowered inside its picture until it stands on the ground, and the hand's two numbers belong to that picture.
A pack's may have other empty rows, so the plugin puts the same two rules to it: ``stands.json`` has
what it needs for each of these bosses, ``Core/PackStands.cs`` the rules.

All of it is in one folder of the mod's files, where Magicite does not look by itself.
"""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import soc_hand
import soc_ids
from PIL import Image
from soc_modwriter import MASTER_DIR, ModWriter, csv_text

FOLDER = "packs"
PICTURES_FILE = f"{FOLDER}/pictures.json"
EMPTY = f"{FOLDER}/no-shadow"  # a folder: one empty picture for each size of shadow
EDGE_FILE = f"{FOLDER}/edge.json"
PARTY_TABLE = "monster_party"
EDGE_TABLE = f"{FOLDER}/edge/{MASTER_DIR.as_posix()}/{PARTY_TABLE}.csv"
SLOTS = range(1, 10)
GROUPS_FILE = f"{FOLDER}/groups.json"
GROUP_COLUMNS = ("resistance_attribute", "resistance_condition")


STANDS_FILE = f"{FOLDER}/stands.json"
# the feet of a big boss are so many rows above the picture's lower edge, which FF1 PR puts on the ground:
# as many as its own largest bosses have there, for their shadow
UNDER_THE_FEET = 5


@dataclass(frozen=True)
class Shown:
    """One monster's two pictures as the build wrote them: where, and the files' SHA-256."""

    group: str
    body: str
    body_sha256: str
    shadow: str
    shadow_sha256: str
    empty: str  # the empty picture of the shadow's size, in the mod's folder


def sha256(picture: bytes) -> str:
    return hashlib.sha256(picture).hexdigest()


def empty_picture(mod: ModWriter, size: tuple[int, int], spritedata: str) -> str:
    """The empty picture of a size, as every monster's second one was until 0.1.5: written once, its path returned.
    ``spritedata``: how a picture is placed, by its size."""
    w, h = size
    path = f"{EMPTY}/{w}x{h}"
    if f"{path}.png" not in mod.extra_files:
        buf = io.BytesIO()
        Image.new("RGBA", size).save(buf, format="PNG")
        mod.extra_files[f"{path}.png"] = buf.getvalue()
        mod.extra_files[f"{path}.spritedata"] = spritedata.format(w=w, h=h).encode()
    return f"{path}.png"


def write_pictures(mod: ModWriter, shown: list[Shown]) -> None:
    mod.extra_files[PICTURES_FILE] = json.dumps([vars(s) for s in shown], indent=1)


def write_groups(mod: ModWriter, header: list[str], rows: list[list[str]]) -> None:
    """The groups every monster's row names, by its id."""
    at = [header.index(c) for c in GROUP_COLUMNS]
    told = {
        "first": soc_ids.first("attribute_group.group_id"),
        "columns": GROUP_COLUMNS,
        "monsters": {r[header.index("id")]: [r[c] for c in at] for r in rows},
    }
    mod.extra_files[GROUPS_FILE] = json.dumps(told)


@dataclass(frozen=True)
class Boss:
    """A big boss as the build made it: its row's id and hand, and its picture."""

    monster: int
    shown: Shown
    hangs: bool  # from the picture's top edge: it is never lowered
    front: bool  # the hand stands before its nose (soc_hand.AT_THE_FRONT)
    free: int  # rows under all that is drawn, its shadow too
    hand: tuple[int, int]


def places(
    header: list[str], rows: list[list[str]], monster: int
) -> list[tuple[int, int, int, int]]:
    """Every place a monster has in a party: the party's id, the slot, x and y."""
    at = {c: n for n, c in enumerate(header)}
    return [
        (
            int(r[at["id"]]),
            slot,
            *(int(r[at[f"monster{slot}_{c}_position"]]) for c in "xy"),
        )
        for r in rows
        for slot in SLOTS
        if r[at[f"monster{slot}"]] == str(monster)
    ]


def write_stands(
    mod: ModWriter, bosses: list[Boss], header: list[str], rows: list[list[str]]
) -> None:
    """``header``, ``rows``: the mod's parties."""
    told: list[Mapping[str, Any]] = [
        {
            "monster": b.monster,
            "body": b.shown.body,
            "body_sha256": b.shown.body_sha256,
            "shadow": b.shown.shadow,
            "hangs": b.hangs,
            "front": b.front,
            "free": b.free,
            "hand": b.hand,
            "places": places(header, rows, b.monster),
        }
        for b in bosses
    ]
    rule = {
        "feet": UNDER_THE_FEET,
        "solid": soc_hand.SOLID,
        "units": soc_hand.UNITS,
        "short": soc_hand.SHORT,
        "above": soc_hand.ABOVE,
        "nose": soc_hand.PAST_THE_NOSE,
        "nose_up": soc_hand.ABOVE_THE_FEET,
    }
    mod.extra_files[STANDS_FILE] = json.dumps({"rule": rule, "bosses": told}, indent=1)


def a_column_left(header: list[str], row: list[str], monster: int) -> list[str] | None:
    """The party's row with this monster one pixel of its picture further left; none when it is not in it."""
    for slot in SLOTS:
        if row[header.index(f"monster{slot}")] == str(monster):
            out, x = list(row), header.index(f"monster{slot}_x_position")
            out[x] = str(int(row[x]) - 1)
            return out
    return None


def write_edge(
    mod: ModWriter,
    header: list[str],
    rows: list[list[str]],
    monster: int,
    group: str,
    body: str,
    width: int,
) -> None:
    """For the monster at the screen's edge: the row of its party for a picture with no column to spare, which is one
    as wide as the ROM's (``width``), and the row it takes the place of."""
    moved = [(r, m) for r in rows if (m := a_column_left(header, r, monster))]
    if not moved:
        return
    mod.extra_files[EDGE_TABLE] = csv_text(header, [m for _, m in moved])
    mod.extra_files[EDGE_FILE] = json.dumps(
        {
            "group": group,
            "body": body,
            "width": width,
            "table": f"{MASTER_DIR.as_posix()}/{PARTY_TABLE}.csv",
            "lines": csv_text(header, [r for r, _ in moved]).splitlines()[1:],
        },
        indent=1,
    )
