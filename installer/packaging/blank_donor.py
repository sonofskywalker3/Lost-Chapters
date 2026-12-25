"""Makes the Magicite.bundle the package ships from the one in Magicite's own release.

Magicite loads one thing from that file: a sprite atlas, "Magicite/DonorAtlas.spriteatlas", which it clones for each
atlas a mod brings (EntryPoint.Load, ResourceGeneration.CreateSpriteAtlas). Its release holds an atlas with the
picture of a character from the games. This tool keeps the atlas and takes out everything that came from a game:

- one sprite named "blank" is left of ten, a plain square on a fully transparent picture of 16 by 16;
- the animation file is gone, and with it every name in the file's list of contents except the atlas's own;
- names, outlines, rectangles, keys and the archive's inner name are this tool's.

    uv run python installer/packaging/blank_donor.py <Magicite.bundle of release 2.2.0> <the file to write>
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import struct
import sys
from pathlib import Path
from typing import Any

import UnityPy

log = logging.getLogger("blank_donor")

RELEASE_SHA256 = "9bf53cd17e0600a9640431fc8c6a1c20b2ce4793ec8af79a4f6de1804674b2cf"
ATLAS_NAME = "Magicite/DonorAtlas.spriteatlas"
BUNDLE_NAME = "Magicite.bundle"
SIDE = 16
PIXEL = 4  # bytes of an RGBA32 pixel
INNER_NAME = (
    "CAB-"
    + hashlib.md5(b"Lost Chapters blank donor atlas", usedforsecurity=False).hexdigest()
)
KEY = [{f"data[{i}]": i + 1 for i in range(4)}, 21300000]
# what must not be in the finished file, packed or unpacked
OLD_NAMES = (
    b"FF3",
    b"P001",
    b"GameMagicite",
    b"MO_",
    b"Walk",
    b"HandUp",
    b"LookDown",
    b"Down_0",
    b"Default_",
    b"anim_info",
    b"sprite_name",
    b"sactx",
    b"8441e0eaf191eaa877bbaf9e7c0231cc",
)
KINDS = ["AssetBundle", "Sprite", "SpriteAtlas", "Texture2D"]


def corners() -> bytes:
    """A square's four corners (x, y, z); the second stream, the places on the picture, stays zero in an atlas."""
    half = SIDE / 2
    places = [(-half, SIDE), (half, SIDE), (-half, 0), (half, 0)]
    return b"".join(struct.pack("<3f", x, y, 0) for x, y in places) + bytes(4 * 8)


def blank_sprite(tree: dict[str, Any], atlas: int) -> None:
    whole = {"x": 0.0, "y": 0.0, "width": float(SIDE), "height": float(SIDE)}
    tree["m_Name"] = "blank"
    tree["m_Rect"] = dict(whole)
    tree["m_Offset"] = {"x": 0.0, "y": -SIDE / 2}
    tree["m_RenderDataKey"] = KEY
    tree["m_AtlasTags"] = ["blank"]
    tree["m_SpriteAtlas"] = {"m_FileID": 0, "m_PathID": atlas}
    tree["m_PhysicsShape"] = []
    data = tree["m_RD"]
    data["m_VertexData"]["m_DataSize"] = corners()
    data["textureRect"] = dict(whole)
    data["textureRectOffset"] = data["atlasRectOffset"] = {"x": 0.0, "y": 0.0}
    data["uvTransform"] = {"x": 1.0, "y": SIDE / 2, "z": 1.0, "w": 0.0}


def blank_atlas(tree: dict[str, Any], sprite: int, texture: int) -> None:
    tree["m_Name"] = "DonorAtlas"
    tree["m_Tag"] = "blank"
    tree["m_PackedSprites"] = [{"m_FileID": 0, "m_PathID": sprite}]
    tree["m_PackedSpriteNamesToIndex"] = ["blank"]
    place = dict(tree["m_RenderDataMap"][0][1])
    place["texture"] = {"m_FileID": 0, "m_PathID": texture}
    place["textureRect"] = {
        "x": 0.0,
        "y": 0.0,
        "width": float(SIDE),
        "height": float(SIDE),
    }
    place["textureRectOffset"] = place["atlasRectOffset"] = {"x": 0.0, "y": 0.0}
    place["uvTransform"] = {"x": 1.0, "y": SIDE / 2, "z": 1.0, "w": 0.0}
    tree["m_RenderDataMap"] = [(KEY, place)]


def blank_texture(tree: dict[str, Any]) -> None:
    tree["m_Name"] = "blank"
    tree["m_Width"] = tree["m_Height"] = SIDE
    tree["m_CompleteImageSize"] = SIDE * SIDE * PIXEL
    tree["image data"] = bytes(SIDE * SIDE * PIXEL)
    tree["m_StreamData"] = {"offset": 0, "size": 0, "path": ""}


def contents(tree: dict[str, Any], sprite: int, atlas: int, texture: int) -> None:
    tree["m_Name"] = tree["m_AssetBundleName"] = BUNDLE_NAME
    tree["m_PreloadTable"] = [
        {"m_FileID": 0, "m_PathID": i} for i in (sprite, atlas, texture)
    ]
    asset = {"m_FileID": 0, "m_PathID": atlas}
    tree["m_Container"] = [
        (ATLAS_NAME, {"preloadIndex": 0, "preloadSize": 3, "asset": asset})
    ]


def make(release: bytes) -> bytes:
    if hashlib.sha256(release).hexdigest() != RELEASE_SHA256:
        raise ValueError("this is not the Magicite.bundle of Magicite 2.2.0")
    env = UnityPy.load(release)
    bundle = env.file
    name, file = next((n, f) for n, f in bundle.files.items() if hasattr(f, "objects"))
    by_kind: dict[str, list[Any]] = {}
    for one in file.objects.values():
        by_kind.setdefault(one.type.name, []).append(one)
    listed, atlas, texture = (
        by_kind[k][0] for k in ("AssetBundle", "SpriteAtlas", "Texture2D")
    )
    sprite, *others = by_kind["Sprite"]
    ids = (sprite.path_id, atlas.path_id, texture.path_id)
    for one, change in (
        (sprite, lambda t: blank_sprite(t, atlas.path_id)),
        (atlas, lambda t: blank_atlas(t, sprite.path_id, texture.path_id)),
        (texture, blank_texture),
        (listed, lambda t: contents(t, *ids)),
    ):
        tree = one.read_typetree()
        change(tree)
        one.save_typetree(tree)
    for one in (*others, *by_kind["TextAsset"]):
        del file.objects[one.path_id]
    flags = file.flags
    file.name, file.flags = INNER_NAME, flags
    bundle.files.clear()
    bundle.files[INNER_NAME] = file
    log.debug("was %s", name)
    return bundle.save(packer="none")


def problems(data: bytes, release: bytes) -> list[str]:
    """What is wrong with a finished file, read back from its bytes."""
    env = UnityPy.load(data)
    inner = [
        f.reader.bytes if hasattr(f, "objects") else bytes(f.bytes)
        for f in env.file.files.values()
    ]
    out = [
        f"holds {name.decode()}"
        for name in OLD_NAMES
        if any(name in part for part in (data, *map(bytes, inner)))
    ]
    kinds = sorted(o.type.name for o in env.objects)
    if kinds != KINDS:
        out.append(f"holds {kinds}")
    for one in env.objects:
        tree = one.read_typetree()
        if one.type.name == "Texture2D" and (
            any(tree["image data"]) or len(tree["image data"]) != SIDE * SIDE * PIXEL
        ):
            out.append("the picture is not empty")
        if one.type.name == "AssetBundle" and [n for n, _ in tree["m_Container"]] != [
            ATLAS_NAME
        ]:
            out.append("its list of contents is not the atlas alone")
        if one.type.name == "SpriteAtlas" and len(tree["m_PackedSprites"]) != 1:
            out.append("the atlas has more than the blank sprite")
    whole = b"".join([data, *map(bytes, inner)])
    if any(row in whole for row in old_pixels(release)):
        out.append("holds part of the old picture")
    return out


def old_pixels(release: bytes) -> list[bytes]:
    """Each stretch of four pixels of the old picture that is not one colour only."""
    env = UnityPy.load(release)
    raw = b"".join(
        bytes(f.bytes) for f in env.file.files.values() if not hasattr(f, "objects")
    )
    step = 4 * PIXEL
    parts = {raw[i : i + step] for i in range(0, len(raw), step)}
    return [
        p for p in parts if len({p[i : i + PIXEL] for i in range(0, step, PIXEL)}) > 1
    ]


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("release", type=Path)
    ap.add_argument("out", type=Path)
    a = ap.parse_args(argv)
    release = a.release.read_bytes()
    data = make(release)
    if wrong := problems(data, release):
        log.error("not written: %s", "; ".join(wrong))
        return 1
    a.out.write_bytes(data)
    log.info(
        "%s: %d bytes, sha256 %s", a.out, len(data), hashlib.sha256(data).hexdigest()
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
