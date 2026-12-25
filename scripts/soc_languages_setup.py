"""The installer's language step for Soul of Chaos: which of FF1 PR's languages get the mod's text
in that language, and the ROM each needs.

FF1 PR shows twelve languages. Dawn of Souls exists in six of them: English (the USA ROM, which
the mod is built from), German, French, Italian and Spanish (the European ROM), and Japanese (the
Japanese ROM). A chosen language needs its ROM; a language not chosen, or one no ROM has, shows the
mod's lines in English.

    soc_build.py ... --languages de,fr,it,es,ja --eu-rom <European ROM> --jp-rom <Japanese ROM>
"""

from __future__ import annotations

import argparse
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import soc_languages as sl
from legacy.common.errors import UnsupportedRomError
from legacy.common.rom import require
from legacy.ff1 import text_langs

log = logging.getLogger("soc_languages_setup")

EU, JP = "eu", "jp"
ROM_FOR_LANGUAGE = {"de": EU, "fr": EU, "it": EU, "es": EU, "ja": JP}
ROM_KEY = {EU: "ff12_gba_eu", JP: "ff12_gba_jp"}
ROM_OPTION = {EU: "--eu-rom", JP: "--jp-rom"}
ROM_TITLE = {
    EU: "Final Fantasy I & II: Dawn of Souls (Europe) (En,Fr,De,Es,It)",
    JP: "Final Fantasy I, II Advance (Japan) (Rev 1)",
}
LANGUAGE_NAMES = {
    "de": "German",
    "fr": "French",
    "it": "Italian",
    "es": "Spanish",
    "ja": "Japanese",
}
ALL = "all"


class LanguageError(ValueError):
    """The language choice cannot be built as given; the message says what to do."""


def parse_choice(text: str) -> tuple[str, ...]:
    """``"de,fr"``, ``"all"`` or ``""`` (English only) as the chosen language codes."""
    if text.strip().lower() == ALL:
        return tuple(ROM_FOR_LANGUAGE)
    chosen = tuple(
        dict.fromkeys(c.strip().lower() for c in text.split(",") if c.strip())
    )
    unknown = [c for c in chosen if c not in ROM_FOR_LANGUAGE]
    if unknown:
        raise LanguageError(
            f"no Dawn of Souls ROM has {', '.join(unknown)}; the languages that can be built "
            f"are {', '.join(f'{c} ({n})' for c, n in LANGUAGE_NAMES.items())}. The others "
            "show the mod's text in English."
        )
    return chosen


def missing_roms(chosen: tuple[str, ...], roms: dict[str, Path | None]) -> list[str]:
    """A plain message for each ROM a chosen language needs that was not given or is not there."""
    out = []
    for rom in dict.fromkeys(ROM_FOR_LANGUAGE[lang] for lang in chosen):
        path = roms.get(rom)
        if path is not None and path.is_file():
            continue
        names = " and ".join(
            LANGUAGE_NAMES[c] for c in chosen if ROM_FOR_LANGUAGE[c] == rom
        )
        given = "was not given" if path is None else f"is not at {path}"
        out.append(
            f"{names} need{'s' if ' and ' not in names else ''} the {ROM_TITLE[rom]} ROM, "
            f"which {given}. Give it with {ROM_OPTION[rom]}, or leave {names} out (the mod's "
            f"text will then be English there)."
        )
    return out


# what the USA ROM's extraction (``extract --all``) writes that the language trace reads; an
# extraction from before the languages lacks them, and the trace then fails line by line
EXTRACT_NEEDS = (sl.LANG_DIR / "en.json", sl.MSGSET_IDS)


def stale_extract(gba_dir: Path) -> str | None:
    """Why ``gba_dir`` cannot give the languages their sources, or None."""
    missing = [str(p) for p in EXTRACT_NEEDS if not (gba_dir / p).exists()]
    if not missing:
        return None
    return (
        f"{gba_dir} has no {', '.join(missing)}: extract the USA ROM again with "
        f"`scripts/legacy/ff1 extract <Dawn of Souls (USA).gba> {gba_dir} --all`."
    )


def prepare(
    chosen: tuple[str, ...], roms: dict[str, Path | None], gba_dir: Path
) -> None:
    """Check the chosen languages' ROMs and write their text beside the USA ROM's extraction."""
    stale = stale_extract(gba_dir)
    if stale:
        raise LanguageError(stale)
    problems = missing_roms(chosen, roms)
    if problems:
        raise LanguageError(" ".join(problems))
    for rom in sorted({ROM_FOR_LANGUAGE[lang] for lang in chosen}):
        path = roms[rom]
        try:
            spec = require(path, ROM_KEY[rom])
        except UnsupportedRomError as error:
            raise LanguageError(
                f"{error}. The {', '.join(LANGUAGE_NAMES[c] for c in chosen if ROM_FOR_LANGUAGE[c] == rom)} "
                f"text needs {ROM_TITLE[rom]}."
            ) from error
        counts = text_langs.write_languages(path.read_bytes(), spec.sha1, gba_dir)
        log.info("text from %s: %s", spec.title, counts)


@dataclass
class Languages:
    """What the build needs to give its lines in each chosen language."""

    chosen: tuple[str, ...]
    gba_dir: Path
    export: Path

    def render(self, lines: dict[str, str]) -> dict[str, dict[str, str]]:
        """The lines in each chosen language; refuses when a line has no source or is
        ambiguous in a language (every line must be the ROM's, PR's own, or a listed wording)."""
        us = sl.strings(sl.load(self.gba_dir, "en") or {})
        traced = sl.trace(
            lines,
            us,
            sl.pr_lines(self.export, "en"),
            {k: sl.event_hints(self.gba_dir, k) for k in lines},
        )
        if traced.missing:
            raise LanguageError(f"lines with no source: {sorted(traced.missing)}")
        out = {}
        for lang in self.chosen:
            other = sl.load(self.gba_dir, lang)
            if other is None:
                raise LanguageError(f"no {lang} text in {self.gba_dir / sl.LANG_DIR}")
            done = sl.render(
                lines,
                traced,
                us,
                sl.strings(other),
                sl.pr_lines(self.export, lang),
                lang,
            )
            if done.ambiguous:
                raise LanguageError(f"{lang}: lines with two sources: {done.ambiguous}")
            for key in done.english:
                log.warning(
                    "%s: %s stays English (the ROM has no such line)", lang, key
                )
            out[lang] = done.lines
        return out


def check(out: Path, languages: Languages) -> list[str]:
    """The build's check: every chosen language's lines against its ROM (soc_languages_check)."""
    import soc_languages_check as compare

    reports = compare.compare(
        out, languages.gba_dir, languages.export, languages.chosen
    )
    log.info("languages compared with their ROMs:\n%s", compare.summary(reports))
    return compare.problems(reports)


def add_arguments(p: argparse.ArgumentParser) -> None:
    """The installer's language choice, as soc_build.py options."""
    p.add_argument(
        "--languages",
        default="",
        help="FF1 PR languages to give the mod's text from a Dawn of Souls ROM: any of de, fr, "
        "it, es (need --eu-rom) and ja (needs --jp-rom), comma-separated, or 'all'; the others "
        "are English",
    )
    p.add_argument(
        "--eu-rom", type=Path, help=f"{ROM_TITLE[EU]}: German, French, Italian, Spanish"
    )
    p.add_argument("--jp-rom", type=Path, help=f"{ROM_TITLE[JP]}: Japanese")


def apply(p: argparse.ArgumentParser, a: argparse.Namespace, mod: Any) -> None:
    """Check the choice and its ROMs (a plain error if one is missing), extract their text, and
    give the build its languages and the comparison it runs on every build."""
    if not a.languages:
        return
    try:
        chosen = parse_choice(a.languages)
        if a.gba is None:
            raise LanguageError("--languages needs --gba")
        prepare(chosen, {EU: a.eu_rom, JP: a.jp_rom}, a.gba)
    except LanguageError as error:
        p.error(str(error))
    mod.languages = Languages(chosen, a.gba, a.export)
    mod.checks.append(lambda out: check(out, mod.languages))
