"""The Typer application: one thin command per core operation.

Every command follows the same shape — read a source (a path, or stdin when the
argument is omitted or ``-``), call into :mod:`bibtidy.core`, then emit. Commands
that produce a library write BibTeX to stdout unless ``-i``/``-o`` says otherwise;
commands that produce a report write the report to stdout. See :mod:`bibtidy.cli.io`.

Exit codes: 0 success, 1 findings (issues, no matches, would-reformat), 2 usage
error, 3 runtime error (unreadable file, bad query).
"""
from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version as packageVersion
from pathlib import Path
from typing import Annotated

import typer

from rich.table import Table

from ..core.keygen import assignKeys
from ..core.merge import MergeResult, merge as mergeLibraries
from ..core.model import Entry
from ..core.parser import parseString
from ..core.search import search as searchLibrary
from ..core.sorting import sortedEntries
from ..core.tags import COLLECTIONS_FIELD, TAGS_FIELD
from ..core.validation import ValidationIssue, validate as validateLibrary
from ..core.writer import toString
from .labels import buildLabelApp
from .io import (
    EXIT_FINDINGS,
    emitLibrary,
    entryPayload,
    errConsole,
    fail,
    loadLibrary,
    outConsole,
    printJson,
    readText,
    resolveSource,
    sourceName,
    stdoutIsTty,
    writeOut,
)

app = typer.Typer(
    name="bibtidy",
    help="Offline-first BibTeX manager. The .bib file is the only source of truth.",
    no_args_is_help=True,
    add_completion=True,
)


def _showVersion(value: bool) -> None:
    """Eager ``--version`` callback."""
    if not value:
        return
    try:
        writeOut(f"bibtidy {packageVersion('bibtidy')}\n")
    except PackageNotFoundError:  # running from a source tree without an install
        writeOut("bibtidy (unknown version)\n")
    raise typer.Exit()


@app.callback()
def rootOptions(
    _version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_showVersion,
            is_eager=True,
            help="Show the installed bibtidy version and exit.",
        ),
    ] = False,
) -> None:
    """Offline-first BibTeX manager."""


@app.command()
def validate(
    path: Annotated[
        Path | None, typer.Argument(help="The .bib file to read, or - for stdin.")
    ] = None,
    asJson: Annotated[bool, typer.Option("--json", help="Emit issues as JSON.")] = False,
    quiet: Annotated[
        bool, typer.Option("--quiet", "-q", help="Print nothing; report via exit code only.")
    ] = False,
) -> None:
    """Report entries missing the fields required for their type.

    Exits 1 when any issue is found, so it can gate a commit hook or CI job.
    """
    issues = validateLibrary(loadLibrary(resolveSource(path)))

    if asJson:
        printJson([_issuePayload(issue) for issue in issues])
    elif not quiet:
        for issue in issues:
            writeOut(f"{issue}\n")

    if issues:
        raise typer.Exit(EXIT_FINDINGS)


def _issuePayload(issue: ValidationIssue) -> dict[str, object]:
    """The JSON shape of a validation issue."""
    return {
        "key": issue.key,
        "type": issue.entryType,
        "kind": issue.kind,
        "missing": [list(group) for group in issue.missing],
    }


@app.command()
def fmt(
    path: Annotated[
        Path | None, typer.Argument(help="The .bib file to read, or - for stdin.")
    ] = None,
    inPlace: Annotated[
        bool, typer.Option("--in-place", "-i", help="Rewrite the source file.")
    ] = False,
    output: Annotated[
        Path | None, typer.Option("--output", "-o", help="Write to this file.")
    ] = None,
    check: Annotated[
        bool,
        typer.Option("--check", help="Write nothing; exit 1 if the file is not canonical."),
    ] = False,
) -> None:
    """Rewrite a library in canonical form: braces only, fixed field order, key-sorted."""
    source = resolveSource(path)
    text = readText(source)
    library = parseString(text)

    if check:
        if toString(library) != text:
            errConsole().print(f"would reformat {sourceName(source)}")
            raise typer.Exit(EXIT_FINDINGS)
        return

    emitLibrary(library, source=source, inPlace=inPlace, output=output)


@app.command()
def sort(
    path: Annotated[
        Path | None, typer.Argument(help="The .bib file to read, or - for stdin.")
    ] = None,
    sortBy: Annotated[
        list[str] | None,
        typer.Option(
            "--by",
            "-b",
            help="Sort criterion: 'key', 'type', or a field name. Repeat to break ties.",
        ),
    ] = None,
    reverse: Annotated[
        bool, typer.Option("--reverse", "-r", help="Reverse the sort order.")
    ] = False,
    inPlace: Annotated[
        bool, typer.Option("--in-place", "-i", help="Rewrite the source file.")
    ] = False,
    output: Annotated[
        Path | None, typer.Option("--output", "-o", help="Write to this file.")
    ] = None,
) -> None:
    """Write a library in an explicit order rather than the canonical key order."""
    source = resolveSource(path)
    library = loadLibrary(source)
    order = sortedEntries(library, sortBy=sortBy or ["key"], reverse=reverse)
    emitLibrary(library, source=source, inPlace=inPlace, output=output, order=order)


@app.command()
def search(
    query: Annotated[
        str, typer.Argument(help="e.g. 'author:smith year:2020 tag:reading-list'")
    ],
    path: Annotated[
        Path | None, typer.Argument(help="The .bib file to read, or - for stdin.")
    ] = None,
    asJson: Annotated[bool, typer.Option("--json", help="Emit matches as JSON.")] = False,
) -> None:
    """Find entries by metadata. All terms must match; matching is substring, case-insensitive.

    Exits 1 when nothing matches, like grep.
    """
    library = loadLibrary(resolveSource(path))
    try:
        results = searchLibrary(library, query)
    except ValueError as err:
        fail(f"invalid query: {err}")

    if asJson:
        printJson([entryPayload(entry) for entry in results])
    elif results:
        _renderResults(results)

    if not results:
        raise typer.Exit(EXIT_FINDINGS)


_COLUMNS = ("Key", "Type", "Author", "Year", "Title")


def _resultRow(entry: Entry) -> tuple[str, ...]:
    """The five display columns for one search hit."""
    return (
        entry.key,
        entry.entryType,
        entry.get("author") or entry.get("editor") or "",
        entry.get("year") or entry.get("date") or "",
        entry.get("title") or "",
    )


def _renderResults(results: list[Entry]) -> None:
    """Print search hits: a table on a terminal, tab-separated fields when piped."""
    rows = [_resultRow(entry) for entry in results]
    if not stdoutIsTty():
        for row in rows:
            writeOut("\t".join(row) + "\n")
        return

    table = Table(box=None, pad_edge=False)
    for name in _COLUMNS:
        table.add_column(name, overflow="fold")
    for row in rows:
        table.add_row(*row)
    outConsole().print(table)


@app.command()
def merge(
    files: Annotated[list[Path], typer.Argument(help="The .bib files to merge.")],
    output: Annotated[
        Path | None, typer.Option("--output", "-o", help="Write to this file.")
    ] = None,
    asJson: Annotated[
        bool, typer.Option("--json", help="Emit the collision report as JSON on stderr.")
    ] = False,
    strict: Annotated[
        bool, typer.Option("--strict", help="Exit 1 if collisions or duplicates are found.")
    ] = False,
) -> None:
    """Combine several .bib files into one, reporting key collisions and likely duplicates."""
    result = mergeLibraries([loadLibrary(resolveSource(item)) for item in files])
    _reportMerge(result, asJson)
    emitLibrary(result.library, source=None, output=output)

    if strict and (result.keyCollisions or result.likelyDuplicates):
        raise typer.Exit(EXIT_FINDINGS)


def _reportMerge(result: MergeResult, asJson: bool) -> None:
    """Write the merge report to stderr, leaving stdout for the merged library."""
    if asJson:
        printJson(
            {
                "keyCollisions": result.keyCollisions,
                "likelyDuplicates": [
                    {"reason": o.reason, "value": o.value, "keys": list(o.keys)}
                    for o in result.likelyDuplicates
                ],
            },
            err=True,
        )
        return

    err = errConsole()
    for key in result.keyCollisions:
        err.print(f"key collision: {key}")
    for overlap in result.likelyDuplicates:
        err.print(
            f"likely duplicate ({overlap.reason}): {', '.join(overlap.keys)}"
            f" share {overlap.value}"
        )
    if result.likelyDuplicates:
        err.print("note: duplicate detection is a provisional heuristic until M3.")


@app.command()
def keygen(
    path: Annotated[
        Path | None, typer.Argument(help="The .bib file to read, or - for stdin.")
    ] = None,
    noOverwrite: Annotated[
        bool,
        typer.Option("--no-overwrite", help="Only fill in blank keys; keep existing ones."),
    ] = False,
    inPlace: Annotated[
        bool, typer.Option("--in-place", "-i", help="Rewrite the source file.")
    ] = False,
    output: Annotated[
        Path | None, typer.Option("--output", "-o", help="Write to this file.")
    ] = None,
    asJson: Annotated[
        bool, typer.Option("--json", help="Emit the key mapping as JSON on stderr.")
    ] = False,
) -> None:
    """Assign JabRef-style [auth][year] citation keys, disambiguated with a/b/c suffixes."""
    source = resolveSource(path)
    library = loadLibrary(source)
    renamed = assignKeys(library, overwrite=not noOverwrite)

    if asJson:
        printJson(renamed, err=True)
    else:
        err = errConsole()
        for old, new in renamed.items():
            err.print(f"{old} -> {new}")

    emitLibrary(library, source=source, inPlace=inPlace, output=output)


# `tag` and `collection` are the same three operations over two different fields.
app.add_typer(buildLabelApp("tag", TAGS_FIELD), name="tag")
app.add_typer(buildLabelApp("collection", COLLECTIONS_FIELD), name="collection")
