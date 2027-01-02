"""The battle pictures Soul of Chaos changes: where FF1 PR has an effect of the original's shape, but not all of it.

Each gets a ``battle_effect_asset`` row of its own that names FF1 PR's effect, and the plugin (``Hits.cs``,
``EffectChange.cs``) hands out, for that row alone, a copy of the effect changed as ``hits.json`` says; FF1 PR's own
weapons and spells keep theirs. A change may have:

- ``colours``: material -> the shader's colour -> red, green, blue (0 to 255; above that where the particles' own
  colour, which is multiplied into it, has too little of one);
- ``untinted``: the effect does not colour its target;
- ``without``: the parts it goes without;
- ``sizes``: a part -> how many times as large it is drawn;
- ``with``: parts of other effects of FF1 PR's played with it (which one, where, how turned, how large and how many
  seconds ``late``);
- ``field``: the colour of the battlefield while it plays, multiplied into it or added to it, and for how many seconds
  (the reaction of the effect that did something to its target becomes this one);
- ``walk``: the target's way while it plays: how far, in how many seconds, and its curves (share of the time, share of
  the way), and from which share to which it is off the ground (``gone``): from then on it lies as one that is beaten,
  and it has no shadow until it lands. The target is back in its place at the end.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import soc_ids
from soc_modwriter import MASTER_DIR, ModWriter, read_rows

FILE = "hits.json"
TABLE = "battle_effect_asset"
Change = dict[str, Any]
Shade = tuple[int, int, int]

_FIRST = soc_ids.first(TABLE)
RED_HIT, ACID_RAIN, WORMHOLE, SCORCH, RAY = (str(_FIRST + n) for n in range(5))
DARK, LIGHT = "_GradientBlackColor", "_GradientWhiteColor"

# The Assassin Dagger's hit. FF1 PR draws a slash as a grey picture between two colours: like its own ones, the
# edge has the first of the ROM's five colours for that hit (0x081BEC80: ff0800 ff5a00 ffac41 ffcd94 ffffff) and the
# middle the fourth; the grains around it the second.
_RED_SLASH: Change = {
    "colours": {
        "EF_FF1_HitSlashSPurple00": {
            DARK: (0xFF, 0x08, 0x00),
            LIGHT: (0xFF, 0xCD, 0x94),
        },
        "EF_FF1_HitSlashSPurple01": {LIGHT: (0xFF, 0x5A, 0x00)},
    }
}

# Acid Rain: FF1 PR's Scourge, a cloud that boils over each of the party in turn, in the blues of the ROM's
# splash (0x1CD63C), without its dark ring and its green on the target; and the grains of FF1 PR's own ice storm
# turned to fall over the party as the ROM's few dark drops do.
SMOKE, BUBBLES = (0.38, 0.82, 0.38), (0.24, 0.81, 0.24)  # the particles' own green


def over(shade: Shade, own: tuple[float, float, float]) -> Shade:
    """The material's colour that shows as ``shade`` on particles that have a colour of their own."""
    red, green, blue = (round(s / o) for s, o in zip(shade, own, strict=True))
    return red, green, blue


_RAIN: Change = {
    "colours": {
        "EF_FF0_Scourge00": {
            DARK: over((0x52, 0x8C, 0xEF), SMOKE),
            LIGHT: over((0x10, 0x3A, 0x73), SMOKE),
        },
        "EF_FF0_Scourge02": {
            DARK: over((0x21, 0x4A, 0x9C), BUBBLES),
            LIGHT: over((0x4A, 0x94, 0xFF), BUBBLES),
        },
        "EF_FF1_IcestormS03": {DARK: (0x08, 0x08, 0x18), LIGHT: (0x10, 0x10, 0x28)},
    },
    "without": ["smoke_around"],
    "sizes": {
        "smoke": 0.6,
        "bubble": 0.6,
    },  # the ROM's splash is as large as the one it falls on
    # the ROM's field goes half way to white; FF1 PR's field can only have a colour added: the one that comes nearest to
    # that on the field the Phantom Train is fought on (bg_ff1_30)
    "field": {"adds": True, "colour": [98, 84, 96], "seconds": 2.5},
    "with": [
        {
            "effect": 75,  # ef_ff1_icestorms
            "part": "EF_FF1_IcestormS_W00_0",
            "without": ["ice", "ice03_big", "screen_flash", "smoke"],
            "at": [-60, 60],  # an enemy's effects are played the other way round
            "turn": 85,  # it has 5 of its own
            "scale": [1, 0.7],
        }
    ],
}

# Scorch: the ROM's field turns red (72 more red, 64 less green and blue, as measured on its frames) and small
# round white and yellow bursts come and go around the one struck as long as it is: FF1 PR's Fire, small and many
# times, one after the other.
_BURSTS = (
    *((-10, -2), (8, 6), (-4, 16), (14, -8), (-14, 10), (4, 26), (12, 14)),
    *((-8, 32), (0, 2), (16, 22), (-12, 20), (6, -6), (-2, 38), (10, 8)),
)
_BURST_SECONDS = 0.09  # from one to the next
_BURST_SIZE = 4  # a quarter of FF1 PR's own 16: half as large as one of the party
_SCORCHED: Change = {
    "colours": {"EF_FF0_Fire00": {DARK: (0xFF, 0xC0, 0x20), LIGHT: (0xFF, 0xFF, 0xD8)}},
    "sizes": {"Fire": 0.25, "Sparkle": 0.25},
    "with": [
        {
            "effect": 30,  # ef_ff0_fire
            "part": "EF_FF0_Fire_H00_0",
            "without": ["Sparkle"],
            "at": list(at),
            "turn": 0,
            "scale": [_BURST_SIZE] * 3,
            "late": round(n * _BURST_SECONDS, 2),
        }
        for n, at in enumerate(_BURSTS)
    ],
    "field": {"adds": True, "colour": [72, -64, -64], "seconds": 2.0},
}

# Ray: the field at half its light, FF1 PR's stone gaze, and three thin pillars of light on the one struck: the
# pillar in FF1 PR's Fira, thin, in the ROM's white and violet.
_FIRA_WITHOUT = [
    "line",
    "sparkle",
    "riseline",
    "core",
    "groundfire",
    "mainline",
    "subline",
    "groundfire_start",
]
_LIT: Change = {
    "colours": {"EF_FF0_Fira09": {DARK: (0x60, 0x48, 0xF8), LIGHT: (0xFF, 0xFF, 0xF0)}},
    "field": {"adds": False, "colour": [128, 128, 128], "seconds": 2.2},
    "with": [
        {
            "effect": 31,  # ef_ff0_fira
            "part": "EF_FF0_Fira_H00_0",
            "without": _FIRA_WITHOUT,
            "at": [x, 0],
            "turn": 0,
            "scale": [thin, 1],
        }
        for x, thin in ((-9, 0.14), (2, 0.09), (9, 0.12))
    ],
}

# Wormhole: no picture at all in the ROM (0x1CD2BC), only the target, which slides to the monster, is gone for a
# moment and drops from above the screen onto its place, already lying. FF1 PR's Banish has a reaction that acts on its
# target: here that walk, and none of its light.
_HEIGHT = 300  # above the screen from any of the four places
_THERE, _DROPS, _DOWN = 0.27, 0.67, 0.97  # shares of the walk's time
_PULLED: Change = {
    "without": ["EF_FF0_Banish_W00_3", "EF_FF0_Banish_W01_0"],
    "walk": {
        "seconds": 1.5,
        "gone": [_THERE, _DOWN],
        "by": [-170, _HEIGHT],  # into the middle of Atomos from any of the four places
        "x": [[0, 0], [_THERE, 1], [_THERE + 0.001, 0], [1, 0]],
        "y": [
            *([0, 0], [_THERE, 25 / _HEIGHT], [_THERE + 0.001, 1]),
            *([_DROPS, 1], [_DOWN, 0], [1, 0]),
        ],
    },
}

# new row -> the row of FF1 PR's it copies, and what is changed
CHANGED: dict[str, tuple[str, Change]] = {
    RED_HIT: ("97", _RED_SLASH),  # ef_ff1_hitslashspurple
    ACID_RAIN: ("49", _RAIN),  # ef_ff0_scourge
    WORMHOLE: ("58", _PULLED),  # ef_ff0_banish
    SCORCH: ("30", _SCORCHED),  # ef_ff0_fire
    RAY: ("70", _LIT),  # ef_ff0_gazestone
}


def write(mod: ModWriter, export: Path) -> None:
    _, rows = read_rows(export / MASTER_DIR / f"{TABLE}.csv")
    effects = {r[0]: r for r in rows}
    added = [[new, *effects[base][1:]] for new, (base, _) in CHANGED.items()]
    mod.add_table_rows(export, TABLE, added)
    changes = {new: change for new, (_, change) in CHANGED.items()}
    mod.extra_files[FILE] = json.dumps(changes, indent=1)
