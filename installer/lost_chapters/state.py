"""What is in a game now: the packs of ours, other plugins and mods, and the facts for a report."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import words
from .building import Resources
from .changes import JOURNAL, recover
from .gamefiles import GameFolder, InstallError, hash_or_none
from .packs import (
    LANGUAGES,
    LOADER_MARKS,
    MAGICITE_DIR,
    MOD_SAVES,
    PACKS,
    PATCHERS,
    PLUGINS,
    Pack,
)

log = logging.getLogger("lost_chapters")

LOADER, RESCUE, MOD_SAVES_PART = "loader", "save-rescue", "mod-saves"
BUILD_NOTE = "build.json"


@dataclass
class PackState:
    pack: Pack
    version: str
    languages: tuple[str, ...]  # its text is in
    language: str  # the player plays in
    rom: str | None  # the release it was built from; None: by a version before 0.1.3


def open_game(folder: Path, res: Resources) -> tuple[GameFolder, str]:
    """The game, after finishing or taking back a change that was cut off; and what was done about one."""
    game = GameFolder.open(folder, res.copies)
    if (game.own / JOURNAL).is_file():
        game.check_closed()
    return game, settle(game)


def settle(game: GameFolder) -> str:
    """Finishes or takes back a change that was cut off, before anything else is done to the game."""
    try:
        done = recover(game)
    except OSError as error:
        raise InstallError(words.failed_recover(error)) from error
    if done:
        log.warning(done)
    return done


def installed(game: GameFolder) -> dict[str, PackState]:
    out = {}
    for key, pack in PACKS.items():
        if record := game.record(key):
            out[key] = pack_state(pack, record)
    return out


def pack_state(pack: Pack, record: dict[str, Any]) -> PackState:
    """What the record of an installed pack says. Up to 0.1.2 it named only the languages beside English."""
    noted, rom = record["languages"], record.get("rom")
    if rom is not None:
        held = tuple(c for c in LANGUAGES if c in noted)
        return PackState(pack, record["version"], held, record["language"], rom)
    held = tuple(c for c in LANGUAGES if c == "en" or c in noted)
    plays = held[1] if len(held) > 1 else held[0]
    return PackState(pack, record["version"], held, plays, None)


def plugin_names(game: GameFolder) -> list[str]:
    folder = game.path(PLUGINS)
    return sorted(p.name for p in folder.glob("*")) if folder.is_dir() else []


def patcher_names(game: GameFolder) -> list[str]:
    return sorted(p.name for p in game.path(PATCHERS).rglob("*.dll"))


def magicite_name(game: GameFolder, folder: str = "") -> str:
    name = f"{game.data.name}/{MAGICITE_DIR.as_posix()}"
    return f"{name}/{folder}" if folder else name


def mod_names(game: GameFolder) -> list[str]:
    folder = game.path(magicite_name(game))
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


def elsewhere(game: GameFolder, plugin: str) -> list[str]:
    """Copies of ``plugin`` in folders under BepInEx/plugins, put there by hand."""
    top = game.path(PLUGINS)
    found = (p.relative_to(game.root).as_posix() for p in top.glob(f"*/**/{plugin}"))
    return sorted(found)


def has_mod_saves(game: GameFolder) -> bool:
    here = game.path(f"{PLUGINS}/{MOD_SAVES}").is_file()
    return here or bool(elsewhere(game, MOD_SAVES))


def describe(game: GameFolder) -> str:
    """The facts about a game that a report needs."""
    assembly, metadata = game.hashes
    lines = [
        f"game: {game.game.title}, {game.copy}, {game.version}",
        f"GameAssembly.dll {assembly}",
        f"global-metadata.dat {metadata}",
        f"plugins: {', '.join(plugin_names(game)) or 'none'}",
        f"Magicite mods: {', '.join(mod_names(game)) or 'none'}",
    ]
    for name in LOADER_MARKS:
        lines.append(f"{name}: {(hash_or_none(game.path(name)) or 'not there')[:16]}")
    for part in game.parts():
        record = game.record(part) or {}
        said = [record.get("version"), record.get("commit"), record.get("languages")]
        lines.append(f"installed {part}: {said}, {len(record['files'])} files")
    return "\n".join(lines)


def build_id(res: Resources) -> str:
    path = res.payload / BUILD_NOTE
    return json.loads(path.read_text(encoding="utf-8"))["commit"]


def proven(res: Resources) -> bool:
    """Whether a package like this one was seen to work in the real game (package.py --proven)."""
    path = res.payload / BUILD_NOTE
    return bool(json.loads(path.read_text(encoding="utf-8")).get("proven"))
