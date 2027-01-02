"""Soul of Chaos's text in every language the player's Dawn of Souls ROM holds, and no other.

The USA ROM holds English; the European one English, German, French, Italian and Spanish; the Japanese
one Japanese. FF1 PR shows twelve languages: each the ROM holds gets the ROM's own text, and the others
show the ROM's first language, so no menu shows a missing key. The languages are the extract's
(``manifest.json``), so there is nothing to choose here: the installer matches the ROM with the
language the player plays in.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import soc_inputs
import soc_languages as sl
import soc_languages_words as words

log = logging.getLogger("soc_languages_setup")

ENGLISH = "en"


class LanguageError(ValueError):
    """The text cannot be built in a language; the message says which lines."""


@dataclass
class Languages:
    """Gives the build's lines in each language of the ROM."""

    gba_dir: Path
    export: Path
    held: tuple[str, ...] = field(init=False)

    def __post_init__(self) -> None:
        self.held = soc_inputs.rom_languages(self.gba_dir)

    @property
    def source(self) -> str:
        """The language the build makes its lines in, and that FF1 PR's other languages show."""
        return self.held[0]

    def render(self, lines: dict[str, str]) -> dict[str, dict[str, str]]:
        """The lines in each of the ROM's languages; refuses when a line has no source or is
        ambiguous in a language (every line must be the ROM's, PR's own, or a listed wording)."""
        source = sl.strings(sl.load(self.gba_dir, self.source))
        traced = sl.trace(
            lines,
            source,
            sl.pr_lines(self.export, ENGLISH),
            {k: sl.event_hints(self.gba_dir, k) for k in lines},
            self.source,
        )
        if traced.missing:
            raise LanguageError(f"lines with no source: {sorted(traced.missing)}")
        return {
            # the build's lines are English already, laid out as FF1 PR lays out English
            lang: words.true_here(
                lines if lang == ENGLISH else self._in(lang, lines, traced, source),
                lang,
            )
            for lang in self.held
        }

    def _in(
        self,
        lang: str,
        lines: dict[str, str],
        traced: sl.Traced,
        source: dict[sl.Ref, str],
    ) -> dict[str, str]:
        done = sl.render(
            lines,
            traced,
            source,
            sl.strings(sl.load(self.gba_dir, lang)),
            sl.pr_lines(self.export, lang),
            lang,
        )
        if done.ambiguous:
            raise LanguageError(f"{lang}: lines with two sources: {done.ambiguous}")
        if done.untold:
            raise LanguageError(f"{lang}: lines the ROM lacks: {done.untold}")
        return done.lines


def check(out: Path, languages: Languages) -> list[str]:
    """The build's check: every language's lines against the ROM (soc_languages_check)."""
    import soc_languages_check as compare

    reports = compare.compare(out, languages.gba_dir, languages.export)
    log.info("languages compared with the ROM:\n%s", compare.summary(reports))
    return compare.problems(reports)


def apply(mod: Any, gba_dir: Path, export: Path) -> None:
    """Give the build its languages and the comparison it runs on every build."""
    mod.languages = Languages(gba_dir, export)
    mod.checks.append(lambda out: check(out, mod.languages))
