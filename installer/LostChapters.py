"""The program's start: ``python installer/LostChapters.py``, or what PyInstaller packs."""

import sys

from lost_chapters.main import main

if __name__ == "__main__":
    sys.exit(main())
