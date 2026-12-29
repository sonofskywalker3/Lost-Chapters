"""Export a Pixel Remaster's data offline, in the layout the builders read.

Magicite's in-game export needs the game started with Magicite installed; this reads the game's
own bundles with UnityPy instead, so nothing is started and nothing in the game folder changes.

The layout is Magicite's: ``<out>/<group>/<asset path><ext>`` for every asset the game's index
(``AssetsPath.json``, group ``assetspath``) lists in the group, and ``<out>/<group>/keys/Export.json``
with the group's ``{"keys": [...], "values": [...]}``. The index itself is written too, at
``<out>/assetspath/Assets/GameAssets/AssetsPath.json``.

Differences from a Magicite export (FF1 PR 1.2.1.0's, ``games/ff1-store/export``):
- a texture is written as the game's real picture; Magicite's export of a map atlas is a
  placeholder of one colour;
- a sprite's ``.spritedata`` gives its place in its own picture, which ``--sprites`` writes: an
  atlas's picture (``sactx-...``) is not in the index, so it is not written and not named;
- no ``.spritedata`` is written in a ``map_*`` group: FF1-FF4 hang on the ones Magicite writes there;
- only the groups asked for are written (by default the tables, the text and every map group;
  the Soul of Chaos build reads the whole game: ``--groups "*"``).

    uv run python scripts/pr_export.py --game "<Content folder>" --out <export folder>
    uv run python scripts/pr_export.py --game "<Content folder>" --out games/ff1-store/export --groups "*"
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import logging
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path, PurePosixPath
from typing import Any

from pr_bundles import bundle_file

log = logging.getLogger("pr_export")

BUNDLES_UNDER_DATA = "StreamingAssets/aa/StandaloneWindows64"
INDEX_GROUP = "assetspath"
INDEX_NAME = "AssetsPath"
KEYS_FILE = "Export.json"
DEFAULT_GROUPS = ("master", "message", "message_xbox", "map_*")
BOM = "\ufeff"
BOM_BYTES = BOM.encode("utf-8")
TEXT_TYPE = "TextAsset"
TEXTURE_TYPE = "Texture2D"
SPRITE_TYPE = "Sprite"
SPRITES_FILE = "sprites.json"  # beside a group's sprites, with --sprites
SPRITEDATA_SUFFIX = ".spritedata"
SPRITEDATA = "Rect = [{rect}]\nPivot = [{pivot}]\nPixelsPerUnit = {ppu:.8g}\nBorder = [{border}]\n"
MAP_GROUPS = "map_*"  # no .spritedata here: a map's atlas must not load as a sprite


def bundles_dir(game: Path) -> Path:
    """The bundle folder of the game in the folder ``game`` (its one ``*_Data``)."""
    for data in sorted(game.glob("*_Data")):
        folder = data / BUNDLES_UNDER_DATA
        if folder.is_dir():
            return folder
    raise FileNotFoundError(f"no *_Data/{BUNDLES_UNDER_DATA} under {game}")


def parse_index(text: str) -> dict[str, dict[str, str]]:
    """``AssetsPath.json`` as group -> key -> asset path (no extension)."""
    data = json.loads(text.lstrip(BOM))
    out: dict[str, dict[str, str]] = {}
    for group, body in zip(data["keys"], data["values"]):
        inner = json.loads(body) if isinstance(body, str) else body
        out[group] = dict(zip(inner["keys"], inner["values"]))
    return out


def choose_groups(index: dict[str, Any], patterns: Iterable[str]) -> list[str]:
    patterns = list(patterns)
    return sorted(g for g in index if any(fnmatch.fnmatchcase(g, p) for p in patterns))


def keys_body(assets: dict[str, str]) -> dict[str, list[str]]:
    return {"keys": list(assets), "values": list(assets.values())}


def text_bytes(script: str | bytes) -> bytes:
    """A TextAsset's content as the bytes to write (UnityPy gives str with surrogate escapes),
    without the byte-order mark some of the game's files start with: Magicite's export has none,
    and a table's first header would carry it."""
    raw = (
        script
        if isinstance(script, bytes)
        else script.encode("utf-8", "surrogateescape")
    )
    return raw.removeprefix(BOM_BYTES)


def bundle_assets(path: Path) -> Iterator[tuple[str, str, Any]]:
    """(asset path with extension or bare name, type name, object) for a bundle's text assets,
    textures and, after them, sprites. A texture is not always in the container by its path (FF2's
    map atlases are not), so every texture and sprite is also given under its own name."""
    import UnityPy

    env = UnityPy.load(str(path))
    for name, obj in env.container.items():
        if obj.type.name in (TEXT_TYPE, TEXTURE_TYPE):
            yield name, obj.type.name, obj
    for obj in env.objects:
        if obj.type.name == TEXTURE_TYPE:
            yield obj.read().m_Name, TEXTURE_TYPE, obj
    for name, obj in env.container.items():
        if obj.type.name == SPRITE_TYPE:  # (a picture cut from an atlas: its own key)
            yield name, SPRITE_TYPE, obj
    for obj in env.objects:
        if obj.type.name == SPRITE_TYPE:
            yield obj.read().m_Name, SPRITE_TYPE, obj


def sprite_place(sprite: Any) -> list[float]:
    """[width, height, pivot x, pivot y, pixels per unit] of a Unity sprite."""
    rect, pivot = sprite.m_Rect, sprite.m_Pivot
    return [rect.width, rect.height, pivot.x, pivot.y, sprite.m_PixelsToUnits]


def numbers(*values: float) -> str:
    return ",".join(f"{v:.8g}" for v in values)


def spritedata(sprite: Any, own_picture: bool) -> str:
    """A sprite's ``.spritedata``. ``own_picture``: its picture is (or would be) cut out for it alone;
    else the texture of its name is the whole sheet, and the rectangle its place there."""
    rect, border = sprite.m_Rect, sprite.m_Border
    x, y = (0, 0) if own_picture else (rect.x, rect.y)
    return SPRITEDATA.format(
        rect=numbers(x, y, rect.width, rect.height),
        pivot=numbers(sprite.m_Pivot.x, sprite.m_Pivot.y),
        ppu=sprite.m_PixelsToUnits,
        border=numbers(border.x, border.y, border.z, border.w),
    )


def export_group(
    bundle: Path,
    assets: dict[str, str],
    out: Path,
    sprites: bool = False,
    describe: bool = True,
) -> dict[str, int]:
    """Writes one group; returns counts of what was written and what the index lists but was not
    written as text or a picture (prefabs, audio; sprites unless ``sprites`` asks for their pictures).
    ``describe``: a ``.spritedata`` for every sprite."""
    wanted = set(assets.values())
    # a texture outside the container is found by its own name, when one asset alone has it
    names = Counter(PurePosixPath(p).name for p in wanted)
    stems = {
        PurePosixPath(p).name: p for p in wanted if names[PurePosixPath(p).name] == 1
    }
    written: set[str] = set()
    files: set[Path] = set()
    counts = {"text": 0, "texture": 0}
    placed: dict[Path, dict[str, list[float]]] = {}
    described: set[Path] = set()
    for name, kind, obj in bundle_assets(bundle):
        pure = PurePosixPath(name)
        asset = str(pure.with_suffix("")) if pure.suffix else name
        if asset not in wanted:
            asset = stems.get(name, "") if kind != TEXT_TYPE else ""
        if not asset:
            continue
        suffix = pure.suffix if kind == TEXT_TYPE else ".png"
        target = out / f"{asset}{suffix}"
        data_file = out / f"{asset}{SPRITEDATA_SUFFIX}"
        if kind == SPRITE_TYPE and describe and data_file not in described:
            data_file.parent.mkdir(parents=True, exist_ok=True)
            text = spritedata(obj.read(), own_picture=target not in files)
            data_file.write_text(text, encoding="utf-8", newline="\n")
            described.add(data_file)
        if target in files or (kind == SPRITE_TYPE and not sprites):
            continue
        data = obj.read()
        target.parent.mkdir(parents=True, exist_ok=True)
        if kind == TEXT_TYPE:
            target.write_bytes(text_bytes(data.m_Script))
            counts["text"] += 1
        else:
            data.image.save(target)
            counts["texture"] += 1
        if kind == SPRITE_TYPE:  # where it stands, for a builder that adds to the sheet
            placed.setdefault(target.parent, {})[target.stem] = sprite_place(data)
        files.add(target)
        written.add(asset)
    for folder, there in placed.items():
        (folder / SPRITES_FILE).write_text(
            json.dumps(there, indent=1, sort_keys=True), encoding="utf-8"
        )
    keys = out / "keys"
    keys.mkdir(parents=True, exist_ok=True)
    (keys / KEYS_FILE).write_text(
        json.dumps(keys_body(assets), indent=2), encoding="utf-8"
    )
    counts["not_exported"] = len(wanted - written)
    if described:
        counts["spritedata"] = len(described)
    return counts


def index_file(folder: Path) -> tuple[str, bytes]:
    """The game's index as its bundle holds it: (asset path with extension, content)."""
    bundle = bundle_file(folder, INDEX_GROUP)
    for name, kind, obj in bundle_assets(bundle) if bundle else ():
        if kind == TEXT_TYPE and PurePosixPath(name).stem == INDEX_NAME:
            return name, text_bytes(obj.read().m_Script)
    raise FileNotFoundError(f"no {INDEX_NAME} in the {INDEX_GROUP} bundle")


def export(
    game: Path,
    out: Path,
    patterns: Iterable[str],
    sprites: bool = False,
    tell: Callable[[int, int], None] | None = None,
) -> dict[str, dict[str, int]]:
    """``tell`` hears (groups done, groups in all) before each group; what it raises ends the export."""
    folder = bundles_dir(game)
    name, body = index_file(folder)
    index = parse_index(body.decode("utf-8"))
    index_copy = out / INDEX_GROUP / name
    index_copy.parent.mkdir(parents=True, exist_ok=True)
    index_copy.write_bytes(body)
    report: dict[str, dict[str, int]] = {}
    groups = choose_groups(index, patterns)
    for done, group in enumerate(groups):
        if tell:
            tell(done, len(groups))
        bundle = bundle_file(folder, group)
        if bundle is None:
            log.warning("%s: no bundle in the game", group)
            continue
        describe = not fnmatch.fnmatchcase(group, MAP_GROUPS)
        report[group] = export_group(
            bundle, index[group], out / group, sprites, describe
        )
        log.info("%s: %s", group, report[group])
    return report


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--game",
        type=Path,
        required=True,
        help="the game's folder (the one with its *_Data)",
    )
    p.add_argument("--out", type=Path, required=True, help="the export folder to write")
    p.add_argument(
        "--groups",
        nargs="*",
        default=list(DEFAULT_GROUPS),
        help="asset groups to write (shell patterns)",
    )
    p.add_argument(
        "--sprites",
        action="store_true",
        help="also write each sprite of an atlas as a picture of its own (field sheets)",
    )
    a = p.parse_args(argv)
    report = export(a.game, a.out, a.groups, a.sprites)
    texts = sum(r["text"] for r in report.values())
    textures = sum(r["texture"] for r in report.values())
    described = sum(r.get("spritedata", 0) for r in report.values())
    log.info(
        "%d groups: %d text files, %d textures, %d .spritedata",
        len(report),
        texts,
        textures,
        described,
    )
    return 0 if report else 1


if __name__ == "__main__":
    raise SystemExit(main())
