"""Building a pack on the player's machine from the player's own game and ROM, with the workbench's scripts as
they are, each in a process of its own (so that Cancel can end it at once)."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import runpy
import shutil
import subprocess
import sys
import threading
import time
import traceback
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import words
from .gamefiles import NO_WINDOW, GameFolder, InstallError, hash_or_none, inside
from .packs import JAPAN, LOADER_NEEDED, SOUL_OF_CHAOS, Pack, Release

log = logging.getLogger("lost_chapters")

RUN_SCRIPT = "--run-script"
PACKED = (".zip", ".7z", ".rar")
BIGGEST_ROM = 1 << 26
HEADER_CODE, HEADER_VERSION = slice(0xAC, 0xB0), 0xBC  # in a GBA ROM
JAPAN_FIRST_PRINT = 0
WORK_BYTES = 1 << 30  # a build needs about 500 MB
LOOK_EVERY = 0.5  # seconds between looks at a running script
LOADER_FOLDER, LOADER_NOTE = "loader", "loader.json"
SYNCHRONIZE = 0x00100000
WAIT_FOREVER = 0xFFFFFFFF
LAST_LINES = 25

Tell = Callable[[str, float], None]  # what is being done, and how far (0 to 1)
Cancelled = Callable[[], None]  # raises when the player pressed Cancel


@dataclass
class Resources:
    """What ships with the installer, and the folder of its own under the player's AppData."""

    scripts: Path
    payload: Path
    home: Path
    rom: Path | None = None  # the one the player chose

    @property
    def copies(self) -> Path:
        return self.home / "games"

    def plugin(self, name: str) -> bytes:
        return (self.payload / name).read_bytes()


# --- the ROM ------------------------------------------------------------------------------------------


def look_at_rom(path: Path, pack: Pack) -> tuple[Release | None, str]:
    """Which of ``pack``'s ROMs the file is; or None, and what is wrong with it, for the player."""
    if not path.is_file():
        return None, "There is no such file."
    if path.suffix.lower() in PACKED:
        return None, words.ROM_PACKED
    data = path.read_bytes() if path.stat().st_size <= BIGGEST_ROM else b""
    sha1 = hashlib.sha1(data, usedforsecurity=False).hexdigest()
    for release in pack.roms:
        if release.sha1 == sha1:
            return release, ""
    from legacy.common import rom

    if other := next((s for s in rom.SUPPORTED if s.sha1 == sha1), None):
        return None, words.rom_of_another_game(other.title, pack)
    code = data[HEADER_CODE].decode("ascii", "replace")
    known = next((r for r in pack.roms if r.code == code), None)
    if known is None:
        return None, words.rom_unknown(pack, sha1)
    if known is JAPAN and data[HEADER_VERSION] == JAPAN_FIRST_PRINT:
        return None, words.ROM_JAPAN_FIRST
    return None, words.rom_changed(known, sha1)


def release_for(rom: Path | None, pack: Pack, language: str) -> Release:
    """The release the player's ROM is, when the mod can be built from it in ``language``."""
    if rom is None:
        raise InstallError(words.rom_missing(pack, language))
    release, problem = look_at_rom(rom, pack)
    if release is None:
        raise InstallError(words.rom_refused(problem, pack, language))
    if language not in release.languages:
        raise InstallError(words.rom_lacks(release, pack, language))
    return release


# --- the loader ----------------------------------------------------------------------------------------


def loader_files(payload: Path) -> tuple[dict[str, bytes], list[str]]:
    """BepInEx's and Magicite's files and empty folders, as they are in the package, each checked."""
    note = json.loads((payload / LOADER_NOTE).read_text(encoding="utf-8"))
    top, files = payload / LOADER_FOLDER, {}
    for name, sha in note["files"].items():
        path = inside(top, name)
        if hash_or_none(path) != sha:
            raise InstallError(
                f"This program is not whole: its copy of {path.name} is missing or changed. A virus scanner may "
                "have taken it. Unpack the program again, all of it, into a new folder. Nothing was changed."
            )
        files[name] = path.read_bytes()
    if missing := sorted(LOADER_NEEDED - files.keys()):
        raise InstallError(
            f"This package cannot install yet: it was made without {', '.join(missing)}, which the mod needs. "
            "Nothing was changed."
        )
    return files, note["folders"]


# --- building ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Step:
    """One script. ``count``: a folder whose files, or folders in it, show how far it is, out of ``of``."""

    title: str
    script: str
    args: tuple[object, ...]
    seconds: int  # on an ordinary PC; its share of the bar
    count: Path
    of: int
    folders: bool = False


def soul_of_chaos_steps(
    game: GameFolder, rom: Path, work: Path
) -> tuple[list[Step], Path]:
    export, gba, out = work / "export", work / "rom", work / SOUL_OF_CHAOS.mod_folder
    export_args = ("--game", game.root, "--out", export, "--groups", "*")
    rom_args = ("extract", rom, gba, "--all")
    build_args = ("--export", export, "--gba", gba, "--rom", rom)
    build_args += ("--game", game.root, "--out", out)
    steps = [
        Step("Reading your game", "pr_export.py", export_args, 70, export, 855, True),
        Step("Reading your ROM", "legacy/ff1", rom_args, 130, gba, 4200),
        Step(
            "Building Soul of Chaos",
            "soc_build.py",
            (*build_args, "soc"),
            180,
            out.with_name(out.name + ".building"),
            3000,
        ),
    ]
    return steps, out


STEPS = {SOUL_OF_CHAOS.key: soul_of_chaos_steps}


def work_folder(res: Resources, game: GameFolder) -> Path:
    """A new folder to build in, where there is room: the player's AppData, else the game's drive."""
    for top in (res.home / "work", game.own / "work"):
        clear_work(top)
        if shutil.disk_usage(existing(top)).free >= WORK_BYTES:
            work = top / uuid.uuid4().hex[:8]
            work.mkdir(parents=True)
            return work
    raise InstallError(
        "Building needs 1 GB of free space, on drive "
        f"{res.home.drive or res.home.anchor} or on the game's drive. Nothing was changed."
    )


def existing(path: Path) -> Path:
    while not path.exists():
        path = path.parent
    return path


def clear_work(top: Path) -> None:
    if top.is_dir():
        shutil.rmtree(top, ignore_errors=True)


def build(
    res: Resources,
    pack: Pack,
    game: GameFolder,
    rom: Path,
    work: Path,
    tell: Tell,
    cancelled: Cancelled,
) -> Path:
    """The pack's Magicite folder, built in ``work``. Nothing in the game's folder changes."""
    steps, out = STEPS[pack.key](game, rom, work)
    total, before = sum(s.seconds for s in steps), 0
    for step in steps:
        share, done = step.seconds / total, before / total

        def progress(part: float, step: Step = step, share=share, done=done) -> None:
            tell(step.title, done + share * part)

        _run(res, step, work, progress, cancelled)
        before += step.seconds
    if not out.is_dir():
        raise InstallError("The build ended without a mod. Nothing was changed.")
    return out


def _run(
    res: Resources,
    step: Step,
    work: Path,
    progress: Callable[[float], None],
    cancelled: Cancelled,
) -> None:
    start = time.monotonic()
    me = [sys.executable]
    if not getattr(sys, "frozen", False):
        me.append(str(Path(sys.argv[0]).resolve()))
    output = work / f"{step.count.name}.log"
    command = [*me, RUN_SCRIPT, output, os.getpid(), res.scripts / step.script]
    child = subprocess.Popen(
        [*map(str, command), *map(str, step.args)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=NO_WINDOW,
    )
    try:
        while child.poll() is None:
            cancelled()
            progress(min(0.99, count(step) / step.of))
            time.sleep(LOOK_EVERY)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
    lines = []
    if output.is_file():
        lines = output.read_text(encoding="utf-8", errors="replace").splitlines()
    if child.returncode:
        tail = "\n".join(lines[-LAST_LINES:])
        log.error("%s ended with %s:\n%s", step.title, child.returncode, tail)
        raise InstallError(
            f"'{step.title}' did not work, so nothing was changed. Press \"Save a report\" and send me that "
            f"file.\n{lines[-1] if lines else ''}"
        )
    for line in lines:
        if line.startswith("WARNING"):
            log.info("%s: %s", step.title, line)
    log.info(
        "%s: %.0f s, %d files. %s",
        step.title,
        time.monotonic() - start,
        count(step),
        "\n".join(lines[-LAST_LINES:]) if step.script == "soc_build.py" else "",
    )


def count(step: Step) -> int:
    if step.folders:
        return sum(1 for _ in step.count.iterdir()) if step.count.is_dir() else 0
    return sum(len(files) for _, _, files in os.walk(step.count))


def run_script(args: list[str]) -> int:
    """A builder script as ``python <script> <args>`` would run it: <output file> <parent> <script> ..."""
    output, parent, script = Path(args[0]), int(args[1]), Path(args[2])
    threading.Thread(target=_end_with, args=(parent,), daemon=True).start()
    with output.open("w", encoding="utf-8", buffering=1) as out:
        sys.stdout = sys.stderr = out
        sys.argv = args[2:]
        sys.path[0:0] = [str(script if script.is_dir() else script.parent)]
        try:
            runpy.run_path(str(script), run_name="__main__")
        except SystemExit as end:
            if end.code and not isinstance(end.code, int):
                print(end.code)
            return end.code if isinstance(end.code, int) else int(bool(end.code))
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            return 1
    return 0


def _end_with(parent: int) -> None:
    """Ends this process when the installer that started it is gone."""
    if sys.platform != "win32":
        return
    import ctypes

    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    handle = kernel.OpenProcess(SYNCHRONIZE, False, parent)
    if handle:
        kernel.WaitForSingleObject(handle, WAIT_FOREVER)
    os._exit(1)
