"""The packed program has no urllib.request and no ssl, so nothing in it can fetch a web page. One of the libraries
(tpk_ar, for a download this program never uses) imports ``urlopen`` all the same; this stands in for it."""

from __future__ import annotations

import sys
from types import ModuleType
from typing import NoReturn

MODULE = "urllib.request"


def urlopen(*_args: object, **_options: object) -> NoReturn:
    raise OSError("this program does not go online")


def stand_in() -> None:
    if getattr(sys, "frozen", False) and MODULE not in sys.modules:
        module = ModuleType(MODULE)
        module.urlopen = urlopen  # type: ignore[attr-defined]
        sys.modules[MODULE] = module
