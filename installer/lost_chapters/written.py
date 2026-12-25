"""What the mod loader and our plugins write into a game's folder while it runs, by name.

Read in the source of BepInEx 6.0.0-pre.2 (DiskLogListener, TypeLoader, Il2CppInteropManager, DoorstopEntrypoint,
RedirectStdErrFix) and compared with the folders of FF1 and FF2 after play. These names go with the loader when it
was ours. A file of any other name in the same folders is the player's: it stays and is named.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from .gamefiles import OWN, GameFolder, is_link
from .packs import METADATA, PACKS

LOG_COPIES = 5  # while a log is held open, LogOutput.1.log and so on are tried
OUR_SETTINGS = (
    "modsaves",
    "saverescue",
    *(p.mod_folder.lower() for p in PACKS.values()),
)
WRITTEN = (
    "BepInEx/LogOutput.log",
    *(f"BepInEx/LogOutput.{n}.log" for n in range(1, LOG_COPIES)),
    "BepInEx/ErrorLog.log",
    *(f"BepInEx/{p.log}" for p in PACKS.values()),
    "BepInEx/config/BepInEx.cfg",
    "BepInEx/config/silvris.magicite.cfg",
    *(f"BepInEx/config/sonofskywalker3.ffpr.{n}.cfg" for n in OUR_SETTINGS),
    "BepInEx/cache/chainloader_typeloader.dat",
    "BepInEx/interop/assembly-hash.txt",
    "BepInEx/interop/MethodAddressToToken.db",
    "BepInEx/interop/MethodXrefScanCache.db",
)
# the game's folder gets one of these when the loader cannot start
FAILED_START = re.compile(r"preloader_\d{8}_\d{6}_\d{3}\.log")
# Unity's own libraries; and one made from each of them and from each of the game's
LIBRARIES = "BepInEx/unity-libs"
INTEROP = "BepInEx/interop"
PREFIX = "Il2Cpp"  # put before the names of .NET's own
UNITY_MODULES = """
    AI Accessibility AndroidJNI Animation AssetBundle Audio Cloth ClusterInput
    ClusterRenderer Core CrashReporting DSPGraph Director GI GameCenter Grid
    HotReload IMGUI ImageConversion InputLegacy Input JSONSerialize Localization
    ParticleSystem PerformanceReporting Physics2D Physics Profiler
    RuntimeInitializeOnLoadManagerInitializer ScreenCapture SharedInternals
    SpriteMask SpriteShape Streaming Substance Subsystems TLS Terrain TerrainPhysics
    TextCore TextRendering Tilemap UIElements UIElementsNative UI UNET Umbra
    UnityAnalytics UnityConnect UnityCurl UnityTestProtocol
    UnityWebRequestAssetBundle UnityWebRequestAudio UnityWebRequest
    UnityWebRequestTexture UnityWebRequestWWW VFX VR Vehicles Video VirtualTexturing
    Wind XR
"""
UNITY = frozenset(
    {"UnityEngine.dll", *(f"UnityEngine.{m}Module.dll" for m in UNITY_MODULES.split())}
)
FOLDERS = (LIBRARIES, INTEROP, "BepInEx/cache", "BepInEx/config")


def in_play(game: GameFolder) -> list[str]:
    """Those files that are there and that the loader or our plugins wrote."""
    found = [n for n in WRITTEN if game.path(n).is_file()]
    found += [p.name for p in files(game.root) if FAILED_START.fullmatch(p.name)]
    metadata = (game.data / METADATA).read_bytes()
    for path in files(game.path(LIBRARIES)):
        if path.name in UNITY:
            found.append(f"{LIBRARIES}/{path.name}")
    for path in files(game.path(INTEROP)):
        if path.name in UNITY or is_assembly(path.name, metadata):
            found.append(f"{INTEROP}/{path.name}")
    return found


def is_assembly(name: str, metadata: bytes) -> bool:
    """Whether the game's own list of its assemblies has ``name``."""
    entry = b"\0" + name.removeprefix(PREFIX).encode() + b"\0"
    return name.endswith(".dll") and entry in metadata


def files(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.is_file()) if folder.is_dir() else []


def left_in(game: GameFolder, folders: list[str]) -> list[str]:
    """What is still in these folders: files, and folders with nothing in them."""
    left = set()
    for folder in folders:
        for top, inner, names in os.walk(game.path(folder)):  # goes into no link
            here = Path(top).relative_to(game.root)
            links = [n for n in inner if is_link(Path(top) / n)]
            left |= {(here / n).as_posix() for n in (*names, *links)}
            if not inner and not names:
                left.add(here.as_posix())
    return sorted(n for n in left if n.split("/")[0] != OWN)
