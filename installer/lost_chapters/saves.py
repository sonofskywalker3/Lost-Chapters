"""A copy of the Steam version's save folder before the first modded start. (The Microsoft Store's saves are kept
by Windows, not in files a program could copy.)"""

from __future__ import annotations

import datetime
import logging
import os
import shutil
import sys
from pathlib import Path

from .gamefiles import GameFolder

log = logging.getLogger("lost_chapters")

DOCUMENTS = 5  # CSIDL_PERSONAL
MAX_PATH = 260


def documents() -> Path:
    if sys.platform == "win32":
        import ctypes

        text = ctypes.create_unicode_buffer(MAX_PATH)
        if ctypes.windll.shell32.SHGetFolderPathW(None, DOCUMENTS, None, 0, text) == 0:
            return Path(text.value)
    return Path(os.path.expanduser("~")) / "Documents"


def back_up_saves(game: GameFolder, home: Path, top: Path | None = None) -> Path | None:
    """The copy, or None when there are no saves yet. An OSError stops the install: no change without it."""
    source = (top or documents()) / "My Games" / game.game.steam_saves / "Steam"
    if not source.is_dir():
        log.info("no Steam saves found to copy")
        return None
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H.%M.%S")
    target = home / "save-backups" / f"{game.game.title} {stamp}"
    shutil.copytree(source, target)
    log.info("the Steam saves are copied to %s", target)
    return target
