"""The installer's own log and the one report a player sends.

Same rules as the plugin's log (plugins/SoulOfChaos/Core/PlayerLog.cs and Privacy.cs): the last three runs, a
size limit, each line on the disk at once, and the player taken out of every line: user and computer name,
mail addresses, account numbers, the game's folder, and where the ROMs are and what their files are called.
"""

from __future__ import annotations

import datetime
import logging
import os
import platform
import re
import sys
from collections.abc import Iterable
from pathlib import Path

LOG_NAME = "installer-log.txt"
RUN_MARK = "===== Lost Chapters installer"
KEPT_RUNS = 3
RUN_CHARS = 256 * 1024
REPORT_CHARS = 512 * 1024  # of each file put in the report, its end
SHORTEST_NAME = (
    3  # a shorter one looks like an ordinary word: only with its own capitals
)

USER_FOLDER = re.compile(
    r"([\\/](?:Users|Documents and Settings|home)[\\/]+)[^\\/\r\n\"'<>|:*?]+",
    re.IGNORECASE,
)
ONEDRIVE = re.compile(r"([\\/]+OneDrive)[^\\/\r\n]*", re.IGNORECASE)
MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
STEAM_ID = re.compile(r"([\\/]+(?:Steam|userdata)[\\/]+)\d+", re.IGNORECASE)
LONG_ID = re.compile(r"(?<![0-9A-Za-z])[0-9A-Fa-f]{15,}(?![0-9A-Za-z])")
HASH = re.compile(r"(?<![0-9A-Za-z])[0-9a-f]{40}(?:[0-9a-f]{24})?(?![0-9A-Za-z])")


class Privacy:
    """Cleans text. ``hide`` adds a path, which is then shown as its label only."""

    def __init__(self) -> None:
        self._hidden: list[tuple[re.Pattern[str], str]] = []
        names = {
            os.environ.get("USERNAME", ""),
            Path(os.environ.get("USERPROFILE", "")).name,
            os.environ.get("COMPUTERNAME", ""),
        }
        known = sorted((n for n in names if len(n) >= SHORTEST_NAME), key=len)
        short = sorted(n for n in names if len(n) == SHORTEST_NAME - 1)
        self._short = (
            re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, short))})(?!\w)")
            if short
            else None
        )
        self._names = (
            re.compile(
                rf"(?<!\w)(?:{'|'.join(map(re.escape, reversed(known)))})(?!\w)",
                re.IGNORECASE,
            )
            if known
            else None
        )

    def hide(self, path: Path, label: str, name_too: bool = False) -> None:
        """``name_too``: the file's own name on its own as well (a ROM's says where it is from)."""
        text = str(path).rstrip("\\/")
        ways = {text, text.replace("\\", "/"), text.replace("\\", "\\\\")}
        ways |= {path.name} if name_too else set()
        ways = {w for w in ways if len(w) > SHORTEST_NAME}
        for way in sorted(ways, key=len, reverse=True):
            self._hidden.append((re.compile(re.escape(way), re.IGNORECASE), label))

    def clean(self, text: str) -> str:
        for pattern, label in self._hidden:
            text = pattern.sub(lambda _, to=label: to, text)
        text = USER_FOLDER.sub(r"\1<user>", text)
        text = ONEDRIVE.sub(r"\1", text)
        text = MAIL.sub("<mail>", text)
        text = STEAM_ID.sub(r"\1<id>", text)
        text = LONG_ID.sub(lambda m: m[0] if HASH.fullmatch(m[0]) else "<id>", text)
        for pattern in filter(None, (self._names, self._short)):
            text = pattern.sub("<user>", text)
        return text


class PlayerLog(logging.Handler):
    """Writes the cleaned lines of this run after those of the runs before it."""

    def __init__(self, folder: Path, privacy: Privacy) -> None:
        super().__init__(logging.INFO)
        self.path = folder / LOG_NAME
        self.privacy = privacy
        self._room = RUN_CHARS
        earlier = ""
        if self.path.is_file():
            text = self.path.read_text(encoding="utf-8", errors="replace")
            runs = text.split(RUN_MARK)[1:]
            earlier = "".join(
                RUN_MARK + r[-RUN_CHARS:] for r in runs[-(KEPT_RUNS - 1) :]
            )
        folder.mkdir(parents=True, exist_ok=True)
        self._stream = self.path.open("w", encoding="utf-8")
        now = datetime.datetime.now()
        self._stream.write(f"{earlier}{RUN_MARK}, {now:%Y-%m-%d %H:%M} =====\n")
        self._stream.flush()

    def emit(self, record: logging.LogRecord) -> None:
        text = self.privacy.clean(self.format(record))
        now = datetime.datetime.now()
        line = f"{now:%H:%M:%S} {'PROBLEM ' if record.levelno >= logging.WARNING else ''}{text}\n"
        if self._room < len(line):
            return
        self._room -= len(line)
        try:
            self._stream.write(line)
            self._stream.flush()
        except (OSError, ValueError):
            self._room = 0  # a full disk: the installer goes on without its log

    def close(self) -> None:
        self._stream.close()
        super().close()


def on_wine() -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    return hasattr(ctypes.windll.ntdll, "wine_get_version")


def system_line() -> str:
    return f"{'Wine or Proton' if on_wine() else 'Windows'} {platform.version()}, {platform.machine()}"


def report(log_file: Path, others: Iterable[Path], facts: str, privacy: Privacy) -> str:
    """One text: the facts, this program's log, and the end of each of the other logs."""
    parts = [f"Lost Chapters report\n{facts}"]
    for path in (log_file, *others):
        if path.is_file():
            with path.open("rb") as stream:
                stream.seek(max(0, path.stat().st_size - REPORT_CHARS))
                body = stream.read().decode("utf-8", errors="replace")
        else:
            body = "(not there)"
        parts.append(f"########## {path.name}\n{body}")
    return privacy.clean("\n\n".join(parts))
