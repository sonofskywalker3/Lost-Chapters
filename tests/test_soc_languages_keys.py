"""Which text a built Soul of Chaos mod has to hold, and which thing has which key: the lines of the ROM's
events, the scripts that say them (soc_languages_keys, _events), and the whole comparison over a made-up mod. Synthetic text only (no ROM, no game)."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import soc_languages as sl
import soc_languages_check as check
import soc_languages_events as events
import soc_languages_keys as keys
import soc_languages_original as original
import soc_languages_words as words
from legacy.ff1 import layout

R = sl.Ref
SAID = (1, 2, 3)  # the lines of the event, in its order
BUILT_US = {
    R("dialogue", 1): "Come in.",
    R("dialogue", 2): "You now hold the %0!",
    R("dialogue", 3): "Farewell.",
    R("dialogue", 0xF0): "%0 lay here!",
    R("dialogue", 0xF1): "No room for %0.",
    R("dialogue", 0xF2): "Nothing.",
    R("chest_gil", 0): " gil",
    R("items", 0, "name"): "Arm",
    R("items", 0, "text"): "An arm.",
    R("items", 1, "name"): "Leg",
}
BUILT_DE = {ref: f"De {text}" for ref, text in BUILT_US.items()}
BUILT_DE[R("chest_gil", 0)] = " Gil"
EVENT_KEYS = [f"MSG_SOC_EV_2328_{n}" for n in range(3)]
SCRIPT = "sc_soc_ev_2328_7f.json"


class Built:
    """A made-up extract and a mod built from it without a fault: what it asks for, and its text."""

    def __init__(self) -> None:
        self.script = [*EVENT_KEYS]
        self.asked = ["MSG_SOC_KEY_NAME_00", "MSG_SOC_KEY_INF_00"]
        self.asked += ["MSG_MAP_NAME_SOC_M916", "MSG_MAP_NAME_SOC_M917"]
        self.text = {"en": self.lines(BUILT_US, "en"), "de": self.lines(BUILT_DE, "de")}
        self.described = "MSG_SOC_KEY_INF_00"
        self.more = ""  # at the end of every text file
        self.wired_wrong: list[tuple[str, str]] = []

    @staticmethod
    def lines(rom: dict[sl.Ref, str], lang: str) -> dict[str, str]:
        def said(n: int, field: str = "") -> str:
            return rom[R("dialogue", n)].replace("%0", field)

        arm = rom[R("items", 0, "name")]
        floors = {f"B{n:02d}": f"B{n}" for n in range(1, keys.MOST_FLOORS + 1)}
        floors |= {f"{k}_SAFE": f"{v} (Safe)" for k, v in floors.items()}
        floors |= {"M916": "B1", "M917": "B2 (Safe)"}
        return {
            **dict(zip(EVENT_KEYS, (said(1), said(2, arm), said(3)), strict=True)),
            "MSG_SOC_KEY_NAME_00": f"<IC_IOBJ>{arm}",
            "MSG_SOC_KEY_INF_00": rom[R("items", 0, "text")],
            "MSG_SOC_CHEST_ITEM": said(0xF0, "(ITEM_N)"),
            "MSG_SOC_CHEST_GIL": said(0xF0, f"(NUM){rom[R('chest_gil', 0)]}"),
            "MSG_SOC_CHEST_FULL": said(0xF1, "(ITEM_N)"),
            "MSG_SOC_CHEST_EMPTY": said(0xF2),
            **{
                f"MSG_MAP_NAME_SOC_{k}": words.wording(v, lang)
                for k, v in floors.items()
            },
        }

    def reports(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> dict[str, check.Report]:
        gba, mod = folder / "gba", folder / "mod"
        commands = [{"op": "load_text", "text": n, "at": n} for n in SAID]
        commands.insert(
            1, {"op": "give_item", "list": "event_items", "index": 0, "at": 9}
        )
        items = [{"type": "key_item", "id": 0}, {"type": "key_item", "id": 1}]
        dungeon = {
            "entrance_map": 0x78,
            "floors": 2,
            "boss_floors": [],
            "normal_maps": [0x88, 0x89],
        }
        files = {
            gba / "events" / "2328.json": {"commands": commands},
            gba / "event_items.json": {"event_items": items},
            gba / "dungeons.json": {"dungeons": [dungeon]},
            mod / SCRIPT: self.script,
            mod / "asked.json": self.asked,
        }
        for path, data in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data), encoding="utf-8")
        (mod / "map.csv").write_text("id,save_availability\n916,0\n917,1\n", "utf-8")
        row = f"20300,MSG_SOC_KEY_NAME_00,{self.described}"
        (mod / "content.csv").write_text(
            f"id,mes_id_name,mes_id_description\n{row}\n", "utf-8"
        )
        for lang in check.TEXT_LANGUAGES:
            lines = self.text.get(lang, self.text["en"])
            text = "".join(f"{k}\t{v}\n" for k, v in lines.items())
            (mod / f"system_{lang}.txt").write_text(text + self.more, encoding="utf-8")
        # which thing has which key: test_a_thing_with_anothers_key_is_named
        monkeypatch.setattr(check.wires, "faults", lambda *_: self.wired_wrong)
        # every place that names a key: test_soc_languages_places
        monkeypatch.setattr(check.places, "faults", lambda *_: [])
        monkeypatch.setattr(check, "rom_languages", lambda _gba: ("en", "de"))
        roms = {"en": BUILT_US, "de": BUILT_DE}
        monkeypatch.setattr(check.sl, "load", lambda _gba, lang: roms[lang])
        monkeypatch.setattr(check.sl, "strings", lambda table: table)
        monkeypatch.setattr(check.sl, "pr_lines", lambda _export, _lang: {})
        return check.compare(mod, gba, folder)


def _lose(b: Built) -> None:
    for lines in b.text.values():
        del lines[EVENT_KEYS[2]]


def _swap(b: Built, one: str = EVENT_KEYS[0], other: str = EVENT_KEYS[2]) -> None:
    for lines in b.text.values():
        lines[one], lines[other] = lines[other], lines[one]


def _swap_floors(b: Built) -> None:
    _swap(b, "MSG_MAP_NAME_SOC_M916", "MSG_MAP_NAME_SOC_M917")


def _stray(b: Built) -> None:
    for lines in b.text.values():
        lines["MSG_SOC_EV_2328_7"] = lines[EVENT_KEYS[0]]


def _another_item(b: Built) -> None:
    b.text["en"][EVENT_KEYS[1]] = "You now hold the Leg!"
    b.text["de"][EVENT_KEYS[1]] = "De You now hold the De Leg!"


def _empty(b: Built) -> None:
    for lines in b.text.values():
        lines[EVENT_KEYS[0]] = ""


def _twice(b: Built) -> None:
    b.more = f"{EVENT_KEYS[0]}\t{b.text['en'][EVENT_KEYS[0]]}\n"


def _script_leaves_out(b: Built) -> None:
    b.script.remove(EVENT_KEYS[2])
    _lose(b)


def _script_swaps(b: Built) -> None:
    b.script.reverse()


def _anothers_description(b: Built) -> None:
    b.described = "MSG_SOC_KEY_INF_01"


def _wired_wrong(b: Built) -> None:
    b.wired_wrong = [("monster 20128", "has the key of 20129")]


def _no_description(b: Built) -> None:
    b.described = "None"
    b.asked.remove("MSG_SOC_KEY_INF_00")
    for lines in b.text.values():
        del lines["MSG_SOC_KEY_INF_00"]


@pytest.mark.parametrize(
    ("fault", "named"),
    [
        (_lose, EVENT_KEYS[2]),
        (_swap, EVENT_KEYS[0]),
        (_swap_floors, "MSG_MAP_NAME_SOC_M916"),
        (_stray, "MSG_SOC_EV_2328_7"),
        (_another_item, EVENT_KEYS[1]),
        (_empty, EVENT_KEYS[0]),
        (_twice, f"system_en.txt {EVENT_KEYS[0]}"),
        (_script_leaves_out, "sc_soc_ev_2328_7f"),
        (_script_swaps, "sc_soc_ev_2328_7f"),
        (_anothers_description, "MSG_SOC_KEY_NAME_00"),
        (_no_description, "MSG_SOC_KEY_INF_00"),
        (_wired_wrong, "monster 20128"),
    ],
)
def test_a_fault_that_is_in_every_language_is_named(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fault: Callable[[Built], None],
    named: str,
) -> None:
    built = Built()
    fault(built)
    report = built.reports(tmp_path, monkeypatch)["en"]
    assert named in [*report.missing, *(d[0] for d in report.different)]


def test_a_mod_without_a_fault_passes_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reports = Built().reports(tmp_path, monkeypatch)
    assert [(r.missing, r.different, r.paged) for r in reports.values()] == [
        ([], [], [])
    ] * 2


@pytest.mark.parametrize(
    ("family", "keys_said", "fault"),
    [
        ("sc_soc_ev_233c_7d", ["233C_0", "233C_2", "233C_3", "233C_1"], False),
        ("sc_soc_ev_233c_7d", ["233C_0", "233C_1", "233C_3", "233C_2"], True),
        ("sc_soc_ev_23c1_83_n01", ["23C1_N01_P0_1", "23C1_N01_P1_1"], False),
        ("sc_soc_ev_23c1_83_n01", ["23C1_N01_P1_1", "23C1_N01_P0_1"], True),
    ],
)
def test_a_script_says_each_line_at_its_place_in_the_flow(
    family: str, keys_said: list[str], fault: bool
) -> None:
    class Source:
        def slots(self, event: int, _npc: int | None) -> list[events.Slot]:
            said = [(1,)] * 4 if event == 0x233C else [(), (2, 3)]
            return [events.Slot(ids, n) for n, ids in enumerate(said)]

    asked = keys.Asked(scripts={family: [f"MSG_SOC_EV_{k}" for k in keys_said]})
    assert bool(list(keys.script_faults(asked, Source()))) is fault


@pytest.mark.parametrize(
    ("keys_said", "fault"),
    [
        (["TRIAL_ASK", "EV_234B_1", "TRIAL_LEFT"], False),
        (["TRIAL_LEFT", "EV_234B_1", "TRIAL_ASK"], True),
        (["EV_234B_1", "TRIAL_LEFT"], True),
        (["TRIAL_ASK", "EV_234B_1", "TRIAL_LEFT", "TRIAL_LEFT"], True),
    ],
)
def test_a_script_says_a_tasks_lines_where_the_event_puts_them_in(
    keys_said: list[str], fault: bool
) -> None:
    class Source:
        def slots(self, _event: int, _npc: int | None) -> list[events.Slot]:
            ask, left = ((events.TRIAL_OP, n) for n in (0, 1))
            return [
                events.Slot((), 0, ask),
                events.Slot((7,), 1),
                events.Slot((), 2, left),
            ]

    said = {"sc_soc_ev_234b_a4": [f"MSG_SOC_{k}" for k in keys_said]}
    assert bool(list(keys.script_faults(keys.Asked(scripts=said), Source()))) is fault


def test_a_line_of_ff1_prs_in_a_script_is_named() -> None:
    class Source:
        def slots(self, _event: int, _npc: int | None) -> list[events.Slot]:
            return [events.Slot((1,), 0)]

    said = {"sc_soc_ev_2328_7f": ["MSG_SOC_EV_2328_0", "MSG_MAP0A01_04"]}
    found = list(keys.script_faults(keys.Asked(scripts=said), Source()))
    assert [where for where, _ in found] == ["sc_soc_ev_2328_7f"]


def _own_line(op: str, mode: int) -> dict[str, object]:
    return {"op": op, "bytes": [mode, 0], "at": 0}


def test_an_events_places_are_counted_with_the_lines_its_commands_put_in(
    tmp_path: Path,
) -> None:
    """A text that a talker's own line, or a task's, follows only opens the box: nothing is said by it."""
    (tmp_path / "text").mkdir()
    ids = {"unknown_92": [50, 51, 52], "unknown_85": [60, 61, 62]}
    (tmp_path / sl.MSGSET_IDS).write_text(json.dumps(ids), encoding="utf-8")
    (tmp_path / "events").mkdir()
    texts = [{"op": "load_text", "text": n, "at": 0} for n in range(1, 5)]
    commands = [texts[0], texts[1], _own_line("unknown_92", 1), texts[2]]
    commands += [_own_line("unknown_85", 0), texts[3], _own_line("unknown_85", 0xFF)]
    (tmp_path / "events" / "2346.json").write_text(json.dumps({"commands": commands}))
    source = events.Original(tmp_path)
    said = [slot.ids for slot in source.slots(0x2346, 2)]
    assert said == [(1,), (), (51,), (), (), (62,)]
    assert [slot.ids for slot in source.slots(0x2346, None)] == [(1,)] + [()] * 5


@pytest.mark.parametrize(
    ("source", "first", "first_source", "want"),
    [
        ("%2: %1", "(KINGAKU) (SITAI)", "%1 %2", ["(SITAI)", "(KINGAKU)"]),
        ("%1", "(KINGAKU) (SITAI)", "%1 %2", ["(KINGAKU)"]),  # German's chapel
        ("%1 %2", "(SITAI) (KINGAKU)", "%1 %2", None),
        ("%1 %1", "(KINGAKU)", "%1", None),
    ],
)
def test_a_languages_fields_are_those_of_its_own_string(
    source: str, first: str, first_source: str, want: list[str] | None
) -> None:
    assert original.fields(source, first, first_source) == want


def test_a_description_two_items_share_in_one_language_is_its_own_items() -> None:
    first = layout.FIRST_NAME["key_item"]
    rom = {R("items", first + n, "text"): "A thing that plays." for n in (4, 9)}
    line = {"MSG_SOC_KEY_INF_09": "A thing that plays."}
    refs = sl.trace(line, rom, {}, {}, "en", "en").refs
    assert refs == {"MSG_SOC_KEY_INF_09": [R("items", first + 9, "text")]}
