"""Which of the workbench's scripts a pack's build runs, found by following their imports.

The package ships the files named in ``scripts.txt`` and no others. This tool says what that list has to
be; ``package.py`` refuses to pack when the two differ.

    uv run python installer/packaging/script_list.py [--write]
"""

from __future__ import annotations

import argparse
import ast
import logging
import sys
from collections.abc import Iterable
from pathlib import Path

log = logging.getLogger("script_list")

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
LIST_FILE = Path(__file__).with_name("scripts.txt")
# what the program itself starts or imports (installer/lost_chapters/building.py, finding.py)
STARTS = (
    "games.py",
    "pr_export.py",
    "soc_build.py",
    "legacy/common/rom.py",
    "legacy/ff1/__main__.py",
)


def imported(path: Path, scripts: Path) -> set[str]:
    """The modules a file imports, relative ones written out in full."""
    out: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                package = path.parents[node.level - 1].relative_to(scripts).parts
                module = ".".join([*package, *([module] if module else [])])
            out.add(module)
            out |= {f"{module}.{a.name}" for a in node.names}
    return out


def module_file(module: str, scripts: Path) -> Path | None:
    place = scripts.joinpath(*module.split("."))
    for path in (place.with_suffix(".py"), place / "__init__.py"):
        if path.is_file():
            return path
    return None


def follow(
    starts: Iterable[str], scripts: Path = SCRIPTS
) -> tuple[list[str], set[str]]:
    """The files reached from ``starts`` (as posix names) and the modules that come from elsewhere."""
    todo = [scripts / s for s in starts]
    seen: set[Path] = set()
    outside: set[str] = set()
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        for folder in path.parents:
            if folder == scripts:
                break
            if (folder / "__init__.py").is_file():
                todo.append(folder / "__init__.py")
        for module in imported(path, scripts):
            found = module_file(module, scripts)
            if found:
                todo.append(found)
            elif module_file(module.split(".")[0], scripts) is None:
                outside.add(module)
    return sorted(p.relative_to(scripts).as_posix() for p in seen), outside


def listed(path: Path = LIST_FILE) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [n for n in lines if n and not n.startswith("#")]


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true", help=f"write {LIST_FILE.name}")
    a = ap.parse_args(argv)
    files, outside = follow(STARTS)
    if a.write:
        head = "# The scripts the package ships: script_list.py --write\n"
        LIST_FILE.write_text(head + "\n".join(files) + "\n", encoding="utf-8")
    log.info("%d files\n%s", len(files), "\n".join(files))
    log.info("from elsewhere: %s", " ".join(sorted(outside)))
    if a.write:
        return 0
    return 0 if files == listed() else 1


if __name__ == "__main__":
    sys.exit(main())
