"""Tags & collections, stored as custom BibTeX fields (never `keywords`)."""
from __future__ import annotations

from collections.abc import Iterable

from .model import Entry, Library

TAGS_FIELD = "bibtidytags"
COLLECTIONS_FIELD = "bibtidycollections"


def _get(entry: Entry, field: str) -> list[str]:
    return [p.strip() for p in (entry.get(field) or "").split(",") if p.strip()]


def _set(entry: Entry, field: str, values: Iterable[str]) -> None:
    canon = sorted({v.strip()
                    for v in values
                    if v.strip()})
    if canon:
        entry.set(field, ", ".join(canon))
    else:
        entry.fields.pop(field, None)


def getTags(entry: Entry) -> list[str]:
    """Return the list of ``bibtidytags`` on an entry, in file order."""
    return _get(entry, TAGS_FIELD)


def setTags(entry: Entry, tags: Iterable[str]) -> None:
    """Replace the ``bibtidytags`` field.

    Values are canonicalised on write: stripped, de-duplicated, and sorted
    alphabetically, so the on-disk representation is a stable fixed point.
    An empty iterable removes the field entirely.
    """
    _set(entry, TAGS_FIELD, tags)


def addTag(entry: Entry, tag: str) -> None:
    """Append ``tag`` to the entry's tag list (silently ignores duplicates)."""
    setTags(entry, [*getTags(entry), tag])


def removeTag(entry: Entry, tag: str) -> None:
    """Remove ``tag`` from the entry's tag list (no-op if absent)."""
    setTags(entry, [t for t in getTags(entry) if t != tag])


def getCollections(entry: Entry) -> list[str]:
    """Return the list of ``bibtidycollections`` on an entry, in file order."""
    return _get(entry, COLLECTIONS_FIELD)


def setCollections(entry: Entry, collections: Iterable[str]) -> None:
    """Replace the ``bibtidycollections`` field, with the same canonicalisation as
    :func:`setTags`."""
    _set(entry, COLLECTIONS_FIELD, collections)


def addCollection(entry: Entry, collection: str) -> None:
    """Append ``collection`` to the entry's collections (silently ignores duplicates)."""
    setCollections(entry, [*getCollections(entry), collection])


def removeCollection(entry: Entry, collection: str) -> None:
    """Remove ``collection`` from the entry's collections (no-op if absent)."""
    setCollections(entry, [c for c in getCollections(entry) if c != collection])


def groupBy(library: Library, field: str) -> dict[str, list[Entry]]:
    """Return a dict mapping each comma-separated value of ``field`` to the
    entries that carry it.

    Entries not containing ``field`` at all are absent from every value list.
    """
    out: dict[str, list[Entry]] = {}
    for entry in library:
        for label in _get(entry, field):
            out.setdefault(label, []).append(entry)
    return out


def groupByTag(library: Library) -> dict[str, list[Entry]]:
    """Partition the library by ``bibtidytags`` value."""
    return groupBy(library, TAGS_FIELD)


def groupByCollection(library: Library) -> dict[str, list[Entry]]:
    """Partition the library by ``bibtidycollections`` value."""
    return groupBy(library, COLLECTIONS_FIELD)
