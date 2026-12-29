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
from .building import look_at_rom
from .changes import stop_if
from .finding import find_games
from .gamefiles import GameFolder, InstallError
from .layout import APART, BAD, GOOD, NORMAL, QUIET, Layout, enable
from .packs import PACKS, STEAM, Pack, Release
from .removedialog import RemoveDialog
from .session import OK, REFUSED, STOPPED, Ending, Lock, Session, resources

log = logging.getLogger("lost_chapters")

POLL = 80  # milliseconds between looks at what the worker says
ROM_TYPES = [("Game Boy Advance ROM", "*.gba"), ("All files", "*.*")]
REPORT_NAME = "LostChapters-report.txt"


class Window(Layout):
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
        self.release: Release | None = None  # the chosen ROM's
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
        if args.language:
            self.language.set(args.language)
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
            if self.games:
                self.pick(self.games[0])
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
            self.show_installed_choices()
            self.refresh()
            if ending.status != OK:
                self.note_game(ending.text, BAD)
            elif ending.text:
                messagebox.showinfo(PROGRAM, ending.text, parent=self.root)

        def work(_run: operations.Run) -> operations.Outcome:
            return operations.Outcome(self.session.open(game.root))

        self.start("open the game", work, opened)

    def show_installed_choices(self) -> None:
        """The language of what is installed is chosen, so that an update keeps it."""
        if self.session.game is None or self.language.get():
            return
        for found in state.installed(self.session.game).values():
            if self.release is None or found.language in self.release.languages:
                self.language.set(found.language)

    def note_game(self, text: str, colour: str) -> None:
        self.game_note.set(text)
        self.game_label.configure(foreground=colour)

    # --- the language and the ROM --------------------------------------------------------------------

    def rom_packs(self) -> list[Pack]:
        return self.chosen_packs() or list(PACKS.values())

    def language_picked(self) -> None:
        """A ROM without the language just picked is put back, and the player told which to choose."""
        language, release = self.language.get(), self.release
        if release and language not in release.languages:
            pack = self.rom_packs()[0]
            self.drop_rom()
            text = words.rom_lacks(release, pack, language)
            messagebox.showwarning(PROGRAM, text, parent=self.root)
        self.refresh()

    def choose_rom(self) -> None:
        name = filedialog.askopenfilename(
            parent=self.root, title="Your ROM", filetypes=ROM_TYPES
        )
        if name:
            self.take_rom(Path(name))
            self.refresh()

    def take_rom(self, path: Path) -> None:
        """Takes the ROM when it is one the pack can be built from. One without the chosen language is taken only
        when the player gives up that language, so what is chosen always fits together."""
        try:
            release, problem = look_at_rom(path, self.rom_packs()[0])
        except OSError as error:
            release, problem = None, f"It cannot be read ({error.strerror})."
        if release is None:
            self.drop_rom()
            self.rom.set(str(path))
            self.rom_note.configure(text=problem, foreground=BAD)
            return
        language = self.language.get()
        if language and language not in release.languages:
            question = words.rom_or_language(release, language)
            if not messagebox.askokcancel(PROGRAM, question, parent=self.root):
                return
            only = release.languages[0] if len(release.languages) == 1 else ""
            self.language.set(only)
        self.release = release
        self.rom.set(str(path))
        self.session.set_rom(path)
        self.rom_note.configure(text=words.rom_right(release), foreground=GOOD)

    def drop_rom(self) -> None:
        self.release = None
        self.rom.set("")
        self.session.set_rom(None)

    # --- what can be done now ---------------------------------------------------------------------

    def chosen_packs(self) -> list[Pack]:
        game = self.session.game
        if game is None:
            return []
        return [
            p for k, p in PACKS.items() if self.packs[k].get() and p.game is game.game
        ]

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
        if game is not None and game.copy == STEAM:
            self.accept_box.pack(anchor="w")
            self.note_game(words.STEAM_WARNING, BAD)
            return
        self.accept_box.pack_forget()
        if game is None:
            return
        if game.build is None:
            self.note_game(words.unknown_store(game), BAD)
        else:
            text = f"{game.copy}, version {game.version}. This version is supported."
            self.note_game(text, GOOD)

    def _show_packs(self) -> None:
        game = self.session.game
        here = state.installed(game) if game else {}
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

    def _show_rom(self) -> None:
        """What to choose, while no ROM is chosen; what a chosen one is stays as ``take_rom`` said it."""
        if self.rom.get():
            return
        here = state.installed(self.session.game) if self.session.game else {}
        language, packs = self.language.get(), self.rom_packs()
        whole = all(
            (found := here.get(p.key))
            and found.rom
            and found.version == p.version
            and language in found.languages
            for p in packs
        )
        why, colour = ("To build it again", QUIET) if whole else ("Needed", BAD)
        text = f"{why}: {words.wanted_roms(packs[0], language)}"
        self.rom_note.configure(text=text, foreground=colour)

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
            return operations.Outcome("\n\n".join(texts), kept)

        self.start("install", work)

    def missing(self, game: GameFolder, packs: list[Pack]) -> str:
        """What the player still has to choose, "" when nothing."""
        if not packs:
            return "Tick what to install first."
        if game.copy == STEAM and not self.accept.get():
            return words.STEAM_NOT_ACCEPTED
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
            f"Remove {pack.title} from {game.game.title}?\n\n{words.RESCUE_STAYS}"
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
