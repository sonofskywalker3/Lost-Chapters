"""Run every comparison of a built Soul of Chaos with the ROM it was built from.

    uv run python scripts/soc_checks.py <mod> --rom <ROM> --gba <its extract> --export <FF1 PR's export> [--logs <folder>]

Each of ``CHECKS`` is a script of its own that says what it compares; here they run side by side, against
the ROM and the extract the build was made from, whichever release that is. Exit 1 when one of them failed, with
what it said at the end; ``--logs`` keeps everything each said (it can hold the game's text: keep it out of
git). It refuses an extract of another ROM than the one given.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import logging
import subprocess
import sys
import tempfile
from pathlib import Path

LOG = logging.getLogger("soc_checks")
HERE = Path(__file__).resolve().parent
LAST_LINES = 5
OK, FAILED, UNUSABLE = 0, 1, 2

MOD, ROM, GBA, EXPORT = "{mod}", "{rom}", "{gba}", "{export}"
CHECKS: dict[str, tuple[str, ...]] = {
    "events": ("soc_event_cmp.py", MOD, "--gba", GBA, "--strict"),
    "event layouts": ("soc_event_audit.py", MOD, "--pr", EXPORT, "--strict"),
    "world doors": (
        "soc_world_doors_cmp.py",
        *("--export", EXPORT, "--gba", GBA, "--built", MOD),
    ),
    "habitats": ("soc_habitat_cmp.py", "--export", EXPORT, "--built", MOD),
    "gear ranking": ("soc_gear_rank.py", MOD, "--export", EXPORT),
    "deeds": ("soc_deeds_cmp.py", MOD, "--gba", GBA, "--rom", ROM),
    "ways and shops": (
        "soc_ways_cmp.py",
        *(MOD, "--gba", GBA, "--rom", ROM, "--export", EXPORT),
    ),
    "numbers": (
        "soc_numbers_cmp.py",
        *(MOD, "--gba", GBA, "--rom", ROM, "--export", EXPORT),
    ),
    "flags": ("soc_flags.py", "--export", EXPORT, "--built", MOD),
    "encounter odds": ("soc_odds_cmp.py", MOD, "--rom", ROM),
    "canoe floors": ("soc_canoe_cmp.py", MOD, "--rom", ROM),
    "languages": (
        "soc_languages_check.py",
        *("--mod", MOD, "--gba", GBA, "--export", EXPORT, "--rom", ROM),
    ),
    "scripts and chests": ("soc_things_cmp.py", MOD, "--gba", GBA),
    "dungeon doors": (
        "soc_locks_cmp.py",
        *(MOD, "--gba", GBA, "--rom", ROM, "--export", EXPORT),
    ),
    "floors' start": ("soc_startup_cmp.py", MOD, "--gba", GBA),
    "people": (
        "soc_people_cmp.py",
        *(MOD, "--gba", GBA, "--rom", ROM, "--export", EXPORT),
    ),
    "what the plugin is told": (
        "soc_told_cmp.py",
        *(MOD, "--gba", GBA, "--rom", ROM),
    ),
    "what the plugin is told of gear": (
        "soc_told_gear_cmp.py",
        *(MOD, "--gba", GBA, "--export", EXPORT),
    ),
    "gear": (
        "soc_gear_cmp.py",
        *(MOD, "--gba", GBA, "--export", EXPORT),
    ),
    "monsters": (
        "soc_monsters_cmp.py",
        *(MOD, "--gba", GBA, "--export", EXPORT),
    ),
    "hands at the monsters": ("soc_hand_cmp.py", MOD, "--gba", GBA, "--export", EXPORT),
    "fights": (
        "soc_fights_cmp.py",
        *(MOD, "--gba", GBA, "--rom", ROM, "--export", EXPORT),
    ),
    "scenery": (
        "soc_scenery_cmp.py",
        *(MOD, "--gba", GBA, "--rom", ROM, "--export", EXPORT),
    ),
    "floors": (
        "soc_floor_cmp.py",
        *(MOD, "--gba", GBA, "--export", EXPORT),
    ),
    "maps' settings and lists": (
        "soc_lists_cmp.py",
        *(MOD, "--gba", GBA, "--export", EXPORT),
    ),
    "packages": ("soc_package_cmp.py", *(MOD, "--export", EXPORT)),
}

# held to the records of what was seen in the game, which are beside the workbench's main copy only
RECORDED = {"used in a battle": ("soc_used_cmp.py", MOD, "--export", EXPORT)}


def without_records() -> str:
    """Why the checks of ``RECORDED`` cannot run in this copy; empty when they can."""
    try:
        import soc_records

        found = soc_records.catalogues(soc_records.root())
    except (ImportError, OSError) as e:
        return str(e)
    return "" if found else "no catalogue of differences beside this copy"


def command(check: tuple[str, ...], values: dict[str, Path]) -> list[str]:
    """The arguments of one check, its script's full path first."""
    script, *rest = check
    given = {"{" + k + "}": str(v) for k, v in values.items()}
    return [str(HERE / script), *(given.get(arg, arg) for arg in rest)]


def extract_is_of(rom: Path, gba: Path) -> bool:
    manifest = json.loads((gba / "manifest.json").read_text(encoding="utf-8"))
    return manifest["source"]["sha1"] == hashlib.sha1(rom.read_bytes()).hexdigest()


def run(name: str, values: dict[str, Path]) -> tuple[int, str]:
    done = subprocess.run(
        [sys.executable, "-X", "utf8", *command((CHECKS | RECORDED)[name], values)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        check=False,
    )
    return done.returncode, done.stdout


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("mod", type=Path, help="the built mod")
    p.add_argument("--rom", type=Path, required=True, help="the ROM it was built from")
    p.add_argument("--gba", type=Path, required=True, help="that ROM's extract")
    p.add_argument("--export", type=Path, required=True)
    p.add_argument("--logs", type=Path, help="keep what each check said here")
    a = p.parse_args(argv)
    if not extract_is_of(a.rom, a.gba):
        LOG.error("%s is not the extract of %s", a.gba, a.rom.name)
        return UNUSABLE
    names = [*CHECKS]
    if why := without_records():
        LOG.info("skipped, no records here (%s): %s", why, ", ".join(RECORDED))
    else:
        names += RECORDED
    failed = []
    with tempfile.TemporaryDirectory() as scratch:
        logs = a.logs or Path(scratch)
        logs.mkdir(parents=True, exist_ok=True)
        values = {"mod": a.mod, "rom": a.rom, "gba": a.gba, "export": a.export}
        with concurrent.futures.ThreadPoolExecutor() as pool:
            results = pool.map(lambda name: run(name, values), names)
            for name, (code, said) in zip(names, results, strict=True):
                (logs / f"{name}.txt").write_text(said, encoding="utf-8")
                LOG.info(
                    "%-18s %s", name, "passed" if code == OK else f"FAILED ({code})"
                )
                if code != OK:
                    failed.append(name)
                    LOG.error("%s", "\n".join(said.splitlines()[-LAST_LINES:]))
    LOG.info("%d of %d checks passed", len(names) - len(failed), len(names))
    return FAILED if failed else OK


if __name__ == "__main__":
    sys.exit(main())
