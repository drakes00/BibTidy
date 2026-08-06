"""The bibtidy command-line interface.

A thin Typer wrapper over :mod:`bibtidy.core`. Deliberately not imported by the
top-level ``bibtidy`` package, so ``import bibtidy`` stays free of any CLI
dependency::

    bibtidy validate refs.bib
    bibtidy fmt -i refs.bib
    cat refs.bib | bibtidy sort --by year - | bibtidy keygen -
"""
from __future__ import annotations

from .commands import app

__all__ = ["app", "main"]


def main() -> None:
    """Console-script entry point (``bibtidy`` on the command line)."""
    app()
