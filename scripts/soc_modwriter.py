"""The writer of a Magicite mod folder: files and keys per asset group, new master-table rows, and
the text in each of FF1 PR's languages; it builds in a staging folder and replaces the mod only when
the whole build and its checks succeed. Split out of soc_build.py, which re-exports these names."""

from __future__ import annotations

import csv
import io
import json
import logging
import shutil
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import soc_speakers

MASTER_ASSETS = "Assets/GameAssets/Serial/Data/Master"
MASTER_DIR = Path("master") / MASTER_ASSETS
# not "keys", the name Magicite looks for: the plugin hands these lists over (plugins/SoulOfChaos/Core/PluginKeys.cs)
KEYS_FOLDER = "plugin-keys"
# the folder in the mod's folder that holds all its groups: Magicite would find them by address in the
# mod's folder itself, whichever mod asked for them (plugins/SoulOfChaos/Core/ModFolder.cs)
FILES_FOLDER = "plugin-files"
KEYS_FILE = "soulofchaos.json"
# every file of the mod's folder, which the plugin looks for at the start (Core/PluginKeys.cs)
FILE_LIST = "files.json"
RENAME_TRIES, RENAME_PAUSE = 40, 0.5
log = logging.getLogger(__name__)
FAULTS_SHOWN = 5  # in the message of a build that failed its checks
TAB = chr(9)
NEWLINE = chr(10)
ENGLISH = "en"


def rename(source: Path, target: Path) -> None:
    """Windows refuses while anybody looks into the folder (a virus scanner, a search index): waits for them."""
    for left in reversed(range(RENAME_TRIES)):
        try:
            source.rename(target)
            return
        except PermissionError:
            if not left:
                raise
            time.sleep(RENAME_PAUSE)


def read_rows(path: Path) -> tuple[list[str], list[list[str]]]:
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    return rows[0], rows[1:]


def csv_text(header: list[str], rows: list[list[str]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


# the languages FF1 PR 1.2.1.0 ships text for (its MessageXbox group's system_<lang>.txt)
TEXT_LANGUAGES = (
    "en",
    "de",
    "es",
    "fr",
    "it",
    "ja",
    "ko",
    "pt",
    "ru",
    "th",
    "zhc",
    "zht",
)


def mod_files(path: str | Path) -> Path:
    """The folder of a built mod's groups, given the mod folder (or, as before, that folder itself);
    an argument type for the checks of a build."""
    inside = Path(path) / FILES_FOLDER
    return inside if inside.is_dir() else Path(path)


class ModWriter:
    """Collects a Magicite mod's files and keys per asset group. It builds in a staging folder
    beside ``out`` and replaces ``out`` only when the whole build succeeded (``finish``); a build
    that fails leaves ``out`` as it was (``abort``)."""

    STAGING_SUFFIX = ".building"
    LAST_SUFFIX = ".last"  # the last build, while the new one takes its place
    FAULTS_SUFFIX = ".faults.txt"  # all that the checks found in a build that failed

    def __init__(self, out: Path, inside: str = "") -> None:
        """``inside``: the folder under ``out`` that takes every file (FILES_FOLDER)."""
        self.final = out
        self.staging = out.with_name(out.name + self.STAGING_SUFFIX)
        self.faults = out.with_name(out.name + self.FAULTS_SUFFIX)
        self.out = self.staging / inside
        if self.staging.exists():
            shutil.rmtree(self.staging)
        self.keys: dict[str, dict[str, str]] = {}
        # gathered over the build, written once by finish
        self.packages: dict[str, tuple[str, dict[str, Any]]] = {}
        self.tables: dict[str, tuple[list[str], list[list[str]]]] = {}
        self.text: dict[tuple[str, str], dict[str, str]] = {}
        # files at the mod folder's top, outside Magicite's groups (read by the plugin)
        self.extra_files: dict[
            str, str | bytes
        ] = {}  # path under the mod folder -> text or bytes
        # run on the finished folder before it replaces the last build; each returns problems
        self.checks: list[Callable[[Path], list[str]]] = []
        # gives the lines in the languages the Dawn of Souls ROM has (soc_languages_setup);
        # None: the lines as they are in every language
        self.languages: Any = None
        # the ids of a table's new rows that are not in the mod's own ranges (soc_ids.outside);
        # None: any free id will do
        self.outside: Callable[[str, list[int]], list[int]] | None = None

    def package(self, export: Path, group: str, group_res: str) -> dict[str, Any]:
        """The group's package.json as the build has it so far (the game's to start with)."""
        if group not in self.packages:
            path = export / group / group_res / "package.json"
            self.packages[group] = (
                f"{group_res}/package",
                json.loads(path.read_text(encoding="utf-8")),
            )
        return self.packages[group][1]

    def add_table_rows(self, export: Path, table: str, rows: list[list[str]]) -> None:
        """New rows for a master table; their ids must be free in the game and in the build."""
        header, existing = read_rows(export / MASTER_DIR / f"{table}.csv")
        _, added = self.tables.setdefault(table, (header, []))
        used = {r[0] for r in existing} | {r[0] for r in added}
        if self.outside and (stray := self.outside(table, [int(r[0]) for r in rows])):
            raise ValueError(f"{table} ids outside the mod's ranges: {stray}")
        for r in rows:
            if r[0] in used:
                raise ValueError(f"{table} id {r[0]} is already used")
            used.add(r[0])
            added.append(r)

    def change_table_rows(
        self, export: Path, table: str, rows: list[list[str]]
    ) -> None:
        """The game's own rows, changed: Magicite puts each in the place of the row with its id."""
        header, existing = read_rows(export / MASTER_DIR / f"{table}.csv")
        _, changed = self.tables.setdefault(table, (header, []))
        free = {r[0] for r in existing} - {r[0] for r in changed}
        for r in rows:
            if r[0] not in free:
                raise ValueError(f"{table} id {r[0]} is not a row to change")
            free.remove(r[0])
            changed.append(r)

    def put(
        self, group: str, asset_path: str, ext: str, content: str, key: str | None
    ) -> None:
        """A text file; ``key`` names it in the group's keys (None: a file beside an asset,
        as an image's .spritedata, which Magicite finds by its name)."""
        self.put_bytes(group, asset_path, ext, content.encode("utf-8"), key)

    def put_bytes(
        self, group: str, asset_path: str, ext: str, content: bytes, key: str | None
    ) -> None:
        path = self.out / group / f"{asset_path}{ext}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        if key is not None:
            self.keys.setdefault(group, {})[key] = asset_path

    def put_json(self, group: str, asset_path: str, data: Any, key: str) -> None:
        self.put(
            group,
            asset_path,
            ".json",
            json.dumps(data, ensure_ascii=False, indent=1),
            key,
        )

    def finish(self) -> None:
        for name, body in self.extra_files.items():
            path = self.out / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(body, bytes):
                path.write_bytes(body)
            else:
                path.write_text(body, encoding="utf-8")
        for group, (asset, package) in self.packages.items():
            self.put_json(group, asset, package, "package")
        for table, (header, rows) in self.tables.items():
            self.put(
                "master",
                f"{MASTER_ASSETS}/{table}",
                ".csv",
                csv_text(header, rows),
                table,
            )
        for (group, folder), lines in self.text.items():
            # each language the player's ROM has gets that ROM's lines; the others those of its
            # first language, so no menu shows a missing key
            rendered, others = {}, lines
            if self.languages:
                rendered = self.languages.render(lines)
                others = rendered[self.languages.source]
            first = self.languages.source if self.languages else ENGLISH
            spoken = soc_speakers.named(others, first)
            for lang in TEXT_LANGUAGES:
                said_in = lang if lang in rendered else first
                these, names = soc_speakers.apart(
                    rendered.get(lang, others), spoken, said_in
                )
                files = {f"system_{lang}": these}
                if spoken:
                    files[f"{soc_speakers.STEM}_{lang}"] = names
                for name, rows in files.items():
                    self.put(
                        group,
                        f"Assets/GameAssets/Serial/Data/{folder}/{name}",
                        ".txt",
                        "".join(f"{k}{TAB}{v}{NEWLINE}" for k, v in rows.items()),
                        name,
                    )
        for group, keys in self.keys.items():
            d = self.out / group / KEYS_FOLDER
            d.mkdir(parents=True, exist_ok=True)
            body = {"keys": list(keys), "values": list(keys.values())}
            (d / KEYS_FILE).write_text(json.dumps(body, indent=1), encoding="utf-8")
        problems = [p for check in self.checks for p in check(self.out)]
        if problems:
            self.abort()
            raise ValueError(self._say(problems))
        self._forget_faults()
        files = sorted(
            f.relative_to(self.out).as_posix()
            for f in self.out.rglob("*")
            if f.is_file()
        )
        (self.out / FILE_LIST).write_text(json.dumps(files, indent=1), encoding="utf-8")
        self._replace()

    def _replace(self) -> None:
        """The finished folder takes ``final``'s place; the last build goes only once it has."""
        last = self.final.with_name(self.final.name + self.LAST_SUFFIX)
        if (
            self.final.exists()
        ):  # else ``last`` is the only good build: a run was stopped in here
            if last.exists():
                shutil.rmtree(last)
            rename(self.final, last)
        try:
            rename(self.staging, self.final)
        except OSError:
            if last.exists():
                rename(last, self.final)
            raise
        if last.exists():
            shutil.rmtree(last)

    def _forget_faults(self) -> None:
        """An earlier build's faults; a file somebody has open does not stop a good build."""
        try:
            self.faults.unlink(missing_ok=True)
        except OSError as e:
            log.warning("%s is of an earlier build; not removed: %s", self.faults, e)

    def _say(self, problems: list[str]) -> str:
        """One line, which the installer shows whole: how many, the file with all of them, and the first few."""
        first = "; ".join(problems[:FAULTS_SHOWN])
        listed = f"listed in {self.faults}"
        try:
            self.faults.write_text(NEWLINE.join(problems) + NEWLINE, encoding="utf-8")
        except OSError as e:
            listed = f"not all listed ({e})"
        if len(problems) <= FAULTS_SHOWN:
            return f"the build failed its checks: {first}"
        return (
            f"the build failed its checks: {len(problems)} faults, {listed}; "
            f"the first {FAULTS_SHOWN}: {first}"
        )

    def abort(self) -> None:
        if self.staging.exists():
            shutil.rmtree(self.staging)
