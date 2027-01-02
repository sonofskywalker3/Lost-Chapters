"""The records a check's list points to: the catalogue of differences and each row's verdict.

Both are kept beside the main working copy and are not in the repository, so the rows a list names can only be held
to them where they are; anywhere else that is a fault, not a pass (``soc_checks.py`` leaves the check out there, and
says so).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from soc_tally import Fault

CATALOGUE = "*/soul-of-chaos-differences.md"
# a fixed row names its verdict (one can serve several rows); any other's is in its own folder
VERDICT = "records/{}/verdict.md"
ROW = re.compile(r"^\|\s*([A-Z]\d+)\s*\|\s*(?:fixed:\s*([^\s|]+))?", re.MULTILINE)
MAIN_COPY = ("git", "rev-parse", "--path-format=absolute", "--git-common-dir")


def root() -> Path:
    """The main working copy, asked from any of its worktrees."""
    here = Path(__file__).resolve().parent
    said = subprocess.run(
        MAIN_COPY, check=False, cwd=here, capture_output=True, text=True
    )
    if said.returncode:
        raise FileNotFoundError(f"no working copy with records: {said.stderr.strip()}")
    return Path(said.stdout.strip()).parent


def catalogues(folder: Path) -> list[Path]:
    return [*folder.glob(CATALOGUE)]


def unshown(folder: Path, by: dict[str, str]) -> list[Fault]:
    """What is listed (each with the row it names) without a row of the catalogue that has a verdict."""
    files = catalogues(folder)
    if len(files) != 1:
        return [("records", f"{len(files)} catalogues of differences in {folder}")]
    text = files[0].read_text(encoding="utf-8")
    rows = {n: verdict or VERDICT.format(n.lower()) for n, verdict in ROW.findall(text)}
    faults = []
    for where, row in by.items():
        if not row:
            faults.append((where, "listed without the row that shows it"))
        elif row not in rows:
            faults.append((where, f"the row said to show it, {row}, does not exist"))
        elif not (folder / rows[row]).is_file():
            faults.append((where, f"the row said to show it, {row}, has no verdict"))
    return faults
