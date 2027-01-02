"""One change to a game folder that happens whole or not at all.

Everything new is first copied beside the game (``LostChapters/staging``), where a full disk or a missing right
shows before anything is touched. ``apply`` then moves the old files to ``LostChapters/previous`` and the new
ones to their places, one rename each, with a list of them (the journal) on the disk before the first. If a move
fails, or the program is stopped, ``roll_back`` moves the old ones back: at once, or at the next start
(``recover``). Only when every file is in place and checked are the old ones deleted.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import logging
import os
import shutil
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from . import words
from .gamefiles import (
    FORMAT,
    KEPT,
    ORIGINALS,
    OWN,
    RECORDS,
    Cancelled,
    GameFolder,
    InstallError,
    hash_or_none,
    inside,
    is_link,
    write_synced,
)

log = logging.getLogger("lost_chapters")

STAGING, PREVIOUS, JOURNAL = "staging", "previous", "journal.json"
CHANGING, DONE = "changing", "done"
MOVE_TRIES, MOVE_PAUSE = 20, 0.5  # a virus scanner holds a new file for a moment
Tick = Callable[[], None]


def move(source: Path, target: Path) -> None:
    for left in reversed(range(MOVE_TRIES)):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if not left:
                raise
            time.sleep(MOVE_PAUSE)


def delete(path: Path) -> None:
    """A file or a folder with all in it; a folder by way of its own name first, so none is left half."""
    if path.is_dir() and not is_link(path):
        shutil.rmtree(path)
    else:
        for left in reversed(range(MOVE_TRIES)):
            try:
                path.unlink(missing_ok=True)
                return
            except PermissionError:
                if not left:
                    raise
                time.sleep(MOVE_PAUSE)


@dataclass
class Unit:
    """One file or whole folder: what takes its place (staged), or nothing."""

    name: str
    new: bool
    old: bool = False
    # under ``name`` ("" for itself): the player's own files, kept when the old ones are deleted
    keep: list[str] = field(default_factory=list)


class Change:
    """Collects what is to change; nothing the game reads is touched before ``apply``."""

    def __init__(self, game: GameFolder, tick: Tick = lambda: None) -> None:
        self.game, self.tick = game, tick
        self.units: list[Unit] = []
        self.made: list[str] = []  # folders that have to be made
        self.drop: list[str] = []  # folders to remove afterwards if empty
        self.expect: dict[str, str] = {}  # what must be there at the end
        if self._own(JOURNAL).exists():  # its old files are still in PREVIOUS
            raise InstallError(
                "An earlier change is not finished. Nothing was changed."
            )
        for folder in (STAGING, PREVIOUS):
            if self._own(folder).exists():
                shutil.rmtree(self._own(folder))
        self._own(STAGING).mkdir(parents=True)

    def _own(self, name: str) -> Path:
        return self.game.path(f"{OWN}/{name}")

    def staged(self, index: int) -> Path:
        return self._own(STAGING) / str(index)

    # --- single units --------------------------------------------------------------------------

    def _add(self, unit: Unit) -> Path:
        self.units.append(unit)
        return self.staged(len(self.units) - 1)

    def put(self, name: str, content: bytes, keep: bool = False) -> None:
        self.game.path(name)
        path = self._add(Unit(name, new=True, keep=[""] if keep else []))
        path.write_bytes(content)
        self.expect[name] = hashlib.sha256(content).hexdigest()
        if hash_or_none(path) != self.expect[name]:
            raise InstallError(f"{name} could not be written whole.")
        self.tick()

    def put_folder(self, name: str, built: Path, keep: list[str]) -> dict[str, str]:
        """Copies ``built`` to take the place of folder ``name``; its files with their hashes."""
        top = self._add(Unit(name, new=True, keep=keep))
        hashes: dict[str, str] = {}
        top.mkdir()
        for source in sorted(built.rglob("*")):
            inner = source.relative_to(built).as_posix()
            target = top / inner
            if source.is_dir():
                target.mkdir()
                continue
            self.game.path(f"{name}/{inner}")
            data = source.read_bytes()
            target.write_bytes(data)
            hashes[f"{name}/{inner}"] = hashlib.sha256(data).hexdigest()
            self.tick()
        self.expect |= hashes
        return hashes

    def remove(self, name: str, keep: list[str] | None = None) -> None:
        taken = any(u.name == name for u in self.units)
        if self.game.path(name).exists() and not taken:
            self._add(Unit(name, new=False, keep=keep or []))

    # --- parts with a record -------------------------------------------------------------------

    def put_part(
        self,
        part: str,
        files: dict[str, bytes],
        note: dict[str, Any],
        folder: tuple[str, Path | None] | None = None,
        settings: Iterable[str] = (),
        restore: bool = True,
        dirs: Iterable[str] = (),
    ) -> None:
        """Files, and at most one whole folder, with a record that says how to take them out again.

        ``folder``: its name and the built folder to copy, None to leave it as it is (it is whole).
        ``settings``: files the player may change, left alone when they are there.
        ``restore``: a file of somebody else's in the way is given back on removal; else it is
        only kept. A file already there with the same content is not ours and is not recorded.
        """
        old = self.game.record(part) or {"files": {}, "made": []}
        entries: dict[str, dict[str, str | None]] = {}
        names = [*files, *([folder[0]] if folder else [])]
        made = [d for d in self._new_folders(names, dirs) if d not in old["made"]]
        if folder:
            entries |= self._folder_entries(part, old, *folder)
        for name, content in files.items():
            was = old["files"].get(name)
            live = hash_or_none(self.game.path(name))
            after = hashlib.sha256(content).hexdigest()
            if name in settings and live is not None:
                if was:
                    entries[name] = was
                continue
            if live == after:
                if was:
                    entries[name] = {**was, "after": after}
                continue
            before = was["before"] if was else None
            mine = was is not None and live == was["after"]
            if live and not was and restore:
                before = live
                saved = f"{OWN}/{ORIGINALS}/{part}/{name}"
                self.put(saved, self.game.path(name).read_bytes())
            self.put(name, content, keep=bool(live) and not mine and before != live)
            entries[name] = {"before": before, "after": after}
        for name in old["files"].keys() - files.keys() - entries.keys():
            if not folder or not name.startswith(f"{folder[0]}/"):
                self._take_out_file(part, name, old["files"][name])
        if not entries:
            self.remove(self.game.record_name(part))
            return
        record = {
            "format": FORMAT,
            "part": part,
            **note,
            "folder": folder[0] if folder else None,
            "files": entries,
            "made": [*old["made"], *made],
        }
        body = json.dumps(record, indent=1, ensure_ascii=False)
        self.put(self.game.record_name(part), body.encode("utf-8"))

    def _folder_entries(
        self, part: str, old: dict[str, Any], name: str, built: Path | None
    ) -> dict[str, dict[str, str | None]]:
        known = {n: w for n, w in old["files"].items() if n.startswith(f"{name}/")}
        if built is None:
            return known
        keep = self._players_files(part, name) if known else [""]
        there = self.game.path(name).exists()
        hashes = self.put_folder(name, built, keep if there else [])
        return {n: {"before": None, "after": h} for n, h in hashes.items()}

    def _players_files(self, part: str, folder: str) -> list[str]:
        """Files in our folder that are not as we wrote them, relative to it; "" for a file in its place."""
        if self.game.path(folder).is_file():
            return [""]
        damage = self.game.damage(part)
        names = [*damage.get("changed", []), *damage.get("added", [])]
        return [
            n.removeprefix(f"{folder}/") for n in names if n.startswith(f"{folder}/")
        ]

    def _new_folders(self, names: Iterable[str], dirs: Iterable[str]) -> list[str]:
        """The folders above ``names``, and ``dirs``, that are not there yet, outermost first."""
        wanted: dict[str, None] = {}
        for name in names:
            for parent in reversed(PurePosixPath(name).parents[:-1]):
                wanted[parent.as_posix()] = None
        wanted |= dict.fromkeys(dirs)
        new = [d for d in wanted if not self.game.path(d).is_dir()]
        self.made += [d for d in new if d not in self.made]
        return new

    def _take_out_file(self, part: str, name: str, was: dict[str, str | None]) -> None:
        live = hash_or_none(self.game.path(name))
        if live is not None and live == was["before"]:
            return  # given back already (a game repaired by its store)
        if was["before"] is not None:
            saved = self.game.check_original(part, name, was["before"])
            self.put(name, saved.read_bytes(), keep=live not in (None, was["after"]))
        else:
            self.remove(name, keep=[] if live == was["after"] else [""])

    def take_out(self, part: str) -> None:
        """Everything ``part``'s record lists goes, and what it replaced comes back."""
        record = self.game.record(part)
        if record is None:
            return
        folder = record.get("folder")
        inner = f"{folder}/" if folder else None
        # last written, first out: the loader's switch before the rest of the loader
        for name in reversed(record["files"]):
            if inner and name.startswith(inner):
                continue
            self._take_out_file(part, name, record["files"][name])
        if folder:
            self.remove(folder, keep=self._players_files(part, folder))
        self.remove(f"{OWN}/{ORIGINALS}/{part}")
        self.remove(self.game.record_name(part))
        self.drop += record["made"]

    # --- doing it ------------------------------------------------------------------------------

    def cancel(self) -> None:
        shutil.rmtree(self._own(STAGING), ignore_errors=True)
        drop_own(self.game)

    def apply(self) -> list[Path]:
        """Makes the change, or puts everything back and says why. Returns the player's own files that
        were moved to ``LostChapters/kept``."""
        game = self.game
        for unit in self.units:
            unit.old = game.path(unit.name).exists()
        journal = {
            "format": FORMAT,
            "state": CHANGING,
            "units": [vars(u) for u in self.units],
            "made": self.made,
            "drop": self.drop,
            "time": datetime.datetime.now().strftime("%Y-%m-%d %H.%M.%S"),
        }
        self._own(PREVIOUS).mkdir()
        write_synced(self._own(JOURNAL), json.dumps(journal))
        try:
            for name in self.made:
                game.path(name).mkdir(parents=True, exist_ok=True)
            for index, unit in enumerate(self.units):
                live = game.path(unit.name)
                if unit.old:
                    move(live, self._own(PREVIOUS) / str(index))
                if unit.new:
                    live.parent.mkdir(parents=True, exist_ok=True)
                    move(self.staged(index), live)
            wrong = [
                n for n, h in self.expect.items() if hash_or_none(game.path(n)) != h
            ]
            if wrong:
                raise InstallError(
                    f"{len(wrong)} files were changed or removed right after they were written ({wrong[0]}). "
                    "A virus scanner may have done it."
                )
            write_synced(self._own(JOURNAL), json.dumps({**journal, "state": DONE}))
        except Exception as error:
            log.error("the change failed: %s", error)
            try:
                roll_back(game, journal)
            except OSError as second:
                log.error("putting the old files back failed: %s", second)
                raise InstallError(
                    f"The change failed ({error}), and putting the old files back failed too ({second}). "
                    "Restart the PC and open this program again: it puts them back."
                ) from error
            raise InstallError(
                f"The change failed in its last step, so everything was put back as it was. ({error})"
            ) from error
        try:
            return finish(game, {**journal, "state": DONE})
        except OSError as error:  # all is in place; the rest is done at the next start
            log.warning("the old files are not all cleared away yet: %s", error)
            return kept_files(game, journal)


def roll_back(game: GameFolder, journal: dict[str, Any]) -> None:
    """The state before the change. Safe to stop and run again at any point."""
    own = game.path(OWN)
    for index, unit in reversed(list(enumerate(journal["units"]))):
        live, previous = (
            game.path(unit["name"]),
            own / PREVIOUS / str(index),
        )
        applied = unit["new"] and not (own / STAGING / str(index)).exists()
        if unit["old"]:
            if not previous.exists():
                continue  # not reached, or put back already
            if live.exists():
                delete(live)
            live.parent.mkdir(parents=True, exist_ok=True)
            move(previous, live)
        elif applied and live.exists():
            delete(live)
    drop_folders(game, journal["made"])
    (own / JOURNAL).unlink()
    for folder in (STAGING, PREVIOUS):
        shutil.rmtree(own / folder, ignore_errors=True)
    drop_own(game)
    log.info("the files are back as they were before")


def finish(game: GameFolder, journal: dict[str, Any]) -> list[Path]:
    """After a change is made: the player's files to ``kept``, the old ones deleted."""
    own = game.path(OWN)
    for index, unit in enumerate(journal["units"]):
        previous = own / PREVIOUS / str(index)
        for inner in unit["keep"]:
            source = inside(previous, inner) if inner else previous
            if source.exists():
                target = kept_place(game, journal, unit, inner)
                target.parent.mkdir(parents=True, exist_ok=True)
                move(source, target)
    kept = kept_files(game, journal)
    for folder in (PREVIOUS, STAGING):
        if (own / folder).exists():
            shutil.rmtree(own / folder)  # else the journal stays, for another try
    drop_folders(game, journal["drop"])
    (own / JOURNAL).unlink(missing_ok=True)
    drop_own(game)
    try:
        game.save_mirror()
    except OSError as error:
        log.warning("the second copy of the records was not written: %s", error)
    if kept:
        log.info(
            "%d files or folders of the player's kept in %s", len(kept), own / KEPT
        )
    return kept


def kept_place(
    game: GameFolder, journal: dict[str, Any], unit: Any, inner: str
) -> Path:
    name = f"{unit['name']}/{inner}" if inner else unit["name"]
    return inside(game.path(OWN) / KEPT, f"{journal['time']}/{name}")


def kept_files(game: GameFolder, journal: dict[str, Any]) -> list[Path]:
    """Where the player's files are: in ``kept``, or still among the old ones when moving them failed."""
    kept: list[Path] = []
    for index, unit in enumerate(journal["units"]):
        previous = game.path(OWN) / PREVIOUS / str(index)
        for inner in unit["keep"]:
            source = inside(previous, inner) if inner else previous
            target = kept_place(game, journal, unit, inner)
            if source.exists() or target.exists():
                kept.append(source if source.exists() else target)
    return kept


def drop_folders(game: GameFolder, names: Iterable[str]) -> None:
    for name in sorted(names, key=lambda n: n.count("/"), reverse=True):
        try:
            game.path(name).rmdir()
        except OSError:
            continue  # not empty, or gone already


def drop_own(game: GameFolder) -> None:
    """The installer's own folder goes when nothing is left in it."""
    own = game.path(OWN)
    originals = own / ORIGINALS
    if originals.is_dir():
        for folder in sorted(originals.rglob("*"), reverse=True):
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
    for folder in (RECORDS, ORIGINALS, KEPT, ""):
        path = own / folder if folder else own
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()


def recover(game: GameFolder) -> str:
    """Finishes or takes back a change that was cut off; "" when there was none, else what was done."""
    own = game.path(OWN)
    path = own / JOURNAL
    if not path.is_file():
        for folder in (STAGING, PREVIOUS):  # cut off before the journal was written
            if (own / folder).is_dir():
                shutil.rmtree(own / folder)
        drop_own(game)
        game.restore_records()
        return ""
    journal = json.loads(path.read_text(encoding="utf-8"))
    if journal["state"] == DONE:
        kept = finish(game, journal)
        done = "An earlier change had been cut off at its very end; it is finished now."
        return f"{done}\n\n{words.kept_note(kept)}" if kept else done
    roll_back(game, journal)
    return (
        "An earlier change had been cut off; the files are back as they were before it."
    )


def stop_if(cancelled: Callable[[], bool]) -> Tick:
    def tick() -> None:
        if cancelled():
            raise Cancelled("Cancelled. Nothing was changed.")

    return tick
