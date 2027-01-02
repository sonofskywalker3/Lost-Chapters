"""Hold each monster's two pictures in a built Soul of Chaos to the ROM's, and the place of FF1 PR's
pointing hand to the picture.

    uv run python scripts/soc_hand_cmp.py <mod> --gba <the ROM's extract> --export <FF1 PR's export>

Read from the built files alone: the row's two cursor numbers and the pictures the mod ships. Measured in the game: 5 units to a
pixel, the fingertip 2 pixels short of the picture's left end and 3 above its middle when both numbers are 0. Nothing is
taken from the scripts that build the numbers and the pictures.

- **drawings**: the monster's picture is the ROM's without the shadow, pixel for pixel, and nothing else;
- **shadows**: its second picture has every pixel the ROM's has beside the monster, in the one colour of FF1 PR's own 58
  shadow pictures, solid, and nothing else; the two are of one size and hang from one point;
- **past the edge**: the Phantom Train, which the ROM cuts off at its left, has its first column twice and an empty one
  at its right, in both pictures: its middle stays, and a shake of one column shows no ground beside it;
- **at the body**: the fingertip 1 to 4 pixels left of the body's first column at its height, and level with the body's
  middle (3 above it). FF1 PR's own hands, where the number was set by hand, are 2 to 4 short of it in the middle half;
- **at the game's own point**: a monster that is one of FF1 PR's drawings in other colours has the fingertip where the
  game has it on that drawing (``GAMES_TIP``);
- **on the ground**: a boss's picture is the ROM's, moved down until the boss stands where FF1 PR's largest do,
  and no other picture is moved;
- **at the front**: the Phantom Train fills the screen from its left edge, and there the hand is where the ROM's own is,
  before the nose and pointing left at it: in the ROM's frame the fingertip is at (106, 63) of its picture, which is not
  lowered there. The plugin turns the hand for this one monster and no other, told by ``hands.json`` with the row's own
  two numbers;
- **whole**: in every party, no part of the hand is beyond the screen's left edge;
- **other mods' pictures**: what the plugin knows the build's pictures by is true of each (``packs/pictures.json``),
  the picture it puts in a shadow's place shows nothing and is as large, and the one row it moves for a train without a
  column to spare is the mod's own row with that train one column further left. The groups it puts right
  in a pack's copy of the monsters' table are those of the mod's own rows;
- **bosses in another mod's picture**: what the plugin is told of each big boss, to set it on the ground and the hand
  at it (``packs/stands.json``), is true of the mod's own: its picture, its hand, every place it has in a party, whether
  the ROM's hangs from the top edge, the free rows under it. The rule it is told gives, put to the mod's own picture,
  the mod's own place and hand again;
- **copies** of the game's own monsters keep the game's picture, and with it the game's own numbers.

Exit 1 when one differs, or when there is nothing to compare.
"""

from __future__ import annotations

import csv
import hashlib
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import soc_names
import soc_tally
from PIL import Image
from soc_pairs import ADDED_FROM, Pairs
from soc_tally import Result, Tally

Row = dict[str, Any]
CURSOR = ("cursor_x_position", "cursor_y_position")
UNITS, SHORT, ABOVE = 5, 2, 3
SOLID = 128
GAP = range(1, 5)  # pixels between the fingertip and the body
LEVEL = 1  # pixels off the body's middle
TRAIN, ROM_TIP = 0x8F, (106, 63)
TURNED = "hands.json"
PACKS = Path("packs")
ROM_WIDTH = 112  # the train's
FIRST_ADDED = 128  # of the ROM's monsters: those before are in FF1 PR too
HAND = 14  # pixels of a picture the hand is wide
MIDDLE = 82  # pixels from the screen's left edge to the middle of a picture with x 0
SLOTS = range(1, 10)
# The ROM's monsters that are one of FF1 PR's drawings in other colours, and the pixel of the ROM's picture FF1 PR's
# fingertip is at there. Measured: every drawing of the game's laid over every one of the ROM's at every shift (outlines
# the same for 96 in 100 or more; the next nearest 94), and the game's own two numbers read at that place
GAMES_TIP = {
    146: (16, 19),
    149: (0.6, 21),
    156: (1.6, 16),
    159: (-2, 21),
    160: (6, 17),
    163: (1.6, 13),
    164: (1.6, 13),
    165: (-3, 13),
    168: (0, 13),
    169: (0, 13),
    171: (-2, 21),
    172: (-2, 21),
    176: (5, 20),
    180: (5, 15),
    184: (-1, 13),
    185: (-1, 13),
    186: (-1, 13),
    193: (-1, 13),
    194: (3.8, 13),
}
# A boss's picture, and the last rows the whole drawing and the body without its shadow may reach in it
BOSS_SIZE, GROUND, FEET = (112, 120), 120, 115
SHADOW = (24, 24, 24, 255)  # FF1 PR's, in every one of its shadow pictures
Box = tuple[int, int, int, int]
Tip = tuple[float, float]


def solid(picture: Image.Image) -> Image.Image:
    return picture.getchannel("A").point(lambda a: 255 if a >= SOLID else 0)


def fingertip(row: Row, height: int) -> Tip:
    """Where in the picture the row's numbers put the fingertip: in pixels, one unit being a fifth of one."""
    x, y = (int(row[c]) / UNITS for c in CURSOR)
    return round(x - SHORT, 1), round(height // 2 - ABOVE - y, 1)


def first_column(body: Image.Image, row: int) -> int | None:
    """The body's first column at this height."""
    box = body.crop((0, row, body.width, row + 1)).getbbox()
    return box[0] if box else None


def stands(size: tuple[int, int], whole: Box, bare: Box, down: int) -> bool:
    """Is a drawing moved down by as much as it should be? ``whole``, ``bare``: where the ROM's picture has the drawing
    and the body. A boss goes down until its shadow or its feet meet the ground; one that hangs from the top stays."""
    if size != BOSS_SIZE or whole[1] == 0:
        return down == 0
    room = min(GROUND - whole[3], FEET - bare[3]) - down
    return room == 0 or (room < 0 and down == 0)


def dots(picture: Image.Image) -> dict[tuple[int, int], Any]:
    """What a picture shows: its pixels that are not clear, by place."""
    wide, data = picture.width, picture.get_flattened_data()
    return {(n % wide, n // wide): p for n, p in enumerate(data) if p[3]}


def expected(
    whole: Image.Image, bare: Image.Image, down: int, edge: bool
) -> tuple[dict[tuple[int, int], Any], dict[tuple[int, int], Any]]:
    """What the two pictures have to show. ``edge``: the one the ROM cuts off at its left."""
    drawn, body = dots(whole), dots(bare)
    both = body, {at: SHADOW for at in drawn if at not in body}
    shift = 1 if edge else 0
    out = []
    for part in both:
        want = {(x + shift, y + down): p for (x, y), p in part.items()}
        if edge:
            want |= {(0, y + down): p for (x, y), p in part.items() if x == 0}
        out.append(want)
    return out[0], out[1]


def ruled(rule: Row, told: Row, body: Image.Image, dark: int) -> tuple[int, int, int]:
    """The plugin's rule for a picture: rows lower, and the hand's two numbers. ``dark``: where the shadow ends."""
    feet = (body.getchannel("A").getbbox() or (0, 0, 0, 0))[3]
    room = body.height - feet
    down = min(room - rule["feet"], body.height - dark) if dark else room - told["free"]
    mask = body.getchannel("A").point(lambda a: 255 if a >= rule["solid"] else 0)
    _, top, _, low = mask.getbbox() or (0, 0, 0, 0)
    row = low - rule["nose_up"] if told["front"] else (top + low) // 2 - rule["above"]
    line = None
    for near in range(body.height):
        band = max(0, row - near), min(body.height, row + near + 1)
        if line := mask.crop((0, band[0], body.width, band[1])).getbbox():
            break
    left, _, right, _ = line or (0, 0, 0, 0)
    x = right + rule["nose"] + rule["short"] if told["front"] else left
    y = body.height // 2 - rule["above"] - row
    return (
        0 if told["hangs"] else max(0, down),
        x * rule["units"],
        y * rule["units"],
    )


class Hands:
    def __init__(self, mod: Path, gba: Path, export: Path) -> None:
        self.mod, self.gba = mod, gba
        self.pairs = Pairs(mod, gba, export)
        self.tables = self.pairs.tables
        self.tally = Tally(
            "hands at the body",
            "hands left whole",
            "copies' hands",
            "drawings",
            "shadows",
            "sizes",
            "places on the ground",
            "hands turned",
            "groups",
            "pictures told from another mod's",
            "the train without a column to spare",
            "bosses told for another mod's picture",
        )
        stands = soc_tally.told(mod, str(PACKS / "stands.json"))
        self.rule = stands.get("rule", {})
        named = [b["monster"] for b in stands.get("bosses", [])]
        self.told_twice = sorted({m for m in named if named.count(m) > 1})
        self.bosses = {b["monster"]: b for b in stands.get("bosses", [])}

    def rows(self) -> Iterator[tuple[str, Row, Row]]:
        for r in self.pairs.records(soc_names.MONSTER):
            if row := self.tables["monster.csv"].get(ADDED_FROM + r["id"]):
                yield f"{r['name']} (monster {row['id']})", r, row
            elif r["id"] >= FIRST_ADDED:
                self.tally.wrong(r["name"], "no row in monster.csv")

    def shipped(self, row: Row, part: str) -> tuple[Image.Image, str] | None:
        """A picture the mod ships for it, and how it is placed; none when it has the game's own."""
        group = self.tables["monster_asset.csv"][int(row["monster_asset_id"])][
            "group_name"
        ]
        found = list((self.mod / group).rglob(f"*_{part}.png"))
        if not found:
            return None
        how = found[0].with_suffix(".spritedata").read_text(encoding="utf-8")
        return Image.open(found[0]).convert("RGBA"), how

    def body(
        self, where: str, r: Row, shown: tuple[Image.Image, str], shadow: Any
    ) -> tuple[Image.Image, int]:
        """Where the monster is in the picture shipped, and how far the ROM's was lowered for it."""
        whole = Image.open(self.gba / r["sprite"]).convert("RGBA")
        bare = Image.open(self.gba / f"sprites/bodies/{r['id']:02x}.png").convert(
            "RGBA"
        )
        picture, how = shown
        empty = (0, 0, 0, 0)
        seen, drawn, body = (
            p.getchannel("A").getbbox() or empty for p in (picture, whole, bare)
        )
        down = seen[1] - body[1]
        right = stands(whole.size, drawn, body, down)
        what = f"the picture is moved down by {down}: where it should be"
        self.tally.hold("places on the ground", where, right, True, what)
        edge = r["id"] == TRAIN
        monster, ground = expected(whole, bare, down, edge)
        same = dots(picture) == monster
        self.tally.hold("drawings", where, same, True, "the picture is the ROM's")
        size = whole.width + (2 if edge else 0), whole.height
        placed = (
            f"Rect = [0,0,{size[0]},{size[1]}]\nPivot = [0.5,0]\nPixelsPerUnit = 1\n"
        )
        fits = picture.size == size and how.startswith(placed)
        if shadow is None:
            self.tally.wrong(where, "no shadow picture is shipped")
        else:
            same = dots(shadow[0]) == ground
            self.tally.hold("shadows", where, same, True, "the shadow is the ROM's")
            fits = fits and (shadow[0].size, shadow[1]) == (size, how)
        self.tally.hold("sizes", where, fits, True, f"both pictures are {size}")
        return solid(picture), down

    def compare(self) -> None:
        tips: dict[int, tuple[str, int, float]] = {}
        turned = {}
        for where, r, row in self.rows():
            shown = self.shipped(row, "C00")
            if shown is None and r["id"] >= FIRST_ADDED:
                self.tally.wrong(where, "no picture of its own is shipped")
                continue
            if shown is None:
                base = self.tables["monster.csv"][r["id"] + 1]
                got, want = ([x[c] for c in CURSOR] for x in (row, base))
                self.tally.hold("copies' hands", where, got, want)
                continue
            tip = fingertip(row, shown[0].height)
            shadow = self.shipped(row, "Shadow")
            self.at(where, r, tip, *self.body(where, r, shown, shadow))
            # the turned hand lies to the right of its fingertip, every other to the left
            ends = tip[0] - (0 if r["id"] == TRAIN else HAND)
            tips[int(row["id"])] = where, shown[0].width, ends
            if r["id"] == TRAIN:
                turned[str(row["id"])] = [int(row[c]) for c in CURSOR]
                self.no_column(int(row["id"]), where)
            self.told(where, int(row["id"]))
            self.stand(where, r, row, shown[0], shadow and shadow[0])
        kind = "bosses told for another mod's picture"
        self.tally.hold(kind, "others than the big ones", self.bosses, {})
        self.tally.hold(kind, "each told once", self.told_twice, [])
        own = {"feet": BOSS_SIZE[1] - FEET, "solid": SOLID, "units": UNITS}
        own |= {"short": SHORT, "above": ABOVE}
        said = {k: self.rule.get(k) for k in own}
        self.tally.hold(kind, "the rule's numbers", said, own)
        groups = soc_tally.told(self.mod, str(PACKS / "groups.json"))
        named = {
            r["id"]: [r["resistance_attribute"], r["resistance_condition"]]
            for r in soc_tally.table(self.mod, "monster.csv")
        }
        what = "the groups the plugin puts right in another's table"
        self.tally.hold("groups", what, groups.get("monsters"), named)
        have = soc_tally.told(self.mod, TURNED)
        self.tally.hold("hands turned", TURNED, have, turned)
        for party in soc_tally.table(self.mod, "monster_party.csv"):
            for n in SLOTS:
                if found := tips.get(int(party[f"monster{n}"])):
                    where, width, x = found
                    left = MIDDLE + int(party[f"monster{n}_x_position"]) - width // 2
                    begins = left + x
                    what = f"the hand begins {begins:g} pixels from the screen's edge"
                    self.tally.hold(
                        "hands left whole",
                        f"{where} in party {party['id']}",
                        begins >= 0,
                        True,
                        what,
                    )

    def told(self, where: str, monster: int) -> None:
        """What the plugin is told about a monster's two pictures, against the files themselves."""
        kind = "pictures told from another mod's"
        asset = self.tables["monster.csv"][monster]["monster_asset_id"]
        group = self.tables["monster_asset.csv"][int(asset)]["group_name"]
        said = [
            p
            for p in soc_tally.told(self.mod, str(PACKS / "pictures.json"))
            if p["group"] == group
        ]
        if len(said) != 1:
            self.tally.wrong(where, f"{len(said)} entries in pictures.json, for 1")
            return
        for part, name in (("body", "C00"), ("shadow", "Shadow")):
            address = said[0][part]
            file = self.mod / group / f"{address}.png"
            right = file.is_file() and address.endswith(f"/{group.upper()}_{name}")
            right = (
                right
                and said[0][f"{part}_sha256"]
                == hashlib.sha256(file.read_bytes()).hexdigest()
            )
            self.tally.hold(kind, f"{where}, {name}", right, True, "the file it names")
        empty = self.mod / said[0]["empty"]
        shadow = self.mod / group / f"{said[0]['shadow']}.png"
        both = all(
            f.is_file() and f.with_suffix(".spritedata").is_file()
            for f in (empty, shadow)
        )
        clear = both and not dots(Image.open(empty).convert("RGBA"))
        same = both and [
            (Image.open(f).size, f.with_suffix(".spritedata").read_bytes())
            for f in (empty, shadow)
        ]
        right = clear and bool(same) and same[0] == same[1]
        self.tally.hold(kind, f"{where}, none", right, True, "an empty one")

    def stand(
        self, where: str, r: Row, row: Row, body: Image.Image, shadow: Any
    ) -> None:
        """What the plugin is told of a big boss, and what its rule makes of the mod's own picture."""
        kind = "bosses told for another mod's picture"
        told = self.bosses.pop(int(row["id"]), None)
        whole = Image.open(self.gba / r["sprite"]).convert("RGBA")
        if whole.size != BOSS_SIZE:
            self.tally.hold(kind, where, told, None, "not one of the big ones")
            return
        if told is None or shadow is None:
            self.tally.wrong(where, "not in stands.json, or without a shadow")
            return
        hand = [int(row[c]) for c in CURSOR]
        empty = (0, 0, 0, 0)
        top, feet, dark = (
            (p.getchannel("A").getbbox() or empty) for p in (whole, body, shadow)
        )
        places = [
            [int(p["id"]), n] + [int(p[f"monster{n}_{c}_position"]) for c in ("x", "y")]
            for p in soc_tally.table(self.mod, "monster_party.csv")
            for n in SLOTS
            if p[f"monster{n}"] == str(row["id"])
        ]
        want = {
            "hand": hand,
            "places": places,
            "hangs": top[1] == 0,
            "front": r["id"] == TRAIN,
            "free": body.height - max(feet[3], dark[3]),
        }
        have = {k: told.get(k) for k in want}
        self.tally.hold(kind, where, have, want, "what it is told")
        self.tally.hold(kind, f"{where}, parties", len(places), 1)
        asset = self.tables["monster.csv"][int(row["id"])]["monster_asset_id"]
        group = self.tables["monster_asset.csv"][int(asset)]["group_name"]
        file = self.mod / group / f"{told['body']}.png"
        same = file.is_file() and told["body_sha256"] == (
            hashlib.sha256(file.read_bytes()).hexdigest()
        )
        same = same and (self.mod / group / f"{told['shadow']}.png").is_file()
        self.tally.hold(kind, f"{where}, files", same, True, "the files it names")
        got = ruled(self.rule, told, body, dark[3])
        self.tally.hold(kind, f"{where}, by the rule", got, (0, *hand))

    def no_column(self, monster: int, where: str) -> None:
        """The rows the plugin takes for a picture as wide as the ROM's: its left end where the mod's own has it."""
        kind = "the train without a column to spare"
        edge = soc_tally.told(self.mod, str(PACKS / "edge.json"))
        rows = list(soc_tally.table(self.mod, "monster_party.csv"))
        own = [p for p in rows if str(monster) in (p[f"monster{n}"] for n in SLOTS)]
        want = []
        for party in own:
            moved = dict(party)
            for n in SLOTS:
                if party[f"monster{n}"] == str(monster):
                    at = f"monster{n}_x_position"
                    moved[at] = str(int(party[at]) - 1)
            want.append(moved)
        table = self.mod / PACKS / "edge" / edge.get("table", "-")
        have = []
        if table.is_file():
            with table.open(encoding="utf-8", newline="") as f:
                have = list(csv.DictReader(f))
        self.tally.hold(kind, where, have, want, "the party's row, one column left")
        lines = [",".join(p.values()) for p in own]
        self.tally.hold(kind, f"{where}, for", edge.get("lines"), lines)
        self.tally.hold(kind, f"{where}, as wide as", edge.get("width"), ROM_WIDTH)

    def at(self, where: str, r: Row, tip: Tip, body: Image.Image, down: int) -> None:
        x, y = tip
        if r["id"] == TRAIN:
            # its picture begins a column further left than the ROM's
            want = ROM_TIP[0] + 1, ROM_TIP[1] + down
            right, what = tip == want, f"the fingertip at {tip}, the ROM's at {want}"
        elif want := GAMES_TIP.get(r["id"]):
            right, what = tip == want, f"the fingertip at {tip}, the game's at {want}"
        else:
            first = first_column(body, round(y))
            box = body.getbbox() or (0, 0, 0, 0)
            level = abs((box[1] + box[3]) // 2 - ABOVE - y) <= LEVEL
            right = first is not None and round(first - x) in GAP and level
            what = f"the fingertip at {tip}, the body at {box}, from {first} there"
        self.tally.hold("hands at the body", where, right, True, what)


def compare(mod: Path, gba: Path, export: Path) -> Result:
    hands = Hands(mod, gba, export)
    hands.compare()
    return hands.tally.result()


def main(argv: list[str] | None = None) -> int:
    return soc_tally.run(compare, __doc__, ("gba", "export"), argv)


if __name__ == "__main__":
    sys.exit(main())
