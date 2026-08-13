"""The bibtidy desktop GUI.

A Flet app, thin wrapper over :mod:`bibtidy.core`. Only imported/installed via
the `gui` extra, so the core/CLI install stays lightweight (see
pyproject.toml).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .app import run

__all__ = ["main"]


def main() -> None:
    """Console-script entry point (``bibtidy-gui`` on the command line)."""
    parser = argparse.ArgumentParser(prog="bibtidy-gui", description="bibtidy desktop GUI.")
    parser.add_argument("path", type=Path, help="The .bib file to open.")
    args = parser.parse_args()

    if not args.path.is_file():
        print(f"bibtidy-gui: no such file: {args.path}", file=sys.stderr)
        sys.exit(1)

    run(args.path)
