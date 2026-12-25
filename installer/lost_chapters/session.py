"""What the window and the command line share: the program's folders, the lock against a second copy, its log, and
one way to run a piece of work and say how it ended."""

from __future__ import annotations

import logging
import os
import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import PROGRAM, VERSION, operations, state, words
from .building import Resources, clear_work
from .changes import JOURNAL
from .gamefiles import OWN, Cancelled, GameFolder, InstallError
from .packs import PACKS
from .playerlog import LOG_NAME, PlayerLog, Privacy, report, system_line

log = logging.getLogger("lost_chapters")

MUTEX = "Global\\LostChaptersInstaller"
# for tests only: copies with different values run side by side, each on its own game folder and LOCALAPPDATA
LANE = "LOST_CHAPTERS_TEST_LANE"
ERROR_ALREADY_EXISTS, ERROR_ACCESS_DENIED = 183, 5
OK, REFUSED, OPEN, STOPPED, FAULT = "ok", "refused", "open", "cancelled", "error"
LOADER_LOG = "LogOutput.log"
HOME = "LostChapters"


class Lock:
    """Held while one copy of the program is open. Windows lets it go even when the program is killed."""

    def __init__(self, name: str | None = None) -> None:
        name = name or MUTEX + os.environ.get(LANE, "")
        self._handle: int | None = None
        self.held = True
        if sys.platform != "win32":
            return
        import ctypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.restype = ctypes.c_void_p
        kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
        self._kernel = kernel
        self._handle = kernel.CreateMutexW(None, False, name)
        error = ctypes.get_last_error()
        if not self._handle or error in (ERROR_ALREADY_EXISTS, ERROR_ACCESS_DENIED):
            self.release()
            self.held = False

    def release(self) -> None:
        if self._handle:
            self._kernel.CloseHandle(self._handle)
            self._handle = None


@dataclass
class Ending:
    status: str
    text: str
    kept: list[str] = field(default_factory=list)
    built: bool = False


def resources() -> Resources:
    """From the package, or from the repo when run from source."""
    local = os.environ.get("LOCALAPPDATA")
    home = (Path(local) if local else Path.home() / "AppData" / "Local") / HOME
    if getattr(sys, "frozen", False):
        top = Path(getattr(sys, "_MEIPASS", "."))
        return Resources(top / "scripts", top / "payload", home)
    repo = Path(__file__).resolve().parents[2]
    return Resources(repo / "scripts", repo / "installer/packaging/out/payload", home)


class Session:
    def __init__(self, res: Resources) -> None:
        self.res = res
        self.privacy = Privacy()
        self.game: GameFolder | None = None
        self.checked = ""
        self.handler = PlayerLog(res.home, self.privacy)
        log.setLevel(logging.INFO)
        log.addHandler(self.handler)
        free = shutil.disk_usage(res.home).free >> 20
        commit = state.build_id(res)
        log.info("%s %s, commit %s", PROGRAM, VERSION, commit)
        log.info("%s; %d MB free for building", system_line(), free)
        clear_work(res.home / "work")  # of a run that was killed

    def close(self) -> None:
        log.removeHandler(self.handler)
        self.handler.close()

    def set_rom(self, key: str, path: Path | None) -> None:
        if path is None:
            self.res.roms.pop(key, None)
            return
        self.privacy.hide(path, "<ROM>", name_too=True)
        self.privacy.hide(path.parent, "<ROM folder>")
        self.res.roms[key] = path

    def open(self, folder: Path) -> str:
        """Makes the game in ``folder`` the one to work on; what was said about a change cut off."""
        game, done = state.open_game(folder, self.res)
        self.use(game)
        return done

    def use(self, game: GameFolder) -> None:
        self.game = game
        self.privacy.hide(game.root, "<game>")
        clear_work(game.own / "work")
        log.info("%s", state.describe(game))

    def do(self, name: str, work: Callable[[], operations.Outcome]) -> Ending:
        """Runs ``work``; every way it can end becomes a text for the player and a RESULT line."""
        try:
            done = work()
            text = done.text
            if done.kept:
                text += f"\n\n{words.kept_note(done.kept)}"
            if self.game and self.game.path(f"{OWN}/{JOURNAL}").exists():
                text += f"\n\n{words.UNFINISHED}"
            ending = Ending(OK, text, [str(p) for p in done.kept], done.built)
        except Cancelled as error:
            ending = Ending(STOPPED, str(error))
        except InstallError as error:
            ending = Ending(REFUSED, str(error))
        except OSError as error:
            log.exception("%s", name)
            ending = Ending(REFUSED, words.windows_error(error))
        except Exception as error:
            log.exception("%s", name)
            ending = Ending(FAULT, words.unexpected(error))
        level = logging.INFO if ending.status in (OK, STOPPED) else logging.WARNING
        first = ending.text.splitlines()[0] if ending.text else ""
        log.log(level, "RESULT %s: %s. %s", name, ending.status, first)
        return ending

    def report(self) -> str:
        """The text of the one file a player sends."""
        others: list[Path] = []
        facts = [f"{PROGRAM} {VERSION}, commit {state.build_id(self.res)}"]
        facts.append(system_line())
        if self.game:
            facts += [state.describe(self.game), self._check()]
            top = self.game.path("BepInEx")
            mods = [top / p.log for p in PACKS.values() if p.game is self.game.game]
            others = [*mods, top / LOADER_LOG]
        else:
            facts.append("no game chosen")
        log_file = self.res.home / LOG_NAME
        return report(log_file, others, "\n".join(facts), self.privacy)

    def _check(self) -> str:
        assert self.game is not None
        try:
            damage = operations.check(self.game)
        except (InstallError, OSError) as error:
            return f"check of the files failed: {error}"
        if not damage:
            return "check of the files: all as installed"
        lines = ["check of the files:"]
        for part, kinds in damage.items():
            for kind, names in kinds.items():
                lines.append(
                    f"  {part}, {kind} ({len(names)}): {', '.join(names[:20])}"
                )
        return "\n".join(lines)
