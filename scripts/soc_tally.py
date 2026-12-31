"""What a check of a built Soul of Chaos has compared, and what it found to differ.

A check that compared nothing has checked nothing: each names the kinds of thing it holds to the original when it
starts (``Tally("doors", "people")``), and a kind it never met is a fault of its own (``result``).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from functools import cache
from pathlib import Path
from typing import Any

import soc_languages_keys as keys
from soc_modwriter import mod_files

LOG = logging.getLogger("soc_tally")

Fault = tuple[str, str]  # where, and what is wrong
Result = tuple[list[Fault], str]  # the faults, and what was compared

# the inputs a check can ask for, beside the built mod
INPUTS = {
    "gba": "the ROM's extract",
    "rom": "the ROM",
    "export": "FF1 PR's export",
}


class Tally:
    def __init__(self, *kinds: str) -> None:
        self.compared: Counter[str] = Counter(dict.fromkeys(kinds, 0))
        self.faults: list[Fault] = []

    def hold(self, kind: str, where: str, got: Any, want: Any, what: str = "") -> bool:
        """One comparison: ``got`` is the built mod's, ``want`` the original's."""
        self.compared[kind] += 1
        if got == want:
            return True
        self.faults.append((where, f"{what or kind}: {got}, not {want}"))
        return False

    def wrong(self, where: str, what: str) -> None:
        self.faults.append((where, what))

    def result(self) -> Result:
        empty = [
            (kind, "nothing of this kind was compared")
            for kind, n in self.compared.items()
            if not n
        ]
        said = ", ".join(f"{n} {kind}" for kind, n in self.compared.items())
        return [*empty, *self.faults], said


@cache
def read(path: Path) -> Any:
    """A JSON file; asked for again, the same object (nothing here changes what it reads)."""
    return json.loads(path.read_text(encoding="utf-8-sig"))


def table(mod: Path, name: str) -> list[dict[str, str]]:
    """The mod's own rows of a table."""
    return list(keys.rows(mod, name))


def commands(gba: Path, event: str) -> list[dict[str, Any]]:
    """The commands of an event of the ROM's (its number in hex, or map_init_<map>)."""
    path = gba / "events" / f"{event}.json"
    return read(path)["commands"] if path.is_file() else []


def told(mod: Path, name: str) -> Any:
    """One of the files the plugin reads, at the mod's root; empty when the build wrote none."""
    path = mod / name
    return read(path) if path.is_file() else {}


def run(
    compare: Callable[..., Result],
    doc: str | None,
    needs: Sequence[str],
    argv: list[str] | None = None,
) -> int:
    """A check's command line: ``compare(mod, <needs>)``, what it compared, and its faults."""
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    p = argparse.ArgumentParser(description=(doc or "").splitlines()[0])
    p.add_argument("mod", type=mod_files, help="the built mod folder")
    for name in needs:
        p.add_argument(f"--{name}", type=Path, required=True, help=INPUTS[name])
    a = p.parse_args(argv)
    faults, said = compare(a.mod, *(getattr(a, name) for name in needs))
    LOG.info("compared: %s", said)
    for where, what in faults:
        LOG.error("%s: %s", where, what)
    LOG.info("%d differ", len(faults))
    return 1 if faults else 0
