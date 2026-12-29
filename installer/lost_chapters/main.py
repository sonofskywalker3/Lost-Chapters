"""Starts the window; or does one thing without it (``--do``), which the checks of the finished program use.

LostChapters.exe
LostChapters.exe --do install --game <folder> --rom <USA ROM> --mod-saves yes|no
                 [--accept-untested] --result <file>
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from . import offline, operations, packs, removing, state, words
from .building import RUN_SCRIPT, run_script
from .changes import stop_if
from .gamefiles import InstallError
from .packs import EUROPE, JAPAN, PACKS, USA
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

    def language_help(text: str) -> str:
        return text if packs.OTHER_LANGUAGES_OFFERED else argparse.SUPPRESS

    ap.add_argument("--do", choices=ACTIONS, help="do this without a window")
    ap.add_argument("--game", type=Path, help="the game's folder")
    ap.add_argument("--pack", choices=PACKS, default=next(iter(PACKS)))
    ap.add_argument("--rom", type=Path, help=USA.title)
    ap.add_argument("--eu-rom", type=Path, help=language_help(EUROPE.title))
    ap.add_argument("--jp-rom", type=Path, help=language_help(JAPAN.title))
    codes = language_help("de,fr,it,es,ja or all")
    ap.add_argument("--languages", default="", help=codes)
    ap.add_argument("--mod-saves", choices=(YES, NO), help="keep modded saves apart")
    ap.add_argument("--accept-untested", action="store_true", help="a Steam copy")
    ap.add_argument("--also-rescue", action="store_true", help="remove-everything")
    ap.add_argument("--also-mod-saves", action="store_true", help="remove-everything")
    ap.add_argument("--stop-file", type=Path, help="cancel once this file is there")
    ap.add_argument("--result", type=Path, help="where to write how it ended")
    return ap


def chosen_languages(text: str, pack: str) -> tuple[str, ...]:
    known = PACKS[pack].languages
    if text.strip().lower() == "all":
        return tuple(known)
    codes = {c.strip().lower() for c in text.split(",") if c.strip()}
    if unknown := codes - known.keys():
        raise InstallError(f"Unknown language: {', '.join(sorted(unknown))}")
    return tuple(c for c in known if c in codes)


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
    languages = chosen_languages(args.languages, args.pack)
    apart = args.mod_saves == YES
    return operations.install(
        session.res, game, pack, languages, apart, args.accept_untested, run
    )


def command(args: argparse.Namespace) -> int:
    lock = Lock()
    if lock.held:
        session = Session(resources())
        fill_roms(session, args)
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


def fill_roms(session: Session, args: argparse.Namespace) -> None:
    given = ((USA, args.rom), (EUROPE, args.eu_rom), (JAPAN, args.jp_rom))
    for need, path in given:
        if path:
            session.set_rom(need.key, path.resolve())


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
