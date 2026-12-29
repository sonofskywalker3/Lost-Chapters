"""The yes/no prompts of a built event script family beside those of its Dawn of Souls event.

A prompt's mode says where the cursor starts (0x80: on No) and which words it offers (1: Right / Left, the
beavers' question). Counting commands by kind finds a prompt that is missing, not one asked in another way:
the Japanese release starts the surface pads' cursor on Yes where the USA and European ones start it on No."""

from __future__ import annotations

import collections
from collections.abc import Iterable
from typing import Any

import soc_events
import soc_flags
from soc_npcs import YES_NO_DEFAULT_NO, YES_NO_RIGHT_LEFT

CURSOR_SLOT = 2  # Select's iValues[2]: 0 starts on Yes, anything else on No

Prompt = tuple[bool, bool]  # (the cursor starts on No, the words are Right / Left)


def original_prompts(
    commands: Iterable[dict[str, Any]],
) -> collections.Counter[Prompt]:
    """The modes of the event's prompts."""
    return collections.Counter(
        (
            bool(c.get("mode", 0) & YES_NO_DEFAULT_NO),
            bool(c.get("mode", 0) & YES_NO_RIGHT_LEFT),
        )
        for c in commands
        if c["op"] == "yes_no"
    )


def built_prompts(scripts: Iterable[dict[str, Any]]) -> collections.Counter[Prompt]:
    """The modes of the built scripts' prompts. The plugin shows Right / Left while its flag is set."""
    found: collections.Counter[Prompt] = collections.Counter()
    for script in scripts:
        right_left = False
        for m in script.get("Mnemonics", []):
            kind = m.get("mnemonic")
            if kind == "Select":
                found[(bool(m["operands"]["iValues"][CURSOR_SLOT]), right_left)] += 1
            elif kind == "SetFlag" and _is_right_left(m["operands"]):
                right_left = True
            elif kind == "Calc" and _is_right_left(m["operands"]):  # clear_flag
                right_left = bool(m["operands"]["iValues"][1])
    return found


def _is_right_left(operands: dict[str, Any]) -> bool:
    return (operands["iValues"][0], operands["sValues"][0]) == (
        soc_flags.RIGHT_LEFT_FLAG,
        soc_events.SCENARIO_FLAG,
    )


def difference(
    original: collections.Counter[Prompt], built: collections.Counter[Prompt]
) -> str:
    """What differs between the modes, or nothing. A family can ask one question in more or fewer scripts
    than the event has prompts: allowed while all of them have one mode, as nothing can hide in the count
    then. How many there must be at least is the kinds' comparison's business: a family with no prompt at all
    is not reported here."""
    if not original or not built:
        return ""
    one_mode = len(original) == 1 and set(original) == set(built)
    if original == built or one_mode:
        return ""
    return f"prompt: {_said(original)} in the original, {_said(built)} built"


def _said(prompts: collections.Counter[Prompt]) -> str:
    return ", ".join(
        f"{n} x cursor on {'No' if on_no else 'Yes'}{' (Right / Left)' * right_left}"
        for (on_no, right_left), n in sorted(prompts.items())
    )
