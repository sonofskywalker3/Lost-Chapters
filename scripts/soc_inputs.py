"""The player's files the Soul of Chaos build reads: the export of FF1 PR, the Dawn of Souls extract and the
game's own bundles. A build with a part of them missing would write a mod without the pieces made from
that part, so ``check`` looks at all of them before the build starts, and a reader that finds a file
missing raises ``MissingInput``. ``explain`` says which files, and how to get them."""

from __future__ import annotations

import csv
import errno
import json
import os
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from pr_bundles import BUNDLE_SUFFIX, bundle_file

BUNDLES = "FINAL FANTASY_Data/StreamingAssets/aa/StandaloneWindows64"
FF4_BUNDLES = "FINAL FANTASY IV_Data/StreamingAssets/aa/StandaloneWindows64"
FLAME_GROUP, KAIPO_GROUP = (
    "mo_ff4_b026_c00",
    "map_20030",
)  # the bosses' blue flame, Kaipo
NEEDED = "the build needs this file"

MASTER = "master"
MASTER_TABLES = "master/Assets/GameAssets/Serial/Data/Master"
# groups with an asset_name column's place in a table: every map group, every field sprite
GROUP_TABLES = ("map.csv", "mapobject.csv")
OTHER_GROUPS = (MASTER, "map_script")
TEXT_DATA = "Assets/GameAssets/Serial/Data"
# text group -> its folder there: the Xbox app copy's and Steam's; a game has one of them
TEXT_GROUPS = (("message_xbox", "MessageXbox"), ("message", "Message"))
FIELD_SPRITES = "mo_"
NAMED_GROUPS = (
    "map_",
    FIELD_SPRITES,
)  # mapobject.csv names effects too, which are not read
# what an exporter may write for a key: a field sprite's picture alone does not say where it stands
TEXT_SUFFIXES = frozenset({".json", ".csv", ".txt", ".bytes"})
ANY_SUFFIXES = TEXT_SUFFIXES | {".png", ".spritedata", ".atlas"}
FIELD_SUFFIXES = frozenset({".json", ".spritedata"})

# the extract's count of each kind (manifest.json) -> the files that hold it
MANIFEST = "manifest.json"
EXTRACT_FILES = {
    "maps": "maps/[0-9a-f][0-9a-f].json",
    "tilesets": "tilesets/*.json",
    "events": "events/*.json",
    "ai": "ai/*.json",
    "monster_sprites": "sprites/monsters/*.png",
    "monster_bodies": "sprites/bodies/*.png",
    "battle_backgrounds": "backgrounds/*.png",
}
EXTRACT_SINGLES = (
    "armor.json",
    "dungeons.json",
    "encounters.json",
    "event_items.json",
    "formations.json",
    "items.json",
    "monsters.json",
    "shops.json",
    "spells.json",
    "weapons.json",
    "sky/clouds.json",
    "text/msgset_ids.json",
    "text/msgsets.json",
)
# what the build reads as "none there" when the extract's file lacks it: one made before it had it
EXTRACT_FIELDS = {
    "dungeons.json": ("alternate_map", "beaver_task", "dragon_trial", "npc_deals"),
    "encounters.json": ("terrain_classes", "terrain_maps", "terrain_rates"),
}
MANIFEST_FIELD = "languages"  # what the ROM holds, its own first
LANGUAGE_FILE = "text/lang/{}.json"
LANGUAGE_FIELDS = ("chest_gil",)
MAP_FIELD = "terrain"
SKIES = "sky/clouds_*.png"
OLD = "(from an older extract: no {})"
FIELD_INDEX = "sprites/field/index.json"
LISTED = 12  # missing files named in the message; the rest are counted

GET_EXPORT = (
    'write the export again with every group: uv run python scripts/pr_export.py --game "<game folder>" '
    '--out <export> --groups "*"'
)
GET_EXTRACT = (
    'extract the ROM again: uv run python scripts/legacy/ff1 extract "<Dawn of Souls ROM>" '
    "<gba folder> --all"
)
GET_GAME = (
    'give the game\'s own folder, --game "<game folder>" (the one that holds "FINAL FANTASY_Data": the '
    'Xbox app\'s "Content", Steam\'s "FINAL FANTASY PR"), and repair the game if the file is not in it'
)
GET_FF4 = "--ff4 is FF4 PR's own folder; leave it out to build without FF4's pictures"


class MissingInput(FileNotFoundError):
    """Files the build needs that are not in the player's folders."""

    def __init__(
        self, path: Path, why: str = NEEDED, more: Iterable[Path] = ()
    ) -> None:
        super().__init__(errno.ENOENT, why, str(path))
        self.paths = [path, *more]


def need(path: Path, why: str = NEEDED) -> Path:
    if not path.exists():
        raise MissingInput(path, why)
    return path


def need_some(folder: Path, pattern: str, why: str = NEEDED) -> list[Path]:
    """The files of ``folder`` that match, sorted; at least one."""
    found = sorted(folder.glob(pattern))
    if not found:
        raise MissingInput(folder / pattern, why)
    return found


def text_groups(export: Path) -> list[tuple[str, str]]:
    """The text groups the export has, with their folder under ``TEXT_DATA``."""
    found = [(g, folder) for g, folder in TEXT_GROUPS if (export / g).is_dir()]
    if not found:
        raise MissingInput(export / TEXT_GROUPS[0][0], "the game's text")
    return found


def bundle(game: Path, group: str, under: str = BUNDLES) -> Path:
    """The game's own bundle of an asset group."""
    if path := bundle_file(game / under, group):
        return path
    raise MissingInput(game / under / f"{group}{BUNDLE_SUFFIX}")


@dataclass(frozen=True)
class Inputs:
    """The folders a build was given."""

    export: Path
    gba: Path | None = None
    game: Path | None = None
    ff4: Path | None = None

    def how_to_get(self, path: Path) -> str:
        """What to do about a missing file: by the folder it belongs in, the innermost first."""
        ways = [
            (len(folder.absolute().parts), way)
            for folder, way in (
                (self.gba, GET_EXTRACT),
                (self.export, GET_EXPORT),
                (self.ff4, GET_FF4),
                (self.game, GET_GAME),
            )
            if folder is not None and _inside(path, folder)
        ]
        return max(ways, default=(0, "give the build a folder that has it"))[1]

    def lacks(self, error: FileNotFoundError) -> bool:
        """Whether the file the error is about belongs in these folders (else it is the build's own:
        its output, a program)."""
        if isinstance(error, MissingInput):
            return True
        folders = [f for f in (self.export, self.gba, self.game, self.ff4) if f]
        name = error.filename
        return bool(name) and any(_inside(Path(name), f) for f in folders)


def _inside(path: Path, folder: Path) -> bool:
    try:
        return Path(os.path.abspath(path)).is_relative_to(os.path.abspath(folder))
    except ValueError:  # another drive
        return False


def explain(inputs: Inputs, error: FileNotFoundError) -> str:
    """The message for missing files: each way to get them once, with the files it gives."""
    if isinstance(error, MissingInput):
        missing, why = error.paths, error.strerror
    else:  # a reader's own open() of a file that is not there
        missing, why = [Path(error.filename)], NEEDED
    by_way: dict[str, list[Path]] = {}
    for path in missing:
        by_way.setdefault(inputs.how_to_get(path), []).append(path)
    parts = []
    for way, paths in by_way.items():
        named = "".join(f"\n  {p}" for p in paths[:LISTED])
        more = len(paths) - LISTED
        named += f"\n  and {more} more" if more > 0 else ""
        parts.append(f"missing: {why}{named}\n{way}")
    return "\n".join(parts)


def _column(path: Path, column: str) -> list[str]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [r[column] for r in csv.DictReader(f)]


def export_groups(export: Path) -> list[str]:
    """The groups the build reads: the tables, the scripts, the text, and every map group and field
    sprite the game's tables name."""
    text = [g for g, _ in TEXT_GROUPS if (export / g).is_dir()] or [TEXT_GROUPS[0][0]]
    named = [
        g
        for table in GROUP_TABLES
        for g in _column(export / MASTER_TABLES / table, "asset_name")
        if g.startswith(NAMED_GROUPS)
    ]
    return list(dict.fromkeys([*OTHER_GROUPS, *text, *named]))


def group_gaps(folder: Path) -> Iterator[Path]:
    """What a group of the export lacks: a file for each asset its key list names. The atlas of a
    field sprite (the asset named as its folder) is not a file in every export, and is not read."""
    keys = folder / "keys" / "Export.json"
    if not keys.is_file():
        yield keys
        return
    field = folder.name.startswith(FIELD_SPRITES)
    wanted = FIELD_SUFFIXES if field else ANY_SUFFIXES
    have = {
        p.relative_to(folder).with_suffix("").as_posix().lower()
        for p in folder.rglob("*")
        if p.suffix in wanted
    }
    for asset in json.loads(keys.read_text(encoding="utf-8-sig"))["values"]:
        parts = asset.lower().split("/")
        if asset.lower() in have or (field and parts[-1] == parts[-2]):
            continue
        yield folder / (f"{asset}.spritedata" if field else asset)


def rom_languages(gba: Path) -> tuple[str, ...]:
    """The languages the extracted ROM holds; the first is the one the build's lines are made in."""
    path = need(gba / MANIFEST)
    held = json.loads(path.read_text(encoding="utf-8")).get(MANIFEST_FIELD)
    if not held:
        raise MissingInput(gba / f"{MANIFEST} {OLD.format(MANIFEST_FIELD)}")
    return tuple(held)


def export_gaps(export: Path) -> list[Path]:
    tables = [export / MASTER_TABLES / t for t in GROUP_TABLES]
    if missing := [t for t in tables if not t.is_file()]:
        return missing
    return [gap for g in export_groups(export) for gap in group_gaps(export / g)]


def _older_files(gba: Path) -> Iterator[Path]:
    """The extract's files that lack what a later extract holds in them."""
    texts = {LANGUAGE_FILE.format(lang): LANGUAGE_FIELDS for lang in rom_languages(gba)}
    for name, fields in {**EXTRACT_FIELDS, **texts}.items():
        path = gba / name
        if path.is_file():
            held = json.loads(path.read_text(encoding="utf-8"))
            if old := [f for f in fields if f not in held]:
                yield gba / f"{name} {OLD.format(', '.join(old))}"
    for path in gba.glob(EXTRACT_FILES["maps"]):
        if MAP_FIELD not in json.loads(path.read_text(encoding="utf-8")):
            yield path.with_name(f"{path.name} {OLD.format(MAP_FIELD)}")


def _tileset_gaps(gba: Path) -> Iterator[Path]:
    """The pictures the tilesets name, their animations' frames among them. A tileset without an
    animation says so by naming none, so only an extract with none at all is known to be old."""
    folder = gba / "tilesets"
    sheets = [json.loads(p.read_text(encoding="utf-8")) for p in folder.glob("*.json")]
    moving = [g for s in sheets if s.get("animation") for g in s["animation"]["groups"]]
    if sheets and not moving:
        yield folder / f"*.json {OLD.format('animation')}"
    there = {p.name for p in folder.glob("*.png")}
    named = [s["image"] for s in sheets]
    named += [name for g in moving for name in g["frames"].values()]
    yield from (folder / name for name in named if name not in there)


def extract_gaps(gba: Path, maps: Iterable[str] = ()) -> list[Path]:
    """What the ROM extract lacks: the files its own manifest counts, each field sprite's pictures,
    and ``maps``, the main game's maps the tiles are learned from (only ``--all`` writes them)."""
    manifest = gba / MANIFEST
    if not manifest.is_file():
        return [manifest]
    said = json.loads(manifest.read_text(encoding="utf-8"))
    counts = said["counts"]
    if not said.get(MANIFEST_FIELD):
        return [gba / f"{MANIFEST} {OLD.format(MANIFEST_FIELD)}"]
    texts = [LANGUAGE_FILE.format(lang) for lang in said[MANIFEST_FIELD]]
    singles = (*EXTRACT_SINGLES, *texts)
    gaps = [gba / name for name in singles if not (gba / name).is_file()]
    for kind, pattern in EXTRACT_FILES.items():
        have = sum(1 for _ in gba.glob(pattern))
        if not have or have < counts.get(kind, 0):
            gaps.append(gba / f"{pattern} ({have} of {counts.get(kind)})")
    if len(list(gba.glob(SKIES))) < counts.get("cloud_layers", 1):
        gaps.append(gba / SKIES)
    gaps += [p for m in maps if not (p := gba / "maps" / f"{m}.json").is_file()]
    gaps += [*_older_files(gba), *_tileset_gaps(gba)]
    index = gba / FIELD_INDEX
    if not index.is_file():
        return [*gaps, index]
    pictures = {p.name for p in index.parent.glob("*.png")}
    gaps += [
        index.parent / name
        for e in json.loads(index.read_text(encoding="utf-8"))
        for k in range(e["frames"])
        if (name := f"{e['id']:02x}_{k}.png") not in pictures
    ]
    return gaps


def bundle_gaps(inputs: Inputs) -> list[Path]:
    """The bundles the game lacks: its map groups' and field sprites' (the build redraws some of each),
    and with FF4 the two it gives."""
    assert inputs.game is not None
    folder = inputs.game / BUNDLES
    if not folder.is_dir():
        return [folder]
    wanted: list[tuple[Path, str]] = []
    if (inputs.export / MASTER_TABLES / GROUP_TABLES[0]).is_file():
        groups = [g for g in export_groups(inputs.export) if g.startswith(NAMED_GROUPS)]
        wanted = [(folder, g) for g in groups]
    if inputs.ff4 is not None:
        wanted += [(inputs.ff4 / FF4_BUNDLES, g) for g in (FLAME_GROUP, KAIPO_GROUP)]
    return [f / f"{g}{BUNDLE_SUFFIX}" for f, g in wanted if not bundle_file(f, g)]


def check(inputs: Inputs, maps: Iterable[str] = ()) -> None:
    """Stop with every file the build would miss, before it starts."""
    assert inputs.gba is not None and inputs.game is not None
    gaps = [*export_gaps(inputs.export), *extract_gaps(inputs.gba, maps)]
    gaps += bundle_gaps(inputs)
    if gaps:
        raise MissingInput(gaps[0], more=gaps[1:])
