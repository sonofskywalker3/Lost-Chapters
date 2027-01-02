"""Locate installed Final Fantasy Pixel Remaster games and report their modding state.

Usage:
    uv run python scripts/games.py            # table of all six games
    uv run python scripts/games.py --json     # machine-readable

Installs are found through Steam's own records: every library listed in
``steamapps/libraryfolders.vdf``, then ``appmanifest_<appid>.acf``; and, for the Microsoft Store (Xbox
app), in the folder each drive's ``.GamingRoot`` file names (``XboxGames``). Set
``FFPR_<ID>_DIR`` (for example ``FFPR_FF5_DIR``) to point at a game kept elsewhere.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

log = logging.getLogger(__name__)

STEAM_DEFAULT_ROOTS: tuple[Path, ...] = (
    Path(r"C:\Program Files (x86)\Steam"),
    Path(r"C:\Program Files\Steam"),
)
STEAM_REGISTRY_KEY = r"Software\Valve\Steam"
STEAM_REGISTRY_VALUE = "SteamPath"
ENV_OVERRIDE_TEMPLATE = "FFPR_{id}_DIR"

GAMING_ROOT = ".GamingRoot"  # written by the Xbox app at the top of a drive it uses
GAMING_ROOT_MARK = b"RGBX"
GAMING_ROOT_HEADER = 8  # the mark and a count, then the folder in UTF-16
STORE_FOLDER = "XboxGames"
STORE_CONTENT = "Content"
LOCAL_DRIVES = (
    2,
    3,
)  # GetDriveTypeW: removable and fixed; a network drive may take a minute to answer

BUNDLES_SUBPATH = Path("StreamingAssets") / "aa" / "StandaloneWindows64"
MAGICITE_SUBPATH = Path("StreamingAssets") / "Magicite"
BEPINEX_CORE_DLL = Path("BepInEx") / "core" / "BepInEx.Unity.IL2CPP.dll"
INTEROP_GAME_DLL = Path("BepInEx") / "interop" / "Assembly-CSharp.dll"
MAGICITE_PLUGIN_NAME = "Magicite.dll"
PLUGINS_SUBPATH = Path("BepInEx") / "plugins"

VDF_PATH_RE = re.compile(r'"path"\s+"([^"]+)"')
ACF_FIELD_RE_TEMPLATE = r'"{field}"\s+"([^"]+)"'


@dataclass(frozen=True)
class GameSpec:
    """Fixed facts about one Pixel Remaster as Steam ships it."""

    id: str
    title: str
    appid: int
    default_installdir: str
    code_namespace: str


SPECS: tuple[GameSpec, ...] = (
    GameSpec("ff1", "FINAL FANTASY", 1173770, "FINAL FANTASY PR", "Serial.FF1"),
    GameSpec("ff2", "FINAL FANTASY II", 1173780, "FINAL FANTASY II PR", "Serial.FF2"),
    GameSpec("ff3", "FINAL FANTASY III", 1173790, "FINAL FANTASY III PR", "Serial.FF3"),
    GameSpec("ff4", "FINAL FANTASY IV", 1173800, "FINAL FANTASY IV PR", "Serial.FF4"),
    GameSpec("ff5", "FINAL FANTASY V", 1173810, "FINAL FANTASY V PR", "Serial.FF5"),
    GameSpec("ff6", "FINAL FANTASY VI", 1173820, "FINAL FANTASY VI PR", "Serial.FF6"),
)


@dataclass(frozen=True)
class GameStatus:
    """Where one game is on this machine and how far its mod setup has got."""

    id: str
    title: str
    appid: int
    install: str | None
    build_id: str | None
    data_dir: str | None
    bundles_dir: str | None
    bepinex: bool
    interop: bool
    magicite_plugin: bool
    magicite_mods: tuple[str, ...]

    @property
    def installed(self) -> bool:
        return self.install is not None


def _steam_root_from_registry() -> Path | None:
    try:
        import winreg
    except ImportError:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STEAM_REGISTRY_KEY) as key:
            return Path(winreg.QueryValueEx(key, STEAM_REGISTRY_VALUE)[0])
    except OSError:
        log.debug("Steam registry key not found")
        return None


def parse_library_paths(vdf_text: str) -> list[Path]:
    """Library folders named in a ``libraryfolders.vdf``."""
    return [Path(p.replace("\\\\", "\\")) for p in VDF_PATH_RE.findall(vdf_text)]


def steam_libraries(roots: tuple[Path, ...] | None = None) -> list[Path]:
    """Every Steam library folder that exists on this machine."""
    if roots is None:
        registry_root = _steam_root_from_registry()
        roots = ((registry_root,) if registry_root else ()) + STEAM_DEFAULT_ROOTS
    found: list[Path] = []
    for root in roots:
        vdf = root / "steamapps" / "libraryfolders.vdf"
        if not vdf.is_file():
            continue
        candidates = [
            root,
            *parse_library_paths(vdf.read_text(encoding="utf-8", errors="replace")),
        ]
        for lib in candidates:
            if lib.is_dir() and lib.resolve() not in [f.resolve() for f in found]:
                found.append(lib)
        break
    return found


def _acf_field(acf_text: str, field: str) -> str | None:
    match = re.search(ACF_FIELD_RE_TEMPLATE.format(field=field), acf_text)
    return match.group(1) if match else None


def find_install(
    spec: GameSpec, libraries: list[Path]
) -> tuple[Path | None, str | None]:
    """The game's folder and Steam build id, or ``(None, None)`` when not installed."""
    return next(iter(find_installs(spec, libraries)), (None, None))


def find_installs(
    spec: GameSpec, libraries: list[Path]
) -> list[tuple[Path, str | None]]:
    """Every copy of the game in Steam's libraries, with its build id."""
    override = os.environ.get(ENV_OVERRIDE_TEMPLATE.format(id=spec.id.upper()))
    if override:
        path = Path(override)
        return [(path, None)] if path.is_dir() else []
    found: list[tuple[Path, str | None]] = []
    for lib in libraries:
        acf = lib / "steamapps" / f"appmanifest_{spec.appid}.acf"
        if not acf.is_file():
            continue
        text = acf.read_text(encoding="utf-8", errors="replace")
        installdir = _acf_field(text, "installdir") or spec.default_installdir
        path = lib / "steamapps" / "common" / installdir
        if path.is_dir():
            found.append((path, _acf_field(text, "buildid")))
    return found


def local_drives() -> list[Path]:
    if sys.platform != "win32":
        return []
    import ctypes

    kind = ctypes.windll.kernel32.GetDriveTypeW
    return [Path(d) for d in os.listdrives() if kind(d) in LOCAL_DRIVES]


def store_folders(drives: list[Path] | None = None) -> list[Path]:
    """The folders the Xbox app installs games in, by drive."""
    found: list[Path] = []
    for drive in local_drives() if drives is None else drives:
        names = [STORE_FOLDER]
        try:
            data = (drive / GAMING_ROOT).read_bytes()
            if data.startswith(GAMING_ROOT_MARK):
                text = data[GAMING_ROOT_HEADER:].decode("utf-16-le", "ignore")
                names.insert(0, text.partition("\0")[0])
        except OSError:
            log.debug("no %s on %s", GAMING_ROOT, drive)
        for folder in (drive / n.strip("\\/") for n in names if n):
            try:
                if folder.is_dir() and folder not in found:
                    found.append(folder)
            except OSError:  # a drive that does not answer
                log.debug("%s cannot be read", folder)
    return found


def find_store_install(spec: GameSpec, folders: list[Path]) -> Path | None:
    """The game's folder in a Microsoft Store copy: the one with its ``*_Data``."""
    return next(iter(find_store_installs(spec, folders)), None)


def find_store_installs(spec: GameSpec, folders: list[Path]) -> list[Path]:
    """Every Microsoft Store copy of the game."""
    paths = (folder / spec.title / STORE_CONTENT for folder in folders)
    return [p for p in paths if (p / f"{spec.title}_Data").is_dir()]


def status(
    spec: GameSpec, libraries: list[Path], stores: list[Path] | None = None
) -> GameStatus:
    """Inspect one game's install for the pieces modding needs: Steam's, else the Microsoft Store's."""
    install, build_id = find_install(spec, libraries)
    if install is None:
        install = find_store_install(spec, stores or [])
    data_dir: Path | None = None
    bundles_dir: Path | None = None
    mods: tuple[str, ...] = ()
    magicite_plugin = False
    if install is not None:
        data_dirs = sorted(p for p in install.glob("*_Data") if p.is_dir())
        data_dir = data_dirs[0] if data_dirs else None
        if data_dir is not None:
            candidate = data_dir / BUNDLES_SUBPATH
            bundles_dir = candidate if candidate.is_dir() else None
            magicite_dir = data_dir / MAGICITE_SUBPATH
            if magicite_dir.is_dir():
                mods = tuple(
                    sorted(p.name for p in magicite_dir.iterdir() if p.is_dir())
                )
        plugins = install / PLUGINS_SUBPATH
        magicite_plugin = plugins.is_dir() and any(plugins.rglob(MAGICITE_PLUGIN_NAME))
    return GameStatus(
        id=spec.id,
        title=spec.title,
        appid=spec.appid,
        install=str(install) if install else None,
        build_id=build_id,
        data_dir=str(data_dir) if data_dir else None,
        bundles_dir=str(bundles_dir) if bundles_dir else None,
        bepinex=bool(install and (install / BEPINEX_CORE_DLL).is_file()),
        interop=bool(install and (install / INTEROP_GAME_DLL).is_file()),
        magicite_plugin=magicite_plugin,
        magicite_mods=mods,
    )


def all_statuses(libraries: list[Path] | None = None) -> list[GameStatus]:
    libs = steam_libraries() if libraries is None else libraries
    stores = store_folders() if libraries is None else []
    return [status(spec, libs, stores) for spec in SPECS]


def _yes_no(flag: bool) -> str:
    return "yes" if flag else "no"


def format_table(statuses: list[GameStatus]) -> str:
    lines = ["id   build      bepinex interop magicite mods  install"]
    for s in statuses:
        lines.append(
            f"{s.id:<4} {s.build_id or '-':<10} {_yes_no(s.bepinex):<7} {_yes_no(s.interop):<7} "
            f"{_yes_no(s.magicite_plugin):<8} {len(s.magicite_mods):<5} {s.install or 'not installed'}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--json", action="store_true", help="print JSON instead of a table"
    )
    args = parser.parse_args(argv)
    statuses = all_statuses()
    if args.json:
        sys.stdout.write(json.dumps([asdict(s) for s in statuses], indent=2) + "\n")
    else:
        sys.stdout.write(format_table(statuses) + "\n")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    raise SystemExit(main())
