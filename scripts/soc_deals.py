"""Dawn of Souls' NpcRandInit (opcode 0x74): events dealt to a floor's event-less NPCs, anew on
every visit.

Read in the ROM (handler 0x08061678 and its tables, extracted into dungeons.json ``npc_deals``):
- index 0, Feyhome 0xBC: its 23 faeries get a permutation of 23 events (three healers of HP, three
  of MP, three of each trickster, chatter); index 1, Whisperwind 0xB7: its ten dwarves the trading
  chain's ten events. The permutation is the floor generator's shuffle: seed ``(rand & 0xFF) | 1``,
  ``x = 13x + seed`` mod 256, values below the count kept, dealt to the NPCs in their order.
- index 2, the desert town 0xC1 and its four houses: configuration ``(rand >> 16) % 10`` picks a
  trade record (two robot slots, two parts); the robot in slot A gets the part-A event, slot B the
  part-B one, the other 28 the event that finds nothing. The part events, and the robot 0x236E who
  asks for the parts, name the configuration's two event items.

Here each dealt NPC (and 0x236E) runs a stub script whose ChangeScript names a placeholder; the
plugin (Deals.cs) rolls the visit's deal and answers the placeholder with the dealt event's
script (built once per map, per configuration where it names the parts).
"""

from __future__ import annotations

import json
from typing import Any

import soc_events

SHUFFLED_MAPS = {0xBC: 0, 0xB7: 1}  # GBA map -> NpcRandInit index (its event table)
ROBOT_MAPS = (0xC1, 0x81, 0x82, 0x84, 0x85)
ROBOT_TOWN = 0xC1
ROBOT_FIRST_NPC = 2  # 0xC1's NPC 2 + i has slot robot_slots[i]
# the houses' robots (NPC 0, NPC 1): their slots, as handler 0x08061678 gives them (audit, events)
HOUSE_SLOTS = {0x81: (28, 29), 0x82: (30, 31), 0x84: (6, 17), 0x85: (24, 26)}
NOTHING, PART_A, PART_B = 0, 1, 2  # a robot slot's value -> robot_events[value]
CONFIGS = 10
ROBOT_EVENT = (
    0x236E  # the robot who asks for the parts (not dealt: his checks name them)
)
PARTS_EVENTS = frozenset(
    {0x2370, 0x2371, ROBOT_EVENT}
)  # scripts built per configuration
DEALS_FILE = "deals.json"  # read by the plugin (plugins/SoulOfChaos/Deals.cs)
SHUFFLE, CONFIG = "shuffle", "config"


def dealt_npcs(gba_id: int, gba: dict[str, Any]) -> list[int]:
    """The NPCs NpcRandInit deals to on this map, in their order: the event-less ones."""
    if gba_id not in SHUFFLED_MAPS and gba_id not in ROBOT_MAPS:
        return []
    return [i for i, n in enumerate(gba["npcs"]) if not n["event"]]


def robot_slots(
    gba_id: int, gba: dict[str, Any], deals: dict[str, Any]
) -> dict[int, int]:
    """A robot map's dealt NPC -> its robot slot."""
    npcs = dealt_npcs(gba_id, gba)
    if gba_id == ROBOT_TOWN:
        return {
            n: deals["robot_slots"][n - ROBOT_FIRST_NPC]
            for n in npcs
            if 0 <= n - ROBOT_FIRST_NPC < len(deals["robot_slots"])
        }
    return dict(zip(npcs, HOUSE_SLOTS.get(gba_id, ()), strict=False))


def robot_event(slot: int, record: dict[str, Any], deals: dict[str, Any]) -> int:
    """The event a robot slot gets under a trade record (configuration)."""
    value = (
        PART_A
        if slot == record["unknown_00"]
        else PART_B
        if slot == record["unknown_01"]
        else NOTHING
    )
    return deals["robot_events"][value]


def default_deal(
    gba_id: int,
    gba: dict[str, Any],
    deals: dict[str, Any],
    records: list[dict[str, Any]],
) -> dict[int, int]:
    """NPC -> event as dealt with no roll (the table in order; configuration 0): what the map is
    built with, so every event it can be dealt has its script."""
    npcs = dealt_npcs(gba_id, gba)
    if gba_id in SHUFFLED_MAPS:
        return dict(zip(npcs, deals["shuffled"][SHUFFLED_MAPS[gba_id]], strict=False))
    if gba_id in ROBOT_MAPS:
        slots = robot_slots(gba_id, gba, deals)
        return {n: robot_event(s, records[0], deals) for n, s in slots.items()}
    return {}


def script_name(event: int, gba_id: int, config: int | None = None) -> str:
    """A dealt event's script on a map (per configuration for the parts' events)."""
    name = f"sc_soc_ev_{event:04x}_{gba_id:02x}"
    return name if config is None else f"{name}_k{config}"


def stub_name(gba_id: int, npc: int) -> str:
    return f"sc_soc_deal_{gba_id:02x}_n{npc:02d}"


def per_npc_name(script: str, npc: int) -> str:
    """A dealt script's copy for one NPC (Deals.cs answers it: DealLogic.ForNpc)."""
    return f"{script}{PER_NPC_MARK}{npc:02d}"


PER_NPC_MARK = "_at_n"


def variant_tag(name: str) -> str:
    """The key tag of one of an event's scripts (retagged): its name's last part (K5). A
    per-NPC copy shows its parent's lines, so it keeps its parent's tag: a tag like N02 would
    read as an NPC's MsgSet line to the language trace (soc_languages.MSGSET_KEY)."""
    return name.split(PER_NPC_MARK, 1)[0].rsplit("_", 1)[1].upper()


def placeholder(stub: str) -> str:
    """The name a stub's ChangeScript gives: no script has it; the plugin answers it."""
    return f"{stub}_dealt"


def stub_script(stub: str) -> dict[str, Any]:
    """An NPC's script: hand over to the script its dealt event's (Deals.cs names it)."""
    return soc_events.script(
        [
            soc_events.mnemonic("Nop", label="Main"),
            soc_events.mnemonic("ChangeScript", (0,), (placeholder(stub),)),
            soc_events.mnemonic("Exit"),
        ]
    )


def map_entry(
    gba_id: int,
    gba: dict[str, Any],
    deals: dict[str, Any],
    records: list[dict[str, Any]],
    robot_npc: int | None,
) -> dict[str, Any]:
    """deals.json's entry for a map: a shuffle's placeholders and its events' scripts in table
    order, or for the robots each configuration's placeholder -> script."""
    npcs = dealt_npcs(gba_id, gba)
    if gba_id in SHUFFLED_MAPS:
        return {
            "kind": SHUFFLE,
            "placeholders": [placeholder(stub_name(gba_id, n)) for n in npcs],
            "scripts": [
                script_name(e, gba_id) for e in deals["shuffled"][SHUFFLED_MAPS[gba_id]]
            ],
        }
    slots = robot_slots(gba_id, gba, deals)
    configs = []
    for k, record in enumerate(records[:CONFIGS]):
        one = {}
        for n, slot in slots.items():
            event = robot_event(slot, record, deals)
            one[placeholder(stub_name(gba_id, n))] = script_name(
                event, gba_id, k if event in PARTS_EVENTS else None
            )
        if robot_npc is not None:
            one[placeholder(stub_name(gba_id, robot_npc))] = script_name(
                ROBOT_EVENT, gba_id, k
            )
        configs.append(one)
    return {"kind": CONFIG, "configs": configs}


def retagged(tr: Any, event: int, tag: str) -> Any:
    """A translated event with its text keys made its own (MSG_SOC_EV_2370_K5_n): the per
    configuration scripts of one event show different item names."""
    old, new = f"MSG_SOC_EV_{event:04X}_", f"MSG_SOC_EV_{event:04X}_{tag}_"
    tr.text = {k.replace(old, new, 1): v for k, v in tr.text.items()}
    tr.scripts = {
        n: json.loads(json.dumps(sc).replace(f'"{old}', f'"{new}'))
        for n, sc in tr.scripts.items()
    }
    return tr
