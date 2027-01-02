"""The question before everything is removed: whether the saves plugins go too, and what that means."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import PROGRAM, words
from .gamefiles import GameFolder
from .state import MOD_SAVES_PART, RESCUE

WRAP = 420  # at 96 dots per inch


class RemoveDialog(tk.Toplevel):
    def __init__(self, parent: tk.Tk, game: GameFolder) -> None:
        super().__init__(parent)
        self.answer: tuple[bool, bool] | None = None
        self.title(PROGRAM)
        self.resizable(False, False)
        self.transient(parent)
        self.rescue, self.mod_saves = tk.BooleanVar(), tk.BooleanVar()
        wrap = round(WRAP * self.winfo_fpixels("1i") / 96)
        frame = ttk.Frame(self, padding=18)
        frame.pack()
        text = f"Remove everything this program put into {game.game.title}?"
        ttk.Label(frame, text=text, font=("Segoe UI", 10, "bold")).pack(anchor="w")
        place = ttk.Label(frame, text=words.changed_folder(game), wraplength=wrap)
        place.pack(anchor="w", pady=(4, 0))
        rescue = (RESCUE, "Also remove Save Rescue", self.rescue, words.RESCUE_WHY)
        saves = (
            MOD_SAVES_PART,
            "Also remove Mod Saves",
            self.mod_saves,
            words.MOD_SAVES_WHY,
        )
        here = [row for row in (rescue, saves) if game.record(row[0])]
        for _, label, value, why in here:
            tick = ttk.Checkbutton(frame, text=label, variable=value)
            tick.pack(anchor="w", pady=(12, 0))
            ttk.Label(frame, text=why, wraplength=wrap).pack(anchor="w", padx=(20, 0))
        if here:
            stay = ttk.Label(frame, text=words.STAY_WHY, wraplength=wrap)
            stay.pack(anchor="w", pady=(12, 0))
        row = ttk.Frame(frame)
        row.pack(anchor="e", pady=(16, 0))
        ttk.Button(row, text="Remove", command=self.yes).pack(side="left", padx=8)
        ttk.Button(row, text="Cancel", command=self.destroy).pack(side="left")
        self.bind("<Escape>", lambda _: self.destroy())
        self.geometry(f"+{parent.winfo_rootx() + 80}+{parent.winfo_rooty() + 120}")

    def yes(self) -> None:
        self.answer = (self.rescue.get(), self.mod_saves.get())
        self.destroy()

    def ask(self) -> tuple[bool, bool] | None:
        self.grab_set()
        self.focus_set()
        self.wait_window()
        return self.answer
