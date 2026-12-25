"""Dawn of Souls' own battle backgrounds as recolours of FF1 PR's paintings.

Each of Dawn of Souls' eight backgrounds FF1 PR lacks (0x1F Lava Shrine, 0x20 Dark Woods, 0x21-0x26 the sunsets)
is a palette swap of an older one: same tiles and map, new colours (ROM 0x08222604, checked by script). So the
base render and the variant render share every pixel. Each pixel of the base render is put in a class (sky, water,
green, sand, brown, red, grey, dark) by its colour and height in the picture; per class the variant's colours,
ordered by the base pixels' brightness, make a ramp. FF1 PR's painting of the base is classed the same way and
each pixel takes its class ramp's colour at its brightness rank in the class: FF1 PR's painting, Dawn of Souls'
colours.

Made on the player's machine from their own game (the painting, read from its bundles) and their own ROM (the
renders, legacy/ff1/battle_backgrounds.py): nothing from either game ships. The recolours are written to the mod
folder (backgrounds/), each new background id gets a battle_background_asset row naming its base's asset group
(so the battle loads the base's prefab), and the plugin swaps in the recoloured picture (Backgrounds.cs).
"""

from __future__ import annotations

import io
import json
import logging
from pathlib import Path

import numpy as np
import soc_inputs
from PIL import Image
from soc_build import MASTER_DIR, ModWriter, add_rows, read_rows

log = logging.getLogger("soc_backgrounds")

# Dawn of Souls' own background -> the older one it recolours (same tiles and map)
RECOLOURS = {
    0x1F: 0x0E,
    0x20: 0x04,
    0x21: 0x00,
    0x22: 0x07,
    0x23: 0x02,
    0x24: 0x0A,
    0x25: 0x09,
    0x26: 0x08,
}
DOS_ART = (240, 136)  # the part of a 256x160 render that is art
SKY_SHARE = 0.3  # blue in the top 30% of a picture is sky, below it water
RAMP = 64
CLASSES = ("dark", "grey", "sky", "water", "green", "sand", "brown", "red")
GREY_SAT, DARK_VALUE = 0.18, 0.08
FOLDER = "backgrounds"
FILE = "backgrounds.json"  # new id -> picture, for the plugin


def _hsv(a: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mx, mn = a.max(-1), a.min(-1)
    d = mx - mn + 1e-9
    h = (
        np.where(
            mx == r,
            ((g - b) / d) % 6,
            np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4),
        )
        / 6
    )
    s = np.where(mx > 0, (mx - mn) / (mx + 1e-9), 0)
    return h, s, mx


def classify(a: np.ndarray) -> np.ndarray:
    """Each pixel's class index (CLASSES) by hue, saturation, value and height."""
    h, s, v = _hsv(a)
    sky_rows = int(a.shape[0] * SKY_SHARE)
    rows = np.arange(a.shape[0])[:, None] * np.ones((1, a.shape[1]))
    c = np.full(a.shape[:2], CLASSES.index("brown"))
    blue = (h > 0.45) & (h < 0.75)
    c[(h >= 0.17) & (h <= 0.45)] = CLASSES.index("green")
    c[(h >= 0.09) & (h < 0.17)] = CLASSES.index("sand")
    c[(h < 0.03) | (h > 0.9)] = CLASSES.index("red")
    c[blue & (rows < sky_rows)] = CLASSES.index("sky")
    c[blue & (rows >= sky_rows)] = CLASSES.index("water")
    c[s < GREY_SAT] = CLASSES.index("grey")
    c[v < DARK_VALUE] = CLASSES.index("dark")
    return c


def _luma(a: np.ndarray) -> np.ndarray:
    return a[..., :3] @ np.array([0.299, 0.587, 0.114])


def ramps(base: np.ndarray, variant: np.ndarray) -> dict[int, np.ndarray]:
    """Per class: the variant's colours at RAMP steps of the base pixels' brightness."""
    cls = classify(base)
    out = {}
    for k in range(len(CLASSES)):
        m = cls == k
        if m.sum() < RAMP:
            continue
        col = variant[m][np.argsort(_luma(base)[m])]
        cut = np.linspace(0, len(col), RAMP + 1).astype(int)
        out[k] = np.array(
            [col[cut[i] : max(cut[i + 1], cut[i] + 1)].mean(0) for i in range(RAMP)]
        )
    return out


def recolour(painting: np.ndarray, ramp: dict[int, np.ndarray]) -> np.ndarray:
    """``painting`` (h x w x 3, 0-1) with each class's pixels taking its ramp by brightness rank."""
    cls = classify(painting)
    out = painting.copy()
    lum = _luma(painting)
    for k, r in ramp.items():
        m = cls == k
        if not m.any():
            continue
        rank = np.argsort(np.argsort(lum[m])) / max(m.sum() - 1, 1)
        out[m] = r[np.minimum((rank * RAMP).astype(int), RAMP - 1)]
    return out


def _render(gba_dir: Path, dos_id: int) -> np.ndarray:
    img = Image.open(gba_dir / "backgrounds" / f"{dos_id:02x}.png").convert("RGB")
    return np.asarray(img.crop((0, 0, *DOS_ART))).astype(float) / 255


def painting(game: Path, asset: str) -> Image.Image:
    """FF1 PR's background picture (its Texture2D) from the player's bundle."""
    import UnityPy

    path = soc_inputs.bundle(game, asset)
    for obj in UnityPy.load(str(path)).objects:
        if obj.type.name == "Texture2D":
            return obj.read().image
    raise soc_inputs.MissingInput(path, "no picture in this bundle")


def add(export: Path, mod: ModWriter, gba_dir: Path, game: Path) -> dict[int, int]:
    """The recoloured backgrounds; returns Dawn of Souls id -> new FF1 PR background id."""
    header, rows = read_rows(export / MASTER_DIR / "battle_background_asset.csv")
    by_id = {r[0]: r for r in rows}
    next_id = max(int(r[0]) for r in rows) + 1
    new_rows, files, out = [], {}, {}
    for dos, base in RECOLOURS.items():
        # FF1 PR's id for an older Dawn of Souls background: + 1
        base_row = by_id[str(base + 1)]
        asset = base_row[header.index("asset_name")]
        pic = painting(game, asset)
        rgba = np.asarray(pic.convert("RGBA")).astype(float) / 255
        rgb = recolour(
            rgba[..., :3], ramps(_render(gba_dir, base), _render(gba_dir, dos))
        )
        result = np.concatenate([rgb, rgba[..., 3:]], -1)
        buf = io.BytesIO()
        Image.fromarray((result * 255).round().astype(np.uint8), "RGBA").save(
            buf, format="PNG"
        )
        name = f"{FOLDER}/soc_bg_{dos:02x}.png"
        mod.extra_files[name] = buf.getvalue()
        row = list(base_row)
        row[0] = str(next_id)
        new_rows.append(row)
        files[str(next_id)] = name
        out[dos] = next_id
        next_id += 1
    add_rows(mod, export, "battle_background_asset", new_rows)
    mod.extra_files[FILE] = json.dumps(files, indent=1)
    log.info("backgrounds: %d Dawn of Souls backgrounds as recolours", len(out))
    return out
