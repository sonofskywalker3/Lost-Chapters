"""Makes the package players download: LostChapters-<version>.zip and SHA256SUMS.txt, in installer/packaging/out.

    uv run python installer/packaging/package.py --loader <folder with the two release zips> --mod-saves <its source>
        --game <a copy of the game, for the check> [--proven] [--payload-only]

The loader's zips are taken only when their SHA-256 is the one written down in packs.py; the names to look for are
the releases' own. Mod Saves is built here like our plugins, from a clone of its repo at the commit its release 0.2.0
was built from. Building needs a game with BepInEx (each plugin's .csproj says how). ``--payload-only`` stops when installer/packaging/out/payload is there, which is what the program needs
to run from source.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath

import blank_donor
import script_list

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "installer"))

import check_package
from lost_chapters import VERSION
from lost_chapters.building import LOADER_FOLDER, LOADER_NOTE
from lost_chapters.packs import LOADER, MAGICITE_DONOR, MOD_SAVES, PACKS
from lost_chapters.state import BUILD_NOTE

log = logging.getLogger("package")

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
NOTICES = ROOT / "installer" / "notices"
NAME = "LostChapters"
SOURCES = ("installer", "scripts", "plugins")  # what the package is made of
# github.com/sonofskywalker3/FFPR-ModSaves: the released ModSaves.dll 0.2.0 names this commit in itself
MOD_SAVES_COMMIT = "c14d0d8daa818d6079f8694b312161271b70768a"
MOD_SAVES_VERSION = "0.2.0"
PYINSTALLER = "pyinstaller==6.22.3"
# not needed, and kept out so that the program cannot go online and carries no OpenSSL
LEFT_OUT = (
    *("ssl", "_ssl", "_hashlib", "http", "urllib.request", "ftplib", "smtplib"),
    *("sqlite3", "pydoc", "doctest", "unittest", "pytest", "pyfmodex", "setuptools"),
)
PRUNED = (
    "_tk_data/images",  # Tcl's logos
    "_tk_data/demos",
    "_tcl_data/tzdata",
    "archspec/json/tests",
    "numpy/_core/_multiarray_tests*.pyd",
    "api-ms-win-*.dll",  # Windows 10 and 11 have these themselves
    "ucrtbase.dll",
)
# modules PyInstaller cannot see, as only the scripts (shipped as files) import them
ALWAYS = ("tkinter", "tkinter.ttk", "tkinter.filedialog", "tkinter.messagebox")
STAMP = (1980, 1, 1, 0, 0, 0)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git(*args: str, cwd: Path = ROOT) -> str:
    done = subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    )
    return done.stdout.strip()


def commit(allow_changed: bool) -> str:
    changed = git("status", "--porcelain", "--", *SOURCES)
    if changed and not allow_changed:
        raise SystemExit(f"commit these first, or pass --changed:\n{changed}")
    return git("rev-parse", "HEAD") + ("-changed" if changed else "")


def fresh(folder: Path) -> Path:
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    return folder


def write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


# --- the payload: what goes into a game's folder ----------------------------------------------------------


def loader(archives: Path, payload: Path) -> None:
    """The two releases unpacked, with Magicite.bundle made new (blank_donor.py), and the list of them."""
    files: dict[str, bytes] = {}
    folders: set[str] = set()
    for archive in LOADER:
        path = next(archives.rglob(archive.name), None)
        if path is None or sha256(path.read_bytes()) != archive.sha256:
            raise SystemExit(f"{archive.name} is not in {archives}, or is changed")
        with zipfile.ZipFile(path) as packed:
            for info in packed.infolist():
                name = PurePosixPath(info.filename.replace("\\", "/"))
                if name.is_absolute() or ".." in name.parts or ":" in info.filename:
                    raise SystemExit(f"{archive.name} holds {info.filename}")
                if info.is_dir():
                    folders.add(name.as_posix())
                else:
                    files[name.as_posix()] = packed.read(info)
    release = files[MAGICITE_DONOR]
    files[MAGICITE_DONOR] = blank_donor.make(release)
    if wrong := blank_donor.problems(files[MAGICITE_DONOR], release):
        raise SystemExit(f"{MAGICITE_DONOR}: {'; '.join(wrong)}")
    for name, data in files.items():
        write(payload / LOADER_FOLDER / name, data)
    parents = {p.as_posix() for n in files for p in PurePosixPath(n).parents}
    note = {
        "files": {n: sha256(files[n]) for n in sorted(files)},
        "folders": sorted(folders - parents),
    }
    (payload / LOADER_NOTE).write_text(json.dumps(note, indent=1), encoding="utf-8")


def plugin(project: Path, name: str, payload: Path, work: Path) -> None:
    out = work / project.name
    subprocess.run(
        [
            *("dotnet", "build", project, "-c", "Release"),
            *("-p:DebugType=none", "-o", out, "--nologo", "-v", "q"),
        ],
        check=True,
    )
    shutil.copyfile(out / name, payload / name)


def mod_saves(source: Path, payload: Path, work: Path) -> None:
    at = git("rev-parse", "HEAD", cwd=source)
    if at != MOD_SAVES_COMMIT or git("status", "--porcelain", cwd=source):
        raise SystemExit(f"{source} is not Mod Saves at {MOD_SAVES_COMMIT}, unchanged")
    plugin(source / "src" / "ModSaves", MOD_SAVES, payload, work)
    said = f"{MOD_SAVES_VERSION}+{MOD_SAVES_COMMIT}"  # the version the build writes into the plugin
    if said.encode() not in (payload / MOD_SAVES).read_bytes():
        raise SystemExit(f"the {MOD_SAVES} built is not version {said}")


def make_payload(args: argparse.Namespace, source: str, payload: Path) -> None:
    fresh(payload)
    work = fresh(OUT / "plugins")
    loader(args.loader, payload)
    for pack in PACKS.values():
        for name in (pack.plugin, pack.rescue):
            project = ROOT / "plugins" / name.removesuffix(".dll")
            plugin(project, name, payload, work)
    mod_saves(args.mod_saves, payload, work)
    note = {"commit": source, "version": VERSION, "proven": args.proven}
    (payload / BUILD_NOTE).write_text(json.dumps(note), encoding="utf-8")


# --- the program ------------------------------------------------------------------------------------------


def copy_scripts(target: Path) -> set[str]:
    """The listed scripts and no others; what they import from elsewhere."""
    needed, outside = script_list.follow(script_list.STARTS)
    if needed != script_list.listed():
        raise SystemExit("scripts.txt is out of date: script_list.py --write")
    for name in needed:
        write(target / name, (script_list.SCRIPTS / name).read_bytes())
    return outside


def python(*args: object) -> None:
    """Runs in an environment of its own with the versions of uv.lock and PyInstaller."""
    command = ["uv", "run", "--isolated", "--no-dev", "--with", PYINSTALLER, "python"]
    uv, system = shutil.which("uv"), Path(os.environ["SYSTEMROOT"]) / "System32"
    if uv is None:
        raise SystemExit("uv was not found")
    # PyInstaller takes Microsoft's runtime from the first folder of PATH that has it: Windows' own, no other program's
    path = os.pathsep.join(map(str, (system, system.parent, Path(uv).parent)))
    fixed = {"PATH": path, "PYTHONHASHSEED": "1", "SOURCE_DATE_EPOCH": "315532800"}
    env = {k: v for k, v in os.environ.items() if k.upper() != "PATH"} | fixed
    subprocess.run([*command, *map(str, args)], cwd=ROOT, check=True, env=env)


def freeze(payload: Path) -> Path:
    work = fresh(OUT / "work")
    outside = copy_scripts(work / "scripts")
    hidden = sorted(m for m in outside if is_module(m))
    options: list[object] = [
        *("--noconfirm", "--onedir", "--windowed", "--name", NAME, "--icon", "NONE"),
        *("--distpath", work / "dist", "--workpath", work / "build"),
        *("--specpath", work, "--log-level", "WARN"),
        *("--paths", HERE / "fmod_stub", "--paths", ROOT / "installer"),
        *("--add-data", f"{work / 'scripts'}{os.pathsep}scripts"),
        *("--add-data", f"{payload}{os.pathsep}payload"),
        *("--collect-data", "UnityPy", "--collect-data", "archspec"),
        *("--collect-submodules", "UnityPy"),
    ]
    for name in (*ALWAYS, *hidden):
        options += ["--hidden-import", name]
    for name in LEFT_OUT:
        options += ["--exclude-module", name]
    python("-m", "PyInstaller", *options, ROOT / "installer" / "LostChapters.py")
    top = work / "dist" / NAME
    for name in PRUNED:
        for path in (top / "_internal").glob(name):
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    return top


def is_module(name: str) -> bool:
    import importlib.util

    try:
        return importlib.util.find_spec(name) is not None
    except ModuleNotFoundError:
        return False


def notices(top: Path) -> None:
    shutil.copyfile(ROOT / "LICENSE", top / check_package.OWN_LICENCE)
    shutil.copytree(NOTICES, top / "notices")
    python(HERE / "python_notices.py", top / "notices")


def pack(top: Path, target: Path) -> None:
    """The same files give the same zip."""
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as out:
        for path in sorted(p for p in top.rglob("*") if p.is_file()):
            info = zipfile.ZipInfo(f"{NAME}/{path.relative_to(top).as_posix()}", STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            out.writestr(info, path.read_bytes())


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--loader", type=Path, required=True)
    ap.add_argument("--mod-saves", type=Path, required=True)
    ap.add_argument("--game", type=Path, help="compare with this game's files")
    ap.add_argument("--proven", action="store_true", help="it started the real game")
    ap.add_argument("--changed", action="store_true", help="allow uncommitted files")
    ap.add_argument("--payload-only", action="store_true")
    a = ap.parse_args(argv)
    if not (a.game or a.payload_only):
        ap.error("--game is needed: the finished package is compared with its files")
    payload = OUT / "payload"
    make_payload(a, commit(a.changed), payload)
    if a.payload_only:
        return 0
    top = freeze(payload)
    notices(top)
    if wrong := check_package.problems(top, a.game):
        log.error("NOT PACKED:\n%s", "\n".join(wrong))
        return 1
    mark = "" if a.proven else "-NOT-PROVEN"
    target = OUT / f"{NAME}-{VERSION}{mark}.zip"
    pack(top, target)
    line = f"{sha256(target.read_bytes())}  {target.name}"
    (OUT / "SHA256SUMS.txt").write_text(line + "\n", encoding="utf-8", newline="\n")
    log.info("%s\n%.1f MB", line, target.stat().st_size / 1e6)
    return 0


if __name__ == "__main__":
    sys.exit(main())
