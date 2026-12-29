"""Extractor for the extra content of Final Fantasy I: Soul of Chaos and the PSP additions.

Sources: the FF1 half of "Final Fantasy I & II: Dawn of Souls" (GBA, any release in ``regions``) for the four Soul of
Chaos dungeons, and "Final Fantasy: 20th Anniversary Edition (USA)" (PSP) for what only that
release has. The dump given on the command line decides which side runs.

Run with the ``scripts`` folder as the working directory::

    cd scripts && uv run python -m legacy.ff1 extract <rom-or-iso> <out_dir> [--only kind,...] [--all]

or, from the repository root, ``uv run python scripts/legacy/ff1 extract ...`` (``__main__`` puts
``scripts`` on ``sys.path`` itself).
"""
