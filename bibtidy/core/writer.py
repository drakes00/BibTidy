"""Canonical BibTeX writer.

Every save rewrites the *entire* library in one deterministic shape, so a file's
formatting never depends on its editing history:

* entries are ordered by citation key;
* fields are ordered by a fixed priority list, then alphabetically;
* values are always brace-delimited (any quoted value read is written braced);
* a fixed two-space indent, one field per line, blank line between entries.

The output is a fixed point of the parser: ``write(parse(write(x)))`` equals
``write(x)``.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterable
from pathlib import Path

from .model import Entry, Library

#: Common fields in a deliberate reading order; everything else follows,
#: alphabetically. Names are lower-case to match the model's normalisation.
#: Public because it is the project's only list of well-known field names, so
#: a front end offering an "add field" choice has somewhere to read them from.
FIELD_PRIORITY: tuple[str, ...] = (
    "author",
    "editor",
    "title",
    "booktitle",
    "journal",
    "journaltitle",
    "school",
    "institution",
    "organization",
    "publisher",
    "howpublished",
    "series",
    "edition",
    "volume",
    "number",
    "chapter",
    "pages",
    "year",
    "month",
    "address",
    "doi",
    "isbn",
    "issn",
    "url",
    "urldate",
    "note",
    "keywords",
    "abstract",
)

_PRIORITY_INDEX: dict[str, int] = {
    name: i
    for i, name in enumerate(FIELD_PRIORITY)
}

INDENT = "  "


def _fieldSortKey(name: str) -> tuple[int, str]:
    """Priority-listed fields first (in list order), then the rest alphabetically."""
    return (_PRIORITY_INDEX.get(name, len(FIELD_PRIORITY)), name)


def _formatEntry(entry: Entry) -> str:
    """Render a single entry in canonical form."""
    lines = [f"@{entry.entryType}{{{entry.key},"]
    for name in sorted(entry.fields, key=_fieldSortKey):
        lines.append(f"{INDENT}{name} = {{{entry.fields[name]}}},")
    lines.append("}")
    return "\n".join(lines)


def toString(library: Library, order: Iterable[Entry] | None = None) -> str:
    """Return the whole library as canonical BibTeX text.

    Entries are sorted by citation key by default (ties broken by entry type).
    If ``order`` is given, entries are written in that sequence instead.
    """
    if order is None:
        entries = sorted(library, key=lambda e: (e.key, e.entryType))
    else:
        entries = list(order)
    blocks = [_formatEntry(entry) for entry in entries]
    if not blocks:
        return ""
    return "\n\n".join(blocks) + "\n"


def writeFile(library: Library, path: str | Path, order: Iterable[Entry] | None = None) -> None:
    """Write the library to ``path`` as canonical UTF-8 BibTeX.

    If ``order`` is given, entries are written in that sequence.

    The write is atomic: the text goes to a temporary file in the same directory
    and is then renamed over ``path``. A caller that saves often — the GUI writes
    on every committed edit — would otherwise leave a truncated ``.bib`` behind if
    it were interrupted mid-write.
    """
    target = Path(path)
    handle, tempName = tempfile.mkstemp(dir=target.parent, prefix=target.name, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(toString(library, order))
        os.replace(tempName, target)
    except BaseException:
        Path(tempName).unlink(missing_ok=True)
        raise
