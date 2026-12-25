"""Extract the PSP-only content of Final Fantasy (20th Anniversary Edition, USA) from its ISO.

Everything is written under ``<out>/psp``:

* ``monsters.json``, ``ai/<id>.json``, ``abilities.json`` : the eight superboss rows (ids
  0xC3-0xCA), their AI rows and every spell or ability those rows use;
* ``weapons.json``, ``armor.json`` : the eight PSP-only equipment pieces;
* ``formations.json`` : the formations added for the PSP-only dungeon;
* ``labyrinth.json`` : the dungeon's map records and the list of what is code-driven;
* ``maps/<name>.json`` and ``.png``, ``tilesets/<package>.png`` : its 48 floor grids;
* ``text/<bundle>.json`` : its message bundles;
* ``sprites/monsters/<id>.png`` and ``sprites/monsters/index.json`` : battle art of every Soul of
  Chaos monster and boss and of the superboss, at twice the Game Boy Advance scale.

File names use the monster id as two lower-case hex digits.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from legacy.common import output, rom
from legacy.common.errors import FormatError

from . import psp_gfx, psp_labyrinth, psp_tables, psp_text
from .psp_archive import Dpk
from .psp_iso import IsoImage

log = logging.getLogger(__name__)

ROM_KEY = "ff1_psp_us"
OUTPUT_FOLDER = "psp"
BOOT_PATH = "PSP_GAME/SYSDIR/BOOT.BIN"
ARCHIVE_PATH = "PSP_GAME/USRDIR/data/ff1psp.dpk"
KIND_MONSTERS = "monsters"
KIND_EQUIPMENT = "equipment"
KIND_SPRITES = "sprites"
KIND_MAPS = "maps"
KIND_TEXT = "text"
KIND_LABYRINTH = "labyrinth"
PSP_KINDS: tuple[str, ...] = (
    KIND_MONSTERS,
    KIND_EQUIPMENT,
    KIND_SPRITES,
    KIND_MAPS,
    KIND_TEXT,
    KIND_LABYRINTH,
)
# Packages holding the string banks that name table rows (English).
ITEM_TEXT_PACKAGE = "FM_EXTERN12US.PCK"
MONSTER_TEXT_PACKAGE = "FM_MON_BOOKUS.PCK"
BATTLE_TEXT_PACKAGE = "FONT_BATTLEUS.PCK"
LABYRINTH_TEXT_PACKAGE = re.compile(r"^USEVMNEW\d+\.PCK$")
# Battle art is extracted for the monsters the Advance base game does not have.
FIRST_EXTRA_MONSTER = 0x80
SPRITE_SCALE_NOTE = "PSP art is drawn at twice the Game Boy Advance sprite scale"


def monster_file_stem(monster_id: int) -> str:
    return f"{monster_id:02x}"


def load_names(dpk: Dpk) -> psp_tables.Names:
    items = psp_text.read_package_text(dpk.load_pck(ITEM_TEXT_PACKAGE))
    monsters = psp_text.read_package_text(dpk.load_pck(MONSTER_TEXT_PACKAGE))
    battle = psp_text.read_package_text(dpk.load_pck(BATTLE_TEXT_PACKAGE))
    try:
        return psp_tables.Names(
            monsters=monsters["MONSTER_NAME"],
            spells=items["MAGIC_NAME"],
            abilities=battle["MONSTER_ATTACK"],
            weapons=items["WEAPON_NAME"],
            armor=items["ARMOR_NAME"],
        )
    except KeyError as exc:
        raise FormatError(f"name bank {exc} is missing from the archive") from exc


def _extract_monsters(
    boot: bytes, names: psp_tables.Names, out: Path
) -> dict[str, int]:
    ids = range(psp_tables.FIRST_PSP_ONLY_MONSTER, psp_tables.MONSTER_COUNT)
    monsters = [psp_tables.read_monster(boot, names, i) for i in ids]
    used: set[int] = set()
    for monster_id in ids:
        ai = psp_tables.read_ai(boot, names, monster_id)
        used.update(entry["id"] for entry in ai["spells"] + ai["abilities"])
        output.write_json(out / "ai" / f"{monster_file_stem(monster_id)}.json", ai)
    abilities = [psp_tables.read_spell(boot, names, i) for i in sorted(used)]
    # The one ability the PSP release adds to the table is not in any AI row; keep it too.
    last = psp_tables.FIRST_ABILITY_SPELL_ID + len(names.abilities) - 1
    if last not in used:
        abilities.append(psp_tables.read_spell(boot, names, last))
    output.write_json(out / "monsters.json", monsters)
    output.write_json(out / "abilities.json", abilities)
    return {
        "psp_monsters": len(monsters),
        "psp_ai": len(monsters),
        "psp_abilities": len(abilities),
    }


def _extract_equipment(
    boot: bytes, names: psp_tables.Names, out: Path
) -> dict[str, int]:
    weapons = [
        psp_tables.read_weapon(boot, names, i)
        for i in psp_tables.psp_only_weapon_ids(boot)
    ]
    armor = [
        psp_tables.read_armor(boot, names, i)
        for i in psp_tables.psp_only_armor_ids(boot)
    ]
    output.write_json(out / "weapons.json", weapons)
    output.write_json(out / "armor.json", armor)
    return {"psp_weapons": len(weapons), "psp_armor": len(armor)}


def _extract_sprites(dpk: Dpk, out: Path) -> dict[str, int]:
    folder = out / "sprites" / "monsters"
    folder.mkdir(parents=True, exist_ok=True)
    index: list[dict[str, Any]] = []
    for package in dpk.names():
        monster_id = psp_gfx.monster_id_for(package)
        if monster_id is None or monster_id < FIRST_EXTRA_MONSTER:
            continue
        stem = package[: -len(".PCK")]
        files = dpk.load_pck(package)
        picture = files.get(stem + ".GIM")
        if picture is None:
            raise FormatError(f"{package} has no picture {stem}.GIM")
        image = psp_gfx.decode_gim(picture)
        box = image.getchannel("A").getbbox()
        file_name = monster_file_stem(monster_id) + ".png"
        image.save(folder / file_name, format="PNG")
        index.append(
            {
                "monster_id": monster_id,
                "file": file_name,
                "source": f"{package}/{stem}.GIM",
                "width": image.width,
                "height": image.height,
                "opaque_box": list(box) if box else None,
                "scale": psp_gfx.PSP_ART_SCALE,
            }
        )
    index.sort(key=lambda entry: entry["monster_id"])
    output.write_json(
        folder / "index.json",
        {
            "scale": psp_gfx.PSP_ART_SCALE,
            "note": SPRITE_SCALE_NOTE,
            "sprites": index,
        },
    )
    return {"psp_sprites": len(index)}


def _labyrinth_records(boot: bytes) -> list[dict[str, Any]]:
    elf = psp_labyrinth.ElfImage.parse(boot)
    return [
        psp_labyrinth.read_map_record(elf, map_id)
        for map_id in range(psp_labyrinth.FIRST_LABYRINTH_MAP, psp_labyrinth.MAP_COUNT)
    ]


def _extract_maps(boot: bytes, dpk: Dpk, out: Path) -> dict[str, int]:
    records: dict[str, dict[str, Any]] = {}
    for record in _labyrinth_records(boot):
        grid_file = (record["grid_file"] or "").upper()
        if grid_file.endswith(psp_labyrinth.GRID_SUFFIX):
            records.setdefault(grid_file[: -len(psp_labyrinth.GRID_SUFFIX)], record)
    by_package: dict[str, list[str]] = {}
    for name, package in psp_labyrinth.find_labyrinth_grids(dpk).items():
        by_package.setdefault(package, []).append(name)
    count = 0
    for package in sorted(by_package):
        files = dpk.load_pck(package)
        sheet = psp_labyrinth.tile_sheet(package, files)
        if sheet is not None:
            stem = package[: -len(psp_labyrinth.PACKAGE_SUFFIX)]
            path = out / "tilesets" / f"{stem}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            sheet.save(path, format="PNG")
        for name in sorted(by_package[package]):
            floor = psp_labyrinth.build_map(name, package, files, records.get(name))
            output.write_json(out / "maps" / f"{name}.json", floor)
            if sheet is not None:
                psp_labyrinth.render_map(floor, sheet).save(
                    out / "maps" / f"{name}.png", format="PNG"
                )
            count += 1
    return {"psp_maps": count, "psp_tilesets": len(by_package)}


def _extract_text(dpk: Dpk, out: Path) -> dict[str, int]:
    strings = 0
    bundles = 0
    for package in dpk.names():
        if not LABYRINTH_TEXT_PACKAGE.match(package):
            continue
        banks = psp_text.read_package_text(dpk.load_pck(package))
        table = {
            f"{bank}/{index}": text
            for bank, lines in banks.items()
            for index, text in enumerate(lines)
        }
        stem = package[: -len(".PCK")]
        output.write_json(out / "text" / f"{stem}.json", table)
        strings += len(table)
        bundles += 1
    return {"psp_text_bundles": bundles, "psp_text_strings": strings}


def _extract_labyrinth(
    boot: bytes, names: psp_tables.Names, out: Path
) -> dict[str, int]:
    records = _labyrinth_records(boot)
    formations = [
        psp_tables.read_formation(boot, names, i)
        for i in range(psp_tables.FIRST_PSP_ONLY_FORMATION, psp_tables.FORMATION_COUNT)
    ]
    output.write_json(out / "formations.json", formations)
    output.write_json(
        out / "labyrinth.json",
        {
            "map_records": records,
            "first_formation": psp_tables.FIRST_PSP_ONLY_FORMATION,
            "superboss_monsters": list(
                range(psp_tables.FIRST_PSP_ONLY_MONSTER, psp_tables.MONSTER_COUNT)
            ),
            "code_driven": list(psp_labyrinth.CODE_DRIVEN),
        },
    )
    return {"psp_map_records": len(records), "psp_formations": len(formations)}


def extract_psp(
    iso_path: Path, out_dir: Path, only: frozenset[str] | None = None
) -> dict[str, int]:
    """Extract the PSP-only content. ``only`` limits the work to some of ``PSP_KINDS``."""
    rom.require(iso_path, ROM_KEY)
    wanted = frozenset(PSP_KINDS) if only is None else only & frozenset(PSP_KINDS)
    out = out_dir / OUTPUT_FOLDER
    with IsoImage.open(iso_path) as iso:
        boot = iso.read_file(BOOT_PATH)
        dpk = Dpk(iso.read_file(ARCHIVE_PATH))
    psp_tables.check_executable(boot)
    names = load_names(dpk)
    steps: dict[str, Callable[[], dict[str, int]]] = {
        KIND_MONSTERS: lambda: _extract_monsters(boot, names, out),
        KIND_EQUIPMENT: lambda: _extract_equipment(boot, names, out),
        KIND_SPRITES: lambda: _extract_sprites(dpk, out),
        KIND_MAPS: lambda: _extract_maps(boot, dpk, out),
        KIND_TEXT: lambda: _extract_text(dpk, out),
        KIND_LABYRINTH: lambda: _extract_labyrinth(boot, names, out),
    }
    counts: dict[str, int] = {}
    for kind in PSP_KINDS:
        if kind in wanted:
            log.info("extracting PSP %s", kind)
            counts.update(steps[kind]())
    return counts
