"""Compare a built Soul of Chaos mod's text in each language with the ROM that language comes from.

Every key of the English file is traced to its source (``soc_languages.trace``); each language's
built line is then compared with that source's line in the language's own ROM by index, through
``canon`` (icons, placeholders' spelling and line breaks aside). A line is:

- **equal**: the ROM's line (or the template filled with the ROM's name, or FF1 PR's own line);
- **wording**: one of the mod's own wordings (``soc_languages_words``), listed to be read;
- **missing**: not in the language's file;
- **different**: anything else, including a line left in English and printf fields ("%s", "%d") in
  another order than the English line's (the plugin fills them in order).

    uv run python scripts/soc_languages_check.py --mod <mod dir> --gba <gba dir> --export <export>

Run by the build on every build (``soc_build.py --languages``); a missing or different line fails it.
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import soc_languages as sl
import soc_languages_words as words
from soc_modwriter import mod_files

log = logging.getLogger("soc_languages_check")

TEXT_FILE = re.compile(r"^system_([a-z]+)\.txt$")
PRINTF = re.compile(r"%\d*[ds]")
EXIT_OK, EXIT_FAILED = 0, 1


@dataclass
class Report:
    equal: int = 0
    wording: list[tuple[str, str]] = field(default_factory=list)  # key, why
    missing: list[str] = field(default_factory=list)
    different: list[tuple[str, str, str]] = field(
        default_factory=list
    )  # key, built, expected

    @property
    def ok(self) -> bool:
        return not self.missing and not self.different


def read_text(path: Path) -> dict[str, str]:
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "\t" in line:
            key, value = line.split("\t", 1)
            out[key] = value
    return out


def _source_text(ref: sl.Ref, rom: dict[sl.Ref, str], lang: str) -> str:
    text = rom[ref]
    return (
        sl.GERMAN_BREAK.sub(r"\1\2", text).replace("-\n", "-") if lang == "de" else text
    )


def expected(
    key: str,
    english: str,
    traced: sl.Traced,
    rom: dict[sl.Ref, str],
    pr: dict[str, str],
    lang: str,
) -> tuple[str, str | None] | None:
    """What the built line must equal through ``canon``, and why it is a mod wording (None: the
    ROM's or FF1 PR's own); None if
    nothing is known for it in ``lang``."""
    refs = [r for r in traced.refs.get(key, []) if r in rom]
    if refs:
        return _source_text(refs[0], rom, lang), None
    if key in traced.composed and all(r in rom for r in traced.composed[key]):
        template, name = traced.composed[key]
        return _source_text(template, rom, lang).replace(
            sl.ITEM_FIELD, sl.piece(name, rom[name], lang)
        ), None
    if key in traced.pr_keys and traced.pr_keys[key] in pr:
        return pr[traced.pr_keys[key]], None
    for r in traced.refs.get(key, []):
        if (gap := words.ROM_GAPS.get((lang, r.table, r.index))) is not None:
            return gap, words.GAP_REASON
    if key in traced.mod_own:
        return words.wording(english, lang), words.reason(english)
    if key in traced.same:
        return english, None
    return None


def compare_language(
    english: dict[str, str],
    built: dict[str, str],
    traced: sl.Traced,
    rom: dict[sl.Ref, str],
    pr: dict[str, str],
    lang: str,
) -> Report:
    report = Report()
    for key, en in english.items():
        if key not in built:
            report.missing.append(key)
            continue
        want = expected(key, en, traced, rom, pr, lang)
        got = built[key]
        if want is None:
            report.different.append((key, got, "<no source in this language>"))
        elif sl.canon(got) != sl.canon(want[0]):
            report.different.append((key, got, want[0]))
        elif PRINTF.findall(got) != PRINTF.findall(en):
            report.different.append(
                (key, got, "printf fields out of the English order")
            )
        elif sorted(sl.PLACEHOLDER.findall(got)) != sorted(sl.PLACEHOLDER.findall(en)):
            report.different.append((key, got, "other fields than the English line's"))
        elif want[1]:
            report.wording.append((key, want[1]))
        else:
            report.equal += 1
    return report


def text_folders(mod: Path) -> list[Path]:
    """Every folder of the mod holding a system_en.txt."""
    return sorted({p.parent for p in mod.rglob("system_en.txt")})


def compare(
    mod: Path, gba_dir: Path, export: Path, langs: tuple[str, ...]
) -> dict[str, Report]:
    """Each language's report over every text folder of the mod (one per text group)."""
    us = sl.strings(sl.load(gba_dir, "en") or {})
    pr_en = sl.pr_lines(export, "en")
    reports = {lang: Report() for lang in langs}
    for folder in text_folders(mod):
        english = read_text(folder / "system_en.txt")
        traced = sl.trace(
            english, us, pr_en, {k: sl.event_hints(gba_dir, k) for k in english}
        )
        for lang in langs:
            path = folder / f"system_{lang}.txt"
            built = read_text(path) if path.exists() else {}
            rom = sl.strings(sl.load(gba_dir, lang) or {})
            one = compare_language(
                english, built, traced, rom, sl.pr_lines(export, lang), lang
            )
            total = reports[lang]
            total.equal += one.equal
            total.wording += one.wording
            total.missing += one.missing
            total.different += one.different
    return reports


def problems(reports: dict[str, Report]) -> list[str]:
    """One line per language that failed, for the build's checks."""
    return [
        f"{lang}: {len(r.missing)} missing, {len(r.different)} different "
        f"(first: {(r.missing or [d[0] for d in r.different])[:3]})"
        for lang, r in reports.items()
        if not r.ok
    ]


def summary(reports: dict[str, Report]) -> str:
    rows = [
        "| language | equal | mod wording | missing | different |",
        "| --- | --- | --- | --- | --- |",
    ]
    rows += [
        f"| {lang} | {r.equal} | {len(r.wording)} | {len(r.missing)} | {len(r.different)} |"
        for lang, r in reports.items()
    ]
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--mod", type=mod_files, required=True, help="the built mod folder")
    p.add_argument(
        "--gba", type=Path, required=True, help="the extractor's folder (text/lang)"
    )
    p.add_argument(
        "--export", type=Path, required=True, help="the player's export of FF1 PR"
    )
    p.add_argument("--languages", default="de,fr,it,es,ja")
    a = p.parse_args(argv)
    langs = tuple(c for c in a.languages.split(",") if c)
    reports = compare(a.mod, a.gba, a.export, langs)
    print(summary(reports))
    for lang, r in reports.items():
        for key, got, want in r.different:
            print(f"DIFFERENT {lang} {key}\n  built: {got}\n  rom:   {want}")
        for key in r.missing:
            print(f"MISSING {lang} {key}")
        for why in sorted({w for _, w in r.wording}):
            keys = [k for k, w in r.wording if w == why]
            print(f"WORDING {lang} {len(keys)} ({why}): {', '.join(keys[:4])}...")
    return EXIT_OK if all(r.ok for r in reports.values()) else EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
