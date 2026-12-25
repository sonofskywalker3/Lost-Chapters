"""Exceptions raised by the legacy extractors (this project raises; it never returns error tuples)."""

from __future__ import annotations


class LegacyError(Exception):
    """Base class for every extractor failure."""


class UnsupportedRomError(LegacyError):
    """The file given is not one of the dumps an extractor supports."""


class FormatError(LegacyError):
    """Data in the ROM does not have the layout the extractor expects."""
