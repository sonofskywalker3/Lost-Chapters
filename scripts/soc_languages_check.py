"""Compare a built Soul of Chaos mod's text in each language of its ROM with that ROM.

Which keys there have to be, and the one string of the ROM each stands for, come from the ROM's events and from
what the mod's scripts and tables ask for (``soc_languages_keys``), not from the text; only a line that is the
mod's own is traced by its words (``soc_languages.trace``). Each language's built line is then compared with
that string in the language by index, through ``canon`` (icons, placeholders' spelling and line breaks aside).
A line is:

- **equal**: the ROM's line (or the template filled with the ROM's name, or FF1 PR's own line);
- **wording**: one of the mod's own wordings (``soc_languages_words``), listed to be read;
- **missing**: asked for, and not in the language's file;
- **different**: anything else, including a line left untranslated and printf fields ("%s", "%d") in
  another order than the first language's (the plugin fills them in order), another icon, a line
  nothing asks for, a key written twice, or a script that leaves out a line of its event or changes their order;
- **different** too: a thing of the mod with another thing's key (``soc_languages_wires``), and any place that
  names a key the ROM does not have there (``soc_languages_places``);
- **paged**: the right words, but not the windows and rows the original's boxes make (``box_faults``).

The ROM's side is ``soc_languages_original``'s, which shares no shaping of lines with the build. With ``--rom`` its
strings are read from the ROM itself, and an extract that says anything else fails too.

FF1 PR's languages the ROM does not hold must read as its first language does.

    uv run python scripts/soc_languages_check.py --mod <mod dir> --gba <gba dir> --export <export> [--rom <ROM>]

Run by the build on every build; a missing, different or wrongly paged line fails it.
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import soc_languages as sl
import soc_languages_keys as keys
import soc_languages_original as original
import soc_languages_places as places
import soc_languages_wires as wires
import soc_languages_words as words
import soc_speakers
from soc_inputs import rom_languages
from soc_languages_events import Original
from soc_modwriter import TEXT_LANGUAGES, mod_files

log = logging.getLogger("soc_languages_check")

TEXT_FILE = re.compile(r"^system_([a-z]+)\.txt$")
PRINTF = re.compile(r"%\d*[ds]")
EXIT_OK, EXIT_FAILED = 0, 1


NO_PLATE = "its speaker's name is not on the plate, or its words are not as a plate leaves them"


@dataclass
class Report:
    equal: int = 0
    wording: list[tuple[str, str]] = field(default_factory=list)  # key, why
    missing: list[str] = field(default_factory=list)
    different: list[tuple[str, str, str]] = field(
        default_factory=list
    )  # key, built, expected
    paged: list[tuple[str, str]] = field(default_factory=list)  # key, what is wrong

    @property
    def ok(self) -> bool:
        return not self.missing and not self.different and not self.paged


def told(line: str) -> str:
    """A line without its icon, every field spelled alike."""
    return sl.PLACEHOLDER.sub("§", sl.LEADING_TAGS.sub("", line))


def box_faults(got: str, source: str, lang: str) -> str | None:
    """What is wrong with a built line's windows beside what the original shows for ``source`` (None:
    nothing)."""
    want = [told(w) for w in original.windows(sl.LEADING_TAGS.sub("", source), lang)]
    shown = told(got).split(sl.PAGE_BREAK)
    if len(shown) != len(want):
        return f"{len(shown)} windows for the original's {len(want)} boxes"
    for n, (window, box) in enumerate(zip(shown, want), 1):
        if window != box:
            return f"window {n} is {window!r}, the original's box {box!r}"
    return None


def read_text(path: Path) -> dict[str, str]:
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "\t" in line:
            key, value = line.split("\t", 1)
            out[key] = value
    return out


def told_lines(
    folder: Path,
    lang: str,
    said_in: str,
    spoken: frozenset[str] | None = None,
) -> tuple[dict[str, str], list[str]]:
    """A language's lines as the ROM writes them, each with its speaker's name (FF1 PR's plate, ``story_cha``) put
    back at its head (``spoken``: the lines that have one; None: by the lines themselves); and the keys
    whose name is not where the game looks for it, or whose words are not as a plate leaves them."""
    path = folder / f"system_{lang}.txt"
    words = read_text(path) if path.exists() else {}
    path = folder / f"{soc_speakers.STEM}_{lang}.txt"
    names = read_text(path) if path.exists() else {}
    lines = {
        k: soc_speakers.joined(names.get(k, ""), v, said_in) for k, v in words.items()
    }
    if spoken is None:
        spoken = soc_speakers.named(lines, said_in)
    left, want = soc_speakers.apart(lines, spoken, said_in)
    return lines, sorted(
        k
        for k in want.keys() | names.keys()
        if want.get(k) != names.get(k) or left.get(k) != words.get(k)
    )


def rom_source(
    key: str, got: str, traced: sl.Traced, rom: dict[sl.Ref, str], lang: str
) -> str | None:
    """The ROM's string for a line, its %0 filled as the original fills it; None: not a line of the ROM.
    Of several strings with the same words, the one whose boxes the line has, if there is one."""
    sources = [rom[r] for r in traced.refs.get(key, []) if r in rom]
    if sources:
        fits = (s for s in sources if box_faults(got, s, lang) is None)
        return next(fits, sources[0])
    template, name = traced.composed.get(key, (None, None))
    if template not in rom or name not in rom:
        return None
    return rom[template].replace(sl.ITEM_FIELD, sl.piece(name, rom[name], lang))


def expected(
    key: str, traced: sl.Traced, pr: dict[str, str], lang: str
) -> tuple[str, str | None] | None:
    """What a line that is not the ROM's must be, and why it is a mod wording (None: FF1 PR's own); None
    if nothing is known for it in ``lang``."""
    if key in traced.pr_keys and traced.pr_keys[key] in pr:
        return pr[traced.pr_keys[key]], None
    for r in traced.refs.get(key, []):
        if (gap := words.ROM_GAPS.get((lang, r.table, r.index))) is not None:
            return gap, words.GAP_REASON
    if key in traced.mod_own:
        english = traced.mod_own[key]
        return words.wording(english, lang), words.reason(english)
    if key in traced.same:
        return traced.same[key], None
    return None


def fields_fault(got: str, first: str, roms: tuple[str, str] | None) -> str | None:
    """Printf fields and icons that are not those of the first language's line, and other fields that are
    not the ROM's (``roms``: the line's string in its language and in the first)."""
    if PRINTF.findall(got) != PRINTF.findall(first):
        return "printf fields out of the first language's order"
    have = sl.PLACEHOLDER.findall(got)
    if roms is None and sorted(have) != sorted(sl.PLACEHOLDER.findall(first)):
        return "other fields than the first language's line"
    if roms is not None and have != original.fields(roms[0], first, roms[1]):
        return "other fields than the ROM's line"
    if sl.LEADING_TAGS.match(got)[0] != sl.LEADING_TAGS.match(first)[0]:
        return "another icon than the first language's line"
    return None


def compare_language(
    first: dict[str, str],
    built: dict[str, str],
    traced: sl.Traced,
    rom: dict[sl.Ref, str],
    pr: dict[str, str],
    lang: str,
    wanted: frozenset[str] = frozenset(),
    first_rom: tuple[dict[sl.Ref, str], str] | None = None,
) -> Report:
    """``wanted``: the keys the text has to have, besides those ``first`` (the first language's) has;
    ``first_rom``: the ROM's strings in the first language, and which that is."""
    report = Report()
    for key in sorted(wanted | first.keys()):
        if key not in built:
            report.missing.append(key)
            continue
        got = built[key]
        if key in words.TRUE_HERE:
            if got != (want := words.TRUE_HERE[key][lang]):
                report.different.append((key, got, want))
            else:
                report.wording.append((key, words.TRUE_HERE_REASON))
            continue
        line = first.get(key, got)
        source = rom_source(key, got, traced, rom, lang)
        if source is not None:
            want, why = " ".join(original.windows(source, lang)), None
            same = sl.canon(got) == sl.canon(want)
        elif (known := expected(key, traced, pr, lang)) is not None:
            want, why = known
            same = got == want
        else:
            want, why, same = "<no source in this language>", None, False
        both = None
        if source is not None and first_rom is not None:
            both = (source, rom_source(key, line, traced, *first_rom) or "")
        if not same:
            report.different.append((key, got, want))
        elif (fault := fields_fault(got, line, both)) is not None or (
            source is not None
            and (fault := original.icon_fault(key, got, source)) is not None
        ):
            report.different.append((key, got, fault))
        elif source is not None and (fault := box_faults(got, source, lang)):
            report.paged.append((key, fault))
        elif why:
            report.wording.append((key, why))
        else:
            report.equal += 1
    return report


def traced_by_key(
    first: dict[str, str],
    want: keys.Expected,
    rom: dict[sl.Ref, str],
    pr: dict[str, str],
    lang: str,
) -> sl.Traced:
    """Each key's source: the string it stands for, whatever the line says; the words of a line decide only
    for a key that stands for none of the ROM's."""
    rest = {k: v for k, v in first.items() if k not in want.sources}
    traced = sl.trace(rest, rom, pr, {}, lang, lang)
    for key, (line, filled) in want.sources.items():
        if filled is None:
            traced.refs[key] = [line]
        else:
            traced.composed[key] = (line, filled)
    return traced


def stands_wrong(
    first: dict[str, str], want: keys.Expected, traced: sl.Traced, lang: str
) -> list[tuple[str, str, str]]:
    """What is wrong before the lines are compared: the mod's scripts, keys nothing asks for, a floor
    named as another, and a line of the ROM's under a key that stands for none."""
    out = [(what, "", why) for what, why in want.faults]
    out += [
        (key, line, "a line nothing in the mod asks for")
        for key, line in first.items()
        if key not in want.keys
    ]
    out += [
        (key, first[key], f"the name of the floor, {title}")
        for key, title in want.titles.items()
        if key in first and first[key] != words.wording(title, lang)
    ]
    out += [
        (key, first[key], "not known which line of the ROM the key stands for")
        for key in [*traced.refs, *traced.composed]
        if key in first and key in want.keys and key not in want.sources
    ]
    return out


def text_folders(mod: Path) -> list[Path]:
    """Every folder of the mod holding a system_en.txt."""
    return sorted({p.parent for p in mod.rglob("system_en.txt")})


def compare(
    mod: Path, gba_dir: Path, export: Path, rom: Path | None = None
) -> dict[str, Report]:
    """Each language's report over every text folder of the mod (one per text group), against the ROM or,
    without one, what the extract holds of it."""
    langs = rom_languages(gba_dir)
    source = langs[0]
    roms = {lang: sl.strings(sl.load(gba_dir, lang)) for lang in langs}
    pr = {lang: sl.pr_lines(export, lang) for lang in langs}
    reports = {lang: Report() for lang in langs}
    if rom is not None:
        extract, roms = roms, original.read_rom(rom)
        reports[source].different += original.stale(extract, roms)
    folders = text_folders(mod)
    if not folders:  # nothing compared is no pass
        reports[source].missing.append(f"every system_{source}.txt")
    events = Original(gba_dir)
    scripts = {
        int(keys.SCRIPT.match(name)["event"], 16)
        for name in keys.asked_for(mod).scripts
    }
    reports[source].different += [
        (where, "", why)
        for where, why in [
            *wires.faults(mod, gba_dir, events),
            *places.faults(mod, events, scripts),
        ]
    ]
    for folder in folders:
        first, bare = told_lines(folder, source, source)
        spoken = soc_speakers.named(first, source)
        reports[source].different += [(k, "", NO_PLATE) for k in bare]
        want = keys.expected(mod, gba_dir, roms[source], pr[source])
        traced = traced_by_key(first, want, roms[source], pr[source], source)
        reports[source].different += stands_wrong(first, want, traced, source)
        reports[source].different += [
            (f"{path.name} {key}", "", "a key the file has twice")
            for path in sorted(folder.glob("*.txt"))
            for key in keys.repeated(path)
        ]
        untold = [
            (f"system_{lang}.txt", "", f"not the {source} text")
            for lang in TEXT_LANGUAGES
            if lang not in langs
            and told_lines(folder, lang, source, spoken) != (first, [])
        ]
        reports[source].different += untold
        for lang in langs:
            built, bare = told_lines(folder, lang, lang, spoken)
            if lang != source:
                reports[lang].different += [(k, "", NO_PLATE) for k in bare]
            reports[lang].different += [
                (key, built[key], "a line the first language's file has not")
                for key in sorted(built.keys() - first.keys())
            ]
            one = compare_language(
                first,
                built,
                traced,
                roms[lang],
                pr[lang],
                lang,
                frozenset(want.keys),
                (roms[source], source),
            )
            total = reports[lang]
            total.equal += one.equal
            total.wording += one.wording
            total.missing += one.missing
            total.different += one.different
            total.paged += one.paged
    return reports


def problems(reports: dict[str, Report]) -> list[str]:
    """One line per language that failed, for the build's checks."""
    return [
        f"{lang}: {len(r.missing)} missing, {len(r.different)} different, {len(r.paged)} wrongly paged "
        f"(first: {(r.missing or [d[0] for d in r.different] or [' '.join(d) for d in r.paged])[:3]})"
        for lang, r in reports.items()
        if not r.ok
    ]


def summary(reports: dict[str, Report]) -> str:
    rows = [
        "| language | equal | mod wording | missing | different | wrongly paged |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    rows += [
        f"| {lang} | {r.equal} | {len(r.wording)} | {len(r.missing)} | {len(r.different)} | {len(r.paged)} |"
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
    p.add_argument("--rom", type=Path, help="the ROM the extract was made from")
    a = p.parse_args(argv)
    reports = compare(a.mod, a.gba, a.export, a.rom)
    print(summary(reports))
    for lang, r in reports.items():
        for key, got, want in r.different:
            print(f"DIFFERENT {lang} {key}\n  built: {got}\n  rom:   {want}")
        for key in r.missing:
            print(f"MISSING {lang} {key}")
        for key, why in r.paged:
            print(f"PAGED {lang} {key}: {why}")
        for why in sorted({w for _, w in r.wording}):
            own = [k for k, w in r.wording if w == why]
            print(f"WORDING {lang} {len(own)} ({why}): {', '.join(own[:4])}...")
    return EXIT_OK if all(r.ok for r in reports.values()) else EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
