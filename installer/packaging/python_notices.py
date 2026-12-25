"""Copies the licences of Python and of the installed packages into the package's notices. Started by package.py."""

from __future__ import annotations

import shutil
import sys
from importlib import metadata
from pathlib import Path

# the project's own dependencies and what they bring (uv.lock), without the replaced fmod_toolkit
SHIPPED = (
    *("archspec", "astc-encoder-py", "attrs", "brotli", "etcpak", "filelock"),
    *("fsspec", "lz4", "numpy", "pillow", "texture2ddecoder", "tpk-ar", "unitypy"),
)
LEGAL = ("licen", "copying", "notice", "copyright")


def main(target: Path) -> int:
    base = Path(sys.base_prefix) / "LICENSE.txt"
    shutil.copyfile(base, target / "Python-LICENSE.txt")
    for name in SHIPPED:
        found = 0
        for file in metadata.files(name) or []:
            inside = [p.lower() for p in file.parts]
            if not inside[0].endswith(".dist-info") or not any(
                word in part for part in inside[1:] for word in LEGAL
            ):
                continue
            place = target / "python" / name / "_".join(file.parts[1:])
            place.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file.locate(), place)
            found += 1
        if not found:
            raise SystemExit(f"no licence found for {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
