"""Entry and library mutations for an editing front end.

:mod:`bibtidy.core.model` deliberately imposes no invariants: :class:`Library`
stores a plain list and offers ``add`` but no removal, and :class:`Entry` exposes
its ``fields`` dict directly. The operations an editor needs are therefore small,
but they are still decisions — which fields belong to bibtidy rather than to the
user, what order to show them in, how to delete the right entry when two share a
citation key — and they belong here rather than in the GUI, so they can be tested
without a running app and reused by any other front end.

Values are handled as raw BibTeX throughout. Nothing here calls
:func:`bibtidy.core.render.renderText`, whose output is lossy and must never be
written back to a field.
"""
from __future__ import annotations

from .model import Entry, Library
from .tags import COLLECTIONS_FIELD, TAGS_FIELD
from .writer import FIELD_PRIORITY, _fieldSortKey

#: Fields bibtidy stores for its own purposes. They live in the ``.bib`` file like
#: any other field, but they have dedicated commands (``bibtidy tag``,
#: ``bibtidy collection``) that canonicalise their contents, so a generic
#: field editor must not offer them for free-text editing.
INTERNAL_FIELDS: tuple[str, ...] = (TAGS_FIELD, COLLECTIONS_FIELD)

#: Well-known field names, for an editor offering a choice of field to add. The
#: writer's priority list is reused so the offered names match the ones that get
#: a reserved position in the file.
SUGGESTED_FIELDS: tuple[str, ...] = FIELD_PRIORITY


def isInternalField(name: str) -> bool:
    """Whether ``name`` is one of bibtidy's own fields (see :data:`INTERNAL_FIELDS`)."""
    return name.lower() in INTERNAL_FIELDS


def editableFields(entry: Entry) -> list[tuple[str, str]]:
    """Return ``(name, rawValue)`` for the entry's user-editable fields.

    Internal fields are left out, and the order matches what the canonical writer
    produces, so the panel reads in the same sequence as the file.
    """
    names = [name for name in entry.fields if not isInternalField(name)]
    return [(name, entry.fields[name]) for name in sorted(names, key=_fieldSortKey)]


def setField(entry: Entry, name: str, value: str) -> None:
    """Set a field to a raw BibTeX ``value``, creating it if absent."""
    entry.set(name, value)


def removeField(entry: Entry, name: str) -> None:
    """Delete a field, if present. The model has no removal method of its own."""
    entry.fields.pop(name.lower(), None)


def addEntry(library: Library, entryType: str = "misc", key: str = "") -> Entry:
    """Append a new, field-less entry and return it.

    Both arguments may be blank or unknown: nothing in the model validates a
    citation key or an entry type, and an editor needs to be able to create an
    entry before the user has decided what to call it.
    """
    entry = Entry(entryType, key)
    library.add(entry)
    return entry


def removeEntry(library: Library, entry: Entry) -> bool:
    """Remove exactly ``entry`` from ``library``; return whether it was there.

    Matching is by identity rather than equality: :class:`Entry` defines
    ``__eq__`` by value and is unhashable, and duplicate citation keys are legal,
    so two entries in one library can compare equal while being separate rows on
    screen.
    """
    remaining = [item for item in library.entries if item is not entry]
    found = len(remaining) != len(library.entries)
    library.entries = remaining
    return found


def uniqueKey(library: Library, base: str = "NewEntry") -> str:
    """A citation key not yet used in ``library``: ``base``, ``base2``, ``base3``...

    A new entry needs a real key immediately, because the writer emits an empty
    key as ``@misc{,`` and the parser drops a key-less entry on the next read
    (``parser.parseString``), so an unnamed entry would not survive a reload.
    """
    taken = set(library.keys())
    if base not in taken:
        return base
    suffix = 2
    while f"{base}{suffix}" in taken:
        suffix += 1
    return f"{base}{suffix}"


def keyProblem(library: Library, entry: Entry) -> str:
    """Describe what is wrong with ``entry``'s citation key, or ``""`` if nothing is.

    Neither condition is an error the model prevents: duplicate keys arise
    naturally from merging ``.bib`` files, and an empty key is legal in memory.
    They are reported so a front end can show them.
    """
    if not entry.key.strip():
        return "an entry needs a key to survive a reload"
    if [item.key for item in library].count(entry.key) > 1:
        return "another entry already uses this key"
    return ""
