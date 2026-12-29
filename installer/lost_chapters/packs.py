"""What the installer knows: the games, the packs, the ROMs, the loader's archives. Names and hashes only;
nothing of the games' is here. A further pack is one more entry in ``PACKS`` and its build steps in
``building.py``; the window, the records and the removal take it from there."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath

DATA_SUFFIX = "_Data"
METADATA = PurePosixPath("il2cpp_data/Metadata/global-metadata.dat")
BUNDLES = PurePosixPath("StreamingAssets/aa/StandaloneWindows64")
ASSEMBLY = "GameAssembly.dll"
MAGICITE_DIR = PurePosixPath("StreamingAssets/Magicite")
BEPINEX = "BepInEx"
PLUGINS = "BepInEx/plugins"
PATCHERS = "BepInEx/patchers"
# without this file the game starts as if nothing were there: written last, taken out first
SWITCH = "winhttp.dll"

STORE, STEAM = "Microsoft Store", "Steam"
# only the Microsoft Store's copies have these beside the program
STORE_FILES = ("MicrosoftGame.Config", "appxmanifest.xml")


@dataclass(frozen=True)
class Game:
    key: str
    title: str
    number: str  # as players call it
    exe: str
    steam_saves: str  # folder under Documents\My Games
    # (sha256 of GameAssembly.dll, sha256 of global-metadata.dat) -> which version it is
    builds: dict[tuple[str, str], str]


FF1 = Game(
    "ff1",
    "FINAL FANTASY",
    "Final Fantasy I",
    "FINAL FANTASY.exe",
    "FINAL FANTASY PR",
    {
        (
            "a4c9a7e01c10011bbf465a6b01a0908c1d14d8f5d1868720ccb18b94fd374ca4",
            "5e6eaa1da06dfba128e77a6e1989ddb157dc22b95617f83e50186353ecfecaef",
        ): "1.2.1.0",
    },
)
GAMES = (FF1,)


LANGUAGES = {
    "en": "English",
    "de": "German",
    "fr": "French",
    "it": "Italian",
    "es": "Spanish",
    "ja": "Japanese",
}


@dataclass(frozen=True)
class Release:
    """A ROM a pack can be built from, on its own. ``key`` is its name in scripts/legacy/common/rom.py."""

    key: str
    label: str
    title: str
    sha1: str
    code: str  # the game code in the ROM's header
    # those its text is in, as in scripts/legacy/ff1/regions.py; the game's other languages show the first
    languages: tuple[str, ...]


USA = Release(
    "ff12_gba_us",
    "the USA release",
    "Final Fantasy I & II: Dawn of Souls (USA)",
    "6472695d69661490f78245e2982e1e676c080be7",
    "BFFE",
    ("en",),
)
EUROPE = Release(
    "ff12_gba_eu",
    "the European release",
    "Final Fantasy I & II: Dawn of Souls (Europe) (En,Fr,De,Es,It)",
    "200c4aaae84720f56c8140f7e8d0086292121c4b",
    "BFFP",
    ("en", "de", "fr", "it", "es"),
)
JAPAN = Release(
    "ff12_gba_jp",
    "the Japanese release",
    "Final Fantasy I, II Advance (Japan) (Rev 1)",
    "3d1c580b9b3007f6f910d80f4c7421f5d2e19dbe",
    "BFFJ",
    ("ja",),
)


@dataclass(frozen=True)
class Pack:
    key: str
    title: str
    version: str
    stage: str  # "beta" or "stable"
    game: Game
    about: str
    mod_folder: str
    plugin: str
    log: str  # what its plugin writes in BepInEx, for the report
    # lets the game open saves made with the pack when the pack is gone, so it stays by itself
    rescue: str
    roms: tuple[Release, ...]  # any one of them is enough

    def holding(self, language: str) -> tuple[Release, ...]:
        """The releases with text in ``language``."""
        return tuple(r for r in self.roms if language in r.languages)


SOUL_OF_CHAOS = Pack(
    key="soul-of-chaos",
    title="Soul of Chaos",
    version="0.1.3",
    stage="beta",
    game=FF1,
    about="the four bonus dungeons of Dawn of Souls, with their monsters, bosses and treasure",
    mod_folder="SoulOfChaos",
    plugin="SoulOfChaos.dll",
    log="SoulOfChaos-log.txt",
    rescue="SaveRescue.dll",
    roms=(USA, EUROPE, JAPAN),
)
PACKS = {p.key: p for p in (SOUL_OF_CHAOS,)}


@dataclass(frozen=True)
class Archive:
    url: str
    sha256: str
    size: int

    @property
    def name(self) -> str:
        return self.url.rsplit("/", 1)[1]


# BepInEx (with Doorstop and the .NET runtime) and Magicite with Syldra: package.py takes them from their own
# releases, checked by these, into the package. Licences: notices/
LOADER = (
    Archive(
        "https://github.com/BepInEx/BepInEx/releases/download/v6.0.0-pre.2/"
        "BepInEx-Unity.IL2CPP-win-x64-6.0.0-pre.2.zip",
        "616ec7eb06cf11b2a0000e8fcef04d1b12bb58e84a2e0bdac9523234fc193ceb",
        34146254,
    ),
    Archive(
        "https://github.com/Silvris/Magicite/releases/download/v2.2.0/Magicite-2-2-0.zip",
        "7ba1b73f92638551daf4e6dc095bf7164fe093d29c26ce4dfba1ddc455c0f54c",
        34442,
    ),
)
LOADER_NAMES = "BepInEx 6.0.0-pre.2 and Magicite 2.2.0"
# another version of one of these is another loader: refused, never overwritten
LOADER_MARKS = (
    SWITCH,
    "BepInEx/core/BepInEx.Core.dll",
    f"{PLUGINS}/Magicite.dll",
    f"{PLUGINS}/Syldra.dll",
)
MAGICITE_DONOR = f"{PLUGINS}/Magicite.bundle"
LOADER_NEEDED = frozenset({*LOADER_MARKS, MAGICITE_DONOR})
LOADER_PLUGINS = frozenset({"Magicite.dll", "Magicite.bundle", "Syldra.dll"})
# the player's own settings are kept as they are
LOADER_SETTINGS = frozenset({"doorstop_config.ini"})
CONFIG = "BepInEx/config"
BEPINEX_SETTINGS = f"{CONFIG}/BepInEx.cfg"
MAGICITE_SETTINGS = "BepInEx/config/silvris.magicite.cfg"
MAGICITE_DEFAULT = "%StreamingAssets%/Magicite"

MOD_SAVES = "ModSaves.dll"
