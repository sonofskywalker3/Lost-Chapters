"""Starts the window; or does one thing without it (``--do``), which the checks of the finished program use.

LostChapters.exe
LostChapters.exe --do install --game <folder> --rom <ROM> --language en --mod-saves yes|no
                 [--accept-untested] --result <file>
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from . import offline, operations, removing, state, words
from .building import RUN_SCRIPT, look_at_rom, run_script
from .changes import stop_if
from .gamefiles import InstallError
from .packs import LANGUAGES, PACKS, Pack
from .session import FAULT, OK, OPEN, REFUSED, STOPPED, Ending, Lock, Session, resources

log = logging.getLogger("lost_chapters")

EXIT = {OK: 0, REFUSED: 1, OPEN: 2, STOPPED: 3, FAULT: 4}
ACTIONS = (
    "status",
    "install",
    "check",
    "repair",
    "remove",
    "remove-everything",
    "report",
)
YES, NO = "yes", "no"


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="LostChapters")

    ap.add_argument("--do", choices=ACTIONS, help="do this without a window")
    ap.add_argument("--game", type=Path, help="the game's folder")
    ap.add_argument("--pack", choices=PACKS, default=next(iter(PACKS)))
    ap.add_argument("--rom", type=Path, help="your ROM: USA, Europe or Japan")
    said = "the language you play in, which the ROM must hold"
    ap.add_argument("--language", choices=LANGUAGES, help=said)
    ap.add_argument("--mod-saves", choices=(YES, NO), help="keep modded saves apart")
    ap.add_argument("--accept-untested", action="store_true", help="a Steam copy")
    ap.add_argument("--also-rescue", action="store_true", help="remove-everything")
    ap.add_argument("--also-mod-saves", action="store_true", help="remove-everything")
    ap.add_argument("--stop-file", type=Path, help="cancel once this file is there")
    ap.add_argument("--result", type=Path, help="where to write how it ended")
    return ap


def played_in(session: Session, pack: Pack, given: str | None) -> str:
    """The language asked for; or else the installed one, or the only one of the ROM. A choice is never guessed."""
    if given:
        return given
    assert session.game is not None
    release = look_at_rom(session.res.rom, pack)[0] if session.res.rom else None
    here = state.installed(session.game).get(pack.key)
    if here and (release is None or here.language in release.languages):
        return here.language
    if release and len(release.languages) == 1:
        return release.languages[0]
    raise InstallError(words.LANGUAGE_CHOOSE)


def act(session: Session, args: argparse.Namespace) -> operations.Outcome:
    if args.game is None:
        raise InstallError("Give the game's folder with --game.")
    said = session.open(args.game)
    game, pack = session.game, PACKS[args.pack]
    assert game is not None
    stop = args.stop_file
    run = operations.Run(cancelled=stop_if(lambda: bool(stop) and stop.exists()))
    if args.do == "status":
        return operations.Outcome("\n".join(filter(None, (said, state.describe(game)))))
    if args.do == "report":
        return operations.Outcome(session.report())
    if args.do == "check":
        found = operations.check(game, run)
        if found:
            raise InstallError(json.dumps(found))
        return operations.Outcome(words.ALL_GOOD)
    if args.do == "repair":
        return operations.repair(session.res, game, args.accept_untested, run)
    if args.do == "remove":
        return removing.remove(game, pack, run)
    if args.do == "remove-everything":
        return removing.remove_everything(
            game, args.also_rescue, args.also_mod_saves, run
        )
    if args.mod_saves is None and not state.has_mod_saves(game):
        raise InstallError(words.SAVES_CHOOSE)
    language = played_in(session, pack, args.language)
    apart = args.mod_saves == YES
    return operations.install(
        session.res, game, pack, language, apart, args.accept_untested, run
    )


def command(args: argparse.Namespace) -> int:
    lock = Lock()
    if lock.held:
        session = Session(resources())
        session.set_rom(args.rom.resolve() if args.rom else None)
        ending = session.do(args.do, lambda: act(session, args))
        session.close()
        lock.release()
    else:
        ending = Ending(OPEN, words.ALREADY_OPEN)
    if args.result:
        args.result.write_text(json.dumps(vars(ending), indent=1), encoding="utf-8")
    elif sys.stdout:
        sys.stdout.write(f"{ending.status}: {ending.text}\n")
    return EXIT[ending.status]


def main(argv: Sequence[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    offline.stand_in()
    scripts = str(resources().scripts)
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    if argv[:1] == [RUN_SCRIPT]:
        return run_script(argv[1:])
    args = parser().parse_args(argv)
    if args.do:
        return command(args)
    from .window import run_window

    return run_window(args)
