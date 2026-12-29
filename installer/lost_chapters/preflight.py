"""What is looked at before anything is changed; each refusal says what to do."""

from __future__ import annotations

import configparser
import hashlib
import logging
import shutil
import uuid

from . import words
from .building import Resources, check_rom, needed_roms
from .changes import delete
from .gamefiles import GameFolder, InstallError, hash_or_none
from .packs import (
    LOADER_MARKS,
    LOADER_NAMES,
    MAGICITE_DEFAULT,
    MAGICITE_SETTINGS,
    STEAM,
    STORE,
    Pack,
)
from .state import LOADER, settle

log = logging.getLogger("lost_chapters")

GAME_BYTES = 300 << 20  # room on the game's drive: the old mod, the new one, the loader


def check_allowed(game: GameFolder, pack: Pack, accept_untested: bool) -> None:
    if game.game is not pack.game:
        raise InstallError(words.wrong_game(pack, game.game))
    if game.build is None and game.copy == STORE:
        raise InstallError(words.unknown_store(game))
    if game.copy == STEAM:
        if not accept_untested:
            raise InstallError(words.STEAM_NOT_ACCEPTED)
        log.warning("a Steam copy; the player was told that it is hardly tested")
    if game.build is None:
        log.warning("unknown build of %s: %s", game.game.title, " ".join(game.hashes))


def check_place(game: GameFolder) -> None:
    """The game is closed, no change is left half done, its folder can be written, and there is room."""
    game.check_closed()
    settle(game)
    for folder in (game.root, game.path(f"{game.data.name}/StreamingAssets")):
        test = folder / f"lost-chapters-{uuid.uuid4().hex}.tmp"
        try:
            test.open("xb").close()
        except PermissionError as error:
            raise InstallError(words.cannot_write(folder, error)) from error
        delete(test)
    if shutil.disk_usage(game.root).free < GAME_BYTES:
        raise InstallError(words.no_room(game))


def check_roms(res: Resources, pack: Pack, languages: tuple[str, ...]) -> None:
    for need in needed_roms(pack, languages):
        path = res.roms.get(need.key)
        problem = "It was not chosen." if path is None else check_rom(path, need)
        if problem:
            chosen = (pack.languages[c] for c in languages)
            names = [name for name, rom in chosen if rom == need]
            raise InstallError(
                words.rom_problem(need, problem, names, need == pack.rom)
            )
        log.info("ROM: %s, SHA-1 %s", need.title, need.sha1)


def check_loader(game: GameFolder, files: dict[str, bytes]) -> None:
    """Refuses another loader or version, and a Magicite that reads its mods elsewhere."""
    ours = (game.record(LOADER) or {"files": {}})["files"]
    for name in LOADER_MARKS:
        there = hash_or_none(game.path(name))
        if there is None or there == hashlib.sha256(files[name]).hexdigest():
            continue
        if name not in ours:
            raise InstallError(words.other_loader(name, LOADER_NAMES))
    settings = game.path(MAGICITE_SETTINGS)
    if not settings.is_file():
        return
    config = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        config.read(settings, encoding="utf-8-sig")
    except (configparser.Error, UnicodeDecodeError) as error:
        log.warning("Magicite's settings cannot be read: %s", error)
        return
    place = config.get("Magicite Paths", "Import Directory", fallback=MAGICITE_DEFAULT)
    if place.strip().replace("\\", "/").rstrip("/") != MAGICITE_DEFAULT:
        raise InstallError(words.magicite_elsewhere(place, settings))
