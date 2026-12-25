"""Entry point for ``python -m legacy.ff1`` and for ``python scripts/legacy/ff1``."""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):
    # Started by path: put ``scripts`` on the import path so that ``legacy`` resolves.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from legacy.ff1.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
