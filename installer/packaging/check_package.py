"""Looks through a finished package for what must not be given out, and for what must be there.

    uv run python installer/packaging/check_package.py <the unpacked package's folder> [--game <a copy of the game>]

Refuses: a file of the game, a ROM, fmod.dll, a picture or sound, a script that is not on the list, a test or a
research file, a path or name of the machine it was made on, a part that can go online; and a payload that is not
exactly what the installer puts into a game.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import logging
import os
import re
import sys
from collections.abc import Iterator
from pathlib import Path

import script_list

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "installer"))

from lost_chapters.building import LOADER_FOLDER, LOADER_NOTE
from lost_chapters.packs import MOD_SAVES, PACKS
from lost_chapters.state import BUILD_NOTE

log = logging.getLogger("check_package")

INNER = "_internal"
NOTICE_FOLDER = "notices"
OWN_LICENCE = "LICENSE.txt"
ROM_ENDS = {".gba", ".agb", ".iso", ".cso", ".nds", ".nes", ".sfc", ".smc", ".bin"}
PICTURES = {".png", ".gif", ".jpg", ".jpeg", ".bmp", ".ico", ".webp", ".svg", ".eps"}
SOUNDS = {".wav", ".ogg", ".mp3", ".acb", ".awb", ".hca", ".bytes"}
NEVER = ("fmod", "pyfmodex", "_ssl.pyd", "libssl", "libcrypto", "_test")
FOLDERS = ("tests", "research", "experiments", ".git", "__pycache__")
# in every Game Boy Advance ROM: the start of the logo its hardware checks
ROM_LOGO = bytes.fromhex("24ffae51699aa2213d84820a84e409ad")
UNITY = (b"UnityFS\x00", b"UnityWeb\x00", b"UnityRaw\x00")
OWN_BUNDLE = f"{INNER}/payload/{LOADER_FOLDER}/BepInEx/plugins/Magicite.bundle"
ONLINE = {"socket", "ssl", "http", "urllib", "requests", "ftplib", "httpx", "aiohttp"}
# where personal projects are on the machine this is made on; other people's files hold paths of theirs
MACHINE = re.compile(rb"[a-z]:[\\/]+personal[\\/]", re.IGNORECASE)
MACHINE_WIDE = re.compile(
    rb"[a-z]\x00:\x00[\\/]\x00p\x00e\x00r\x00s\x00o\x00n\x00a\x00l\x00", re.IGNORECASE
)
GOES_ONLINE = ("ssl", "_ssl", "http.client", "urllib.request", "requests", "ftplib")
# the released Mod Saves 0.1.0, already public, names the folder it was built in
AS_RELEASED = {
    MOD_SAVES: "9637b7086bc346cae57100d61556098fb13ec50843c52db99f7ae6fa8bc47d0a"
}
SMALL = 64  # bytes; a shorter file can be the same by chance
NEEDED_NOTICES = (
    *("README.txt", "BepInEx-LICENSE.txt", "UnityDoorstop-LICENSE.txt"),
    *("Il2CppInterop-LICENSE.txt", "Magicite-LICENSE.txt", "Syldra-LICENSE.txt"),
    *("dotnet-LICENSE.txt", "dotnet-THIRD-PARTY-NOTICES.txt"),
    *("dotnet-library-LICENSE.txt", "ModSaves-LICENSE.txt", "Job-Fair-LICENSE.txt"),
    *("FF1PRAP-LICENSE.txt", "FF1_Tools-LICENSE.txt", "ffr-hmsj-LICENSE.txt"),
    *("Python-LICENSE.txt", "PyInstaller-LICENSE.txt", "tcl-LICENSE.txt"),
    *("tk-LICENSE.txt", "libffi-LICENSE.txt", "python/unitypy", "python/numpy"),
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def game_hashes(game: Path) -> dict[str, str]:
    """The game's own files; the loader and mods a copy may have are not the game's."""
    out = {}
    for path in game.rglob("*"):
        name = path.relative_to(game)
        if name.parts[0] in ("BepInEx", "dotnet", "LostChapters", "winhttp.dll"):
            continue
        if path.is_file() and path.stat().st_size > SMALL:
            with path.open("rb") as file:
                out[hashlib.file_digest(file, "sha256").hexdigest()] = name.as_posix()
    return out


def by_name(name: str) -> Iterator[str]:
    path = Path(name.lower())
    if path.suffix in ROM_ENDS:
        yield "looks like a ROM"
    if path.suffix in PICTURES | SOUNDS:
        yield "is a picture or a sound"
    if any(word in path.name for word in NEVER):
        yield "must not be shipped"
    if any(folder in path.parts for folder in FOLDERS):
        yield "is not for players"


def by_content(name: str, data: bytes, mine: list[bytes]) -> Iterator[str]:
    if ROM_LOGO in data and not name.endswith(".py"):
        yield "holds a Game Boy Advance ROM"
    if data.startswith(UNITY) and name != OWN_BUNDLE:
        yield "is a bundle of a Unity game"
    if AS_RELEASED.get(Path(name).name) == sha256(data):
        return
    if found := MACHINE.search(data) or MACHINE_WIDE.search(data):
        yield f"holds a path of the machine it was made on ({found.group()!r})"
    low = data.lower()
    if any(word in low for word in mine):
        yield "holds the name of the user or machine it was made on"


def names_of_this_machine() -> list[bytes]:
    """The Windows user and PC names, plain and as Windows' programs store them."""
    names = {os.environ.get(k, "").lower() for k in ("USERNAME", "COMPUTERNAME")}
    out = []
    for name in filter(None, names):
        folder = f"users\\{name}"
        out += [folder.encode(), folder.replace("\\", "/").encode()]
        out.append(folder.encode("utf-16-le"))
    return out


def scripts(top: Path) -> Iterator[str]:
    folder = top / INNER / "scripts"
    found = sorted(
        p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()
    )
    listed = script_list.listed()
    for name in sorted(set(found) ^ set(listed)):
        yield f"scripts/{name}: {'not on the list' if name in found else 'missing'}"
    for name in found:
        tree = ast.parse((folder / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules = [a.name for a in getattr(node, "names", []) if hasattr(a, "name")]
            if isinstance(node, ast.ImportFrom):
                modules = [node.module or ""]
            elif not isinstance(node, ast.Import):
                continue
            for module in modules:
                if module.split(".")[0] in ONLINE:
                    yield f"scripts/{name}: imports {module}, which can go online"


def payload(top: Path) -> Iterator[str]:
    folder = top / INNER / "payload"
    note = json.loads((folder / LOADER_NOTE).read_text(encoding="utf-8"))
    wanted = {f"{LOADER_FOLDER}/{n}" for n in note["files"]}
    wanted |= {LOADER_NOTE, BUILD_NOTE, MOD_SAVES}
    for pack in PACKS.values():
        wanted |= {pack.plugin, pack.rescue}
    found = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    for name in sorted(found ^ wanted):
        yield f"payload/{name}: {'not expected' if name in found else 'missing'}"
    for name, sha in note["files"].items():
        path = folder / LOADER_FOLDER / name
        if path.is_file() and sha256(path.read_bytes()) != sha:
            yield f"payload/{LOADER_FOLDER}/{name}: not what its list says"


def programs(top: Path) -> Iterator[str]:
    """The program's own code: its list of modules is in the .exe, each name after its length."""
    data = b"".join(p.read_bytes() for p in top.glob("*.exe"))
    for name in GOES_ONLINE:
        if bytes([len(name)]) + name.encode() in data:
            yield f"the program holds the module {name}, which can go online"


def problems(top: Path, game: Path | None = None) -> list[str]:
    out = [*scripts(top), *payload(top), *programs(top)]
    out += [
        f"notices/{n}: missing"
        for n in NEEDED_NOTICES
        if not (top / NOTICE_FOLDER / n).exists()
    ]
    if not (top / OWN_LICENCE).is_file():
        out.append(f"{OWN_LICENCE}: missing")
    theirs = game_hashes(game) if game else {}
    mine = names_of_this_machine()
    for path in sorted(p for p in top.rglob("*") if p.is_file()):
        name = path.relative_to(top).as_posix()
        data = path.read_bytes()
        found = [*by_name(name), *by_content(name, data, mine)]
        if other := theirs.get(sha256(data)):
            found.append(f"is the game's {other}")
        out += [f"{name}: {what}" for what in found]
    return out


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder", type=Path)
    ap.add_argument("--game", type=Path)
    a = ap.parse_args(argv)
    wrong = problems(a.folder, a.game)
    log.info("%s", "\n".join(wrong) or "nothing wrong")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
