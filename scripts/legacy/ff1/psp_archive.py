"""The PSP release's data archive (``ff1psp.dpk``), its ``Wp16`` compression and inner packages.

Layout of the archive, confirmed by listing all 2033 members and unpacking every ``.PCK``:

* 16-byte header: u32 member count, u32 archive size, 8 unused bytes;
* one 36-byte record per member: name (22 bytes, NUL padded), u16 serial, u32 offset, u32 stored
  size, u32 unpacked size;
* member data, stored raw or as a ``Wp16`` stream.

A ``Wp16`` stream is the magic, a u32 unpacked size, then groups of one u32 flag word (bit 0
first) and up to 32 little-endian 16-bit words. Flag 1: the word is two literal bytes. Flag 0:
a back reference, distance ``(word >> 5) * 2`` bytes and length ``((word & 31) + 2) * 2`` bytes;
distance 0 ends the stream. A reference that reaches before the start of the output reads zeros.

An unpacked ``.PCK`` member is itself a directory: u32 file count, 12 unused bytes, then 36-byte
records with the same field order as the archive's (name 22 bytes, u16 name sum, u32 offset, u32
stored size, u32 unpacked size); members of a package are stored uncompressed, so both sizes agree.

The compression and record fields follow the format description in FF1_Tools (WP16/DOCS),
copyright 2017 Rodger "Iambian" Weisman and Timothy "Geekboy1011" Keller, MIT licence. That
description is of the 3DS release (128-byte header and records); the PSP sizes were measured.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from legacy.common.errors import FormatError

DPK_HEADER_BYTES = 16
DPK_RECORD_BYTES = 36
DPK_NAME_BYTES = 22
WP16_MAGIC = b"Wp16"
WP16_HEADER_BYTES = 8
WP16_FLAG_BITS = 32
WP16_LENGTH_MASK = 0x1F
WP16_DISTANCE_SHIFT = 5
WP16_MIN_WORDS = 2
PCK_HEADER_BYTES = 16
PCK_RECORD_BYTES = 36
PCK_NAME_BYTES = 22
PCK_OFFSET_AT = 24


@dataclass(frozen=True)
class DpkMember:
    """One archive member."""

    name: str
    serial: int
    offset: int
    stored_size: int
    unpacked_size: int


def _name(raw: bytes) -> str:
    return raw.split(b"\0")[0].decode("ascii", "replace")


def read_dpk_index(data: bytes) -> list[DpkMember]:
    """Parse the archive header and member records."""
    if len(data) < DPK_HEADER_BYTES:
        raise FormatError("archive is shorter than its header")
    count, total = struct.unpack_from("<II", data, 0)
    if total != len(data) or DPK_HEADER_BYTES + count * DPK_RECORD_BYTES > len(data):
        raise FormatError("archive header does not match the file size")
    members = []
    for index in range(count):
        pos = DPK_HEADER_BYTES + index * DPK_RECORD_BYTES
        serial, offset, stored, unpacked = struct.unpack_from(
            "<HIII", data, pos + DPK_NAME_BYTES
        )
        if offset + stored > len(data):
            raise FormatError(f"archive member {index} lies outside the file")
        name = _name(data[pos : pos + DPK_NAME_BYTES])
        members.append(DpkMember(name, serial, offset, stored, unpacked))
    return members


def wp16_decompress(data: bytes, limit: int | None = None) -> bytes:
    """Unpack a ``Wp16`` stream; data without the magic is returned unchanged.

    ``limit`` stops after that many output bytes (enough to read a package directory without
    unpacking the whole member). A stream that ends, or reaches its terminator, before the
    wanted number of bytes is rejected.
    """
    if data[: len(WP16_MAGIC)] != WP16_MAGIC:
        return bytes(data) if limit is None else bytes(data[:limit])
    if len(data) < WP16_HEADER_BYTES:
        raise FormatError("Wp16 stream is shorter than its header")
    size = struct.unpack_from("<I", data, len(WP16_MAGIC))[0]
    if limit is not None:
        size = min(size, limit)
    out = bytearray()
    pos = WP16_HEADER_BYTES
    end = len(data)
    while len(out) < size:
        if pos + 4 > end:
            raise FormatError("Wp16 stream ends inside a flag word")
        flags = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        for bit in range(WP16_FLAG_BITS):
            if len(out) >= size:
                break
            if pos + 2 > end:
                raise FormatError("Wp16 stream ends before its declared size")
            word = data[pos] | data[pos + 1] << 8
            pos += 2
            if flags >> bit & 1:
                out.append(word & 0xFF)
                out.append(word >> 8)
                continue
            distance = (word >> WP16_DISTANCE_SHIFT) * 2
            if distance == 0:
                raise FormatError(f"Wp16 stream ends after {len(out)} of {size} bytes")
            length = ((word & WP16_LENGTH_MASK) + WP16_MIN_WORDS) * 2
            for _ in range(length):
                source = len(out) - distance
                out.append(out[source] if source >= 0 else 0)
    return bytes(out[:size])


def pck_directory_bytes(blob: bytes) -> int:
    """Return how many leading bytes of a package hold its header and directory."""
    if len(blob) < PCK_HEADER_BYTES:
        raise FormatError("package is shorter than its header")
    return PCK_HEADER_BYTES + struct.unpack_from("<I", blob, 0)[0] * PCK_RECORD_BYTES


def read_pck_names(blob: bytes) -> list[str]:
    """Return the file names of a package from its directory alone."""
    end = pck_directory_bytes(blob)
    if end > len(blob):
        raise FormatError("package directory runs past the end of the data")
    return [
        _name(blob[pos : pos + PCK_NAME_BYTES])
        for pos in range(PCK_HEADER_BYTES, end, PCK_RECORD_BYTES)
    ]


def read_pck(blob: bytes) -> dict[str, bytes]:
    """Split an unpacked ``.PCK`` member into its files, in directory order."""
    if len(blob) < PCK_HEADER_BYTES:
        raise FormatError("package is shorter than its header")
    count = struct.unpack_from("<I", blob, 0)[0]
    if PCK_HEADER_BYTES + count * PCK_RECORD_BYTES > len(blob):
        raise FormatError("package directory runs past the end of the data")
    files: dict[str, bytes] = {}
    for index in range(count):
        pos = PCK_HEADER_BYTES + index * PCK_RECORD_BYTES
        offset, size = struct.unpack_from("<II", blob, pos + PCK_OFFSET_AT)
        if offset + size > len(blob):
            raise FormatError(f"package file {index} lies outside the data")
        files[_name(blob[pos : pos + PCK_NAME_BYTES])] = blob[offset : offset + size]
    return files


class Dpk:
    """The archive held in memory, with members unpacked on request."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.members = {member.name: member for member in read_dpk_index(data)}

    def names(self) -> list[str]:
        return sorted(self.members)

    def load(self, name: str) -> bytes:
        member = self.members.get(name)
        if member is None:
            raise FormatError(f"{name} is not in the archive")
        raw = self.data[member.offset : member.offset + member.stored_size]
        unpacked = wp16_decompress(raw)
        if len(unpacked) != member.unpacked_size:
            raise FormatError(
                f"{name} unpacks to {len(unpacked)} bytes, the index says "
                f"{member.unpacked_size}"
            )
        return unpacked

    def load_pck(self, name: str) -> dict[str, bytes]:
        return read_pck(self.load(name))

    def list_pck(self, name: str) -> list[str]:
        """List a package's files, unpacking only its directory."""
        member = self.members.get(name)
        if member is None:
            raise FormatError(f"{name} is not in the archive")
        raw = self.data[member.offset : member.offset + member.stored_size]
        head = wp16_decompress(raw, PCK_HEADER_BYTES)
        return read_pck_names(wp16_decompress(raw, pck_directory_bytes(head)))
