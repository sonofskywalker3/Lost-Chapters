"""Whose picture a built person wears, against the person Dawn of Souls draws there (``soc_people_cmp``).

Three kinds of picture, by the decisions of 2026-11-30 (a character FF1 PR has is FF1 PR's own; one it lacks is Dawn
of Souls'; one whose colours mean something is FF1 PR's in those colours):

- **FF1 PR's own.** Which of its people is which of Dawn of Souls' is learnt from the maps both games have: a base
  map of the ROM and FF1 PR's are paired by where their people stand, and everybody on the same cell votes. The few
  who stand alone on a map, where no pairing is sure, are written out here (``ALONE``). Dawn of Souls' own colour
  variants of a person (the same drawing) are that person.
- **Dawn of Souls' own.** The built picture is the ROM's, pixel for pixel.
- **FF1 PR's in other colours.** Which built sprite is whose is written out (``RECOLOURED``); the built picture's
  colours have to be near those the ROM draws that person in, and it has to be a person Dawn of Souls itself draws as
  a colour variant.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from functools import cached_property
from pathlib import Path
from typing import Any

import soc_languages_keys as keys
from PIL import Image
from soc_languages_walk import Thing, objects_of
from soc_tally import read

Cell = tuple[int, int]
Shape = tuple[tuple[int, int], bytes]

PEOPLE = (6, 10, 17)  # an object's type: a person, an effect, a shop's keeper
BASE_MAPS = range(0x78)  # Dawn of Souls' maps FF1 PR has too
SURE = 3  # people on the same cells, for two maps to be the same
OWN_FIRST = 20100  # the mod's own sprites
STILL = "Default_00"
# people of Soul of Chaos who stand alone on the base maps: the ROM's sprite -> FF1 PR's object
ALONE = {
    0x29: 64,  # the faerie
    0x2B: 78,  # the robot
    0x35: 21,  # who sells items: a man
    0x42: 24,  # who keeps an inn: a woman
    0x43: 89,  # the priest
    0x45: 56,  # Bikke
    0x5A: 120,  # Excalibur
    0x66: 80,  # the giant
    0x7C: 113,  # the dark orb a boss waits in
}
# the fiends' statues at the entrances: made grey from FF1 PR's fiends, Lich first
STATUES = {0x67: 20000, 0x68: 20001, 0x69: 20002, 0x6A: 20003}
# told by their colours: the undead (king, queen, townsfolk), Dark Bahamut, the stone townsfolk, the trickster
RECOLOURED = {
    0x23: "n200",
    0x3F: "n201",
    0x65: "n202",
    0x87: "n203",
    0x8C: "n204",
    0x88: "n205",
    0x8E: "n206",
    0x89: "n207",
    0x8A: "n208",
    0x8D: "n209",
    0x8B: "n210",
    0x2A: "n211",
}
MERMAIDS = {0x1A: "n239", 0x1C: "n240", 0x1D: "n241", 0x1E: "n242"}
MERMAIDS_TOLD_BY_COLOUR = 0x96  # the floor whose hints name them
DANCERS = range(0x04, 0x0A)
SPINS = ("n237", "n238")  # FF1 PR's dancer turning on the spot, either way
DARK = 60  # of 255: too dark for a colour to tell
NEAR = 0.2  # how far a picture's colours are from the ROM's on average (red, green, blue: 0 to 3)


def _picture(path: Path) -> Image.Image:
    with Image.open(path) as im:
        return im.convert("RGBA")


def pixels(picture: Image.Image) -> list[tuple[int, int, int, int]]:
    raw = picture.tobytes()
    return [tuple(raw[n : n + 4]) for n in range(0, len(raw), 4)]  # type: ignore[misc]


def drawn(picture: Image.Image) -> list[tuple[int, int, int, int]]:
    """The pixels, whatever lies under a clear one left out."""
    return [p if p[3] else (0, 0, 0, 0) for p in pixels(picture)]


def _hue(colour: tuple[int, ...]) -> tuple[float, ...]:
    """A colour at full brightness: what stays of it in the light and in the shade."""
    most = max(*colour[:3], 1)
    return tuple(c / most for c in colour[:3])


def farness(picture: Image.Image, colours: set[tuple[float, ...]]) -> float:
    """How far a picture's colours are from the nearest of ``colours``, on average."""
    seen = Counter(p[:3] for p in pixels(picture) if p[3] and max(p[:3]) > DARK)
    far = sum(
        n * min(sum(abs(a - b) for a, b in zip(_hue(c), d)) for d in colours)
        for c, n in seen.items()
    )
    return far / max(seen.total(), 1)


def people_of(path: Path) -> dict[Cell, Thing]:
    return {
        t.cell: t
        for t in objects_of(path, read(path), None)
        if t.values.get("object_type") in PEOPLE
    }


def partner(
    people: dict[Cell, Any], maps: dict[str, dict[Cell, Thing]]
) -> tuple[str, Cell] | None:
    """The map of FF1 PR's these people stand on, and how far it is moved: None when it is not sure."""
    score: Counter[tuple[str, Cell]] = Counter()
    for name, there in maps.items():
        moved = Counter((a[0] - b[0], a[1] - b[1]) for a in there for b in people)
        for by, n in moved.most_common(2):
            score[name, by] = n
    top = [*score.most_common(2), (("", (0, 0)), 0), (("", (0, 0)), 0)]
    (best, n), (_, second) = top[:2]
    return best if n >= SURE and n > second else None


class Looks:
    """The pictures of both games' people."""

    def __init__(self, mod: Path, gba: Path, export: Path) -> None:
        self.mod, self.gba, self.export = mod, gba, export
        self.sprites = gba / "sprites" / "field"
        self.names = {
            int(r["id"]): r["asset_name"] for r in keys.rows(mod, "mapobject.csv")
        }
        self.twins = self._votes()

    def _votes(self) -> dict[int, set[int]]:
        twins: dict[int, set[int]] = defaultdict(set)
        files = self.export.rglob("entity_default.json")
        maps = {p.parent.name: people_of(p) for p in files}
        for number in BASE_MAPS:
            path = self.gba / "maps" / f"{number:02x}.json"
            npcs = read(path).get("npcs", []) if path.is_file() else []
            people = {(n["x"], n["y"]): n for n in npcs}
            if not (found := partner(people, maps)):
                continue
            name, (dx, dy) = found
            for (x, y), npc in people.items():
                if t := maps[name].get((x + dx, y + dy)):
                    twins[npc["sprite"]].add(t.values.get("asset_id") or 0)
        return dict(twins)

    @cached_property
    def index(self) -> dict[int, dict[str, Any]]:
        return {e["id"]: e for e in read(self.sprites / "index.json")}

    def _rom(self, sprite: int, frame: int) -> Image.Image:
        return _picture(self.sprites / f"{sprite:02x}_{frame}.png")

    def shape(self, sprite: int) -> Shape:
        picture = self._rom(sprite, 0)
        return picture.size, picture.getchannel("A").tobytes()

    @cached_property
    def drawings(self) -> dict[Shape, set[int]]:
        """The ROM's sprites that are one drawing in several colours."""
        out: dict[Shape, set[int]] = defaultdict(set)
        for sprite in self.index:
            out[self.shape(sprite)].add(sprite)
        return dict(out)

    def variants(self, sprite: int) -> set[int]:
        return self.drawings[self.shape(sprite)]

    def _built(self, asset: int) -> list[Path]:
        return sorted((self.mod / self.names.get(asset, "-")).rglob("*.png"))

    def theirs(self, sprite: int) -> set[int]:
        """FF1 PR's objects that are this person."""
        known = self.twins | {s: {asset} for s, asset in ALONE.items()}
        if sprite in known:
            return known[sprite]
        return set().union(*(known.get(s, set()) for s in self.variants(sprite)))

    def lies_still(self, sprite: int) -> bool:
        """One drawn in single pictures: a robot in pieces, which lies as it is posed and faces nowhere."""
        return all(len(state) == 1 for state in self.index[sprite]["states"])

    def fault(
        self, sprite: int, asset: int, number: int, pose: int | None = None
    ) -> str:
        """What is wrong with this look for that person of map ``number`` (empty: nothing)."""
        if sprite in STATUES:
            return "" if asset == STATUES[sprite] else "is not its fiend's statue"
        told = RECOLOURED.get(sprite)
        if number == MERMAIDS_TOLD_BY_COLOUR:
            told = told or MERMAIDS.get(sprite)
        name = self.names.get(asset, "")
        if told:
            return self._recoloured(sprite, asset, name, told)
        if asset < OWN_FIRST:
            own = self.theirs(sprite)
            return "" if own == {asset} else f"FF1 PR's is {sorted(own)}"
        if sprite in DANCERS:
            return "" if any(s in name for s in SPINS) else "is no dancer of FF1 PR's"
        if sprite in self.twins or sprite in ALONE:
            return f"FF1 PR has this person: {sorted(self.theirs(sprite))}"
        still = [p for p in self._built(asset) if p.stem == STILL]
        shown = [drawn(_picture(p)) for p in still]
        # as it is posed, or as it stands at first: facing down
        frame = self.index[sprite]["states"][0][0]
        if pose is not None and self.lies_still(sprite):
            frame = pose
        own = drawn(self._rom(sprite, frame))
        return "" if own in shown else f"is not the ROM's own picture {frame}"

    def _recoloured(self, sprite: int, asset: int, name: str, told: str) -> str:
        if told not in name:
            return f"is not the one in this person's colours (mo_ff1_{told}_c00)"
        if self.variants(sprite) == {sprite}:
            return "is recoloured, and the ROM draws nobody else so"
        colours = {
            _hue(p)
            for n in range(self.index[sprite]["frames"])
            for p in pixels(self._rom(sprite, n))
            if p[3]
        }
        far = [farness(_picture(p), colours) for p in self._built(asset)]
        if not far or sum(far) / len(far) > NEAR:
            return f"is in other colours than the ROM's (off by {far and max(far)})"
        return ""
