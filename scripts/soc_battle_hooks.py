"""Where the plugin hooks into the game, and which of those hooks act in a battle.

``in_battle`` reads every ``.cs`` file the plugin is built from (its own folder, and what its project file takes in
from elsewhere) and names each hook by the plugin's class and what it hooks:
``Hits``, ``EffectAssetLoader.GetEffect``. Where the target is a variable, it is followed back to where it was given
its value, and all the classes and members named there are the hook's name (``A|B.Open``): one more in a loop's list
is another name.

A hook whose every class is in ``ELSEWHERE`` acts on the field or in a menu. Any other must have its line in
``soc_battle_hooks.tsv``: the things of ``soc_used_in_battle.tsv`` that go through it, or ``every battle``, or
``no battle``; and what it does there, or why it does not act in a battle. So a hook into a class
nobody has judged yet is refused, not passed over (``soc_used_cmp.py``). ``no battle`` is refused for what the game runs
in its battles too (``BATTLES_TOO``), whatever the reason beside it.
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

LIST = Path(__file__).with_name("soc_battle_hooks.tsv")
PLUGIN = Path(__file__).resolve().parents[1] / "plugins" / "SoulOfChaos"
BUILT_FOLDERS = frozenset({"bin", "obj"})
EVERY, NONE = "every battle", "no battle"

# FF1 PR's classes that are there only on the field, on its map or in a menu
ELSEWHERE = frozenset(
    {
        "BirdViewController",
        "EventActionTreasure",
        "EventProcedure",
        "FieldCharaEntity",
        "FieldController",
        "FieldMap",
        "FieldNonPlayerAreaMoveController",
        "FieldNonPlayerController",
        "FieldNonPlayerControllerManager",
        "GpsData",
        "GpsMenuUIManager",
        "GpsOverlayController",
        "KeyInfo",
        "Last.Entity.Field.FieldMapObjectDefault",
        "Last.Map.LoadData",
        "LoadData",
        "MapUIManager",
        "OwnedTransportationData",
        "SaveSlotData",
        "SaveSlotManager",
        "ShopUIManager",
        "SwitchLayerEventEntity",
        "TouchInfo",
        "TransportationController",
    }
)

# FF1 PR's methods a battle runs as well, read in the game's code (1.2.1.0): a hook there is in every battle, also when
# it leaves the battle's own calls alone
BATTLES_TOO = frozenset(
    {
        # every text: ActFunctionProvider.ViewMessage, BattleCommandSelectContentController.SetCommandNameText
        "MessageManager.GetMessage",
        # MessageWindow.StateUpdate, on every frame its scene is there
        "FadeMessageManager.UpdateController",
        "FadeMessageWindowController.EndWaitInit|NoneInit",
    }
)

# every way a hook goes in: Harmony's call, a native one, and those this reader cannot follow
TAKEN_IN = re.compile(r'<Compile\s+Include="([^"*]+)')
CALL = re.compile(r"\.\s*Patch\s*\(|\bCreateAndApply\s*\(")
UNREAD = re.compile(
    r"\[\s*Harmony\w*|\bPatchAll\b|\bPatchProcessor\b|\bCreateProcessor\b|\bCreateClassProcessor\b|\bReversePatch\b"
    r"|\bnew\s+(?:Native|Funchook|Dobby)?Detour\b"
)
SKIPPED = re.compile(r'//[^\n]*|/\*.*?\*/|(\$?@?"(?:\\.|[^"\\])*")', re.DOTALL)
TYPE = re.compile(r'\btypeof\(\s*([\w.]+)\s*\)|\bTypeByName\(\s*"([^"]+)"')
MEMBER = re.compile(r'\bnameof\(\s*(?:[\w.]+\.)?(\w+)\s*\)|"(\w+|\([^"]*\))"')
NAME = re.compile(r"(?<![\w.\"])([A-Za-z_]\w*)\b(?!\s*[(.\"])")
FINDS_ONE = re.compile(r"AccessTools\s*\.\s*(?:Declared)?(?:Method|Property\w+)\s*\(")
TAKES = re.compile(r"typeof\(\s*([\w.<>\[\]?]+)\s*\)")
FOLLOWED = 3  # how many variables deep a target is followed


class Hook(NamedTuple):
    owner: str  # the plugin's class
    target: str  # what of the game it hooks


class Line(NamedTuple):
    acts_on: tuple[str, ...]
    what: str  # what it does there, or why it is in no battle


def without_comments(source: str) -> str:
    return SKIPPED.sub(lambda m: m[1] or " ", source)


def arguments(source: str, start: int) -> list[str]:
    """The arguments of a call, ``start`` just behind its opening bracket."""
    out, depth, begun, quoted = [], 0, start, False
    for at in range(start, len(source)):
        c = source[at]
        if c == '"' and source[at - 1] != "\\":
            quoted = not quoted
        elif quoted:
            continue
        elif c in "([{":
            depth += 1
        elif c in ")]}" and depth:
            depth -= 1
        elif c == ")" or (c == "," and not depth):
            out.append(source[begun:at].strip())
            begun = at + 1
            if c == ")":
                return out
    return out


def given(source: str, name: str) -> str:
    """What a variable was last given before the end of ``source``: ``name = ...;`` or ``foreach (.. name in ...)`` or
    ``... is Type name``."""
    word = rf"\b{re.escape(name)}\b"
    found = [
        *re.finditer(rf"{word}\s*=(?![=>])\s*([^;]*);", source),
        *re.finditer(rf"\bforeach\s*\([^;{{}}]*?{word}[^;{{}}]*?\s+in\s+", source),
    ]
    found += re.finditer(rf"([^;{{}}]*)\bis\s+(?:not\s+)?[\w.?]+\s+{word}", source)
    if not found:
        return ""
    last = max(found, key=lambda m: m.start())
    if last.re.groups:
        return str(last[1])
    return " ".join(arguments(source, last.end()))


def split(asked: list[str]) -> list[str]:
    """What is asked of ``AccessTools``: the class and member, and which overload as one word, ``"(int, string)"``."""
    takes = [t for given in asked[2:] for t in TAKES.findall(given)]
    return [", ".join(asked[:2]), *([f'"({", ".join(takes)})"'] if takes else [])]


def followed(source: str, target: str, depth: int = FOLLOWED) -> str:
    """The target with what its variables were given behind it."""
    if call := FINDS_ONE.match(target):
        finds, *takes = split(arguments(target, call.end()))
        target = " ".join([finds, *takes])
    if not depth:
        return target
    names = dict.fromkeys(m[1] for m in NAME.finditer(target))
    values = [followed(source, v, depth - 1) for n in names if (v := given(source, n))]
    return " ".join([target, *values])


def named(source: str, target: str) -> tuple[list[str], str]:
    """The game's classes a hook names, and the hook's name."""
    whole = followed(source, target)
    types = list(dict.fromkeys(a or b for a, b in TYPE.findall(whole)))
    rest = TYPE.sub(" ", whole)
    members = list(dict.fromkeys(a or b for a, b in MEMBER.findall(rest)))
    if not types or not members:
        return [], f"? {' '.join(target.split())}"
    return types, f"{'|'.join(types)}.{'|'.join(members)}"


def hooks_in(owner: str, source: str) -> Iterator[tuple[Hook, bool]]:
    """Each hook of one file, and whether it can act in a battle as far as its classes tell."""
    source = without_comments(source)
    times: Counter[str] = Counter()
    for call in CALL.finditer(source):
        target = next(iter(arguments(source, call.end())), "")
        types, name = named(source[: call.start()], target)
        if "Patch" not in call[0]:
            name = f"native: {name}"
        times[name] += 1
        if times[name] > 1:
            name += f" #{times[name]}"
        yield Hook(owner, name), not types or not ELSEWHERE.issuperset(types)
    for other in UNREAD.finditer(source):
        yield Hook(owner, f"? {other[0]}"), True


def sources(plugin: Path) -> list[Path]:
    """The plugin's source: its folder's, and what its project file names (a folder's, or one file)."""
    projects = [p.read_text(encoding="utf-8-sig") for p in plugin.glob("*.csproj")]
    named = [f for text in projects for f in TAKEN_IN.findall(text)]
    files = []
    for folder in (plugin, *(plugin / f.replace("\\", "/") for f in named)):
        if folder.is_file():
            files.append(folder)
        files += [
            p
            for p in sorted(folder.rglob("*.cs"))
            if BUILT_FOLDERS.isdisjoint(p.relative_to(folder).parts)
        ]
    return files


def in_battle(plugin: Path = PLUGIN) -> list[Hook]:
    """The plugin's hooks that must have a line in the list."""
    files = sources(plugin)
    if not files:
        raise FileNotFoundError(f"no plugin source in {plugin}")
    return [
        hook
        for p in files
        for hook, judged in hooks_in(p.stem, p.read_text(encoding="utf-8-sig"))
        if judged
    ]


def listed(path: Path = LIST) -> dict[Hook, Line]:
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    out = {
        Hook(r["class"], r["hooks"]): Line(
            tuple(x.strip() for x in r["acts on"].split(",") if x.strip()),
            r["what"].strip(),
        )
        for r in rows
    }
    if len(out) != len(rows):
        raise ValueError(f"{path.name} names a hook twice")
    return out
