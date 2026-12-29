"""What a Dawn of Souls chest or event gives, as FF1 Pixel Remaster content ids.

The PR's ``content`` table gives every item, weapon and armour a content id (FF1 PR 1.2.1.0:
type 1 item, 2 weapon, 3 armour), named by a text key. Dawn of Souls content is matched to it by its
number (``soc_names``), which says the name the build knows it by; what the PR lacks is listed so the
builder can add rows for it (``soc_items``).
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import soc_inputs

if TYPE_CHECKING:
    import soc_names

MASTER_DIR = Path("master") / "Assets/GameAssets/Serial/Data/Master"
CONTENT_TYPES = {"item": "1", "weapon": "2", "armor": "3"}
GIL = "gil"
GIL_CONTENT_ID = 1  # content 1 is gil (type 5); a chest's content_num is the amount
MARKUP = re.compile(r"<[^>]*>")
# Dawn of Souls and PR names for the same thing that differ in more than punctuation
ALIASES: dict[str, str] = {}


def norm(name: str) -> str:
    """A name as compared: no icon markup, case, apostrophes, hyphens or dots."""
    s = MARKUP.sub("", name).lower()
    for ch in "'.":
        s = s.replace(ch, "")
    s = s.replace("-", " ").strip()
    return ALIASES.get(s, s)


def read_text(export: Path, lang: str = "en") -> dict[str, str]:
    """Every text line of one language in the export's text group."""
    out: dict[str, str] = {}
    for group, folder in soc_inputs.text_groups(export):
        d = export / group / soc_inputs.TEXT_DATA / folder
        for path in soc_inputs.need_some(d, f"*_{lang}.txt"):
            for line in path.read_text(encoding="utf-8").splitlines():
                if "\t" in line:
                    k, v = line.split("\t", 1)
                    out[k] = v
    return out


@dataclass
class Contents:
    """(type, normalised name) -> PR content id, and what was asked for but is missing."""

    ids: dict[tuple[str, str], int]
    missing: dict[tuple[str, int], str] = field(default_factory=dict)
    # what the build calls each of the ROM's things (None: what the record calls it)
    known: soc_names.Names | None = None

    def add(self, kind: str, name: str, content_id: int) -> None:
        self.ids[(CONTENT_TYPES[kind], norm(name))] = content_id

    def lookup(self, c: dict[str, Any]) -> tuple[int, int] | None:
        """(content id, count) for a GBA content record, or None when the PR lacks it."""
        if c["type"] == GIL:
            return GIL_CONTENT_ID, c["amount"]
        name = c["name"]
        if self.known is not None and "own_name" not in c:  # not from soc_names.read
            name = self.known.known_as(c["type"], c["id"]) or name
        key = (CONTENT_TYPES[c["type"]], norm(name))
        if key not in self.ids:
            self.missing[(c["type"], c["id"])] = c["name"]
            return None
        return self.ids[key], 1


def pr_contents(
    header: list[str], rows: list[list[str]], text: dict[str, str]
) -> Contents:
    col = {h: i for i, h in enumerate(header)}
    ids: dict[tuple[str, str], int] = {}
    for r in rows:
        kind = r[col["type_id"]]
        if kind not in CONTENT_TYPES.values():
            continue
        name = text.get(r[col["mes_id_name"]])
        if name:
            ids.setdefault((kind, norm(name)), int(r[col["id"]]))
    return Contents(ids)


def load(export: Path) -> Contents:
    with (export / MASTER_DIR / "content.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    import soc_names

    out = pr_contents(rows[0], rows[1:], read_text(export))
    out.known = soc_names.names(export)
    return out
