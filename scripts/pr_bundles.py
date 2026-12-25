"""The game's asset bundles by their group name.

The Xbox app's copy names them ``<group>_assets_all.bundle``; Steam's copy adds a hash of the content,
``<group>_assets_all_<32 hex digits>.bundle``, which changes with every update of the game.
"""

from __future__ import annotations

import re
from pathlib import Path

BUNDLE_PART = "_assets_all"
BUNDLE_SUFFIX = f"{BUNDLE_PART}.bundle"
HASHED_NAME = re.compile(rf"{BUNDLE_PART}_[0-9a-f]{{32}}\.bundle$")


def bundle_file(folder: Path, group: str) -> Path | None:
    """The bundle of ``group`` in ``folder`` under either name, or None. Of several left by updates, the
    newest."""
    plain = folder / f"{group}{BUNDLE_SUFFIX}"
    if plain.is_file():
        return plain
    hashed = [
        p
        for p in folder.glob(f"{group}{BUNDLE_PART}_*.bundle")
        if HASHED_NAME.search(p.name)
    ]
    return max(hashed, key=lambda p: p.stat().st_mtime, default=None)
