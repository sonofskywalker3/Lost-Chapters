"""Soul of Chaos in the languages of its ROM: tracing the build's lines to their ROM index, giving
them in each language, and the comparison run on every build.
Synthetic text only (no ROM, no game)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import soc_build
import soc_languages as sl
import soc_languages_check as check
import soc_languages_original as original
import soc_languages_words as words
import soc_pages
import soc_speakers

R = sl.Ref
US = {
    R("dialogue", 1): "This is the\nold wine cellar.\n\nOnce you could walk in.",
    R("dialogue", 2): "You now hold the %0!",
    R("dialogue", 3): "There, you see me.",
    R("dialogue", 4): "There, you see me.",
    R("dialogue", 5): "I count %2d over here\nand %2d over there.",
    R("dialogue", 6): "For %1 gil you get %2.",
    R("items", 0, "name"): "{8750}Arm Parts",
    R("monsters", 7): "Echidna",
    R("dialogue", 0xF0): "%0 lay hidden in\nhere!",
    R("chest_gil", 0): " gil",
    R("dialogue", 0xF2): "Not a thing in it.",
}
DE = {
    R("dialogue", 1): "Dort war der Wein-\nkeller einst.\nRosetta-\nStein.",
    R("dialogue", 2): "%0 liegt nun hier.",
    R("dialogue", 3): "Ach, da bin ich.",
    R("dialogue", 4): "Mist, da bin ich.",
    R("dialogue", 5): "%d rechts und\n%d links.",
    R("dialogue", 6): "%2 kostet %1 Gil.",
    R("items", 0, "name"): "{8750}Roboterarme",
    R("monsters", 7): "Echidna",
    R("dialogue", 0xF0): "%0 lag darin!",
    R("chest_gil", 0): " Gil",
    R("dialogue", 0xF2): "Nichts liegt darin.",
}
JA = {
    **DE,
    R("dialogue", 1): "「あれが、\n　すいしゃ。\n\n　もうない」",
    R("monsters", 7): "エキドナ",
    R("dialogue", 0xF0): "なべのそこに\n「%0」がいたよ！！",
    R("chest_gil", 0): "ギル",
}
LINES = {
    "MSG_SOC_EV_2328_0": "This is the old wine cellar.<P>\\nOnce you could walk in.",
    "MSG_SOC_EV_2370_K0_2": "You now hold the Arm Parts!",
    "MSG_SOC_EV_23C1_N01_P0_1": "There, you see me.",
    "MSG_SOC_BEAVER_T_AGAIN": "I count %d over here and %d over there.",
    "MSG_SOC_EV_2400_0": "For %1 gil you get %2.",
    "MSG_SOC_MON_NAME_007": "Echidna",
    "MSG_SOC_KEY_NAME_18": "<IC_IOBJ>Arm Parts",
    "MSG_MAP_NAME_SOC_M916": "B7",
    "MSG_SOC_CHEST_GIL": "(NUM) gil lay hidden in here!",
    "MSG_SOC_EV_2422_LOCK": "This one stays shut.",
    # the chest's "empty" line is Dawn of Souls' 0xF2, not FF1 PR's MSG_OTHER_14
    "MSG_SOC_CHEST_EMPTY": "Not a thing in it.",
}
PR_EN = {"MSG_CHS_04": "This one stays shut."}
PR_DE = {"MSG_CHS_04": "Diese Tür bleibt zu."}
HINTS = {
    "MSG_SOC_EV_23C1_N01_P0_1": {4}
}  # Toy Town's table names the child's line: id 4


def traced() -> sl.Traced:
    return sl.trace(LINES, US, PR_EN, HINTS)


def test_an_mp_item_says_what_it_does_with_spell_charges():
    key = "MSG_SOC_ITEM_INF_32"
    lines = {key: "The old words.", "MSG_SOC_ITEM_INF_36": "Raises HP."}
    for lang in ("en", "de", "fr", "it", "es", "ja"):
        built = words.true_here(lines, lang)
        assert built == {**lines, key: words.TRUE_HERE[key][lang]}
        none = sl.Traced(
            refs={}, composed={}, pr_keys={}, mod_own={}, same={}, missing=[]
        )
        for text, wrong in ((built, 0), (lines, 1)):
            only = {key: text[key]}
            report = check.compare_language(only, only, none, {}, {}, lang)
            assert len(report.different) == wrong


def test_each_line_is_traced_to_its_rom_source() -> None:
    t = traced()
    assert t.refs["MSG_SOC_EV_23C1_N01_P0_1"] == [
        R("dialogue", 4)
    ]  # narrowed by its table
    assert t.composed["MSG_SOC_EV_2370_K0_2"] == (
        R("dialogue", 2),
        R("items", 0, "name"),
    )
    assert t.pr_keys == {"MSG_SOC_EV_2422_LOCK": "MSG_CHS_04"}
    assert t.composed["MSG_SOC_CHEST_GIL"] == (R("dialogue", 0xF0), R("chest_gil", 0))
    assert t.refs["MSG_SOC_CHEST_EMPTY"] == [R("dialogue", 0xF2)]
    assert set(t.mod_own) == {"MSG_MAP_NAME_SOC_M916"}
    assert t.missing == {}


def test_german_lines_take_the_rom_text_shaped_as_the_build_shaped_the_english() -> (
    None
):
    out = sl.render(LINES, traced(), US, DE, PR_DE, "de")
    assert out.untold == [] and out.ambiguous == []
    assert (
        out.lines["MSG_SOC_EV_2328_0"]
        == "Dort war der Weinkeller einst. Rosetta-Stein."
    )
    assert out.lines["MSG_SOC_EV_2370_K0_2"] == "Roboterarme liegt nun hier."
    assert out.lines["MSG_SOC_EV_23C1_N01_P0_1"] == "Mist, da bin ich."
    assert out.lines["MSG_SOC_BEAVER_T_AGAIN"] == "%d rechts und %d links."
    assert (
        out.lines["MSG_SOC_EV_2400_0"] == "%2 kostet %1 Gil."
    )  # numbered fields by number
    assert out.lines["MSG_SOC_KEY_NAME_18"] == "<IC_IOBJ>Roboterarme"
    assert out.lines["MSG_MAP_NAME_SOC_M916"] == "7. UG"
    assert out.lines["MSG_SOC_CHEST_GIL"] == "(NUM) Gil lag darin!"
    assert out.lines["MSG_SOC_EV_2422_LOCK"] == "Diese Tür bleibt zu."


def test_japanese_keeps_the_rom_line_breaks_as_ff1_pr_japanese_does() -> None:
    out = sl.render(LINES, traced(), US, JA, {}, "ja")
    assert (
        out.lines["MSG_SOC_EV_2328_0"] == "「あれが、\\n　すいしゃ。<P>\\n　もうない」"
    )
    assert out.lines["MSG_SOC_MON_NAME_007"] == "エキドナ"
    assert out.lines["MSG_MAP_NAME_SOC_M916"] == "Ｂ７Ｆ"
    assert out.lines["MSG_SOC_CHEST_GIL"] == "なべのそこに\\n「(NUM)ギル」がいたよ！！"


@pytest.mark.parametrize(
    ("lang", "floor", "entrance"),
    [
        ("en", "B5 (Safe)", "Safe"),
        ("de", "5. UG (sicher)", "Sicher"),
        ("fr", "5e sous-sol (sûr)", "Zone sûre"),
        ("it", "Piano -5 (sicuro)", "Zona sicura"),
        ("es", "S5 (seguro)", "Zona segura"),
        ("ja", "Ｂ５Ｆ（安全）", "安全"),
    ],
)
def test_a_safe_maps_name_is_marked_in_each_language(
    lang: str, floor: str, entrance: str
) -> None:
    assert sl.words.wording("B5 (Safe)", lang) == floor
    assert sl.words.wording("Safe", lang) == entrance


def test_a_line_the_language_rom_lacks_is_reported_or_takes_its_listed_wording(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lacking = {r: s for r, s in DE.items() if r != R("dialogue", 4)}
    out = sl.render(LINES, traced(), US, lacking, PR_DE, "de")
    assert out.untold == ["MSG_SOC_EV_23C1_N01_P0_1"]
    monkeypatch.setitem(sl.words.ROM_GAPS, ("de", "dialogue", 4), "Da bist du!")
    out = sl.render(LINES, traced(), US, lacking, PR_DE, "de")
    assert out.lines["MSG_SOC_EV_23C1_N01_P0_1"] == "Da bist du!" and out.untold == []


def test_two_sources_that_read_differently_are_reported() -> None:
    out = sl.render(LINES, sl.trace(LINES, US, PR_EN, {}), US, DE, PR_DE, "de")
    assert out.ambiguous == ["MSG_SOC_EV_23C1_N01_P0_1"]


def test_msgset_keys_are_narrowed_by_the_extractors_table_ids(tmp_path: Path) -> None:
    ids = {
        "unknown_85": [10, 11],
        "unknown_92": [20],
        "unknown_a5": [[0, 1, 2, 3, 4, 5]],
    }
    (tmp_path / sl.MSGSET_IDS).parent.mkdir(parents=True)
    (tmp_path / sl.MSGSET_IDS).write_text(json.dumps(ids), encoding="utf-8")
    assert sl.event_hints(tmp_path, "MSG_SOC_EV_23C1_N01_P0_1") == {3, 4, 5}
    assert sl.event_hints(tmp_path, "MSG_SOC_EV_2346_N01_1") == {11, 20}


def _report(built: dict[str, str]) -> check.Report:
    return check.compare_language(LINES, built, traced(), DE, PR_DE, "de")


def test_the_comparison_passes_the_build_and_reports_a_planted_fault() -> None:
    good = sl.render(LINES, traced(), US, DE, PR_DE, "de").lines
    report = _report(good)
    assert report.ok and report.equal == 10
    assert [k for k, _ in report.wording] == ["MSG_MAP_NAME_SOC_M916"]
    planted = {**good, "MSG_SOC_EV_2370_K0_2": "Roboterbeine erhalten."}
    del planted["MSG_SOC_MON_NAME_007"]
    bad = _report(planted)
    assert bad.missing == ["MSG_SOC_MON_NAME_007"]
    assert [d[0] for d in bad.different] == ["MSG_SOC_EV_2370_K0_2"]


def test_the_comparison_refuses_printf_fields_in_another_order() -> None:
    good = sl.render(LINES, traced(), US, DE, PR_DE, "de").lines
    swapped = {**good, "MSG_SOC_BEAVER_T_AGAIN": "%s rechts und %d links."}
    assert [d[0] for d in _report(swapped).different] == ["MSG_SOC_BEAVER_T_AGAIN"]


def test_a_japanese_roms_lines_are_traced_and_checked_in_japanese() -> None:
    """The build makes the ROM's lines in Japanese, laid out as English; the mod's own and FF1 PR's
    are still its English ones."""
    lines = {
        "MSG_SOC_EV_2328_0": "「あれが、 すいしゃ。<P>\\nもうない」",
        "MSG_SOC_KEY_NAME_18": "<IC_IOBJ>Roboterarme",
        "MSG_MAP_NAME_SOC_M916": "B7 (Safe)",
        "MSG_SOC_CHEST_GIL": "なべのそこに 「(NUM)ギル」がいたよ！！",
        "MSG_SOC_EV_2422_LOCK": "This one stays shut.",
    }
    pr_ja = {"MSG_CHS_04": "あかないとびら。"}
    t = sl.trace(lines, JA, PR_EN, {}, "ja")
    assert t.missing == {} and t.mod_own == {"MSG_MAP_NAME_SOC_M916": "B7 (Safe)"}
    built = sl.render(lines, t, JA, JA, pr_ja, "ja").lines
    assert built["MSG_SOC_EV_2328_0"] == "「あれが、\\n　すいしゃ。<P>\\n　もうない」"
    assert built["MSG_MAP_NAME_SOC_M916"] == "Ｂ７Ｆ（安全）"
    assert built["MSG_SOC_EV_2422_LOCK"] == "あかないとびら。"
    # a built file is Japanese throughout, and is its own source
    again = sl.trace(built, JA, pr_ja, {}, "ja", "ja")
    assert again.mod_own == t.mod_own and again.pr_keys == t.pr_keys
    report = check.compare_language(built, built, again, JA, pr_ja, "ja")
    assert report.ok and report.equal == 4
    left = {**built, "MSG_MAP_NAME_SOC_M916": "B7 (Safe)"}
    assert not check.compare_language(built, left, again, JA, pr_ja, "ja").ok


@pytest.mark.parametrize(
    "folder", ["message_xbox/{}/MessageXbox", "message/{}/Message"]
)
def test_the_games_own_lines_are_read_from_the_text_group_it_has(
    tmp_path: Path, folder: str
) -> None:
    texts = tmp_path / folder.format("Assets/GameAssets/Serial/Data")
    texts.mkdir(parents=True)
    (texts / "system_de.txt").write_text("MSG_A\tJa\n", encoding="utf-8")
    (texts / "story_mes_de.txt").write_text("MSG_B\tNein\n", encoding="utf-8")
    assert sl.pr_lines(tmp_path, "de") == {"MSG_A": "Ja", "MSG_B": "Nein"}


class FakeLanguages:
    source = "ja"

    def render(self, lines: dict[str, str]) -> dict[str, dict[str, str]]:
        return {
            "de": {k: v.upper() for k, v in lines.items()},
            "ja": {k: f"「{v}」" for k, v in lines.items()},
        }


@pytest.mark.parametrize(
    ("lang", "line", "name", "words"),
    [
        ("en", "????: Who is that...", "????", "Who is that..."),
        (
            "en",
            "Dark Bahamut: These remain:\\n%s: %d",
            "Dark Bahamut",
            "These remain:\\n%s: %d",
        ),
        ("en", "You found: nothing", "You found", "nothing"),
        (
            "en",
            "Nobody says this.<P>\\nWarning: it is a wall",
            "",
            "Nobody says this.<P>\\nWarning: it is a wall",
        ),
        ("fr", "Thule : Le bateau", "Thule", "Le bateau"),
        ("ja", "？？？「侵入者…」", "？？？", "侵入者…"),
        (
            "ja",
            "？？？「あ「い」\\n　う　え<P>\\n　お」",
            "？？？",
            "あ「い」\\nう　え<P>\\nお",
        ),
        ("ja", "「あ\\n　い」", "", "「あ\\n　い」"),
        ("ja", "「侵入者…」", "", "「侵入者…」"),
    ],
)
def test_a_speakers_name_is_parted_from_the_words_and_put_back(
    lang: str, line: str, name: str, words: str
) -> None:
    assert soc_speakers.parted(line, lang) == (name, words)
    assert soc_speakers.joined(name, words, lang) == line


def test_a_speakers_name_goes_on_the_plate_in_every_language(tmp_path: Path) -> None:
    """Under the line's key in story_cha; a line that is no dialogue keeps its colon."""
    (tmp_path / "export" / "message_xbox").mkdir(parents=True)
    mod = soc_build.ModWriter(tmp_path / "mod")
    soc_build.add_text(
        mod,
        tmp_path / "export",
        {"MSG_SOC_BOSS_00_0": "????: Come", "MSG_SOC_ITEM_INF_1": "Spell: Haste"},
    )
    mod.finish()
    folder = next((tmp_path / "mod").rglob("system_en.txt")).parent
    for lang in ("en", "ko"):
        said = (folder / f"system_{lang}.txt").read_text(encoding="utf-8")
        assert said == "MSG_SOC_BOSS_00_0\tCome\nMSG_SOC_ITEM_INF_1\tSpell: Haste\n"
        plates = (folder / f"story_cha_{lang}.txt").read_text(encoding="utf-8")
        assert plates == "MSG_SOC_BOSS_00_0\t????\n"


def test_the_build_writes_each_language_of_the_rom_and_its_first_in_the_others(
    tmp_path: Path,
) -> None:
    export = tmp_path / "export"
    (export / "message_xbox").mkdir(parents=True)
    mod = soc_build.ModWriter(tmp_path / "mod")
    mod.languages = FakeLanguages()
    soc_build.add_text(mod, export, {"MSG_A": "Hello"})
    mod.finish()
    folder = (
        tmp_path / "mod" / "message_xbox" / "Assets/GameAssets/Serial/Data/MessageXbox"
    )
    assert (folder / "system_de.txt").read_text(encoding="utf-8") == "MSG_A\tHELLO\n"
    assert (folder / "system_ko.txt").read_text(
        encoding="utf-8"
    ) == "MSG_A\t「Hello」\n"
    assert (folder / "system_en.txt").read_text(
        encoding="utf-8"
    ) == "MSG_A\t「Hello」\n"


def test_a_build_without_text_files_does_not_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(check, "rom_languages", lambda _gba: ("ja",))
    monkeypatch.setattr(check.sl, "load", lambda _gba, _lang: {})
    monkeypatch.setattr(check.sl, "strings", lambda _table: {})
    monkeypatch.setattr(check.sl, "pr_lines", lambda _export, _lang: {})
    assert not check.compare(tmp_path, tmp_path, tmp_path)["ja"].ok


@pytest.mark.parametrize(
    ("lang", "rom", "built"),
    [
        # three rows to a box, whatever the sentence does; blank rows only fill it up
        (
            "en",
            "A one\nb two\nc.\nD four\ne.\n\nF.",
            ["A one b two c.", "D four e.", "F."],
        ),
        # a word the ROM cuts at a row's end stands whole where it began, also between two boxes
        (
            "de",
            "Ein Keller-\nmeister und\nseine Meer-\nkatze sind\nda.",
            ["Ein Kellermeister und seine Meerkatze", "sind da."],
        ),
        # a German compound keeps its hyphen; elsewhere a capital after it is a speech breaking off
        ("de", "Der Rosetta-\nStein.", ["Der Rosetta-Stein."]),
        ("it", "Eccovi, Bim-\nBum! Voi?", ["Eccovi, Bim- Bum! Voi?"]),
        ("en", "It went swish-\nswosh!", ["It went swish-swosh!"]),
        # each row of a list is an entry
        ("fr", "Il reste:\n%s\n%s", ["Il reste:\\n%s\\n%s"]),
        ("en", "Wait -\nno.", ["Wait - no."]),
        ("en", "Wait-\n\n\nNow.", ["Wait-", "Now."]),
        # the blanks inside a row are the ROM's; those at its ends only end it
        ("es", "Son  %1 guiles, \n ¿no?", ["Son  %1 guiles, ¿no?"]),
        ("es", "Son  %1.", ["Son  %1."]),
        ("ja", "「あ\n　い\n　う\n　え」", ["「あ\\n　い\\n　う", "　え」"]),
    ],
)
def test_a_window_is_a_box_of_the_original(
    lang: str, rom: str, built: list[str]
) -> None:
    line = soc_pages.PAGE_BREAK.join(built)
    assert soc_pages.windows(rom, lang, keep_lists=True) == line
    assert check.box_faults(line, rom, lang) is None


@pytest.mark.parametrize(
    ("lang", "rom", "built"),
    [
        ("en", "A.\nB.\nC.\nD.", "A. B. C. D."),
        ("en", "A.\nB.\nC.\nD.", "A. B.<P>\\nC. D."),
        ("de", "Ein\nalter\nWein-\nkeller war", "Ein alter Weinkeller war<P>\\n"),
        ("ja", "あ\nい", "あ い"),
        ("it", "Eccovi, Bim-\nBum! Voi?", "Eccovi, Bim-Bum! Voi?"),
        ("de", "Der Keller-\nmeister.", "Der Keller-meister."),
        ("de", "Der Keller-\nmeister.", "Der Keller- meister."),
        ("en", "A one\nb two.", "A one\\nb two."),
        ("en", "A one\nb two.", "A one  b two."),
        ("es", "Son  %1.\n¿No?", "Son %1. ¿No?"),
        ("fr", "Il reste:\n%s\n%s", "Il reste:\\n%s %s"),
        ("fr", "Il reste:\n%s\n%s", "Il reste: %s\\n%s"),
    ],
)
def test_a_window_that_breaks_elsewhere_is_found(
    lang: str, rom: str, built: str
) -> None:
    assert check.box_faults(built, rom, lang) is not None


def test_a_fault_in_the_builds_own_joining_is_no_part_of_what_is_expected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The comparison shapes the ROM's line itself: with the build's shaping broken it still says so."""
    monkeypatch.setattr(
        soc_pages, "mend_words", lambda rows, _lang: ["".join(rows).replace("-", "")]
    )
    built = sl.render(LINES, traced(), US, DE, PR_DE, "de").lines
    report = _report(built)
    assert "MSG_SOC_EV_2328_0" in [k for k, *_ in report.different + report.paged]


def test_a_name_without_its_icon_fails_the_comparison() -> None:
    good = sl.render(LINES, traced(), US, DE, PR_DE, "de").lines
    bare = {**good, "MSG_SOC_KEY_NAME_18": "Roboterarme"}
    assert [d[0] for d in _report(bare).different] == ["MSG_SOC_KEY_NAME_18"]


def test_an_icon_wrong_in_every_language_is_found() -> None:
    """The first language's own line is compared with the ROM's icon, not only the others with it."""
    assert original.icon_fault("MSG_SOC_WEAPON_NAME_48", "<IC_SRD>A", "{8740}A") is None
    assert original.icon_fault("MSG_SOC_WEAPON_NAME_48", "<IC_AX>A", "{8740}A")
    assert original.icon_fault("MSG_SOC_KEY_NAME_18", "<IC_BAG>A", "A")
    assert original.icon_fault("MSG_SOC_EV_2328_0", "A", "A") is None


def test_of_two_strings_with_the_same_words_the_one_with_the_lines_boxes_counts() -> (
    None
):
    rom = {R("dialogue", 1): "A one\n\n\nb two.", R("dialogue", 2): "A one\nb two."}
    both = sl.Traced(refs={"K": list(rom)})
    line = {"K": "A one b two."}
    assert check.compare_language(line, line, both, rom, {}, "en").ok
    line = {"K": "A<P>\\none b two."}
    assert not check.compare_language(line, line, both, rom, {}, "en").ok


def test_an_extract_that_does_not_say_what_the_rom_says_is_reported() -> None:
    old = {**JA, R("items", 0, "name"): "うでのパーツ"}
    assert original.stale({"ja": JA}, {"ja": JA}) == []
    assert original.stale({"ja": old}, {"ja": JA}) == [
        ("extract ja items 0 name", "うでのパーツ", "{8750}Roboterarme")
    ]


def test_a_wrongly_paged_line_fails_the_comparison() -> None:
    built = sl.render(LINES, traced(), US, DE, PR_DE, "de").lines
    built["MSG_SOC_EV_2328_0"] = "Dort war der Weinkeller<P>\\neinst. Rosetta-Stein."
    report = check.compare_language(LINES, built, traced(), DE, PR_DE, "de")
    assert [key for key, _ in report.paged] == ["MSG_SOC_EV_2328_0"]
    assert report.different == [] and not report.ok
