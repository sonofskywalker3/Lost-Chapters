"""Write extractor output: stable JSON, and a manifest that records which dump it came from."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .rom import RomSpec

MANIFEST_NAME = "manifest.json"
FORMAT_VERSION = 1


def write_json(path: Path, value: Any) -> None:
    """Write JSON with a fixed layout so that two runs on the same dump give identical files."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, indent=1, ensure_ascii=False, sort_keys=False)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


def write_manifest(
    out_dir: Path,
    spec: RomSpec,
    game: str,
    counts: dict[str, int],
    languages: tuple[str, ...] = (),
) -> None:
    """Record the source dump, the languages of its text (the first is the one names and lines are
    written in) where the extractor knows several releases, and how many records of each kind were
    written."""
    write_json(
        out_dir / MANIFEST_NAME,
        {
            "format": FORMAT_VERSION,
            "game": game,
            "source": {"key": spec.key, "sha1": spec.sha1},
            **({"languages": list(languages)} if languages else {}),
            "counts": counts,
        },
    )
