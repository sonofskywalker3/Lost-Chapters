"""The window's step for the ROM and the language. The ROM comes first: only the languages it holds are offered."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from . import state, words
from .building import look_at_rom
from .layout import BAD, GOOD, QUIET, Layout
from .packs import LANGUAGES, PACKS, Pack, Release
from .session import Session

ROM_TYPES = [("Game Boy Advance ROM", "*.gba"), ("All files", "*.*")]


class RomStep(Layout):
    """What is chosen here always fits together: the language is one of those ``offered``, or none yet."""

    session: Session
    release: Release | None  # the chosen ROM's
    wish: str  # the language asked for when the program was started, "" for none

    def _build_rom(self, box: ttk.LabelFrame) -> None:
        self._text(box, words.ROM_WHY)
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(6, 0))
        row.columnconfigure(1, weight=1)
        ttk.Label(row, text="Your ROM").grid(row=0, column=0, sticky="w")
        entry = ttk.Entry(row, textvariable=self.rom, state="readonly")
        entry.grid(row=0, column=1, sticky="ew", padx=8)
        button = ttk.Button(row, text="Choose...", command=self.choose_rom)
        button.grid(row=0, column=2)
        self.inputs.append(button)
        self.rom_note = ttk.Label(box, wraplength=self.wrap, justify="left")
        self.rom_note.pack(anchor="w")
        self.language_box = ttk.Frame(box)
        ttk.Label(self.language_box, text=words.LANGUAGE_QUESTION).pack(anchor="w")
        row = ttk.Frame(self.language_box)
        row.pack(anchor="w")
        self.choices: dict[str, tk.Widget] = {}
        for code, name in LANGUAGES.items():
            choice = ttk.Radiobutton(
                row, text=name, value=code, variable=self.language, command=self.refresh
            )
            self.choices[code] = choice
            self.inputs.append(choice)
        self._text(self.language_box, words.LANGUAGE_WHY)

    def chosen_packs(self) -> list[Pack]:
        game = self.session.game
        if game is None:
            return []
        return [
            p for k, p in PACKS.items() if self.packs[k].get() and p.game is game.game
        ]

    def rom_packs(self) -> list[Pack]:
        return self.chosen_packs() or list(PACKS.values())

    def installed(self) -> dict[str, state.PackState]:
        return state.installed(self.session.game) if self.session.game else {}

    def offered(self) -> tuple[str, ...]:
        """The languages to choose from: the ROM's, or while none is chosen those of what is installed."""
        if self.release:
            return self.release.languages
        for found in self.installed().values():
            return found.languages
        return ()

    def choose_rom(self) -> None:
        name = filedialog.askopenfilename(
            parent=self.root, title="Your ROM", filetypes=ROM_TYPES
        )
        if name:
            self.take_rom(Path(name))
            self.refresh()

    def take_rom(self, path: Path) -> None:
        """Takes the ROM when it is one the pack can be built from. A language chosen before that it does not hold
        is given up, and that is said."""
        try:
            release, problem = look_at_rom(path, self.rom_packs()[0])
        except OSError as error:
            release, problem = None, f"It cannot be read ({error.strerror})."
        self.release = release
        self.rom.set(str(path))
        self.session.set_rom(path if release else None)
        if release is None:
            self.rom_note.configure(text=problem, foreground=BAD)
        else:
            before = self.language.get() or self.wish
            text = words.rom_right(release, before)
            self.rom_note.configure(text=text, foreground=GOOD)
        self.fit_language()

    def fit_language(self) -> None:
        """Keeps the language when it is offered; else the one asked for, the installed one, or the only one."""
        offered = self.offered()
        installed = [found.language for found in self.installed().values()]
        only = offered if len(offered) == 1 else ()
        for language in (self.language.get(), self.wish, *installed, *only):
            if language in offered:
                self.language.set(language)
                return
        self.language.set("")

    def _show_rom(self) -> None:
        self._show_languages()
        if self.rom.get():  # what a chosen one is stays as ``take_rom`` said it
            return
        here = self.installed()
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

    def _show_languages(self) -> None:
        offered = self.offered()
        for code, choice in self.choices.items():
            choice.pack_forget()
            if code in offered:
                choice.pack(side="left", padx=(0, 12))
        if offered:
            self.language_box.pack(anchor="w", pady=(6, 0))
        else:
            self.language_box.pack_forget()
