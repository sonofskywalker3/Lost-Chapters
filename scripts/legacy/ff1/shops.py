"""Dawn of Souls' shops: what each sells, and which shop the Soul of Chaos magic sellers open.

The shop table (HMS Jayne ``items-spells-classes/shops.md``, read from the ROM): 51 entries of 8
bytes at 0x1E070C, byte 0 = graphic (high 4 bits) and count (low 4 bits), bytes 4-7 a pointer to
the inventory: one id byte per good, spells first, then a marker before armour (0xFC), weapons
(0xFD) and items (0xFE). Mysidia's mages (events 0x2343/0x2344, commands 0x90/0x91) open the shop
in a table of eight by the mage's NPC number minus the command's byte 2 (white at 0x213338, black
at 0x213348; read in the handlers).
"""

from __future__ import annotations

from typing import Any

from legacy.common.binary import Rom

from . import tables

SHOP_TABLE = 0x1E070C
SHOP_COUNT = 51
SHOP_RECORD = 8
ARMOR, WEAPON, ITEM = 0xFC, 0xFD, 0xFE
MARKERS = {ARMOR: "armor", WEAPON: "weapon", ITEM: "item"}
COUNT_MASK = 0x0F
GRAPHIC_SHIFT = 4
WHITE_MAGIC_SHOPS = 0x213338
BLACK_MAGIC_SHOPS = 0x213348
MAGIC_LEVELS = 8

Row = dict[str, Any]


def read_shop(rom: Rom, index: int) -> Row:
    base = SHOP_TABLE + SHOP_RECORD * index
    head = rom.u8(base)
    at, kind, goods = rom.gba_pointer(base + 4), "spell", []
    while len(goods) < head & COUNT_MASK:
        value = rom.u8(at)
        at += 1
        if value in MARKERS:
            kind = MARKERS[value]
            continue
        name = (
            tables.spell_name(rom, value)
            if kind == "spell"
            else tables.content_name(rom, kind, value)
        )
        goods.append({"type": kind, "id": value, "name": name})
    return {"index": index, "graphic": head >> GRAPHIC_SHIFT, "goods": goods}


def read_shops(rom: Rom) -> Row:
    """shops.json: every shop's goods and the magic sellers' shop tables."""
    return {
        "shops": [read_shop(rom, n) for n in range(SHOP_COUNT)],
        "white_magic_shops": [
            rom.u16(WHITE_MAGIC_SHOPS + 2 * i) for i in range(MAGIC_LEVELS)
        ],
        "black_magic_shops": [
            rom.u16(BLACK_MAGIC_SHOPS + 2 * i) for i in range(MAGIC_LEVELS)
        ],
    }
