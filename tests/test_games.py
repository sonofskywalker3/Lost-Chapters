from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import games

FF5 = next(s for s in games.SPECS if s.id == "ff5")
BUILD_ID = "20265087"


def _make_library(root: Path, installdir: str = "FINAL FANTASY V PR") -> Path:
    steamapps = root / "steamapps"
    install = steamapps / "common" / installdir
    install.mkdir(parents=True)
    (steamapps / f"appmanifest_{FF5.appid}.acf").write_text(
        f'"AppState"\n{{\n\t"appid"\t\t"{FF5.appid}"\n\t"buildid"\t\t"{BUILD_ID}"\n'
        f'\t"installdir"\t\t"{installdir}"\n}}\n',
        encoding="utf-8",
    )
    return install


def test_parse_library_paths_unescapes_backslashes() -> None:
    vdf = (
        '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"D:\\\\SteamLibrary"\n\t}\n}\n'
    )
    assert games.parse_library_paths(vdf) == [Path(r"D:\SteamLibrary")]


def test_status_reports_a_bare_install(tmp_path: Path) -> None:
    install = _make_library(tmp_path)
    bundles = install / "FINAL FANTASY V_Data" / games.BUNDLES_SUBPATH
    bundles.mkdir(parents=True)

    result = games.status(FF5, [tmp_path])

    assert result.install == str(install)
    assert result.build_id == BUILD_ID
    assert result.bundles_dir == str(bundles)
    assert (result.bepinex, result.interop, result.magicite_plugin) == (
        False,
        False,
        False,
    )
    assert result.magicite_mods == ()


def test_status_reports_a_modded_install(tmp_path: Path) -> None:
    install = _make_library(tmp_path)
    data = install / "FINAL FANTASY V_Data"
    (data / games.MAGICITE_SUBPATH / "MyMod").mkdir(parents=True)
    for rel in (
        games.BEPINEX_CORE_DLL,
        games.INTEROP_GAME_DLL,
        games.PLUGINS_SUBPATH / "Magicite.dll",
    ):
        target = install / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"")

    result = games.status(FF5, [tmp_path])

    assert (result.bepinex, result.interop, result.magicite_plugin) == (
        True,
        True,
        True,
    )
    assert result.magicite_mods == ("MyMod",)


def test_status_when_not_installed(tmp_path: Path) -> None:
    result = games.status(FF5, [tmp_path])
    assert result.installed is False
    assert result.install is None


def test_env_override_wins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setenv("FFPR_FF5_DIR", str(elsewhere))
    assert games.status(FF5, []).install == str(elsewhere)


def test_store_copies_are_found_where_the_drive_says(tmp_path: Path) -> None:
    drive = tmp_path / "drive"
    install = drive / "My Games" / FF5.title / "Content"
    (install / f"{FF5.title}_Data").mkdir(parents=True)
    root = b"RGBX\x01\0\0\0" + "My Games\0".encode("utf-16-le")
    (drive / games.GAMING_ROOT).write_bytes(root)
    (tmp_path / "empty").mkdir()

    folders = games.store_folders([tmp_path / "empty", drive])

    assert folders == [drive / "My Games"]
    assert games.status(FF5, [], folders).install == str(install)
