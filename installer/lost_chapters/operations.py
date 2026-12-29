"""What the player can do to a game: install or update a pack, check, repair. (Removing: removing.py.)

Each is one ``Change`` (changes.py): everything that can fail for lack of a file, of room or of a right is done
first, then all files change together or not at all.
"""

from __future__ import annotations

import logging
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from . import VERSION, words
from .building import (
    Cancelled,
    Resources,
    Tell,
    build,
    loader_files,
    release_for,
    work_folder,
)
from .changes import Change
from .console import switched_off
from .gamefiles import OWN, GameFolder, InstallError
from .packs import (
    BEPINEX,
    BEPINEX_SETTINGS,
    CONFIG,
    LOADER_SETTINGS,
    MAGICITE_DONOR,
    MOD_SAVES,
    PACKS,
    PLUGINS,
    STEAM,
    SWITCH,
    Pack,
    Release,
)
from .playerlog import on_wine
from .preflight import check_allowed, check_loader, check_place
from .saves import back_up_saves
from .state import (
    LOADER,
    MOD_SAVES_PART,
    RESCUE,
    PackState,
    build_id,
    elsewhere,
    has_mod_saves,
    installed,
    magicite_name,
)

log = logging.getLogger("lost_chapters")

# made by the loader on its first start, which needs the internet; later ones do not
LOADER_READY = "BepInEx/interop/Assembly-CSharp.dll"
# in the loader's record: its text window was switched off, which is done only once
CONSOLE_OFF = "console_off"
BUILD_SHARE = 0.92  # of the bar; the rest is putting the files in


def no_tell(_text: str, _part: float) -> None:
    pass


def never() -> None:
    pass


@dataclass
class Run:
    """How one piece of work talks to whoever started it."""

    tell: Tell = no_tell
    cancelled: Cancelled = never
    # called when the files start to change, after which Cancel does nothing any more
    point_of_no_return: Callable[[], None] = never


@dataclass
class Outcome:
    text: str
    kept: list[Path] = field(default_factory=list)
    built: bool = False
    console_off: bool = False  # the loader's window, by this


# --- installing --------------------------------------------------------------------------------------------


def pack_note(
    res: Resources, game: GameFolder, pack: Pack, release: Release
) -> dict[str, Any]:
    """What a build was made of. The same again means that the mod folder need not be built again."""
    return {
        "title": pack.title,
        "version": pack.version,
        "commit": build_id(res),
        "rom": release.key,
        "languages": sorted(release.languages),
        "game": {"copy": game.copy, "build": game.build, "hashes": list(game.hashes)},
    }


def needs_build(
    res: Resources,
    game: GameFolder,
    pack: Pack,
    release: Release | None,
    tick: Callable[[], None] = never,
) -> bool:
    record = game.record(pack.key)
    if record is None or release is None:
        return True
    note = pack_note(res, game, pack, release)
    if any(record.get(k) != v for k, v in note.items()):
        return True
    folder = magicite_name(game, pack.mod_folder)
    damage = game.damage(pack.key, tick)
    broken = [*damage.get("missing", []), *damage.get("changed", [])]
    return any(n.startswith(f"{folder}/") for n in broken)


def installed_release(here: PackState | None) -> Release | None:
    """The release an installed pack was built from."""
    return (
        next((r for r in here.pack.roms if r.key == here.rom), None) if here else None
    )


def release_to_install(
    res: Resources, pack: Pack, here: PackState | None, language: str
) -> Release:
    """The release of the ROM the player chose; with none chosen, the one that is installed, when it holds
    ``language``. Anything else is refused, with what to choose."""
    there = installed_release(here)
    if res.rom is None and there and language in there.languages:
        return there
    return release_for(res.rom, pack, language)


def install(
    res: Resources,
    game: GameFolder,
    pack: Pack,
    language: str,
    mod_saves: bool,
    accept_untested: bool = False,
    run: Run | None = None,
) -> Outcome:
    """Installs, updates or repairs ``pack``: the loader, the saves plugin, the mod's folder, its plugin.
    ``language``: the one the player plays in, which the ROM must hold."""
    run = run or Run()
    log.info("install %s %s, played in: %s", pack.key, pack.version, language)
    check_allowed(game, pack, accept_untested)
    check_place(game)
    old = installed(game).get(pack.key)
    run.tell("Checking what is there", 0.0)
    release = release_to_install(res, pack, old, language)
    log.info("ROM: %s, %s", release.title, "chosen" if res.rom else "as installed")
    fresh = needs_build(res, game, pack, release, run.cancelled)
    if fresh and res.rom is None:
        raise InstallError(words.rom_missing(pack, language))
    files, dirs = loader_files(res.payload)
    check_loader(game, files)
    work = built = None
    try:
        if fresh and res.rom is not None:
            work = work_folder(res, game)
            tell = share(run.tell, 0.0, BUILD_SHARE)
            built = build(res, pack, game, res.rom, work, tell, run.cancelled)
            now = GameFolder.open(game.root, res.copies)
            if now.hashes != game.hashes:
                raise InstallError(words.GAME_CHANGED)
        game.check_closed()
        if game.copy == STEAM and not game.parts():
            back_up_saves(game, res.home)
        total = len(files) + (sum(1 for _ in built.rglob("*")) if built else 0)
        change = Change(game, ticker(run, "Preparing the files", total))
        with collecting(change):
            put_pack(change, res, pack, release, language, built)
            change.put_part(
                RESCUE,
                {f"{PLUGINS}/{pack.rescue}": res.plugin(pack.rescue)},
                note_own(res),
            )
            if puts_mod_saves(game, mod_saves):
                content = {f"{PLUGINS}/{MOD_SAVES}": res.plugin(MOD_SAVES)}
                change.put_part(MOD_SAVES_PART, content, note_own(res))
            console_off = put_loader(change, res, files, dirs)
        kept = commit(change, run)
    finally:
        if work:
            clean_up(work)
    set_up = game.path(LOADER_READY).is_file()
    text = words.installed(
        pack, old.version if old else None, release, built is None, set_up
    )
    if console_off:
        text += f"\n\n{words.CONSOLE_OFF}"
    if on_wine():
        text += f"\n\n{words.WINE}"
    return Outcome(text, kept, built is not None, console_off)


def puts_mod_saves(game: GameFolder, wanted: bool) -> bool:
    """Whether Mod Saves goes in with a pack. The window asks only where there is none, so one that this program
    installed is brought up to date without being asked for. One the player put there is left as it is, and one
    he deleted comes back only when he wants it."""
    if game.record(MOD_SAVES_PART):
        return wanted or game.path(f"{PLUGINS}/{MOD_SAVES}").is_file()
    return wanted and not has_mod_saves(game)


def note_own(res: Resources) -> dict[str, Any]:
    return {"version": VERSION, "commit": build_id(res)}


def put_pack(
    change: Change,
    res: Resources,
    pack: Pack,
    release: Release,
    language: str,
    built: Path | None,
) -> None:
    game = change.game
    strays = elsewhere(game, pack.plugin)
    if built is None:  # the folder stays, but not what does not belong in it
        strays += game.damage(pack.key).get("added", [])
    for name in strays:
        change.remove(name, keep=[""])
    change.put_part(
        pack.key,
        {f"{PLUGINS}/{pack.plugin}": res.plugin(pack.plugin)},
        {**pack_note(res, game, pack, release), "language": language},
        folder=(magicite_name(game, pack.mod_folder), built),
        restore=False,  # a copy put there by hand is kept aside, not put back
    )


def put_loader(
    change: Change, res: Resources, files: dict[str, bytes], dirs: list[str]
) -> bool:
    """Returns whether this switches the loader's text window off."""
    game = change.game
    record = game.record(LOADER) or {"files": {}, "made": []}
    ours = record["files"]
    if MAGICITE_DONOR not in ours and game.path(MAGICITE_DONOR).is_file():
        # Magicite was here before, with the file of its own release, which does the same
        files = {n: data for n, data in files.items() if n != MAGICITE_DONOR}
    ordered = {n: files[n] for n in sorted(files, key=lambda n: (n == SWITCH, n))}
    note, console_off = note_own(res), False
    # no BepInEx was here before us, so the loader is ours; else its settings are the player's
    if BEPINEX in record["made"] or not game.path(BEPINEX).is_dir():
        note[CONSOLE_OFF] = True
        if not record.get(CONSOLE_OFF):
            path = game.path(BEPINEX_SETTINGS)
            there = path.read_bytes() if path.is_file() else b""
            wanted = switched_off(there)
            if wanted != there:
                change.put(BEPINEX_SETTINGS, wanted)
                dirs, console_off = [*dirs, CONFIG], True
    change.put_part(LOADER, ordered, note, settings=LOADER_SETTINGS, dirs=dirs)
    return console_off


def share(tell: Tell, start: float, size: float) -> Tell:
    return lambda text, part: tell(text, start + size * part)


def ticker(run: Run, text: str, total: int) -> Callable[[], None]:
    done = 0

    def tick() -> None:
        nonlocal done
        done += 1
        run.cancelled()
        part = min(1.0, done / max(1, total))
        run.tell(text, BUILD_SHARE + (0.99 - BUILD_SHARE) * part)

    return tick


class collecting:
    """Whatever stops the collecting of a change leaves nothing behind."""

    def __init__(self, change: Change) -> None:
        self.change = change

    def __enter__(self) -> None:
        return None

    def __exit__(self, kind: object, _error: object, _trace: object) -> None:
        if kind:
            self.change.cancel()


def commit(change: Change, run: Run) -> list[Path]:
    run.cancelled()
    run.point_of_no_return()
    run.tell("Putting the files in place", 0.99)
    change.game.check_closed()
    names = [u.name for u in change.units]
    log.info("changing %d files and folders", len(names))
    start = time.monotonic()
    kept = change.apply()
    log.info("changed in %.1f s", time.monotonic() - start)
    return kept


def clean_up(work: Path) -> None:
    shutil.rmtree(work, ignore_errors=True)
    for folder in (work.parent, work.parent.parent):
        if folder.name in ("work", OWN) and folder.is_dir():
            try:
                folder.rmdir()
            except OSError:
                return


# --- checking and repairing ---------------------------------------------------------------------------------


def check(game: GameFolder, run: Run | None = None) -> dict[str, dict[str, list[str]]]:
    """Every file against the records: per part what is missing, changed or added."""
    run = run or Run()
    total = sum(len((game.record(p) or {"files": []})["files"]) for p in game.parts())
    done, out = 0, {}

    def tick() -> None:
        nonlocal done
        done += 1
        run.cancelled()
        run.tell("Checking the files", done / max(1, total))

    for part in game.parts():
        damage = game.damage(part, tick)
        settings = [n for n in damage.get("changed", []) if n in LOADER_SETTINGS]
        if settings:  # the player's to change
            left = [n for n in damage["changed"] if n not in LOADER_SETTINGS]
            damage = {**damage, "changed": left}
            damage = {k: v for k, v in damage.items() if v}
        if damage:
            out[part] = damage
            counts = {k: len(v) for k, v in damage.items()}
            log.warning("%s differs from its record: %s", part, counts)
    log.info("checked %d files in %d parts", done, len(game.parts()))
    return out


def repair(
    res: Resources,
    game: GameFolder,
    accept_untested: bool = False,
    run: Run | None = None,
) -> Outcome:
    """Puts back what is missing or changed. The ROM is needed only when a mod's own folder is damaged."""
    run = run or Run()
    check_place(game)
    if not game.parts():
        raise InstallError(words.NOTHING_INSTALLED)
    here = installed(game)
    if not here and not check(game, run):
        return Outcome(words.ALL_GOOD)
    if not here:
        return repair_shared(res, game, run)
    before = check(game, run)
    outdated = [
        s.pack.key
        for s in here.values()
        if needs_build(res, game, s.pack, installed_release(s), run.cancelled)
    ]
    if not before and not outdated:
        return Outcome(words.ALL_GOOD)
    titles = [PACKS[k].title for k in outdated]
    kept: list[Path] = []
    console_off = False
    for state in here.values():
        saves = game.record(MOD_SAVES_PART) is not None
        # a ROM chosen for something else does not come into it when none is needed
        source = res if state.pack.key in outdated else replace(res, rom=None)
        done = install(
            source, game, state.pack, state.language, saves, accept_untested, run
        )
        kept += done.kept
        console_off |= done.console_off
    return Outcome(
        words.repaired(before, titles, console_off), kept, console_off=console_off
    )


def repair_shared(res: Resources, game: GameFolder, run: Run) -> Outcome:
    """The loader and the saves plugins, after the last pack is gone."""
    files, dirs = loader_files(res.payload)
    check_loader(game, files)
    change = Change(game, ticker(run, "Preparing the files", len(files)))
    console_off = False
    with collecting(change):
        for part, name in ((RESCUE, rescue_name(game)), (MOD_SAVES_PART, MOD_SAVES)):
            if game.record(part) and name:
                change.put_part(
                    part, {f"{PLUGINS}/{name}": res.plugin(name)}, note_own(res)
                )
        if game.record(LOADER):
            console_off = put_loader(change, res, files, dirs)
    kept = commit(change, run)
    return Outcome(words.repaired({}, [], console_off), kept, console_off=console_off)


def rescue_name(game: GameFolder) -> str | None:
    return next((p.rescue for p in PACKS.values() if p.game is game.game), None)
