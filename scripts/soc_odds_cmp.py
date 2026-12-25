"""Compare a build's encounter odds (visits.json ``encounters`` and ``draws``) with Dawn of Souls' ROM.

Reads every table, the 64-roll slot table and each formation's 20-byte record straight from the ROM (not
the extract the builder used) and applies the original's count roll as its code reads it: per group, until
monster 0xFF (0x08074B06 loop), count = min + (byte mod (max - min + 1)), byte = bits 16-23 of the random
routine 0x080696AC (0x08074B36-3A; 0x08000F0C is SWI Div, its remainder). With one group rolling, each
count's chance is found by trying all 256 bytes; with more, the groups are tied through the routine's own
calls, and all 2^24 low states are tried (``shared_odds``). Layout 1 rolls the LOW byte instead
(``split_combos``: all 256 starting low bytes). A built party's expected chance in its tier is the sum over the
(slot, combination) pairs whose monsters it holds; the built weight, scaled by the tier's total, must be
within one unit per built party holding it (exact where the tier's total holds it). Every party, tier and draw is listed when it
differs; ``--plant`` doubles one built weight first, to show the comparison can fail.

    uv run python scripts/soc_odds_cmp.py <build out> --rom <Dawn of Souls (USA).gba> --export <PR export>
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
from collections import Counter
from fractions import Fraction
from functools import cache
from itertools import product
from pathlib import Path

import numpy as np
from soc_modwriter import mod_files

sys.path.insert(0, str(Path(__file__).resolve().parent))

from legacy.common.binary import Rom

LOG = logging.getLogger("soc_odds_cmp")
FORMATION_TABLE, FORMATION_SIZE = 0x2288B4, 20  # ROM 0x08074B06: 0x082288B4 + 20 x id
GROUPS, GROUP_AT, GROUP_SIZE = 4, 4, 4  # group +0 monster, +1 min, +2 max
END_OF_GROUPS = 0xFF
# what the set-up places: one running count against a cap by layout byte (record +0; jump table
# 0x08074A5C: 0 and 5 -> 9, 2 -> 4, 3, 4, 6 -> 1), groups in order, a group cut at the cap; layout 1
# (0x08074CF4) counts large (size byte 0x08223644 + monster nonzero) and small apart: 2 and 6
TOTAL_CAP = {0: 9, 2: 4, 3: 1, 4: 1, 5: 9, 6: 1}
SPLIT_LAYOUT, SIZE_TABLE, SPLIT_CAP = 1, 0x223644, {True: 2, False: 6}
# the random routine 0x080696AC: x = x * (literal 0x080696C0) + 7; layout 1 reads the low byte
RAND_MULT_LITERAL, RAND_ADD, LOW_BYTE = 0x0696C0, 7, 0xFF
STATE_BITS = (
    24  # the other layouts read bits 16-23: only bits 0-23 before a call reach them
)
SLOT_TABLE, SLOT_ROLLS, SLOTS = 0x2170A0, 64, 8
TIERS = 4
BYTE_VALUES = 256
FIRST_NEW = (
    128  # GBA monsters from here are Soul of Chaos's own (PR ids after FF1 PR's last)
)
PARTY_SLOTS = 9
PARTIES = "master/Assets/GameAssets/Serial/Data/Master/monster_party.csv"
MONSTERS = "master/Assets/GameAssets/Serial/Data/Master/monster.csv"
DRAW_MARK = "soc_draw_"

Party = tuple[tuple[int, int], ...]  # sorted (PR monster, count)


def groups(rom: Rom, fid: int) -> list[tuple[int, int, int]]:
    """(GBA monster, min, max) per group, as the battle set-up loops them."""
    out = []
    for g in range(GROUPS):
        at = FORMATION_TABLE + FORMATION_SIZE * fid + GROUP_AT + GROUP_SIZE * g
        monster = rom.u8(at)
        if monster == END_OF_GROUPS:
            break
        out.append((monster, rom.u8(at + 1), rom.u8(at + 2)))
    return out


def count_odds(low: int, high: int) -> dict[int, Fraction]:
    """Each count's chance, from all 256 roll bytes."""
    hits = Counter(low + b % (high - low + 1) for b in range(BYTE_VALUES))
    return {n: Fraction(k, BYTE_VALUES) for n, k in hits.items()}


def split_combos(
    rom: Rom, fid: int, pr: dict[int, int]
) -> tuple[dict[Party, Fraction], Fraction]:
    """Layout 1 (0x08074CF4): each group's count is min + (LOW byte of 0x080696AC's result mod n)
    (0x08074D30), and each monster placed calls 0x080696AC once more (0x08076604, its 0x0807669C
    call); the low byte of x * mult + 7 depends only on the low byte before it, so one starting
    low byte fixes the whole formation: all 256 are tried."""
    mult = rom.u32(RAND_MULT_LITERAL) & LOW_BYTE
    out: dict[Party, Fraction] = {}
    empty = Fraction(0)
    for start in range(BYTE_VALUES):
        state, room, held = start, dict(SPLIT_CAP), Counter()
        for monster, low, high in groups(rom, fid):
            state = (state * mult + RAND_ADD) & LOW_BYTE
            count = low + state % (high - low + 1)
            size = rom.u8(SIZE_TABLE + monster) != 0
            while count and room[size]:
                state = (state * mult + RAND_ADD) & LOW_BYTE
                room[size] -= 1
                count -= 1
                held[pr.get(monster, monster + 1)] += 1
        chance = Fraction(1, BYTE_VALUES)
        if held:
            key = tuple(sorted(held.items()))
            out[key] = out.get(key, Fraction(0)) + chance
        else:
            empty += chance
    return out, empty


@cache
def shared_odds(
    ranges: tuple[tuple[int, int], ...], cap: int, mult: int, bits: int = STATE_BITS
) -> dict[tuple[int, ...], Fraction]:
    """The chance of each set of PLACED counts, over every value of the random number's low
    ``bits`` bits, whose top byte the loop at 0x08074B06 rolls: a call a group, then a call for
    each monster placed (0x08076604's at 0x0807669C)."""
    state = np.arange(1 << bits, dtype=np.uint64)
    mask, step, add = (np.uint64(v) for v in ((1 << bits) - 1, mult, RAND_ADD))
    free = np.full(state.shape, cap)
    key = np.zeros(state.shape, dtype=np.int64)
    for low, high in ranges:
        state = (state * step + add) & mask
        rolled = (state >> np.uint64(bits - 8)).astype(np.int64)
        held = np.minimum(low + rolled % (high - low + 1), free)
        free = free - held
        key = key * (cap + 1) + held
        for n in range(1, int(held.max()) + 1):
            more = held >= n
            state[more] = (state[more] * step + add) & mask
    out = {}
    for k, hits in zip(*np.unique(key, return_counts=True), strict=True):
        rest, placed = int(k), []
        for _ in ranges:
            rest, n = divmod(rest, cap + 1)
            placed.insert(0, n)
        out[tuple(placed)] = Fraction(int(hits), 1 << bits)
    return out


def combos(
    rom: Rom, fid: int, pr: dict[int, int]
) -> tuple[dict[Party, Fraction], Fraction]:
    """Each party the formation can field, with its chance; and the chance of an empty roll."""
    lay = rom.u8(FORMATION_TABLE + FORMATION_SIZE * fid)
    if lay == SPLIT_LAYOUT:
        return split_combos(rom, fid, pr)
    out: dict[Party, Fraction] = {}
    empty = Fraction(0)
    held: Counter[int]
    gs = groups(rom, fid)
    cap = TOTAL_CAP.get(lay, 0)
    if sum(high > low for _, low, high in gs) > 1:
        ranges = tuple((low, high) for _, low, high in gs)
        shared = shared_odds(ranges, cap, rom.u32(RAND_MULT_LITERAL))
        for placed, chance in shared.items():
            held = Counter()
            for (monster, _, _), n in zip(gs, placed, strict=True):
                held[pr.get(monster, monster + 1)] += n
            key = tuple(sorted((+held).items()))
            if key:
                out[key] = out.get(key, Fraction(0)) + chance
            else:
                empty += chance
        return out, empty
    for picked in product(*(count_odds(lo, hi).items() for _, lo, hi in gs)):
        chance = Fraction(1)
        held = Counter()
        room = cap
        for (monster, _, _), (n, p) in zip(gs, picked, strict=True):
            chance *= p
            take = min(n, room)
            room -= take
            if take:
                held[pr.get(monster, monster + 1)] += take
        if held:
            key = tuple(sorted(held.items()))
            out[key] = out.get(key, Fraction(0)) + chance
        else:
            empty += chance
    return out, empty


def pr_ids(build: Path, export: Path) -> dict[int, int]:
    """GBA monster -> PR monster as the build numbers them: base monsters id + 1 or their copy
    (monster_copies.json), Soul of Chaos's own after FF1 PR's last monster in GBA order."""
    with (export / MONSTERS).open(encoding="utf-8", newline="") as f:
        last = max(int(r["id"]) for r in csv.DictReader(f))
    ids = {g: last + 1 + g - FIRST_NEW for g in range(FIRST_NEW, BYTE_VALUES)}
    copies = json.loads((build / "monster_copies.json").read_text(encoding="utf-8"))
    for pr, base in copies["copies"].items():
        ids[base - 1] = int(pr)
    return ids


def parties(build: Path) -> dict[int, Party]:
    with (build / PARTIES).open(encoding="utf-8", newline="") as f:
        return {
            int(r["id"]): tuple(
                sorted(
                    Counter(
                        int(r[f"monster{i}"])
                        for i in range(1, PARTY_SLOTS + 1)
                        if r[f"monster{i}"] != "0"
                    ).items()
                )
            )
            for r in csv.DictReader(f)
        }


def compare(
    built: list[list[int]],
    expected: dict[Party, Fraction],
    party_of: dict[int, Party],
    where: str,
) -> tuple[list[str], Fraction]:
    """Differences between built [[party, weight], ...] and expected chances; the largest error,
    as a share of the built total."""
    total = sum(w for _, w in built)
    whole = sum(expected.values())
    got: dict[Party, int] = Counter()
    pids: Counter[Party] = Counter()  # each built party rounds by under one unit
    for pid, w in built:
        got[party_of[pid]] += w
        pids[party_of[pid]] += 1
    bad, worst = [], Fraction(0)
    keys = sorted(set(got) | set(expected))
    wants = {k: expected.get(k, Fraction(0)) / whole * total for k in keys}
    exact = all(
        w.denominator == 1 for w in wants.values()
    )  # the total holds every chance
    for key in keys:
        want = wants[key]
        err = abs(got.get(key, 0) - want)
        worst = max(worst, err / total)
        if (exact and err) or err >= max(1, pids[key]):
            bad.append(f"{where} {key}: built {got.get(key, 0)}, ROM {float(want):.4f}")
    return bad, worst


def check(
    build: Path, rom: Rom, export: Path, plant: str | None = None
) -> tuple[int, int, list[str], Fraction, int]:
    """(tiers checked, parties checked, differences, largest error, empty rolls dropped)."""
    visits = json.loads((build / "visits.json").read_text(encoding="utf-8"))
    pr = pr_ids(build, export)
    party_of = parties(build)
    odds = [rom.bytes_at(SLOT_TABLE, SLOT_ROLLS).count(s) for s in range(SLOTS)]
    if plant:
        key, tier, n = plant.split(":")
        visits["encounters"][key][int(tier)][int(n)][1] *= 2
    tiers = party_count = empty_hits = 0
    bad: list[str] = []
    worst = Fraction(0)
    for key, built_tiers in sorted(visits["encounters"].items()):
        table = int(key.split("@")[0], 16)
        for t, built in enumerate(built_tiers):
            expected: dict[Party, Fraction] = {}
            for slot in range(SLOTS):
                fid = rom.u16(table + 2 * (t * SLOTS + slot))
                got, empty = combos(rom, fid, pr)
                empty_hits += bool(empty)
                for p, c in got.items():
                    expected[p] = expected.get(p, Fraction(0)) + odds[slot] * c
            b, w = compare(built, expected, party_of, f"{key} tier {t}")
            bad += b
            worst = max(worst, w)
            tiers += 1
            party_count += len(built)
    for mark, built in sorted(visits.get("draws", {}).items()):
        fid = int(mark[len(DRAW_MARK) :].split("_")[0])
        got, _ = combos(rom, fid, pr)
        b, w = compare(built, got, party_of, mark)
        bad += b
        worst = max(worst, w)
        party_count += len(built)
    return tiers, party_count, bad, worst, empty_hits


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("build", type=mod_files)
    p.add_argument("--rom", type=Path, required=True)
    p.add_argument("--export", type=Path, required=True)
    p.add_argument("--plant", help="table@bg:tier:index, that built weight doubled")
    a = p.parse_args(argv)
    rom = Rom(a.rom.read_bytes())
    tiers, n, bad, worst, empty = check(a.build, rom, a.export, a.plant)
    for line in bad:
        LOG.info("DIFF %s", line)
    LOG.info(
        "%d tiers and %d draws' parties: %d parties checked, %d differ; largest error %.3g of a "
        "tier; %d slots can roll an empty battle",
        tiers,
        len(
            json.loads((a.build / "visits.json").read_text(encoding="utf-8")).get(
                "draws", {}
            )
        ),
        n,
        len(bad),
        float(worst),
        empty,
    )
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
