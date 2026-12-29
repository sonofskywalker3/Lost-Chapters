"""The European release's map records.

It has no table of them: its names come in five languages, so a routine run at start-up writes one 28-byte record a
map into RAM, copying some from the ROM and putting the others together in code. That routine is straight-line Thumb
code with no input, so it is run here, on the player's own ROM, and the records are read from what it wrote.
"""

from __future__ import annotations

from functools import lru_cache

from legacy.common.binary import GBA_ROM_BASE, Rom
from legacy.common.errors import FormatError

RECORD_WORDS = 7  # grid, tileset, map type, name, one-line name, doors, door count
WORD = 4
MASK = 0xFFFFFFFF
RAM = range(0x02000000, 0x02040000)
STACK = 0x03007F00
MAX_STEPS = 20000
SP = 13


def _signed(value: int, bits: int) -> int:
    return value - (1 << bits) if value >> (bits - 1) else value


class _Machine:
    """The Thumb instructions the routine uses; any other is an error, never skipped."""

    def __init__(self, rom: Rom, start: int, fill: int) -> None:
        self.rom, self.fill = rom, GBA_ROM_BASE + fill
        self.r = [0] * 16
        self.r[SP], self.pc = STACK, GBA_ROM_BASE + start
        self.memory: dict[int, int] = {}
        self.done = False

    def load(self, address: int) -> int:
        if GBA_ROM_BASE <= address < GBA_ROM_BASE + len(self.rom):
            return self.rom.u32(address - GBA_ROM_BASE)
        return self.memory.get(address, 0)

    def step(self) -> None:
        op, r = self.rom.u16(self.pc - GBA_ROM_BASE), self.r
        here, self.pc = self.pc, self.pc + 2
        d, s, n, five = op & 7, op >> 3 & 7, op >> 6 & 7, op >> 6 & 31
        high, low = op >> 8 & 7, op & 0xFF
        kind, top = op >> 11, op >> 8
        if kind == 0b00000:  # lsl; with 0, a move
            r[d] = r[s] << five & MASK
        elif kind == 0b00011:  # add or sub of a register or a small number
            value = n if op & 0x400 else r[n]
            r[d] = (r[s] - value if op & 0x200 else r[s] + value) & MASK
        elif kind == 0b00100:
            r[high] = low
        elif kind == 0b00110:
            r[high] = (r[high] + low) & MASK
        elif kind == 0b00111:
            r[high] = (r[high] - low) & MASK
        elif top in (0x44, 0x46):  # add, mov with the high registers
            d, s = d | op >> 4 & 8, op >> 3 & 15
            r[d] = (r[s] + (r[d] if top == 0x44 else 0)) & MASK
        elif kind == 0b01001:  # a word after the code
            r[high] = self.load((here + 4 & ~3) + low * WORD)
        elif kind == 0b01100:
            self.memory[r[s] + five * WORD] = r[d]
        elif kind == 0b01101:
            r[d] = self.load(r[s] + five * WORD)
        elif kind in (0b11000, 0b11001):  # stm, ldm
            for k in (k for k in range(8) if op >> k & 1):
                if kind & 1:
                    r[k] = self.load(r[high])
                else:
                    self.memory[r[high]] = r[k]
                r[high] += WORD
        elif kind == 0b11100:
            self.pc = here + 4 + _signed(op & 0x7FF, 11) * 2
        elif kind == 0b11110:
            self._call(here, op)
        elif top in (0xB4, 0xB5):
            pass  # push: nothing here reads the saved registers
        elif top in (0xBC, 0xBD):
            self.done = True
        else:
            raise FormatError(f"map records: instruction {op:04X} at 0x{here:X}")

    def _call(self, here: int, op: int) -> None:
        """The only call there is: fill r2 bytes from r0 on with zero (r1)."""
        second = self.rom.u16(self.pc - GBA_ROM_BASE)
        self.pc += 2
        target = here + 4 + (_signed(op & 0x7FF, 11) << 12) + (second & 0x7FF) * 2
        if target != self.fill or self.r[1]:
            raise FormatError(f"map records: call of 0x{target:X} at 0x{here:X}")
        for at in range(self.r[0], self.r[0] + self.r[2], WORD):
            self.memory[at] = 0


@lru_cache(maxsize=2)
def map_records(rom: Rom, routine: tuple[int, int], count: int) -> tuple[bytes, ...]:
    """``count`` records of RECORD_WORDS words, as the routine at ``routine[0]`` writes them; it clears memory
    with the one at ``routine[1]``."""
    machine = _Machine(rom, *routine)
    for _ in range(MAX_STEPS):
        machine.step()
        if machine.done:
            break
    else:
        raise FormatError("map records: the routine does not end")
    written = {a: v for a, v in machine.memory.items() if a in RAM}
    size, first = RECORD_WORDS * WORD, min(written, default=0)
    if max(written, default=0) != first + size * count - WORD:
        raise FormatError(f"map records: the routine does not write {count} of them")
    return tuple(
        b"".join(
            written.get(first + size * m + WORD * k, 0).to_bytes(WORD, "little")
            for k in range(RECORD_WORDS)
        )
        for m in range(count)
    )
