"""A minimal ISO 9660 reader: enough to pull named files out of a PSP UMD image.

Only the primary volume descriptor and plain directory records are read (no Joliet, no Rock
Ridge, no multi-extent files); a UMD image needs nothing else. File data is read from disk on
demand so the whole image is never held in memory.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Self

from legacy.common.errors import FormatError

# ECMA-119: logical sectors are 2048 bytes and the volume descriptors start at sector 16.
SECTOR_BYTES = 2048
FIRST_DESCRIPTOR_SECTOR = 16
DESCRIPTOR_PRIMARY = 1
DESCRIPTOR_TERMINATOR = 255
STANDARD_ID = b"CD001"
# ECMA-119 8.4: the root directory record sits at byte 156 of the primary descriptor.
ROOT_RECORD_OFFSET = 156
# ECMA-119 9.1: fields of a directory record.
RECORD_EXTENT_OFFSET = 2
RECORD_SIZE_OFFSET = 10
RECORD_FLAGS_OFFSET = 25
RECORD_NAME_LENGTH_OFFSET = 32
RECORD_NAME_OFFSET = 33
FLAG_DIRECTORY = 0x02
SELF_AND_PARENT_NAMES = frozenset({b"\x00", b"\x01"})
VERSION_SEPARATOR = ";"


@dataclass(frozen=True)
class IsoEntry:
    """One file or directory: its extent (first sector) and byte size."""

    name: str
    sector: int
    size: int
    is_directory: bool


class IsoImage:
    """Read files by path from an ISO 9660 image."""

    def __init__(self, handle: BinaryIO) -> None:
        self._handle = handle
        self._root = self._read_root()

    @classmethod
    def open(cls, path: Path) -> IsoImage:
        handle = path.open("rb")
        try:
            return cls(handle)
        except FormatError:
            handle.close()
            raise

    def close(self) -> None:
        self._handle.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _read_at(self, offset: int, length: int) -> bytes:
        self._handle.seek(offset)
        data = self._handle.read(length)
        if len(data) != length:
            raise FormatError(
                f"ISO read of {length} bytes at 0x{offset:X} is cut short"
            )
        return data

    def _read_root(self) -> IsoEntry:
        sector = FIRST_DESCRIPTOR_SECTOR
        while True:
            block = self._read_at(sector * SECTOR_BYTES, SECTOR_BYTES)
            if block[1:6] != STANDARD_ID:
                raise FormatError("not an ISO 9660 image (no CD001 volume descriptor)")
            if block[0] == DESCRIPTOR_PRIMARY:
                return _parse_record(block, ROOT_RECORD_OFFSET)
            if block[0] == DESCRIPTOR_TERMINATOR:
                raise FormatError("ISO image has no primary volume descriptor")
            sector += 1

    def list_dir(self, entry: IsoEntry) -> list[IsoEntry]:
        """Return the entries of a directory (without its self and parent records)."""
        if not entry.is_directory:
            raise FormatError(f"{entry.name} is not a directory")
        data = self._read_at(entry.sector * SECTOR_BYTES, entry.size)
        entries: list[IsoEntry] = []
        pos = 0
        while pos < len(data):
            length = data[pos]
            if length == 0:
                # Records never cross a sector; a zero length means skip to the next one.
                pos = (pos // SECTOR_BYTES + 1) * SECTOR_BYTES
                continue
            # Check the record's own span (fixed fields included) before reading inside it.
            if length < RECORD_NAME_OFFSET or pos + length > len(data):
                raise FormatError(
                    f"ISO directory record at 0x{pos:X} runs past its directory"
                )
            name_length = data[pos + RECORD_NAME_LENGTH_OFFSET]
            if RECORD_NAME_OFFSET + name_length > length:
                raise FormatError(
                    f"ISO directory record at 0x{pos:X} is shorter than its name"
                )
            raw = data[
                pos + RECORD_NAME_OFFSET : pos + RECORD_NAME_OFFSET + name_length
            ]
            if raw not in SELF_AND_PARENT_NAMES:
                entries.append(_parse_record(data, pos))
            pos += length
        return entries

    def find(self, path: str) -> IsoEntry:
        """Look up ``DIR/SUB/FILE`` (case-insensitive, version suffix ignored)."""
        entry = self._root
        for part in (p for p in path.replace("\\", "/").split("/") if p):
            wanted = part.upper()
            for child in self.list_dir(entry):
                if child.name.upper() == wanted:
                    entry = child
                    break
            else:
                raise FormatError(f"{path} is not in the ISO image (missing {part})")
        return entry

    def read_file(self, path: str) -> bytes:
        entry = self.find(path)
        if entry.is_directory:
            raise FormatError(f"{path} is a directory")
        return self._read_at(entry.sector * SECTOR_BYTES, entry.size)

    def walk(self) -> list[str]:
        """Return the path of every file in the image."""
        found: list[str] = []
        pending: list[tuple[str, IsoEntry]] = [("", self._root)]
        while pending:
            prefix, directory = pending.pop()
            for child in self.list_dir(directory):
                child_path = f"{prefix}/{child.name}" if prefix else child.name
                if child.is_directory:
                    pending.append((child_path, child))
                else:
                    found.append(child_path)
        return sorted(found)


def _parse_record(data: bytes, pos: int) -> IsoEntry:
    if pos + RECORD_NAME_OFFSET > len(data):
        raise FormatError(f"ISO directory record at 0x{pos:X} is cut short")
    sector = struct.unpack_from("<I", data, pos + RECORD_EXTENT_OFFSET)[0]
    size = struct.unpack_from("<I", data, pos + RECORD_SIZE_OFFSET)[0]
    flags = data[pos + RECORD_FLAGS_OFFSET]
    name_length = data[pos + RECORD_NAME_LENGTH_OFFSET]
    raw = data[pos + RECORD_NAME_OFFSET : pos + RECORD_NAME_OFFSET + name_length]
    name = raw.decode("ascii", "replace").split(VERSION_SEPARATOR)[0]
    return IsoEntry(name, sector, size, bool(flags & FLAG_DIRECTORY))
