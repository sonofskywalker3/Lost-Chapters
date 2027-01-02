"""Where FF1 PR's pointing hand stands at a monster: its row's ``cursor_x_position`` and ``cursor_y_position``.

FF1 PR puts the hand left of its target, pointing right (``BattleCursorUtility.SetTargetEnemy``, rva 0xabf350), and
counts from the left end and the middle height of the WHOLE picture, empty columns too. Measured in the game
(1.2.1.0, pictures found in the frames to the pixel): a picture's pixel is 5 units; with 0,0 the fingertip is 2
pixels short of the left end and 3 above the middle.

34 of its own 58 drawings have 0,0; most of them fill their box, some leave up to 13 empty columns before the body.
Where a number is set by hand and the body is set back at the fingertip's height, it mostly brings the hand on: 5 for
each empty column (35 for 7, 40 for 8, 20 for 4), so that the fingertip is again 2 pixels short of the body (the middle
one of the 24 set by hand: 2.5). That is the rule here, with the height taken from the body, since the ROM's pictures
have empty rows as well as empty columns. It is a reading of the game's drawings, not a rule found in it: put to all 58,
45 come within 5 pixels of the game's own place and 13 do not. Where the ROM's monster is a drawing FF1 PR has in other
colours, the fingertip is at the point of the drawing the game itself chose.
"""

from __future__ import annotations

from collections.abc import Mapping

from PIL import Image

Row = Mapping[str, str]
X, Y = "cursor_x_position", "cursor_y_position"

UNITS = 5  # of the UI, to a pixel of the picture
# the fingertip at 0,0: pixels left of the picture, and above its middle
SHORT, ABOVE = 2, 3
SOLID = 128
# A monster that comes in from the screen's left edge has no room for the hand there. The ROM's hand stands on the other
# side of every monster, pointing left (0x08070700, 0x08070898): the plugin turns it round for this one (Hands.cs), and
# the fingertip is where the ROM's is, 8 columns short of a boss's right end and at its row 63
AT_THE_FRONT = frozenset({0x8F})  # the Phantom Train
ROM_TIP = (50, 63)  # columns right of the picture's middle, and the row
# the same place told from the drawing, for another's picture of it (soc_packs.write_stands): columns past the nose at the
# fingertip's row, and rows above the feet
PAST_THE_NOSE, ABOVE_THE_FEET = 3, 46
TURNED_FILE = "hands.json"  # read by the plugin
# the ROM's monsters that are one of FF1 PR's own drawings in other colours (their outlines lie over each other for 97 in
# 100 or more): the game's monster with it, where its picture begins in the ROM's (column, row), and its height
SAME_DRAWING = {
    146: (48, (-1, 0), 48),  # Abyss Worm: Purple Worm
    149: (117, (2, 1), 46),  # Unicorn
    156: (18, (0, 2), 46),  # Killer Shark
    159: (20, (0, 0), 48),  # Dark Eye, its picture 10 columns wider than the game's
    160: (51, (-1, 0), 48),  # Bloody Eye
    163: (1, (-1, 0), 32),  # Black Goblin
    164: (1, (-1, 0), 32),  # Knocker
    165: (34, (-1, 0), 32),  # Desertpede
    168: (104, (1, 0), 32),  # Squidraken
    169: (80, (2, 0), 32),  # Pharaoh
    171: (67, (-1, 0), 48),  # Silver Dragon
    172: (67, (-1, 0), 48),  # Black Dragon
    176: (92, (1, 2), 46),  # Earth Plant
    180: (36, (0, 0), 48),  # Sekhret
    184: (98, (1, 0), 32),  # Death Elemental
    185: (3, (1, 1), 30),  # Wild Nakk
    186: (3, (1, 1), 30),  # Dark Wolf
    193: (96, (1, 0), 32),  # Prototype
    194: (44, (2, 0), 32),  # Revenant
}


def solid(bare: Image.Image) -> Image.Image:
    """Where the monster is, its shadow left out (``bare``: the picture without it)."""
    return bare.getchannel("A").point(lambda a: 255 if a >= SOLID else 0)


def reach(body: Image.Image, row: int) -> int:
    """The body's first column at a row's height, or at the nearest rows that have any."""
    for near in range(body.height):
        band = (0, max(0, row - near), body.width, min(body.height, row + near + 1))
        if box := body.crop(band).getbbox():
            return box[0]
    raise ValueError("an empty picture has no place for the hand")


def fingertip(monster: int, bare: Image.Image, down: int) -> tuple[int, int]:
    """The pixel of the picture the fingertip is to be at. ``down``: how many rows ``bare`` was lowered by."""
    body = solid(bare)
    box = body.getbbox()
    if box is None:
        raise ValueError("an empty picture has no place for the hand")
    if monster in AT_THE_FRONT:
        return bare.width // 2 + ROM_TIP[0], ROM_TIP[1] + down
    row = (box[1] + box[3]) // 2 - ABOVE
    return reach(body, row) - SHORT, row


def cursor(
    monster: int, bare: Image.Image, down: int, games: Mapping[int, Row]
) -> dict[str, str]:
    """The two columns of ``monster.csv`` that bring the fingertip there. ``games``: FF1 PR's own rows, by id."""
    if monster in SAME_DRAWING:
        twin, (right, lower), height = SAME_DRAWING[monster]
        row = games[twin]
        up = (bare.height - height) // 2 - lower
        x, y = int(row[X]) + right * UNITS, int(row[Y]) + up * UNITS
    else:
        column, line = fingertip(monster, bare, down)
        x = (column + SHORT) * UNITS
        y = (bare.height // 2 - ABOVE - line) * UNITS
    return {X: str(x), Y: str(y)}


def turned(rows: Mapping[int, Row], ids: Mapping[int, int]) -> dict[int, list[int]]:
    """The monsters the plugin turns the hand round for, by their row's id, with the row's two numbers: a row that has
    others is a sprite pack's, for a picture of its own. ``rows``: by the ROM's number, as ``ids``."""
    return {ids[m]: [int(rows[m][c]) for c in (X, Y)] for m in sorted(AT_THE_FRONT)}
