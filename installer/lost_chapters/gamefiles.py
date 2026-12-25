"""One game folder: which game and version it is, whether it runs, and the records of what the installer
put there.

The path checks, the order of writing (record first, the loader's switch last) and the refusal of another
loader follow Job Fair's installer core (MIT, (c) 2026 IXTLIA, github.com/IXTLIA/Job-Fair,
job_fair_installer/core.py; notices/Job-Fair-LICENSE.txt). The record per part, its second copy and the
change that can be taken back (changes.py) are new.

The records live in the game's folder (``LostChapters/``), so they go where the game goes. A second copy
under the player's AppData serves when that folder is lost.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .packs import (
    ASSEMBLY,
    DATA_SUFFIX,
    GAMES,
    METADATA,
    STEAM,
    STORE,
    STORE_FILES,
    Game,
)

log = logging.getLogger("lost_chapters")

OWN = "LostChapters"
RECORDS, ORIGINALS, KEPT = "records", "originals", "kept"
FORMAT = 1
SHARING_VIOLATION = 32
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ROOT_FILE = "game-folder.txt"
RESERVED = {"CON", "PRN", "AUX", "NUL"} | {
    f"{n}{i}" for n in ("COM", "LPT") for i in range(1, 10)
}


class InstallError(RuntimeError):
    """Something the player has to know or do; the message is shown as it is."""


class Cancelled(InstallError):
    """The player pressed Cancel."""


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def hash_or_none(path: Path) -> str | None:
    return sha256(path) if path.is_file() else None


def is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def inside(root: Path, name: str) -> Path:
    """``name`` (forward slashes) under ``root``; refuses anything that could lead elsewhere."""
    parts = name.split("/")
    bad = (
        "\\" in name
        or ":" in name
        or any(p in ("", ".", "..") or p.endswith((" ", ".")) for p in parts)
        or any(p.split(".")[0].upper() in RESERVED for p in parts)
        or any(ord(c) < 32 for c in name)
    )
    if bad:
        raise InstallError(f"Unsafe file name: {name!r}")
    path = check = root.joinpath(*parts)
    while check != root:
        if is_link(check):
            raise InstallError(f"{check} is a link to another place; not touched.")
        check = check.parent
    return path


def write_synced(path: Path, text: str) -> None:
    """Replaces a small file in one step, on the disk before this returns."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    with temp.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(text)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


class GameFolder:
    """One recognised game folder. ``build`` is None for a version this installer does not know."""

    def __init__(
        self,
        root: Path,
        game: Game,
        data: Path,
        hashes: tuple[str, str],
        copies: Path,
    ) -> None:
        self.root, self.game, self.data, self.hashes = root, game, data, hashes
        self.build = game.builds.get(hashes)
        self.copy = STORE if any((root / f).is_file() for f in STORE_FILES) else STEAM
        self.own = root / OWN
        # the second copy of the records, by where the game is
        key = hashlib.sha1(str(root).casefold().encode("utf-8")).hexdigest()[:16]
        self.mirror = copies / f"{game.key}-{key}"

    @classmethod
    def open(cls, folder: Path, copies: Path) -> GameFolder:
        """The game in ``folder``, or in its ``Content`` folder (Microsoft Store)."""
        for root in (folder, folder / "Content"):
            for game in GAMES:
                data = root / f"{game.title}{DATA_SUFFIX}"
                if (data / METADATA).is_file() and (root / ASSEMBLY).is_file():
                    if is_link(data):
                        raise InstallError(f"{data} is a link to another place.")
                    root = root.resolve()
                    data = root / data.name
                    hashes = (sha256(root / ASSEMBLY), sha256(data / METADATA))
                    return cls(root, game, data, hashes, copies)
        titles = " or ".join(g.title for g in GAMES)
        raise InstallError(
            f"This is not the folder of {titles} (Pixel Remaster). Choose the folder that holds {ASSEMBLY}. "
            "Microsoft Store: XboxGames\\FINAL FANTASY\\Content. Steam: right-click the game, Manage, "
            "Browse local files."
        )

    @property
    def version(self) -> str:
        return self.build or "a version this installer does not know"

    def path(self, name: str) -> Path:
        return inside(self.root, name)

    def check_closed(self) -> None:
        """Windows refuses to open a loaded library for writing, so this sees THIS copy running."""
        closed = f"{self.game.title} is running. Close the game, then try again."
        try:
            with (self.root / ASSEMBLY).open("r+b"):
                return
        except PermissionError as error:
            if error.winerror == SHARING_VIOLATION:
                raise InstallError(closed) from error
        # the file may be read-only for the player: fall back to the program's name
        if program_runs(self.game.exe):
            raise InstallError(closed)

    # --- records -------------------------------------------------------------------------------

    def record_name(self, part: str) -> str:
        return f"{OWN}/{RECORDS}/{part}.json"

    def record(self, part: str) -> dict[str, Any] | None:
        return read_record(self.own / RECORDS / f"{part}.json")

    def parts(self) -> list[str]:
        return sorted(p.stem for p in (self.own / RECORDS).glob("*.json"))

    def check_original(self, part: str, name: str, before: str) -> Path:
        """The saved copy of a file the installer replaced, or an error if it is gone or damaged."""
        for place in (self.own, self.mirror):
            saved = inside(place / ORIGINALS / part, name)
            if hash_or_none(saved) == before:
                return saved
        raise InstallError(
            f"The saved copy of {name} is missing or damaged, so nothing was removed. Let Steam or the "
            "Microsoft Store repair the game's files, then try again."
        )

    # --- the second copy -----------------------------------------------------------------------

    def save_mirror(self) -> None:
        """Makes the second copy equal to the records in the game's folder."""
        if not self.parts():
            shutil.rmtree(self.mirror, ignore_errors=True)
            return
        fresh = self.mirror.with_name(self.mirror.name + ".new")
        shutil.rmtree(fresh, ignore_errors=True)
        fresh.mkdir(parents=True)
        (fresh / ROOT_FILE).write_text(str(self.root), encoding="utf-8")
        for kind in (RECORDS, ORIGINALS):
            if (self.own / kind).is_dir():
                shutil.copytree(self.own / kind, fresh / kind)
        shutil.rmtree(self.mirror, ignore_errors=True)
        os.replace(fresh, self.mirror)

    def restore_records(self) -> list[str]:
        """Records lost or damaged in the game's folder come back from the second copy, those whose files
        are still there. (The folder of a game installed afresh has none of them.)"""
        back = []
        for path in sorted((self.mirror / RECORDS).glob("*.json")):
            if readable(self.own / RECORDS / path.name):
                continue
            record = read_record(path)
            if record and self._is_here(record):
                target = self.own / RECORDS / path.name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
                saved = self.mirror / ORIGINALS / path.stem
                if saved.is_dir():
                    shutil.copytree(
                        saved, self.own / ORIGINALS / path.stem, dirs_exist_ok=True
                    )
                back.append(path.stem)
        if back:
            log.info("records back from their second copy: %s", ", ".join(back))
        return back

    def _is_here(self, record: dict[str, Any]) -> bool:
        return any(
            hash_or_none(self.path(name)) == was["after"]
            for name, was in record["files"].items()
        )

    # --- checking ------------------------------------------------------------------------------

    def damage(
        self, part: str, tick: Callable[[], None] = lambda: None
    ) -> dict[str, list[str]]:
        """What differs from ``part``'s record: files gone, changed, or added to its folder."""
        record = self.record(part)
        if record is None:
            return {}
        out: dict[str, list[str]] = {"missing": [], "changed": [], "added": []}
        for name, was in record["files"].items():
            tick()
            now = hash_or_none(self.path(name))
            if now is None:
                out["missing"].append(name)
            elif now != was["after"]:
                out["changed"].append(name)
        if folder := record.get("folder"):
            top = self.path(folder)
            there = (p.relative_to(top) for p in top.rglob("*") if p.is_file())
            names = (f"{folder}/{p.as_posix()}" for p in there)
            out["added"] = sorted(n for n in names if n not in record["files"])
        return {k: v for k, v in out.items() if v}


def read_record(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise InstallError(f"The installer's record {path} is damaged.") from error
    if record.get("format") != FORMAT:
        raise InstallError(
            f"{path} was written by a newer {OWN} installer. Use that one."
        )
    return record


def readable(path: Path) -> bool:
    try:
        json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return True


def program_runs(exe: str) -> bool:
    rows = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {exe}", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
        creationflags=NO_WINDOW,
    ).stdout
    names = (r[0].casefold() for r in csv.reader(io.StringIO(rows)) if r)
    return exe.casefold() in names
