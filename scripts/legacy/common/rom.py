"""Identify a ROM or ISO by SHA-1 and refuse anything an extractor was not written for.

Offsets differ between regions and revisions, so an extractor only ever runs on the exact dump it
was checked against. The table holds hashes and sizes only.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path

from .errors import UnsupportedRomError

log = logging.getLogger(__name__)

HASH_CHUNK_BYTES = 1 << 20


@dataclass(frozen=True)
class RomSpec:
    """One supported dump."""

    key: str
    title: str
    platform: str
    size: int
    sha1: str


SUPPORTED: tuple[RomSpec, ...] = (
    RomSpec(
        "ff12_gba_us",
        "Final Fantasy I & II: Dawn of Souls (USA)",
        "gba",
        16777216,
        "6472695d69661490f78245e2982e1e676c080be7",
    ),
    # text only (legacy.ff1.text_langs): the other languages of Soul of Chaos's lines
    RomSpec(
        "ff12_gba_eu",
        "Final Fantasy I & II: Dawn of Souls (Europe) (En,Fr,De,Es,It)",
        "gba",
        16777216,
        "200c4aaae84720f56c8140f7e8d0086292121c4b",
    ),
    RomSpec(
        "ff12_gba_jp",
        "Final Fantasy I, II Advance (Japan) (Rev 1)",
        "gba",
        16777216,
        "3d1c580b9b3007f6f910d80f4c7421f5d2e19dbe",
    ),
    RomSpec(
        "ff4_gba_us",
        "Final Fantasy IV Advance (USA)",
        "gba",
        8388608,
        "c49be22eaf999774d5f2983e12ed4aace2950f36",
    ),
    RomSpec(
        "ff5_gba_us",
        "Final Fantasy V Advance (USA)",
        "gba",
        8388608,
        "492789276eaa3e94152b143ad92f310b8a3d5366",
    ),
    RomSpec(
        "ff6_gba_us",
        "Final Fantasy VI Advance (USA)",
        "gba",
        8388608,
        "e9a2a58bc56ace26cb56d0cf5cdad1a10aa5dedf",
    ),
    RomSpec(
        "ff1_psp_us",
        "Final Fantasy: 20th Anniversary Edition (USA)",
        "psp",
        198115328,
        "764a480fe78779ced7c9c0e16ab277cce486ade1",
    ),
    RomSpec(
        "ff2_psp_us",
        "Final Fantasy II: 20th Anniversary Edition (USA)",
        "psp",
        287342592,
        "bbd97b3aafa741bcaae738d8a0e1466574f7072d",
    ),
    RomSpec(
        "ff4_psp_us",
        "Final Fantasy IV: The Complete Collection (USA)",
        "psp",
        880771072,
        "e5147d5fcc300e4480120ccd0ea5dc4bc042cc51",
    ),
    RomSpec(
        "ff3_nds_us",
        "Final Fantasy III (USA)",
        "nds",
        134217728,
        "9ed0244afbf9dcbe022a40c32026fb746cb6e850",
    ),
    RomSpec(
        "ff4_nds_us",
        "Final Fantasy IV (USA)",
        "nds",
        134217728,
        "11400e26610e9247871ac963576a83ebbebd6cf1",
    ),
)

_BY_SHA1: dict[str, RomSpec] = {spec.sha1: spec for spec in SUPPORTED}
_BY_KEY: dict[str, RomSpec] = {spec.key: spec for spec in SUPPORTED}


def sha1_of(path: Path) -> str:
    """Return the SHA-1 of a file, read in chunks."""
    digest = hashlib.sha1(usedforsecurity=False)
    with path.open("rb") as handle:
        while chunk := handle.read(HASH_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def identify(path: Path) -> RomSpec:
    """Return the spec of a supported dump, or raise naming the dumps that are supported."""
    sha1 = sha1_of(path)
    spec = _BY_SHA1.get(sha1)
    if spec is None:
        names = "; ".join(s.title for s in SUPPORTED)
        raise UnsupportedRomError(
            f"{path.name} (SHA-1 {sha1}) is not a supported dump. Supported: {names}"
        )
    log.info("identified %s as %s", path.name, spec.title)
    return spec


def require(path: Path, key: str) -> RomSpec:
    """Check that a file is the dump named by ``key`` and return its spec."""
    wanted = _BY_KEY[key]
    spec = identify(path)
    if spec.key != key:
        raise UnsupportedRomError(
            f"{path.name} is {spec.title}; this extractor needs {wanted.title}"
        )
    return spec
