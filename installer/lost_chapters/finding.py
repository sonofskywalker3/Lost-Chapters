"""Where the games are: Steam's and the Xbox app's own records (scripts/games.py), and the folders used before."""

from __future__ import annotations

import logging
from pathlib import Path

import games

from .gamefiles import ROOT_FILE, GameFolder, InstallError
from .packs import GAMES

log = logging.getLogger("lost_chapters")


def used_before(copies: Path) -> list[Path]:
    """Folders with something of ours, by the second copies of their records."""
    found = []
    for note in sorted(copies.glob(f"*/{ROOT_FILE}")):
        root = Path(note.read_text(encoding="utf-8").strip())
        if root.is_dir():
            found.append(root)
    return found


def candidates() -> list[Path]:
    keys = {g.key for g in GAMES}
    specs = [s for s in games.SPECS if s.id in keys]
    libraries, stores = games.steam_libraries(), games.store_folders()
    found: list[Path] = []
    for spec in specs:
        found += [path for path, _build in games.find_installs(spec, libraries)]
        found += games.find_store_installs(spec, stores)
    return found


def find_games(copies: Path) -> list[GameFolder]:
    """Every copy that can be opened, once each."""
    out: dict[Path, GameFolder] = {}
    for folder in (*candidates(), *used_before(copies)):
        try:
            game = GameFolder.open(folder, copies)
        except (InstallError, OSError) as error:
            log.info("passed over %s: %s", folder, error)
            continue
        out.setdefault(game.root, game)
    return list(out.values())
