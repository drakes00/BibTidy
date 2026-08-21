"""Shared CLI plumbing: reading sources, emitting libraries, exit codes.

Two rules govern every command and live here rather than in each one:

* **stdout is data, stderr is commentary.** Libraries and JSON reports go to
  stdout untouched (never through Rich, which would wrap and style them);
  diagnostics go to stderr.
* **Nothing is overwritten unless asked.** Output defaults to stdout; writing to
  a file takes an explicit ``--in-place`` or ``--output``.
"""
from __future__ import annotations

import json
import sys

from collections.abc import Iterable
from pathlib import Path
from typing import NoReturn

import typer

from rich.console import Console

from ..core.model import Entry, Library
from ..core.parser import parseString
from ..core.writer import toString, writeFile

STDIN = "-"

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_ERROR = 3

_ERR = Console(stderr=True)
_OUT = Console()


def errConsole() -> Console:
    """The stderr console — every diagnostic and human-readable report."""
    return _ERR


def outConsole() -> Console:
    """The stdout console. Only for decorated output on a terminal: anything a
    script might parse must go through :func:`writeOut` or :func:`printJson`."""
    return _OUT


def fail(message: str) -> NoReturn:
    """Report an error on stderr and abort with the runtime-error exit code."""
    _ERR.print(f"error: {message}", style="red")
    raise typer.Exit(EXIT_ERROR)


def resolveSource(path: Path | None) -> Path | None:
    """Normalise a source argument: ``None`` means stdin, and so does ``-``."""
    if path is None or str(path) == STDIN:
        return None
    return path


def sourceName(source: Path | None) -> str:
    """A human label for a source, for use in messages."""
    return str(source) if source is not None else "<stdin>"


def readText(source: Path | None) -> str:
    """Read a resolved source as UTF-8 text, aborting on any I/O problem."""
    if source is None:
        return sys.stdin.read()
    try:
        return source.read_text(encoding="utf-8")
    except OSError as err:
        fail(f"cannot read {source}: {err.strerror or err}")
    except UnicodeDecodeError:
        fail(f"cannot read {source}: not valid UTF-8 (bibtidy assumes UTF-8 input)")


def loadLibrary(source: Path | None) -> Library:
    """Parse a resolved source into a :class:`Library`."""
    return parseString(readText(source))


def writeOut(text: str) -> None:
    """Write raw text to stdout, bypassing Rich's wrapping and markup.

    Flushed immediately so that raw writes and Rich output on the same stream
    stay in the order they were issued.
    """
    sys.stdout.write(text)
    sys.stdout.flush()


def writeErr(text: str) -> None:
    """Write raw text to stderr. See :func:`writeOut` for why it flushes."""
    sys.stderr.write(text)
    sys.stderr.flush()


def printJson(payload: object, *, err: bool = False) -> None:
    """Serialise ``payload`` as indented JSON on stdout (or stderr)."""
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    if err:
        writeErr(text)
    else:
        writeOut(text)


def stdoutIsTty() -> bool:
    """True when stdout is a terminal, so decorated output is safe to emit."""
    return sys.stdout.isatty()


def stdinIsTty() -> bool:
    """True when stdin is a terminal, so a command may prompt for an answer."""
    return sys.stdin.isatty()


def entryPayload(entry: Entry) -> dict[str, object]:
    """The canonical JSON shape of an entry, shared by every ``--json`` output."""
    return {
        "key": entry.key,
        "type": entry.entryType,
        "fields": dict(entry.fields)
    }


def emitLibrary(
    library: Library,
    *,
    source: Path | None,
    inPlace: bool = False,
    output: Path | None = None,
    order: Iterable[Entry] | None = None,
) -> None:
    """Write a library to stdout, to ``output``, or back over ``source``.

    Args:
        library: The library to write, always in canonical form.
        source: The resolved source it came from (``None`` for stdin).
        inPlace: Rewrite ``source`` rather than writing to stdout.
        output: An explicit destination file.
        order: An explicit entry order; without it the writer sorts by key.
    """
    if inPlace and output is not None:
        raise typer.BadParameter("use either --in-place or --output, not both")
    if inPlace and source is None:
        fail("--in-place needs a file argument (there is nothing to rewrite on stdin)")

    destination = source if inPlace else output
    if destination is None:
        writeOut(toString(library, order=order))
        return
    try:
        writeFile(library, destination, order=order)
    except OSError as err:
        fail(f"cannot write {destination}: {err.strerror or err}")
