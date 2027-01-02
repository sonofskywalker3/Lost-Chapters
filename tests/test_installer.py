"""The Lost Chapters installer on made-up game folders: no real game, ROM or network."""

from __future__ import annotations

import contextlib
import json
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
PACKAGING = ROOT / "installer" / "packaging"
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "installer"), str(PACKAGING)]

import check_package
import games
import package as package_script
import script_list
from lost_chapters import (
    VERSION,
    building,
    changes,
    finding,
    main,
    operations,
    preflight,
    removing,
    state,
    window,
    words,
)
from lost_chapters.console import switched_off
from lost_chapters.gamefiles import Cancelled, GameFolder, InstallError, inside, sha256
from lost_chapters.packs import (
    BEPINEX_SETTINGS,
    EUROPE,
    FF1,
    JAPAN,
    LOADER_MARKS,
    LOADER_NEEDED,
    MAGICITE_DONOR,
    SOUL_OF_CHAOS,
    STEAM,
    STORE,
    SWITCH,
    USA,
)
from lost_chapters.playerlog import PlayerLog, Privacy
from lost_chapters.session import Lock, Session

DATA = "FINAL FANTASY_Data"
MODS = f"{DATA}/StreamingAssets/Magicite"
MOD = f"{MODS}/SoulOfChaos"
PLUGIN = "BepInEx/plugins/SoulOfChaos.dll"
LOADER_FILES = {n: f"loader {n}".encode() for n in LOADER_MARKS} | {
    "doorstop_config.ini": b"[General]",
    "dotnet/a.dll": b"net",
    MAGICITE_DONOR: b"blank",
}
WRITTEN = (  # by the loader and our plugins, in play
    "BepInEx/interop/Game.dll",
    "BepInEx/interop/Il2CppSystem.dll",
    "BepInEx/interop/UnityEngine.UIModule.dll",
    "BepInEx/interop/assembly-hash.txt",
    "BepInEx/unity-libs/UnityEngine.dll",
    "BepInEx/cache/chainloader_typeloader.dat",
    "BepInEx/config/sonofskywalker3.ffpr.soulofchaos.cfg",
    "BepInEx/LogOutput.log",
    "BepInEx/LogOutput.1.log",
    "preloader_20261224_161000_123.log",
)


CONSOLE_ON = (  # with a setting of the player's, and the loader's mixed line ends
    b"[Caching]\r\n\r\n## One\n## Two\r\nEnableAssemblyCache = false\r\n\r\n[Logging.Console]\r\n\r\n"
    b"# Default value: true\r\nEnabled = true\r\n\r\nPreventClose = true\r\n\r\n"
    b"[Logging.Disk]\r\n\r\nEnabled = true\r\n"
)


class Killed(BaseException):
    """Stands for the program being ended: nothing of ours may catch it."""


class World:
    """A game folder, and an installer whose build and loader are made up."""

    def __init__(self, top: Path) -> None:
        self.root = top / "game"
        self.write("GameAssembly.dll", b"code")
        self.write(
            f"{DATA}/il2cpp_data/Metadata/global-metadata.dat",
            b"meta\0Game.dll\0System.dll\0",
        )
        self.write(f"{DATA}/StreamingAssets/aa/a.bundle", b"bundle")
        self.write("MicrosoftGame.Config", b"store")
        payload = top / "payload"
        payload.mkdir()
        for name in ("SoulOfChaos.dll", "SaveRescue.dll", "ModSaves.dll"):
            (payload / name).write_bytes(name.encode())
        self.res = building.Resources(ROOT / "scripts", payload, top / "home")
        self.commit("one")
        self.files = {"a.json": b"1", "sub/b.png": b"2"}
        self.builds = 0

    def commit(self, name: str) -> None:
        note = self.res.payload / state.BUILD_NOTE
        note.write_text(json.dumps({"commit": name}), encoding="utf-8")

    def write(self, name: str, content: bytes) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def read(self, name: str) -> bytes | None:
        path = self.root / name
        return path.read_bytes() if path.is_file() else None

    def game(self) -> GameFolder:
        return state.open_game(self.root, self.res)[0]

    def tree(self, own: bool = False) -> dict[str, bytes | None]:
        """Every file and folder; those of the installer's own folder only if asked."""
        found = {}
        for path in self.root.rglob("*"):
            name = path.relative_to(self.root).as_posix()
            if own or not name.startswith("LostChapters"):
                found[name] = path.read_bytes() if path.is_file() else None
        return found

    def build(self, _res, _pack, _game, rom: Path, work: Path, *_: object) -> Path:
        self.builds += 1
        self.built_from = rom.name
        out = work / "SoulOfChaos"
        for name, content in self.files.items():
            (out / name).parent.mkdir(parents=True, exist_ok=True)
            (out / name).write_bytes(content)
        return out

    def install(self, mod_saves: bool = False, **more: object) -> operations.Outcome:
        language = more.pop("language", "en")
        return operations.install(
            self.res, self.game(), SOUL_OF_CHAOS, language, mod_saves, **more
        )

    def put_in(self, rom: str | None) -> None:
        """Chooses a made-up ROM: "us", "eu" or "jp"."""
        self.res.rom = self.root.parent / f"{rom}.gba" if rom else None


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    made = World(tmp_path)
    hashes = tuple(
        sha256(made.root / n)
        for n in (
            "GameAssembly.dll",
            f"{DATA}/il2cpp_data/Metadata/global-metadata.dat",
        )
    )
    monkeypatch.setitem(FF1.builds, hashes, "test")
    monkeypatch.setattr(operations, "build", made.build)
    loader = (dict(LOADER_FILES), ["BepInEx/patchers"])
    monkeypatch.setattr(operations, "loader_files", lambda *_: loader)
    roms = {"us.gba": USA, "eu.gba": EUROPE, "jp.gba": JAPAN}
    monkeypatch.setattr(building, "look_at_rom", lambda p, _: (roms[p.name], ""))
    made.put_in("us")
    monkeypatch.setattr(changes, "MOVE_PAUSE", 0)
    return made


def test_install_then_remove_everything_gives_the_first_game_back(world: World) -> None:
    before = world.tree(own=True)
    world.install(mod_saves=True)

    assert world.read(f"{MOD}/sub/b.png") == b"2"
    assert world.read(PLUGIN) == b"SoulOfChaos.dll"
    assert world.read(SWITCH) == LOADER_FILES[SWITCH]
    assert (world.root / "BepInEx/patchers").is_dir()
    for written in WRITTEN:
        world.write(written, b"written by the loader")

    removing.remove_everything(world.game(), rescue_too=True, mod_saves_too=True)

    assert world.tree(own=True) == before
    assert not list(world.res.copies.glob("*"))


def test_removing_the_pack_leaves_the_saves_plugin_and_its_loader(world: World) -> None:
    world.install(mod_saves=True)
    removing.remove(world.game(), SOUL_OF_CHAOS)

    assert not (world.root / MODS).exists()
    assert world.read(PLUGIN) is None
    for name in ("SaveRescue.dll", "ModSaves.dll"):
        assert world.read(f"BepInEx/plugins/{name}")
    removing.remove_everything(world.game(), mod_saves_too=True)
    assert world.read("BepInEx/plugins/SaveRescue.dll")
    assert world.read(SWITCH)


def test_an_update_brings_our_mod_saves_along_unasked(world: World) -> None:
    world.install(mod_saves=True)
    plugin = world.root / "BepInEx/plugins/ModSaves.dll"
    record = world.game().path("LostChapters/records/mod-saves.json")
    old = json.loads(record.read_text("utf-8")) | {"version": "0.0.1"}
    record.write_text(json.dumps(old), encoding="utf-8")
    world.install()  # the window does not ask where it is there already
    assert world.game().record("mod-saves")["version"] == VERSION
    plugin.unlink()
    world.install()  # deleted by the player: not brought back unasked
    assert not plugin.exists()


def test_the_first_start_is_explained_until_the_loader_has_set_itself_up(
    world: World,
) -> None:
    assert words.FIRST_START in world.install().text
    ready = world.game().path(operations.LOADER_READY)
    ready.parent.mkdir(parents=True, exist_ok=True)
    ready.write_bytes(b"made by the loader")
    assert words.FIRST_START not in world.install().text


@pytest.mark.parametrize("repair", [False, True])
def test_our_loaders_window_is_switched_off_once(world: World, repair: bool) -> None:
    done = world.install()
    assert world.read(BEPINEX_SETTINGS) == b"[Logging.Console]\r\nEnabled = false\r\n"
    assert words.CONSOLE_OFF in done.text
    world.write(BEPINEX_SETTINGS, CONSOLE_ON)  # by the player
    world.commit("two")
    assert words.CONSOLE_OFF not in world.install().text
    assert world.read(BEPINEX_SETTINGS) == CONSOLE_ON

    record = world.game().path("LostChapters/records/loader.json")
    old = json.loads(record.read_text("utf-8"))
    del old[operations.CONSOLE_OFF]  # as earlier versions of this program wrote it
    record.write_text(json.dumps(old), encoding="utf-8")
    world.write(PLUGIN, b"broken")
    done = operations.repair(world.res, world.game()) if repair else world.install()
    assert words.CONSOLE_OFF in done.text
    off = CONSOLE_ON.replace(b"Enabled = true", b"Enabled = false", 1)
    assert world.read(BEPINEX_SETTINGS) == off
    removing.remove_everything(world.game(), rescue_too=True)
    assert not (world.root / "BepInEx").exists()


@pytest.mark.parametrize("settings", [CONSOLE_ON, None])
def test_the_window_of_a_loader_that_was_there_is_left_alone(
    world: World, settings: bytes | None
) -> None:
    for name, content in LOADER_FILES.items():
        world.write(name, content)
    world.write("dotnet/a.dll", b"another build of it")  # so a part of it gets a record
    if settings:
        world.write(BEPINEX_SETTINGS, settings)
    for commit in ("one", "two"):
        world.commit(commit)
        assert words.CONSOLE_OFF not in world.install().text
        assert world.read(BEPINEX_SETTINGS) == settings
    removing.remove_everything(world.game(), rescue_too=True)
    assert world.read(BEPINEX_SETTINGS) == settings


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (b"[A]\nx = 1", b"[A]\nx = 1\n[Logging.Console]\nEnabled = false\n"),
        (b"[Logging.Console]", b"[Logging.Console]\nEnabled = false\n"),
        (
            b"\xef\xbb\xbf[Logging.Console]\r\n Enabled=TRUE \r\n[B]\r\nEnabled = true\n",
            b"\xef\xbb\xbf[Logging.Console]\r\n Enabled=false \r\n[B]\r\nEnabled = true\n",
        ),
        (  # the loader takes the last one
            b"[Logging.Console]\nEnabled = false\n#Enabled = false\nEnabled = true",
            b"[Logging.Console]\nEnabled = false\n#Enabled = false\nEnabled = false",
        ),
        (
            b"[Logging.Console]\nEnabled = False\n",
            b"[Logging.Console]\nEnabled = False\n",
        ),
    ],
)
def test_only_the_windows_setting_changes(before: bytes, after: bytes) -> None:
    assert switched_off(before) == after


def test_mod_saves_put_there_by_the_player_stays_theirs(world: World) -> None:
    name = "BepInEx/plugins/ModSaves.dll"
    world.write(name, b"the released file, built another time")
    before = world.tree()
    world.install(mod_saves=True)

    assert world.read(name) == before[name]
    assert operations.check(world.game()) == {}
    world.write(PLUGIN, b"broken")
    operations.repair(world.res, world.game())
    assert world.read(PLUGIN) == b"SoulOfChaos.dll"
    assert world.read(name) == before[name]
    removing.remove_everything(world.game(), rescue_too=True, mod_saves_too=True)
    assert world.read(name) == before[name]


def test_an_update_takes_the_old_folder_away_and_keeps_what_the_player_put_there(
    world: World,
) -> None:
    world.install()
    world.write(f"{MOD}/mine.txt", b"mine")
    world.write(f"{MOD}/a.json", b"changed by the player")
    world.files = {"a.json": b"new", "c.json": b"3"}
    world.commit("two")

    done = world.install()

    inside_mod = {n: c for n, c in world.tree().items() if n.startswith(f"{MOD}/")}
    assert inside_mod == {f"{MOD}/a.json": b"new", f"{MOD}/c.json": b"3"}
    kept = {p.name: p.read_bytes() for p in done.kept}
    assert kept == {"mine.txt": b"mine", "a.json": b"changed by the player"}


def test_a_cleanup_that_failed_is_finished_before_the_next_change(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _old_version(world)
    world.write(f"{MOD}/mine.txt", b"mine")
    game, real = world.game(), changes.move

    def held(source: Path, target: Path) -> None:
        if source.name == "mine.txt":
            raise PermissionError("held open")
        real(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(changes, "move", held)
        done = operations.install(world.res, game, SOUL_OF_CHAOS, "en", False)
        assert [p.name for p in done.kept] == ["mine.txt"]
        with pytest.raises(InstallError):  # still held: the next change does not begin
            removing.remove(game, SOUL_OF_CHAOS)
        with pytest.raises(InstallError):
            changes.Change(game)
    removing.remove(game, SOUL_OF_CHAOS)
    assert [p.read_bytes() for p in world.root.glob("LostChapters/kept/**/mine.txt")]


@pytest.mark.parametrize("unit", ["C:/out.txt", "../../out.txt"])
def test_a_journal_cannot_lead_out_of_the_game(world: World, unit: str) -> None:
    world.write("LostChapters/previous/0", b"x")
    entry = {"name": unit, "new": False, "old": True, "keep": [""]}
    for state_now in (changes.DONE, changes.CHANGING):
        journal = {
            "state": state_now,
            "units": [entry],
            "made": [],
            "drop": [],
            "time": "t",
        }
        world.write(f"LostChapters/{changes.JOURNAL}", json.dumps(journal).encode())
        with pytest.raises(InstallError):
            world.game()
        assert world.read("LostChapters/previous/0") == b"x"


def test_the_mod_is_built_again_only_when_something_changed(world: World) -> None:
    world.install()
    assert not world.install().built
    world.write(PLUGIN, b"broken")
    assert not operations.repair(world.res, world.game()).built
    assert world.read(PLUGIN) == b"SoulOfChaos.dll"
    assert world.builds == 1

    (world.root / MOD / "a.json").unlink()
    operations.repair(world.res, world.game())
    assert world.builds == 2
    world.put_in("eu")
    world.install(language="de")
    assert world.builds == 3
    world.put_in(None)  # the European ROM's build holds English as well
    assert not world.install(language="en").built
    assert operations.check(world.game()) == {}


def test_an_update_and_a_repair_keep_the_language_and_the_release(world: World) -> None:
    world.put_in("eu")
    world.install(language="fr")
    here = state.installed(world.game())[SOUL_OF_CHAOS.key]
    assert (here.language, here.languages, here.rom) == ("fr", EUROPE.languages, EUROPE.key)  # fmt: skip
    world.commit("two")
    world.put_in(None)
    with pytest.raises(InstallError, match="was not chosen.*French.*Europe"):
        world.install(language="fr")
    world.put_in("us")
    with pytest.raises(InstallError, match="USA release.*English, not in French"):
        operations.repair(world.res, world.game())
    world.put_in("eu")
    operations.repair(world.res, world.game())
    assert world.builds == 2 and operations.check(world.game()) == {}


@pytest.mark.parametrize(
    ("noted", "languages", "plays"), [([], ("en",), "en"), (["de"], ("en", "de"), "de")]
)
def test_what_an_older_version_installed_keeps_its_language(
    noted: list[str], languages: tuple[str, ...], plays: str
) -> None:
    """Up to 0.1.2 the record named the languages beside English, and no ROM."""
    here = state.pack_state(SOUL_OF_CHAOS, {"version": "0.1.2", "languages": noted})
    assert (here.languages, here.language, here.rom) == (languages, plays, None)
    assert operations.installed_release(here) is None  # so a ROM has to be chosen


def _old_version(world: World) -> None:
    world.install()
    world.files = {"a.json": b"new"}
    world.commit("two")


def _remove(world: World) -> None:
    removing.remove_everything(world.game(), rescue_too=True)


def _update(world: World) -> None:
    world.install()


CASES = {
    "install": (lambda _world: None, _update),
    "update": (_old_version, _update),
    "remove": (_old_version, _remove),
}


def _break_at(monkeypatch: pytest.MonkeyPatch, number: int, error: BaseException):
    """The ``number``-th move or delete of a change stops with ``error``."""
    count = [0]

    def counted(real: Callable) -> Callable:
        def run(*args: object) -> object:
            count[0] += 1
            if count[0] == number:
                raise error
            return real(*args)

        return run

    for name in ("move", "delete", "write_synced", "drop_folders"):
        monkeypatch.setattr(changes, name, counted(getattr(changes, name)))


@pytest.mark.slow
@pytest.mark.parametrize("case", CASES)
def test_a_failure_at_any_step_leaves_the_old_state(
    world: World, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    prepare, act = CASES[case]
    prepare(world)
    before = world.tree(own=True)
    for number in range(1, 60):
        with monkeypatch.context() as patch:
            _break_at(patch, number, OSError("the disk is gone"))
            try:
                act(world)
            except (OSError, InstallError):
                world.game()
                assert world.tree(own=True) == before, number
                continue
        break
    else:
        pytest.fail("never got through")
    assert number > 3
    assert world.tree() != {k: v for k, v in before.items() if "LostCh" not in k}


@pytest.mark.slow
@pytest.mark.parametrize("case", CASES)
def test_a_program_ended_at_any_step_is_put_right_at_the_next_start(
    world: World, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, case: str
) -> None:
    """Ended at step ``number``, then ended again while putting it right, then left to finish."""
    prepare, act = CASES[case]
    prepare(world)
    before, seen = world.tree(), []
    places = {world.root: tmp_path / "s-game", world.res.home: tmp_path / "s-home"}
    for place, start in places.items():
        place.mkdir(exist_ok=True)
        shutil.copytree(place, start)
    for number in range(1, 60):
        for place, start in places.items():
            shutil.rmtree(place)
            shutil.copytree(start, place)
        with monkeypatch.context() as patch:
            _break_at(patch, number, Killed())
            try:
                act(world)
            except Killed:
                pass
            else:
                break
        with monkeypatch.context() as patch, contextlib.suppress(Killed):
            _break_at(patch, 1 + number % 3, Killed())
            world.game()
        world.game()
        assert not list(world.root.glob("LostChapters/[jps]*"))
        seen.append(world.tree())
    after = world.tree()
    assert after != before
    assert [t for t in seen if t not in (before, after)] == []
    assert before in seen and after in seen


def test_cancel_while_preparing_changes_nothing(world: World) -> None:
    before = world.tree(own=True)
    calls = [0]

    def cancelled() -> None:
        calls[0] += 1
        if calls[0] > 5:
            raise Cancelled("Cancelled.")

    with pytest.raises(Cancelled):
        world.install(run=operations.Run(cancelled=cancelled))
    assert world.tree(own=True) == before


def test_another_mod_keeps_the_loader(world: World) -> None:
    world.install()
    world.write(f"{MODS}/OtherMod/x.json", b"x")
    removing.remove_everything(world.game(), rescue_too=True)
    assert world.read(SWITCH) and world.read(f"{MODS}/OtherMod/x.json")
    assert not (world.root / MOD).exists()


OTHER_MODS = {
    "BepInEx/plugins/Memoria/Memoria.dll": b"plugin",
    "BepInEx/plugins/Memoria/data/table.csv": b"its data",
    "BepInEx/plugins/Loose.dll": b"plugin",
    "BepInEx/patchers/Patcher.dll": b"patcher",
    "BepInEx/config/memoria.cfg": b"settings",
    "BepInEx/config/BepInEx.cfg": b"[Logging.Console]\nEnabled = true\n",
    f"{MODS}/Sprites/keys/Export.json": b"{}",
    f"{MODS}/Sprites/monster.csv": b"id,of the sprite pack",
    f"{DATA}/StreamingAssets/aa/other.bundle": b"put over the game's",
    "readme of a mod.txt": b"text",
}


@pytest.mark.parametrize("loader_first", [True, False])
def test_other_mods_files_are_as_they_were_after_every_step(
    world: World, loader_first: bool
) -> None:
    """``loader_first``: the other mods, and the loader with them, were there before ours."""
    if not loader_first:
        world.install()
    for name, content in {
        **OTHER_MODS,
        **(LOADER_FILES if loader_first else {}),
    }.items():
        world.write(name, content)
    ours = {n for p in world.game().parts() for n in world.game().record(p)["files"]}
    theirs = {n: d for n, d in world.tree().items() if d is not None and n not in ours}
    assert set(OTHER_MODS) <= set(theirs)

    def now() -> dict[str, bytes | None]:
        return {n: d for n, d in world.tree().items() if n in theirs}

    world.install(mod_saves=True)
    assert now() == theirs
    world.commit("two")
    world.files = {"a.json": b"changed", "new.json": b"3"}
    world.install()
    assert world.read(f"{MOD}/new.json") and now() == theirs
    removing.remove(world.game(), SOUL_OF_CHAOS)
    assert now() == theirs
    removing.remove_everything(world.game(), rescue_too=True, mod_saves_too=True)
    assert world.read(SWITCH) == LOADER_FILES[SWITCH]  # the others need it
    assert now() == theirs
    if loader_first:
        left = {n: d for n, d in world.tree(own=True).items() if d is not None}
        assert left == theirs


@pytest.mark.parametrize("step", ["update", "remove"])
def test_a_file_of_ours_that_another_mod_changed_is_kept_aside_and_named(
    world: World, step: str
) -> None:
    world.install()
    world.write(f"{MOD}/a.json", b"of the sprite pack")
    world.write(PLUGIN, b"another build of it")
    if step == "update":
        world.commit("two")
        done = world.install()
        assert (world.read(f"{MOD}/a.json"), world.read(PLUGIN)) == (
            b"1",
            b"SoulOfChaos.dll",
        )
    else:
        done = removing.remove(world.game(), SOUL_OF_CHAOS)
        assert world.read(f"{MOD}/a.json") is world.read(PLUGIN) is None
    kept = {p.name: p.read_bytes() for p in done.kept}
    assert kept == {
        "a.json": b"of the sprite pack",
        "SoulOfChaos.dll": b"another build of it",
    }


@pytest.mark.parametrize("step", ["first install", "update", "remove"])
def test_a_file_in_the_place_of_our_folder_is_kept_aside(
    world: World, step: str
) -> None:
    if step != "first install":
        world.install()
        shutil.rmtree(world.root / MOD)
    world.write(MOD, b"of somebody else")
    done = (
        removing.remove(world.game(), SOUL_OF_CHAOS)
        if step == "remove"
        else world.install()
    )
    assert [p.read_bytes() for p in done.kept] == [b"of somebody else"]


def test_a_patcher_keeps_the_loader(world: World) -> None:
    world.install()
    world.write("BepInEx/patchers/deep/Other.dll", b"x")
    done = removing.remove_everything(world.game(), rescue_too=True)
    assert "Other.dll" in done.text
    assert world.read(SWITCH) and world.read("BepInEx/patchers/deep/Other.dll")


@pytest.mark.parametrize(
    "name",
    [
        "BepInEx/cache/mine.dat",
        "BepInEx/interop/Mine.dll",
        "BepInEx/interop/deep/UnityEngine.dll",
        "BepInEx/unity-libs/UnityEngine.dll.bak",
        "BepInEx/unity-libs/Game.dll",
        "BepInEx/config/other.mod.cfg",
        "BepInEx/LogOutput.old.log",
        "BepInEx/ErrorLog-mine.log",
        "dotnet/mine.txt",
        "preloader_mine.log",
    ],
)
def test_the_players_file_in_the_loaders_folders_stays_and_is_named(
    world: World, name: str
) -> None:
    before = world.tree()
    world.install()
    for written in WRITTEN:
        world.write(written, b"written by the loader")
    world.write(name, b"of the player")
    done = removing.remove_everything(world.game(), rescue_too=True)

    left = {n: data for n, data in world.tree().items() if data is not None}
    assert left == {n: d for n, d in before.items() if d is not None} | {
        name: b"of the player"
    }
    if "/" in name:  # one loose in the game's own folder is nobody's business
        assert name in done.text


def test_a_loader_that_was_there_is_not_ours(world: World) -> None:
    for name, content in LOADER_FILES.items():
        world.write(name, content)
    world.write("dotnet/a.dll", b"another build of it")
    world.write(MAGICITE_DONOR, b"of Magicite's release")
    before = world.tree(own=True)
    world.install()
    assert world.read(MAGICITE_DONOR) == b"of Magicite's release"
    assert world.read("dotnet/a.dll") == b"net"
    removing.remove_everything(world.game(), rescue_too=True)
    after = world.tree(own=True)
    assert {k: v for k, v in after.items() if v is not None} == {
        k: v for k, v in before.items() if v is not None
    }


def test_another_version_of_the_loader_is_refused(world: World) -> None:
    world.write(LOADER_MARKS[1], b"BepInEx 5")
    before = world.tree(own=True)
    with pytest.raises(InstallError, match="another mod loader"):
        world.install()
    assert world.tree(own=True) == before


def test_a_mod_put_there_by_hand_is_kept_aside(world: World) -> None:
    world.write(f"{MOD}/old.json", b"old")
    world.write("BepInEx/plugins/sub/SoulOfChaos.dll", b"old plugin")
    done = world.install()
    assert world.read(f"{MOD}/old.json") is None
    assert world.read("BepInEx/plugins/sub/SoulOfChaos.dll") is None
    names = {p.name for k in done.kept for p in [k, *k.rglob("*")] if p.is_file()}
    assert names == {"old.json", "SoulOfChaos.dll"}


def test_a_damaged_original_stops_the_removal(world: World) -> None:
    world.write("dotnet/a.dll", b"another build of it")
    world.install()
    for top in (world.root / "LostChapters", world.res.copies):
        for path in top.rglob("originals/**/a.dll"):
            path.write_bytes(b"damaged")
    before = world.tree(own=True)
    with pytest.raises(InstallError, match="saved copy"):
        removing.remove_everything(world.game(), rescue_too=True)
    assert world.tree(own=True) == before


def test_lost_records_come_back_from_the_second_copy(world: World) -> None:
    world.install()
    shutil.rmtree(world.root / "LostChapters")
    assert set(world.game().parts()) == {"loader", "save-rescue", "soul-of-chaos"}

    shutil.rmtree(world.root / "LostChapters")  # the game installed afresh
    for name in ("BepInEx", "dotnet", MODS):
        shutil.rmtree(world.root / name)
    for name in (SWITCH, "doorstop_config.ini"):
        (world.root / name).unlink()
    assert world.game().parts() == []


def test_which_copies_are_allowed(world: World) -> None:
    (world.root / "MicrosoftGame.Config").unlink()
    with pytest.raises(InstallError, match="hardly tested"):
        world.install()
    preflight.check_allowed(world.game(), SOUL_OF_CHAOS, accept_untested=True)
    world.write("GameAssembly.dll", b"an update")
    preflight.check_allowed(world.game(), SOUL_OF_CHAOS, accept_untested=True)
    world.write("MicrosoftGame.Config", b"store")
    with pytest.raises(InstallError, match="not known"):
        world.install(accept_untested=True)


def test_a_pack_comes_out_after_a_game_update(world: World) -> None:
    world.install()
    world.write("GameAssembly.dll", b"an update")
    removing.remove(world.game(), SOUL_OF_CHAOS)
    assert not (world.root / MOD).exists()


@pytest.mark.parametrize(
    ("rom", "language", "refusal"),
    [
        ("us", "en", ""),
        ("eu", "en", ""),
        ("eu", "es", ""),
        ("jp", "ja", ""),
        ("jp", "en", "Japanese, not in English.*USA.* or .*Europe"),
        ("us", "de", "English, not in German.*Europe"),
        ("jp", "it", "Japanese, not in Italian.*Europe"),
        ("eu", "ja", "not in Japanese.*Japan"),
        (None, "ja", "not chosen.*Japanese.*Japan"),
    ],
)
def test_a_rom_is_taken_only_in_a_language_it_holds(
    world: World, rom: str | None, language: str, refusal: str
) -> None:
    before = world.tree()
    world.put_in(rom)
    if refusal:
        with pytest.raises(InstallError, match=refusal):
            world.install(language=language)
        assert world.tree() == before and world.builds == 0
    else:
        assert world.install(language=language).built
        assert world.built_from == f"{rom}.gba"


def test_the_releases_are_those_the_extractor_reads() -> None:
    from legacy.ff1.regions import REGIONS

    ours = {(r.key, r.sha1, r.languages) for r in SOUL_OF_CHAOS.roms}
    assert ours == {(r.key, r.sha1, r.languages) for r in REGIONS}


@pytest.mark.parametrize(
    ("code", "version", "said"),
    [
        (b"BFFE", 0, "looks like the USA release, but it was changed"),
        (b"BFFJ", 0, "first print of the Japanese release"),
        (b"BFFJ", 1, "looks like the Japanese release, but it was changed"),
        (b"AAAA", 0, "This is not Final Fantasy"),
    ],
)
def test_a_rom_that_cannot_be_used_is_named(
    tmp_path: Path, code: bytes, version: int, said: str
) -> None:
    data = bytearray(0x100)
    data[0xAC:0xB0], data[0xBC] = code, version
    rom = tmp_path / "x.gba"
    rom.write_bytes(data)
    release, problem = building.look_at_rom(rom, SOUL_OF_CHAOS)
    assert release is None and said in problem
    packed = rom.rename(tmp_path / "x.zip")
    assert "packed" in building.look_at_rom(packed, SOUL_OF_CHAOS)[1]


class Value:
    """Stands for one of the window's variables."""

    def __init__(self, value: str = "") -> None:
        self.value = value

    def get(self) -> str:
        return self.value

    def set(self, value: str) -> None:
        self.value = value


def test_only_the_languages_of_the_chosen_rom_are_offered(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from lost_chapters import romstep

    monkeypatch.setattr(romstep, "look_at_rom", building.look_at_rom)
    notes: list[str] = []
    w = object.__new__(romstep.RomStep)
    w.language, w.rom, w.release, w.wish = Value(), Value(), None, ""
    w.rom_note = SimpleNamespace(configure=lambda text, **_: notes.append(text))
    w.session = SimpleNamespace(
        game=None, set_rom=lambda path: setattr(world.res, "rom", path)
    )
    assert w.offered() == ()  # the ROM comes first

    w.take_rom(Path("eu.gba"))  # five: the player chooses
    assert (w.offered(), w.language.get()) == (EUROPE.languages, "")
    w.language.set("de")
    w.take_rom(Path("jp.gba"))  # one: it is chosen, and what is given up is said
    assert (w.offered(), w.language.get()) == (("ja",), "ja")
    assert "does not hold German" in notes[-1]

    world.put_in("eu")
    world.install(language="fr")
    w.session.game = world.game()
    w.release = None
    w.language.set("")
    w.fit_language()  # no ROM: what is installed can be put in again
    assert (w.offered(), w.language.get()) == (EUROPE.languages, "fr")


def steam_library(top: Path, game: Path) -> Path:
    """A Steam library that holds a copy of the game in ``game``."""
    spec = next(s for s in games.SPECS if s.id == "ff1")
    apps = top / "steamapps"
    shutil.copytree(game, apps / "common" / "FF1")
    (apps / "common/FF1/MicrosoftGame.Config").unlink()
    note = f'"AppState" {{ "installdir" "FF1" "buildid" "{top.name}" }}'
    (apps / f"appmanifest_{spec.appid}.acf").write_text(note, encoding="utf-8")
    return top


def test_every_copy_is_found_and_none_is_chosen_for_the_player(
    world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = tmp_path / "XboxGames"
    shutil.copytree(world.root, store / FF1.title / "Content")
    libraries = [steam_library(tmp_path / n, world.root) for n in ("one", "two")]
    monkeypatch.setattr(games, "steam_libraries", lambda: libraries)
    monkeypatch.setattr(games, "store_folders", lambda: [store])
    found = finding.find_games(world.res.copies)
    assert [(g.copy, g.root.parts[-4 if g.copy == STEAM else -3]) for g in found] == [
        (STEAM, "one"),
        (STEAM, "two"),
        (STORE, "XboxGames"),
    ]

    picked, notes = [], []
    w = object.__new__(window.Window)
    w.session = SimpleNamespace(res=world.res, game=None)
    w.game_note, w.status, w.bar, w.game_list = Value(), Value(), {}, {}
    w.pick = picked.append
    w.note_game = lambda text, _colour: notes.append(text)

    def start(_name: str, work: Callable, after: Callable) -> None:
        work(operations.Run())
        after(SimpleNamespace(text=""))

    w.start = start
    for given, here, chosen in (
        (None, libraries, None),  # three copies: the player says which
        (found[1].root, libraries, found[1].root),
        (None, [], found[2].root),  # only the Store's
    ):
        w.games = []
        picked.clear()
        monkeypatch.setattr(games, "steam_libraries", lambda here=here: here)
        w.look_for_games(given)
        assert [g.root for g in picked] == ([chosen] if chosen else [])
    assert notes == [words.several(3)]


def test_the_copy_to_be_changed_is_named_with_its_version_and_folder(
    world: World,
) -> None:
    game = world.game()
    alone, among = words.target(game, 1), words.target(game, 2)
    assert all(
        str(game.root) in t and "test" in t and STORE in t for t in (alone, among)
    )
    assert "2 copies" in among and "copies" not in alone


def test_a_long_list_of_moved_files_names_ten_and_the_folder(tmp_path: Path) -> None:
    kept = [tmp_path / "kept" / "now" / f"mod/{n:03}.txt" for n in range(300)]
    note = words.kept_note(kept)
    assert str(tmp_path / "kept" / "now" / "mod") in note
    assert len(note.splitlines()) == 12 and "and 290 more" in note
    assert words.kept_note(kept[:1]).splitlines()[1:] == ["000.txt"]


def test_without_a_window_the_language_is_never_guessed(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = SimpleNamespace(res=world.res, game=world.game())
    look = building.look_at_rom
    monkeypatch.setattr(main, "look_at_rom", look)
    world.put_in("jp")
    assert main.played_in(session, SOUL_OF_CHAOS, None) == "ja"
    world.put_in("eu")
    with pytest.raises(InstallError, match="choose first which language"):
        main.played_in(session, SOUL_OF_CHAOS, None)
    assert main.played_in(session, SOUL_OF_CHAOS, "it") == "it"
    world.install(language="es")
    assert main.played_in(session, SOUL_OF_CHAOS, None) == "es"


@pytest.mark.parametrize("name", ["../x", "a//b", "C:/x", "a\\b", "aux.txt", "a. /b"])
def test_names_that_lead_elsewhere_are_refused(tmp_path: Path, name: str) -> None:
    with pytest.raises(InstallError):
        inside(tmp_path, name)


def test_the_log_and_the_report_do_not_name_the_player(
    world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("USERNAME", "Firiona")
    monkeypatch.setenv("USERPROFILE", r"C:\Users\Fi")
    monkeypatch.setenv("COMPUTERNAME", "VIE-PC")
    world.write("BepInEx/LogOutput.log", rb"at C:\Users\Firiona\x on VIE-PC by Fi.")
    session = Session(world.res)
    session.set_rom(tmp_path / "Secret Folder" / "My Dawn.gba")
    session.open(world.root)

    def fail() -> operations.Outcome:
        rom = session.res.rom
        raise InstallError(f"{rom} and {rom.name} of Firiona, me@mail.example")

    session.do("test", fail)
    text = session.report()
    session.close()
    for word in (
        "Firiona",
        "VIE-PC",
        "Secret Folder",
        "My Dawn",
        "me@mail",
        str(tmp_path),
    ):
        assert word not in text
    assert "by <user>." in text
    assert "RESULT test: refused" in text
    assert "GameAssembly.dll " + sha256(world.root / "GameAssembly.dll") in text


def test_the_log_keeps_three_runs(tmp_path: Path) -> None:
    for _ in range(5):
        PlayerLog(tmp_path, Privacy()).close()
    text = (tmp_path / "installer-log.txt").read_text(encoding="utf-8")
    assert text.count("=====\n") == 3


@pytest.mark.skipif(sys.platform != "win32", reason="a Windows lock")
def test_a_second_copy_does_not_get_the_lock() -> None:
    first = Lock("Local\\LostChaptersTest")
    assert first.held and not Lock("Local\\LostChaptersTest").held
    first.release()
    again = Lock("Local\\LostChaptersTest")
    assert again.held
    again.release()


# --- the package ---------------------------------------------------------------------------------------------


def loader_payload(payload: Path, files: dict[str, bytes]) -> None:
    for name, data in files.items():
        path = payload / "loader" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    note = {
        "files": {n: check_package.sha256(d) for n, d in files.items()},
        "folders": ["BepInEx/patchers"],
    }
    (payload / "loader.json").write_text(json.dumps(note), encoding="utf-8")


def test_the_loader_comes_from_the_package_and_only_whole(tmp_path: Path) -> None:
    files = {n: n.encode() for n in LOADER_NEEDED}
    loader_payload(tmp_path, files)
    assert building.loader_files(tmp_path) == (files, ["BepInEx/patchers"])

    (tmp_path / "loader" / SWITCH).write_bytes(b"another")
    with pytest.raises(InstallError, match="missing or changed"):
        building.loader_files(tmp_path)

    loader_payload(tmp_path, {n: d for n, d in files.items() if n != MAGICITE_DONOR})
    with pytest.raises(InstallError, match="Magicite.bundle"):
        building.loader_files(tmp_path)


@pytest.fixture
def package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folder of a finished package with nothing wrong in it."""
    monkeypatch.setattr(script_list, "listed", lambda: ["a.py"])
    top = tmp_path / "package"
    payload = top / "_internal" / "payload"
    loader_payload(payload, {SWITCH: b"loader"})
    for name in ("build.json", "SoulOfChaos.dll", "SaveRescue.dll", "ModSaves.dll"):
        (payload / name).write_bytes(b"own")
    (top / "_internal" / "scripts").mkdir()
    (top / "_internal" / "scripts" / "a.py").write_text("import json", encoding="utf-8")
    (top / "LostChapters.exe").write_bytes(b"\x04json")
    for name in check_package.NEEDED_NOTICES:
        path = top / "notices" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("notice", encoding="utf-8")
    (top / check_package.OWN_LICENCE).write_text("licence", encoding="utf-8")
    assert check_package.problems(top) == []
    return top


@pytest.mark.parametrize(
    ("name", "data", "problem"),
    [
        ("_internal/fmod.dll", b"x", "must not be shipped"),
        ("_internal/scripts/tests/b.py", b"", "not on the list"),
        ("_internal/scripts/a.py", b"import urllib.request", "can go online"),
        ("_internal/payload/more.dll", b"x", "not expected"),
        ("_internal/payload/loader/winhttp.dll", b"x", "not what its list says"),
        ("_internal/x.dat", b"12" + check_package.ROM_LOGO, "Game Boy Advance ROM"),
        ("_internal/game.gba", b"x", "looks like a ROM"),
        ("_internal/x.dat", b"UnityFS\x00abc", "bundle of a Unity game"),
        ("_internal/logo.png", b"x", "picture"),
        ("_internal/x.dll", rb"D:\Personal\X\a.pdb", "path of the machine"),
        ("LostChapters.exe", b"\x0eurllib.request", "can go online"),
        ("_internal/x.dat", b"a file of the game" * 9, "is the game's"),
    ],
)
def test_the_package_is_refused_with(
    package: Path, tmp_path: Path, name: str, data: bytes, problem: str
) -> None:
    game = tmp_path / "game"
    game.mkdir()
    (game / "a.bundle").write_bytes(b"a file of the game" * 9)
    path = package / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    found = check_package.problems(package, game)
    assert found
    assert all(name.removeprefix("_internal/") in f or "program" in f for f in found)
    assert any(problem in f for f in found)


@pytest.mark.parametrize("answers", [("another", ""), (None, " M src/a.cs")])
def test_mod_saves_is_built_only_from_its_released_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answers: tuple[str | None, str]
) -> None:
    said = iter((answers[0] or package_script.MOD_SAVES_COMMIT, answers[1]))
    monkeypatch.setattr(package_script, "git", lambda *_, **__: next(said))
    with pytest.raises(SystemExit, match="is not Mod Saves"):
        package_script.mod_saves(tmp_path, tmp_path, tmp_path)


@pytest.mark.parametrize(("version", "good"), [("0.2.0", True), ("0.1.0", False)])
def test_the_mod_saves_built_is_the_one_that_tells_the_player(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str, good: bool
) -> None:
    """0.1.0 could go on in the player's own saves without a word: it must not be packaged again."""
    released = "c14d0d8daa818d6079f8694b312161271b70768a"  # the public tag v0.2.0
    said = iter((released, ""))
    monkeypatch.setattr(package_script, "git", lambda *_, **__: next(said))
    monkeypatch.setattr(
        package_script,
        "plugin",
        lambda _project, name, payload, _work: (payload / name).write_bytes(
            f"MZ\0{version}+{released}\0".encode()
        ),
    )
    refused = pytest.raises(SystemExit, match="is not version 0.2.0")
    with contextlib.nullcontext() if good else refused:
        package_script.mod_saves(tmp_path, tmp_path, tmp_path)
    notices = (package_script.NOTICES / "README.txt").read_text("utf-8")
    assert f"Mod Saves {package_script.MOD_SAVES_VERSION} (" in notices


@pytest.mark.parametrize("name", ["PATH", "Path"])
def test_the_packager_looks_for_dlls_in_windows_own_folders_and_uvs_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """Another program's folder on PATH once put its own MSVCP140.dll into the package."""
    windows, uv = tmp_path / "Windows", tmp_path / "uv" / "uv.exe"
    ran: list[dict[str, str]] = []
    before = {"SYSTEMROOT": str(windows), name: str(tmp_path / "other"), "KEPT": "1"}
    monkeypatch.setattr(
        package_script, "os", SimpleNamespace(environ=before, pathsep=";")
    )
    monkeypatch.setattr(package_script.shutil, "which", lambda _: str(uv))
    monkeypatch.setattr(
        package_script.subprocess, "run", lambda *_, env, **__: ran.append(env)
    )
    package_script.python("-m", "PyInstaller")
    (env,) = ran
    paths = [v for k, v in env.items() if k.upper() == "PATH"]
    assert [p.split(";") for p in paths] == [
        [str(windows / "System32"), str(windows), str(uv.parent)]
    ]
    assert env["KEPT"] == "1"


def test_the_package_needs_its_notices(package: Path) -> None:
    (package / "notices" / "BepInEx-LICENSE.txt").unlink()
    (package / check_package.OWN_LICENCE).unlink()
    assert check_package.problems(package) == [
        "notices/BepInEx-LICENSE.txt: missing",
        "LICENSE.txt: missing",
    ]
