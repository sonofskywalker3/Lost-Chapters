"""Soul of Chaos random encounters in FF1 Pixel Remaster: parties, sets and rates per floor.

Dawn of Souls picks a floor's encounter table by the dungeon and the floor's tier (every 10 floors,
``encounters.json`` ``by_depth``), rolls one of its eight slots (odds 12, 12, 12, 12, 6, 6, 3 and 1 in
64) and a count between each group's minimum and maximum. The PR picks one of a map's monster set's
parties by weight, each party with fixed monsters.

- Each formation is one PR party per battle background, its counts the middle of the GBA's range
  (reduced: the GBA varies them), laid out like a base party with the same sizes of monster (the
  slot positions the base game uses, read from its parties: e.g. one large monster in slot 8, four
  small in 5, 7, 8, 9).
- Each floor's table is a monster set: its slots' parties weighted by the slot odds.
- The rate: the GBA's chance per step rises with the steps taken since the last battle (``rates``,
  out of 1024, by the map's encounter rate); the PR counts down a number drawn between a minimum
  and a maximum. A map's range is the base dungeons' (100-150, less 5 a step) scaled by how many
  steps the GBA's rate takes on average against the base dungeons' rate 3.
"""

from __future__ import annotations

import csv
import json
import logging
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
import soc_cells
import soc_ids
from soc_build import MASTER_DIR, ModWriter, add_rows

log = logging.getLogger("soc_encounters")

SLOT_COUNT = 9
NOT_ESCAPABLE = "2"  # the base parties' only value for a fight that cannot be run from
SURPRISE_PATTERNS = ("battle_pattern5", "battle_pattern6")  # preemptive, ambush
PATTERN_OFF = "0"
SET_WHOLE = 1000  # a monster set's rates add up to this (every FF1 PR set does)
BASE_RATE = 3  # the GBA's encounter rate of the base dungeons' floors
BASE_STEPS = (100, 150)  # the PR's range on every base dungeon floor (FF1 PR 1.2.1.0)
NO_ENCOUNTERS = 0
SIZES = ("small", "large", "fiend")
SIZE_ALIAS = {"guest_boss": "fiend"}  # a guest boss is laid out as the fiends are
# GBA monster -> its x in FF1 PR's rows, instead of the base layout's (45). The Phantom Train is cut off at its
# left: Dawn of Souls draws it from the screen's own edge, and so it must stand here. Measured in
# FF1 PR 1.2.1.0: one of x is one pixel of the picture (3.333 screen pixels at 720p), and a picture's middle is 82
# of them from the screen's edge with x 0; the train's is 112 wide, so its first column is the screen's at 56 - 82
AT_THE_EDGE = {0x8F: "-26"}


def expected_steps(rates: list[int], out_of: int) -> float:
    """Average steps to a battle when step k (from 0) has rates[min(k, last)] / out_of odds."""
    survive, total = 1.0, 0.0
    for k in range(10_000):
        p = rates[min(k, len(rates) - 1)] / out_of
        total += survive
        survive *= 1 - p
        if survive < 1e-9:
            break
    return total


TERRAIN_RATE = "terrain:"  # a rate key naming a terrain class (world-style maps)
# A world-style map's battle background by terrain id 0-15 (ROM, 4-byte entries: background, rate table):
# 0x08217060 for Whisperwind's cloud sea 0xC6 (the sunsets), 0x08217020 for the others (read 2026-11-30)
TERRAIN_BACKGROUNDS = {
    0xC6: (
        0,
        0,
        0x21,
        0x21,
        0x21,
        0x21,
        0x23,
        0x23,
        0x23,
        0x22,
        0x22,
        0x22,
        0x26,
        0x25,
        0x24,
        0x0B,
    ),
}
WORLD_TERRAIN_BACKGROUNDS = (0, 0, 0, 0, 1, 1, 2, 3, 4, 5, 6, 7, 8, 9, 0x0A, 0x0B)
# A map whose background goes by the view the party is in: (corridors, rooms). The encounter routine
# reads it at 0x0805B80C for the flooded Western Keep alone (its map byte is the rooms')
VIEW_BACKGROUNDS = {0xAE: (0x10, 0x1A)}
BLOCKED_ALL = 15


def terrain_rate_key(gba: dict[str, Any], enc: dict[str, Any]) -> str | int:
    """A world-style map's step rate: the class of the terrain most of its walkable cells have
    (Whisperwind 0xC6: grass and marsh, the river a small part). NO_ENCOUNTERS if none."""
    classes = enc.get("terrain_classes", {})
    walked = Counter(
        str(t)
        for t, c in zip(gba.get("terrain", []), gba["collision"], strict=False)
        if c != BLOCKED_ALL and str(t) in classes
    )
    if not walked:
        return NO_ENCOUNTERS
    return f"{TERRAIN_RATE}{classes[walked.most_common(1)[0][0]]}"


def rate_row(rate: int | str, enc: dict[str, Any]) -> list[int] | None:
    """Chances per step for a GBA rate index or a terrain rate key."""
    if isinstance(rate, str) and rate.startswith(TERRAIN_RATE):
        return enc.get("terrain_rates", {}).get(rate[len(TERRAIN_RATE) :])
    return enc["rates"].get(str(rate))


def step_range(rate: int | str, enc: dict[str, Any]) -> tuple[int, int] | None:
    """The PR's step range for a GBA encounter rate, or None for no encounters."""
    if rate == NO_ENCOUNTERS:
        return None
    row = rate_row(rate, enc)
    if row is None:
        raise ValueError(f"the extract's encounters have no rate {rate}")
    base = expected_steps(enc["rates"][str(BASE_RATE)], enc["rate_out_of"])
    here = expected_steps(row, enc["rate_out_of"])
    scale = here / base
    return round(BASE_STEPS[0] * scale), round(BASE_STEPS[1] * scale)


@dataclass
class Layout:
    """A base party's slots by monster size, for copying positions."""

    slots: list[tuple[int, str]]  # (slot 1-9, size), in slot order
    row: dict[str, str]


def layouts(
    parties: list[dict[str, str]], size_of: dict[str, str]
) -> dict[tuple[str, ...], Layout]:
    """The most used base layout for each multiset of monster sizes."""
    seen: dict[tuple[str, ...], Counter[tuple[tuple[int, str], ...]]] = {}
    rows: dict[tuple[tuple[int, str], ...], dict[str, str]] = {}
    for r in parties:
        slots = tuple(
            (i, size_of[r[f"monster{i}"]])
            for i in range(1, SLOT_COUNT + 1)
            if r[f"monster{i}"] != "0" and r[f"monster{i}"] in size_of
        )
        if not slots or any(
            r[f"monster{i}"] != "0" and r[f"monster{i}"] not in size_of
            for i in range(1, SLOT_COUNT + 1)
        ):
            continue
        key = tuple(sorted(s for _, s in slots))
        seen.setdefault(key, Counter())[slots] += 1
        rows.setdefault(slots, r)
    return {
        k: Layout(list(c.most_common(1)[0][0]), rows[c.most_common(1)[0][0]])
        for k, c in seen.items()
    }


def counts(formation: dict[str, Any]) -> list[tuple[int, int]]:
    """(GBA monster, count) for each group: the middle of its range."""
    return [
        (g["monster"], (g["min"] + g["max"] + 1) // 2)
        for g in formation["groups"]
        if g["max"] > 0
    ]


# what each Dawn of Souls layout holds, by monster size: a formation's counts beyond it are cut in
# group order (the ROM's tables against the battles DoS fields)
LAYOUT_CAPACITY: dict[str, dict[str, int]] = {
    "nine_small": {"small": 9},
    "nine_small_with_flyers": {"small": 9},
    "four_large": {"large": 4},
    "two_large_six_small": {"large": 2, "small": 6},
}


def dos_cut(
    layout: str, wanted: list[tuple[int, int]], sizes: dict[int, str]
) -> list[tuple[int, int]]:
    """The counts Dawn of Souls fields: each group in turn takes what its size still has room
    for; a group left with none is dropped. Layouts not in LAYOUT_CAPACITY are kept whole."""
    room = dict(LAYOUT_CAPACITY.get(layout, {}))
    if not room:
        return wanted
    out = []
    for m, n in wanted:
        size = sizes[m]
        take = min(n, room.get(size, 0))
        room[size] = room.get(size, 0) - take
        if take:
            out.append((m, take))
    return out


def fit(
    wanted: list[tuple[int, int]],
    sizes: dict[int, str],
    lays: dict[tuple[str, ...], Layout],
) -> tuple[list[tuple[int, int]], Layout] | None:
    """The counts and the base layout that holds them: one with exactly their slots, else the
    one with the fewest slots to spare (left empty, as FF1 PR's own parties leave slots at
    monster 0), else the counts lowered (largest group first) until one does."""
    have = list(wanted)
    while True:
        key = tuple(
            sorted(
                SIZE_ALIAS.get(sizes[m], sizes[m]) for m, n in have for _ in range(n)
            )
        )
        if key in lays:
            return have, lays[key]
        need = Counter(key)
        roomy = [
            (len(k) - len(key), k)
            for k in lays
            if all(Counter(k)[size] >= n for size, n in need.items())
        ]
        if roomy:
            return have, lays[min(roomy)[1]]
        biggest = max(range(len(have)), key=lambda i: have[i][1], default=None)
        if biggest is None or have[biggest][1] <= 1:
            return None
        m, n = have[biggest]
        have[biggest] = (m, n - 1)


@dataclass
class Builder:
    header: list[str]
    lays: dict[tuple[str, ...], Layout]
    sizes: dict[int, str]  # GBA monster -> size
    pr_monster: dict[int, int]  # GBA monster -> PR monster
    next_party: int
    parties: dict[tuple[int, int], int] = field(
        default_factory=dict
    )  # (formation, bg) -> id
    rows: list[list[str]] = field(default_factory=list)
    reduced: list[str] = field(default_factory=list)
    # table key -> per tier [[party, weight], ...] (depth_sets)
    depth: dict[str, list[list[list[int]]]] = field(default_factory=dict)
    depth_of: dict[int, str] = field(
        default_factory=dict
    )  # GBA map -> its depth_sets key
    step_rates: dict[int, list[int]] = field(
        default_factory=dict
    )  # GBA map -> rate row
    # GBA map -> its cells' kinds (soc_cells.battle_kinds), where cells differ
    cells: dict[int, tuple[str, list[dict[str, Any]]]] = field(default_factory=dict)
    # an event battle's mark -> [[party, weight], ...]: one party per count Dawn of Souls rolls
    draws: dict[str, list[list[int]]] = field(default_factory=dict)

    def draw(
        self, formation: dict[str, Any], background: int, bgm: int | None = None
    ) -> str | None:
        """For an event battle whose formation rolls its counts (Undead Castle's Revenants:
        1-5), a party for each combination weighted by its ways (``weighted_combinations``),
        under a mark the plugin draws from (Visits.cs); None for a formation with fixed counts."""
        if all(g["min"] == g["max"] for g in formation["groups"]):
            return None
        key = f"{DRAW_MARK}{formation['id']}_{background}"
        if key not in self.draws:
            weighted = weighted_combinations(formation, self.sizes)
            parties = [
                self.party(formation, background, bgm, combo) for combo, _ in weighted
            ]
            self.draws[key] = [
                [p, w] for p, (_, w) in zip(parties, weighted, strict=True) if p
            ]
        return key if self.draws[key] else None

    def party(
        self,
        formation: dict[str, Any],
        background: int,
        bgm: int | None = None,
        wanted: list[tuple[int, int]] | None = None,
    ) -> int | None:
        """The formation's party on ``background``: with the middle of each group's range, or
        with the counts ``wanted`` ((GBA monster, count) per group present)."""
        key: tuple[Any, ...] = (formation["id"], background)
        if wanted is not None:
            key = (*key, tuple(wanted))
        if key in self.parties:
            return self.parties[key]
        if wanted is None:
            wanted = counts(formation)
        wanted = dos_cut(formation.get("layout", ""), wanted, self.sizes)
        got = fit(wanted, self.sizes, self.lays)
        if got is None:
            self.reduced.append(f"formation {formation['id']}: no base layout")
            return None
        have, lay = got
        if have != wanted:
            self.reduced.append(f"formation {formation['id']}: {wanted} as {have}")
        row = dict(lay.row)
        row["id"] = str(self.next_party)
        row["battle_background_asset_id"] = str(background)
        if bgm is not None:
            row["battle_bgm_asset_id"] = str(bgm)
        row["not_escape"] = "0" if formation["can_run"] else NOT_ESCAPABLE
        if not formation["can_run"]:
            # Dawn of Souls rolls preemptive and ambush only for runnable formations (ROM
            # 0x080789B6): FF1 PR's patterns 5 (preemptive) and 6 (ambush) off
            for col in SURPRISE_PATTERNS:
                row[col] = PATTERN_OFF
        for i in range(1, SLOT_COUNT + 1):
            row[f"monster{i}"] = "0"
        pool = {
            s: [
                self.pr_monster.get(m, m + 1)
                for m, n in have
                for _ in range(n)
                if SIZE_ALIAS.get(self.sizes[m], self.sizes[m]) == s
            ]
            for s in SIZES
        }
        for slot, size in lay.slots:
            # a layout with room to spare: its extra slots stay empty
            row[f"monster{slot}"] = str(pool[size].pop(0)) if pool[size] else "0"
        for m, x in AT_THE_EDGE.items():
            for slot, _ in lay.slots:
                if row[f"monster{slot}"] == str(self.pr_monster.get(m, m + 1)):
                    row[f"monster{slot}_x_position"] = x
        self.parties[key] = self.next_party
        self.next_party += 1
        self.rows.append([row[h] for h in self.header])
        return self.parties[key]


def _rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        return list(reader.fieldnames or []), rows


def monster_set_row(
    header: list[str], set_id: int, weighted: list[tuple[int, int]]
) -> list[str]:
    """A monster set whose rates sum to SET_WHOLE: past the step threshold FF1 PR rolls 1-1000
    against the set's rates each step and starts a battle only inside them (learned from the
    FF6 kit's notes on the shared engine; every FF1 PR set sums to 1000), so the slot odds are
    scaled to the whole, largest remainders rounding up."""
    row = dict.fromkeys(header, "0")
    row["id"] = str(set_id)
    total = sum(w for _, w in weighted) or 1
    exact = [w * SET_WHOLE / total for _, w in weighted]
    rates = [int(x) for x in exact]
    for i in sorted(range(len(exact)), key=lambda i: exact[i] - rates[i], reverse=True)[
        : SET_WHOLE - sum(rates)
    ]:
        rates[i] += 1
    for n, ((party, _), rate) in enumerate(zip(weighted, rates, strict=True), start=1):
        row[f"monster_set{n}"], row[f"monster_set{n}_rate"] = str(party), str(rate)
    return [row[h] for h in header]


ROLL_BYTE = (
    256  # a group's count roll: one byte of the GBA's random number (ROM 0x08074B36-3A)
)
INT_TOTAL_MAX = (
    2**31 - 1
)  # the plugin sums a tier's weights in an int (VisitLogic.TotalWeight)
EXACT_RANGED_MAX = 3  # 64 slot odds x 256^3 fits an int; past that, weights round


DRAW_MARK = (
    "soc_draw_"  # an Encount's second string: draw the party from visits.json "draws"
)


def roll_ways(n: int) -> list[int]:
    """Of the 256 values of the roll byte, how many give each of a group's n counts, lowest first.
    Dawn of Souls takes count = min + (byte mod n) (ROM 0x08074B30-48, SWI Div's remainder), so
    the lowest 256 mod n counts get one more way than the rest (n = 3: 86, 85, 85)."""
    return [ROLL_BYTE // n + (1 if k < ROLL_BYTE % n else 0) for k in range(n)]


def combinations(formation: dict[str, Any]) -> list[list[tuple[int, int]]]:
    """Every count combination of the formation's groups, each count from min to max, as Dawn
    of Souls rolls them per battle; groups at 0 left out, an empty battle dropped."""
    return [combo for combo, _ in weighted_combinations(formation)]


# layout byte 1 (0x08074CF4) rolls each group's count from the random number's LOW byte
# (0x08074D30) and places large monsters (size byte nonzero) in two slots, small ones in six
SPLIT_LAYOUT = "two_large_six_small"
SPLIT_ROOM = {True: 2, False: 6}  # large?
SMALL_SIZE = "small"
# the random routine 0x080696AC: x = x * 0x6C078965 + 7 (mod 2^32); its low byte depends only on
# the low byte before it (x 0x65 + 7 mod 256, a full cycle of the 256 values)
LCG_LOW_MULT, LCG_ADD = 0x65, 7
LCG_MULT = 0x6C078965
# the other layouts' loop (0x08074B06) rolls bits 16-23 (0x08074B36-3A), which depend only on bits
# 0-23 before the call; the groups share these layouts' slots (the caps of 0x08074A5C)
ROLL_SHIFT = 16
SHARED_ROOM = {"nine_small": 9, "nine_small_with_flyers": 9, "four_large": 4}
TIED_EXPONENT = 3  # their outcomes are out of 2^24
STATE_CHUNK = 1 << 20  # states tried at a time


def lcg_low(s: int) -> int:
    """The random number's low byte after one call, from the low byte before it."""
    return (s * LCG_LOW_MULT + LCG_ADD) % ROLL_BYTE


def ranged_groups(formation: dict[str, Any]) -> int:
    """How many of the formation's groups roll a count (min below max)."""
    return sum(g["max"] > g["min"] for g in formation["groups"])


def roll_exponent(formation: dict[str, Any]) -> int:
    """The power of 256 its combinations' ways are out of: one per ranged group, but a layout-1
    formation's whole outcome is fixed by one low byte (``split_layout_combinations``) and two or
    more ranged groups in shared slots by the state's low 24 bits (``shared_layout_ways``)."""
    if formation.get("layout") == SPLIT_LAYOUT:
        return 1
    return TIED_EXPONENT if rolls_tied(formation) else ranged_groups(formation)


def rolls_tied(formation: dict[str, Any]) -> bool:
    """Whether its groups' counts depend on each other's: two or more roll, in shared slots. A
    single rolled byte is even over the states, whatever calls come before it."""
    return formation.get("layout") in SHARED_ROOM and ranged_groups(formation) > 1


@cache
def shared_layout_ways(
    ranges: tuple[tuple[int, int], ...], room: int, shift: int = ROLL_SHIFT
) -> dict[tuple[int, ...], int]:
    """How many of the 2^(shift + 8) states the random number can hold when the set-up starts give
    each set of rolled counts. Per group (0x08074B06 loop): one call of 0x080696AC, count =
    min + (the byte at ``shift`` mod (max - min + 1)); then one more call per monster placed while
    the layout has room (0x08076604), so the later groups' bytes hang on the earlier rolls."""
    out: Counter[tuple[int, ...]] = Counter()
    states = 1 << (shift + 8)
    for first in range(0, states, STATE_CHUNK):
        x = np.arange(first, min(first + STATE_CHUNK, states), dtype=np.uint32)
        left = np.full(x.shape, room, dtype=np.int64)
        code = np.zeros(x.shape, dtype=np.int64)  # the counts, one byte a group
        for low, high in ranges:
            x = x * np.uint32(LCG_MULT) + np.uint32(LCG_ADD)
            byte = (x >> np.uint32(shift)).astype(np.int64) % ROLL_BYTE
            count = low + byte % (high - low + 1)
            code = code * ROLL_BYTE + count
            placed = np.minimum(count, left)
            left -= placed
            for n in range(int(placed.max())):
                called = x * np.uint32(LCG_MULT) + np.uint32(LCG_ADD)
                x = np.where(placed > n, called, x)
        for value, ways in zip(*np.unique(code, return_counts=True), strict=True):
            out[tuple(int(value).to_bytes(len(ranges), "big"))] += int(ways)
    return dict(out)


def split_layout_combinations(
    formation: dict[str, Any], sizes: dict[int, str]
) -> list[tuple[list[tuple[int, int]], int]]:
    """A layout-1 formation's placed counts with their ways out of 256, from every low byte the
    random number can hold when the set-up starts. Per group (0x08074D00 loop): one call
    of 0x080696AC, count = min + (low byte mod (max - min + 1)); then, per monster placed while its
    size has room, 0x08076604 calls 0x080696AC once more (its other callees make no call: read
    2026-12-01). So each group's count is fixed by the earlier rolls: the groups are tied."""
    out: dict[tuple[tuple[int, int], ...], int] = {}
    for start in range(ROLL_BYTE):
        s, room, combo = start, dict(SPLIT_ROOM), []
        for g in formation["groups"]:
            s = lcg_low(s)
            count = g["min"] + s % (g["max"] - g["min"] + 1)
            large = sizes[g["monster"]] != SMALL_SIZE
            placed = min(count, room[large])
            room[large] -= placed
            for _ in range(placed):
                s = lcg_low(s)
            if placed:
                combo.append((g["monster"], placed))
        if combo:
            out[tuple(combo)] = out.get(tuple(combo), 0) + 1
    return [(list(k), w) for k, w in out.items()]


def weighted_combinations(
    formation: dict[str, Any], sizes: dict[int, str] | None = None
) -> list[tuple[list[tuple[int, int]], int]]:
    """Each count combination with its ways out of 256^roll_exponent: in layout 1 (given the
    monsters' ``sizes``) the tied rolls of ``split_layout_combinations``, for two or more ranged
    groups in shared slots those of ``shared_layout_ways``; elsewhere at most one group rolls, so
    a combination's ways are its count's."""
    import itertools

    if sizes is not None and formation.get("layout") == SPLIT_LAYOUT:
        return split_layout_combinations(formation, sizes)

    choices = [
        list(zip(range(g["min"], g["max"] + 1), roll_ways(g["max"] - g["min"] + 1)))
        for g in formation["groups"]
    ]
    tied = (
        shared_layout_ways(
            tuple((g["min"], g["max"]) for g in formation["groups"]),
            SHARED_ROOM[formation["layout"]],
        )
        if rolls_tied(formation)
        else None
    )
    out = []
    for picked in itertools.product(*choices):
        combo = [
            (g["monster"], n)
            for g, (n, _) in zip(formation["groups"], picked, strict=True)
            if n
        ]
        if combo:
            ways = 1  # a fixed group rolls too, but all 256 bytes give its one count
            for g, (_, w) in zip(formation["groups"], picked, strict=True):
                ways *= w if g["max"] > g["min"] else 1
            if tied is not None:
                ways = tied.get(tuple(n for n, _ in picked), 0)
            out.append((combo, ways))
    return out


def depth_key(table: str, background: int) -> str:
    return f"{table}@{background}"


def tier_weights(
    slot_odds: list[int], table: list[dict[str, Any]], b: Builder, bg: int
) -> dict[int, int]:
    """A tier's parties weighted as Dawn of Souls rolls them: slot odds x the combination's
    ways x 256^(G - its formation's roll_exponent), G the largest in the tier, so the tier
    sums to sum(slot odds) x 256^G and every party's odds are exact. Past
    EXACT_RANGED_MAX that total overflows the plugin's int: the weights are
    scaled to 256^EXACT_RANGED_MAX and rounded by largest remainder."""
    from fractions import Fraction

    top = max((roll_exponent(f) for f in table), default=0)
    scale = ROLL_BYTE ** min(top, EXACT_RANGED_MAX)
    exact: dict[int, Fraction] = {}
    for odds, formation in zip(slot_odds, table, strict=True):
        r = roll_exponent(formation)
        for combo, ways in weighted_combinations(formation, b.sizes):
            pid = b.party(formation, bg, wanted=combo)
            if pid is not None:
                share = Fraction(odds * ways * scale, ROLL_BYTE**r)
                exact[pid] = exact.get(pid, Fraction(0)) + share
    whole = {p: int(w) for p, w in exact.items()}  # floor: weights are positive
    left = round(sum(exact.values())) - sum(whole.values())
    for p in sorted(exact, key=lambda p: exact[p] - whole[p], reverse=True)[:left]:
        whole[p] += 1
    if sum(whole.values()) > INT_TOTAL_MAX:
        raise ValueError(
            f"tier weights {sum(whole.values())} overflow the plugin's int"
        )
    return whole


def depth_sets(
    enc: dict[str, Any],
    formations: list[dict[str, Any]],
    b: Builder,
    wanted: set[tuple[str, int]],
) -> dict[str, list[list[list[int]]]]:
    """Every GBA encounter table at every tier as weighted PR parties: [[party, weight], ...] per
    tier, keyed ``table@background`` for each (table, battle background) a map uses. Dawn of
    Souls picks a map's tier from the visit's depth (floor // 10), so a map met at any depth
    needs all four; the party carries the map's own background."""
    out: dict[str, list[list[list[int]]]] = {}
    for key, bg in sorted(wanted):
        tiers = enc["tables"].get(key)
        if tiers is None:
            raise ValueError(f"the extract's encounters have no table {key}")
        rows = []
        for table in tiers:
            weights = tier_weights(
                enc[SLOT_ODDS_KEY], [formations[f] for f in table], b, bg
            )
            rows.append([[p, w] for p, w in weights.items()])
        out[depth_key(key, bg)] = rows
    return out


def floor_tables(
    enc: dict[str, Any], dungeon: int, floor: int, gba_map: int
) -> list[int] | None:
    for d in enc["by_depth"]:
        if d["dungeon"] != dungeon:
            continue
        for f in d["floors"]:
            if f["floor"] == floor:
                for m in f.get("maps") or []:
                    if m["map"] == gba_map:
                        return m["formations"]
    return None


SLOT_ODDS_KEY = "slot_odds"


def base_background(
    export: Path,
    base_map: str,
    sets: dict[str, dict[str, str]],
    parties: dict[str, dict[str, str]],
) -> int:
    """The battle background of the base map's own random battles (its set's first party)."""
    _, maps = _rows(export / MASTER_DIR / "map.csv")
    row = next(r for r in maps if r["map_name"] == base_map)
    s = sets.get(row["monster_set_id"])
    if s is not None:
        for n in range(1, 17):
            p = parties.get(s.get(f"monster_set{n}", "0"))
            if p is not None:
                return int(p["battle_background_asset_id"])
    return 1


# Dawn of Souls' battle backgrounds 0x00-0x1E are FF1 PR's backgrounds 1-31 in the same order
# (checked on the 19 ids both games use with a place name); 0x1F-0x26
# (Lava Shrine, Dark Woods, the six sunsets) have no FF1 PR picture
LAST_SHARED_BACKGROUND = 0x1E


# Dawn of Souls' own backgrounds are palette swaps of older ones (same tiles and map, ROM table
# 0x08222604, checked by script): each takes FF1 PR's
# painting of the background it recolours. Lava Shrine <- Sunken Shrine, Dark Woods <- Deep Forest,
# the sunsets <- Fields, Lake, Forest, Desert, Marsh, Swamp.
CLOSEST_BACKGROUND = {
    0x1F: 15, 0x20: 5, 0x21: 1, 0x22: 8, 0x23: 3, 0x24: 11, 0x25: 10, 0x26: 9,
}  # fmt: skip


# Dawn of Souls' own backgrounds recoloured from FF1 PR's paintings by this build (soc_backgrounds):
# Dawn of Souls id -> the new FF1 PR background id
NEW_BACKGROUNDS: dict[int, int] = {}


def pr_background(dos: int | None, fallback: int) -> int:
    """FF1 PR's background for a Dawn of Souls one: the same picture (DoS id + 1), the closest
    FF1 PR painting of the background one of Dawn of Souls' own recolours, else ``fallback``."""
    if dos is not None and dos in NEW_BACKGROUNDS:
        return NEW_BACKGROUNDS[dos]
    if dos is not None and dos in CLOSEST_BACKGROUND:
        return CLOSEST_BACKGROUND[dos]
    if dos is None or not 0 <= dos <= LAST_SHARED_BACKGROUND:
        return fallback
    return dos + 1


def map_background(
    gba: dict[str, Any],
    enc: dict[str, Any],
    export: Path,
    base_map: str,
    sets: dict[str, dict[str, str]],
    parties: dict[str, dict[str, str]],
) -> int:
    """A floor's random-battle background: its own Dawn of Souls byte (ROM 0x082176F8), except on
    the world-style maps, whose background goes by terrain (0xC6's sunsets: not in FF1 PR)."""
    fallback = base_background(export, base_map, sets, parties)
    if gba["id"] in enc.get("terrain_maps", []):
        return fallback
    return pr_background(gba.get("battle_background"), fallback)


def build_all(
    export: Path,
    gba_dir: Path,
    mod: ModWriter,
    floors: list[tuple[int, int, int, int, str]],
    pr_monster: dict[int, int],
) -> tuple[dict[int, dict[str, str]], Builder]:
    """``floors``: (GBA map, dungeon index, floor number, GBA encounter rate, base PR map) of every
    map that may have encounters. Returns map.csv values per GBA map, and the reductions."""
    enc = json.loads((gba_dir / "encounters.json").read_text(encoding="utf-8"))
    formations = json.loads((gba_dir / "formations.json").read_text(encoding="utf-8"))
    monsters = json.loads((gba_dir / "monsters.json").read_text(encoding="utf-8"))
    master = export / MASTER_DIR
    party_header, party_rows = _rows(master / "monster_party.csv")
    set_header, set_rows = _rows(master / "monster_set.csv")
    from soc_monsters import FIRST_NEW

    pr_of = dict(pr_monster)
    sizes = {m["id"]: m["size"] for m in monsters}
    # base monsters: GBA id -> PR id by the base pairs (name), for parties with base monsters
    import soc_monsters

    game = soc_monsters.load(export, gba_dir)
    for g, r in soc_monsters.pairs(game):
        pr_of.setdefault(g["id"], int(r["id"]))
    size_of = {str(pr): sizes[g] for g, pr in pr_of.items() if g < FIRST_NEW}
    b = Builder(
        party_header,
        layouts(party_rows, size_of),
        sizes,
        pr_of,
        soc_ids.first("monster_party"),
    )
    sets = {r["id"]: r for r in set_rows}
    parties = {r["id"]: r for r in party_rows}
    next_set = soc_ids.first("monster_set")
    new_sets, out = [], {}
    terrain_wanted: set[tuple[str, int]] = (
        set()
    )  # world-style maps' tables by terrain background
    for gba_map, dungeon, floor, rate, base_map in floors:
        gba = json.loads(
            (gba_dir / "maps" / f"{gba_map:02x}.json").read_text(encoding="utf-8")
        )
        if gba_map in enc.get("terrain_maps", []) and rate == NO_ENCOUNTERS:
            # a world-style map: FF1 PR's own step range from its commonest terrain; the
            # plugin rolls each cell at its own terrain's rate (cells below)
            rate = terrain_rate_key(gba, enc)
        steps = step_range(rate, enc)
        row = rate_row(rate, enc)
        if row:
            b.step_rates[gba_map] = row
            land: dict[int, str] | None = None
            sea_key: str | None = None
            corridor_key: str | None = None
            if gba_map in VIEW_BACKGROUNDS:
                key = next(m["table"] for m in enc["maps"] if m["map"] == gba_map)
                pr_bg = pr_background(
                    VIEW_BACKGROUNDS[gba_map][0],
                    base_background(export, base_map, sets, parties),
                )
                terrain_wanted.add((key, pr_bg))
                corridor_key = depth_key(key, pr_bg)
            if gba_map in enc.get("terrain_maps", []):
                # each terrain's battles on its own background, from the map's table (Dawn of Souls
                # picks the background by terrain on these maps)
                key = next(
                    (m.get("table") for m in enc["maps"] if m["map"] == gba_map), None
                )
                if key is not None:
                    by_terrain = TERRAIN_BACKGROUNDS.get(
                        gba_map, WORLD_TERRAIN_BACKGROUNDS
                    )
                    fallback = base_background(export, base_map, sets, parties)
                    land = {}
                    for t, dos_bg in enumerate(by_terrain):
                        pr_bg = pr_background(dos_bg, fallback)
                        terrain_wanted.add((key, pr_bg))
                        land[t] = depth_key(key, pr_bg)
                        # the sea's own table while sailing (Hellfire's small worlds), on the
                        # sea's background
                        sea = next(
                            (
                                m.get("sea_table")
                                for m in enc["maps"]
                                if m["map"] == gba_map
                            ),
                            None,
                        )
                        if t == soc_cells.SEA_TERRAIN and sea:
                            terrain_wanted.add((sea, pr_bg))
                            sea_key = depth_key(sea, pr_bg)
            kinds = soc_cells.battle_kinds(
                gba,
                row,
                enc.get("terrain_classes", {}),
                enc.get("terrain_rates", {}),
                land,
                sea_key,
                corridor_key,
            )
            if kinds is not None:
                b.cells[gba_map] = kinds
        table = floor_tables(enc, dungeon, floor, gba_map)
        if steps is None or not table:
            out[gba_map] = {"monster_set_id": "0"}
            continue
        bg = map_background(gba, enc, export, base_map, sets, parties)
        weights: Counter[int] = Counter()
        for slot, fid in enumerate(table):
            pid = b.party(formations[fid], bg)
            if pid is not None:
                weights[pid] += enc[SLOT_ODDS_KEY][slot]
        new_sets.append(monster_set_row(set_header, next_set, list(weights.items())))
        out[gba_map] = {
            "monster_set_id": str(next_set),
            "required_steps_min": str(steps[0]),
            "required_steps_max": str(steps[1]),
        }
        next_set += 1
    add_rows(mod, export, "monster_set", new_sets)
    # every table at every tier, for the plugin's visits (a map's table at the visit's depth)
    wanted: set[tuple[str, int]] = set()
    for gba_map, _, _, _, base_map in floors:
        key = next((m.get("table") for m in enc["maps"] if m["map"] == gba_map), None)
        if key is not None:
            gba = json.loads(
                (gba_dir / "maps" / f"{gba_map:02x}.json").read_text(encoding="utf-8")
            )
            bg = map_background(gba, enc, export, base_map, sets, parties)
            wanted.add((key, bg))
            b.depth_of[gba_map] = depth_key(key, bg)
    b.depth = depth_sets(enc, formations, b, wanted | terrain_wanted)
    log.info("%d parties, %d monster sets", len(b.rows), len(new_sets))
    return out, b
