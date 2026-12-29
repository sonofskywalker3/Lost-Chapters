"""Soul of Chaos's text in each language of the player's Dawn of Souls ROM.

The build makes its lines in the ROM's first language (its source: English, or the Japanese ROM's
Japanese). Each line is traced back to its ROM table and index (``trace``), and the same index is read
in each of the ROM's languages (``render``). A line the build composed (one with %0, filled with an
item's name) is composed again from that language's template and name. Lines the mod wrote itself, in
English, take FF1 PR's own line where it has one, else a wording in ``soc_languages_words``.

The text is the extract's: ``legacy.ff1 extract <ROM> <gba dir>`` writes ``<gba dir>/text/lang/``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import soc_inputs
import soc_languages_words as words

LANG_DIR = Path("text") / "lang"  # under the extractor's output folder
PAGE_BREAK = "<P>\\n"  # FF1 PR: a new text box ("\n" as two characters)
LINE_BREAK = "\\n"  # FF1 PR: a line break kept (its Japanese, the trial's kind lists)
BLANK_LINES = re.compile(r"\n\s*\n+")
LEADING_TAGS = re.compile(r"^(?:<IC_[A-Z_]+>|\{87[0-9A-F]{2}\})*")
# printf fields the plugin fills in order, numbered fields the game fills by number (%0 the item,
# %1, %2), and the fields FF1 PR fills itself
PLACEHOLDER = re.compile(r"%\d*[ds]|%\d|\(ITEM_N\)|\(NUM\)")
NUMBERED = re.compile(r"%\d$")
ITEM_FIELD = "%0"
SLOT = "\x00"  # stands for ITEM_FIELD while a template is made canon
GERMAN_BREAK = re.compile(r"(\w)-\n([a-zäöüß])")  # a word broken over two lines
DIALOGUE = "dialogue"
EVENT_KEY = re.compile(r"^MSG_SOC_EV_([0-9A-F]{4})")
# an NPC's MsgSet line (soc_npcs): _N<npc>_<n>, Toy Town's _N<npc>_P<pattern>_<n>
MSGSET_KEY = re.compile(r"_N(\d\d)(?:_P(\d))?_\d+$")
MSGSET_IDS = (
    Path("text") / "msgset_ids.json"
)  # the extractor's MsgSet tables, as dialogue ids
TOYTOWN_OP = "unknown_a5"  # one table per pattern, three modes per child
STEP_OP = "unknown_92"  # indexed by the NPC's number less the command's byte
KEY_NUMBER = re.compile(r"_(\d+)$")
# the table a key's line comes from, by the key's start (others: any table, dialogue first)
KEY_TABLES = (
    ("MSG_SOC_MON_NAME_", "monsters"),
    ("MSG_SOC_ABI_NAME_", "spells"),
    ("MSG_SOC_ITEM_", "items"),
    ("MSG_ITEM_", "items"),
    ("MSG_SOC_WEAPON_", "items"),
    ("MSG_SOC_ARMOR_", "items"),
    ("MSG_SOC_KEY_", "items"),
    ("MSG_MAP_NAME_SOC_0", "dungeons"),
)
# tables whose index is the number at the key's end
NUMBERED_TABLES = frozenset({"monsters", "spells"})


@dataclass(frozen=True)
class Ref:
    """Where a line comes from: a ROM table, an index and a field (``""`` for one-field records)."""

    table: str
    index: int
    field: str = ""


def load(gba_dir: Path, lang: str) -> dict[str, list]:
    path = soc_inputs.need(gba_dir / LANG_DIR / f"{lang}.json")
    return json.loads(path.read_text(encoding="utf-8"))


PR_TEXT_FILES = ("system", "story_mes")


def pr_lines(export: Path, lang: str) -> dict[str, str]:
    """FF1 PR's own lines in ``lang`` (its system and story text), by key."""
    out: dict[str, str] = {}
    group, folder = soc_inputs.text_groups(export)[0]
    for name in PR_TEXT_FILES:
        path = export / group / soc_inputs.TEXT_DATA / folder / f"{name}_{lang}.txt"
        for line in path.read_text(encoding="utf-8").splitlines():
            if "	" in line:
                key, value = line.split("	", 1)
                out[key] = value
    return out


def strings(catalogue: dict[str, list]) -> dict[Ref, str]:
    """Every string of a language, by reference."""
    out: dict[Ref, str] = {}
    for table, records in catalogue.items():
        for i, rec in enumerate(records):
            if isinstance(rec, dict):
                out.update({Ref(table, i, f): v for f, v in rec.items() if v})
            elif rec:
                out[Ref(table, i)] = rec
    return out


def canon(text: str) -> str:
    """A line with its presentation removed, so a built line and its ROM source compare equal:
    icons, placeholders' spelling, line and box breaks."""
    text = LEADING_TAGS.sub("", text).replace(PAGE_BREAK, " ").replace(LINE_BREAK, " ")
    return " ".join(PLACEHOLDER.sub("§", text).split())


def page_text(gba: str, lang: str, keep_lists: bool = False) -> str:
    """A ROM line as FF1 PR writes it in ``lang``: a blank line starts a new box; within a box
    lines run on, except in Japanese and (``keep_lists``) in a box listing "%s: %d" lines."""
    if lang == "de":
        gba = GERMAN_BREAK.sub(r"\1\2", gba).replace("-\n", "-")
    pages = []
    for part in BLANK_LINES.split(gba.strip()):
        lines = [" ".join(line.split()) for line in part.split("\n") if line.strip()]
        if lang == "ja":
            page = LINE_BREAK.join(
                line.rstrip() for line in part.strip("\n").split("\n")
            )
        elif keep_lists and "%s" in part:
            page = LINE_BREAK.join(lines)
        else:
            page = " ".join(lines)
        if page:
            pages.append(page)
    return PAGE_BREAK.join(pages)


def name_text(name: str, lang: str) -> str:
    """A name (item, monster, dungeon) as one line, without its icon."""
    name = LEADING_TAGS.sub("", name)
    return name.replace("\n", "") if lang == "ja" else " ".join(name.split())


GIL_TABLE = "chest_gil"  # the extractor's word after a chest's gil amount (text_langs.GIL_TABLE)
AMOUNT = "(NUM)"  # FF1 PR fills it with the chest's gil


def piece(ref: Ref, text: str, lang: str) -> str:
    """What the original puts for %0: an item's name, or a gil amount and the ROM's gil word."""
    return AMOUNT + text if ref.table == GIL_TABLE else name_text(text, lang)


def fill(built: str, source: str, target: str, lang: str) -> str:
    """``target`` (the other ROM's line) shaped as the build shaped ``source`` into ``built``:
    its leading icon, its placeholders' spelling, its boxes."""
    prefix = LEADING_TAGS.match(built).group(0)
    pairs = list(zip(PLACEHOLDER.findall(source), PLACEHOLDER.findall(built)))
    numbered = {s: b for s, b in pairs if NUMBERED.match(s)}
    ordered = iter([b for s, b in pairs if not NUMBERED.match(s)])
    body = PLACEHOLDER.sub(
        lambda m: numbered.get(m.group(0)) or next(ordered, m.group(0)),
        LEADING_TAGS.sub("", target),
    )
    if "\n" not in source and "\n" not in target:
        return prefix + (body if lang == "ja" else " ".join(body.split()))
    keep = LINE_BREAK in built.replace(PAGE_BREAK, "")
    return prefix + page_text(body, lang, keep_lists=keep)


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def event_hints(gba_dir: Path, key: str) -> set[int]:
    """The dialogue ids a key's line can be: an NPC's line from a MsgSet table (``_Nnn_``, and
    ``_Pp_`` for Toy Town's pattern p) is that NPC's entries; else the lines the GBA event named in
    the key shows. Empty if the key names neither."""
    m = EVENT_KEY.match(key)
    if m is None:
        return set()
    npc = MSGSET_KEY.search(key)
    ids = _read(gba_dir / MSGSET_IDS) if npc else None
    if npc and ids:
        n = int(npc.group(1))
        if npc.group(2) is not None:
            table = ids[TOYTOWN_OP][int(npc.group(2))]
            return {table[i] for i in range(n * 3, n * 3 + 3) if i < len(table)}
        return {
            t[i]
            for op, t in ids.items()
            if op != TOYTOWN_OP
            for i in range(len(t))
            if i == n or (op == STEP_OP and i <= n)
        }
    data = _read(gba_dir / "events" / f"{int(m.group(1), 16):x}.json")
    return {c["text"] for c in data["commands"] if c.get("op") == "load_text"}


@dataclass
class Traced:
    """Each built line's source: a ROM reference, a template and the name it was filled with,
    FF1 PR's own key, a mod wording, nothing to translate, or none found."""

    refs: dict[str, list[Ref]] = field(default_factory=dict)
    composed: dict[str, tuple[Ref, Ref]] = field(default_factory=dict)
    pr_keys: dict[str, str] = field(default_factory=dict)
    mod_own: dict[str, str] = field(default_factory=dict)  # its English
    same: dict[str, str] = field(default_factory=dict)
    missing: dict[str, str] = field(default_factory=dict)


def _narrow(key: str, refs: list[Ref], hints: set[int] | None) -> list[Ref]:
    """The candidates a key can mean: its table, its number, its event's dialogue."""
    table = next((t for start, t in KEY_TABLES if key.startswith(start)), None)
    if table is not None:
        refs = [r for r in refs if r.table == table] or refs
    elif len({r.table for r in refs}) > 1:
        refs = [r for r in refs if r.table == DIALOGUE] or refs
    m = KEY_NUMBER.search(key)
    if m and table in NUMBERED_TABLES:
        refs = [r for r in refs if r.index == int(m.group(1))] or refs
    if hints:
        refs = [r for r in refs if r.table != DIALOGUE or r.index in hints] or refs
    return refs


def _templates(source: dict[Ref, str]) -> list[tuple[re.Pattern[str], Ref]]:
    """Dialogue the build fills with an item's name (%0), as patterns over canon text."""
    out = []
    for ref, s in source.items():
        if ref.table == DIALOGUE and ITEM_FIELD in s:
            parts = canon(s.replace(ITEM_FIELD, SLOT)).split(SLOT)
            pattern = "(.+)".join(re.escape(p) for p in parts)
            out.append((re.compile("^" + pattern + "$"), ref))
    return out


def trace(
    lines: dict[str, str],
    source: dict[Ref, str],
    pr: dict[str, str],
    hints: dict[str, set[int]],
    lang: str = "en",
    own: str = "en",
) -> Traced:
    """Find where each line came from. ``source``: the ROM's strings in ``lang``. ``own``: the
    language the lines that are not the ROM's are in, FF1 PR's (``pr``) and the mod's: English while
    the build makes them, ``lang`` in a built file."""
    by_canon: dict[str, list[Ref]] = {}
    for ref, s in source.items():
        by_canon.setdefault(canon(s), []).append(ref)
    names = {
        canon(piece(r, s, lang)): r
        for r, s in source.items()
        if (r.table == "items" and r.field == "name") or r.table == GIL_TABLE
    }
    templates = _templates(source)
    pr_by_text = {v: k for k, v in pr.items()}
    out = Traced()
    for key, value in lines.items():
        c = canon(value)
        refs = _narrow(key, by_canon.get(c, []), hints.get(key))
        found = [
            (t, names[m.group(1)])
            for p, t in templates
            if (m := p.match(c)) and m.group(1) in names
        ]
        if not c:
            out.same[key] = value
        elif refs:
            out.refs[key] = refs
        elif found:
            out.composed[key] = found[0]
        elif value in pr_by_text:
            out.pr_keys[key] = pr_by_text[value]
        elif (english := words.english(value, own)) is not None:
            out.mod_own[key] = english
        else:
            out.missing[key] = value
    return out


def _gap(refs: list[Ref], lang: str) -> str | None:
    """The mod's wording for a line this language's ROM lacks (None: no wording for it)."""
    return next(
        (w for r in refs if (w := words.ROM_GAPS.get((lang, r.table, r.index)))), None
    )


@dataclass
class Rendered:
    lines: dict[str, str]
    untold: list[
        str
    ]  # keys left as they are: no source found, or the language lacks the line
    ambiguous: list[
        str
    ]  # keys whose candidate sources read differently in this language


def render(
    lines: dict[str, str],
    traced: Traced,
    source: dict[Ref, str],
    other: dict[Ref, str],
    pr_other: dict[str, str],
    lang: str,
) -> Rendered:
    """The lines in ``lang``."""
    out = Rendered({}, [], [])
    for key, value in lines.items():
        refs = [r for r in traced.refs.get(key, []) if r in other]
        if refs:
            texts = {fill(value, source[r], other[r], lang) for r in refs}
            if len(texts) > 1:
                out.ambiguous.append(key)
            out.lines[key] = fill(value, source[refs[0]], other[refs[0]], lang)
        elif key in traced.composed and all(r in other for r in traced.composed[key]):
            template, name = traced.composed[key]
            filled = other[template].replace(ITEM_FIELD, piece(name, other[name], lang))
            out.lines[key] = fill(value, source[template], filled, lang)
        elif key in traced.pr_keys and traced.pr_keys[key] in pr_other:
            out.lines[key] = pr_other[traced.pr_keys[key]]
        elif (gap := _gap(traced.refs.get(key, []), lang)) is not None:
            out.lines[key] = gap
        elif key in traced.mod_own:
            out.lines[key] = words.wording(traced.mod_own[key], lang)
        elif key in traced.same:
            out.lines[key] = value
        else:
            out.lines[key] = value
            out.untold.append(key)
    return out
