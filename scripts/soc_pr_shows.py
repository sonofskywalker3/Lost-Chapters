"""What FF1 PR's own event scripts already show: their animations and mnemonics, by kind.

Run it before a design says "PR has no ..." (a spin, a hop, raised arms, a chest
opened from a script): FF1 PR's scripts already play many such scenes, and a translation should use
FF1 PR's own way first (the inns' hop is ``Move ... Jump_banzai``, the party's turn on the spot is
``kaiten``, an event opens a chest with ``TreasureBox``).

It reads every event script (``sc_*.json``) under the game's extract and lists, for each kind
(turn, hop, arms up, chest, ...):
  - the animations a script defines (its ``Animations`` block) or plays (the name in sValues[0] of
    PlayAnim, CueAnim, Move, MoveTo, SetPos), classified by their name, and by their frames for
    turns (three or more facings) and raised arms (a ``HandUp`` frame);
  - the mnemonics that do that kind of thing (``TreasureBox``, ``Shake``, ``Orient``, ...).
Each name comes with how often a mnemonic runs it (0: defined, never run), its script count and a
few script ids (``<map folder>/<script>``), so the scene can be read in the game's own script; a name
put in a kind by its frames, not its name, says so. The kinds are candidates found by name: open the
script before building on one. Names no pattern knows are listed under ``unclassified`` (also with
``--kind``): read those too before writing "PR has no ...".

    uv run python scripts/soc_pr_shows.py [--export games/ff1-store/export] [--kind turn] [-n 5]

Read-only; the extract is never committed.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger("soc_pr_shows")

ROOT = Path(__file__).resolve().parent.parent
MAIN = ROOT.parent.parent if ROOT.parent.name == ".worktrees" else ROOT
PR_EXPORT = MAIN / "games" / "ff1-store" / "export"
SCRIPT_GLOB = "**/Res/Map/*/*/sc_*.json"
EXAMPLES = 4  # script ids shown per name
UNCLASSIFIED = "unclassified"
NAME_OPERAND = 0  # sValues index holding the animation name
# mnemonics whose sValues[NAME_OPERAND] names an animation of the entity they move or play
ANIM_MNEMONICS = frozenset({"PlayAnim", "CueAnim", "Move", "MoveTo", "SetPos"})

WORD = r"(?<![a-z])"  # a pattern at a word's start: TurnL and turn_back, not return; hop, not shop
# kind -> animation name pattern (case ignored; FF1 PR names are English, romaji or Japanese,
# misspellings included: bamzai, bannzai, Slaw)
ANIM_KINDS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (kind, re.compile(pattern, re.IGNORECASE))
    for kind, pattern in (
        ("turn", rf"rotat|kaiten|revival|{WORD}turn|spin|回転"),
        ("hop", rf"jump|{WORD}hop|跳"),
        ("arms up", r"bann?zai|bamzai|hand_?up|万歳"),
        ("chest", r"treasure|chest|open|^get\b|box|^put$|宝"),
        ("nod", r"nod|頷"),
        ("look", r"look|front"),
        ("walk or face", r"^walk|slawwalk|^default$|^left$|^right$|^up$|^down$"),
        ("flash or shine", r"flash|shin|blink|光"),
        ("surprise", r"surpris|驚"),
        ("laugh", r"laugh|笑"),
        ("fall, dive or crouch", r"fall|dive|surface|crouch|kneel|sink"),
        ("float", r"float|プカプカ|ぷくぷく"),
        ("attack", r"attack"),
        ("fly", r"fly|bat|羽ばた"),
    )
)
# frames that show a kind whatever the animation is called (Jump_banzai's one frame is RightHandUp_00)
FRAME_KINDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("arms up", re.compile(r"handup|banzai", re.IGNORECASE)),
)
# a facing frame -> the facing (WalkL flipped faces right)
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
FACING_FRAME = re.compile(r"^(Default|WalkL|WalkR|WalkB)_\d+$")
TURN_FACINGS = 3  # an animation through this many facings turns round (kaiten: 4); read it to see how
TURN = "turn"

# mnemonic -> kind of thing it shows (exact names; ``Jump`` is a script goto, not a hop)
MNEMONIC_KINDS: dict[str, str] = {
    "TreasureBox": "chest",
    "GetItem": "chest",  # an item received, chest or not
    "Orient": "walk or face",
    "LookAt": "walk or face",
    "Move": "walk or face",
    "MoveTo": "walk or face",
    "Route": "walk or face",
    "SetPos": "place, show or hide",
    "Show": "place, show or hide",
    "Hide": "place, show or hide",
    "HideMob": "place, show or hide",
    "RestoreMob": "place, show or hide",
    "HidePlayer": "place, show or hide",
    "Shake": "screen",
    "Flash": "screen",
    "ColorFade": "screen",
    "FadeIn": "screen",
    "FadeOut": "screen",
    "ChangeView": "screen",
    "PlayAnim": "animation",
    "CueAnim": "animation",
    "PlaySE": "sound",
    "SyncSE": "sound",
    "StopSE": "sound",
    "PlayBGM": "music",
    "StopBGM": "music",
    "PauseBGM": "music",
    "SyncBGM": "music",
    "ReplayBgm": "music",
    "SetVolume": "music",
    "Msg": "message",
    "MsgFunfare": "message",
    "MsgClose": "message",
    "Select": "message",
    "RecoveryHP": "heal",
    "RecoveryMP": "heal",
    "RemoveCondition": "heal",
    "Encount": "battle",
    "EncountBoss": "battle",
    "ChangeMap": "map",
    "CastTelepo": "map",
    "SysCall": "system call",
}


@dataclass
class Uses:
    """One name's uses: how often a mnemonic runs it, and the scripts that define or run it."""

    count: int = 0
    scripts: list[str] = field(default_factory=list)
    by_frames: bool = False  # classified by its frames, not its name

    def add(self, script: str, run: bool = True) -> None:
        self.count += run
        if script not in self.scripts:
            self.scripts.append(script)


@dataclass
class Shows:
    """kind -> name -> uses, for animations and for mnemonics."""

    anims: dict[str, dict[str, Uses]] = field(default_factory=lambda: defaultdict(dict))
    mnemonics: dict[str, dict[str, Uses]] = field(
        default_factory=lambda: defaultdict(dict)
    )

    def kinds(self) -> list[str]:
        known = [k for k, _ in ANIM_KINDS] + sorted(set(MNEMONIC_KINDS.values()))
        seen = set(self.anims) | set(self.mnemonics)
        ordered = list(dict.fromkeys(k for k in known if k in seen))
        return ordered + ([UNCLASSIFIED] if UNCLASSIFIED in seen else [])


def clean(text: Any) -> str:
    """A name without the stray control characters and spaces FF1 PR's scripts carry ('\\rrotation')."""
    return CONTROL.sub("", str(text or "")).strip()


def name_kinds(name: str) -> list[str]:
    """The kinds an animation's name shows."""
    return [kind for kind, pattern in ANIM_KINDS if pattern.search(name)]


def frame_kinds(frames: list[str]) -> list[str]:
    """The kinds an animation's frames show, whatever it is called."""
    kinds = [kind for f in frames for kind, pattern in FRAME_KINDS if pattern.search(f)]
    facings = {m.group(1) for f in frames if (m := FACING_FRAME.match(f))}
    if len(facings) >= TURN_FACINGS:
        kinds.append(TURN)
    return list(dict.fromkeys(kinds))


def anim_kinds(name: str, frames: list[str] | None = None) -> list[str]:
    """The kinds an animation shows, from its name and (when the script defines it) its frames."""
    kinds = name_kinds(name) + frame_kinds(frames or [])
    return list(dict.fromkeys(kinds)) or [UNCLASSIFIED]


def _frame_names(anim: dict[str, Any]) -> list[str]:
    return [clean(f.get("sprite_name")) for f in anim.get("frames") or [] if f]


def read_script(path: Path, shows: Shows) -> None:
    """Add one script's animations and mnemonics to ``shows``."""
    script = f"{path.parent.name}/{path.stem}"  # the same sc_ name can sit in two map folders
    data = json.loads(path.read_text(encoding="utf-8"))
    defined: dict[str, list[str]] = {}
    for anim in data.get("Animations") or []:
        name = clean(anim.get("name"))
        if name:
            defined.setdefault(name, []).extend(_frame_names(anim))
    kinds_of = {name: anim_kinds(name, frames) for name, frames in defined.items()}
    for name, kinds in kinds_of.items():
        by_frames = set(frame_kinds(defined[name])) - set(name_kinds(name))
        for kind in kinds:
            uses = shows.anims[kind].setdefault(name, Uses())
            uses.add(script, run=False)
            uses.by_frames |= kind in by_frames
    for m in data.get("Mnemonics") or []:
        op = clean(m.get("mnemonic"))
        kind = MNEMONIC_KINDS.get(op)
        if kind:
            shows.mnemonics[kind].setdefault(op, Uses()).add(script)
        if op not in ANIM_MNEMONICS:
            continue
        values = (m.get("operands") or {}).get("sValues") or []
        name = clean(values[NAME_OPERAND]) if len(values) > NAME_OPERAND else ""
        if not name:
            continue
        # a name the script defines is classified with its frames; others by the name alone
        for anim_kind in kinds_of.get(name) or anim_kinds(name):
            shows.anims[anim_kind].setdefault(name, Uses()).add(script)


def survey(export: Path) -> Shows:
    """Every event script under ``export``, read into kinds."""
    shows = Shows()
    paths = sorted(export.glob(SCRIPT_GLOB))
    for path in paths:
        read_script(path, shows)
    log.info("%d event scripts read under %s", len(paths), export)
    return shows


def _line(name: str, uses: Uses, examples: int) -> str:
    more = len(uses.scripts) - examples
    ids = ", ".join(uses.scripts[:examples]) + (f" (+{more} more)" if more > 0 else "")
    how = " (by its frames)" if uses.by_frames else ""
    return f"    {name!r}{how} run x{uses.count}, {len(uses.scripts)} scripts: {ids}"


def report(
    shows: Shows, kind: str | None = None, examples: int = EXAMPLES
) -> list[str]:
    """Report lines, kind by kind, each name by use count then name. One kind comes with the
    unclassified names too: a name no pattern knows may still show it."""
    out: list[str] = []
    for k in shows.kinds():
        if kind and k not in (kind, UNCLASSIFIED):
            continue
        out.append(k)
        for label, table in (
            ("animations", shows.anims),
            ("mnemonics", shows.mnemonics),
        ):
            names = table.get(k, {})
            if not names:
                continue
            out.append(f"  {label}:")
            for name, uses in sorted(
                names.items(), key=lambda nu: (-nu[1].count, nu[0])
            ):
                out.append(_line(name, uses, examples))
    return out


def known_kinds() -> list[str]:
    """Every kind the tables can give."""
    kinds = [k for k, _ in ANIM_KINDS] + [k for k, _ in FRAME_KINDS] + [TURN]
    return list(
        dict.fromkeys(kinds + sorted(set(MNEMONIC_KINDS.values())) + [UNCLASSIFIED])
    )


def _examples(text: str) -> int:
    n = int(text)
    if n < 0:
        raise argparse.ArgumentTypeError("0 or more (0: counts only)")
    return n


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--export", type=Path, default=PR_EXPORT, help="FF1 PR's extract")
    p.add_argument("--kind", help="only this kind (e.g. turn, hop, 'arms up', chest)")
    p.add_argument(
        "-n", "--examples", type=_examples, default=EXAMPLES, help="script ids per name"
    )
    a = p.parse_args(argv)
    if a.kind and a.kind not in known_kinds():
        log.error("no kind %r; kinds: %s", a.kind, ", ".join(known_kinds()))
        return 2
    if not any(a.export.glob(SCRIPT_GLOB)):
        log.error("no event scripts under %s", a.export)
        return 1
    shows = survey(a.export)
    lines = report(shows, a.kind, a.examples)
    if a.kind and a.kind not in shows.kinds():
        log.warning(
            "nothing classified as %r: read the unclassified names below", a.kind
        )
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
