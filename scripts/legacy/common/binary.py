"""Bounds-checked little-endian reads from a ROM image."""

from __future__ import annotations

import struct

from .errors import FormatError

GBA_ROM_BASE = 0x08000000
GBA_ROM_LIMIT = 0x0A000000


class Rom:
    """A ROM image with typed, bounds-checked accessors. Offsets are file offsets."""

    def __init__(self, data: bytes) -> None:
        self.data = data

    def __len__(self) -> int:
        return len(self.data)

    def bytes_at(self, offset: int, length: int) -> bytes:
        if offset < 0 or length < 0 or offset + length > len(self.data):
            raise FormatError(
                f"read of {length} bytes at 0x{offset:X} is outside the image"
            )
        return self.data[offset : offset + length]

    def u8(self, offset: int) -> int:
        return self.bytes_at(offset, 1)[0]

    def u16(self, offset: int) -> int:
        return struct.unpack_from("<H", self.bytes_at(offset, 2))[0]

    def u32(self, offset: int) -> int:
        return struct.unpack_from("<I", self.bytes_at(offset, 4))[0]

    def s8(self, offset: int) -> int:
        return struct.unpack_from("<b", self.bytes_at(offset, 1))[0]

    def s16(self, offset: int) -> int:
        return struct.unpack_from("<h", self.bytes_at(offset, 2))[0]

    def gba_pointer(self, offset: int) -> int:
        """Read a GBA cartridge address and return it as a file offset."""
        return gba_offset(self.u32(offset))

    def is_gba_pointer(self, offset: int) -> bool:
        value = self.u32(offset)
        return GBA_ROM_BASE <= value < GBA_ROM_BASE + len(self.data)


def gba_offset(address: int) -> int:
    """Convert a GBA cartridge address (0x08xxxxxx or its 0x09 mirror range) to a file offset."""
    if not GBA_ROM_BASE <= address < GBA_ROM_LIMIT:
        raise FormatError(f"0x{address:08X} is not a GBA cartridge address")
    return address - GBA_ROM_BASE
