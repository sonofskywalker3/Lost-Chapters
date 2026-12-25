"""Taking one pack out, or everything. Each is one ``Change`` (changes.py)."""

from __future__ import annotations

import logging
from pathlib import Path

from . import words, written
from .changes import Change
from .gamefiles import GameFolder, InstallError
from .operations import Outcome, Run, collecting, commit
from .packs import LOADER_PLUGINS, Pack
from .state import (
    LOADER,
    MOD_SAVES_PART,
    RESCUE,
    installed,
    mod_names,
    patcher_names,
    plugin_names,
    settle,
)

log = logging.getLogger("lost_chapters")

BEPINEX = "BepInEx"


def remove(game: GameFolder, pack: Pack, run: Run | None = None) -> Outcome:
    """Takes one pack out. The loader and the saves plugins stay, so that saves made with it still open."""
    run = run or Run()
    game.check_closed()
    settle(game)
    if pack.key not in installed(game):
        raise InstallError(words.not_installed(pack))
    log.info("remove %s", pack.key)
    run.tell("Checking what is there", 0.0)
    change = Change(game)
    with collecting(change):
        change.take_out(pack.key)
    kept = commit(change, run)
    return Outcome(words.removed(pack, game.record(MOD_SAVES_PART) is not None), kept)


def loader_users(game: GameFolder, going: set[str]) -> list[str]:
    """Plugins, patchers and Magicite mods that need the loader and are not among those ``going``."""
    plugins = [n for n in plugin_names(game) if n not in LOADER_PLUGINS]
    return sorted(
        n for n in [*plugins, *patcher_names(game), *mod_names(game)] if n not in going
    )


def remove_everything(
    game: GameFolder,
    rescue_too: bool = False,
    mod_saves_too: bool = False,
    run: Run | None = None,
) -> Outcome:
    """Takes out all that this program put in, but the saves plugins only when asked to; and the loader when
    nothing is left that needs it."""
    run = run or Run()
    game.check_closed()
    settle(game)
    if not game.parts():
        raise InstallError(words.NOTHING_INSTALLED)
    log.info("remove everything; rescue: %s, Mod Saves: %s", rescue_too, mod_saves_too)
    run.tell("Checking what is there", 0.0)
    parts, going = [], set()
    for key, state in installed(game).items():
        parts.append(key)
        going |= {state.pack.plugin, state.pack.mod_folder}
    for part, wanted in ((RESCUE, rescue_too), (MOD_SAVES_PART, mod_saves_too)):
        if wanted and (record := game.record(part)):
            parts.append(part)
            going |= {Path(n).name for n in record["files"]}
    users = loader_users(game, going)
    folders: list[str] = []  # where something of the player's may be
    change = Change(game)
    with collecting(change):
        loader = game.record(LOADER)
        # the switch goes first, so that a game started half way through is a plain one
        if loader and not users:
            change.take_out(LOADER)
            parts.append(LOADER)
            folders = [*loader["made"], BEPINEX]
            if BEPINEX in loader["made"]:
                take_out_written(change)
        for part in parts:
            if part != LOADER:
                change.take_out(part)
        if not change.units:
            raise InstallError(words.nothing_to_remove(users))
    kept = commit(change, run)
    left = written.left_in(game, folders)
    if left:
        log.info("left: %s", ", ".join(left))
    text = words.all_removed(game, users if loader else [], bool(loader), left)
    return Outcome(text, kept)


def take_out_written(change: Change) -> None:
    """What the loader wrote while the game ran; it was not there before us."""
    for name in written.in_play(change.game):
        change.remove(name)
    change.drop += [f for f in written.FOLDERS if f not in change.drop]
