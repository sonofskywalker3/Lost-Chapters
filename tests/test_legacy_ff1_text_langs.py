"""Dawn of Souls text in other languages (legacy.ff1.text_langs): synthetic images, plus the real
European and Japanese ROMs when present (the proof of each table address)."""

from __future__ import annotations

import hashlib
import json
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from legacy.common.binary import GBA_ROM_BASE, Rom
from legacy.common.errors import UnsupportedRomError
from legacy.ff1 import text_langs as tl

ROOT = Path(__file__).resolve().parent.parent
GIT_FILE_PREFIX = "gitdir:"


def roms_dir() -> Path:
    """experiments/roms of this checkout, or of the main checkout when this is a git worktree
    (a worktree has no experiments/ of its own: it is local-only)."""
    git = ROOT / ".git"
    if git.is_file() and not (ROOT / "experiments" / "roms").is_dir():
        gitdir = Path(
            git.read_text(encoding="utf-8").removeprefix(GIT_FILE_PREFIX).strip()
        )
        return (
            gitdir.parents[2] / "experiments" / "roms"
        )  # <main>/.git/worktrees/<name>
    return ROOT / "experiments" / "roms"


ROMS = roms_dir()
EU_ROM = ROMS / "Final Fantasy I & II - Dawn of Souls (Europe) (En,Fr,De,Es,It).gba"
JP_ROM = ROMS / "Final Fantasy I, II Advance (Japan) (Rev 1).gba"
US_ROM = ROMS / "Final Fantasy I & II - Dawn of Souls (USA).gba"
SIZE = 0x4000
DIALOGUE_AT = 0x100
TABLE_AT = 0x2000
FREE = 0x2400


class Image:
    def __init__(self) -> None:
        self.data = bytearray(SIZE)
        self.free = FREE

    def pointer(self, at: int, target: int) -> None:
        self.data[at : at + 4] = struct.pack("<I", GBA_ROM_BASE + target)

    def store(self, raw: bytes) -> int:
        at = self.free
        self.data[at : at + len(raw)] = raw
        self.free += (len(raw) + 4) & ~3
        return at


def layout(encoding: str, languages: tuple[str, ...]) -> tl.RomText:
    return tl.RomText(
        "test",
        encoding,
        languages,
        tuple(DIALOGUE_AT + 0x1400 * 0 for _ in languages),
        {"monsters": tl.Table(TABLE_AT, 2, 4, tl.NAME)},
    )


def test_european_text_reads_accents_from_kana_codes_and_keeps_icons() -> None:
    image = Image()
    # "{874F}Grüße ¡sí!": icon, ü = 0x834F, ß = 0x82B9, ¡ = 0x82A1, í = 0x8344
    raw = b"\x87\x4fGr\x83\x4f\x82\xb9e \x82\xa1s\x83\x44!\x00"
    at = image.store(raw)
    assert tl.decode(Rom(bytes(image.data)), at, "eu") == "{874F}Grüße ¡sí!"


def test_japanese_text_keeps_full_width_letters() -> None:
    image = Image()
    at = image.store("ＨＰ　ゆきだるま\n".encode("shift_jis") + b"\x00")
    assert tl.decode(Rom(bytes(image.data)), at, "jp") == "ＨＰ　ゆきだるま\n"
    assert tl.decode(Rom(bytes(image.data)), at, "us") == "HP ゆきだるま\n"


def test_a_european_record_points_at_one_string_per_language() -> None:
    image = Image()
    names = [image.store(n.encode() + b"\x00") for n in ("Kitten", "Gatito")]
    block = image.store(b"\x00" * 8)
    for i, at in enumerate(names):
        image.pointer(block + 4 * i, at)
    image.pointer(TABLE_AT, block)  # record 1 has no pointer: no string
    image.pointer(DIALOGUE_AT, image.store(b"Hi\x00"))
    rom = Rom(bytes(image.data))
    eu = layout("eu", ("en", "es"))
    assert tl.read_language(rom, eu, 1)["monsters"] == ["Gatito", None]
    assert tl.read_language(rom, eu, 0)["dialogue"][:2] == ["Hi", None]


def test_an_unknown_dump_is_refused() -> None:
    with pytest.raises(UnsupportedRomError):
        tl.rom_text("0" * 40)


def test_write_languages_writes_only_the_languages_ff1_pr_takes_from_that_dump(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    image = Image()
    image.pointer(TABLE_AT, image.store("こねこ".encode("shift_jis") + b"\x00"))
    data = bytes(image.data)
    sha1 = hashlib.sha1(data).hexdigest()
    jp = tl.RomText(
        "ff12_gba_jp", "jp", ("ja",), (DIALOGUE_AT,), layout("jp", ("ja",)).tables
    )
    monkeypatch.setitem(tl.ROMS, sha1, jp)
    counts = tl.write_languages(data, sha1, tmp_path)
    written = json.loads(
        (tmp_path / tl.LANG_DIR / "ja.json").read_text(encoding="utf-8")
    )
    assert counts == {"text_ja": 1}
    assert written["monsters"] == ["こねこ", None]


def _sum(line: str) -> str:
    """A line's checksum: the game's words are not repeated here."""
    return hashlib.sha1(line.encode("utf-8")).hexdigest()[:12]


def _read(path: Path) -> dict[str, dict]:
    data = path.read_bytes()
    return tl.read_all(data, hashlib.sha1(data).hexdigest())


@pytest.mark.skipif(
    not (EU_ROM.exists() and JP_ROM.exists() and US_ROM.exists()),
    reason="ROMs not present",
)
@pytest.mark.rom
def test_real_tables_hold_the_usa_lines_at_the_same_index() -> None:
    """The proof of each address: known lines at the USA ROM's index, same icons and fields."""
    us, eu, jp = _read(US_ROM)["en"], _read(EU_ROM), _read(JP_ROM)["ja"]
    line = 0x280  # what map 0x78's dwarf says
    firsts = [
        *(eu[c]["dialogue"][line] for c in ("de", "fr", "it", "es")),
        jp["dialogue"][line],
    ]
    names = [eu["fr"]["dungeons"][0], eu["fr"]["dungeons"][1], jp["dungeons"][3]]
    assert [_sum(s) for s in firsts + names] == [
        "6dd4b3737798",
        "5571ca76e30a",
        "599ff0d4dcd4",
        "b4b85c702c20",
        "18b999fae3af",
        "4b4c45853097",
        "236cbc773c28",
        "1432cd0d4cf8",
    ]
    assert eu["en"]["monsters"][128] == us["monsters"][128]
    assert _sum(us["monsters"][128]) == "311e04e0aef8"
    assert _sum(jp["monsters"][0]) == "b72bd3765b77"
    # the chest's gil word each chest routine appends to the amount (dialogue 0xF0's %0)
    assert us["chest_gil"] == [" gil"] and jp["chest_gil"] == ["ギル"]
    eu_gil = [eu[c]["chest_gil"][0] for c in ("en", "de", "fr", "it", "es")]
    assert eu_gil == [" gil", " Gil", " gil", " guil", " guiles"]
    # every item and spell keeps the USA record's menu icon in every language
    for lang in (eu["de"], eu["es"], jp):
        for table in ("items", "spells"):
            for mine, theirs in zip(lang[table], us[table], strict=True):
                assert (mine["name"] or "")[:6].startswith("{87") == (
                    theirs["name"] or ""
                )[:6].startswith("{87")
