"""Operand decoders for the event commands whose layout is known.

Layouts and names come from dos-notes ``Event Commands`` and from the disassembler of ffr-hmsj
(``event/e2s.py``, Apache-2.0, Nicole Borrelli), whose command names are reused. Two were read
from this game's code or data instead: the battle command (handler 0x5DE9C, which indexes the
event battle table) and the direct battle command 0x98, whose formation operand is the only
reference to several boss formations. The bank bit of the flag command is inferred from its
use: the entrance scripts test main-game flags without it, the dungeon scripts set it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from legacy.common.binary import Rom

Row = dict[str, Any]

# Flag command mode byte: this bit selects the Soul of Chaos flags, not the main ones; modes 4-7
# are modes 0-3 on the event's own flags (the desert town's robot sets its flag 0 with mode 4 and
# tests it with mode 7 in the same run: read in its event, 0x236E)
FLAG_BANK_BIT = 0x08
FLAG_EVENT_BIT = 0x04
FLAG_MODE_MASK = 0x03
# Several commands have a 4-byte form and a longer form that carries a target.
SHORT_FORM_BYTES = 4
NPC_WANDER_BOX = 7  # 0x30's action: confine an NPC to a box
WANDER_BOX_BYTES = 8
_DIRECTIONS = ("down", "up", "right", "left")
_FLAG_CONDITIONS = {2: "jump_if_clear", 3: "jump_if_set"}
_ITEM_ACTIONS = {0: "give_item", 1: "take_item", 2: "check_item"}
# Item command: index the trading-quest list instead of the item table.
ITEM_TRADE_FLAG = 0x80


def _direction(value: int) -> str:
    return _DIRECTIONS[value] if value < len(_DIRECTIONS) else f"unknown_{value}"


def _end(_: Rom, __: int, ___: int) -> Row:
    return {"op": "end"}


def _load_map(rom: Rom, at: int, _: int) -> Row:
    return {
        "op": "load_map",
        "map": rom.u8(at + 3),
        "x": rom.u16(at + 4),
        "y": rom.u16(at + 6),
        "unknown_08": rom.u8(at + 8),
        "unknown_09": rom.u8(at + 9),
    }


def _load_text(rom: Rom, at: int, _: int) -> Row:
    return {
        "op": "load_text",
        "text": rom.u16(at + 2),
        "at_bottom": bool(rom.u8(at + 4)),
    }


def _next_text(rom: Rom, at: int, _: int) -> Row:
    """0x29 NextMsg: new text in the open box (HMS Jayne, read in the code): bytes 2-3 the dialogue
    id, byte 4 wait for A first. Decoded as a load_text that continues the open box."""
    return {
        "op": "load_text",
        "text": rom.u16(at + 2),
        "next": True,
        "wait": bool(rom.u8(at + 4)),
    }


def _close_dialog(rom: Rom, at: int, _: int) -> Row:
    return {"op": "close_dialog", "wait_for_button": bool(rom.u8(at + 3))}


def _delay(rom: Rom, at: int, _: int) -> Row:
    return {"op": "delay", "frames": rom.u16(at + 2)}


def _move_npc(rom: Rom, at: int, _: int) -> Row:
    return {
        "op": "move_npc",
        "npc": rom.u8(at + 8),
        "tiles": rom.u8(at + 2),
        "speed": rom.u8(at + 3),
        "direction": _direction(rom.u8(at + 4)),
    }


def _jump(rom: Rom, at: int, _: int) -> Row:
    return {"op": "jump", "to": rom.gba_pointer(at + 4)}


def _jump_chest(rom: Rom, at: int, size: int) -> Row:
    row: Row = {"op": "jump_if_chest_empty", "to": rom.gba_pointer(at + 4)}
    if size > 8:
        row["to_if_inventory_full"] = rom.gba_pointer(at + 8)
    return row


def _music(rom: Rom, at: int, _: int) -> Row:
    return {"op": "music", "mode": rom.u8(at + 2), "id": rom.u16(at + 4)}


def _load_pc_sprite(rom: Rom, at: int, size: int) -> Row:
    row: Row = {
        "op": "load_pc_sprite",
        "member": rom.u8(at + 2),
        "position_mode": rom.u8(at + 3),
    }
    if size > 8:
        row.update(x=rom.u16(at + 6), y=rom.u16(at + 8))
    return row


def _add_npc(rom: Rom, at: int, _: int) -> Row:
    """AddNpc (developers' fields: SprNo, WrkNo, EventNo, Speed, NpcNo)."""
    return {
        "op": "add_npc",
        "sprite": rom.u8(at + 2),
        "npc": rom.u8(at + 3),
        "event": rom.u16(at + 4),
        "speed": rom.u8(at + 6),
        "where": rom.u8(at + 7),
        "x": rom.u16(at + 8),
        "y": rom.u16(at + 10),
    }


def _remove_npc(rom: Rom, at: int, _: int) -> Row:
    return {"op": "remove_npc", "npc": rom.u8(at + 2), "mode": rom.u8(at + 3)}


def _move_party(rom: Rom, at: int, _: int) -> Row:
    return {
        "op": "move_party",
        "tiles": rom.u8(at + 2),
        "speed": rom.u8(at + 3),
        "direction": _direction(rom.u32(at + 4)),
    }


def _show_leader(rom: Rom, at: int, _: int) -> Row:
    return {"op": "show_leader", "visible": bool(rom.u8(at + 2))}


def _shift_npc(rom: Rom, at: int, _: int) -> Row:
    return {
        "op": "shift_npc",
        "npc": rom.u8(at + 2),
        "axis": "y" if rom.u8(at + 3) else "x",
        "pixels": rom.s16(at + 4),
    }


def _repeat(rom: Rom, at: int, size: int) -> Row:
    if size == SHORT_FORM_BYTES:
        return {"op": "set_repeat", "count": rom.u8(at + 3)}
    return {"op": "repeat", "counter": rom.u8(at + 2), "to": rom.gba_pointer(at + 4)}


def _fade(rom: Rom, at: int, _: int) -> Row:
    return {
        "op": "fade",
        "mode": rom.u8(at + 2),
        "timer": rom.u8(at + 3),
        "what": rom.u16(at + 4),
        "amount": rom.u8(at + 6),
    }


def _set_npc_frame(rom: Rom, at: int, _: int) -> Row:
    return {"op": "set_npc_frame", "npc": rom.u8(at + 2), "frame": rom.u8(at + 3)}


def _face(rom: Rom, at: int, _: int) -> Row:
    return {"op": "face_party", "direction": _direction(rom.u8(at + 2))}


def _show_dialog(_: Rom, __: int, ___: int) -> Row:
    return {"op": "show_dialog"}


def _price(rom: Rom, at: int, size: int) -> Row:
    row: Row = {"op": "price", "mode": rom.u8(at + 2)}
    if size > SHORT_FORM_BYTES:
        row["value"] = rom.u32(at + 4)
    return row


def _battle(rom: Rom, at: int, _: int) -> Row:
    return {"op": "battle", "battle": rom.u8(at + 2)}


def _battle_formation(rom: Rom, at: int, size: int) -> Row:
    row: Row = {
        "op": "battle_formation",
        "formation": rom.u16(at + 4),
        "battle_background": rom.u16(at + 6),
    }
    if size > 8 and rom.is_gba_pointer(at + 8):
        row["to"] = rom.gba_pointer(at + 8)
    return row


def _flag(rom: Rom, at: int, size: int) -> Row:
    flag, mode = rom.u8(at + 2), rom.u8(at + 3)
    if mode & FLAG_BANK_BIT:
        bank = "soul_of_chaos"
    elif mode & FLAG_EVENT_BIT:
        bank = "event"
    else:
        bank = "main"
    mode &= FLAG_MODE_MASK
    if size == SHORT_FORM_BYTES:
        return {"op": "set_flag", "flag": flag, "bank": bank, "mode": mode}
    return {
        "op": "check_flag",
        "flag": flag,
        "bank": bank,
        "condition": _FLAG_CONDITIONS.get(mode, f"unknown_{mode}"),
        "to": rom.gba_pointer(at + 4),
    }


def _remove_trigger(rom: Rom, at: int, _: int) -> Row:
    return {"op": "remove_trigger", "event": rom.u16(at + 2)}


def _npc_update(rom: Rom, at: int, size: int) -> Row:
    row: Row = {"op": "npc_update", "action": rom.u8(at + 2), "npc": rom.u8(at + 3)}
    if size > SHORT_FORM_BYTES:
        row["value"] = rom.u16(at + 4)
    if row["action"] == NPC_WANDER_BOX and size >= WANDER_BOX_BYTES:
        # left, top, right, bottom: the cells the NPC wanders in
        row["box"] = [rom.u8(at + 4 + k) for k in range(4)]
    return row


def _remove_all(rom: Rom, at: int, _: int) -> Row:
    return {"op": "remove_all", "event": rom.u16(at + 2)}


def _item(rom: Rom, at: int, size: int) -> Row:
    mode = rom.u8(at + 2)
    action = mode & ~ITEM_TRADE_FLAG
    row: Row = {
        "op": _ITEM_ACTIONS.get(action, f"item_unknown_{action}"),
        "index": rom.u8(at + 3),
        "list": "trade" if mode & ITEM_TRADE_FLAG else "event_items",
    }
    if size > SHORT_FORM_BYTES:
        row["to_if_missing"] = rom.gba_pointer(at + 4)
    return row


def _party_status(rom: Rom, at: int, _: int) -> Row:
    return {"op": "party_status", "action": rom.u8(at + 2), "value": rom.u8(at + 3)}


def _wait_move(_: Rom, __: int, ___: int) -> Row:
    return {"op": "wait_for_party"}


def _jump_by_dir(rom: Rom, at: int, _: int) -> Row:
    return {
        "op": "jump_by_facing",
        "to_if_up": rom.gba_pointer(at + 4),
        "to_if_right": rom.gba_pointer(at + 8),
        "to_if_left": rom.gba_pointer(at + 12),
    }


def _place_npc(rom: Rom, at: int, _: int) -> Row:
    return {
        "op": "place_npc",
        "npc": rom.u8(at + 2),
        "direction": rom.u8(at + 3),
        "x": rom.u16(at + 4),
        "y": rom.u16(at + 6),
    }


def _call(rom: Rom, at: int, _: int) -> Row:
    return {"op": "call", "to": rom.gba_pointer(at + 4)}


def _yes_no(rom: Rom, at: int, _: int) -> Row:
    # mode 0x80 (only the boss floors' surface-exit pad, 0x13CC) starts the cursor on No
    # (seen on Dawn of Souls USA)
    return {"op": "yes_no", "mode": rom.u8(at + 2), "to_if_no": rom.gba_pointer(at + 4)}


def _change_npc_sprite(rom: Rom, at: int, _: int) -> Row:
    return {
        "op": "change_npc_sprite",
        "event": rom.u16(at + 2),
        "sprite": rom.u8(at + 4),
        "mode": rom.u8(at + 5),
    }


DECODERS: dict[int, Callable[[Rom, int, int], Row]] = {
    0x00: _end,
    0x03: _load_map,
    0x05: _load_text,
    0x06: _close_dialog,
    0x09: _delay,
    0x0B: _move_npc,
    0x0C: _jump,
    0x0D: _jump_chest,
    0x11: _music,
    0x12: _load_pc_sprite,
    0x13: _add_npc,
    0x14: _remove_npc,
    0x15: _move_party,
    0x16: _show_leader,
    0x18: _shift_npc,
    0x19: _repeat,
    0x1B: _fade,
    0x1F: _set_npc_frame,
    0x26: _face,
    0x27: _show_dialog,
    0x29: _next_text,
    0x2A: _price,
    0x2B: _battle,
    0x2D: _flag,
    0x2E: _remove_trigger,
    0x30: _npc_update,
    0x36: _remove_all,
    0x37: _item,
    0x39: _party_status,
    0x3B: _wait_move,
    0x42: _jump_by_dir,
    0x45: _place_npc,
    0x48: _call,
    0x63: _yes_no,
    0x76: _change_npc_sprite,
    0x98: _battle_formation,
}
