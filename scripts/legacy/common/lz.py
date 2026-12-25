"""The GBA and DS BIOS LZ77 format (type 0x10), as used by SWI 0x11/0x12."""

from __future__ import annotations

from .errors import FormatError

LZ77_TYPE = 0x10
HEADER_BYTES = 4
FLAG_BITS = 8
MIN_MATCH = 3
TOP_FLAG = 0x80


def lz77_size(data: bytes, offset: int = 0) -> int:
    """Return the decompressed size declared by a type 0x10 header."""
    if offset < 0 or offset + HEADER_BYTES > len(data) or data[offset] != LZ77_TYPE:
        raise FormatError(f"no LZ77 header at 0x{offset:X}")
    return int.from_bytes(data[offset + 1 : offset + HEADER_BYTES], "little")


def lz77_decompress(data: bytes, offset: int = 0) -> tuple[bytes, int]:
    """Decompress a type 0x10 stream. Returns the data and the number of source bytes consumed."""
    size = lz77_size(data, offset)
    out = bytearray()
    pos = offset + HEADER_BYTES
    try:
        while len(out) < size:
            flags = data[pos]
            pos += 1
            for bit in range(FLAG_BITS):
                if len(out) >= size:
                    break
                if flags & (TOP_FLAG >> bit):
                    pair = (data[pos] << 8) | data[pos + 1]
                    pos += 2
                    length = (pair >> 12) + MIN_MATCH
                    distance = (pair & 0x0FFF) + 1
                    if distance > len(out):
                        raise FormatError(
                            f"LZ77 match at 0x{pos - 2:X} reaches before the output start"
                        )
                    for _ in range(length):
                        out.append(out[-distance])
                else:
                    out.append(data[pos])
                    pos += 1
    except IndexError as exc:
        raise FormatError(
            f"LZ77 stream at 0x{offset:X} runs past the end of the image"
        ) from exc
    return bytes(out[:size]), pos - offset
