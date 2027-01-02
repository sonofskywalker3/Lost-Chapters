"""The window. It asks and shows; the work is in operations.py and removing.py, on a thread of its own.

The plan of the window (the found folders in a list with a button to choose another, one column of steps) is after
Job Fair's launcher (MIT, (c) 2026 IXTLIA; notices/Job-Fair-LICENSE.txt).
"""

from __future__ import annotations

import argparse
import logging
import queue
import sys
import threading
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox

from . import PROGRAM, operations, removing, state, words
from .changes import stop_if
from .finding import find_games
from .gamefiles import GameFolder, InstallError
from .layout import APART, BAD, GOOD, NORMAL, enable
from .packs import PACKS, STEAM, Pack
from .removedialog import RemoveDialog
from .romstep import RomStep
from .session import OK, REFUSED, STOPPED, Ending, Lock, Session, resources

log = logging.getLogger("lost_chapters")

POLL = 80  # milliseconds between looks at what the worker says
REPORT_NAME = "LostChapters-report.txt"


class Window(RomStep):
    def __init__(self, root: tk.Tk, session: Session, args: argparse.Namespace) -> None:
        self.root, self.session = root, session
        self.games: list[GameFolder] = []
        self.busy = False
        self.stop = threading.Event()
        self.locked_in = False  # the files are changing: Cancel does nothing now
        self.gate = (
            threading.Lock()
        )  # between the stop and the moment the files start to change
        self.closing = False
        self.release = None
        self.said: queue.Queue[Callable[[], None]] = queue.Queue()
        self._variables()
        self._build()
        if not state.proven(session.res):
            root.title(f"{root.title()} {words.NOT_PROVEN}")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._prefill(args)
        root.after(POLL, self._listen)
        self.look_for_games(args.game)

    def _prefill(self, args: argparse.Namespace) -> None:
        self.wish = args.language or ""
        if args.rom:
            self.take_rom(args.rom.resolve())
        if args.mod_saves:
            self.saves.set(APART if args.mod_saves == "yes" else NORMAL)

    # --- what the worker says --------------------------------------------------------------------

    def _listen(self) -> None:
        while True:
            try:
                self.said.get_nowait()()
            except queue.Empty:
                break
        self.root.after(POLL, self._listen)

    def tell(self, text: str, part: float) -> None:
        def show() -> None:
            if self.busy and not self.stop.is_set():
                self.status.set(f"{text}: {part:.0%}")
            self.bar["value"] = part * 1000

        self.said.put(show)

    def no_return(self) -> None:
        with self.gate:  # either the stop came first, or it comes too late
            stop_if(self.stop.is_set)()
            self.locked_in = True
        self.said.put(self.refresh)

    def start(
        self,
        name: str,
        work: Callable[[operations.Run], operations.Outcome],
        after: Callable[[Ending], None] | None = None,
    ) -> None:
        self.busy, self.locked_in = True, False
        self.stop.clear()
        self.status.set("Working...")
        self.refresh()
        run = operations.Run(self.tell, stop_if(self.stop.is_set), self.no_return)

        def go() -> None:
            ending = self.session.do(name, lambda: work(run))
            self.said.put(lambda: self.ended(ending, after))

        threading.Thread(target=go, daemon=True).start()

    def ended(self, ending: Ending, after: Callable[[Ending], None] | None) -> None:
        self.busy = self.locked_in = False
        if self.closing:
            self.root.destroy()
            return
        self.bar["value"] = 1000 if ending.status == OK else 0
        self.status.set(ending.text.splitlines()[0] if ending.text else "")
        self.refresh()
        if after:
            after(ending)
        elif ending.status in (OK, STOPPED):
            messagebox.showinfo(PROGRAM, ending.text, parent=self.root)
        elif ending.status == REFUSED:
            messagebox.showwarning(PROGRAM, ending.text, parent=self.root)
        else:
            messagebox.showerror(PROGRAM, ending.text, parent=self.root)

    # --- the game --------------------------------------------------------------------------------

    def look_for_games(self, given: Path | None) -> None:
        self.game_note.set("Looking for your game...")
        found: list[GameFolder] = []

        def look(_run: operations.Run) -> operations.Outcome:
            if given:
                found.append(GameFolder.open(given, self.session.res.copies))
            found.extend(find_games(self.session.res.copies))
            return operations.Outcome("")

        def show(ending: Ending) -> None:
            for game in found:
                self.add_game(game)
            if given or len(self.games) == 1:
                if self.games:
                    self.pick(self.games[0])
                    return
            elif self.games:  # which one is played, only the player knows
                self.bar["value"] = 0
                self.status.set("")
                self.note_game(words.several(len(self.games)), BAD)
                return
            self.bar["value"] = 0
            self.status.set("")
            self.note_game(ending.text or words.NO_GAME, BAD)

        self.start("look for games", look, show)

    def add_game(self, game: GameFolder) -> GameFolder:
        for known in self.games:
            if known.root == game.root:
                return known
        self.games.append(game)
        self.game_list["values"] = [self.game_line(g) for g in self.games]
        return game

    def game_line(self, game: GameFolder) -> str:
        return f"{game.game.title} ({game.copy}): {game.root}"

    def _game_picked(self, _event: object) -> None:
        self.game_list.selection_clear()
        self.pick(self.games[self.game_list.current()])

    def choose_game(self) -> None:
        folder = filedialog.askdirectory(
            parent=self.root, title="The game's folder", mustexist=True
        )
        if not folder:
            return
        try:
            game = GameFolder.open(Path(folder), self.session.res.copies)
        except (InstallError, OSError) as error:
            messagebox.showwarning(PROGRAM, str(error), parent=self.root)
            return
        self.pick(self.add_game(game))

    def pick(self, game: GameFolder) -> None:
        """Opens it, which also puts right a change that had been cut off."""
        self.game_text.set(self.game_line(game))
        self.accept.set(False)
        self.session.game = None

        def opened(ending: Ending) -> None:
            self.status.set("")
            self.bar["value"] = 0
            self.language.set(
                ""
            )  # what was chosen for another copy of the game is not meant for this one
            self.fit_language()  # that of what is installed, so that an update keeps it
            self.refresh()
            if ending.status != OK:
                self.note_game(ending.text, BAD)
            elif ending.text:
                messagebox.showinfo(PROGRAM, ending.text, parent=self.root)

        def work(_run: operations.Run) -> operations.Outcome:
            return operations.Outcome(self.session.open(game.root))

        self.start("open the game", work, opened)

    def note_game(self, text: str, colour: str) -> None:
        self.game_note.set(text)
        self.game_label.configure(foreground=colour)

    # --- what can be done now ---------------------------------------------------------------------

    def refresh(self) -> None:
        self._show_game()
        self._show_packs()
        self._show_rom()
        self._show_saves()
        game = self.session.game
        ours = bool(game and game.parts())
        for widget in self.inputs:
            enable(widget, not self.busy)
        enable(self.go, not self.busy and game is not None)
        enable(self.mend, not self.busy and ours)
        enable(self.clear, not self.busy and ours)
        enable(self.report, not self.busy)
        waiting = self.busy and not self.locked_in and not self.stop.is_set()
        enable(self.cancel, waiting)

    def _show_game(self) -> None:
        game = self.session.game
        if game is None:
            self.accept_box.pack_forget()
            return
        target = words.target(game, len(self.games))
        if game.copy == STEAM:
            self.accept_box.pack(anchor="w")
            self.note_game(f"{target}\n{words.STEAM_WARNING}", BAD)
            return
        self.accept_box.pack_forget()
        if game.build is None:
            self.note_game(f"{target}\n{words.unknown_store(game)}", BAD)
        else:
            self.note_game(f"{target}\nThis version is supported.", GOOD)

    def _show_packs(self) -> None:
        here = self.installed()
        go = "Install"
        for key, pack in PACKS.items():
            found = here.get(key)
            if not found:
                self.pack_notes[key].set("Not installed")
                self.pack_buttons[key].pack_forget()
                continue
            text = f"Installed: {found.version}, {words.names(found.languages)}"
            self.pack_notes[key].set(text)
            self.pack_buttons[key].pack(side="left", padx=(12, 0))
            go = "Update" if found.version != pack.version else "Install again"
        self.go.configure(text=go)

    def _show_saves(self) -> None:
        game = self.session.game
        there = game is not None and state.has_mod_saves(game)
        self.saves_there.pack_forget()
        self.saves_ask.pack_forget()
        (self.saves_there if there else self.saves_ask).pack(anchor="w")
        if game and game.copy == STEAM:
            self.saves_steam.pack(anchor="w", pady=(4, 0))
        else:
            self.saves_steam.pack_forget()

    # --- doing it ---------------------------------------------------------------------------------

    def install(self) -> None:
        game, packs = self.session.game, self.chosen_packs()
        if game is None:
            return
        problem = self.missing(game, packs)
        if problem:
            messagebox.showwarning(PROGRAM, problem, parent=self.root)
            return
        apart, accept = self.saves.get() == APART, self.accept.get()
        language = self.language.get()

        def work(run: operations.Run) -> operations.Outcome:
            texts, kept = [], []
            for pack in packs:
                done = operations.install(
                    self.session.res, game, pack, language, apart, accept, run
                )
                texts.append(done.text)
                kept += done.kept
            if game.copy == STEAM:
                texts.append(words.STEAM_AFTER)
            texts.append(words.changed_folder(game))
            return operations.Outcome("\n\n".join(texts), kept)

        self.start("install", work)

    def missing(self, game: GameFolder, packs: list[Pack]) -> str:
        """What the player still has to choose, "" when nothing."""
        if not packs:
            return "Tick what to install first."
        if game.copy == STEAM and not self.accept.get():
            return words.STEAM_NOT_ACCEPTED
        if not self.offered():
            return words.ROM_CHOOSE
        if not self.language.get():
            return words.LANGUAGE_CHOOSE
        if not state.has_mod_saves(game) and not self.saves.get():
            return words.SAVES_CHOOSE
        return ""

    def repair(self) -> None:
        game, accept = self.session.game, self.accept.get()
        if game is None:
            return
        self.start(
            "check and repair",
            lambda run: operations.repair(self.session.res, game, accept, run),
        )

    def remove(self, pack: Pack) -> None:
        game = self.session.game
        if game is None:
            return
        question = (
            f"Remove {pack.title} from {game.game.title}?\n\n"
            f"{words.changed_folder(game)}\n\n{words.RESCUE_STAYS}"
        )
        if messagebox.askokcancel(PROGRAM, question, parent=self.root):
            self.start("remove", lambda run: removing.remove(game, pack, run))

    def remove_everything(self) -> None:
        game = self.session.game
        if game is None:
            return
        answer = RemoveDialog(self.root, game).ask()
        if answer is None:
            return
        rescue, saves = answer
        self.start(
            "remove everything",
            lambda run: removing.remove_everything(game, rescue, saves, run),
        )

    def save_report(self) -> None:
        name = filedialog.asksaveasfilename(
            parent=self.root,
            title="Save the report",
            initialfile=REPORT_NAME,
            defaultextension=".txt",
        )
        if not name:
            return

        def work(_run: operations.Run) -> operations.Outcome:
            Path(name).write_text(self.session.report(), encoding="utf-8")
            return operations.Outcome(words.REPORT_SAVED)

        self.start("save a report", work)

    def ask_stop(self) -> None:
        with self.gate:
            if self.locked_in:
                return
            self.stop.set()
        self.status.set("Stopping...")
        self.refresh()

    def close(self) -> None:
        if self.locked_in:
            return  # a few seconds, and then the window can be closed
        if self.busy:
            if not messagebox.askokcancel(PROGRAM, words.CLOSE_BUSY, parent=self.root):
                return
            if (
                self.busy
            ):  # closed by ``ended``, when the work has let go of the game's folder
                self.closing = True
                self.ask_stop()
                return
        self.root.destroy()


def sharp() -> None:
    """Letters at the screen's own size, not stretched."""
    if sys.platform == "win32":
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except OSError:
            log.debug("the window may look blurred")


def run_window(args: argparse.Namespace) -> int:
    sharp()
    root = tk.Tk()
    lock = Lock()
    if not lock.held:
        root.withdraw()
        messagebox.showwarning(PROGRAM, words.ALREADY_OPEN)
        root.destroy()
        return 2
    session = Session(resources())
    Window(root, session, args)
    root.mainloop()
    session.close()
    lock.release()
    return 0
