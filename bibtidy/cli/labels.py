"""The ``tag`` and ``collection`` sub-apps.

Both nouns are the same three operations (``add``, ``rm``, ``list``) over a
different custom field, so they are built once by :func:`buildLabelApp` rather
than written twice. Only the field and the noun differ.

Mutations need to know *which* entries to act on, which is the one thing the core
helpers in :mod:`bibtidy.core.tags` cannot decide — they operate on a single
``Entry``. Selection lives in :func:`selectEntries` and is deliberately explicit:
a command with no selector is a usage error rather than a silent library-wide
rewrite.
"""
from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from ..core.model import Entry, Library
from ..core.search import search as searchLibrary
from ..core.tags import (
    COLLECTIONS_FIELD,
    TAGS_FIELD,
    addCollection,
    addTag,
    getCollections,
    getTags,
    groupBy,
    removeCollection,
    removeTag,
)
from .io import (
    EXIT_FINDINGS,
    emitLibrary,
    errConsole,
    fail,
    loadLibrary,
    printJson,
    resolveSource,
    writeOut,
)

# field -> (read, add, remove), all from the public core API.
_OPERATIONS = {
    TAGS_FIELD: (getTags, addTag, removeTag),
    COLLECTIONS_FIELD: (getCollections, addCollection, removeCollection),
}


def splitLabels(value: str) -> list[str]:
    """Split a comma-separated label argument into individual labels.

    A comma is the separator core already uses on disk, so ``tag add "a,b"`` is
    unambiguous rather than one label containing a comma.
    """
    labels = [part.strip() for part in value.split(",") if part.strip()]
    if not labels:
        raise typer.BadParameter("expected at least one label")
    return labels


def selectEntries(
    library: Library, keys: list[str] | None, query: str | None, useAll: bool
) -> list[Entry]:
    """Resolve the entries a mutation applies to, in library order.

    Exactly one selection mechanism is required: repeated ``--key``, a ``--query``
    in the M1 search syntax, or ``--all``. Omitting all three is a usage error, so
    a mutation never silently rewrites the whole library. ``--key`` and ``--query``
    may be combined, giving their union.

    A ``--key`` that matches nothing aborts with exit 3 rather than quietly doing
    nothing, so a typo is visible. An empty overall selection exits 1, consistent
    with ``bibtidy search``.

    Note: on a library with duplicate citation keys, ``--key`` selects only the
    first match, since :meth:`Library.get` returns the first. Duplicate keys are
    legal in the data model — ``bibtidy merge --strict`` is the tool for finding
    them.
    """
    if useAll:
        if keys or query:
            raise typer.BadParameter("--all cannot be combined with --key or --query")
        return list(library)
    if not keys and not query:
        raise typer.BadParameter("select entries with --key, --query or --all")

    selected: list[Entry] = []
    if keys:
        resolved = [(key, library.get(key)) for key in keys]
        missing = [key for key, entry in resolved if entry is None]
        if missing:
            fail(f"no entry with key: {', '.join(missing)}")
        selected += [entry for _, entry in resolved if entry is not None]
    if query:
        try:
            selected += searchLibrary(library, query)
        except ValueError as err:
            fail(f"invalid query: {err}")

    chosen = {id(entry) for entry in selected}
    if not chosen:
        errConsole().print("no entry selected")
        raise typer.Exit(EXIT_FINDINGS)
    return [entry for entry in library if id(entry) in chosen]


def _reportChanges(changes: list[tuple[str, list[str]]], sign: str, asJson: bool) -> None:
    """Write the per-entry change report to stderr, leaving stdout for BibTeX."""
    if asJson:
        printJson(dict(changes), err=True)
        return

    err = errConsole()
    for key, labels in changes:
        err.print(f"{key}: {' '.join(sign + label for label in labels)}")
    if not changes:
        err.print("no entries changed")
    else:
        err.print(f"{len(changes)} entr{'y' if len(changes) == 1 else 'ies'} changed")


def buildLabelApp(noun: str, field: str) -> typer.Typer:
    """Build the ``tag`` or ``collection`` sub-app, bound to ``field``.

    Args:
        noun: The user-facing singular noun, used throughout the help text.
        field: The custom BibTeX field the labels are stored in.

    Returns:
        A Typer sub-app exposing ``add``, ``rm`` and ``list``.
    """
    readLabels, addLabel, removeLabel = _OPERATIONS[field]
    sub = typer.Typer(
        name=noun,
        help=f"Manage the {noun}s stored on entries (the `{field}` field).",
        no_args_is_help=True,
    )

    def applyLabels(entries: list[Entry], labels: list[str], mutate) -> list[tuple[str, list[str]]]:
        """Run ``mutate`` for every label, reporting only entries that changed."""
        changes: list[tuple[str, list[str]]] = []
        for entry in entries:
            before = set(readLabels(entry))
            for label in labels:
                mutate(entry, label)
            delta = sorted(before ^ set(readLabels(entry)))
            if delta:
                changes.append((entry.key, delta))
        return changes

    @sub.command("add", help=f"Add a {noun} to the selected entries.")
    def addCommand(
        label: Annotated[
            str, typer.Argument(help="The label to add; comma-separated for several.")
        ],
        path: Annotated[
            Path | None, typer.Argument(help="The .bib file to read, or - for stdin.")
        ] = None,
        *,
        keys: Annotated[
            list[str] | None,
            typer.Option("--key", "-k", help="Select this citation key. Repeatable."),
        ] = None,
        query: Annotated[
            str | None,
            typer.Option("--query", "-q", help="Select entries matching a search query."),
        ] = None,
        useAll: Annotated[
            bool, typer.Option("--all", help="Select every entry in the library.")
        ] = False,
        inPlace: Annotated[
            bool, typer.Option("--in-place", "-i", help="Rewrite the source file.")
        ] = False,
        output: Annotated[
            Path | None, typer.Option("--output", "-o", help="Write to this file.")
        ] = None,
        asJson: Annotated[
            bool, typer.Option("--json", help="Emit the change report as JSON on stderr.")
        ] = False,
    ) -> None:
        """Add one or more labels to the selected entries."""
        source = resolveSource(path)
        library = loadLibrary(source)
        targets = selectEntries(library, keys, query, useAll)
        _reportChanges(applyLabels(targets, splitLabels(label), addLabel), "+", asJson)
        emitLibrary(library, source=source, inPlace=inPlace, output=output)

    @sub.command("rm", help=f"Remove a {noun} from the selected entries.")
    def rmCommand(
        label: Annotated[
            str, typer.Argument(help="The label to remove; comma-separated for several.")
        ],
        path: Annotated[
            Path | None, typer.Argument(help="The .bib file to read, or - for stdin.")
        ] = None,
        *,
        keys: Annotated[
            list[str] | None,
            typer.Option("--key", "-k", help="Select this citation key. Repeatable."),
        ] = None,
        query: Annotated[
            str | None,
            typer.Option("--query", "-q", help="Select entries matching a search query."),
        ] = None,
        useAll: Annotated[
            bool, typer.Option("--all", help="Select every entry in the library.")
        ] = False,
        inPlace: Annotated[
            bool, typer.Option("--in-place", "-i", help="Rewrite the source file.")
        ] = False,
        output: Annotated[
            Path | None, typer.Option("--output", "-o", help="Write to this file.")
        ] = None,
        asJson: Annotated[
            bool, typer.Option("--json", help="Emit the change report as JSON on stderr.")
        ] = False,
    ) -> None:
        """Remove one or more labels from the selected entries."""
        source = resolveSource(path)
        library = loadLibrary(source)
        targets = selectEntries(library, keys, query, useAll)
        _reportChanges(applyLabels(targets, splitLabels(label), removeLabel), "-", asJson)
        emitLibrary(library, source=source, inPlace=inPlace, output=output)

    @sub.command("list", help=f"List every {noun} in the library, with entry counts.")
    def listCommand(
        path: Annotated[
            Path | None, typer.Argument(help="The .bib file to read, or - for stdin.")
        ] = None,
        entries: Annotated[
            bool, typer.Option("--entries", help="List the citation keys under each label.")
        ] = False,
        asJson: Annotated[bool, typer.Option("--json", help="Emit {label: [keys]}.")] = False,
    ) -> None:
        """Report the labels in use across the library.

        Exits 1 when the library carries none, so it can gate a script.
        """
        buckets = groupBy(loadLibrary(resolveSource(path)), field)

        if asJson:
            printJson({name: [e.key for e in items] for name, items in sorted(buckets.items())})
        else:
            _renderBuckets(buckets, entries)

        if not buckets:
            raise typer.Exit(EXIT_FINDINGS)

    return sub


def _renderBuckets(buckets: dict[str, list[Entry]], entries: bool) -> None:
    """Print ``label  count`` lines, optionally with the keys beneath each.

    Plain aligned text rather than a Rich table: with ``--entries`` this is a tree
    rather than a table, and plain output stays greppable when piped.
    """
    if not buckets:
        return
    width = max(len(name) for name in buckets)
    for name, items in sorted(buckets.items()):
        writeOut(f"{name.ljust(width)}  {len(items)}\n")
        if entries:
            for entry in items:
                writeOut(f"  {entry.key}\n")
