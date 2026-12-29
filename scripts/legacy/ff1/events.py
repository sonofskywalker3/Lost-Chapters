"""Event scripts: the byte code run by NPCs, triggers and map loads.

Every command starts with its number and its length in bytes (a multiple of four), so a script
can be split into commands without knowing what each one does. Operand layouts and names come
from dos-notes ``Event Commands`` and from the disassembler of ffr-hmsj (``event/e2s.py``,
Apache-2.0, Nicole Borrelli), whose command names are reused here; the battle command was read
from its handler (0x5DE9C). The interpreter's handler table (176 entries of 8 bytes, the entry
for the battle command at 0x213DCC) gives the number of commands.

A command that is not in ``event_ops.DECODERS`` is written as ``unknown_XX`` with its operand
bytes. Any operand word that is a cartridge address of another command is followed as a branch
target, so scripts are decoded completely even through branch commands whose meaning is not
known; such targets are listed under ``targets``.
"""

from __future__ import annotations

from typing import Any

from legacy.common.binary import Rom
from legacy.common.errors import FormatError

from . import layout
from .event_ops import DECODERS
from .regions import where
from .text import string_at_pointer

Row = dict[str, Any]

COMMAND_COUNT = 176
MIN_COMMAND_BYTES = 4
MAX_COMMAND_BYTES = 0x40  # the longest command in the game is shorter
SCRIPT_REGION_END = 0x20000  # scripts sit at the start of the ROM, before the code
MAX_COMMANDS = 4096  # per script; guards against a bad pointer
OP_END = 0x00
OP_JUMP = 0x0C
_FLOW_ENDS = frozenset({OP_END, OP_JUMP})


def event_tables(rom: Rom) -> tuple[tuple[int, int, int], ...]:
    """Event number ranges and their pointer tables (the lookup of ffr-hmsj ``lookup_event``)."""
    at = where(rom)
    return (
        (0x0FA0, 0x0FAA, at.event_table_0fa0),
        (0x1388, 0x13CC, at.event_table_1388),
        (0x1F40, 0x202F, at.event_table_1f40),
        (
            layout.FIRST_EXTRA_EVENT,
            layout.FIRST_EXTRA_EVENT + layout.EXTRA_EVENT_COUNT - 1,
            at.extra_event_table,
        ),
    )


def _is_command(rom: Rom, offset: int) -> bool:
    if not 0 <= offset < min(SCRIPT_REGION_END, len(rom) - 1) or offset % 4:
        return False
    size = rom.u8(offset + 1)
    return (
        rom.u8(offset) < COMMAND_COUNT
        and MIN_COMMAND_BYTES <= size <= MAX_COMMAND_BYTES
        and size % 4 == 0
    )


def _targets(rom: Rom, at: int, size: int) -> list[int]:
    """Branch targets among a command's operand words."""
    found = []
    for offset in range(at + 4, at + size, 4):
        if rom.is_gba_pointer(offset) and _is_command(rom, rom.gba_pointer(offset)):
            found.append(rom.gba_pointer(offset))
    return found


def decode_command(rom: Rom, at: int) -> Row:
    """Decode the command at a file offset."""
    number, size = rom.u8(at), rom.u8(at + 1)
    if not _is_command(rom, at):
        raise FormatError(f"no event command at 0x{at:X} ({number:#x}, length {size})")
    decoder = DECODERS.get(number)
    try:
        row = decoder(rom, at, size) if decoder else None
    except FormatError:
        row = None  # an operand did not have the expected form: keep the bytes instead
    if row is None:
        row = {
            "op": f"unknown_{number:02x}",
            "bytes": list(rom.bytes_at(at + 2, size - 2)),
        }
        targets = _targets(rom, at, size)
        if targets:
            row["targets"] = targets
    return {"at": at, "size": size, **row}


def decode_script(rom: Rom, start: int) -> list[Row]:
    """Decode a script and everything it branches to, ordered by file offset."""
    commands: dict[int, Row] = {}
    pending = [start]
    while pending:
        at = pending.pop()
        while at not in commands:
            if len(commands) >= MAX_COMMANDS:
                raise FormatError(f"script at 0x{start:X} does not end")
            command = decode_command(rom, at)
            commands[at] = command
            pending.extend(_targets(rom, at, command["size"]))
            if rom.u8(at) in _FLOW_ENDS:
                break
            at += command["size"]
    return [commands[at] for at in sorted(commands)]


def event_offset(rom: Rom, event_id: int) -> int | None:
    """File offset of the script of an event number, or None if it has none."""
    for first, last, table in event_tables(rom):
        if first <= event_id <= last:
            pointer = table + 4 * (event_id - first)
            return rom.gba_pointer(pointer) if rom.is_gba_pointer(pointer) else None
    return None


def map_init_offset(rom: Rom, map_id: int) -> int | None:
    pointer = where(rom).map_init_table + 4 * map_id
    return rom.gba_pointer(pointer) if rom.is_gba_pointer(pointer) else None


def dialogue(rom: Rom, text_id: int) -> str:
    return string_at_pointer(rom, where(rom).dialogue[0] + 4 * text_id)


# "MsgSet" commands: the line an NPC says comes from a table of dialogue ids, indexed by the
# number of the event's NPC on its map (the NPC records' order). Read in each handler (HMS Jayne
# instruction-disassembly 0x85, 0x92, 0x97, 0x9B, 0x9E): (command, entries); ``regions`` has the addresses.
# 0x92 subtracts its byte 2 from the number; 0x85 uses its table only with byte 2 = 0xFF.
MSGSET_TABLES = (
    (0x85, 30),  # Whisperwind's giant beavers
    (0x92, 16),  # Mysidia's chatter mages
    (0x97, 18),  # the lost souls
    (0x9B, 32),  # Lifespring's library scholars
    (0x9E, 15),  # the water castle's undead soldiers
)
# 0xA5 (Toy Town): one table per hide-and-seek pattern (VarMem+0x724), each 32 children x 3
# modes, indexed by number * 3 + the command's byte 2
TOYTOWN_ENTRIES = 32 * 3


def _ids(rom: Rom, at: int, entries: int) -> list[int]:
    return [rom.u16(at + 2 * i) for i in range(entries)]


def msgset_ids(rom: Rom) -> Row:
    """Every MsgSet table's dialogue ids, by command name (``unknown_9b``...); 0xA5: one list per
    pattern."""
    at = where(rom)
    out: Row = {
        f"unknown_{op:02x}": _ids(rom, getattr(at, f"msgset_{op:02x}"), entries)
        for op, entries in MSGSET_TABLES
    }
    out["unknown_a5"] = [_ids(rom, t, TOYTOWN_ENTRIES) for t in at.toytown_tables]
    return out


def msgset_lines(rom: Rom) -> Row:
    """``msgset_ids`` with each id replaced by its line."""
    out: Row = {}
    for op, ids in msgset_ids(rom).items():
        if op == "unknown_a5":
            out[op] = [[dialogue(rom, i) for i in table] for table in ids]
        else:
            out[op] = [dialogue(rom, i) for i in ids]
    return out


def script_json(rom: Rom, name: str, start: int) -> Row:
    """A decoded script with its dialogue attached and its unknown commands counted."""
    commands = decode_script(rom, start)
    for command in commands:
        if command["op"] == "load_text":
            command["string"] = dialogue(rom, command["text"])
    unknown = sum(1 for command in commands if command["op"].startswith("unknown_"))
    return {
        "id": name,
        "offset": start,
        "unknown_commands": unknown,
        "commands": commands,
    }


def formations_in(commands: list[Row], event_battles: list[Row]) -> list[int]:
    """Formation ids of the fights a decoded script starts."""
    found = []
    for command in commands:
        if command["op"] == "battle" and command["battle"] < len(event_battles):
            found.append(event_battles[command["battle"]]["formation"])
        elif command["op"] == "battle_formation":
            found.append(command["formation"])
    return found
