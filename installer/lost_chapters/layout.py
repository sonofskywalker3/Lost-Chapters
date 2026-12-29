"""How the window looks: its widgets, top to bottom. What they do is in window.py."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import PROGRAM, VERSION, packs, words
from .packs import EUROPE, GAMES, JAPAN, PACKS, USA, Pack, RomNeed

WRAP = 610  # at 96 dots per inch
NOTE_INDENT = 90
PLAIN_DPI = 96
SCREEN_EDGE = 130  # the title bar and the task bar
ROMS = (USA, EUROPE, JAPAN)
GOOD, BAD, QUIET = "#1a7f37", "#b42318", "#5f6368"
APART, NORMAL = "apart", "normal"


class Layout:
    """The widgets and their variables; window.Window gives the actions they call."""

    root: tk.Tk

    def refresh(self) -> None:
        raise NotImplementedError

    def _game_picked(self, _event: object) -> None:
        raise NotImplementedError

    def choose_game(self) -> None:
        raise NotImplementedError

    def remove(self, pack: Pack) -> None:
        raise NotImplementedError

    def choose_rom(self, need: RomNeed) -> None:
        raise NotImplementedError

    def install(self) -> None:
        raise NotImplementedError

    def ask_stop(self) -> None:
        raise NotImplementedError

    def save_report(self) -> None:
        raise NotImplementedError

    def remove_everything(self) -> None:
        raise NotImplementedError

    def repair(self) -> None:
        raise NotImplementedError

    def _variables(self) -> None:
        self.game_text = tk.StringVar()
        self.game_note = tk.StringVar()
        self.accept = tk.BooleanVar()
        self.saves = tk.StringVar()
        self.status = tk.StringVar()
        self.packs = {k: tk.BooleanVar(value=len(PACKS) == 1) for k in PACKS}
        self.pack_notes = {k: tk.StringVar() for k in PACKS}
        self.pack_buttons: dict[str, ttk.Button] = {}
        self.language_names = {
            c: n for p in PACKS.values() for c, (n, _) in p.languages.items()
        }
        self.languages = {c: tk.BooleanVar() for c in self.language_names}
        self.roms = {n.key: tk.StringVar() for n in ROMS}

    def _build(self) -> None:
        self.root.title(f"{PROGRAM} {VERSION}")
        self.root.resizable(False, False)
        self.wrap = self.dots(WRAP)
        style = ttk.Style(self.root)
        style.configure("Go.TButton", font=("Segoe UI", 11, "bold"), padding=(18, 6))
        style.configure("Quiet.TLabel", foreground=QUIET)
        outer = ttk.Frame(self.root)
        outer.pack(fill="both", expand=True)
        self.actions = ttk.Frame(outer, padding=(22, 0, 22, 12))
        self.actions.pack(side="bottom", fill="x")
        frame = self._scrolling(outer)
        self._text(frame, words.ABOUT)
        self.inputs: list[ttk.Widget] = []
        self._build_game(self._step(frame, "1. Your game"))
        self._build_packs(self._step(frame, "2. What to install"))
        roms = "3. Your ROMs" if packs.OTHER_LANGUAGES_OFFERED else "3. Your ROM"
        self._build_roms(self._step(frame, roms))
        self._build_saves(self._step(frame, "4. Your saves"))
        self._build_actions(self.actions)

    def dots(self, size: int) -> int:
        """A size in the screen's own dots."""
        return round(size * self.root.winfo_fpixels("1i") / PLAIN_DPI)

    def _scrolling(self, outer: ttk.Frame) -> ttk.Frame:
        """The part above the buttons; it gets a scroll bar on a screen too low to show all of it."""
        back = ttk.Style(self.root).lookup("TFrame", "background")
        self.canvas = tk.Canvas(outer, highlightthickness=0, background=back)
        self.scroll = ttk.Scrollbar(outer, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        body = ttk.Frame(self.canvas, padding=(22, 10, 22, 0))
        self.canvas.create_window(0, 0, window=body, anchor="nw")
        body.bind("<Configure>", lambda _: self._fit(body))
        self.actions.bind("<Configure>", lambda _: self._fit(body))
        self.root.bind_all("<MouseWheel>", self._wheel)
        self.root.unbind_class("TCombobox", "<MouseWheel>")
        return body

    def _fit(self, body: ttk.Frame) -> None:
        wide, high = body.winfo_reqwidth(), body.winfo_reqheight()
        room = self.root.winfo_screenheight() - self.dots(SCREEN_EDGE)
        room -= self.actions.winfo_reqheight()
        shown = min(high, room)
        self.canvas.configure(width=wide, height=shown, scrollregion=(0, 0, wide, high))
        if shown < high:
            self.scroll.pack(side="right", fill="y", before=self.canvas)
        else:
            self.scroll.pack_forget()
            self.canvas.yview_moveto(0)

    def _wheel(self, event: tk.Event) -> None:
        if self.scroll.winfo_ismapped():
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def _step(self, parent: tk.Widget, title: str) -> ttk.LabelFrame:
        box = ttk.LabelFrame(parent, text=f" {title} ", padding=(12, 6))
        box.pack(fill="x", pady=(8, 0))
        return box

    def _text(self, parent: tk.Widget, text: str, indent: int = 0) -> ttk.Label:
        label = ttk.Label(
            parent, text=text, style="Quiet.TLabel", wraplength=self.wrap - indent
        )
        label.pack(anchor="w", padx=(indent, 0))
        return label

    def _build_game(self, box: ttk.LabelFrame) -> None:
        row = ttk.Frame(box)
        row.pack(fill="x")
        row.columnconfigure(0, weight=1)
        self.game_list = ttk.Combobox(
            row, textvariable=self.game_text, state="readonly"
        )
        self.game_list.grid(row=0, column=0, sticky="ew")
        self.game_list.bind("<<ComboboxSelected>>", self._game_picked)
        choose = ttk.Button(row, text="Choose the folder...", command=self.choose_game)
        choose.grid(row=0, column=1, padx=(8, 0))
        self.game_label = ttk.Label(
            box, textvariable=self.game_note, wraplength=self.wrap, justify="left"
        )
        self.game_label.pack(anchor="w", pady=(4, 0))
        self.accept_box = ttk.Checkbutton(
            box, text=words.STEAM_ACCEPT, variable=self.accept, command=self.refresh
        )
        self.inputs += [self.game_list, choose, self.accept_box]

    def _build_packs(self, box: ttk.LabelFrame) -> None:
        for game in GAMES:
            title = ttk.Label(box, text=game.number, font=("Segoe UI", 9, "bold"))
            title.pack(anchor="w")
            for key, pack in PACKS.items():
                if pack.game is game:
                    self._build_pack(box, key, pack)
        if packs.OTHER_LANGUAGES_OFFERED:
            self._build_languages(box)

    def _build_languages(self, box: ttk.LabelFrame) -> None:
        ttk.Label(box, text="Languages of the mod's text").pack(anchor="w", pady=(6, 0))
        row = ttk.Frame(box)
        row.pack(anchor="w")
        always = ttk.Checkbutton(row, text="English (always)")
        always.state(["selected", "disabled", "!alternate"])
        always.pack(side="left")
        for code, name in self.language_names.items():
            tick = ttk.Checkbutton(
                row, text=name, variable=self.languages[code], command=self.refresh
            )
            tick.pack(side="left", padx=(12, 0))
            self.inputs.append(tick)
        self._text(box, words.LANGUAGES)

    def _build_pack(self, box: ttk.LabelFrame, key: str, pack: Pack) -> None:
        text = f"{pack.title} {pack.version} {pack.stage}: {pack.about}"
        tick = ttk.Checkbutton(
            box, text=text, variable=self.packs[key], command=self.refresh
        )
        tick.pack(anchor="w")
        row = ttk.Frame(box)
        row.pack(fill="x", padx=(22, 0))
        note = ttk.Label(row, textvariable=self.pack_notes[key], style="Quiet.TLabel")
        note.pack(side="left")
        out = ttk.Button(
            row, text=f"Remove {pack.title}", command=lambda: self.remove(pack)
        )
        self.pack_buttons[key] = out
        self.inputs += [tick, out]

    def _build_roms(self, box: ttk.LabelFrame) -> None:
        self.rom_notes: dict[str, ttk.Label] = {}
        self.rom_rows: dict[str, tuple[ttk.Widget, ...]] = {}
        box.columnconfigure(1, weight=1)
        for line, need in enumerate(ROMS):
            label = ttk.Label(box, text=need.label)
            label.grid(row=line * 2, column=0, sticky="w")
            entry = ttk.Entry(box, textvariable=self.roms[need.key], state="readonly")
            entry.grid(row=line * 2, column=1, sticky="ew", padx=8)
            button = ttk.Button(
                box, text="Choose...", command=lambda n=need: self.choose_rom(n)
            )
            button.grid(row=line * 2, column=2)
            note = ttk.Label(
                box, wraplength=self.wrap - self.dots(NOTE_INDENT), justify="left"
            )
            note.grid(row=line * 2 + 1, column=1, columnspan=2, sticky="w", padx=6)
            self.rom_notes[need.key] = note
            self.rom_rows[need.key] = (label, entry, button, note)
            self.inputs.append(button)

    def _build_saves(self, box: ttk.LabelFrame) -> None:
        self.saves_there = self._text(box, words.SAVES_THERE)
        self.saves_ask = ttk.Frame(box)
        ttk.Label(self.saves_ask, text=words.SAVES_QUESTION).pack(anchor="w")
        for value, text, why in (
            (APART, words.SAVES_APART, words.SAVES_APART_WHY),
            (NORMAL, words.SAVES_NORMAL, words.SAVES_NORMAL_WHY),
        ):
            choice = ttk.Radiobutton(
                self.saves_ask,
                text=text,
                value=value,
                variable=self.saves,
                command=self.refresh,
            )
            choice.pack(anchor="w")
            self._text(self.saves_ask, why, indent=20)
            self.inputs.append(choice)
        self.saves_steam = ttk.Label(
            self.saves_ask, text=words.SAVES_STEAM, wraplength=self.wrap
        )

    def _build_actions(self, frame: ttk.Frame) -> None:
        self._text(frame, words.LICENCES)
        self.bar = ttk.Progressbar(frame, maximum=1000)
        self.bar.pack(fill="x", pady=(12, 2))
        line = ttk.Label(frame, textvariable=self.status, wraplength=self.wrap)
        line.pack(anchor="w")
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(8, 0))
        self.go = ttk.Button(
            row, text="Install", style="Go.TButton", command=self.install
        )
        self.go.pack(side="left")
        self.cancel = ttk.Button(row, text="Cancel", command=self.ask_stop)
        self.cancel.pack(side="left", padx=(8, 0))
        self.report = ttk.Button(row, text="Save a report...", command=self.save_report)
        self.report.pack(side="right")
        self.clear = ttk.Button(
            row, text="Remove everything...", command=self.remove_everything
        )
        self.clear.pack(side="right", padx=8)
        self.mend = ttk.Button(row, text="Check and repair", command=self.repair)
        self.mend.pack(side="right")


def enable(widget: ttk.Widget, on: bool) -> None:
    widget.state(["!disabled" if on else "disabled"])
