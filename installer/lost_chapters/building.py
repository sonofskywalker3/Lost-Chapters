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
from dataclasses import dataclass, field
from pathlib import Path

from .gamefiles import NO_WINDOW, GameFolder, InstallError, hash_or_none, inside
from .packs import LOADER_NEEDED, SOUL_OF_CHAOS, Pack, RomNeed

log = logging.getLogger("lost_chapters")

RUN_SCRIPT = "--run-script"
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
    roms: dict[str, Path] = field(default_factory=dict)

    @property
    def copies(self) -> Path:
        return self.home / "games"

    def plugin(self, name: str) -> bytes:
        return (self.payload / name).read_bytes()


# --- ROMs --------------------------------------------------------------------------------------------


def needed_roms(pack: Pack, languages: tuple[str, ...]) -> list[RomNeed]:
    wanted = [pack.rom, *(pack.languages[c][1] for c in languages)]
    return list(dict.fromkeys(wanted))


def check_rom(path: Path, need: RomNeed) -> str | None:
    """None when the file is the ROM ``need`` asks for, else what is wrong, for the player."""
    if not path.is_file():
        return "There is no such file."
    if path.suffix.lower() in (".zip", ".7z", ".rar"):
        return "This is a packed file. Unpack it first and choose the .gba file in it."
    data = path.read_bytes() if path.stat().st_size <= 1 << 26 else b""
    sha1 = hashlib.sha1(data, usedforsecurity=False).hexdigest()
    if sha1 == need.sha1:
        return None
    from legacy.common import rom

    other = next((s for s in rom.SUPPORTED if s.sha1 == sha1), None)
    if other:
        return f"This is {other.title}. Needed here: {need.title}."
    return (
        f"This is not {need.title}, or it was changed (a patch, a translation, a bad copy). "
        f"The right file has the SHA-1 {need.sha1}; this one has {sha1}."
    )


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
    game: GameFolder, roms: dict[str, Path], languages: tuple[str, ...], work: Path
) -> tuple[list[Step], Path]:
    export, gba, out = work / "export", work / "rom", work / SOUL_OF_CHAOS.mod_folder
    speech: list[object] = ["--languages", ",".join(languages)] if languages else []
    for need, option in (("ff12_gba_eu", "--eu-rom"), ("ff12_gba_jp", "--jp-rom")):
        if need in roms:
            speech += [option, roms[need]]
    export_args = ("--game", game.root, "--out", export, "--groups", "*")
    rom_args = ("extract", roms["ff12_gba_us"], gba, "--all")
    build_args = ("--export", export, "--gba", gba, "--game", game.root, "--out", out)
    steps = [
        Step("Reading your game", "pr_export.py", export_args, 70, export, 855, True),
        Step("Reading your ROM", "legacy/ff1", rom_args, 130, gba, 980),
        Step(
            "Building Soul of Chaos",
            "soc_build.py",
            (*build_args, *speech, "soc"),
            200 if languages else 140,
            out.with_name(out.name + ".building"),
            2600,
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
    languages: tuple[str, ...],
    work: Path,
    tell: Tell,
    cancelled: Cancelled,
) -> Path:
    """The pack's Magicite folder, built in ``work``. Nothing in the game's folder changes."""
    roms = {n.key: res.roms[n.key] for n in needed_roms(pack, languages)}
    steps, out = STEPS[pack.key](game, roms, languages, work)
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
