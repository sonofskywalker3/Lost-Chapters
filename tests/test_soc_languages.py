"""Soul of Chaos in other languages: tracing the build's English lines to their ROM index, giving
them in each language, the comparison run on every build, and the installer's language step.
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
import soc_languages_setup as setup

R = sl.Ref
US = {
    R("dialogue", 1): "This is the\nold wine cellar.\n\n\nOnce you could walk in.",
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
    R("dialogue", 1): "Dort war der Wein-\nkeller einst.\nGarten-\nZwerg.",
    R("dialogue", 2): "%0 liegt nun hier.",
    R("dialogue", 3): "Ach, da bin ich.",
    R("dialogue", 4): "Mist, da bin ich.",
    R("dialogue", 5): "%d rechts und\n%d links.",
    R("dialogue", 6): "%2 kostet %1 Gil.",
    R("items", 0, "name"): "{8750}Schubkarre",
    R("monsters", 7): "Katze",
    R("dialogue", 0xF0): "%0 lag darin!",
    R("chest_gil", 0): " Gil",
    R("dialogue", 0xF2): "Nichts liegt darin.",
}
JA = {
    **DE,
    R("dialogue", 1): "「あれが、\n　すいしゃ。\n\n\n　もうない」",
    R("monsters", 7): "こねこ",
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
    # C82: the chest's "empty" line is Dawn of Souls' 0xF2, not FF1 PR's MSG_OTHER_14
    "MSG_SOC_CHEST_EMPTY": "Not a thing in it.",
}
PR_EN = {"MSG_CHS_04": "This one stays shut."}
PR_DE = {"MSG_CHS_04": "Diese Tür bleibt zu."}
HINTS = {
    "MSG_SOC_EV_23C1_N01_P0_1": {4}
}  # Toy Town's table names the child's line: id 4


def traced() -> sl.Traced:
    return sl.trace(LINES, US, PR_EN, HINTS)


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
    assert out.english == [] and out.ambiguous == []
    assert (
        out.lines["MSG_SOC_EV_2328_0"] == "Dort war der Weinkeller einst. Garten-Zwerg."
    )
    assert out.lines["MSG_SOC_EV_2370_K0_2"] == "Schubkarre liegt nun hier."
    assert out.lines["MSG_SOC_EV_23C1_N01_P0_1"] == "Mist, da bin ich."
    assert out.lines["MSG_SOC_BEAVER_T_AGAIN"] == "%d rechts und %d links."
    assert (
        out.lines["MSG_SOC_EV_2400_0"] == "%2 kostet %1 Gil."
    )  # numbered fields by number
    assert out.lines["MSG_SOC_KEY_NAME_18"] == "<IC_IOBJ>Schubkarre"
    assert out.lines["MSG_MAP_NAME_SOC_M916"] == "7. UG"
    assert out.lines["MSG_SOC_CHEST_GIL"] == "(NUM) Gil lag darin!"
    assert out.lines["MSG_SOC_EV_2422_LOCK"] == "Diese Tür bleibt zu."


def test_japanese_keeps_the_rom_line_breaks_as_ff1_pr_japanese_does() -> None:
    out = sl.render(LINES, traced(), US, JA, {}, "ja")
    assert (
        out.lines["MSG_SOC_EV_2328_0"] == "「あれが、\\n　すいしゃ。<P>\\n　もうない」"
    )
    assert out.lines["MSG_SOC_MON_NAME_007"] == "こねこ"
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


def test_a_line_the_language_rom_lacks_stays_english_or_takes_its_listed_wording(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lacking = {r: s for r, s in DE.items() if r != R("dialogue", 4)}
    out = sl.render(LINES, traced(), US, lacking, PR_DE, "de")
    assert out.english == ["MSG_SOC_EV_23C1_N01_P0_1"]
    monkeypatch.setitem(sl.words.ROM_GAPS, ("de", "dialogue", 4), "Da bist du!")
    out = sl.render(LINES, traced(), US, lacking, PR_DE, "de")
    assert out.lines["MSG_SOC_EV_23C1_N01_P0_1"] == "Da bist du!" and out.english == []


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


def test_the_language_choice_names_the_rom_each_language_needs(tmp_path: Path) -> None:
    assert setup.parse_choice("all") == ("de", "fr", "it", "es", "ja")
    assert setup.parse_choice("FR, ja,fr") == ("fr", "ja")
    with pytest.raises(setup.LanguageError, match="no Dawn of Souls ROM has ko"):
        setup.parse_choice("de,ko")
    eu = tmp_path / "eu.gba"
    eu.write_bytes(b"not a rom")
    problems = setup.missing_roms(("de", "ja"), {setup.EU: eu, setup.JP: None})
    assert (
        len(problems) == 1 and "--jp-rom" in problems[0] and "Japanese" in problems[0]
    )
    # an extraction from before the languages (no en.json, no msgset ids): refused first
    with pytest.raises(setup.LanguageError, match="extract the USA ROM again"):
        setup.prepare(("de",), {setup.EU: eu}, tmp_path)
    for need in setup.EXTRACT_NEEDS:
        (tmp_path / need).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / need).write_text("{}")
    with pytest.raises(setup.LanguageError, match="Dawn of Souls \\(Europe\\)"):
        setup.prepare(("de",), {setup.EU: eu}, tmp_path)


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
    def render(self, lines: dict[str, str]) -> dict[str, dict[str, str]]:
        return {"de": {k: v.upper() for k, v in lines.items()}}


def test_the_build_writes_each_chosen_language_and_english_in_the_others(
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
    assert (folder / "system_ko.txt").read_text(encoding="utf-8") == "MSG_A\tHello\n"
    assert (folder / "system_en.txt").read_text(encoding="utf-8") == "MSG_A\tHello\n"
