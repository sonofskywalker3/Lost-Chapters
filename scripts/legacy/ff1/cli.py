"""The ``extract`` command: identify the dump, run the wanted extractors, write the manifest."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable
from pathlib import Path

from legacy.common.binary import Rom
from legacy.common.errors import LegacyError
from legacy.common.output import write_manifest
from legacy.common.rom import identify

from . import (
    battle_backgrounds,
    clouds,
    extract_maps,
    extract_tables,
    field_sprites,
    text_langs,
)

log = logging.getLogger(__name__)

GAME = "ff1"
GBA_KEY = "ff12_gba_us"
PSP_KEY = "ff1_psp_us"
# dumps read for their text only: the other languages of the mod's lines (text_langs)
TEXT_ONLY_KEYS = ("ff12_gba_eu", "ff12_gba_jp")
PSP_FOLDER = "psp"
EXIT_OK = 0
EXIT_FAILED = 1

GbaStep = Callable[[Rom, Path, bool], dict[str, int]]
# Kind name -> the function that writes it. Order is the order they run in.
GBA_KINDS: dict[str, GbaStep] = {
    "maps": extract_maps.write_maps_and_tilesets,
    "events": lambda rom, out, _all: extract_maps.write_events_and_text(rom, out),
    "battles": extract_tables.write_battle_data,
    "items": extract_tables.write_item_data,
    "dungeons": lambda rom, out, _all: extract_tables.write_dungeons(rom, out),
    "sprites": extract_tables.write_sprites,
    "field_sprites": field_sprites.write_field_sprites,
    "battle_backgrounds": battle_backgrounds.write_battle_backgrounds,
    "clouds": clouds.write_clouds,
    "languages": lambda rom, out, _all: text_langs.write_languages(
        rom.data, text_langs.US_SHA1, out
    ),
}


def extract_gba(
    rom_path: Path, out_dir: Path, only: frozenset[str] | None, everything: bool
) -> dict[str, int]:
    """Run the GBA extractors and return the number of records written per kind."""
    rom = Rom(rom_path.read_bytes())
    counts: dict[str, int] = {}
    for kind, step in GBA_KINDS.items():
        if only is None or kind in only:
            log.info("extracting %s", kind)
            counts.update(step(rom, out_dir, everything))
    return counts


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="legacy.ff1",
        description="Extract the extra content of Final Fantasy I from a GBA ROM or PSP ISO.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    extract = commands.add_parser("extract", help="write JSON and PNG files")
    extract.add_argument(
        "rom",
        type=Path,
        help="Dawn of Souls (USA) ROM or the PSP ISO; the European and Japanese ROMs give "
        "their text only (kind 'languages')",
    )
    extract.add_argument("out_dir", type=Path)
    extract.add_argument(
        "--only",
        default="",
        help="comma-separated kinds; GBA: " + ",".join(GBA_KINDS) + "; PSP: see psp.py",
    )
    extract.add_argument(
        "--all",
        action="store_true",
        help="GBA: also write the base game's maps, monsters, equipment and spells",
    )
    return parser


def main(argv: list[str]) -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    args = build_parser().parse_args(argv)
    only = frozenset(kind for kind in args.only.split(",") if kind) or None
    try:
        spec = identify(args.rom)
        if spec.key == GBA_KEY:
            unknown = (only or frozenset()) - GBA_KINDS.keys()
            if unknown:
                raise LegacyError(f"unknown kind(s): {', '.join(sorted(unknown))}")
            counts = extract_gba(args.rom, args.out_dir, only, args.all)
            write_manifest(args.out_dir, spec, GAME, counts)
        elif spec.key in TEXT_ONLY_KEYS:
            if only and only != {"languages"}:
                raise LegacyError(f"{spec.title} gives only the kind 'languages'")
            counts = text_langs.write_languages(
                args.rom.read_bytes(), spec.sha1, args.out_dir
            )
        elif spec.key == PSP_KEY:
            from . import psp  # imported here so the GBA side does not depend on it

            counts = psp.extract_psp(args.rom, args.out_dir, only)
            write_manifest(args.out_dir / PSP_FOLDER, spec, GAME, counts)
        else:
            raise LegacyError(f"{spec.title} is not a Final Fantasy I dump")
    except LegacyError as error:
        log.error("%s", error)
        return EXIT_FAILED
    summary = ", ".join(f"{kind} {count}" for kind, count in counts.items())
    print(f"{spec.key}: {summary}")
    return EXIT_OK
