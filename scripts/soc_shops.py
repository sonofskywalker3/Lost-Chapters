"""Whisperwind's shops in FF1 Pixel Remaster: the goods Dawn of Souls sells there, as PR shops.

A PR shop is a shopkeeper object (``object_type`` 17) naming a ``product_group``, whose
``product`` rows list content ids; the price is the goods' own (FF1 PR 1.2.1.0, Cornelia's shops).
A keeper behind a counter links (``link_object_id``) to a relay object (type 16) on the counter
cell, so the party talks across it. Dawn of Souls opens a shop three ways (games/ff1-gba
``shops.json``, read in the ROM):

- a map's shop record on the counter cell, the vendor standing behind it (0x7C, Rivertown's item
  shop beside Whisperwind's town floor 0xAF). Its record's shop is 0xFFFF, which Dawn of Souls turns
  into shop 40 + the visit's floor counter / 10 (ROM 0x0805B410-0x0805B440; the counter is 0 on
  B1): shop 40 on B1-B10 (seen: Duel Rapier, Gladius, Bard's Tunic, Hi-Potion, Protect Drink,
  seen in the emulator), 41 on B11-B20, 42 on B21-B30, 43 on B31-B40. The keeper names
  shop 40's group; the plugin swaps in the depth's group as the shop opens (``Shops.cs``);
- an NPC event's command 0xA9 with the shop number (Mysidia's three merchants, shops 48-50);
- commands 0x90/0x91 (Mysidia's mages): the white or black magic shop of the level given by the
  mage's NPC number minus the command's byte 2.

Each GBA shop becomes one product group, named as the PR's own groups of that kind are.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import soc_content
import soc_ids
from soc_build import MASTER_DIR, ModWriter, add_rows

SHOP_COMMAND = "unknown_a9"
MAGIC_COMMANDS = {"unknown_90": "white_magic_shops", "unknown_91": "black_magic_shops"}
UNSET_SHOP = 0xFFFF
UNSET_SHOP_SELLS = 40  # what 0x7C's unset record sells on B1-B10 (seen) ...
DEPTH_SHOPS = (
    40,
    41,
    42,
    43,
)  # ... and on B1-10, B11-20, B21-30, B31-40 (read in the ROM)
FLOORS_PER_SHOP = 10
ABILITY_CONTENT = "4"
WHITE_MAGIC, BLACK_MAGIC = "1", "2"  # ability.csv type_id
GRAPHIC_KIND = {1: "weapon", 2: "armor", 3: "item"}  # the GBA shop's sign
KIND_OF_CONTENT = {"1": "item", "2": "weapon", "3": "armor"}
OBJ_SHOP, OBJ_RELAY = 17, 16
# Cornelia's item shop: its keeper (behind the counter) and the counter's relay
SHOP_TEMPLATE = ("map_20021", "Map_20021_4")


def _rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def shop_of_event(
    commands: list[dict[str, Any]], npc: int | None, shops: dict[str, Any]
) -> int | None:
    """The GBA shop an NPC's event opens, or None."""
    for c in commands:
        byte = (c.get("bytes") or [0])[0]
        if c["op"] == SHOP_COMMAND:
            return byte
        if c["op"] in MAGIC_COMMANDS and npc is not None:
            table = shops[MAGIC_COMMANDS[c["op"]]]
            if 0 <= npc - byte < len(table):
                return table[npc - byte]
    return None


def record_shop(shop: int) -> int:
    return UNSET_SHOP_SELLS if shop == UNSET_SHOP else shop


def depth_groups(shops: Shops) -> list[int] | None:
    """The product groups an unset record sells by depth (ten floors each), or None if any shop
    has nothing the PR can sell."""
    groups = [shops.group(s) for s in DEPTH_SHOPS]
    return (
        None if any(g is None for g in groups) else [g for g in groups if g is not None]
    )


@dataclass
class Shops:
    """Product groups made so far, by GBA shop."""

    gba: dict[str, Any]
    contents: soc_content.Contents
    spell_content: dict[str, int]  # normalised spell name -> PR content id
    group_names: dict[str, str]  # kind of goods -> a PR group's name key
    next_group: int
    next_product: int
    groups: dict[int, int] = field(default_factory=dict)
    group_rows: list[list[str]] = field(default_factory=list)
    product_rows: list[list[str]] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    spell_kind: dict[str, str] = field(default_factory=dict)  # norm name -> white/black

    def spell_name(self, good: dict[str, Any]) -> str:
        known = self.contents.known
        name = known.known_as("spell", good["id"]) if known else None
        return soc_content.norm(name or good["name"])

    def content(self, good: dict[str, Any]) -> int | None:
        if good["type"] == "spell":
            return self.spell_content.get(self.spell_name(good))
        got = self.contents.lookup(good)
        return got[0] if got else None

    def kind(self, shop: dict[str, Any]) -> str:
        """What the shop is called after: its sign on the GBA (graphic 1-3: weapons, armour,
        items; Whisperwind B2's mixed shop is an item shop), or for magic, whether its spells
        are white or black in the PR."""
        first = shop["goods"][0]
        if first["type"] == "spell":
            return self.spell_kind.get(self.spell_name(first), "white")
        return GRAPHIC_KIND.get(shop.get("graphic", 0), first["type"])

    def group(self, shop: int) -> int | None:
        """The product group selling GBA shop ``shop``'s goods (made on first use)."""
        if shop in self.groups:
            return self.groups[shop]
        goods = self.gba["shops"][shop]["goods"]
        ids = [self.content(g) for g in goods]
        for g, i in zip(goods, ids, strict=True):
            if i is None:
                self.missing.append(f"shop {shop}: {g['name']} not in the PR")
        ids = [i for i in ids if i is not None]
        if not ids:
            return None
        gid = self.next_group
        self.next_group += 1
        self.group_rows.append(
            [str(gid), self.group_names[self.kind(self.gba["shops"][shop])]]
        )
        for i in ids:
            self.product_rows.append(
                [str(self.next_product), str(i), str(gid), "0", "0"]
            )
            self.next_product += 1
        self.groups[shop] = gid
        return gid

    def write(self, export: Path, mod: ModWriter) -> None:
        add_rows(mod, export, "product_group", self.group_rows)
        add_rows(mod, export, "product", self.product_rows)


def load(export: Path, gba_dir: Path, contents: soc_content.Contents) -> Shops:
    import json

    m = export / MASTER_DIR
    _, content_rows = _rows(m / "content.csv")
    _, ability_rows = _rows(m / "ability.csv")
    _, groups = _rows(m / "product_group.csv")
    _, products = _rows(m / "product.csv")
    text = soc_content.read_text(export)
    ability_type = {r["id"]: r["type_id"] for r in ability_rows}
    spell_content, spell_kind, content_kind = {}, {}, {}
    for r in content_rows:
        if r["type_id"] == ABILITY_CONTENT and r["mes_id_name"] in text:
            name = soc_content.norm(text[r["mes_id_name"]])
            spell_content.setdefault(name, int(r["id"]))
            t = ability_type.get(r["type_value"])
            if t in (WHITE_MAGIC, BLACK_MAGIC):
                spell_kind[name] = "white" if t == WHITE_MAGIC else "black"
                content_kind[r["id"]] = spell_kind[name]
        elif r["type_id"] in KIND_OF_CONTENT:
            content_kind[r["id"]] = KIND_OF_CONTENT[r["type_id"]]
    names: dict[str, str] = {}
    group_name = {g["id"]: g["mes_id_name"] for g in groups}
    for p in products:
        kind = content_kind.get(p["content_id"])
        if kind and p["group_id"] in group_name:
            names.setdefault(kind, group_name[p["group_id"]])
    gba = json.loads((gba_dir / "shops.json").read_text(encoding="utf-8"))
    return Shops(
        gba,
        contents,
        spell_content,
        names,
        soc_ids.first("product_group", "shop"),
        soc_ids.first("product"),
        spell_kind=spell_kind,
    )


def templates(export: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Cornelia's item shop's keeper and counter relay objects."""
    import json

    import soc_tilesets

    group, name = SHOP_TEMPLATE
    data = json.loads(
        (soc_tilesets.res(export, group) / name / "entity_default.json").read_text(
            encoding="utf-8"
        )
    )
    found: dict[int, dict[str, Any]] = {}
    for lay in data["layers"]:
        for o in lay.get("objects", []):
            props = {p["name"]: p["value"] for p in o.get("properties", [])}
            found.setdefault(props.get("object_type", -1), o)
    return found[OBJ_SHOP], found[OBJ_RELAY]
