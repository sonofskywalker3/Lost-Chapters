"""Compare what each package.json and key list of a built Soul of Chaos names with the files that are there.

    uv run python scripts/soc_package_cmp.py <mod> --export <FF1 PR's export>

FF1 PR finds a map's files through its group's ``package.json`` and through the group's keys; a file that is there and
not named is never loaded. The rules are those that the game's own 47 packages all keep, and they are held to both
the game's and the mod's:

- **Pictures**: a picture that a map's tile layers draw with is one of its package's textures.
- **Files**: each file of a map (tiles, collision, things, scripts and the other layers) is named by its map's entry,
  and by the group's keys.
- **Names**: what an entry names is there, in the mod or in the game.
- **The game's own**: a package that takes the place of the game's still names all that the game's did.
- **Maps**: each map of the mod's table has an entry in its group's package.

Exit 1 when one differs, or when there is nothing to compare.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from typing import Any

import soc_tally
from soc_tally import Result, Tally, read

PACKAGE = "package.json"
PACKAGES = f"map_*/Assets/GameAssets/Serial/Res/Map/*/{PACKAGE}"
KEYS = "plugin-keys/*.json"
JSON, NAME, TILES = ".json", "name", "tilemap"

Entry = tuple[str, str, str]  # the map (none for a picture), what it is, the file named


def entries(package: dict[str, Any]) -> Iterator[Entry]:
    """All that a package names."""
    for picture in package["texture"]:
        yield "", picture[NAME], picture["asset"]
    for m in package["map"]:
        for layer, value in m.items():
            if layer == NAME:
                continue
            if isinstance(value, str):
                yield m[NAME], layer, value
            else:
                yield from ((m[NAME], e[NAME], e["asset"]) for e in value)


def files_beside(package: Path) -> set[str]:
    """The files of a package's folder, as a package names them."""
    here = package.parent
    return {
        p.relative_to(here).with_suffix("").as_posix()
        for p in here.rglob("*")
        if p.is_file() and p != package
    }


def pictures(tilemap: Path) -> set[str]:
    """The pictures that a map's tile layers draw with."""
    return {PurePosixPath(s["image"]).stem for s in read(tilemap)["tilesets"]}


class Packages:
    def __init__(self, mod: Path, export: Path) -> None:
        self.mod, self.export = mod, export
        self.tally = Tally(
            *("pictures", "files", "keys", "names", "of the game's own", "maps")
        )
        self.named: dict[str, set[str]] = {}  # a group -> the maps in its package

    def all(self) -> None:
        for path in sorted(self.mod.glob(PACKAGES)):
            self.package(path)
        for row in soc_tally.table(self.mod, "map.csv"):
            there = row["map_name"] in self.named.get(row["asset_name"], ())
            what = "an entry in its group's package"
            self.tally.hold("maps", row["map_name"], there, True, what)

    def package(self, path: Path) -> None:
        group, inside = path.relative_to(self.mod).parts[0], path.relative_to(self.mod)
        package, own = read(path), self.export / inside
        said = list(entries(package))
        self.named[group] = {m[NAME] for m in package["map"]}
        have = files_beside(path)
        game = files_beside(own) if own.is_file() else set()
        self.drawn(path, package, group)
        by_map = {(m, asset) for m, _, asset in said}
        for file in sorted(have):
            of = file.partition("/")[0] if "/" in file else ""
            what = f"{file}, named by its package"
            self.tally.hold("files", group, (of, file) in by_map, True, what)
        self.keyed(path, group, have)
        for m, name, asset in said:
            what = f"{m} {name}, {asset}, there"
            self.tally.hold("names", group, asset in have | game, True, what)
        if own.is_file():
            for entry in entries(read(own)):
                what = f"the game's own {' '.join(entry)}, named"
                self.tally.hold("of the game's own", group, entry in said, True, what)

    def drawn(self, path: Path, package: dict[str, Any], group: str) -> None:
        textures = {t[NAME] for t in package["texture"]}
        for m in package["map"]:
            tiles = path.parent / f"{m[TILES]}{JSON}"
            if tiles.is_file():
                for picture in sorted(pictures(tiles)):
                    what = f"{picture}, a texture of the package of {group}"
                    self.tally.hold(
                        "pictures", m[NAME], picture in textures, True, what
                    )

    def keyed(self, path: Path, group: str, have: set[str]) -> None:
        here = path.parent.relative_to(self.mod / group).as_posix()
        keys = {
            value: key
            for f in (self.mod / group).glob(KEYS)
            for key, value in zip(read(f)["keys"], read(f)["values"], strict=True)
        }
        for file in sorted(have):
            key = keys.get(f"{here}/{file}")
            self.tally.hold("keys", group, key, file, f"the key of {file}")


def compare(mod: Path, export: Path) -> Result:
    packages = Packages(mod, export)
    packages.all()
    return packages.tally.result()


def main(argv: list[str] | None = None) -> int:
    return soc_tally.run(compare, __doc__, ("export",), argv)


if __name__ == "__main__":
    sys.exit(main())
